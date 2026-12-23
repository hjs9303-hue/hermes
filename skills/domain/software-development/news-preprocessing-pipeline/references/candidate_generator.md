# Registry Candidate Generator & Type Classification

## Purpose
미등록 ticker/keyword/entity를 events에서 탐색하여 `keyword_registry_candidates`에 후보로 등록.

## Candidate Types
- `ticker`: 미국/한국 티커 (`^TNX`, `QQQ`, `005930.KS`, `000660.KQ` 등)
- `entity`: 한국어 명칭 (`삼성전자`, `LG이노텍` 등)
- `keyword`: 이벤트 용어 (`FOMC`, `CPI`, `HBM3E` 등)

## Classification Rules
```python
def _guess_type(t: str) -> str:
    if t.startswith('^') or t.endswith('.KS') or t.endswith('.KQ'):
        return 'ticker'
    if any('\u3131' <= ch <= '\uD7A3' for ch in t):
        return 'entity'
    if len(t) <= 5 and t.isupper():
        return 'ticker'
    return 'keyword'
```

## Noise Filtering
- 길이 > 20 or 공백 포함 → 스킵
- `UNKNOWN`, `NONE`, `NULL`, `TRUE`, `FALSE` → 스킵

## Thresholds
- `--min-mentions 5`: 최소 5회 이상 등장한 ticker만 후보
- `--min-conversion 0.0`: 기본 conversion 필터 없음 (사후 필터링)

## SQL Pattern
```sql
WITH ticker_events AS (
    SELECT 
        t,
        COUNT(*) AS event_count,
        COUNT(DISTINCT raw_news_id) AS source_news
    FROM (
        SELECT unnest(primary_tickers) AS t, raw_news_id FROM events WHERE created_at >= :cutoff
        UNION ALL
        SELECT unnest(secondary_tickers), raw_news_id FROM events WHERE created_at >= :cutoff
    ) e
    WHERE t IS NOT NULL AND t != '' AND t != 'UNKNOWN'
    GROUP BY 1
    HAVING COUNT(*) >= :min_mentions
)
SELECT t, event_count, source_news
FROM ticker_events
WHERE lower(t) NOT IN (SELECT lower(표준_name) FROM keyword_registry WHERE enabled=TRUE)
ORDER BY source_news DESC
```

## Pitfalls
- `events.raw_news_id` FK가 실제로 존재하지 않으면 JOIN 불가. 현재 스키마 확인 필요.
- conversion_rate > 1.0 가능 (한 뉴스가 여러 event로 저장되는 경우). 해석시 주의.
- candidate_type 분류가 완벽하지 않음. 승인시 사람 검토 필수.
