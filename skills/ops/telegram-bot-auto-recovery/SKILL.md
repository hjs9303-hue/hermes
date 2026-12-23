> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: telegram-bot-auto-recovery
description: "Telegram bot 자동 복구 스킬 - 0부터 검토하여 통합 복구 수행"
index_description: "Auto-recovery for Telegram bots with 0-to-horizon investigation"
trigger:
  - "텔레그램 봇 복구"
  - "telegram disconnected"
  - "E2E 실패"
  - "모델 호출 실패"
category: unknown
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - telegram-operational-verification
  - proxy-infrastructure-stabilization
  - service-restart-loop-investigation
  - cron-operations
---

# Telegram Bot Auto-Recovery

Telegram 봇 문제를 0부터 철저히 조사하고 통합 복구를 수행하는 자동화 스킬입니다.

## 🎯 목표

1. **0부터 검토**: Secret 파일 → 프로필 .env → 게이트웨이 → 모델 호출 순서의 전체 경로 검증
2. **통합 복구**: 토큰 문제, 서비스 문제, 구성 문제를 모두 포괄적 해결
3. **자동 검증**: E2E 테스트 + inbound 로그 확인

## 📋 복구 절차 (0부터 검토 순서)

### 단계 1: 프로비저니다션 상태 확인
```bash
# 모든 봇 Secret 파일 확인
for bot in jiwoo_hermes_bot jiwoo_investing_bot supervisor_bot hermes_gpt3_bot hermes_gpt4_bot hermes_gpt12_bot; do
  echo "=== $bot ==="
  cat ~/.hermes/resources/secrets/telegram/bots/${bot}.secret | head -1
done

# 각 프로필 .env 토큰 확인
grep "TELEGRAM_BOT_TOKEN" ~/.hermes/profiles/*/ .env
```

### 단계 2: Telegram API 검증
```bash
# getMe API로 토큰 유효성 확인
for token in $(cat ~/.hermes/resources/secrets/telegram/bots/*.secret); do
  curl -s "https://api.telegram.org/bot${token}/getMe" | grep -q '"ok":true' && echo "✓ $token Valid" || echo "✗ $token Invalid"
done
```

### 단계 3: 게이트웨이 서비스 확인
```bash
# 프로필별 게이트웨이 서비스 상태
for profile in jiwoo_hermes_bot jiwoo_investing_bot supervisor_bot; do
  systemctl --user is-active ${profile}-gateway.service 2>/dev/null || echo "${profile}-gateway.service not found"
done

# 메인 게이트웨이 상태
systemctl --user is-active hermes-gateway.service
```

### 단계 4: 게이트웨이 구성 검증
```bash
# jiwoo_hermes_bot 프로필의 profile_routes
grep -A30 "profile_routes:" ~/.hermes/resources/config/bots/jiwoo_hermes_bot.yaml

# gateway_state.json telegram 연결 상태
cat ~/.hermes/profiles/*/gateway_state.json | grep -o '"telegram":{[^}]*}'
```

### 단계 5: 서비스 생성/시작 (필요시)
```bash
# jiwoo_investing_bot 게이트웨이 서비스 생성 (필요시)
SERVICE_FILE="/home/fred9303/.config/systemd/user/jiwoo_investing_bot-gateway.service"
if [ ! -f "$SERVICE_FILE" ]; then
  cat > "$SERVICE_FILE" << 'EOF'
[Unit]
Description=Hermes Gateway (jiwoo_investing_bot)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=~/.hermes/hermes-agent/.venv/bin/python -m hermes_cli.main --profile jiwoo_investing_bot gateway run
WorkingDirectory=~/.hermes/profiles/jiwoo_investing_bot
Environment="PATH=~/.hermes/hermes-agent/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Environment="VIRTUAL_ENV=~/.hermes/hermes-agent/.venv"
Environment="HERMES_HOME=~/.hermes/profiles/jiwoo_investing_bot"
Restart=always
RestartSec=5
KillMode=mixed
TimeoutStopSec=150
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF
  systemctl --user daemon-reload
fi

systemctl --user start jiwoo_investing_bot-gateway.service
```

