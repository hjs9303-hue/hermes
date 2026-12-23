---
name: proxy-infrastructure-stabilization
description: "Systematic approach to resolving Proxy 503 errors, iron-proxy infrastructure issues, and implementing dynamic score-based model routing in Hermes LLM Gateway"
index_description: "Systematic approach to resolving Proxy 503 errors, iron-proxy infrastructure issues, and implementing dynamic score-based model routing in Hermes LLM Gateway"
trigger:
  - "Proxy 503"
  - "iron-proxy 실행 실패"
  - "LLM 라우팅 동적화"
  - "429 자동 fallback"
  - "providers.yaml 라우팅"
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - model-provider-policy
  - llm-endpoint-router
  - model-provider-config-drift-prevention
  - telegram-operational-verification
  - service-restart-loop-investigation
  - youtube-pipeline-runtime-verification
  - cron-operations
---

# Proxy Infrastructure & Dynamic LLM Routing Stabilization

## 🎯 목적
1. **iron-proxy 인프라 복구**: 503 에러 = 구성 문제, Proxy 실행 안 됨
2. **동적 라우팅 구현**: Nous ↔ NVIDIA score 기반 모델 선택

---

## 🔧 핵심 인사이트

### Proxy 503 문제의 진짜 원인
- **동시성 문제 아님** → **YAML/플래그/환경변수 문제**
- `-c` 플래그 → `-config` 플래그로 변경
- `tunnel_port` 필수, `management` 필수, `secrets` 필수

### Nous ↔ Proxy 라우팅 구조
```
Hermes Gateway
       │
  동적 점수화
       │
┌──────┴──────┐
│   Nous      │        │ NVIDIA Proxy │
│ (무료모델)  │ ◄────► │  (고성능GPU)  │
│ 82, 88, 91  │        │  429 감지 시  │
└──────┬──────┘        └──────▲───────┘
       │                     │
       └──────── 429 ────────┘
           자동 전환
```

---

## 📋 실행 절차

### 단계 1: Proxy 인프라 복구
```bash
# 1. Binary 확인
ls -la ~/.hermes/profiles/*/bin/iron-proxy
~/.hermes/profiles/*/bin/iron-proxy --version

# 2. Config 재작성 (iron-proxy v0.39.0 스키ema)
cat > ~/.hermes/proxy/proxy.yaml << 'EOF'
tunnel_port: 9090
management:
  listen: 127.0.0.1:9092
  api_key_env: HERMES_IRON_PROXY_MGMT_KEY
secrets:
  - source:
      type: env
      var: NVIDIA_API_KEY
    replace:
      proxy_value: nvidiatest
    rules:
      - hosts: ["nvapi.nvidia.com"]
EOF

# 3. 환경변수 설정
export NVIDIA_API_KEY="auth.json에서 추출한 값"
export HERMES_IRON_PROXY_MGMT_KEY="임의키"

# 4. 실행 및 포트 확인
~/.hermes/profiles/*/bin/iron-proxy -config ~/.hermes/proxy/proxy.yaml
ss -tlnp | grep 9090
```

### 단계 2: providers.yaml 동적 라우팅 구조
**고정 model 지정 금지** → **candidates 기반 동적 선택**

```yaml
routing:
  tasks:
    general:
      candidates:          # ← model 고정 금지
      - provider: nous
        model: stepfun/step-3.7-flash:free
      - provider: nous
        model: poolside/laguna-xs-2.1:free
      - provider: nvidia
        model: gemma-4-31b-it
      - provider: nvidia
        model: nemotron-3-super-120b-a12b
```

### 단계 3: NousRateGuard + Proxy Fallback
429 감지 → 30초 cooldown → NVIDIA Proxy 자동 전환

```python
# llm_gateway.py 또는 통합 라우터에 추가
class NousRateGuard:
    def check(self) -> bool:  # 호출 가능한가?
        return not on_429_cooldown
    def record_429(self):       # 429 기록 → cooldown 시작
```

---

## ⚠️ 자주 발생하는 함정

