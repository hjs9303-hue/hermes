---
name: hermes-dashboard-operations
description: Build/deploy HERMES Dashboard — 13 components, systemd/Caddy, WebSocket, PWA/Telegram WebApp, settings, OOM protection.
trigger: [hermes-dashboard, dashboard-operations, dashboard-deploy, websocket-dashboard, pwa-dashboard, oom-protection]
index_description: Build/deploy HERMES Dashboard — 13 components, systemd/Caddy, WebSocket, PWA/Telegram WebApp, settings, OOM protection.
---

# Hermes Dashboard Operations

Class-level skill for building, deploying, and operating the HERMES 2.0 Dashboard — a 13-component full-stack monitoring and control interface.

## Trigger Conditions
- Building or extending the HERMES dashboard (new tabs, APIs, real-time features)
- Deploying dashboard to production (systemd, Caddy, TLS, WebSocket)
- Debugging dashboard stability issues (OOM kills, port conflicts, restart loops)
- Adding PWA/Telegram WebApp native capabilities
- Implementing settings-based feature toggles

## Core Architecture

### 13 Dashboard Components (in order)
1. **Investment Validation Loop** — `/api/investment/validation-loop` + UI tab
2. **Gateway/Worker Health** — `/api/bots/restart` + one-click recovery
3. **Model Routing/Cost/Performance** — `/api/model/routing-metrics` + tier cards
4. **Knowledge Pipeline Status** — `/api/knowledge/pipeline-status` + YouTube/textbook tables
5. **Cron History Calendar** — `/api/cron/history` + calendar heatmap
6. **Gateway Config Editor** — `/api/gateway/config/*` YAML editor with validate/save/reload
7. **API Key Vault** — `/api/vault/*` Fernet encryption, masked display
8. **Alert Channels/Rules** — `/api/alert/*` multi-channel, severity, test
9. **DB Backup/Restore** — `/api/backup/*` pg_dump/pg_restore via learning.backup
10. **Stock Master Management** — `/api/stock/master/*` CRUD + CSV/JSON import/export
11. **Layout Customization** — `/api/layout/*` drag-drop cards, widget toggles, theme
12. **Real-time Metrics/Tracing** — `/api/metrics/*` system + LLM proxy + request traces
13. **Audit Log/Access Control** — `/api/audit/log`, `/api/access/control/*` IP allow/deny, 2FA

### Tech Stack
- **Backend**: Python `http.server` + `socketserver` (port 8082) + `asyncio` WebSocket (port 8083)
- **Frontend**: Single `index.html` (vanilla JS, CSS variables, no build step)
- **Database**: PostgreSQL via `get_knowledge_db_config()` from `libs/core/db_config.py`
- **Reverse Proxy**: Caddy (auto HTTPS, compression, security headers)
- **Process Manager**: systemd (socket activation, memory limits, auto-restart)

## Deployment Patterns

### Systemd Service Template
```ini
[Service]
MemoryMax=1G
MemoryHigh=800M
MemorySwapMax=512M
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=10
```

### Caddy Reverse Proxy
```caddyfile
hermes.domain.com {
    reverse_proxy 192.168.x.x:8082
    encode gzip zstd
    header { HSTS, CSP, X-Frame-Options, etc }
}
```

### Systemd Socket Activation
```python
listen_fds = int(os.environ.get("LISTEN_FDS", "0"))
if listen_fds > 0:
    inherited_socket = socket.fromfd(3, socket.AF_INET, socket.SOCK_STREAM)
    # use inherited socket
```

## WebSocket Event Bus
- **Port**: 8083 (integrated in main server thread)
- **Channels**: `init`, `metrics_update`, `bot_status`, `investment_trade_opened/closed`, `approval_update`
- **Client**: Auto-reconnect with exponential backoff, message routing via `handleWebSocketMessage()`

## PWA + Telegram WebApp
- **Manifest**: `manifest.json` with shortcuts (투자/차트/모닝), icons, categories
- **Service Worker**: `sw.js` — cache-first static, network-first API, push notifications, periodic sync
- **Telegram WebApp SDK**: `telegram-web-app.js` — fullscreen, main/back buttons, haptic, biometric, theme sync
- **Settings Toggles**: 4 feature flags in localStorage (`hermes-env-websocket`, `pwa`, `webapp`, `sw`)

