# Nous 429·프롬프트 trim 근본원인 조사

- 조사일: 2026-09-11 KST
- 범위: `hermes-gateway.service` 최근 24시간 로그, Nous rate guard, retry loop, system prompt assembly
- 변경: 최소 안전 수정 적용. 모델·예산·재시도 정책은 보존함

## 결론

두 문제는 같은 장애가 아니다.

1. Nous 429의 직접 원인은 API 키 rate limit과 특정 모델 upstream capacity가 혼재한 것이다.
2. 반복을 키우는 구조적 원인은 interactive와 background 요청이 같은 Nous 키 풀·재시도 예산을 공유하는 것이다.
3. 프롬프트 trim의 직접 원인은 안정 프롬프트가 32,000자 상한을 초과하는 것이다.
4. 구조적 원인은 스킬 색인·런타임 규칙·glossary·도구 지침을 하나의 안정 프롬프트에 계속 합치면서 블록별 우선순위가 불명확했던 것이다.

## 관측 사실

### Nous 429

최근 24시간 gateway 로그에서 `API call failed`와 429가 함께 기록된 시그니처를 분류했다.

| 분류 | 관측 | 의미 |
|---|---:|---|
| API key limit | 29회 | Nous 계정·키의 요청 한도 초과 메시지 확인 |
| model fair-share | 1회 | StepFun 모델별 fair-share 제한 확인 |
| upstream capacity | 반복 관측 | 특정 모델 용량 부족, 키 제한과 별개 |
| 대상 모델 | sante 21회, fin 7회, longcat 1회, StepFun 1회 | 한 모델만의 문제가 아님 |
| 동시 경로 | gateway, background review, ThreadPoolExecutor | 요청이 여러 작업군에서 병렬 발생 |
| 요청 크기 | 46~74 messages, 약 63,463~82,734 tokens | 큰 요청이 제한 회복을 어렵게 만들 가능성 |

코드에는 Nous rate guard가 있다. 기존에는 계정 한도라고 판정할 수 있는 `x-ratelimit-*` 헤더 또는 최근 상태가 확인될 때만 전역 cooldown 파일을 기록했다. 그러나 Nous가 본문에만 `you've exceeded the rate limit on your API key`를 반환하면 헤더가 없어도 계정 제한인데 upstream으로 오판했다. 이 조건을 명시적으로 인식하도록 수정했고, upstream capacity·fair-share 문구는 계속 전역 차단하지 않는다.

### 프롬프트 trim

- 최근 24시간 `stable prompt trimmed to fit budget 32000`: 239회
- `build_skills_system_prompt()` 실측 결과: 9,957자, 159줄
- 스킬 프롬프트 자체가 10,000자 상한에 도달해 이미 내부 trim을 수행
- 안정 프롬프트에는 스킬 목록 외에도 runtime rules, glossary, tool guidance, model guidance, environment hints, feedback loop가 들어감
- trim은 토큰이 아니라 Python 문자열 길이 32,000을 기준으로 동작함

따라서 trim은 즉시 API 실패를 뜻하지 않는다. 기존 방식은 스킬 이름까지 지울 수 있었고, 런타임 규칙도 위치가 바뀌면 부분 절단될 수 있었다. 현재는 스킬 설명부터 이름만 남기고 줄이며, 생성된 런타임 규칙·용어집은 보호하고 실제 전후 크기·제거 블록 수를 기록한다.

## 5WHY

### A. Nous 429

1. 왜 실패했나? Nous가 키 제한 또는 모델 capacity 429를 반환했다.
2. 왜 반복됐나? background review와 interactive 요청이 같은 제공자·키 풀에 동시에 접근했다.
3. 왜 재시도가 부담을 키웠나? 호출별 최대 3회 재시도와 SDK 재시도가 겹칠 수 있고, 큰 문맥 요청도 같은 제한에 포함된다.
4. 왜 전역 보호가 충분하지 않았나? 본문에만 있는 API 키 제한 문구를 genuine account limit로 해석하지 못했다.
5. 근본 원인은 무엇인가? 제공자 응답 신호가 헤더·본문·최근 상태로 나뉘어 있는데 판정 함수가 헤더와 상태만 사용했다.

