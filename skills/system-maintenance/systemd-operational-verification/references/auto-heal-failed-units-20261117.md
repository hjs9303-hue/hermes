# Failed Unit Auto-Heal Pattern (2026-11-17)

## Context
Extended `scripts/error_sentinel.py` to actively attempt auto-heal of failed systemd units instead of just observing them.

## Implementation

### 1. Core Function: `attempt_auto_heal_unit()`
```python
def attempt_auto_heal_unit(unit: str, env: dict) -> bool:
    """Attempt to reset-failed and restart a failed systemd unit."""
    try:
        subprocess.run(["systemctl", "--user", "reset-failed", unit], env=env, capture_output=True, timeout=10)
        subprocess.run(["systemctl", "--user", "restart", unit], env=env, capture_output=True, timeout=25)
        time.sleep(1)
        res = subprocess.run(["systemctl", "--user", "is-active", unit], capture_output=True, text=True, env=env)
        return res.stdout.strip() == "active"
    except Exception:
        return False
```

### 2. Skip List (Critical Services Requiring Manual Intervention)
```python
def _should_skip_auto_heal(unit: str) -> bool:
    skip_patterns = [
        "hermes-gateway.service",      # 7개 봇 공용 - 신중하게 재시작 필요
        "hermes-postgres.service",     # DB 컨테이너 - 데이터 무결성 우선
        "hermes-llm-proxy.service",    # 프록시 - 연결 중인 요청 영향
    ]
    return any(pattern in unit for pattern in skip_patterns)
```

### 3. Audit Logging
```python
def _record_heal_audit(unit: str, result: str) -> None:
    """Record auto-heal attempt to audit log."""
    audit_entry = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "event_type": "auto_heal",
        "unit": unit,
        "result": result,  # "success" or "failed"
        "source": "error_sentinel"
    }
    audit_dir = HERMES_HOME / "runtime" / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    audit_file = audit_dir / "auto_heal_log.jsonl"
    with open(audit_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(audit_entry, ensure_ascii=False) + "\n")
```

## Integration Point
- Called from `check_and_heal_failed_units()` which runs every 30 minutes via cron (`error_sentinel.py`)
- Returns tuple `(unhealed_units, healed_units)` for alerting

## Verification
```bash
# Run sentinel manually
cd /home/fred9303/.hermes && HERMES_HOME=/home/fred9303/.hermes python3 scripts/error_sentinel.py

# Check audit log
cat /home/fred9303/.hermes/runtime/audit/auto_heal_log.jsonl
```

## Observed Behavior (2026-11-17)
- Detected `hermes-service-health-checker.service` failed (news E2E smoke gate failing for 525+ consecutive runs)
- Attempted auto-heal: `reset-failed` → `restart` → `is-active` check
- Service still failed after restart (root cause: persistent condition, not transient)
- Correctly logged as `"result": "failed"` in audit log
- No infinite restart loop — sentinel records failure and moves on

## Key Design Decisions
1. **No retry loop**: Single attempt per sentinel run prevents restart storms
2. **Skip critical services**: Gateway, Postgres, LLM proxy require human judgment
3. **Audit trail**: Every attempt recorded with timestamp, unit, result, source
4. **Graceful degradation**: Audit logging failure doesn't break sentinel

## Next Extensions (Planned)
- Cron job failure detection via log mtime
- systemd timer failure auto-restart
- Telegram 409 conflict detection & resolution integration