## Settings Feature Toggles (App Env)
| Toggle | Key | Off Behavior |
|--------|-----|--------------|
| WebSocket | `hermes-env-websocket` | Close connection, no reconnect |
| PWA | `hermes-env-pwa` | Unregister SW, keep cache |
| WebApp | `hermes-env-webapp` | Hide buttons, disable haptic/biometric |
| SW Auto-reg | `hermes-env-sw` | Skip register, keep existing SW |

## OOM Protection (Critical)
**Symptom**: `systemd[1]: Killing process ... with signal SIGKILL` in logs, `code=killed, status=9/KILL`

**Fix**: Add memory limits to ALL long-running systemd services:
```ini
MemoryMax=1G        # Hard limit
MemoryHigh=800M     # Throttle point
MemorySwapMax=512M  # Swap cap
```

Apply to: dashboard, youtube-batch, youtube-bridge, validation-runner, any cron workers.

## Common Pitfalls & Fixes

| Issue | Cause | Fix |
|-------|-------|-----|
| Port 8083 "Address already in use" | WebSocket thread starts before port cleanup | Systemd socket activation OR `SO_REUSEPORT` + `time.sleep(0.5)` before bind |
| IndentationError in async def | Patch mangled indentation | Keep async functions at module level, not inside class |
| POST "Invalid request" | `do_POST` reads body before dispatch | Parse JSON once in `do_POST`, pass to handlers via kwargs |
| OOM Kill on dashboard | youtube_pipeline uses 1.6GB+ uncontrolled | systemd `MemoryMax` on ALL services |
| Telegram WebApp buttons not showing | `tg.MainButton.show()` not called | Call in `initTelegramWebApp()` after `tg.ready()` |
| Gateway bots show "stopped" but gateway runs | systemd `--user` check fails for system service | Use `pgrep -f gateway.main` for process-based detection |
| Caddy upstream returns empty | Missing `header_up Host {host}` | Add `header_up Host {host}` to reverse_proxy |
| `/api/chart/series` 404 | Frontend calls `/api/chart/series` but only `/api/charts/daily-series` registered | Add alias endpoint `/api/chart/series` |
| Settings subtabs empty on click | Subtab activation doesn't trigger data load | Add load calls in `switchSettingsSubTab()` for each subtab |
| Ops subtab buttons not working | Missing element IDs or switchOpsSubTab doesn't handle new tabs | Add btn/section refs in switchOpsSubTab, add loadHealthCheck/loadQuotaStatus functions |
| `/api/bots/health` returns all bridges as inactive | systemctl --user fails in background context | Use `ps aux | grep pattern` for process-based detection instead |
| `/api/bots/health` reports `memory_mb: 0` for all bots | RSS in KB parsed as MB without conversion (`int(float(parts[3]))`) | Convert RSS KB→MB: `memory_mb = int(parts[3]) // 1024`; parse CPU from `parts[2]` |
| `/api/bots/health` misses orphan processes (PPID=1) | Only first `ps aux` match per pattern used; `pgrep` logic doesn't count children | Group by profile path, count all PIDs per bot, flag PPID=1 as orphan/high-risk |
| `/api/bots/health` undercounts bot processes | Single match per bot pattern | Iterate all `ps aux` lines, group by working directory/profile, report total count |
| `/api/investment/workflow` ImportError TEXTBOOKS_DIR | Private module variable `_TEXTBOOKS_DIR` not exported | Use `from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR` |
| IndentationError after patch | Async def at wrong indent level | Keep handler methods inside class DashboardHandler at 4-space indent |
| Chart generation job not polling | Missing /api/jobs/status polling in generateChartAndStrategy | Add pollWorkflowJob with 5s interval until COMPLETED state |
| Chart generation job timeout (18s) | `est_seconds=18` too short for 4-chart + PDF generation | Increase to `est_seconds=60` in `_track_job` call for generate_chart action |
| Ledger state mismatch: SUCCEEDED vs completed | `_finish_job` passes `status="completed"` but ledger expects `SUCCEEDED` | Map `completed`→`SUCCEEDED`, `failed`→`FAILED_FINAL` in `_finish_job` before calling `_record_ledger_job` |
| Ledger query returns SUCCEEDED but dashboard shows RECEIVED | `serve_action_jobs` only checks for `completed`/`failed` strings | Add mapping: `SUCCEEDED`→`completed`, `FAILED_FINAL`→`failed` in state normalization |
| Python module import error for private variable | `TEXTBOOKS_DIR` is `_TEXTBOOKS_DIR` (underscore prefix = private) | Import with underscore: `from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR` |

