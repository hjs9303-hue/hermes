#!/usr/bin/env python3
"""Session coordination and conflict detection.

Reports active locks, stale locks, write-write conflicts.
"""

import json, time, sys
from pathlib import Path

HERMES_BASE = next(par for par in Path(__file__).resolve().parents if par.name == '.hermes')
if str(HERMES_BASE) == '/':
    HERMES_BASE = Path.home() / '.hermes'
COORD_FILE = HERMES_BASE / 'runtime' / 'registry' / 'session_coordination.json'
STALE_SECONDS = 3600

def now():
    return time.time()

def iso_to_ts(iso):
    try:
        return time.mktime(time.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S'))
    except Exception:
        return 0

def main():
    if not COORD_FILE.exists():
        print('COORD_EMPTY')
        return

    data = json.loads(COORD_FILE.read_text())
    entries = list(data.values())
    if not entries:
        print('COORD_EMPTY')
        return

    conflicts = []
    stale = []
    active = []

    by_target = {}
    for e in entries:
        target = e.get('target_path', '')
        if not target:
            continue
        by_target.setdefault(target, []).append(e)

    for target, sess_list in by_target.items():
        if len(sess_list) < 2:
            continue
        ops = [s.get('operation', '').lower() for s in sess_list]
        write_ops = [o for o in ops if o in {'write', 'edit', 'modify', 'delete', 'move', 'archive'}]
        if len(write_ops) < 2:
            continue
        conflicts.append((target, sess_list))

    for e in entries:
        acquired = iso_to_ts(e.get('acquired_at', ''))
        if now() - acquired > STALE_SECONDS:
            stale.append(e)
        else:
            active.append(e)

    print(f'ACTIVE_LOCKS: {len(active)}')
    for e in active:
        print(f"  {e.get('target_path')} {e.get('operation')} by {e.get('session_id')} since {e.get('acquired_at')}")

    print(f'STALE_LOCKS: {len(stale)}')
    for e in stale:
        print(f"  {e.get('target_path')} {e.get('operation')} by {e.get('session_id')} since {e.get('acquired_at')}")

    print(f'CONFLICTS: {len(conflicts)}')
    for target, sess_list in conflicts:
        owners = [f"{s.get('session_id')}({s.get('operation')})" for s in sess_list]
        print(f"  {target} -> {', '.join(owners)}")

    if stale:
        cleaned = []
        for e in active + stale:
            key = f"{e.get('session_id')}:{e.get('lock_name')}"
            if key in data and e in stale:
                del data[key]
                cleaned.append(key)
        COORD_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        print(f'CLEANED_STALE_ENTRIES: {len(cleaned)}')

if __name__ == '__main__':
    main()
