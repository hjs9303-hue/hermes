# WebSocket Protocol — Hermes Dashboard

Event types, payloads, client reconnection logic, and server broadcast patterns.

## Connection
- **Endpoint**: `ws://localhost:8083` (or `wss://hermes.domain.com` via Caddy)
- **Protocol**: Plain WebSocket (no subprotocol)
- **Reconnection**: Client auto-reconnects with exponential backoff (max 10 attempts)

## Message Format
All messages are JSON with newline delimiter (`\n`):
```json
{
  "type": "event_type",
  "timestamp": 1700000000.123,
  "data": { ... }
}
```

## Server → Client Events

### `init` (on connect)
```json
{
  "type": "init",
  "timestamp": 1700000000.123,
  "data": {
    "server_time": 1700000000.123,
    "version": "2.0.0"
  }
}
```

### `metrics_update` (periodic, ~5s)
```json
{
  "type": "metrics_update",
  "timestamp": 1700000000.123,
  "data": {
    "cpu": {"percent": 45.2, "count": 4, "freq_mhz": 1600},
    "memory": {"total_gb": 14.86, "available_gb": 8.05, "used_gb": 6.81, "percent": 45.8, "swap_used_gb": 4.21},
    "disk": {"total_gb": 1831.67, "free_gb": 1608.33, "percent": 11.2},
    "network": {"bytes_sent_mb": 18934482, "bytes_recv_mb": 23314393, "connections": 181},
    "gpu": [],
    "process": {"memory_rss_mb": 121.96, "threads": 5}
  }
}
```

### `bot_status` (on change)
```json
{
  "type": "bot_status",
  "timestamp": 1700000000.123,
  "data": {
    "online": 11,
    "total": 12,
    "bots": [
      {"name": "hermes-antigravity-bot", "status": "active", "pid": 12345},
      {"name": "jiwoo_hermes_bot", "status": "active", "container": "jiwoo_hermes_bot"}
    ]
  }
}
```

### `investment_trade_opened` / `investment_trade_closed`
```json
{
  "type": "investment_trade_opened",
  "timestamp": 1700000000.123,
  "data": {
    "trade_id": 42,
    "ticker": "005930.KS",
    "side": "BUY",
    "quantity": 46.55,
    "price": 193700,
    "strategy_id": "breakout",
    "tp_pct": 10.0,
    "sl_pct": -5.0
  }
}
```

### `approval_update`
```json
{
  "type": "approval_update",
  "timestamp": 1700000000.123,
  "data": {
    "pending_count": 3,
    "approvals": [
      {"id": "auth_001", "action": "config_change", "target": "routing_preference", "created_at": "2026-11-17T10:00:00Z"}
    ]
  }
}
```

## Client Implementation (from index.html)
```javascript
window.wsClient = null;
window.wsReconnectAttempts = 0;
window.wsMaxReconnectAttempts = 10;

function connectWebSocket() {
    const wsUrl = `ws://${window.location.hostname}:8083`;
    window.wsClient = new WebSocket(wsUrl);
    
    window.wsClient.onopen = () => {
        console.log('[WS] Connected');
        window.wsReconnectAttempts = 0;
    };
    
    window.wsClient.onmessage = (event) => {
        try {
            const msg = JSON.parse(event.data);
            handleWebSocketMessage(msg);
        } catch (e) {
            console.warn('[WS] Parse failed:', e);
        }
    };
    
    window.wsClient.onclose = () => {
        console.log('[WS] Disconnected');
        scheduleReconnect();
    };
    
    window.wsClient.onerror = (err) => {
        console.error('[WS] Error:', err);
    };
}

function scheduleReconnect() {
    if (window.wsReconnectAttempts < window.wsMaxReconnectAttempts) {
        window.wsReconnectAttempts++;
        const delay = Math.min(1000 * Math.pow(2, window.wsReconnectAttempts), 30000);
        setTimeout(connectWebSocket, delay);
    } else {
        console.log('[WS] Max retries exceeded');
    }
}

function handleWebSocketMessage(msg) {
    switch (msg.type) {
        case 'init':
            console.log('[WS] Init:', msg.data);
            break;
        case 'metrics_update':
            updateMetricsDisplay(msg.data);
            break;
        case 'bot_status':
            updateBotStatusDisplay(msg.data);
            break;
        case 'investment_trade_opened':
        case 'investment_trade_closed':
            showToast(`${msg.type}: ${JSON.stringify(msg.data)}`);
            if (typeof loadInvestmentValidationLoop === 'function') {
                loadInvestmentValidationLoop();
            }
            break;
        case 'approval_update':
            if (typeof loadApprovals === 'function') loadApprovals();
            break;
        default:
            console.log('[WS] Received:', msg.type, msg.data);
    }
}
```

## Server Broadcast Pattern (from server.py)
```python
def _broadcast_investment_event(self, event_type: str, data: dict):
    if not _WS_CLIENTS:
        return
    payload = {"type": f"investment_{event_type}", "timestamp": time.time(), "data": data}
    message = json.dumps(payload, ensure_ascii=False, default=str) + "\n"
    threading.Thread(target=self._ws_broadcast_thread, args=(message,), daemon=True).start()

def _ws_broadcast_thread(self, message: str):
    with _WS_CLIENTS_LOCK:
        dead = []
        for writer in _WS_CLIENTS:
            try:
                writer.write(message.encode('utf-8'))
                # Note: async drain needed in real async context
            except Exception:
                dead.append(writer)
        for d in dead:
            with _WS_CLIENTS_LOCK:
                _WS_CLIENTS.discard(d)
```

## Reconnection Strategy
- **Max attempts**: 10
- **Backoff**: `min(1000 * 2^attempt, 30000)` ms
- **Jitter**: Not implemented (add if needed)
- **State reset**: `wsReconnectAttempts = 0` on successful open

## Debugging
```bash
# Test connection
wscat -c ws://localhost:8083

# Monitor traffic
tcpdump -i lo -A port 8083

# Check server logs
sudo journalctl -u hermes-dashboard -f | grep -i websocket
```