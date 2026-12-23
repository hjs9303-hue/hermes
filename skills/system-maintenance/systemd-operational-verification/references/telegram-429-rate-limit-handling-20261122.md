# Telegram 429 Too Many Requests Rate Limit Handling

## 문제
Telegram API 초당/분당 요청 한도 초과로 발생하는 429 에러 처리 부재
- 증상: `Error code: 429. Description: Too Many Requests: retry after N`
- 메시지 발신(`send_message`, `edit_message_text`)과 수신(`getUpdates`) 모두 차단
- polling exception handler는 polling 429만 처리 → 메시지 전송 429는 못 잡음

## 발생 상황 (2026-11-22)
안티그래비티 3호기/4호기에서 메시지 전송 시 429 발생
- `Too Many Requests: retry after 30713` (약 8.5시간 대기 필요)
- `send_message`, `edit_message_text` 모두 차단되어 응답 없음

## 근본 원인
1. **동일 봇 토큰으로 초당 30건 이상 요청** (Telegram API 제한)
2. **메시지 전송 429는 polling exception handler가 못 잡음**
   - `ConflictExitHandler`는 `getUpdates` 중 발생하는 429만 처리
   - `send_message`, `edit_message_text` 등 outbound 호출 시 429는 예외로 전파됨
3. **메시지 전송 큐/레이트 리밋 부재**로 동시 다발적 전송 시 한도 초과

## 해결: ConflictExitHandler에 429 처리 추가

모든 안티그래비티 봇(`hermes_antigravity_bot`, `hermes_antigravity2_bot`, `hermes_antigravity3_bot`, `hermes_antigravity4_bot`)의 `main()` 함수 내 `ConflictExitHandler`에 추가:

```python
# 429 Too Many Requests 처리
if "429" in error_str or "Too Many Requests" in error_str:
    import re
    retry_after = 30
    m = re.search(r"retry after (\d+)", error_str)
    if m:
        retry_after = int(m.group(1))
    logger.warning("429 Rate limit hit. Waiting %ds before retry...", retry_after)
    import asyncio
    asyncio.create_task(asyncio.sleep(retry_after))
    return True  # Handled, let infinity_polling retry
```

### 적용된 봇
- `hermes_antigravity_bot` (1호기)
- `hermes_antigravity2_bot` (2호기)
- `hermes_antigravity3_bot` (3호기)
- `hermes_antigravity4_bot` (4호기)

## 추가 권장: 메시지 전송 레이트 리밋

polling handler만으로는 메시지 전송(`send_message`, `edit_message_text`) 시 429를 못 잡음. 별도 큐/레이트 리밋 필요:

```python
# 메시지 전송 래퍼 예시
class RateLimitedSender:
    def __init__(self, bot, max_per_second=20):
        self.bot = bot
        self.max_per_second = max_per_second
        self.queue = asyncio.Queue()
        self.last_send = 0
        
    async def send_message(self, *args, **kwargs):
        # 레이트 리밋
        now = time.time()
        wait = max(0, 1.0/self.max_per_second - (now - self.last_send))
        if wait > 0:
            await asyncio.sleep(wait)
        self.last_send = time.time()
        
        # 429 처리 내장
        while True:
            try:
                return await self.bot.send_message(*args, **kwargs)
            except Exception as e:
                if "429" in str(e) or "Too Many Requests" in str(e):
                    retry_after = 30
                    m = re.search(r"retry after (\d+)", str(e))
                    if m:
                        retry_after = int(m.group(1))
                    logger.warning("429 on send_message, waiting %ds", retry_after)
                    await asyncio.sleep(retry_after)
                    continue
                raise
```

## 검증

```bash
# 1. 문법 검사
python3 -m py_compile /home/fred9303/.hermes/profiles/hermes_antigravity3_bot/bot.py

# 2. 서비스 재시작
systemctl --user restart hermes-antigravity3-bot.service

# 3. 429 발생 시 로그 확인
journalctl --user -u hermes-antigravity3-bot -f | grep -E "429|Rate limit|retry after"
```

## 관련 스킬
- `systemd-operational-verification` - 봇 graceful shutdown 패턴과 연계
- `telegram-operational-verification` - 실제 발신 가능 여부 기준 검증
- `telegram-409-conflict-resolver` - 409 Conflict 해결과 연계

## 참고
- Telegram Bot API Limits: https://core.telegram.org/bots/faq#my-bot-is-hitting-limits
- 동일 봇 토큰 초당 30 메시지 제한
- 그룹 채팅에서 20 messages/minute/방 제한