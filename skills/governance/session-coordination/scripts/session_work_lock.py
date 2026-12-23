#!/usr/bin/env python3
"""Session work lock - cooperative file lock with operation awareness.

Lock naming: <target_path>:<operation>[:<instance>]
- Same file with different operation can run in parallel
- write operations block other writes
- instance disambiguates multiple same operations on one target

Usage:
  acquire   <target_path> <operation> <session_id> [instance]
  release   <target_path> <operation> <session_id> [instance]
  status    [target_path] [operation]
  cleanup   [--older-than-seconds 3600]
"""

import sys, os, time, json
from pathlib import Path

LOCKS_DIR = Path('/home/fred9303/.hermes/runtime/registry/locks')
COORD_FILE = Path('/home/fred9303/.hermes/runtime/registry/session_coordination.json')
STALE_SECONDS = 3600

def ensure_dirs():
    LOCKS_DIR.mkdir(parents=True, exist_ok=True)
    COORD_FILE.parent.mkdir(parents=True, exist_ok=True)

def now_iso():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')

def iso_to_ts(iso):
    try:
        return time.mktime(time.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S'))
    except Exception:
        return 0

def load_coord():
    if COORD_FILE.exists():
        try:
            return json.loads(COORD_FILE.read_text())
        except Exception:
            return {}
    return {}

def save_coord(data):
    COORD_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))

def lock_name(target, op, instance=''):
    name = f"{target}:{op}"
    if instance:
        name += f":{instance}"
    return name.replace('/', '_').replace(':', '_')

def cmd_acquire(target, operation, session_id, instance=''):
    ensure_dirs()
    lname = lock_name(target, operation, instance)
    lock_file = LOCKS_DIR / f"{lname}.lock"
    current_ts = now_iso()

    blocking_ops = {'write', 'edit', 'modify', 'delete', 'move', 'archive'}
    is_write = operation.lower() in blocking_ops

    if lock_file.exists():
        try:
            content = lock_file.read_text().splitlines()
            owner = content[0].strip() if content else ''
            acquired = content[1].strip() if len(content) > 1 else ''
            existing_op = content[3].strip() if len(content) > 3 else ''
            if owner == session_id:
                lock_file.write_text(f"{session_id}\n{current_ts}\n{target}\n{operation}\n")
                print(f"REFRESHED: {lname} by {session_id}")
                return
            if acquired and (time.time() - iso_to_ts(acquired)) > STALE_SECONDS:
                lock_file.write_text(f"{session_id}\n{current_ts}\n{target}\n{operation}\n")
                data = load_coord()
                key = f"{session_id}:{lname}"
                data[key] = {'session_id': session_id, 'lock_name': lname, 'target_path': target,
                             'operation': operation, 'acquired_at': current_ts}
                save_coord(data)
                print(f"ACQUIRED_STALE: {lname} by {session_id} (previous {owner} stale)")
                return
            if not is_write and existing_op.lower() not in blocking_ops:
                print(f"SHARED_READ: {lname} allows concurrent reads")
                return
            print(f"LOCKED: {lname} held by {owner} since {acquired} op={existing_op}")
            sys.exit(1)
        except Exception:
            pass

    lock_file.write_text(f"{session_id}\n{current_ts}\n{target}\n{operation}\n")
    data = load_coord()
    key = f"{session_id}:{lname}"
    data[key] = {'session_id': session_id, 'lock_name': lname, 'target_path': target,
                 'operation': operation, 'acquired_at': current_ts}
    save_coord(data)
    print(f"ACQUIRED: {lname} by {session_id}")

def cmd_release(target, operation, session_id, instance=''):
    ensure_dirs()
    lname = lock_name(target, operation, instance)
    lock_file = LOCKS_DIR / f"{lname}.lock"
    if not lock_file.exists():
        print(f"FREE: {lname}")
        return
    try:
        content = lock_file.read_text().splitlines()
        owner = content[0].strip() if content else ''
        if owner != session_id:
            print(f"NOT_OWNER: {lname} owned by {owner}, not {session_id}")
            sys.exit(2)
        lock_file.unlink()
        data = load_coord()
        key = f"{session_id}:{lname}"
        data.pop(key, None)
        save_coord(data)
        print(f"RELEASED: {lname}")
    except Exception as e:
        print(f"ERROR: {e}")
        sys.exit(1)

def cmd_status(target=None, operation=None):
    ensure_dirs()
    if target and operation:
        lname = lock_name(target, operation)
        lock_file = LOCKS_DIR / f"{lname}.lock"
        if not lock_file.exists():
            print(f"FREE: {lname}")
            return
        try:
            content = lock_file.read_text().splitlines()
            owner = content[0].strip() if content else '?'
            acquired = content[1].strip() if len(content) > 1 else '?'
            tgt = content[2].strip() if len(content) > 2 else '?'
            op = content[3].strip() if len(content) > 3 else '?'
            stale = ''
            if acquired and (time.time() - iso_to_ts(acquired)) > STALE_SECONDS:
                stale = ' (STALE)'
            print(f"LOCKED: {lname} by {owner} since {acquired} target={tgt} op={op}{stale}")
        except Exception:
            print(f"UNKNOWN: {lname}")
        return

    locks = sorted([p.name for p in LOCKS_DIR.glob('*.lock')])
    print(f'TOTAL_LOCKS: {len(locks)}')
    for name in locks:
        lock_file = LOCKS_DIR / name
        try:
            content = lock_file.read_text().splitlines()
            owner = content[0].strip() if content else '?'
            acquired = content[1].strip() if len(content) > 1 else '?'
            tgt = content[2].strip() if len(content) > 2 else '?'
            op = content[3].strip() if len(content) > 3 else '?'
            stale = ''
            if acquired and (time.time() - iso_to_ts(acquired)) > STALE_SECONDS:
                stale = ' (STALE)'
            print(f"  {name.replace('.lock','')}: {owner} since {acquired} target={tgt} op={op}{stale}")
        except Exception:
            print(f"  {name}: read_error")

def cmd_cleanup(older_than=STALE_SECONDS):
    ensure_dirs()
    now_ts = time.time()
    cleaned = 0
    for lock_file in LOCKS_DIR.glob('*.lock'):
        try:
            content = lock_file.read_text().splitlines()
            acquired = content[1].strip() if len(content) > 1 else ''
            if acquired and (now_ts - iso_to_ts(acquired)) > older_than:
                owner = content[0].strip() if content else '?'
                lname = lock_file.name.replace('.lock', '')
                lock_file.unlink()
                data = load_coord()
                for key in list(data.keys()):
                    if key.endswith(f":{lname}") and data[key].get('session_id') == owner:
                        del data[key]
                save_coord(data)
                cleaned += 1
        except Exception:
            pass
    print(f"CLEANED: {cleaned} stale locks")

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    action = sys.argv[1]
    if action == 'acquire' and len(sys.argv) >= 5:
        cmd_acquire(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else '')
    elif action == 'release' and len(sys.argv) >= 5:
        cmd_release(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else '')
    elif action == 'status':
        target = sys.argv[2] if len(sys.argv) > 2 else None
        operation = sys.argv[3] if len(sys.argv) > 3 else None
        cmd_status(target, operation)
    elif action == 'cleanup':
        older = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else STALE_SECONDS
        cmd_cleanup(older)
    else:
        print(__doc__)
        sys.exit(1)

if __name__ == '__main__':
    main()
