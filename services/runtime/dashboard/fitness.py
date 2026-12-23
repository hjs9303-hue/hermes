"""Fitness coach domain service for the existing Hermes dashboard.

This module owns the fitness schema and deterministic training rules.  It does
not call a model and it never changes a completed workout record: advice is a
read-only interpretation of the recorded sets.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


# The dashboard currently operates as one locally trusted personal workspace.
# Keeping this in environment configuration makes that boundary explicit and
# avoids pretending that an unauthenticated HTTP request is a user identity.
OWNER = os.environ.get("HERMES_DASHBOARD_OWNER_KEY", "dashboard-owner").strip() or "dashboard-owner"
KST = ZoneInfo("Asia/Seoul")
PROGRAM_TYPES = {"five_by_five", "powerlifting", "hypertrophy", "custom"}
FASTING_PLANS = {12, 14, 16}
REQUIRED_MIGRATIONS = {"fitness_core_v1", "fitness_record_integrity_v2", "fitness_session_recovery_v3", "fitness_set_clear_v4", "fitness_metrics_running_v5", "fitness_diet_nutrition_v6", "fitness_session_plan_reconciliation_v7", "rpg_goal_tracking_source_v8", "rpg_goal_legacy_baseline_v9"}

EXERCISES = [
    ("squat", "스쿼트", "하체"), ("bench_press", "벤치프레스", "가슴"),
    ("deadlift", "데드리프트", "등·하체"), ("barbell_row", "바벨로우", "등"),
    ("overhead_press", "오버헤드프레스", "어깨"), ("pull_up", "턱걸이", "등"),
    ("lat_pulldown", "랫풀다운", "등"), ("leg_press", "레그프레스", "하체"),
]

FIVE_BY_FIVE = {
    "a": [("squat", "스쿼트", 5, 5), ("bench_press", "벤치프레스", 5, 5), ("barbell_row", "바벨로우", 5, 5)],
    "b": [("squat", "스쿼트", 5, 5), ("overhead_press", "오버헤드프레스", 5, 5), ("deadlift", "데드리프트", 1, 5)],
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today():
    """Calendar-facing records always use the user's Korean local date."""
    return datetime.now(KST).date()


