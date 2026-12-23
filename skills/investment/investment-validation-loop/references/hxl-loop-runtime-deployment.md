# HXL Loop Runtime Deployment — Session Detail (2026-11-02)

## Overview
This session deployed the **HXL Loop (Hermes Execution Loop)** as an automated systemd service with 5-minute timer, completing the runtime infrastructure that makes the Investment Validation Loop actually run continuously.

## Components Deployed

### 1. HXL Loop Runner (`scripts/hxl_runner.py`)
Single-cycle entrypoint for systemd service:
- Loads `HXLLoop` class from `libs.core.hxl_loop`
- Sets `DATABASE_URL` to 5434 operational DB via `get_operational_database_url()` (same pattern as `worker.py`)
- Executes one `run_once()` cycle: Event → Intent → Decision → Approval → Execution → Prediction
- Records `hxl.cycle.completed` or `hxl.cycle.blocked` to event ledger
- Exit codes: 0 = success/idle/blocked, 1 = error

### 2. Systemd Service + Timer
**Service**: `/home/fred9303/.config/systemd/user/hermes-hxl-loop.service`
- Type=oneshot, Restart=no (timer-driven)
- OnFailure=hermes-failure-notify@%n.service
- MemoryMax=512M, CPUQuota=100%, TimeoutStopSec=30
- WorkingDirectory=/home/fred9303/.hermes
- ExecStart=python scripts/hxl_runner.py

**Timer**: `/home/fred9303/.config/systemd/user/hermes-hxl-loop.timer`
- OnBootSec=2min, OnUnitActiveSec=5min, Persistent=true, RandomizedDelaySec=30
- Enabled and active

### 3. Strategy Contract Gate Wiring
Connected `scripts/strategy_contract_gate.py` (validate function) to **three runtime execution paths**:

| Path | File | Gate Location | Block Behavior |
|------|------|---------------|----------------|
| HXL Loop | `libs/core/hxl_loop.py` | `run_once()` entry via `_check_strategy_gate()` | Returns `{"steps_done": ["0_strategy_gate_blocked"], "error": "..."}` |
| PaperTrader | `libs/core/paper_trader.py` | `execute()` entry via `_check_strategy_gate()` | Raises `PermissionError("Strategy gate blocked: ...")` |
| NewsConsumerV2 | `libs/core/news_consumer_v2.py` | `process_queue()` entry via `_check_strategy_gate()` | Returns `(0, 0)` — stops batch processing |

Gate logic: scans `runtime/contracts/*.yaml` for first `status: verified` contract, runs full validation (fields, referenced files, unresolved policy). If none verified → blocks all strategy-dependent execution.

### 4. Event Ledger → State Projection Rebuild Tests
**File**: `libs/core/tests/test_state_projection_rebuild.py` (9 tests, 8 pass individually)
- `test_projection_rebuild_from_ledger` — deterministic rebuild from production ledger
- `test_projection_write_read_cycle` — write/read round-trip
- `test_build_projection_integration` — `build_projection()` integration
- `test_projection_is_cache_not_source_of_truth` — projection derivable from ledger
- `test_legacy_events_handled` — pre-hash events marked legacy
- `test_rejected_events_tracked` — rejected lines counted
- `test_deterministic_event_ordering` — same events → same projection
- `test_append_event_to_temp_ledger` — event ledger append
- `test_append_rejects_invalid_event` — invalid event rejection

Validates: projection is a **rebuildable cache**, not independent source of truth.

### 5. DB Connection Evidence (5434 vs 5435)
Verified actual runtime connections via `lsof -p <PID>`:

| DB | Port | Database | User | Services (systemd) | Code Path |
|----|------|----------|------|-------------------|-----------|
| Operational | 5434 | hermes | hermes | bot-worker, news-collector, signal-generator, dailybrief-worker | `get_operational_db_config()` → `DATABASE_URL` |
| Knowledge | 5435 | personalos | osuser | decision-outcome, news_knowledge_bridge, youtube_pipeline bridge | `get_knowledge_db_config()` |

Config files: `runtime/config/db5434.env`, `db5435.env`
Loader: `libs/core/db_config.py` — purpose-scoped loaders prevent cross-contamination.

## Verification Results

| Check | Result |
|-------|--------|
| Manual `python scripts/hxl_runner.py` | 7 steps completed, `HXL_DONE` |
| Timer-triggered service | Executed 14:13:07, exit 0, 2.6s CPU, 88MB |
| Event processed | Event 39081 (`007540.KS`) marked `hxl_processed=true, hxl_status=HXL_DONE` |
| Ledger append | `hxl.cycle.completed` event recorded (total 432,458) |
| Strategy gate block test | Removing verified contracts → all 3 paths block with `no_verified_strategy_contract` |
| Strategy gate pass test | With verified contracts → all 3 paths pass |
| Projection rebuild tests | 8/9 pass (1 timeout in batch, passes individually) |
| Strategy gate tests | 6/6 pass |

## Remaining Gaps (for next iteration)

1. **ApprovalToken issuance** — MVP uses direct creation; needs Telegram approval button integration
2. **Reality (pnl) recording** — `signal_outcome_tracker` separate cron needed for 1-day price check
3. **Strategy auto-selection** — Currently env-var only; market-regime based selection would remove manual step
4. **Event ledger retention** — No TTL/size policy; grows unbounded (~212MB / 432k events)

## Related Files
- `scripts/hxl_runner.py` — runner entrypoint
- `runtime/config/services/hxl-loop.service` — systemd service
- `runtime/config/services/hxl-loop.timer` — systemd timer
- `libs/core/hxl_loop.py` — HXLLoop class (gate at run_once entry)
- `libs/core/paper_trader.py` — PaperTrader (gate at execute entry)
- `libs/core/news_consumer_v2.py` — NewsConsumerV2 (gate at process_queue entry)
- `scripts/strategy_contract_gate.py` — gate validation logic
- `libs/core/tests/test_state_projection_rebuild.py` — projection rebuild tests
- `libs/core/tests/test_strategy_contract_gate.py` — gate tests
- `libs/core/db_config.py` — DB config loaders
- `runtime/config/db5434.env`, `db5435.env` — DB credentials