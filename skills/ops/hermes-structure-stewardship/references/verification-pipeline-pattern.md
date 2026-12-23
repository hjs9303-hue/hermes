# Verification Pipeline Pattern

Date: 2026-08-06
Status: Production pattern

## Problem
60+ 검증 scripts scattered across `scripts/`, `거버넌스/scripts/`, `scripts/validation/`, `scripts/검증/`, and `검증/` created 드리프트, duplicate effort, and unclear ownership. Maintenance cost exceeded value.

## Solution
Single 표준 pipeline + plugin directory.

### Canonical 실행기
`런타임/verify/verification_pipeline.py`

### Plugin directory
`거버넌스/검증/checks/*.py`

### Plugin 계약
Each plugin exposes `check()` returning dict with keys:
- `check` (str): plugin name
- `status` (str): `PASS` / `FAIL` / `ERROR`
- `stdout` (str): JSON detail ≤2000 chars
- `stderr` (str): error text ≤500 chars

Pipeline uses `importlib.util.spec_from_file_location` to load plugins and runs each in subprocess with 60s timeout. Results aggregate into `거버넌스/증거/latest_manifest.json`.

### Deprecation pattern
1. Backup original scripts to `scripts/사용 중지_<date>/`
2. Move entire directories to 사용 중지
3. Create replacement plugin with same functional coverage
4. Run pipeline and confirm PASS/FAIL semantics match expectation

### Surviving plugins (v1)
- `ssot_path_check.py`: 표준 SSOT existence
- `process_check.py`: core process alive
- `service_check.py`: systemd hermes units health
- `registry_check.py`: 레지스트리 file hash integrity
- `evidence_check.py`: latest_manifest.json freshness

### Maintenance rule
Do NOT add new top-level 검증 scripts in `scripts/`. Add a plugin to `거버넌스/검증/checks/` instead. Legacy scripts moved to 사용 중지 remain there until explicitly removed after 30 days observation.
