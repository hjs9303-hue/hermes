#!/usr/bin/env python3
"""Efficient session lock integration.

Principles:
- Read operations: never acquire, never block
- Write operations: acquire just before write, release immediately after
- Session start: check only, never block
- Session end: release all, never block
- Conflict detection: only for write-write conflicts
"""

import sys, subprocess, json
from pathlib import Path

SCRIPTS = Path('/home/fred9303/.hermes/scripts')
LOCK = 'session_work_lock.py'
CONFLICT = 'session_conflict_detector.py'
COORD = Path('/home/fred9303/.hermes/runtime/registry/session_coordination.json')

def run(cmd, timeout=10):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(SCRIPTS.parent))
        return p.returncode, p.stdout.strip()
    except subprocess.TimeoutExpired:
        return -1, 'TIMEOUT'

def cmd_check(session_id=None):
    code, out = run(['python3', str(SCRIPTS / LOCK), 'status'])
    if code != 0:
        return code
    code, out = run(['python3', str(SCRIPTS / CONFLICT)])
    if code != 0:
        return code
    if 'CONFLICTS: 0' not in out and 'CONFLICTS:' in out:
        for line in out.splitlines():
            if line.startswith('  ') and '->' in line:
                print(f'CONFLICT_WARNING: {line}')
    return 0

def cmd_end(session_id):
    if not COORD.exists():
        return 0
    try:
        data = json.loads(COORD.read_text())
        to_release = []
        for key, entry in data.items():
            if entry.get('session_id') == session_id:
                to_release.append(entry)
        for entry in to_release:
            target = entry.get('target_path', '')
            operation = entry.get('operation', '')
            if target and operation:
                run(['python3', str(SCRIPTS / LOCK), 'release', target, operation, session_id])
        for key in list(data.keys()):
            if data[key].get('session_id') == session_id:
                del data[key]
        COORD.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        if to_release:
            print(f'END_SESSION: released {len(to_release)} locks for {session_id}')
    except Exception as e:
        print(f'END_SESSION_ERROR: {e}')
        return 1
    return 0

def cmd_acquire_write(target_path, session_id, instance=''):
    return run(['python3', str(SCRIPTS / LOCK), 'acquire', target_path, 'write', session_id, instance])

def cmd_acquire_read(target_path, session_id, instance=''):
    return run(['python3', str(SCRIPTS / LOCK), 'acquire', target_path, 'read', session_id, instance])

def cmd_release(target_path, operation, session_id, instance=''):
    return run(['python3', str(SCRIPTS / LOCK), 'release', target_path, operation, session_id, instance])

def cmd_wrap_write(target_path, session_id, command, args=None, instance=''):
    if args is None:
        args = []
    code, out = cmd_acquire_write(target_path, session_id, instance)
    if code != 0:
        print(f'WRAP_BLOCKED: {target_path} is locked by another session')
        return code
    try:
        p = subprocess.run([command] + args, capture_output=True, text=True, timeout=300)
        if p.stdout.strip():
            print(p.stdout.strip())
        return p.returncode
    finally:
        cmd_release(target_path, 'write', session_id, instance)

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    action = sys.argv[1]
    if action == 'check':
        session_id = sys.argv[2] if len(sys.argv) > 2 else None
        sys.exit(cmd_check(session_id))
    elif action == 'end' and len(sys.argv) >= 3:
        sys.exit(cmd_end(sys.argv[2]))
    elif action == 'acquire_write' and len(sys.argv) >= 4:
        sys.exit(cmd_acquire_write(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else '')[0])
    elif action == 'acquire_read' and len(sys.argv) >= 4:
        sys.exit(cmd_acquire_read(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else '')[0])
    elif action == 'release' and len(sys.argv) >= 4:
        sys.exit(cmd_release(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else '')[0])
    elif action == 'wrap_write' and len(sys.argv) >= 6:
        sys.exit(cmd_wrap_write(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:], sys.argv[6] if len(sys.argv) > 6 else ''))
    else:
        print(__doc__)
        sys.exit(1)

if __name__ == '__main__':
    main()
