# 2026-08-05 5-Year Structure Redesign Execution Notes

## SSOT Path Drift Fix
- Canonical SSOT path: `런타임/레지스트리/SSOT_REGISTRY.yaml`
- Stale path found in 5 active scripts: `ssot_drift_check.py`, `hermes_paths.py`, `ssot_distributed_sync.py`, `gov-ssot-드리프트-scan.sh`, `gov-archive-드리프트-alert.sh`
- Also fixed in 검증/스킬 scripts: `completion_verification_gate.py` (2 copies), `ssot_propagate.py`
- `ssot_drift_check.py` root cause: profile-local `HERMES_HOME` calculation was 1-level too shallow
- Fix: candidate path search + `런타임/레지스트리/SSOT_REGISTRY.yaml` existence check

## Quarantine Unification
- Old scattered roots: `quarantine_20260805`, `quarantine2~8`
- Single root: `거버넌스/검증/quarantine`
- Symlink root: `~/.hermes/quarantine` → `거버넌스/검증/quarantine`
- Nested dirs moved to `quarantine/_archive/nested_quarantine_<timestamp>/`
- Consumer scripts patched: `quarantine_delete_watch.py`, `verify_5y_structure.py`

## Profile-Local Governance Real File Cleanup
- Before: 11 real files under `profiles/jiwoo_hermes_bot/거버넌스/`
- After: 0 real files (excluded: quarantine, .snapshot, close_reports)
- Moved to quarantine archive: 검증 JSON snapshots, old close report

## Skills Taxonomy Fix
- Profile-local skills was already a symlink to global `skills/`
- Broken move attempt: `shutil.move()` on symlink moved global content instead of link
- Recovery: moved content back from backup
- Nested duplicate SKILL.md fixed: `검증/hermes-상태-검증/hermes-상태-검증/` merged into parent

## Final Verification
- 37 checks, 0 fail
- quarantine: 0 nested dirs, symlink correct
- profile-local real files: 0
- required symlinks: 7/7
- ssot_drift_check: 0 드리프트
- interface_contract_checker: pass
- runtime_contracts_verify: pass
- skills 4-tree: domain/거버넌스/ops/검증 present
