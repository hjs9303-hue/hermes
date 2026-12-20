# 장애 영향도·5WHY·메타루프 개선 기록

- 조사일: 2026-09-11 KST
- 범위: Hermes gateway, LLM proxy, 모델 라우팅, 도구 실행 경로, 장기 유지보수 구조
- 원칙: 관측 사실과 추정을 분리하고, 자동화는 재발 방지에 필요한 최소 범위만 적용한다.

## 결론

이번 조사에서 즉시 고친 것은 NVIDIA 모델 식별 로그의 혼선과 중복 프록시 서비스의 런타임 충돌이다. 라우팅 대상은 바꾸지 않았고, Nous 기본·NVIDIA 보조 정책도 바꾸지 않았다. 프록시 테스트와 실제 요청까지 통과했다.

다음 우선순위는 두 가지다.

1. 워커 재시작 루프의 최초 예외를 보존하는 실패 증거 수집
2. `Path.home()` 기반 도구 경로 드리프트를 런타임 사전 점검으로 차단

현재 경로 오류는 이번 게이트웨이 재기동 이후 재발 증거가 없어 코드 변경을 보류했다. 증거 없이 경로·자동복구를 바꾸면 5년 유지보수성이 더 나빠질 수 있다.

추가로 확인한 중복 서비스는 `/etc/systemd/system/hermes-llm-proxy.service`와 사용자 서비스가 같은 `18081` 포트를 사용하던 문제였다. 시스템 서비스는 정상 사용자 서비스가 이미 포트를 사용 중인데도 재시작을 반복했고, 비대화형 관리자 권한으로 시스템 서비스만 정지했다. 사용자 서비스와 게이트웨이는 유지했다.

## 영향도 조사

최근 30일 게이트웨이 로그의 발생량이다. 로그 줄 수이며, 고유 장애 건수와 동일하지 않다.

| 우선순위 | 장애 유형 | 관측량 | 영향 | 현재 판단 |
|---|---|---:|---|---|
| P0 | 워커 재시작 루프·재시작 제한 | 58,179 관련 줄 | 봇 응답 중단, 자동복구도 반복 실패 | 최초 예외 미확정 |
| P1 | Nous 429 | 579 | 기본 모델 응답 지연·실패, 재시도 비용 증가 | rate limit은 확정 |
| P1 | Telegram 네트워크 fallback | 88 | 송수신 지연·일시 실패 | 외부 네트워크 영향 가능 |
| P1 | 모델 설정 드리프트 감지 | 51 | 예약 작업 일부 건너뜀 | 과거 임시 모델 변경 영향 포함 |
| P1 | Nous 5xx | 18 | 기본 모델 실패 후 보조 경로 필요 | 공급자 장애 가능 |
| P2 | 스킬·도구 누락 | 14 | 특정 자동화만 실패 | 호출명·경로 정합성 문제 |
| P2 | 빈 모델 응답 | 6 | 재처리 또는 사용자 재요청 | 별도 원인 분리 필요 |
| P2 | Telegram 409 | 4 | 중복 polling 충돌 | 단일 실행 보장 필요 |

재기동 시각 `2026-09-10 22:30:31` 이후에는 워커 재시작 루프가 0건이었다. 같은 구간에서 프롬프트 예산 초과 경고 26건, Nous 429 11건, fallback 11건, 스트리밍 오류 7건이 관측됐다.

## 5WHY

### A. 워커 재시작 루프

1. 왜 문제가 됐나? 워커가 종료되어 봇 처리가 중단됐다.
2. 왜 복구되지 않았나? supervisor가 반복 재시작했지만 재시작 제한에 도달했다.
3. 왜 반복됐나? 최초 실패 원인보다 재시작 동작이 먼저 반복됐다.
4. 왜 원인을 좁히지 못했나? 과거 로그에 `worker exited code 1`, `reconciling dead worker`는 있으나 최초 traceback이 보존되지 않았다.
5. 근본 원인은 무엇인가? 애플리케이션 예외 자체는 미확정이다. 확정된 구조적 원인은 최초 실패 증거 보존과 루프 차단이 부족했다는 점이다.

