# Symlink Unification: cron/jobs.json (2026-09-06)

## Background
Two `jobs.json` files existed:
- `~/.hermes/cron/jobs.json` — execution source (scheduler reads this)
- `~/.hermes/resources/cron/jobs.json` — management inventory (manual sync)

Risk: future sessions could edit the wrong file → jobs never execute (happened before with Health-Check Suite).

## Investigation

### Read callers of `resources/cron/jobs.json`
| Caller | Purpose | Execution path? |
|--------|---------|-----------------|
| `libs/core/change_impact_analyzer.py` | Impact analysis | ❌ Analysis tool |
| `scripts/verify_model_consistency.py` | Model drift detection | ❌ Verification tool |

### Write callers
0 findings — safe to convert to symlink.

## Execution
```bash
# 1. Backup
cp ~/.hermes/cron/jobs.json ~/.hermes/cron/jobs.json.bak.20260906

# 2. Remove duplicate, create symlink
rm ~/.hermes/resources/cron/jobs.json
ln -s ../../cron/jobs.json ~/.hermes/resources/cron/jobs.json
```

## Verification
- `readlink ~/.hermes/resources/cron/jobs.json` → `../../cron/jobs.json` ✅
- `diff ~/.hermes/cron/jobs.json ~/.hermes/resources/cron/jobs.json` → IDENTICAL ✅
- `verify_model_consistency.py` runs correctly through symlink ✅

## Result
- Physical single file, two logical paths
- No sync needed ever again
- "Edit the wrong file" becomes structurally impossible

## Remaining risks (separate session)
- `dispatch_bot` × `supervisor_bot`: 15 jobs fully duplicated (intent unknown)
- `state/supervisor_bot/cron/jobs.json`: 1 job stuck at `next_run_at` 2026-08-11
