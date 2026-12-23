# Provider failover config — Nous direct + NVIDIA fallback

## 검증된 구성

```
config.yaml root:
  model:
    default: stepfun/step-3.7-flash:free
    provider: nous
    base_url: https://inference-api.nousresearch.com/v1
  fallback_model:
    provider: nvidia
    model: nvidia/nemotron-3-ultra-550b-a55b
    base_url: https://integrate.api.nvidia.com
```

## 키 확인 포인트
- `auth.json` `providers.nous`: OAuth 토큰 (`access_token`, `refresh_token`, `agent_key`)
- `auth.json` `credential_pool.nvidia`: `NVIDIA_API_KEY` → `base_url: https://integrate.api.nvidia.com/v1`
- `auth.json` `credential_pool.nous`: OAuth 계정 `last_status: exhausted`, `last_error_code: 429`
- `providers.yaml` `providers.nvidia.base_url`: `https://integrate.api.nvidia.com`

## 검증 명령
```bash
python3 -c "import sys; sys.path.insert(0, '$HERMES_HOME/hermes-agent'); \
from hermes_cli.config import load_config; \
from hermes_cli.fallback_config import get_fallback_chain; \
cfg=load_config(); print(get_fallback_chain(cfg))"
```

## 주의
- `fallback_model`은 반드시 `config.yaml` 루트에 둔다. `model:` 하위에 두면 `get_fallback_chain()`이 빈 리스트를 반환한다.
- profile-specific 설정(`resources/config/bots/<profile>.yaml`)도 동일하게 루트에 둔다.
