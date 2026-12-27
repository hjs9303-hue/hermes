#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hive_lesson_decay.py — 미개척지 Wave1 #2 (mem0 원리): hive_lessons 장기기억 감쇠·중복 병합.

kg.db(hive_lessons)에 state / confidence / last_verified_at / sig_hash / pinned 컬럼을
안전 확장(ALTER TABLE ADD COLUMN · 기존 행 보존 · delete=0)하고,
  30일 반감기 감쇠식  effective = confidence * 0.5 ** (days_since_verified / 30)
으로 state(active|decayed|retired)를 갱신하며,
  같은 sig_hash(정규화 시그니처)의 중복 교훈은 삭제 없이 state='merged' 로만 표시한다.
pinned=1 행은 감쇠·병합 대상에서 제외한다.

롤백
  LESSON_DECAY_V1=0  → 이 스크립트는 아무 것도 하지 않고 rc=0 (즉시 원상 복귀).
  --rollback         → state 를 모두 'active' 로 되돌림(행 삭제 없음).
  백업 DB 파일로 완전 복원 가능(보고서 참조).

사용
  python3 hive_lesson_decay.py                 # 보고만(쓰기 없음, 읽기 전용 연결)
  python3 hive_lesson_decay.py --migrate       # 컬럼 추가 + 기존 행 백필(1회)
  python3 hive_lesson_decay.py --apply         # 백필 + 중복 병합 + 감쇠 갱신
  python3 hive_lesson_decay.py --top 5         # 주입용 상위 N건(pinned 우선, effective 순)
  python3 hive_lesson_decay.py --pin 1 --pin 3 # pinned=1 (감쇠 제외)
  python3 hive_lesson_decay.py --unpin 1
  python3 hive_lesson_decay.py --rollback      # state='active' 로 복귀
  공통 옵션: --db PATH · --now ISO · --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HALF_LIFE_DAYS = 30.0
DECAY_THRESHOLD = 0.30
RETIRE_THRESHOLD = 0.10
DEFAULT_CONFIDENCE = 0.6

NEW_COLUMNS = [
    ("state", "TEXT DEFAULT 'active'"),
    ("confidence", "REAL DEFAULT 0.6"),
    ("last_verified_at", "TEXT"),
    ("sig_hash", "TEXT"),
    ("pinned", "INTEGER DEFAULT 0"),
]
NEW_COLUMN_NAMES = [c[0] for c in NEW_COLUMNS]
VALID_STATES = ("active", "decayed", "retired", "merged")

# 중복 병합용 정규화: 에이전트 이름·숫자만 치환하고 나머지 문구는 그대로 둔다.
_AGENT_RE = re.compile(
    r"(?:keyring|pickle|muse|gemini_agent|gemini_auto|gemini_web)(?:_?n)?|조율팀|뮤즈\d*|키링\d*|피클\d*",
    re.IGNORECASE,
)


def flag_on(name: str) -> bool:
    """ENV=0/false/off/no → False (즉시 롤백)."""
    return os.environ.get(name, "1").strip().lower() not in ("0", "false", "off", "no")


def default_db_path() -> str:
    hermes = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
    return os.path.join(hermes, "data", "kg.db")


def parse_ts(value, now=None):
    """updated_ts / last_verified_at 에 섞여 있는 여러 형식을 KST aware datetime 으로."""
    if value is None:
        return None
    now = now or datetime.now(KST)
    s = str(value).strip()
    if not s:
        return None
    try:
        f = float(s)
        if f > 1e12:  # epoch ms
            f /= 1000.0
        return datetime.fromtimestamp(f, KST)
    except (ValueError, OverflowError, OSError):
        pass
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return d.astimezone(KST)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=KST)
        except ValueError:
            pass
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})\s+(\d{1,2}):(\d{2})", s)
    if m:
        mo, da, hh, mm = (int(x) for x in m.groups())
        year = now.year
        try:
            d = datetime(year, mo, da, hh, mm, tzinfo=KST)
        except ValueError:
            return None
        if d > now + timedelta(days=1):
            try:
                d = d.replace(year=year - 1)
            except ValueError:
                pass
        return d
    return None