def _json(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def _row_dict(cursor, row):
    return dict(zip([column[0] for column in cursor.description], row))


def _rows(cursor):
    return [_row_dict(cursor, row) for row in cursor.fetchall()]


class ConflictError(ValueError):
    """A stale write was rejected without overwriting the newer record."""


def verify_schema(conn):
    """Fail closed when the explicit operational migration has not been applied."""
    with conn.cursor() as cur:
        cur.execute("SELECT version FROM fitness_schema_migrations")
        found = {row[0] for row in cur.fetchall()}
        missing = REQUIRED_MIGRATIONS - found
        if missing:
            raise RuntimeError("운동 기록 저장소 준비가 완료되지 않았습니다.")
        cur.execute("INSERT INTO fitness_settings(owner_key) VALUES(%s) ON CONFLICT(owner_key) DO NOTHING", (OWNER,))
        cur.execute("""CREATE TABLE IF NOT EXISTS health_daily_activity (
            owner_key TEXT NOT NULL,
            recorded_date DATE NOT NULL,
            source TEXT NOT NULL,
            basal_energy_kcal DOUBLE PRECISION,
            total_energy_kcal DOUBLE PRECISION,
            step_count INTEGER,
            resting_heart_rate DOUBLE PRECISION,
            average_heart_rate DOUBLE PRECISION,
            weight_kg DOUBLE PRECISION,
            sleep_minutes INTEGER,
            workout_count INTEGER,
            synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            raw JSONB NOT NULL DEFAULT '{}'::jsonb,
            PRIMARY KEY (owner_key, recorded_date, source)
        )""")
        cur.execute("ALTER TABLE health_cardio_sessions ADD COLUMN IF NOT EXISTS external_id TEXT")
        cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS health_cardio_external_id_idx
            ON health_cardio_sessions(owner_key, source, external_id)
            WHERE external_id IS NOT NULL""")
    conn.commit()


def _request_key(payload):
    value = str(payload.get("request_key") or "").strip()
    if not 8 <= len(value) <= 100:
        raise ValueError("안전한 재시도 키가 필요합니다. 화면을 새로고침한 뒤 다시 시도해 주세요.")
    return value


def _event_exists(conn, request_key):
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM fitness_record_events WHERE owner_key=%s AND request_key=%s", (OWNER, request_key))
        return cur.fetchone() is not None


def _event(cur, event_type, session_id, set_id=None, request_key=None, before=None, after=None):
    cur.execute(
        """INSERT INTO fitness_record_events(id,owner_key,session_id,set_id,event_type,request_key,before_state,after_state)
           VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)""",
        (str(uuid.uuid4()), OWNER, session_id, set_id, event_type, request_key,
         _json(before or {}), _json(after or {})),
    )


def _active_program(conn):
    with conn.cursor() as cur:
        cur.execute("""SELECT id,name,program_type,version,config,created_at FROM fitness_programs
                       WHERE owner_key=%s AND is_active AND archived_at IS NULL""", (OWNER,))
        row = cur.fetchone()
        return _row_dict(cur, row) if row else None


def _parse_config(value):
    return value if isinstance(value, dict) else json.loads(value or "{}")


def _exercise_increment(exercise_key, config):
    custom = (config.get("increments") or {}).get(exercise_key)
    if custom is not None:
        return float(custom)
    return 5.0 if exercise_key in {"squat", "deadlift", "leg_press"} else 2.5


def _requires_weight_confirmation(previous_weight, actual_weight):
    """Catch likely decimal-entry mistakes without blocking deliberate deloads."""
    if previous_weight is None or previous_weight <= 0 or actual_weight is None:
        return False
    return actual_weight > previous_weight * 1.5 or actual_weight < previous_weight * 0.5


def _progression_mode(program, config):
    """Choose a deterministic rule; the model never participates here."""
    return str(config.get("progression_mode") or (
        "double_progression" if program["program_type"] == "hypertrophy" else "linear_strength"
    ))


def _next_weight(conn, program, exercise_key):
    config = _parse_config(program["config"])
    base = float((config.get("starting_weights") or {}).get(exercise_key, 0))
    with conn.cursor() as cur:
        # In an alternating routine, the most recent completed session may
        # not contain this exercise (for example bench press after a B day).
        # Select the two most recent *performances of this exercise* so an
        # absent exercise never falls back to a stale configured start weight.
        cur.execute("""SELECT s.id FROM fitness_sessions s
                       JOIN fitness_sets fs ON fs.session_id=s.id
                       WHERE s.program_id=%s AND s.status='completed' AND fs.exercise_key=%s
                       GROUP BY s.id, s.completed_at
                       ORDER BY s.completed_at DESC LIMIT 2""", (program["id"], exercise_key))
        previous = cur.fetchall()
        if not previous:
            return base
        history = []
        for session in previous:
            cur.execute("""SELECT target_weight,target_reps,actual_weight,actual_reps,completed,pain
                           FROM fitness_sets WHERE session_id=%s AND exercise_key=%s ORDER BY set_number""",
                        (session[0], exercise_key))
            rows = _rows(cur)
            if rows:
                history.append(rows)
    rows = history[0] if history else []
    if not rows:
        return base
    planned_weight = max(float(row["target_weight"] or 0) for row in rows)
    # Early records created before starting weights were configured may carry
    # a 0kg target.  Never let that erase a real performed load on the next
    # workout; the durable performed value is the safer fallback.
    performed_weight = max(float(row["actual_weight"] or 0) for row in rows)
    # The recorded performed load is the source of truth.  A legacy program
    # may still carry its 5kg default target even after the user performed a
    # substantially heavier set; never regress the next prescription to that
    # placeholder.
    previous_weight = max(planned_weight, performed_weight)
    if previous_weight <= 0:
        return base
    # Repetitions alone are not a progression success when the user reduced
    # the load below the prescribed target.  Both the intended load and reps
    # must be met without pain before automatic progression is allowed.
    succeeded = all(
        row["completed"] and not row["pain"]
        and float(row["actual_weight"] or 0) >= float(row["target_weight"] or 0)
        and (row["actual_reps"] or 0) >= (row["target_reps"] or 0)
        for row in rows
    )
    mode = _progression_mode(program, config)
    if succeeded:
        return previous_weight + _exercise_increment(exercise_key, config)
    # Hypertrophy uses double progression: weight increases only after all
    # sets reach the top of the configured range.  Missing the range repeats
    # the load rather than applying a strength-program deload.
    if mode == "double_progression":
        return previous_weight
    previous_failed = len(history) > 1 and not all(
        row["completed"] and not row["pain"]
        and float(row["actual_weight"] or 0) >= float(row["target_weight"] or 0)
        and (row["actual_reps"] or 0) >= (row["target_reps"] or 0)
        for row in history[1]
    )
    # One missed session repeats the load; two consecutive misses deload by
    # the configured amount.  Pain always keeps the load unchanged.
    if previous_failed and not any(row["pain"] for row in rows):
        pct = float(config.get("failure_deload_pct", 0.10))
        return max(0, round(previous_weight * (1 - min(max(pct, 0), .5)) * 2) / 2)
    return previous_weight


def growth_summary(conn, limit=4):
    """Derived read model from completed sets; no separate growth database."""
    with conn.cursor() as cur:
        cur.execute("""SELECT fs.exercise_key,fs.exercise_name,s.completed_at,fs.actual_weight,fs.actual_reps
                       FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
                       WHERE s.owner_key=%s AND s.status='completed' AND fs.completed AND NOT fs.pain
                       ORDER BY s.completed_at ASC,fs.created_at ASC""", (OWNER,))
        rows = _rows(cur)
    exercises = {}
    for row in rows:
        key = row["exercise_key"]
        weight = float(row["actual_weight"] or 0)
        reps = int(row["actual_reps"] or 0)
        item = exercises.setdefault(key, {"exercise_key": key, "exercise_name": row["exercise_name"],
                                          "best_weight": 0.0, "latest_weight": 0.0, "session_count": 0,
                                          "points": [], "_dates": set()})
        item["best_weight"] = max(item["best_weight"], weight)
        item["latest_weight"] = weight
        date_key = str(row["completed_at"])
        if date_key not in item["_dates"]:
            item["_dates"].add(date_key)
            item["session_count"] += 1
            item["points"].append({"at": date_key, "weight": weight, "volume": round(weight * reps, 1)})
        elif item["points"]:
            item["points"][-1]["weight"] = max(item["points"][-1]["weight"], weight)
            item["points"][-1]["volume"] += round(weight * reps, 1)
    result = []
    for item in exercises.values():
        item.pop("_dates", None)
        item["points"] = item["points"][-8:]
        result.append(item)
    return sorted(result, key=lambda item: (item["session_count"], item["best_weight"]), reverse=True)[:limit]


def longitudinal_growth_summary(conn):
    """Read-only past-versus-current summary from actual health records.

    A single measurement establishes a baseline; it is never presented as a
    change. This keeps the growth screen useful without demonstration values.
    """
    with conn.cursor() as cur:
        cur.execute(
            """SELECT recorded_date, weight_kg FROM health_body_metrics
               WHERE owner_key=%s AND weight_kg IS NOT NULL ORDER BY recorded_date ASC""",
            (OWNER,),
        )
        body_rows = _rows(cur)
        cur.execute(
            """SELECT fs.exercise_key, fs.exercise_name, s.completed_at,
                      MAX(fs.actual_weight) AS best_weight
               FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
               WHERE s.owner_key=%s AND s.status='completed' AND fs.completed AND NOT fs.pain
               GROUP BY fs.exercise_key, fs.exercise_name, s.completed_at
               ORDER BY s.completed_at ASC""",
            (OWNER,),
        )
        strength_rows = _rows(cur)
        cur.execute(
            """SELECT started_at, distance_km FROM health_cardio_sessions
               WHERE owner_key=%s ORDER BY started_at ASC""",
            (OWNER,),
        )
        cardio_rows = _rows(cur)

    cards = []
    if body_rows:
        first, latest = body_rows[0], body_rows[-1]
        comparable = len(body_rows) >= 2 and first["recorded_date"] != latest["recorded_date"]
        cards.append({"key": "body_weight", "label": "체중", "unit": "kg",
                      "baseline_value": float(first["weight_kg"]), "current_value": float(latest["weight_kg"]),
                      "change": round(float(latest["weight_kg"]) - float(first["weight_kg"]), 2) if comparable else None,
                      "baseline_at": str(first["recorded_date"]), "current_at": str(latest["recorded_date"]),
                      "status": "compared" if comparable else "baseline", "source": "신체 기록 실측"})

    strength_by_key = {}
    for row in strength_rows:
        strength_by_key.setdefault(row["exercise_key"], []).append(row)
    for key, records in strength_by_key.items():
        first, latest = records[0], records[-1]
        comparable = len(records) >= 2 and first["completed_at"] != latest["completed_at"]
        cards.append({"key": f"exercise_{key}", "label": first["exercise_name"], "unit": "kg",
                      "baseline_value": float(first["best_weight"]), "current_value": float(latest["best_weight"]),
                      "change": round(float(latest["best_weight"]) - float(first["best_weight"]), 2) if comparable else None,
                      "baseline_at": first["completed_at"].isoformat(), "current_at": latest["completed_at"].isoformat(),
                      "status": "compared" if comparable else "baseline", "source": "통증 없는 완료 세트"})

    if cardio_rows:
        first, latest = cardio_rows[0], cardio_rows[-1]
        total_distance = round(sum(float(row["distance_km"] or 0) for row in cardio_rows), 2)
        cards.append({"key": "running_total", "label": "러닝 누적", "unit": "km",
                      "baseline_value": float(first["distance_km"]), "current_value": total_distance,
                      "change": round(total_distance - float(first["distance_km"]), 2) if len(cardio_rows) >= 2 else None,
                      "baseline_at": first["started_at"].isoformat(), "current_at": latest["started_at"].isoformat(),
                      "status": "compared" if len(cardio_rows) >= 2 else "baseline",
                      "source": f"러닝 {len(cardio_rows)}회 실제 기록"})
    return {"cards": cards, "has_comparison": any(card["status"] == "compared" for card in cards)}


def weekly_summary(conn):
    since = _now() - timedelta(days=7)
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM fitness_sessions WHERE owner_key=%s AND status='completed' AND completed_at >= %s", (OWNER, since))
        sessions = int(cur.fetchone()[0] or 0)
        cur.execute("""SELECT CASE fs.exercise_key WHEN 'squat' THEN '하체' WHEN 'leg_press' THEN '하체'
                           WHEN 'bench_press' THEN '가슴' WHEN 'overhead_press' THEN '어깨' ELSE '등' END,
                           COALESCE(SUM(fs.actual_weight * fs.actual_reps),0)
                       FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
                       WHERE s.owner_key=%s AND s.status='completed' AND s.completed_at >= %s AND fs.completed
                       GROUP BY 1 ORDER BY 2 DESC""", (OWNER, since))
        areas = [{"area": row[0], "volume": float(row[1] or 0)} for row in cur.fetchall()]
    return {"completed_sessions": sessions, "areas": areas}


def _session_sets(conn, session_id):
    with conn.cursor() as cur:
        cur.execute("""SELECT id,exercise_key,exercise_name,set_number,target_weight,target_reps,
                       actual_weight,actual_reps,rpe,pain,completed,outcome,revision,updated_at FROM fitness_sets
                       WHERE session_id=%s ORDER BY exercise_name,set_number""", (session_id,))
        return _rows(cur)


def _session_summary(conn, session):
    """Read-only workout summary derived from completed set records."""
    with conn.cursor() as cur:
        cur.execute("""SELECT COUNT(*) FILTER (WHERE completed),
                              COALESCE(SUM(actual_weight * actual_reps) FILTER (WHERE completed), 0),
                              MIN(updated_at) FILTER (WHERE completed),
                              MAX(updated_at) FILTER (WHERE completed)
                       FROM fitness_sets WHERE session_id=%s""", (session["id"],))
        completed_sets, volume, first_set_at, last_set_at = cur.fetchone()
    duration = None
    duration_needs_review = False
    if first_set_at and last_set_at:
        recorded_duration = max(0, round((last_set_at - first_set_at).total_seconds() / 60))
        # Same-minute bulk entry has no trustworthy duration evidence.  A
        # realistic interval is shown; long intervals remain review-only.
        if 1 <= recorded_duration <= 240:
            duration = recorded_duration
        else:
            duration_needs_review = True
    elif session.get("started_at") and session.get("completed_at"):
        duration_needs_review = True
    return {"completed_sets": int(completed_sets or 0), "total_volume": float(volume or 0), "duration_minutes": duration,
            "duration_needs_review": duration_needs_review}


def _completion_comparison(conn, session):
    """Build a read-only, source-labelled comparison for a just-completed workout.

    The comparison is deliberately derived from completed set records rather
    than stored separately, so edits to a work-in-progress session cannot
    create a competing history or reward source.
    """
    current_sets = [item for item in _session_sets(conn, session["id"])
                    if item["completed"] and item["outcome"] == "completed"]
    by_exercise = {}
    for item in current_sets:
        bucket = by_exercise.setdefault(item["exercise_key"], {
            "exercise_key": item["exercise_key"],
            "exercise_name": item["exercise_name"], "max_weight": 0.0,
            "total_reps": 0, "volume": 0.0, "pain": False,
            "missed_reps": False,
        })
        weight = float(item["actual_weight"] or 0)
        reps = int(item["actual_reps"] or 0)
        bucket["max_weight"] = max(bucket["max_weight"], weight)
        bucket["total_reps"] += reps
        bucket["volume"] += weight * reps
        bucket["pain"] = bucket["pain"] or bool(item["pain"])
        bucket["missed_reps"] = bucket["missed_reps"] or reps < int(item["target_reps"] or 0)

    exercises = []
    with conn.cursor() as cur:
        for bucket in by_exercise.values():
            cur.execute("""SELECT s.id FROM fitness_sessions s
                           JOIN fitness_sets fs ON fs.session_id=s.id
                           WHERE s.owner_key=%s AND s.status='completed' AND s.id<>%s
                             AND fs.exercise_key=%s AND fs.completed AND fs.outcome='completed'
                           GROUP BY s.id, s.completed_at
                           ORDER BY s.completed_at DESC LIMIT 1""",
                        (OWNER, session["id"], bucket["exercise_key"]))
            previous = cur.fetchone()
            prior = None
            if previous:
                cur.execute("""SELECT COALESCE(MAX(actual_weight),0), COALESCE(SUM(actual_reps),0),
                                      COALESCE(SUM(actual_weight * actual_reps),0)
                               FROM fitness_sets
                               WHERE session_id=%s AND exercise_key=%s AND completed AND outcome='completed'""",
                            (previous[0], bucket["exercise_key"]))
                old = cur.fetchone()
                prior = {"max_weight": float(old[0] or 0), "total_reps": int(old[1] or 0),
                         "volume": float(old[2] or 0)}
            exercises.append({
                "exercise_key": bucket["exercise_key"], "exercise_name": bucket["exercise_name"],
                "current": {"max_weight": bucket["max_weight"], "total_reps": bucket["total_reps"],
                            "volume": round(bucket["volume"], 1)},
                "previous": prior,
                "delta": None if prior is None else {
                    "max_weight": round(bucket["max_weight"] - prior["max_weight"], 1),
                    "total_reps": bucket["total_reps"] - prior["total_reps"],
                    "volume": round(bucket["volume"] - prior["volume"], 1),
                },
                "pain": bucket["pain"], "missed_reps": bucket["missed_reps"],
            })
    pain_names = [item["exercise_name"] for item in exercises if item["pain"]]
    missed_names = [item["exercise_name"] for item in exercises if item["missed_reps"] and not item["pain"]]
    safety = ("통증 기록이 있어 다음 운동의 자동 증량을 보류합니다."
              if pain_names else
              "목표 반복을 채우지 못한 종목은 다음 운동에서 같은 중량을 우선합니다."
              if missed_names else
              "통증·반복 미달 없이 기록된 완료 세트 기준 결과입니다.")
    return {
        "source": "completed_fitness_sets",
        "total_volume": round(sum(item["current"]["volume"] for item in exercises), 1),
        "exercises": exercises,
        "pain_exercises": pain_names,
        "missed_rep_exercises": missed_names,
        "safety_note": safety,
    }


def _routine_for(conn, program):
    if program["program_type"] != "five_by_five":
        config = _parse_config(program["config"])
        exercises = config.get("exercises") or []
        if not exercises:
            return "나만의 루틴", []
        return config.get("routine_name", "나만의 루틴"), [
            (str(item["key"]), str(item.get("name") or item["key"]), int(item.get("sets", 3)), int(item.get("reps", 8)))
            for item in exercises if isinstance(item, dict) and item.get("key")
        ]
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM fitness_sessions WHERE program_id=%s", (program["id"],))
        count = cur.fetchone()[0]
    label = "a" if count % 2 == 0 else "b"
    config = _parse_config(program["config"])
    overrides = config.get("exercise_overrides") if isinstance(config.get("exercise_overrides"), dict) else {}
    routine = []
    for key, name, sets, reps in FIVE_BY_FIVE[label]:
        override = overrides.get(key) if isinstance(overrides.get(key), dict) else {}
        if override.get("enabled") is False:
            continue
        replacement_key = str(override.get("key") or key)
        replacement_name = str(override.get("name") or name)
        routine.append((replacement_key, replacement_name, sets, reps))
    return f"5×5 · {'A' if label == 'a' else 'B'} 운동", routine


def create_program(conn, payload):
    kind = str(payload.get("program_type", "")).strip()
    if kind not in PROGRAM_TYPES:
        raise ValueError("지원하지 않는 운동 프로그램입니다.")
    name = str(payload.get("name") or {"five_by_five": "5×5 근력", "powerlifting": "파워리프팅", "hypertrophy": "근비대", "custom": "나만의 루틴"}[kind]).strip()[:80]
    if not name:
        raise ValueError("프로그램 이름을 입력해 주세요.")
    config = payload.get("config") if isinstance(payload.get("config"), dict) else {}
    program_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM fitness_sessions WHERE owner_key=%s AND status='in_progress' LIMIT 1", (OWNER,))
        if cur.fetchone():
            raise ValueError("진행 중인 운동을 완료하거나 중단한 뒤 프로그램을 변경해 주세요.")
        cur.execute("UPDATE fitness_programs SET is_active=FALSE WHERE owner_key=%s AND is_active", (OWNER,))
        cur.execute("""INSERT INTO fitness_programs(id,owner_key,name,program_type,is_active,config)
                       VALUES(%s,%s,%s,%s,TRUE,%s::jsonb)""", (program_id, OWNER, name, kind, _json(config)))
    conn.commit()
    return get_dashboard(conn)


def start_session(conn, recovery=None):
    program = _active_program(conn)
    if not program:
        raise ValueError("먼저 운동 프로그램을 선택해 주세요.")
    with conn.cursor() as cur:
        cur.execute("""SELECT id FROM fitness_sessions WHERE owner_key=%s AND status='in_progress'
                       ORDER BY started_at DESC LIMIT 1""", (OWNER,))
        open_session = cur.fetchone()
    if open_session:
        return session_detail(conn, open_session[0])
    routine_name, routine = _routine_for(conn, program)
    if not routine:
        raise ValueError("이 프로그램에 운동 종목을 먼저 추가해 주세요.")
    session_id = str(uuid.uuid4())
    recovery = recovery if isinstance(recovery, dict) else {}
    snapshot = {
        "program_id": program["id"], "program_version": program["version"],
        "program_type": program["program_type"], "program_name": program["name"],
        "config": _parse_config(program["config"]), "routine_name": routine_name,
        "routine": [{"exercise_key": key, "exercise_name": name, "sets": sets, "reps": reps}
                    for key, name, sets, reps in routine],
    }
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO fitness_sessions(id,owner_key,program_id,program_version,routine_name,status,started_at,recovery,template_snapshot)
                       VALUES(%s,%s,%s,%s,%s,'in_progress',%s,%s::jsonb,%s::jsonb)""",
                    (session_id, OWNER, program["id"], program["version"], routine_name, _now(), _json(recovery), _json(snapshot)))
        for key, name, sets, reps in routine:
            weight = _next_weight(conn, program, key)
            for number in range(1, sets + 1):
                cur.execute("""INSERT INTO fitness_sets(id,session_id,exercise_key,exercise_name,set_number,target_weight,target_reps)
                               VALUES(%s,%s,%s,%s,%s,%s,%s)""",
                            (str(uuid.uuid4()), session_id, key, name, number, weight, reps))
        _event(cur, "session_started", session_id, after={"routine_name": routine_name, "template_snapshot": snapshot})
    conn.commit()
    return session_detail(conn, session_id)


