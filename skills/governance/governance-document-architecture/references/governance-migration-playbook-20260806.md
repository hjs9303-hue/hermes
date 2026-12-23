# Governance Migration Playbook — 2026-08-06

## Session Summary
This session produced a working 거버넌스 migration companion script and a validated migration proposal for Hermes. The key finding: directory names are not authority classifications. Migration must be semantic, not path-based.

## Verified Patterns

### HERMES_HOME Resolution
- `HERMES_HOME` may point to profile-local path inside `.hermes/profiles/<profile>/`.
- Companion scripts must auto-discover 표준 root by searching parents for `.hermes/` directory.
- Fallback: `next((par for par in Path(__file__).resolve().parents if par.name == ".hermes"), Path.home() / ".hermes")`.

### Quarantine Broken Symlinks
- `거버넌스/검증/quarantine/` contains expected 깨진 심링크s from prior cleanup.
- These must not block migration.
- Detection: use path-prefix checks when `Path.resolve()` is unreliable on broken links.
- Pattern: `QUARANTINE in path.absolute().parents` or `str(path).startswith(str(QUARANTINE))`.

### Hidden-File Filter Bug
- When scanning `거버넌스/RULE/`, using absolute-path parts for dot-check silently drops every file.
- Root cause: parent path `.hermes` matches `part.startswith('.')`.
- Fix: `rel_parts = f.relative_to(GOVERNANCE).parts`, then check only relative parts.

### Semantic Classification Results
- `거버넌스/RULE/` contains mixed semantic classes: some RULE, some POLICY, many REVIEW.
- `거버넌스/정책/` also contains mixed classes.
- Automated migration of entire directories is unsafe; file-level classification is required.
- Classification basis: filename patterns + content keywords, not directory name alone.

### Dry-Run Result (READY)
- `will_update`: 47 total (18 move, 29 keep)
- `will_review`: 83 files → `reclassification_queue/pending/`
- `blocked`: 0
- Quarantine 깨진 심링크s: 26 (non-blocking)

### Skills Reference Scan
- 69 files with 거버넌스 path references
- 124 PATH-type references (auto-update candidates)
- 0 DOCUMENTATION, 0 TEST_FIXTURE in initial scan
- Important: scan `skills/`, `tools/`, `scripts/` — not just SKILL.md

## Anti-Patterns Caught
1. `HERMES_HOME` env override → wrong root → empty inventory
2. Quarantine 깨진 심링크s treated as blockers → false migration failure
3. Absolute-path dot filter → silent file drop → dry-run showing 0 changes
4. `RULE_in_policy` treated as hard block → should be REVIEW_QUEUE

## Companion Script Location
`tools/governance_migration_companion.py`

Phases: preflight, dry-run, execute, verify.
