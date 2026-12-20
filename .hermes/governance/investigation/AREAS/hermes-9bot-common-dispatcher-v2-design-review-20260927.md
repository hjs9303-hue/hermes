유형: architecture-review
상태: 구현중
검증상태: 정적·단위 검증 완료 / 운영 E2E 미검증
마지막검증일: 2026-09-27
재검증조건: [서비스 코드 반영 전 재시작 승인, 9개 봇 실제 Telegram smoke, Book 실패·취소·동시성 로그 확인]
다음행동: [승인된 배포 창에서 현재 프로세스와 코드 revision을 기록한 뒤 9개 봇 순차 smoke 및 즉시 중단 기준 적용]
근거: [profiles/hermes_antigravity_bot/bot.py, profiles/hermes_codex_bot/bot.py, profiles/jiwoo_investing_bot/bot.py, hermes-agent/gateway/dispatcher.py, hermes-agent/gateway/run.py, scripts/knowledge_base/book/MIGRATION_STATUS.md]
영향: [9개 Telegram 봇, hermes-gateway.service, direct bot services, runtime state, feature callbacks, Book/Chart/Strategy/Textbook/Morning/Knowledge]
관련조사: [2026-08-11-supervisor-bot-incident.md]
관련의사결정: []
관련문제사건: [2026-09-27 gateway preflight failure and direct-feature drift]


## 1. 조사 목적

9개 봇이 동일한 기능 계약과 공통 실행 경로를 사용하도록 설계하되, 이미 운영 중인 기능을 삭제하지 않고 공통 모듈로 이관한 뒤 검증된 기능만 legacy 경로에서 제거한다.

이 문서는 구현 완료 보고서가 아니다. 현재 구조의 증거, 영향도, 설계 불변조건, 이관 순서, 롤백·검증 기준을 기록한다.

## 2. 현재 실행 구조

### 2.1 Telegram 실행면

```
hermes-antigravity-bot.service  -> profiles/hermes_antigravity_bot/bot.py
hermes-codex-bot.service        -> profiles/hermes_codex_bot/bot.py
hermes-gateway.service           -> gateway.main -> 7 profile workers
```

7개 gateway worker는 다음 profile을 사용한다.

- jiwoo_hermes_bot
- jiwoo_investing_bot
- hermes_gpt3_bot
- hermes_gpt4_bot
- hermes_gpt12_bot
- supervisor_bot
- dispatch_bot

개별 `*-gateway.service`가 masked인 것은 현재 multiplex 운영 구조에서는 중복 polling을 막기 위한 정상 상태다. 운영 정본은 `hermes-gateway.service` 하나다.

### 2.2 기능 실행면

현재 기능은 두 경로로 분기되어 있다.

1. Gateway 경로: `hermes-agent/gateway/run.py`와 `slash_commands.py`
2. Direct 경로: Antigravity, Codex, Investing의 `bot.py`

`hermes-agent/gateway/dispatcher.py`는 profile/session context를 만드는 handoff 계층일 뿐, 명령·callback을 공통 feature로 라우팅하는 FeatureDispatcher가 아니다.

## 3. 직접 확인된 V2 위반

### 3.1 Direct bot 비대화

2026-09-27 현재 파일 크기:

- `profiles/hermes_antigravity_bot/bot.py`: 1,264줄
- `profiles/hermes_codex_bot/bot.py`: 1,506줄
- `profiles/jiwoo_investing_bot/bot.py`: 별도 feature handler 보유

세 direct adapter에는 다음 기능별 handler가 남아 있다.

- chart
- strategy
- textbook
- morning
- knowledge
- book
- book callback 및 문서 upload
- feature별 pending state
- catch-all 내부 feature 분기

따라서 공통 service가 존재해도 진입점과 상태·응답 조립은 봇별로 중복된다.

### 3.2 Book migration 문서와 실제 코드 불일치

`scripts/knowledge_base/book/MIGRATION_STATUS.md`는 다음을 명시한다.

- 공통 구현: `scripts/knowledge_base/book/feature.py`
- 직접 실행 봇의 legacy handler가 아직 남아 있음
- 운영 완전 전환 상태가 아님
- 기존 book handler 제거는 후속 작업

현재 `book_legacy_disabled`라는 이름의 handler도 decorator와 코드가 파일에 남아 있다. 이름만 disabled인 것은 등록 제거를 보장하지 않는다.

### 3.3 Audit의 false positive

`scripts/knowledge_base/book/integration_audit.py`는 direct 파일에 `register_book_feature` 문자열이 있는지와 gateway의 일부 문자열을 확인한다. 다음은 검증하지 않는다.

- legacy decorator 등록 여부
- 직접 service 호출 여부
- direct/gateway가 같은 dispatcher를 호출하는지
- callback 중복 등록 여부
- state key의 profile 격리 여부
- 9개 봇의 실제 runtime 경로

따라서 현재 Book audit PASS는 V2 단일 진입점을 증명하지 않는다.

## 4. 상태·callback 영향도

현재 확인된 상태 저장 방식:

- Book: `runtime/book_sessions.json`, 주요 키가 `chat_id`
- Chart direct: `PENDING_CHART_CHATS`, `SEARCH_CHART_CHATS`
- Chart gateway: `hermes-agent/gateway/run.py` 내부 pending set
- Textbook direct: `textbook_waiting_chats`
- Textbook gateway: `_PENDING_TEXTBOOK_CHATS`
- Codex: 자체 `session_state.json`, Codex session ID, active subprocess map
- Antigravity: 자체 `session_state.json`, conversation ID

동일 chat_id를 여러 봇이 공유하는 운영 형태에서는 feature 상태가 봇 간에 섞일 수 있다. 공통 상태의 최소 키는 다음이어야 한다.

```
(profile, bot_id, platform, chat_id, feature)
```

callback도 기능별 registry를 통해 다음 scope를 확인해야 한다.

```
(bot_id, profile, callback_namespace, callback_version)
```

## 5. 목표 계약

### 5.1 CommandContext

Transport adapter가 공통 dispatcher에 전달하는 불변 입력 계약이다.

필수 필드:

- profile
- bot_id
- platform
- chat_id
- user_id
- message_id
- command
- text
- callback_data
- attachments
- reply_to_id

Feature는 TeleBot 객체나 gateway adapter를 직접 참조하지 않는다.

### 5.2 FeatureResult

Feature가 transport에 반환하는 결과 계약이다.

- status
- text
- document
- photo
- keyboard
- next_state
- error_code
- correlation_id

Direct adapter와 gateway adapter는 같은 FeatureResult를 각 transport 형식으로 변환한다.

### 5.3 ScopedStateStore

현재 전역 chat_id 상태를 대체한다. 저장·조회·clear 모두 동일한 scope를 사용해야 한다.

```
state.get(scope, feature)
state.put(scope, feature, payload)
state.clear(scope, feature)
```

기존 파일 상태는 migration 기간 동안 읽기 호환하되, 신규 쓰기는 scoped schema로만 기록한다.

### 5.4 FeatureDispatcher

명령과 callback의 유일한 feature 진입점이다.

```
dispatch(context) -> FeatureResult
```

registry 예시:

```
book     -> BookFeature
chart    -> ChartFeature
strategy -> StrategyFeature
textbook -> TextbookFeature
morning  -> MorningFeature
knowledge -> KnowledgeFeature
```

## 6. 이관 전략

### Phase 0: 계약과 관측

- CommandContext, FeatureResult, ScopedStateStore 계약 추가
- command/callback correlation ID 로그 추가
- 기존 handler와 공통 handler의 호출 횟수 측정
- 기능별 ownership manifest 작성

이 단계에서는 기존 동작을 변경하지 않는다.

### Phase 1: Shared facade

- 기존 service를 삭제하지 않는다.
- 각 기능에 공통 facade를 추가한다.
- facade는 기존 service를 호출하고 FeatureResult로 변환한다.
- direct/gateway 모두 facade를 호출한다.

### Phase 2: Shadow

기존 결과를 사용자에게 보내면서 공통 결과를 별도로 비교한다.

중복 외부 호출을 막기 위해 shadow 실행에서는 다음을 금지한다.

- LLM 중복 호출
- Telegram 중복 전송
- 파일 덮어쓰기
- 지식 DB 중복 저장
- 투자·차트 artifact 중복 생성

### Phase 3: Feature 단위 전환

권장 순서:

1. Book
2. Chart
3. Strategy
4. Textbook
5. Morning
6. Knowledge

기능별 flag:

```
legacy -> shadow -> shared
```

기능 하나가 shared로 전환되어도 다른 기능은 legacy 또는 shadow에 남을 수 있어야 한다.

### Phase 4: Legacy 제거

다음 증거가 모두 있는 경우에만 legacy handler를 제거한다.

- 9개 profile contract 통과
- direct/gateway 동일 결과 비교 통과
- callback·pending state 재진입 통과
- 실제 Telegram smoke test 통과
- 24시간 오류·중복 전송 없음
- rollback flag 동작 확인

legacy 코드는 즉시 삭제하지 않고 versioned archive로 보존한 후 별도 정리 기간을 둔다.

## 7. 장애 격리 불변조건

- 한 feature 실패가 다른 feature를 중단시키지 않는다.
- 한 profile 실패가 다른 profile worker를 중단시키지 않는다.
- Direct bot 재시작이 gateway worker를 중단시키지 않는다.
- Gateway 재시작이 direct bot의 session state를 삭제하지 않는다.
- 같은 Telegram token을 두 polling owner가 사용하지 않는다.
- callback은 profile·bot scope를 검증한 뒤 처리한다.
- 외부 생성 결과는 execution ledger로 멱등성을 보장한다.
- 상태 migration 실패 시 legacy read fallback이 있어야 한다.

## 8. 검증 보강안

현재 문자열 기반 audit을 다음 정적·동적 검증으로 교체한다.

### 정적 검증

- direct adapter에 feature service 직접 import 금지
- direct adapter에 feature-specific decorator 금지
- feature handler가 dispatcher registry에 정확히 한 번 등록
- 9개 profile이 동일 command contract를 구현
- legacy handler는 allowlist된 archive 경로에만 존재

### 단위 검증

- command parsing
- callback parsing
- profile scope
- state migration
- FeatureResult 변환
- 오류·timeout·cancel

### 통합 검증

- direct adapter → dispatcher → feature
- gateway adapter → dispatcher → feature
- 같은 입력의 결과 동등성
- 다른 profile의 상태 비간섭
- callback 재전송 멱등성
- gateway worker 한 개 실패 시 나머지 worker 생존

### 운영 검증

- 9개 Telegram bot의 `Connected to Telegram`
- bot별 inbound message
- bot별 outbound reply
- 중복 reply 0건
- 409 Conflict 0건
- 24시간 worker restart loop 0건

## 9. 롤백 설계

기능별 routing mode를 유지한다.

```
FEATURE_ROUTING_MODE=legacy|shadow|shared
```

롤백은 전체 서비스 재배포가 아니라 feature 단위 flag 변경으로 가능해야 한다.

rollback 순서:

1. 해당 feature를 `legacy`로 변경
2. 새 pending state 생성 중지
3. 공통 state를 read-only로 전환
4. 진행 중인 shared job을 취소 또는 완료 대기
5. legacy 결과를 재검증
6. 장애 correlation ID와 state snapshot 보존

서비스 재시작은 마지막 단계이며, gateway 내부 세션을 지우거나 개별 masked gateway를 활성화하지 않는다.

## 10. 미해결 위험

현재 설계 검토에서 아직 해결되지 않은 항목:

1. 실제 `FeatureDispatcher` 구현 부재
2. direct/gateway 공통 adapter contract 부재
3. profile-scoped state migration 미구현
4. gateway의 feature handler가 `run.py`와 `slash_commands.py`에 분산
5. Book audit이 legacy handler를 감지하지 못함
6. Chart/Textbook pending state가 메모리 set 중심
7. Direct bot subprocess 실행과 gateway agent 실행의 취소·timeout 계약 불일치
8. 9개 봇의 동일 명령 결과 동등성 테스트 부재
9. shadow 실행에서 외부 side effect를 차단하는 공통 정책 부재
10. legacy 제거 후 rollback artifact와 복구 명령의 자동 검증 부재