def session_detail(conn, session_id):
    with conn.cursor() as cur:
        cur.execute("""SELECT id,program_id,routine_name,status,started_at,completed_at,notes,recovery,program_version,template_snapshot,ended_reason
                       FROM fitness_sessions WHERE id=%s AND owner_key=%s""", (session_id, OWNER))
        row = cur.fetchone()
        if not row:
            raise ValueError("운동 기록을 찾을 수 없습니다.")
        session = _row_dict(cur, row)
    session["sets"] = _session_sets(conn, session_id)
    with conn.cursor() as cur:
        cur.execute("""SELECT fs.exercise_key, MAX(fs.actual_weight)
                       FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
                       WHERE s.owner_key=%s AND s.program_id=%s AND s.status='completed'
                         AND fs.completed AND fs.actual_weight IS NOT NULL
                       GROUP BY fs.exercise_key""", (OWNER, session["program_id"]))
        session["previous_performance"] = {key: float(weight) for key, weight in cur.fetchall()}
    return session


def save_set(conn, session_id, payload):
    request_key = _request_key(payload)
    if _event_exists(conn, request_key):
        return session_detail(conn, session_id)
    set_id = str(payload.get("set_id") or "")
    outcome = str(payload.get("outcome") or "completed")
    if outcome not in {"completed", "skipped"}:
        raise ValueError("세트 결과를 확인해 주세요.")
    actual_weight = actual_reps = None
    if outcome == "completed":
        try:
            actual_weight = float(payload.get("actual_weight"))
            actual_reps = int(payload.get("actual_reps"))
        except (TypeError, ValueError):
            raise ValueError("실제 중량과 반복 수를 입력해 주세요.")
        if not (0 <= actual_weight <= 1000 and 0 <= actual_reps <= 100):
            raise ValueError("입력 범위를 확인해 주세요.")
    rpe = payload.get("rpe")
    if rpe in ("", None): rpe = None
    else:
        try: rpe = float(rpe)
        except (TypeError, ValueError): raise ValueError("RPE는 1부터 10 사이여야 합니다.")
        if not 1 <= rpe <= 10: raise ValueError("RPE는 1부터 10 사이여야 합니다.")
    expected_revision = payload.get("expected_revision")
    try:
        expected_revision = int(expected_revision)
    except (TypeError, ValueError):
        raise ValueError("오래된 운동 화면입니다. 새로고침한 뒤 다시 시도해 주세요.")
    with conn.cursor() as cur:
        cur.execute("""SELECT fs.actual_weight,fs.actual_reps,fs.rpe,fs.pain,fs.completed,fs.outcome,fs.revision
                       FROM fitness_sets fs JOIN fitness_sessions s ON fs.session_id=s.id
                       WHERE fs.id=%s AND fs.session_id=%s AND s.owner_key=%s AND s.status='in_progress' FOR UPDATE""",
                    (set_id, session_id, OWNER))
        row = cur.fetchone()
        if not row:
            raise ValueError("진행 중인 세트를 찾을 수 없습니다.")
        before = dict(zip(("actual_weight", "actual_reps", "rpe", "pain", "completed", "outcome", "revision"), row))
        if before["revision"] != expected_revision:
            raise ConflictError("다른 화면에서 기록이 변경되었습니다. 최신 기록을 불러온 뒤 다시 시도해 주세요.")
        if outcome == "completed":
            cur.execute("""SELECT MAX(fs.actual_weight)
                           FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
                           WHERE s.owner_key=%s AND s.status='completed' AND fs.exercise_key=(
                               SELECT exercise_key FROM fitness_sets WHERE id=%s)
                             AND fs.completed AND fs.actual_weight IS NOT NULL""", (OWNER, set_id))
            previous_weight = cur.fetchone()[0]
            if _requires_weight_confirmation(float(previous_weight) if previous_weight is not None else None, actual_weight) and not payload.get("confirm_unusual_weight"):
                raise ValueError(f"이전 실측 {float(previous_weight):g}kg과 크게 다른 {actual_weight:g}kg입니다. 입력값을 확인한 뒤 다시 저장해 주세요.")
        completed = outcome == "completed"
        cur.execute("""UPDATE fitness_sets SET actual_weight=%s,actual_reps=%s,rpe=%s,pain=%s,completed=%s,outcome=%s,
                       revision=revision+1,updated_at=%s WHERE id=%s RETURNING revision""",
                    (actual_weight, actual_reps, rpe, bool(payload.get("pain")), completed, outcome, _now(), set_id))
        revision = cur.fetchone()[0]
        after = {"actual_weight": actual_weight, "actual_reps": actual_reps, "rpe": rpe,
                 "pain": bool(payload.get("pain")), "completed": completed, "outcome": outcome, "revision": revision}
        _event(cur, "set_recorded", session_id, set_id, request_key, before, after)
    conn.commit()
    return session_detail(conn, session_id)


