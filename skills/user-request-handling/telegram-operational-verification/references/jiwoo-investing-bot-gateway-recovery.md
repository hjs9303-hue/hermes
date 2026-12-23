# jiwoo_investing_bot Gateway State Recovery Pattern

## Shared Gateway Startup Failure Recovery (2026-09-26)

### Symptoms

- 여러 봇이 동시에 응답하지 않음
- `hermes-gateway.service`가 `failed` 상태
- 봇 프로세스는 일부 살아 있지만 gateway worker가 기동되지 않음
- 로그에 다음 오류가 기록됨:
  `model.max_tokens out of safe range: 131072`

### Root Cause

`profiles/jiwoo_investing_bot/config.yaml`의 `model.max_tokens`가 gateway preflight 허용 범위인 `1024~8192`를 초과했습니다. 이 프로필 하나의 검증 실패가 multiplex gateway 전체의 시작을 차단해 연결된 7개 봇이 함께 멈췄습니다.

### Recovery Procedure

1. 서비스와 원인을 확인합니다.

```bash
systemctl --user --no-pager status hermes-gateway.service
journalctl --user -u hermes-gateway.service --since "30 min ago" --no-pager -n 100
```

2. 해당 프로필의 값을 `8192` 이하로 수정합니다.

```bash
grep -n "max_tokens" /home/fred9303/.hermes/profiles/jiwoo_investing_bot/config.yaml
# model.max_tokens: 8192
```

3. 재기동 전에 preflight를 실행합니다.

```bash
/home/fred9303/.hermes/hermes-agent/.venv/bin/python \
  /home/fred9303/.hermes/scripts/gateway_preflight.py
```

`PASS: gateway source and all profile context policies are safe to start`가 나와야 합니다. 실패하면 재기동하지 말고 표시된 프로필부터 수정합니다.

4. gateway를 재기동하고 전체 worker 기동을 확인합니다.

```bash
systemctl --user restart hermes-gateway.service
sleep 3
systemctl --user --no-pager --full status hermes-gateway.service
journalctl --user -u hermes-gateway.service --since "15 seconds ago" --no-pager
```

정상 기준은 `Active: active (running)`과 `multiplex runtime started with 7 workers`입니다.

### Separate Provider Failure

gateway가 정상이어도 Antigravity 봇은 Gemini 계정 할당량 소진 시 응답하지 않을 수 있습니다. 이 경우 gateway 설정 문제가 아니므로 `hermes-antigravity-bot.service`를 반복 재기동하지 말고 다른 모델·계정으로 전환합니다.

## Problem Discovery (2026-09-09)

**Key Learning**: `getMe` API success + `sendMessage` success ≠ inbound message flow working.

### Symptoms Observed
- `getMe` API: ✓ Valid (200 OK)
- `sendMessage` E2E: ✓ Success
- **inbound message**: 0건 (수신 실패)
- **getUpdates**: 0건 (empty updates)
- **gateway_state.json**: `telegram.state: "disconnected"` ❌

### Root Cause

`jiwoo_investing_bot` profile's `gateway_state.json` showed `"telegram": {"state": "disconnected"}` even though:
1. The jiwoo_hermes_bot gateway was running
2. All API validations passed
3. sendMessage tests succeeded

This indicated a **stale Telegram session** where the polling connection was not accepting incoming messages, even though outgoing messages worked.

### The jiwoo_investing_bot Profile Specifics

Unlike hermes_gpt12_bot which runs as a standalone profile:
- `jiwoo_investing_bot` is **multiplexed** through jiwoo_hermes_bot gateway via `profile_routes`
- The gateway_state.json tracks the connection state
- When it shows `disconnected`, the inbound path is broken

## Recovery Pattern

### 1. Identify Disconnected State
```bash
# Check gateway_state.json for disconnected profiles
cat /home/fred9303/.hermes/profiles/jiwoo_investing_bot/gateway_state.json | jq '.platforms.telegram.state'
# Expected: "connected"
# If "disconnected": proceed to recovery
```

### 2. Update gateway_state.json (Temporary Fix)
```bash
# Edit the JSON to reflect recovery intent
python3 << 'EOF'
import json
with open('/home/fred9303/.hermes/profiles/jiwoo_investing_bot/gateway_state.json', 'r') as f:
    state = json.load(f)
state['platforms']['telegram']['state'] = 'connected'
state['platforms']['telegram']['updated_at'] = '2026-09-09T11:45:00+00:00'
with open('/home/fred9303/.hermes/profiles/jiwoo_investing_bot/gateway_state.json', 'w') as f:
    json.dump(state, f, indent=2)
EOF
```

### 3. Gateway Restart to Apply Changes
```bash
systemctl --user restart hermes-gateway.service
sleep 10
```

### 4. Verify Inbound Message Flow
```bash
# Send message to jiwoo_investing_bot via Telegram
# Then check inbound log within 30 seconds
journalctl --user -u hermes-gateway.service --since "1 minute ago" --no-pager | grep "inbound message:"
```

## Critical Lesson

**E2E sendMessage success does NOT guarantee inbound message flow.**

The `INBOUND_FALLBACK_OK` probe result means:
- `getMe` 200 ✓
- `inbound message:` log 0건 ❌

This is a **stale session** state requiring manual gateway_state.json correction or full gateway restart with stale session handling.

## Prevention

For multiplexed profiles (jiwoo_investing_bot, supervisor_bot, etc.):
- Monitor gateway_state.json state
- If `telegram.state: "disconnected"` but sendMessage works → stale session
- Restart gateway after 5-minute cooldown to allow Telegram server session expiry

## References

- `telegram-inbound-canary-2026-08-15.md` - getUpdates/ESTAB/inbound message 3-path verification
- `telegram_409_recovery.sh` - Full stop → wait → gateway restart procedure
- `telegram-inbound-probe.sh` - Inbound message detection script
