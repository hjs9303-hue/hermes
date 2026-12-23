# Lock Simplification Pattern

## Problem
Multiple lock scripts and supporting dashboards/analyzers/정책 suggesters accumulated around session locking. The lock ecosystem became larger than the lock itself.

## Solution
Single file lock + event log.

### Canonical lock file
`런타임/레지스트리/locks/hermes.lock`

### Lock events
`거버넌스/증거/locks/LOCK_EVENT.jsonl`

### Deprecated files
Moved to `scripts/사용 중지_lock_<date>/`:
- `session_lock_analyzer.py`
- `session_lock_correlator.py`
- `session_lock_dashboard.py`
- `session_lock_integration.py`
- `session_lock_observer.py`
- `session_lock_policy_suggester.py`
- `change_gate.py`
- `change_gate_wrapper.py`

### Rule
Do not recreate lock dashboards or analyzers. If analysis is needed, read `LOCK_EVENT.jsonl` directly. Lock acquisition/release is 운영설명서 or wrapped at session boundary only.
