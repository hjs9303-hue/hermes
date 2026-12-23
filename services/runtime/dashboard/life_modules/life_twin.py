"""생활앱 모듈 — 개인 디지털 트윈 (261217-OS03).

시간·일정·가족·목표를 하나의 모델로 묶어 한 카드에 보여준다.
- 시간: data/shift_morning.json (오늘 근무)
- 일정·가족: dashboard/life_items.db (생활앱 DB06 의 life_items 표)
- 목표: ~/.hermes/data/life.db (life_goals · life_quests · life_profile)
모든 자료는 서버 안에서만 읽는다. 자료가 없으면 '없음'으로 적는다.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import _base as B

META = {"id": "life_twin", "title": "개인 디지털 트윈", "icon": "🧭", "order": 40,
        "desc": "시간·일정·가족·목표를 한 모델로"}

LIFE_ITEMS_DB = B.DASH / "life_items.db"
LIFE_DB = Path("/home/fred9303/.hermes/data/life.db")
SHIFT_JSON = B.DASH / "data" / "shift_morning.json"
OFFICE = "gwangan"


def _shift_today():
    d = B.read_json(SHIFT_JSON, None)[0]
    if not isinstance(d, (dict, list)):
        if isinstance(d, list):
            d = d[0] if d else None
    return d


def _items():
    try:
        c = sqlite3.connect("file:%s?mode=ro" % str(LIFE_ITEMS_DB), uri=True, timeout=15)
        c.row_factory = sqlite3.Row
        rows = [dict(r) for r in c.execute("SELECT * FROM life_items")]
        c.close()
        return rows
    except Exception:
        return []


def _goals():
    out = {"total_xp": 0, "active_goals": 0, "quests_pending": 0, "quests_total": 0, "error": ""}
    try:
        c = sqlite3.connect("file:%s?mode=ro" % str(LIFE_DB), uri=True, timeout=15)
        c.row_factory = sqlite3.Row
        r = c.execute("SELECT total_xp FROM life_profile LIMIT 1").fetchone()
        out["total_xp"] = int(r["total_xp"]) if r else 0
        out["active_goals"] = c.execute("SELECT COUNT(*) FROM life_goals WHERE status='active'").fetchone()[0]
        out["quests_total"] = c.execute("SELECT COUNT(*) FROM life_quests").fetchone()[0]
        out["quests_pending"] = c.execute("SELECT COUNT(*) FROM life_quests WHERE status='pending'").fetchone()[0]
        c.close()
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:100]
    return out


def collect():
    now = B.now()
    today = now.strftime("%Y-%m-%d")

    # 시간 — 오늘 근무
    sh = _shift_today()
    work_txt = "근무표 없음"
    work_state = "unknown"
    if isinstance(sh, dict):
        off = (sh.get("offices") or {}).get(OFFICE) or {}
        t = off.get("today") or {}
        if str(t.get("date") or "")[:10] != today:
            t = (off.get("days") or {}).get(today) or {}
        if t:
            work_txt = "%s · %s" % (t.get("date") or today, t.get("label") or t.get("text") or t.get("type") or "")
            work_state = "ok"
        nx = off.get("next_work") or {}
        if nx:
            work_txt += " / 다음 " + str(nx.get("date") or "") + " " + str(nx.get("label") or "")

    # 일정·가족 — 생활앱 DB06
    items = _items()
    dated = [it for it in items if str(it.get("date") or "").strip() and not it.get("done")]
    dated.sort(key=lambda it: str(it.get("date")))
    overdue = [it for it in dated if str(it.get("date")) < today]
    today_items = [it for it in dated if str(it.get("date")) == today]
    upcoming = [it for it in dated if str(it.get("date")) > today]
    fam = [it for it in items if str(it.get("tab") or "") == "family"]

    g = _goals()

    facts = [
        B.fact("지금", now.strftime("%m-%d %H:%M") + " · " + "월화수목금토일"[now.weekday()], "ok"),
        B.fact("오늘 근무", work_txt, work_state),
        B.fact("일정 (오늘/지남/앞으로)", "%d / %d / %d" % (len(today_items), len(overdue), len(upcoming)),
               "ok" if (today_items or upcoming) else ("warn" if overdue else "unknown"),
               "생활앱 DB06 life_items %d건" % len(items)),
        B.fact("가족 항목", "%d건" % len(fam), "ok" if fam else "unknown"),
        B.fact("목표", "활성 %d · 퀘스트 남음 %d/%d · XP %d" % (
            g["active_goals"], g["quests_pending"], g["quests_total"], g["total_xp"]),
            "ok" if g["active_goals"] else "unknown"),
    ]

    rows = []
    if overdue:
        rows.append(B.item("지난 일정 %d건: %s" % (len(overdue), ", ".join(str(it.get("title")) for it in overdue[:3])), "warn"))
    if today_items:
        rows.append(B.item("오늘 일정 %d건: %s" % (len(today_items), ", ".join(str(it.get("title")) for it in today_items[:3])), "ok"))
    if upcoming:
        rows.append(B.item("앞으로: %s" % ", ".join("%s(%s)" % (it.get("title"), it.get("date")) for it in upcoming[:3]), ""))
    if not items:
        rows.append(B.item("생활앱에 저장된 일정·집안 항목이 아직 0건이에요 — 생활앱 탭에서 하나 저장하면 여기 채워져요.", "unknown", "life_items.db 0행"))
    if not g["active_goals"]:
        rows.append(B.item("활성 목표가 아직 없어요 — life.db life_goals 0건(퀘스트 %d건은 기본 시드)." % g["quests_total"], "unknown"))
    rows.append(B.item("생활앱 DB06(life_items.db) · life.db(목표) · 교번 근무표를 한 모델로 읽었어요. 외부 전송 없음.", "", "개인정보 서버 밖으로 안 나감"))

    return B.result(
        "ok" if (work_state == "ok" or items) else "unknown",
        "오늘 %s · 일정 오늘 %d · 목표 활성 %d" % (
            ("휴무" if work_state == "ok" and "휴" in work_txt else ("근무" if work_state == "ok" else "근무표 없음")),
            len(today_items), g["active_goals"]),
        facts=facts, items=rows,
        links=[B.link("생활앱 열기", "/life-app")],
        note="자료: shift_morning.json(오늘 근무) · life_items.db(일정·가족, %d행) · life.db(목표·퀘스트). 모두 서버 안 로컬 읽기." % len(items),
        source="life_items.db · life.db · shift_morning.json",
        data_at=B.iso(now))
