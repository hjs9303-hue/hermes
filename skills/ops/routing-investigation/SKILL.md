---
name: routing-investigation
description: "LLM 라우팅 구조 실측을 위한 표준 프로토콜."
index_description: "LLM 라우팅 구조 실측을 위한 표준 프로토콜."
trigger:
  - "providers.yaml 구조 변경 제안 시"
  - "NVIDIA Proxy fallback 동작 확인 필요 시"
  - "라우터 동작 이상 발견 시"
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - telegram-operational-verification
  - service-restart-loop-investigation
  - local-llm-script-integration
  - youtube-pipeline-runtime-verification
  - cron-operations
---

# 🎯 Routing Investigation Skill

## Purpose

LLM 라우팅 구조 실측을 위한 표준 프로토콜.

## Trigger

- `providers.yaml` 구조 변경 제안 시
- NVIDIA Proxy fallback 동작 확인 필요 시
- 라우터 동작 이상 발견 시
- 텔레그램 봇이 "Rate limited — switching to fallback provider" 메시지를 반복할 때

## Investigation Steps

### 1. providers.yaml 소비 실측

```bash
# pipeline_config.py가 실제로 providers.yaml을 읽는가?
grep -rn "providers.yaml\|_load_providers_yaml\|get_models\|get_provider_chain" \
  /home/fred9303/.hermes/hermes-agent --include="*.py" | head -20
```

### 2. 프로필별 config.yaml 확인

```bash
# 각 프로필이 고정 모델을 사용하는가?
for p in /home/fred9303/.hermes/profiles/*/config.yaml; do
  bot=$(basename $(dirname $p))
  grep -E "^model:|^provider:" $p | head -2
done
```

### 3. 봇별 LLM 호출 진입점 추적

```python
# models.py: get_models() 호출자 찾기
import os, re
for root, dirs, files in os.walk('/home/fred9303/.hermes/hermes-agent'):
    for f in files:
        if f.endswith('.py'):
            path = os.path.join(root, f)
            content = open(path).read()
            if 'get_models' in content:
                print(f"{path}: {content.count('get_models')}회")
```

### 3. 봇별 LLM 호출 진입점 추적

```python
# models.py: get_models() 호출자 찾기
import os, re
for root, dirs, files in os.walk('/home/fred9303/.hermes/hermes-agent'):
    for f in files:
        if f.endswith('.py'):
            path = os.path.join(root, f)
            content = open(path).read()
            if 'get_models' in content:
                print(f"{path}: {content.count('get_models')}회")
```

### 4. NVIDIA Proxy 실행 확인

```bash
# iron-proxy 실행 상태
ss -tlnp | grep 9090
curl -s http://127.0.0.1:9090/health
```

### 5. gateway가 실제로 읽는 파일 확인 (2026-09-28)

gateway는 `resources/config/bots/<bot>.yaml`을 직접 읽습니다. 이 파일에 `fallback_providers`가 없으면 `config.yaml`·`routing_preference.yaml`의 정책은 적용되지 않습니다.

```bash
# 1) gateway가 읽는 bot YAML에 fallback_providers 존재 여부 확인
rg -n "fallback_providers" /home/fred9303/.hermes/resources/config/bots/jiwoo_hermes_bot.yaml

# 2) gateway 런타임 env에서 실제 키 확인
pgrep -f "hermes_cli.main --profile jiwoo_hermes_bot gateway run" | head -1 | xargs -I{} cat /proc/{}/environ 2>/dev/null | tr '\0' '\n' | grep NVIDIA

# 3) bot YAML의 model.default가 프록시 카탈로그에 존재하는지
python3 -c "
import yaml, urllib.request, json
d = yaml.safe_load(open('/home/fred9303/.hermes/resources/config/bots/jiwoo_hermes_bot.yaml'))
print('default:', d.get('model',{}).get('default'))
with urllib.request.urlopen('http://127.0.0.1:18081/v1/models') as r:
    catalog = {m['id'] for m in json.loads(r.read())['data']}
print('in_catalog:', d.get('model',{}).get('default') in catalog if d.get('model',{}).get('default') else None)
"
```