## 11. 현재 판정

최종 판정: 부분 통과 / 설계 미완료

- 공통 service: 일부 존재
- 공통 BookFeature: 존재
- 7개 multiplex worker: 구조상 존재
- 단일 feature dispatcher: 미완료
- 상태 격리: 미완료
- direct/gateway 동일 계약: 미완료
- legacy 제거 안전성: 미검증
- V2 완전 준수: 미달

따라서 현재는 legacy handler를 삭제하거나 개별 gateway service를 활성화하지 않는다. 다음 구현 단계는 계약·상태·dispatcher를 먼저 추가하고, Book 하나를 shadow 전환해 전체 이관 절차를 검증하는 것이다.

## 12. 2026-09-27 추가 교차검증

정적 AST 분석과 현재 파일을 다시 대조했다.

### 12.1 Direct adapter handler 수

- `hermes_antigravity_bot/bot.py`: 1,264줄, Telegram handler decorator 22개
- `hermes_codex_bot/bot.py`: 1,510줄, Telegram handler decorator 29개
- `jiwoo_investing_bot/bot.py`: 235줄, Telegram handler decorator 8개

세 파일 모두 feature별 handler 또는 feature별 catch-all을 보유한다. 특히 다음 기능은 direct 파일과 gateway 양쪽에 별도 진입점이 있다.

```
book, chart, strategy, textbook, morning, knowledge
```

### 12.2 Gateway feature 분산

gateway feature 호출은 `hermes-agent/gateway/run.py`와 `hermes-agent/gateway/slash_commands.py`에 분산되어 있다. 현재 검색 기준 호출·분기 흔적은 다음과 같다.

- book: 70건
- chart: 35건
- strategy: 11건
- textbook: 20건
- morning: 7건
- knowledge: 19건

이 수치는 모두 독립 구현이라는 뜻은 아니지만, 기능 소유권이 한 dispatcher registry에 모여 있지 않다는 직접 증거다.

### 12.3 실제 상태 key 확인

`scripts/knowledge_base/book/session.py`의 현재 구현은 다음과 같다.

```python
def get(chat_id: str) -> dict:
    item = _load().get(str(chat_id), {})

def put(chat_id: str, **values) -> dict:
    current = state.setdefault(str(chat_id), {})
```

즉, 문서에서 우려한 profile/bot 격리 문제는 추정이 아니라 현재 코드로 확인된다. `schema_version=1`은 있지만 profile, bot_id, feature scope는 저장하지 않는다.

### 12.4 Route와 feature 연결의 차이

`resources/config/bots/jiwoo_hermes_bot.yaml`에는 7개 bot route가 모두 존재한다. 그러나 route 등록은 Telegram bot_id를 profile에 연결할 뿐이며 다음을 보장하지 않는다.

- 해당 profile이 공통 feature dispatcher를 호출함
- direct adapter와 같은 callback contract를 사용함
- pending state가 profile별로 분리됨
- feature 결과가 동일함

따라서 “7개 route 존재”와 “9개 봇 공통 기능 통합 완료”를 동일하게 판정해서는 안 된다.

## 13. 검증 판정의 최소 증거 기준

다음 조건을 만족하기 전에는 V2 통합 완료로 판정하지 않는다.

1. 9개 profile 각각에 대해 실제 runtime 진입 로그에 `dispatcher=<shared>`가 남는다.
2. 동일한 `CommandContext` fixture가 direct/gateway 양쪽에서 같은 canonical command를 만든다.
3. 동일 입력에 대한 `FeatureResult` 비교가 feature별로 통과한다.
4. Book·Chart·Textbook pending state가 profile/bot scope를 포함한다.
5. direct adapter AST에서 feature-specific decorator가 0건이 된다.
6. direct adapter AST에서 feature service 직접 import가 0건이 된다.
7. gateway의 feature 분기점이 registry 하나로 수렴한다.
8. legacy 모드에서 shared 모드로 feature별 전환·복귀하는 테스트가 통과한다.
9. 중복 Telegram send, 중복 job claim, 중복 knowledge save가 0건이다.
10. 하나의 worker 종료가 나머지 8개 bot의 polling과 dispatch를 중단시키지 않는다.

현재는 1~10번 모두를 증명할 수 없으므로 최종 상태는 계속 `부분 통과 / 설계 미완료`로 유지한다.

## 14. 실행 구조 문서와 사용자 목표의 차이

`resources/config/bots/gateway-execution-map.md`는 Antigravity와 Codex를 다음 이유로 gateway 통합 대상에서 제외한다고 기록한다.

- 독립 CLI 브릿지
- 세션 보호
- 인터랙티브·비동기 실행 특성
- gateway 장애 격리

이 결정은 Telegram transport와 agent runtime을 gateway에 합치지 않는다는 뜻으로 해석해야 한다. 사용자의 목표와 충돌하지 않으려면 다음처럼 책임을 분리해야 한다.

```
Transport는 분리
  Antigravity Telegram adapter
  Codex Telegram adapter
  Gateway Telegram adapter

Feature contract와 feature implementation은 공통
  FeatureDispatcher
  Book / Chart / Strategy / Textbook / Morning / Knowledge
  ScopedStateStore
  FeatureResult
```

따라서 Antigravity/Codex를 gateway worker로 합치는 것은 목표가 아니다. 반대로 direct adapter가 기능을 직접 소유하는 현재 구조를 유지하는 것도 목표에 어긋난다. 정확한 목표는 `3개 transport lane → 1개 shared feature plane`이다.

## 15. 복구·rollback 자동화의 구조 drift

현재 운영 정본은 7개 worker를 선언하지만, 복구 자동화가 동일한 profile 집합을 사용하지 않는다.

- `scripts/gateway_restart_verify.sh`: 7개 profile을 포함
- `scripts/telegram_409_recovery.sh`: `dispatch_bot` 누락
- `scripts/multiplex-rollback.sh`: `dispatch_bot` 누락
- 과거 운영 메모와 일부 보고서: 6개 봇 기준으로 기록

이 상태에서 409 또는 multiplex rollback이 발생하면 dispatch worker가 검증·복구 대상에서 빠질 수 있다. 서비스가 active이고 worker 7개가 보인다는 사실만으로 복구 완결을 선언할 수 없는 이유다.

복구 profile 목록은 코드 여러 곳에 복제하지 말고 하나의 topology manifest에서 읽어야 한다.

필수 invariant:

```
configured_profiles
== route_profiles
== worker_profiles
== healthcheck_profiles
== rollback_profiles
== recovery_profiles
```

이 invariant를 검사하는 preflight가 없으면 향후 profile 추가 때 같은 누락이 재발한다.

## 16. 현재 런타임 증거의 한계

`hermes-gateway.service` active와 7개 worker process는 gateway 생존 증거일 뿐이다. 완전한 봇 정상 증거로 사용하려면 profile별로 최소한 다음 세 가지가 필요하다.

1. `Connected to Telegram (polling mode)`
2. 해당 bot token에서 발생한 실제 `inbound message`
3. 동일 profile adapter의 실제 outbound reply

현재 일부 profile은 gateway log가 존재하고 Connected 또는 inbound가 확인되지만, dispatch log 경로가 없거나 profile별 outbound 증거가 일관되게 수집되지 않는다. 따라서 “9개 봇 정상”을 선언하려면 profile별 E2E evidence ledger가 필요하다.

권장 evidence schema:

```json
{
  "profile": "hermes_gpt12_bot",
  "bot_id": "redacted",
  "gateway_pid": 0,
  "connected_at": "...",
  "inbound_event_id": "...",
  "outbound_message_id": "...",
  "feature": "book",
  "correlation_id": "...",
  "result": "pass"
}
```

## 17. 추가 판정

현재 구조는 실행면 측면에서 다음처럼 판정한다.

- Gateway topology: 7 worker 단일 multiplex 구조로 정리됨
- Direct transport isolation: Antigravity/Codex 독립 유지가 타당함
- Shared feature plane: 미구현
- Recovery topology: profile 목록 drift 존재
- Runtime E2E evidence: 9개 전체 일관 검증 미완료

따라서 다음 구현 전에 반드시 해야 할 선행 작업은 두 가지다.

1. 9개 profile topology manifest를 단일 정본으로 만들고 모든 recovery/rollback/preflight가 이를 사용하게 한다.
2. transport를 합치지 않고 feature plane만 공통화하는 `FeatureDispatcher` 계약을 구현한다.

## 18. 감사 명령 자체의 false positive 확인

2026-09-27 현재 다음 두 명령을 직접 실행했다.

```text
python -m scripts.knowledge_base.book.integration_audit
python -m scripts.knowledge_base.book.feature_check
```

두 명령 모두 `passed: true`를 반환했다. 그러나 같은 시점의 AST 조사에서는 Antigravity 22개, Codex 29개, Investing 8개의 Telegram handler가 확인되었고, direct adapter 안에 Book·Chart·Strategy·Textbook·Morning·Knowledge 관련 legacy 코드가 남아 있었다.

현재 감사가 통과하는 이유는 다음과 같다.

- `integration_audit`는 direct bot 파일에 `register_book_feature` 문자열이 있는지만 확인한다.
- gateway는 `gateway_router` 문자열과 특정 router 생성자 부재만 확인한다.
- `feature_check`는 9개 profile이 contract JSON에 존재하는지만 확인한다.
- decorator 중복, legacy handler 존재, 직접 service import, callback 중복, state scope, 실제 inbound/outbound 라우팅은 검사하지 않는다.

따라서 이 감사 결과는 “공통 BookFeature 파일과 9개 profile contract가 존재한다”는 의미이지, “9개 bot이 공통 dispatcher로만 처리된다”는 의미가 아니다. 마이그레이션 완료 조건에는 다음 negative check가 추가되어야 한다.

```text
direct feature-specific decorator count == 0
direct feature service import count == 0
legacy callback registration count == 0
gateway feature branch owner count == 1
unscoped pending/session state count == 0
```

이 검사를 통과하기 전에는 `passed: true`를 운영 완료 신호로 사용하지 않는다. 기존 감사 도구를 즉시 삭제하지 않고, 호환성을 유지한 채 `legacy-presence`, `dispatcher-ownership`, `state-scope`, `runtime-e2e` 검사를 추가하는 방식이 안전하다.

## 19. 설계 완료 판정

현재까지 확인된 사실을 종합하면 “이전 준비 완료”가 아니다. 실행 토폴로지는 상당 부분 정리되어 있지만, 기능 소유권·상태 격리·복구 정본·실제 E2E 증거가 아직 하나의 계약으로 묶이지 않았다.

준비 완료로 승격하려면 다음 순서가 필요하다.

1. topology manifest를 만들고 현재 9개 profile의 route, worker, healthcheck, rollback, recovery 집합을 비교해 drift를 제거한다.
2. `CommandContext`, `FeatureResult`, `ScopedStateStore`, `FeatureDispatcher`의 계약 테스트를 먼저 고정한다.
3. Book을 shadow mode로 연결해 direct/gateway의 결과·전송·상태 저장을 비교한다.
4. Chart, Strategy, Textbook, Morning, Knowledge를 같은 방식으로 단계 이전한다.
5. 9개 profile별 inbound/outbound correlation evidence를 수집한다.
6. 마지막에만 legacy decorator와 직접 호출을 제거하고, 제거 직후 정적·단위·통합·운영 검증을 다시 실행한다.

이 순서를 생략하고 Antigravity/Codex의 코드를 바로 삭제하거나 gateway에 transport까지 합치면, 기존 기능 보존과 장애 격리라는 사용자의 핵심 조건을 동시에 보장할 수 없다.

## 20. 사용자 확정 방향 반영: 기능 복사·연결·검증·삭제

사용자가 확정한 방향은 대규모 transport 통합이 아니다. 기존 기능을 먼저 보존하면서 공통 Hermes 기능 모듈로 옮기는 단순한 단계적 이전이다.

