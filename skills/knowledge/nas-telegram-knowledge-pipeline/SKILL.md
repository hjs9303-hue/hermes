---
name: nas-telegram-knowledge-pipeline
description: NAS 오프라인 텔레그램 채널 HTML/사진을 5435 지식베이스로 일괄 흡수하는 표준 파이프라인.
index_description: Absorb offline Telegram HTML/photo exports from NAS into 5435 knowledge
  base.
trigger:
- nas telegram
- telegram export
- image analysis
- knowledge pipeline
category: knowledge
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- pdf-study-knowledge-pipeline
- knowledge-pipeline-stewardship
- knowledge-pipeline-closure-verification
---
# NAS Telegram Knowledge Pipeline

## 단계

1. HTML 파싱 → JSONL → bulk insert
2. raw_news 브릿지
3. 방법론 추출 (`judgment_element`)
4. 이미지 비전 분석 + 저장
5. 이미지↔방법론↔사례 cross-link

## 핵심 규칙

- concept_id는 경로 독립적으로: `name + filename` 사용, 경로 MD5 금지
- vision API JSON 파싱: balanced-brace depth-counter parser 사용 (문자 단위 이동, 중괄호 깊이 추적, 가장 먼저 완성된 유효한 JSON 객체 반환). regex `r'\\{[^{}]*\\}'` 금지, `raw.find("{")` to `raw.rfind("}")` 방식 금지 (LLM 서두 문구 처리 불가)
- state 파일 키: `saved`, `skipped`, `failed`, `skipped_not_chart` 모두 포함
- NVIDIA_API_KEY 폴백: `auth/<bot>.env` 읽기
- relation source는 `news`만 허용

## 자산 정규화

BTC/Bitcoin/BTCUSDT → 비트코인
ETH/Ethereum/ETHUSDT → 이더리움
Gold/XAU → 금
KOSPI → 코스피
Nasdaq → 나스닥
SK Hynix/000660 → 하이닉스
USD/USDT/Dollar → 달러

## Universal Image Analyzer

Use `nas_universal_image_analyzer.py` for any channel. Do NOT hardcode channel IDs.
- Auto-discovers channels from `canonical_paths.CHANNEL_CANONICAL`.
- State files: `/tmp/nas_channel_<channel_id>_state.json`.
- Invocation: `python3 nas_universal_image_analyzer.py <channel_id> [--limit N] [--dry-run]`.

### Verification Order
1. `--dry-run` to count todo images vs 5435 existing concepts.
2. `--limit 10` and inspect state file for saved/failed reasons.
3. `--limit 100` to validate throughput, model stability, memory.
4. Per-channel full run: `22 -> 23 -> 24`, then remaining channels.
5. Never full-run all 32 channels without prior 10/100 validation.

### Large Channel Caveat (>10K images)
Channels with >10,000 images (e.g., channel 24 with 21,289) exhibit a throughput bottleneck after ~1,000 images processed. Symptoms: process stalls, no progress in logs, `--limit 50` also stalls at todo count without advancing. Root cause: suspected base64 encoding / proxy POST blocking in the image processing pipeline. **Mitigation**: use `--limit N` with N ≤ 500 for large channels; monitor `/tmp/nas_channel_<id>_full.log` for progress every 5 minutes; if stalled, kill and restart with smaller batch. Do NOT assume a channel completed just because its process exited with code 0 — always verify log content.

**2026-09-13 관찰 — 동시 프로세스 리스크**: 100+ 동시 실행 시 자원 경합으로 처리량 저하 가능. `ps aux | grep nas_universal | grep -v grep | wc -l`로 동시 프로세스 수를 확인하고, 100개 이상이면 배치 간격을 두거나 동시 실행 수를 줄여라.

**2026-09-13 관찰 — 실패율 증가**: HTTPStatusError/ReadTimeout/ConnectError 누적 실패율이 ~47%까지 상승. 네트워크 불안정 시 실패 건이 배치당 ~2,350건까지 증가하나, saved 추이가 있으면 계속 진행. `curl -s http://127.0.0.1:18081/health`로 proxy 건강 상태를 주기적(매 10배치)으로 확인.

### Pre-Run Environment Checks (MANDATORY)
Before every batch run, verify ALL of these:

