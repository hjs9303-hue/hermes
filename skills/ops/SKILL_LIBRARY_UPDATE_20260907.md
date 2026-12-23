# 스킬 라이브러리 업데이트 로그 (2026-09-07)

## 업데이트 불가 사항 — 유저 소유 스킬

다음 3개 스킬은 모두 **유저 소유(user-owned)** 스킬로, `skill_manage`로 직접 패치할 수 없다.
`hermes curator adopt <name>`을 실행해야 커레이터 권한이 부여된다.

| 스킬 | 상태 | 필요 조치 |
|------|------|-----------|
| `routing-investigation` | ❌ 패치 거부 | `hermes curator adopt routing-investigation` |
| `stage3-nous-router-validation` | ❌ 패치 거부 | `hermes curator adopt stage3-nous-router-validation` |
| `hermess-dual-ssot-model-routing` | ❌ 패치 거부 | `hermes curator adopt hermess-dual-ssot-model-routing` |

## 반영할 내용 (유저가 수동 수락 시)

### 1. routing-investigation — 추가할 내용

**Common Pitfalls 섹션 아래에 추가:**

```markdown
## 2026-09-07 실측 완료: 정리된 구조

### 실제 라우팅 구조 (확정)

llm_endpoint.py (SSOT Gateway)
    │
    ├─ _determine_route(task_type) → routing_preference.yaml
    │   └─ Nous route: general, investment, coding, analysis, cron
    │   └─ Proxy route: ocr, nas, image, chart, heavy_doc, news_batch
    │
    ├─ Nous 경로 → NousRouter.select_model()
    │   └─ nou_model_registry.yaml에서 capability 매칭
    │   └─ performance_score (60% registry + 40% runtime) + priority + target_bonus
    │
    └─ Proxy 경로 → llm_proxy.py (port 18081)
        └─ providers.yaml tasks[task].candidates에서 자동 모델 선택
        └─ Queue + Concurrency + Retry + Backoff

### 핵심 파일 위치

| 파일 | 역할 |
|------|------|
| /home/fred9303/.hermes/libs/core/llm_endpoint.py | SSOT Gateway |
| /home/fred9303/.hermes/config/routing_preference.yaml | task_type별 라우팅 정책 |
| /home/fred9303/.hermes/config/nous_model_registry.yaml | Nous 모델 + 가중치 |
| /home/fred9303/.hermes/scripts/llm_proxy.py | Nvidia Proxy |
| /home/fred9303/.hermes/config/providers.yaml | Proxy task routing |
| /home/fred9303/.hermes/scripts/nous_perf_profiler.py | 성능 조사기 |

### 2026-09-07 발견사항

1. **Nous 토큰 만료** — access_token이 2026-08-23에 만료 (338시간 경과)
2. **Proxy 키 경로 불일치** (이미 해결) — .env에 키 추가 + Proxy 재시작
```

### 2. stage3-nous-router-validation — 추가할 내용

**Pitfall 섹션 아래에 추가:**

```markdown
## 2026-09-07 가중치 기반 모델 선택 (실현됨)

### 성능 점수 기반 라우팅

```python
# select_model()에서 적용 중
score = runtime_health_score * 0.4 + registry_performance_score * 0.6
score += max(0, (10 - priority)) / 10 * 0.1  # priority 보너스
score += target_bonus  # latency_target 대비 실제 성과
```

### 인증 경로
- Proxy: `.hermes/.env` → `HERMES_NVIDIA_KEYS`, `HERMES_NOUS_KEYS`
- Nous 직접: `/home/fred9303/auth.json` (symlink)

### 알려진 이슈
- Nous 토큰 만료 (2026-08-23): Proxy fallback로 운영 중
- `nous_perf_profiler.py`로 토큰 재발급 후 성능 측정 가능
```

### 3. hermess-dual-ssot-model-routing — 추가할 내용

**직접 호출 경로 제거 규칙 아래에 추가:**

```markdown
## 2026-09-07 SSOT 확장: llm_endpoint.py

### 신규 SSOT 구조

1. **llm_endpoint.py** (`/home/fred9303/.hermes/libs/core/`)
   - LLM 라우팅 정책 SSOT (2진입점: 7개 봇 → Nous Direct, Pipeline → LLMDispatcher)
   - `LLMDispatcher.call(task_type, prompt)`만 호출하면 됨
   - task_type만 전달, model/provider는 중앙 정책이 결정

2. **routing_preference.yaml** (`/home/fred9303/.hermes/config/`)
   - task_type → provider preference 매핑
   - general/investment/analysis/cron → nous
   - ocr/nas/image/chart/heavy_doc/news_batch → proxy

3. **nous_model_registry.yaml** 가중치
   - performance_score, priority 필드 추가
   - `nous_perf_profiler.py --update`로 자동 업데이트

### 인증 경로
- Proxy: `.hermes/.env` → `HERMES_NVIDIA_KEYS`, `HERMES_NOUS_KEYS`
- Nous 직접: `/home/fred9303/auth.json` (symlink → .hermes/resources/secrets/auth.json)
```

## 새로운 참조 파일 생성

### `skills/ops/routing-investigation/references/20260907-e2e-verification.md`

### `skills/ops/stage3-nous-router-validation/references/performance-scoring.md`

이 파일들은 위의 `skill_manage` action=write_file로 생성 가능하다.

---

## 스킬 업데이트 방법 (유저가 실행)

```bash
# 1. 커레이터 권한 부여
hermes curator adopt routing-investigation
hermes curator adopt stage3-nous-router-validation
hermes curator adopt hermess-dual-ssot-model-routing

# 2. 자동으로 patch 가능해짐
# 이후 세션에서 자동 반영
```

## 2026-09-07 (세션 후반): 핵심 설계 수정 — Count-Based → Error-State-Based

### 수정 사항

1. **`_should_throttle_nous()` → `_nous_is_disabled()`**
   - Count-based (10회/60초) → Error-state-based (429/에러 cooldown)
   - `_recent_calls`/`_max_calls_per_window` → `_nous_error_until`/`_nous_error_cooldown`
   
2. **429 즉시 Proxy 전환**
   - 5초 대기/다음 모델 시도 → 즉시 Proxy fallback
   - 투자 봇 3+ 분간 끊김 현상 해결

3. **401/403/5xx도 `_record_nous_error()` 호출**
   - 에러 상태 cooldown → Nous 복귀 지연 방지

4. **`routing_preference.yaml` batch task types 추가**
   - ocr_batch, nas_batch, chart_batch, document_batch → proxy

### 참고: 유저 소유 스킬 업데이트 불가

다음 스킬은 user-owned이라 `skill_manage`로 패치 불가:
- `routing-investigation` — `hermes curator adopt routing-investigation` 필요
- `stage3-nous-router-validation` — `hermes curator adopt stage3-nous-router-validation` 필요
- `hermess-dual-ssot-model-routing` — `hermes curator adopt hermess-dual-ssot-model-routing` 필요

반영 내용은 `references/20260907-error-state-routing.md`에 기록됨.