판정: API 키 제한과 upstream capacity는 확정. 본문 문구 누락이라는 guard 판정 결함은 수정했고, 실제 전역 cooldown 발생 여부는 운영 로그로 계속 관찰한다.

### B. 프롬프트 trim

1. 왜 trim됐나? 안정 프롬프트가 32,000자보다 커졌다.
2. 왜 커졌나? 스킬 색인 약 9,957자에 규칙·glossary·도구·환경 지침이 추가됐다.
3. 왜 매번 반복되나? 안정 프롬프트 구성 블록이 길이와 무관하게 조립되고, 긴 세션에서 재빌드된다.
4. 왜 우선순위가 불명확한가? 기존 trim이 위치만 보고 중간 블록을 부분 절단했다.
5. 근본 원인은 무엇인가? 프롬프트가 문서 저장소처럼 누적되지만, 보호할 계약과 줄여도 되는 안내를 구분하는 projection 계층이 없었다.

판정: 32,000자 초과와 스킬 색인 9,957자는 확정. 안전한 우선순위 절단으로 규칙 본문 보존과 실제 크기 계측까지 적용했다. 사용자 체감 개선 여부는 운영 관찰 대상이다.

## 개선 순서

### 1단계: 판정 신호 보강과 계측 적용

- API 키 본문 제한 문구를 account limit으로 기록한다.
- upstream capacity와 fair-share는 계속 요청 단위 실패로 분리한다.
- prompt trim 전후 크기와 제거 블록 수를 기록한다.
- 스킬 설명은 줄여도 스킬 이름은 보존하고, 런타임 규칙·용어집은 부분 절단하지 않는다.

### 2단계: 요청 격리

- interactive 요청에 예약 슬롯을 둔다.
- background review에 동시성·토큰 상한을 둔다.
- 계정 키 제한만 전역 cooldown하고, upstream capacity는 모델 단위 cooldown한다.

### 3단계: 프롬프트 projection

- 안정 프롬프트를 필수 규칙·라우팅 요약·스킬 이름 목록·상세 스킬 본문으로 분리한다.
- 매 턴 전체 스킬 설명을 넣지 않고, 후보 이름만 안정 tier에 두고 상세는 skill_view 시점에 읽는다.
- 32,000 상한을 올리기 전에 실제 모델 context와 출력 예약량을 기준으로 예산을 재계산한다.

## 이번 단계에서 하지 않은 변경

- Nous 기본 모델 변경 없음
- StepFun 강제 연결 없음
- NVIDIA로 조용한 대체 없음
- `HERMES_STABLE_PROMPT_BUDGET` 증액 없음
- retry 횟수 변경 없음
- background 작업 중지 없음

## 검증 결과

- Nous rate guard·시스템 프롬프트·프록시 회귀 검증: `36 passed, 2 warnings`
- rate guard와 시스템 프롬프트 핵심 검증: `30 passed`
- gateway: `active`
- llm proxy: `active`
- maintenance timer: `active`
- 모의 판정: API 키 제한 `PASS`, upstream capacity 분리 `PASS`, fair-share 분리 `PASS`
- 안정 프롬프트: 24,204자, 상한 32,000자 이내, 런타임 계약 보존 `PASS`
- 실제 로그에서 upstream capacity 문구는 계속 API 키 제한과 별도로 분류됨

남은 검증: 실제 API 키 제한 응답이 다시 발생했을 때 cooldown 파일이 생성되는지 운영 로그로 확인해야 한다. 이를 확인하기 위해 모델·라우팅·재시도 정책을 인위적으로 바꾸지는 않는다.

## 완료 판정 기준

- 동일 24시간 기준 API key 429와 upstream 429가 분리 집계됨
- background 요청이 interactive 요청을 고갈시키지 않음
- prompt block별 trim 원인이 기록됨
- trim 횟수와 실제 사용자 실패율이 함께 감소함
- 실제 Nous 성공과 NVIDIA fallback이 로그에서 구분됨