1. **LLM Proxy is running and healthy**: `curl -s http://127.0.0.1:18081/health` must return JSON with `"nvidia": {"healthy": true}` and `"nous": {"healthy": true}`. If dead, restart: `HERMES_HOME=/home/fred9303/.hermes /home/fred9303/.venv/bin/python -m uvicorn llm_proxy:app --host 0.0.0.0 --port 18081 --log-level info`.

2. **`investment_image` task routes to Proxy**: Confirm `TASK_ROUTING_POLICY` in `/home/fred9303/.hermes/libs/core/llm_endpoint.py` contains `"investment_image": "proxy"`. Without this, all image tasks route to Nous which is always cooldown → 100% failure. **Fix if missing**: add `"investment_image": "proxy"` to `TASK_ROUTING_POLICY` dict.

3. **`sys.path` includes BOTH `/home/fred9303/.hermes/libs` AND `/home/fred9303/.hermes/scripts/investment`**: The `nas_universal_image_analyzer.py` must insert both paths to sys.path BEFORE importing `from libs.core.asset_mapper import AssetMapper` and `from canonical_paths import ...`. Without `libs` in path: `ModuleNotFoundError: No module named 'libs'`. Without `scripts/investment`: `ModuleNotFoundError: No module named 'canonical_paths'`.

4. **`nous_model_registry.yaml` symlink exists**: `$HOME/.hermes/config/nous_model_registry.yaml` → `/home/fred9303/.hermes/config/nous_model_registry.yaml`. `$HOME` is profile home (`/home/fred9303/.hermes/profiles/hermes_gpt4_bot/home`), NOT `~`. Without symlink: "Nous 모델 레지스트리 없음" + all cooldown. **Create symlink**: `mkdir -p $HOME/.hermes/config && ln -sf /home/fred9303/.hermes/config/nous_model_registry.yaml $HOME/.hermes/config/nous_model_registry.yaml`.

5. **`prometheus_client` installed in venv**: `/home/fred9303/.venv/bin/pip install prometheus_client`. Without it, llm_proxy.py import fails, service stays dead.

6. **`hermes-investment-core` editable install**: `/home/fred9303/.venv/bin/pip install -e /home/fred9303/.hermes/libs/`. Without this, `libs` package not importable even if sys.path is correct. If `find_spec('libs')` returns None despite sys.path containing the path, reinstall: `pip install -e /home/fred9303/.hermes/libs/ --force-reinstall --no-deps`.

7. **Python 3.14 import quirk**: In Python 3.14, `importlib.util.find_spec('libs')` may return None even when sys.path is correct and `__init__.py` exists. Do NOT use `find_spec` to verify importability. Use direct `import` instead. If `import libs` fails despite sys.path verification, reinstall the editable package: `pip install -e /home/fred9303/.hermes/libs/ --force-reinstall --no-deps`.

8. **`save_to_5435.py` HERMES_HOME resolution**: `BRIDGE_DIR.parent.parent` resolves to `/home/fred9303/.hermes/scripts` NOT `/home/fred9303/.hermes`. Without the fix, `libs.core.db_config` looks for `runtime/config/db5435.env` in the wrong directory → DB_CONFIG missing password → `psycopg2.OperationalError: fe_sendauth: no password supplied`. **Fix**: `save_to_5435.py` must check if `runtime/config/db5435.env` exists at the resolved HERMES_HOME, and fall back to `/home/fred9303/.hermes` if not found.

9. **Direct Proxy Call Pattern**: `analyze_image()` must use **direct `httpx.AsyncClient`** to call the proxy — NOT `libs.core.llm_endpoint.dispatcher.call()`. The `dispatcher.call()` wraps `httpx.AsyncClient` inside `asyncio.new_event_loop()` causing `httpx.ReadTimeout`. Use `proxy_url = os.getenv("LLM_PROXY_URL", "http://127.0.0.1:18081/v1/chat/completions")` and direct POST with 30-second timeout.

2. **`investment_image` task routes to Proxy**: Confirm `TASK_ROUTING_POLICY` in `/home/fred9303/.hermes/libs/core/llm_endpoint.py` contains `"investment_image": "proxy"`. Without this, all image tasks route to Nous which is always cooldown → 100% failure.