## Common Pitfalls

❌ **정본 표시 = 실제 로드 경로**
- 문서나 주석이 '정본 경로'라고 불러도 실행 중인 프로세스가 그 파일을 열었는지는 별개다. 게이트웨이/워커가 다른 프로필 YAML이나 기본 설정으로 뜨면 정책 파일이 무시된다.
- 확인: `pgrep -f 'hermes.*gateway'`로 PID를 찾고 `/proc/<pid>/cmdline`, `/proc/<pid>/fd`(열린 yaml/json), `/proc/<pid>/environ`을 본다. 열린 설정 파일이 없으면 기본 경로이거나 기동 인자가 다른 것이다.
- 보고는 어느 레이어가 답했는지 먼저 쓰고, 레이어가 충돌하면 하나를 고르지 말고 충돌을 적는다.

❌ **후보군 순차 처리 vs 동적 선택**
- `get_models()`는 후보군을 **순차 배열**로 반환
- 동적 점수 계산이 실행되지 않음

❌ **providers.yaml vs config.yaml 우선순위**
- `config.yaml`의 `model` 필드가 우선
- `providers.yaml.routing.tasks.*.candidates`는 무시됨

❌ **NVIDIA Proxy 미등록**
- `config.yaml.fallback_model`에 NVIDIA 포함 안 됨
- 실제로 fallback가 불가능 상태

❌ **폴백 체인 파일 분열**
- gateway가 읽는 실제 파일: `resources/config/bots/<bot>.yaml`의 `fallback_providers`
- `config.yaml`과 `routing_preference.yaml`은 정책 정본 — gateway가 `llm_policy_file`로 따라 읽지만, bot YAML에 `fallback_providers`가 없으면 정책만 적용되고 체인이 없다
- **3곳 동시 확인 필요**: bot YAML > config.yaml > routing_preference.yaml

❌ **안티그래비티봇 bot.py ≠ feature_facade.py**
- bot.py는 agy(현지) 경로 — Gemini만 사용, NVIDIA_API_KEY 직접 참조 없음
- feature_facade.py는 proxy(18081) 경로 — nous/nvidia 풀 사용
- 라우팅 조사를 할 때 **두 경로를 반드시 분리**해서 확인해야 함
- bot.py의 쿨다운(`_QUOTA_COOLDOWN_SECONDS=300`)은 agy 할당량 보호 — `/model` 또는 `/switch`로 전환해야 함

## 2026-09-07: Chat Fallback Loop Fix & Routing Integration

`llm_endpoint.py::_call_nous_direct`의 fallback 체인에서 404/429/5xx 시
`get_fallback_model()`이 이미 시도한 모델을 다시 반환하는 무한 루프가 발견됨.

**수정 내용**
- `seen` 집합 도입: 이미 시도한 모델은 재호출하지 않음
- 모든 Nous 후보 소진 후 자동으로 `_call_via_proxy()`로 fallback
- `hermes_router.select_model()`을 실제 호출 경로에 통합
  - `llm_endpoint.py`가 상위 정책으로 `select_model(task_type)` 참조
  - `use_proxy=True`면 즉시 Proxy 경로 사용

**설계 원칙**
- Chat routing SSOT: `hermes_router.select_model()`
- 실행 경로: `llm_endpoint._call_nous_direct()` → fallback → Proxy
- 5년 유지구조: 정책 결정과 실행 경로가 일치하도록 통합

**providers.yaml chat candidates**
- chat task에 nous → nvidia candidates 등록
- fallback_on: 500/502/503/504/timeout + provider_errors

## References

- `references/providers-routing-investigation.md` — 실측 결과 요약
- `references/default-model-not-in-proxy-catalog-2026-09-04.md` — bot YAML model.default가 프록시 카탈로그에 없어 404 발생하는 패턴
- `libs/core/llm_endpoint.py` — Gateway SSOT (NousRouter, LLMDispatcher)
- `config/nous_model_registry.yaml` — 모델 레지스트리 (performance_score, priority)
- `scripts/nous_perf_profiler.py` — 성능 조사 스크립트

