# Hermes 장기 구조 개편 실행 런북

작성일: 2026-09-19. 이 문서는 다음 세션의 Hermes 봇이 전수 조사 결과를 실제 변경 작업으로 이어가기 위한 실행 인수인계다.

최신 진행: F01·F02·F05·F06·F09·F10·F12·F13·F14/F15/F21/F24·F16/F17·F18·F20·F25·F26는 CODE_DONE_RUNTIME_PENDING이며, F03/F04는 malformed assistant message 사전 차단과 news 후보 소진 503의 실제 복구까지 진행했다. F07/F08은 sentinel mutation 제거와 예약 owner 출처 기록까지 진행 중이다. F22는 5434 PostgreSQL 16과 5435 PostgreSQL 18의 실제 격리 restore·대표 조회까지 통과했다. F19는 news E2E의 5434 event/5435 concept 함수 표기를 실제 owner로 정정했다. 5434의 host PostgreSQL 18 client와 server PostgreSQL 16 dump format 불일치를 재현했고 backup client를 실행 컨테이너로 수렴했다. NAS는 별도 CIFS 저장소이나 기존 5434 NAS dump는 변경 전 format이라, 다음 자연 backup의 새 NAS 원본 restore가 남아 있다. 2026-09-20 10:30 KST에는 F19 DB 목적 수정 후 compound-learning 자연 timer가 exit 0으로 통과했고, active decision-outcome의 replay bridge도 5435 목적 설정으로 수렴했다. news E2E 15:00 KST와 이어지는 health checker, auth sync의 cron/timer 출처 대조 및 공통 3단계 maintenance owner 수렴, owner freshness, 5435 coverage, voice cron 대표 실행, 새 NAS PostgreSQL restore 확인이 남아 있다.

## 1. 설계와 근거 위치

| 목적 | 정본 |
|---|---|
| 전체 결론과 읽는 순서 | `/home/fred9303/.hermes/docs/architecture/2026-09-19-hermes-audit/README.md` |
| 목표 구조와 변경 단계 | `/home/fred9303/.hermes/docs/architecture/2026-09-19-hermes-audit/DESIGN.md` |
| F01~F26 상세 | `/home/fred9303/.hermes/docs/architecture/2026-09-19-hermes-audit/FINDINGS.md` |
| 실제 unit·cron·DB·파일 조사표 | `/home/fred9303/.hermes/docs/architecture/2026-09-19-hermes-audit/INVENTORY.md` |
| 근거와 재조사 방법 | `/home/fred9303/.hermes/docs/architecture/2026-09-19-hermes-audit/EVIDENCE.md` |
| 목표 OWNER/READ/WRITE | `/home/fred9303/.hermes/docs/architecture/2026-09-19-hermes-audit/OWNERSHIP.yaml` |

문서와 현재 코드가 다르면 현재 코드를 확인한다. 코드와 runtime이 다르면 runtime을 우선한다. 2026-09-19의 수치와 active 상태는 당시 관측값이지 영구 상태가 아니다.

## 2. 다음 봇의 시작 절차

1. 최상위 `AGENTS.md`와 수정 대상 아래의 `AGENTS.md`를 먼저 읽는다.
2. `git status --short`로 기존 사용자 변경을 확인하고 덮어쓰지 않는다.
3. 이 런북에서 상태가 `READY`인 가장 앞 작업 하나만 선택한다.
4. 해당 FINDINGS 항목과 연결된 코드·근거를 다시 확인한다.
5. systemd, process, DB는 먼저 읽기 전용으로 재확인한다.
6. 구현 전에 실패를 재현하는 작은 계약 fixture를 만든다.
7. 해당 책임 경계만 수정하고 검증한다.
8. 아래 진행표와 `governance/SESSION_RESUME.md` 맨 위에 결과·검증·미완료 사항을 기록한다.