3. **`sys.path` includes `/home/fred9303/.hermes/libs`**: The `nas_universal_image_analyzer.py` must have `sys.path.insert(0, os.path.join(HERMES_HOME, "libs"))` BEFORE importing `libs.core.asset_mapper`. Without this, `ModuleNotFoundError: No module named 'libs'`.

4. **`nous_model_registry.yaml` symlink exists**: `$HOME/.hermes/config/nous_model_registry.yaml` → `/home/fred9303/.hermes/config/nous_model_registry.yaml`. Without this, `llm_endpoint.py` warns "Nous 모델 레지스트리 없음" and all Nous models report cooldown.

5. **`prometheus_client` installed in venv**: `/home/fred9303/.venv/bin/pip install prometheus_client`. Without it, llm_proxy.service fails to start.

### Pitfalls
|- Vision models may ignore "JSON only" prompts and prepend explanatory prose (e.g. "Here is the JSON object:"). **Do NOT use naive `raw.find("{")` to `raw.rfind("}")`** — this fails when trailing prose after the JSON closes causes `json.loads` to choke on the entire span. Use the **balanced-brace depth-counter parser** in `extract_structured()`: it walks character by character, tracks brace nesting, and returns the first valid top-level JSON object. This handles "Here is the JSON: {...}" and multiple JSON blocks correctly.
|- Record failure reasons in state file; one bad image must not stop batch.
|- Verify `LLM_PROXY_URL` against running proxy before first batch.
|- `processed_image_analysis` in 5434 is watcher-path only; NAS images go to 5435 `concepts`.
- **`investment_image` task type missing from `TASK_ROUTING_POLICY`**: If `llm_endpoint.py` does not have `"investment_image": "proxy"` in `TASK_ROUTING_POLICY`, all image tasks route to Nous default which is always in cooldown → 100% failure. Fix: add `"investment_image": "proxy"` to `TASK_ROUTING_POLICY`.
- **`sys.path` must include BOTH `libs` AND `scripts/investment`**: `nas_universal_image_analyzer.py` must have `sys.path.insert(0, os.path.join(HERMES_HOME, "libs"))` AND `sys.path.insert(0, os.path.join(HERMES_HOME, "scripts", "investment"))` BEFORE importing `from libs.core.asset_mapper import AssetMapper` and `from canonical_paths import ...`. Without `libs`: `ModuleNotFoundError: No module named 'libs'`. Without `scripts/investment`: `ModuleNotFoundError: No module named 'canonical_paths'`. **Note**: The `libs` path must be inserted as `os.path.join(HERMES_HOME, "libs")` not `HERMES_HOME` itself — the script needs `libs` as a top-level package name.
- **Python 3.14 `find_spec` quirk**: In Python 3.14, `importlib.util.find_spec('libs')` may return `None` even when sys.path is correct and `__init__.py` exists and is readable. Do NOT use `find_spec` to verify importability. Use direct `import` instead. If `import libs` fails despite sys.path verification, reinstall the editable package: `pip install -e /home/fred9303/.hermes/libs/ --force-reinstall --no-deps`.
|- **`hermes-investment-core` editable install**: `/home/fred9303/.venv/bin/pip install -e /home/fred9303/.hermes/libs/` must be run. The `.pth` file alone may not work correctly in all Python 3.14 environments. Reinstall if `import libs` fails.
|- **Index-based channel lookup is fragile**: `process_channel()` must NOT use `list_channels()[int(channel_id) - 1]` to find a channel. Channel IDs are strings (`"22"`, `"23"`, `"24"`) but are **not** 1-indexed positions in `list_channels()`. If IDs are non-contiguous or reordered, index-based lookup silently selects the **wrong channel**. **Fix**: iterate `list_channels()` and match `ch["id"] == channel_id`.

## 5435 저장 정책

- `concepts.quality.source` 정원: `original_nas`, `youtube`, `ocr`, `manual`, `news`
- 이미지 파이프라인 저장 시 concept/object/relation 모두 `original_nas` 사용
- `relations.status` 정원: `candidate`, `active`, `deprecated`, `rejected`
- 비전 분석 등급이 `정보 부족`이면 relation status는 `candidate`, 그 외는 `active`

## 프록시/환경 검증

