# Investment System Shape

## Active Telegram Routing Rule
- All investment alerts must route through `telegram_router.py` → `@jiwoo_investing_bot`.
- Default fallback chat ID in `telegram_sender.py`: `5579592681` (supervisor bot). Do not use for investment alerts.

## Verified Python Environment
- Use `/home/fred9303/bot/venv/bin/python3` for all investment scripts.
- Required modules: `telebot`, `matplotlib`, `python-dotenv`.

## Core Files
- `telegram_router.py` — centralized identity loader for investing bot.
- `investment_decision_integrator.py` — decision integration layer.
- `risk_policy.py` — market-regime-dependent buy gate with leverage ETF adjustment.
- `market_regime_engine.py` — market regime analysis engine.
- `screening_alert.py` — stock screening alerts.
- `pattern_alert.py` — pattern detection alerts.
- `infinite_buy_briefing.py` — infinite buy strategy briefing.
- `value_rebalancing_briefing.py` — value rebalancing strategy briefing.
- `morning_briefing.py` — morning briefing + investing chart delivery.

## Cron Schedule
- 07:00 Morning Briefing + Investing Chart
- 07:30 Infinite Buy Briefing
- Weekdays 10:00/14:00 Screening + Pattern Alert

## Key Decisions
- Market Regime Briefing removed from active schedule (redundant with Morning Briefing).
- Investing chart delivery consolidated into `morning_briefing.py`.
- Alert priority: 🔴 action required, 🟡 observation, 🟢 reference, ⚪ record only.
