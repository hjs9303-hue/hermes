"""Hermes Life RPG Engine & Domain Service.

Connects workouts, reading, investment, and shift routines into a gamified
growth framework, supporting PostgreSQL (operational 5434) and SQLite (fallback).
"""
from __future__ import annotations

import json
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional, Tuple

SHIFT_CYCLE = ["주간", "주간", "야간", "비번", "휴무", "휴무"]
DEFAULT_ANCHOR_DATE = date(2026, 11, 1)
KST = ZoneInfo("Asia/Seoul")
GOAL_TRACKING_SOURCES = {
    "manual": "직접 입력",
    "body_weight": "건강 탭 자동 연동",
    "running_distance": "러닝 기록 자동 연동",
    "exercise_squat": "근력운동 자동 연동 · 스쿼트",
    "exercise_bench_press": "근력운동 자동 연동 · 벤치프레스",
    "exercise_deadlift": "근력운동 자동 연동 · 데드리프트",
    "exercise_pull_up": "근력운동 자동 연동 · 턱걸이",
}


def _today_kst() -> date:
    """All daily quests and goals follow the user's Korean calendar day."""
    return datetime.now(KST).date()


def _execute(conn, sql: str, params: tuple = ()):
    cur = conn.cursor()
    # If postgresql (psycopg2), convert ? to %s
    if hasattr(conn, "info") or "psycopg2" in str(type(conn)):
        sql = sql.replace("?", "%s")
    cur.execute(sql, params)
    return cur


