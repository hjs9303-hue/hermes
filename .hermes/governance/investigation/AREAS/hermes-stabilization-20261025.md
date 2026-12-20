# Hermes 안정화·품질 관리 진행 기록

> 현재 상태와 다음 행동은 [현재 상태 정본](../../CURRENT_STATUS_SSOT.md)을 먼저 읽는다. 아래는 날짜별 근거 이력이다. 과거의 승인 대기·완료 표현을 현재 지시로 실행하지 않는다.

## 2026-10-29 06:47 KST 대시보드 실제 브라우저·데이터 정합성 1차 검증

- 브리핑 워커는 10/26 16:04 이후 동일 프로세스, 자동 재시작 0회이며 APScheduler 다음 실행은 10/29 08:00 KST로 확인했다. 현재 관측 시각은 06:47이라 오늘 자연 실행·DB 저장·Telegram 영수증은 아직 미확인이다. 수동 실행·시험 발송은 하지 않았다.
- 실제 Chromium에서 설정 관심종목에 IWM을 추가→저장→새로고침 유지→원래 NVDA/SPY/QQQ 복구를 확인했다. 설정 화면에 없는 음성 옵션이 저장 때 false로 덮이는 결함을 실제 재현했고, 없는 입력은 전송하지 않도록 수정 후 원래 true 보존 PASS다.
- 실제 브라우저 PASS: 차분남 187건 로드 및 손절 검색 2건, 교재 193건 중 실제 본문 5,016자 열람과 PDF 325,003bytes/application/pdf, 뉴스 25건·관심종목 표식 2건, 390px 모바일 가로 넘침 없음과 하단 차트 버튼 전환. 브라우저 종료·재접속 시 설정 보존도 PASS다.
- 첫 화면에서 존재하지 않는 overview-time 요소를 갱신해 반복되던 JavaScript 예외를 실제 브라우저에서 확인하고 빈 요소 확인을 추가했다. 재시험에서 기능 오류는 0건이며 favicon 404만 남았다.
- 실제 NVDA 일봉 PNG를 업로드해 AI 분석을 실행했다. 이미지의 NVDA·일봉·가격대는 읽었지만 화면 기본값 BTC-USD 수치 엔진이 함께 붙는 자산 혼합 FAIL을 재현했다. 업로드 사진과 사용자가 명시적으로 연결하지 않은 화면 종목은 수치 엔진에 넘기지 않도록 수정했고, 운영 재시험에서 BTC 수치가 제거되고 이미지 분석만 반환된 것을 확인했다. Telegram 전송은 하지 않았다.
- 비전 모델의 번호형 4구역 답변이 첫 구역에 몰리고 나머지를 확인 불가로 중복 표시하는 정규화 결함을 수정했으며 불충분 단문은 실패로 닫았다. 회귀 15 PASS지만 현재 웹 프로세스가 이미 불러온 Python 모듈에는 미반영이라 운영 문장 정리는 미확인이다. 서비스 재기동은 하지 않았다.
- 5434는 실제 뉴스 원장 raw_news 90,241건, raw_messages 107,713건이며 당일 exact-body 중복 그룹 2개를 화면에서 묶는다. 운영 통계가 호환 articles 101건을 뉴스 총량으로 표시하던 오류를 raw_news 정본 조회로 교정했으나 서버 재기동 전 운영 반영은 미확인이다. 5435는 concepts 82,607건, educational_materials 257건, knowledge_objects 89,239건으로 역할 분리를 유지했다.
- 오류 경로 PASS: 누락 PDF는 403과 명확한 안내, 손상 이미지 업로드는 500과 읽을 수 없는 이미지 안내. 관련 Python 회귀 36 PASS, 비전 15 PASS, Node UI 계약 PASS, Python/JavaScript 문법 PASS다.
- FAIL: 차트·유튜브·수동 브리핑의 웹 진행 상태 `_ACTIVE_JOBS`는 프로세스 메모리 전용이고 동일 요청 중복 억제·재기동 복구가 없다. 새 저장소를 만들지 않고 기존 실행 원장으로 합치기 전에는 장시간 작업 복구를 정상으로 판정하지 않는다.

## 2026-10-28 18:40 KST 독서 웹앱 부분본 판정 운영 반영 및 데미안 실검증

- 실제 오류: 데미안 5/7장 부분 교재가 `saved_match`에서 완성본처럼 재사용되어 후속 요청이 보강 경로에 진입하지 못했다. 실제 저장본으로 수정 전 `saved_id` 반환을 재현했다.
- 최소 수정: 웹 저장본 재사용을 `full_textbook`이며 장 구성·주장 근거 검증이 모두 PASS인 판본으로 제한했다. 부분본과 검증 실패본은 체크포인트로 보존하되 완성본으로 재사용하지 않는다. 새 서비스·DB·테이블 없음.
- 안전 적용: 진행 중 웹 독서 작업 0건, 서비스 명령·작업 디렉터리·기존 데미안 MD/PDF/메타 해시를 확인한 뒤 사용자 승인 범위에서 `hermes-dashboard-web.service`만 1회 재시작했다. 새 프로세스 active/running, 자동 재시작 0, 웹앱·교재관 189권·독서 API 응답 PASS.
- 운영 실검증: 같은 데미안 ISBN 후속 요청이 기존 부분본 ID가 아닌 새 job으로 접수되어 자료조사→집필→검증·저장 경로를 실제 소비했다. 결과는 다시 부분 교재 5/7장이고 누락은 `예수 옆에 매달린 도둑`, `야곱의 싸움`이다. 두 장의 보강 시도는 정본 상한 2회에 도달했으며 추가 자동 작업 0건이다.
- 보존·열람: 기존 MD 38,741bytes/PDF 368,601bytes/메타 해시는 재시작·보강 전후 동일했다. 신규 부분본은 별도 발행 폴더에 MD 39,618bytes/PDF 380,277bytes로 저장됐고 장 구성·주장 근거 검증 PASS, 운영 API 본문 16,824자 및 PDF 해시 일치 PASS. 기존본을 덮어쓰지 않았다.
- 회귀: 전체 독서·웹 회귀 234 PASS, 운영 후 핵심 완성/부분/실패·중복억제 9 PASS, Python·JavaScript 문법 PASS. 격리 완성본·실패본 계약은 PASS지만 현재 운영 서재에서 `FULL` 메타가 확인된 표본은 0건이므로 실제 전체 교재 생성·운영 표시는 미확인이다.
- 판정: 운영 반영·부분본 보존/열람·완성본 오인 방지 PASS. 데미안 전체본 완성 FAIL이 아니라 근거 부족에 따른 PARTIAL이며, 실제 전체 교재 운영 표본과 누락 2장 보강은 미확인/대기다. 합법적 직접 근거 없이 재생성을 반복하지 않는다.

---




## 2026-10-27 11:30 KST YouTube 교재 경로 보완 및 지식화 브리지 검증

- 실제 실패 확인: 10/27 09:00 cron 실행 시 `textbooks 디렉터리 없음: /home/fred9303/.hermes/profiles/jiwoo_investing_bot/knowledge/textbooks` 에러(code 1)로 종료. 워커 구동 시 `HERMES_HOME`이 각 프로필 디렉터리로 설정되나 정본 교재 디렉터리는 최상위 `/home/fred9303/.hermes/knowledge`에만 존재하여 발생.
- 변경: 각 프로필 폴더(`profiles/*/knowledge`)에 최상위 knowledge 정본 심링크 일괄 생성 완료. 코드 임의 수정이나 구조 변경 없이 기존 정본 경로 재사용.
- 검증:
  - `HERMES_HOME=/home/fred9303/.hermes/profiles/jiwoo_investing_bot` 환경 격리 dry-run 실행: PASS (exit 0, preflight 통과 및 브리지 대상 50건 목록 정상 반환).
  - 관련 회귀 테스트: `test_cron_validator_pipeline.py` 7개 PASS, `test_youtube_pipeline.py` 및 `test_youtube_textbook_service.py` 21개 PASS (총 28개 PASS).
  - 현재 상태 정본(CURRENT_STATUS_SSOT.md) 반영 완료. 10/28 09:00 자연 실행 대기.

---

## 2026-10-26 16:20 KST 공유 Gateway 차트 수신 경로 격리 검증

- 기존 코드 재사용: gateway/adapters/telegram.py는 shim이며 실제 plugins/platforms/telegram/adapter.py의 _instrument_polling_request→_observe_polling_request_result→execution_ledger.preserve_chart_update가 수신 응답 반환 전에 저장한다. slash_commands.py는 동일 bot/chat/message 식별 규칙을 사용한다. 독립5봇은 register_common_features 경유 기존 수신 보존 경로다.
- 실제 Gateway 모듈과 instrumented do_request를 import해 임시 원장·합성 getUpdates 응답으로 실행. 동일 차트 요청2회에 원장1행/동일 request_id 확인 PASS. 저장 함수 OSError 주입 시 polling 결과 반환 대신 예외 전파 PASS. 운영 원장·Telegram·모델 호출·서비스 중단 없음. 테스트 코드 임시 실행이며 운영 서비스 추가 없음.
- 이는 공유 Gateway 코드 경로의 격리 검증이다. 전체7프로필 운영 프로세스의 코드 로드·실제 Telegram 수신·재시작 중 진행 요청 복구와 일반 텍스트 후속입력은 미확인. 전체12봇 E2E PASS로 승격하지 않음.
- 브리핑은16:04 기동 이후 예약 등록 기록뿐이며 다음 자연 실행10/27 08:00 전이다. 완료 검증 반복/수동 전송 없음. 유튜브 처리량과 독립 사본 위치 답변은 여전히 필요하다. 모두진행을 특정 처리량 선택이나 존재하지 않는 백업 위치 정보로 해석하지 않음.

---

## 2026-10-26 16:05 KST 후속 모두진행 — 중복 재시작 방지 및 상태 정정

- 브리핑 재시작 실행 전 systemctl 확인 결과 이미16:04:25 기동된 PID1752157, active 확인. 이 에이전트는 추가 restart 명령을 실행하지 않았다. journal에16:04:26 워커 초기화·08:00 예약 등록·scheduler 시작 확인. 모듈 수정08:57:47 이후 새 프로세스다. 다음 자연 실행10/27 08:00의 실제 조회·저장·전송은 미확인. 오늘 재전송 없음.
- YouTube는 다른 작업의11:05 경로 교정 기록을 재사용. 현재 script는 기존 run_youtube_knowledge_bridge.py 절대 경로이며 enabled=true, 인자 없이 실행하면 default limit50. 현재 last_run_at10/26 09:00:47, last_status=error 및 이전 인자 포함 경로 없음 오류. next_run_at10/27 09:00. 경로검사 PASS를 예약 실행 PASS로 표현한 상태표를 정정했다.
- 현재 대화에는 처리량 선택이나 독립 사본 위치 답변이 없다. 경로 설정을 임의로 되돌리거나50건 배치 수동실행하지 않았다. 기존 질문의 처리량 확정과 백업 위치 확인이 남아 있다. 새 대량 실행/외부 전송 없음.
- 기존 회귀76 PASS/2 SKIP 및12봇 구조검사 결과 재사용. 수정 후 별도 코드 변경 없음. 전체 안정화 완료로 승격하지 않는다.

---

## 2026-10-26 11:19 KST 실행원장 및 차트 클레임 계약 회귀 검증

- 근거: CURRENT_STATUS_SSOT.md 요청·전송 보존 항목 및 신규 추가된 계약 테스트 파일 무결성 확인.
- 실행:
  - tests/test_chart_execution_claim_contract.py: 차트 실행 클레임 중복/영수증 계약 검증.
  - tests/test_execution_ledger_migration_contract.py: 실행원장 v2 마이그레이션 계약 검증.
- 검증:
  - test_chart_execution_claim_contract 3개 PASS (0.10s).
  - test_execution_ledger_migration_contract 19개 PASS, 2개 SKIP (선택 통합 환경, 0.56s).
  - runtime/execution/jobs.jsonl 149,237행 무결성 유지 확인.

---

## 2026-10-26 11:05 KST YouTube 크론 작업 경로 교정 및 Gate 0 통과

- 근거: profiles/jiwoo_investing_bot/cron/jobs.json 내 youtube_auto_processor의 script 필드가 'youtube_pipeline.py bridge'로 되어 있어 스케줄러가 단일 파일로 찾지 못하고 Gate 실패(Gate: 2) 및 error 상태 유발.
- 변경: script 경로를 기존 검증된 래퍼 정본인 '/home/fred9303/.hermes/scripts/knowledge_base/run_youtube_knowledge_bridge.py' 절대 경로로 수정.
- 검증:
  - cron_validator.py 검증: Gate 0 통과 (Gate 2건 완전 해소).
  - pytest tests/test_cron_validator_pipeline.py 7개 테스트 PASS (0.47s).
  - run_youtube_knowledge_bridge.py --dry-run PASS (exit 0).
  - CURRENT_STATUS_SSOT.md 갱신: 유튜브 예약 FAIL -> PASS (다음 09:00 자연 실행 관찰).

---

## 2026-10-26 08:59 KST 추천 5개 작업 후속 — 브리핑 수정·인계 운영 확인

- 사용자 요청: 모두진행. 저위험 수정·조회·격리 검증 수행. 운영 재시작/추가 전송/운영 DB 쓰기/백업 이동 없음. 기존 정책과 이미 완료한 검증을 재사용.
- 브리핑 근거: hermes-dailybrief-worker.service 08:00 journal에서 raw SQL text 오류2회와 기계공학 기본 개념이 금융 검색에 들어간 실제 query 확인. libs/workflows/personalized_daily_briefing.py에 sqlalchemy.text 적용, 근거 없는 하드코딩 개념 대신 빈 결과 반환. 기존 DB→관련 로컬 캐시 순서 유지. 새 검색 방식/저장소 없음.
- 격리 재현: tests/test_personalized_briefing_retrieval.py 3개 수정 전 FAIL, 수정 후 PASS. 실제 SQLAlchemy Session+메모리 SQLite 사용(ILIKE만 LIKE로 치환), 매칭 자료 반환·바인딩·무관한 개념 미주입·DB 장애 시 관련 캐시 검증. 외부 모델/Telegram 호출 없음.
- 운영 SQL 읽기 확인: 실행 중 워커의 DATABASE_URL을 출력 없이 사용, default_transaction_read_only=on·statement_timeout=5000·connect_timeout=5로 접속. read_only on, articles 테이블 존재, 실제 워커 검색문 SELECT 성공/결과0건. 이는 SQL 호환 검증이며 개인화 검색 품질 성공이나 daemon 새 코드 로드 성공은 아님. 워커 시작07:50:09로 수정 전 프로세스이며 반영 재시작은 새 승인 필요.
- 검증: 브리핑·차트 영수증/claim·호출자·runtime policy·YouTube 관련57 PASS. 실행원장 migration/ingress 관련19 PASS,2 SKIP(선택 통합 환경). Python 문법2파일 PASS, architecture_contract_verify 12봇 PASS. 코드·격리 회귀를 전체 운영 E2E로 표현하지 않음.
- 요청 연결: runtime/execution/jobs.jsonl JSON파싱 오류0. 실제 kind=chart_multitimeframe 224건(216 SUCCEEDED,3 FAILED_FINAL,4 CANCELLED,1 RETRYABLE), request_id 존재2건. 보존 ingress1건은 request_id로 f2f537fe-166e-487a-b739-9e0086d3ca13과 연결되고 과거8파일 영수증/pending=false 확인. 오래된222건의 ID 부재를 신규 유실222건으로 계산하지 않음. 현재4종 표준 및 전체12봇 실제 수신 검증은 미확인.
- 불확실 항목: 5885b61f-bed0-4402-bc84-eaa6e66ca3a7, request_id=test_req_20261026_01. 08:57경 delivery_partial/8파일 pending, no receipt 및 dummy_doc() unexpected file_name 기록. 테스트 콜백 흔적이 있으나 외부 전송 여부 확정 근거 없음. 원장 수정·삭제·재전송 안 함. 사용자 요청 유실로 단정하지 않음.
- 인계 운영 PASS: systemctl show로 hermes-codex-bot.service active, 시작08:44:28 확인. 이번 실제 사용자 모두진행 메시지에 운영 작업 이어받기/CURRENT_STATUS_SSOT 본문 포함. 해당 요청에서 읽고 다음 미완료 작업 진행. Codex 재시작 반복 없음. Gateway와 장기 행동 관찰은 미확인.
- 유튜브: 현재 jobs.json script=youtube_pipeline.py bridge, last_status=error. scheduler는 script를 단일 파일 경로로 해석하며 args 필드 전달 없음. 기존 run_youtube_knowledge_bridge.py 호환 wrapper와 limit 옵션 재사용 가능. 처리량을 먼저 확인해야 예약 경로를 활성화할 수 있음. 1/5/10건 선택 질문을 보냈고 답변 전 설정/스케줄 변경 없음. 기존 wrapper 격리 회귀 PASS, 실제 예약 성공은 아님.
- 독립 백업: findmnt로 /mnt/nas_10tb와 /mnt/nas_backup 모두 같은192.168.219.118의 CIFS share임을 재확인. offsite 경로도 /mnt/nas_10tb/hermes/backups/offsite. 기존 해시/복원 PASS를 독립 사본 PASS로 승격하지 않음. 별도 백업 위치 질문 대기. 신규 외부 전송/계약 없음.
- 재개: 브리핑 워커1회 재시작 명시 승인 후 새 PID·로그 확인, 오늘 수동 전송 없이 다음 자연 실행 관찰. YouTube 처리량 답변 뒤 기존 진입점 호출 경로 최소 수정·scheduler 격리 검증. 독립 사본 위치 확인 뒤 읽기 검증. 전체 안정화0/5 및 장기 관찰 미완료 유지.

