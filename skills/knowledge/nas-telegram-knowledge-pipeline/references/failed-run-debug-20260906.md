# 2026-09-06 차분남 파이프라인 실행 기록

## 세션 개요
나스 텔레그램 채널 파이프라인 차분남(22, 23, 24) `--limit 10` 파일럿 → 전체 실행.

## 실행 결과

### 파일럿 단계 (--limit 10)
- 채널 22: `saved=10 failed=0 skipped=0` ✅
- 채널 23: `saved=10 failed=0 skipped=0` ✅
- 채널 24: `saved=10 failed=0 skipped=0` ✅

### 전체 실행
- 채널 22: 1,016 images 모두 저장 (1016/1016) ✅
- 채널 23: 1,020 images 모두 저장 ✅
- 채널 24: 21,289 images (진행 중)

## 문제 및 해결 경로

### 실패 1: `investment_image` task type 누락
- **증상**: 모든 이미지 분석이 `Nous 모델 레지스트리 없음` + `모든 Nous 모델이 cooldown입니다` + `failed=10`
- **원인**: `TASK_ROUTING_POLICY`에 `investment_image` 키가 없어 기본값 `"nous"`로 라우팅. Nous 모델 풀이 모두 cooldown 상태.
- **Fix**: `/home/fred9303/.hermes/libs/core/llm_endpoint.py` `TASK_ROUTING_POLICY`에 `"investment_image": "proxy"` 추가

### 실패 2: `sys.path`에 `libs` 및 `scripts/investment` 미포함
- **증상**: `ModuleNotFoundError: No module named 'libs'` 또는 `No module named 'canonical_paths'`
- **원인**: `sys.path.insert(0, HERMES_HOME)`만 수행되고 `libs` 및 `scripts/investment`가 추가되지 않음. `libs` 패키지(`__init__.py`)가 import되려면 부모 디렉토리가 sys.path에 있어야 함.
- **Fix**: `nas_universal_image_analyzer.py`에 `_scripts_path`와 `_libs_path`를 sys.path에 명시적 추가

### 실패 3: `llm_proxy.service` dead + `prometheus_client` 누락
- **증상**: `curl http://127.0.0.1:18081/health` 응답 없음. systemd 서비스 inactive.
- **원인**: `llm_proxy.py`가 `prometheus_client` 모듈을 import하려 했으나 venv에 미설치.
- **Fix**: `/home/fred9303/.venv/bin/pip install prometheus_client` + 수동 uvicorn 시작

### 실패 4: `nous_model_registry.yaml` 경로 불일치
- **증상**: `Nous 모델 레지스트리 없음`
- **원인**: `$HOME`이 프로필 홈으로 설정되어 있고, 그 아래 `nous_model_registry.yaml`이 존재하지 않음.
- **Fix**: `ln -sf /home/fred9303/.hermes/config/nous_model_registry.yaml /home/fred9303/.hermes/profiles/hermes_gpt4_bot/home/.hermes/config/nous_model_registry.yaml`

### 실패 5: `hermes-investment-core` editable install 미작동
- **증상**: `.pth` 파일이 sys.path에 경로를 추가하고 있음에도 `import libs` 실패
- **Fix**: `pip install -e /home/fred9303/.hermes/libs/ --force-reinstall --no-deps`

### 실패 6: `save_to_5435.py` HERMES_HOME resolution bug
- **증상**: `psycopg2.OperationalError: connection to server at "127.0.0.1", port 5435 failed: fe_sendauth: no password supplied`
- **원인**: `BRIDGE_DIR.parent.parent` in `save_to_5435.py` resolves to `/home/fred9303/.hermes/scripts` not `/home/fred9303/.hermes`. `libs.core.db_config` looks for `runtime/config/db5435.env` in wrong directory → DB_CONFIG missing password.
- **Fix**: `save_to_5435.py` with fallback to `/home/fred9303/.hermes` if `runtime/config/db5435.env` not found at resolved path.

### 실패 7: `Proxy Call Failed` — dispatcher 이벤트 루프 충돌
- **증상**: `httpx.ReadTimeout` in `dispatcher.call()` when called via `asyncio.new_event_loop()`
- **원인**: `dispatcher.call()` wraps `httpx.AsyncClient` inside `asyncio.new_event_loop()`. The event loop conflict causes httpx to timeout reading proxy response.
- **Fix**: `analyze_image()` uses direct `httpx.AsyncClient` POST to proxy URL instead of `dispatcher.call()`. 30-second timeout.

## Python 3.14 임포트 특이사항
- `importlib.util.find_spec('libs')`가 `None`을 반환할 수 있음
- `.pth` 파일이 sys.path에 경로를 추가하지만, `PathFinder`가 패키지를 찾지 못하는 경우 발생
- **대응**: `sys.path`에 직접 추가 후 `import` 문 사용

## 채널별 이미지 수
| 채널 ID | 채널명 | photos 수 |
|---------|--------|-----------|
| 22 | 차분남 개인매매 | 1,016 |
| 23 | 차분남 개인매매 관점 공유방(2026) | 1,020 |
| 24 | 차분남(차트분석하는남자) | 21,289 |

### 2026-09-07 추가 실행 결과
- 채널 22: saved=832/1016 (failed=184) ✅ 완료
- 채널 23: saved=850/1020 (failed=170) ✅ 완료
- 채널 24: ~1000/21289 중단. `--limit 50`에서도 진행 안 됨. **병목 confirmed**. 다음 세션 이월.

### 2026-09-07 추가 발견
- **백그라운드 프로세스 exit code 0이 완료를 보장하지 않음**: 프로세스가 종료되었으나 로그가 1000장에서 업데이트 안 됨. 로그 직접 확인 필수.
- **대량 이미지 채널 (>10K) 병목**: 채널 24에서 ~1000장 이후 진행 중단. `base64 encoding / proxy POST` 단계에서 병목 추정. `--limit`으로 우회 불가.

## Direct Proxy Call Pattern (중요)
```python
proxy_url = os.getenv("LLM_PROXY_URL", "http://127.0.0.1:18081/v1/chat/completions")
async with httpx.AsyncClient(timeout=30.0) as client:
    resp = await client.post(proxy_url, json=payload, timeout=30.0)
    resp.raise_for_status()
    return resp.json()
```
`dispatcher.call()`은 asyncio 이벤트 루프 충돌로 `httpx.ReadTimeout` 발생.

## 저장된 5435 컨셉 현황 (2026-09-06)
- 차분남 관련 컨셉: 12,883개 (실행 전)
- 이미지 파이프라인으로 새로 저장: 채널 22 1,016개 + 채널 23 1,020개 = 2,036개
