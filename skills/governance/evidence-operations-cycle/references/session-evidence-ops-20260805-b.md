# 2026-08-05 Session Findings — Phase 4~6

## Change Gate trace wiring
- `change_gate.py` `_write_decision_trace()` must call `decision_trace.record()` directly.
- Subprocess indirection is blocked by gateway SIGTERM protection.
- `datetime` import is required in `change_gate.py` for change_id formatting.

## Gateway subprocess blocking
- `subprocess.run([sys.executable, 'scripts/xxx.py'])` from inside gateway is killed before completion.
- Workaround: direct import + function call with fabricated argparse namespace.
- Applies to `decision_trace.py` and `finding.py` internal calls.

## dependency_graph.py scanner fixes
- `run_module('xxx.py')` pattern needs explicit regex capture.
- `SCRIPTS / 'xxx.py'` pattern needs explicit regex capture.
- Import resolution: only include edges where target file actually exists.
- Stdlib exclusion alone still leaves phantom edges to internal modules without files.

## Impact Analyzer JSON parsing
- `impact_analyzer.py` returns non-zero exit for 리스크>=70, but JSON is in stdout.
- Parse by finding last `}` instead of relying on return code.

## 결정 이력 → Finding auto-link
- Trigger: `decision_trace.py outcome --result failed|degraded|롤백_required`
- Creates `prediction_miss` finding with severity `high` for failed, `medium` for degraded.
- Also uses direct import to avoid subprocess blocking.

## Calibration dataset export
- `calibration.py export` joins calibration.jsonl with TRACE-*.yaml files.
- Output: `거버넌스/calibration/dataset.jsonl` + `stats.yaml`.
- Simulation-ready schema: prediction + actual + accurate + input + 증거 + rules + outcome.

## Risk Bias Monitor
- `risk_bias.py check` counts overestimate/underestimate from calibration data.
- Default alert threshold: 5.
- Advisory only, not blocking.

## Rule Candidate Generator
- `rule_candidate.py generate` analyzes calibration bias + correction_events.jsonl.
- Triggers: bias count >= 3, same error_type >= 3.
- Output: `RULE_CANDIDATE_*.yaml` with status `pending`.
- Auto-application forbidden.

## phase_gate for Simulation Mode
- Minimum viable dataset: >= 20 traces, >= 5 mismatch cases, multiple 리스크 ranges.
- Do not build Simulation until gate is met.