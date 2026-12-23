# 2026-09-07: Error-State-Based Routing Update

## 핵심 변경사항

### Count-Based → Error-State-Based Routing

**이전** (Count-based — WRONG):
- `_should_throttle_nous()`: 호출 횟수 10회/60초로 Provider 건강도 판단
- `_recent_calls`: 모든 호출의 타임스탬프 배열
- 429 → `_recent_calls.append()` + 5초 대기 + 다음 모델 시도
- 10회 미만이면 Nous 계속 시도 → 투자 봇 3+ 분간 끊김

**수정 후** (Error-state-based — CORRECT):
- `_nous_is_disabled()`: 429/에러 발생 여부로 판단
- `_nous_error_until`: 에러 발생 시 cooldown 종료 타임스탬프
- `_record_nous_error()`: 에러 발생 시 `_nous_error_until = now + 60s`
- 429 → 즉시 Proxy fallback (<1초) + Nous cooldown 시작
- 60초 경과 → 자동으로 Nous 복귀

## 파일 수정 기록

### llm_endpoint.py

```diff
- self._recent_calls: List[float] = []
- self._rate_limit_window = 60
- self._max_calls_per_window = 10
+ self._nous_error_until: float = 0
+ self._nous_error_cooldown = 60

- def _should_throttle_nous(self) -> bool:
-     now = time.time()
-     self._recent_calls = [t for t in self._recent_calls if now - t < self._rate_limit_window]
-     return len(self._recent_calls) >= self._max_calls_per_window
-
- def _record_nous_call(self):
-     self._recent_calls.append(time.time())
+ def _nous_is_disabled(self) -> bool:
+     return time.time() < self._nous_error_until
+
+ def _record_nous_error(self):
+     self._nous_error_until = time.time() + self._nous_error_cooldown
```

### _determine_route()
```diff
- if route == "nous" and self._should_throttle_nous():
+ if route == "nous" and self._nous_is_disabled():
      return "proxy"
```

### _call_nous_direct() 429 handler
```diff
- if status_code == 429:
-     consecutive_errors += 1
-     if consecutive_errors >= 2:
-         return await self._call_via_proxy()
-     await asyncio.sleep(5.0)
-     current_model = get_fallback_model(current_model)
-     continue
+ if status_code == 429:
+     self._record_nous_error()
+     logger.warning(f"Nous 429 → 즉시 Proxy 전환 + cooldown")
+     return await self._call_via_proxy(task_type, prompt, **kwargs)
```

### _call_nous_direct() 401/403/5xx handler
```diff
- if status_code >= 500 or status_code in [401, 403, 400]:
-     await asyncio.sleep(3.0)
+ if status_code >= 500 or status_code in [401, 403, 400]:
+     self._record_nous_error()
+     await asyncio.sleep(3.0)
```

### routing_preference.yaml
- batch task types 추가: `ocr_batch: proxy`, `nas_batch: proxy`, `chart_batch: proxy`, `document_batch: proxy`

## 복귀 메커니즘

```
429/에러 발생 → _record_nous_error() → _nous_error_until = now + 60s
다음 호출: _determine_route("investment")
  → _nous_is_disabled() = True → Proxy로 라우팅
  → 60초 경과 → _nous_is_disabled() = False → Nous로 자동 복귀 ✅
```

## 검증 결과
- investment task → Nous 429 → 즉시 Proxy fallback → 성공 ✅
- general task → Nous direct → 성공 ✅
- Proxy 메트릭: `fallback_total{from_provider="nous"}` 증가 확인
- `_recent_calls` = 0 (삭제됨)

## 핵심 통찰

> **"호출 횟수"로 Provider 건강도를 판단하지 말고, "실제 에러 발생 여부"로 판단하라.**
> - `_recent_calls`는 429/401/403/5xx **모든** 호출을 기록 → 불필요한 Proxy 전환
> - `_nous_error_until`은 **에러 발생 시에만** cooldown 시작 → 정확한 복귀 시점
> - 429는 global rate limit이므로 **첫 번째 429부터 즉시 Proxy 전환**
