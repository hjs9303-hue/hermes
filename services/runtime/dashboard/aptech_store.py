"""앱테크 기록 NAS 저장소 (티켓 261212-216).

브라우저 localStorage 에만 있던 출석·수익 기록을 NAS 에 남긴다.
- 저장 위치: /mnt/nas_10tb/hermes/99_시스템_운영_백업/aptech/
    state_<who>.json   — 화면 상태 전체(체크인·수익·설문·공모전·추천인·일정)
    rollup_<who>.json  — 월/일 집계 (자정 타이머가 갱신)
    daily/<YYYY-MM-DD>_<who>.json — 그날 마지막 상태 스냅샷
- NAS 가 잠깐 안 붙어도 화면이 멈추지 않게 로컬 폴백 경로를 함께 쓴다.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))

STORE_DIR = Path("/mnt/nas_10tb/hermes/99_시스템_운영_백업/aptech")
LOCAL_FALLBACK = Path("/home/fred9303/.hermes/runtime/state/aptech")

LOCK = threading.Lock()
MAX_STATE_BYTES = 1_500_000
DEFAULT_WHO = "jiwoo"


def _now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _safe_who(who) -> str:
    raw = str(who or DEFAULT_WHO).strip().lower()
    cleaned = re.sub(r"[^a-z0-9_-]+", "", raw)[:32]
    return cleaned or DEFAULT_WHO


def _root() -> Path:
    """NAS 폴더가 쓰기 가능하면 NAS, 아니면 로컬 폴백."""
    try:
        STORE_DIR.mkdir(parents=True, exist_ok=True)
        probe = STORE_DIR / ".wtest"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return STORE_DIR
    except Exception:
        LOCAL_FALLBACK.mkdir(parents=True, exist_ok=True)
        return LOCAL_FALLBACK


def _path(who: str, name: str) -> Path:
    return _root() / name


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_doc(path: Path):
    """(문서, 깨짐여부). 파일 없음은 깨짐이 아니다. 261220-1212"""
    if not path.is_file():
        return None, False
    doc = _read_json(path)
    return doc, not isinstance(doc, dict)


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _num(v) -> float:
    # 261220-1745D: bool/NaN/inf 금액은 집계에 넣지 않는다
    if isinstance(v, bool):
        return 0.0
    try:
        x = float(v or 0)
    except Exception:
        return 0.0
    return x if math.isfinite(x) else 0.0


def _confirmed(state) -> list:
    items = state.get("earnings") if isinstance(state, dict) else []
    if not isinstance(items, list):
        return []
    return [e for e in items if isinstance(e, dict) and str(e.get("status")) == "confirmed"]


def summarize(state, today=None) -> dict:
    """화면이 바로 쓸 수 있는 집계. 날짜는 KST 기준 YYYY-MM-DD 문자열."""
    today = today or datetime.now(KST).strftime("%Y-%m-%d")
    try:
        today_date = datetime.strptime(str(today)[:10], "%Y-%m-%d").date()
        today = today_date.isoformat()
    except ValueError:
        today_date = datetime.now(KST).date()
        today = today_date.isoformat()
    month = today[:7]
    conf = _confirmed(state)

    by_month: dict = {}
    by_day: dict = {}
    for e in conf:
        d = str(e.get("date") or "")[:10]
        try:
            entry_date = datetime.strptime(d, "%Y-%m-%d").date()
        except ValueError:
            continue
        if entry_date > today_date:
            continue
        amt = _num(e.get("amount"))
        by_month.setdefault(d[:7], {"month": d[:7], "amount": 0, "count": 0})
        by_month[d[:7]]["amount"] += amt
        by_month[d[:7]]["count"] += 1
        by_day[d] = by_day.get(d, 0) + amt

    months = sorted(by_month.values(), key=lambda x: x["month"], reverse=True)[:12]
    for m in months:
        m["amount"] = int(m["amount"])

    checkins = state.get("checkins") if isinstance(state, dict) else []
    done_today = 0
    if isinstance(checkins, list):
        done_today = sum(1 for c in checkins if isinstance(c, dict) and c.get("doneDate") == today)

    surveys = state.get("surveys") if isinstance(state, dict) else []
    survey_todo = 0
    if isinstance(surveys, list):
        survey_todo = sum(1 for s in surveys
                          if isinstance(s, dict) and s.get("status") not in ("done", "skip"))

    return {
        "today": today,
        "today_amount": int(by_day.get(today, 0)),
        "month": month,
        "month_amount": int(by_month.get(month, {}).get("amount", 0)),
        "month_count": int(by_month.get(month, {}).get("count", 0)),
        "months": months,
        "days": [{"date": d, "amount": int(by_day[d])}
                 for d in sorted(by_day.keys(), reverse=True)[:14]],
        "checkin_done_today": done_today,
        "checkin_total": len(checkins) if isinstance(checkins, list) else 0,
        "survey_todo": survey_todo,
        "earnings_total": len(conf),
    }


def load(who) -> dict:
    who = _safe_who(who)
    with LOCK:
        doc, broken = _read_doc(_path(who, "state_%s.json" % who))
    if broken:
        return {"ok": False, "who": who, "exists": True, "broken": True,
                "error": "기록 파일이 깨져 있어 빈 기록으로 보지 않았어요",
                "updated_at": "", "state": None}
    if not isinstance(doc, dict):
        return {"ok": True, "who": who, "exists": False, "updated_at": "", "state": None}
    return {
        "ok": True,
        "who": who,
        "exists": True,
        "updated_at": doc.get("updated_at") or "",
        "saved_at": doc.get("saved_at") or "",
        "state": doc.get("state") if isinstance(doc.get("state"), dict) else None,
    }


def save(who, state, client_updated_at=None) -> dict:
    who = _safe_who(who)
    if not isinstance(state, dict):
        raise ValueError("state 는 객체여야 해요.")
    raw = json.dumps(state, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_STATE_BYTES:
        raise ValueError("기록이 너무 커요(1.5MB 초과).")

    stamp = _now_iso()
    with LOCK:
        path = _path(who, "state_%s.json" % who)
        prev, broken = _read_doc(path)
        if broken:
            raise ValueError("기록 파일이 깨져 있어 덮어쓰지 않았어요. 원본을 먼저 확인해 주세요.")
        # 옛 화면이 통째로 덮어써서 적립·설문·공모전 기록이 사라지는 것을 막는다.
        # 들어온 목록이 비었는데 서버에 기록이 있으면 서버 기록을 지킨다.
        prev_state = (prev or {}).get("state") if isinstance(prev, dict) else None
        if isinstance(prev_state, dict):
            for key in ("earnings", "surveys", "contests", "referrals"):
                incoming = state.get(key)
                existing = prev_state.get(key)
                if isinstance(existing, list) and existing and not incoming:
                    state[key] = existing
        doc = {
            "version": 1,
            "who": who,
            "updated_at": stamp,
            "saved_at": stamp,
            "client_updated_at": str(client_updated_at or ""),
            "state": state,
            "summary": summarize(state),
        }
        _write_json(path, doc)
        # 그날 스냅샷 (하루 한 파일, 덮어쓰기)
        snap = _root() / "daily" / ("%s_%s.json" % (stamp[:10], who))
        snapshot_ok = True
        try:
            _write_json(snap, {"who": who, "date": stamp[:10], "updated_at": stamp, "state": state})
        except Exception:
            snapshot_ok = False
    return {
        "ok": True,
        "who": who,
        "updated_at": stamp,
        "previous_updated_at": (prev or {}).get("updated_at", ""),
        "bytes": len(raw.encode("utf-8")),
        "summary": doc["summary"],
        "snapshot_ok": snapshot_ok,
        "path": str(path),
    }


def summary(who) -> dict:
    who = _safe_who(who)
    doc = load(who)
    if not doc.get("ok", True):
        return {"ok": False, "who": who, "exists": True, "broken": True,
                "error": doc.get("error", ""), "updated_at": "",
                "summary": summarize({})}
    state = doc.get("state")
    if not isinstance(state, dict):
        return {"ok": True, "who": who, "exists": False, "updated_at": "",
                "summary": summarize({})}
    return {"ok": True, "who": who, "exists": True,
            "updated_at": doc.get("updated_at") or "",
            "summary": summarize(state)}


def rollup(who) -> dict:
    """자정 타이머용: 지금 상태를 읽어 rollup_<who>.json 을 새로 쓴다."""
    who = _safe_who(who)
    doc = load(who)
    if not doc.get("ok", True):
        raise ValueError(doc.get("error") or "기록 파일이 깨져 있어 집계로 덮지 않았어요")
    state = doc.get("state") or {}
    data = {
        "who": who,
        "generated_at": _now_iso(),
        "state_updated_at": doc.get("updated_at") or "",
        "summary": summarize(state),
    }
    with LOCK:
        _write_json(_path(who, "rollup_%s.json" % who), data)
    return data


def rollup_all() -> dict:
    """저장 폴더에 있는 모든 사람의 상태 파일을 집계한다."""
    root = _root()
    out = []
    try:
        files = sorted(root.glob("state_*.json"))
    except Exception:
        files = []
    for f in files:
        who = f.stem[len("state_"):]
        try:
            out.append(rollup(who))
        except Exception as exc:  # noqa: BLE001
            out.append({"who": who, "ok": False, "error": str(exc)[:120]})
    return {"ok": True, "generated_at": _now_iso(), "count": len(out), "items": out, "root": str(root)}