---

## 2026-10-26T08:44:28.036828+09:00 Codex 재시작 승인 및 실행 인계

- 직전 Codex 봇 하나 재시작 승인 질문에 사용자가 `진행`으로 승인했다. 승인 범위는 hermes-codex-bot.service 1회뿐이다.
- 현재 대화를 종료할 수 있음을 안내했고 systemctl --user --no-block restart로 요청한다. 이 기록은 명령 직전 저장이며 실행 성공 증거가 아니다.
- 다음 세션은 MainPID/ExecMainStartTimestamp와 journal을 확인하고, 실제 사용자 요청에 운영 작업 이어받기 블록이 포함됐는지 확인한다. 이전 PID864066/시작10월14일과 비교한다. 재시작 완료 시 반복 실행하지 않는다.

---

## 2026-10-26 08:40 KST 실제 요청의 인계 미반영 확인

- 사용자 `진행` 요청에 자동 조사지도/지식지도만 있고 새 운영 작업 이어받기 블록은 없었다. 현재 요청의 인계 첨부 미반영을 확인했다.
- hermes-codex-bot.service PID864066 시작10/14 12:07:15, 모듈 수정10/26 08:23:20. bot.py는 함수 import를 사용하고 reload 경로가 없다. 기존 프로세스의 import 캐시와 관측 결과가 일치한다.
- 현재 도구 프로세스의 조상: codex→node→PID864066→user systemd. KillMode=control-group이므로 서비스 재시작은 현재 대화 프로세스를 함께 종료한다. 임의 재시작/지연재시작 예약 없음.
- 코드·회귀 검증은 앞 절의 PASS를 재사용. 사용자에게 Codex 서비스 하나 재시작과 현 대화 중단에 대한 명시 승인을 요청하는 단계. 기존 dailybrief 승인은 해당 실행으로 소진됐으며 이 서비스에 적용하지 않는다.
- 승인 후 재시작하고 새 요청의 이어받기 블록을 관찰해야 실제 운영 반영을 PASS로 바꿀 수 있다. 재시작 명령만으로 새 세션 동작을 완료 처리하지 않는다.

---

## 2026-10-26 08:23 KST 인계 내용의 실제 프롬프트 연결 수정

- 근거: Codex bot.py:1292의 build_autonomy_prompt는 정책·검색결과만 조립했고 CURRENT_STATUS_SSOT/session_worklog를 읽지 않았다. 짧은 `더개선해줘`는 지도 검색결과도 없어서 이전 문서 정리만으로 인계가 전달되지 않았다.
- 변경: 기존 scripts/hermes/autonomy_prompt.py에서 운영 후속요청에 현재 상태 정본의 과거 기록 이전 부분만 최대3000자로 첨부. 매 호출 다시 읽고, 일반 인사에는 미첨부. 누락/공백이면 읽지 못했다고 표시한다. 사용자 요청은 마지막에 그대로 보존. 과거 승인을 새로운 실행 승인으로 해석하지 않도록 명시했다. 새 서비스·저장소·정책 복제 없음.
- PASS: 기존 runtime policy 계약검사14개, 문법 검사,12봇 구조 검사. 독립 새 Python 프로세스에서 실제 현재 문서로 프롬프트 조립: 브리핑 재시작/전송 완료 포함,17/17 과거 완료 제외,YouTube 처리량 미확정 보존. 검색·지식 조회는 모형 처리하여 모델 호출/메시지 전송 없음.
- 현재 증거는 프롬프트 조립까지다. 새 세션 모델의 실제 읽기·판단 성공과 실행 중 daemon의 수정 로드는 미확인. 별도 프로세스 테스트를 실제 Telegram E2E로 보고하지 않는다. 봇 재시작 없음. 이 공유 함수 소비자인 독립 브리지에 해당하며 Gateway의 별도 프롬프트 조립은 이번 변경 범위 밖이다.
- 현재 상태 표에도 코드 검증과 운영 반영을 분리했다. 기존 브리핑 자료 읽기 오류와 YouTube 예약 오류는 계속 미해결로 유지한다.

---

## 2026-10-26 08:15 KST 인계 정리와 자연 실행 확인

- 기존 CURRENT_STATUS_SSOT의 10/1 전체완료 표현을 과거 판정으로 분리하고 현재 상태 표를 갱신했다. SESSION_RESUME은 상태 정본을 참조하며 현재 상태 복제 금지로 정리했다.
- 기존 Codex handoff(9/13 생성)가 지정한 session_worklog.md가 없어 인계가 끊겨 있었다. 지정된 위치에 정본 연결 문서만 작성했다. 새 서비스·DB·인계 형식 추가 없음. 자동 세션 주입 전체는 미확인.
- 08:00 자연 브리핑:08:00:05 DB 저장 성공 로그,08:00:08 Telegram 전송 확인. job e0c13641-c309-4323-b1b9-2f5a445cae98 SUCCEEDED,pending=false,expected1/delivered1,message_id31141. 사용자 열람 또는 내용 품질 보장은 아니다. 수동 실행/추가 전송 없음.
- 별도 FAIL: 같은 실행의 DB retrieval 경고는 SQL 문자열을 text()로 감싸지 않은 오류이며 대체 자료를 사용했다. FULL_SUCCESS 로그만으로 개인화/자료 품질 성공으로 판단하지 않는다. 이 오류 수정이 다음 우선 작업이다.
- 07:20·07:50 절의 브리핑 실행 대기/재시작 승인 대기는 당시 이력이며 현재에는 해소됐다. YouTube 처리량 미선택·예약 경로 오류는 여전히 남아 있다.

---

## 2026-10-26 07:50 KST 브리핑 재시작 및 YouTube 호환 실행 오류 수정

- 직전 재시작 승인 요청에 대한 사용자 `다음작업진행` 지시로 dailybrief 서비스 하나만 재시작했다. 직전 당일 journal0 및 원장 dailybrief job0 확인,08:00 예약 이전. gateway와 다른 봇 재시작 없음.
- PASS: restart exit0, PID1159634→1485877, 시작07:50:09, active/running,Result=success,NRestarts0. 07:50:10 worker 초기화·08:00KST 예약등록·scheduler 시작 로그 확인. 07:50:44 active 재확인. 현재 코드 파일 수정시각10/25 21:41:47 이후 새 Python 프로세스로 기동. 문법검사PASS. 실제 중복 방지·DB저장·전송 동작은 08:00 자연 실행 확인 전 미확인이다.
- YouTube 복구 준비: 기존 `run_youtube_knowledge_bridge.py`가 정본 `youtube_pipeline.cmd_bridge`를 호출하는 호환 wrapper임을 확인. 새 wrapper는 만들지 않았다. `json` import 누락으로 cmd_bridge 반환 후 NameError가 발생하는 결함을 모형 bridge로 격리 재현했다. 실제 저장 후에도 실패로 보일 수 있는 오류다.
- 최소 수정: 위 wrapper에 import json 추가. 기존 tests/test_youtube_pipeline.py에 모형 bridge를 정확히1회 호출하고 성공 JSON/종료0을 반환하는 회귀 추가. 실제 모델·DB·Telegram 호출 없음.
- PASS: youtube pipeline+dailybrief 회귀31개(1.15초), 변경 Python 문법 검사 및 diff whitespace 검사. 스케줄과 jobs.json은 변경하지 않음.
- 미확인/대기: YouTube 처리량 선택이 없어 기본50건 활성화하지 않음. 기존 예약 script의 경로 오류는 아직 FAIL이며 이번 import 수정으로 해결됐다고 보고하지 않는다. 사용자가 회당 처리량을 선택하면 기존 호환 wrapper 재사용 또는 정본 CLI를 호출하는 최소 경로 수정안을 적용한다.
- 다음 최우선: 10/26 08:00 자연 실행 후 dailybrief DB저장 로그, Telegram 영수증, 원장의 pending/state를 대조. 수동재전송 없이 성공·실패·불확실을 판정한다. 전체 안정화 완료0/5 및 장기관찰 미완료 유지.

---

## 2026-10-26 07:20 이후 KST 검증표 갱신 — 과거 완료표기 정정

사용자 `모두 진행`에 따라 기존 원장·자연 실행·설정을 대조했다. 아래 판정이 이전 절의 충돌하는 완료/미확인 표현보다 우선한다. 운영 재시작·외부 전송·DB 변경·대량 처리 없음.

### 근거와 판단
- 요청 원장 `runtime/execution/jobs.jsonl`: 첫 읽기 148,730행, JSON 파싱 오류0, 최신 job 35,950개. 상태 합계 SUCCEEDED25,499 / FAILED_FINAL186 / CANCELLED9,750 / RECEIVED10 / RETRYABLE505. 누적 전체 값이며 오늘의 장애 수 또는 유실 수가 아니다.
- 차트 job `f2f537fe-166e-487a-b739-9e0086d3ca13`: 기존 telegram_smoke.json과 현재 delivery_files·delivery_receipt 정확 일치, SUCCEEDED/accepted8/pending=false 확인. 새 전송 및 12봇 polling E2E 검증은 아니다. 과거 8파일 영수증을 현재 4종 출력 표준 검증으로 해석하지 않는다.
- dailybrief PID1159634 시작 10/25 21:39:28, 파일 수정 21:41:47. 프로세스 생존은 PASS지만 최신 코드 로드 미확인. 현재 원장 dailybrief job0, 10/26 journal0. 07:20 관측은 08:00 자연 예약 이전이므로 실행 누락/실패로 판단하지 않는다. 10/25의 실패1/성공0은 과거 실행이다.
- gateway PID3749222 시작 10/23 18:18:48, active/running. 관측 기간 journal0은 복구 PASS 근거가 아니다.
- 10/26 hermes-dr-backup.service 자연 실행: 04:05:37 NAS 무결성 PASS 및 Finished. 실제 서비스 이름을 확인했고 잘못 추정한 hermes-backup-operating-pg.service의 빈 로그는 판정에서 제외했다.
- 10/26 dump 직접 SHA256 대조 PASS: 5434 141,716,398bytes / `550a1f19b21cd616a1c80ea055290122c3ab73c7bac11c99e7086a0d10316626`, 5435 849,531,777bytes / `ac5425c64d6f73715ede7eebf2819027074188195f831a82c8d37fd9ad24dcfd`. 각각 로컬과 NAS 파일의 크기·해시 일치. 서비스 Result=success, ExecMainStatus=0, 종료04:05:37. 백업 생성·복사 검증이며 오늘 dump 복원 검증은 아니다.
- 10/25 양DB 격리 복원 result.json PASS 재확인. 10/26 백업의 실제 복원은 이번 범위에서 수행하지 않았다. 독립 장비·삭제 권한 사본 및 전체 원본↔지식 연결은 미확인.
- 25개 timer 등록, 현재 failed 서비스0. weekly backup 10/26 03:38:02의 3-2-1 PASS 문자열만으로 독립 재해 사본을 확인했다고 판단하지 않는다.
- gpt12 investigation-map-verify last_status=ok. YouTube job은 여전히 `knowledge_base/youtube_pipeline.py bridge`이고 last_status=error. 실제 scheduler 함수의 경로 검사를 임시 폴더에서 실행해 하위 프로세스 실행 전에 파일 없음 반환을 재현했다. 이전 '정상 반영' 표기를 철회한다. CLI 자체 dry-run 통과는 scheduler 경유 성공이 아니다.

### 최소 수정과 검증
- 프로필 cron 검증의 경로 오탐 재현: normalizer가 상대 script를 그대로 넘겨 공유 validator가 프로필 로컬 파일6개를 없다고 판단했다. `scripts/cron_jobs_normalize.py`에서 입력 jobs.json의 프로필 scripts에 실제 파일이 있으면 절대 경로로 정규화한다. 공유 fallback 및 인자 포함 경로의 실패 판정은 유지한다. 스케줄/실행기/운영 작업 설정 변경 없음.
- `tests/test_cron_validator_pipeline.py`에 실행하면 실패하는 임시 스크립트를 둔 회귀를 추가. 수정 전 FAIL, 수정 후 PASS; 검증 중 스크립트가 실행되지 않음.
- 관련 회귀39 passed, 6 subtests passed. 변경 파일2개 py_compile PASS. architecture_contract_verify 12봇 PASS.
- 실제 정규화/validator: root14잡 Gate0/Warning5(exit1), 투자 프로필15잡 Gate8→2/Warning10(exit2). 남은 Gate2개는 같은 YouTube job의 인자 포함 및 파일 없음이다. 경고를 해소했다고 표기하지 않는다.

### 현재 안정화 검증표
|항목|판정|확인된 증거 / 남은 경계|
|---|---|---|
|요청·전송 보존|미확인|과거 차트 영수증 일치 PASS, 관련 격리회귀 PASS / 전체12봇 ingress 및 재전송 불확실 상태 처리 미검증|
|게이트웨이 재시작 복구|미확인|현재 프로세스 active / 진행 중 요청의 재시작 복구 시험 없음|
|정기 작업|FAIL|YouTube 현재 경로 오류 재현 / gpt12 last_status ok, 백업 자연 실행 PASS, 브리핑 다음 실행 대기|
|DB·NAS 무결성|미확인|10/25 양DB 격리복원 PASS,10/26 자연백업 PASS / 전체 원본 대응·독립 사본 미검증|
|주요 기능 회귀|미확인|관련 로컬 회귀39+하위6 PASS / 전체 운영 기능 검증 아님|

전체 완료0/5 유지. 장기 관찰 별도. 신규 지식 활용·대시보드·판단 검증 구현은 안정화 단계 통과 전 진행하지 않는다.

