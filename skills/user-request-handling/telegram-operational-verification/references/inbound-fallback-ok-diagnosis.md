# INBOUND_FALLBACK_OK 진단 패턴

## 문제 정의

`telegram_inbound_probe.sh` 스크립트가 `INBOUND_FALLBACK_OK`를 반환하는 경우는:
- **getMe API: 200 OK** (인증/발신 가능)
- **inbound message 로그: 미발겡** (수신 불가)

## 원인 분석

### 1원인: Telegram stale session
```
WARNING hermes_plugins.telegram_platform.adapter: [Telegram] Telegram polling reconnect failed: Timed out
```
- `getMe` 200 + sendMessage 성공은 **outbound 경로만 증명**
- `inbound message:` 로그가 없으면 **stale session** 상태

### 2원인: 프로세스가 polling을 시작하지 않음
- 게이트웨이 재시작 후 5분 대기 실패
- `hermes-gateway.service` 프로세스 내 Telegram long polling 미시작

## 복구 절차

### 단계 1: Stale Session 만료 대기
```bash
# 5분 대기 (필수)
sleep 300
```

### 단계 2: 게이트웨이 재시작
```bash
systemctl --user restart hermes-gateway.service
```

### 단계 3: 실제 메시지 전송 + 로그 확인
1. Telegram에서 jiwoo_hermes_bot에게 테스트 메시지 전송
2. 로그 확인:
```bash
journalctl --user -u hermes-gateway.service --since "1 minute ago" --no-pager | grep "inbound message:"
```

### 단계 4: 6봇 전체 검증 (멀티플렉스 게이트웨이)
```bash
for profile in jiwoo_hermes_bot jiwoo_investing_bot supervisor_bot hermes_gpt3_bot hermes_gpt4_bot hermes_gpt12_bot; do
  journalctl --user -u hermes-gateway.service --since "5 minutes ago" --no-pager | grep "inbound message:" | grep "$profile" && echo "✓ $profile" || echo "✗ $profile"
done
```

## 경고 사항

### 절대 금지
- `getMe` 200만 보고 발신 가능으로 확정하지 말 것
- `sendMessage` 성공만으로 inbound 정상으로 판단하지 말 것
- 5분 대기 없이 바로 재시작하지 말 것 → stale session 지속

### 주의 신호
1. `getUpdates` probe = 200, result = [] (비어 있음)
2. `Telegram polling reconnect failed` 로그 지속
3. `inbound message:` 로그 미발생 (5분 이상)

## 토큰 교체 후 추가 절차

토큰을 교체한 후:
1. **프로필 .env 파일 업데이트** (`TELEGRAM_BOT_TOKEN=`)
2. **Secret 파일 업데이트** (`resources/secrets/telegram/bots/*.secret`)
3. **게이트웨이 재시작** (`systemctl --user restart hermes-gateway.service`)
4. **5분 후 inbound 로그 확인**

## 세션 요약

| 항목 | 상태 |
|------|------|
| getMe API | 200 OK |
| sendMessage | 200 OK |
| inbound message | MISSING |
| 복구 방법 | stale session + 재시작 |