```text
기존 봇 기능 구현
    │  원본 보존 상태로 복사
    ▼
공통 Hermes feature module
    │  9개 adapter가 호출하도록 연결
    ▼
shadow / parity / E2E 검증
    │  성공한 기능만
    ▼
기존 중복 handler·직접 호출 삭제
```

정확한 범위는 다음과 같다.

- 유지: Antigravity, Codex, 7개 gateway의 Telegram transport와 각 프로필 격리
- 이동: Book, Chart, Strategy, Textbook, Morning, Knowledge의 실제 기능 구현
- 공통화: 기능별 service, command routing, callback 처리, 결과 계약, scoped state
- 연결: 각 adapter에는 입력 정규화와 공통 모듈 호출만 남김
- 삭제: 공통 모듈이 검증된 뒤에만 각 봇에 남은 동일 기능의 중복 구현을 삭제

기능별 이전 단위는 한 번에 전체를 바꾸지 않고 다음 순서를 따른다.

1. Book
2. Chart
3. Strategy
4. Textbook
5. Morning
6. Knowledge

각 기능마다 반드시 다음 보존 규칙을 적용한다.

- 원본 함수와 handler를 먼저 별도 보존 커밋 또는 복구 가능한 파일 상태로 남긴다.
- 공통 모듈은 기존 입력·출력·오류 메시지·파일 산출물을 가능한 한 그대로 재현한다.
- 9개 봇의 adapter는 기능 로직을 새로 갖지 않고 공통 모듈에 위임한다.
- 공통 모듈 연결 후 기존 경로와 새 경로의 결과를 비교한다.
- 실제 Telegram 송수신과 상태 저장을 확인한 뒤에만 기존 중복 코드를 제거한다.
- 제거 후 실패하면 해당 기능만 이전 단계로 되돌리고, 다른 기능과 8개 봇에는 영향을 주지 않는다.

따라서 `FeatureDispatcher`는 모든 실행 구조를 하나로 합치는 거대한 통합 계층이 아니라, 각 봇의 얇은 adapter가 공통 feature module을 호출하게 하는 최소 연결 계층으로 정의한다. 이 정의가 현재 설계의 기준이며, transport 병합이나 기존 코드의 선제 삭제는 범위에서 제외한다.

## 21. 권장 구조: 기능별 모듈 + 얇은 adapter + 호환 facade

현재 목표에는 단일 거대 dispatcher보다 다음 3계층이 더 적합하다.

```text
Telegram transport
  ├─ Antigravity adapter
  ├─ Codex adapter
  └─ Gateway adapter
          │  입력 정규화만 수행
          ▼
Hermes feature facade
  ├─ BookModule
  ├─ ChartModule
  ├─ StrategyModule
  ├─ TextbookModule
  ├─ MorningModule
  └─ KnowledgeModule
          │
          ├─ 공통 결과 계약
          ├─ profile/bot/chat 범위 state
          └─ 기존 service·외부 API·파일 산출물
```

이 구조의 핵심은 `Hermes feature facade`가 모든 로직을 직접 소유하지 않는다는 점이다. 기능별 module이 실제 구현의 소유자이고, facade는 command·callback을 해당 module에 연결하는 호환 계층으로만 둔다.

권장 호출 흐름은 다음과 같다.

```text
adapter.receive(update)
  -> normalize(CommandContext)
  -> feature_facade.dispatch(context)
  -> FeatureModule.handle(context)
  -> FeatureResult
  -> adapter.render_and_send(result)
```

각 계층의 금지사항도 명확히 한다.

- adapter는 Book·Chart 등의 업무 로직, DB/state 직접 조작, 모델 prompt 조립을 갖지 않는다.
- feature module은 Telegram `Update`, `Bot`, `CallbackQuery` 객체에 의존하지 않는다.
- facade는 기능별 예외를 삼키거나 임의의 중복 전송을 하지 않는다.
- state는 전역 chat ID만 사용하지 않고 `profile/bot/platform/chat/feature` scope를 사용한다.

## 22. 기능별 이전 단위와 안전한 제거 단위

각 기능은 다음 네 개의 산출물로 이전한다.

1. `module.py`: 기존 기능을 보존해 옮긴 순수 기능 구현
2. `contract.py`: 입력·결과·오류·파일 산출물 계약
3. `adapter.py`: 3개 transport lane의 입력 정규화 및 결과 전송 연결
4. `parity_test.py`: 기존 경로와 새 경로의 결과 비교

예시는 다음과 같다.

```text
common/hermes_features/book/
  module.py
  contract.py
  adapter.py
  state.py
  parity_test.py
```

삭제 단위도 기능별로 제한한다. Book 이전 중 Chart의 기존 코드는 건드리지 않으며, Book 검증 실패 시 Book adapter만 legacy mode로 되돌린다. 이렇게 해야 하나의 공통 모듈 오류가 9개 봇의 모든 기능 장애로 확대되지 않는다.

## 23. facade보다 우선하는 기능 registry

기능 등록은 봇 파일별 decorator 나열이 아니라 공통 registry가 소유한다.

```text
FEATURE_REGISTRY = {
  "book": BookModule,
  "chart": ChartModule,
  "strategy": StrategyModule,
  "textbook": TextbookModule,
  "morning": MorningModule,
  "knowledge": KnowledgeModule,
}
```

단, registry는 기능을 자동 실행하거나 모든 봇에 동일한 권한을 강제하는 장치가 아니다. profile별 capability 설정을 확인한 뒤 module을 선택하며, 권한·토큰·transport lifecycle은 각 adapter가 계속 책임진다.

필수 registry invariant는 다음과 같다.

```text
feature name unique == true
feature implementation owner count == 1
adapter registration count per bot == 1
legacy handler registration count after cutover == 0
```

이 구조가 현재 제안보다 나은 이유는 공통화의 단위가 작고, 기존 기능 보존·부분 롤백·기능별 검증·중복 삭제를 모두 지원하기 때문이다. 결론적으로 최종 목표 구조는 `9개 transport adapter → 기능별 공통 Hermes module`이며, `9개 bot → 하나의 거대 실행 dispatcher`가 아니다.

## 24. 실제 의존성 추적 결과

2026-09-27 현재 소스 import·handler·state·callback을 직접 추적한 결과는 다음과 같다.

| 기능 | 공통 정본 후보 | 현재 중복 위치 | 이전 시 위험 | 공통 모듈로 옮길 범위 |
|---|---|---|---|---|
| Book | `scripts/knowledge_base/book/feature.py`, `contract.py`, `session.py` | Antigravity·Codex·Investing legacy handler, gateway `run.py` Book branch | 공통 handler와 legacy decorator 동시 등록, 동일 chat ID state 충돌 | command/callback/state/result/permission |
| Chart | `scripts/chart_delivery.py`, `scripts/investment/stock_technical_report_engine.py` | 3 direct bot adapter, gateway `slash_commands.py`, 전역 pending set | pending chat 전역 공유, 중복 callback·중복 전송, 출력 표준 불일치 | symbol resolve, pending state, 4종 산출물, delivery plan |
| Strategy | `scripts/investment/trading_strategy_engine.py` | Antigravity·Codex direct handler, gateway slash handler | 전략 계산은 공통이어도 응답·chart callback이 각자 다름 | 입력 정규화, briefing result, chart link contract |
| Textbook | `scripts/knowledge_base/youtube_textbook_service.py`, `textbook_builder.py` | Antigravity·Codex·Investing direct handler, gateway slash handler | waiting chat set과 비동기 파일 전달이 분리됨 | URL/input state, job result, PDF/MD delivery contract |
| Morning | `scripts/investment/morning_investment_report.py` | Antigravity·Codex direct handler, gateway subprocess 호출 | direct는 함수 호출, gateway는 subprocess라 오류·timeout 계약이 다름 | 실행·timeout·result·파일/텍스트 전달 |
| Knowledge | `scripts/knowledge_base/*`, knowledge bridge 계열 | direct bot knowledge handler, gateway command path | 저장 승인·검색·응답 포맷의 소유자가 불명확 | search/save/approval/result contract |

핵심은 계산 엔진만 공통으로 존재하는 것이 아니라, 실제 장애를 만드는 경계도 공통화해야 한다는 점이다. 계산 함수만 옮기면 Telegram 전송·callback·pending state 중복은 그대로 남아 V2 위반이 지속된다.

## 25. 기능별 현재 진입점과 제거 순서

현재 direct bot에는 다음과 같은 구조적 중복이 확인되었다.

- Antigravity: 22개 Telegram handler. Chart, Strategy, Textbook, Morning, photo vision, Knowledge, Book legacy 및 catch-all을 직접 보유한다.
- Codex: 29개 Telegram handler. 위 기능 외에도 document upload와 Book legacy callback을 직접 보유한다.
- Investing direct: 8개 handler. 현재 운영 gateway worker와 별도로 legacy direct 기능 코드를 가진다.
- Gateway: `slash_commands.py`에 Chart·Strategy·Textbook·Morning 진입점이 있고, `run.py`에 Book branch가 별도로 있다.

따라서 제거 순서는 다음처럼 고정해야 한다.

```text
공통 module 복사
  → direct adapter 연결
  → gateway adapter 연결
  → 9개 profile parity/E2E
  → duplicate registration 검사
  → 기존 direct/gateway branch 삭제
```

특히 `book_legacy_disabled`라는 함수명만으로는 비활성화가 증명되지 않는다. 현재 decorator가 남아 있으므로 실제 Telegram handler registry에 등록될 수 있다. 제거 완료 판정은 함수명이나 주석이 아니라 runtime handler registry와 callback registry에서 확인해야 한다.

## 26. 이전을 막는 현재 기술 부채

현재 상태에서 바로 복사·연결을 시작하면 다음 결함이 재발할 수 있다.

1. Book session은 `runtime/book_sessions.json`에서 문자열 chat ID만 key로 사용한다.
2. Chart pending 상태는 direct와 gateway가 각각 전역 set을 사용한다.
3. Textbook waiting 상태도 profile·bot scope 없이 chat ID set이다.
4. Gateway의 일부 기능은 공통 Python service 호출이고, Morning은 subprocess 호출이다.
5. gateway recovery/rollback profile 목록에 `dispatch_bot` 누락이 있다.
6. 기존 audit는 legacy handler와 direct import를 검사하지 않아 false positive가 난다.

따라서 첫 구현 작업은 기능 코드 이동 자체보다 `ScopedFeatureState`, `FeatureResult`, `FeatureRegistry`를 먼저 두고, 기존 state를 읽어 새 scope로 마이그레이션하는 호환 layer를 만드는 것이다. 기존 state 파일을 삭제하거나 포맷을 즉시 바꾸면 사용 중인 대화 상태가 유실될 수 있다.

## 27. 심층 조사 결론

현재 가장 안전하고 정확한 구조는 다음이다.

```text
기존 9개 transport 유지
       ↓
기능별 공통 module + 공통 result/state contract
       ↓
얇은 direct/gateway adapter
       ↓
기능별 검증 완료 후 해당 기능의 중복 handler만 삭제
```

이 구조는 기존 기능을 보존하면서도 Antigravity·Codex에 기능이 비대해지는 문제를 해결한다. 아직 설계상 남은 선행 작업은 topology manifest, scoped state 호환 layer, registry 기반 handler 검사, 기능별 parity fixture 확정이다. 이 네 가지가 없으면 구현을 시작할 수는 있지만 안전한 삭제와 롤백을 보장할 수 없다.

## 28. 보유 부품 전수 대조와 재사용 판정

“기존 부품을 모두 활용한다”는 것은 이름이 비슷한 registry나 dispatcher를 무조건 재사용한다는 뜻이 아니다. 각 부품의 현재 책임을 확인해 기능 이전에 적합한 것과 부적합한 것을 분리해야 한다.