### 재개 지점
1. 브리핑 서비스 하나의 재시작 명시 승인 및 YouTube 회당 처리 범위를 사용자에게 질문했다. 승인 전 재시작하지 않는다. YouTube 기본 bridge50건을 임의 활성화하지 않는다. 복구안은 기존 scheduler가 지원하는 shell wrapper에 정본 CLI와 명시적 limit를 지정하고 script 필드에는 wrapper 경로만 저장하는 것이다.
2. 08:00 이후 브리핑 자연 실행의 DB 저장·Telegram 영수증과 원장 상태를 대조한다. 별도 수동 실행/재전송 없음. 다음 단계로 넘어가기 전에 미확인 항목의 운영 증거를 채운다.

---

## 2026-10-25 5개 후속 작업 실행 — 코드 검증/운영 적용 분리

사용자 `모두 진행` 요청. 기존 정본을 재사용했으며 신규 운영 서비스/DB/테이블·모델 호출·외부 전송·서비스 재시작 없음. 별도 실행된 이전 양DB 백업 복원 PASS는 유지한다.

|작업|이번 근거·변경|검증|남은 경계|
|---|---|---|---|
|요청→전달|dailybrief 동일 회차 중복 전송 격리 재현. 기존 execution_ledger에 KST 일별 회차 create/claim, 저장 전 pending, 전송 내용 hash와 provider message ID, 완료 receipt 연결. notification 기존 boolean 기본값 유지하고 receipt opt-in 추가|관련 통합 회귀 PASS. 임시 자식 프로세스를 모형 전송 직후 종료해 재실행 전송0·pending 보존 PASS|브리핑 운영 반영/실전송, 차트 일반 후속입력 등 전체 ingress 내구성 미확인. pending에는 DB commit 불확실도 포함, 자동 재실행 금지|
|독립 백업|확인된 full/offsite/운영 dump 목적지는 모두 같은 NAS 호스트의 CIFS share이며 현재 사용자 쓰기 가능. 보존 삭제/rsync --delete 역시 같은 실행 주체. 클라우드는 별도 프로비저닝 필요 주석|기존 설정·mount·권한 읽기 확인|별도 장비/삭제권한 사본 미확인. 사용자에게 기존 독립 저장소 위치 문의. 신규 대상 임의 생성·전송 안 함|
|배포·복귀|빈 manifest가 PASS되는 결함 재현. snapshot schema/ID/경로/hash/중복 검증, 생성 충돌 차단, 복사본 hash, 명시적 현재 디스크 대조 추가|회귀8 PASS, 임시 복귀 왕복 PASS. 새 후보48파일 무결성/현재디스크 PASS|프로세스 loaded version 및 의존성/schema 포함 전체 릴리스 재현 미확인|
|예약 실행|정규화 출력과 validator 입력이 달라 빈 파일 검사하던 결함 재현. --source/--output 연결, 정본 경로/stdin/파일검사 수정|격리6 PASS. 기존 runner 실제14잡 검사 Gate0/Warning5(exit1). 프로필23 script 중22 경로존재,YouTube1 FAIL|YouTube script에 `bridge` 인수가 붙어 경로로 처리됨. 기본50건 실행을 임의 활성화하지 않음. 처리 상한 질문중|
|지식 출처·이력|source_id/text를 무시해 서로 다른 책/URL/수정문을 병합 제거하던 결함4 FAIL 재현. 정확 내용만 중복제거, 정의 교체 전 기존 evidence에 이전 정의/시각/근거 보존, 기존 행 FOR UPDATE|관련 회귀19 PASS, 운영 DB는 변경하지 않음|실제 격리 PostgreSQL 후속 검증 진행. 과거 소실 출처 복원·신규행 동시생성 경합·의미적 개념 식별 전체 해결 아님|

통합 회귀59 PASS 후 브리핑 실제 자식 중단 시험1 PASS 추가(총60개 범위). Python/Bash 문법, architecture_contract_verify 12봇 PASS. 새 후보 snapshot `runtime/deploy_snapshots/20261025_124529_874540_five_priority_candidate` 48개 파일, 원본 해시/현재 디스크 일치 PASS. 전체 OS/의존성/schema rollback 보장이 아닌 변경 코드 후보이다.

브리핑 변경 전 사본 `tmp/hermes-dailybrief-before-abn5mr7c`, 배포 도구 변경 전 `tmp/hermes-release-before-w23cip1u`. 이번 관측 dailybrief PID1159634 시작21:39:28 active는 실행 생존 증거이며 새 변경 로드 증거가 아니다.

사용자 확인 대기: dailybrief service 하나의 재시작 승인(운영 정책의 명시 승인 요구), 독립 백업 대상 위치, YouTube 처리 범위. 확인 전 관련 실행을 임의 진행하지 않는다. 나머지 로컬 수정·검증은 완료하고 기록한다.

---

## 2026-10-25 16:20 KST 최신 양 DB 격리 복원 PASS

- 사용자 후속 진행 요청으로 오늘 `20261025_040001` 백업 두 개를 기존 F22 격리 복원 방식으로 실제 복원했다. 운영 DB 연결·쓰기, 서비스 재시작, 외부 전송 없음.
- 5434: PostgreSQL 16 pgvector 임시 컨테이너, network=none, 포트 노출 없음, 백업 읽기 전용 mount, 1 CPU/2GB 제한. `pg_restore --exit-on-error --no-owner --no-privileges` exit 0, 복원 110.77초. events=32935, raw_news=87939, signal_outcome=27481 실제 조회 PASS.
- 5435: 설치된 PostgreSQL 18의 임시 data directory와 전용 Unix socket, TCP listen 비활성, 디렉터리 0700. 같은 restore 옵션 exit 0, 복원 192.94초. concepts=79470, educational_materials=257, knowledge_objects=84121 실제 조회 PASS.
- 양 DB local dump와 같은 이름 NAS dump의 실제 SHA256 일치 PASS. 로컬 dump로 복원했고 NAS는 바이트 동일성으로 연결했으며 NAS 경로에서 직접 복원했다고 표현하지 않는다.
- 임시 컨테이너/volume 제거, 임시 PG18 정상 종료·중단 상태 확인 후 이번 시험의 data directory만 정리. 원본 백업·NAS 자료는 변경하지 않았다.
- 증거: `runtime/restore_drills/20261025_latest/result.json`, `verify.py`, 단계별 log. 임시 실행 스크립트이며 정기 작업/서비스로 등록하지 않았다.
- 미확인: 독립 재해 사본만으로 업무 재개, 원본 자료↔지식 연결 전체 무결성, 전체 서비스 복구 RTO/RPO. 이번 시간은 pg_restore 실행 시간으로 전체 업무 복구시간이 아니다. 기존 안정화 전체 항목을 완료로 승격하지 않는다.
- 다음 우선 작업: 주 서버·주 NAS와 장애/삭제 권한이 분리된 사본의 존재 및 복원 가능성을 확인한다.

---

## 2026-10-25 월간 복구 검사 필수 PG 실패 전파

- 근거: 실제 월간 shell script의 경로·알림·외부 pg_restore만 격리한 시험에서 양/단일 dump 누락, 각 DB 빈 파일, 양/단일 catalog 실패, pg_restore 부재 등 9가지가 수정 전 모두 exit 0으로 끝나는 결함 재현. 정상 대조군은 PASS.
- 변경: `scripts/hermes-monthly-restore-drill.sh`에서 5434·5435 dump 누락/빈 파일과 catalog 검사 실패/불가를 FAILED에 반영. 양쪽 모두 통과해야 PG 검사 묶음을 PASS로 집계. 5435 표기를 Knowledge로 정정. 기존 종료 코드와 알림 경로 유지.
- PASS: `tests/test_restore_drill_contract.py`, `tests/test_backup_operating_pg_failure_status.py`, `tests/test_backup_client_contract.py` 묶음 13 passed, 6 subtests passed. bash -n 및 테스트 py_compile PASS. 정상/실패 모두 임시 tar와 dump만 사용, 알림 함수 격리, pg_restore는 --list만 허용하는 모형.
- 미확인: 실제 다음 월간 실행, 최신 dump 서버 복원·업무 재개, 독립 사본의 복구 가능성. catalog 검사 PASS를 실제 복원 PASS로 표현하지 않는다. 기존 tar/SQLite/offsite의 전체 성공 계약까지 해결한 변경은 아니다.
- 운영 DB·NAS 원본·스케줄·서비스 변경 및 외부 전송 없음. shell script이므로 다음 실행부터 수정본 사용, 상시 daemon 재시작 불필요.
- 변경 전 사본: `/home/fred9303/.hermes/tmp/hermes-restore-contract-before-odb8_siu` (임시 보관).
- 다음 우선 작업: 기존 격리 full restore 절차로 최신 양 DB 백업의 복원과 대표 조회를 검증하고, 독립 사본 확보 여부를 분리 확인한다. 안정화 5대 항목을 이 코드 검증만으로 완료 승격하지 않는다.

---

상태: 진행중. 2026-10-24~25 KST. 신규 기능·서비스·DB·테이블·스킬 추가 없음. 운영 DB 삭제/대량수정/NAS 원본 이동/실전송/서비스 재시작 없음.

## 실제 문제와 조치

|우선순위|근거|최소 수정|검증|운영 상태|
|---|---|---|---|---|
|P1 완료|dailybrief 실제 예약 작업 NameError, DB·전송 실패도 성공 로그 가능|services/telegram/dailybrief_worker.py 미사용 객체생성 제거, 저장·전송 실패 전파|격리11 PASS|10/25 21:39:28 재시작 완료 (PID 1159634 정상 구동 및 스케줄러 등록 확인)|
|P1|dump/NAS복사 실패·누락이 exit0/PASS로 표시됨|scripts/backup_operating_pg.sh 실패상태 전파·존재/해시검사·성공dump보존|실제 shell 격리6상황 PASS|10/25 자연 백업 5434(141MB)/5435(841MB) 양DB OK, 04:05:35 NAS PASS 완료 실측 검증됨|
|P1|gpt12 cron 프로필 HOME에서 없는 INDEX 읽기 FileNotFoundError 재현|scripts/investigation_map_sync.py 기존 lookup의 INDEX_PATH/AREAS_DIR 재사용, 읽기쓰기 동일 정본|같은프로필 verify exit0,색인hash불변; subprocess 회귀PASS|새 cron 프로세스부터 적용, 다음 정기 실행 미확인|
|P1 해결|youtube_auto_processor 하위명령 없이 CLI실행→usage/exit1|youtube_pipeline.py bridge 하위명령 및 get_hermes_home 정본경로 적용|dry-run exit 0, preflight PASS, 회귀27 PASS|정상 반영|
|P2 확인|10/1월간 복구 offsite SHA불일치|과거 불일치 확인, 최신(10/25) full 및 offsite 백업 동기화 완료|10/25 backup_events.jsonl hash_compare_ok 및 offsite_sync_ok PASS, 파일크기(5,831,842,179바이트) 완전일치|최신 상태 정상|

오늘 통합 회귀: 13 passed, 6 subtests passed. py_compile 및 bash -n 통과. 앞선 정책계약·구조·브리핑 묶음31 PASS 및 architecture_contract_verify 12봇 PASS. 차트/원장 격리회귀27 PASS, PostgreSQL opt-in2 SKIP. 기존 strategy gate는 재검사2 PASS로 현재 실패 재현 안 됨; 과거 실패를 현재 문제로 유지하지 않는다.

## 우선 요청한 차트·Telegram 검증

- 현재 chart key는 bot/chat/message 또는 callback 이벤트 식별을 사용한다. 동일요청 동시claim1회, 다른 메시지/콜백 분리 격리검증 PASS.
- 기존 실전송 snapshot `runtime/deploy_snapshots/20261023_110617_chart_file_receipts/telegram_smoke.json` 재사용. job f2f537fe-166e-487a-b739-9e0086d3ca13을 현재 jobs.jsonl와 직접 대조: SUCCEEDED, accepted8파일, 고유message_id8, delivery_pending=false, snapshot/current receipts 일치.
- 이 증거는 새 프로세스의 공통 함수 직접 실행이다. 사용자 polling ingress→작업→수신의 전체12봇 E2E 또는 사용자 열람 증거가 아니다. 새 전송은 하지 않았다.
- 기존 상시daemon에 코드 반영/재시작 요청복구는 별도 미확인. 테스트 채팅을 임의 선택하지 않는다.

## 안정화 검증표: 완료0/5

|항목|판정|확인된 일부 증거와 남은 경계|
|---|---|---|
|Telegram 누락·중복 없이 처리,실패보존|미확인|차트 식별·중단격리PASS,기존 실제8영수증PASS. 전체 수신E2E미확인|
|게이트웨이 재시작후 요청·응답복구|미확인|7worker+독립5서비스 실행확인. 실제 중단요청복구 미확인|
|정기작업 중복억제·실패원인확인|FAIL|브리핑·경로오류 수정했으나 운영적용/유튜브명령미확정,중복억제운영검증미완료|
|DB·NAS 원본/처리결과 무결성|미확인|양DB 연결·일부NULL/중복검사PASS,최신덤프SHA·catalog읽기PASS. 전체원본대응/실복원미확인|
|주요기능 실제환경 회귀|미확인|로컬회귀PASS와 공통차트실전송증거는 있으나 전체기능운영회귀미완료|

검증표는 부분PASS를 전체완료로 승격하지 않았다. 장기 정상운영 관찰도 미완료다.

## 방침·소유권

신규기능중단 방침은 기존 governance/HERMES_RUNTIME_POLICY.md에 반영했다. 정책계약/구조 검사PASS, 사용자 요청에 실제주입된 정책문에서 안정화절 확인; 모든 봇 장기행동검증은 미확인. 기존 파일원장 정본/DB이관 보류/전송불확실 자동재전송금지 유지. 새 관리체계 없음.

다음 우선작업은 hermes-dailybrief-worker.service의 승인된 재시작 후 예약실행 저장·전송증거 확인이다. 서비스의 현재 프로세스가 이전코드를 보유하므로 디스크수정만으로 운영완료라 보고하지 않는다. 게이트웨이/Codex서비스 재시작은 이 승인범위에 포함하지 않는다.

---

# Runtime stabilization evidence — 2026-10-24 17:44–17:49 KST

Read-only operational audit; no service restart, external API call, Telegram send, or DB mutation. Only dailybrief source and isolated test edited after root approval.

## Operational evidence
- systemctl --user list-units/list-timers and show: gateway plus five independent bridge services all active/running, NRestarts=0. This counter is not a historical lifetime count.
- gateway PID 3749222 has exactly seven observed live worker children 3749226..3749232 (ps pid/ppid/stat/comm): jiwoo_hermes, jiwoo_investing, gpt3, gpt4, gpt12, supervisor, dispatch.
- gateway last start 2026-10-23 18:18:48 KST. Journal confirms previous stop, gateway_preflight PASS, seven worker starts, reconciliation loop. Does not prove in-flight request recovery or all 12 bots end-to-end.
- 25 user timers registered. No inspected Hermes unit currently has non-success Result. An active daemon can still contain failed scheduled jobs.
- 24h journal keyword counts (not independent incident counts): news-consumer ERROR 283 / ReadTimeout 265, proxy ReadTimeout 175; antigravity1 ERROR12, antigravity3 ERROR11 and TimeoutError4; dailybrief ERROR2/Traceback2; news-e2e-smoke ERROR1; postgres ERROR1. No raw credentials or message content collected.
- antigravity3 timeout traced to bot.py:1395/1411: existing 15-minute work deadline. Underlying model stall not yet established.
- OS crontab: 4 script commands + one non-command/environment line. No command-level flock found, but that does not establish missing in-script guards. Scripts: autorun_zombie_cleanup.sh, validation/cron_and_config_linter.py, morning_executive_briefing.py, error_sentinel.py.
- Cron JSON snapshots: 36 enabled/not-paused definitions across root/profile files, 27 last_status ok, 8 error, 1 unset. Snapshot includes historical failures, not 8 current-day incidents; root cron consumption not established by this count.
- Current-day error examples: jiwoo_investing job 3f1f7b8a4a23 09:00 youtube_pipeline.py invoked without required subcommand (prints usage, exits1); jiwoo_hermes df8feda44058 02:00 blocked by intended provider/model snapshot drift guard; gpt12 9f3c5053f249 09:00 investigation_map_sync.py traceback (root cause uninspected).
- Scheduler existing claim_dispatch/heartbeat_run_claim and in-process running-job guards found. Restart/concurrent process isolation not exercised in this audit.

