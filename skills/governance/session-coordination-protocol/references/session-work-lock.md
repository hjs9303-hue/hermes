# Session Work Lock

Path: `scripts/session_work_lock.py`

## Why

`flock` only lives for the process lifetime. Hermes tool calls spawn fresh processes each turn, so `flock` cannot coordinate across them. This script uses a persistent lock file instead.

## Lock file

Path: `/home/fred9303/.hermes/런타임/레지스트리/locks/<lock_name>.lock`

Content (3 lines):
```
<session_id>
<iso8601_timestamp>
<target_path>
```

## Commands

```bash
python3 scripts/session_work_lock.py acquire <lock_name> <session_id> <target_path>
python3 scripts/session_work_lock.py release <lock_name> <session_id>
python3 scripts/session_work_lock.py status [lock_name]
python3 scripts/session_work_lock.py cleanup [older_than_seconds]
```

## Behavior

- **acquire**: if lock exists and owner == current session, refresh timestamp. If owner != session, check stale (>1h). Stale => steal lock. Not stale => fail.
- **release**: verify owner matches, then delete lock file.
- **status**: list all locks or show one lock with stale flag.
- **cleanup**: remove locks older than threshold.

## Test results (2026-08-05)

- session-A acquires test-lock → success
- session-B acquires same lock → fails with LOCKED
- session-A releases → success
- session-B acquires same lock → success
- session-B releases → success
- status reports FREE at end
