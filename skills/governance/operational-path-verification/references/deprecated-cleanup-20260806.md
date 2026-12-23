# Deprecated Directory Cleanup — 2026-08-06

## Issue
Two 사용 중지 directories were left under `scripts/`:
- `scripts/사용 중지_lock_20260806/`
- `scripts/사용 중지_verification_20260806/`

Both contained active modules still referenced by wrappers or shell hooks.
This caused 표준-path patches to have no operational effect.

## Fix
Moved both directories to:
```
archive/사용 중지_scripts_20260806/사용 중지_lock_20260806/
archive/사용 중지_scripts_20260806/사용 중지_verification_20260806/
```

## Lesson
Any `scripts/사용 중지_*` directory older than 24 hours should be moved to `archive/`.
Otherwise 표준 path patches miss the real file, tests pass on non-operational copies,
and new sessions assume the file is missing.

## Rule
Deprecated directories under `scripts/` must be cleared within 24 hours.
`session_end_verify.py` should warn when 사용 중지 directories remain.
