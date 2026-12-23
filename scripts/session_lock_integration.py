#!/usr/bin/env python3
"""Hermes Coordination Manager - profile-aware session coordination."""

import os, sys, subprocess, json, time
from pathlib import Path

HERMES_BASE = next(par for par in Path(__file__).resolve().parents if par.name == '.hermes')
if str(HERMES_BASE) == '/':
    HERMES_BASE = Path.home() / '.hermes'

def _detect_profile() -> str:
    """활성 프로파일을 자동 감지한다. 우선순위: env > active_profile 파일 > 기본값."""
    # 1. 환경변수
    env_profile = os.environ.get('HERMES_PROFILE', '')
    if env_profile:
        return env_profile
    # 2. .hermes/active_profile 파일
    active = HERMES_BASE / 'active_profile'
    if active.exists():
        try:
            text = active.read_text(encoding='utf-8').strip()
            if text:
                return text
        except Exception:
            pass
    # 3. 현재 실행 중인 프로파일 디렉토리에서 추론
    for p in sorted((HERMES_BASE / 'profiles').iterdir(), reverse=True):
        if p.is_dir() and (p / 'scripts' / 'session_lock_integration.py').exists():
            # 현재 실행 파일이 이 프로파일 scripts에 속하는지 확인
            try:
                if Path(__file__).resolve().parents[1] == p:
                    return p.name
            except Exception:
                pass
    return 'supervisor_bot'  # 기본값 (호환성)

PROFILE = _detect_profile()
SCRIPTS = HERMES_BASE / 'scripts'
LOCK = 'session_work_lock.py'
CONFLICT = 'session_conflict_detector.py'
EVIDENCE = HERMES_BASE / 'governance' / 'evidence' / 'locks' / PROFILE / 'LOCK_EVENT.jsonl'
COORD = HERMES_BASE / 'runtime' / 'registry' / 'locks' / PROFILE / 'session_coordination.json'
LOCKS_DIR = HERMES_BASE / 'runtime' / 'registry' / 'locks' / PROFILE

def ensure_dirs():
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    COORD.parent.mkdir(parents=True, exist_ok=True)
    LOCKS_DIR.mkdir(parents=True, exist_ok=True)

def log_event(event):
    ensure_dirs()
    event['time'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    if 'operation' not in event:
        event['operation'] = 'write'
    if 'result' not in event:
        event['result'] = 'unknown'
    with open(EVIDENCE, 'a') as f:
        f.write(json.dumps(event, ensure_ascii=False) + '\n')

def run(cmd, timeout=10):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(SCRIPTS))
        return p.returncode, p.stdout.strip()
    except subprocess.TimeoutExpired:
        return -1, 'TIMEOUT'

def cmd_check(session_id='session-start-check'):
    ensure_dirs()
    code, out = run(['python3', str(SCRIPTS / LOCK), 'status'])
    if code != 0:
        log_event({'session': session_id, 'type': 'check', 'result': 'error', 'detail': out})
        return code
    code, out = run(['python3', str(SCRIPTS / CONFLICT)])
    if code != 0:
        log_event({'session': session_id, 'type': 'check', 'result': 'error', 'detail': out})
        return code
    if 'CONFLICTS: 0' not in out and 'CONFLICTS:' in out:
        for line in out.splitlines():
            if line.startswith('  ') and '->' in line:
                print(f'CONFLICT_WARNING: {line}')
        log_event({'session': session_id, 'type': 'check', 'result': 'conflict_warning', 'detail': out})
    else:
        log_event({'session': session_id, 'type': 'check', 'result': 'ok'})
    return 0

def cmd_wrap_write(lock_name, session_id, target_path, command, args=None, lease_seconds=300):
    ensure_dirs()
    if args is None:
        args = []
    code, out = run(['python3', str(SCRIPTS / LOCK), 'acquire', lock_name, session_id, target_path])
    if code != 0:
        log_event({'session': session_id, 'type': 'write', 'target': target_path, 'result': 'blocked', 'owner': out})
        print(f'WRAP_BLOCKED: {lock_name} is locked by another session')
        return code
    log_event({'session': session_id, 'type': 'write', 'target': target_path, 'result': 'acquired'})
    start = time.time()
    try:
        p = subprocess.run([command] + args, capture_output=True, text=True, timeout=lease_seconds)
        if p.stdout.strip():
            print(p.stdout.strip())
        rc = p.returncode
        log_event({'session': session_id, 'type': 'write', 'target': target_path, 'result': 'cmd_rc', 'rc': rc})
        return rc
    except subprocess.TimeoutExpired:
        log_event({'session': session_id, 'type': 'write', 'target': target_path, 'result': 'timeout'})
        print(f'WRAP_TIMEOUT: {command} exceeded {lease_seconds}s')
        return -1
    finally:
        run(['python3', str(SCRIPTS / LOCK), 'release', lock_name, session_id])
        log_event({'session': session_id, 'type': 'write', 'target': target_path, 'result': 'released'})

def cmd_end(session_id):
    ensure_dirs()
    if not COORD.exists():
        return 0
    try:
        data = json.loads(COORD.read_text())
        to_release = [e for e in data.values() if e.get('session_id') == session_id]
        for entry in to_release:
            lock_name = entry.get('lock_name', '')
            if lock_name:
                run(['python3', str(SCRIPTS / LOCK), 'release', lock_name, session_id])
        for key in list(data.keys()):
            if data[key].get('session_id') == session_id:
                del data[key]
        COORD.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        if to_release:
            print(f'END_SESSION: released {len(to_release)} locks for {session_id}')
        log_event({'session': session_id, 'type': 'end', 'result': 'ok', 'released': len(to_release)})
    except Exception as e:
        print(f'END_SESSION_ERROR: {e}')
        log_event({'session': session_id, 'type': 'end', 'result': 'error', 'detail': str(e)})
        return 1
    return 0

def cmd_auto_end(session_id):
    try:
        rc = cmd_end(session_id)
        if rc != 0:
            print(f'AUTO_END: partial cleanup for {session_id}')
    except Exception as e:
        try:
            log_event({'session': session_id, 'type': 'auto_end', 'result': 'error', 'detail': str(e)})
        except Exception:
            pass

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    action = sys.argv[1]
    if action == 'check':
        session_id = sys.argv[2] if len(sys.argv) > 2 else 'session-start-check'
        sys.exit(cmd_check(session_id))
    elif action == 'end' and len(sys.argv) >= 3:
        sys.exit(cmd_end(sys.argv[2]))
    elif action == 'auto_end' and len(sys.argv) >= 3:
        cmd_auto_end(sys.argv[2])
        sys.exit(0)
    elif action == 'wrap_write' and len(sys.argv) >= 6:
        lock_name = sys.argv[2]
        session_id = sys.argv[3]
        target_path = sys.argv[4]
        command = sys.argv[5]
        args = sys.argv[6:]
        sys.exit(cmd_wrap_write(lock_name, session_id, target_path, command, args))
    else:
        print(__doc__)
        sys.exit(1)

if __name__ == '__main__':
    main()
