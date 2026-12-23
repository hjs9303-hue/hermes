"""Hermes AI Workout Coach & Progression Engine.

Pure deterministic logic for:
- Determining Today's Workout routine (A or B based on past history)
- Checking completion of 5x5, reps_first, range_top
- Automatic progressive overload calculation
- Muscle fatigue / consecutive failure safety guards
- Generating AI Coach advice prompt & fallback rule-based advice
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional, Tuple


# Default A/B program definitions
# A: 스쿼트 5x5, 벤치프레스 5x5, 턱걸이 3x6~10, 시티드 로우 3x8~12
# B: 스쿼트 5x5, 오버헤드 프레스 5x5, 턱걸이 또는 랫풀다운 3x6~10, 레그컬 3x10~15
ROUTINE_A = [
    {"name": "스쿼트", "type": "5x5", "sets": 5, "min_reps": 5, "max_reps": 5, "inc": 2.5},
    {"name": "벤치프레스", "type": "5x5", "sets": 5, "min_reps": 5, "max_reps": 5, "inc": 2.5},
    {"name": "턱걸이", "type": "reps_first", "sets": 3, "min_reps": 6, "max_reps": 10, "inc": 1.0},
    {"name": "시티드 로우", "type": "range_top", "sets": 3, "min_reps": 8, "max_reps": 12, "inc": 2.5},
]

ROUTINE_B = [
    {"name": "스쿼트", "type": "5x5", "sets": 5, "min_reps": 5, "max_reps": 5, "inc": 2.5},
    {"name": "오버헤드 프레스", "type": "5x5", "sets": 5, "min_reps": 5, "max_reps": 5, "inc": 2.5},
    {"name": "랫풀다운", "type": "range_top", "sets": 3, "min_reps": 6, "max_reps": 10, "inc": 2.5},
    {"name": "레그컬", "type": "range_top", "sets": 3, "min_reps": 10, "max_reps": 15, "inc": 2.5},
]


def evaluate_exercise_progression(
    exercise_name: str,
    progression_type: str,
    target_weight: float,
    target_sets: int,
    min_reps: int,
    max_reps: int,
    increment: float,
    logged_sets: List[Dict[str, Any]],
    pain_reported: bool = False,
    notes: str = ""
) -> Dict[str, Any]:
    """
    Evaluates whether an exercise succeeded and calculates next target weight/reps.
    
    progression_type:
      - '5x5': All target_sets must reach actual_reps >= 5 at actual_weight >= target_weight.
               If all pass -> weight + increment. If fail -> maintain weight.
      - 'reps_first' (e.g. 턱걸이): If actual_reps >= max_reps in all sets -> increment weight (+1~2.5kg or reps).
               Otherwise target the next rep level.
      - 'range_top' (e.g. 시티드 로우, 랫풀다운, 레그컬): If all sets achieve max_reps -> weight + increment.
               Otherwise maintain weight and focus on rep progression.
               
    Safety rule: If pain_reported is True, DO NOT increase weight regardless of success.
    """
    if not logged_sets:
        return {
            "success": False,
            "next_weight": target_weight,
            "next_reps_min": min_reps,
            "next_reps_max": max_reps,
            "reason": "기록된 세트가 없습니다."
        }

    # Analyze sets
    completed_sets_count = 0
    all_reps_hit_target = True
    all_reps_hit_max = True
    min_actual_reps = 999
    
    for s in logged_sets:
        act_weight = float(s.get("actual_weight", 0.0))
        act_reps = int(s.get("actual_reps", 0))
        is_done = bool(s.get("is_completed", True))
        
        if is_done and act_weight >= target_weight:
            completed_sets_count += 1
            if act_reps < min_reps:
                all_reps_hit_target = False
            if act_reps < max_reps:
                all_reps_hit_max = False
            if act_reps < min_actual_reps:
                min_actual_reps = act_reps
        else:
            all_reps_hit_target = False
            all_reps_hit_max = False

    is_success = False
    next_weight = target_weight
    reason = ""

    if pain_reported:
        is_success = False
        next_weight = target_weight
        reason = "통증 또는 불편함이 보고되어 안전을 위해 증량을 보류하고 자세 점검을 권장합니다."
    elif progression_type == "5x5":
        if completed_sets_count >= target_sets and all_reps_hit_target:
            is_success = True
            next_weight = round(target_weight + increment, 2)
            reason = f"5×5 목표 완수! 다음 목표는 +{increment}kg 증량된 {next_weight}kg입니다."
        else:
            is_success = False
            next_weight = target_weight
            reason = f"5×5 미완료({completed_sets_count}/{target_sets}세트 달성). 다음 번에는 {target_weight}kg를 유지하여 완성도를 높입니다."
            
    elif progression_type == "range_top":
        if completed_sets_count >= target_sets and all_reps_hit_max:
            is_success = True
            next_weight = round(target_weight + increment, 2)
            reason = f"모든 세트 최대 반복({max_reps}회) 달성! 다음 목표는 +{increment}kg 증량된 {next_weight}kg입니다."
        else:
            is_success = False
            next_weight = target_weight
            reason = f"반복 범위 수행 중({min_reps}~{max_reps}회). 전 세트 {max_reps}회 도달 시까지 {target_weight}kg 유지."
            
    elif progression_type == "reps_first":
        if completed_sets_count >= target_sets and all_reps_hit_max:
            is_success = True
            next_weight = round(target_weight + increment, 2)
            reason = f"목표 횟수({max_reps}회) 도달! {f'+{increment}kg 증량 도전' if next_weight > 0 else '추가 중량 조끼/벨트 고려'} 가능합니다."
        else:
            is_success = False
            next_weight = target_weight
            reason = f"현재 세트당 수행력 유지/점진적 횟수 증가 목표 (목표: {max_reps}회 완주)."

    return {
        "success": is_success,
        "next_weight": next_weight,
        "next_reps_min": min_reps,
        "next_reps_max": max_reps,
        "reason": reason,
        "completed_sets": completed_sets_count,
        "total_sets": target_sets
    }


def determine_next_routine(last_completed_routine: Optional[str]) -> str:
    """A/B alternating sequence based on actual completion, independent of calendar day."""
    if not last_completed_routine or last_completed_routine.upper() == "B":
        return "A"
    return "B"


def generate_fallback_ai_advice(
    routine_type: str,
    recent_logs: List[Dict[str, Any]],
    targets: Dict[str, Any],
    fatigue_level: int = 3,
    pain_reported: bool = False
) -> str:
    """Rule-based resilient AI coach feedback when remote LLM is quarantined or degraded."""
    advice_lines = []
    
    if pain_reported:
        advice_lines.append("관절이나 근육에 통증이 감지되었습니다. 오늘은 절대 무리하게 중량을 올리지 마시고, 가동 범위를 줄이거나 폼롤러 스트레칭에 집중해 주세요.")
    elif fatigue_level >= 4:
        advice_lines.append("피로도가 다소 높은 상태입니다. 오늘은 증량 욕심을 내기보다 깔끔한 자세 유지와 세트 간 충분한 휴식(2~3분)을 권장합니다.")

    # Check key exercise progression
    squat_target = targets.get("스쿼트", {})
    sq_weight = squat_target.get("current_target_weight", 42.5)
    sq_status = squat_target.get("last_status", "success")
    sq_fail_cnt = squat_target.get("consecutive_failures", 0)

    if sq_fail_cnt >= 3:
        advice_lines.append(f"스쿼트 {sq_weight}kg에서 연속 실패가 누적되었습니다. 약 10% 디로드({round(sq_weight * 0.9, 1)}kg)를 적용해 속도감과 하체 텐션을 회복하는 것을 추천합니다.")
    elif sq_status == "success":
        advice_lines.append(f"스쿼트 지난 목표 달성으로 점진적 과부하 구간입니다. 복압과 발바닥 접지를 견고하게 유지하세요.")
    else:
        advice_lines.append(f"스쿼트는 현재 무게({sq_weight}kg)에서 5×5를 안정적으로 완성하는 날입니다. 서두르지 말고 세트별 성공에 집중하세요.")

    if routine_type == "A":
        bp_target = targets.get("벤치프레스", {})
        bp_weight = bp_target.get("current_target_weight", 35.0)
        advice_lines.append(f"벤치프레스({bp_weight}kg)는 견갑골을 모으고 하체 지지력을 이용해 바를 밀어내세요. 턱걸이는 반동 없이 광배근 자극을 느껴보세요.")
    else:
        ohp_target = targets.get("오버헤드 프레스", {})
        ohp_weight = ohp_target.get("current_target_weight", 25.0)
        advice_lines.append(f"오버헤드 프레스({ohp_weight}kg)는 코어와 둔근을 단단히 조여 허리가 꺾이지 않도록 지탱하는 것이 핵심입니다.")

    return " ".join(advice_lines)
