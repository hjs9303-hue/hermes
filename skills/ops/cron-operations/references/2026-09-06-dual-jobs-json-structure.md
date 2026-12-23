# Dual jobs.json Structure (2026-09-06)

## Problem

Two `jobs.json` files exist with no sync mechanism, causing a critical mistake: treating the wrong file as canonical.

| File | Role | Read By |
|------|------|---------|
| `~/.hermes/cron/jobs.json` | **Execution source** | Hermes scheduler (via gateway processes) |
| `~/.hermes/resources/cron/jobs.json` | Management inventory | Humans, audits, reports |

## Root Cause

- `resources/cron/jobs.json` was created as a centralized inventory across profiles
- `~/.hermes/cron/jobs.json` is the per-profile execution source used by the scheduler
- No automatic sync between them

## Mistake Made

Added 4 health-check jobs to `resources/cron/jobs.json` assuming it was canonical. These jobs were **never executed** because the scheduler reads `~/.hermes/cron/jobs.json`.

## Detection

1. `ps -ef | grep 'hermes_cli.main --profile <profile> gateway run'` — confirmed gateway processes are the actual execution host
2. Scheduler code inspection confirmed `~/.hermes/cron/jobs.json` is the file read by the runner
3. Jobs added to `resources/cron/jobs.json` showed no execution evidence

## Correction

1. Disabled 2 missing-script jobs in the real cron jobs.json (`e2e store check`, `tool-direct-probe`)
2. Added Health-Check Suite (L1/L2/L3) to the real cron jobs.json
3. Created `governance/DECISION/cron_jobs_canonical_source.md` to document the rule
4. Synced `resources/cron/jobs.json` to match the execution source

## Rule

- **To add/remove/modify a cron job**: Edit `~/.hermes/cron/jobs.json` ONLY
- **Management inventory** (`resources/cron/jobs.json`) is a read-only snapshot for reference
- After any change to the execution source, sync the management inventory

## Health-Check Suite Registration (2026-09-06)

Added 3 jobs to `~/.hermes/cron/jobs.json`:

| Job | Schedule | Script |
|-----|----------|--------|
| health-l1-liveness | `*/5 * * * *` | `health_suite_l1_liveness.sh` |
| health-l2-integrity | `0 * * * *` | `health_suite_l2_integrity.sh` |
| health-l3-quality | `0 8 * * *` | `health_suite_l3_quality.sh` |

### L1 Script Content

- Checks `hermes-gateway.service` systemd unit (if present)
- Checks `hermes-telegram-dispatcher.service` systemd unit (if present)
- **Removed Redis ping** — operational code does not use Redis (verified: 0 actual usage files)

### L2 Script Content

- Checks `global.env` and `services.yaml` hash drift

### L3 Script Content

- Checks skill-index freshness and memory compaction status

## Verification

```bash
bash ~/.hermes/scripts/health_suite_l1_liveness.sh  # exit 0
bash ~/.hermes/scripts/health_suite_l2_integrity.sh  # exit 0
bash ~/.hermes/scripts/health_suite_l3_quality.sh    # exit 0
```

All 3 scripts return exit 0 and "OK" message.

## 5-Year Risk

The dual jobs.json structure remains a **critical 5-year risk**. Any future operator may make the same mistake. Mitigation:

1. Documented in `governance/DECISION/cron_jobs_canonical_source.md`
2. This reference file
3. Future fix: merge into single canonical source or implement auto-sync

## Related

- `governance/DECISION/cron_jobs_canonical_source.md` — canonical source rule
- `scripts/health_suite_l1_liveness.sh` — L1 liveness check
- `scripts/health_suite_l2_integrity.sh` — L2 integrity check
- `scripts/health_suite_l3_quality.sh` — L3 quality check