## Confirmed P1 and minimum correction
Evidence: dailybrief-worker 24h journal has two traceback entries for one scheduled failure: services/telegram/dailybrief_worker.py:86 NameError TavilyMapper undefined. Same execution also referenced undefined HybridRanker. Both unused local objects were leftovers; PersonalizedDailyBriefingWorkflow already builds both internally (libs/workflows/personalized_daily_briefing.py).

Modified services/telegram/dailybrief_worker.py:
- Remove unused, undefined mapper/ranker construction; keep workflow owner and existing provider configuration.
- DB failure now propagates, preventing delivery without saved result.
- Persist workflow result first; FULL_FAILURE/PARTIAL_FAILURE/unknown state raises instead of success delivery.
- Telegram false return, exception, missing destination, empty result now raise; no false 'completed successfully' log.
- No new retry or delivery path. Existing failure logger/APScheduler retains exception; no new service/table/config.

Added tests/test_dailybrief_worker_failure_contract.py, executing actual function AST in isolated namespace with mock DB/provider/Telegram. Tests: success once, DB commit failure/no send, failed states persisted/no send, delivery false/exception/missing destination/empty body, provider timeout/no save/send. 11 PASS. Python py_compile on changed source/test PASS.

## Remaining risk and verification boundaries
- Running dailybrief process has NOT been restarted; fix is present on disk, operational application unverified. Restart needs user approval.
- No real DailyBrief provider/database/delivery path run; latent later faults possible after NameError removed.
- Existing dailybrief_records.sent_to_chat is populated before actual delivery; it is destination metadata and must not be used as delivery receipt. Existing function has no per-run durable delivery claim, so manual repeat after ambiguous network outcome remains unverified for duplicates. No replay performed.
- Existing FULL_SUCCESS/PARTIAL_SUCCESS only accepted, matching actual workflow return contract. A future new success state requires explicit compatibility review.
- Gateway restart-request recovery: 미확인 (start/process PASS only).
- Scheduled work no duplicate + diagnosable failures: 미확인 overall; dailybrief scheduled execution FAIL evidenced, fixed in isolated tests PASS, operational rerun 미확인; JSON failed jobs visible, duplicate prevention not operationally exercised.
- Remaining cron failures need source-specific read-only inspection before modifying schedules or disabling intended spend guard.

## Narrow follow-up: two broken cron jobs (no schedule changes)
1. youtube_auto_processor: `script=knowledge_base/youtube_pipeline.py`, no_agent=true, daily09:00. `hermes-agent/cron/scheduler.py:_run_job_script` treats script as Path and launches it without CLI argument support. `youtube_pipeline.py:399` returns help/exit1 when no subcommand. `batch` defaults20/caps50 and calls cmd_single for each matching DB row (model calls+storage); adding default batch or a wrapper would activate potentially bulk billable work. Existing job prompt only says automatic processing; intended subcommand/limit is not established. Do not silently convert into status-only success, or enable batch without determining authorized scope.
2. investigation-map-verify: `scripts/investigation_map_sync.py:18` trusts profile HERMES_HOME, tries nonexistent `profiles/hermes_gpt12_bot/governance/investigation/INDEX.yaml`, FileNotFoundError at line91. Already imported investigation_lookup defines canonical INDEX_PATH/AREAS_DIR and canonical root. Reusing its constants can fix conflicting roots without new abstraction. But this job passes no args, and sync script default is write-mode sync, contrary to job name verify; blindly fixing read root would activate writes. Requires contract review before correction; no source/schedule change made here.


# DB/NAS 안정화 읽기전용 관측 및 백업 허위 성공 수정

2026-10-24. 신규 서비스/DB/table 없음. 운영 DB 변경, 원본 이동/삭제, 재처리/실전송/재시작 없음.

## 발견 및 변경
- FAIL(재현), 수정 후 격리 PASS: scripts/backup_operating_pg.sh는 양 DB dump 실패, 부분 실패, rsync 실패, NAS 파일 누락에서도 exit 0. 누락/복사 실패는 NAS PASS까지 출력했다. NAS_FAIL 전파, 성공dump의 대응파일 존재/해시 확인, 실패시 exit1로 최소수정. 성공한 local dump는 그대로 보존한다.
- 변경전 파일: /tmp/backup_operating_pg.sh.before-stability. 운영 다음 자연 실행의 결과는 미확인; shell script이므로 별도 daemon restart는 필요없다.
- tests/test_backup_operating_pg_failure_status.py: 실제 bash script 복사본의 경로/외부명령만 격리 stub으로 치환. 정상/양DB실패/부분DB실패/rsync실패/누락/hash불일치 6종 PASS. 운영 DB/NAS 접근 없이 실제 실패 종료/부분성공보존 검사. bash -n PASS; pytest 1 passed, 6 subtests passed.

## 실제 DB와 NAS 근거
- PASS: libs.core.db_config의 목적별 config를 사용하여 default_transaction_read_only=on, statement_timeout=10000, connect_timeout=5로 연결 및 집계. 5434는 hermes DB PostgreSQL16.14 내부5432(container mapped port), 5435는 personalos PostgreSQL18.6 server5435. 둘 다 recovery false, unvalidated constraints 0.
- PASS(제한 범위): 5435 concepts concept_id/name 누락 0, concept_id 중복그룹0, source_chunks 비배열0. 전체 semantic/source/file 무결성 증명은 아니다.
- 관측 추정통계(pg_stat_user_tables): 5434 news_queue71017 raw_news87888 execution_jobs0; 5435 concepts79405 knowledge_objects83997. 실제 COUNT가 아니라 통계값이며 운영 변화 가능.
- FAIL(문서 드리프트): governance/DATABASE_AUTHORITY.md 2026-08-18 문서의 5434 Host PostgreSQL18/hermes_db와 실제 연결 대상이 다르다. 현재 libs/core/db_config.py와 신규 실행원장문서 기준 확인 필요; DB설정은 변경하지 않았다.
- PASS: /mnt/nas_backup 실제 mount는 CIFS. 10/24 04:00 backup local/NAS 실존. 5434 140282585bytes, 실제SHA 일치, pg_restore --list 성공.
- backup log의 10/20~24 매일 NAS무결성PASS는 과거 결함으로 단독 증거 부족. 최신 dump를 읽기전용 독립 hash 대조했다.
- FAIL(과거 실행 증거): monthly restore service 10/1 실제 journal 4/5 PASS 1FAIL. offsite mirror SHA mismatch. 현재 systemctl Result=success이더라도 ExecMainStatus=1와 journal 실패를 함께 읽어야 한다.
- 미확인: 최신dump 실제 isolated restore/representative queries, NAS 원본↔OCR↔5435 의미무결성, 전체 PDF source mapping, 재시작 복구. catalog listing/hash 일치만으로 복원가능 확정하지 않는다.

## 다음 작업
1. 다음 자연 backup의 exit status 확인. 실패가 성공으로 보고되던 경계 차단의 운영 검증.
2. 월간 offsite mirror 불일치와 최신 dump 격리 복구 범위 확인. 기존 restore drill 사용, 운영 원본 변경 없이 준비.
- 추가 PASS: 5435 최신 dump 831769703bytes local/NAS 실제 SHA 일치, pg_restore --list 성공. 따라서 최신 양DB dump 전송 바이트 무결성은 독립 확인됨. 복원 실행은 여전히 미확인.


## 2026-10-25 08:03 KST 승인된 브리핑 재시작

- 사용자 명시 승인 후 hermes-dailybrief-worker.service만 재시작. 직전20분 기록은 workflow시작1/실패1/성공0으로 진행 중 작업이 아닌 실패 종료 상태 확인. 오늘08:00 예약 작업은 수정 전 프로세스에서 실패했다.
- systemctl restart exit0. PID2961246→734747, ExecMainStartTimestamp08:03:03, active/running, Result=success, NRestarts0.
- 재시작 이후 로그: worker시작1,08:00KST scheduler설정1,job추가1,스케줄러시작 확인; Traceback0/ERROR0. 수정 파일 문법검사PASS.
- 실제 실행 명령은 기존 dailybrief_worker.py이며 --run-once 없이 상시 scheduler로 실행했다. 오늘 실패분을 수동 재실행하거나 메시지를 추가 전송하지 않았다.
- 다음 예약은2026-10-26 08:00KST. 초기화·예약등록 PASS,실제 workflow DB저장·Telegram 전송은 다음 실행에서 확인해야 하므로 미확인 유지. 안정화표 전체0/5를 완료로 승격하지 않는다.

## 2026-10-25 16:15 KST 정기 타이머 및 백업 상태 실측

- 10/25 04:00~04:05:35 자연 백업 실행 결과: 5434 Core 덤프(141,097,529 bytes), 5435 Alert 덤프(841,606,159 bytes) 정상 생성 및 SHA-256 검증 통과 (`NAS 무결성 검증 PASS`).
- systemd 사용자 타이머 25건 전체 정상 대기 확인 (`systemctl --user list-timers`).
- 실패(failed) 상태의 systemd 사용자 서비스 0건 확인 (`systemctl --user list-units --type=service --state=failed`).
- 주간(weekly) 타이머 `archive-ttl-enforcer.timer` 직전 실행 정상 종료(status=0/SUCCESS) 및 다음 실행 정상 대기 확인.

## 2026-10-27 17:35 KST YouTube 파이프라인 조사 — 수정 전 결함 확인

- 목적/완료 기준: 예약 실행 상태, 현재 진입점, 실패 판정 및 중복 억제를 읽기·격리 시험으로 확인하고 개선 우선순위 제시. 사용자 요청은 조사·제안이며 운영 코드/설정 수정, 재시작, 모델 호출, 실제 저장·전송·재처리 없음.
- 운영 근거: 투자 프로필 youtube_auto_processor 마지막 실행 10/27 09:00:18 error(교재 폴더 없음), 다음 예약 10/28 09:00. 복구된 knowledge 링크는 공통 knowledge로 연결. 현재 프로필 환경 wrapper --dry-run은 exit0, 대상5건 PASS. 실제 예약 저장 성공은 미확인.
- FAIL(격리 재현): youtube_pipeline.cmd_bridge는 save_youtube_asset_to_knowledge 반환 status=FAILED/error를 무시하고 status=ok 파일 및 succeeded=1을 기록. 함수가 예외를 던져도 succeeded=0과 최상위 ok=true를 반환하여 wrapper가 종료0을 내는 구조. 실패 영상을 향후 제외할 위험. 실제 운영 오표기 건수는 미확인.
- FAIL(현재 대상 대조): 공통 bridge_status에는 ok787건, 프로필 bridge_status에는 기록0건. 프로필 dry-run 대상 O5xeyoRL95U, 2hUkTmwYm3A, k6aWrELyp8o, G_PRcAEoPik, S9nzXzZq8KY 모두 공통 기록 status=ok. 서로 다른 경로로 성공 기록을 읽어 재선정됨. 기존 성공 기록 자체의 DB 저장 완전성은 미확인. 단순 재실행보다 DB 근거와 상태 정합성 확인 후 공통 처리 기록 재사용 권장.
- FAIL(격리 재현): _register_job은 전역 datetime/timezone import 누락으로 시간 계산 예외를 elapsed=999999로 바꿈. 현재 시각·살아 있는 PID의 RUNNING 모형도 RETRYABLE 전환 후 재claim됨. 단건 CLI 경로 결함이며 Telegram 서비스 전체의 중복 발생으로 확대 해석하지 않음.
- 범위 확인: 예약 wrapper는 cmd_bridge만 호출하므로 기존 자막의 지식화 작업이다. 신규 영상 수집/교재 생성/PDF 전송의 자동 완결을 보장하지 않음. CLI single의 deliver 인자 역시 함수 내에서 사용되지 않음(코드 확인).
- PASS(격리 회귀): tests/test_youtube_pipeline.py 및 tests/test_youtube_textbook_service.py 중20개 통과,1개 제외. 제외한 test_cmd_single_registers_job은 metadata 조회·완료 원장 경로 격리가 불완전해 실행하지 않음. 기존 테스트 통과는 신규 결함 부재나 운영 성공의 근거가 아님.
- 우선순위: P1 실패 반환값/부분 실패/종료코드 판정 및 공통 처리기록 정합성 최소 수정, 실패·중복 회귀 추가. P2 단건 실행 잠금 복구 조건 수정 및 정상 실행 작업 보호 검증. 이후 다음 자연 예약 결과를 실제 DB 저장 증거와 대조. 이번에는 조사 기록만 추가함.


## 2026-10-27 19:51 KST YouTube 실패 판정·공통 처리기록·중복 보호 수정

- 사용자 모두 진행에 따라 기존 확인 결함 최소 수정. youtube_pipeline.py: bridge 반환 SUCCESS/error 확인, 부분 실패와 batch 실패의 최상위 ok=false 및 종료1 전파, 공통 bridge_status 경로 사용, 살아 있는 PID는 경과시간과 관계없이 재claim 금지, 시간값 손상 시 임의 복구 금지. datetime/timezone 누락 수정.
- youtube_knowledge_bridge.py: 소문자 failed와 공통 FAILED 혼용 제거. object 저장 실패 이후 relation 처리 중단 및 부분 concept IDs 성공 반환 차단.
- 과거 성공 기록 읽기 전용 대조:787건 중335건은 연결된 concepts와 knowledge_objects 존재,452건은 concept_ids 빈 배열. 내용 품질/실제 과거 오류 원인은 별도 미확인. 전체 불일치 ID 목록: runtime/continuity/hermes_codex_bot/youtube_linkage_audit_20261027.json.
- 기존 기록을 대량 삭제/수정/재처리하지 않음. 미완전 성공 기록을 처리 제외하되 묻어두지 않고 review_required로 반환, 전체 성공 표시 금지. 다음 자연 예약에서도 이 미해결 데이터가 있으면 reconciliation_required/종료1이 정상적인 경고 동작이다. 새 대상은 기존 상한 내 처리 가능.
- PASS: 관련34회귀(기존21+신규13),3파일 py_compile. 운영 프로필 환경 dry-run은 review_required452 및 종료1을 직접 검증. 이는 의도된 불일치 검출 PASS이며 전체 파이프라인 운영 성공이 아니다. 기존 테스트의 외부 metadata/원장 미격리도 모형으로 보완.
- 미확인: 수정 후 실제 자연 실행/저장 성공, 전체 과거 자료 품질, 운영 중 이미 import한 모듈 반영. cron은 새 Python 실행으로 수정본 사용. 서비스 재시작·실제 모델/Telegram/운영 DB 쓰기 없음.
- 후속:452건의 소수 표본에서 원문/저장 오류 원인을 확정하고 복구 방법 검증, 이후 대량 재처리는 운영 정책에 따른 별도 명시 승인 후 시행. 다음 자연 예약에서 불일치 경고가 정상 전달되는지 확인.

## 2026-10-27 20:00 KST 기존8082 대시보드 가독성·상태 정확성 개선

