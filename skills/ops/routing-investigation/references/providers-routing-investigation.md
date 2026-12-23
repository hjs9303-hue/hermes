# Routing Investigation — providers.yaml vs Actual Agent Configuration

## Summary

실측 결과, 7개 봇(`hermes_gpt4_bot`, `hermes_gpt3_bot`, `hermes_gpt12_bot`, `jiwoo_hermes_bot`, `jiwoo_investing_bot`, `dispatch_bot`, `supervisor_bot`)은 `config.yaml`/`gateway config`에서 모델을 고정한다.

그러나 **일부 경로**는 `providers.yaml`을 직접 소비한다.
- `libs/core/pipeline_config.py` → `get_provider_chain()` 사용 경로
- `libs/youtube/understanding/video_understanding_document.py`
- `agent/hermes_router.py` → dynamic fallback 라우팅

즉, “봇이 사용하지 않는다”는 과거 정합과 “파이프라인 일부가 사용한다”는 사실이 공존한다. 조사할 때는 **호출자 기준**으로 나눠야 한다.

## Key Findings

| Component | Usage |
|---|---|
| `libs/core/pipeline_config.py` | `providers.yaml` 읽기 — 일부 경로에서 실제 사용 |
| `profiles/*/config.yaml` | **실제 모델 설정 소스** — 봇 chat 경로 고정 |
| `fallback_model` | Nous 내 다른 모델로만 fallback, NVIDIA 미포함 |
| `providers.yaml` `tasks.*.candidates` | 현재 코드에서 **무시됨** |
| `pipeline_config.py.get_models()` | 후보군 순차 반환, 동적 점수 없음 |
| `agent/hermes_router.py` | `get_provider_chain()` 호출 → `providers.yaml`에 종속 |

## Investigation Update

`providers.yaml`이 실제로 동작에 영향을 주는 경우:
- `routing.tasks.chat.model`이 `stepfun/step-3.7-flash:free`인데, 이 slug가 `nvidia` provider의 `model_map`에만 존재하면 `get_provider_chain('chat')` 자체가 nvidia chain으로 resolve된다.
- 이 경우 Hermes 기본 chat 경로가 Nous를 거치지 않고 NVIDIA로 직행한다.
- 따라서 **단순히 “봇이 config.yaml만 쓴다”고 믿고 providers.yaml을 무시하면 routing drift가 숨는다**.

## Real Configuration Flow

1. **Start**: Profile `config.yaml`에서 `model` + `provider` 고정
2. **Fallback**: `config.yaml.fallback_model` (Nous 내 모델)
3. **Dynamic routing**: `agent/hermes_router.py` + `pipeline_config.py` 경로만 `providers.yaml` task routing 사용
4. **Drift risk**: `providers.yaml.routing.tasks.*.model`이 config.yaml의 provider와 불일치하면, 동적 경로만 우회한다

## Implications for Dynamic Routing

### ❌ 현재 구조 불일치
```
사용자 기대:
  Nous → 429 → 다음 Nous 후보 → NVIDIA fallback

현실 동작:
  Nous (config.yaml 고정) → fallback_model (Nous 다른 모델) → 끝
  단, hermes_router.py 경로는 providers.yaml에 따라 NVIDIA로 직행 가능
```

### Required Changes
1. `providers.yaml.routing.tasks.chat.model`을 nous 모델로 변경하거나, 해당 slug를 nous model_map/models에 추가
2. `profiles/*/config.yaml`에 Nous → NVIDIA fallback 등록 필요
3. `pipeline_config.py.get_models()`가 후보군을 올바르게 소비하도록 수정
4. `providers.yaml`의 `candidates` 구문을 실제 코드에 반영

## Evidence Files
- `profiles/*/config.yaml` — 각 프로필 모델 고정 확인
- `libs/core/pipeline_config.py` — `get_models()` 순차 반환 로직
- `agent/hermes_router.py` — dynamic routing 진입점
- `config/providers.yaml` — task routing/model_map
- `hermes_cli/models.py` — Nous 후보 52개 존재`_PROVIDER_MODELS[\"nous\"]`"
