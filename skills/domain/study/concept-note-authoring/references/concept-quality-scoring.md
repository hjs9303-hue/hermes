# Concept Quality Scoring

## Purpose

Automated pre-PDF quality gate for `study/AI교재/` concept files. Run before publishing/printing to catch missing exam-specific sections without reading every file manually.

## Canonical script

`study/AI교재/_tools/concept_quality_scan.py`

## Final verified 기준선 (2026-08-05)

- 117 content files scanned
- A = 117, B = 0, 보강필요 = 0
- All 24 B-grade files were review-card shortfalls; resolved by `_tools/auto_card_expander.py`
- Law files migrated from 구형 `**개념 카드 N:**` format to standard `Q./A.` by generator; scanner counts both formats
- `_tools/quality_gate.yaml` frozen at version 1.1 with `frozen: true`

## Quality gate 정책

- `review_cards_min`: 6
- `examples_required`: true
- `card_policy`: multi_format
- `confusion_policy`: selective (not mandatory, see `_tools/confusion_candidates_top20.md` and `_tools/confusion_content_generator.py`)

## Reference scripts

- `_tools/concept_quality_scan.py` — basic A/B/보강필요 scan
- `_tools/learning_quality_scan.py` — extended LQ score with background/example/confusion flags
- `_tools/auto_card_expander.py` — idempotent card expansion + law 구형 format normalization
- `_tools/confusion_candidates_top20.md` — ranked confusion pairs extracted from source files
- `_tools/confusion_content_generator.py` — inserts `## 헷갈리는 개념 / 비교` sections
- `_tools/quality_gate.yaml` — frozen quality gate definition

## Learning operation layer

- `study_queue/spaced_repetition_scheduler.py` — initializes/updates learning 상태 and SR intervals
- `study_queue/learning_state.yaml` — per-concept 상태: status, confidence, next_review, exam_frequency, confusion_risk
- `study_queue/today.md` — daily study queue rendered from 상태
- `study_queue/review_cards.json` — machine-readable queue + status distribution
- SR intervals: 1→3→7→14→30 days on correct answers; halve on wrong answers
- Initial queue: staggered load over 0/0/1/3/7 days so day-1 load is manageable

## Next improvement priority

Learning OS layer: connect problem-engine results back into `learning_state.yaml` to update confidence/next_review after each solved problem.