## 2026-11-20 Stabilization: Process-Based Bot Health & Quota Monitoring

### Bot Health Check (`/api/bots/health`) - Accurate Process Detection
**Key insight**: systemctl `--user` fails in background context; use `ps -eo pid,ppid,rss,pcpu,args` for accurate process detection.

```python
# Correct process detection
r = subprocess.run(["ps", "-eo", "pid,ppid,rss,pcpu,args"], capture_output=True, text=True, timeout=5)
# Group by profile path, count all PIDs per bot, flag PPID=1 as orphan
```

**Metrics correctly extracted:**
- `memory_mb = total_rss_kb // 1024` (RSS in KB → MB)
- `cpu_percent = max(pcpu)` across all processes per bot
- `orphan_pids = [pid for pid in pids if ppid == 1]` (systemd management gap)
- `healthy = active and no orphan_pids` (orphan = non-normal)

### Anti-Gravity Quota Monitoring (`/api/bots/quota`)
**Source**: `~/.gemini/antigravity-cli/brain/usage.json` per bot (4 independent HOME dirs)
- Weekly target: 1,000,000 tokens/bot
- Daily target: 142,857 tokens/bot  
- Turn limit: 60 calls/turn, cooldown: 300s
- Weekly reset: Every Monday 00:00 KST

### Investment Validation Loop Tab (`/api/investment/validation-loop`)
**Pipeline**: Judgment(기회 탐지) → Execution(모의 주문) → Outcome(체결/청산) → Knowledge(검증/학습)
**Current bottleneck**: 1,782 opportunities → 8 trades (0.4%) → 0 validated (0% completion) — trades stuck OPEN

### Investment Workflow Integration (`/api/investment/workflow`)
**Endpoints**: `/api/investment/workflow`, `/api/investment/strategy-briefing`, `/api/textbooks/by-ticker`, `/api/investment/charts-artifacts`, `POST /api/jobs/queue` (generate_chart)
**Timeout fix**: `est_seconds=60` for chart generation (was 18s, too short for 4-chart + PDF)

### Chart Generation Job Status Fix
**Ledger state mapping**: `completed`→`SUCCEEDED`, `failed`→`FAILED_FINAL` in `_finish_job`
**Dashboard normalization**: `SUCCEEDED`→`completed`, `FAILED_FINAL`→`failed` in `serve_action_jobs`
**Timeout**: 60s (was 18s) for 4-chart + 10P PDF generation
**Polling**: `pollWorkflowJob` with 5s interval until COMPLETED

### Private Module Variables
**Rule**: Underscore prefix = private; import with underscore:
```python
from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR
```

### Health Monitor Daemon (`hermes-health-monitor.service`)
- 5-min interval health checks via `/api/bots/health` + `/api/bots/quota`
- Telegram alerts via `send_alert(LEVEL_OPS/LEVEL_CRITICAL, "health", message)`
- Deduplication: bot issues 1hr, quota 2hr cooldown
- Auto-start alert on daemon launch

## New Features (2026-11-19)

### Bot Health Check & Auto-Heal (`/api/bots/health`)
- **Endpoint**: `GET /api/bots/health?auto_heal=false|true`
- **Checks**: Gateway process (PID, memory, CPU), 5 anti-gravity bridges + codex bot (via ps aux pattern matching), thresholds (mem > 2GB, CPU > 80%)
- **Auto-heal**: `auto_heal=true` triggers systemd restart for stopped services
- **UI**: Ops → 헬스체크 & 복구 탭 — 실시간 상태 카드, 경고/복구 완료 패널, 자동 복구 버튼