def normalize_symptom(text) -> str:
    s = (text or "").strip().lower()
    s = _AGENT_RE.sub("<agent>", s)
    s = re.sub(r"\d+", "N", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def sig_hash(scope, symptom) -> str:
    norm = normalize_symptom(symptom)
    raw = "%s\n%s" % ((scope or "").strip().lower(), norm)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def effective_score(confidence, last_verified_at, now, pinned=0) -> float:
    """30일 반감기: confidence * 0.5 ** (days / 30). pinned=1 은 감쇠 제외."""
    conf = DEFAULT_CONFIDENCE if confidence is None else float(confidence)
    if int(pinned or 0) == 1:
        return conf
    d = parse_ts(last_verified_at, now) or now
    days = max(0.0, (now - d).total_seconds() / 86400.0)
    return conf * (0.5 ** (days / HALF_LIFE_DAYS))


def state_for(eff: float, pinned: int) -> str:
    if int(pinned or 0) == 1:
        return "active"
    if eff < RETIRE_THRESHOLD:
        return "retired"
    if eff < DECAY_THRESHOLD:
        return "decayed"
    return "active"


def table_columns(conn) -> set:
    return {r[1] for r in conn.execute("PRAGMA table_info(hive_lessons)")}


def has_table(conn) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='hive_lessons'"
    ).fetchone()
    return row is not None


def connect(db_path: str, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=15)
    else:
        conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def ensure_columns(conn) -> list:
    """컬럼이 없으면 ALTER TABLE ADD COLUMN 으로 추가한다(기존 행 보존)."""
    cols = table_columns(conn)
    added = []
    for name, ddl in NEW_COLUMNS:
        if name not in cols:
            conn.execute("ALTER TABLE hive_lessons ADD COLUMN %s %s" % (name, ddl))
            added.append(name)
    if added:
        conn.execute("UPDATE hive_lessons SET state='active' WHERE state IS NULL OR state=''")
        conn.execute("UPDATE hive_lessons SET confidence=? WHERE confidence IS NULL", (DEFAULT_CONFIDENCE,))
        conn.execute("UPDATE hive_lessons SET pinned=0 WHERE pinned IS NULL")
    return added


def backfill(conn, now) -> dict:
    """기존 행에 last_verified_at(updated_ts 해석)·sig_hash 를 채운다(NULL 인 행만)."""
    rows = conn.execute(
        "SELECT id, scope, symptom, updated_ts, last_verified_at, sig_hash FROM hive_lessons"
    ).fetchall()
    filled_lv = 0
    filled_sig = 0
    unparsed = 0
    for r in rows:
        if not r["last_verified_at"]:
            d = parse_ts(r["updated_ts"], now)
            if d is None:
                d = now
                unparsed += 1
            conn.execute(
                "UPDATE hive_lessons SET last_verified_at=? WHERE id=?",
                (d.isoformat(timespec="seconds"), r["id"]),
            )
            filled_lv += 1
        if not r["sig_hash"]:
            conn.execute(
                "UPDATE hive_lessons SET sig_hash=? WHERE id=?",
                (sig_hash(r["scope"], r["symptom"]), r["id"]),
            )
            filled_sig += 1
    return {"filled_last_verified_at": filled_lv, "filled_sig_hash": filled_sig, "unparsed_ts": unparsed}


def merge_plan(conn) -> list:
    """sig_hash 가 같은 비보관(archived=0) 교훈 그룹을 찾아 대표 1건과 병합 대상을 정한다."""
    rows = conn.execute(
        "SELECT id, fingerprint, scope, symptom, hits, archived, state, pinned, sig_hash FROM hive_lessons "
        "WHERE archived=0 AND COALESCE(state,'active') <> 'merged' ORDER BY id"
    ).fetchall()
    groups = {}
    for r in rows:
        groups.setdefault(r["sig_hash"], []).append(r)
    plan = []
    for sig, g in groups.items():
        if len(g) < 2:
            continue
        rep = max(
            g,
            key=lambda r: (
                1 if int(r["pinned"] or 0) == 1 else 0,
                1 if (r["state"] or "active") == "active" else 0,
                int(r["hits"] or 0),
                -int(r["id"]),
            ),
        )
        merged_ids = [int(r["id"]) for r in g if int(r["id"]) != int(rep["id"])]
        plan.append(
            {
                "sig_hash": sig,
                "rep_id": int(rep["id"]),
                "rep_fingerprint": rep["fingerprint"],
                "rep_hits": int(rep["hits"] or 0),
                "merged_ids": sorted(merged_ids),
                "symptom": rep["symptom"],
            }
        )
    plan.sort(key=lambda x: (-len(x["merged_ids"]), x["rep_id"]))
    return plan


def apply_merge(conn, plan) -> int:
    changed = 0
    for grp in plan:
        for mid in grp["merged_ids"]:
            cur = conn.execute(
                "UPDATE hive_lessons SET state='merged' WHERE id=? AND archived=0 "
                "AND COALESCE(state,'active') <> 'merged' AND COALESCE(pinned,0)=0",
                (mid,),
            )
            changed += cur.rowcount
    return changed