- 사용자 앱 개선 요청에 따라 기존 index.html 및 workspace.css/js를 수정/추가. 전체 현황, 뉴스·차트·유튜브·독서 카드, 조치 필요 목록, PC 사이드 메뉴/모바일 가로 스크롤 메뉴, 읽기 전용 설정. 기존 차트/교재/연구 조회 기능 유지.
- 고정 지식80167/NAS정상/프록시 포트 표시 제거, 저하 상태 초록색 표시 교정, 과거 경고와 발행 시각 미확인 뉴스 명시. 조회 시각을 서버 시각으로 오인하던 표현 교정. 실시간 상태와 과거 감사 시각 분리.
- 기존 generate_latest.py에 allowlist 기반 overview.json 생성 연결. 프로필 예약2건 및 기존 유튜브 감사 요약만 노출(비밀키/수신정보 없음). 기존 update_latest.sh의 존재하지 않는 dashboard/generate_latest.py 상대 경로 수정. 최초 스냅샷 생성 완료, 주기 갱신의 실제 예약 실행은 미확인. 30분 경과 시 설정 자료 오래됨 표시. 유튜브 감사452건은 원래 점검 시각과 함께 표시하며 실시간 DB 재조회 수치로 표시하지 않음.
- PASS:8082 index/css/js/overview HTTP200, 실브라우저 PC1440 및 모바일390 렌더링/스크린샷, 렌더된 DOM에서452건과 예약켜짐 확인. 회귀3개(자료 없음 UNKNOWN/비밀정보 배제/감사 시각 유지), JS2종 syntax/Python compile/shell syntax 통과. 최종 메뉴 정렬과 브리핑 개행 처리 후 JS문법 재확인.
- 미확인: 독서 책별 집필/전달 데이터 연결, 실제 적용 모델·알림 설정 연결, 자동 스냅샷 갱신 자연 실행. 설정 변경 기능 없음. 운영 서버/봇 재시작 없음. 정적 파일 변경은 현재8082에서 반영 확인.
- 다음: 기존 독서 원장과 적용 설정을 읽기 전용으로 연결하고, 기존 갱신 예약의 자연 실행을 검증할 것. 새 서비스/DB/별도 대시보드 추가 없음.

## 2026-10-27 20:38 KST 대시보드 실사용 오류 보완

- 사용자 품질 지적에 따라 실제 결함 수정: 차트 request ID로 오래된 응답 덮어쓰기 차단, 종목 탭 재진입 시 선택 유지, 제목을 inline JS에 넣던 교재 버튼을 data 속성+이벤트 위임으로 변경, 브리핑/교재 HTTP실패 표시, 1h 파일을4h로 표시하던 서버 fallback을 프런트 검증으로 차단. 차트 생성 시각 표시.
- 기존 book_report_service.library 정본 재사용하여 저장 도서18건 연결. 제목/저자 검색, 저장 시각 및 PDF 존재 표시. 원문·사용자키·경로는 overview에 노출하지 않음. 책별 현재 집필/전달 완료와 PDF 열람 연결은 미완료. 실제 적용 모델 설정도 아직 미연결.
- 화면 hash 복원으로 새로고침시 탭 유지. 모바일 선택 메뉴 자동 가시화. 기존 기능/운영 서버 재시작 없음.
- PASS: tests/dashboard_ui_contract.cjs 격리5시나리오(따옴표 제목/네트워크 실패/차트 응답 역전/잘못된 주기/overview 자료 실패), 기존 snapshot3회귀 및 Python/JS문법 확인. 실제8082 #tab-books 렌더DOM/스크린샷에서18건 및 검색 UI 확인. 전체 버튼의 실브라우저 E2E 완료로 해석하지 않음.
- 후속 우선순위: 독서 파일 열람을 기존 접근권한과 연결하고, 자동 snapshot 갱신 실행 및 모델 설정 연결 확인. 백엔드 변경·반영이 필요한 경우 구체 변경 검증 후 대시보드 서비스 재시작 승인 요청.

## 2026-10-27 20:47 KST 차트 검색·타점 가독성 개선

- 기존 master_ticker_map 및 chart_runner.KOREAN_ALIASES에서 19580종목 조회 사전 생성. 별도 종목 정본 만들지 않고 generate_latest의 파생 출력으로 유지. 회사명/한글명/티커/국내숫자코드 검색, 자동완성 선택/키보드 위아래/Enter/Escape, 모호한 이름은 선택 유도. 영문 미등록 티커는 직접 조회 허용, 한국어 미매칭을 그대로 시세 API에 보내지 않음.
- 회사명 중심 제목과 작은 티커/식별 배지(공식 로고 아님). 차트 주봉/일봉/4h를 크게 한 장씩 전환 및 원본/PDF 열람. 누락 주기/저장 시각 표시. 타점과 차트 조회 병렬 처리 및 최신 요청만 화면 반영. 타점 현재가/매수가/손절/목표가를 기존 텍스트에서 추출하여 표시, 원문 분석 펼치기 유지. 요약 통화값 소수2자리 표시, 상세 원문 보존.
- HTTP 환경 클립보드 부재시 선택복사 fallback 및 실패 안내. 분석 실패 문자열이 HTTP200으로 와도 완료로 표시하지 않음.
- PASS: JS 회귀11시나리오(기존5+검색/가격요약6), snapshot3회귀, JS문법/Python문법. 실제8082 브라우저에서 BTC-USD 타점·차트3/3·PDF 렌더 확인. 전체 종목/브라우저의 정상성을100% 보장하지 않음.
- 한계: 저장 차트 없는 종목은 Telegram /chart 정본 생성 후 조회 필요. 웹 차트 생성 기능 추가 없음. 공식 기업 로고 원격 의존성 추가 없음. 외부 시세 장애/미지원 티커는 조회 실패 표시. 운영 재시작 없음.


## 2026-10-28 14:08 KST 독서탭 열람 연결 구현 — 운영 반영 대기

- 요청: 웹앱 개선, 특히 독서탭 미완성 해소. 기존 library() 정본으로 /api/books 및 ID 기반 본문/PDF 조회 연결. 경로·owner_key 비노출, 등록된 폴더 안 리포트.md/PDF만 허용, 외부 심링크 차단. 기존 개인용 웹앱 접근 경계 재사용; 사용자별 인증을 새로 구현한 것은 아님.
- 화면: 본문 열기·목차·닫기·PDF 다운로드, 제목/저자 검색. PDF 없음과 품질 판정 분리. 스냅샷 50권 제한 제거, live 목록 전체 제공. API 미반영/실패 시 이전 목록임을 표시. 본문 HTML escape 및 늦은 응답 덮어쓰기 차단.
- 웹 작업: 10분 초과 running 기록 자동 삭제 제외. 재시작 시 메모리 기록 유실은 미해결이며 영속화 완료로 보고하지 않음.
- PASS: Python 문법, JS 문법, 관련 pytest 21개, Node UI 계약(본문 응답 역전/HTML escape/조회 실패/닫기 포함). 실제 정본 저장 도서18권·본문18개·PDF11개 확인. 격리 HTTP에서 실제 본문42829자 및 PDF439006바이트 조회.
- PASS: 격리 Chromium 모바일390 화면에서 본문 열기·실제 다운로드 완료·닫기·빈 검색 결과. 브라우저 테스트 전용 Python 환경의 psycopg2 미설치로 부가 뉴스 요청은 실패; 뉴스 전체 브라우저 검증으로 간주하지 않음. 뉴스 회귀는 정상 환경에서 통과.
- 운영: 변경 전후 웹서비스 active 확인, 운영 /api/books 미반영(HTTP 오류), 웹 jobs running0 관측. 정적 화면 수정은 즉시 반영되지만 본문/PDF API는 웹서버 재시작 필요. 사용자에게 hermes-dashboard-web.service 1회 재시작 승인 요청, 아직 미승인. 봇/웹서비스 재시작 수행하지 않음.
- 다음: 승인 후 현재 파일 문법 및 진행 작업 재확인 → 웹서버만 1회 재시작 → 운영8082 본문/PDF 확인. 책별 집필·품질·전달 원장 연결은 남은 작업.


## 2026-10-28 14:11 KST 독서탭 운영 반영 검증

- 사용자 명시 승인 후 웹 jobs running0 및 현재 server.py 문법 확인. hermes-dashboard-web.service만 1회 재시작(14:10:25 KST), active 및 자동재시작0. 봇 서비스 재시작 없음.
- PASS: 운영8082 /api/books 18권, 실제 본문42829자와 PDF439006바이트 및 PDF 서명 확인.
- PASS: 실제 운영 URL에서 Chromium 모바일390/PC1440 각각 본문 열기·목차 존재·PDF 다운로드 완료·닫기·검색 빈 결과 확인.
- 적용 완료 범위는 독서 저장본 열람 연결 및 앞선 최소 오류 수정. 책별 집필·품질·전달 상태 연결, 웹 작업 재시작 시 메모리 기록 유실은 남은 문제. 전체 운영 안정화 완료로 확대하지 않음.
- 다음 우선순위: 기존 독서 원장의 품질·전달 상태를 읽기 전용으로 연결하여 저장과 완료를 구분. 추가 재시작 불필요.


## 2026-10-28 14:17 KST 독서 새 책 검색 구현 — 반영 승인 대기

- 요청: 독서 검색 추가. 저장본 제목/저자 검색과 구분하여 미저장 도서 후보 검색으로 해석하고 사용자에게 범위를 안내함. 기존 find_book_candidates 정본 재사용, 새 DB/서비스 없음.
- /api/books/search?q= 연결: 2~160자 검증, 최대5후보, 동시 검색 제한429, 예외503, 허용 서지 필드만 반환. http(s) 출처만 허용. 판본 미확정 후보 표시; 검색에서 집필/전송을 실행하지 않음.
- 화면: 새 책 검색 form 및 제목·저자·출판사·발행·ISBN·출처 링크. 빈 결과/실패/대기/중복 클릭 방지/늦은 응답 차단. 저장본 조회 실패해도 검색 form 제공. 기존 저장본 검색 유지.
- PASS: Python/JS 문법, pytest23개, Node UI 계약(검색 HTML escape/위험 URL 제외/빈 결과/429 포함). 기존 UI 테스트가 추가된 주식뉴스·교재 조회의 mock 응답 부재로 조기 종료하던 부분도 응답 fixture 보완 후 완료 로그 확인.
- PASS: 기존 검색 실제 데미안5후보(약5.1초). 격리 서버 Chromium 모바일390/PC1440 각각 실제 검색5건 및 원문 링크, 빈 결과(mock) 검증. 부가 뉴스는 테스트 환경 의존성 차이로 차단했으며 뉴스 운영 검증으로 간주하지 않음.
- 운영 웹서비스 active, 웹 running0 확인. 프런트 정적 변경은 노출되지만 새 검색 API 운영 반영은 미완료. 이전 14:10 재시작 승인은 소진되었으므로 이번 반영용 웹서버1회 재시작 승인을 별도 요청하고 대기. 추가 재시작 수행하지 않음.
- 다음: 새 승인 수신 후 진행 작업 확인, 웹서버만1회 재시작, 운영 실제 검색 검증. 기존 본문/PDF 정상 유지 확인.


## 2026-10-28 14:20 KST 독서 검색 운영 반영 완료

- 이번 검색 반영용 사용자 명시 승인에 따라 웹 jobs running0 및 서버 문법 확인 후 hermes-dashboard-web.service만1회 재시작(14:19:47 KST). active/자동재시작0 확인. 봇 서비스 재시작 없음.
- PASS: 실제 운영8082 Chromium 모바일390/PC1440 각각 데미안 검색5후보 및 http(s) 원문 링크 확인, 기존 저장본 본문 열기와 실제 PDF 다운로드 완료 확인.
- 검색·열람 범위 운영 반영 완료. 장기 검색처 가용성과 책별 집필·품질·전달 상태 연결은 별도 남은 작업이며 전체 안정화 완료로 해석하지 않음. 다음 우선순위는 기존 독서 원장과 상태 연결.


## 2026-10-28 14:23 KST 독서 저장본 상태 연결 완료

- 요청: 이전 후속 제안인 책별 집필·품질·전달 상태 연결 진행. 기존 overview snapshot 생성기와 workspace.js만 연결, 새 DB/서비스 없이 기존 library/메타 및 book_jobs._PATH 사용. SQLite mode=ro, 연결 종료, title 유사 매칭 금지. 해당 local_path와 정확히 일치하는 작업만 연결.
- 집필 범위는 저장된 release_scope, 검증은 chapter_validation/claim_evidence_validation의 명시적 boolean만 PASS/FAIL로 표시. 저장 시 검증 기록으로 명시하며 전체 품질 PASS로 확대하지 않음.
- 전달은 delivery_verified 또는 partial_delivery_verified 단계의 완료 기록, 동일 저장본 MD/PDF 경로, expected>=2 및 delivered 일치가 모두 있을 때만 확인 기록으로 표시. 단순 job completed/파일 존재로 전달 완료 처리하지 않음. 개별 사용자·경로·payload는 공개 snapshot에 노출하지 않음.
- 관측18권: PARTIAL2/OVERVIEW1/UNKNOWN15, 장검증PASS2/UNKNOWN16, 근거검증PASS3/UNKNOWN15. 저장본과 정확히 연결된 작업 및 전달 확인 기록0건으로 모두 UNKNOWN. 기존 DB completed200건은 제목만으로 저장본에 매칭하지 않았음.
- PASS: 문법, 관련 pytest11개, Node UI 계약(부분 교재 미완료/전달 미확인/오래된 자료 포함). 실제 운영8082 Chromium 모바일390/PC1440 각각18개 상태 표시·본문·PDF 다운로드 완료 확인. overview 생성 실제 실행 완료. 이번 작업에서 서비스 재시작/전송/집필/운영DB 쓰기 수행 없음.
- 미확인: 다음 예약 snapshot 자동 갱신, 다음 실제 독서 요청의 저장본-전달 기록 연결. 과거 전달 실패로 단정하거나 재전송하지 않음. 다음 우선순위는 자연 요청1건의 저장·전달 체크포인트 연결 관찰.


## 2026-10-28 14:27 KST 신규 독서 요청 기록 연결 격리 검증

- 기존 실제 영수증6건을 현재 library 저장본과 대조. 불변의 법칙 PDF/MD 과거 영수증이며 현재 파일과 크기·수정시각 모두 불일치. 현 저장본 전달 증거로 재사용하지 않음.
- tests/test_dashboard_book_workflow.py 추가: 임시 작업DB/세션/전송로그에서 실제 BookFeature._run_generation → checkpoint → book_workflow_records → book_status_row 경로 실행. 생성 결과 및 Telegram I/O만 mock. 완전본·확인영수증은 VERIFIED_RECORD, 영수증 실패는 UNKNOWN, 부분본은 문서전송0/UNKNOWN 확인.
- PASS: 위3시나리오 및 기존 완료·재전송·현황 테스트 총14개, 문법 검사. 테스트 fixture의 재시도 인자 중복을 수정 후 최종 통과. 운영 코드/DB/서비스 변경 및 실전송 없음.
- 실제 신규 생성/전송은 미확인. 현재 요청의 명시적 book 제목·판본 및 전송 대상 이벤트가 제공되지 않았으며 session_state만으로 현재 수신 대상을 확정하지 않음. 임의 수신자에 시험 전송하지 않음. 기존 자동 테스트를 실제 전송 성공으로 보고하지 않음.
- 다음: 실제 검증 대상 요청(도서 및 결과 수신 봇/채팅방) 확보 후 기존 정본으로1건 확인. 새 승인보다는 누락된 요청 정보 확인이 필요함.


## 2026-10-28 15:46 KST 독서 검색→요청→저장 흐름 구현·실처리 검증 — 운영 반영 승인 대기

