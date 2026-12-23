# Session Conflict Detector

Path: `scripts/session_conflict_detector.py`

## Purpose

Reads `session_coordination.json` and reports active locks, stale locks, and conflicts where the same target_path is held by multiple sessions.

## Output format

```
ACTIVE_LOCKS: <count>
  <lock_name> by <session_id> for <target_path>
STALE_LOCKS: <count>
  <lock_name> by <session_id> since <iso8601>
CONFLICTS: <count>
  <target_path> -> <session1>(<lock1>), <session2>(<lock2>)
CLEANED_STALE_ENTRIES: <count>
```

## Coordination file

Path: `/home/fred9303/.hermes/런타임/레지스트리/session_coordination.json`

Key format: `<session_id>:<lock_name>`

## When to run

- Session start: before planning work
- Periodic: as part of session-boundary 검증
- Before batch mutations: check for conflicts on all targets
