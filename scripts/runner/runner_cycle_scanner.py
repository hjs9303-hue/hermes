#!/usr/bin/env python3
"""
Runner Cycle Scanner
Observation/Incident/Task를 수집해 점수만 매기고,
Human Review용 후보 리포트를 생성한다.
자동으로 CYCLE을 만들지 않는다.
"""
import json, os, sys
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path(os.environ.get("HERMES_HOME", HERMES_HOME))
OBS_DIR = HERMES / "governance" / "knowledge" / "observations"
INC_DIR = HERMES / "governance" / "knowledge" / "incidents"
TASK_DIR = HERMES / "governance" / "knowledge" / "tasks"
REPORT_DIR = HERMES / "governance" / "runner_cycles"

SCORE_RULES = [
    ("반복 발생 (2회 이상 재발)", 2),
    ("운영 시간 낭비", 2),
    ("장애 가능성", 2),
    ("여러 영역 영향", 2),
    ("해결 방법 명확", 1),
]
THRESHOLDS = {"record_only": (0, 3), "task_candidate": (4, 6), "priority_review": (7, 10)}

def score_observation(obs):
    title = obs.get("title", "")
    status = obs.get("status", "")
    note = obs.get("note", "")
    text = f"{title} {note}".lower()
    score = 0
    matched = []
    for cond, pts in SCORE_RULES:
        if "반복" in cond and ("반복" in text or "재발" in text):
            score += pts; matched.append(cond)
        elif "시간" in cond and ("시간" in text or "반복" in text):
            score += pts; matched.append(cond)
        elif "장애" in cond and ("오류" in text or "장애" in text or "critical" in obs.get("severity", "")):
            score += pts; matched.append(cond)
        elif "영역" in cond and ("전체" in text or "모든" in text or "여러" in text):
            score += pts; matched.append(cond)
        elif "해결" in cond and ("표준" in text or "변경" in text or "필요" in text):
            score += pts; matched.append(cond)
    label = "record_only"
    for k, (lo, hi) in THRESHOLDS.items():
        if lo <= score <= hi:
            label = k; break
    return {"id": obs.get("obs_id", "?"), "title": title, "score": score, "threshold": label, "status": status, "matched": matched}

def detect_incident_patterns(incs):
    from collections import Counter
    patterns = {}
    for inc in incs:
        title = inc.get("title", "")
        if "SERVICE_FAILED" in title:
            key = "CANDIDATE_HC SERVICE_FAILED"
        elif "jobs.json" in title:
            key = "jobs.json 상태 불일치"
        else:
            continue
        patterns.setdefault(key, []).append(inc.get("inc_id", "?"))
    return [{"pattern": k, "inc_ids": v, "count": len(v)} for k, v in patterns.items() if len(v) >= 2]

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
    observations = load_json_files(OBS_DIR, "OBS-*.json")
    incidents = load_json_files(INC_DIR, "INC-*.json")
    tasks = load_json_files(TASK_DIR, "TASK-*.json")

    scored = [score_observation(o) for o in observations]
    task_candidates = [o for o in scored if o["threshold"] != "record_only"]
    patterns = detect_incident_patterns(incidents)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input": {
            "observations": len(observations),
            "incidents": len(incidents),
            "tasks": len(tasks)
        },
        "task_candidates": task_candidates,
        "incident_patterns": patterns,
        "priority_review": [o for o in scored if o["threshold"] == "priority_review"]
    }

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = REPORT_DIR / f"SCAN-{ts}.json"
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"Scanner report: {out}")
    print(f"Candidates: {len(task_candidates)}")
    print(f"Incident patterns: {len(patterns)}")
    print(f"Priority review: {len(report['priority_review'])}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
