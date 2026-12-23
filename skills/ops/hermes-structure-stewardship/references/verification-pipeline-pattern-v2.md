# Verification Pipeline Pattern

## Canonical layout

- Runner: `런타임/verify/verification_pipeline.py`
- Plugins: `거버넌스/검증/checks/*.py`
- Evidence: `거버넌스/증거/latest_manifest.json`

## Plugin 계약

Each plugin must expose `check()` returning a dict with:
- `check`: plugin name
- `status`: `PASS` / `FAIL` / `ERROR` / `TIMEOUT`
- `stdout`: human-readable detail
- `stderr`: error detail

Plugin stdout/stderr must remain readable JSON strings, not nested plugin output.
The 실행기 loads plugins via `importlib.util` and normalizes output.

## Migration rule

When retiring a 검증 script, move it to `scripts/사용 중지_<date>/`.
Do not keep duplicate 검증 paths active.
Add new checks as plugins, not as new top-level scripts.

## Service check rule

`inactive (dead)` for a timer-triggered batch service is healthy.
Only flag: `failed`, `activating auto-restart`, `not-found`.
