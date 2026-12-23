# Antigravity Bot Systemd Patterns (2026-11-17)

## Context
Antigravity 봇 4대는 각각 독립적인 텔레그램 봇 토큰을 사용하며, 각각 별도의 systemd 서비스로 관리된다.

## 봇 구성

| 봇 | 서비스명 | 토큰 ID | 상태 |
|----|----------|---------|------|
| 1호기 | hermes-antigravity-bot.service | 8954557186 | ❌ 토큰 불완전 (복구 필요) |
| 2호기 | hermes-antigravity2-bot.service | 7973264298 | ✅ 활성 (409 재시도 로직 적용) |
| 3호기 | hermes-antigravity3-bot.service | 8917327997 | ✅ 활성 (409 재시도 로직 적용) |
| 4호기 | hermes-antigravity4-bot.service | 8989896307 | ✅ 활성 (409 재시도 로직 적용) |

## 토큰 관리

### 토큰 불완전 감지
- `.env`에서 `TELEGRAM_BOT_TOKEN=8954557186:***` 형태로 마스킹되어 있으면 **실제 토큰 없음**
- 마스킹된 값(`***`)은 편집기 표시용, 실제 토큰 값이 아님
- `grep TELEGRAM_BOT_TOKEN .env` 시 `:***`로 끝나면 불완전

### 토큰 복구 절차
1. **BotFather에서 실제 토큰 복사**: `/mybots` → 해당 봇 선택 → `API Token`
2. **`.env`에 실제 값 입력**:
   ```bash
   echo "TELEGRAM_BOT_TOKEN=실제_토큰_값" > /home/fred9303/.hermes/profiles/hermes_antigravity_bot/.env
   ```
3. **기존 .env의 다른 설정 보존** (ALLOWED_USER_ID, WORKSPACE_DIR 등)
4. **서비스 재시작**: `systemctl restart hermes-antigravity-bot.service`

### 토큰 유효성 검증
```bash
# 실제 토큰으로 getMe 호출
curl -s "https://api.telegram.org/bot<실제_토큰>/getMe"
# {"ok":true,"result":{"id":...,"username":"..."}} 면 유효
```

## 시스템드 서비스 등록

### 서비스 파일 구조
각 봇별 독립 systemd 서비스:
- `hermes-antigravity-bot.service` (1호기)
- `hermes-antigravity2-bot.service` (2호기) 
- `hermes-antigravity3-bot.service` (3호기)
- `hermes-antigravity4-bot.service` (4호기)

서비스 파일 위치: `/home/fred9303/.config/systemd/user/hermes-antigravity{i}-bot.service`
WorkingDirectory: `/home/fred9303/.hermes/profiles/hermes_antigravity{i}_bot`

### 서비스 파일 템플릿
```ini
[Unit]
Description=Hermes Antigravity Bot {i}
After=network.target

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303/.hermes/profiles/hermes_antigravity{i}_bot
Environment=HERMES_HOME=/home/fred9303/.hermes
Environment=PYTHONPATH=/home/fred9303/.hermes:/home/fred9303/.hermes/libs
Environment=ANTIGRAVITY_MODEL=gemini-1.5-pro
Environment=ANTIGRAVITY_NO_GEMINI=1
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/profiles/hermes_antigravity{i}_bot/bot.py
Restart=always
RestartSec=30
KillMode=process
KillSignal=SIGTERM
TimeoutStopSec=30
MemoryHigh=3G
MemoryMax=4G
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
```

### ExecStartPre 정리 스크립트
```bash
#!/bin/bash
# /home/fred9303/.hermes/scripts/cleanup_antigravity_bot.sh
# BOT_NAME 인자로 전달받아 해당 봇의 프로세스 트리 완전 정리
BOT_NAME="$1"
if [ -z "$BOT_NAME" ]; then
    exit 1
fi

MAIN_PIDS=$(pgrep -f "profiles/${BOT_NAME}/bot.py" 2>/dev/null || true)

for MAIN_PID in $MAIN_PIDS; do
    if [ -n "$MAIN_PID" ]; then
        pkill -9 -P "$MAIN_PID" 2>/dev/null || true
        sleep 1
        kill -9 "$MAIN_PID" 2>/dev/null || true
    fi
done

pkill -f "agy.*${BOT_NAME}" 2>/dev/null || true
pkill -f "agy" 2>/dev/null || true

for i in {1..10}; do
    REMAINING=$(pgrep -f "profiles/${BOT_NAME}/bot.py" 2>/dev/null | wc -l)
    if [ "$REMAINING" -eq 0 ]; then
        break
    fi
    sleep 1
done

REMAINING_PIDS=$(pgrep -f "profiles/${BOT_NAME}/bot.py" 2>/dev/null || true)
for PID in $REMAINING_PIDS; do
    kill -9 "$PID" 2>/dev/null || true
    pkill -9 -P "$PID" 2>/dev/null || true
done

sleep 1
exit 0
```

## Telegram 409 Conflict 방지

### 문제
- `systemctl restart`는 이전 프로세스 종료와 새 프로세스 시작 간격이 너무 짧아 Telegram 서버 측 polling 세션이 해제되지 않음
- Telegram API는 동일 bot token에 대해 하나의 active polling만 허용

### 해결: stop → wait → start (restart 금지)
```bash
systemctl --user stop hermes-antigravity-bot
# 종료 완료 대기 (프로세스 사라질 때까지)
ps aux | grep "hermes_antigravity_bot/bot.py" | grep -v grep  # 없어야 함
systemctl --user start hermes-antigravity-bot
```

