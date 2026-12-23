# Verification Chain Restore — 2026-08-06 Incident

## Symptom
`session_start_verify_report.json` last updated 2026-08-06 00:05, but `런타임-verify-daily` cron runs at 04:00 daily with `last_status=ok`. Timestamp mismatch indicates the cron is not actually producing fresh reports.

## Root Cause
2026-08-05 cleanup session moved 검증 scripts to `archive/사용 중지_scripts_20260806/` and `archive/verification_consolidation_backup_20260806/`, but did NOT update `cron/jobs.json` references.

## Dependency Chain (actual)
```
cron jobs.json 런타임-verify-daily
  → scripts/run_runtime_verify.py (wrapper)
    → scripts/runtime_verify.py (orchestrator)
      → scripts/validation/ (symlink → 사용 중지_*/validation_dir_*)
        → 13 validation modules (phase0, autorun, broken_symlink, etc.)
          → session_start_verify_report.json
            → telegram_alert.py (Reality Gate check)
            → change_gate.py (change 검증)
            → operational_metrics_collector.py (false_positive_rate)
```

## Findings
- `scripts/run_runtime_verify.py`: missing from active path
- `scripts/runtime_verify.py`: missing from active path
- `scripts/validation/`: symlink pointing to nonexistent `사용 중지_verification_20260806/validation_dir_20260806_0617`
- All 13 validation modules: inaccessible from active `scripts/`
- `scripts/session_start_verify.py`: missing from active path

## Restored Files
- `scripts/run_runtime_verify.py` ← `archive/사용 중지_scripts_20260806/사용 중지_verification_20260806/run_runtime_verify.py`
- `scripts/runtime_verify.py` ← `archive/verification_consolidation_backup_20260806/runtime_verify.py`
- `scripts/validation/` symlink retargeted → `archive/사용 중지_scripts_20260806/사용 중지_verification_20260806/validation_dir_20260806_0617`
- `scripts/session_start_verify.py` ← `archive/사용 중지_scripts_20260806/사용 중지_verification_20260806/session_start_verify.py`

## Verification
- `python3 run_runtime_verify.py` now executes and shows real validation results (not "모듈 missing" errors)
- `python3 session_start_verify.py` executes and produces `session_start_verify_report.json`
- `session_start_verify_report.json` updated to 2026-08-06 07:27

## Remaining Issues (not restored, tracked separately)
- skills taxonomy 드리프트: all profiles show 6 external categories
- `state_db_retention`: jiwoo_hermes_bot inactive 31.9%
- `lesson_append`: jiwoo_hermes_bot LESSON files 0
- `유령 크론`: 기준선 known issue

## Lesson
"Wrapper exists, last_status=ok" does NOT mean the 검증 chain works. Always probe the actual import chain end-to-end when timestamps or report contents look stale.
