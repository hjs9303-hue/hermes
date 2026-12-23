# Bridge Registry Pattern

## 목표
bridge가 raw_messages → raw_news 변환 시점에 키워드를 표준 + category와 함께 저장한다.
watcher는 원문만 수집하고 키워드 판단은 bridge가 담당한다.

## 핵심 흐름
1. `_load_registry(conn)` — keyword_registry 전체를 메모리 dict로 로드
2. `_match_with_registry(content, 레지스트리)` — lowered substring 매칭 + 표준 dedup
3. raw_news INSERT 후 `raw_news_keywords`에 표준_name/category 포함 INSERT
4. ON CONFLICT (raw_news_id, keyword) DO NOTHING

## Registry 구조
```python
레지스트리 = {
    "btc": {"표준": "BTC", "category": "crypto"},
    "비트코인": {"표준": "BTC", "category": "crypto"},
    ...
}
```

## 왜 keywords.json을 직접 안 쓰나
- keywords.json은 초기값. 운영 중 aliases/category가 바뀌면 파일 변경 + 배포 필요.
- keyword_registry는 DB 기반으로 런타임 수정 가능.
- watcher → bridge → prefilter 전 구간이 같은 SSOT를 공유한다.

## 검증
- test raw_message 삽입 → bridge 실행 → raw_news_keywords에 표준/category populated 확인
- 표준_name이 NULL인 row가 0인지 확인
- shadow diff가 실제로 발생할 때만 shadow_filter_log에 insert되는지 확인
- daily_operations_report 실행 시 funnel/discard_reasons/keyword_top가 정상 출력되는지 확인
