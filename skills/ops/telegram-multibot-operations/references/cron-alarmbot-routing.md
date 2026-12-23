# Session reference: cron→alarmbot routing consolidation

## Target state
All cron/systemd failures route through a single alert bot:
`dispatch_hermes_bot.secret`

## Canonical alert secret
`/home/fred9303/.hermes/resources/secrets/telegram/bots/dispatch_hermes_bot.secret`
Format: `bot_id:TOKEN`

## Verified routing (2026-08-09)
- `hermes-failure-notify@.service` -> `HERMES_ALERT_SECRET=/home/fred9303/.hermes/resources/secrets/telegram/bots/dispatch_hermes_bot.secret`
- `phantom_service_alert@.service` -> same secret
- `telegram_dispatcher.py` -> canonical dir `/home/fred9303/.hermes/resources/secrets/telegram/bots/*.secret`
- Direct `send_telegram_alert.py` test succeeded when `HERMES_ALERT_SECRET` was set explicitly.

## Alertbot operational notes
- This alert bot can return HTTP 404 for `getMe` while still accepting `sendMessage`. Do not use `getMe` alone as the validity check for this bot.
- When invoking `send_telegram_alert.py` manually, always set `HERMES_ALERT_SECRET` explicitly; otherwise it falls back to `~/.secret` and may use a stale token.
- V2 policy: never add duplicate alert services or new symlinks. Reuse `hermes-failure-notify@.service` and `phantom_service_alert@.service` with the single canonical secret.

## Failure-only rule
- cron jobs in `/home/fred9303/.hermes/cron/jobs.json` should use `notify_on: failure` or omit.
- Do not add duplicate alert services; reuse `hermes-failure-notify@.service` and `phantom_service_alert@.service`.

## Verification
Run from `/tmp` to avoid workspace path rules:
```bash
python3 /tmp/hermes-verify-cron-alarmbot-routing.py
```
Expect PASS with 0 issues.
