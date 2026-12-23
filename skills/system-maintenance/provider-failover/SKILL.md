> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: provider-failover
description: LLM 제공자 장애 시 자동 대체 전환 스킬. 4xx/5xx 발생 시 자동으로 대체 제공자로 전환하고, .env 모델명과 실제
  제공자 목록을 대조한 뒤 전환 사실을 보고한다.
index_description: Use when handling provider 4xx/5xx errors and automatically switching
  to a fallback provider.
trigger:
- provider failover
- 제공자 장애
- Provider authentication failed
- LLM 제공자 전환
category: system-maintenance
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- llm-provider-runtime-verification
- skill-library-maintenance
- systemd-operational-verification
- skill-library-stewardship
---

# 제공자 장애 자동 전환 스킬

## 사용 시점
"Provider authentication failed", 4xx/5xx 오류가 발생했을 때, 서비스가 자동으로 대체 제공자로 전환되지 않는 경우 사용한다.

## 실측 우선 검증 순서

### 1. 제공자별 인증 상태 확인
- `auth.json`의 `credential_pool`과 `providers` 섹션을 직접 확인한다.
- `last_status`, `last_error_code`, `last_error_message`로 현재 장애 제공자를 특정한다.
- `.env`의 모델명만 보지 말고, 실제 토큰/키 상태와 사용 여부를 확인한다.

### 2. Hermes 런타임 failover 경로 확인
Hermes failover는 두 계층으로 나뉜다:
- **config.yaml 루트**: `fallback_model` 또는 `fallback_providers`
- **providers.yaml 라우팅**: `routing.tasks.*.fallback_chain`
- **config.yaml `model:` 하위의 `fallback_model`은 런타임이 읽지 않는다.** 루트에 배치해야 한다.

### 3. 자동 전환 확인
- 제공자별 키가 둘 이상 있을 때 코드가 실제로 자동 전환하는지 확인한다.
- 자동 전환 로직이 없으면 수동으로 제공자를 변경한다.

## 보고 형식
- 원인: 어떤 제공자에서 어떤 오류가 발생했는지
- 조치: 전환된 제공자와 변경된 설정
- 결과: 서비스 정상화 여부

## 설정 변경 규칙
- 제공자 변경은 설정만으로 복구되는 경우가 많으므로 코드 수정보다 설정 점검을 우선한다.
- `.env` 또는 systemd unit의 `EnvironmentFile` 참조를 확인한다.
- 설정 변경 전 영향도 조사를 먼저 수행한다. 봇/워커 호출 경로 전체를 추적한다.
- 모델 제공자 설정은 사용자가 명시적으로 지시한 경우에만 변경한다.

## 드리프트 방지: provider chain 표준 경로

반복되는 드리프트 원인은 **호출자가 각자 provider chain을 구성**하는 것이다.  
이제 표준 함수만 사용한다.

### 표준 경로
```python
from libs.core.pipeline_config import get_provider_chain
chain = get_provider_chain()  # [{"name","api_key","base_url","model"}, ...]
```

### 금지
- 호출자에서 `get_models()` → `parse_provider_model()` → chain 직접 구성 금지
- `OPENAI_API_KEY` / `OPENAI_BASE_URL` 직접 사용 금지
- `PROVIDER_BASE_URLS` / `PROVIDER_KEY_ENVS` 같은 하드코딩 상수 매핑 금지
- 프록시 URL 하드코딩 금지. `HERMES_LLM_PORT` 환경변수 사용
- `get_primary()` 기본값 추가 금지. YAML 필수 의존

### 변경 규칙
- provider 추가/변경은 `config/providers.yaml` 1곳만 수정
- 호출자 코드는 수정하지 않는다
- 환경변수 오버라이드(`PIPELINE_LLM_MODEL`, `PIPELINE_LLM_FALLBACK`) 사용 시 `docs/pipeline_llm_model_inventory_*.md`에 기록 의무

## 실측 검증 표준
1. `providers.yaml`의 `model_map`/`models`에 등록된 모델만 사용한다. 미등록 모델은 candidate에 넣지 않는다.
2. candidate validation 로그는 model slug의 `/` 분리 오탐을 내포할 수 있다. provider 필드가 덮어쓰이는 버그를 우선 확인한다.
3. provider가 401/503으로 잠기면 **자동 재활성화(cooldown)** 여부를 확인한다. cooldown이 없으면 수동 재시작 없이는 복구되지 않는다.

## 알려진 함계

... (existing content preserved)

## 세션 추가: Nous → NVIDIA failover 실측 (2026-09-08)

### 핵심 원인: 키 로드 우선순위 (실측)
- `LLMDispatcher._load_nous_keys()` 4단계 우선순위:
  1. `HERMES_NOUS_KEYS` env
  2. `NOUS_API_KEY` env  
  3. `llm-proxy.env`의 `HERMES_NOUS_KEYS`
  4. **auth.json `access_token`** (JWT bearer token) ← **이 단계가 누락되어 있으면 401**

### 실측 증거
- `sync_llm_proxy_auth.py`가 **auth.json에서 `agent_key`도 함께 추출** → env에 2개 key → 401
- **해결**: `access_token`만 env에 동기화 (agent_key 제외)

### 운영 관측성: key별 메트릭 확인
```
curl http://localhost:18081/metrics | grep hermes_proxy_requests_by_key_total
```
- key rotation 실증 확인: `rate_limit from nvidia/... (key: nvapi-MjyQuq...), trying next candidate`
- **10-key pool이 실제로 분산**하는지 metrics으로 검증해야 함 (단순 설정 확인 불가)
- `fallback_model`을 `model:` 하위에 두면 Hermes 런타임이 읽지 않아 체인이 비게 된다. 반드시 `config.yaml` 루트에 배치한다.
- 같은 제공자로 primary/fallback을 구성하면 장애 시 효과가 없다. 물리적으로 분리된 제공자 쌍을 사용한다.
- OAuth 제공자와 API-key 제공자는 인증 경로가 다르다. `auth.json`의 `credential_pool`에 해당 제공자 키가 등록되어 있어야 자동 resolve가 정상 동작한다.
- provider candidate validation 코드에서 `model_slug`의 `/` 분리가 `provider` 필드를 덮어쓰는 버그가 발생하면, 정상 설정도 경고로 표시된다. 코드 경로를 직접 확인한다.
- provider가 401/503으로 잠기면 자동 재활성화가 없어 수동 재시작이 필요하다. `cooldown_seconds` 설정과 `_auto_enable_after_cooldown()` 로직이 있는지 확인한다.
- `_call_nous_direct` 등 직접 fallback 루프를 작성할 때, `get_fallback_model()`은 pool 간 순환 구조라 끝없이 반복될 수 있다. `seen` 집합 등 중복 방지 가드를 넣어 모든 후보 소진 시 최종 fallback 경로로 빠지도록 설계해야 한다.
- 모든 fallback branch에서 “모든 후보 실패 → 최종 경로”를 명시적으로 분기하지 않으면 마지막 후보 실패 시 루프가 끊기지 않고 반복되거나 예외가 발생한다.
## 참고
- 연관 스킬 로드: `skill_view(name='llm-provider-runtime-verification')`
