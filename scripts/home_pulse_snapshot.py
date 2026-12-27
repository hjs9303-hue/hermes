#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""home_pulse_snapshot.py — 홈 카드 '⚡ 0토큰 레시피 · 오늘 수집 맥박' 경량 상태 JSON (0토큰 · 읽기 전용 집계).

한 번에 읽어 한 파일로:
  - research.db `recipe_usage` (실사용 usage_count·호출 called_count) + `usage_daily_summary`(오늘 recipe cited)
  - support_recipes/recipes/MANIFEST.jsonl (활성 레시피 수)
  - zero_reports/social_compound/ (네이버 카페: 오늘 raw/naver_*.md 수 · naver_crawl_state.json · naver_cafe_hold.json)
  - dashboard/news_feed.json (오늘 수집 뉴스 today · updated)
  - dashboard/data/yt_rss_watch.json (오늘 새 영상 new_count · channels_checked · generated_at)

출력: ~/.hermes/services/runtime/dashboard/static/data/home_pulse.json
      (원자적 쓰기 · 내용이 같으면 mtime 을 건드리지 않는다)
롤백: HOME_PULSE_V1=0 → 아무것도 쓰지 않고 종료(rc=0).
"""
from __future__ import annotations

import datetime
import json
import os
import pathlib
import sqlite3
import sys

HOME = pathlib.Path.home()
HERMES = pathlib.Path(os.environ.get("HERMES_HOME") or (HOME / ".hermes"))
DASH = HERMES / "services" / "runtime" / "dashboard"
OUT = DASH / "static" / "data" / "home_pulse.json"
DB = HERMES / "data" / "research.db"
MANIFEST = HERMES / "scripts" / "support_recipes" / "recipes" / "MANIFEST.jsonl"
SOCIAL = HERMES / "data" / "zero_reports" / "social_compound"
NEWS = DASH / "news_feed.json"
YT = DASH / "data" / "yt_rss_watch.json"
KST = datetime.timezone(datetime.timedelta(hours=9))


def _load_json(path: pathlib.Path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def recipe_block(day: str) -> dict:
    out = {"real_usage": 0, "called": 0, "used_kinds": 0, "active_kinds": 0,
           "total_kinds": 0, "today_real_usage": 0, "last_used_at": ""}
    try:
        if MANIFEST.is_file():
            for line in MANIFEST.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                out["total_kinds"] += 1
                if str(row.get("status") or "").strip().lower() == "active":
                    out["active_kinds"] += 1
    except OSError:
        pass
    if DB.is_file():
        con = None
        try:
            con = sqlite3.connect(str(DB), timeout=3.0)
            cur = con.execute(
                "SELECT COALESCE(SUM(usage_count),0), COALESCE(SUM(called_count),0), "
                "COALESCE(SUM(CASE WHEN usage_count>0 THEN 1 ELSE 0 END),0), COALESCE(MAX(last_used_at),'') "
                "FROM recipe_usage"
            )
            row = cur.fetchone() or (0, 0, 0, "")
            out["real_usage"] = _int(row[0])
            out["called"] = _int(row[1])
            out["used_kinds"] = _int(row[2])
            out["last_used_at"] = str(row[3] or "")
            cur = con.execute(
                "SELECT COALESCE(SUM(total_count),0) FROM usage_daily_summary "
                "WHERE day=? AND app='recipe' AND event_type='cited'", (day,)
            )
            out["today_real_usage"] = _int((cur.fetchone() or (0,))[0])
        except sqlite3.Error:
            # 잠금 등으로 읽기 실패하면 '0'으로 덮지 않고 'unknown' 표식(상위에서 직전 값 유지)
            return None
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
    return out


def naver_block(day: str) -> dict:
    state = _load_json(SOCIAL / "naver_crawl_state.json", {}) or {}
    hold = _load_json(SOCIAL / "naver_cafe_hold.json", {}) or {}
    today = 0
    raw = SOCIAL / "raw"
    try:
        if raw.is_dir():
            for p in raw.iterdir():
                if not p.name.startswith("naver_") or not p.is_file():
                    continue
                try:
                    if datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d") == day:
                        today += 1
                except OSError:
                    continue
    except OSError:
        pass
    held = bool(hold.get("held"))
    reason = str(hold.get("reason") or "")
    if not reason:
        errs = state.get("errors") or []
        reason = "; ".join(str(x) for x in errs) if isinstance(errs, list) else str(errs)
    note = "오늘 수집"
    if held:
        note = "로그인 필요" if "로그인" in reason else "수집 보류"
    return {"today": today, "status": "hold" if held else "ok", "note": note,
            "ts": str(state.get("ts") or "")}


def news_block() -> dict:
    d = _load_json(NEWS, {}) or {}
    return {"today": _int(d.get("today")), "updated": str(d.get("updated") or "")}


def yt_block(day: str) -> dict:
    d = _load_json(YT, {}) or {}
    at = str(d.get("generated_at") or "")
    return {"today": _int(d.get("new_count")), "channels": _int(d.get("channels_checked")),
            "at": at, "date": at[:10]}


def build(prev: dict | None = None) -> dict:
    now = datetime.datetime.now(KST)
    day = now.strftime("%Y-%m-%d")
    recipe = recipe_block(day)
    if recipe is None:
        recipe = (prev or {}).get("recipe") if isinstance((prev or {}).get("recipe"), dict) else {
            "real_usage": 0, "called": 0, "used_kinds": 0, "active_kinds": 0,
            "total_kinds": 0, "today_real_usage": 0, "last_used_at": ""}
    doc = {
        "schema": "home_pulse_v1",
        "day": day,
        "generated_at": now.isoformat(timespec="seconds"),
        "recipe": recipe,
        "naver_cafe": naver_block(day),
        "news": news_block(),
        "youtube": yt_block(day),
    }
    doc["total_today"] = (doc["naver_cafe"]["today"] + doc["news"]["today"] + doc["youtube"]["today"])
    return doc


def main() -> int:
    if os.environ.get("HOME_PULSE_V1", "1").strip() == "0":
        print(json.dumps({"ok": True, "skipped": "HOME_PULSE_V1=0"}, ensure_ascii=False))
        return 0
    try:
        old = OUT.read_text(encoding="utf-8") if OUT.exists() else None
    except OSError:
        old = None
    old_doc = {}
    if old is not None:
        try:
            old_doc = json.loads(old)
        except Exception:
            old_doc = {}
    if not isinstance(old_doc, dict):
        old_doc = {}
    try:
        doc = build(prev=old_doc)
    except Exception as exc:  # 집계 실패 시 기존 파일을 건드리지 않는다
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        return 1
    body = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if old is not None:
        if isinstance(old_doc, dict):
            # generated_at 만 다르고 내용이 같으면 다시 쓰지 않는다
            a = {k: v for k, v in old_doc.items() if k != "generated_at"}
            b = {k: v for k, v in doc.items() if k != "generated_at"}
            if a == b:
                print(json.dumps({"ok": True, "unchanged": True, "path": str(OUT),
                                  "total_today": doc["total_today"]}, ensure_ascii=False))
                return 0
    try:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        tmp = OUT.with_name(OUT.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, OUT)
    except OSError as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "path": str(OUT), "day": doc["day"],
                      "recipe_real_usage": doc["recipe"]["real_usage"],
                      "total_today": doc["total_today"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
