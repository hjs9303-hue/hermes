# Investigation Maintenance Service PYTHONPATH Fix — 2026-09-28

## Problem
`hermes-investigation-maintenance.service` failed with exit-code 1:
```
ModuleNotFoundError: No module named 'scripts'
  File "/home/fred9303/.hermes/scripts/investigation_maintenance_runner.py", line 18
    from scripts.execution_ledger import claim_job, create_job, source_hash, transition
```

## Root Cause
systemd unit ran the script via absolute path without `PYTHONPATH`:
```ini
ExecStart=/usr/bin/python3 /home/fred9303/.hermes/scripts/investigation_maintenance_runner.py
```
Python does NOT auto-add the script's directory to sys.path when invoked by absolute path.
`from scripts.execution_ledger` requires `~/.hermes` (HERMES root) in PYTHONPATH — not `~/.hermes/scripts`.

## Fix
Added `Environment=PYTHONPATH=/home/fred9303/.hermes` to the unit file.
Note: `HERMES_HOME` was already set but Python's import system ignores it.

## Verification
1. Manual run: all 5 phases completed without errors
2. `systemctl --user restart` + `is-active`: active (running)
3. `error_sentinel.py`: `failed_unhealed_units: []`

## Pattern (class-level rule)
When a systemd unit executes a Python script by absolute path and the script uses
`from <package>` imports where `<package>` lives under HERMES_ROOT:
- Set `Environment=PYTHONPATH=<HERMES_ROOT>` in the unit file
- Do NOT rely on `WorkingDirectory` alone — Python's sys.path for absolute-path
  scripts does not include CWD unless explicitly configured
- `HERMES_HOME` env var is for application-level config, NOT Python import resolution
