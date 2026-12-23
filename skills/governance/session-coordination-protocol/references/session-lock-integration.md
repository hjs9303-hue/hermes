# Session Lock Integration

Path: `scripts/session_lock_integration.py`

## Purpose

Session-aware wrapper around the cooperative lock system. Handles session start check, write lock wrapping, and session end cleanup without blocking reads or other sessions.

## Commands

```bash
python3 scripts/session_lock_integration.py check [session_id]
python3 scripts/session_lock_integration.py end <session_id>
python3 scripts/session_lock_integration.py wrap_write <lock_name> <session_id> <target_path> <command> [args...]
```

## Behavior

- `check`: calls `session_work_lock.py status` and `session_conflict_detector.py`. Never blocks. Warns on write-write conflicts.
- `wrap_write`: acquires lock for `<lock_name>`, runs `<command> [args...]`, releases lock in `finally`. If lock is held by another session, prints `WRAP_BLOCKED` and exits non-zero.
- `end`: loads `session_coordination.json`, releases only entries matching `<session_id>`, removes only that session's keys. Does NOT clear other sessions' locks or read locks.

## Verified E2E sequence

```bash
# Clean 상태
rm -f 런타임/레지스트리/locks/*.lock 런타임/레지스트리/session_coordination.json

# Session A starts
python3 scripts/session_lock_integration.py check

# Session A writes file
python3 scripts/session_lock_integration.py wrap_write file1-write session-A /home/fred9303/.hermes/file1 python3 -c "print('A writing')"

# Session B reads same file concurrently (never blocks)
python3 scripts/session_lock_integration.py acquire_read /home/fred9303/.hermes/file1 session-B

# Session C tries write while A holds lock (blocked)
python3 scripts/session_lock_integration.py acquire_write /home/fred9303/.hermes/file1 session-C; echo "exit=$?"

# Session A ends, releases only its own locks
python3 scripts/session_lock_integration.py end session-A

# Session C writes now succeeds
python3 scripts/session_lock_integration.py wrap_write file1-write session-C /home/fred9303/.hermes/file1 python3 -c "print('C writing')"

# Session B releases read
python3 scripts/session_lock_integration.py release /home/fred9303/.hermes/file1 read session-B

# Session C ends
python3 scripts/session_lock_integration.py end session-C

# Final 상태: no locks, no coordination entries
python3 scripts/session_work_lock.py status
python3 scripts/session_conflict_detector.py
```

## Test results (2026-08-05)

- Session A acquires write → success
- Session C acquires same write while A holds it → exit=1, `LOCKED`
- Session B acquires read while A holds write → success, concurrent read allowed
- Session A ends → only A's write lock released, B's read lock remains
- Session C acquires write after A ends → success
- Session C ends → all locks released, coordination file empty
- Final status: `TOTAL_LOCKS: 0`, `COORD_EMPTY`
