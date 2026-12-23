# 2026-08-06 Canary Migration Lessons

## Session Findings

### 1. Empty skills/ is not a violation
- hermes_gpt3_bot had 0 files in skills/
- This is an intentional lean profile design
- profile_boundary_check.py must skip empty skills/ directories
- Rule: "actual files exist" exception for skills/

### 2. runtime/ is ownership-based, not location-based
- jiwoo_investing_bot had 25 runtime files (session_changes, runner_cycle.log, outbox)
- These are profile-specific operational data
- Moving to global runtime/ would mix data from different profiles
- Policy: profile-local runtime/ is allowed when data ownership is profile-specific
- Canonical Ownership reference: runtime/evidence/CANONICAL_OWNERSHIP.yaml

### 3. quarantine broken symlinks must be excluded
- session_start_verify.py broken_symlinks check was failing on quarantine internal broken symlinks
- quarantine/archive internal broken symlinks are historical/archived data
- Fix: filter out paths containing 'quarantine' or 'archive' in broken_symlinks check

### 4. Backup directory must exist before mv
- RULE.bak.20260806_1040 backup failed because archive dir didn't exist
- Always mkdir -p archive/deprecated_* before moving files

### 5. Check existing symlinks before creating
- skills/skills circular symlink was created accidentally
- Always check if target path already has symlink/directory before ln -s

### 6. Baseline is mandatory for impact measurement
- baseline-create saves current violation count
- baseline-check compares current vs baseline
- Without baseline, cannot distinguish existing debt from new violations

### 7. Soft Warning policy
- Critical violations: exit 2, block
- Warning violations: record and observe
- Blocking all violations prevents structural improvement

### 8. Canary exclusion criteria
- runtime files > 25: exclude from canary
- Data ownership verification must precede migration

## Evidence Files
- runtime/evidence/verification/verify_canary_migration_20260806.json
- runtime/evidence/changes/INTENT-20260806-003.yaml
- runtime/evidence/changes/INTENT-20260806-004.yaml
- runtime/evidence/changes/CHANGE-20260806-PROFILE-MIGRATION-001.yaml
- runtime/evidence/verification/profile_boundary_baseline_20260806.json