여러 봇이 동시에 작업한다면 같은 파일을 만지는 항목을 병렬 실행하지 않는다. 기존 coordination lock과 profile session worklog에서 작업 소유자를 확인한다. 진행 중인 항목이 있으면 다음 독립 항목으로 이동하거나 기다린다.

## 3. 공통 금지사항

- `systemctl --user restart hermes-antigravity-bot.service` 실행 금지
- `pkill -f "profiles/hermes_antigravity_bot/bot.py"` 실행 금지
- 사용자 승인 없이 운영 DB write, schema migration, cron·timer 활성화/비활성화 금지
- 여러 finding을 한 번에 고치는 대규모 리팩터링 금지
- 새 daemon, DB, router, manager, registry, 범용 wrapper 추가 금지
- 실패를 빈 dict, `None`, 성공 문자열 또는 fallback 결과로 숨기기 금지
- 현재 사용 여부를 확인하지 않은 코드·table·container 삭제 금지
- 테스트를 위해 실제 Telegram 전송이나 유료·외부 LLM 호출 금지

봇 파일을 수정했다면 현재 세션에서는 `py_compile`까지만 수행한다. 서비스 재시작과 Telegram 실응답 검증은 별도 운영 단계로 남긴다.

## 4. 작업 단위와 순서

상태 값은 `READY`, `IN_PROGRESS`, `DONE`, `BLOCKED`만 사용한다. 운영 확인 전 DONE으로 승격하지 않는다. 사용자의 단계별 계속 진행 지시에 따라, 코드 검증이 끝난 항목의 운영 확인을 기록한 채 운영 반영에 의존하지 않는 다음 코드 작업을 진행할 수 있다. 실제 선행 데이터·설정 변경이 필요한 항목은 완료 조건을 충족할 때까지 기다린다.

| 순서 | 작업 | 상태 | 수정 경계 | 완료 조건 |
|---:|---|---|---|---|
| 1 | F01 교재 진입점·반환 계약 | IN_PROGRESS | textbook service·builder·세 caller | CODE_DONE_RUNTIME_PENDING: 계약 11개·Gateway 통합 3개 통과, 운영 확인 대기 |
| 2 | F02 차트 비전 공개 계약 | IN_PROGRESS | chart vision scanner·직접 caller | CODE_DONE_RUNTIME_PENDING: 계약·통합 13개 통과, 운영 이미지 품질·전송 확인 대기 |
| 3 | F10 비교 차트 문법·import | IN_PROGRESS | compare_delivery와 직접 caller | CODE_DONE_RUNTIME_PENDING: 비교 delivery 통합 3개 통과, 운영 확인 대기 |
| 4 | F05 DB override | IN_PROGRESS | `libs/core/db_config.py`와 직접 테스트 | CODE_DONE_RUNTIME_PENDING: 목적별 env override fixture 3개 통과, 실제 5434/5435 identity·worker 확인 대기 |
| 5 | F12 source 정규화 | IN_PROGRESS | 같은 db_config의 normalizer | CODE_DONE_RUNTIME_PENDING: canonical·alias·unknown fixture 3개 통과, writer canary 대기 |
| 6 | F25 판단 평가 시점 | IN_PROGRESS | decision outcome evaluator | CODE_DONE_RUNTIME_PENDING: 고정 날짜 fixture 2개 통과, 신규 queue·outcome canary 대기 |
| 7 | F16/F17 기술분석 결과 계약 | IN_PROGRESS | result·registry·engine·한시 wrapper | CODE_DONE_RUNTIME_PENDING: confidence·명시 registry 계약 2개 통과, 실제 차트 품질·TypeError 경계 확인 대기 |
| 8 | F18 일반 DB 세션 DDL 경계 | IN_PROGRESS | database·직접 startup caller | CODE_DONE_RUNTIME_PENDING: 일반 session DDL 경계 2개 통과, 제한 권한 canary·migration 확인 대기 |
| 9 | F03/F04 LLM 정책 정본 | IN_PROGRESS | providers·routing·dispatcher·proxy | catalog 정본·budget 경계 진행. 실제 proxy 시퀀스 fixture 미완료 |
| 10 | F09 pipeline 상태 의미 | IN_PROGRESS | meta loop와 기존 health 조회 | CODE_DONE_RUNTIME_PENDING: 위임 DELEGATED 계약 2개 통과, owner freshness 확인 대기 |
| 11 | F07/F08 실행·복구 owner | IN_PROGRESS | timer·cron·sentinel | CODE_DONE_RUNTIME_PENDING: sentinel mutation 제거, 예약 중복·두 운영 주기 관측 대기 |
| 12 | F13/F18 쓰기·schema 경계 | IN_PROGRESS | concept writer·migration·DB session | CODE_DONE_RUNTIME_PENDING: concept ID writer 공통화, schema migration·기존 ID 후보 확인 대기 |
| 13 | F14/F15/F21/F24 지식·fact 연결 | IN_PROGRESS | 기존 5435 writer·교육·학습·조사 fact 경계 | CODE_DONE_RUNTIME_PENDING: 연결 계약 3개·fact 상태 계약 2개 통과, 5435 coverage·orphan read-only 확인 대기 |
| 14 | F20/F26 검증된 축소 | IN_PROGRESS | F20 wrapper·F26 read-only 분류 | 코드·분류 완료, 모든 소비자 이전·대표 운영 주기 통과 후 제거 |
| 15 | F22 실제 restore drill | IN_PROGRESS | 기존 5434/5435 backup/restore 스크립트 | 양 DB 격리 복원·대표 조회 통과. 수정 후 새 5434 NAS 원본 restore·RTO/RPO 기록 대기 |