### 함정 1: 고정 model 우선순위
```yaml
# BAD: 동적 점수화 무효화
general:
  model: stepfun/step-3.7-flash:free
  providers:
  - nous
  - nvidia
```

### 함정 2: 과도한 latency threshold
```yaml
# BAD: 10ms는 실전 불가
tune_latency_p95_threshold: 10.0

# GOOD: 현실적인 1500ms 사용
tune_latency_p95_threshold: 1500.0
```

### 함정 3: 폴백 체인 전체가 같은 공급자에 의존 (2026-09-26 실측)
```yaml
# BAD: Nous rate limit 시 모든 폴백이 동시에 실패
fallback_providers:
- provider: nous
  model: inclusionai/ling-3.0-flash-sante:free
- provider: nous        # ← 같은 공급자, 연쇄 실패
  model: inclusionai/ling-3.0-flash-fin:free
- provider: nous        # ← 같은 공급자, 연쇄 실패
  model: stepfun/step-3.7-flash:free

# GOOD: 물리적으로 분리된 공급자를 폴백 체인에 포함
fallback_chain:
  default:
  - nous
  - nvidia              # ← Nous 과부하 시 GPU 폴백
fallback_providers:
- provider: nous
  model: inclusionai/ling-3.0-flash-sante:free
- provider: nvidia      # ← 우선순위 1 GPU 폴백
  model: moonshotai/kimi-k3
  base_url: https://integrate.api.nvidia.com/v1
  api_key: nvidia
- provider: nous
  model: inclusionai/ling-3.0-flash-fin:free
```
**증상**: "모든 재시도 후 공급자 호출 실패", "Model returned empty after tool calls", rate limited 반복
**근본 원인**: Nous Portal 과부하 → 폴백 체인도 모두 Nous → 같은 인프라라 동시에 막힘
**대응**: `routing_preference.yaml`의 `fallback_chain`에 `nvidia` 추가 + NVIDIA provider 항목 삽입
### Proxy 재시작 후 quarantined 모델 초기화 (2026-09-26 실측)

Proxy 재시작 후에도 모델이 quarantined 상태로 남아있으면 폴백이 동작하지 않는다.

**증상**: `curl /v1/chat/completions` → `model quarantined`
**확인**: `curl http://127.0.0.1:18081/health` → `quarantined_models` 필드
**해결**: proxy 재시작으로 메모리 상태 초기화
```bash
/home/fred9303/.hermes/scripts/start_llm_proxy.sh restart
```
**검증**: health 확인 후 test 호출
```bash
curl -s -X POST http://127.0.0.1:18081/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer local-proxy" \
  -d '{"model":"moonshotai/kimi-k3","messages":[{"role":"user","content":"hi"}],"max_tokens":10}'
```
**프록시 실행 형태 확인**: 이 환경의 프록시는 systemd 유닛이 아니라 독립 uvicorn 프로세스일 수 있다. 재기동 전에 `systemctl --user is-active hermes-llm-proxy`와 실제 PID/포트를 확인해 어느 경로로 떠 있는지 판별한다. 유닛이 있으면 유닛 재기동, 없으면 PID 종료 후 `start_llm_proxy.sh` 또는 백그라운드 터미널로 다시 띄운다. 포그라운드에서 `nohup`/`setsid`를 쓰지 말고 백그라운드 실행으로 세션을 남긴다.

