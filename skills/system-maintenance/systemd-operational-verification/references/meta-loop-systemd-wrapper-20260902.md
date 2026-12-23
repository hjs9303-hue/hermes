# Meta-Loop Systemd Wrapper Pattern (2026-09-02)

## Context
A centralized controller like `pipeline_meta_loop.py` needs:
- 5434 operational DB env
- 5435 knowledge DB config
- LLM/provider secrets such as `NVIDIA_API_KEY`

`EnvironmentFile=` in the unit is desirable, but in practice the loaded variables may not reach the Python process. Instead of debugging systemd env loading forever, use a wrapper script.

## Pattern
1. Create a shell wrapper under the project scripts dir.
2. Source `db5434.env` and selectively source `common.env` for LLM keys.
3. Set `HERMES_HOME` and `HOME`.
4. `exec` the venv Python with the controller script.

## Service Unit
```ini
ExecStart=/bin/bash /home/fred9303/.hermes/scripts/knowledge_base/run_pipeline_meta_loop.sh
```

## Verification
```bash
systemctl --user restart <unit>
journalctl --user -u <unit> -n 20
ps aux | grep pipeline_meta_loop
```

## Why This Is Preferable
- Removes dependency on systemd env parsing behavior.
- Keeps env handling versioned in scripts/.
- Matches existing Hermes launcher style, e.g. `run_news_consumer.sh`.