개선: 최초 예외를 별도 artifact로 저장하고, 동일 worker의 연속 실패를 한 건의 장애로 묶어 알린다. 원인이 확정되기 전에는 자동 패치하지 않는다.

### B. Nous 429

1. 왜 응답이 실패했나? Nous가 429를 반환했다.
2. 왜 429가 반복됐나? 인증키 rate limit 또는 upstream 모델 용량 제한이었다.
3. 왜 재시도 비용이 커졌나? 같은 모델·공급자에 재시도하고, 일부 백그라운드 요청은 약 82,734 토큰까지 커졌다.
4. 왜 요청이 커졌나? 안정 프롬프트·스킬·세션 문맥의 예산과 작업별 상한이 분리되어 운영되지 않았다.
5. 구조적 원인은 무엇인가? 공급자 제한을 감지하는 것과 요청 예산을 격리하는 것이 하나의 운영 계약으로 묶이지 않았다.

개선 방향: 모델을 임의 변경하지 않고, Nous 429를 키·모델·작업 유형별로 기록한다. 이후 interactive 예약 슬롯, 백그라운드 토큰 상한, cooldown 효과를 측정한 뒤 최소 변경한다.

### C. 도구 경로 드리프트

1. 왜 도구가 실패했나? `triage_gate.py`, `roi_calculator.py`를 찾지 못했다.
2. 왜 못 찾았나? 실행 경로가 `/home/fred9303/.hermes/home/.hermes/...`처럼 중복됐다.
3. 왜 중복됐나? 실행 환경의 `HOME`과 Hermes 정본 경로 해석이 달라졌다.
4. 왜 사전에 잡히지 않았나? 도구 호출 전에 정본 경로와 파일 실존을 검사하는 공통 preflight가 없었다.
5. 구조적 원인은 무엇인가? 경로를 문자열 관습에 맡기고, 런타임에서 `HERMES_HOME`·profile·실행 파일을 하나의 계약으로 검증하지 않았다.

현재 상태: 이번 게이트웨이 재기동 이후 동일 오류는 관측되지 않았다. 따라서 즉시 코드 교체는 보류하고, 다음 개선에서 read-only preflight부터 추가한다.

### D. NVIDIA 모델 로그의 `nvidia/nvidia` 혼선

1. 왜 장애 분석이 어려웠나? 로그에 `nvidia/nvidia/...`처럼 보이는 모델명이 나타났다.
2. 왜 그렇게 보였나? provider 이름과 이미 provider namespace가 포함된 모델 ID를 단순 연결했다.
3. 왜 단순 연결했나? 후보 모델 표시 형식이 한 곳에서 정규화되지 않았다.
4. 왜 테스트가 못 잡았나? 실제 요청 모델과 진단 표시 모델을 분리해 검증하지 않았다.
5. 근본 원인은 무엇인가? 후보 식별자에 대한 진단 표시 계약이 없었다.

개선 완료: `_candidate_label()`을 추가해 `provider=nvidia model=nvidia/...` 형식으로 표시한다. 실제 라우팅·모델 선택은 변경하지 않았다.

### E. 프록시 중복 실행

1. 왜 오류가 많아 보였나? 정상 사용자 프록시와 별개로 시스템 프록시가 같은 포트에 바인딩을 시도했다.
2. 왜 바인딩에 실패했나? 정상 프로세스 PID 1989663이 `18081`을 이미 점유하고 있었다.
3. 왜 계속 반복됐나? 시스템 unit의 `Restart=always`가 `address already in use`를 재시작 대상으로 취급했다.
4. 왜 사전에 몰랐나? system scope와 user scope에 같은 서비스명이 존재하고, 포트 소유자 검사가 없었다.
5. 구조적 원인은 무엇인가? 단일 실행 소유권이 정의되지 않은 이중 서비스 등록이다.

개선 완료: 시스템 scope의 중복 서비스만 정지했다. 사용자 scope의 정본 서비스는 유지했다. 단위 서비스 이름과 포트 소유권을 다음 운영 표준에 추가해야 한다.