def decay_plan(conn, now) -> list:
    """감쇠 결과(행별 new_state·effective)를 계산만 한다(쓰기 없음)."""
    rows = conn.execute(
        "SELECT id, fingerprint, scope, symptom, hits, archived, state, confidence, "
        "last_verified_at, pinned FROM hive_lessons WHERE archived=0 AND COALESCE(state,'active') <> 'merged'"
    ).fetchall()
    out = []
    for r in rows:
        eff = effective_score(r["confidence"], r["last_verified_at"], now, r["pinned"])
        new_state = state_for(eff, r["pinned"])
        out.append(
            {
                "id": int(r["id"]),
                "fingerprint": r["fingerprint"],
                "scope": r["scope"],
                "hits": int(r["hits"] or 0),
                "pinned": int(r["pinned"] or 0),
                "state_before": r["state"] or "active",
                "state_after": new_state,
                "effective": round(eff, 4),
                "symptom": r["symptom"],
            }
        )
    return out


def apply_decay(conn, plan) -> int:
    changed = 0
    for p in plan:
        if p["state_after"] != p["state_before"]:
            cur = conn.execute(
                "UPDATE hive_lessons SET state=? WHERE id=? AND archived=0",
                (p["state_after"], p["id"]),
            )
            changed += cur.rowcount
    return changed


def top_lessons(conn, n: int, now) -> list:
    """주입용 상위 N건: pinned 우선 → effective_score 내림차순 → hits 내림차순."""
    rows = conn.execute(
        "SELECT id, fingerprint, scope, symptom, fix, target_files, hits, state, confidence, "
        "last_verified_at, pinned, sig_hash FROM hive_lessons "
        "WHERE archived=0 AND COALESCE(state,'active') IN ('active','decayed')"
    ).fetchall()
    items = []
    for r in rows:
        eff = effective_score(r["confidence"], r["last_verified_at"], now, r["pinned"])
        items.append(
            {
                "id": int(r["id"]),
                "fingerprint": r["fingerprint"],
                "scope": r["scope"],
                "symptom": r["symptom"],
                "fix": r["fix"],
                "hits": int(r["hits"] or 0),
                "state": r["state"] or "active",
                "pinned": int(r["pinned"] or 0),
                "effective": round(eff, 4),
                "sig_hash": r["sig_hash"],
            }
        )
    items.sort(key=lambda x: (-x["pinned"], -x["effective"], -x["hits"], x["id"]))
    return items[: max(0, int(n))]


def state_counts(conn) -> dict:
    rows = conn.execute(
        "SELECT COALESCE(state,'active') AS st, COUNT(*) AS c FROM hive_lessons WHERE archived=0 GROUP BY st"
    ).fetchall()
    counts = {s: 0 for s in VALID_STATES}
    for r in rows:
        counts[r["st"] or "active"] = int(r["c"])
    counts["archived"] = int(
        conn.execute("SELECT COUNT(*) FROM hive_lessons WHERE archived<>0").fetchone()[0]
    )
    counts["total"] = int(conn.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0])
    return counts


def summarize(conn, now) -> dict:
    cols = table_columns(conn)
    missing = [c for c in NEW_COLUMN_NAMES if c not in cols]
    if missing:
        return {
            "ok": True,
            "migrated": False,
            "missing_columns": missing,
            "total": int(conn.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]),
        }
    plan = merge_plan(conn)
    decay = decay_plan(conn, now)
    return {
        "ok": True,
        "migrated": True,
        "total": int(conn.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]),
        "counts": state_counts(conn),
        "duplicate_groups": len(plan),
        "duplicate_targets": sum(len(p["merged_ids"]) for p in plan),
        "planned_state_changes": sum(1 for d in decay if d["state_after"] != d["state_before"]),
        "pinned": int(conn.execute("SELECT COUNT(*) FROM hive_lessons WHERE COALESCE(pinned,0)=1").fetchone()[0]),
        "groups": [
            {"rep_id": p["rep_id"], "rep_hits": p["rep_hits"], "merged_ids": p["merged_ids"]}
            for p in plan
        ],
    }


