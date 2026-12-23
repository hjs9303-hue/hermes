# Environment Contract Preflight Pattern

## When to use
- systemd user service uses `EnvironmentFile=/path/.env`.
- service fails at startup with `TypeError: int() argument must be a string...` or similar env-related errors.
- you want to fail fast at prestart instead of looping restarts.

## Pattern
```ini
ExecStartPre=/bin/bash -c 'test -f /path/.env || { echo ".env missing"; exit 1; }'
ExecStartPre=/bin/bash -c 'grep -qE "^REQUIRED_KEY=|^ALT_KEY=" /path/.env || { echo "REQUIRED_KEY/ALT_KEY missing"; exit 1; }'
```

## Notes
- `grep -qE` supports multiple alternative key names.
- The error message is visible in `journalctl --user -u <unit> -n 20`.
- Works together with `service_preflight_verify.py` env-contract check.

## Example: watcher service
- Required keys: `TG_API_ID`, `TELEGRAM_API_ID` (at least one must exist).
- Required keys: `TG_API_HASH`, `TELEGRAM_API_HASH` (at least one must exist).
- Required file: `/home/fred9303/bot/.env`.

## Pitfalls
- `.env` may exist but still lack required keys.
- Keys may exist in a different `.env` file; confirm the `EnvironmentFile=` path in the unit.
- If the service uses both `EnvironmentFile=` and inline `Environment=`, the inline values override or supplement the file.