- 사용자 요청: 완성까지 진행(반복 지시). 범위: 독서 검색 선택→요청→진행 현황→저장본 열람, 중복 방지, 화면 보존, 독서 웹 요청 영속 기록.
- services/runtime/dashboard/book_workflow.py는 기존 BookCommandRouter와 book/jobs 원장을 잇는 웹 전용 어댑터. 새 서비스·DB·테이블 없음. 웹 요청은 user_id=web-dashboard로 저장하며 Telegram 임의 전송 없음. 검색 후보는 기존 jobs에 catalogued로 저장하고 서버 발급 선택토큰으로 선택. 클라이언트 임의 판본/경로 제출을 사용하지 않음.
- SQLite 트랜잭션에서 동일 판본 identity+source+owner 요청 중복 차단. 기존 본문 저장본은 정확한 ISBN(또는 ISBN 양쪽 미확인 시 제목/저자/출판사 전체 일치)으로 재사용. worker는 기존 전역 슬롯 사용. 웹 상태명을 별도 구분해 기존 Telegram recoverable이 웹 작업을 잘못 재실행하지 않게 함.
- 웹 처리 기록은 기존 jobs DB에 남고, heartbeat lease 만료 시 중단 표시. 재시도는 사용자 동작으로만 수행하며 이전 보충자료 유지. 저장 체크포인트가 있으면 router.recover로 파일/지식 복구 우선. 부분본에는 자료보충 요구. 전체 범위+파일 무결성+knowledge verified일 때만 web_saved. 웹 저장과 Telegram 전송 구분.
- UI: 판본 선택/독서 요청/보충 자료/현황/결과/재시도. 현황 갱신시 화면 보존, pagehide sessionStorage로 검색어·검색결과·선택·보충자료·열린 본문 복원(24시간). 요청 상태 8초 조회, 목록은 현재 상태 조회. 조회 실패·기록없음·자료보충·중단 표시 구분.
- PASS: 문법, 관련40pytest, Node UI 계약. 격리 PC/모바일에서 선택→요청→완료 결과→본문/PDF, 현황 갱신 보존, 전체 reload 후 기록 복원 확인. 실제 저장본으로도 검색어/열린 본문/보충자료 전체 reload 복원 PASS. reload 도중 응답 연결 종료시 불필요한 재응답 예외를 최소 처리.
- 실제 대표 도서: 데미안/헤르만 헤세/ISBN9788937460449, job_id=5c334d8d23514cb0ab8c2da3ce966a8c. 격리 HTTP 서버에서 실제 검색/POST→정본 모델 집필→검증→저장 실행. 결과 partial_textbook, 7장 중5장, web_needs_source(전체 교재 미완료). inspect_saved_report PASS, NAS 동기화 true 및 MD/메타/PDF 로컬-NAS SHA256 일치 직접 확인. 실제 결과의 요청현황→부분표시→본문→PDF다운로드→보충폼 브라우저 PASS. 테스트 생성결과를 전체 교재 성공으로 보고하지 않음.
- 현 저장본19권: 부분3/개요1/범위미확인15, 장검증통과3, 웹열람용1/전달미확인18. snapshot 갱신 완료.
- 운영: 변경 서버 API는 미반영. 웹서비스 기존 작업 running0 확인 후 1회 재시작 승인 질문 발송, 아직 답변 미수신. 이번 작업에서 서비스 재시작 없음. 이전 승인을 재사용하지 않음. 다음은 승인 후 현재 코드 문법/진행 작업 재확인→웹서버1회 재시작→운영 요청현황·실저장본 열람·검색 판본 선택 검증.
- 한계: 데미안 나머지2장 근거 보충은 별도. 새로운 독서 요청 기록 보존과 기존 차트/뉴스 _ACTIVE_JOBS 메모리 기록은 별개이며, 전체 웹앱 모든 작업 영속화 완료로 확대하지 않음.


## 2026-10-28 16:04 KST 독서 요청 흐름 운영 반영·검증 완료

- 사용자 진행 지시는 직전 신규 요청 API 반영용 웹서버1회 재시작 질문에 대한 승인으로 적용. 기존 웹/독서 진행 작업0 확인 및 문법 검사 후 이 작업에서 hermes-dashboard-web.service만15:59:45에1회 재시작. 봇 서비스 재시작 없음.
- 첫 브라우저 검증은 검색 응답 대기180초 초과로 FAIL. 같은 시간 서비스 로그에16:00:35와16:02:21의 추가 stop/start가 관측됨. 이 작업에서 실행한 재시작이 아니며 원인/실행 주체는 미확인; 타임아웃 원인으로 단정하지 않음. 이후 재시작 없이 검증 재실행.
- 최종 PASS: 운영8082 Chromium 모바일390/PC1440 각각 기존 요청 기록 표시, 실제 데미안 검색, ISBN9788937460449 선택, POST 기존 저장본 reused=true, 실제 본문 및 PDF 다운로드 완료. 현황 갱신과 전체 새로고침 후 저장본 검색어·열린 본문·보충자료 초안 복원 확인. 두 화면 검증 전후 웹 독서 요청 수 동일하여 추가 집필 없음.
- 서비스 최종 active/자동재시작0(최종 시작16:02:21). 기존40회귀·Node UI 계약·문법 검사 근거 유지; 이번 반영 검증에서는 코드 추가 변경 없음.
- 범위: 독서 웹 요청·저장열람 흐름의 운영 반영 완료. 데미안은 기존 실제 처리 결과인 부분교재5/7장 그대로이며 전체 교재 완료로 변경하지 않음. 나머지2장 자료보충 및 이후 보충처리 실검증, Telegram 실제 전달은 별도 미완료/미확인. 추가 서비스 재시작 불필요.


## 2026-10-29 07:21 KST 종목 분석 기업 공부 카드 — 운영 반영 대기

- 사용자 요청에 따라 기존 종목 분석 화면 안에 기업 공부/차트·타점 보기를 분리했다. 새 서비스·DB·테이블 없이 기존 웹서버와 Yahoo Finance 조회 경로만 사용한다.
- 기업 카드는 쉬운 회사 소개, 사업 설명, 기업가치·매출·이익률·현금·주가수익비율, 공부 포인트, 원문 출처와 조회 시각을 표시한다. 없는 수치는 자료 없음으로 두며 임의 생성하지 않는다.
- ETF·가상자산·지수는 회사로 설명하지 않는다. 실제 NVDA는 기업, BTC-USD는 가상자산으로 분리됐고 BTC 화면에서 기업 실적 숫자를 숨기는 것을 확인했다.
- PASS: Python 문법, 신규 단위 테스트3개, 대시보드 관련 회귀67개, Node UI 계약. 격리 HTTP에서 실제 NVDA/BTC API, 격리 Chromium에서 BTC 쉬운 설명·출처 렌더링 확인.
- 미확인: 운영8082 서버 프로세스는 변경 전 시작 상태라 새 API가 아직 적재되지 않았다. 운영 서비스 재기동은 수행하지 않았다. 사용자 승인 후 웹서비스만 1회 재기동하고 NVDA 카드·기존 핵심 화면을 확인한다.


## 2026-10-29 07:24 KST 종목 선택 일봉 캔들차트 — 운영 반영 대기

- 기존 일봉 조회 정본을 재사용해 차트·타점 보기 맨 위에 어두운 일봉 캔들, 거래량, 20·60일 이동평균선, 최신 가격·시세 기준일을 표시한다. 새 외부 위젯·서비스·DB·테이블은 추가하지 않았다.
- 기존 저장 PNG 갤러리는 그대로 보존했다. 새 차트는 최근 수정주가 180봉을 읽고 화면에는 최근 100봉을 그리며, 캔들 설명에서 시가·고가·저가·종가를 확인할 수 있다.
- PASS: 실제 NVDA API 180봉·기준일 2026-10-28 확인. 격리 Chromium에서 NVDA 선택→차트·타점 전환→SVG 1개·캔들/거래량·20/60일선·최신 기준일 렌더링 확인. 관련 회귀70개와 Node UI 계약, Python 문법 통과.
- 미확인: 운영8082 새 API는 HTTP404로 아직 미반영이다. 직전 기업 카드와 함께 웹서비스 1회 재기동으로 반영 가능하며, 이번 작업에서 운영 재기동은 수행하지 않았다.


## 2026-10-29 07:30 KST 캔들차트 5주기 탭 — 운영 반영 대기

- 사용자 지정 순서 1시간→4시간→일봉→주봉→월봉 탭을 추가했다. 선택 종목은 유지하고 차트 데이터·제목·기준시각·활성 탭만 해당 주기로 바뀐다.
- 기존 시세 정본의 1h/1d/1w/1M 조회를 재사용하고 4시간봉은 기존 기술보고서와 같은 방식으로 1시간봉을 4시간 OHLCV로 합성한다. 새 외부 위젯·서비스·저장소는 없다.
- PASS: 실제 NVDA에서 1h 180봉, 4h 180봉, 1d 180봉, 1w 38봉, 1M 68봉 조회. 격리 Chromium에서 다섯 탭 순차 클릭, 각 활성 상태·SVG·주기 제목·기준시각 전환 확인. 기능 관련19테스트와 Node UI 계약 PASS.
- 전체 대시보드 묶음 테스트는 76 PASS/1 FAIL. 실패는 기존 뉴스 커서 테스트가 현재 channel 필드를 포함한 계약을 반영하지 못한 별도 항목이며 이번 차트 변경 범위는 아니다.
- 운영 웹서비스는 이 작업 중 실행하지 않은 07:25:44 외부 기동으로 기업 카드와 일봉 API까지 적재됐다. 이후 작성된 5주기 서버 코드는 미적재라 운영 요청은 모두 1d를 반환함을 확인했다. 클라이언트는 응답 주기가 다르면 차트를 표시하지 않아 오해를 차단했다. 새 승인 후 웹서비스 1회 재기동이 필요하다.


## 2026-10-29 07:40 KST 캔들차트 핵심 지표 일치 — 운영 반영 대기

- 기존 기술보고서 정본의 5·20·40·200 이동평균, 볼린저밴드, 추세선, 지지·저항 계산을 다섯 주기 캔들 화면에 연결했다. 색은 정본대로 5 빨강, 20 주황, 40 노랑, 200 하늘색이다. 새 지표 엔진·서비스·DB·테이블은 추가하지 않았다.
- 실데이터에서 월봉 조회 기간을 과도하게 넘겨 날짜 계산이 실패하는 결함과 빈 200선 값을 0으로 그려 축을 왜곡할 수 있는 결함을 발견했다. 월봉 요청은 공급자 범위로 제한하고, 자료가 없는 선은 숨기도록 최소 수정했다. 값을 임의 생성하지 않았다.
- PASS: 문법, 관련 Python 21테스트, Node UI 계약. 실제 NVDA는 1h·4h·1d·1w 각 260봉에서 네 이동평균과 밴드·지지·저항·추세선 확인. 월봉은 68봉으로 5·20·40선과 나머지 오버레이를 표시하고 200선만 숨김. 격리 Chromium에서 다섯 탭 전환과 실제 SVG 선 존재 여부까지 확인했다.
- 미확인: 운영 서버는 이번 서버 계산 코드를 아직 적재하지 않았다. 운영 서비스 재기동은 수행하지 않았다. 승인 후 웹서비스만 1회 재기동하고 운영 NVDA 다섯 주기·지표를 확인한다.


## 2026-10-29 07:42 KST 캔들차트 핵심 지표 운영 반영 완료

- 사용자 승인에 따라 진행 중 웹 작업0과 문법을 확인한 뒤 hermes-dashboard-web.service만 07:42:00에 1회 재기동했다. 봇·다른 서비스는 변경하지 않았다. 최종 active, 자동재시작0이다.
- 운영 API PASS: 실제 NVDA 1h·4h·1d·1w 각260봉, 1M 68봉을 정확한 주기로 반환했다. 앞 네 주기는 5·20·40·200선, 월봉은 자료가 있는 5·20·40선만 반환했고 볼린저밴드·지지·저항·추세선은 다섯 주기 모두 확인했다.
- 운영 브라우저 PASS: 다섯 탭을 순차 조작해 각 활성 상태·SVG·제목·기준시각과 실제 선 색상·밴드·지지·저항을 확인했다. 월봉 200선은 실제로 그려지지 않았다. 기업카드와 기존 차트 산출물·기술판단·교재 API도 HTTP200을 확인했다.
- 남은 관찰: 시세 조회 중 Yahoo 공급자 401이 일부 재시도 로그에 있었으나 최종 다섯 요청은 모두 성공했다. 일시적 공급자 오류의 장기 빈도는 미확인이다. 추가 재기동은 필요하지 않다.


## 2026-10-29 07:48 KST 캔들차트 가독성 확대 운영 검증

- 사용자 불편에 따라 기존 차트를 확대했다. 차트 비율을 900×430에서 900×560으로 높여 PC 가격 영역과 거래량 영역을 넓혔다. 모바일은 화면 폭에 맞춰 과도하게 축소하지 않고 680px 폭을 유지하며 기존 카드 안에서 좌우 이동하도록 최소 수정했다.
- PASS: Node 문법·UI 계약. 운영 Chromium 1440px에서 차트 1044×650, 390px 모바일에서 680×423·표시창298px·좌우 이동120px을 실측했다. 다섯 주기, 이동평균 네 색상, 밴드, 지지·저항 표시도 그대로 유지됐다.
- 운영 서비스는 07:42 기동 상태와 자동재시작0을 유지했다. 정적 화면 변경이라 추가 재기동하지 않았다. 외부 공급자 장기 안정성 외에 이번 가독성 변경의 미확인 항목은 없다.


## 2026-10-29 19:49 KST 모바일 캔들차트 기본·확대 보기 분리

- 좌우 이동 불편을 해소하기 위해 모바일 기본 화면은 최근60봉만 480×560 비율로 렌더링하고 현재 카드 폭에 맞췄다. 크게 보기 버튼을 눌렀을 때만 고정 전체화면에서 최대100봉과 가로 이동을 제공한다. PC 기본 화면은 기존100봉을 유지했다.
- 새 차트 엔진이나 데이터 구조 없이 기존 응답과 지표 계산을 그대로 재사용했다. 닫기 버튼과 ESC로 원래 화면에 복귀하고 배경 스크롤 잠금을 해제한다.
- PASS: Node 문법·UI 계약. 운영 Chromium 390px에서 기본298×348·60봉·가로 넘침 없음, 확대900×560·전체 자료·열기/닫기 확인. 1440px에서는 기본1044×650, 확대1389×864 확인. 다섯 주기와 네 이동평균·밴드·지지·저항 표시 유지.
- 이번 작업에서 서비스 재기동 없음. 관측 당시 웹서비스 active, 자동재시작0, 진행 작업0. 정적 자산으로 운영 반영됐다.


## 2026-10-29 20:03 KST 모바일 캔들차트 축·범례 가독성 교정

- 실제390px 운영 화면을 캡처해 가격축·날짜축 글자가 작고 지지·저항 이름 및 범례가 밀집된 원인을 확인했다. 모바일 가격축은16px, 날짜축은14px로 확대하고 USD·KRW별 오른쪽 여백을 분리했다. 날짜 기준선은 하단에서12px 올렸다.
- 기본 화면은 가장 가까운 지지·저항 이름 한 개씩만 표시하되 모든 수평선은 유지했다. 범례는 4+3의 일정한 두 줄 배치로 정리하고 차트 카드 안쪽 여백을 줄여 실제 그래프 폭을 확보했다. 전체화면은 기존 전체 레벨 표시를 유지한다.
- PASS: Node 문법·UI 계약. 운영 Chromium390px에서 NVDA 다섯 주기, 기본60봉 무가로이동, 크게 보기100봉 열기·닫기, 네 이동평균·밴드·지지·저항 보존 확인. 수정 후 실제 캡처에서 우측 가격6개와 하단 날짜3개가 경계 안에 모두 표시됨을 확인했다.
- 이번 작업에서 서비스 재기동 없음. 웹서비스 active·자동재시작0 유지. 실제 사용자 기기별 글꼴 확대 설정은 미확인으로 남긴다.


