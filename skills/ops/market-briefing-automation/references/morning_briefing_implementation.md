# Morning Briefing Implementation Reference

Concrete implementation from the session connecting Telegram inbound
chart requests and scheduled market briefings to `technical_master.analyze()`.

## Files created

- `bot/libs/analysis/technical/telegram_chart_handler.py`
- `.hermes/scripts/morning_briefing.py`
- `bot/gateway.py` hook in `GatewayService.handle_new_message`

## Key implementation choices

- Handler is async and should be called directly from `gateway.py`; do not
  wrap in `run_in_executor` + `ensure_future`.
- Symbol extraction is regex-based over a candidate list including
  `TQQQ`, `SOXL`, `QLD`, `SSO`, `QQQ`, `IWM`, `DIA`, `SPY`, `NVDA`,
  `AAPL`, `TSLA`, `META`.
- Timeframe extraction supports `1h`, `4h`, `1d`, `1wk` via Korean/English hints.
- yfinance is queried with `Ticker.history(...)` and columns are renamed
  lowercase before analysis.
- Briefing uses telebot directly with the language guard copied from
  `telegram_dispatcher.py`.
- Cron job uses `no_agent=True` with script filename only; deliver is `origin`.

## Verified behavior

- Mock-event test confirmed handler replies with formatted analysis text.
- Manual execution via project venv Python successfully sent briefing for
  `TQQQ`, `SOXL`, `QLD`, `SSO`.
- Cron job created with id `ac4164f6d9b5`, next run `2026-08-06T07:00:00+09:00`.

## Pitfalls observed

- `telethon.tl.types.MessageMediaPhoto` import in `telegram_chart_handler.py`
  caused `ModuleNotFoundError` under the cron venv; removed unused import.
- `bot` package import failed in `execute_code` sandbox; use `terminal()`
  with `PYTHONPATH=/home/fred9303` instead.
- `systemctl --user restart hermes-gateway.service` from inside gateway
  session is blocked by 생명주기 guard; use `hermes gateway restart`
  from an external shell.
