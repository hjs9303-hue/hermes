#!/usr/bin/env python3
"""session_close_report.py — 세션 종료 리포트 view 생성.
입력: runtime indicators
출력: governance/session/close_reports/SESSION_CLOSE_REPORT_<ts>.md
"""
import json, sys, os, subprocess
from pathlib import Path
from datetime import datetime, timezone

HERMES_HOME = Path(os.environ.get('HERMES_HOME', Path.home()/'.hermes')).expanduser()
def _active_profile_default():
    try:
        _v = (HERMES_HOME / 'active_profile').read_text(encoding='utf-8').strip()
        if _v:
            return _v
    except OSError:
        pass
    return 'supervisor_bot'

PROFILE = os.environ.get('HERMES_PROFILE') or _active_profile_default()
if len(sys.argv) > 1 and sys.argv[1] in {'-h', '--help'}:
    print('usage: session_close_report.py [timestamp] [session_id]')
    raise SystemExit(0)
profile_dir = HERMES_HOME/'profiles'/PROFILE
ts = sys.argv[1] if len(sys.argv) > 1 else datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
session_id = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else 'unknown'
changes_path = profile_dir/'runtime'/f'session_changes_{ts}.json'
findings_path = profile_dir/'runtime'/'harvest_findings.json'
health_path = profile_dir/'runtime'/'session_health.json'
out_dir = HERMES_HOME/'profiles'/PROFILE/'governance'/'session'/'close_reports'
out_dir.mkdir(parents=True, exist_ok=True)
report_path = out_dir / f'SESSION_CLOSE_REPORT_{ts}.md'

findings_count = 0
if findings_path.exists():
    try:
        findings_count = len(json.loads(findings_path.read_text(encoding='utf-8')).get('findings', []))
    except Exception:
        findings_count = 0

changes = []
changes_known = changes_path.exists()
if changes_path.exists():
    try:
        raw = json.loads(changes_path.read_text(encoding='utf-8')).get('changes', [])
        EXCLUDE_PREFIXES = ('.git', 'runtime/', 'archive/', 'backups/', '__pycache__', '.snapshot')
        EXCLUDE_SUFFIXES = ('.pyc', '.pyo', '.swp', '.tmp', '.log')
        def include(p):
            low = p.lower()
            if any(low.startswith(pre) for pre in EXCLUDE_PREFIXES):
                return False
            if any(low.endswith(suf) for suf in EXCLUDE_SUFFIXES):
                return False
            return True
        changes = [c for c in raw if include(c.get('path',''))][:20]
    except Exception:
        changes = []

health_score = 100
if health_path.exists():
    try:
        health_score = json.loads(health_path.read_text(encoding='utf-8')).get('score', 100)
    except Exception:
        health_score = 100

operational_verify = HERMES_HOME / 'scripts' / 'validation' / 'session_end_verify.py'
operational_ok = False
if operational_verify.exists():
    try:
        operational_result = subprocess.run(
            [sys.executable, str(operational_verify)],
            cwd=str(HERMES_HOME),
            capture_output=True,
            text=True,
            timeout=60,
        )
        operational_ok = operational_result.returncode == 0
    except Exception:
        operational_ok = False

changed_files_summary = f"{len(changes)} (filtered)" if changes_known else "UNKNOWN (session_changes ledger missing)"

content = f"""---
generated_at: {datetime.now(timezone.utc).isoformat()}
source_session: {session_id}
profile: {PROFILE}
view: generated
---

# SESSION CLOSE REPORT — {ts}

## 상태
- cleanup: {'PASS' if operational_ok else 'BLOCKED'}
- harvest: {findings_count} items
- router: routed={findings_count}
- changed_files: {changed_files_summary}
- health: {health_score}/100

## Changed Files (top 20)
"""
for c in changes:
    content += f"- {c.get('type')}: {c.get('path')}\n"
content += """
## Next Actions
- PROMOTION_QUEUE 리뷰
- Knowledge Core 미등록 항목 수동 검토
"""
report_path.write_text(content, encoding='utf-8')
print(f'close_report={report_path}')

# Every supported session-close path reaches this common report generator.
# Publish the projection and machine-readable handoff here so a close report
# cannot claim completion while the next-session save is missing.
handoff_script = HERMES_HOME / 'scripts' / 'handoff_manifest.py'
handoff_result = subprocess.run(
    [sys.executable, str(handoff_script), '--profile', PROFILE],
    cwd=str(HERMES_HOME),
    text=True,
    capture_output=True,
    env=os.environ.copy(),
 timeout=60)
if handoff_result.returncode != 0:
    print(f'handoff_failed={handoff_result.stderr.strip()}', file=sys.stderr)
    raise SystemExit(handoff_result.returncode)
print(f'세션 이어받기 파일={handoff_result.stdout.strip()}')
if not operational_ok:
    raise SystemExit(1)