| 기존 부품 | 현재 실제 책임 | 판정 | 사용 방법 |
|---|---|---|---|
| `scripts/knowledge_base/book/*` | Book 기능·계약·세션·등록 | 재사용 | 기존 구현을 보존한 채 facade와 scoped state를 추가 |
| `scripts/chart_delivery.py` | Telegram chart 산출물·전달 orchestration | 재사용하되 경계 보강 | 계산을 다시 만들지 않고 delivery plan/result로 감싼다 |
| `scripts/chart/*` | 차트 데이터·지표·렌더링 | 재사용 | ChartModule 내부 engine으로 호출 |
| `scripts/investment/trading_strategy_engine.py` | 전략 briefing 계산 | 재사용 | StrategyModule의 계산 정본으로 사용 |
| `youtube_textbook_service.py` 및 `textbook_builder.py` | 교재 생성·검증 | 재사용 | job/result contract와 scoped pending을 앞단에 추가 |
| `morning_investment_report.py` | Morning 보고서 생성 | 재사용 | subprocess/direct 차이를 service facade로 통일 |
| `scripts/hermes/interfaces/routing_policy.py` | LLM provider 라우팅 정책 Protocol | 기능 dispatcher로는 부적합 | 모델 선택 계층에서만 사용 |
| `hermes-agent/gateway/dispatcher.py` | profile/session/event context 생성 | 기능 dispatcher로는 부적합 | CommandContext 생성 단계에서 adapter와 연결 |
| `runtime/registry/*` | worker·knowledge·migration·운영 registry | 일부 재사용 | topology/capability 검증에만 사용 |
| direct bot decorator/catch-all | Telegram transport와 legacy 기능 혼합 | 최종 삭제 대상 | 공통 module 검증 후 adapter 등록만 남긴다 |

결론적으로 새 계산 엔진을 만드는 것이 아니라 이미 검증된 기능 service를 보존하고, 그 앞뒤의 중복 경계를 공통화하는 것이 보유 부품을 가장 잘 활용하는 방법이다. routing policy, gateway session dispatcher, 운영 registry를 기능 dispatcher로 합치면 책임이 섞여 장애 영향도가 커진다.

## 29. 최종 구조에 대한 확신 수준

현재 조사 근거로 다음은 확신할 수 있다.

- transport를 합치지 않고 9개 adapter를 유지하는 것이 맞다.
- 기능별 공통 module이 거대 dispatcher보다 안전하다.
- 기존 계산·생성 service는 대부분 재사용해야 한다.
- state·callback·delivery 경계는 새 공통 계약이 필요하다.
- routing/운영 registry를 feature registry로 재활용하면 안 된다.

아직 확신할 수 없는 부분은 실제 이전 후의 결과 parity다. Book 오류 메시지, Chart 파일 묶음, Textbook 비동기 작업, Morning subprocess timeout, Knowledge 승인 흐름은 fixture와 실제 Telegram 검증 없이는 동등성을 주장할 수 없다. 따라서 설계는 구체화되었지만, 구현 완료나 운영상 “모든 부품을 최적으로 연결했다”는 판정은 아직 내리지 않는다.

## 30. 부품 재사용 시 발견된 side-effect 경계

공통 정본 후보라고 해서 그대로 feature module에 넣을 수 있는 것은 아니다. 실제 API 조사에서 Chart와 Morning 일부 경로는 계산·생성뿐 아니라 Telegram 전송까지 직접 수행한다.

- Chart: `deliver_chart_multi_timeframe`, `generate_and_send_chart`, `register_chart_handlers`가 산출물 생성과 전송/Telegram handler 등록을 함께 다룬다.
- Morning: `send_telegram`과 `main`이 보고서 생성과 Telegram 외부효과를 같은 파일에 둔다.
- Textbook: `process_youtube_textbook`는 비동기 생성과 전달 callback을 함께 받는다.
- Book: `BookFeature`가 공통 기능이지만 `register_book_feature`는 Telegram decorator 등록을 수행한다.

따라서 “기존 부품을 공통으로 복사”할 때도 다음 두 단계로 나눠야 한다.

```text
기존 service
  ├─ pure/service core: 입력 → 산출물·FeatureResult
  └─ delivery wrapper: adapter의 send_file/send_message/callback
```

이 분리를 하지 않으면 공통 module이 특정 `AsyncTeleBot`, chat ID, gateway event 타입에 의존하고, 9개 봇 연결은 다시 중복 adapter가 된다. 기존 service의 side effect를 제거하는 작업은 기능 의미를 바꾸는 것이 아니라 전달 책임을 adapter로 옮기는 작업이며, parity fixture로 출력과 산출물을 고정한 뒤 수행해야 한다.

이 항목까지 포함한 최종 선행 조건은 다음과 같다.

```text
canonical service inventory
  + pure core / delivery 분리
  + scoped state migration
  + one registry ownership
  + per-feature parity fixture
  + 9-profile E2E evidence
  + feature-only rollback
```

이 조건을 충족하기 전에는 “모든 부품을 활용한 최선의 구조”라고 표현하지 않는다. 현재는 구조 선택에 대한 확신은 높지만, 실제 구현 parity와 운영 검증이 남아 있는 상태다.

## 36. 핵심 항목별 5 Why 및 영향도 분석

### 36.1 공통 module owner를 하나로 고정

영향도: 매우 높음. 미준수 시 9개 봇의 기능 결과가 다시 갈라지고, 이후 변경이 특정 봇에만 반영된다.

1. 왜 필요한가? 모든 봇이 같은 기능을 사용한다는 목표를 증명하려면 구현 owner가 하나여야 한다.
2. 왜 owner가 하나여야 하는가? owner가 둘이면 같은 명령이 서로 다른 prompt·검증·오류 처리를 사용한다.
3. 왜 결과 차이가 문제인가? 사용자는 봇마다 다른 품질과 동작을 경험하고 장애 재현이 어려워진다.
4. 왜 재현이 어려워지는가? 수정·배포·로그·상태가 서로 다른 파일과 프로세스에 분산되기 때문이다.
5. 왜 분산을 막아야 하는가? 공통화의 목적이 유지보수 단일화와 장애 원인 단일 추적이기 때문이다.

검증: 기능별 구현 owner count 1, 9개 profile call trace의 module path 동일.

### 36.2 개별 bot adapter를 얇게 유지

영향도: 매우 높음. 미준수 시 기능이 다시 Antigravity·Codex·gateway에 비대해진다.

1. 왜 필요한가? adapter에 기능 로직이 남으면 공통 module은 이름만 공통이고 실제 동작은 분기된다.
2. 왜 분기되는가? 각 adapter가 자체 state·callback·오류 처리를 계속 수행하기 때문이다.
3. 왜 그것이 장애를 만드는가? 한 봇의 수정이 다른 봇에 반영되지 않고 중복 전송·누락이 발생한다.
4. 왜 중복 전송이 생기는가? 공통 경로와 legacy catch-all/decorator가 같은 update를 동시에 소비할 수 있기 때문이다.
5. 왜 사전에 제거해야 하는가? runtime에서 어느 handler가 응답했는지 정적 코드만으로 확정할 수 없기 때문이다.

검증: adapter의 feature service 직접 import 0, feature-specific decorator 0, catch-all 우선순위 테스트 통과.

### 36.3 Scoped state로 이전

영향도: 치명적. 미준수 시 다른 봇의 대화 상태·검색 대상·작업이 섞이거나 데이터가 덮어써질 수 있다.

1. 왜 필요한가? 같은 Telegram chat이 여러 봇을 사용할 수 있고 현재 일부 state key는 chat ID만 사용한다.
2. 왜 chat ID만으로 부족한가? bot/profile/feature가 다른 요청도 같은 key를 공유하기 때문이다.
3. 왜 공유가 문제인가? Book pending 상태가 Chart나 다른 봇의 후속 메시지로 소비될 수 있다.
4. 왜 소비되면 위험한가? 잘못된 책·종목·파일을 처리하거나 사용자의 결과를 다른 workflow에 저장한다.
5. 왜 복구가 어려운가? state가 정상 JSON처럼 저장되어 단순 장애 로그에서 오염을 식별하기 어렵기 때문이다.

검증: key schema에 profile/bot/platform/chat/feature 포함, legacy state read-only migration, cross-profile collision test 0건.

### 36.4 pure core와 delivery 분리

영향도: 높음. 미준수 시 공통 module이 특정 Telegram client에 종속되어 gateway/direct 재사용이 깨진다.

1. 왜 필요한가? 9개 transport가 서로 다른 Telegram lifecycle과 send API를 사용한다.
2. 왜 send API를 module에서 분리해야 하는가? module이 특정 `Bot`, `Message`, `Event` 타입을 받으면 다른 adapter가 호출할 수 없다.
3. 왜 호출 불능이 문제인가? 결국 각 봇이 변환용 중복 wrapper와 예외 처리를 다시 만든다.
4. 왜 wrapper가 늘어나는가? 결과·파일·inline button이 transport별로 직접 생성되기 때문이다.
5. 왜 이를 막아야 하는가? 공통 module은 결과를 만들고 adapter는 전달만 해야 단일 기능 owner가 유지되기 때문이다.

검증: feature core가 Telegram package를 import하지 않음, FeatureResult snapshot과 delivery plan 분리.

### 36.5 FeatureRegistry 중복 등록 차단

영향도: 높음. 미준수 시 같은 command/callback이 여러 handler에서 처리되어 중복 응답이 발생한다.

1. 왜 필요한가? 현재 공통 등록과 legacy decorator가 공존할 수 있다.
2. 왜 공존이 문제인가? framework의 handler 순서가 파일 위치·등록 순서에 의존할 수 있다.
3. 왜 순서 의존성이 위험한가? 재시작·import 순서·서비스 버전에 따라 다른 handler가 선택될 수 있다.
4. 왜 선택 변동이 문제인가? 동일 입력에서 어떤 봇은 공통 경로, 다른 봇은 legacy 경로를 탄다.
5. 왜 registry가 필요한가? command/callback owner를 등록 시점에 유일하게 검증하고 실패를 조기에 드러내기 위해서다.

검증: command/callback key unique, legacy registration 0, duplicate registration은 startup fail-fast.

### 36.6 7 gateway topology를 단일 정본으로 유지

영향도: 치명적 운영 영향. 미준수 시 특정 worker가 복구·healthcheck·rollback에서 빠진다.

1. 왜 필요한가? 현재 dispatch_bot이 일부 recovery/rollback 목록에서 누락되어 있다.
2. 왜 목록 누락이 문제인가? 운영자는 전체 9개가 복구됐다고 오판할 수 있다.
3. 왜 오판이 위험한가? 누락된 bot의 polling·outbound 장애가 장시간 방치된다.
4. 왜 재발하는가? route·worker·healthcheck·recovery 목록이 여러 스크립트에 복제되어 있기 때문이다.
5. 왜 단일 manifest가 필요한가? profile 추가·삭제가 모든 운영 경로에 원자적으로 반영되도록 하기 위해서다.

검증: configured == route == worker == healthcheck == rollback == recovery, 9 profile set equality test.

### 36.7 기능별 rollback 유지

영향도: 치명적. 미준수 시 하나의 공통 module 오류가 9개 봇 전체 기능 장애로 확산된다.

1. 왜 필요한가? 공통 module은 영향 범위가 넓어 단일 결함이 여러 봇에 동시에 노출된다.
2. 왜 전체 rollback이 위험한가? 이미 정상인 다른 기능까지 함께 legacy로 돌아간다.
3. 왜 기능별 rollback이 필요한가? Book 오류가 Chart·Strategy·세션 기능을 중단시키면 안 되기 때문이다.
4. 왜 mode switch가 필요한가? 재배포 없이 특정 feature만 legacy/shared/shadow로 전환해야 복구 시간이 짧다.
5. 왜 profile별 제어도 필요한가? 특정 봇에서만 발생하는 권한·provider·state 차이를 다른 봇에 전파하지 않기 위해서다.

검증: feature/profile 단위 mode flag, rollback dry-run, 새 경로 실패 시 legacy fallback 및 중복 전송 0.

### 36.8 parity 및 9개 E2E 검증

영향도: 매우 높음. 미준수 시 공통화 후 기능이 조용히 달라져도 완료로 오판한다.

