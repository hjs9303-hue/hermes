"""HERMES LIFE 1.0 - Personal Growth Engine

Deterministic engine for goals, quests, activity logs, experience points (XP),
and level management. Uses SQLite for durable storage without adding external services.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

LIFE_DB_PATH = Path(os.environ.get("HERMES_LIFE_DB_PATH", "/home/fred9303/.hermes/data/life.db"))

GROWTH_DOMAINS = [
    {"id": "workout", "name": "운동", "icon": "💪", "desc": "근력, 러닝, 체력"},
    {"id": "health", "name": "건강", "icon": "❤️", "desc": "체중, 수면, 식습관"},
    {"id": "wealth", "name": "자산", "icon": "💰", "desc": "저축, 투자, 자산관리"},
    {"id": "study", "name": "공부", "icon": "🎓", "desc": "전공, 자격증, 시험"},
    {"id": "knowledge", "name": "지식", "icon": "📚", "desc": "독서, 유튜브, 교재"},
    {"id": "selfdev", "name": "자기계발", "icon": "🧠", "desc": "습관, 새로운 기술"},
    {"id": "family", "name": "가족", "icon": "👨‍👩‍👧", "desc": "육아, 가족 활동"},
    {"id": "life", "name": "생활", "icon": "🏡", "desc": "일정, 취미, 프로젝트"},
]

GOAL_TYPES = {
    "num_decrease": "수치 감소형 (예: 체중 80kg → 70kg)",
    "num_increase": "수치 증가형 (예: 턱걸이 5개 → 20개)",
    "cumulative": "누적형 (예: 러닝 누적 1,000km)",
    "count": "횟수형 (예: 헬스장 100회 방문)",
    "time": "시간형 (예: 전공 공부 500시간)",
    "repeat": "반복형 (예: 매주 독서 3회)",
    "complete": "완료형 (예: 전기기사 자격증 취득)",
    "maintain": "유지형 (예: 생활 습관 유지)",
}

LEVEL_TITLES = [
    (1, 9, "초보 모험가", "🌱", "도전과 습관 형성"),
    (10, 24, "성장하는 모험가", "⚔️", "꾸준한 자기계발"),
    (25, 49, "숙련된 도전자", "🛡️", "장기간의 성장"),
    (50, 99, "인생의 개척자", "🔥", "여러 영역의 성취"),
    (100, 99999, "그랜드 마스터", "👑", "오랜 시간 쌓아온 노력"),
]

XP_PER_LEVEL = 500


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db():
    LIFE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(LIFE_DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn=None):
    close_after = False
    if conn is None:
        conn = get_db()
        close_after = True

    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS life_profile (
                id TEXT PRIMARY KEY,
                total_xp INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS life_goals (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                domain_id TEXT NOT NULL,
                goal_type TEXT NOT NULL,
                start_val REAL DEFAULT 0,
                target_val REAL DEFAULT 0,
                current_val REAL DEFAULT 0,
                unit TEXT DEFAULT '',
                deadline TEXT,
                reward_promise TEXT DEFAULT '',
                parent_goal_id TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS life_quests (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                domain_id TEXT NOT NULL,
                quest_type TEXT NOT NULL DEFAULT 'daily',
                target_count REAL DEFAULT 1,
                current_count REAL DEFAULT 0,
                unit TEXT DEFAULT '회',
                xp_reward INTEGER NOT NULL DEFAULT 30,
                shift_tag TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                goal_id TEXT,
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS life_activity_logs (
                id TEXT PRIMARY KEY,
                domain_id TEXT NOT NULL,
                activity_name TEXT NOT NULL,
                detail TEXT DEFAULT '',
                xp_earned INTEGER NOT NULL DEFAULT 0,
                quest_id TEXT,
                goal_id TEXT,
                created_at TEXT NOT NULL
            )
        """)

        # Ensure singleton profile
        cur = conn.execute("SELECT id FROM life_profile WHERE id = 'default'")
        if not cur.fetchone():
            now = _now_iso()
            conn.execute("INSERT INTO life_profile (id, total_xp, created_at, updated_at) VALUES ('default', 0, ?, ?)", (now, now))

    if close_after:
        conn.close()