- `LLM_PROXY_URL` 하드코딩 값은 systemd 서비스 포트와 반드시 일치해야 함
- `nas_investment_image_pipeline.py`, `investment_replay.py` 기본값은 `18081`
- 배치 실행 전 실제 프록시 `/health` 또는 `/v1/models`로 연결 확인
- `hermes-llm-proxy.service` dead 상태면 image pipeline 전체 실패로 이어짐
- **Proxy startup**: `HERMES_HOME=/home/fred9303/.hermes /home/fred9303/.venv/bin/python -m uvicorn llm_proxy:app --host 0.0.0.0 --port 18081 --log-level info`

### 2026-09-07: JSON 파서 개선 및 채널 24 처리

**진행 상황**: 채널 22, 23 재처리 + 채널 24 초기 처리

**발견된 문제 및 해결**:
1. `extract_structured()`의 `raw.find("{")` → `raw.rfind("}")` 방식이 LLM 서두 문구("Here is the JSON: ...")를 처리하지 못함 → 184+170건의 failed 원인
   - **교정**: balanced-brace depth-counter parser로 교체 — 문자 단위로 이동하며 중괄호 깊이 추적, 가장 먼저 완성된 유효한 JSON 객체 반환
   - **검증**: 재처리 후 채널 22에서 184→77 failed, 채널 23에서 170→124 failed로 감소 (재처리 중 프록시 오류로 일부 추가 실패 발생)

**2026-09-07 처리 결과**:
- 채널 22 (차분남 개인매매, 1,016 images): **941개 saved** (재처리 후)
- 채넄 23 (관점 공유방, 1,020 images): **920개 saved** (재처리 후)
- 채널 24 (차트분석하는남자, 21,289 images): **925개 saved** (590장 처리 완료, 잔여 20,699장 미처리)
- **`prometheus_client` must be installed**: `pip install prometheus_client` — llm_proxy.py import fails without it, service stays dead.
- **`nous_model_registry.yaml` symlink**: `$HOME/.hermes/config/nous_model_registry.yaml` → `/home/fred9303/.hermes/config/nous_model_registry.yaml`. `$HOME` is profile home, not `~`. Without symlink: "Nous 모델 레지스트리 없음" + all cooldown.

## 2026-09-13 채널 24 배치 처리 (배치 35~101+)

- `--limit 500` 배치 분할, 70+ 배치 진행 중
- 실패 원인: `HTTPStatusError` 압도적 다수 (~47% 실패율), `ReadTimeout`/`ConnectError` 소수
- 처리량: ~6,600장 이상 (saved≈4,240, failed≈2,360)
- **동시 프로세스 100~130개** 실행 중 — 자원 경합 가능성
- **사용자 빈 응답 불만**: 도구 호출 후 빈 응답을 반복했다는 피드백이 있음. 반드시 매 호출 후 결과+다음행동을 보고
- 배치 시작/완료/에러 시에만 보고, 폴링 상태는 보고하지 않음
- 완료 신호: exit code 0 + `[24] DONE: saved=X failed=Y` 출력 + state 파일 age 멈춤

### 상태 파일 주의
- `/tmp/nas_channel_24_state.json`의 saved/failed 카운트가 재읽을 때마다 변동 — 동시 처리 중이므로 정상
- age(초) 증가 + total 증가 추이로 진행 확인, 절대 카운트 차이로 "진행 안 됨" 판단 금지
- 완료 신호: exit code 0 + `[24] DONE: saved=X failed=Y` 출력 + state 파일 age 멈춤

### 사용자 커뮤니케이션 규칙
- 사용자가 "진행" = 계속 자동 실행, 상태 질문 금지
- **도구 호출 후 절대 빈 응답 금지** — 매 툴 호출 후 반드시 결과+다음행동을 한 줄로 보고. 사용자가 "빈 응답"이라고 지적하면 즉시 수정
- 배치 시작/완료/에러 시에만 보고, 폴링 상태는 보고하지 않음
- 실패율 ~47%일 경우에도 배치를 계속 진행하되, 매 배치 완료 후 saved/failed 추이를 보고
- **폴링 루프 금지**: state 파일+process poll을 같은 턴에 반복 호출 금지. 한 번 폴링 후 결과 보고, 다음 배치 시작 전까지 대기. 매 턴 빈 응답 금지.
- **완료 신호**: exit code 0 + `[24] DONE: saved=X failed=Y` 출력 + state 파일 age 정지. 세 가지 모두 확인 전 완료 선언 금지.