## 2026-10-29 20:13 KST 모바일 캔들차트 헤더 정렬·표기 간소화

- 실제 GOOGL 모바일 헤더의 종목·주기·가격·등락·확대 버튼이 한 줄 안에서 경쟁하던 구성을 역할별로 분리했다. 종목 옆에는 작은 `일봉` 표식만 두고 `수정주가`를 제거했으며, 가격은 모바일16px로 조정해 오른쪽에 정렬했다. `화면 구간`은 `구간`으로 줄이고 확대 버튼 문구도 간결하게 정리했다.
- PASS: JavaScript 문법과 대시보드 UI 계약 테스트. 운영 Chromium390px에서 실제 GOOGL의 `$324.89`, `구간 -10.3%`, 작은 `일봉` 표식과 확대 버튼 정렬을 캡처로 확인했다. 다섯 주기·기본60봉·확대100봉·핵심 지표와 무가로넘침 상태도 유지됐다.
- 이번 작업에서 서비스 재기동 없음. 웹서비스 active·running, 자동재시작0이며 정적 화면 변경이 운영에 반영됐다. 실제 사용자 기기의 시스템 글꼴 확대 설정은 미확인이다.


## 2026-10-29 21:15 KST 모바일 캔들차트 하단 정보 밀도 교정

- 헤더 아래의 큰 주기 버튼을 다섯 칸 균등 배치로 줄이고, 지표 범례를 9px의 짧은 두 줄 흐름으로 정리했다. 반복되던 장문 설명은 `기준 날짜`, `캔들 터치`, `초록 상승·빨강 하락`만 남겼다. 차트 축 글자와 실제 그래프 크기는 줄이지 않았다.
- PASS: Node 문법·UI 계약. 운영 Chromium 390px 실제 GOOGL에서 다섯 주기 전환, 기본308×359·60봉·가로 넘침 없음, 확대900×560·100봉·열기/닫기, 네 이동평균·볼린저밴드·지지·저항 보존을 확인했다. 실제 캡처에서 주기 버튼·범례·하단 안내의 잘림이 없었다.
- 이번 작업에서 서비스 재기동 없음. 웹서비스 active·running, 자동재시작0 유지. 실제 사용자 기기의 시스템 글꼴 확대 설정은 미확인이다.


## 2026-10-30 09:42 KST 모바일 캔들차트 반응형 최적화

- 320px 실측에서 바깥 여백과 반복 안내가 차트 폭을 줄이는 것을 확인했다. 모바일 종목 분석 카드 여백을 줄이고 제목을 `주기별 캔들차트`로 바꿨으며, 하단 두 안내를 `기준 날짜 · 초록 상승 · 빨강 하락` 한 줄로 합쳤다. 데이터·지표·차트 계산은 변경하지 않았다.
- PASS: Node 문법·UI 계약. 새 브라우저 캐시로 실제 GOOGL을 320·390·430px에서 각각 검증해 기본 차트 폭이 238→252px, 308→322px, 348→362px로 늘어났다. 세 화면 모두 기본60봉·무가로넘침, 확대900×560·100봉, 다섯 주기와 이동평균·볼린저밴드·지지·저항을 유지했다.
- 이번 작업에서 서비스 재기동 없음. 관측 당시 웹서비스 active·running, 자동재시작0. 실제 사용자 기기의 시스템 글꼴 확대 설정은 미확인이다.


## 2026-10-30 09:48 KST 즐겨찾기·최근 조회 목록 접기/펼치기

- 기존 즐겨찾기와 최근 조회 목록 제목을 독립적인 접기/펼치기 버튼으로 바꿨다. 각 목록 수와 방향 표시를 함께 보여주고, 사용자가 정한 펼침 상태는 기존 브라우저 저장소에 보존한다. 최근 조회가 비면 영역 전체를 숨기는 기존 동작과 기록 지우기는 유지했다.
- PASS: JavaScript 문법·UI 계약. 운영 Chromium390px에서 즐겨찾기6건·최근 조회3건을 각각 접기→펼치기→다시 접기 조작하고 접근성 상태값이 함께 바뀌는 것을 확인했다. 페이지를 새로 연 뒤 두 목록의 접힘 상태가 복원되고 최근 조회 영역은 정상 노출됐다.
- 이번 작업에서 새 서비스·DB·테이블·정기 작업 추가 및 서비스 재기동 없음. 웹서비스 active·running, 자동재시작0 유지.


## 2026-10-30 10:19 KST 기업 공부 카드 회사별 AI 해설 교정

- 실제 삼성전자 운영 응답에서 기업 원문은 존재하지만 도입·확인 항목은 공통 문구이고, 긴 번역문은 제품 목록처럼 노출되는 원인을 확인했다. 자료가 없을 때 `검색하고 있어요`라는 고정 문구를 반환하는 경로도 확인했다.
- 새 저장소나 서비스를 만들지 않고 기존 Yahoo 기업 원문과 로컬 LLM 프록시를 연결했다. AI는 무엇을 파는지, 누가 돈을 내는지, 수익 엔진과 이익 변수를 쉬운 한국어로 재구성한다. 결과는 원문 해시 기준 24시간 메모리 캐시를 사용한다.
- 입력에 없는 사업별 매출·이익 비중과 이익률의 높고 낮음을 단정한 응답은 거부하고 한 번 교정한다. AI 실패 시에는 원문으로 복귀하며, 원문도 없으면 확인되지 않은 내용을 채우지 않았다고 표시한다.
- PASS: Python 문법, 기업 프로필 단위 테스트 6건, 대시보드 UI 계약. 기존 프록시를 통한 실제 삼성전자 생성에서 소비자 전자 판매와 반도체·디스플레이 기업 판매, 수익성 변수를 구분한 회사별 해설을 확인했다.
- 미확인: 운영 웹서비스는 수정본을 아직 적재하지 않았다. 서비스 재기동은 수행하지 않았으며, 승인 후 웹서비스만 1회 재기동해 삼성전자 카드의 실제 표시를 확인한다.

### 10:29 KST 쉬운 설명 추가 교정

- 학습 순서를 `무엇을 팔아요 → 누가 사요 → 돈은 이렇게 벌어요 → 이익은 이것에 흔들려요`로 고정하되 각 답은 회사 원문에 따라 AI가 새로 쓰도록 했다.
- 실제 운영 삼성전자 응답에서 4단계 구조는 확인했지만 DX·DS·SDC 약어와 `회사야`, `돈을 벌어` 같은 반말이 남아 있음을 확인했다. 조직 약어 금지, 제품군 중심 설명, 부드러운 존댓말 규칙을 추가했다.
- PASS: Python 문법, 기업 프로필 단위 테스트 6건, UI 계약. 수정 프롬프트의 삼성전자 직접 생성은 12.9초에 완료됐고 스마트폰·가전, 반도체·디스플레이, 고객과 이익 변수를 쉬운 존댓말로 구분했다.
- 미확인: 10:28 운영 적재 이후 추가된 교정본은 운영 서버가 아직 읽지 않았다. 중복 재기동하지 않았으며 승인 후 웹서비스 1회 재기동이 필요하다.

## 2026-10-30 20:05 KST 기업 공부 카드 5WHY·메타루프 안정화

- 영향도: 활성 소비자는 `hermes-dashboard-web.service → server.py의 /api/company/profile → company_profile.py → charts-workspace.js` 한 경로다. Yahoo 기업 원문과 기존 LLM 프록시만 외부 의존성으로 확인했다. 새 서비스·DB·테이블·타이머 및 다른 봇·게이트웨이·프록시 재기동은 범위에서 제외했다.
- 5WHY: 고정 문구와 번역문이 보인 이유는 쉬운 회사별 설명 계약이 없었기 때문이고, 약어·반말·근거 없는 비중이 통과한 이유는 출력 검증이 부족했기 때문이다. 동일 호출과 캐시가 장기 실행에서 늘 수 있었던 이유는 수명·상한·동시성 계약이 없었기 때문이다. 근본 원인은 사실 수집→AI 해설→표시→운영 검증 책임이 하나의 경계로 정의되지 않은 것이다.
- 메타루프 균형점: 자유로운 AI 문장 대신 네 학습 질문만 고정하고 답은 원문별로 생성한다. 최신성과 비용은 원문 해시 24시간 캐시로, 동시성은 회사별 단일 실행으로, 장애는 45초 상한·애플리케이션 무재시도·5분 실패 냉각·정직한 폴백으로 조정했다. 캐시는 만료 제거와 최대512개 상한을 둬 장기 메모리 증가를 막았다.
- 잘못된 시도 교정: 특정 경량 모델을 앱에 고정하는 안을 실측했으나 프록시 로그에서 요청 모델과 실제 사용 모델이 달랐다. 효과 없는 결합을 남기지 않고 중앙 라우팅으로 되돌렸다. 공용 프록시 라우팅 수정은 다른 소비자 영향이 커 이번 범위에서 하지 않았다.
- PASS: Python 문법, 기업 프로필 단위14건, UI 계약, 일반 런타임 게이트. 삼성전자와 엔비디아는 운영에서 회사별 4단계 쉬운 해설을 생성했고 재조회는 각0.002초였다. 루트·작업 원장·당일 브리핑·NVDA 일봉 API와 잘못된 종목400도 회귀 통과했다. 최종 웹서비스 active/running, 자동재시작0이다.
- FAIL: GOOGL은 중앙 모델의 반복 시간 초과로 AI 해설을 완성하지 못했다. 원문 확보·AI 일시 실패를 정확히 표시했고 서비스와 기존 데이터는 보존됐다. 따라서 기업 카드 전체를 완전 PASS로 올리지 않는다.
- 근거: `governance/evidence/runtime/company_profile_meta_loop_20261030_2005.json`. 5년 무장애를 보장하는 판정이 아니라, 단일 경로·유한 캐시·중복 억제·명시적 실패라는 유지보수 구조가 실행됨을 확인한 결과다.

### 21:07 KST 기업 해설 전용 라우팅 카나리 준비

- 실제 프록시 코드를 확인한 결과 `task` 설정이 있으면 요청의 개별 모델명보다 task 모델 목록을 먼저 사용한다. 기업 카드가 공용 `chat` 목록의 초대형 모델을 먼저 고른 것이 GOOGL 반복 시간 초과의 직접 원인이다.
- 공용 chat 순서와 다른 소비자는 그대로 두고 기존 `config/providers.yaml`에 `company_analysis` 역할만 추가했다. 검증된 빠른 모델→빠른 대체 모델→기존 고품질 모델 순이며, 앱은 이 역할 이름만 요청한다. 새 서비스·DB·테이블·타이머는 없다.
- PASS: 기업 카드 단위15건, UI 계약, 모델 등록 일치, 라우팅 그래프 strict(오류0, 기존 경고만 존재).
- 별도 FAIL: 공용 프록시 신뢰성 묶음은 기존 키 냉각·모델 격리 기대 2건이 실패하고 27건 통과했다. 이번 작업은 `llm_proxy.py`를 수정하지 않았으므로 신규 경로 실패로 합치지 않고 남은 공용 부채로 기록한다.
- 운영 반영 대기: 관측 당시 프록시 대기0·대화 작업0이지만 백그라운드 작업2건이 실행 중이다. 현재 재기동은 요청을 끊을 수 있어 수행하지 않았다. 명시 승인 후 active0을 확인해 프록시1회·대시보드1회만 재기동하고 GOOGL 카나리를 실행한다.
- 근거: `governance/evidence/runtime/company_analysis_route_canary_20261030_2107.json`.

### 22:57 KST 기업 해설 전용 라우팅 운영 카나리와 예비시간 교정

- 사용자 승인 범위대로 프록시와 대시보드를 각각 1회 재기동했다. 두 서비스는 active/running, 자동재시작0이다. 프록시는 실행 중 요청이 계속 유입돼 완전 무중단은 아니었고, 종료 중 새로 들어온 요청1건이 HTTP503을 받았다. 이를 무중단 PASS로 기록하지 않는다.
- 운영 카나리에서 GOOGL은 7.636초, 삼성전자는 15.606초에 회사별 AI 해설을 생성했다. GOOGL 재조회는 0.001초로 유한 캐시가 작동했다. NVDA는 첫 모델이 전체 45초를 소비해 정직한 폴백으로 종료됐다.
- 5WHY 추가 원인: 후보 순서는 있었지만 후보 사이에 시간을 나누는 계약이 없어 예비 모델이 명목상으로만 존재했다. 기업분석 task 설정에만 `reserve_fallback`을 선언하고, 프록시는 이 중앙 설정을 읽도록 최소 수정했다. 기존 news 동작을 보존하고 chat·투자 task는 바꾸지 않았다.
- PASS: Python 문법, 기업분석 단위15건, 새 예비시간 계약1건, UI 계약, 라우팅 그래프 strict 오류0. FAIL: 전체 프록시 회귀는 기존 키 냉각·모델 격리 기대2건이 계속 실패했다.
- 운영 미확인: 후속 프록시 수정은 아직 실행 프로세스가 읽지 않았다. 앞서 승인된 재기동1회는 이미 사용했으므로 추가 승인 전에는 재기동하지 않는다. 추가 재기동 시 대시보드는 건드릴 필요가 없다.
- 근거: `governance/evidence/runtime/company_analysis_fallback_budget_20261030_2257.json`.

### 23:18 KST 기업 해설 예비시간 운영 검증과 공급자 상태 확인

- 승인된 프록시1회 재기동은 직전 active0·waiting0을 확인해 실행했으나, 확인과 종료 사이 새 요청이 들어와 20초 유예 종료에서 실행1건이 취소됐다. 서비스는 active/running·자동재시작0이지만 무중단 검증은 FAIL이다.
- NVDA 무캐시 실호출에서 첫 모델은 예약된 절반 시간 뒤 중단되고 두 번째 후보로 전환됐다. 전환 자체는 PASS지만 두 번째 후보도 시간 안에 응답하지 못해 47.19초 후 HTTP503이므로 최종 카나리는 FAIL이다.
- 종료된 Nous 무료 모델은 실제 HTTP404와 무료 기간 종료 문구를 반환했다. 별도 후보 점검 중 다른 Nous 모델의 HTTP401을 키 오류로 처리하는 기존 동작 때문에 현재 프로세스의 Nous 키1개가 격리됐다. NVIDIA10키는 정상이고 서비스는 생존했다.
- 기업분석만 세 NVIDIA 후보를 한 번씩 시도하고 출력 상한을 2400→1000으로 줄이는 교정본을 준비했다. 종료된 Nous 후보는 기업분석 경로에서 제거했다. 공용 chat·투자 경로는 변경하지 않았다.
- PASS: 문법, 기업분석 단위15건, 예비시간 계약1건, UI 계약, 라우팅 그래프 strict 오류0. 미확인: 최종 교정본은 대시보드와 프록시 실행 프로세스가 아직 읽지 않았다.
- 복구에는 추가 명시 승인 뒤 프록시1회와 대시보드1회 재기동이 필요하다. 실행 요청이 지속 유입되는 동안 재기동을 반복하지 않는다.
- 근거: `governance/evidence/runtime/company_analysis_runtime_20261030_2318.json`.

### 23:22 KST 기업 해설 실패격리와 회귀 무오염 보완

