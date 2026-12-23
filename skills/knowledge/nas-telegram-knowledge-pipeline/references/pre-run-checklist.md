# NAS Telegram Pipeline Pre-Run Checklist

Every batch run must verify ALL items before starting.

## Environment Verification

- [ ] `curl -s http://127.0.0.1:18081/health` returns JSON with `"nvidia": {"healthy": true}` and `"nous": {"healthy": true}`
- [ ] `investment_image` in `TASK_ROUTING_POLICY` maps to `"proxy"` (`/home/fred9303/.hermes/libs/core/llm_endpoint.py`)
- [ ] `sys.path` includes `/home/fred9303/.hermes/libs` AND `/home/fred9303/.hermes/scripts/investment`
- [ ] `$HOME/.hermes/config/nous_model_registry.yaml` symlink exists → `/home/fred9303/.hermes/config/nous_model_registry.yaml`
- [ ] `prometheus_client` installed in `/home/fred9303/.venv`
- [ ] `hermes-investment-core` editable install: `pip install -e /home/fred9303/.hermes/libs/`
- [ ] `HERMES_HOME=/home/fred9303/.hermes` set when running `llm_proxy.py`
- [ ] `llm_proxy.py` running on port 18081
- [ ] `save_to_5435.py` HERMES_HOME resolves to `/home/fred9303/.hermes` (not `scripts/`) — DB_CONFIG must contain password
- [ ] `LLM_PROXY_URL` env var is set to `http://127.0.0.1:18081/v1/chat/completions`

## Quick Fix Commands

```bash
# Restart proxy
HERMES_HOME=/home/fred9303/.hermes /home/fred9303/.venv/bin/python -m uvicorn llm_proxy:app --host 0.0.0.0 --port 18081 --log-level info

# Install deps
/home/fred9303/.venv/bin/pip install prometheus_client
/home/fred9303/.venv/bin/pip install -e /home/fred9303/.hermes/libs/ --force-reinstall --no-deps

# Create symlink
mkdir -p $HOME/.hermes/config && ln -sf /home/fred9303/.hermes/config/nous_model_registry.yaml $HOME/.hermes/config/nous_model_registry.yaml

# Fix sys.path in analyzer (edit script header)
# Ensure sys.path.insert(0, os.path.join(HERMES_HOME, "libs")) AND sys.path.insert(0, os.path.join(HERMES_HOME, "scripts", "investment"))
```

## Data Scale Reference

- Channel 22 (개인매매): 1,016 images
- Channel 23 (관점 공유방 2026): 1,020 images
- Channel 24 (차트분석하는남자): 21,289 images
- Total: ~23,325 images
- 5435 existing 차분남 concepts: 12,883

## Large Channel Warning
Channels >10K images (channel 24) may stall after ~1,000 processed. Always verify log content — exit code 0 does NOT guarantee completion. If stalled, kill process and restart with smaller `--limit`.

## Common Failure Modes

| Symptom | Root Cause | Fix |
|---------|-----------|-----|
| `ModuleNotFoundError: No module named 'libs'` | sys.path missing libs | `sys.path.insert(0, os.path.join(HERMES_HOME, "libs"))` |
| `ModuleNotFoundError: No module named 'canonical_paths'` | sys.path missing scripts/investment | `sys.path.insert(0, os.path.join(HERMES_HOME, "scripts", "investment"))` |
| `Nous 모델 레지스트리 없음` | nous_model_registry.yaml symlink missing | Create symlink from `$HOME/.hermes/config/` to `/home/fred9303/.hermes/config/` |
| `Proxy Call Failed` | dispatcher asyncio event loop conflict | Use direct `httpx.AsyncClient` POST instead of `dispatcher.call()` |
| `psycopg2.OperationalError: no password supplied` | save_to_5435.py HERMES_HOME resolution bug | Fix `BRIDGE_DIR.parent.parent` → fallback to `/home/fred9303/.hermes` |
| `ModuleNotFoundError: prometheus_client` | llm_proxy dependency missing | `/home/fred9303/.venv/bin/pip install prometheus_client` |