## 파이프라인 안정성

- `resolve_image_path()` 호출 전 `msg.get('image_path')` None 가드 필수
- `report_results()`는 results 키 `status` 사용, `상태`/`saved` 키 불일치로 KeyError 발생 가능
- `processed` key 누락 시 빈 카운트로 보고되지 않도록 주의

## 참고

- references/nas-telegram-image-analysis-debug.md
- references/asset-date-normalization.md
- references/5435-relation-constraints.md
- references/failed-run-debug-20260906.md
- references/pre-run-checklist.md (매 실행 전 필수 체크리스트)
- references/empty-response-lesson.md (2026-09-13: 도구 호출 후 빈 응답 금지 규칙)
- references/concurrency-cooldown-pattern.md (2026-09-13: 동시 프로세스 수와 실패율 관계)
- references/pre-run-checklist.md

## Session Debug Notes

### 2026-09-06: 차분남 3채널 파이프라인 실행

**진행 상황**: 채널 22(개인매매, 1016 images), 23(관점 공유방, 1020 images), 24(차트분석하는남자, 21289 images).
- `--limit 10` 파일럿: 채널 22, 23 모두 10/10 saved
- 전체 실행 중: 채널 22 1016장 저장 완료 (Proxy 직접 호출 패턴으로 전환 후)

**발견된 문제 및 해결**:
1. `investment_image` task type이 `TASK_ROUTING_POLICY`에 없었음 → 모든 이미지 요청이 Nous로 라우팅 → 100% cooldown 실패. 해결: `"investment_image": "proxy"` 추가 (`llm_endpoint.py`).
2. `sys.path`에 `libs`와 `scripts/investment` 둘 다 필요. `libs`만 있으면 `canonical_paths` 못 찾음. 해결: 두 경로 모두 `sys.path.insert`으로 명시적 추가 (`nas_universal_image_analyzer.py`).
3. `nous_model_registry.yaml` symlink 누락으로 Nous cooldown 발생. 해결: `$HOME/.hermes/config/nous_model_registry.yaml` → `/home/fred9303/.hermes/config/nous_model_registry.yaml` 심볼릭 링크 생성. `$HOME`은 프로필 홈(`/home/fred9303/.hermes/profiles/hermes_gpt4_bot/home`)이지 `~`이 아님.
4. `prometheus_client` 미설치로 llm_proxy 시작 실패. 해결: `/home/fred9303/.venv/bin/pip install prometheus_client`.
5. `llm_proxy.py`의 `providers.yaml` 경로가 `$HOME` 기준으로 잘못됨. 해결: `HERMES_HOME=/home/fred9303/.hermes` 환경변수 설정 후 실행.
6. `Proxy Call Failed` — `dispatcher.call()`이 `asyncio.new_event_loop()` + `httpx.AsyncClient(timeout=120.0)` 조합에서 `httpx.ReadTimeout` 발생. 해결: `analyze_image()`에서 `dispatcher.call()` 대신 직접 `httpx.AsyncClient`로 프록시에 POST 호출 (30초 timeout).
7. `hermes-investment-core` editable install 미작동 — `.pth` 파일이 Python 3.14에서 `find_spec('libs')`를 `None` 반환하게 함. 해결: `pip install -e /home/fred9303/.hermes/libs/ --force-reinstall --no-deps`.

**데이터 규모**:
- 채널 22: 1,016 images
- 채널 23: 1,020 images
- 채널 24: 21,289 images
- 전체: ~23,325 images
- 5435에 이미 저장된 차분남 관련 컨셉: 12,883

**Direct Proxy Call Pattern** (중요): `nas_universal_image_analyzer.py`의 `analyze_image()`는 `libs.core.llm_endpoint.dispatcher`를 사용하지 않고 직접 `httpx.AsyncClient`로 프록시에 POST 합니다:
```python
proxy_url = os.getenv("LLM_PROXY_URL", "http://127.0.0.1:18081/v1/chat/completions")
async with httpx.AsyncClient(timeout=30.0) as client:
    resp = await client.post(proxy_url, json=payload, timeout=30.0)
    resp.raise_for_status()
    return resp.json()
```
`dispatcher.call()`은 asyncio 이벤트 루프 충돌로 `httpx.ReadTimeout` 발생.

