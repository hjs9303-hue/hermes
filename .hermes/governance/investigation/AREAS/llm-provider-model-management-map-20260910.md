# LLM 제공자·모델 관리 지도

기준일: 2026-09-10
상태: 운영 관리 지도
범위: Hermes 대화 모델, Nous 직접 호출, NVIDIA 보조 프록시, 프로필·canonical·크론 설정

## 1. 운영 원칙

Hermes의 기본 방향은 다음과 같다.

```text
일반/대화 작업
    → Nous 직접 호출
    → Nous 후보 모델 중 검증된 모델 선택
    → Nous 장애·권한·한도 초과 시 NVIDIA 보조

대량·OCR·뉴스·이미지 작업
    → NVIDIA 프록시
```

- 제공자 기본값과 모델 기본값은 다른 결정이다.
- Nous를 기본 제공자로 유지한다고 특정 Nous 모델 하나를 영구 고정하지 않는다.
- `stepfun/step-3.7-flash:free`는 후보 모델이다. 현재 문서·실측만으로 기본 모델로 승격하지 않는다.
- NVIDIA 프록시는 Nous를 흉내 내는 경로가 아니라 독립적인 보조 경로다.
- 설정 파일, 카탈로그, 로그, 실제 HTTP 응답이 다르면 실제 실행 로그와 HTTP 결과를 우선한다.

## 2. 실제 실행 경로

```text
Telegram
  → hermes-gateway.service
  → hermes_cli.main --profile <profile> gateway run
  → 프로필 설정과 gateway canonical 설정 병합
  → Nous 직접 API
       ├─ 성공: 응답 반환
       ├─ 401/403: 인증·권한 문제로 분류
       ├─ 429: 모델/키 한도 문제로 분류
       ├─ 5xx/빈 응답: 일시 장애 또는 upstream 문제로 분류
       └─ 실패: NVIDIA 보조 경로로 전환

대량 작업
  → LLMDispatcher / hermes-llm-proxy.service
  → http://127.0.0.1:18081/v1
  → NVIDIA API
```

현재 확인된 서비스:

- `hermes-gateway.service`: 대화·일반 작업의 운영 진입점
- `hermes-llm-proxy.service`: NVIDIA 보조 및 bulk 작업 진입점
- Nous 프록시 직접 호출은 금지한다. Nous 직접 호출은 gateway/dispatcher의 직접 경로에서만 수행한다.

## 3. 현재 설정 위치와 책임

| 위치 | 책임 | 현재 확인값 | 변경 시 주의 |
|---|---|---|---|
| `config/routing_preference.yaml` | 작업 유형별 Nous/proxy 정책, Nous Top 5 | general/coding/analysis/investment는 Nous | 모델 하나를 바꾸기 전에 전체 후보와 fallback 확인 |
| `config/nous_model_registry.yaml` | Nous 후보·성능·fallback 풀 | StepFun 포함 | registry만 바꾸면 실제 provider 권한은 검증되지 않음 |
| `config/providers.yaml` | 제공자 정의와 업무별 provider 정책 | chat provider는 Nous, bulk는 NVIDIA | proxy가 Nous를 직접 호출하도록 `nous.enabled`를 바꾸지 않음 |
| `profiles/<profile>/config.yaml` | 실제 profile-local 모델 overlay | `jiwoo_hermes_bot`은 inclusionai | 운영 profile의 실제 우선순위 확인 후 수정 |
| `resources/config/bots/*.yaml` | gateway canonical 봇 설정 | `jiwoo_hermes_bot`은 meituan | profile 설정과 충돌하므로 동시 비교 필수 |
| `cron/jobs.json` | 크론별 provider/model snapshot | 13개가 inclusionai | unpinned 작업은 전역 변경 시 안전상 중단 가능 |
| `runtime/state/nous_health_cache.json` | 모델 health 관측치 | StepFun 누적 실패·성공 기록 존재 | 누적 실패를 현재 장애로 곧바로 해석하지 않음 |
| gateway journal | 실제 provider/model/error 증거 | Nous 429·502·빈 응답 확인 | 설정값보다 실제 로그를 우선 |

## 4. 현재 모델 풀

현재 Top 5 Nous 후보:

