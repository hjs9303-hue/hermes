# Investing Bot Routing Reference (2026-08-06)

## Canonical routing path

All investment alerts use `telegram_router.get_investing_bot_identity()`.
Caller pattern:

```python
from telegram_sender import send_message
from telegram_router import get_investing_bot_identity

token, chat_id = get_investing_bot_identity()
send_message(text, chat_id=chat_id, token=token)
```

`telegram_router.py` reads both:
- `/home/fred9303/bot/.env`
- `/home/fred9303/.hermes/profiles/jiwoo_investing_bot/.env`

## Why router instead of per-script env loading

Avoids each script maintaining its own dotenv merge. Changing bot identity later requires only one file change instead of N scripts.

## Confirmed working scripts

- `investing_chart_sender.py` — direct investing bot identity
- `screening_alert.py` — via `_load_investing_identity()` → router
- `pattern_alert.py` — via `_load_investing_identity()` → router
- `infinite_buy_briefing.py` — via `_send()` → router
- `value_rebalancing_briefing.py` — via `_send()` → router
- `market_regime_briefing.py` — via `_load_investing_identity()` → router; note analysis engine import requires direct module load fallback in this environment

## Confirmed working environment

- venv: `/home/fred9303/bot/venv/bin/python3` for matplotlib/telebot/bot package
- `/home/fred9303/.hermes/hermes-agent/.venv/bin/python3` also has telebot/matplotlib but runner paths expect `/home/fred9303/bot/venv/bin/python3`
- `PROJECT_ROOT` for scripts under `/home/fred9303/.hermes/scripts/` should resolve to `/home/fred9303` when importing `bot.libs...`

## Cron structure after frequency reduction

- 07:00 — morning briefing + investing chart
- 07:30 — infinite buy briefing
- 평일 10:00, 14:00 — screening alert + pattern alert
- market regime briefing removed
- investing daily chart alarm removed to avoid duplicate chart with morning briefing

## Quality gates added

- BUY approval gate: score >= 60, RR >= 1, success probability >= 40, regime != uncertain
- Signal grading: A/B/C/D instead of BUY/HOLD only
- Cooldown policy: same symbol BUY suppressed for 24h; HOLD suppressed after 3 repeats
- Filter message split: user sees minimal notice, internal logs keep reason codes