1. 왜 필요한가? 공통 module 연결만으로 기존 동작 보존이 증명되지 않는다.
2. 왜 단위 테스트만 부족한가? 실제 문제는 Telegram callback·파일 전송·비동기 timeout·state persistence 경계에서 발생한다.
3. 왜 9개가 모두 필요한가? gateway worker와 direct bot은 transport·환경·권한이 다르다.
4. 왜 inbound와 outbound 모두 필요한가? process alive/connected는 사용자 응답 성공을 의미하지 않는다.
5. 왜 correlation ID가 필요한가? 공통 module 호출과 실제 발송이 같은 요청인지 연결해야 중복·누락을 판단할 수 있다.

검증: profile별 connected/inbound/module/outbound/correlation ledger, feature별 golden fixture, 실패 profile만 격리.

### 36.9 검증 후 legacy 삭제

영향도: 높음에서 치명적. 미준수 시 회귀 발생 후 즉시 복구할 원본이 사라진다.

1. 왜 필요한가? 사용자는 기존 기능 삭제가 아니라 공통 모듈로의 안전한 이전을 원한다.
2. 왜 검증 전 삭제가 위험한가? 새 경로의 누락 기능과 오류가 발견돼도 비교 기준이 없어진다.
3. 왜 비교 기준이 필요한가? parity가 실패한 지점이 새 module인지 adapter인지 legacy 동작인지 구분해야 한다.
4. 왜 기능 단위로 삭제해야 하는가? 전체 삭제는 장애 blast radius를 모든 기능·봇으로 확장한다.
5. 왜 삭제 증거가 필요한가? 함수명 변경이나 주석만으로는 decorator/import/runtime 등록이 제거됐다고 볼 수 없기 때문이다.

검증: 보존 commit/archive, handler registry diff, AST negative check, 삭제 후 smoke/E2E, 기능별 복구 절차.

## 37. 5 Why 종합 판정

가장 높은 위험은 세 가지다.

1. 공통 module owner가 하나가 아닌 상태에서 “공통화 완료”로 오판하는 것
2. state·delivery side effect를 공통 경계로 옮기지 않아 봇별 종속성이 남는 것
3. topology·rollback·E2E 증거 없이 legacy를 삭제하는 것

따라서 구현 순서는 기능 코드의 양이 아니라 위험 순서를 따라야 한다.

```text
scope/state/registry 계약
  → Book core/delivery 분리
  → 한 profile shadow
  → 9 profile parity/E2E
  → Book legacy 삭제
  → 다음 기능으로 반복
```

이 순서는 새 구조를 불필요하게 크게 만들지 않으면서, 공통 module을 실제로 사용한다는 목표와 안전한 이전을 동시에 검증한다.

## 38. 과설계 감사와 최소 구조로의 축소

앞서 제안한 공통 부품을 현재 코드와 대조한 결과, 네 부품을 모두 처음부터 새로 만드는 것은 과할 수 있다. 이미 다음 부품이 존재한다.

- gateway `dispatcher.py`가 profile/session/event context를 이미 만든다.
- Book `contract.py`와 `book_feature_contract.json`이 profile·command·mode·inline action 계약을 이미 가진다.
- Chart·Strategy·Textbook·Morning service가 계산·생성 정본 후보로 존재한다.

따라서 최종 구조에서 반드시 필요한 것은 “새로운 보편 framework”가 아니라 다음 최소 연결이다.

```text
기존 gateway Dispatcher 또는 direct adapter 입력
        ↓
feature별 얇은 adapter facade
        ↓
기존 공통 service / BookFeature / engine
        ↓
기존 transport send 경로
```

### 38.1 부품별 필요성 재판정

| 부품 | 최초 제안 | 과설계 감사 결과 | 최종 결정 |
|---|---|---|---|
| `FeatureContext` | 모든 기능의 새 공통 입력 객체 | gateway context와 direct 입력을 완전히 같게 만들 필요는 없음 | 별도 대형 객체 금지. 기존 context에 feature용 최소 값만 adapter에서 추출 |
| `FeatureResult` | 모든 결과를 새 transport-neutral 객체로 통일 | 파일·button·text 결과를 비교하려면 유용하지만 기존 service 반환을 전부 재작성할 필요는 없음 | 기능별 얇은 result/delivery plan만 필요한 곳에 도입 |
| `ScopedFeatureState` | 모든 기능의 공통 state 저장소 | 무상태 기능까지 공통 저장소를 강제하면 불필요한 계층 증가 | Book·Chart·Textbook처럼 pending/state가 있는 기능에만 적용 |
| `FeatureRegistry` | 모든 command/callback의 단일 registry | Book contract와 각 transport 등록 API가 이미 존재 | 새 전역 registry는 만들지 않음. 기능별 등록 함수와 duplicate audit로 대체 |
| `FeatureDispatcher` | 전체 기능 공통 dispatch | 거대 dispatcher는 사용자의 목표와 불일치 | 기능 facade 호출용 최소 함수만 허용 |

### 38.2 새 부품을 만들지 않아도 되는 항목

- 모델 선택·provider routing: 기존 routing policy 유지
- profile/session scope: gateway는 기존 `Dispatcher`, direct는 기존 profile state 유지
- Chart 계산·전략 계산·교재 생성: 기존 정본 engine/service 재사용
- 운영 profile 집합: 기존 topology 정본을 recovery/healthcheck가 읽도록 연결
- command contract: Book처럼 이미 있는 feature contract를 우선 재사용

### 38.3 실제로 새 부품이 필요한 경우

새 부품은 다음 조건을 만족할 때만 만든다.

1. 기존 부품에 없는 경계 문제를 해결해야 한다.
2. 특정 봇의 Telegram 타입을 공통 module에서 제거해야 한다.
3. state 오염 또는 duplicate registration을 실제로 방지해야 한다.
4. 기능 단위 rollback을 가능하게 해야 한다.
5. 기존 기능 service를 재작성하지 않고 연결할 수 있어야 한다.

이 조건에 해당하는 최소 부품은 다음뿐이다.

- stateful 기능용 scoped state key/migration helper
- 기능 결과를 transport에 전달하기 위한 최소 delivery plan
- 기존 등록 함수가 중복 등록되지 않도록 하는 audit/assertion
- feature별 `legacy/shared/shadow` mode switch

이 외의 universal context, universal registry, universal dispatcher, 새 plugin framework는 현재 요구에 필요하지 않으며 도입하지 않는다.

## 39. 과설계 제거 후 최종 권장안

최종 권장안은 다음처럼 축소한다.

```text
9개 transport 유지
  ├─ 기존 gateway Dispatcher / direct bot context
  └─ 기능별 얇은 adapter facade
          ↓
기존 공통 기능 정본
  ├─ BookFeature
  ├─ chart_delivery + chart engine
  ├─ trading_strategy_engine
  ├─ youtube_textbook_service + builder
  ├─ morning_investment_report
  └─ knowledge bridge/service
          ↓
필요 기능에만 scoped state·delivery plan·mode switch
```

이 안은 공통 모듈 사용이라는 목표를 충족하면서도 새 계층을 최소화한다. 특히 9개 봇의 모든 입력을 하나의 universal `FeatureContext`로 변환하거나, 모든 기능을 하나의 전역 `FeatureRegistry`에 강제로 등록하지 않는다.

## 40. 과설계 감사 판정

이전 설계에는 `FeatureContext`, 전역 `FeatureRegistry`, universal `FeatureDispatcher`를 먼저 만들 위험이 있었다. 이는 기능 이전에 필요한 부품보다 추상화가 앞서는 구조다. 현재 판정은 다음과 같다.

- 유지: 기능별 공통 service/module, 얇은 facade, stateful 기능의 scoped state, mode switch, duplicate audit
- 축소: universal context, universal result, 전역 registry
- 제외: transport 통합, 새 계산 엔진, plugin framework, 모든 기능의 강제 공통 state

따라서 사용자의 요구에 맞는 최소 구조는 “기능을 공통 module로 옮기고 각 봇이 그 module을 호출하게 하는 것”이다. 이보다 큰 구조는 실제 중복·오염·rollback 문제를 해결한다는 증거가 생길 때만 추가한다.

## 41. 원점 재검토의 본질적 결론

문제의 본질은 9개 Telegram 프로세스를 하나로 합치는 것이 아니다. 현재 9개 봇은 transport는 달라도 기능 구현의 소유권이 여러 파일과 경로에 흩어져 있어, 같은 명령이 봇에 따라 다른 코드를 실행할 수 있다는 것이 문제다.

따라서 성공 조건은 다음 한 가지로 압축된다.

```text
각 기능마다 구현 owner는 정확히 1개
9개 bot entrypoint는 그 owner를 호출
bot entrypoint에는 transport 연결만 존재
```

여기서 “공통 모듈”은 반드시 거대한 새 패키지를 뜻하지 않는다. 기존에 이미 정본 역할을 하는 `BookFeature`, `chart_delivery`·chart engine, `trading_strategy_engine`, textbook service/builder, morning report, knowledge service를 기능별 owner로 승격하고, 필요한 경우에만 얇은 facade를 추가한다.

반대로 다음은 성공 조건이 아니다.

- 모든 bot.py를 한 파일로 합치는 것
- Antigravity/Codex를 gateway worker로 옮기는 것
- 모든 기능에 동일한 context/result/state class를 강제하는 것
- 새 dispatcher·registry를 만드는 것 자체
- 공통 파일이 존재한다는 문자열 감사 통과

최종 이전은 기능별로 다음 질문에 답할 수 있을 때만 완료로 판정한다.

1. 이 기능의 실제 구현 owner 경로는 하나인가?
2. 9개 bot이 같은 owner를 호출하는가?
3. 각 bot에는 Telegram 입력·권한·전송만 남았는가?
4. 상태가 다른 bot/profile과 섞이지 않는가?
5. 기존 기능과 동일한 결과를 내는가?
6. 이 기능만 되돌릴 수 있는가?

이 여섯 질문에 대한 증거가 없으면 새 추상화를 추가하지 않고 조사를 계속한다. 이 원칙이 사용자가 요구한 “개별 봇 종속 구조를 안전하게 이전하되 불필요한 통합은 하지 않는다”의 정본이다.

## 31. 사용자 요구사항 기준 설계 빈틈 감사

사용자의 최종 요구를 다음 한 문장으로 고정한다.

> 9개 봇은 각자의 transport와 agent 특성은 유지하되, 동일한 기능을 사용할 때는 개별 봇 내부 구현이 아니라 동일한 공통 Hermes feature module을 실제 호출해야 한다.

이 기준으로 현재 설계를 감사한 결과는 다음과 같다.

| 요구사항 | 필요한 증거 | 현재 판정 | 빈틈 보완 |
|---|---|---|---|
| 9개 봇이 동일 Book module 사용 | 9개 profile의 runtime call trace와 module owner 1개 | 미증명 | profile별 `feature=book,module=...` trace와 호출 테스트 추가 |
| 개별 봇 기능 종속 제거 | adapter에 feature 계산·state·callback 코드 0 | 미달 | 공통 module 연결 후 AST negative check로 검증 |
| 기존 기능 보존 | legacy/new 결과·오류·산출물 parity | 미달 | 기능별 fixture와 실제 Telegram evidence ledger 추가 |
| transport 특성 유지 | 직접 bot/gateway가 기존 lifecycle·권한·토큰을 유지 | 부분 충족 | 공통 module이 Telegram 타입을 import하지 않는 테스트 추가 |
| 상태가 봇 간 섞이지 않음 | profile/bot/platform/chat/feature scoped key | 미달 | 기존 state 호환 migration layer와 교차 profile 테스트 추가 |
| 필요한 새 부품만 추가 | 새 부품별 기존 부품으로 대체 불가 사유 | 부분 충족 | `ScopedState`, `FeatureResult`, `FeatureRegistry`, adapter facade만 허용 목록으로 고정 |
| 과도한 통합 방지 | transport 병합·거대 dispatcher·새 계산 엔진이 없음 | 충족 방향 | 설계 검토 gate에 금지 목록을 추가 |
| 안전한 삭제 | legacy handler/callback/import 제거 후 검증 | 미달 | 기능별 cutover marker와 삭제 전후 handler registry 비교 |
| 기능별 롤백 | 한 기능만 legacy/shared 전환 가능 | 미달 | feature mode config와 profile별 rollback runbook 필요 |
| 7 gateway worker 공통 경로 | worker별 동일 feature module call | 미증명 | multiplex worker 전체에 동일 trace 검증 |

