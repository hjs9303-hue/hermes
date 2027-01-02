#!/usr/bin/env python3
"""Session start check: verify current session prerequisites.

Exit 0 = PASS, 1 = WARN, 2 = FAIL.
"""
import sys
import json
from datetime import datetime, timezone
from pathlib import Path

# 2027-01-02: 은퇴 프로필(jiwoo_hermes_bot) 하드코딩이 빈 폴더를 재생성하던 문제 → 활성 프로필 사용
_AP = Path('/home/fred9303/.hermes/active_profile')
try:
    _pname = _AP.read_text(encoding='utf-8').strip() or 'supervisor_bot'
except Exception:
    _pname = 'supervisor_bot'
PROFILE = Path('/home/fred9303/.hermes/profiles') / _pname
if not PROFILE.exists():
    PROFILE = Path('/home/fred9303/.hermes/profiles/supervisor_bot')
SESSION_RESUME = PROFILE / 'SESSION_RESUME.md'
HANDOFF = Path('/home/fred9303/.hermes/runtime/continuity') / PROFILE.name / 'handoff.json'
WORKLOG = Path('/home/fred9303/.hermes/runtime/continuity') / PROFILE.name / 'session_worklog.md'
SNAPSHOT_DIR = PROFILE / '.snapshot'
HARVEST_DIR = PROFILE / 'runtime'
CHECK_SCRIPT = Path('/home/fred9303/.hermes/scripts/session_start_check.py')
LIVE_SNAPSHOT = Path('/home/fred9303/.hermes/runtime/continuity/runtime_snapshot.json')

missing = []
warnings = []

# SESSION_RESUME must exist (file or valid symlink)
if not SESSION_RESUME.exists():
    missing.append(str(SESSION_RESUME))
elif SESSION_RESUME.is_symlink() and not SESSION_RESUME.resolve().exists():
    missing.append(f'{SESSION_RESUME} -> broken symlink')

# Machine-readable handoff is the authoritative resume contract.
if not HANDOFF.exists():
    missing.append(str(HANDOFF))
else:
    try:
        import json
        payload = json.loads(HANDOFF.read_text(encoding='utf-8'))
        if payload.get('schema') != 'hermes.handoff.v1':
            missing.append(f'{HANDOFF} (invalid schema)')
        elif payload.get('profile') != PROFILE.name:
            missing.append(f'{HANDOFF} (profile mismatch)')
        elif payload.get('session_worklog') != f'runtime/continuity/{PROFILE.name}/session_worklog.md':
            missing.append(f'{HANDOFF} (session_worklog mismatch)')
    except Exception as e:
        missing.append(f'{HANDOFF} (invalid JSON: {e})')

# .snapshot directory should exist or be creatable
if not SNAPSHOT_DIR.exists():
    try:
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        missing.append(f'{SNAPSHOT_DIR} (cannot create: {e})')

# harvest_findings.json is optional; warn if missing
harvest_file = HARVEST_DIR / 'harvest_findings.json'
if not harvest_file.exists():
    warnings.append(f'{harvest_file} not found; will be created by session_harvest.py')

# Worklog is created on the first session cleanup; absence is recoverable.
if not WORKLOG.exists():
    warnings.append(f'{WORKLOG} not found; will be created by session cleanup')

# The machine-generated snapshot is the live state authority.  Staleness is a
# warning rather than a hard failure so a session can still start and repair
# the timer or regenerate it.
if not LIVE_SNAPSHOT.exists():
    warnings.append(f'{LIVE_SNAPSHOT} not found; regenerate runtime handoff snapshot')
else:
    try:
        snapshot = json.loads(LIVE_SNAPSHOT.read_text(encoding='utf-8'))
        captured = datetime.fromisoformat(str(snapshot.get('captured_at', '')).replace('Z', '+00:00'))
        age_seconds = (datetime.now(timezone.utc) - captured).total_seconds()
        if age_seconds > 900:
            warnings.append(f'{LIVE_SNAPSHOT} stale ({int(age_seconds)}s)')
    except Exception as e:
        warnings.append(f'{LIVE_SNAPSHOT} unreadable: {e}')

# session_start_check.py itself must exist at canonical location
if not CHECK_SCRIPT.exists():
    missing.append(str(CHECK_SCRIPT))

if missing:
    print('FAIL missing=' + ','.join(missing))
    if warnings:
        print('WARN ' + ','.join(warnings))
    sys.exit(2)
if warnings:
    print('WARN ' + ','.join(warnings))
print('PASS')
sys.exit(0)