def clear_set(conn, session_id, payload):
    """Undo only an in-progress set entry; completed workout history is immutable."""
    request_key = _request_key(payload)
    if _event_exists(conn, request_key):
        return session_detail(conn, session_id)
    set_id = str(payload.get("set_id") or "")
    with conn.cursor() as cur:
        cur.execute("""SELECT fs.actual_weight,fs.actual_reps,fs.rpe,fs.pain,fs.completed,fs.outcome,fs.revision
                       FROM fitness_sets fs JOIN fitness_sessions s ON fs.session_id=s.id
                       WHERE fs.id=%s AND fs.session_id=%s AND s.owner_key=%s AND s.status='in_progress' FOR UPDATE""",
                    (set_id, session_id, OWNER))
        row = cur.fetchone()
        if not row:
            raise ValueError("진행 중인 세트만 기록을 삭제할 수 있습니다.")
        before = dict(zip(("actual_weight", "actual_reps", "rpe", "pain", "completed", "outcome", "revision"), row))
        cur.execute("""UPDATE fitness_sets SET actual_weight=NULL,actual_reps=NULL,rpe=NULL,pain=FALSE,completed=FALSE,
                       outcome='planned',revision=revision+1,updated_at=%s WHERE id=%s RETURNING revision""", (_now(), set_id))
        after = {"actual_weight": None, "actual_reps": None, "rpe": None, "pain": False,
                 "completed": False, "outcome": "planned", "revision": cur.fetchone()[0]}
        _event(cur, "set_cleared", session_id, set_id, request_key, before, after)
    conn.commit()
    return session_detail(conn, session_id)


def save_recovery(conn, session_id, payload):
    """Record optional, user-reported recovery context for the live session."""
    request_key = _request_key(payload)
    if _event_exists(conn, request_key):
        return session_detail(conn, session_id)
    sleep_hours = payload.get("sleep_hours")
    fatigue = payload.get("fatigue")
    try:
        sleep_hours = None if sleep_hours in (None, "") else round(float(sleep_hours), 1)
        fatigue = None if fatigue in (None, "") else int(fatigue)
    except (TypeError, ValueError):
        raise ValueError("수면 시간과 피로도 입력을 확인해 주세요.")
    if sleep_hours is not None and not 0 <= sleep_hours <= 24:
        raise ValueError("수면 시간은 0~24시간으로 입력해 주세요.")
    if fatigue is not None and not 1 <= fatigue <= 5:
        raise ValueError("피로도는 1~5로 선택해 주세요.")
    notes = str(payload.get("notes") or "").strip()[:500]
    with conn.cursor() as cur:
        cur.execute("""SELECT recovery FROM fitness_sessions WHERE id=%s AND owner_key=%s
                       AND status='in_progress' FOR UPDATE""", (session_id, OWNER))
        row = cur.fetchone()
        if not row:
            raise ValueError("진행 중인 운동을 찾을 수 없습니다.")
        before = _parse_config(row[0])
        after = dict(before)
        if sleep_hours is not None: after["sleep_hours"] = sleep_hours
        if fatigue is not None: after["fatigue"] = fatigue
        if notes: after["notes"] = notes
        cur.execute("UPDATE fitness_sessions SET recovery=%s::jsonb WHERE id=%s", (_json(after), session_id))
        _event(cur, "session_recovery_recorded", session_id, request_key=request_key, before=before, after=after)
    conn.commit()
    return session_detail(conn, session_id)


def complete_session(conn, session_id, notes="", request_key=""):
    request_key = _request_key({"request_key": request_key})
    if _event_exists(conn, request_key):
        return session_detail(conn, session_id)
    detail = session_detail(conn, session_id)
    if detail["status"] != "in_progress": return detail
    unresolved = [item for item in detail["sets"] if item["outcome"] == "planned"]
    recorded = [item for item in detail["sets"] if item["outcome"] == "completed"]
    if unresolved:
        raise ValueError("모든 세트에 완료 또는 건너뜀 결과를 남긴 뒤 운동을 끝내 주세요.")
    if not recorded:
        raise ValueError("완료한 세트가 없으면 운동 중단으로 남겨 주세요.")
    with conn.cursor() as cur:
        cur.execute("""UPDATE fitness_sessions SET status='completed',completed_at=%s,notes=%s
                       WHERE id=%s AND owner_key=%s AND status='in_progress'""", (_now(), str(notes)[:1000], session_id, OWNER))
        _event(cur, "session_completed", session_id, request_key=request_key,
               before={"status": "in_progress"}, after={"status": "completed", "notes": str(notes)[:1000]})
    conn.commit()
    detail = session_detail(conn, session_id)
    detail["completion_summary"] = _completion_comparison(conn, detail)
    quest_rewards = []
    try:
        from services.runtime.dashboard import life_rpg
        quest_rewards = life_rpg.auto_complete_quests_by_metric(conn, 'workout')
    except Exception:
        pass
    detail["quest_rewards"] = quest_rewards
    _notify_session_completed(detail)
    return detail


def _notify_session_completed(detail):
    """운동 완료 성과 요약을 Telegram으로 비동기/안전 발송합니다."""
    try:
        from scripts.send_telegram_alert import direct_send, load_token
        import os
        token_res = load_token()
        token = token_res[0] if isinstance(token_res, (tuple, list)) else token_res
        target_chat = os.environ.get("ALERT_RECIPIENT_CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID") or "5579592681"
        if not token or not target_chat:
            return

        completed_sets = [s for s in detail.get("sets", []) if s.get("outcome") == "completed"]
        if not completed_sets:
            return
        total_vol = sum((float(s.get("actual_weight") or 0) * int(s.get("actual_reps") or 0)) for s in completed_sets)
        by_ex = {}
        for s in completed_sets:
            by_ex.setdefault(s.get("exercise_name"), []).append(s)

        lines = [
            f"💪 <b>[HERMES] {detail.get('routine_name', '운동')} 완주!</b>",
            f"• 완료 세트: {len(completed_sets)}/{len(detail.get('sets', []))}세트",
            f"• 총 볼륨: {total_vol:,.1f}kg",
            ""
        ]
        for ex_name, s_list in by_ex.items():
            max_w = max(float(s.get("actual_weight") or 0) for s in s_list)
            reps_str = "/".join(str(s.get("actual_reps")) for s in s_list)
            lines.append(f"• <b>{ex_name}</b>: 최고 {max_w}kg ({len(s_list)}세트: {reps_str}회)")

        lines.append("\n오늘 운동 수고하셨습니다. 기록은 대시보드에 안전하게 보존되었습니다.")
        direct_send(token, target_chat, "\n".join(lines))
    except Exception as e:
        import logging
        logging.getLogger("fitness").warning("Failed to send fitness completion telegram summary: %s", e)


