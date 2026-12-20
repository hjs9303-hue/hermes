---
유형: area
상태: 확정
검증상태: 검증완료
마지막검증일: 2026-09-06
재검증조건: ["Nous 모델 카탈로그 변경 시", "Proxy 코드 변경 시", "3중 라우팅 정책 변경 시"]
다음행동: ""
근거: ["/home/fred9303/.hermes/scripts/llm_proxy.py", "/home/fred9303/.hermes/libs/core/llm_endpoint.py", "/home/fred9303/.hermes/config/nous_model_registry.yaml", "/home/fred9303/.hermes/config/providers.yaml"]
영향: ["텔레그램 봇/NVIDIA Proxy/Nous 직접 호출 라우팅 안정화"]
관련조사: ["model-provider-design-20260905"]
관련의사결정: []
관련문제사건:
---
# 3중 라우팅 아키텍처 (2026-09-06)

- 상태: 확정
- 검증일: 2026-09-06
- owner: supervisor_bot

## 설계 원칙

**Nous와 NVIDIA는 서로를 모르며, 키 기반으로 라우터가 구성됨.**
- 텔레그램 봇 7개가 Nous 키로 Nous API를 직접 호출
- NVIDIA Proxy가 NVIDIA 키로 Nvidia API를 호출
- 라우터가 두 키를 관리하며, 요청 과부하/대용량 시 Nous에서 NVIDIA Proxy로 위임
- Nous 내부에서는 무료 모델 점수 기반 동적 전환 (stepfun 우선순위이지만 점수에 따라 다른 무료 모델로)
- NVIDIA Proxy 내부에서는 10개 안정 모델 중 우선순위 기반 라우팅

## 3중 라우팅 구조

```
텔레그램 봇 7개
    │
    ▼
[1층] Nous 동적라우팅 (무료, 빠름)
    ├── stepfun/step-3.7-flash:free (우선순위 1)
    ├── inclusionai/ling-3.0-flash-fin:free (우선순위 2)
    ├── poolside/laguna-s-2.1 (우선순위 3)
    ├── poolside/laguna-xs-2.1:free (우선순위 4)
    └── 기타 free 모델 (점수 기반 동적 전환)
    │
    │ [요청 과부하 / 대용량 시]
    ▼
[2층] NVIDIA Proxy (안정적, 고성능)
    ├── 10개 안정 모델 (우선순위 기반)
    ├── admission queue enabled (max_queue_size=100)
    ├── MAX_CONCURRENT=10 (asyncio.Semaphore)
    └── NousRateGuard 보호
```

## 핵심 구성 요소

| 구성 요소 | 파일 | 역할 |
|-----------|------|------|
| `llm_proxy.py` | `/home/fred9303/.hermes/scripts/llm_proxy.py` | Proxy 서버 (FastAPI + uvicorn), NousRateGuard + JobQueue |
| `llm_endpoint.py` | `/home/fred9303/.hermes/libs/core/llm_endpoint.py` | `NousRouter` + `LLMDispatcher` 클래스 |
| `nous_model_registry.yaml` | `/home/fred9303/.hermes/config/nous_model_registry.yaml` | Nous 무료 모델 레지스트리, priority 기반 |
| `providers.yaml` | `/home/fred9303/.hermes/config/providers.yaml` | Nvidia 10 모델 admission + Nous candidates |
| `start_llm_proxy.sh` | `/home/fred9303/.hermes/scripts/start_llm_proxy.sh` | Proxy 시작/중지/상태 스크립트 |

## 모델 선택 책임 경계

- **Proxy 경로**: 호출부는 `task_type`만 전달, `model=None`으로 보냄 → Proxy가 `routing.tasks[task].candidates`에서 자동 모델 선택
- **Nous 경로**: `_call_nous_direct()`에서 `nous_model_registry.yaml` 기반 모델 선택, 실패 시 자동 폴백
- **`model = body.get("model", "") or None`**: 빈 문자열 → None 정규화 (400 Bad Request 방지)

## Rate Guard 규칙

- 60초 윈도우 25회 제한
- 429 감지 → 30초 쿨다운
- 3회 연속 실패 → 60초 디스에이블
- 디스에이블 시 자동 Proxy fallback

## 안전 동시성 한계

- `MAX_CONCURRENT = 10` (E2E: 1/3/5/10=100% 성공, 20=50% 실패)
- `asyncio.Semaphore(10)`으로 제어
- `concurrent_requests` Gauge로 실시간 모니터링

## 재발 방지

- Nous 429 시 Rate Guard가 자동으로 30초 쿨다운 후 재시도
- Rate Guard가 60초 디스에이블 상태이면 자동으로 NVIDIA Proxy로 fallback
- NVIDIA Proxy 장애 시에는 Nous로 직접 호출 복귀 (역방향 라우팅)

## 운영 스크립트

- 시작: `/home/fred9303/.hermes/scripts/start_llm_proxy.sh start`
- 상태: `/home/fred9303/.hermes/scripts/start_llm_proxy.sh status`
- 중지: `/home/fred9303/.hermes/scripts/start_llm_proxy.sh stop`
- 엔드포인트:
- `GET /health` — Proxy 전체 건강 상태
- `GET /nous/health` — Nous Rate Guard 상태
- `GET /queue/stats` — JobQueue 처리량
- `GET /metrics` — Prometheus metrics


---

## 2026-09-08 재해석

**원래 의도**: proxy 내부의 3중 라우팅 구조를 문서화한 것
- 1층: Nous candidates (stepfun 우선)
- 2층: NVIDIA candidates (10개 key)
- 3층: fallback/rate limit 처리

**실제 시스템 구조**: 2진입점
- 7개 봇 → Nous Direct (interactive)
- Pipeline → LLMDispatcher → Nous/NVIDIA Proxy (bulk/background)

**상태 변경**: 확정 → stale-canonical-change (2026-09-08)
- 이 AREA는 proxy 내부 구조만 기술하고 있어 전체 시스템 구조와 불일치
- 전체 시스템 구조는 2진입점으로 확정됨 (7 bots → Nous Direct + Pipeline → LLMDispatcher)
- 재확인 필요 시: INDEX.yaml `3-tier-routing-architecture-20260906` entry 참조
