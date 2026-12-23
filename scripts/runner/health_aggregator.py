#!/usr/bin/env python3

import sys
from pathlib import Path
try:
    from scripts.validation.output_contract import emit, ok, fail, warn
except ModuleNotFoundError:
    from validation.output_contract import emit, ok, fail, warn

"""
Hermes Weekly/Monthly Health Aggregator
"""
import json, os, sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

HERMES = Path(os.environ.get("HERMES_HOME", HERMES_HOME))
TASK_DIR = HERMES / "governance" / "knowledge" / "tasks"
INC_DIR = HERMES / "governance" / "knowledge" / "incidents"
OBS_DIR = HERMES / "governance" / "knowledge" / "observations"
CYCLE_DIR = HERMES / "governance" / "runner_cycles"

def load_json_files(directory, pattern):
    items = []
    if not directory.exists():
        return items
    for p in sorted(directory.glob(pattern)):
        try:
            with open(p, encoding="utf-8") as f:
                items.append(json.load(f))
        except Exception:
            continue
    return items

def main():
    now = datetime.now(timezone.utc)
    period_start = now - timedelta(days=7)
    period_label = now.strftime("%Y-W%V")

    tasks = load_json_files(TASK_DIR, "TASK-*.json")
    incs = load_json_files(INC_DIR, "INC-*.json")
    obs = load_json_files(OBS_DIR, "OBS-*.json")
    cycles = load_json_files(CYCLE_DIR, "CYCLE-*.json")

    # 신규/완료 Task 집계
    new_tasks = [t for t in tasks if t.get("created_at", "") >= period_start.isoformat()]
    done_tasks = [t for t in tasks if t.get("status") == "DONE" and t.get("updated_at", "") >= period_start.isoformat()]
    outcome_ok = sum(1 for t in done_tasks if t.get("outcome", {}).get("effect", "").strip())
    outcome_rate = outcome_ok / max(len(done_tasks), 1)

    # Incident 집계
    inc_total = len(incs)
    inc_detected = sum(1 for i in incs if i.get("status") == "detected")
    inc_closed = sum(1 for i in incs if i.get("status") == "closed")

    # Lesson 활용률
    lesson_candidates = [t for t in tasks if t.get("outcome", {}).get("reusable") is True]
    # 실제 재사용: source_chain으로 연결된 Task가 1개 이상 있으면 재사용으로 간주
    reused = sum(1 for t in lesson_candidates if any(
        other.get("source_chain", {}).get("task_id") == t.get("task_id") or other.get("source_chain", {}).get("incident_id")
        for other in tasks if other.get("task_id") != t.get("task_id")
    ))
    lesson_util_rate = reused / max(len(lesson_candidates), 1)

    # 반복 장애 감소율: pattern별 발생 수 (최근 7일 vs 전체)
    pattern_dir = CYCLE_DIR
    pattern_total = 0
    for p in sorted(pattern_dir.glob("PATTERN-*.json")):
        try:
            with open(p) as f:
                pat = json.load(f)
            pattern_total += pat.get("occurrence", 0)
        except Exception:
            continue
    recent_pattern_incs = sum(1 for i in incs if i.get("created_at", "") >= period_start.isoformat() and i.get("status") == "detected")
    pattern_reduction = 0.0  # 전주 대비 감소율 (데이터 부족 시 0)

    # 최근 CYCLE
    latest_cycle = cycles[-1] if cycles else None

    report = {
        "period": period_label,
        "generated_at": now.isoformat(),
        "tasks": {
            "new": len(new_tasks),
            "completed": len(done_tasks),
            "outcome_rate": round(outcome_rate, 2)
        },
        "incidents": {
            "total": inc_total,
            "detected": inc_detected,
            "closed": inc_closed
        },
        "lessons": {
            "candidates": len(lesson_candidates),
            "reused": reused,
            "utilization_rate": round(lesson_util_rate, 2)
        },
        "patterns": {
            "total_occurrence": pattern_total,
            "recent_detected": recent_pattern_incs,
            "reduction_rate": round(pattern_reduction, 2)
        },
        "cycle": {
            "latest_id": latest_cycle.get("id") if latest_cycle else None,
            "latest_date": latest_cycle.get("date") if latest_cycle else None
        }
    }

    sys.exit(emit(report))
    return 0

if __name__ == "__main__":
    sys.exit(main())