def abandon_session(conn, session_id, reason="", request_key=""):
    request_key = _request_key({"request_key": request_key})
    if _event_exists(conn, request_key):
        return session_detail(conn, session_id)
    detail = session_detail(conn, session_id)
    if detail["status"] != "in_progress":
        return detail
    reason = str(reason)[:1000]
    with conn.cursor() as cur:
        cur.execute("""UPDATE fitness_sessions SET status='abandoned',completed_at=%s,ended_reason=%s
                       WHERE id=%s AND owner_key=%s AND status='in_progress'""", (_now(), reason, session_id, OWNER))
        _event(cur, "session_abandoned", session_id, request_key=request_key,
               before={"status": "in_progress"}, after={"status": "abandoned", "reason": reason})
    conn.commit()
    return session_detail(conn, session_id)


def fasting_start(conn, payload):
    try: hours = int(payload.get("plan_hours", 14))
    except (TypeError, ValueError): raise ValueError("단식 시간을 확인해 주세요.")
    if hours not in FASTING_PLANS and not 8 <= hours <= 23: raise ValueError("8~23시간 또는 12·14·16시간으로 설정해 주세요.")
    with conn.cursor() as cur:
        cur.execute("SELECT id,plan_hours,started_at FROM fitness_fasting_records WHERE owner_key=%s AND ended_at IS NULL", (OWNER,))
        open_fast = cur.fetchone()
        if open_fast: return {"id": open_fast[0], "plan_hours": open_fast[1], "started_at": open_fast[2], "active": True}
        fast_id = str(uuid.uuid4())
        cur.execute("INSERT INTO fitness_fasting_records(id,owner_key,plan_hours,started_at) VALUES(%s,%s,%s,%s)", (fast_id, OWNER, hours, _now()))
        cur.execute("UPDATE fitness_settings SET fasting_plan_hours=%s,updated_at=%s WHERE owner_key=%s", (hours, _now(), OWNER))
    conn.commit()
    return fasting_status(conn)


def fasting_stop(conn, notes=""):
    with conn.cursor() as cur:
        cur.execute("""UPDATE fitness_fasting_records SET ended_at=%s,notes=%s WHERE id=(
                       SELECT id FROM fitness_fasting_records WHERE owner_key=%s AND ended_at IS NULL
                       ORDER BY started_at DESC LIMIT 1) RETURNING id""", (_now(), str(notes)[:1000], OWNER))
        if not cur.fetchone(): raise ValueError("진행 중인 단식이 없습니다.")
    conn.commit()
    return fasting_status(conn)


