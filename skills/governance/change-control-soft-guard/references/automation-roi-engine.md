# Automation ROI Engine v1 Reference

## 스키마

- `automation_id`
- `name`
- `status`
- `execution_count`
- `success_count`
- `failure_count`
- `manual_intervention_count`
- `false_positive_count`
- `estimated_time_saved_minutes`
- `recurrences_prevented`
- `last_review_date`

## CLI

```bash
# 기록
python3 governance/evidence/automation_roi/automation_roi_engine.py record \
  --automation_id <id> \
  --status success|failure \
  --manual_intervention true|false \
  --false_positive true|false \
  --recurrence_prevented true|false \
  --time_saved_minutes <int> \
  --notes <text>

# 리포트
python3 governance/evidence/automation_roi/automation_roi_engine.py
```

## Health Score 연동

Automation ROI 점수:
- 성공률 100% → 100점
- 성공률 80% 미만 → 60점 이하
- 수동 개입 20% 초과 → 60점 이하
- 오탐 10% 초과 → 70점 이하

## 데이터 위치

- `runtime/evidence/automation_roi/automations.json`
- `runtime/evidence/automation_roi/execution_log.jsonl`
- `runtime/evidence/automation_roi/roi_latest.json`
