# 2026-08-06 DB Ownership + Watcher Deprecation Session Notes

## Context
- Hermes Investment OS runtime had multiple writers to shared DB paths.
- `telegram_dispatcher.py`, `worker.py`, and `watcher.py` all called `session.commit()` directly.
- `hermes-watcher` was registered in `services.yaml` but not actually running.

## DB Write Ownership Wrapper
- Added `/home/fred9303/.hermes/scripts/db_write_ownership.py`
- Standard interface: `record(owner, target, payload)` -> `WriteUnit` -> `finish(unit, ok, error, duration_ms)`
- Applied to `telegram_dispatcher.py` via `_send_with_ownership()` wrapper.
- Verified with `py_compile` + behavior assert script.

## Watcher Deprecation
- Confirmed `ps -eo cmd | grep watcher.py` showed no running watcher process.
- Updated `/home/fred9303/.hermes/registry/services/services.yaml`:
  - `hermes-watcher.enabled: true` -> `false`
  - Added `deprecated: true`
  - Added note: "telegram_dispatcher가 발송/소비 주체이므로 watcher는 deprecated"
- Watcher secret `telegram_bot_token_watcher.secret` was already in `.stale_secrets.json`; no additional action needed.

## Symlink Chain Path Verification
- Profile-local `scripts/` was a symlink chain: `profiles/jiwoo_hermes_bot/scripts -> profiles/shared/scripts -> .hermes/scripts`
- Initial `write_file` to profile-local `scripts/db_write_ownership.py` silently wrote to `.hermes/scripts/db_write_ownership.py` instead.
- Fix: verify actual resolved path after write using `Path(path).resolve()` or `ls -l`.
- Rule: do not report write success until intended path and resolved path match.

## Orphan Cleanup
- Moved profile-local `archive/governance/*` (3 files) to `archive/orphaned/`
- Moved runtime verification `런타임/검증/session_verify_*.json` (8 files) to `archive/orphaned/런타임검증/`
- Moved `backups/` (26,505 files) to `archive/backups/`
- Verified: source paths no longer exist, destination paths exist.

## Governance Diff Check
- Compared profile-local governance files against canonical `.hermes/governance/`.
- Result: 0 real-file diffs. Only orphans existed; no content divergence.