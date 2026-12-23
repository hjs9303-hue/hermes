# 안티그래비티 봇 409 Conflict 복구 패턴 (2026-11-20 재검증)

## 증상
- 안티그래비티 봇 재시작 시 `systemctl restart`로 409 Conflict 반복
- Telegram API: `Conflict: terminated by other getUpdates request`

## 근본 원인
- `systemctl restart`는 이전 프로세스 종료와 새 프로세스 시작 간격이 너무 짧음
- Telegram 서버 측 polling 세션이 아직 해제되지 않은 상태에서 새 인스턴스가 `getUpdates` 시도
- Telegram API는 동일 bot token에 대해 하나의 active polling만 허용

## 해결: stop → start (restart 절대 금지)
```bash
# 올바른 순서
systemctl --user stop hermes-antigravity-bot
# 프로세스 완전 종료 대기 (필수)
ps aux | grep "hermes_antigravity.*bot.py" | grep -v grep  # 없어야 함
systemctl --user start hermes-antigravity-bot

# 4대 모두 순차 적용
for i in 1 2 3 4; do
    svc="hermes-antigravity${i}-bot.service"
    systemctl --user stop "$svc"
    while ps aux | grep -q "hermes_antigravity${i}_bot/bot.py"; do sleep 2; done
    systemctl --user start "$svc"
    sleep 5
done
```

## bot.py 코드 레벨 수정 (근본 해결)
```python
# PollingExceptionHandler 클래스 추가
class PollingExceptionHandler:
    def __init__(self, bot):
        self.bot = bot
    
    async def handle(self, exception):
        if "409" in str(exception) or "Conflict" in str(exception):
            logger.warning("409 Conflict 감지 → 클린 종료")
            await self.bot.close()
            sys.exit(1)  # systemd가 restart 처리

# remove_webhook 수정
await bot.remove_webhook()  # drop_pending_updates=True 제거

# 시작 시 대기
await asyncio.sleep(5)  # Telegram 세션 정리 대기
```

## 헬스 모니터/대시보드 연동
- `hermes-health-monitor.service`에서 `auto_heal` 트리거 시 stop → start 순서 준수
- 헬스체크 API `auto_heal=true` 파라미터로 수동 트리거 가능

## 검증 체크리스트
- [ ] 로그에 409 에러 없이 `Starting polling loop...` 메시지만 확인
- [ ] Telegram에서 봇에 메시지 전송하여 정상 응답 확인
- [ ] `systemctl --user status hermes-antigravity*-bot.service` → active (running)

## 관련 파일
- `/home/fred9303/.hermes/profiles/hermes_antigravity_bot/bot.py`
- `/home/fred9303/.hermes/scripts/cleanup_orphan_processes.py` (auto_heal에서 stop→start 사용)