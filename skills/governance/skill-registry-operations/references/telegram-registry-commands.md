# Telegram Registry Command Wrapper

## Context
- Date: 2026-08-06
- Wrapper: `scripts/registry_command.py`
- DB: postgresql://hermes:hermes@localhost:5434/hermes

## Commands
- `/promote <id>` → `registry_promote.py --candidate-id <id> --approved-by telegram:<user_id>`
- `/롤백 v<N>` → `registry_롤백.py --target <N> --operator telegram --reason "telegram 롤백"`
- `/레지스트리 status` → `registry_history_report.py`, filtered summary
- `/레지스트리 history` → `registry_history_report.py`, full output
- `/candidate <id>` → candidate detail from DB

## Auth
- `TELEGRAM_ALLOWED_USER_IDS` comma-separated
- Empty = no restriction

## Notes
- Thin wrapper only; keep business logic in original scripts.
- `registry_history_report.py` sends via `hermes send --to telegram`; set BOT_DIR to repo root when invoked from wrapper.
- Candidate 단위 롤백은 현재 안내 메시지로 처리.
