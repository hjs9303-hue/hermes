# Version Divergence Pattern

Date: 2026-08-06
Profile: supervisor_bot

## Discovery

Initial hypothesis: ownership conflict between profile-local governance files and global canonical files.

Actual finding: version divergence caused by Korean localization migration.

## Pattern

- profile-local: Korean localized version (`거버넌스/`, `런타임/`)
- global canonical: English original version (`governance/`, `runtime/`)
- diff contains ONLY path/filename localization changes
- NO content/policy changes

## Files Affected

- governance/constitution.md
- governance/GOVERNANCE_MAP.md
- governance/OBSERVATION_BACKLOG.md

## Resolution Path

1. backup both global and profile-local
2. update global canonical with Korean version
3. convert profile-local to symlink
4. verify with session_start_verify.py

## Key Lesson

When profile-local ≠ global canonical, do NOT assume ownership conflict.
First check if diff is localization-only before treating as conflict.

## Pitfall Avoided

- Would have incorrectly classified as ownership_conflict
- Would have blocked migration due to "conflict"
- Would have duplicated effort by keeping both versions
