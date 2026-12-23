# Dashboard API Contracts — Hermes Dashboard

All 23+ API endpoints with parameters, responses, and usage examples.

## Base URL
```
http://localhost:8082
# Or via Caddy: https://hermes.domain.com
```

## Authentication
Currently no auth required (local network). Add API key middleware if exposing publicly.

## Response Format
```json
{
  "status": "success|error",
  "message": "optional error message",
  "data": { ... }
}
```

---

## Investment

### Validation Loop
```
GET /api/investment/validation-loop?period=1m
```
**Params**: `period` (1w|1m|3m|6m|1y) default: 1m
**Response**:
```json
{
  "status": "success",
  "opportunities": [...],
  "trades": [...],
  "lessons": [...],
  "stats": {"execution_rate": 0.85, "completion_rate": 0.72, "validation_rate": 0.68}
}
```

---

## Bots

### Restart Bot
```
GET /api/bots/restart?bot_id=hermes-antigravity-bot.service
GET /api/bots/restart?bot_id=jiwoo_hermes_bot
```
**Params**: `bot_id` (service name or container name)
**Response**:
```json
{"status": "success", "bot_id": "hermes-antigravity-bot.service", "active": true}
```

### Bot Health Check & Auto-Heal (New 2026-11-19)
```
GET /api/bots/health?auto_heal=false
GET /api/bots/health?auto_heal=true
```
**Params**: `auto_heal` (true|false, default false) — true 시 중지된 서비스 자동 재시작
**Response**:
```json
{
  "status": "success",
  "timestamp": "2026-11-19T01:22:42.220712+00:00",
  "gateway": {
    "active": true,
    "process_count": 1,
    "pids": [1872583],
    "cmdlines": ["..."]
  },
  "bridges": {
    "hermes_antigravity_bot": {
      "name": "안티그래비티 1호기",
      "active": true,
      "memory_mb": 0,
      "cpu_percent": 0.6,
      "pid": 494448,
      "cmdline": "..."
    },
    ...
  },
  "warnings": [],
  "auto_heal": false,
  "healed": [{"target": "hermes-antigravity-bot.service", "result": "restarted"}],
  "summary": {"total": 6, "healthy": 6, "warnings": 0, "healed_count": 0}
}
```

### Anti-Gravity Quota Monitoring (New 2026-11-19)
```
GET /api/bots/quota
```
**Response**:
```json
{
  "status": "success",
  "timestamp": "2026-11-19T01:22:45.348964+00:00",
  "bots": {
    "1호": {
      "week": {"used": 389705, "target": 1000000, "remaining": 610295, "pct_used": 39.0, "pct_remaining": 61.0, "turns": 1947, "bar": "[■■■■□□□□□□]"},
      "day": {"used": 47032, "target": 142857, "remaining": 95825, "pct_used": 32.9, "pct_remaining": 67.1, "turns": 228, "bar": "[■■■□□□□□□□]"},
      "cooldown": {"active": false, "remaining_seconds": 0, "recent_calls": 0, "max_calls_per_turn": 60, "last_activity": null},
      "status": "healthy",
      "brain_dir": "/home/fred9303/.gemini/antigravity-cli/brain",
      "dir_exists": true
    },
    ...
  },
  "summary": {
    "total_bots": 4,
    "total_week_used": 3880475,
    "total_week_target": 4000000,
    "total_week_remaining": 119525,
    "total_pct_used": 97.0,
    "healthy_count": 1,
    "cooldown_count": 0,
    "warning_count": 3,
    "critical_count": 0
  },
  "weekly_reset": {"next_reset_kst": "2026년 11월 23일(월) 00:00 KST", "time_until_reset": "3일 13시간 37분 후"},
  "constants": {"weekly_target_per_bot": 1000000, "daily_target_per_bot": 142857, "max_calls_per_turn": 60, "cooldown_seconds": 300}
}
```

---

## Model Routing

