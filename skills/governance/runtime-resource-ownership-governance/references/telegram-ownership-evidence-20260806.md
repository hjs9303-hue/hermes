# Telegram Ownership Evidence — 2026-08-06 Session

## Observed
- telegram_dispatcher.py은 send-only.
  - grep 결과: getUpdates/polling 핸들러 없음
  - 본 파일: EnvironmentFile=/home/fred9303/bot/.env, TELEGRAM_BOT_TOKEN 사용
- profile-local gateway 6개 모두 api.telegram.org ESTABLISHED/CLOSE_WAIT 소켓 보유.
- supervisor_bot gateway 2개 중복 실행 확인.
  - pid 2572532/2572534 둘 다 telegram polling 시도.
  - gateway_state.json fatal/telegram-bot-token_lock.
- gateway_state.json은 프로세스 종료 후에도 stale하게 draining 상태를 유지할 수 있음.

## Evidence Collection Commands
```bash
ps eww -p <pid> | tr ' ' '\n' | grep -i telegram
lsof -p <pid> | grep -i telegram
systemctl --user show hermes-gateway.service | grep -i -E 'env|environment|telegram|token'
grep -R "bot_id\|getUpdates\|polling\|telegram_platform" <profile_logs>
```

## Classification Result
- Pattern: shared token conflict + duplicate gateway polling + stale state after kill
- Action: disable telegram polling on profile-local gateways first; dispatcher remains send-only owner
- Risk: dispatcher가 send-only이므로 inbound owner를 gateway에서 어디로 넘길지 결정 필요

## New Session Findings
- supervisor_bot gateway 중복 1개 kill 시 gateway_state.json이 즉시 갱신되지 않고 stale `draining` 상태로 남음.
- 다음 실행 전에 state 파일 정리 또는 TTL 기반 정리가 필요함.