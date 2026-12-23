"""Workout DB & Business Service for Hermes Dashboard.

Single point of truth for:
- Reading workout targets and today's workout plan
- Recording set logs and completing workouts
- Triggering automatic progression engine
- Querying historical trends and graphs
- Providing AI Coach advice via LLMDispatcher with resilient fallback
"""
from __future__ import annotations

import datetime
import json
import logging
from typing import Any, Dict, List, Optional

from services.runtime.dashboard.server import _get_pg_connection
from services.runtime.dashboard.workout_engine import (
    ROUTINE_A,
    ROUTINE_B,
    determine_next_routine,
    evaluate_exercise_progression,
    generate_fallback_ai_advice,
)

logger = logging.getLogger(__name__)


def get_all_targets() -> Dict[str, Dict[str, Any]]:
    conn = _get_pg_connection("db5434.env")
    if not conn:
        return {}
    targets = {}
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT exercise_name, current_target_weight, target_sets, target_reps_min, target_reps_max,
                       progression_increment, progression_type, last_status, consecutive_successes, consecutive_failures
                FROM workout_targets;
            """)
            for row in cur.fetchall():
                targets[row[0]] = {
                    "exercise_name": row[0],
                    "current_target_weight": float(row[1]),
                    "target_sets": int(row[2]),
                    "target_reps_min": int(row[3]),
                    "target_reps_max": int(row[4]),
                    "progression_increment": float(row[5]),
                    "progression_type": row[6],
                    "last_status": row[7],
                    "consecutive_successes": int(row[8] or 0),
                    "consecutive_failures": int(row[9] or 0),
                }
    finally:
        conn.close()
    return targets


def get_latest_session() -> Optional[Dict[str, Any]]:
    conn = _get_pg_connection("db5434.env")
    if not conn:
        return None
    session = None
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, session_date, routine_type, status, started_at, completed_at, notes, fatigue_level, pain_reported
                FROM workout_sessions
                ORDER BY id DESC LIMIT 1;
            """)
            row = cur.fetchone()
            if row:
                session = {
                    "id": row[0],
                    "session_date": str(row[1]),
                    "routine_type": row[2],
                    "status": row[3],
                    "started_at": row[4].isoformat() if row[4] else None,
                    "completed_at": row[5].isoformat() if row[5] else None,
                    "notes": row[6],
                    "fatigue_level": row[7],
                    "pain_reported": row[8],
                }
    finally:
        conn.close()
    return session


def get_today_workout_plan() -> Dict[str, Any]:
    """Prepares today's workout plan (A or B) and relevant target weights."""
    targets = get_all_targets()
    last_session = get_latest_session()
    
    last_completed_routine = None
    if last_session:
        last_completed_routine = last_session.get("routine_type")
        
    next_routine_type = determine_next_routine(last_completed_routine)
    routine_def = ROUTINE_A if next_routine_type == "A" else ROUTINE_B
    
    exercises_plan = []
    for ex in routine_def:
        name = ex["name"]
        target_info = targets.get(name, {})
        weight = target_info.get("current_target_weight", 0.0)
        sets = target_info.get("target_sets", ex["sets"])
        min_reps = target_info.get("target_reps_min", ex["min_reps"])
        max_reps = target_info.get("target_reps_max", ex["max_reps"])
        inc = target_info.get("progression_increment", ex["inc"])
        prog_type = target_info.get("progression_type", ex["type"])
        last_status = target_info.get("last_status", "normal")
        
        exercises_plan.append({
            "name": name,
            "weight": weight,
            "sets": sets,
            "min_reps": min_reps,
            "max_reps": max_reps,
            "increment": inc,
            "progression_type": prog_type,
            "last_status": last_status,
        })
        
    fallback_advice = generate_fallback_ai_advice(next_routine_type, [], targets)
    
    return {
        "routine_type": next_routine_type,
        "estimated_duration": "약 50~65분",
        "last_session": last_session,
        "exercises": exercises_plan,
        "coach_advice": fallback_advice,
        "date": datetime.date.today().isoformat()
    }


