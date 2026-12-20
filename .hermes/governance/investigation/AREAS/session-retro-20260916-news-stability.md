# 세션 회고 — 뉴스 큐 안정성 우선 운영 검증

## 범위

뉴스 소비기·LLM 프록시·상태 명령·JSON 추출 복구·세션 종료 검증을 문서가 아닌 실제 런타임 기준으로 재점검했다.

## 확인된 원인과 교정

- 멀티워커 claim에 `FOR UPDATE SKIP LOCKED`가 없어 중복 처리와 상태 전이가 발생했다. 원자 claim으로 교정했다.
- `FAILED_FINAL`을 일반 실패처럼 전이해 재처리 충돌이 났다. 종결 상태를 보존하도록 교정했다.
- terminal 처리 시각이 기록되지 않아 ETA가 부정확했다. `completed_at` 기록을 연결했다.
- LLM 응답의 fence·trailing comma 때문에 불필요한 실패가 발생했다. 의미를 만들지 않는 문법 한정 복구와 회귀 테스트를 추가했다.
- 6워커 증설은 처리량은 올렸지만 프록시 포화와 503을 키웠다. 기본 4워커·CPU 200%·프록시 포화 시 자동 감축으로 안정성 우선 정책을 확정했다.
- 운영 스크립트의 자동 감축 계산이 설정된 워커 수를 읽기 전에 환경변수를 export하지 않는 결함을 발견하고 교정했다.

## 실제 검증

- 핵심 서비스·프록시·뉴스 소비기·타이머 active 확인.
- 프록시 health: NVIDIA 키 10개 등록, in-flight 6, cooldown 5, queue depth 0.
- 상태 명령: 큐 13,631 pending, 1,244 retry, 7 processing; 최근 처리량 940/시간, 최근 실패율 3.2%; 운영 판정 WARNING.
- 세션 종료 점검: 코드/연결 12/12, 런타임 15/15 PASS. 이는 큐 SLA까지 PASS라는 뜻이 아니다.
- 회귀 테스트 5건 PASS, Python 문법 및 셸 문법 PASS.

## 5년 유지성 판단

SSOT·원자 claim·레인 분리·프록시 health·운영 판정 분리는 유지 가능한 기반이다. 다만 큐 backlog와 키별 cooldown을 영구 지표로 축적하고, 다중 소비기 DB 통합 테스트와 Telegram 실응답 probe를 추가해야 장기 운영 PASS로 승격할 수 있다.

## 재발 방지 규칙

문서·단위 테스트·서비스 active만으로 완료 선언하지 않는다. 큐 처리량, 실패율, backlog ETA, 프록시 포화, 최근 Telegram 응답을 함께 확인하고 WARNING이면 미완료로 기록한다.

## 세션 후속 원점 회고 — 2026-09-16

### 잘못된 판단과 누락

- `getMe` fallback을 inbound 증거처럼 사용할 위험이 있었다. 실제 canonical gateway log에는 inbound와 response가 이미 있었지만 probe가 잘못된 경로를 읽었다.
- 최신 inbound가 아직 처리 중인 순간을 전체 Telegram FAIL로 판정했다.
- 프록시·뉴스 워커 설정을 교정했지만 runtime manifest 갱신이 자동 연결되지 않아 Doctor가 stale로 남았다.
- 구조 검증 allowlist가 실제 사용 중인 chabun·투자 현장 스킬 3개를 누락해 false failure를 만들었다.

### 최소 교정

- `scripts/telegram_probe.py`를 Telegram 증거 판정 SSOT로 만들고 기존 shell/Python 진입점은 호환 wrapper로 축소했다.
- 최근 inbound 중 response까지 완료된 항목을 찾도록 판정해 처리 중 메시지 오탐을 제거했다.
- `scripts/telegram_health_check.py`가 wrapper subprocess가 아닌 probe SSOT를 직접 호출하도록 연결했다.
- runtime manifest를 실제 실행 후 갱신하고, 5년 구조 allowlist에 실재하는 스킬 카테고리를 반영했다.

### 실측 결과

- Telegram probe `inbound_and_response` PASS
- health check PASS
- runtime verify PASS
- runtime contract PASS
- 세션 종료 점검 A 12/12, B 15/15 PASS
- 관련 회귀 테스트 12 passed
- failed systemd unit 0개

### 5년 유지성 판정

증거 판정 SSOT와 wrapper 호환 구조는 유지 가능하다. 다만 runtime manifest 생성과 조사 지도 동기화가 수동 단계로 남아 있어, 다음 보강은 두 산출물을 session cleanup의 단일 종료 gate에 직접 연결하는 것이다.
