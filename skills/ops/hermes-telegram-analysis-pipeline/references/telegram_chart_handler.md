# Telegram chart handler reference

Concrete implementation created in this session for connecting Telegram chart messages to `technical_master.analyze()`.

## Files

- Handler: `bot/libs/analysis/technical/telegram_chart_handler.py`
- Gateway hook: `bot/gateway.py` inside `GatewayService.handle_new_message`
- Vision adapter: `bot/libs/analysis/technical/telegram_vision_adapter.py`
- Existing formatter: `bot/libs/analysis/technical/telegram_formatter.py`

## Verified behavior

Mock-event test result for `SOXL 4시간봉`:

```text
📊 SOXL 4h 기술 분석 결과
현재가: 140.15
점수: 45
요약: MACD 상승, 레짐 UNKNOWN
방향: SELL
진입: 140.15 / 손절: 125.31 / 목표1: 133.88 / 목표2: 133.88
손익비: -0.42
성공확률: 21%
메모: 조건부 진입. 소규모 테스트
시장 국면: UNKNOWN
```

## Known limitation

`telegram_vision_adapter.analyze_chart_image()` currently returns UNKNOWN fields; actual OCR/vision recognition is not implemented yet. Symbol/timeframe extraction from user text is the working path.