현재 설계의 가장 큰 남은 빈틈은 “공통 module을 만들었다”와 “9개 봇이 실제로 그 module만 사용한다” 사이의 증거가 없다는 점이다. 이 차이를 runtime trace와 정적 negative check로 검증하지 않으면 문서상 통합에 그친다.

## 32. 새로 만들 부품의 최소 허용 목록

새 부품은 다음 네 종류만 허용한다. 기존 기능을 대체하는 새 계산 엔진이나 새 Telegram framework는 만들지 않는다.

1. `FeatureContext`: profile, bot, platform, chat, user, correlation ID, capability를 담는 정규화 입력
2. `FeatureResult`: text, files, buttons, state transition, error를 transport 중립적으로 표현
3. `ScopedFeatureState`: 기존 state 파일을 호환 읽기하면서 새 scope로 저장하는 저장 경계
4. `FeatureRegistry/Facade`: command·callback을 기능 module에 연결하고 중복 등록을 거부하는 최소 연결 계층

이 네 부품은 기존 기능을 다시 구현하지 않는다. 기존 service·engine·builder·book feature를 호출하고, 결과와 상태 범위만 표준화한다. 이 목록 밖의 새 abstraction은 실제 의존성 때문에 불가피하다는 근거와 해당 부품을 제거할 수 있는 rollback 경로를 문서에 추가하지 않으면 도입하지 않는다.

## 33. 개별 봇 종속 구조의 안전한 이전 판정

각 기능의 이전 완료는 다음 다섯 조건을 모두 만족해야 한다.

```text
1. 공통 module owner가 정확히 1개다.
2. 9개 adapter가 동일 module owner를 호출한다.
3. adapter에는 입력 정규화·권한 위임·결과 전송만 남는다.
4. legacy handler와 callback이 runtime registry에서 등록되지 않는다.
5. legacy mode로 기능 단위 rollback할 수 있다.
```

특히 “adapter가 공통 module을 호출하지만 catch-all에서 예전 로직도 실행되는” 형태를 금지한다. command, callback, document, photo, 자유 텍스트 follow-up 등 모든 입력 종류가 하나의 기능 module 경로에서 판정되어야 하며, 미처리 입력만 일반 agent 경로로 내려가야 한다.

## 34. 설계상 금지할 과잉 통합

다음 변경은 사용자의 목표에 필요하지 않으므로 하지 않는다.

- Antigravity/Codex transport를 gateway worker로 합치기
- gateway session dispatcher를 feature dispatcher로 확장하기
- 모델 routing policy를 feature registry로 재사용하기
- 기존 Chart·Strategy·Textbook 계산 엔진을 새 엔진으로 재작성하기
- 9개 봇의 모든 일반 대화·세션·approval 흐름을 하나의 dispatcher로 합치기
- 검증 전에 기존 bot.py를 삭제하거나 기능 파일을 일괄 이동하기

필요한 통합은 기능 module 호출 경로뿐이다. 나머지는 각 transport와 agent의 독립성을 유지해야 한다.

## 35. 감사 결론

빈틈 감사 결과, 방향 자체는 사용자 요구와 일치하지만 아직 구현 완료 설계는 아니다. 남은 핵심은 새로운 구조를 더 만드는 것이 아니라 다음 증거를 확보하는 것이다.

- 9개 봇의 동일 module runtime trace
- adapter의 feature logic 0건 정적 검사
- state scope 교차 오염 0건
- 기능별 parity와 실제 Telegram 송수신
- feature 단위 rollback
- 삭제 후 duplicate registration 0건

이 여섯 증거가 확보되면 “모든 봇이 공통 모듈화 기능을 사용한다”는 사용자 요구를 검증할 수 있다. 그 전까지는 설계를 확정 방향으로만 유지하고, 필요 이상의 새 통합 구조는 추가하지 않는다.

## 42. 10단계 안전 전환 구성

원칙은 한 번에 전체를 바꾸지 않고, 기능 하나와 검증 범위 하나만 변경하며 각 단계에 즉시 rollback 지점을 남기는 것이다. 서비스 재기동은 코드·검증 준비가 끝난 뒤 별도 승인된 운영 단계에서만 수행한다.

### 1단계. 변경 동결과 기준선 보존

- 작업: 현재 9개 profile route, handler, callback, state 파일, service 상태, Book 테스트 결과를 snapshot으로 보존한다.
- 통과 조건: 원본 파일·설정·state 복구 위치와 checksum이 기록된다.
- rollback: 코드 변경 없이 snapshot 상태를 기준선으로 유지한다.
- 중단 기준: 원본 보존이나 대상 범위가 불명확하면 다음 단계로 가지 않는다.

### 2단계. 공통 owner와 실제 운영 경로 확정

- 작업: Book부터 기능별 owner 경로를 하나로 지정하고 7 gateway worker와 2 direct adapter의 현재 진입점을 표로 고정한다.
- 통과 조건: 기능별 owner 1개, 9개 profile mapping, legacy 위치가 문서와 코드에서 일치한다.
- rollback: owner 지정 문서만 되돌리고 실행 코드는 변경하지 않는다.
- 중단 기준: 같은 기능의 owner가 둘 이상이면 이전을 시작하지 않는다.

### 3단계. 최소 adapter 경계 추가

- 작업: 기존 기능을 재작성하지 않고 각 transport에서 공통 owner를 호출하는 얇은 adapter만 추가한다.
- 통과 조건: adapter가 입력 정규화·권한 위임·결과 전송만 수행하고 feature service/state 직접 구현이 없다.
- rollback: adapter 연결 flag를 legacy로 바꾸고 새 adapter 파일만 제거 가능하게 한다.
- 중단 기준: adapter가 새로운 계산 엔진이나 universal dispatcher를 요구하면 설계를 축소한다.

### 4단계. stateful 기능의 격리와 호환 읽기

- 작업: Book·Chart·Textbook처럼 pending/state가 있는 기능만 profile/bot/platform/chat/feature scope를 추가하고 기존 state는 읽기 호환한다.
- 통과 조건: legacy state가 손실 없이 새 key로 읽히고, 서로 다른 봇의 동일 chat ID가 충돌하지 않는다.
- rollback: 새 state writer를 끄고 legacy read path로 복귀한다. 기존 state 파일은 삭제하지 않는다.
- 중단 기준: migration 중 원본 state overwrite나 cross-profile collision이 발견되면 즉시 중단한다.

### 5단계. 중복 등록 방지 검사 연결

- 작업: 기존 등록 함수와 legacy decorator를 실제 runtime registry 기준으로 검사하고 duplicate command/callback을 실패로 표시한다.
- 통과 조건: 공통 owner 등록 1회, legacy 등록 0회 또는 명시적 shadow-only 등록, callback namespace 충돌 0건.
- rollback: 검사 모드만 비활성화할 수 있어야 하며 기능 실행 경로는 이전 단계 mode로 복귀한다.
- 중단 기준: 함수명·주석만으로 disabled를 판정하거나 registry를 읽을 수 없으면 통과시키지 않는다.

### 6단계. Book 단일 profile shadow

- 작업: 한 profile에서 새 공통 경로를 shadow 또는 비교 모드로 호출해 legacy 결과와 비교한다.
- 통과 조건: text·inline action·파일·state transition·오류 결과가 허용된 차이 이내이고 duplicate send가 0건이다.
- rollback: 해당 profile의 Book mode만 legacy로 전환한다.
- 중단 기준: 공통 경로와 legacy가 동시에 사용자에게 응답하거나 state를 이중 저장하면 중단한다.

### 7단계. Book 9개 profile parity/E2E

- 작업: 7 gateway worker와 Antigravity·Codex에서 inbound → common owner → outbound를 correlation ID로 확인한다.
- 통과 조건: 9개 profile 모두 command·callback·follow-up·cancel·error·file delivery를 검증한다.
- rollback: 실패한 profile만 legacy mode로 되돌리고 통과한 profile은 유지한다.
- 중단 기준: 한 worker 실패가 다른 profile의 polling/dispatch까지 중단되면 전체 cutover를 금지한다.

### 8단계. Book legacy 제거

- 작업: 9개 profile 검증 후 Book의 중복 handler·직접 service 호출·legacy callback을 제거한다.
- 통과 조건: AST negative check, runtime handler registry diff, Book smoke/E2E가 모두 통과한다.
- rollback: 보존 snapshot 또는 직전 commit을 복원하고 Book mode를 legacy로 변경한다.
- 중단 기준: 삭제 후 기능별 원인 추적이나 즉시 복구가 불가능하면 삭제하지 않는다.

### 9단계. 나머지 기능의 반복 이전

- 작업: Chart → Strategy → Textbook → Morning → Knowledge 순서로 3~8단계를 기능별 반복한다.
- 통과 조건: 기능마다 공통 owner 1개, state/delivery 경계, 9 profile evidence, 기능별 rollback이 존재한다.
- rollback: 실패한 기능만 legacy mode로 돌리고 이미 검증된 기능은 변경하지 않는다.
- 중단 기준: 이전 기능의 rollback 또는 state migration이 닫히지 않았으면 다음 기능을 시작하지 않는다.

### 10단계. 운영 고정과 감사 강화

- 작업: topology manifest를 route/worker/healthcheck/recovery/rollback이 공동 사용하도록 정리하고 false-positive audit를 강화한다.
- 통과 조건: 9개 profile 집합 일치, duplicate/legacy/direct-import 검사 통과, 운영 E2E evidence ledger와 rollback runbook 완성.
- rollback: topology 문서·검사 변경은 이전 버전을 복원하되 실제 worker token·service 상태는 임의로 바꾸지 않는다.
- 중단 기준: 운영 정본과 복구 자동화 목록이 다르면 완료 선언을 금지한다.

### 단계 공통 안전 규칙

- 한 단계에서 한 기능만 변경한다.
- 변경 전 원본을 보존하고, 변경 후 정적·단위·통합·실제 송수신 증거를 남긴다.
- 실패한 기능만 rollback하며 정상 기능·다른 8개 bot의 코드는 건드리지 않는다.
- `bot.py`를 수정하면 문법 검사를 실행한다.
- 서비스 재기동은 코드 검증과 사용자의 명시적 승인 이후에만 한다.
- 완료는 “공통 파일 존재”가 아니라 “9개 bot의 실제 common owner 호출”로 판정한다.

이 10단계 구성은 새 통합 구조를 키우기 위한 계획이 아니라, 기존 기능을 보존한 채 기능별 소유권을 공통 module로 이동하고 각 단계에서 되돌릴 수 있게 하는 절차다.

## 43. 실제 `/book` 경로 검증에서 발견된 설계 차단 결함

2026-09-27 현재 소스 경로를 실제로 추적한 결과, Book은 아직 9개 봇 공통 module 경로가 아니다.

### Direct 경로

- Antigravity와 Codex는 startup에서 `register_book_feature()`를 호출한다.
- 두 파일 모두 legacy Book handler/callback이 남아 있다.
- catch-all에서 `dispatch_message(_book_feature, message)`를 호출하는 경로도 존재한다.
- Investing direct도 `register_book_feature()`를 호출하지만 별도 legacy `/book`, `/booksearch` handler가 남아 있다.

### Gateway 경로

- gateway `run.py`는 `BookFeature`를 등록하거나 호출하지 않는다.
- `gateway_router(profile)`로 `BookCommandRouter`를 만들고 자체적으로 `parse`, `generate`, `library`, `search`를 처리한다.
- `/book_action`과 callback 결과를 gateway가 직접 해석하고 직접 `_adapter_for_source().send()`한다.
- gateway Book state도 `runtime/book_sessions.json`의 chat ID key를 직접 사용한다.

따라서 현재 상태는 다음과 같다.

```text
Direct 3개 파일 → BookFeature + legacy 중복
Gateway 7 worker → gateway_router/BookCommandRouter 직접 경로
```

