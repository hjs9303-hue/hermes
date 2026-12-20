# Area: 뉴스 transient extraction retry pattern (2026-09-02)

type: area
status: completed
last_verified: 2026-09-02

## 현재 구조
- `TransientExtractionError` 신설
- 503/429/5xx transient 분류
- `FAILED_FINAL` → `FAILED` 변경
- `_recover_stale_queue()` 자동 RETRY

## 연결
- DEC-20260902-news-retry
- DEC-20260902-transient
- SKILL: news-knowledge-pipeline-operations