def init_rpg_schema(conn):
    """Creates tables for Life RPG if they don't exist."""
    cur = conn.cursor()
    is_pg = hasattr(conn, "info") or "psycopg2" in str(type(conn))
    
    serial_pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    real_type = "DOUBLE PRECISION" if is_pg else "REAL"

    # 1. User Profile & State
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS rpg_profile (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        title TEXT NOT NULL DEFAULT '모험의 시작',
        level INTEGER NOT NULL DEFAULT 1,
        current_xp INTEGER NOT NULL DEFAULT 0,
        next_xp INTEGER NOT NULL DEFAULT 100,
        coins INTEGER NOT NULL DEFAULT 0,
        anchor_date TEXT NOT NULL DEFAULT '2026-11-01',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """)

    # 2. Goals (단기, 중기, 장기 인생 목표)
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS rpg_goals (
        id {serial_pk},
        category TEXT NOT NULL,
        title TEXT NOT NULL,
        start_val {real_type} NOT NULL,
        current_val {real_type} NOT NULL,
        target_val {real_type} NOT NULL,
        unit TEXT NOT NULL,
        start_date TEXT NOT NULL,
        target_date TEXT,
        status TEXT NOT NULL DEFAULT 'active',
        reward_coins INTEGER NOT NULL DEFAULT 100,
        reward_xp INTEGER NOT NULL DEFAULT 200,
        updated_at TEXT NOT NULL
    );
    """)

    # 3. Daily Quests
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS rpg_quests (
        id {serial_pk},
        quest_date TEXT NOT NULL,
        shift_type TEXT NOT NULL,
        title TEXT NOT NULL,
        xp_reward INTEGER NOT NULL,
        coin_reward INTEGER NOT NULL DEFAULT 10,
        is_completed INTEGER NOT NULL DEFAULT 0,
        category TEXT NOT NULL,
        auto_linked_metric TEXT,
        completed_at TEXT,
        current_count INTEGER DEFAULT 0,
        target_count INTEGER DEFAULT 1
    );
    """)

    # 4. Achievements & Titles
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS rpg_achievements (
        id {serial_pk},
        badge_key TEXT UNIQUE NOT NULL,
        icon TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        achieved_at TEXT,
        is_unlocked INTEGER NOT NULL DEFAULT 0
    );
    """)

    # 5. Reward Shop Items
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS rpg_shop_items (
        id {serial_pk},
        name TEXT NOT NULL,
        cost_coins INTEGER NOT NULL,
        icon_url TEXT,
        is_available INTEGER NOT NULL DEFAULT 1
    );
    """)

    # 6. Shop Purchase History
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS rpg_purchase_history (
        id {serial_pk},
        item_id INTEGER NOT NULL,
        item_name TEXT NOT NULL,
        cost_coins INTEGER NOT NULL,
        purchased_at TEXT NOT NULL,
        is_used INTEGER NOT NULL DEFAULT 0,
        used_at TEXT
    );
    """)

    # 7. Growth Snapshots
    cur.execute(f"""
    CREATE TABLE IF NOT EXISTS rpg_growth_snapshots (
        id {serial_pk},
        snapshot_date TEXT UNIQUE NOT NULL,
        weight {real_type},
        pullup_reps INTEGER,
        running_5k_mins {real_type},
        monthly_study_hours {real_type},
        invest_principal_krw {real_type},
        cumulative_books INTEGER,
        level INTEGER,
        total_xp INTEGER
    );
    """)
    conn.commit()

    # Seed initial profile if empty
    cur.execute("SELECT COUNT(*) FROM rpg_profile WHERE id = 1")
    if cur.fetchone()[0] == 0:
        now_str = datetime.now(timezone.utc).isoformat()
        _execute(conn, """
        INSERT INTO rpg_profile (id, title, level, current_xp, next_xp, coins, anchor_date, created_at, updated_at)
        VALUES (1, '모험의 시작', 1, 0, 100, 0, '2026-11-01', ?, ?)
        """, (now_str, now_str))

    # Seed standard achievements if empty
    cur.execute("SELECT COUNT(*) FROM rpg_achievements")
    if cur.fetchone()[0] == 0:
        achievements = [
            ("streak_7", "🔥", "꾸준함의 시작", "7일간 목표 수행", None, 0),
            ("run_10k", "🏃", "러닝 입문자", "누적 10km 달성", None, 0),
            ("book_10", "📚", "지식 탐험가", "독서 10권 완독", None, 0),
            ("workout_100", "🏋️", "강철의 의지", "헬스 100회 수행", None, 0),
            ("invest_12m", "💎", "장기 투자자", "12개월 적립 지속", None, 0),
            ("goal_30", "👑", "성장의 달인", "목표 30개 달성", None, 0),
            ("pullup_20", "💪", "한계 돌파", "턱걸이 20개 달성", None, 0),
            ("half_marathon", "🏅", "마라톤 도전자", "하프마라톤 완주", None, 0),
            ("record_1000", "⏳", "복리의 힘", "1,000일 연속 기록", None, 0),
        ]
        for a in achievements:
            _execute(conn, """
            INSERT INTO rpg_achievements (badge_key, icon, title, description, achieved_at, is_unlocked)
            VALUES (?, ?, ?, ?, ?, ?)
            """, a)

    # Seed default shop items if empty
    cur.execute("SELECT COUNT(*) FROM rpg_shop_items")
    if cur.fetchone()[0] == 0:
        shop_items = [
            ("시원한 물 또는 따뜻한 차 한 잔 즐기기", 5, "/static/rewards/tea.png", 1),
            ("좋아하는 음악 1곡 온전히 감상하기", 5, "/static/rewards/song.png", 1),
            ("눈 감고 5분간 온전한 명상과 휴식", 10, "/static/rewards/rest5.png", 1),
            ("기분 전환용 가벼운 바깥 공기 5분 쐬기", 10, "/static/rewards/fresh_air.png", 1),
            ("스트레칭 후 좋아하는 음료 한 잔", 15, "/static/rewards/drink.png", 1),
            ("죄책감 없이 유튜브 10분 자유 시청", 15, "/static/rewards/youtube.png", 1),
            ("웹툰 또는 읽고 싶던 글 1편 보기", 20, "/static/rewards/webtoon.png", 1),
            ("따뜻한 물로 편안한 샤워 10분 즐기기", 25, "/static/rewards/shower.png", 1),
            ("편의점 좋아하는 간식/초콜릿 하나", 40, "/static/rewards/snack.png", 1),
            ("퇴근 후 좋아하는 음악 들으며 멍때리기 20분", 50, "/static/rewards/music.png", 1),
            ("원하는 게임 한 판 자유롭게 플레이", 70, "/static/rewards/game_short.png", 1),
            ("카페에서 좋아하는 아메리카노 마시기", 90, "/static/rewards/coffee.png", 1),
            ("휴일 넷플릭스/영화 1편 마음 편히 감상", 150, "/static/rewards/movie.png", 1),
            ("주말 맛있는 치팅 밀(특식) 먹기", 300, "/static/rewards/meal.png", 1),
            ("갖고 싶었던 실용서/전자책 1권 구매", 500, "/static/rewards/book.png", 1),
        ]
        for s in shop_items:
            _execute(conn, """
            INSERT INTO rpg_shop_items (name, cost_coins, icon_url, is_available)
            VALUES (?, ?, ?, ?)
            """, s)

    # Seed default goals if empty
    cur.execute("SELECT COUNT(*) FROM rpg_goals")
    if cur.fetchone()[0] == 0:
        now_str = _today_kst().isoformat()
        goals = [
            ("health", "목표 체중 70kg 달성", 80.0, 74.0, 70.0, "kg", "2026-08-01", "2026-12-31", "active", 500, 1000, now_str),
            ("health", "턱걸이 15개 달성", 5.0, 10.0, 15.0, "개", "2026-08-01", "2026-12-31", "active", 300, 600, now_str),
            ("health", "누적 러닝 100km", 0.0, 67.5, 100.0, "km", "2026-09-01", "2026-12-31", "active", 400, 800, now_str),
            ("study", "전기일반 기본서 완독", 0.0, 4.0, 7.0, "단원", "2026-10-01", "2026-12-31", "active", 350, 700, now_str),
            ("invest", "누적 투자 원금 1억원", 0.0, 3800.0, 10000.0, "만원", "2025-01-01", "2027-12-31", "active", 1000, 2000, now_str),
            ("book", "올해 독서 30권", 0.0, 21.0, 30.0, "권", "2026-01-01", "2026-12-31", "active", 500, 1000, now_str),
        ]
        for g in goals:
            _execute(conn, """
            INSERT INTO rpg_goals (category, title, start_val, current_val, target_val, unit, start_date, target_date, status, reward_coins, reward_xp, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, g)

    conn.commit()


def calculate_shift_for_date(target_date: date, anchor_date: Optional[date] = None) -> str:
    """Calculates 주주야비휴휴 shift for a given date."""
    if anchor_date is None:
        anchor_date = DEFAULT_ANCHOR_DATE
    diff_days = (target_date - anchor_date).days
    idx = diff_days % len(SHIFT_CYCLE)
    return SHIFT_CYCLE[idx]


def generate_daily_quests(target_date: date, shift: str) -> List[Dict[str, Any]]:
    """Generates quests tailored to shift cycle."""
    quests = []
    date_str = target_date.isoformat()
    
    quests.append({
        "quest_date": date_str, "shift_type": shift, "title": "투자 브리핑 읽기",
        "xp_reward": 10, "coin_reward": 5, "category": "invest", "auto_linked_metric": "briefing"
    })
    
    if shift == "야간":
        quests.extend([
            {"quest_date": date_str, "shift_type": shift, "title": "출근 전 충분한 낮잠 및 휴식", "xp_reward": 30, "coin_reward": 15, "category": "recovery", "auto_linked_metric": "sleep"},
            {"quest_date": date_str, "shift_type": shift, "title": "야간 근무 중 무자극 수분 섭취", "xp_reward": 20, "coin_reward": 10, "category": "recovery", "auto_linked_metric": "hydration"},
            {"quest_date": date_str, "shift_type": shift, "title": "가벼운 스트레칭 15분", "xp_reward": 20, "coin_reward": 10, "category": "workout", "auto_linked_metric": "stretch"},
            {"quest_date": date_str, "shift_type": shift, "title": "독서 10페이지", "xp_reward": 15, "coin_reward": 10, "category": "book", "auto_linked_metric": "reading"},
        ])
    elif shift == "비번":
        quests.extend([
            {"quest_date": date_str, "shift_type": shift, "title": "퇴근 후 숙면 및 완전 회복", "xp_reward": 40, "coin_reward": 20, "category": "recovery", "auto_linked_metric": "sleep"},
            {"quest_date": date_str, "shift_type": shift, "title": "산책 또는 가벼운 러닝 20분", "xp_reward": 30, "coin_reward": 15, "category": "workout", "auto_linked_metric": "running"},
            {"quest_date": date_str, "shift_type": shift, "title": "계획한 식사 습관 지키기", "xp_reward": 20, "coin_reward": 10, "category": "health", "auto_linked_metric": "diet"},
            {"quest_date": date_str, "shift_type": shift, "title": "전공 공부 30분", "xp_reward": 20, "coin_reward": 10, "category": "study", "auto_linked_metric": "study"},
        ])
    elif shift == "휴무":
        quests.extend([
            {"quest_date": date_str, "shift_type": shift, "title": "헬스 메인 프로그램 수행 (5x5/턱걸이)", "xp_reward": 50, "coin_reward": 25, "category": "workout", "auto_linked_metric": "workout"},
            {"quest_date": date_str, "shift_type": shift, "title": "러닝 30분", "xp_reward": 30, "coin_reward": 15, "category": "workout", "auto_linked_metric": "running"},
            {"quest_date": date_str, "shift_type": shift, "title": "전공 공부 1시간 이상", "xp_reward": 40, "coin_reward": 20, "category": "study", "auto_linked_metric": "study"},
            {"quest_date": date_str, "shift_type": shift, "title": "독서 20페이지", "xp_reward": 20, "coin_reward": 10, "category": "book", "auto_linked_metric": "reading"},
            {"quest_date": date_str, "shift_type": shift, "title": "계획한 식사 습관 지키기", "xp_reward": 20, "coin_reward": 10, "category": "health", "auto_linked_metric": "diet"},
        ])
    else:  # 주간
        quests.extend([
            {"quest_date": date_str, "shift_type": shift, "title": "퇴근 후 헬스 루틴 수행", "xp_reward": 40, "coin_reward": 20, "category": "workout", "auto_linked_metric": "workout"},
            {"quest_date": date_str, "shift_type": shift, "title": "전공 공부 45분", "xp_reward": 30, "coin_reward": 15, "category": "study", "auto_linked_metric": "study"},
            {"quest_date": date_str, "shift_type": shift, "title": "독서 15페이지", "xp_reward": 20, "coin_reward": 10, "category": "book", "auto_linked_metric": "reading"},
            {"quest_date": date_str, "shift_type": shift, "title": "충분한 수면과 휴식", "xp_reward": 20, "coin_reward": 10, "category": "recovery", "auto_linked_metric": "sleep"},
        ])
    return quests


def get_or_create_daily_quests(conn, target_date: date) -> List[Dict[str, Any]]:
    date_str = target_date.isoformat()
    cur = _execute(conn, "SELECT id, quest_date, shift_type, title, xp_reward, coin_reward, is_completed, category, auto_linked_metric, completed_at, current_count, target_count FROM rpg_quests WHERE quest_date = ?", (date_str,))
    rows = cur.fetchall()
    cols = ["id", "quest_date", "shift_type", "title", "xp_reward", "coin_reward", "is_completed", "category", "auto_linked_metric", "completed_at", "current_count", "target_count"]
    if rows:
        return [dict(zip(cols, r)) for r in rows]

    shift = calculate_shift_for_date(target_date)
    new_quests = generate_daily_quests(target_date, shift)
    for q in new_quests:
        _execute(conn, """
        INSERT INTO rpg_quests (quest_date, shift_type, title, xp_reward, coin_reward, is_completed, category, auto_linked_metric, current_count, target_count)
        VALUES (?, ?, ?, ?, ?, 0, ?, ?, 0, 1)
        """, (q["quest_date"], q["shift_type"], q["title"], q["xp_reward"], q["coin_reward"], q["category"], q.get("auto_linked_metric")))
    conn.commit()

    cur = _execute(conn, "SELECT id, quest_date, shift_type, title, xp_reward, coin_reward, is_completed, category, auto_linked_metric, completed_at, current_count, target_count FROM rpg_quests WHERE quest_date = ?", (date_str,))
    rows = cur.fetchall()
    return [dict(zip(cols, r)) for r in rows]


def _get_total_xp(level: int, current_xp: int) -> int:
    """Calculates total lifetime XP based on level and current level XP."""
    total = 0
    nx = 100
    for _ in range(1, max(1, level)):
        total += nx
        nx = int(nx * 1.15)
    return total + max(0, current_xp)


def _calc_level_from_total_xp(total_xp: int):
    """Calculates level, current_xp in level, and next_xp threshold from total XP."""
    level = 1
    next_xp = 100
    cur_xp = max(0, total_xp)
    while cur_xp >= next_xp:
        cur_xp -= next_xp
        level += 1
        next_xp = int(next_xp * 1.15)
    return level, cur_xp, next_xp


def complete_quest(conn, quest_id: int) -> Dict[str, Any]:
    cur = _execute(conn, "SELECT id, xp_reward, coin_reward, is_completed, title, current_count, target_count FROM rpg_quests WHERE id = ?", (quest_id,))
    row = cur.fetchone()
    if not row:
        return {"status": "error", "message": "Quest not found"}
    if row[3] == 1:
        return {"status": "already_completed", "message": "Quest already completed"}

    xp_reward, coin_reward = row[1], row[2]
    target_count = row[6] or 1
    now_str = datetime.now(timezone.utc).isoformat()

    cur = _execute(conn, "UPDATE rpg_quests SET is_completed = 1, current_count = ?, completed_at = ? WHERE id = ? AND is_completed = 0", (target_count, now_str, quest_id))
    if cur.rowcount != 1:
        conn.commit()
        return {"status": "already_completed", "message": "Quest already completed"}

    cur = _execute(conn, "SELECT level, current_xp, next_xp, coins FROM rpg_profile WHERE id = 1")
    prof = cur.fetchone()
    level, cur_xp, next_xp, coins = prof[0], prof[1], prof[2], prof[3]

    cur_xp += xp_reward
    coins += coin_reward

    leveled_up = False
    while cur_xp >= next_xp:
        cur_xp -= next_xp
        level += 1
        next_xp = int(next_xp * 1.15)
        leveled_up = True

    _execute(conn, """
    UPDATE rpg_profile
    SET level = ?, current_xp = ?, next_xp = ?, coins = ?, updated_at = ?
    WHERE id = 1
    """, (level, cur_xp, next_xp, coins, now_str))

    conn.commit()
    return {
        "status": "success",
        "xp_gained": xp_reward,
        "coins_gained": coin_reward,
        "level": level,
        "current_xp": cur_xp,
        "next_xp": next_xp,
        "coins": coins,
        "leveled_up": leveled_up,
        "is_completed": True,
        "current_count": target_count,
        "target_count": target_count
    }


def uncomplete_quest(conn, quest_id: int) -> Dict[str, Any]:
    """Cancels a completed quest and rolls back granted XP and coins."""
    cur = _execute(conn, "SELECT id, xp_reward, coin_reward, is_completed, title, current_count, target_count FROM rpg_quests WHERE id = ?", (quest_id,))
    row = cur.fetchone()
    if not row:
        return {"status": "error", "message": "Quest not found"}
    if row[3] == 0:
        return {"status": "not_completed", "message": "Quest is not completed"}

    xp_reward, coin_reward = row[1], row[2]
    now_str = datetime.now(timezone.utc).isoformat()

    cur = _execute(conn, "UPDATE rpg_quests SET is_completed = 0, current_count = 0, completed_at = NULL WHERE id = ? AND is_completed = 1", (quest_id,))
    if cur.rowcount != 1:
        conn.commit()
        return {"status": "not_completed", "message": "Quest is not completed"}

    cur = _execute(conn, "SELECT level, current_xp, next_xp, coins FROM rpg_profile WHERE id = 1")
    prof = cur.fetchone()
    level, cur_xp, next_xp, coins = prof[0], prof[1], prof[2], prof[3]

    total_xp = _get_total_xp(level, cur_xp)
    new_total_xp = max(0, total_xp - xp_reward)
    new_level, new_cur_xp, new_next_xp = _calc_level_from_total_xp(new_total_xp)
    new_coins = max(0, coins - coin_reward)

    _execute(conn, """
    UPDATE rpg_profile
    SET level = ?, current_xp = ?, next_xp = ?, coins = ?, updated_at = ?
    WHERE id = 1
    """, (new_level, new_cur_xp, new_next_xp, new_coins, now_str))

    conn.commit()
    return {
        "status": "success",
        "xp_lost": xp_reward,
        "coins_lost": coin_reward,
        "level": new_level,
        "current_xp": new_cur_xp,
        "next_xp": new_next_xp,
        "coins": new_coins,
        "leveled_down": new_level < level,
        "is_completed": False,
        "current_count": 0,
        "target_count": row[6] or 1
    }


def step_quest_progress(conn, quest_id: int, step: int = 1) -> Dict[str, Any]:
    """Steps progress for a multi-step quest (e.g. weekly 3-time run or 5-hour study)."""
    cur = _execute(conn, "SELECT id, xp_reward, coin_reward, is_completed, title, current_count, target_count FROM rpg_quests WHERE id = ?", (quest_id,))
    row = cur.fetchone()
    if not row:
        return {"status": "error", "message": "Quest not found"}
    if row[3] == 1:
        return {"status": "already_completed", "message": "Quest already completed"}

    xp_reward, coin_reward = row[1], row[2]
    current_cnt = (row[5] or 0) + step
    target_cnt = max(1, row[6] or 1)
    if current_cnt < 0:
        current_cnt = 0

    now_str = datetime.now(timezone.utc).isoformat()
    if current_cnt >= target_cnt:
        current_cnt = target_cnt
        cur = _execute(conn, "UPDATE rpg_quests SET is_completed = 1, current_count = ?, completed_at = ? WHERE id = ? AND is_completed = 0", (current_cnt, now_str, quest_id))
        if cur.rowcount != 1:
            conn.commit()
            return {"status": "already_completed", "message": "Quest already completed"}
        
        # Credit profile
        cur = _execute(conn, "SELECT level, current_xp, next_xp, coins FROM rpg_profile WHERE id = 1")
        prof = cur.fetchone()
        level, cur_xp, next_xp, coins = prof[0], prof[1], prof[2], prof[3]
        cur_xp += xp_reward
        coins += coin_reward
        leveled_up = False
        while cur_xp >= next_xp:
            cur_xp -= next_xp
            level += 1
            next_xp = int(next_xp * 1.15)
            leveled_up = True
        
        _execute(conn, """
        UPDATE rpg_profile
        SET level = ?, current_xp = ?, next_xp = ?, coins = ?, updated_at = ?
        WHERE id = 1
        """, (level, cur_xp, next_xp, coins, now_str))
        conn.commit()
        return {
            "status": "success",
            "is_completed": True,
            "current_count": current_cnt,
            "target_count": target_cnt,
            "xp_gained": xp_reward,
            "coins_gained": coin_reward,
            "level": level,
            "current_xp": cur_xp,
            "next_xp": next_xp,
            "coins": coins,
            "leveled_up": leveled_up
        }
    else:
        _execute(conn, "UPDATE rpg_quests SET current_count = ? WHERE id = ?", (current_cnt, quest_id))
        conn.commit()
        return {
            "status": "progress_updated",
            "is_completed": False,
            "current_count": current_cnt,
            "target_count": target_cnt,
            "xp_gained": 0,
            "coins_gained": 0
        }


def add_profile_rewards(conn, xp_gain: int, coins_gain: int) -> Dict[str, Any]:
    """Credits XP and coins to user profile and handles leveling up."""
    cur = _execute(conn, "SELECT level, current_xp, next_xp, coins FROM rpg_profile WHERE id = 1")
    prof = cur.fetchone()
    level, cur_xp, next_xp, coins = (prof[0], prof[1], prof[2], prof[3]) if prof else (1, 0, 1000, 0)

    cur_xp += xp_gain
    coins += coins_gain
    now_str = datetime.now(timezone.utc).isoformat()

    leveled_up = False
    while cur_xp >= next_xp:
        cur_xp -= next_xp
        level += 1
        next_xp = int(next_xp * 1.15)
        leveled_up = True

    _execute(conn, """
    UPDATE rpg_profile
    SET level = ?, current_xp = ?, next_xp = ?, coins = ?, updated_at = ?
    WHERE id = 1
    """, (level, cur_xp, next_xp, coins, now_str))

    conn.commit()
    return {
        "status": "success",
        "xp_gained": xp_gain,
        "coins_gained": coins_gain,
        "level": level,
        "current_xp": cur_xp,
        "next_xp": next_xp,
        "coins": coins,
        "leveled_up": leveled_up
    }


def purchase_shop_item(conn, item_id: int) -> Dict[str, Any]:
    cur = _execute(conn, "SELECT id, name, cost_coins, is_available FROM rpg_shop_items WHERE id = ?", (item_id,))
    item = cur.fetchone()
    if not item or not item[3]:
        return {"status": "error", "message": "아이템이 존재하지 않거나 품절입니다"}

    item_name, cost = item[1], item[2]

    cur = _execute(conn, "SELECT coins FROM rpg_profile WHERE id = 1")
    coins = cur.fetchone()[0]
    if coins < cost:
        return {"status": "error", "message": "마일리지가 부족합니다"}

    now_str = datetime.now(timezone.utc).isoformat()
    _execute(conn, "UPDATE rpg_profile SET coins = coins - ?, updated_at = ? WHERE id = 1", (cost, now_str))
    _execute(conn, """
    INSERT INTO rpg_purchase_history (item_id, item_name, cost_coins, purchased_at, is_used)
    VALUES (?, ?, ?, ?, 0)
    """, (item_id, item_name, cost, now_str))

    conn.commit()
    return {"status": "success", "item_name": item_name, "remaining_coins": coins - cost}


def use_inventory_coupon(conn, purchase_id: int) -> Dict[str, Any]:
    """Marks a purchased coupon/reward item as used."""
    cur = _execute(conn, "SELECT id, item_name, is_used FROM rpg_purchase_history WHERE id = ?", (purchase_id,))
    row = cur.fetchone()
    if not row:
        return {"status": "error", "message": "쿠폰을 찾을 수 없습니다."}
    if row[2] == 1:
        return {"status": "error", "message": "이미 사용 완료된 쿠폰입니다."}

    now_str = datetime.now(timezone.utc).isoformat()
    _execute(conn, "UPDATE rpg_purchase_history SET is_used = 1, used_at = ? WHERE id = ?", (now_str, purchase_id))
    conn.commit()
    return {"status": "success", "item_name": row[1], "message": f"'{row[1]}' 쿠폰을 사용했습니다."}


def unuse_inventory_coupon(conn, purchase_id: int) -> Dict[str, Any]:
    """Cancels using a purchased coupon and marks it available again."""
    cur = _execute(conn, "SELECT id, item_name, is_used FROM rpg_purchase_history WHERE id = ?", (purchase_id,))
    row = cur.fetchone()
    if not row:
        return {"status": "error", "message": "쿠폰을 찾을 수 없습니다."}
    if row[2] == 0:
        return {"status": "error", "message": "아직 사용하지 않은 쿠폰입니다."}

    _execute(conn, "UPDATE rpg_purchase_history SET is_used = 0, used_at = NULL WHERE id = ?", (purchase_id,))
    conn.commit()
    return {"status": "success", "item_name": row[1], "message": f"'{row[1]}' 쿠폰 사용을 취소했습니다."}


def get_rpg_dashboard_data(conn, target_date: Optional[date] = None) -> Dict[str, Any]:
    if target_date is None:
        target_date = _today_kst()

    # 1. Profile
    cur = _execute(conn, "SELECT title, level, current_xp, next_xp, coins FROM rpg_profile WHERE id = 1")
    prof = cur.fetchone()
    profile_data = {
        "title": prof[0], "level": prof[1], "current_xp": prof[2],
        "next_xp": prof[3], "coins": prof[4]
    }

    # 2. Daily & Weekly Quests
    quests = get_or_create_daily_quests(conn, target_date)
    weekly_quests = get_or_create_weekly_quests(conn, target_date)
    completed_count = sum(1 for q in quests if q["is_completed"])
    total_quests = len(quests)
    earned_today_xp = sum(q["xp_reward"] for q in quests if q["is_completed"])

    # 3. Goals (Active & Completed / Archived)
    #
    # A goal must never become a second, conflicting record of a health
    # measurement.  The early RPG prototype stored illustrative values in
    # rpg_goals, so derive the small set of health goals for which Hermes has
    # an authoritative record.  The stored target and reward remain intact;
    # only the displayed progress comes from the record ledger.
    def tracked_goal_value(source: str):
        try:
            if source == "body_weight":
                cur = _execute(conn, """
                    SELECT weight_kg, recorded_date FROM health_body_metrics
                    WHERE owner_key = ? AND weight_kg IS NOT NULL
                    ORDER BY recorded_date DESC LIMIT 1
                """, ("dashboard-owner",))
                row = cur.fetchone()
                if row:
                    return float(row[0]), GOAL_TRACKING_SOURCES[source], str(row[1]), f"{row[1]} 체중 실측"
            if source == "running_distance":
                cur = _execute(conn, """
                    SELECT COALESCE(SUM(distance_km), 0), COUNT(*), MAX(started_at)
                    FROM health_cardio_sessions
                    WHERE owner_key = ? AND cardio_type IN ('outdoor_run', 'treadmill')
                """, ("dashboard-owner",))
                distance, count, recorded_at = cur.fetchone()
                if int(count or 0) > 0:
                    return float(distance), GOAL_TRACKING_SOURCES[source], str(recorded_at), f"러닝 {int(count)}회 누적"
            if source.startswith("exercise_"):
                exercise_key = source.removeprefix("exercise_")
                value_column = "actual_reps" if exercise_key == "pull_up" else "actual_weight"
                cur = _execute(conn, f"""
                    SELECT fs.{value_column}, s.completed_at
                    FROM fitness_sets fs JOIN fitness_sessions s ON s.id = fs.session_id
                    WHERE s.owner_key = ? AND s.status = 'completed' AND fs.completed
                      AND NOT fs.pain AND fs.exercise_key = ? AND fs.{value_column} IS NOT NULL
                    ORDER BY fs.{value_column} DESC, s.completed_at DESC LIMIT 1
                """, ("dashboard-owner", exercise_key))
                row = cur.fetchone()
                if row and row[0] is not None:
                    return float(row[0]), GOAL_TRACKING_SOURCES[source], str(row[1]), "통증 없는 최고 수행 기록"
        except Exception:
            # A partially migrated workspace must keep its manually entered
            # goal visible instead of failing the whole dashboard.
            return None
        return None

    cur = _execute(conn, "SELECT id, category, title, start_val, current_val, target_val, unit, start_date, target_date, status, reward_coins, reward_xp, updated_at, memo, tracking_source FROM rpg_goals WHERE status = 'active' ORDER BY id ASC")
    goals_rows = cur.fetchall()
    goals = []
    for g in goals_rows:
        start_v, cur_v, tgt_v = g[3], g[4], g[5]
        tracking_source = str(g[14] or "manual")
        source_label = GOAL_TRACKING_SOURCES.get(tracking_source, GOAL_TRACKING_SOURCES["manual"])
        auto_tracked = False
        source_recorded_at = str(g[12]) if g[12] else None
        source_record_summary = "직접 입력 · 마지막 수정 기록"
        source_status = "manual"
        tracked = tracked_goal_value(tracking_source)
        if tracked:
            tracked_value, source_label, source_recorded_at, source_record_summary = tracked
            # Legacy bootstrap rows were reset to zero by v9.  Only those
            # rows use the first genuine measurement as their baseline; a
            # newly created automatic goal keeps its creation-time baseline.
            if tracking_source == "body_weight" and float(start_v or 0) == 0:
                start_v = tracked_value
            cur_v = tracked_value
            auto_tracked = True
            source_status = "actual_record"
        elif tracking_source != "manual":
            source_recorded_at = None
            source_record_summary = "연동할 실제 기록 없음"
            source_status = "unavailable"
        start_date_str = g[7] or ""
        tgt_date_str = g[8] or ""
        d_day_str = ""
        d_day_num = None
        time_pct = 0.0
        time_desc = ""
        if tgt_date_str:
            try:
                t_date = datetime.strptime(tgt_date_str[:10], "%Y-%m-%d").date()
                diff_days = (t_date - target_date).days
                if diff_days > 0:
                    d_day_str = f"D-{diff_days}"
                    time_desc = f"{diff_days}일 남음"
                elif diff_days == 0:
                    d_day_str = "D-Day"
                    time_desc = "오늘 마감!"
                else:
                    d_day_str = f"D+{abs(diff_days)}"
                    time_desc = f"{abs(diff_days)}일 지남"
                d_day_num = diff_days

                # 시간 경과율 (Time elapsed % 계산)
                if start_date_str:
                    s_date = datetime.strptime(start_date_str[:10], "%Y-%m-%d").date()
                    total_time_days = (t_date - s_date).days
                    if total_time_days > 0:
                        elapsed_days = (target_date - s_date).days
                        time_pct = round(min(max(elapsed_days / total_time_days * 100, 0), 100), 1)
            except Exception:
                pass

        pct = 0.0
        if tgt_v != start_v:
            pct = round(min(max((cur_v - start_v) / (tgt_v - start_v) * 100, 0), 100), 1)
        goals.append({
            "id": g[0], "category": g[1], "title": g[2], "start_val": start_v,
            "current_val": cur_v, "target_val": tgt_v, "unit": g[6],
            "start_date": start_date_str,
            "target_date": tgt_date_str,
            "d_day_str": d_day_str,
            "d_day_num": d_day_num,
            "time_pct": time_pct,
            "time_desc": time_desc,
            "progress_pct": pct, "reward_coins": g[10], "reward_xp": g[11],
            "updated_at": g[12],
            "memo": g[13] or "", "source_label": source_label,
            "tracking_source": tracking_source, "auto_tracked": auto_tracked,
            "source_recorded_at": source_recorded_at,
            "source_record_summary": source_record_summary,
            "source_status": source_status,
        })

    cur = _execute(conn, "SELECT id, category, title, start_val, current_val, target_val, unit, start_date, target_date, status, reward_coins, reward_xp, updated_at, memo FROM rpg_goals WHERE status IN ('completed', 'archived') ORDER BY updated_at DESC")
    archived_rows = cur.fetchall()
    completed_goals = []
    for g in archived_rows:
        # Calculate duration days
        duration_days = 0
        try:
            s_dt = date.fromisoformat(g[7]) if g[7] else None
            c_str = (g[12] or "")[:10]
            c_dt = date.fromisoformat(c_str) if c_str else None
            if s_dt and c_dt:
                duration_days = max(1, (c_dt - s_dt).days)
        except Exception:
            duration_days = 0

        completed_goals.append({
            "id": g[0], "category": g[1], "title": g[2], "start_val": g[3],
            "current_val": g[4], "target_val": g[5], "unit": g[6],
            "start_date": g[7] or "",
            "target_date": g[8] or "",
            "progress_pct": 100.0, "reward_coins": g[10], "reward_xp": g[11],
            "status": g[9], "completed_at": g[12],
            "duration_days": duration_days,
            "memo": g[13] or ""
        })

    # 4. Achievements
    cur = _execute(conn, "SELECT id, badge_key, icon, title, description, achieved_at, is_unlocked FROM rpg_achievements ORDER BY is_unlocked DESC, id ASC")
    achievements_rows = cur.fetchall()
    achievements = [{
        "id": a[0], "badge_key": a[1], "icon": a[2], "title": a[3],
        "description": a[4], "achieved_at": a[5], "is_unlocked": bool(a[6])
    } for a in achievements_rows]

    # 5. Shop items & Inventory Coupons
    cur = _execute(conn, "SELECT id, name, cost_coins, icon_url, is_available FROM rpg_shop_items WHERE is_available = 1 ORDER BY cost_coins ASC, id ASC")
    shop_rows = cur.fetchall()
    shop_items = [{
        "id": s[0], "name": s[1], "cost_coins": s[2], "icon_url": s[3]
    } for s in shop_rows]

    cur = _execute(conn, """
        SELECT id, item_id, item_name, cost_coins, purchased_at, is_used, used_at
        FROM rpg_purchase_history
        ORDER BY is_used ASC, id DESC LIMIT 20
    """)
    inventory_rows = cur.fetchall()
    inventory_coupons = [{
        "id": r[0], "item_id": r[1], "item_name": r[2], "cost_coins": r[3],
        "purchased_at": r[4], "is_used": bool(r[5]), "used_at": r[6]
    } for r in inventory_rows]

    # 6. Shift & Past Comparison & Biorhythm
    shift_today = calculate_shift_for_date(target_date)
    biorhythm = calculate_biorhythm_condition(conn, target_date)
    
    # 7-day shift forecast
    shift_forecast = []
    for d in range(7):
        cur_d = target_date + timedelta(days=d)
        shift_forecast.append({
            "date": cur_d.isoformat(),
            "day_name": ["월", "화", "수", "목", "금", "토", "일"][cur_d.weekday()],
            "day_num": cur_d.day,
            "shift": calculate_shift_for_date(cur_d),
            "is_today": (d == 0)
        })

    # 7. Growth History Snapshots for Trend Visualization
    # Historical snapshots written before record provenance existed are not
    # evidence of personal progress.  Show only snapshots dated after the
    # first authoritative health/workout record.
    first_real_date = None
    try:
        cur = _execute(conn, """
            SELECT MIN(day) FROM (
              SELECT MIN(recorded_date) AS day FROM health_body_metrics WHERE owner_key = ?
              UNION ALL
              SELECT MIN(started_at::date) AS day FROM health_cardio_sessions WHERE owner_key = ?
              UNION ALL
              SELECT MIN(completed_at::date) AS day FROM fitness_sessions WHERE owner_key = ? AND status = 'completed'
            ) records WHERE day IS NOT NULL
        """, ("dashboard-owner", "dashboard-owner", "dashboard-owner"))
        row = cur.fetchone()
        first_real_date = str(row[0]) if row and row[0] else None
    except Exception:
        pass
    cur = _execute(conn, """
        SELECT snapshot_date, weight, pullup_reps, running_5k_mins, monthly_study_hours, invest_principal_krw, cumulative_books
        FROM rpg_growth_snapshots WHERE (? IS NULL OR snapshot_date >= ?)
        ORDER BY snapshot_date ASC
    """, (first_real_date, first_real_date))
    snap_rows = cur.fetchall()
    growth_history = [{
        "date": r[0],
        "weight": float(r[1]) if r[1] is not None else 0.0,
        "pullup_reps": int(r[2]) if r[2] is not None else 0,
        "running_5k_mins": float(r[3]) if r[3] is not None else 0.0,
        "monthly_study_hours": float(r[4]) if r[4] is not None else 0.0,
        "invest_principal_krw": float(r[5]) if r[5] is not None else 0.0,
        "cumulative_books": int(r[6]) if r[6] is not None else 0,
    } for r in snap_rows]

    # 8. Hexagonal Radar Stats (6-Axis Life RPG Attributes, 0~100)
    # Strength (근력): 턱걸이 reps 기반 (10개 기준 85점)
    # Endurance (지구력): 5km 러닝 단축 기반 (31분 기준 85점)
    # Intelligence (지능): 월간 공부 시간 (28시간 기준 82점)
    # Wealth (자산): 투자 원금 누적 (3800만 기준 88점)
    # Recovery (회복력): 바이오리듬 점수 (컨디션 스코어)
    # Routine (루틴력): 퀘스트 달성도 및 연속 스트릭
    latest_snap = growth_history[-1] if growth_history else {}
    stat_strength = min(100, max(0, int((latest_snap.get("pullup_reps", 0) / 12.0) * 100)))
    stat_endurance = min(100, max(0, int(((45.0 - latest_snap.get("running_5k_mins", 45.0)) / 15.0) * 100)))
    stat_intellect = min(100, max(0, int((latest_snap.get("monthly_study_hours", 0) / 35.0) * 100)))
    stat_wealth = min(100, max(0, int((latest_snap.get("invest_principal_krw", 0) / 4500.0) * 100)))
    stat_recovery = min(100, max(20, int(biorhythm.get("score", 80))))
    stat_routine = min(100, max(20, int(((profile_data.get("current_streak", 1) * 10) + (completed_count * 15)))))

    radar_stats = {
        "strength": {"name": "근력(STR)", "val": stat_strength, "desc": f"턱걸이 {latest_snap.get('pullup_reps', '측정 대기')}개"},
        "endurance": {"name": "지구력(STA)", "val": stat_endurance, "desc": f"5km {latest_snap.get('running_5k_mins', '측정 대기')}분"},
        "intellect": {"name": "지능(INT)", "val": stat_intellect, "desc": f"공부 {latest_snap.get('monthly_study_hours', '측정 대기')}h"},
        "wealth": {"name": "자산(WIS)", "val": stat_wealth, "desc": f"원금 {int(latest_snap.get('invest_principal_krw', 0)) if latest_snap else '측정 대기'}만"},
        "recovery": {"name": "회복력(REC)", "val": stat_recovery, "desc": f"바이오 {biorhythm.get('score', 80)}점"},
        "routine": {"name": "루틴(LUK)", "val": stat_routine, "desc": f"{profile_data.get('current_streak', 1)}일 연속 달성"}
    }
    
    return {
        "profile": profile_data,
        "shift_today": shift_today,
        "shift_forecast": shift_forecast,
        "biorhythm": biorhythm,
        "radar_stats": radar_stats,
        "quests_summary": {
            "completed": completed_count,
            "total": total_quests,
            "earned_today_xp": earned_today_xp,
            "quests": quests,
            "weekly_quests": weekly_quests
        },
        "goals": goals,
        "completed_goals": completed_goals,
        "achievements": achievements,
        "shop_items": shop_items,
        "inventory_coupons": inventory_coupons,
        "growth_history": growth_history,
        "comparison": {"title": "실제 기록 기반 변화", "metrics": []}
    }


def auto_complete_quests_by_metric(conn, metric_key: str, target_date: Optional[date] = None) -> List[Dict[str, Any]]:
    """Automatically completes daily quests associated with a specific metric (e.g., workout, reading, sleep)."""
    if target_date is None:
        target_date = _today_kst()
    quests = get_or_create_daily_quests(conn, target_date)
    results = []
    for q in quests:
        if q.get('auto_linked_metric') == metric_key and not q.get('is_completed'):
            res = complete_quest(conn, q['id'])
            if res.get('status') == 'success':
                results.append({"quest_id": q['id'], "title": q['title'], "result": res})
    return results


def create_rpg_goal(conn, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Creates a new life growth goal."""
    title = str(payload.get('title', '')).strip()
    if not title:
        return {'status': 'error', 'message': '목표 이름을 입력해 주세요.'}
    category = str(payload.get('category', 'health')).strip()
    tracking_source = str(payload.get('tracking_source', 'manual')).strip()
    if tracking_source not in GOAL_TRACKING_SOURCES:
        return {'status': 'error', 'message': '목표 데이터 출처를 확인해 주세요.'}
    start_val = float(payload.get('start_val', 0.0) or 0.0)
    current_val = float(payload.get('current_val', start_val) or start_val)
    target_val = float(payload.get('target_val', 0.0) or 0.0)
    unit = str(payload.get('unit', '')).strip()
    target_date = str(payload.get('target_date', '')).strip() or None
    start_date = _today_kst().isoformat()
    now_str = datetime.now(timezone.utc).isoformat()
    reward_coins = int(payload.get('reward_coins', 100) or 100)
    reward_xp = int(payload.get('reward_xp', 200) or 200)
    memo = str(payload.get('memo', '')).strip()

    if tracking_source != 'manual':
        source_value = None
        if tracking_source == 'body_weight':
            cur = _execute(conn, "SELECT weight_kg FROM health_body_metrics WHERE owner_key=? AND weight_kg IS NOT NULL ORDER BY recorded_date DESC LIMIT 1", ('dashboard-owner',))
            row = cur.fetchone()
            source_value = float(row[0]) if row else None
        elif tracking_source == 'running_distance':
            cur = _execute(conn, "SELECT COALESCE(SUM(distance_km),0),COUNT(*) FROM health_cardio_sessions WHERE owner_key=? AND cardio_type IN ('outdoor_run','treadmill')", ('dashboard-owner',))
            total, count = cur.fetchone()
            source_value = float(total) if int(count or 0) else None
        else:
            exercise_key = tracking_source.removeprefix('exercise_')
            column = 'actual_reps' if exercise_key == 'pull_up' else 'actual_weight'
            cur = _execute(conn, f"SELECT MAX(fs.{column}) FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id WHERE s.owner_key=? AND s.status='completed' AND fs.completed AND NOT fs.pain AND fs.exercise_key=?", ('dashboard-owner', exercise_key))
            row = cur.fetchone()
            source_value = float(row[0]) if row and row[0] is not None else None
        if source_value is None:
            return {'status': 'error', 'message': '연동할 실제 기록이 아직 없습니다. 먼저 기록을 남기거나 직접 입력 목표를 선택해 주세요.'}
        start_val = current_val = source_value

    _execute(conn, """
    INSERT INTO rpg_goals (category, title, start_val, current_val, target_val, unit, start_date, target_date, status, reward_coins, reward_xp, updated_at, memo, tracking_source)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)
    """, (category, title, start_val, current_val, target_val, unit, start_date, target_date, reward_coins, reward_xp, now_str, memo, tracking_source))
    conn.commit()
    return {'status': 'success', 'message': '새로운 목표가 등록되었습니다.'}


def update_rpg_goal_memo(conn, goal_id: int, memo: str) -> Dict[str, Any]:
    """Updates the reflective memo of an ongoing goal."""
    now_str = datetime.now(timezone.utc).isoformat()
    _execute(conn, "UPDATE rpg_goals SET memo = ?, updated_at = ? WHERE id = ?", (memo.strip(), now_str, goal_id))
    conn.commit()
    return {'status': 'success', 'message': '목표 메모가 저장되었습니다.'}


def update_rpg_goal_definition(conn, goal_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Edit a goal's promise without altering its measured progress source."""
    title = str(payload.get('title', '')).strip()[:120]
    category = str(payload.get('category', 'life')).strip()
    unit = str(payload.get('unit', '')).strip()[:20]
    memo = str(payload.get('memo', '')).strip()[:1000]
    target_date = str(payload.get('target_date', '')).strip() or None
    try:
        target_val = float(payload.get('target_val'))
    except (TypeError, ValueError):
        return {'status': 'error', 'message': '목표 수치를 확인해 주세요.'}
    current_val_param = payload.get('current_val')
    current_val_to_update = None
    if current_val_param is not None and str(current_val_param).strip() != '':
        try:
            current_val_to_update = float(current_val_param)
        except (TypeError, ValueError):
            return {'status': 'error', 'message': '현재 수치를 확인해 주세요.'}
    if not title or not unit or not 0 <= target_val <= 1_000_000:
        return {'status': 'error', 'message': '목표 이름·단위·수치를 확인해 주세요.'}
    if target_date:
        try:
            date.fromisoformat(target_date)
        except ValueError:
            return {'status': 'error', 'message': '목표 기한 날짜를 확인해 주세요.'}
    cur = _execute(conn, "SELECT status, tracking_source FROM rpg_goals WHERE id=?", (goal_id,))
    row = cur.fetchone()
    if not row or row[0] != 'active':
        return {'status': 'error', 'message': '진행 중인 목표를 찾을 수 없습니다.'}
    if current_val_to_update is not None and row[1] == 'manual':
        _execute(conn, """
            UPDATE rpg_goals
            SET title=?, category=?, current_val=?, target_val=?, unit=?, target_date=?, memo=?, updated_at=?
            WHERE id=? AND status='active'
        """, (title, category, current_val_to_update, target_val, unit, target_date, memo, datetime.now(timezone.utc).isoformat(), goal_id))
    else:
        _execute(conn, """
            UPDATE rpg_goals
            SET title=?, category=?, target_val=?, unit=?, target_date=?, memo=?, updated_at=?
            WHERE id=? AND status='active'
        """, (title, category, target_val, unit, target_date, memo, datetime.now(timezone.utc).isoformat(), goal_id))
    conn.commit()
    return {'status': 'success', 'message': '목표 설정을 저장했습니다.'}


def update_rpg_goal_progress(conn, goal_id: int, new_val: float) -> Dict[str, Any]:
    """Updates progress for a life goal, awarding XP and coins on completion."""
    now_str = datetime.now(timezone.utc).isoformat()
    cur = _execute(conn, "SELECT id, category, title, start_val, target_val, unit, reward_coins, reward_xp, status FROM rpg_goals WHERE id = ?", (goal_id,))
    row = cur.fetchone()
    if not row:
        return {"status": "error", "message": "목표를 찾을 수 없습니다."}

    start_v, tgt_v, unit, reward_coins, reward_xp, current_status = row[3], row[4], row[5], row[6], row[7], row[8]
    # A completed goal is immutable for rewards.  Return an explicit result
    # rather than falling through with a misleading successful zero-reward
    # update when a user retries the same completion action.
    if current_status == "completed":
        return {
            "status": "already_completed",
            "is_completed": True,
            "xp_gained": 0,
            "coins_gained": 0,
            "message": "이미 완료 보상이 지급된 목표입니다.",
        }
    if current_status != "active":
        return {"status": "error", "message": "진행 중인 목표가 아닙니다."}

    is_completed = False
    if tgt_v > start_v and new_val >= tgt_v:
        is_completed = True
    elif tgt_v < start_v and new_val <= tgt_v:
        is_completed = True

    leveled_up = False
    xp_gained = 0
    coins_gained = 0

    if is_completed and current_status == "active":
        cur = _execute(conn, "UPDATE rpg_goals SET current_val = ?, status = 'completed', updated_at = ? WHERE id = ? AND status = 'active'", (new_val, now_str, goal_id))
        if cur.rowcount != 1:
            conn.commit()
            return {"status": "already_completed", "is_completed": True, "xp_gained": 0, "coins_gained": 0,
                    "message": "이미 완료 보상이 지급된 목표입니다."}
        cur = _execute(conn, "SELECT level, current_xp, next_xp, coins FROM rpg_profile WHERE id = 1")
        prof = cur.fetchone()
        level, cur_xp, next_xp, coins = prof[0], prof[1], prof[2], prof[3]
        cur_xp += reward_xp
        coins += reward_coins
        xp_gained = reward_xp
        coins_gained = reward_coins

        while cur_xp >= next_xp:
            cur_xp -= next_xp
            level += 1
            next_xp = int(next_xp * 1.15)
            leveled_up = True

        _execute(conn, """
        UPDATE rpg_profile SET level = ?, current_xp = ?, next_xp = ?, coins = ?, updated_at = ?
        WHERE id = 1
        """, (level, cur_xp, next_xp, coins, now_str))

    elif not is_completed:
        _execute(conn, "UPDATE rpg_goals SET current_val = ?, updated_at = ? WHERE id = ? AND status = 'active'", (new_val, now_str, goal_id))

    conn.commit()
    return {
        "status": "success",
        "is_completed": is_completed,
        "new_val": new_val,
        "xp_gained": xp_gained,
        "coins_gained": coins_gained,
        "leveled_up": leveled_up,
        "message": "목표 달성을 축하합니다!" if is_completed and current_status == "active" else "수치가 업데이트되었습니다."
    }

def evaluate_and_reward_completed_goals(conn) -> List[Dict[str, Any]]:
    """Evaluates active goals, marks completed ones (current_val >= target_val), and rewards XP & Coins."""
    cur = _execute(conn, "SELECT id, title, start_val, current_val, target_val, reward_coins, reward_xp FROM rpg_goals WHERE status = 'active'")
    rows = cur.fetchall()
    completed = []
    now_str = datetime.now(timezone.utc).isoformat()
    
    for r in rows:
        goal_id, title, start_v, cur_v, tgt_v, r_coins, r_xp = r[0], r[1], r[2], r[3], r[4], r[5], r[6]
        # Target check (handles both increasing targets e.g. reps/km and decreasing targets e.g. weight loss)
        is_achieved = False
        if start_v > tgt_v:  # e.g. weight loss 80kg -> 70kg
            if cur_v <= tgt_v:
                is_achieved = True
        else:  # e.g. pullups 5 -> 15
            if cur_v >= tgt_v:
                is_achieved = True
                
        if is_achieved:
            cur = _execute(conn, "UPDATE rpg_goals SET status = 'completed', updated_at = ? WHERE id = ? AND status = 'active'", (now_str, goal_id))
            if cur.rowcount != 1:
                continue
            
            # Award XP and coins
            prof_cur = _execute(conn, "SELECT level, current_xp, next_xp, coins FROM rpg_profile WHERE id = 1")
            prof = prof_cur.fetchone()
            level, cur_xp, next_xp, coins = prof[0], prof[1], prof[2], prof[3]
            
            cur_xp += r_xp
            coins += r_coins
            
            while cur_xp >= next_xp:
                cur_xp -= next_xp
                level += 1
                next_xp = int(next_xp * 1.15)
                
            _execute(conn, """
            UPDATE rpg_profile
            SET level = ?, current_xp = ?, next_xp = ?, coins = ?, updated_at = ?
            WHERE id = 1
            """, (level, cur_xp, next_xp, coins, now_str))
            
            completed.append({
                "goal_id": goal_id,
                "title": title,
                "reward_xp": r_xp,
                "reward_coins": r_coins,
                "new_level": level,
                "new_coins": coins
            })
            
    conn.commit()
    return completed


def archive_monthly_growth_snapshot(conn, snapshot_date_str: Optional[str] = None) -> Dict[str, Any]:
    """Archives only measured growth values; unavailable metrics remain NULL."""
    if snapshot_date_str is None:
        snapshot_date_str = _today_kst().strftime("%Y-%m-01")
        
    cur = _execute(conn, "SELECT level, current_xp, next_xp FROM rpg_profile WHERE id = 1")
    prof = cur.fetchone()
    level, cur_xp = prof[0], prof[1]
    
    # Goals are plans, not measurements.  Do not turn their illustrative or
    # manually entered progress into a historical fact.
    weight = pullup = running_5k = None
    try:
        cur = _execute(conn, "SELECT weight_kg FROM health_body_metrics WHERE owner_key=? AND weight_kg IS NOT NULL ORDER BY recorded_date DESC LIMIT 1", ("dashboard-owner",))
        row = cur.fetchone()
        weight = float(row[0]) if row else None
        cur = _execute(conn, """SELECT MAX(fs.actual_reps) FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
                               WHERE s.owner_key=? AND s.status='completed' AND fs.completed AND NOT fs.pain AND fs.exercise_key='pull_up'""", ("dashboard-owner",))
        row = cur.fetchone()
        pullup = int(row[0]) if row and row[0] is not None else None
        cur = _execute(conn, """SELECT MIN(avg_pace_seconds) FROM health_cardio_sessions
                               WHERE owner_key=? AND cardio_type IN ('outdoor_run','treadmill') AND distance_km BETWEEN 4.95 AND 5.05
                                 AND avg_pace_seconds IS NOT NULL""", ("dashboard-owner",))
        row = cur.fetchone()
        running_5k = round(float(row[0]) * 5 / 60, 1) if row and row[0] is not None else None
    except Exception:
        pass
    monthly_study = invest_principal = books = None
    
    _execute(conn, """
    INSERT INTO rpg_growth_snapshots (
        snapshot_date, weight, pullup_reps, running_5k_mins,
        monthly_study_hours, invest_principal_krw, cumulative_books,
        level, total_xp
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT (snapshot_date) DO UPDATE SET
        weight = EXCLUDED.weight,
        pullup_reps = EXCLUDED.pullup_reps,
        running_5k_mins = EXCLUDED.running_5k_mins,
        monthly_study_hours = EXCLUDED.monthly_study_hours,
        invest_principal_krw = EXCLUDED.invest_principal_krw,
        cumulative_books = EXCLUDED.cumulative_books,
        level = EXCLUDED.level,
        total_xp = EXCLUDED.total_xp
    """, (snapshot_date_str, weight, pullup, running_5k, monthly_study, invest_principal, books, level, cur_xp))
    
    conn.commit()
    return {
        "status": "success",
        "snapshot_date": snapshot_date_str,
        "metrics": {
            "weight": weight, "pullup_reps": pullup, "running_5k_mins": running_5k,
            "monthly_study_hours": monthly_study, "invest_principal_krw": invest_principal,
            "cumulative_books": books, "level": level
        }
    }


def get_or_create_weekly_quests(conn, target_date: date) -> List[Dict[str, Any]]:
    """Retrieves or creates weekly quests for the ISO week of target_date."""
    year, week_num, _ = target_date.isocalendar()
    week_key = f"{year}-W{week_num:02d}"
    
    cur = _execute(conn, "SELECT id, quest_date, shift_type, title, xp_reward, coin_reward, is_completed, category, auto_linked_metric, completed_at, current_count, target_count FROM rpg_quests WHERE shift_type = '주간목표' AND quest_date = ?", (week_key,))
    rows = cur.fetchall()
    cols = ["id", "quest_date", "shift_type", "title", "xp_reward", "coin_reward", "is_completed", "category", "auto_linked_metric", "completed_at", "current_count", "target_count"]
    if rows:
        return [dict(zip(cols, r)) for r in rows]

    default_weekly = [
        {"title": "주간 러닝 또는 유산소 3회 달성", "xp": 100, "coins": 50, "cat": "workout", "metric": "running", "target": 3},
        {"title": "주간 독서 및 교재 3편 완독", "xp": 100, "coins": 50, "cat": "book", "metric": "reading", "target": 3},
        {"title": "주간 전공 공부 누적 5시간 이상", "xp": 120, "coins": 60, "cat": "study", "metric": "study", "target": 5},
        {"title": "주간 루틴 및 회복 수면 준수", "xp": 80, "coins": 40, "cat": "recovery", "metric": "sleep", "target": 1},
    ]
    for w in default_weekly:
        _execute(conn, """
        INSERT INTO rpg_quests (quest_date, shift_type, title, xp_reward, coin_reward, is_completed, category, auto_linked_metric, current_count, target_count)
        VALUES (?, '주간목표', ?, ?, ?, 0, ?, ?, 0, ?)
        """, (week_key, w["title"], w["xp"], w["coins"], w["cat"], w["metric"], w.get("target", 1)))
    conn.commit()

    cur = _execute(conn, "SELECT id, quest_date, shift_type, title, xp_reward, coin_reward, is_completed, category, auto_linked_metric, completed_at, current_count, target_count FROM rpg_quests WHERE shift_type = '주간목표' AND quest_date = ?", (week_key,))
    rows = cur.fetchall()
    return [dict(zip(cols, r)) for r in rows]


def delete_rpg_goal(conn, goal_id: int) -> Dict[str, Any]:
    """Soft deletes or removes a goal."""
    now_str = datetime.now(timezone.utc).isoformat()
    _execute(conn, "UPDATE rpg_goals SET status = 'archived', updated_at = ? WHERE id = ?", (now_str, goal_id))
    conn.commit()
    return {"status": "success", "message": "목표가 보관함으로 이동되었습니다."}

def calculate_biorhythm_condition(conn, target_date: Optional[date] = None) -> Dict[str, Any]:
    """Calculates condition recovery score (1-100) based on shift cycle and recent recovery records."""
    if target_date is None:
        target_date = _today_kst()

    shift = calculate_shift_for_date(target_date)

    # Base score by shift type
    base_scores = {
        "휴무": 95,
        "비번": 80,
        "주간": 85,
        "야간": 70
    }
    score = base_scores.get(shift, 80)

    # Recovery advice & sleep guide based on shift
    guides = {
        "야간": {
            "mode": "야간 근무 모드",
            "condition_score": 72,
            "optimal_sleep_start": "13:00 ~ 17:00 (사전 낮잠)",
            "hydration_target": "2.0L 미온수",
            "recommended_focus": "출근 전 3~4시간 깊은 낮잠 확보 및 근무 중 카페인 자제",
            "caution": "근무 후 퇴근길 암막 선글라스 착용 및 즉시 수면 환경 조성"
        },
        "비번": {
            "mode": "퇴근 후 완전 회복 모드",
            "condition_score": 78,
            "optimal_sleep_start": "09:30 ~ 14:00 (오전 수면)",
            "hydration_target": "1.5L 수분 충전",
            "recommended_focus": "기상 후 가벼운 햇볕 산책(20분)과 신체 리듬 재정렬",
            "caution": "격렬한 고중량 근력운동은 피하고 저강도 스트레칭 수행"
        },
        "휴무": {
            "mode": "최적 컨디션 활력 모드",
            "condition_score": 95,
            "optimal_sleep_start": "23:00 ~ 07:30 (충분한 8시간 수면)",
            "hydration_target": "2.0L",
            "recommended_focus": "스트렝스 메인 트레이닝(5x5) 및 1시간 이상 몰입 공부",
            "caution": "수면 리듬이 깨지지 않도록 취침 시간 일정하게 유지"
        },
        "주간": {
            "mode": "규칙적 일과 균형 모드",
            "condition_score": 88,
            "optimal_sleep_start": "23:30 ~ 06:30 (7시간 수면)",
            "hydration_target": "1.8L",
            "recommended_focus": "퇴근 후 루틴 운동 및 독서 20분",
            "caution": "식사 후 급격한 혈당 스파이크 주의 및 일정한 기상 시간 유지"
        }
    }

    advice = guides.get(shift, guides["주간"])
    base_score = advice["condition_score"]

    # Dynamic adjustment based on recent user-recorded sleep and fatigue
    recorded_sleep = None
    recorded_fatigue = None
    try:
        cur = _execute(conn, """
            SELECT recovery FROM fitness_sessions
            WHERE recovery IS NOT NULL AND recovery != '{}'
            ORDER BY started_at DESC LIMIT 1
        """)
        rec_row = cur.fetchone()
        if rec_row and rec_row[0]:
            rec_data = rec_row[0]
            if isinstance(rec_data, str):
                rec_data = json.loads(rec_data)
            recorded_sleep = rec_data.get("sleep_hours")
            recorded_fatigue = rec_data.get("fatigue")
    except Exception:
        pass

    score_delta = 0
    if recorded_sleep is not None:
        try:
            s_val = float(recorded_sleep)
            if s_val >= 7.5:
                score_delta += 5
            elif s_val < 6.0:
                score_delta -= 7
        except (ValueError, TypeError):
            pass

    if recorded_fatigue is not None:
        try:
            f_val = int(recorded_fatigue)
            if f_val <= 2:
                score_delta += 4
            elif f_val >= 4:
                score_delta -= 6
        except (ValueError, TypeError):
            pass

    final_score = max(min(base_score + score_delta, 100), 30)

    return {
        "shift": shift,
        "score": final_score,
        "base_score": base_score,
        "recorded_sleep": recorded_sleep,
        "recorded_fatigue": recorded_fatigue,
        "advice": advice
    }

def update_streak_on_quest_completion(conn, target_date: Optional[date] = None) -> Dict[str, Any]:
    """Calculates and updates daily streak count when daily quests are progressed."""
    if target_date is None:
        target_date = _today_kst()
    today_str = target_date.isoformat()
    yesterday_str = (target_date - timedelta(days=1)).isoformat()

    cur = _execute(conn, "SELECT current_streak, last_streak_date, coins FROM rpg_profile WHERE id = 1")
    row = cur.fetchone()
    streak = row[0] if row and row[0] else 1
    last_date = row[1] if row else None
    coins = row[2] if row else 0

    bonus_coins = 0
    now_str = datetime.now(timezone.utc).isoformat()

    if last_date == today_str:
        # Already credited today
        return {"current_streak": streak, "bonus_coins": 0, "status": "already_updated_today"}
    elif last_date == yesterday_str:
        # Consecutive day
        streak += 1
        # Streak milestone bonus
        if streak in (3, 7, 14, 30, 100):
            bonus_coins = streak * 10
            coins += bonus_coins
    else:
        # Streak reset or initial run
        streak = 1

    _execute(conn, """
    UPDATE rpg_profile
    SET current_streak = ?, last_streak_date = ?, coins = ?, updated_at = ?
    WHERE id = 1
    """, (streak, today_str, coins, now_str))

    conn.commit()
    return {"current_streak": streak, "bonus_coins": bonus_coins, "status": "updated"}


def record_growth_snapshot_monthly(conn, target_date: Optional[date] = None) -> Dict[str, Any]:
    """Records or updates monthly growth metrics snapshot for long-term Life RPG trend analysis."""
    if target_date is None:
        target_date = _today_kst()
    
    # 1일 기준 날짜 생성
    month_start_date = date(target_date.year, target_date.month, 1).isoformat()

    # 최신 체중 조회 (없으면 기본값)
    weight = 74.0
    try:
        cur = _execute(conn, "SELECT weight_kg FROM health_body_metrics ORDER BY recorded_date DESC LIMIT 1")
        row = cur.fetchone()
        if row and row[0] is not None:
            weight = float(row[0])
    except Exception:
        pass

    # 직전 스냅샷에서 이전 성장 지표 기본값 불러오기
    pullups, running, study, invest, books = 10, 31.0, 28.0, 3800.0, 21
    cur = _execute(conn, """
        SELECT pullup_reps, running_5k_mins, monthly_study_hours, invest_principal_krw, cumulative_books
        FROM rpg_growth_snapshots
        ORDER BY snapshot_date DESC LIMIT 1
    """)
    last_row = cur.fetchone()
    if last_row:
        if last_row[0] is not None: pullups = int(last_row[0])
        if last_row[1] is not None: running = float(last_row[1])
        if last_row[2] is not None: study = float(last_row[2])
        if last_row[3] is not None: invest = float(last_row[3])
        if last_row[4] is not None: books = int(last_row[4])

    # 프로필 레벨 / XP
    cur = _execute(conn, "SELECT level, current_xp FROM rpg_profile WHERE id = 1")
    prof_row = cur.fetchone()
    lvl = prof_row[0] if prof_row else 17
    total_xp = prof_row[1] if prof_row else 650

    # UPSERT 처리 (기존 스냅샷 갱신 또는 신규 등록)
    cur = _execute(conn, "SELECT id FROM rpg_growth_snapshots WHERE snapshot_date = ?", (month_start_date,))
    existing = cur.fetchone()
    if existing:
        _execute(conn, """
            UPDATE rpg_growth_snapshots
            SET weight = ?, pullup_reps = ?, running_5k_mins = ?,
                monthly_study_hours = ?, invest_principal_krw = ?, cumulative_books = ?,
                level = ?, total_xp = ?
            WHERE snapshot_date = ?
        """, (weight, pullups, running, study, invest, books, lvl, total_xp, month_start_date))
    else:
        _execute(conn, """
            INSERT INTO rpg_growth_snapshots
            (snapshot_date, weight, pullup_reps, running_5k_mins, monthly_study_hours, invest_principal_krw, cumulative_books, level, total_xp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (month_start_date, weight, pullups, running, study, invest, books, lvl, total_xp))

    conn.commit()
    return {
        "status": "success",
        "snapshot_date": month_start_date,
        "weight": weight,
        "pullup_reps": pullups,
        "running_5k_mins": running,
        "monthly_study_hours": study,
        "invest_principal_krw": invest,
        "cumulative_books": books
    }