1. `inclusionai/ling-3.0-flash-sante:free`
2. `meituan/longcat-2.0:free`
3. `upstage/solar-pro4:free`
4. `stepfun/step-3.7-flash:free`
5. `inclusionai/ling-3.0-flash-fin:free`

현재 확인된 운영 증거:

- `inclusionai`는 실제 기본 호출과 fallback에서 사용됨.
- `inclusionai`에서 429, 502, 빈 응답이 확인됨.
- StepFun은 과거 성공 기록이 있지만 429 누적 기록도 큼.
- 최근 로그에 StepFun이 등장해도 그것만으로 현재 안정적인 기본 모델이라고 판정하지 않는다.
- 무료 모델은 여러 봇이 공유하므로 모델별뿐 아니라 봇별 분산도 측정해야 한다.

## 5. 모델 승격·강등 규칙

### 승격 조건

모델을 기본 또는 역할별 1순위로 승격하려면 다음 증거가 모두 필요하다.

- Nous 직접 API에서 실제 200 응답
- 현재 계정의 해당 모델 권한 확인
- 한국어 응답 품질과 도구 호출 성공 확인
- 연속 2회 이상의 독립 probe 성공
- 일정 관찰 구간의 429·빈 응답·5xx 비율 확인
- 기존 모델 대비 fallback 비율과 지연 개선 확인
- 프로필·canonical·크론 영향 목록 작성
- canary 프로필 한 곳에서 먼저 적용

### 강등 조건

- 401/403: 모델 강등이 아니라 계정·권한 문제로 먼저 분류
- 429: 모델 또는 공유 키의 용량 문제로 분류하고 즉시 영구 제외하지 않음
- 5xx: upstream 일시 장애인지 반복 장애인지 시간 구간으로 분리
- 빈 응답: 모델 품질 또는 스트리밍 파서 문제를 분리 확인
- 누적 실패 수만으로 영구 차단하지 않음. 최근 연속 실패, cooldown, 회복 성공을 함께 본다.

## 6. 변경 순서

모델 변경은 다음 순서를 지킨다.

1. 읽기 전용 현재 경로 조사
2. 영향 파일·프로필·크론 목록 생성
3. 변경 전 snapshot 저장
4. canary 한 곳에만 적용
5. 실제 직접 호출과 도구 호출 검증
6. gateway 로그에서 provider/model/fallback 확인
7. 크론 drift 여부 확인
8. 문제 없을 때만 역할별 확장
9. 모든 결과를 이 지도와 조사 색인에 기록

다음 행동은 자동 모델 변경이 아니라, `profiles/`와 `resources/config/bots/` 중 실제 우선순위를 코드 경로로 확정하는 것이다.

## 7. 금지 사항

- StepFun 또는 다른 모델을 전체 봇에 무조건 고정하지 않는다.
- `/v1/models` 목록만 보고 호출 가능하다고 판단하지 않는다.
- NVIDIA 응답이 왔다고 Nous 모델이 동작했다고 기록하지 않는다.
- Nous 401을 모델 장애로 기록하지 않는다.
- 설정 한 곳만 바꾸고 프로필·canonical·크론을 방치하지 않는다.
- 운영 중인 gateway를 검증 없이 재시작하지 않는다.
- 자동화가 모델 승격·강등·크론 재작성까지 한 번에 수행하지 않게 한다.

## 8. 검증 명령

```bash
systemctl --user status hermes-gateway.service hermes-llm-proxy.service
curl -sS http://127.0.0.1:18081/health
curl -sS http://127.0.0.1:18081/v1/models
python3 scripts/verify_model_consistency.py
journalctl --user -u hermes-gateway.service --since '24 hours ago' --no-pager
```

비밀값과 전체 응답 본문은 지도나 조사 색인에 저장하지 않는다.

## 9. 현재 판정

```text
제공자 정책: Nous 기본 + NVIDIA 보조       확인됨
모델 단일 정본: 미확정                       정리 필요
실제 Nous 직접 호출: 확인됨                  로그 근거 있음
StepFun 기본 승격: 보류                      추가 canary 필요
크론 drift: 과거 발생                        변경 전 snapshot 필수
장기 유지 상태: 조건부                       모델 설정 계층 정리 필요
```

