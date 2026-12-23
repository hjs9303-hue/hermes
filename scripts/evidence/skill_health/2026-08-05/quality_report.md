# Skill Metadata Quality Report

Date: 2026-08-05
Status: Stabilized

## Overall

- Total skills: 861
- Schema PASS: 861/861
- Registry duplicates: 123 names across 7 locations
- Drift: 0
- Quality PASS: 322
- Quality FAIL: 539
- Low quality: 14

## Failure Breakdown

- description equals index_description: 532
- index_description repeats skill name: 21

## Core Skills

- Core skills improved: 44
- Remaining core FAIL: 224

## Low Quality Skills

- himalaya
- notion

repeat across global + 6 profiles

## Decision

- No bulk auto-fix beyond core skills
- Remaining FAIL treated as simple/brief skills
- Low-quality skills queued for manual curation

## Next Actions

- Add quality report to evidence
- Registry verify + drift detect + test harness into cron
- Manual curation for 14 low-quality skills