## 2026-09-28: Bot YAML fallback_providers가 gateway 실제 동작 체인임

## 2026-10-02: AntigravityBot = Gemini 전용, nous/nvidia 풀과 독립

**안티그래비티봇은 agy(Antigravity CLI)를 직접 호출**하며, Google Gemini API만 사용합니다.

### 실측 사실

- `bot.py` 48행: `DEFAULT_MODEL = os.environ.get("DEFAULT_MODEL", "gemini-3.8-flash-low")`
- bot.py 1530행: `env["ANTIGRAVITY_MODEL"] = active_model` + `env["ANTIGRAVITY_NO_GEMINI"] = "1"` — agy가 항상 Gemini 네이티브 경로로 라우팅
- `AVAILABLE_MODELS`: Gemini 5개 + Claude 2개 + GPT-OSS 1개 (bot.py 547~552행) — `/switch`로 전환 가능하지만 agy가 수락하는 모델은 Gemini만 실질적
- **NVidia_API_KEY**: antigravity_bot 프로필 bot.py에 직접 참조 없음 — nous 프록시(18081) 경유 불가
- **feature_facade.py** (`scripts/hermes/feature_facade.py`): 전략 브리핑·이미지 분석·교재 생성·모닝 리포트는 이 경로로 nous/nvidia 풀 사용

### 쿨다운 구조

- `bot.py` 55행: `_QUOTA_COOLDOWN_SECONDS = 300` (5분)
- 1459행: 쿨다운 게이트 — 할당량 오류 시 같은 채팅에서 5분 간격으로만 재시도
- **해제 방법**: `/model`로 Claude/GPT-OSS 전환 또는 `/switch`로 다른 세션

### bot.py와 feature_facade 분리 구조

```
안티그래비티봇 bot.py ──agy(현지)──▶ Gemini API (독립)
feature_facade.py ──proxy(18081)──▶ nous/nvidia 풀 (공유)
```

bot.py는 NVIDIA_API_KEY를 직접 사용하지 않으며, feature_facade를 통해 proxy 라우팅이 일어납니다.

## 2026-09-07: Gateway 기반 LLM 라우팅

`llm_endpoint.py`가 모든 LLM 호출의 중앙 진입점이다.
- `LLMDispatcher.call(task_type)` → `_determine_route()` → Nous direct or Proxy
- `NousRouter.select_model()` → `performance_score` 기반 가중치 선택
- `_call_nous_direct()` → while 루프로 모든 후보 소모 후 Proxy fallback
- `_nous_is_disabled()` → 429/5xx/401 발생 시 60초 cooldown → Proxy → 자동 복귀
- `profiles/*/config.yaml` — 실제 사용 모델 구성

### 2026-09-07: Error-State-Based Routing

`_should_throttle_nous()` (호출 횟수 기반 10/60초) → `_nous_is_disabled()` (에러 cooldown)로 변경.
- 429/5xx/401 발생 → `_record_nous_error()` → `_nous_error_until` 설정 → Proxy
- Cooldown(60초) 종료 후 자동 Nous 복귀
- 대량 task (ocr_batch, news_batch 등) → 처음부터 Proxy
- 참고: `references/error-state-routing-20260907.md`

**추가 변경 (2026-09-07):**
- `_recent_calls`, `_rate_limit_window`, `_max_calls_per_window` → 제거
- `_should_throttle_nous()` → `_nous_is_disabled()` (에러 상태 기반)
- `_record_nous_call()` → `_record_nous_error()` (429/401/403/5xx cooldown)
- Top 5 Pool 제한: `_load_registry()`가 top5_pools에서만 로드
- `pool_selection_policy: never_discover_new`
- 제외 모델: poolside/laguna 계열 (success_rate=0.0, 814ms latency)
- Nvidia Proxy: "비상 시에만" → "독립적 보조 풀 (Top 5)"
## 참고
- 연관 스킬 로드: `skill_view(name='telegram-operational-verification')`
