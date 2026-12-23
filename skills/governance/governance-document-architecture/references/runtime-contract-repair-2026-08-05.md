# Runtime Contract Repair Session — 2026-08-05

## Problem
`HERMES_LANGUAGE_RULES.md` v6.3 was not properly injected into the 런타임 system 프롬프트. Only the first 4 YAML frontmatter lines were injected, causing the model to miss actual output rules.

## Root Cause
`system_prompt.py` injection code extracted YAML frontmatter (`version`, `status`, `ssot`) instead of meaningful header from actual rules section `## 1. 기본 원칙`.

## Repair Sequence
1. Changed `system_prompt.py` to read `HERMES_LANGUAGE_RULES_RUNTIME.md` only, not raw source.
2. Created `generate_runtime_core.py` as single generator from source SSOT.
3. Created `runtime_profile.yaml` with source/output/sections.
4. Regenerated 런타임 artifact with source_hash frontmatter.
5. Updated `SSOT_REGISTRY.yaml`: `runtime_path` → 런타임 artifact, added `generated_runtime` metadata.
6. Updated `GOVERNANCE_MAP.md`: added 런타임 structure section and 운영설명서-edit ban.
7. Updated tests to load 런타임 artifact dynamically, strip frontmatter, and assert injection.
8. Restored `verify_language_rules_injection.py` in 스킬 scripts directory.

## Key Decisions
- `sync_language_policy.py` retains its role (source → 스킬 SKILL.md sync); does not generate 런타임 artifact.
- Runtime artifact is auto-generated; 운영설명서 edits prohibited.
- Single generator principle: `generate_runtime_core.py` is the only 런타임 generator.

## Verification Results
- `pytest tests/agent/test_system_prompt.py`: 10 passed
- `verify_language_rules_injection.py`: PASS
- Compatibility check: 12/12 passed

## Cron Integration
- Created daily 09:00 cron `런타임-계약-verify` with 검증 스킬 loaded.
