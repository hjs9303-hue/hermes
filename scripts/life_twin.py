#!/usr/bin/env python3
"""개인 디지털 트윈 — 생활앱 통합 모델 (261217-OS03).

시간·일정·가족·목표를 하나의 JSON 모델로 묶는다. 자료는 전부 로컬(서버 안)에서만 읽고
밖으로 내보내지 않는다. 각 칸은 자료가 없으면 '없음/미연동'으로 정직하게 적는다.

자료원
- 시간: 지금(KST) + 교번 근무표(data/shift_morning.json 의 오늘)
- 일정: dashboard/life_items.db (life_items 표 — 생활앱 DB06 이 쓰는 표)
- 가족: life_items 의 tab='family' 항목 + who 분포 (이름만, 개인정보 없음)
- 목표: ~/.hermes/data/life.db (life_profile.total_xp · life_goals · life_quests)

사용: python3 life_twin.py [--json]   → 통합 모델 출력 (스냅샷은 data/life_twin.json 이 아님 — 출력만)
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
LIFE_ITEMS_DB = DASH + "/life_items.db"
LIFE_DB = "/home/fred9303/.hermes/data/life.db"
SHIFT_JSON = DASH + "/data/shift_morning.json"
OFFICE = "gwangan"


def _now():
    return datetime.now(KST)


def _read_json(p):
    try:
        return json.loads(open(p, encoding="utf-8").read())
    except Exception:
        return None


def _time_part(now):
    out = {"now": now.isoformat(timespec="seconds"), "weekday": "월화수목금토일"[now.weekday()],
           "work_today": None, "work_next": None, "source": "shift_morning.json"}
    d = _read_json(SHIFT_JSON)
    if not isinstance(d, dict):
        out["work_today"] = "없음"
        return out
    off = (d.get("offices") or {}).get(OFFICE) or {}
    today = off.get("today") or {}
    dd = str(today.get("date") or "")[:10]
    if dd != now.strftime("%Y-%m-%d"):
        today = (off.get("days") or {}).get(now.strftime("%Y-%m-%d")) or {}
    if today:
        out["work_today"] = {"date": today.get("date") or now.strftime("%Y-%m-%d"),
                             "type": today.get("type") or "",
                             "label": today.get("label") or today.get("text") or ""}
    else:
        out["work_today"] = "오늘 근무표 없음"
    nxt = off.get("next_work") or {}
    if nxt:
        out["work_next"] = {"date": nxt.get("date"), "label": nxt.get("label") or ""}
    return out


def _items():
    """life_items.db 의 항목 전부 (없으면 [])."""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % LIFE_ITEMS_DB, uri=True, timeout=15)
        c.row_factory = sqlite3.Row
        rows = [dict(r) for r in c.execute("SELECT * FROM life_items")]
        c.close()
        return rows
    except Exception:
        return []


def _schedule_part(now):
    items = _items()
    today = now.strftime("%Y-%m-%d")
    dated = [it for it in items if str(it.get("date") or "").strip() and not it.get("done")]
    dated.sort(key=lambda it: str(it.get("date")))
    overdue = [it for it in dated if str(it.get("date")) < today]
    today_items = [it for it in dated if str(it.get("date")) == today]
    upcoming = [it for it in dated if str(it.get("date")) > today]
    return {"total_items": len(items), "dated_open": len(dated),
            "overdue": [{"title": it.get("title"), "date": it.get("date")} for it in overdue[:5]],
            "today": [{"title": it.get("title"), "who": it.get("who") or ""} for it in today_items[:5]],
            "upcoming": [{"title": it.get("title"), "date": it.get("date"), "who": it.get("who") or ""}
                         for it in upcoming[:5]]}


def _family_part(now):
    items = _items()
    fam = [it for it in items if str(it.get("tab") or "") == "family"]
    who = {}
    for it in fam:
        w = str(it.get("who") or "").strip()
        if w:
            who[w] = who.get(w, 0) + 1
    return {"family_items": len(fam), "by_who": who,
            "recent": [{"title": it.get("title"), "date": it.get("date") or ""} for it in fam[:5]]}


def _goals_part():
    out = {"total_xp": None, "level": None, "active_goals": 0, "goals": [],
           "quests_pending": 0, "quests_total": 0}
    try:
        c = sqlite3.connect("file:%s?mode=ro" % LIFE_DB, uri=True, timeout=15)
        c.row_factory = sqlite3.Row
        p = c.execute("SELECT total_xp FROM life_profile LIMIT 1").fetchone()
        xp = int(p["total_xp"]) if p else 0
        out["total_xp"] = xp
        out["level"] = xp // 500 + 1
        out["active_goals"] = c.execute("SELECT COUNT(*) FROM life_goals WHERE status='active'").fetchone()[0]
        for r in c.execute("SELECT title, domain_id, goal_type, target_val, current_val, unit, deadline FROM life_goals WHERE status='active' ORDER BY created_at DESC LIMIT 8"):
            out["goals"].append(dict(r))
        q = c.execute("SELECT COUNT(*) FROM life_quests").fetchone()[0]
        qp = c.execute("SELECT COUNT(*) FROM life_quests WHERE status='pending'").fetchone()[0]
        out["quests_total"] = q
        out["quests_pending"] = qp
        c.close()
    except Exception as e:
        out["error"] = str(e)[:120]
    return out


def build_twin():
    now = _now()
    t = _time_part(now)
    s = _schedule_part(now)
    f = _family_part(now)
    g = _goals_part()
    counts = {"일정_오늘": len(s.get("today") or []) + (1 if isinstance(t.get("work_today"), dict) else 0),
              "일정_지남": len(s.get("overdue") or []),
              "일정_앞으로": len(s.get("upcoming") or []),
              "가족_항목": f.get("family_items", 0),
              "목표_활성": g.get("active_goals", 0),
              "퀘스트_남음": g.get("quests_pending", 0)}
    return {"ok": True, "model": "personal_digital_twin", "version": 1,
            "generated_at": now.isoformat(timespec="seconds"),
            "privacy": "모든 자료는 이 서버 안에서만 읽는다(외부 전송 없음).",
            "time": t, "schedule": s, "family": f, "goals": g, "counts": counts}


if __name__ == "__main__":
    m = build_twin()
    print(json.dumps(m, ensure_ascii=False, indent=1))
