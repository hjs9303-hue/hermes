# 2026-11-17 안티그래비티 봇 4대 409 Conflict 복구 사례 상세 기록

## 발생 현상
- 안티그래비티 봇 4대(1~4호기) 중 2, 3, 4호기가 409 Conflict로 계속 재시작 루프
- 1호기는 토큰 불완전(마스킹된 값 `8954557186:***`)으로 401 Unauthorized

## 근본 원인
1. **다중 프로세스 중복 polling**: systemd restart 시 Telegram 서버 세션 정리 간격 부족
2. **bot.py 코드 결함**: 
   - `remove_webhook(drop_pending_updates=True)` 파라미터 오류 (해당 파라미터 미지원)
   - 409 예외 핸들러 부재로 409 발생 시 클린 종료 안 됨
3. **토큰 관리 부실**: 1호기 .env에 실제 토큰 대신 마스킹된 값만 저장

## 해결 조치

### 1. 코드 레벨 수정 (2, 3, 4호기 공통)

**파일: `/home/fred9303/.hermes/profiles/hermes_antigravity{i}_bot/bot.py`**

```python
# 변경 전 (오류 발생)
await bot.remove_webhook(drop_pending_updates=True)

# 변경 후 (정상)
await bot.remove_webhook()

# 409 예외 핸들러 추가 (2026-11-17 버전: 단순 종료)
# 2026-11-18 개선 버전: 재시도 + 카운터 리셋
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

# 설정값
conflict_count = 0
MAX_CONFLICTS = 10

bot.exception_handler = ConflictExitHandler()

# Wait for Telegram server-side getUpdates session to expire
await asyncio.sleep(30)  # 5초 → 30초로 연장

try:
    logger.info("Starting polling loop...")
    await bot.infinity_polling(timeout=60)
```

**핵심 개선점 (2026-11-18):**
- `MAX_CONFLICTS=3` → `10`으로 증가
- 단순 `sys.exit(1)` 대신 **60초 대기 후 카운터 리셋**으로 무한 재시도 가능
- `await asyncio.sleep(5)` → `30초`로 연장 (Telegram 세션 정리 시간 확보)
- `skip_pending=True` 제거 (기본값 사용)

### 2. 운영 레벨 수정

**재시작 절차 (restart 절대 금지, stop → start 순서 준수):**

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

**webhook 강제 삭제 (필요시):**
```bash
curl -X POST "https://api.telegram.org/bot<TOKEN>/deleteWebhook?drop_pending_updates=true"
```

### 3. 토큰 복구 (1호기)

```bash
# BotFather에서 실제 토큰 복사 후 .env 수정
echo "TELEGRAM_BOT_TOKEN=실제_토큰_값" > /home/fred9303/.hermes/profiles/hermes_antigravity_bot/.env
# ALLOWED_USER_ID, WORKSPACE_DIR 등 기존 설정 보존
```

## 검증 결과
- 2, 3, 4호기: 정상 실행 확인 (`active (running)`)
- 1호기: 토큰 복구 대기 중

## 재발 방지 핵심 포인트
1. **restart 명령 절대 금지** - `stop` → 프로세스 완전 종료 확인 → `start` 순서 준수
2. **bot.py에 409 예외 핸들러 필수** - 409 감지 시 `sys.exit(1)`로 클린 종료
3. **충분한 대기 시간** - Telegram 서버 세션 정리 위해 최소 30-60초 대기
4. **순차 재시작** - 각 봇 간 20초 이상 간격 두고 재시작
5. **토큰 마스킹 값(`:***`) 발견 시 즉시 실제 토큰으로 교체** - 편집기 표시용이지 실제 값 아님
6. **코드 수정 시 `py_compile`만 수행하고 재시작은 사용자에게 안내** (AGENTS.md 준수)