이것은 단순한 문서 누락이 아니라 사용자의 핵심 요구인 “모든 봇이 공통 모듈화된 기능을 사용”을 아직 충족하지 못하는 실제 실행 경로 차이다. 9개 profile의 공통 owner가 하나라는 조건이 깨져 있으므로 Book 6~8단계와 전체 이전을 시작하면 안 된다.

### 필요한 최소 수정

1. `BookFeature`의 기능 core와 Telegram delivery를 분리해 gateway adapter가 사용할 수 있게 한다.
2. gateway가 자체 `BookCommandRouter`·library·generate 분기를 직접 소유하지 않고 같은 Book owner를 호출하게 한다.
3. Direct의 `register_book_feature`와 gateway의 Book adapter가 동일한 owner를 호출하는지 trace로 확인한다.
4. 기존 `book_sessions.json`을 삭제하지 않고 profile/bot scope 호환 migration을 추가한다.
5. gateway의 `/book_action`는 새 공통 callback contract로 변환하고, direct legacy callback은 검증 후 제거한다.

### 이 결함의 영향

- gateway와 direct의 `/book` 결과·오류·inline 흐름이 달라질 수 있다.
- 공통 BookFeature 수정이 7 gateway worker에 적용되지 않는다.
- 같은 chat ID state가 서로 다른 profile 경로에서 충돌할 수 있다.
- 현재 integration audit가 이 불일치를 탐지하지 못하고 PASS할 수 있다.

따라서 현재 최종 판정은 `설계 방향 확정 / Book 실행 경로 미통합 / 구현 전 차단 결함 존재`다. 다음 구현은 새 universal dispatcher를 만드는 것이 아니라, gateway의 기존 Book 분기를 동일한 Book owner로 안전하게 연결하는 최소 작업부터 시작해야 한다.

## 44. Book owner 재사용 가능성 및 테스트 범위 재검증

추가 소스·테스트 검토에서 `BookFeature`를 그대로 gateway에 주입하는 것도 안전하지 않다는 사실을 확인했다.

### 현재 `BookFeature`의 transport 종속

`BookFeature`는 실제 기능 처리와 다음 Telegram/Telebot 동작을 한 클래스에서 함께 수행한다.

- `bot.reply_to`, `bot.send_message`, `bot.send_document`
- `bot.answer_callback_query`
- `telebot.types.InlineKeyboardMarkup`, `InlineKeyboardButton`
- `message.chat.id`, `message.from_user.id`, `call.data` 직접 접근
- `runtime/book_sessions.json`에 chat ID만 사용하는 `session.get/put/clear`
- document download와 Telegram `file_id` 처리

따라서 gateway에 `register_book_feature()`를 그대로 호출하면 gateway adapter가 Telebot 객체를 흉내 내는 또 다른 대형 wrapper가 필요해진다. 이는 사용자가 원하지 않은 과잉 통합이며, 공통 owner를 실질적으로 재사용하는 것도 아니다.

### 최소 수정으로 재사용할 부분

Book 기능을 다음처럼 두 부분으로 나누어야 한다.

```text
Book core
  command/callback 해석
  후보 검색·판본 선택
  report generation
  library/search/knowledge 결과
  state transition

Transport delivery
  Telebot reply/send/document/callback answer
  gateway adapter.send / inline payload
```

기존 `BookCommandRouter`, `book_report_service`, `BookFeature` 내부의 기능 계산·생성·검증을 보존하고, Telegram 객체 접근과 markup 생성만 각 adapter가 제공하는 delivery boundary로 옮기는 것이 최소 변경이다. `BookFeature` 전체를 새로 복제하거나 gateway용 병렬 BookFeature를 만들면 owner가 다시 두 개가 되므로 금지한다.

### 현재 20개 테스트의 정확한 의미

현재 `pytest -q tests/test_book*.py` 결과는 `20 passed`다. 그러나 이 결과가 증명하는 범위는 다음뿐이다.

- Book command/inline 계약 일부
- Book state 기본 동작
- 후보 gate와 report service 일부
- 9개 profile이 contract JSON에 존재한다는 정적 조건

다음은 아직 증명하지 않는다.

- gateway 7 worker가 BookFeature 또는 단일 Book core를 호출하는지
- direct 2 bot과 gateway 7 worker의 동일 callback/result parity
- state profile/bot scope 교차 오염 방지
- 실제 inbound → module → outbound 중복 전송 0건
- 초기 format-specifier 오류가 실제 prompt generation에서 재발하지 않는지

### 초기 format 오류에 대한 현재 판정

현재 `book_report_service.py`의 JSON schema 예시는 f-string 내부에서 `{{`와 `}}`로 이스케이프되어 있다. 따라서 현재 파일 상태만 보면 보고된 `Invalid format specifier`의 직접 원인은 제거된 것으로 보인다. 하지만 이를 확정하려면 model 호출을 대체한 prompt-construction unit test가 필요하다.

필수 테스트:

1. prompt 생성 함수가 예외 없이 실행되는지
2. 생성된 문자열에 JSON schema 중괄호가 보존되는지
3. source material에 `{` 또는 `}`가 포함돼도 format 오류가 없는지
4. 모델 응답이 malformed JSON일 때 사용자에게 중복 오류를 보내지 않는지

따라서 현재 20개 green은 유지하되, gateway 경로와 prompt construction을 포함하는 통합 완료 증거로 사용하지 않는다. 이 재검증 결과에 따라 다음 구현의 첫 단계는 `BookFeature` 복제가 아니라 core/delivery 경계와 gateway adapter의 최소 설계 고정이다.

## 45. 전체 검증 일괄 실행 결과

2026-09-27 현재 서비스 재기동 없이 다음 검증을 한 번에 실행했다.

| 검증 항목 | 결과 | 의미 |
|---|---|---|
| direct/gateway Python syntax compile | PASS | 현재 파일은 문법적으로 컴파일 가능 |
| `pytest -q tests/test_book*.py` | PASS, 20개 | 기존 Book 단위·smoke 범위 통과 |
| report/contract/audit subset | PASS, 10개 | report service·contract 테스트 범위 통과 |
| gateway topology set equality | PASS | 7 route와 `MULTIPLEX_PROFILES` 집합 일치 |
| systemd 서비스 active | PASS | gateway·Antigravity·Codex·bot-worker 생존 |
| 7 worker process 존재 | PASS | multiplex controller와 7 child process 존재 |
| 9개 공통 Book runtime owner 호출 | FAIL/미증명 | gateway는 `gateway_router`와 직접 분기를 사용 |
| legacy feature handler 제거 | FAIL | direct handler·직접 service import·catch-all 분기 잔존 |
| scoped state 격리 | FAIL | Book·Chart·Textbook 일부 state가 chat ID/global set 중심 |
| 9개 inbound→common owner→outbound E2E | FAIL/미증명 | profile별 correlation ledger 없음 |
| dispatch worker 로그 증거 | FAIL | `runtime/dispatch_bot/logs/gateway.log` 없음 |
| format-specifier 회귀 테스트 | FAIL/미증명 | 현재 schema escape는 정상으로 보이나 prompt construction test 없음 |

### 검증 해석

현재 운영 프로세스가 살아 있다는 것은 “봇이 실행 중”이라는 증거다. 그것은 “모든 봇이 공통 모듈을 사용하고 기능이 정상”이라는 증거가 아니다.

현재 상태를 정확히 표현하면 다음과 같다.

```text
운영 생존성: PASS
기존 Book 단위 테스트: PASS
gateway topology: PASS
공통 기능 owner 단일화: FAIL
legacy 제거: FAIL
state 격리: FAIL
9개 실제 E2E: 미증명
```

따라서 이 시점에서 서비스 재기동, legacy 삭제, 다음 기능 일괄 이전을 진행하면 안 된다. 전체 검증의 다음 단일 작업은 gateway Book 경로를 Book core/delivery 경계에 연결하는 설계·dry-run이며, 그 작업 전에는 기존 실행 경로를 보존한다.

## 46. 전범위 구현 착수 결과

사용자가 전범위 구현을 명시적으로 승인한 뒤, 서비스 재기동과 삭제 없이 공통 경계를 먼저 연결했다.

### 반영한 변경

1. `scripts/hermes/feature_facade.py`를 추가했다.
   - 차트 전달, 전략 브리핑, 유튜브 교재, 지식검색의 기존 정본을 얇게 노출한다.
   - Telegram 객체, handler 등록, 세션 저장소, 신규 비즈니스 로직은 소유하지 않는다.
2. Gateway `slash_commands.py`의 차트·전략·교재 호출을 facade를 통해 기존 정본으로 연결했다.
3. Antigravity·Codex의 전략·교재 호출을 같은 facade로 연결했다.
4. Investing의 교재 호출을 같은 facade로 연결했다.
5. Gateway Book 경로의 서재 조회를 `BookCommandRouter.library()`로 이동했다.
6. Gateway callback의 `BookCommand`·`BookRequest` 직접 생성 의존을 `BookCommandRouter.request()`로 이동했다.
7. Gateway Book 세션 키를 단순 `chat_id`에서 gateway가 계산한 profile/platform/chat 범위 키로 변경했다.
8. Book report prompt에 JSON 스키마와 원문 중괄호가 함께 있어도 안전한지 회귀 테스트를 추가했다.

### 구현 후 검증

| 항목 | 결과 |
|---|---|
| 9개 프로필 계약 audit | PASS |
| 7개 multiplex route와 `MULTIPLEX_PROFILES` 일치 | PASS, `gateway.profile_routes` 배열 기준 |
| direct/gateway 문법 컴파일 | PASS |
| Book 테스트 | PASS, 21개 |
| prompt JSON schema/braces 회귀 | PASS |
| gateway·Antigravity·Codex·bot-worker 서비스 | 모두 active |
| gateway Book의 직접 `BookCommandRouter` 생성 | 제거, PASS |
| gateway Book library 직접 service import | 제거, PASS |
| strict Book audit | PASS, legacy evidence 0건 |
| 서비스 재기동 | 미실행 |
| 파일 삭제 | 미실행 |

### 현재 남은 안전 게이트

이전 단계에서 보존했던 `_legacy_disabled` 함수·import·callback을 direct 3 profile에서 제거했다. 제거 후에는 공통 `BookFeature` 등록과 gateway `BookCommandRouter`만 남도록 정적 검증했다. 다음 운영 검증은 최소한 direct 3 profile과 gateway 7 profile에서 다음을 확인해야 한다.

- `/book` 시작 → 모드 선택 → 생성 또는 오류의 inbound/outbound correlation
- 동일 채팅 ID를 서로 다른 gateway profile에서 동시에 사용할 때 상태 격리
- legacy handler와 공통 handler의 중복 응답 0건
- format-specifier 오류 0건
- 실패 시 기존 사용자 오류 메시지와 세션 정리 보장

제거 직후 `py_compile`, Book 테스트, strict audit을 다시 실행했고 모두 통과했다. 실제 Telegram inbound/outbound correlation은 서비스 재시작 없이 수행할 수 없으므로 운영 E2E 증거로는 아직 남겨 둔다.

추가 회귀 묶음도 실행했다.

```text
pytest -q tests/test_book*.py \
  tests/test_strategy_contract_gate.py \
  tests/test_youtube_textbook_service.py \
  tests/test_chart_feature_preview.py \
  tests/test_chart_artifact_contract.py
40 passed
```

## 47. Book legacy 제거 후 검증 결과

다음 중복 경로를 제거했다.

- Antigravity의 legacy `/book`, `/mybooks`, `/booksearch` handler
- Codex의 legacy Book handler, callback, grounded document handler, 별도 `ReadingReportState`
- Investing의 legacy Book handler와 직접 `book_report_service` 호출
- Codex catch-all 내부의 legacy Book 상태 전이 및 report 저장 분기

현재 Book owner는 다음 두 transport adapter 경계로만 구성된다.

```text
Antigravity / Codex
  -> scripts.knowledge_base.book.feature.BookFeature
  -> BookCommandRouter -> book_report_service

Gateway 7 profiles
  -> hermes-agent/gateway/run.py shared Book branch
  -> scripts.knowledge_base.book.feature.gateway_router
  -> BookCommandRouter -> book_report_service
```

