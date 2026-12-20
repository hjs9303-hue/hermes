# LLM lane·prompt projection 구조 개선 기록

- 조사일: 2026-09-11 KST
- 범위: `scripts/llm_proxy.py`, `config/routing_preference.yaml`, `hermes-agent/agent/system_prompt.py`, `hermes-agent/agent/prompt_builder.py`
- 변경 원칙: 모델 선택과 provider 정책은 변경하지 않고, admission·context budget만 격리한다.

## 영향도

| 영향 대상 | 기존 위험 | 변경 후 경계 |
|---|---|---|
| interactive·urgent | 일반 요청 계열 | interactive 자원 풀 160,000 |
| background·bulk | 백그라운드 요청 계열 | background 자원 풀 60,000 |
| stable prompt | 스킬 index가 안정 prompt를 압박 | runtime 기본 8,000자 projection |

## 5WHY

1. 왜 429가 반복됐나? 큰 요청이 같은 key pool과 재시도 예산을 공유했다.
2. 왜 공유됐나? proxy admission이 interactive/background 두 종류만 표현했다.
3. 왜 두 종류뿐이었나? workload 분류가 라우팅 정책에만 있고 admission 계약에는 없었다.
4. 왜 prompt trim이 반복됐나? 스킬·규칙·도구 지침이 안정 prompt에 누적된 후 마지막에 일괄 축약됐다.
5. 근본 원인은 무엇인가? 요청 용량과 문맥 용량이 실제 자원 경계와 다르게 세분화되어 있었다.

## 맥킨지 메타루프

1. 문제 정의: 사용자 대화의 안정성을 background·bulk 작업이 소모한다.
2. 사실 수집: 7만~11만 token 요청, Nous 429 3회 재시도, prompt trim 로그를 확인했다.
3. 이슈 트리: provider rate limit, admission lane, prompt projection, retry budget으로 분리했다.
4. 가설 검증: 모델 변경 없이 lane과 context budget만 바꾸는 최소 개입을 선택했다.
5. 실행: 기존 urgent·bulk 이름은 호환 alias로 유지하고 proxy 자원 풀은 interactive·background 2개로 단순화했다. runtime skill projection은 8,000자로 제한했다.
6. 검증: 기존 2-lane API 호환 테스트와 신규 urgent/bulk budget 테스트를 함께 실행한다.
7. 학습 반영: lane·token·provider·policy version을 event ledger에서 장기 추적한다.

## 5년 유지 규칙

- lane 이름은 workload 계약에서만 추가한다.
- lane별 budget 변경은 config snapshot과 전후 projection을 남긴다.
- prompt projection은 skill 원문을 삭제하지 않고 `skill_view` 접근성을 유지한다.
- provider/model 변경과 admission 변경을 같은 배포에서 수행하지 않는다.
- budget 초과는 retry가 아니라 rejection으로 기록한다.

## 구현·검증 상태

- proxy admission: interactive·background 2개 canonical lane; urgent·bulk는 기존 호출 호환 alias
- lane 회귀: 23 passed
- skill root·snapshot·runtime registry: deployment root 기준으로 통합
- disabled skill 정책: stale cache를 우회하고 최종 projection에서 fail-closed 필터
- runtime verify: PASS, exit 0
- architecture gate: PASS, rejected event 0
- controlled canary: `hermes-llm-proxy.service` 재기동 후 health/model catalog/runtime verify 통과
- live admission canary: 외부 provider를 호출하지 않는 32,508-token bulk 요청이 HTTP 413으로 차단되고 event ledger에 `lane=bulk`, `status_code=413` 기록
- prompt regression: 전체 `test_prompt_builder.py` 57 passed; optional-import reload 뒤 stale module 전역을 참조하던 결함을 active package binding 해석으로 수정
- 현재 구조 리스크: proxy graceful shutdown이 background task drain을 기다려 재기동에 약 90초 소요. 서비스는 정상 복귀했지만 bounded drain/cancellation 계약은 다음 P1 개선 항목으로 남김
- 안정성 조정: 대기열 상한 100→20, 대기 시간 30초→15초로 낮춰 오래된 작업이 새 작업을 막지 않게 함
- 라우팅 이름: `interactive`는 일반대화, `batch`는 대량작업의 표준 이름으로 지정. `urgent`·`background`·`bulk`는 기존 호출 호환 별칭
- 대량작업 경로: Proxy primary → Nous single secondary fallback. Proxy 성공 시 Nous를 호출하지 않으며, 양쪽 실패 시 순환 재시도하지 않음
- 재시작 안정화: 종료 시작 후 신규 요청을 거부하고 진행 중 요청은 20초까지만 기다린 뒤 중단 사실을 기록
- 모델 장애 격리: 429·시간초과·5xx·응답검증 실패 시 해당 모델만 60초 격리하고, 만료 후 단일 복구 시험 성공 때만 즉시 정상화. 다른 모델과 제공자 전체는 계속 사용
- 회로차단기 상태: 모델별 실패 횟수·마지막 오류·격리 만료·복구 시험을 메모리 상태와 변경 원장에 기록하며, `/metrics`에서 격리 여부를 확인
