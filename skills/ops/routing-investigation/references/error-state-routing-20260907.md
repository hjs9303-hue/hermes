# 2026-09-07: Error-State-Based Routing

## 변경 요약

`_should_throttle_nous()` (호출 횟수 기반 10/60초) → `_nous_is_disabled()` (에러 상태 기반 cooldown)

## 이유

호출 횟수로 Provider를 판단하는 것은 잘못됨. Nous가 429를 반환하면 실제 에러 상태이므로 60초 쿨다운 후에만 복귀해야 함.

## 구현

### llm_endpoint.py 변경

- **제거**: `_recent_calls`, `_rate_limit_window`, `_max_calls_per_window`, `_should_throttle_nous()`, `_record_nous_call()`
- **추가**: `_nous_error_until`, `_nous_error_cooldown`, `_nous_is_disabled()`, `_record_nous_error()`
- **`_determine_route()`**: `self._nous_is_disabled()` → Proxy로 전환
- **`_call_nous_direct()`**: 429/401/403/400/5xx → `_record_nous_error()` → 즉시 Proxy fallback
- **복귀**: Cooldown(60초) 종료 후 자동 Nous 재시도

### routing_preference.yaml 변경

배치 task classification 추가:
```yaml
ocr_batch: proxy
news_batch: proxy
nas_batch: proxy
chart_batch: proxy
document_batch: proxy
```

### 구조 설계

- Nous = 기본/주력 (일반 작업)
- Proxy = 보조 자원 (대량 작업, Nous 장애 시 우회)
- `batch_size > 5` → 자동 Proxy

## 검증

- 429 → `_record_nous_error()` → `_nous_is_disabled()` = True → Proxy → 60초 후 Nous 복귀
- 투자 task → Nous direct → 429 시 즉시 Proxy → 성공
- general task → Nous direct → 성공
- 배치 task → Proxy → Queue/Concurrency → Nvidia

## 참고

- `libs/core/llm_endpoint.py` — `_nous_is_disabled()` line 489, `_record_nous_error()` line 498
- `config/routing_preference.yaml` — default_routing에 배치 task 추가