**Proxy startup**: `HERMES_HOME=/home/fred9303/.hermes /home/fred9303/.venv/bin/python -m uvicorn llm_proxy:app --host 0.0.0.0 --port 18081 --log-level info`

### 2026-09-07: JSON 파서 개선 및 채널 24 처리

**진행 상황**: 채널 22, 23 재처리 + 채널 24 초기 처리

**발견된 문제 및 해결**:
1. `extract_structured()`의 `raw.find("{")` → `raw.rfind("}")` 방식이 LLM 서두 문구("Here is the JSON: ...")를 처리하지 못함 → 184+170건의 failed 원인
   - **교정**: balanced-brace depth-counter parser로 교체 — 문자 단위로 이동하며 중괄호 깊이 추적, 가장 먼저 완성된 유효한 JSON 객체 반환
   - **검증**: 재처리 후 채널 22에서 184→77 failed, 채널 23에서 170→124 failed로 감소 (재처리 중 프록시 오류로 일부 추가 실패 발생)

**2026-09-07 처리 결과**:
- 채널 22 (차분남 개인매매, 1,016 images): **941개 saved** (재처리 후)
- 채널 23 (관점 공유방, 1,020 images): **920개 saved** (재처리 후)
- 채널 24 (차트분석하는남자, 21,289 images): **925개 saved** (590장 처리 완료, 잔여 20,699장 미처리)
- 연관 스킬 로드: `skill_view(name='pdf-study-knowledge-pipeline')`

### 2026-09-12: 채널 24 재처리 (배치 2)
- `--limit 500`으로 재실행. 프로세스 재시작 반복 (exit code 0 후 다시 실행)
- 처리 속도 극히 저하: ~5,035장 / 37분 ≈ 136장/시간
- 실패 누적 증가: 1,558 → 1,581 (프록시 네트워크 타임아웃)
- Saved 증가: 3,376 → 3,454 (78장 새 저장)
- **병목 패턴 지속**: 기존 `~1,000장 이후 정지`와 동일 증상, 속도 저하만 다를 뿐 본질적 병목 미해소
- **모니터링**: `/tmp/nas_channel_24_state.json` 폴링 + `process poll` 병행

### 2026-09-13: 채널 24 대규모 배치 처리 (배치 73~116+)
- `--limit 500` 배치 분할, 70+ 배치 진행 중
- 실패 원인: `HTTPStatusError` 압도적 다수 (~47% 실패율), `ReadTimeout`/`ConnectError` 소수
- 처리량: ~6,600장 이상 (saved≈4,240, failed≈2,360)
- **동시 프로세스 100~150개** 실행 중 — 자원 경합 가능성
- **사용자 피드백**: 도구 호출 후 빈 응답을 반복했다는 불만 발생. 반드시 매 호출 후 결과+다음행동을 보고
- 배치 시작/완료/에러 시에만 보고, 폴링 상태는 보고하지 않음
- 완료 신호: exit code 0 + `[24] DONE: saved=X failed=Y` 출력 + state 파일 age 멈춤

### 2026-09-13: 폴링 루프 금지 규칙
- state 파일+process poll을 같은 턴에 반복 호출하면 빈 응답 발생
- **폴링 루프 금지**: 한 번 폴링 후 결과 보고, 다음 배치 시작 전까지 대기
- 매 턴 빈 응답 금지 — 사용자 "빈 응답" 불만의 직접 원인
- 완료 신호 3조건: exit code 0 + DONE 출력 + state age 정지

### 2026-09-13: 폴링 루프 금지 규칙
- state 파일+process poll을 같은 턴에 반복 호출하면 빈 응답 발생
- **폴링 루프 금지**: 한 번 폴링 후 결과 보고, 다음 배치 시작 전까지 대기
- 매 턴 빈 응답 금지 — 사용자 "빈 응답" 불만의 직접 원인
- 완료 신호 3조건: exit code 0 + DONE 출력 + state age 정지