def record_workout_session(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Saves a completed or in-progress workout session, records all sets,
    and updates workout_targets via progression engine.
    """
    conn = _get_pg_connection("db5434.env")
    if not conn:
        raise RuntimeError("Failed to connect to db5434")

    routine_type = data.get("routine_type", "A")
    status = data.get("status", "completed")
    notes = data.get("notes", "")
    fatigue_level = int(data.get("fatigue_level", 3))
    pain_reported = bool(data.get("pain_reported", False))
    exercises_data = data.get("exercises", [])

    session_id = None
    progression_results = {}

    try:
        with conn.cursor() as cur:
            # 1. Insert session
            cur.execute("""
                INSERT INTO workout_sessions (routine_type, status, notes, fatigue_level, pain_reported, completed_at)
                VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                RETURNING id;
            """, (routine_type, status, notes, fatigue_level, pain_reported))
            session_id = cur.fetchone()[0]

            # 2. Get current targets
            cur.execute("""
                SELECT exercise_name, current_target_weight, target_sets, target_reps_min, target_reps_max,
                       progression_increment, progression_type, consecutive_successes, consecutive_failures
                FROM workout_targets;
            """)
            target_map = {r[0]: {
                "weight": float(r[1]), "sets": int(r[2]), "min_reps": int(r[3]), "max_reps": int(r[4]),
                "inc": float(r[5]), "type": r[6], "succ": int(r[7] or 0), "fail": int(r[8] or 0)
            } for r in cur.fetchall()}

            # 3. Insert sets & evaluate progression
            for ex in exercises_data:
                ex_name = ex.get("name")
                sets = ex.get("sets", [])
                
                for s in sets:
                    cur.execute("""
                        INSERT INTO workout_logs (session_id, exercise_name, set_number, target_weight, actual_weight,
                                                 target_reps, actual_reps, is_completed, rpe, notes)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """, (
                        session_id,
                        ex_name,
                        int(s.get("set_number", 1)),
                        float(s.get("target_weight", 0.0)),
                        float(s.get("actual_weight", 0.0)),
                        int(s.get("target_reps", 5)),
                        int(s.get("actual_reps", 0)),
                        bool(s.get("is_completed", True)),
                        s.get("rpe"),
                        s.get("notes", "")
                    ))

                # Evaluate progression if completed
                if status == "completed" and ex_name in target_map:
                    t = target_map[ex_name]
                    eval_res = evaluate_exercise_progression(
                        exercise_name=ex_name,
                        progression_type=t["type"],
                        target_weight=t["weight"],
                        target_sets=t["sets"],
                        min_reps=t["min_reps"],
                        max_reps=t["max_reps"],
                        increment=t["inc"],
                        logged_sets=sets,
                        pain_reported=pain_reported,
                        notes=notes
                    )
                    progression_results[ex_name] = eval_res
                    
                    # Update target in DB
                    new_succ = (t["succ"] + 1) if eval_res["success"] else 0
                    new_fail = 0 if eval_res["success"] else (t["fail"] + 1)
                    new_status = "success" if eval_res["success"] else "fail"
                    
                    cur.execute("""
                        UPDATE workout_targets
                        SET current_target_weight = %s,
                            last_status = %s,
                            consecutive_successes = %s,
                            consecutive_failures = %s,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE exercise_name = %s;
                    """, (eval_res["next_weight"], new_status, new_succ, new_fail, ex_name))

        conn.commit()
    finally:
        conn.close()

    return {
        "session_id": session_id,
        "status": "saved",
        "progression": progression_results,
    }


def update_target_override(exercise_name: str, new_weight: float) -> bool:
    """Allows user to manually override their target weight."""
    conn = _get_pg_connection("db5434.env")
    if not conn:
        return False
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE workout_targets
                SET current_target_weight = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE exercise_name = %s;
            """, (new_weight, exercise_name))
        conn.commit()
        return True
    finally:
        conn.close()


def get_workout_history(limit: int = 15) -> List[Dict[str, Any]]:
    """Retrieves previous workout sessions and their sets."""
    conn = _get_pg_connection("db5434.env")
    if not conn:
        return []
    history = []
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, session_date, routine_type, status, notes, fatigue_level, pain_reported, completed_at
                FROM workout_sessions
                ORDER BY session_date DESC, id DESC
                LIMIT %s;
            """, (limit,))
            sessions = cur.fetchall()
            
            for s in sessions:
                sid = s[0]
                cur.execute("""
                    SELECT exercise_name, set_number, target_weight, actual_weight, target_reps, actual_reps, is_completed
                    FROM workout_logs
                    WHERE session_id = %s
                    ORDER BY exercise_name, set_number;
                """, (sid,))
                logs = cur.fetchall()
                history.append({
                    "id": sid,
                    "date": str(s[1]),
                    "routine": s[2],
                    "status": s[3],
                    "notes": s[4],
                    "fatigue": s[5],
                    "pain": s[6],
                    "completed_at": s[7].isoformat() if s[7] else None,
                    "logs": [{
                        "exercise": l[0], "set": l[1], "target_w": float(l[2]), "actual_w": float(l[3]),
                        "target_r": l[4], "actual_r": l[5], "completed": l[6]
                    } for l in logs]
                })
    finally:
        conn.close()
    return history


def get_exercise_growth_series(exercise_name: str) -> List[Dict[str, Any]]:
    """Retrieves historical weight and rep progression for charting."""
    conn = _get_pg_connection("db5434.env")
    if not conn:
        return []
    points = []
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT s.session_date, MAX(l.actual_weight) as max_weight, SUM(l.actual_reps) as total_reps,
                       COUNT(CASE WHEN l.is_completed THEN 1 END) as completed_sets
                FROM workout_logs l
                JOIN workout_sessions s ON l.session_id = s.id
                WHERE l.exercise_name = %s
                GROUP BY s.session_date, s.id
                ORDER BY s.session_date ASC, s.id ASC
                LIMIT 30;
            """, (exercise_name,))
            for row in cur.fetchall():
                points.append({
                    "date": str(row[0]),
                    "weight": float(row[1] or 0.0),
                    "total_reps": int(row[2] or 0),
                    "completed_sets": int(row[3] or 0)
                })
    finally:
        conn.close()
    return points
