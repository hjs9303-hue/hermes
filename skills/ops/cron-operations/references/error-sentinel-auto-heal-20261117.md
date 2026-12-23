# Error Sentinel Auto-Heal Integration (2026-11-17)

## Context
Extended the 30-minute cron job (`error_sentinel.py`) to actively attempt auto-heal of failed systemd units instead of just observing and alerting.

## Implementation Details

### Cron Job Configuration
- **Schedule**: `*/30 * * * *` (every 30 minutes)
- **Script**: `scripts/error_sentinel.py`
- **Workdir**: `/home/fred9303/.hermes`
- **No Agent**: True (direct script execution)
- **Deliver**: origin (telegram alerts on issues)

### Auto-Heal Flow
```
cron trigger (30min)
    ↓
error_sentinel.py main()
    ↓
check_and_heal_failed_units()
    ├─ systemctl --user list-units --failed
    ├─ For each failed unit:
    │    ├─ _should_skip_auto_heal(unit) → skip if gateway/postgres/llm-proxy
    │    ├─ attempt_auto_heal_unit(unit):
    │    │    ├─ systemctl --user reset-failed <unit>
    │    │    ├─ systemctl --user restart <unit>
    │    │    ├─ sleep 1
    │    │    └─ systemctl --user is-active <unit> → active?
    │    └─ _record_heal_audit(unit, "success"|"failed")
    └─ Return (unhealed_units, healed_units)
```

### Key Functions Added

#### `attempt_auto_heal_unit(unit, env) -> bool`
Single restart attempt: `reset-failed` → `restart` → `is-active` check. Returns True only if unit becomes active.

#### `_should_skip_auto_heal(unit) -> bool`
Excludes critical services requiring manual intervention:
- `hermes-gateway.service` — 7 bots shared, restart affects active sessions
- `hermes-postgres.service` — DB container, data integrity priority
- `hermes-llm-proxy.service` — active proxy connections

#### `_record_heal_audit(unit, result)`
Writes JSONL to `/home/fred9303/.hermes/runtime/audit/auto_heal_log.jsonl`:
```json
{
  "timestamp": "2026-11-17T07:39:00.964285+00:00",
  "event_type": "auto_heal",
  "unit": "hermes-service-health-checker.service",
  "result": "failed",
  "source": "error_sentinel"
}
```

## Verification Results (2026-11-17)

### Test Run
```bash
cd /home/fred9303/.hermes && HERMES_HOME=/home/fred9303/.hermes python3 scripts/error_sentinel.py
```

### Observed Behavior
1. Detected `hermes-service-health-checker.service` failed (news E2E smoke gate failing 525+ consecutive runs)
2. Attempted auto-heal: `reset-failed` → `restart` → `is-active` check
3. Service still failed after restart (root cause: persistent condition, not transient)
4. Correctly logged as `"result": "failed"` in audit log
5. No infinite restart loop — sentinel records failure and moves on

### Design Validation
- ✅ Single attempt per run prevents restart storms
- ✅ Critical services excluded from auto-heal
- ✅ Audit trail created for every attempt
- ✅ Audit logging failure doesn't break sentinel
- ✅ Alerting still works (unhealed units reported)

## Cron Integration Checklist
- [ ] Cron job `error_sentinel` exists with `schedule: */30 * * * *`
- [ ] Script path resolves correctly (`workdir: /home/fred9303/.hermes`)
- [ ] `no_agent: true` for direct execution
- [ ] `notify_on: failure` for alerting
- [ ] Auto-heal audit log created at `runtime/audit/auto_heal_log.jsonl`
- [ ] Telegram alert includes healed/unhealed unit breakdown
- [ ] Cooldown mechanism prevents alert spam (existing)

## Next Steps for Cron Operations
1. **Cron job failure detection** via log mtime (planned 2단계)
2. **Systemd timer failure auto-restart** (planned 2단계)
3. **Telegram 409 conflict detection & resolution** integration (planned 3단계)

## Related Files
- `scripts/error_sentinel.py` — Main sentinel with auto-heal
- `runtime/audit/auto_heal_log.jsonl` — Audit trail
- `systemd-operational-verification` skill — `references/auto-heal-failed-units-20261117.md`