# 2026-08-06 Multibot SSOT Symlink Structure

## Canonical Targets
- SOUL.md → `/home/fred9303/.hermes/governance/SOUL_COMMON.md`
- MEMORY.md → `/home/fred9303/.hermes/MEMORY.md`
- SESSION_RESUME.md → `/home/fred9303/.hermes/governance/SESSION_RESUME.md`
- LANGUAGE_RULES.md → `/home/fred9303/.hermes/governance/RULE/HERMES_LANGUAGE_RULES.md`
- config.yaml → `/home/fred9303/.hermes/config.yaml`
- auth.json → `/home/fred9303/.hermes/auth.json`
- telegram_channels.json → `/home/fred9303/.hermes/governance/templates/telegram_channels.json`
- .hermes.md → `/home/fred9303/.hermes/profiles/shared/.hermes.md`
- SSOT_REGISTRY.yaml → `/home/fred9303/.hermes/runtime/registry/SSOT_REGISTRY.yaml`
- P2_BACKLOG.md → `/home/fred9303/.hermes/governance/knowledge/P2_BACKLOG/INDEX.md`
- OBSERVATION_BACKLOG.md → `/home/fred9303/.hermes/governance/OBSERVATION_BACKLOG.md`
- quarantine → `/home/fred9303/.hermes/runtime/quarantine`

## Enforcement Scripts
- `/home/fred9303/.hermes/scripts/ssot_symlink_audit.py` — verification only, exits 0/1
- `/home/fred9303/.hermes/scripts/ssot_symlink_enforce.py` — auto-repair drift
- `/home/fred9303/.hermes/scripts/new_bot_setup.py <bot_name>` — create new bot profile with required symlinks

## Automation
- Cron: `symlink-daily-audit` at 03:00 daily
- Integration: existing script was updated to call `ssot_symlink_audit.py`

## Anti-patterns
- Do NOT use `profiles/shared/LANGUAGE_RULES.md` as symlink target; it breaks canonical-to-replica policy.
- Do NOT add separate audit cron jobs; extend `symlink-daily-audit` instead.
- New bot profiles must run `new_bot_setup.py` before gateway activation.
- `constitution.md` is an auto-generated profile-local artifact from `governance/constitution/*.md`, not a symlink.
