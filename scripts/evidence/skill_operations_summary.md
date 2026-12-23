# Hermes Skill Registry — 운영 구조 정리

Date: 2026-08-05
Status: Active

## 구성

### Core Schema
- metadata_version: 2
- fields: name, index_description, trigger, description
- 868 skills, schema errors 0, drift 0

### Verification
- skill_registry_verify.py — schema/duplicate/drift
- skill_registry_strong_verify.py — +quality
- skill_test_harness.py — quality score
- golden_skill_test.py — regression

### Analytics
- skill_usage_analytics.py — .usage.json 분석
- skill_routing_report.py — routing feedback
- skill_lifecycle_classifier.py — active/low_usage

### Safety
- snapshot_skill_health.py — weekly evidence
- snapshot_then_patch.py — pre/post + rollback
- skill_change_lock.py — advisory lock
- change_impact.py — risk analyze
- skill_ssot_policy.md — SSOT 정책
- skill_architecture_freeze.md — 변경 금지
- skill_readonly_policy.md — 읽기 전용

### Cron
- daily 03:00 — registry verify
- weekly sun 04:00 — quality harness
- weekly sun 05:00 — routing report
- weekly sun 06:00 — health snapshot

## Evidence
- evidence/skill_metadata_v2_migration.md
- evidence/skill_quality_report.md
- evidence/skill_ssot_policy.md
- evidence/skill_architecture_freeze.md
- evidence/skill_readonly_policy.md
- evidence/skill_health/2026-08-05/ (8 files)

## Current Status
- Total: 868
- Schema PASS: 868
- Drift: 0
- Quality PASS: 336 / FAIL: 532
- Low quality: 0
- Routing data: 0 (collecting)
- Active: 49 / Low usage: 75
