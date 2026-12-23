# Execution Kernel Phase 5.5 Notes

## Canary Results

- empty request -> BLOCKED/PREFLIGHT_FAILED
- `/tmp/...` path -> BLOCKED/PATH_CONTRACT_FAILED
- unregistered rule -> BLOCKED/RULE_NOT_FOUND
- failed verification -> BLOCKED/VERIFICATION_FAILED
- Change Control canary -> PASSED, evidence at `runtime/evidence/changes/CANARY-20260806-002-*.json`

## Pitfalls

- `subprocess.run` with `stderr=subprocess` raises AttributeError in some contexts; use `stderr=subprocess.PIPE`.
- `evidence_writer` import requires `runtime` on `sys.path` or package `__init__.py`.
- JSON heredoc via shell stdin can be pre-parsed; use temp file or direct dict call instead.

## Registry v2 Contract Fields

- `rule_id`
- `entrypoint`: execution_kernel.py
- `verification.command`
- `evidence_path`
- `owner.team`
- `status`