### 단계 6: 토큰 동기화 (필요시)
```bash
# Secret 파일 → 프로필 .env 동기화
python3 << 'PYEOF'
import os

tokens = {
    'jiwoo_hermes_bot': '8454891794:...',
    'jiwoo_investing_bot': '8811244832:...  
    'supervisor_bot': '8208216099:...}',
    'hermes_gpt3_bot': '8658066624:...}',
    'hermes_gpt4_bot': '8762195463:...}',
    'hermes_gpt12_bot': '8819726161:...}'
}

for bot_id, token in tokens.items():
    secret_path = f'~/.hermes/resources/secrets/telegram/bots/{bot_id}.secret'
    env_path = f'~/.hermes/profiles/{bot_id}/.env'
    
    if os.path.exists(secret_path):
        with open(secret_path, 'r') as f:
            secret_token = <비밀값은 적지 않음>
        
        # .env 업데이트
        with open(env_path, 'w') as f:
            f.write(f'TELEGRAM_BOT_TOKEN=<비밀값은 적지 않음>
PYEOF
```

### 단계 7: 게이트웨이 재시작
```bash
# 전체 게이트웨이 재시작 (stale session 해결)
systemctl --user restart hermes-gateway.service
systemctl --user restart jiwoo_investing_bot-gateway.service 2>/dev/null || true
sleep 10
```

### 단계 8: E2E 검증
```bash
# 프로필별 sendMessage 테스트
venv_python='~/.hermes/hermes-agent/.venv/bin/python'
for profile in jiwoo_hermes_bot jiwoo_investing_bot supervisor_bot hermes_gpt3_bot hermes_gpt4_bot hermes_gpt12_bot; do
  $venv_python -m hermes_cli.main --profile $profile send --to telegram "E2E 검증 ($profile)" 2>&1 | grep -q "Sent to telegram" && echo "✓ $profile" || echo "✗ $profile"
done
```

### 단계 9: inbound 로그 확인
```bash
# 최근 inbound message 로그 확인
journalctl --user -u hermes-gateway.service --since "5 minutes ago" --no-pager 2>/dev/null | grep "inbound message:"
journalctl --user -u jiwoo_investing_bot-gateway.service --since "5 minutes ago" --no-pager 2>/dev/null | grep "inbound message:"
```

## 📊 검증 기준

### Success Criteria
- ✅ 6/6개 봇: getMe API 유효
- ✅ 6/6개 봇: sendMessage E2E 성공  
- ✅ hermes-gateway.service: active (running)
- ✅ telegram.state: "connected" (gateway_state.json)
- ✅ inbound message: 최소 1건 이상 로그

### Failure Conditions
- ❌ getMe 401/404 → 토큰 재발급 필요
- ❌ sendMessage 401 → .env/.secret 동기화 필요
- ❌ systemd service not-found → 서비스 생성 필요
- ❌ telegram.state: "disconnected" → polling 재시작 필요
- ❌ inbound message 로그 0건 → stale session

## ⚠️ 주요 함정

### 함정 1: 단일 인증으로 전체 복구 결론
- ❌ getMe 200만 보고 전체 정상으로 결론 금지
- ✅ sendMessage + inbound message + gateway_state.json 복합 검증

### 함정 2: 서비스 파일 누락
- ❌ jiwoo_investing_bot-gateway.service가 not-found → 별도 게이트웨이 서비스 생성

### 함정 3: 토큰 동기화 불일치
- ❌ Secret 파일 토큰 ≠ .env 토큰 → 양쪽 모두 업데이트

## 📚 관련 자료
- `references/telegram-inbound-canary-2026-08-15.md`
- `references/new-bot-onboarding-2026-09-05.md`
- `references/multiplex-e2e-2026-08-15.md`