def emit(result: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(result, ensure_ascii=False))
        return
    if result.get("skipped"):
        print("[hive_lesson_decay] skipped: %s" % result.get("reason"))
        return
    print("[hive_lesson_decay] db=%s" % result.get("db"))
    for k in (
        "mode",
        "migrated",
        "missing_columns",
        "added_columns",
        "total",
        "counts",
        "duplicate_groups",
        "duplicate_targets",
        "merged_now",
        "decay_changed",
        "planned_state_changes",
        "pinned",
        "backfill",
    ):
        if k in result:
            print("  %s: %s" % (k, result[k]))
    for g in result.get("groups", [])[:10]:
        print("  merge rep=#%s(hits=%s) <- %s" % (g["rep_id"], g["rep_hits"], g["merged_ids"]))
    if result.get("top"):
        for t in result["top"]:
            print(
                "  top #%s eff=%s hits=%s pinned=%s [%s] %s"
                % (t["id"], t["effective"], t["hits"], t["pinned"], t["state"], (t["symptom"] or "")[:60])
            )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="hive_lessons 30일 반감기 감쇠·중복 병합 (미개척지 Wave1 #2)")
    ap.add_argument("--db", default=default_db_path(), help="kg.db 경로")
    ap.add_argument("--migrate", action="store_true", help="컬럼 추가 + 기존 행 백필(1회)")
    ap.add_argument("--apply", action="store_true", help="백필 + 중복 병합 + 감쇠 갱신")
    ap.add_argument("--rollback", action="store_true", help="state 를 모두 active 로 복귀(삭제 없음)")
    ap.add_argument("--pin", type=int, action="append", default=[], help="pinned=1 로 지정")
    ap.add_argument("--unpin", type=int, action="append", default=[], help="pinned=0 으로 해제")
    ap.add_argument("--top", type=int, default=0, help="주입용 상위 N건 출력")
    ap.add_argument("--now", default="", help="기준 시각 ISO(기본 현재 KST)")
    ap.add_argument("--json", action="store_true", help="JSON 1줄 출력")
    args = ap.parse_args(argv)

    if not flag_on("LESSON_DECAY_V1"):
        emit({"ok": True, "skipped": True, "reason": "LESSON_DECAY_V1=0"}, args.json)
        return 0

    db_path = os.path.abspath(os.path.expanduser(args.db))
    if not os.path.exists(db_path):
        emit({"ok": False, "error": "db_not_found", "db": db_path}, args.json)
        return 2

    now = parse_ts(args.now) if args.now else datetime.now(KST)
    if now is None:
        emit({"ok": False, "error": "bad_now"}, args.json)
        return 2

    write_mode = bool(args.migrate or args.apply or args.rollback or args.pin or args.unpin)
    try:
        conn = connect(db_path, readonly=not write_mode)
    except sqlite3.Error as exc:
        emit({"ok": False, "error": "open_failed", "detail": str(exc)}, args.json)
        return 2
    try:
        if not has_table(conn):
            emit({"ok": False, "error": "hive_lessons_table_missing", "db": db_path}, args.json)
            return 2

        result = {"ok": True, "db": db_path, "now": now.isoformat(timespec="seconds")}

        if args.rollback:
            cur = conn.execute(
                "UPDATE hive_lessons SET state='active' WHERE COALESCE(state,'active') <> 'active'"
            )
            conn.commit()
            result.update({"mode": "rollback", "reset_rows": cur.rowcount})
            result.update(summarize(conn, now))
            emit(result, args.json)
            return 0

        if args.pin or args.unpin:
            cols = table_columns(conn)
            if "pinned" not in cols:
                ensure_columns(conn)
            for i in args.pin:
                conn.execute("UPDATE hive_lessons SET pinned=1 WHERE id=?", (int(i),))
            for i in args.unpin:
                conn.execute("UPDATE hive_lessons SET pinned=0 WHERE id=?", (int(i),))
            conn.commit()
            result.update({"mode": "pin", "pinned_ids": args.pin, "unpinned_ids": args.unpin})
            result.update(summarize(conn, now))
            emit(result, args.json)
            return 0

        if args.migrate or args.apply:
            added = ensure_columns(conn)
            bf = backfill(conn, now)
            conn.commit()
            result["added_columns"] = added
            result["backfill"] = bf
            if args.apply:
                plan = merge_plan(conn)
                merged = apply_merge(conn, plan)
                decay = decay_plan(conn, now)
                changed = apply_decay(conn, decay)
                conn.commit()
                result.update(
                    {
                        "mode": "apply",
                        "merged_now": merged,
                        "decay_changed": changed,
                    }
                )
            else:
                result["mode"] = "migrate"
            result.update(summarize(conn, now))
            if args.apply:
                result["skip_merged_duplicate_groups"] = True
            emit(result, args.json)
            return 0

        # 보고 모드(읽기 전용)
        result["mode"] = "report"
        result.update(summarize(conn, now))
        if args.top:
            if "missing_columns" in result:
                result["top"] = []
            else:
                result["top"] = top_lessons(conn, args.top, now)
        emit(result, args.json)
        return 0 if result.get("ok", True) else 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
