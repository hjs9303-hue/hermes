# Session 2026-08-06: Operational Metrics + Korean Display Labels

## Operational Metrics Collector

- Path: `scripts/operational_metrics_collector.py`
- Output: `거버넌스/증거/런타임/operational_metrics.json`
- Schedule: intended daily at 05:00 UTC+9; cron registration pending scheduler input fix

Metrics:
- `manual_intervention_count` / 수동개입횟수
- `false_positive_rate` / 오탐비율
- `false_negative_rate` / 누락비율
- `active_verified_avg_hours` / 검증완료평균시간
- `evidence_coverage` / 증거적용률

Baseline (2026-08-06):
- evidence_coverage: 1.0
- false_positive_rate: 0.0
- false_negative_rate: 0.0
- manual_intervention_count: 0
- active_verified_avg_hours: null

## Korean Display Labels Pattern

Rule: keep code identifiers in English; add Korean operational names in docs, dashboards, and user-facing output.

Mapping:
- `ACTIVE_UNVERIFIED` → 활성_검증전
- `ACTIVE_VERIFIED` → 활성_검증완료
- `PAUSED_CANDIDATE` → 일시중지_정리후보
- `PAUSED_REVIEW_REQUIRED` → 일시중지_검토필요
- `FALSE_POSITIVE_CANDIDATE` → 오탐_후보
- `INCIDENT` → 장애기록

Implementation:
- `DISPLAY_LABELS` dict in `operational_metrics_collector.py`
- cron-상태-생명주기 SKILL.md 상태 headers include Korean labels in parentheses

## Skill Creation Lesson

Created `ops/cron-상태-생명주기` and `ops/hermes-base-auto-detection` as class-level skills.
Mistake to avoid: creating narrow session-specific skills when an existing umbrella already covers the territory.
Rule: if `증거-based-operations` or `hermes-script-path-auto-base` already covers the domain, patch those instead of adding new skills.

## Cron State Model

States: ACTIVE_UNVERIFIED, ACTIVE_VERIFIED, PAUSED_CANDIDATE, PAUSED_REVIEW_REQUIRED, FALSE_POSITIVE_CANDIDATE, INCIDENT
Transitions are 증거-based; archive before delete; review dependencies before removal.
