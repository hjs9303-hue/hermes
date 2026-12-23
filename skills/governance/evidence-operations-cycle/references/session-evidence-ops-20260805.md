# Session Evidence Ops — 2026-08-05

## Confirmed wiring
- `change_gate.py` calls `_write_decision_trace()` immediately after `decide()`.
- `_write_decision_trace()` uses `from decision_trace import record as record_trace` with an args namespace object; it does NOT use subprocess.
- Trace writing failure is swallowed (`except Exception: pass`) except a debug warning was added in one patch and should probably be reverted to `pass` before shipping to reduce noise.

## Verified 런타임 상태
- Evidence Coverage: 95.0%, green/allow
- Dependency graph: 299 nodes, 35 edges (after stdlib + real-file filtering)
- Findings: OPEN 3, CLOSED 1
- Baseline: KI-001 유령 크론 registered
- Decision traces: TRACE-001..004 present in 거버넌스/decisions/
- Health dashboard: HEALTHY
- Telegram alert: NORMAL

## Calibration Engine
- `scripts/calibration.py` records predicted 리스크/decision vs actual outcome per trace.
- `calibration.py record --trace_id TRACE-004 --actual_result success` → CALIBRATED output.
- `calibration.py stats` shows accuracy = accurate_count / total.
- Accuracy definition: predicted_safe matches actual_safe across calibrated traces.
- Insufficient-data traces should be marked explicitly; do not average them into accuracy.

## Outcome schema extension
- `decision_trace.py outcome` now supports: `result`, `notes`, `post_snapshot`, `regression`, `unexpected_change`.
- Preferred outcomes: success, success_with_warning, degraded, failed, 롤백_required.

## Key bug fixes captured
- gateway SIGTERM propagation blocks subprocess from inside gateway process → use direct import
- `유령 크론` only failure → downgrade to `알려진 문제` so 기준선 residue doesn't block core changes
- impact_analyzer nonzero exit → JSON is still in stdout, parse first JSON block only
- dependency_graph stdlib filter alone still leaves phantom internal-모듈 edges → validate candidate file existence
- finding detail may be empty → fallback to `check` field