def get_level_info(total_xp: int) -> dict:
    level = (total_xp // XP_PER_LEVEL) + 1
    xp_in_level = total_xp % XP_PER_LEVEL
    title = "초보 모험가"
    icon = "🌱"
    desc = "도전과 습관 형성"
    for start, end, t, ic, d in LEVEL_TITLES:
        if start <= level <= end:
            title = t
            icon = ic
            desc = d
            break
    progress_pct = round((xp_in_level / XP_PER_LEVEL) * 100, 1)
    return {
        "level": level,
        "title": title,
        "icon": icon,
        "desc": desc,
        "total_xp": total_xp,
        "xp_in_level": xp_in_level,
        "xp_needed": XP_PER_LEVEL,
        "progress_pct": progress_pct,
    }


def add_xp(conn, amount: int, domain_id: str, activity_name: str, detail: str = "", quest_id: str = None, goal_id: str = None) -> dict:
    now = _now_iso()
    with conn:
        conn.execute("UPDATE life_profile SET total_xp = total_xp + ?, updated_at = ? WHERE id = 'default'", (amount, now))
        log_id = str(uuid.uuid4())
        conn.execute("""
            INSERT INTO life_activity_logs (id, domain_id, activity_name, detail, xp_earned, quest_id, goal_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (log_id, domain_id, activity_name, detail, amount, quest_id, goal_id))
        cur = conn.execute("SELECT total_xp FROM life_profile WHERE id = 'default'")
        total = cur.fetchone()[0]
    return {"total_xp": total, "added": amount, "log_id": log_id, "level_info": get_level_info(total)}


def calculate_goal_progress(goal: dict) -> dict:
    g_type = goal["goal_type"]
    cur = float(goal["current_val"] or 0)
    tgt = float(goal["target_val"] or 0)
    start = float(goal["start_val"] or 0)
    
    pct = 0.0
    if g_type == "num_decrease":
        if start > tgt:
            pct = max(0.0, min(100.0, ((start - cur) / (start - tgt)) * 100.0))
        else:
            pct = 100.0 if cur <= tgt else 0.0
    elif g_type in ("num_increase", "cumulative", "count", "time", "repeat"):
        if tgt > start:
            pct = max(0.0, min(100.0, ((cur - start) / (tgt - start)) * 100.0))
        elif tgt > 0:
            pct = max(0.0, min(100.0, (cur / tgt) * 100.0))
        else:
            pct = 100.0 if cur >= tgt else 0.0
    elif g_type == "complete":
        pct = 100.0 if goal["status"] == "completed" else 0.0
    else: # maintain
        pct = 100.0 if cur >= 1 else 50.0

    rem = 0.0
    if g_type == "num_decrease":
        rem = max(0.0, cur - tgt)
    else:
        rem = max(0.0, tgt - cur)

    return {
        **goal,
        "progress_pct": round(pct, 1),
        "remaining": round(rem, 2),
    }


def list_growth_overview(conn) -> dict:
    cur = conn.execute("SELECT total_xp FROM life_profile WHERE id = 'default'")
    row = cur.fetchone()
    total_xp = row[0] if row else 0
    lvl = get_level_info(total_xp)

    # Count goals
    cur = conn.execute("SELECT COUNT(*) FROM life_goals WHERE status = 'active'")
    active_goals_count = cur.fetchone()[0]

    # Domain XP stats from activity logs
    cur = conn.execute("""
        SELECT domain_id, SUM(xp_earned) as domain_xp, COUNT(*) as activity_count
        FROM life_activity_logs
        GROUP BY domain_id
    """)
    domain_map = {r["domain_id"]: dict(r) for r in cur.fetchall()}

    domains_out = []
    for d in GROWTH_DOMAINS:
        stat = domain_map.get(d["id"], {"domain_xp": 0, "activity_count": 0})
        domains_out.append({
            **d,
            "xp": stat["domain_xp"] or 0,
            "activity_count": stat["activity_count"] or 0,
        })

    # Recent 5 activity logs
    cur = conn.execute("""
        SELECT * FROM life_activity_logs ORDER BY created_at DESC LIMIT 5
    """)
    recent_logs = [dict(r) for r in cur.fetchall()]

    return {
        "level_info": lvl,
        "active_goals_count": active_goals_count,
        "domains": domains_out,
        "recent_logs": recent_logs,
    }


def list_goals(conn) -> list[dict]:
    cur = conn.execute("SELECT * FROM life_goals ORDER BY created_at DESC")
    goals = [calculate_goal_progress(dict(r)) for r in cur.fetchall()]
    return goals


def create_goal(conn, payload: dict) -> dict:
    gid = str(uuid.uuid4())
    now = _now_iso()
    with conn:
        conn.execute("""
            INSERT INTO life_goals (
                id, title, domain_id, goal_type, start_val, target_val, current_val,
                unit, deadline, reward_promise, parent_goal_id, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
        """, (
            gid,
            str(payload.get("title", "")).strip(),
            str(payload.get("domain_id", "workout")),
            str(payload.get("goal_type", "num_increase")),
            float(payload.get("start_val", 0) or 0),
            float(payload.get("target_val", 0) or 0),
            float(payload.get("current_val", payload.get("start_val", 0)) or 0),
            str(payload.get("unit", "")).strip(),
            str(payload.get("deadline", "")).strip(),
            str(payload.get("reward_promise", "")).strip(),
            payload.get("parent_goal_id") or None,
            now,
            now,
        ))
    return {"id": gid, "message": "목표가 등록되었습니다."}


def update_goal_progress(conn, goal_id: str, new_val: float) -> dict:
    now = _now_iso()
    with conn:
        conn.execute("""
            UPDATE life_goals SET current_val = ?, updated_at = ? WHERE id = ?
        """, (new_val, now, goal_id))
        cur = conn.execute("SELECT * FROM life_goals WHERE id = ?", (goal_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError("해당 목표를 찾을 수 없습니다.")
        g = calculate_goal_progress(dict(row))
        if g["progress_pct"] >= 100.0 and g["status"] == "active":
            conn.execute("UPDATE life_goals SET status = 'completed', updated_at = ? WHERE id = ?", (now, goal_id))
            g["status"] = "completed"
            add_xp(conn, 200, g["domain_id"], f"목표 달성: {g['title']}", f"목표 수치 달성 ({new_val}{g['unit']})", goal_id=goal_id)
    return g


def list_quests(conn) -> list[dict]:
    cur = conn.execute("SELECT * FROM life_quests ORDER BY status ASC, created_at DESC")
    return [dict(r) for r in cur.fetchall()]


def create_quest(conn, payload: dict) -> dict:
    qid = str(uuid.uuid4())
    now = _now_iso()
    with conn:
        conn.execute("""
            INSERT INTO life_quests (
                id, title, domain_id, quest_type, target_count, current_count, unit,
                xp_reward, shift_tag, status, goal_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """, (
            qid,
            str(payload.get("title", "")).strip(),
            str(payload.get("domain_id", "workout")),
            str(payload.get("quest_type", "daily")),
            float(payload.get("target_count", 1) or 1),
            float(payload.get("current_count", 0) or 0),
            str(payload.get("unit", "회")),
            int(payload.get("xp_reward", 30) or 30),
            str(payload.get("shift_tag", "")),
            payload.get("goal_id") or None,
            now,
        ))
    return {"id": qid, "message": "퀘스트가 등록되었습니다."}


def complete_quest(conn, quest_id: str) -> dict:
    now = _now_iso()
    with conn:
        cur = conn.execute("SELECT * FROM life_quests WHERE id = ?", (quest_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError("해당 퀘스트를 찾을 수 없습니다.")
        q = dict(row)
        if q["status"] == "completed":
            return {"message": "이미 완료된 퀘스트입니다.", "quest": q}

        conn.execute("""
            UPDATE life_quests SET status = 'completed', current_count = target_count, completed_at = ? WHERE id = ?
        """, (now, quest_id))

        xp_res = add_xp(
            conn,
            amount=q["xp_reward"],
            domain_id=q["domain_id"],
            activity_name=f"퀘스트 완료: {q['title']}",
            detail=f"{q['quest_type']} 퀘스트 달성 ({q['target_count']}{q['unit']})",
            quest_id=quest_id,
            goal_id=q.get("goal_id"),
        )
    return {"message": "퀘스트 완료 및 경험치가 지급되었습니다.", "xp_result": xp_res}


def list_activity_logs(conn, limit: int = 50) -> list[dict]:
    cur = conn.execute("SELECT * FROM life_activity_logs ORDER BY created_at DESC LIMIT ?", (limit,))
    return [dict(r) for r in cur.fetchall()]


def seed_default_quests_if_empty(conn):
    cur = conn.execute("SELECT COUNT(*) FROM life_quests")
    if cur.fetchone()[0] == 0:
        samples = [
            {"title": "계획한 근력 운동 수행", "domain_id": "workout", "quest_type": "daily", "target_count": 1, "unit": "회", "xp_reward": 30, "shift_tag": "주간1일차/휴일"},
            {"title": "책 20페이지 읽기", "domain_id": "knowledge", "quest_type": "daily", "target_count": 20, "unit": "쪽", "xp_reward": 20, "shift_tag": "주간2일차/독서"},
            {"title": "전공 공부 60분", "domain_id": "study", "quest_type": "daily", "target_count": 60, "unit": "분", "xp_reward": 30, "shift_tag": "주간/휴일"},
            {"title": "러닝 3회 완주", "domain_id": "workout", "quest_type": "weekly", "target_count": 3, "unit": "회", "xp_reward": 100, "shift_tag": "주간"},
            {"title": "계획한 회복 일정 준수 (충분한 수면)", "domain_id": "health", "quest_type": "daily", "target_count": 1, "unit": "회", "xp_reward": 20, "shift_tag": "비번/야간"},
        ]
        for s in samples:
            create_quest(conn, s)
