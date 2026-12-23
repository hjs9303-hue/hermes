# 2026-08-05 cron/structure repair reference

## Findings

- Root `/home/fred9303/.hermes/cron/jobs.json` had polluted job IDs
  (`.her_.her_.her_jiwoo_jiwoo_jiwoo_...`).
- Root had 4 jobs; profile-local had 34 jobs. Root was stale/partial.
- Some `script` values were relative/bare filenames instead of absolute paths.
- `state_db_retention_gate.py` was registered but missing on disk.
- `검증/interface_contract_checker.py` failed because
  `검증/__init__.py` was missing.

## Repairs applied

- Normalized root `jobs.json` to clean IDs and absolute script paths.
- Backed up both root and profile-local `jobs.json` before editing.
- Added `modify` to `CHANGE_POLICY.yaml` `approval_required`.
- Made `runtime_contracts.yaml` 계약 paths absolute.
- Created `scripts/검증/__init__.py`.
- Created `_interface_contract_checker_impl.py` and repointed
  `verification_gate.py` `CHECK_COMMANDS["interface_contract_checker"]`.
- Fixed `runtime_contracts_verify.py` import from `ROOT` to `HERMES`.

## Verification

Ad-hoc 검증 PASS with 0 findings for:
- jobs.json structure
- CHANGE_POLICY `modify` presence
- runtime_contracts absolute paths
- `runtime_contracts_verify` import and exit 0
- `verification_gate.py --checks interface_contract_checker`
- `validation.unify_output_paths` import

## Reuse

For recurring 드리프트 audits, reuse the checklist in
`SKILL.md` under "Jobs.json normalization checklist"
and "Verification gateway hygiene".
