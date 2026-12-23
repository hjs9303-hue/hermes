# New Bot Onboarding 2026-09-05

## Context
- User requested upgrading from 5-bot to 7-bot system.
- New tokens provided by user via BotFather:
  - supervisor replacement token: `<REDACTED-TELEGRAM-BOT-TOKEN>`
  - dispatch bot token: `<REDACTED-TELEGRAM-BOT-TOKEN>`

## Actions Taken
1. Updated `supervisor_bot/.env` with new supervisor token.
2. Created `dispatch_bot` profile by copying `supervisor_bot` directory.
3. Updated `dispatch_bot/config.yaml` profile references from `supervisor_bot` to `dispatch_bot`.
4. Added `dispatch_bot` entry to `jiwoo_hermes_bot/config.yaml` `gateway.profile_routes`.

## Verification Result
- `supervisor_bot` new token: **401 Unauthorized**
- `dispatch_bot` token: **401 Unauthorized**
- Other existing bots (jiwoo, investing) verified OK with 200.

## Evidence
- Verification command:
  ```
  python3 -c "import requests; r=requests.get('https://api.telegram.org/bot<token>/getMe',timeout=10); print(r.status_code, r.text)"
  ```
- supervisor result: `status 401 {"ok":false,"error_code":401,"description":"Unauthorized"}`
- dispatch result: same 401
- jiwoo result: `status 200 ok=True id=8454891794 username=jiwoo_hermes_bot`

## Lesson
- New BotFather tokens can return 401 if the bot has not been fully activated or the token was copied incorrectly.
- Always verify new tokens with actual Telegram API before adding routes or updating config.
- Do not assume a provided token is valid; validate it first.

## Current Blockers
- supervisor and dispatch tokens both return 401.
- User needs to verify token correctness in BotFather and provide valid tokens before 7-bot system can be activated.
