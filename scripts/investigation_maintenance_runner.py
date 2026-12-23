#!/usr/bin/env python3
"""Investigation maintenance runner: orchestrate all maintenance phases.

Phases:
1. TTL expiration check - find stale entries
2. Canonical change detection - detect index changes requiring re-validation
3. INDEX/DB sync - reconcile status
4. Daily incident report - preserve runtime evidence
5. Session harvest auto-promotion - promote findings from SESSION_RESUME.md
"""

import os
import sys
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from scripts.execution_ledger import claim_job, create_job, source_hash, transition

_HERMES_ROOT = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
if not _HERMES_ROOT.exists():
    _HERMES_ROOT = Path.home() / '.hermes'
SCRIPTS_DIR = _HERMES_ROOT / 'scripts'

PHASES = [
    ('TTL 체크', 'investigation_freshness_check.py'),
    ('Canonical 변경 감지', 'canonical_change_detector.py'),
    ('INDEX/DB 동기화', 'investigation_map_sync.py'),
    ('INDEX 정합성 검증', 'investigation_index_validate.py'),
    ('조사지도 사용량 요약', 'investigation_metrics_report.py'),
    ('조사지도 주간 리포트', 'investigation_weekly_report.py'),
    ('조사지도 회귀 검증', 'investigation_regression_check.py'),
    ('조사지도 백업 보존 점검', 'investigation_backup_report.py'),
    ('일일 사고 보고', 'incident_daily_report.py'),
    ('세션 하베스트 승격', 'investigation_session_finalizer.py'),
]


def run_phase(name: str, script: str) -> bool:
    """Run a single maintenance phase."""
    script_path = SCRIPTS_DIR / script
    if not script_path.exists():
        print(f"SKIP {name}: script not found ({script_path})")
        return True  # Non-fatal

    run_id = os.environ.get("HERMES_EXECUTION_RUN_ID") or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"investigation-maintenance:{script}:{run_id}"
    job = create_job(
        "investigation_maintenance",
        key,
        owner="investigation_maintenance_runner",
        source_hash=source_hash(f"{script}:{run_id}"),
    )
    job, claimed = claim_job(job["job_id"])
    if not claimed:
        print(f"SKIP {name}: registered job is already {job['state']}")
        return job["state"] == "SUCCEEDED"

    print(f"RUN {name}...")
    result = subprocess.run(
        ['python3', str(script_path)],
        capture_output=True,
        text=True,
        cwd=str(SCRIPTS_DIR.parent),
        env={**os.environ, 'HERMES_HOME': str(SCRIPTS_DIR.parent)},
     timeout=60)

    if result.returncode != 0:
        transition(
            job["job_id"],
            "RETRYABLE",
            failure_class="maintenance_phase",
            detail=(result.stderr or result.stdout or f"exit={result.returncode}"),
        )
        print(f"  FAIL: {result.stderr}")
        return False

    transition(job["job_id"], "SUCCEEDED", evidence_path=f"maintenance:{script}:{run_id}", detail=f"{script} completed")

    if result.stdout.strip():
        for line in result.stdout.strip().split('\n'):
            print(f"  {line}")

    return True


def main():
    success = True
    for name, script in PHASES:
        if not run_phase(name, script):
            success = False

    if success:
        print("\nSTATUS: SUCCESS")
        return 0
    else:
        print("\nSTATUS: NEEDS_ATTENTION")
        return 1


if __name__ == '__main__':
    sys.exit(main())
