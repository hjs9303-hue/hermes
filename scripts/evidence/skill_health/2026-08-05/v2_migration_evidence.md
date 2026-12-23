# Change Gate Evidence — Skill Metadata v2 Migration

Date: 2026-08-05
Status: Complete

## Findings

- Total skills scanned: 861
- v2 complete: 861/861
- Schema errors: 0
- Duplicate skill names: 123

## Analysis

123 unique skill names are distributed across 7 locations:
- 1 global root: `~/.hermes/skills/`
- 6 profile roots: `~/.hermes/profiles/<profile>/skills/`

Structure: 123 × 7 = 861 files

Hash comparison:
- All duplicate copies identical
- Drift detected: 0

Decision: No deletion. Current structure classified as intentional profile distribution.

## Risk

Current implementation uses real files, not symlinks.
Future global edits will not propagate to profiles automatically.
Long-term drift risk exists.

Recommended phase-next: Profile Skill Distribution → Symlink-based SSOT

## Verification

- Random sample 15 skills: meaningful `index_description`, valid `trigger`
- Core skills 189 samples: no description corruption
- `skill_manager_tool.py` tests: 45/45 passed
- `skills_tool.py` tests: 40/40 passed
- Rollback test: restore → verify → recover passed
