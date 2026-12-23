# Service Preflight Recurrence Evidence — 2026-08-06

## Recurrence class
- Service module file missing at runtime
- Service module top-level import OK but runtime import fails inside function
- Service unit still loaded but cannot start, causing repeated OnFailure alerts
- Verification script misses missing module because module-target regex fails

## Evidence
- `llm_proxy.py` was missing from `/home/fred9303/.hermes/scripts/`
- `hermes-llm-proxy.service` failed to start, `restart counter` reached 11+
- `service_preflight_verify.py` returned `pass=23` when module missing because `extract_module_targets` regex group was wrong
- After fixing regex + fallback target append, same missing file case returns `fail` correctly

## Reproduction
1. Move module file out of canonical scripts path
2. Run `systemctl --user daemon-reload`
3. Run `service_preflight_verify.py`
4. Observe service unit missing from findings or findings missing
5. Restore file and confirm `fail` flips to `pass`

## Rules applied
- Rule 3: verification tools are themselves 검증 targets
- Rule 8: triple verification standard required
- New Rule 16: service preflight must check file existence, syntax, and module import