검증 결과:

```text
Book/strategy/textbook/chart 회귀 테스트: 40 passed
direct/gateway py_compile: PASS
Book strict audit: strict_passed=true
legacy evidence: 0건
gateway topology: 7 route = 7 multiplex profile
서비스 생존 확인: gateway, Antigravity, Codex, bot-worker 모두 active
서비스 재기동: 미실행
```

따라서 코드 구조상 공통 owner 단일화와 legacy 제거 조건은 충족했다. 다만 실제 Telegram 9개 계정의 inbound → handler → 공통 owner → outbound correlation은 별도의 운영 smoke 단계이며, 이를 확인하기 전에는 최종 목표를 완료로 판정하지 않는다.

## 48. Sol 원점 재감사와 본질 재확정

### 48.1 본질

목표는 모든 handler를 하나의 거대 dispatcher로 합치는 것이 아니다. 9개 봇이 기능별 동일한 business owner를 호출하고, 각 실행면은 입력·출력 변환만 담당하게 하는 것이다.

```text
Telegram direct 2 + gateway multiplex 7
  -> 얇은 transport adapter
  -> 기능별 공통 owner
  -> 기존 정본 service
```

따라서 다음을 불변조건으로 확정한다.

1. 기능별 business owner는 하나다.
2. direct와 gateway의 transport lifecycle은 억지로 합치지 않는다.
3. 공통 facade는 기존 정본을 노출할 뿐 새 business logic이나 state를 소유하지 않는다.
4. stateful 기능의 키는 profile/platform/chat 범위를 포함한다.
5. 운영 E2E가 없으면 완료가 아니다.

이 기준은 문서 초반의 범용 `FeatureContext`·`FeatureResult`·거대 `FeatureDispatcher` 구상을 대체한다. 1~45절은 조사 당시의 역사적 스냅샷이며, 현재 설계 판단은 38~41절과 이 절을 우선한다.

### 48.2 Book 최종 코드 경계

```text
공통 계산 owner
  BookCommandRouter -> book_report_service

direct adapter
  BookFeature -> Telebot reply/document/callback

gateway adapter
  gateway/book_feature_adapter.py -> adapter.send/send_document
```

원점 재감사에서 다음 결함을 확인하고 수정했다.

| 결함 | 영향 | 수정 |
|---|---|---|
| `/book <제목>`이 홈 버튼을 표시 | 모드 선택 불가·잘못된 상태 전이 | direct/gateway 모두 `mode_layout` 사용 |
| gateway 홈에 미지원 고급 버튼 노출 | 눌러도 동작하지 않는 dead UI | 검증된 core action만 노출 |
| raw chat ID 상태 키 | 서로 다른 봇의 동일 chat ID 충돌 | `book:v2:profile:platform:chat` scope |
| JSON state의 process-local lock | 여러 프로세스 동시 저장 시 유실 가능 | file lock과 atomic replace 적용 |
| 실패 뒤 `generating` 고착 | 같은 세션에서 재시도 불가 | 실패 시 `mode`로 복구 |
| `/cancel`이 Book state를 남김 | 이후 일반 메시지를 Book 입력으로 오인 | active Book state를 명시적으로 삭제 |
| gateway callback의 profile 누락 가능 | 잘못된 profile state 접근 | default callback source에 profile stamp |
| gateway `/book 제목`의 workflow 소유 | 공통 owner 이중화 | 얇은 gateway adapter와 router로 이동 |
| knowledge가 gateway registry에만 존재 | 7개 봇에서 handler 미도달 | canonical dispatch와 공통 facade 연결 |

### 48.3 상태 저장 영향도

`runtime/book_sessions.json`은 당장 새 저장소로 교체하지 않았다. 작은 상태 기능에 DB나 새 orchestration 계층을 추가하는 것은 과설계이기 때문이다. 대신 기존 파일에 다음 최소 안전장치를 적용했다.

- schema version 2와 profile/platform/chat scoped key
- 기존 raw chat key의 1회 원자적 migration
- 프로세스 간 `flock`
- PID별 임시 파일과 atomic replace
- 만료·취소 시 scoped state 정리

이 방식은 현재 다중 프로세스 구조의 write-loss와 cross-bot contamination을 막으면서 기존 부품을 보존한다.

### 48.4 복구·배포 정본 감사

7개 multiplex profile 목록의 중복 선언은 `scripts.gateway_topology.MULTIPLEX_PROFILES`로 모았다. preflight, restart verify, 409 verify가 같은 정본을 읽는다. 과거 `multiplex-rollback.sh`는 canonical gateway를 내린 뒤 masked individual unit을 켜려는 잘못된 복구 절차였으므로 fail-closed 안내 스크립트로 바꿨다.

그러나 rollback은 아직 완성되지 않았다. direct legacy Book 코드가 운영 E2E와 실행 가능한 snapshot보다 먼저 제거됐고, 주요 `.hermes` 경로가 상위 Git에서 ignore되어 현재 commit만으로 이전 구현을 복원할 수 없다. 이는 이전 절차 위반이며 숨기지 않는다. 따라서 현재 rollback 단위는 legacy handler 복귀가 아니라 변경 전 파일 snapshot 또는 별도 추적 가능한 commit을 만든 뒤 배포하는 것이다.

### 48.5 검증 결과와 한계

2026-09-27 Sol 재감사 결과:

```text
Book·gateway·topology·knowledge 집중 테스트: 33 passed
Book strict integration audit: PASS
Python compile: PASS
shell syntax: PASS
gateway preflight: PASS
확장 회귀: 111 passed, 1 failed
서비스 재시작: 미실행
9개 실제 Telegram E2E: 미실행
```

확장 회귀에서 발견된 chart vision invalid-response 결함은 필수 4구역 계약을 fail-closed하도록 수정했고 해당 계약 테스트가 통과했다. 남은 1건은 기존 Telegram command 9개와 Slack native slash 50개 제한의 parity 목록 불일치다. 이 작업에서 추가한 `knowledge`는 Slack에서 `/hermes knowledge` 경로로 명시해 기존 native slot을 밀어내지 않게 했다. Telegram 9개 봇 실행경로와 무관한 기존 9개 parity 불일치는 별도 범위이며, 전 범위 회귀가 완전 green이라고 보고하지 않는다.

실행 중 프로세스는 변경 전 코드를 로드한 상태다. 서비스가 active라는 사실은 새 코드 반영 증거가 아니다. 사용자 승인 없는 재시작은 하지 않았으며, 실제 9개 봇 smoke 전에는 운영 완료로 판정하지 않는다.

### 48.6 최종 배포 게이트

다음 조건이 모두 충족돼야 완료다.

1. 변경 파일의 복구 가능한 snapshot 또는 추적 commit 확보
2. 사용자가 승인한 서비스 재시작 범위 확정
3. gateway preflight와 syntax/contract test 재실행
4. Antigravity·Codex부터 순차 반영하고 `/book` smoke
5. gateway 7 profile을 profile별로 `/book` 시작·제목·취소 검증
6. 대표 profile에서 후보 선택·리포트 성공 또는 통제된 오류 검증
7. 동일 chat ID의 profile state 격리 확인
8. 중복 응답, format-specifier, 409, worker exit 로그 0건 확인
9. 실패 시 즉시 중단하고 snapshot으로 파일 복구
10. 전부 통과한 뒤에만 migration 완료 기록

## 49. Book 이후 공통 경계 재검증

Book만 공통화하고 다른 stateful 기능의 교차오염을 남기면 본질을 충족하지 못한다. 추가 조사로 gateway Chart와 Textbook의 pending state가 raw chat ID 또는 불완전한 문자열을 사용하고, chart search callback이 존재하지 않는 `_PENDING_CHART_SEARCH_CHATS`를 import한다는 사실을 확인했다.

최소 수정 결과:

- direct와 gateway의 Chart·Textbook pending key를 `feature:v2:profile:platform:chat`으로 통일
- 공용 `chart_state.json` 저장에 process file lock과 atomic replace 적용
- chart search callback은 adapter에서 state를 직접 만지지 않고 profile-stamping message handler로 재진입
- chart 일반 입력과 chart 검색 입력의 pending set을 분리
- Morning subprocess 실행·timeout·stderr 계약을 `feature_facade.morning_report` 하나로 이동
- Chart Vision 호출을 `feature_facade.chart_vision`으로 연결하고 invalid output을 fail-closed
- Investing standalone 진입점도 공통 Book dispatch를 catch-all보다 먼저 처리하고, 누락됐던 `_book_feature` 할당을 복구

이 변경은 transport handler를 없애지 않는다. Telegram reply, inline keyboard, file upload는 각 adapter가 계속 담당하고, 계산·생성·상태 범위만 공통 정본을 사용한다. 따라서 거대 dispatcher를 추가하지 않았으며 기존 부품의 책임 경계를 보존했다.

최종 집중 검증:

```text
Book/상태/knowledge/morning/vision 집중 테스트: 52 passed
Textbook/state 추가 회귀: 21 passed
확장 기능 회귀: 111 passed, 1 existing Slack parity failure
Book strict audit: PASS
py_compile: PASS
gateway preflight: PASS
운영 재시작·Telegram 9개 E2E: 미실행
```

읽기 전용 운영 대조 결과 `hermes-gateway.service` 아래 7개 profile child process와 Antigravity·Codex direct process가 모두 존재했다. `hermes-bot-worker.service`는 inactive였지만 현재 9개 Telegram 토폴로지 구성원이 아니므로 봇 9개 생존 판정에는 포함하지 않는다. 이 프로세스들은 재시작 전 코드로 실행 중이므로 새 구현의 운영 증거로 사용하지 않는다.

## 50. 배포 snapshot과 위험한 topology rollback 차단

2026-09-28 배포 대상 19개 파일을 `runtime/deploy_snapshots/20260927_150328_pre_runtime_validation`에 content hash와 함께 보관했고, snapshot 검증을 통과했다. 이 snapshot은 앞으로의 추가 변경 및 배포 실패를 복원하기 위한 기준선이다. 이미 사라진 pre-migration legacy handler를 되살리는 artifact는 아니므로, 과거 rollback 공백을 해결했다고 주장하지 않는다.

`rollback-to-per-bot-services.sh`도 `multiplex-rollback.sh`와 같이 fail-closed로 전환했다. 두 스크립트 모두 canonical gateway를 내리거나 masked individual worker를 켜지 않는다. 이는 7개 bot token의 중복 polling·409 충돌을 예방하는 안전 조치다.

새 snapshot 도구의 명시 복원은 `--restore <snapshot-id> --confirm-restore`가 함께 있을 때만 파일을 덮어쓴다. 이 작업에서는 restore를 실행하지 않았다.

## 51. 운영 반영 증거와 남은 E2E 게이트

2026-09-28 사용자 승인으로 다음 순서의 서비스 반영을 완료했다.

- Codex direct: `hermes-codex-bot.service`가 00:21:07 KST에 새 PID로 기동하고 polling loop를 시작했다.
- gateway multiplex: `hermes-gateway.service`가 01:38:42 KST에 기동했고, 7개 profile child process가 모두 생성됐다.
- Antigravity direct: `hermes-antigravity-bot.service`가 01:38:53 KST에 새 PID로 기동하고 polling loop를 시작했다.
- gateway 7개와 direct 2개의 Telegram `getMe` 인증은 모두 HTTP 200이었다.
- 해당 기동 구간 journal에는 409, worker exit, traceback, startup failure가 없었다.

이는 새 파일을 읽는 9개 실행면의 기동·인증 증거다. 그러나 Bot API `getMe`와 polling 시작 로그는 사용자가 보낸 `/book` 업데이트가 공통 adapter를 거쳐 응답으로 돌아오는지를 증명하지 않는다. 현재 저장소에는 사용자 명령을 안전하게 대행해 9개 계정의 응답을 수집하는 E2E harness가 없으므로, 다음 완료 게이트는 각 계정의 실제 `/book` 시작·제목·`/cancel` 응답 증거를 확보하는 것이다. 그 전에는 migration 완료로 표기하지 않는다.
