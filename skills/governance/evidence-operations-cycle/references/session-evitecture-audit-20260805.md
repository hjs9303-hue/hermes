# Session Architecture Audit — 2026-08-05

## Architecture freeze
- Immutable Core Registry: `거버넌스/architecture/freeze_registry.yaml`
- Proposal workflow: `change_proposal.py` create → simulation → approve → promote
- Promotion queue: `거버넌스/architecture/promotion_queue/`
- Versioned 거버넌스 snapshots: `거버넌스/architecture/versions/v1/`

## Data maturity discovery
- Dashboard initially reported trace_count=0 because `INDEX.yaml` lacked `decisions:` key.
- Dashboard initially reported maturity_score=0 because metrics dict hardcoded `simulation_ready=False` and `maturity_score=0` before computed values were wired in.
- Fixed by updating `INDEX.yaml` to include `decisions:` list and wiring `DECISIONS_DIR` constant plus computed `simulation_ready`/`maturity_score` into metrics dict.

## INDEX.yaml required schema
```yaml
decisions:
  - id: TRACE-001
  - id: TRACE-002
last_trace_id: TRACE-005
```
`decision_trace.py` maintains this via `_update_index()` on record.

## Data maturity thresholds
- trace target: 30
- calibration target: 20
- outcome types target: 3
- override target: 3
- simulation_ready = all targets met
- maturity_score = min(100, trace/30*40 + cal/20*30 + outcome_types/3*15 + override/3*15)

## Operational maturity
- Current stage: Observation
- maturity_score: 29/100
- Do not build Simulation until gate is met; predictions will be overfitted guesses.