### Routing Metrics
```
GET /api/model/routing-metrics
```
**Response**:
```json
{
  "tiers": {
    "reasoning": {"models": ["nvidia/nemotron-3-ultra"], "weight": 0.4},
    "balanced": {"models": ["nvidia/llama-3.1-70b"], "weight": 0.3},
    "speed": {"models": ["nvidia/nemotron-3-8b"], "weight": 0.2},
    "cost": {"models": ["nvidia/nemotron-3-8b"], "weight": 0.1}
  },
  "proxy_health": {"nvidia": {"success_rate": 0.98, "avg_latency_ms": 280}},
  "cost_estimates": {"nvidia/nemotron-3-ultra": 0.002}
}
```

---

## Knowledge Pipeline

### Pipeline Status
```
GET /api/knowledge/pipeline-status
```
**Response**:
```json
{
  "youtube": {"total": 789, "failed": 16, "recent": [...]},
  "textbooks": {"total": 107, "completed": 46, "failed": 61, "recent": [...]},
  "recent_jobs": [...]
}
```

---

## Cron History

### History
```
GET /api/cron/history?days=30&cron_id=
```
**Params**: `days` (default 30), `cron_id` (optional filter)
**Response**:
```json
{
  "period_days": 30,
  "stats": {"total": 150, "by_status": {"completed": 120, "failed": 20}, "success_rate": 85.0},
  "daily": {"2026-11-15": {"total": 5, "completed": 4}},
  "logs": [...]
}
```

---

## Gateway Config

### Get Config
```
GET /api/gateway/config
```
**Response**: Raw YAML content

### Validate Config
```
POST /api/gateway/config/validate
Content-Type: application/json
{"content": "yaml string..."}
```
**Response**: `{"status": "success", "valid": true, "errors": []}`

### Save Config
```
POST /api/gateway/config/save
Content-Type: application/json
{"content": "yaml string..."}
```
**Response**: `{"status": "success", "message": "저장 완료"}`

### Reload Gateway
```
POST /api/gateway/config/reload
```
**Response**: `{"status": "success", "message": "리로드 요청 전송됨"}`

---

## API Key Vault

### Get All
```
GET /api/vault/get
```
**Response**: `{"status": "success", "vault": {"NVIDIA": {"API_KEY": "abcd...1234"}}, "raw": {...}}`

### Set Key
```
POST /api/vault/set
Content-Type: application/json
{"provider": "NVIDIA", "key_name": "API_KEY", "key_value": "sk-..."}
```

### Delete Key
```
POST /api/vault/delete
Content-Type: application/json
{"provider": "NVIDIA", "key_name": "API_KEY"}
```

### Test Key
```
POST /api/vault/test
Content-Type: application/json
{"provider": "NVIDIA", "key_name": "API_KEY"}
```

### Reload Keys
```
POST /api/vault/reload
```

---

## Alert Channels/Rules

### Get Config
```
GET /api/alert/config
```

### Set Channel
```
POST /api/alert/channel/set
Content-Type: application/json
{"channel_id": "telegram_main", "channel_type": "telegram", "config": {"chat_id": "123"}, "enabled": true}
```

### Delete Channel
```
POST /api/alert/channel/delete
Content-Type: application/json
{"channel_id": "telegram_main"}
```

### Set Rule
```
POST /api/alert/rule/set
Content-Type: application/json
{"rule_id": "cpu_high", "name": "CPU 과부하", "condition": "cpu > 90", "channels": ["telegram_main"], "severity": "warning", "enabled": true}
```

### Delete Rule
```
POST /api/alert/rule/delete
Content-Type: application/json
{"rule_id": "cpu_high"}
```

### Test Notification
```
POST /api/alert/test
Content-Type: application/json
{"channel_id": "telegram_main", "message": "테스트"}
```

---

## DB Backup/Restore

### List Backups
```
GET /api/backup/list
```

### Create Backup
```
POST /api/backup/create
```

### Restore Backup
```
POST /api/backup/restore
Content-Type: application/json
{"backup_name": "backup_20261117_060000"}
```