## 맥킨지 메타루프 적용

| 단계 | 이번 적용 |
|---|---|
| 문제 정의 | 빈번한 장애가 복구보다 진단 혼선·재시도 비용을 키우는 문제로 정의 |
| 사실 수집 | 30일 로그, 재기동 이후 로그, 서비스 상태, 실제 proxy 응답을 분리 수집 |
| 이슈 트리 | 워커·공급자·경로·관측성으로 분해 |
| 우선순위 | 영향도 × 반복성 × 안전한 수정 가능성을 기준으로 결정 |
| 가설 검증 | 5WHY마다 확정·미확정 사실을 분리 |
| 최소 개선 | 모델 정책 변경 없이 진단 라벨과 회귀 테스트만 먼저 적용 |
| 런타임 검증 | py_compile, pytest, proxy health, model catalog, 실제 chat probe 수행 |
| 제도화 | 본 문서, 장애 복구 표준, 회귀 테스트에 결과 반영 |

## 적용한 변경

- `scripts/llm_proxy.py`: 후보 모델 진단 라벨을 정규화
- `tests/reliability/test_llm_proxy.py`: provider-qualified 모델의 중복 표시 회귀 테스트 추가
- `scripts/runtime_ownership_preflight.py`: 서비스 scope·포트·`HERMES_HOME`·필수 도구를 읽기 전용 점검
- `system-maintenance-incident-first-failure-capture`: 반복 재시작 전 최초 오류·상태·signature 보존
- 실제 수집 artifact: `runtime/incidents/first-failure-hermes-gateway.service-20260910T154439Z.json`
- 실행 증거 색인: `runtime/incidents/INDEX.json`
- 중복 `/etc/systemd/system/hermes-llm-proxy.service`: 정상 사용자 서비스와 충돌하므로 정지
- 모델 라우팅: 변경하지 않음
- 자동 복구: 변경하지 않음
- 백업·공부자료: 범위에서 제외하고 운영자료만 다룸

## 런타임 검증 결과

- `python3 -m py_compile scripts/llm_proxy.py`: 통과
- `pytest -q tests/reliability/test_llm_proxy.py`: 6 passed
- `hermes-llm-proxy.service`: active
- proxy `/health`: NVIDIA enabled, 10 keys, healthy, cooldown 0, queue depth 0
- proxy `/v1/models`: 6개 모델 카탈로그 응답
- 실제 chat probe: `google/gemma-4-31b-it` 요청에 HTTP 200, 응답 `정상`
- 신규 proxy 로그: `provider=nvidia model=...` 형식, `nvidia/nvidia` 없음
- `hermes-gateway.service`: active
- system scope `hermes-llm-proxy.service`: stopped; 재시작 루프 중단
- user scope `hermes-llm-proxy.service`: active; `18081` 단일 소유
- user scope `hermes-gateway.service`: active
- 게이트웨이 재기동 이후 worker restart loop: 0건
- runtime ownership preflight: `PASS`, 실패 0·경고 0·통과 8
- first-failure capture: `first_failure_found`, 최초 심각 신호는 Nous 429와 약 82,734토큰 요청

## 5년 유지보수 규칙

1. 모델명·공급자·키 정책을 한 번에 바꾸지 않는다.
2. 장애 원인이 미확정이면 자동 패치하지 않고 최초 실패 증거부터 남긴다.
3. active 상태를 성공으로 간주하지 않고 실제 요청 probe를 통과시킨다.
4. 모든 자동화는 preflight, timeout, cooldown, 재시도 상한, 결과 기록을 가진다.
5. 문서보다 실제 실행 경로와 테스트를 정본으로 삼는다.
6. 개선은 한 번에 하나의 원인만 건드리고, 변경 전후 지표를 비교한다.

## 다음 한 단계

`scripts/runtime_ownership_preflight.py`를 추가했다. system scope와 user scope의 서비스·포트 소유권, `HERMES_HOME`, 필수 도구 파일을 읽기 전용으로 검사한다. 경로 오류가 재발할 때만 실행 경로를 수정한다.
