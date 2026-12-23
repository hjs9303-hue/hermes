# Skill Distribution Architecture — 2026-08-05

## Finding
- Total skills: 861
- Unique names: 123
- Distribution: 1 global root + 6 profile roots
- Structure: 123 × 7 = 861 files

## Hash Analysis
- All duplicate copies: identical (드리프트 0)
- Classification: intentional profile distribution, not corruption

## Critical Architecture Issue
- Profile-local skills are real files, not symlinks
- Risk: global edits do not propagate to profiles
- Future 드리프트 is guaranteed without symlink migration

## Decision
- No deletion of profile-local skills
- They are deployment copies, not duplicates

## Phase-Next Recommendation
- Convert profile-local SKILL.md to 1-hop symlinks to global SSOT
- This is a separate L3 change

## Interim Safety Net
- Use skill_registry_verify.py 드리프트 detector
- Compares global hash vs profile-local hash
- Output: PASS/FAIL with specific drifted paths

## Scripts
- validate_skill_metadata_v2.py — schema scan
- migrate_skill_metadata_v2.py — auto migration
- 롤백_skill_metadata_v1.py — v2 → v1 롤백
- skill_registry_verify.py — schema + 드리프트 checks
- analyze_duplicate_skills.py — duplicate hash analysis
- Evidence: scripts/증거/skill_metadata_v2_migration.md

## Lessons
- 861 ≠ 351. Always measure actual file count before migration planning.
- Duplicate names ≠ duplicate data. Verify hash before any deletion.
- Real-file copies 드리프트 over time. Symlinks are the long-term solution.
- Validator checks field presence, not quality. Sample after migration.