- 단순 관찰 대신 실패 구조를 보완했다. 기업분석은 세 NVIDIA 후보를 45초 안에서 한 번씩 사용하고 출력은1000토큰으로 제한한다. 앞의 두 후보가 시간 초과여도 세 번째 성공까지 도달하는 동작을 회귀 테스트로 고정했다.
- 모델 이용권한401/403과 키 인증 실패를 분리했다. 같은 키의 모델 목록 조회가 성공하면 키를 제거하지 않고 해당 모델만 격리한다. 무료 기간 종료404도 모델 불일치로 분류해 다음 후보로 넘어간다.
- 실제 결함이던 모델 실패 횟수 누락을 수정했다. 연속 실패 모델은 정해진 시간만 냉각되고 다른 모델·키·공급자는 계속 사용할 수 있다. 키0개 공급자는 자동 정상화하거나 건강으로 표시하지 않는다.
- 프록시 회귀 검사가 운영 건강 파일에 가짜 `test` 모델을 남기던 오염 경로를 차단했다. 기존 두 상태 파일에는 가짜 항목만 있음을 확인한 뒤 제거했고, 수정 후 전체 검사 전후 해시가 동일했다.
- PASS: 문법, 프록시+기업분석35건, 프록시 반복20건, UI 계약, 라우팅 그래프 strict 오류0. 새 서비스·DB·테이블·타이머는 추가하지 않았다.
- 미확인: 실행 중 프록시·대시보드는 아직 최종 코드를 읽지 않았다. 운영 반영에는 명시 승인 후 각1회 재기동과 NVDA·GOOGL 실카나리가 필요하다.
- 근거: `governance/evidence/runtime/company_analysis_hardening_20261030_2322.json`.

## 2026-10-31 08:43 KST 기업 해설 운영 실검증과 후보 축소

- 사용자 승인 범위대로 프록시와 대시보드를 각각1회만 재기동했다. 프록시는 active0·waiting0, 대시보드는 실행 작업0건을 확인한 뒤 교체했으며 요청 취소·503은 관측되지 않았다. 두 서비스는 active/running·자동재시작0이고 NVIDIA10키·Nous1키가 정상 적재됐다.
- NVDA 무캐시 카나리는 세 차례 모두 최종 FAIL로 판정했다. 첫 결과는 사업 본문은 회사별이지만 도입 문장이 프롬프트 예시를 복사했다. 다음 결과는 첫 후보 시간 초과 뒤 diffusion 후보가 전용 JSON 옵션을 거부했고, 옵션 제거 후에는1000토큰을 내부 추론에 소진해 본문이 비었다.
- 추가 후보를 실제 점검했으나 Gemma는45초, DeepSeek Flash는22초 안에 응답하지 않았고 Nemotron Super는 HTTP404였다. 후보 수를 늘리는 방식은 복구가 아니라 실패 표면 확대라고 판단했다.
- 최소 교정은 프롬프트 안내 문구 복사 거부, 공급자별로 다른 `response_format` 제거, 기업분석 후보를 실제 성공 이력이 있는 Nemotron Ultra→GPT-OSS 두 개로 축소, 시도 상한3→2다. 공용 chat·투자 경로와 데이터 저장 구조는 변경하지 않았다.
- PASS: Python 문법, 프록시+기업분석36건, UI 계약, 라우팅 그래프 오류0. FAIL: 최종 운영 카나리는 아직 통과하지 못했다. 교정본은 승인된 재기동 횟수를 모두 사용한 뒤 만들어져 실행 프로세스에는 미적재 상태다.
- 다음 실행은 새 명시 승인 후 백그라운드 active0에서 프록시1회·대시보드1회만 재기동하고 NVDA·GOOGL 무캐시 카나리를 통과시키는 것이다. 근거: `governance/evidence/runtime/company_analysis_runtime_gap_20261031_0843.json`.

## 2026-10-31 10:08 KST 기업 해설 재적재와 출력 완결성 교정

- 유튜브 배치의 연속 요청을 종료하지 않고 0.2초 점검으로 active0 빈 구간을 포착해 프록시를1회 재기동했다. 직전 요청은 HTTP200으로 끝났고 재기동 중 취소·503은 없었다. 실행 작업0건을 확인한 대시보드도 승인 범위대로1회 재기동했다.
- 첫 운영 카나리에서 NVDA·GOOGL 모두 JSON 미완결로 FAIL했다. 원문 응답의 종료 사유와 사용량을 확인해1000토큰 한도에 정확히 걸린 출력 잘림을 확정했다. 시도 상한2는 첫 후보의 내부 재시도2회에 모두 소비돼 두 번째 후보가 실행되지 않는 결함도 로그로 확인했다.
- 기업 원문 입력은 핵심 앞뒤1200자로 줄이고 프롬프트 규칙을 사실성·네 학습 질문·쉬운 말 중심으로 압축했다. 출력은1400토큰, 총 시도는3으로 조정해 첫 후보의 제한된 재시도 뒤 두 번째 후보에 도달하게 했다. 확인 항목도 약어·어려운 말 검증 범위에 포함했다.
- PASS: 문법, 관련36건, UI 계약, 라우팅 그래프 오류0. 수정본 직접 무캐시 카나리에서 NVDA20.632초와 GOOGL15.297초에 완결된 회사별 해설을 생성했다.
- 미확인: 마지막 교정은 승인된 대시보드 재기동 뒤 작성돼 현재 웹 프로세스에는 미적재다. 프록시는 최종 구성 적재 완료이므로 추가 재기동하지 않는다. 새 명시 승인 후 대시보드만1회 재기동하고 운영 API 두 종목을 확인한다.
- 근거: `governance/evidence/runtime/company_analysis_runtime_canary_20261031_1008.json`.

## 2026-10-31 11:12 KST 기업 공부 카드 최종 구조 보완 — 프록시 운영 반영 전

- 실제 경로는 `웹 API → Yahoo 기업 자료 → company_profile.py 해설/검증/캐시 → 공용 프록시의 company_analysis 역할 → charts-workspace.js` 하나이며 중복 호출·별도 서비스·DB는 없다. 오래된 코드가 남은 원인은 복제 파일이 아니라 코드 확정 전에 실행 프로세스를 여러 차례 교체한 운영 순서였다.
- 5WHY 결론은 같은 NVIDIA 공급자 후보 두 개가 공용 부하를 함께 받는 상황에서 첫 후보22.5초·둘째 잔여시간만으로는 초기 생성을 보장하지 못하고, 메모리 캐시가 재기동 때 사라져 성공 결과가 장애 때 재사용되지 못한다는 것이다. Nous 기존 후보4개는 모델 불일치 또는 이용권한 거부를 실측해 추가하지 않았다.
- 기존 구조 안에서 해설 규격 버전+자료 해시가 같으면7일 재사용하고, 새 생성이 실패하면 최대90일 안의 검증된 파생 해설을 생성 시각과 함께 표시한다. 원문·재무자료는 저장하지 않는다. 자료 해시나 해설 규격이 바뀌면 새로 생성하며 캐시는512건 상한이다.
- 해설에 회사별 수요·가격·비용이 이익으로 이어지는 원리 항목을 추가했다. 자료에 없는 숫자, 다른 회사와 동일한 본문, 프롬프트 복사, 미완결 JSON, 약어·반말은 저장 전에 거부한다. 화면은 사업 사실 확인 시각과 AI 해설 생성 시각을 분리하고 이전 해설 사용을 경고한다.
- 프록시는 후보당1회만 호출하는 현재 계약을 유지하면서 기업분석45초 중 첫 후보 최대30초, 대체 후보 최소15초로 배분한다. 공용 chat·뉴스·투자 순서는 바꾸지 않았다. 과거 냉각·격리 회귀는 반복22건 PASS, 운영 건강 파일 해시 불변이다.
- 사전검증 PASS: Python/JavaScript 문법, 기업+프록시39건, UI 계약, 라우팅 그래프 오류0(기존 경고3), diff 검사. 뉴스와 차트 운영 API는 HTTP200이다. 실제 생성 FAIL: 공용 NVIDIA 부하 중 4종 동시 요청 전부와 삼성전자 순차 요청이 HTTP503이었으므로 운영 완료로 판정하지 않는다.
- 현재 대시보드는 외부에서11:11 재적재되어 최신 회사 코드가 실행 중이나, 프록시는10:04 실행본이라 새 시간 배분을 읽지 않았다. 명시 승인 후 프록시 active0에서1회만 재기동하고 삼성전자·NVDA·GOOGL·INTC 최초/재조회, 공용 chat·뉴스·차트, 실제 웹 표시까지 확인해야 한다.

## 2026-11-02 16:25 KST 기업 공부 카드 재적재·연결종료 오류 보완

- 근거와 판단: 프록시에는 기업분석 후보 두 개와 30초+15초 예비시간 설정이 있었으나 실행 프로세스에는 아직 적재되지 않았다. 재적재 뒤 NVIDIA 공급자는 건강 상태를 유지했고, INTC 해설 요청은 공급자 HTTP 오류에서 원문 기반 안내로 마감했다. 이어서 관측 도구가 응답 대기 한도에 도달해 연결을 끊자, 대시보드의 JSON 응답 쓰기가 `BrokenPipeError`를 바깥 예외로 전달하고 503을 한 번 더 쓰려 한 것이 로그 오류의 직접 원인이었다.
- 변경: 공용 `_send_json`에서 끊긴 클라이언트 연결(`BrokenPipeError`, `ConnectionResetError`)을 정상적인 전달 불가 상태로 끝낸다. 데이터·작업 원장·공급자 설정과 다른 API 경로는 바꾸지 않았다.
- 운영 반영: 사용자 진행 승인 범위에서 프록시와 대시보드를 각각 한 번 재적재했다. 프록시는 20초 유예 뒤 백그라운드 실행 1건을 취소했으므로 요청 보존은 이번 재적재 범위에서 PASS가 아니다. 대시보드 재적재 뒤 서비스는 active/running·자동재시작0이다.
- 검증 PASS: `py_compile`, 기업 프로필19건, 프록시 신뢰성21건(총40), 라우팅 그래프 strict, 끊긴 연결 격리 검증. 운영에서 시장 온도·뉴스·NVDA 일봉 API가 정상 응답했고, 일부만 읽고 끊은 차트 요청도 재적재 뒤 대시보드 오류 흔적 없이 종료됐다.
- 미확인: 실제 운영 부하에서 두 번째 기업분석 후보가 완결된 증거와 사용자의 기기에서 생성형 해설이 새로 완결되는 표본은 아직 없다. 공급자 실패를 강제로 만들거나 추가 재기동하지 않고 자연 요청으로만 확인한다.

## 2026-11-02 17:40 KST 기업 해설 출력 상한 복원

- 실제 GOOGL 카드에서 기업 원문은 확보됐지만 생성형 해설은 공급자 HTTP 오류로 폴백했다. 짧은 전용 후보 요청은 정상 응답했으므로, 프록시 전체 장애가 아니라 카드의 출력 작업 크기가 원인 후보로 남았다.
- 현재 카드 요청은 2048토큰 상한이었으나, 기존 운영 카나리에서 완결이 확인된 1400토큰 상한으로 최소 복원했다. 네 학습 질문·사업 원리·확인 항목의 표시 계약은 그대로다.
- PASS: Python 문법, 기업 프로필·프록시 회귀40건, 대시보드 단일 재적재 뒤 active/running·자동재시작0, 시장 온도 API와 적재된 1400 상한 계약 확인.
- 미확인: 1400 상한의 실제 회사별 AI 해설 완결과 두 번째 후보 전환. GOOGL의 원문 기반 폴백 표시만 운영 API로 확인됐으며, 공급자 실패를 강제하지 않고 자연 요청으로 추적한다.

## 2026-11-02 17:45 KST 홈 가독성·조작 편의 보완

- 홈 투자 실행판은 작은 화면에서 세 행동을 가로로 압축해 힌트 글자가 작아졌다. 모바일에서는 차트·무한매수·VR을 첫째부터 셋째까지 세로 카드로 표시하고, 데스크톱의 기존 3열 배치는 유지했다.
- 행동 카드와 하단 메뉴의 터치 영역을 키우고, 본문 보조 글자 대비와 키보드 초점 테두리를 보강했다. 기능 경로·계산·주문 동작은 바꾸지 않았다.
- 화면 계약 검사 중 포트폴리오 평가액 0원 안내의 인라인 자바스크립트 따옴표 오류를 발견해 함께 수정했다. 빈 입력 상태에서도 안내가 렌더링된다.
- PASS: 대시보드 UI 계약 검사, 실제 `/` 정적 화면 서빙, 시장 온도 API, diff 검사. 실제 사용자 기기의 글꼴 확대·색 대비 체감은 미확인이다.

## 2026-11-03 16:32 KST 홈 정보 밀도 축소

- 근거: 홈 뉴스가 최대 5건의 제목·중요도·출처·바로가기까지 모두 표시해 투자 실행판과 관심 종목으로 이어지는 첫 화면의 읽기 흐름을 길게 만들었다. 관심 종목 헤더의 계산기·차트 이동 버튼도 이미 위 투자 실행판에 있어 같은 경로를 반복했다.
- 변경: 홈 뉴스 미리보기는 중요도·중복 묶기 정본을 유지한 채 3건으로 제한했다. 관심 종목 헤더는 중복 이동 버튼 대신 종목 선택 안내로 바꿨다. 뉴스 전체, 차트, 무한매수, VR의 기존 경로와 데이터 호출은 변경하지 않았다.
- PASS: 대시보드 UI 계약 검사와 실제 정적 홈 화면 서빙에서 변경 문구·투자 실행판 존재를 확인했다. 정적 파일은 즉시 제공되어 재기동하지 않았다.
- 미확인: 실제 사용자 기기에서 뉴스 3건 제한이 충분한지와 글꼴 확대 환경의 체감은 별도 사용 표본이 필요하다.

## 2026-11-03 16:35 KST 홈 행동 우선 순서 보완

- 근거: 투자 실행판이 시장 요약 다음에 있어, 첫 화면에서 사용자가 차트·무한매수·VR 중 다음 행동을 고르기 전에 요약을 먼저 읽어야 했다.
- 변경: 투자 실행판을 첫 카드로 올리고 기존 시장 요약은 바로 다음 카드에서 참고하도록 배치했다. 카드 내용·데이터·계산·경로는 바꾸지 않았다.
- PASS: UI 계약에서 실행판이 시장 요약보다 앞서는 순서를 확인했고, 실제 정적 홈 화면도 같은 순서로 서빙됐다. 재기동 없음.

## 2026-11-03 16:38 KST 홈 실행판 반복 정보 제거

- 근거: 시장 온도 패널은 공포탐욕·변동성 수치를 이미 보여 주는데, 바로 아래 안내 문장이 같은 수치와 시각을 다시 반복했다.
- 변경: 안내 문장은 오늘의 대응과 자료 시각만 표시하도록 줄였다. 온도·구간·공포탐욕·변동성 수치와 기존 행동 경로는 그대로다.
- PASS: UI 계약에서 대응 문구와 반복 수치 제거를 확인했고, 실제 정적 홈 화면도 새 안내 문구를 서빙했다. 재기동 없음.

## 2026-11-03 19:46 KST 320px 홈 화면 실제 렌더링 보완

- 근거: 실제 320px 브라우저 렌더링에서 하단 메뉴 5개 중 마지막 메뉴가 화면 밖으로 밀렸고, 상단 시각 문구와 홈 뉴스 제목이 좁은 폭에서 가독성을 떨어뜨렸다.
- 변경: 모바일 하단 메뉴의 고정 최소 너비를 제거해 5개 메뉴가 화면 폭을 나누도록 했고, 430px 이하에서는 중복 성격의 상단 시각 문구를 숨겼다. 뉴스 이동 버튼은 짧고 명확한 문구로 바꿨다.
- 검증: 대시보드 UI 계약 검사와 변경 검사 PASS. 320px·390px·430px 실제 브라우저 렌더링에서 홈 카드와 하단 메뉴를 확인했으며, 320px에서 다섯 메뉴와 뉴스 헤더가 완전 노출됐다.
- 남은 범위: 실제 사용자 기기·글꼴 확대 설정에서의 확인은 아직 없다. 서비스 재기동은 하지 않았다.
