# Service Environment Contract Patterns

Discovered during P0-2 secret ownership migration on 2026-08-06.

## Problem

Service failures looked like migration breakage, but were actually pre-existing missing env contracts:
- `hermes-watcher.service`: `TG_API_ID`/`TELEGRAM_API_ID` missing → `int(None)` TypeError
- `hermes-telegram-dispatcher.service`: `TELEGRAM_BOT_TOKEN`/`OPENROUTER_API_KEY`/`NVIDIA_API_KEY` missing from `bot/.env`
- `hermes-llm-proxy.service`: unit port 8080 ≠ actual 18080

## Rule

Migration failure ≠ pre-existing service failure. Always check:
1. Is the env key present in the source file the unit actually reads?
2. Is the working directory correct for module-style entrypoints?
3. Is the bind port the same as unit declaration?

## Env Contract Definition

```yaml
ENV_CONTRACT = {
  "hermes-watcher.service": {
    "required_env": ["TG_API_ID", "TELEGRAM_API_ID", "TG_API_HASH", "TELEGRAM_API_HASH", "TG_PHONE", "BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "DATABASE_URL"],
    "fallback_pairs": [["TG_API_ID", "TELEGRAM_API_ID"], ["TG_API_HASH", "TELEGRAM_API_HASH"], ["BOT_TOKEN", "TELEGRAM_BOT_TOKEN"]],
  },
  "hermes-llm-proxy.service": {
    "required_env": ["OPENROUTER_API_KEY", "NVIDIA_API_KEY"],
    "fallback_pairs": [],
  },
  "hermes-telegram-dispatcher.service": {
    "required_env": ["TELEGRAM_BOT_TOKEN", "OPENROUTER_API_KEY", "NVIDIA_API_KEY", "DB_HOST", "DB_NAME", "DB_USER", "DB_PORT"],
    "fallback_pairs": [],
  },
  "telegram-youtube-db-watcher.service": {
    "required_env": ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASS"],
    "fallback_pairs": [],
  },
}
```

## Entrypoint Resolution

Three shapes to handle:
1. `python -m uvicorn llm_proxy:app` → uvicorn module
2. `python -m gateway.main` → python module
3. `python /path/to/script.py` → direct script

Resolution order: cwd → `/home/fred9303/.hermes` → `/home/fred9303/.hermes/scripts`

## Migration Gate Rule

Service must pass ALL preflight checks before systemd unit modification:
- env_contract == pass
- entrypoint_resolution == pass
- No restart loop in last 60s

If any fails: fix service first, migration later.