### Integrity Check
```
POST /api/backup/integrity
Content-Type: application/json
{"backup_name": "backup_20261117_060000"}
```

### Verify Restore
```
POST /api/backup/verify-restore
Content-Type: application/json
{"backup_name": "backup_20261117_060000"}
```

### Prune Old
```
POST /api/backup/prune
Content-Type: application/json
{"keep_days": 30}
```

---

## Stock Master

### Get All
```
GET /api/stock/master
```

### Set Stock
```
POST /api/stock/master/set
Content-Type: application/json
{"ticker": "005930.KS", "name": "삼성전자", "sector": "반도체", "exchange": "KRX", "category": "한국주식", "enabled": true}
```

### Delete Stock
```
POST /api/stock/master/delete
Content-Type: application/json
{"ticker": "005930.KS"}
```

### Import
```
POST /api/stock/master/import
Content-Type: application/json
{"format": "json", "data": "[...]"}
```

### Export
```
POST /api/stock/master/export
Content-Type: application/json
{"format": "json"}
```

---

## Layout

### Get Layout
```
GET /api/layout
```

### Save Layout
```
POST /api/layout/save
Content-Type: application/json
{"cards": {...}, "widgets": {...}, "global": {"theme": "dark", "compact": false}}
```

### Reset Layout
```
POST /api/layout/reset
```

---

## Metrics

### System Metrics
```
GET /api/metrics/system
```

### LLM Proxy Metrics
```
GET /api/metrics/llm-proxy
```

### Request Traces
```
GET /api/metrics/trace?filter=all
```
**Params**: `filter` (all|success|error|slow)

---

## Audit Log / Access Control

### Audit Log
```\nGET /api/audit/log?type=config_change&user=admin&since=2026-11-01&limit=100\n```\n**Params**: `type`, `user`, `since` (ISO date), `limit` (default 100)\n\n**Response**:\n```json\n{\n  "status": "success",\n  "logs": [\n    {\n      "timestamp": "2026-11-17T07:39:00.964285+00:00",\n      "event_type": "auto_heal",\n      "unit": "hermes-service-health-checker.service",\n      "result": "failed",\n      "source": "error_sentinel"\n    },\n    {\n      "timestamp": "2026-11-17T07:38:00.123456+00:00",\n      "event_type": "config_change",\n      "user": "admin",\n      "detail": "gateway.yaml updated"\n    }\n  ]\n}\n```
\n**New event_type (2026-11-17)**: `auto_heal` — error_sentinel 자동 복구 시도 기록\n- 필드: `timestamp`, `event_type`, `unit`, `result` (success/failed), `source`

### Access Control Config
```
GET /api/access/control
```

### Test Access
```
GET /api/access/control/test?ip=192.168.1.100&user=admin
```

### Set Access Control
```
POST /api/access/control/set
Content-Type: application/json
{"ip_whitelist": ["192.168.1.0/24"], "ip_blacklist": ["10.0.0.5"], "allowed_users": ["admin"], "require_2fa": true, "session_timeout_minutes": 30, "max_failed_attempts": 5, "lockout_minutes": 15}
```

---

## WebApp Info

### Get WebApp Config
```
GET /api/webapp/info
```
**Response**:
```json
{
  "webapp": {
    "name": "HERMES 2.0",
    "version": "2.0.0",
    "manifest_url": "/manifest.json",
    "sw_url": "/sw.js",
    "theme_colors": {...},
    "shortcuts": [...],
    "features": {"haptic": true, "biometric": true, "push": true, "offline": true, "main_button": true, "back_button": true}
  }
}
```

---

## Health Check
```
GET /health
```
**Response**: `{"status": "ok", "service": "hermes-dashboard", "version": "2.0", "timestamp": "...", "uptime_seconds": 3600}`

---

## Error Responses
```json
{"status": "error", "message": "설명"}
```
HTTP Status: 400 (bad request), 404 (not found), 500 (server error)

---

## CORS
All endpoints: `Access-Control-Allow-Origin: *`