# Concept Map Insertion Pitfalls

## Broken Pattern: Global-Degree Prerequisites

What happened:
- `concept_map_inserter.py` used hub rank / degree to choose prerequisites for every file.
- Result: `축`, `변형률`, `기어` appeared as prerequisites in unrelated files like EDM, valve, entropy.

Why it failed:
- Degree is a text-mention count, not a pedagogical prerequisite.
- Hub rank is corpus-level importance, not per-file dependency.

Fix:
- Use same-subject graph edges first.
- Use subject-scoped hub rank only within the file's own subject.
- Never copy-paste the same prerequisite list across subjects.

## Broken Pattern: End-of-File Insertion

What happened:
- Section was appended at file end instead of after `## 시험 포인트`.

Why it failed:
- Inserter searched for `## 핵심 구분` and fell back to append when not found.
- Some files have different tail structures.

Fix:
- Anchor insertion to `## 시험 포인트` when present.
- If not present, skip insertion rather than guessing.

## Empty-Bullet Noise

What happened:
- Many files got `- 없음` bullets in 3+ sections.

Why it failed:
- Template enforced 4 bullets per section regardless of data availability.

Fix:
- Allow 0–2 empty bullets.
- If more than 2 are empty, do not insert the section at all.
