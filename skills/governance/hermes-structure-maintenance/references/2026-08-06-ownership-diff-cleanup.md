# 2026-08-06 Ownership Diff & Cleanup Lessons

## Canonical promotion pattern
- detected: profile-local governance real files vs global canonical drift
- root cause: version_divergence from korean localization migration, not ownership_conflict
- fix order: backup -> global canonical update -> hash verify -> profile-local symlink restore -> session_start_verify

## Symlink path pitfalls observed
- `profiles/supervisor_bot/governance/ROLE_MAP.md`
  - bad: `../../../../governance/ROLE_MAP.md` -> BROKEN
  - good: `../../../governance/ROLE_MAP.md` -> OK
- `profiles/supervisor_bot/governance/constitution.md`
  - bad: `../governance/constitution.md` -> BROKEN (self reference)
  - bad: `../../../../governance/constitution.md` -> BROKEN
  - good: `../../../governance/constitution.md` -> OK

## Loader verification result
- HERMES_HOME based loader: profile-local > global canonical
- scripts/python paths: `runner_cycle.py`, `priority_recommender.py`, `session_cleanup_protocol.sh` use profile-local paths directly
- implication: profile-local real files can be runtime sources, not just duplicates

## Broken symlink validation
- `find -type l ! -exec test -e {} \; -print` lists broken symlinks outside quarantine
- `ls -ld <symlink>` shows symlink metadata but does NOT prove target exists
- cross-check: `readlink <symlink>` + `test -e <symlink>` is required

## inventory schema used
- decision states: PENDING_APPROVAL, PENDING_INVESTIGATION, PENDING_VERSION_SYNC, PENDING_ARCHIVE, KEEP
- required fields: path, type, current_role, runtime_priority, profile_hash, global_hash, match, runtime_reference, risk, action, decision, note
- diff evidence stored under `governance/evidence/ownership_diff/`
