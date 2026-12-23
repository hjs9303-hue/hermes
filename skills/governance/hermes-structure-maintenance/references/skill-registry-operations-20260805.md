# Skill Registry Operations — 2026-08-05

## Lessons
- After v2 migration, treat 스킬 metadata as operating data, not a one-time change.
- 123 duplicate 스킬 names across profile roots are usually deployment copies; verify hash before any deletion.
- Low-quality metadata should be curated selectively. Bulk-autofixing FAIL counts creates passable but meaningless routing data.
- Dependency graphs should wait for usage data; early graphs are speculative and become misleading.
- Preferred cadence:
  - 레지스트리 verify: daily
  - quality harness: weekly
  - routing report: weekly
- Reuse the existing `.usage.json` sidecar for usage analytics; do not create a second 표준 store.

## Evidence
- Distribution analysis: 861 = 123 unique names × 7 locations, identical hashes, 드리프트 0.
- Quality curation: 21 low-quality skills manually improved; bulk-fix rule rejected.
- Routing feedback store initialized; routing success/failure reporting structure added.
