# Inbound Message vs Model Invocation Distinction (2026-09-09)

## 사용자 발견 사인: "E2E 통과했는데 안 된다"

> "모든수단을 동원해 e2e호출테스트는 모두성공인데 모델호출이 안돼 new눌려도 새세션으로 안들어가진다"

## 핵심 문제 패턴

| 검증 단계 | 정상 표준 | 문제 패턴 |
|---|---|---|
| sendMessage | `Sent to telegram` 출력 | ✓ Emit / ✗ 401 |
| inbound message | `inbound message:` 로그 생성 | ❌ 로그 0건 |
| model invocation | `attempt 1/3`, `provider=nous` 로그 | ❌ 로그 미발견 |

## 구조적 원인 (jiwoo_investing_bot 사례)

1. **E2E sendMessage**: jiwoo_hermes_bot gateway가 프로필 라우팅 처리
   - `profile_routes: profile=jiwoo_investing_bot` → gateway에서 처리
   - API 검증만 통과하면 `INBOUND_FALLBACK_OK` 반환

2. **실제 inbound/model 호출**: jiwoo_investing_bot 전용 gateway worker 필요
   - jiwoo_investing_bot-gateway.service가 `not-found/inactive`
   - 실제 inbound 메시지 수신 → agent.turn → model 호출 루프가 동작하지 않음

## 복구 패턴

### 1. 프로필 전용 게이트웨이 서비스 생성
```bash
systemctl stop hermes-gateway.service  # 메인 게이트웨이
# 프로필별 게이트웨이 서비스 생성
systemctl start jiwoo_investing_bot-gateway.service
```

### 2. systemd 유닛 템플릿
```ini
[Unit]
Description=Hermes Gateway (PROFILE_NAME)
After=network-online.target

[Service]
Type=simple
ExecStart=/path/to/venv/bin/python -m hermes_cli.main --profile PROFILE_NAME gateway run
WorkingDirectory=/path/to/profiles/PROFILE_NAME
Environment=HERMES_HOME=/path/to/profiles/PROFILE_NAME
Restart=always

[Install]
WantedBy=default.target
```

## 진단 체크리스트

1. `systemctl status <profile>-gateway.service` → active?
2. `journalctl -u <profile>-gateway.service | grep "inbound message:"` → 로그 생성?
3. `journalctl -u <profile>-gateway.service | grep "provider="` → 모델 호출?
4. `pgrep -a "profile <profile>"` → 프로세스 실행?

## 관련 스트림

- `telegram_409_recovery.sh` - stale session 복구
- `telegram_inbound_probe.sh` - inbound 프로브
- `INBOUND_FALLBACK_OK` 진단 미주 - getMe만으로는 부족