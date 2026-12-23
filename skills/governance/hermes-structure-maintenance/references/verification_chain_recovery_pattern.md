# Verification Chain Recovery Pattern

## Trigger
- `run_runtime_verify.py` exists but `runtime_verify.py` missing from `scripts/`
- `session_start_verify_report.json` is stale or missing despite active cron
- `scripts/validation` symlink target missing or points to nonexistent directory

## Pattern: wrapper exists, backend missing

### Symptoms
1. cron job references `run_runtime_verify.py` → wrapper exists
2. wrapper tries `import runtime_verify` → ModuleNotFoundError
3. `session_start_verify_report.json` never updates
4. `telegram_alert.py`, `change_gate.py`, `operational_metrics_collector.py` all read stale/missing report

### Recovery Order
1. Find `runtime_verify.py` in archive/사용 중지/snapshots
2. Copy to `scripts/runtime_verify.py` (do NOT create new implementation)
3. Run `python3 -m py_compile` on all 3: runtime_verify.py, run_runtime_verify.py, session_start_verify.py
4. Restore `session_start_verify.py` to `scripts/` from archive
5. Fix `scripts/validation` symlink: archive → 사용 중지_scripts path
6. Run `python3 scripts/run_runtime_verify.py` and confirm 모듈 count

### Critical Rule
Never restore wrapper without verifying backend + dependencies first. Wrapper-only restore leaves 검증 chain broken silently.

## Pattern: 사용 중지 move breaks cron reference

### Root Cause
Other sessions move 검증 scripts to 사용 중지/archive but forget to update cron `jobs.json` `script` field.

### Detection
```bash
# 1. Check if script referenced in cron jobs.json exists in scripts/
python3 -c "import json; jobs=json.load(open('cron/jobs.json'))['jobs']; [print(j['script']) for j in jobs if 'verify' in j.get('name','')]"

# 2. Compare with actual file existence
for script in $(grep -oP '"script": "\K[^"]+' cron/jobs.json); do
  test -f "scripts/$script" && echo "OK: $script" || echo "MISSING: $script"
done
```

### Fix
- Update `jobs.json` `script` field to actual path
- OR restore missing file to expected path
- Verify with `python3 scripts/<script> --help` or actual execution

## Intent Analysis Before Restore

### Rule
Before restoring any missing file/path, determine WHY it was moved:

1. Check git/cron history for "사용 중지", "archive", "consolidation" markers
2. Check if other files in same batch were moved together
3. Check if active cron/systemd still references the old path
4. Only then decide: restore to 표준, update references, or leave 사용 중지

### Why This Matters
Blind restore re-establishes broken patterns. Intent-aware restore fixes the actual gap.
