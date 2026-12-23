# Preflight False Positive 2026-08-06

## 개요
2026-08-06 P0-2 Secret Migration 중 preflight 검증에서 env contract false positive가 발생했다. unit file의 `Environment=` 라인만 보고 판단했으나, 실제 runtime env는 `EnvironmentFile=` + inline + systemd 주입이 합쳐진 결과였다.

## 영향을 받은 서비스

### hermes-llm-proxy.service
- unit file `Environment=` 라인: OPENROUTER_API_KEY / NVIDIA_API_KEY 없음
- actual runtime env: `HERMES_OPENROUTER_KEYS`, `HERMES_NVIDIA_KEYS` 존재
- 판정: false positive → migration 제외, 실제 service는 정상 실행 중

### hermes-telegram-dispatcher.service
- unit file `Environment=` 라인: TELEGRAM_BOT_TOKEN, OPENROUTER_API_KEY, NVIDIA_API_KEY 없음
- actual runtime env: `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `OPENROUTER_API_KEY`, `NVIDIA_API_KEY` 존재
- 판정: false positive → migration 제외, 실제 service는 정상 실행 중

## 실제 문제 서비스

### hermes-watcher.service
- unit file + `.env` 모두에서 `TG_API_ID` / `TELEGRAM_API_ID` 없음
- 코드: `TG_API_ID = int(os.getenv('TG_API_ID') or os.getenv('TELEGRAM_API_ID'))`
- 결과: `TypeError` → restart loop
- 판정: 실제 결함 → INC-20260806-watcher-missing-env 생성

## 교훈

1. env contract 검증은 unit file 기준이 아니라 `/proc/<pid>/environ` 기준으로 실제 runtime env를 확인해야 한다.
2. Secret Migration 전에 항상 preflight를 통과시킨다.
3. 연속으로 2개 이상 migration 대상이 fail하면 즉시 중단하고 서비스 계약 조사로 전환한다.

## 참고
- INC-20260806-watcher-missing-env.yaml
- INC-20260806-llm-proxy-import.yaml
- INC-20260806-gateway-missing.yaml
- runtime_service_contract_inventory.yaml
