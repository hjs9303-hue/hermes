# 오프라인 우선 패턴 (Offline-First Patterns)

이 파일은 2026-08-07 세션에서 설계한 오프라인 우선 아키텍처의 구현 패턴을 기록한다.

## 뉴스 컨슈머 규칙 기반 추출

파일: `/home/fred9303/bot/libs/core/news_consumer_v2.py`

```python
def extract_with_retry(self, title, body, quality, raw_news_id):
    # 1순위: 규칙 기반 추출 (API 완전 불필요)
    rule_event = self._rule_based_extract(title, body, raw_news_id)
    if rule_event and rule_event.get('primary_tickers'):
        return rule_event, json.dumps(rule_event, default=str), True

    # 2순위: LLM 보강 (키 있을 때만 시도)
    if USE_MOCK or not os.getenv("NVIDIA_API_KEY"):
        return rule_event or self._minimal_event(title, body), json.dumps(...), True

    # 3순위: LLM 호출 (10KB 제한)
    ...
```

## watcher 로컬 파일 알림

파일: `/opt/stacks/investment-os/watcher/main.py`

```python
async def send_alert(msg):
    # 1순위: 텔레그램
    if BOT_TOKEN and BOT_CHAT_ID:
        ...  # Telegram send
    
    # 2순위: 로컬 파일
    alert_path = os.path.join(WATCHER_DATA_DIR, "alerts.log")
    os.makedirs(WATCHER_DATA_DIR, exist_ok=True)
    with open(alert_path, "a") as f:
        f.write(f"[{datetime.now(timezone.utc).isoformat()}] {msg}\n")
```

## dailybrief_worker RSS 기본

파일: `/home/fred9303/bot/dailybrief_worker.py`

```python
def _fetch_provider_result():
    # 1순위: RSS (키 불필요)
    rss_data = _fetch_rss_results()
    if rss_data.get("results"):
        return ProviderResult(success=True, data=rss_data, source="rss", ...)
    
    # 2순위: Tavily (키 있을 때만)
    api_key = getattr(settings, "TAVILY_API_KEY", None) or os.getenv("TAVILY_API_KEY")
    if not api_key:
        return ProviderResult(success=False, ...)
    ...
```

## 검증 결과 (2026-08-07)

- watcher: active
- news_consumer: active
- dailybrief_worker: active
- news_queue: COMPLETED 8007, PENDING 175 (처리 정상)
- 10개 개선점 + 오프라인 우선 구조 모두 smoke test 통과