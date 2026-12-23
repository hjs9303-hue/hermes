# Session Evidence: Ownership Drift in Existing .hermes Structure

## Observed Anti-Patterns (2026-08-07)

### 1. Duplicate SOUL.md (9 copies)
- profiles/governance/SOUL.md
- profiles/hermes_gpt12_bot/SOUL.md
- profiles/hermes_gpt3_bot/SOUL.md
- profiles/hermes_gpt4_bot/SOUL.md
- profiles/jiwoo_hermes_bot/SOUL.md
- profiles/jiwoo_investing_bot/SOUL.md
- profiles/runtime/SOUL.md
- profiles/shared/SOUL.md
- profiles/supervisor_bot/SOUL.md
- profiles/verify_bot/SOUL.md

### 2. Duplicate RULE / HERMES_OPERATION_RULES.md (7 copies)
- profiles/hermes_gpt12_bot/governance/RULE
- profiles/hermes_gpt3_bot/cron/RULE
- profiles/hermes_gpt3_bot/governance/RULE
- profiles/hermes_gpt4_bot/governance/RULE
- profiles/jiwoo_investing_bot/governance/RULE
- profiles/shared/governance/HERMES_OPERATION_RULES.md
- profiles/supervisor_bot/governance/RULE

### 3. Duplicate SSOT_REGISTRY.yaml (3+ copies)
- profiles/shared/governance/SSOT_REGISTRY.yaml
- profiles/hermes_gpt4_bot/governance/SSOT_REGISTRY.yaml
- profiles/jiwoo_hermes_bot/governance/SSOT_REGISTRY.yaml
- runtime/registry/SSOT_REGISTRY.yaml -> symlink

### 4. Duplicate Policy Files
- profiles/shared/governance/CANARY_POLICY.yaml
- profiles/hermes_gpt4_bot/governance/CANARY_POLICY.yaml
- profiles/jiwoo_hermes_bot/governance/ALERT_SUPPRESSION_POLICY.yaml

### 5. Symlink Maintenance Overhead (evidence from logs)
- /home/fred9303/.hermes/logs/symlink_audit/ (daily audit logs)
- /home/fred9303/.hermes/logs/drift_watch.log
- /home/fred9303/.hermes/logs/ssot_sync_guard.log
- /home/fred9303/.hermes/logs/restore_verification*.log
- /home/fred9303/.hermes/logs/quarantine_policy.log
- /home/fred9303/.hermes/logs/staging-sync.log
- /home/fred9303/.hermes/logs/sync-bots.log

### 6. Backup Accumulation (no owner, no lifecycle)
profiles/jiwoo_hermes_bot/backups/ contains 40+ timestamped backup directories with no defined retention policy or owner.

## Root Cause
No explicit Ownership Model. Resources created without defining:
- Who can modify
- Who can read
- Who can delete
- Lifecycle/retention

## Lesson
Any system without explicit resource ownership will naturally drift into:
1. Duplicate copies across "safe" locations
2. Symlink-based SSOT attempts
3. Sync/recovery/drift monitoring systems
4. Backup accumulation without lifecycle
5. Governance overhead that protects structure, not goals

The fix is not better symlinks or better governance. The fix is defining ownership before creating resources.
