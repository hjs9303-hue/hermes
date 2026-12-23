# Implementation Gap Audit — 2026-08-07

Read-only audit of Execution Kernel / Capability Manager / Telegram Resource Manager wiring on Hermes.

## Verified Config Routing

- Live gateway PID: 3840931
- Actual config: `/home/fred9303/.hermes/profiles/supervisor_bot/config.yaml`
- HERMES_HOME: `/home/fred9303/.hermes`
- Routing mechanism: `gateway.multiplex_profiles: true` + `profile_routes` list in supervisor_bot config
- 6 Telegram bot routes are defined there, not in runtime/config.yaml or ~/.hermes/config/config.yaml
- Impact: config.yaml routing change requires updating supervisor_bot config and restarting all 6 profile gateways.

## Supervisor Bot Name Mismatch

Current name: `supervisor_bot`
Actual role: Hermes Orchestrator / Profile Multiplexer
- Creates 6 profile gateways from one supervisor gateway process
- Owns Telegram dispatcher/receiver role per `telegram_dispatcher.py`
- state_db, session logs, agent logs, cron, registry all reference this name
- Immediate rename is **forbidden** because of widespread references
- Recommended alias documentation only until Execution Kernel fully takes over routing.

## Component Wiring Status

| Component | Declared Path | Runtime Wired? | Notes |
|-----------|---------------|----------------|-------|
| Capability Manager | `governance/runtime/capability_manager.py` | YES | Loaded by execution_kernel.py; also referenced by telegram_router.py |
| Execution Kernel v0 | `governance/runtime/execution_kernel.py` | PARTIAL | Schema/code exists. `process_intent()` not referenced outside module `main`; enforcement_registry entrypoints declared but enforcement entrypoint not traced to live caller |
| Execution Kernel v1 | `profiles/supervisor_bot/governance/runtime/execution_kernel.py` | PARTIAL | Profile-local variant; same gap |
| Verification Router | `governance/runtime/verification_router.py` | PARTIAL | Canonical and profile-local exist; live caller not confirmed |
| Evidence Writer | `runtime/evidence/evidence_writer.py` | YES | Loaded by execution_kernel; canonical path |
| Event Store | `runtime/events/event_store.py` | YES | Loaded by execution_kernel; append-only JSONL files |
| Telegram Resource Manager | `scripts/telegram_router.py` | PARTIAL | Token loading canonicalized to `runtime/registry/telegram_token.env`, but capability check still uses `subprocess.run([\"python3\", capability_manager.py])` against skill guidance |

## Key Finding

Execution Kernel and supporting components are largely implemented, but supervisor gateway still owns Telegram routing and profile multiplexing via `profile_routes` in supervisor_bot config.yaml. This is the current authority boundary, not a bug.

## Next Actions

1. Replace `telegram_router.py` subprocess capability check with direct import.
2. Identify actual enforcement entrypoint that calls `execution_kernel.process_intent()` from outside the module.
3. After wiring is complete, plan supervisor_bot role migration to Execution Kernel + Dispatcher + Observer.

## Session Update — 2026-08-09

- Action 1 was completed in this session: `scripts/telegram_router.py` and `scripts/briefings/telegram_router.py` now use direct import for `capability_manager.py`.
- This resolves the `PARTIAL` finding for Telegram Resource Manager without changing the 2026-08-07 audit.
