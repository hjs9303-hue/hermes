# Verification Module Standardization (2026-09-03)

## Problem
Verification modules were scattered across multiple directories (`scripts/knowledge_base/`, `scripts/`, `scripts/validation/`) with different import path assumptions. Each new module added path-fragmentation cost, making 5-year maintenance exponentially harder.

## Root Cause (5Why)
1. Surface: new verification modules appear in different directories
2. Direct: no standard directory for verification modules
3. Process: modules created ad-hoc next to their domain code
4. Structure: no single entrypoint or policy registration requirement
5. Root: missing standard convention for verification module placement + policy registration

## Fix Applied
1. Moved all textbook verification modules to `scripts/validation/`:
   - `generate_prompt_sync_check.py`
   - `import_graph_check.py`
   - `runtime_contract_verify.py`
   - `readability_check.py`
   - `textbook_verify_suite.py`
   - `session_end_verify.py`
2. Created backward-compatible symlinks in `scripts/knowledge_base/`
3. Added `textbook_suite` to `verification_policy.yaml`
4. Added `session_end_verify` to `textbook_verify_suite.py` task list

## Standard Convention
- **Canonical location**: `scripts/validation/<module>.py`
- **Legacy callers**: symlink from old location → new location
- **Policy registration**: every suite/module must have an entry in `verification_policy.yaml`
- **Suite composition**: `textbook_verify_suite.py` is the single entrypoint for textbook pipeline verification
- **Non-textbook modules**: `session_end_verify.py` is session-lifecycle only; keep it canonical in `scripts/validation/` and do NOT add it to textbook suite

## Add-Protocol Rule
Add a new verification module with the minimum possible surface:
1. Create `scripts/validation/<module>.py`
2. Implement `run(policy, hermess_root, profiles, auto_repair) → (findings, syncs)`
3. Add one module entry to `governance/verification/verification_policy.yaml`
4. If needed, add one module entry to `runtime/module_contract.yaml`
5. Do NOT create duplicate copies in `scripts/knowledge_base/`, `scripts/verification/`, `scripts/scripts/`, or profile-local `scripts/`
6. Do NOT add session-lifecycle modules to domain suites

## Anti-patterns
- Creating verification modules inside domain directories (`scripts/knowledge_base/`, `scripts/investment/`)
- Wrapper scripts that duplicate `sys.path` hacks instead of using single entrypoint
- Adding modules without registering them in `verification_policy.yaml`
- Mixing session-lifecycle checks with domain-pipeline checks in one suite

## Compound-Interest Effect
Standardizing module placement makes future additions cost ~1 file + 1 policy line instead of cross-directory path fixes. Over 5 years, this prevents N×M drift accumulation where N = new modules and M = legacy call sites.
