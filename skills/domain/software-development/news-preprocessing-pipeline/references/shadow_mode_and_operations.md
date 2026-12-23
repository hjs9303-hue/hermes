# Shadow Mode & Operations Report Reference

## Shadow Mode

### 목적
현재 운영 필터 정책을 변경하지 않고, 가상의 엄격한 정책과의 diff를 기록한다.
정책 변경 전 충분한 데이터가 쌓이면 shadow_log를 기반으로 변경 여부를 판단한다.

### 정책 비교
- live: `KW_MATCH` or `RULE_PASS` or `NO_KEYWORD` with rule_score >= 0.45
- shadow: high-priority category keyword_match or rule_score >= 0.6
  - high-priority: macro, equity, crypto, etf, regulatory

### 테이블
```sql
CREATE TABLE shadow_filter_log (
    id bigserial PRIMARY KEY,
    raw_news_id uuid REFERENCES raw_news(id) ON DELETE CASCADE,
    current_decision text NOT NULL,
    shadow_decision text NOT NULL,
    current_reason text,
    shadow_reason text,
    matched boolean NOT NULL DEFAULT FALSE,
    created_at timestamptz NOT NULL DEFAULT now()
);
```

### 사용 위치
`keyword_prefilter.shadow_prefilter(conn, raw_news_id, title, body, current_decision)`
- return: `{"shadow_decision": ..., "shadow_reason": ..., "rule_score": ...}`
- side effect: current_decision != shadow_decision 인 경우에만 INSERT

## Operations Report

### 뷰: v_filter_funnel
```sql
SELECT * FROM v_filter_funnel;
```
- input_news, kw_hits, passed, discarded, llm_calls, events, top_discard_pct, top_discard_reason

### 스크립트: daily_operations_report.py
- 출력: JSON + 텔레그램 요약 (`--- TELEGRAM ---` 이후)
- 포함: DB counts, filter funnel, discard reasons, keyword_quality_daily TOP

### cron
- `daily-operations-report`: 매일 07:00 KST telegram
