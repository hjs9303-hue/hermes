# runtime_contracts_verify 모듈 return-shape fix (2026-08-05)

## Problem
`runtime_contracts_verify.py` returned `(fail(findings), [])` on failure and `(ok(...), [])` on success. `runtime_verify.py`'s `_run_module()` does tuple unpack `findings, syncs = mod.run(...)`, so the dict from `ok()`/`fail()` landed in `findings` and was treated as a finding string. Result:
- stdout showed `findings=["runtime_contracts verified: 7 contracts, 4 rules"]`
- exit code was 1
- `runtime_verify.py` reported `FAIL(22)` because these bogus findings were counted as errors

## Fix
Change `run()` to return plain lists:
```python
if findings:
    return findings, syncs

syncs.append(f"runtime_contracts verified: {len(contracts)} contracts, {len(rules)} rules")
return findings, syncs
```

Update `__main__` to unwrap and wrap with `ok()`/`fail()` only at the boundary:
```python
if __name__ == "__main__":
    findings, syncs = run(None, HERMES, None, None)
    sys.exit(emit(ok("runtime_contracts verified", syncs=syncs) if not findings else fail(findings)))
```

## Verification
- `python3 scripts/validation/runtime_contracts_verify.py` exits 0
- stdout JSON has `status=pass`, `findings=[]`, `syncs=["runtime_contracts verified: 7 contracts, 4 rules"]`
- direct 모듈 import: `findings=0`, `syncs=1`
- `runtime_verify.py all jiwoo_hermes_bot` findings count drops by 6

## Rule
All validation modules must return `(findings: list[str], syncs: list[str])` from `run()`. The orchestrator owns result wrapping, not the 모듈.