### 라우트 적용·재기동·검증 표준
- 프록시 라우팅의 실제 정본은 `/home/fred9303/.hermes/config/providers.yaml`의 `routing.tasks.*.candidates`다. `routing_preference.yaml`은 스크립트/게이트웨이 정책용이며 프록시 routing.tasks를 직접 바꾸지 않는다. 셋 중 하나만 고치고 적용했다고 판단하지 말고, 프록시에 적용되는 파일을 먼저 확인한다.
- 핫리로드 없음: 프록시는 기동 시 providers.yaml과 llm-proxy.env를 읽는다. 설정이나 키 변경은 재기동해야 반영된다. llm-proxy.env의 키(예: Nous)를 갱신했다면 동기화 스크립트가 최신 키를 썼는지 확인한 뒤 재기동한다.
- 재기동 후 검증: `/health` 200과 provider별 healthy/오류/격리 상태, `/v1/models`에 요청한 모델이 있는지, 실제 태스크 요청 1건에서 `X-Hermes-Model` 또는 로그의 `model_used`가 요청 모델과 같은지(대체 금지), `/metrics`에서 provider_used/fallback/failure가 의도와 같은지 본다. 대체 후보가 실제로 쓰였는지 반드시 확인한다.
- 조용한 대체 방지: 미등록 구체적 모델이 기본 모델로 조용히 바뀌지 않도록 `llm_proxy_modules/fallback.py`가 미등록 모델을 503 `model not registered`로 거부하는지 확인한다. 가드가 없으면 벤치마크/라우팅 결과가 틀릴 수 있다.
- 변경 전 백업, 이동/삭제 전 아카이브. 옛 설정/대체 규칙은 백업 없이 지우지 않는다.

---

## 🔍 2026-09-08: NVIDIA NIM API 실제 동작 검증

### 핵심 발견: Direct API vs Proxy 경로

**auth.json vs 실제 환경변수:**
- auth.json `credential_pool.nvidia`에는 `source: env:NVIDIA_API_KEY` 기록
- 실제는 `.env`에 `HERMES_NVIDIA_KEYS`에 10개 키 보관 (nvapi-프리픽스)
- llm_proxy.py: `load_env_keys() → NVIDIA_API_KEY`, `load_auth_json_keys() → providers.auth`

**실제 실행 경로:**
```
agent.call() → dispatcher._call_via_proxy()
  → POST localhost:18081/v1/chat/completions
  → llm_proxy.py(uvicorn) → select_provider()
  → NVIDIA API (integrate.api.nvidia.com) 직접 호출
```

**동작 검증 결과:**
- `GET https://integrate.api.nvidia.com/v1/models` → **HTTP 200**, 81개 모델 확인
- iron-proxy 없이도 직접 NVIDIA API 정상 동작
- 프록시는 "credential injection 보안 계층", NOT "API 연결 게이트웨이"

### llm_proxy.py Smart Key Selection 구현 (2026-09-08)

**핵심 변경사항:**
1. `MAX_CONCURRENT = 10` (이전 3 → 10으로 상향)
2. `key_states: Dict` 필드 추가로 키별 상태 추적
3. `select_best_key()` 메서드로 헬스 기반 라우팅
4. rate_limit 429 시 **키 단위 즉시 전환** (provider 단위 → key 단위)

**Key State 구조:**
```python
self.key_states = {
    "key_prefix": {
        "concurrent": 0,           # 현재 동시 요청 수
        "last_429": 0.0,           # 마지막 429 타임스탬프
        "latency_ms": 0.0,         # 최근 latency
        "successes": 0,            # 성공 횟수
        "failures": 0              # 실패 횟수
    }
}
```

**Selection Criteria (select_best_key):**
1. 429 cooldown 창(60s) 안의 키는 제외
2. concurrent >= 2 인 키는 제외
3. Score 최하위 키 선택
4. 전부 cooldown이면 첫 번째 키로 fallback

**Prometheus Metrics:**
```
hermes_proxy_key_status{provider="nvidia", key_prefix="..."}
hermes_proxy_requests_total{provider="nvidia", status="200"}
hermes_proxy_requests_by_key{...}
```

---

## 📚 참고 자료
- `references/proxy-503-troubleshooting.md` - 로그 패턴과 실제 사례
- `references/iron-proxy-yaml-schema-v0.39.md` - 정확한 스키마 구조
- `references/dynamic-routing-pattern.md` - Nous/NVIDIA score 기반 라우팅 설계
- `references/nvidia-direct-api-verification-20260908.md` - 이 세션의 직접 검증 결과
## 참고
- 연관 스킬 로드: `skill_view(name='model-provider-policy')`
