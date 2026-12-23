# Hermes Script Path Auto-Base Reference

## Verified pattern
```python
from pathlib import Path

HERMES_BASE = next(par for par in Path(__file__).resolve().parents if par.name == '.hermes')
if str(HERMES_BASE) == '/':
    HERMES_BASE = Path.home() / '.hermes'
```

## Why depth-relative fails
- `scripts/session_work_lock.py` → needs `parents[2]`
- `scripts/session_lock_integration.py` → needs `parents[2]`
- `skills/거버넌스/session-coordination/scripts/session_conflict_detector.py` → needs `parents[4]`

A single depth value is not enough.

## Hardcode scanner rule
Any script under `.hermes/` must not contain the literal string `/home/<user>/.hermes` in executable code. Only `.hermes` name-based detection is allowed.

## Fallback 정책
If `.hermes` is not found in parent chain, use `Path.home() / '.hermes'`. Do not hardcode `/home/fred9303`.
