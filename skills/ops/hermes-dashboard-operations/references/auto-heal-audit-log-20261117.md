# Auto-Heal Audit Log Integration (2026-11-17)

## Context
Added `auto_heal` event type to dashboard audit log API for tracking systemd unit auto-heal attempts from error_sentinel.

## API Changes

### GET `/api/audit/log`
Now returns entries with `event_type: "auto_heal"`:

```json
{
  "status": "success",
  "logs": [
    {
      "timestamp": "2026-11-17T07:39:00.964285+00:00",
      "event_type": "auto_heal",
      "unit": "hermes-service-health-checker.service",
      "result": "failed",
      "source": "error_sentinel"
    }
  ]
}
```

### New Fields for auto_heal
| Field | Type | Description |
|-------|------|-------------|
| `event_type` | string | `"auto_heal"` |
| `unit` | string | systemd unit name (e.g., `hermes-service-health-checker.service`) |
| `result` | string | `"success"` or `"failed"` |
| `source` | string | `"error_sentinel"` |
| `timestamp` | ISO8601 | UTC timestamp of heal attempt |

## Backend Implementation

### Audit Log Storage
- File: `/home/fred9303/.hermes/runtime/audit_log.jsonl` (existing)
- New entries appended by `_log_audit()` in `server.py`
- `error_sentinel.py` writes to separate file: `runtime/audit/auto_heal_log.jsonl`

### Integration Point
`scripts/error_sentinel.py` → `_record_heal_audit()` → writes to `runtime/audit/auto_heal_log.jsonl`
Dashboard `serve_audit_log()` reads from `runtime/audit_log.jsonl`

**Note**: Currently two separate audit log files. Future consolidation planned.

## Dashboard UI
- "감사 로그" 탭에서 `type=auto_heal` 필터로 조회 가능
- 결과 컬럼: `success`/`failed` 색상 구분 표시

## Verification
```bash
# Check auto-heal audit log
cat /home/fred9303/.hermes/runtime/audit/auto_heal_log.jsonl

# Query via API
curl "http://localhost:8082/api/audit/log?type=auto_heal&limit=10"
```

## Related Skills
- `systemd-operational-verification` — `references/auto-heal-failed-units-20261117.md`
- `cron-operations` — `references/error-sentinel-auto-heal-20261117.md`