### 다중 봇 순차 재시작 패턴 (2026-11-17 검증 완료)
```bash
# 모든 봇 중지
systemctl --user stop hermes-antigravity2-bot.service hermes-antigravity3-bot.service hermes-antigravity4-bot.service

# 잔여 프로세스 강제 종료
pkill -9 -f "hermes_antigravity.*bot.py"
pkill -9 -f "agy"

# 충분한 대기 (Telegram 서버 세션 정리, 최소 30-60초)
sleep 60

# 순차 재시작 (각 봇 간 20초 이상 간격)
systemctl --user start hermes-antigravity2-bot.service
sleep 20
systemctl --user start hermes-antigravity3-bot.service
sleep 20
systemctl --user start hermes-antigravity4-bot.service
```

### 검증
- 로그에 409 에러 없이 `Starting polling loop...` 메시지만 확인
- Telegram에서 봇에 메시지 전송하여 정상 응답 확인

## bot.py Polling 루프 이중화 방지

### 문제
- `bot.polling(non_stop=True)`가 내부 재시도를 관리하는데, 외부 `while True`가 추가로 `getUpdates` 호출을 발생시켜 409 발생
- 증상: 동일 봇 토큰으로 프로세스가 1개뿐인데도 409 반복, 로그에 "terminated by other getUpdates request"

### 해결
`bot.polling(non_stop=True, ...)`을 `bot.infinity_polling(timeout=..., long_polling_timeout=...)`로 교체. `infinity_polling`은 단일 루프에서 내부 재연결을 관리하여 외부 while 루프와 충돌하지 않는다.

### 409 예외 핸들러 추가 (2026-11-17 추가, 2026-11-18 개선)

```python
# Polling with auto-reconnect (infinity_polling handles reconnection internally)
# Add custom exception handler to catch 409 and retry with backoff

conflict_count = 0
MAX_CONFLICTS = 10

class ConflictExitHandler:
    def handle(self, exc):
        nonlocal conflict_count
        error_str = str(exc)
        if "409" in error_str and "getUpdates" in error_str:
            conflict_count += 1
            logger.warning("409 Conflict detected (count=%d/%d): another bot instance is polling", conflict_count, MAX_CONFLICTS)
            if conflict_count >= MAX_CONFLICTS:
                # 10회 도달 시 60초 대기 후 카운터 리셋 (즉시 종료하지 않음)
                logger.warning("Max 409 conflicts reached (%d). Waiting 60s and resetting counter...", MAX_CONFLICTS)
                import asyncio
                asyncio.create_task(asyncio.sleep(60))
                conflict_count = 0
            return True  # Handled, let infinity_polling retry
        logger.error("Polling error: %s", exc)
        return False

bot.exception_handler = ConflictExitHandler()

# Wait for Telegram server-side getUpdates session to expire
await asyncio.sleep(30)  # 5초 → 30초로 연장

try:
    logger.info("Starting polling loop...")
    await bot.infinity_polling(timeout=60)
```

**개선점 (2026-11-18):**
- `MAX_CONFLICTS=3` → `10`으로 증가
- 단순 `sys.exit(1)` 대신 **60초 대기 후 카운터 리셋**으로 무한 재시도 가능
- `await asyncio.sleep(5)` → `30초`로 연장
- `skip_pending=True` 제거

### remove_webhook 수정 (2026-11-17 수정)
```python
# 변경 전 (오류 발생)
await bot.remove_webhook(drop_pending_updates=True)

# 변경 후 (정상)
await bot.remove_webhook()
```
* `remove_webhook()` 메서드는 `drop_pending_updates` 파라미터를 지원하지 않음

## 토큰 불완전 감지 패턴

### 감지
- `.env`에서 `TELEGRAM_BOT_TOKEN=8954557186:***` 형태로 마스킹되어 있으면 **실제 토큰 없음**
- 마스킹된 값(`***`)은 편집기 표시용, 실제 토큰 값이 아님
- `grep TELEGRAM_BOT_TOKEN .env` 시 `:***`로 끝나면 불완전

### 토큰 복구 절차
1. **BotFather에서 실제 토큰 복사**: `/mybots` → 해당 봇 선택 → `API Token`
2. **`.env`에 실제 값 입력**:
   ```bash
   echo "TELEGRAM_BOT_TOKEN=실제_토큰_값" > /home/fred9303/.hermes/profiles/hermes_antigravity_bot/.env
   ```
3. **기존 .env의 다른 설정 보존** (ALLOWED_USER_ID, WORKSPACE_DIR 등)
4. **서비스 재시작**: `systemctl restart hermes-antigravity-bot.service`

### 토큰 유효성 검증
```bash
# 실제 토큰으로 getMe 호출
curl -s "https://api.telegram.org/bot<실제_토큰>/getMe"
# {"ok":true,"result":{"id":...,"username":"..."}} 면 유효
```

## 주의사항
- **텔레그램 토큰은 마스킹된 값(`***`)으로 판단하지 말고 실제 값으로 검증**
- `.env` 파일의 토큰이 `:***`로 끝나면 미완성 → BotFather에서 실제 토큰 발급 필요
- 각 안티그래비티 봇은 **서로 다른 봇 토큰**을 사용 (충돌 방지)
- 토큰 교체 후: `systemctl restart hermes-antigravity{i}-bot.service`
- 재시작 후 409 Conflict 방지: `stop` → 프로세스 종료 확인 → `start` 순서 (restart 금지)
- **AGENTS.md: `bot.py` 코드 수정 후에는 문법 검사(`py_compile`)만 수행하고 서비스 재시작은 사용자에게 안내**
- **세션 실행 중 `systemctl --user restart hermes-antigravity-bot.service` 절대 금지 (현재 세션 강제 종료)**