### Anti-Gravity Quota Monitoring (`/api/bots/quota`)
- **Endpoint**: `GET /api/bots/quota`
- **Source**: `~/.gemini/antigravity-cli/brain/usage.json` per bot (4 independent HOME dirs)
- **Metrics**: Weekly/daily token usage vs targets (1M/142k), turns count, cooldown status (5min/60 calls per turn)
- **UI**: Ops → 안티그래비티 쿼터 탭 — 전체 요약 그리드, 봇별 진행바(주간/일일), 리셋 카운트다운

### Investment Validation Loop Tab (`/api/investment/validation-loop`)
- **Endpoint**: `GET /api/investment/validation-loop?period=1m|1w|3m|6m|1y`
- **Source**: `investment_opportunity`, `paper_trade_log`, `validation_lessons` PostgreSQL tables
- **Pipeline**: Judgment(기회 탐지) → Execution(모의 주문) → Outcome(체결/청산) → Knowledge(검증/학습)
- **UI**: 투자연구소 → ⚖️ 검증 루프 탭 — 기간 선택, 요약 카드 4개, 4단계 상세 패널 그리드
- **Current Bottleneck**: 1,782 opportunities → 8 trades (0.4% execution) → 0 validated (0% completion) — trades stuck in OPEN state

### Investment Workflow Integration (`/api/investment/workflow`)
- **Endpoints**:
  - `GET /api/investment/workflow?ticker=BTC-USD&include_textbooks=true` — 통합 조회
  - `GET /api/investment/strategy-briefing?ticker=BTC-USD` — 전략만
  - `GET /api/textbooks/by-ticker?ticker=BTC-USD` — 교재만
  - `GET /api/investment/charts-artifacts?ticker=BTC-USD` — 차트 아티팩트만
  - `POST /api/jobs/queue` (action=generate_chart, ticker=...) — 백그라운드 생성 트리거
- **Source**: `scripts/chart_delivery` (차트), `scripts/investment/trading_strategy_engine` (전략), `scripts/knowledge_base/textbook_builder` (교재)
- **Pipeline**: 종목 입력 → 차트 4종(PNG) + 10P PDF 리포트 + 실전 타점 브리핑 + 관련 교재 링크 한 화면에서 원클릭
- **UI**: 투자연구소 → 🚀 통합 워크플로 탭 — 종목 입력, [실행] 기존 데이터 조회, [차트+전략 생성] 백그라운드 생성+폴링
- **Chart Artifacts**: 주봉/일봉/4H PNG + 기술분석 리포트 PDF (all in `~/.hermes/charts/{ticker}_*.png/.pdf`)

## Verification Checklist
After any dashboard change:
- [ ] `curl http://localhost:8082/api/metrics/system` → 200 OK
- [ ] `curl http://localhost:8082/api/webapp/info` → 200 OK
- [ ] `curl http://localhost:8082/api/layout` → 200 OK
- [ ] `ss -tlnp | grep -E ':8082|:8083'` → both ports LISTEN
- [ ] `sudo systemctl status hermes-dashboard` → Active (running)
- [ ] Caddy: `curl -H "Host: hermes.local" https://domain/api/metrics/system` → 200 OK
- [ ] Settings toggles persist in localStorage after reload

## References
- `references/dashboard-api-contracts.md` — All 23+ API endpoints with params/responses
- `references/systemd-service-templates.md` — Complete service files with memory limits
- `references/caddy-config.md` — Production Caddyfile with security headers
- `references/websocket-protocol.md` — Event types, payloads, client reconnection logic
- `references/pwa-webapp-setup.md` — Manifest, SW, Telegram SDK integration details
- `references/oom-debugging.md` — OOM kill diagnosis, systemd memory limits, swap tuning
- `references/2026-11-19-bots-health-quota-api.md` — Bot health check & anti-gravity quota APIs
- `references/2026-11-19-validation-loop-tab.md` — Investment validation loop tab (Judgment→Execution→Outcome→Knowledge)