각 작업의 코드 검증 후 다음 작업의 의존성을 확인하고 READY로 연다. 운영 확인이 남은 작업은 IN_PROGRESS와 CODE_DONE_RUNTIME_PENDING 메모를 유지한다. 하나의 수정이 다음 작업과 같은 파일을 건드리더라도 다음 finding까지 함께 완료 처리하지 않는다.

`/set` 개인화 설정은 지정된 구현 파일과 handler가 발견되지 않은 상태다. 이번 개편에서 임의로 새 기능을 만들지 않는다. 존재 여부와 사용자 노출 상태를 정확히 표시하고, 별도 기능 요청이 있을 때 구현한다.

## 5. 첫 작업 F01의 구체적 실행 지시

목표는 새로운 교재 생성기를 만드는 것이 아니라 기존 정본을 다시 연결하는 것이다.

현재 증거:

- 세 caller는 `process_youtube_textbook`을 import한다.
- `youtube_textbook_service.py`에는 `build_and_deliver_textbook`만 있다.
- service는 `status=success`, `markdown_path`를 기대한다.
- builder는 `stage=completed`, `path`를 반환한다.
- 정본 builder는 `scripts/knowledge_base/textbook_builder.py`, 규칙은 `knowledge/textbooks/TEXTBOOK_RULES.md`다.

실행 순서:

1. `FINDINGS.md`의 F01과 `evidence/contract_probes.json`을 읽는다.
2. 세 caller가 실제로 사용하는 인자와 기대 결과를 표로 만든다.
3. 외부 LLM·Telegram을 호출하지 않는 fixture로 현재 실패를 재현한다.
4. service 공개 함수 하나와 결과 필드를 확정한다.
5. builder 성공, 검증 실패, PDF/MD 누락, Telegram 전달 실패를 서로 다른 상태로 표현한다.
6. 세 caller를 공통 service에 연결한다.
7. 수정한 Python 파일을 `py_compile`하고 계약 테스트를 실행한다.
8. 실제 봇은 재시작하지 않는다. 운영 실응답 검증 필요 상태를 인수인계에 남긴다.

F01 완료 판정:

- 함수 import만 성공하는 것으로 끝내지 않는다.
- builder 성공 결과가 service에서 실패로 바뀌지 않는다.
- 생성 성공과 전달 성공이 구분된다.
- 실패 결과를 완료로 보고하거나 Telegram에 성공처럼 보내지 않는다.
- 9개 필수 섹션, 원문 근거, 화자 귀속, 투자 안전 검증을 우회하지 않는다.

## 6. 작업별 검증 원칙

각 작업은 다음 네 수준을 순서대로 통과한다.

1. 계약: 입력·출력·상태·예외를 fixture로 검증한다.
2. 통합: 실제 caller가 공통 진입점을 사용하는지 확인한다.
3. 정적 안전: 수정 파일 문법, import, 설정 schema를 확인한다.
4. 운영 확인: 허용된 다음 운영 창에서 log·DB·artifact·전달 결과를 확인한다.

1~3이 통과해도 서비스 재시작이 금지된 세션이면 `CODE_DONE_RUNTIME_PENDING`으로 기록한다. 이 값은 진행표의 공식 상태가 아니라 완료 메모다. 실제 운영 확인 전에는 최종 `DONE`으로 바꾸지 않는다.

DB 변경이 필요한 작업은 additive migration, 신규 writer, 검증/backfill, 구 writer 차단, 구 schema 제거 순서를 지킨다. 5434와 5435를 분산 transaction으로 묶지 않는다.

## 7. 완료 기록 형식

2026-09-20 추가 기록: F11 차트 전달은 네 개 정본 산출물(주봉·일봉·4시간봉 PNG, PDF)의 fresh/non-empty 검증을 공통 함수로 통일했다. F19는 운영 DB와 지식 DB를 목적 문자열로 선택하는 최소 dispatch를 추가했다. 계약·회귀 35개, 수정 파일 문법 검사, restore drill shell 문법 검사를 통과했다. 이후 F03/F04의 실제 gate 검증에서는 NVIDIA `super-120b` HTTP 200, 5434 event 생성, 5435 concept 저장, cleanup을 17.4초에 모두 통과했고 health checker도 exit 0이었다. bot·gateway·DB service 재시작과 timer 변경은 없었다.

작업을 끝낸 봇은 이 파일의 진행표를 갱신하고 아래 형식으로 `governance/SESSION_RESUME.md` 맨 위에 기록한다.

```text
### YYYY-MM-DD Hermes 구조 개편 Fxx
- 상태: DONE | CODE_DONE_RUNTIME_PENDING | BLOCKED
- 변경: 실제 변경한 책임 경계와 파일
- 검증: 실행한 명령과 결과
- 운영 확인: 확인한 log/DB/artifact 또는 남은 확인
- 되돌리기: 되돌릴 파일·설정·migration
- 다음 READY: Fxx 한 개
```

발견한 새 문제는 기존 F01~F26에 포함되는지 먼저 확인한다. 포함되면 별도 manager나 registry를 만들지 말고 해당 finding의 증거를 보강한다. 포함되지 않고 반복 가능성과 영향이 확인된 경우에만 새 finding을 추가한다.

## 8. 설계 완료 조건

모든 코드가 깔끔해지는 것을 완료 기준으로 삼지 않는다. 다음이 확인되면 개편 목표를 달성한 것이다.

- 사용자 진입점이 공통 계약 하나를 사용한다.
- 모델 catalog, routing, concept ID, schedule, recovery의 쓰기 owner가 각각 하나다.
- 실제 상태는 systemd·DB row·검증된 artifact·전달 영수증에서 읽는다.
- 뉴스·YouTube·Telegram·NAS 자료가 원본 근거와 함께 기존 지식에 연결된다.
- 판단과 전략 개선에는 결정 시점이 고정된 평가 결과만 사용한다.
- 반복 장애는 회귀 테스트·검증 규칙·운영 규칙 중 가장 작은 적합한 형태로 남는다.
- 백업은 실제 격리 복원으로 검증된다.
- 이전 구조의 제거는 소비자 이전과 운영 관측 뒤에만 수행된다.
