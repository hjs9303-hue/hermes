# Validation Output Contract Migration
> 2026-08-05 session: 11 validation scripts standardized to single output 계약.

## Why
Mixed `print()` and `json.dumps()` across validation scripts caused:
- stdout/stderr pollution from RuntimeError/NameError/ImportError
- Unreliable JSON parsing for downstream consumers
- No consistent exit code 계약

## The Standard
- Single 모듈: `scripts/validation/output_contract.py`
- `emit(result)` → stdout single-line JSON, handles exit code
- `ok(message, syncs, meta)` and `fail(findings)` build result dict
- Exit codes: pass=0, warning=2, fail=1
- Every validation script: internal `print()` forbidden, only `__main__` calls `emit()`

## Migration Steps
1. Ensure `sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))` before importing `scripts.validation.output_contract`
2. Replace all `print(...)` with returns/accumulators
3. In `__main__`: build result via `ok()`/`fail()`, call `sys.exit(emit(result))`
4. Smoke test: `subprocess.run(['python3', script], capture_output=True, env={**os.environ, 'HERMES_HOME': str(HERMES_HOME)})`
5. Assert: `res.returncode in (0,2)`, `json.loads(res.stdout.strip())` succeeds, `'status' in parsed`

## Common Pitfalls
- `from scripts.hermes_path import ROOT as HERMES` → 모듈 exports `HERMES`, not `ROOT`
- Module-level imports before `sys.path.insert` → `ModuleNotFoundError: No 모듈 named 'scripts'`
- Duplicate imports in same file after patch → remove stale import lines
- Deprecated wrappers must delegate to `verification_gate.py --checks <name>`, not reimplement
- Placeholder vars like `${PROFILE_DIR}` in YAML must be expanded before filesystem checks