def fasting_status(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT fasting_plan_hours FROM fitness_settings WHERE owner_key=%s", (OWNER,))
        setting = cur.fetchone()
        cur.execute("""SELECT id,plan_hours,started_at,ended_at FROM fitness_fasting_records WHERE owner_key=%s
                       ORDER BY started_at DESC LIMIT 12""", (OWNER,))
        history = _rows(cur)
    active = next((item for item in history if item["ended_at"] is None), None)
    now = _now()
    if active:
        started = active["started_at"]
        expected_end = started + timedelta(hours=int(active["plan_hours"]))
        elapsed = max(0, int((now - started).total_seconds() // 60))
        active["expected_end_at"] = expected_end
        active["elapsed_minutes"] = elapsed
        active["remaining_minutes"] = max(0, int((expected_end - now).total_seconds() // 60))
        active["eating_window_hours"] = 24 - int(active["plan_hours"])
        active["schedule_basis"] = "실제 시작 시각 기준"
    return {"plan_hours": setting[0] if setting else 14, "active": active, "history": history}


def coach_advice(conn):
    with conn.cursor() as cur:
        cur.execute("""SELECT fs.exercise_name,fs.target_reps,fs.actual_reps,fs.pain,fs.completed,s.completed_at
                       FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
                       WHERE s.owner_key=%s AND s.status='completed' ORDER BY s.completed_at DESC,fs.created_at DESC LIMIT 80""", (OWNER,))
        rows = _rows(cur)
    pain = any(row["pain"] for row in rows[:20])
    misses = [row for row in rows[:20] if row["completed"] and (row["actual_reps"] or 0) < (row["target_reps"] or 0)]
    if pain:
        text = "통증이 기록된 세트가 있어 자동 증량을 보류합니다. 통증이 지속되거나 심하면 운동을 멈추고 의료진과 상담하세요."
    elif len(misses) >= 2:
        text = "최근 목표 반복을 채우지 못한 세트가 이어집니다. 다음 운동은 같은 중량으로 수행하고 수면·휴식·영양을 먼저 점검하세요."
    elif rows:
        text = "최근 완료 기록을 기준으로 다음 목표 중량을 규칙대로 계산했습니다. 실제 반복 수와 RPE를 계속 남기면 조언의 근거가 더 정확해집니다."
    else:
        text = "첫 운동을 기록하면 목표 달성 여부와 피로 기록을 근거로 다음 운동을 안내합니다."
    return {"source": "deterministic_record_review", "advice": text, "recorded_sets_reviewed": len(rows), "can_change_records": False}


def coach_context(conn):
    """Build a bounded, source-labelled snapshot for the read-only AI coach."""
    with conn.cursor() as cur:
        cur.execute("""SELECT s.routine_name,s.completed_at,fs.exercise_name,fs.target_weight,fs.target_reps,
                       fs.actual_weight,fs.actual_reps,fs.rpe,fs.pain,fs.completed
                       FROM fitness_sets fs JOIN fitness_sessions s ON s.id=fs.session_id
                       WHERE s.owner_key=%s AND s.status='completed'
                       ORDER BY s.completed_at DESC,fs.created_at DESC LIMIT 30""", (OWNER,))
        rows = _rows(cur)
    deterministic = coach_advice(conn)
    return {
        "source": "fitness_set_records",
        "deterministic_rule_review": deterministic["advice"],
        "records": rows,
        "guardrails": "AI is read-only. It must not alter exercise records or calculate target loads.",
    }



def body_metrics_summary(conn, days: int = 30):
    with conn.cursor() as cur:
        cur.execute(
            """SELECT recorded_date, weight_kg, skeletal_muscle_kg, body_fat_percent, waist_cm, notes, source
               FROM health_body_metrics
               WHERE owner_key = %s AND recorded_date >= CURRENT_DATE - (%s || ' days')::interval
               ORDER BY recorded_date ASC""",
            (OWNER, days)
        )
        rows = _rows(cur)
    
    weights = [float(r['weight_kg']) for r in rows if r.get('weight_kg') is not None]
    latest = rows[-1] if rows else None
    # A single value is a measurement, not a seven-day average.
    avg_7d = round(sum(weights[-7:]) / len(weights[-7:]), 2) if len(weights) >= 2 else None
    
    return {
        'recent_records': rows[-14:],
        'latest': latest,
        'moving_avg_7d_weight': avg_7d,
        'total_recorded_days': len(rows),
    }


def cardio_summary(conn, days: int = 30):
    with conn.cursor() as cur:
        cur.execute(
            """SELECT id, cardio_type, distance_km, duration_seconds, avg_pace_seconds, avg_heart_rate, calories_burned, started_at
               FROM health_cardio_sessions
               WHERE owner_key = %s AND started_at >= CURRENT_DATE - (%s || ' days')::interval
               ORDER BY started_at DESC""",
            (OWNER, days)
        )
        sessions = _rows(cur)
        # Personal records are lifetime read models.  A 5.02 km session is a
        # valid run and contributes to distance, but it is not silently
        # presented as an exact 5 km record.
        cur.execute(
            """SELECT distance_km, duration_seconds, avg_pace_seconds, started_at
               FROM health_cardio_sessions
               WHERE owner_key = %s
               ORDER BY started_at ASC""",
            (OWNER,)
        )
        lifetime_sessions = _rows(cur)
    
    total_km = sum(float(s['distance_km'] or 0) for s in sessions)
    total_sec = sum(int(s['duration_seconds'] or 0) for s in sessions)
    for session in sessions:
        has_duration = int(session['duration_seconds'] or 0) > 0
        session['duration_status'] = 'recorded' if has_duration else 'missing'
        session['pace_status'] = 'recorded' if int(session['avg_pace_seconds'] or 0) > 0 else 'unavailable'
    personal_records = []
    for target_km in (1, 3, 5, 10):
        exact_runs = [
            row for row in lifetime_sessions
            if abs(float(row['distance_km'] or 0) - target_km) <= 0.01
            and int(row['duration_seconds'] or 0) > 0
        ]
        best = min(exact_runs, key=lambda row: int(row['duration_seconds'])) if exact_runs else None
        personal_records.append({
            'target_km': target_km,
            'status': 'recorded' if best else 'pending',
            'duration_seconds': int(best['duration_seconds']) if best else None,
            'started_at': best['started_at'] if best else None,
            'source': '정확한 거리·시간 기록' if best else '정확한 거리 기록 대기',
        })
    longest = max(lifetime_sessions, key=lambda row: float(row['distance_km'] or 0), default=None)
    pace_sessions = [row for row in lifetime_sessions if int(row['avg_pace_seconds'] or 0) > 0]
    best_average_pace = min(pace_sessions, key=lambda row: int(row['avg_pace_seconds'])) if pace_sessions else None
    
    return {
        'recent_sessions': sessions[:10],
        'total_distance_km': round(total_km, 2),
        'total_duration_minutes': round(total_sec / 60, 1),
        'total_count': len(sessions),
        'incomplete_time_count': sum(1 for session in sessions if session['duration_status'] == 'missing'),
        'personal_records': personal_records,
        'longest_distance_km': round(float(longest['distance_km']), 2) if longest else None,
        'longest_distance_at': longest['started_at'] if longest else None,
        'best_average_pace_seconds': int(best_average_pace['avg_pace_seconds']) if best_average_pace else None,
        'best_average_pace_at': best_average_pace['started_at'] if best_average_pace else None,
    }


def save_body_metrics(conn, payload):
    recorded_date = str(payload.get('recorded_date') or '').strip()
    if not recorded_date:
        recorded_date = _today().isoformat()
    weight = payload.get('weight_kg')
    weight_kg = float(weight) if weight is not None and str(weight).strip() != '' else None
    muscle = payload.get('skeletal_muscle_kg')
    muscle_kg = float(muscle) if muscle is not None and str(muscle).strip() != '' else None
    fat = payload.get('body_fat_percent')
    fat_pct = float(fat) if fat is not None and str(fat).strip() != '' else None
    waist = payload.get('waist_cm')
    waist_cm = float(waist) if waist is not None and str(waist).strip() != '' else None
    notes = str(payload.get('notes') or '').strip()
    source = str(payload.get('source') or 'manual').strip()

    rec_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO health_body_metrics (id, owner_key, recorded_date, weight_kg, skeletal_muscle_kg, body_fat_percent, waist_cm, notes, source)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (owner_key, recorded_date)
               DO UPDATE SET weight_kg = EXCLUDED.weight_kg,
                             skeletal_muscle_kg = EXCLUDED.skeletal_muscle_kg,
                             body_fat_percent = EXCLUDED.body_fat_percent,
                             waist_cm = EXCLUDED.waist_cm,
                             notes = EXCLUDED.notes,
                             source = EXCLUDED.source""",
            (rec_id, OWNER, recorded_date, weight_kg, muscle_kg, fat_pct, waist_cm, notes, source)
        )
    conn.commit()
    return body_metrics_summary(conn)


def save_cardio_session(conn, payload):
    cardio_type = str(payload.get('cardio_type') or 'outdoor_run').strip()
    distance_km = float(payload.get('distance_km') or 0)
    duration_seconds = int(payload.get('duration_seconds') or 0)
    avg_pace_seconds = int(payload.get('avg_pace_seconds') or 0) if payload.get('avg_pace_seconds') else None
    avg_heart_rate = int(payload.get('avg_heart_rate') or 0) if payload.get('avg_heart_rate') else None
    calories_burned = int(payload.get('calories_burned') or 0) if payload.get('calories_burned') else None
    notes = str(payload.get('notes') or '').strip()
    source = str(payload.get('source') or 'manual').strip()
    started_at = payload.get('started_at') or _now()

    rec_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO health_cardio_sessions (id, owner_key, cardio_type, distance_km, duration_seconds, avg_pace_seconds, avg_heart_rate, calories_burned, notes, source, started_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (rec_id, OWNER, cardio_type, distance_km, duration_seconds, avg_pace_seconds, avg_heart_rate, calories_burned, notes, source, started_at)
        )
    conn.commit()
    return cardio_summary(conn)


def complete_missing_cardio_duration(conn, payload):
    """Fill only a missing duration; never overwrite a measured run."""
    record_id = str(payload.get('id') or '').strip()
    try:
        duration_seconds = int(payload.get('duration_seconds') or 0)
    except (TypeError, ValueError):
        raise ValueError("운동 시간을 확인해 주세요.")
    if not record_id:
        raise ValueError("보완할 러닝 기록을 찾지 못했습니다.")
    if not 1 <= duration_seconds <= 24 * 60 * 60:
        raise ValueError("운동 시간은 1초에서 24시간 사이로 입력해 주세요.")
    with conn.cursor() as cur:
        cur.execute(
            """SELECT id, distance_km, duration_seconds, avg_pace_seconds
               FROM health_cardio_sessions WHERE id=%s AND owner_key=%s FOR UPDATE""",
            (record_id, OWNER),
        )
        row = cur.fetchone()
        if not row:
            raise ValueError("러닝 기록을 찾지 못했습니다.")
        before = _row_dict(cur, row)
        if int(before['duration_seconds'] or 0) > 0:
            raise ConflictError("이미 시간이 기록된 러닝입니다. 기존 기록은 덮어쓰지 않았습니다.")
        distance_km = float(before['distance_km'] or 0)
        if distance_km <= 0:
            raise ValueError("거리 정보가 없어 시간을 보완할 수 없습니다.")
        avg_pace_seconds = round(duration_seconds / distance_km)
        cur.execute(
            """UPDATE health_cardio_sessions
               SET duration_seconds=%s, avg_pace_seconds=%s
               WHERE id=%s AND owner_key=%s AND COALESCE(duration_seconds, 0)=0""",
            (duration_seconds, avg_pace_seconds, record_id, OWNER),
        )
        if cur.rowcount != 1:
            raise ConflictError("다른 화면에서 이미 시간이 기록되었습니다. 새로고침 후 확인해 주세요.")
    conn.commit()
    return cardio_summary(conn)


def _optional_number(payload, key, minimum=0, maximum=1000000):
    value = payload.get(key)
    if value is None or str(value).strip() == '':
        return None
    number = float(value)
    if not minimum <= number <= maximum:
        raise ValueError('건강 기록 값이 범위를 벗어났습니다.')
    return number


def health_activity_summary(conn, days: int = 30):
    with conn.cursor() as cur:
        cur.execute(
            """SELECT recorded_date, source, basal_energy_kcal, total_energy_kcal,
                      step_count, resting_heart_rate, average_heart_rate, weight_kg,
                      sleep_minutes, workout_count, synced_at
               FROM health_daily_activity
               WHERE owner_key=%s AND recorded_date >= CURRENT_DATE - (%s || ' days')::interval
               ORDER BY recorded_date ASC""",
            (OWNER, days),
        )
        rows = _rows(cur)
    return {
        'recent_records': rows[-14:],
        'latest': rows[-1] if rows else None,
        'total_recorded_days': len(rows),
        'source_label': '휴대전화 건강 기록',
    }


def save_health_daily_activity(conn, payload):
    """Store phone health data separately from manual records.

    Manual body records are never overwritten. A synced weight is copied to
    the body table only when that date has no existing record.
    """
    recorded_date = str(payload.get('recorded_date') or '').strip()
    if not recorded_date:
        raise ValueError('건강 기록 날짜가 필요합니다.')
    source = str(payload.get('source') or 'health_connect').strip()[:80]
    values = {
        'basal_energy_kcal': _optional_number(payload, 'basal_energy_kcal', 0, 20000),
        'total_energy_kcal': _optional_number(payload, 'total_energy_kcal', 0, 30000),
        'step_count': _optional_number(payload, 'step_count', 0, 300000),
        'resting_heart_rate': _optional_number(payload, 'resting_heart_rate', 20, 240),
        'average_heart_rate': _optional_number(payload, 'average_heart_rate', 20, 260),
        'weight_kg': _optional_number(payload, 'weight_kg', 20, 400),
        'sleep_minutes': _optional_number(payload, 'sleep_minutes', 0, 2880),
        'workout_count': _optional_number(payload, 'workout_count', 0, 100),
    }
    if all(value is None for value in values.values()):
        raise ValueError('저장할 건강 기록이 없습니다.')
    raw = payload.get('raw') if isinstance(payload.get('raw'), dict) else {}
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO health_daily_activity (
                   owner_key, recorded_date, source, basal_energy_kcal,
                   total_energy_kcal, step_count, resting_heart_rate,
                   average_heart_rate, weight_kg, sleep_minutes, workout_count,
                   synced_at, raw)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),%s::jsonb)
               ON CONFLICT (owner_key, recorded_date, source)
               DO UPDATE SET basal_energy_kcal=EXCLUDED.basal_energy_kcal,
                             total_energy_kcal=EXCLUDED.total_energy_kcal,
                             step_count=EXCLUDED.step_count,
                             resting_heart_rate=EXCLUDED.resting_heart_rate,
                             average_heart_rate=EXCLUDED.average_heart_rate,
                             weight_kg=EXCLUDED.weight_kg,
                             sleep_minutes=EXCLUDED.sleep_minutes,
                             workout_count=EXCLUDED.workout_count,
                             synced_at=NOW(), raw=EXCLUDED.raw""",
            (OWNER, recorded_date, source, values['basal_energy_kcal'],
             values['total_energy_kcal'],
             int(values['step_count']) if values['step_count'] is not None else None,
             values['resting_heart_rate'], values['average_heart_rate'],
             values['weight_kg'],
             int(values['sleep_minutes']) if values['sleep_minutes'] is not None else None,
             int(values['workout_count']) if values['workout_count'] is not None else None,
             _json(raw)),
        )
        if values['weight_kg'] is not None:
            cur.execute(
                """INSERT INTO health_body_metrics
                       (id, owner_key, recorded_date, weight_kg, notes, source)
                   VALUES (%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (owner_key, recorded_date) DO NOTHING""",
                (str(uuid.uuid4()), OWNER, recorded_date, values['weight_kg'],
                 '휴대전화 건강 기록에서 자동으로 가져옴', source),
            )
        for workout in payload.get('workouts') or []:
            if not isinstance(workout, dict):
                continue
            external_id = str(workout.get('external_id') or '').strip()[:200]
            started_at = workout.get('started_at')
            distance_km = _optional_number(workout, 'distance_km', 0, 1000)
            if not external_id or not started_at or not distance_km:
                continue
            duration = _optional_number(workout, 'duration_seconds', 0, 86400)
            avg_hr = _optional_number(workout, 'avg_heart_rate', 20, 260)
            calories = _optional_number(workout, 'calories_burned', 0, 20000)
            pace = round(duration / distance_km) if duration else None
            cur.execute(
                """INSERT INTO health_cardio_sessions
                       (id, owner_key, cardio_type, distance_km, duration_seconds,
                        avg_pace_seconds, avg_heart_rate, calories_burned, notes,
                        source, started_at, external_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (owner_key, source, external_id)
                   WHERE external_id IS NOT NULL DO NOTHING""",
                (str(uuid.uuid4()), OWNER,
                 str(workout.get('cardio_type') or 'outdoor_run')[:80],
                 distance_km, int(duration or 0), pace,
                 int(avg_hr) if avg_hr is not None else None,
                 int(calories) if calories is not None else None,
                 '휴대전화 건강 기록에서 자동으로 가져옴', source,
                 started_at, external_id),
            )
    conn.commit()
    return health_activity_summary(conn)


def diet_summary(conn, date_str: str | None = None):
    if not date_str:
        date_str = _today().isoformat()
    with conn.cursor() as cur:
        cur.execute(
            """SELECT id, recorded_date, meal_type, meal_name, calories, protein_g, carbs_g, fat_g, notes, source, created_at
               FROM health_diet_logs
               WHERE owner_key = %s AND recorded_date = %s
               ORDER BY created_at ASC""",
            (OWNER, date_str)
        )
        logs = _rows(cur)

    total_calories = sum(int(l['calories'] or 0) for l in logs)
    total_protein = sum(float(l['protein_g'] or 0) for l in logs)
    total_carbs = sum(float(l['carbs_g'] or 0) for l in logs)
    total_fat = sum(float(l['fat_g'] or 0) for l in logs)

    # 최근 7일 일별 단백질 통계 (시각화용)
    since_7d = (_today() - timedelta(days=6)).isoformat()
    with conn.cursor() as cur:
        cur.execute(
            """SELECT recorded_date, COALESCE(SUM(protein_g), 0), COALESCE(SUM(calories), 0)
               FROM health_diet_logs
               WHERE owner_key = %s AND recorded_date >= %s
               GROUP BY recorded_date ORDER BY recorded_date ASC""",
            (OWNER, since_7d)
        )
        history_7d = [{'date': r[0], 'protein_g': round(float(r[1] or 0), 1), 'calories': int(r[2] or 0)} for r in cur.fetchall()]

    return {
        'date': date_str,
        'logs': logs,
        'total_calories': total_calories,
        'total_protein_g': round(total_protein, 1),
        'total_carbs_g': round(total_carbs, 1),
        'total_fat_g': round(total_fat, 1),
        'target_protein_g': 140.0,
        'history_7d': history_7d,
    }


def weekly_compound_summary(conn, days: int = 7):
    """최근 N일(기본 7일)간의 라이프 복리 종합 건강 지표(근력, 러닝, 단식, 영양, 체중)를 종합 요약합니다."""
    since = _now() - timedelta(days=days)
    since_date = (_today() - timedelta(days=days)).isoformat()
    
    with conn.cursor() as cur:
        # 1. 근력 운동 세션 및 볼륨
        cur.execute(
            """SELECT COUNT(*), COALESCE(SUM(fs.actual_weight * fs.actual_reps), 0)
               FROM fitness_sessions s
               JOIN fitness_sets fs ON s.id = fs.session_id
               WHERE s.owner_key = %s AND s.status = 'completed' AND s.completed_at >= %s AND fs.completed""",
            (OWNER, since)
        )
        row = cur.fetchone()
        strength_vol = float(row[1] or 0)
        
        cur.execute(
            "SELECT COUNT(*) FROM fitness_sessions WHERE owner_key = %s AND status = 'completed' AND completed_at >= %s",
            (OWNER, since)
        )
        strength_sessions = int(cur.fetchone()[0] or 0)

        # 2. 유산소/러닝 거리 및 시간
        cur.execute(
            """SELECT COUNT(*), COALESCE(SUM(distance_km), 0), COALESCE(SUM(duration_seconds), 0)
               FROM health_cardio_sessions
               WHERE owner_key = %s AND started_at >= %s""",
            (OWNER, since)
        )
        c_row = cur.fetchone()
        cardio_count = int(c_row[0] or 0)
        cardio_km = float(c_row[1] or 0)
        cardio_sec = int(c_row[2] or 0)

        # 3. 간헐적 단식 완주 횟수 (ended_at 존재 및 최소 10시간 이상 유지)
        cur.execute(
            """SELECT COUNT(*)
               FROM fitness_fasting_records
               WHERE owner_key = %s AND started_at >= %s AND ended_at IS NOT NULL
                 AND EXTRACT(EPOCH FROM (ended_at - started_at)) / 3600 >= 10""",
            (OWNER, since)
        )
        fasting_success_days = int(cur.fetchone()[0] or 0)

        # 4. 영양 및 단백질 섭취 평균
        cur.execute(
            """SELECT recorded_date, SUM(protein_g), SUM(calories)
               FROM health_diet_logs
               WHERE owner_key = %s AND recorded_date >= %s
               GROUP BY recorded_date""",
            (OWNER, since_date)
        )
        diet_rows = cur.fetchall()
        diet_recorded_days = len(diet_rows)
        avg_protein = round(sum(float(r[1] or 0) for r in diet_rows) / diet_recorded_days, 1) if diet_recorded_days > 0 else 0.0
        avg_calories = round(sum(int(r[2] or 0) for r in diet_rows) / diet_recorded_days) if diet_recorded_days > 0 else 0

        # 5. 체중 추이
        cur.execute(
            """SELECT recorded_date, weight_kg
               FROM health_body_metrics
               WHERE owner_key = %s AND recorded_date >= %s AND weight_kg IS NOT NULL
               ORDER BY recorded_date ASC""",
            (OWNER, since_date)
        )
        weight_rows = cur.fetchall()
        start_weight = float(weight_rows[0][1]) if weight_rows else None
        end_weight = float(weight_rows[-1][1]) if weight_rows else None
        weight_diff = round(end_weight - start_weight, 2) if (start_weight is not None and end_weight is not None) else None

        # Recovery is voluntary context.  Its absence is not a failure and is
        # especially not a penalty on shift-rest days.
        cur.execute(
            """SELECT COUNT(*), AVG((recovery->>'sleep_hours')::numeric)
               FROM fitness_sessions
               WHERE owner_key=%s AND started_at >= %s
                 AND recovery ? 'sleep_hours'""",
            (OWNER, since)
        )
        recovery_count, average_sleep_hours = cur.fetchone()
        recovery_count = int(recovery_count or 0)
        average_sleep_hours = round(float(average_sleep_hours), 1) if average_sleep_hours is not None else None

    # This is a plan-practice score, not a health diagnosis.  Missing data is
    # explicitly unassessed: it must never become a silent zero or a rest-day
    # penalty.  The headline is normalized only across components with real
    # evidence, while coverage shows how much of the 100-point rubric exists.
    components = [
        {"key": "exercise", "label": "운동 실천", "max_points": 30,
         "points": min(30, int((strength_sessions / 3.0) * 20 + (cardio_km / 10.0) * 10)) if (strength_sessions or cardio_count) else None,
         "evidence": f"근력 {strength_sessions}회 · 유산소 {cardio_km:.2f}km" if (strength_sessions or cardio_count) else "운동 기록 없음", "status": "evaluated" if (strength_sessions or cardio_count) else "unassessed"},
        {"key": "nutrition", "label": "영양 관리", "max_points": 20,
         "points": min(20, int((avg_protein / 120.0) * 20)) if diet_recorded_days else None,
         "evidence": f"{diet_recorded_days}일 기록 · 평균 단백질 {avg_protein:g}g" if diet_recorded_days else "식단 기록 없음", "status": "evaluated" if diet_recorded_days else "unassessed"},
        {"key": "recovery", "label": "수면·회복", "max_points": 25,
         "points": min(25, int((average_sleep_hours / 7.0) * 25)) if recovery_count else None,
         "evidence": f"{recovery_count}회 기록 · 평균 수면 {average_sleep_hours:g}시간" if recovery_count else "회복 기록 없음 · 휴식일 감점 없음", "status": "evaluated" if recovery_count else "unassessed"},
        {"key": "routine", "label": "생활 습관", "max_points": 15,
         "points": min(15, int((fasting_success_days / 5.0) * 15)) if fasting_success_days else None,
         "evidence": f"10시간 이상 단식 {fasting_success_days}일" if fasting_success_days else "단식 기록 없음", "status": "evaluated" if fasting_success_days else "unassessed"},
        {"key": "consistency", "label": "꾸준한 기록", "max_points": 10,
         "points": min(10, int((sum(bool(v) for v in (strength_sessions or cardio_count, diet_recorded_days, recovery_count, fasting_success_days)) / 4.0) * 10)) if any((strength_sessions or cardio_count, diet_recorded_days, recovery_count, fasting_success_days)) else None,
         "evidence": "이번 주 기록 영역을 기준으로 계산" if any((strength_sessions or cardio_count, diet_recorded_days, recovery_count, fasting_success_days)) else "평가할 기록 없음", "status": "evaluated" if any((strength_sessions or cardio_count, diet_recorded_days, recovery_count, fasting_success_days)) else "unassessed"},
    ]
    assessed_max = sum(item["max_points"] for item in components if item["status"] == "evaluated")
    earned_points = sum(item["points"] or 0 for item in components if item["status"] == "evaluated")
    compound_health_score = round((earned_points / assessed_max) * 100) if assessed_max else None
    coverage_pct = assessed_max
    compound_grade = "미평가" if not assessed_max else ("참고" if coverage_pct < 50 else ("S" if compound_health_score >= 90 else ("A" if compound_health_score >= 75 else ("B" if compound_health_score >= 50 else "C"))))
    component_by_key = {item["key"]: item for item in components}
    # One small next step is more useful than treating a partial score as a
    # generic failure.  This is derived from the same evidence as the score;
    # it neither writes a record nor starts a health routine on the user's
    # behalf.
    if component_by_key["recovery"]["status"] == "unassessed":
        next_action = {
            "key": "recovery",
            "title": "오늘의 회복 기록",
            "description": "진행 중인 운동에 수면과 피로를 남기면 회복 항목이 평가됩니다.",
            "button_label": "회복 기록하기",
        }
    elif component_by_key["nutrition"]["status"] == "unassessed":
        next_action = {
            "key": "nutrition",
            "title": "오늘의 식단 한 건",
            "description": "먹은 식사 하나만 남기면 영양 항목이 평가됩니다.",
            "button_label": "식단 기록하기",
        }
    elif component_by_key["routine"]["status"] == "unassessed":
        next_action = {
            "key": "routine",
            "title": "생활 습관 확인",
            "description": "단식은 선택 기록입니다. 계획한 날에만 시작·완료를 남겨보세요.",
            "button_label": "단식 화면 보기",
        }
    elif component_by_key["exercise"]["status"] == "unassessed":
        next_action = {
            "key": "exercise",
            "title": "오늘의 운동 기록",
            "description": "운동 또는 러닝을 한 번 기록하면 운동 실천 항목이 평가됩니다.",
            "button_label": "운동 화면 보기",
        }
    else:
        evaluated = [item for item in components if item["status"] == "evaluated" and item["max_points"]]
        weakest = min(evaluated, key=lambda item: (item["points"] or 0) / item["max_points"])
        next_action = {
            "key": weakest["key"],
            "title": f"{weakest['label']} 한 걸음",
            "description": f"이번 주 {weakest['label']} 기록을 한 번 더 남겨 현재 흐름을 이어가세요.",
            "button_label": "기록 화면 보기",
        }

    return {
        'days': days,
        'strength_sessions': strength_sessions,
        'strength_volume_kg': round(strength_vol, 1),
        'cardio_count': cardio_count,
        'cardio_km': round(cardio_km, 2),
        'cardio_duration_minutes': round(cardio_sec / 60, 1),
        'fasting_success_days': fasting_success_days,
        'diet_recorded_days': diet_recorded_days,
        'avg_protein_g': avg_protein,
        'avg_calories': avg_calories,
        'start_weight': start_weight,
        'end_weight': end_weight,
        'weight_diff': weight_diff,
        'compound_score': compound_health_score,
        'compound_grade': compound_grade,
        'assessment_coverage_points': assessed_max,
        'assessment_coverage_pct': coverage_pct,
        'assessment_components': components,
        'assessment_note': '기록이 없는 항목은 0점이 아닌 미평가입니다. 비번·휴무의 운동 미기록은 감점하지 않습니다.',
        'next_action': next_action,
    }


def save_diet_log(conn, payload):
    recorded_date = str(payload.get('recorded_date') or '').strip()
    if not recorded_date:
        recorded_date = _today().isoformat()
    meal_type = str(payload.get('meal_type') or 'snack').strip()
    meal_name = str(payload.get('meal_name') or '').strip()
    cal = payload.get('calories')
    calories = int(cal) if cal is not None and str(cal).strip() != '' else None
    prot = payload.get('protein_g')
    protein_g = float(prot) if prot is not None and str(prot).strip() != '' else None
    notes = str(payload.get('notes') or '').strip()
    source = str(payload.get('source') or 'manual').strip()

    rec_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO health_diet_logs (id, owner_key, recorded_date, meal_type, meal_name, calories, protein_g, notes, source)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (rec_id, OWNER, recorded_date, meal_type, meal_name, calories, protein_g, notes, source)
        )
    conn.commit()
    return diet_summary(conn, recorded_date)

def delete_diet_log(conn, payload):
    log_id = str(payload.get('id') or '').strip()
    if not log_id:
        raise ValueError("삭제할 식단 ID가 필요합니다.")
    recorded_date = None
    with conn.cursor() as cur:
        cur.execute("SELECT recorded_date FROM health_diet_logs WHERE id = %s AND owner_key = %s", (log_id, OWNER))
        row = cur.fetchone()
        if row:
            recorded_date = str(row[0])
            cur.execute("DELETE FROM health_diet_logs WHERE id = %s AND owner_key = %s", (log_id, OWNER))
    conn.commit()
    return diet_summary(conn, recorded_date or _today().isoformat())

def get_dashboard(conn):
    program = _active_program(conn)
    with conn.cursor() as cur:
        cur.execute("""SELECT id,routine_name,status,started_at,completed_at FROM fitness_sessions WHERE owner_key=%s
                       ORDER BY started_at DESC LIMIT 12""", (OWNER,))
        sessions = _rows(cur)
        cur.execute("SELECT id,name,program_type,version,is_active,config FROM fitness_programs WHERE owner_key=%s AND archived_at IS NULL ORDER BY created_at DESC", (OWNER,))
        programs = _rows(cur)
    for session in sessions:
        if session["status"] == "completed":
            session["summary"] = _session_summary(conn, session)
    active_session = next((item for item in sessions if item["status"] == "in_progress"), None)
    detail = session_detail(conn, active_session["id"]) if active_session else None
    upcoming = None
    if program and not detail:
        routine_name, routine = _routine_for(conn, program)
        upcoming = {
            "routine_name": routine_name,
            "exercises": [
                {"exercise_key": key, "exercise_name": name, "sets": sets, "reps": reps}
                for key, name, sets, reps in routine
            ],
        }
    return {"program": program, "programs": programs, "active_session": detail, "recent_sessions": sessions,
            "upcoming": upcoming, "fasting": fasting_status(conn), "coach": coach_advice(conn), "growth": growth_summary(conn), "growth_journey": longitudinal_growth_summary(conn), "weekly": weekly_summary(conn),
            "weekly_compound": weekly_compound_summary(conn, 7),
            "body_metrics": body_metrics_summary(conn), "cardio": cardio_summary(conn), "health_activity": health_activity_summary(conn), "diet": diet_summary(conn)}
