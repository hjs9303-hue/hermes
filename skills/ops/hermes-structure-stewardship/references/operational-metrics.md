# Operational Metrics Collector

시스템 전역 운영 지표를 매일 수집하여 `거버넌스/증거/런타임/operational_metrics.json`에 기록한다.

## 스크립트

`scripts/operational_metrics_collector.py`

## 지표

- `manual_intervention_count`
- `false_positive_rate`
- `false_negative_rate`
- `active_verified_avg_hours`
- `evidence_coverage`

## 사용

```bash
python3 scripts/operational_metrics_collector.py
```

## 운영

- 매일 자동 수집 cron: `operational-metrics-daily`
- 주간 리뷰: 지표 추이 확인
- 지표가 없으면 개선 효과를 확인할 수 없으므로, metrics 수집 자체를 운영 대상으로 본다.
