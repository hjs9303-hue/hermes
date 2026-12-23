# 2026-08-06 Profile-adaptive 드리프트 detector lessons

## Evidence
- `structure_drift_detector.py` hardcoded `jiwoo_hermes_bot` as default profile, causing 오탐s on all other profiles.
- `verify_changed_paths.py` referenced `scripts/validation/` which did not exist; actual modules were in `사용 중지_verification_20260806/validation_dir_20260806_0617/`.
- `ssot_drift_check.py` iterated all profile directories including pseudo-profiles (`거버넌스`, `런타임`), producing `symlink_missing` 오탐s.
- `profile_structures.json` at `런타임/레지스트리/` now defines per-profile required/optional/skip paths.

## Fixes applied
- detector adaptation: reads `런타임/레지스트리/profile_structures.json`, auto-detects active profile, applies profile-specific required/optional checks.
- `scripts/validation/` symlink -> actual 사용 중지 validation dir.
- `ssot_drift_check.py`: skip `shared`, `거버넌스`, `런타임` in profile symlink loop.

## Validation results
- jiwoo_hermes_bot: HEALTHY (PASS 11, FAIL 0)
- supervisor_bot: HEALTHY (PASS 2, FAIL 0, SKIP 2)
- shared: HEALTHY (PASS 3, FAIL 0)
- ssot_drift_check: 0 드리프트, 7 ok
- verify_changed_paths: 9 modules exist (MISSING 0)
