# Hermes 전역 토큰 최적화 — 코드 수정·관측 결과

작성: 2026-10-24 KST. 상태: 코드 수정·로컬 검증 및 승인된 운영 반영 완료. 실제 provider usage 기록 확인, 동일조건 전후 절감률은 미확인.

목표는 동일 정보를 반복 전달하는 원인을 줄이면서 기존 품질·출처·전달 계약을 보존하는 것이다. 새 서비스, DB, 모델 라우터, 캐시 설정은 추가하지 않았다. 모델 교체·문맥 축소·교재 품질 기준 축소는 하지 않았다.






## 2026-10-27 11:06 KST 승인된 프록시 운영 반영

- 사용자 직전 1회 재시작 질문에 승인 응답. 재실행 전 service 시작10/24 07:28:19, 코드mtime10/27 09:09:43, queue/stats active0/waiting0 확인.
- hermes-llm-proxy.service restart 1회 실행 성공. journal 정상 shutdown/application shutdown complete 및11:05:08 새 서비스 시작,11:05:09 application startup complete 확인. 공급자 모델 목록 health 조회 HTTP200. 서비스 active/running, 자동 NRestarts0, queue/stats HTTP200 및 shutting_down=false 재확인.
- 기존 drain 절차로 종료, 강제종료·다른 봇 재시작·수동 뉴스 재처리·시험 모델 생성 호출 없음. 이번 1회 승인 사용 완료이며 재시작 반복 금지.
- 반영 후40초 추가 관찰 포함 llm.request 이벤트 신규0건. 프로세스 반영/기본 건강 상태 PASS, 자연 뉴스 호출 및 fallback 실제 성공·실패율/토큰요금 개선은 미확인. 후속은 기존 이벤트/감사 기록의 자연 호출 표본 비교, 반복 실패 재시도 정책 검증.

## 2026-10-27 뉴스 시간 초과의 대체 후보 예산 확보

- 사용자 진행 승인으로 최소 수정. scripts/llm_proxy.py에서 news 요청이고 남은 시도2회 이상이며 미시도/활성/키보유/비격리 후보가 있을 때만 현재 남은 시간의 절반을 첫 시도 timeout 상한으로 사용. TimeoutException이면 같은 후보 재시도 대신 다음 후보로 이동. 전체 요청 deadline·max_attempts·모델 목록·품질 기준 변경 없음.
- 격리 재현: 가상시계와 모형 HTTP로 기존45초 소진→504 FAIL 확인. 수정 후 첫 모델22.5초 timeout, 두 번째 모델1초 성공(총23.5초) PASS. 이는 가상시계 예시이며 실제 성공률·절감량 측정이 아님.
- 검증: news 후보없음/격리후보/시도1회/다른task는 기존45초 예산 보존, 다중 시도 설정에서도 timeout 후 다른 후보 이동. 관련25회귀 PASS, py_compile2파일 PASS, git diff --check PASS. 기존 budget 테스트4개는 현 배포 MAX_RETRIES=1 및 기본deadline180과 달리 다중시도/90초를 암묵 가정했으므로 fixture에 해당 가정을 명시. 테스트의 모델 상태/결과 기록은 모형으로 격리.
- 재시도 조사: news create_job에는 deadline 미지정, queue 복구는3/10/30분 이후1시간 간격이며 종료 횟수 조건 없음. 원장은 상태/실행 lease를 관리하지만 뉴스 전체 재시도 TTL을 자동 설정하지 않음. 11회 후 성공한 실제 사례가 있어 이번에 임의 횟수로 폐기하지 않음. 후속은 원문 보존 상태에서 재시도 간격·종료 기준 검증.
- 운영 반영 미확인: llm proxy는 active, 시작2026-10-24 07:28:19 KST로 수정 전 프로세스. 서비스 재시작/모델 실호출/운영DB 쓰기 없음. 적용에는 hermes-llm-proxy.service 1회 재시작의 명시 승인 필요. 승인 후 진행 중 요청 확인과 기존 drain 절차를 거쳐 반영하고 자연 호출 결과를 관측할 것.
- 한계: httpx timeout은 네트워크 단계별 timeout이므로 모든 응답 패턴의 엄격한 벽시계45초 보장을 새로 달성했다고 주장하지 않음. 관측된 ReadTimeout이 첫 시도 예산을 독점하는 문제에 한정한 수정. 운영 실패율/토큰요금 개선은 계속 미확인.

## 2026-10-27 뉴스 실패 60건 읽기 전용 조사

- 요청: 직전 개선 보고의 모델 실패60건 원인·반복·비용 조사. 고정 관측창 KST10/26 08:44:18.418737~10/27 08:44:18.418737. 운영DB 읽기전용/10초 statement timeout, 기존 이벤트 및 journal만 조회. 코드·설정·서비스·운영DB 변경 및 모델/전송 호출 없음.
- PASS(관측): admitted639/completed579/failed60, 실패율9.39%. 감사 기록도639건=유효431+validation_failed148+provider_failed60. provider_failed60 전부 raw_response가 proxy request deadline exceeded. 실패 이벤트는 HTTPException만 남겨 상세 원인 단독 판별 불가.
- PASS(교차 확인): 실패60건 각각1초 이내 journal에 NVIDIA nemotron-3-ultra-550b-a55b ReadTimeout 존재. journal에는 동일 correlation_id가 없어 시간 근접 교차 확인이며 개별 네트워크 시도의 일대일 식별은 아님. admitted→failed45.101~45.205초, 중앙45.143초, 합2708.904초(45.15분; 병렬 호출 누적 시간이지 실제 벽시계 지연이 아님).
- 반복: 실패한 원문35건. 실패 횟수 분포1회26건/2회5건/3·4·6·11회 각1건. 이35건의 관측창내 호출94회, 마지막 감사 결과 유효29건·품질탈락5건·공급자실패1건. 기사151858은11회 실패 후12번째 유효,151962는6회 실패. 재시도 자체를 모두 낭비로 판정하지 않음.
- 구조 근거: news consumer가 request_deadline_seconds=45 전달. 현재 proxy 설정 attempt_timeout_seconds=120/max_attempts=2, 실제 단일 호출 제한 min(120,remaining)으로 첫 호출이 전체45초를 소진 가능. 이후 후보 진입 시 remaining<=0이면504. 이는 관측 ReadTimeout→504와 부합하며 공급자가 느린 내부 원인까지 확정한 것은 아님.
- 미확인: 실패 호출의 공급자 usage/청구액은 기록되지 않아 토큰·요금 낭비량 산출 불가. 148건 품질탈락은 provider 실패와 별도이며 품질 기준을 낮출 근거 없음. 큐 attempts는 실패 외 상태변경도 가산될 수 있어 원문별 실패 횟수는 감사 기록으로 계산.
- 다음 우선순위1: 뉴스 전체45초를 유지하면서 첫 시도와 대체 후보의 시간을 배분하는 방안을 격리 재현/검증. 단순 전체 timeout 증가나 재시도 차단은 지연·복구율 악화 위험. 우선순위2: 반복 실패 기사의 재시도 간격/종료 정책을 기존 원장 TTL과 함께 확인하여 무한 반복 방지. 현재 조사만 수행, 운영 동작은 변경하지 않음.
- 집계 증거: tmp/news_retry_investigation_20261027.json. 조사 PASS, 장애 해결/절감 효과 미확인.

## 2026-10-27 08:46 KST 뉴스 모델 입력의 정확한 제목 중복 제거

- 사용자 개선해줘 지시에 따라 실제 모델 입력 낭비 확인. 최근24시간 프록시 관측579완료/60실패(최초 측정창), 실제 usage 입력575858·출력593407토큰. 이 값은 관측된 완료 호출만이며 전체봇/실패시도 비용 또는 전후 절감량이 아님. 별도 모델 호출 없음.
- 운영5434 DB 읽기전용·10초 timeout으로 최신 raw_news1000건의 title/body만 조회.448건은 본문이 제목과 정확히 같거나 제목+개행으로 시작. 기존 extract_with_retry가 제목을 한 번 더 붙여 모델에 전달하는 중복 확인.
- 최소 수정: libs/core/news_consumer_v2.py에서 위 두 조건만 model_text=body 사용. 나머지는 기존 제목+본문 그대로. 뉴스 지침·모델·출력한도·fallback·큐/원장 동작 변경 없음. _parse_and_validate/_save_audit_log는 기존 news_text를 계속 받아 원본/메타데이터/감사 근거 유지.
- 격리 재현: 중복 제목 회귀 수정 전 FAIL, 수정 후 PASS. 제목이 본문의 일부인 경우/중간에 있는 경우/빈 제목·본문 미축약 확인. 뉴스 재시도·원장·장애복구 관련12 PASS, 변경 Python2파일 문법PASS.
- 실제1000건을 실제 extractor 코드(AST 로드,dispatcher 모형)로 전후 비교, 원본 감사 입력1000건 동일 확인. 기사396592→369711자(26881자,6.78% 감소). 실제 EVENT_EXTRACTION_PROMPT 포함2750592→2723711자(0.98% 감소). 근거 없는 수치·문장 요약/삭제 없음. source_type/id 그대로. 표본 읽기 이외 운영DB 쓰기/추가 provider/Telegram 호출0.
- 집계 artifact: tmp/news_prompt_dedup_20261027.json (원문 없음). 글자 수 감소를 공급자 토큰 또는 요금 감소율로 환산하지 않음. 모델 응답 품질의 실전 A/B는 미실시; 원본의 유일한 정보가 남는 정확중복 삭제만 검증.
- 운영 반영: 관측시 기존 news consumer 시작08:45:41,코드 수정08:45:46으로 해당 배치는 수정 이전. 기존 서비스는 유한 배치 종료 후 timer OnUnitInactiveSec10s로 새 Python을 시작하므로 다음 자연 실행부터 적용. 중단·재시작·수동재처리 안 함. 새 프로세스 기동과 실제 모델 사용량 후속 관찰 필요.
- 추가 운영 관측: 수동 조작 없이08:46:59 새 배치 PID2274148로 자연 교체한 당시 active 확인. 후속 조회에서는 inactive로 바뀜. 종료 시 빈 cgroup 경로로 수집된 worker수는 이 배치의 증거에서 제외. 수정 후 신규 배치 기동만 PASS. 개별 호출의 실제 토큰 절감률은 계속 미확인.


## 2026-10-26 18:59 KST 목표 완료 감사 — 구현·검증·승인된 반영 범위

- 직전 턴 분류: progress. 승인된4개 Antigravity 재시작 및 Codex 재시작 요청으로 운영 상태 변경. 이번에는 요청을 반복하지 않고 실제 상태 확인.
- Codex PASS: MainPID1801465,시작10/26 17:28:39,active,NRestarts0. 이전1523020/08:44:28과 달라 요청했던 재시작 완료 확인. Antigravity1/2/3/4도 각각17:27:27/17:27:51/17:27:27/17:27:27 기동·active. 추가 재시작 없음.
- 운영 신규 저장 제한표본 PASS: 재기동 이후 shared_encyclopedia5건(Antigravity2=3건,3=2건), question 길이6/39/96/43/11자, 모두 정책 헤더 없음. 새 사용자 질문으로 저장됨. 저장 시각08:52~09:57UTC. 민감한 원문/답변은 이 문서에 복제하지 않음. Codex·Antigravity1·4의 신규 저장 표본은 아직 없어 미확인. 운영 저장소 직접 수정/모의 데이터 삽입 없음.
- 요구별 감사: (1) 중복 입력·조회 근거는 기존 저장본1715건 중 정책헤더920건/사용자마커누락586건 및 검색2회 재실행 코드로 확인. (2) 최소 수정은5봇 원문변수 보존과 lookup 호출 내 결과 재사용, 현재 소스에도 존재 확인. (3) 정책·사용자 요청·작업 인계 보존은 정책 전체 유지, 실제 모델 prompt 변경 없음, 정책14회귀 및 원문/답변/출처 저장6회귀로 검증. (4) 변경 전후 실제 지도3질의 JSON/순서/점수 동일 비교 기록 재사용, 현재 변경계약 유지. (5) 기존 불필요 재시도 수정은 뉴스 timeout와 교재 영구오류 계약 회귀로 확인, 다시 구현하지 않음. (6) 문법·12봇 구조 검사 기존PASS, 이번 현재 코드 회귀28+교재26=54 PASS. (7) 운영 반영은5개 서비스 수정 후 기동, 실제 저장은2개봇5건으로 범위를 명시.
- 목표에서 요구한 근거 기반 최소 구현·변경 전후 검증·운영 반영 범위 기록을 완료. 전체12봇 E2E,모든 미래 대화,실제 공급자 토큰 절감률은 이번 증거로 입증하지 않음. 실제 비용절감 목표치 자체를 설정하거나 달성했다고 주장하지 않는다.
- 후속 관찰: 나머지3봇 자연 대화 저장 표본 확인, 동일 작업의 실제 usage/품질 비교. 기존 오염 지식 복원·삭제는 수행하지 않음. 별도 브리핑/YouTube/독립백업 안정화 미완료 항목은 그대로 유지.


## 2026-10-26 17:28:36 KST 승인된 독립5봇 운영 반영 — Codex 실행 직전 인계

- 직전5봇 순차 재시작 승인 질문에 사용자 다음 진행 지시. 이1회 반영 범위로 적용, 다른 gateway/worker 재시작 없음.
- cgroup 실제 자식 검사: Antigravity1/3/4는 bot 본체만 존재하여17:27:27 순차 restart. 신규 PID1800741/1800749/1800758,active,Result=success. 모두polling 시작·Traceback0·ERROR0·NRestarts0 확인.
- Antigravity2는 agy 작업 실행 중이어서 처음에는 건너뜀. 해당 자식 종료와 본체만 남은 상태를 다시 확인하고17:27:51 restart. 신규 PID1801063,active,Result=success,polling 시작 확인. 기존 작업 강제 종료 없음.
- Codex 현재 PID1523020,시작08:44:28로 수정 이전이다. 도구 프로세스 ancestry가 Codex 서비스 하위이므로 재시작 시 현재 실행도 종료된다. 아래 인계 저장 후 systemctl --user --no-block restart hermes-codex-bot.service를1회 요청할 예정. 이 기록은 실행 성공 증거가 아니다.
- 다음 세션: 먼저 Codex MainPID/ExecMainStartTimestamp/journal을 확인. 이미 재시작되었으면 반복 금지. 네 Antigravity 재시작도 반복 금지. 다음 자연 대화의 shared_encyclopedia question이 정책 헤더 없이 사용자 원문인지 saved_at과 bot별로 확인. 재시작 성공을 신규 대화 저장 성공 또는 토큰 절감률로 간주하지 않는다.
- 모델 추가 호출/수동 메시지 전송/기존 지식 데이터 삭제 없음. 목표 active 유지; 코드·검색비교·21회귀는 앞 절 근거 재사용. 실제 토큰 절감률 및 장기 운영 검증 미확인.


## 2026-10-26 16:39 KST 대화·작업 반복 낭비 최소 수정

- /goal 사용자 지시로 토큰 최적화 구현 목표 활성화. 기존 정책·모델·대화 기억·캐시 prefix를 줄이거나 변경하지 않았다. 전체 절감률 대신 확인 가능한 원인과 동작을 검증한다.
- 실제 실패 근거: 독립5봇에서 build_autonomy_prompt로 policy+map+resume가 붙은 prompt를 remember_knowledge로 전달. shared_encyclopedia는 질문 앞2000자만 저장하고 전체 질문에서 검색어를 추출한다. 운영 저장본 읽기 집계1715건 중920건의 question이 정책 헤더로 시작하고, 그중586건은 사용자 요청 마커가 없음. 원문 내용 출력/기존 데이터 수정 없음.
- 수정: profiles/hermes_codex_bot 및 hermes_antigravity{,2,3,4}_bot/bot.py에서 꾸미기 전 user_prompt를 보존하고 기억 저장에는 원문을 전달. 모델 전달 prompt는 그대로 유지. 문자열 마커로 원문을 역추출하지 않아 사용자 텍스트의 동일 마커도 보존. 답변·출처·봇 귀속 유지. 기존 오염 기록의 복원은 별도이며 자동 삭제/재처리하지 않음.
- 중복 조회 근거: investigation_lookup.search가 같은 키워드의 area/lesson/decision/incident 검색을 최초 후보 및 교집합 점수 단계에서2번 수행. matches_by_term 지역 변수로 같은 호출 결과만 재사용하여1번으로 변경. 새 영구 캐시/DB/검색 정본 없음. 별도 요청에서는 최신 파일을 다시 읽음.
- 격리 재현: tests/test_token_redundancy_contract.py 수정 전6 FAIL, 수정 후6 PASS. 실제 봇 함수의 prompt 조립·remember 호출 AST를 실행하고 실제 shared_encyclopedia를 임시 저장소에 연결. 원문/답변/URL 보존 및 검색 시 정책 용어 미주입 확인. 검색기별 호출2회→1회/키워드, 기존 교집합 점수 보존 확인.
- 기존 실제 조사지도 비교: 토큰 최적화11개, 뉴스 파이프라인25개, 없는키워드xyz0개 결과 JSON 전체·순서·점수 동일. 단회 경과1.470→0.871초,1.507→0.867초,0.860→0.568초. OS 캐시/실행 부하 영향이 있어 일반 성능 보장 또는 토큰 절감률로 해석하지 않는다. 비교 전 소스·결과: tmp/hermes-token-before-lnu88ocn.
- PASS: 관련 회귀21개(신규6+정책14+지도 profile1), 변경 Python7파일 문법검사,12봇 architecture contract, diff whitespace. 새 모델 호출·Telegram 전송·운영 DB 쓰기 없음.
- 운영 경계: lookup CLI의 다음 새 프로세스부터 수정 사용. 독립5봇은 전부 수정 이전 프로세스이므로 원문 저장 변경의 운영 반영은 미확인. Codex시작10/26 08:44,Antigravity1시작10/19,2~4시작10/13. 이 턴에서 재시작하지 않음. 운영 신규 대화 저장 및 provider 실제 비용 절감은 미확인.
- 재개: 검증된5개 독립봇 재시작에 대한 명시 승인이 필요. 활성 작업 여부를 확인한 뒤 순차 반영하고 현재 대화를 종료시키는 Codex는 마지막에 처리. 다음 요청의 저장 question에 정책 헤더가 없는지 기존 저장소로 확인. 그 후 실제 usage/결과 품질 비교. 목표는 운영 반영 검증이 남아 active로 유지한다.


## 2026-10-24 07:28 KST 승인된 운영 반영

사용자의 “진행”을 직전 요청한 프록시·뉴스 소비자 순차 재시작 승인으로 적용했다. 다른 봇·게이트웨이는 재시작하지 않았다.

- 프록시 재시작 직전 active2/waiting0; systemd 정상 종료 절차를 거쳐 restart 명령 exit0. MainPID3421941→4169914, active/running, Result=success. 이후 /queue/stats HTTP200, shutting_down=false 확인.
- 뉴스 소비자 restart exit0. 이 서비스는 Restart=no, hermes-news-consumer.timer가 배치 실행하는 구조다. 재시작 후 배치 exit0 및 후속 타이머 실행(07:28:44,07:28:59) 확인. 마지막 timer active/waiting, 다음 monotonic 실행시각 설정됨.
- 뉴스 로그의 재시작 이후 집계: error/Traceback/ModuleNotFoundError 각0. 관측된 processed 수치는 모두0이므로 실제 뉴스 신규 분석 성공은 아직 검증하지 못했다. 배치 정상 종료를 뉴스 품질 성공으로 간주하지 않는다.
- 실제 프록시 canary 1회: 가상 측정3+2 합계 요청, task=general, max_tokens128, max_attempts1, deadline25초. HTTP200, NVIDIA nvidia/nemotron-3-ultra-550b-a55b, 2.43초. 답변에 올바른 합계5 확인. provider usage 입력45/출력66/총111.
- 기존 event_log.jsonl의 completed 이벤트에 동일 usage45/66/111 저장 확인. 재시작 이후 관측에서 failed/rejected 동일correlation 중복0. 오류 요청을 일부러 추가하지 않았으므로 운영 오류 분류 검증은 기존 자동 테스트 근거다.
- 실제 사용량 수집은 작동한다. 이 canary는 운영 연결·응답·계측 확인이며 전후 절감률 또는 교재·투자 분석의 품질 검증은 아니다.

다음 우선 작업: 정상 뉴스 배치에 새 요청이 들어온 뒤 provider usage, 실패 복구, 결과 품질을 기존 원장으로 비교한다. 추가 서비스·대량 재처리는 필요하지 않다. 아래 이전 조사에서 “재시작 안 함”은 배포 전 시점의 기록이며 현재 배포 상태는 본 절을 따른다.

## 1. 최근 7일 사용량과 TOP 10의 관측 한계

측정창은 2026-10-16 14:53:35.752760 UTC부터 2026-10-23 같은 시각까지 고정했다. 전체 작업 TOP 10을 확정할 정보는 없다. 실제 DB 관측 5개 작업군과 프록시 입력 추정 5개 작업군을 아래 별도 표로 제시한다. 서로 겹칠 수 있어 합산하지 않는다. 시스템·대화·검색·원문·도구별 실제 토큰 분해 및 요청별 지연/재시도 사용량은 기존 기록으로 복원할 수 없다.

## 2. 우선순위와 최소 수정

|우선순위|근거·원인|변경|
|---|---|---|
|P0 측정|동일 프록시 요청의 admitted/completed/failed/rejected에 입력 추정치 반복 합산|scripts/llm_usage_report.py: admitted만 추정 합산, provider usage 별도 집계, 파일 줄 단위 읽기|
|P0 측정|성공 응답의 provider usage가 원장에 빠지고 SSE 변환에서 유실|scripts/llm_proxy.py: 숫자 usage만 기존 completed 이벤트에 기록, 요청한 SSE에 usage chunk 전달|
|P0 측정|처리 실패 HTTPException이 admission rejected로도 기록됨|scripts/llm_proxy.py: 접수 전 거절만 rejected, 처리 후 오류는 failed만 기록|
|P1 반복|뉴스 timeout 뒤 보조 호출을 의도했으나 실제 전체 dispatcher가 재실행|libs/core/news_consumer_v2.py: 즉시 재호출 제거, 중앙 fallback과 기존 큐 지연 복구 유지|
|P1 반복|교재 영구 오류·후보 소진에 바깥 재시도가 내부 예산을 다시 시작|scripts/knowledge_base/textbook_builder.py: 요청 오류/예산 차단/명시적 후보소진만 즉시 종료|
|P1 출력|텍스트 호출의 명시 max_tokens가 전달되지 않음|libs/core/llm_endpoint.py: 원래 호출자가 지정한 한도를 전달; 새 한도 설정 없음|

수정 테스트: tests/test_news_consumer_timeout_budget.py, tests/test_llm_usage_report.py, tests/reliability/test_llm_proxy.py, tests/test_chart_vision_contract.py, scripts/knowledge_base/test_textbook_pipeline.py.

## 3. 기존 기능 영향과 동일 조건 비교

- 뉴스 동일 timeout mock에서 dispatcher 호출 2회→1회, 오류 반환과 provider_failed 분류 동일. 실제 provider 호출수 및 토큰 절감으로 환산하지 않는다. 관련 신규3개+ledger2개 테스트 통과.

- 교재 모의 dispatcher에서 HTTP400·admission budget·명시적 후보소진503은 각각 2회→1회. 일반503/502/빈응답은 기존 복구 재시도를 유지한다. 이는 dispatcher 호출수이며 provider 토큰 절감량이 아니다. admission 차단은 원래 공급자 호출 0회다.
- 명시 출력 한도 1200/4096/16384가 wire payload에 유지된다. 요청당 호출수 1회는 동일하다. 미지정 일반 작업은 새 한도를 추가하지 않으며 뉴스 기본4096과 이미지 동작을 유지한다.
- 사용량 보고의 추정치 13,950,539→5,435,348은 중복집계 정정이다. 실제 절약으로 계산하지 않는다.
- JSON/SSE 동일 모의 응답의 내용 및 tool call 구조를 보존하며 provider usage 때문에 모델을 추가 호출하지 않는다.
- 기존 교재·독서 source hash/판본/규칙 버전 캐시를 재사용한다. 새로운 캐시는 추가하지 않았다.
- Telegram 수신/전송 안전장치, 실행 원장, 성공 결과 재사용 계약을 변경하지 않았다.

## 4. 실제 경로·품질 검증과 한계

- 기존 완성 교재 KTdHldd2rio: source_hash, artifact_hash, 현재 rule_version 일치, 필수9섹션 순서, 현재 validator와 PDF 무결성 통과. 원문을 로그로 출력하지 않았다. 기존 산출물 검증이며 새 생성 품질의 전후 비교는 아니다.
- 일반 텔레그램 대화: 코드 경로와 최근 usage 확인; 실제 채팅방 E2E 전송 미실시.
- 뉴스: 실제 audit DB 반복/복구 집계 및 기존 중복·재시도 테스트; 변경 후 실제 뉴스 품질 비교 미실시.
- 유튜브: 실제 기존 산출물 검증 + builder/service 캐시·공유전달 회귀. 전체 새 교재 원격 생성 미실시.
- NAS PDF: 로컬 OCR/source hash 회귀. 실제 대량 PDF/OCR 재처리 미실시.
- 투자: 전략 source 계약 회귀; 모델 품질 비교 미실시. 기존 strategy gate 오류는 별도 기록.
- 독서: 장별 집필·복구 회귀. 새 책 전체 원격 생성 미실시.
- 정기작업: 실제 활성 job/실행 오류 확인. 작업 재실행·외부 전송 미실시.
- 소규모 실제 dispatcher document_summary 요청 1건은 0.4초 후 HTTP404, usage 없음으로 실패했다. 성공으로 보고하지 않는다. document_summary 라우팅/등록 확인이 남아 있다.
- 실제 news canary는 세션 전환 중 실행 추적이 끊겼고 결과 파일이 없어 성공 여부 미확인이다. 중복 호출 방지를 위해 같은 요청을 다시 보내지 않았다.
- 프로세스를 재시작하지 않아 이미 실행 중인 프록시/워커에 수정 코드가 적용됐다고 보장하지 않는다.

## 검증 실행 결과

- Python 문법 검사: 수정한 코드·테스트 8파일 통과.
- `python -m pytest -q tests/test_llm_usage_report.py tests/test_chart_vision_contract.py scripts/knowledge_base/test_textbook_pipeline.py scripts/knowledge_base/test_youtube_textbook_service.py`: 59 passed / 9.95초.
- 독서 장별 집필·복구, NAS source hash, 전략 계약, 뉴스 재시도·중복 테스트 묶음: 36 passed / 1 failed / 1.55초. 실패는 `test_strategy_contract_gate.py::test_missing_contract_is_blocked`: BLOCK 출력인데 CLI 종료코드0. 해당 gate는 이번에 수정하지 않았다.
- `tests/reliability/test_llm_proxy.py`: 12 passed / 2 failed. 새 usage/SSE/endpoint 회귀는 통과. 기존 모델 quarantine 및 key cooldown 기대값 실패.
- `tests/test_proxy_budget_contract.py`: 4 passed / 4 failed. 기존 설정 기본deadline90초 기대와 현재180초, 키/모델 재시도 계약의 불일치.
- 프록시의 이번 변경만 역적용한 메모리 소스로 재실행해 위 기존 프록시 실패6개가 동일하게 재현됨을 확인했다. git HEAD에 해당 파일이 없어 Git baseline은 사용하지 못했다. 기존 실패를 이번 회귀 통과로 덮지 않는다.
- 두 proxy 테스트 모듈을 한 pytest 프로세스에 함께 로드하면 Prometheus 중복등록 수집 오류가 있어 분리 실행했다.
- 조사지도 INDEX.yaml은 기존 사용자 변경을 유지하며 이 보고서 항목만 추가했고 YAML 파싱과 lookup 탐색으로 확인했다.

## 5. 남은 위험과 운영 책임

프록시 계측은 성공한 최종 응답의 usage만 기록한다. 실패한 시도·검증거절·취소 중 완료된 공급자 요청의 비용은 여전히 빠질 수 있다. 이를 전체 비용으로 부르지 않는다. 모델별 성공률/품질/지연의 동일조건 비교가 없으므로 모델 배분은 변경하지 않았다. 독립 CLI 브리지 usage 누락, 반복 정책 주입, 정기작업의 불필요 agent 단계는 후속 검증 대상이다.

정본 책임은 기존 dispatcher/proxy/builder/report에 유지한다. 코드·라우팅·provider 응답 형식 변경 시 관련 계약 테스트로 검증한다. 별도 감시 서비스나 자동 재처리 작업은 만들지 않는다. 장기 검증은 기존 원장 데이터로 수행한다.

다음 우선 작업은 검증된 프록시 변경을 승인된 유지보수 시점에 반영하고, 동일 대표 입력의 실제 usage와 품질을 비교하는 것이다. 기대효과는 추정 절감 주장 없이 실제 입력·출력·캐시 비용과 실패 복구비용을 구분하는 것이다.

---

# Hermes 7일 토큰 관측 감사

기간: 2026-10-16T14:53:35.752760+00:00 ~ 2026-10-23T14:53:35.752760+00:00 (UTC). KST 2026-10-16 23:53:35 ~ 2026-10-23 23:53:35.

## 실제 usage와 추정치 분리
- canonical session_model_usage가 있는 DB 6개를 readonly로 열고 symlink resolve 후 중복 경로 제외. 기간 안 first_seen 및 last_seen을 모두 가진 5개 누적 행만 집계. 경계 횡단 행 0.
- provider 응답에서 정규화되어 저장된 DB: 160 calls, 비캐시 입력 4,155,520, 캐시 입력 11,219,040, 입력 합계 15,374,560, 출력 28,938, 총 15,403,498.
- DB input_tokens는 agent/usage_pricing.py:1218,1241,1271에서 캐시 토큰을 뺀 값. Proxy 원본 prompt_tokens는 캐시 포함이므로 이 둘을 같은 정의로 합치면 안 됨.
- 이 수치는 Hermes 전체 사용량이 아님. 직접 API 호출·독립 브리지·독서 Codex 경로 등이 DB 기록을 우회할 수 있음. 계정 청구서 대조 미실시. session_model_usage의 요청별 시각은 보존되지 않아 경계 횡단 누적 행은 정확한 7일 배분 불가.
- 시스템/대화/검색/원문/도구/재시도 구성별 provider 토큰은 기록이 없어 미확인. DB task 공란은 작업 성격을 임의 추론하지 않음.

## DB 관측 순위 (5개만 관측되어 TOP10 조작하지 않음)
|프로필|작업|호출|비캐시 입력|캐시 입력|출력|
|---|---|---:|---:|---:|---:|
|supervisor_bot|unknown|156|4124066|11219040|28350|
|jiwoo_hermes_bot|unknown|1|30516|0|49|
|supervisor_bot|title_generation|1|389|0|356|
|supervisor_bot|approval|1|448|0|16|
|jiwoo_hermes_bot|title_generation|1|101|0|167|

모델은 모두 nvidia/nemotron-3-ultra-550b-a55b. 주 루프 provider nvidia, 보조 작업 provider auto.

## Proxy 요청 원장 (provider usage 전무, 입력 추정치만 존재)
|작업|admitted|completed|failed|rejected|admitted 입력 추정|
|---|---:|---:|---:|---:|---:|
|news|5041|3365|1676|1682|5082175|
|investment_image|4|2|2|19|239450|
|youtube_textbook|37|37|0|0|111919|
|document_summary|12|12|0|0|1124|
|unknown|48|28|20|20|680|

- admitted 5,142, completed 3,444, failed 1,698, rejected 1,721. failed 1,698건은 모두 동일 correlation의 rejected로도 기록됨. 독립 실패 3,419건으로 보고하면 오집계. 실제 rejected-only 23건.
- admitted 추정 입력 5,435,348. news가 5,082,175 (93.5%), 호출 5,041/5,142 (98.0%). 이 숫자는 낭비량이나 실제 과금 토큰이 아님.
- 기존 보고서는 admitted+completed+failed+rejected 추정치를 모두 더해 13,950,539로 집계. admitted 합계와 차이 8,515,191은 보고서 중복 및 거절 포함 오류이며 실제 절감으로 보고하면 안 됨.
- 원장 provider usage 필드 관측 0/12,005 events. retry/fallback 내부 provider 호출 횟수·usage 없음. Proxy와 DB 사용량은 경로가 겹칠 수 있으므로 합산 금지.
- 진단용 작은 요청도 포함돼 있어 작업별 대표 입력 품질/지연 비교는 이 기록만으로 할 수 없음.

## 변경 및 검증
부모 에이전트 승인으로 scripts/llm_usage_report.py와 tests/test_llm_usage_report.py만 수정.
- 전체 171MB 파일을 메모리에 로드하지 않고 줄 단위 순회.
- admitted에서만 입력 추정 합계. event_id 또는 correlation_id+event_type 중복 제거.
- 미래 이벤트 제외, naive 시각 UTC 처리.
- completed data.usage의 유효한 prompt_tokens/completion_tokens만 실제 값으로 따로 집계. cache_read_tokens는 실제 입력의 부분집합으로 표시.
- provider_usage_observed, provider_usage_calls, duplicate_events_skipped로 관측 여부 명시.
- python -m py_compile 성공; python -m pytest -q tests/test_llm_usage_report.py → 4 passed.
- 실제 모델 설정, 문맥, 출력, 재시도·전송 동작 변경 없음. 결과 품질 영향 없음. 새 계측은 부모의 proxy 수정과 연결되며 운영 적용 이후 실제 누적 검증 필요.

## 다음 조사 우선순위
1. news admitted 5,041건/failed 1,676건의 동일 원본 반복·복구 원인을 기존 뉴스 큐에서 추적. 가장 큰 관측 호출 비중.
2. 기존 ledger에 provider usage 및 실제 작업 라벨을 기록한 뒤 같은 입력 전후 비교. 새 DB/서비스 없이 측정 공백 해소.

집계 원자료(민감 원문 제외): /tmp/hermes-token-usage-data.json. 재현 집계 코드: /tmp/measure_hermes_usage.py.


---

# Runtime 토큰 조사 2026-10-23

## 조사 범위와 근거
12봇·gateway·CLI bridge·cron의 실제 경로를 읽기 조사. 운영 서비스 재시작, 모델 호출, 외부 전송 없음. 조사지도 root-cause-nous-429-prompt-trim-20260911, llm-lane-prompt-projection-20260911, llm-provider-model-management-map-20260910과 llm-endpoint-router 스킬을 참고했다. 과거 문서 수치는 현재 실측으로 재사용하지 않았다.

## 실제 경로
- scripts/gateway_topology.py: 공유 gateway 7개 프로필과 독립 Antigravity 4개+Codex 1개. systemctl 읽기 조회에서 해당 6개 서비스 모두 active 확인.
- gateway 실제 ExecStart: hermes-agent/.venv/bin/python -m gateway.main --config resources/config/bots/jiwoo_hermes_bot.yaml.
- gateway agent: agent/system_prompt.py, prompt_builder.py → run_agent.py → agent/conversation_loop.py → agent/transports/chat_completions.py. 메시지·시스템지침·도구 결과를 반복 호출에 포함하고 토큰은 provider usage로 반환. 한 사용자 작업당 호출수는 tool loop와 retry에 의존하므로 고정 1회 아님.
- agent/agent_init.py:1826 기본 API attempts 3(config override 가능); run_agent.py:4975 SDK max_retries=0으로 중첩 SDK 재시도 차단이 이미 있음. 무조건 추가 차단을 도입하지 않음.
- agent/prompt_caching.py: 기존 Anthropic cache_control planning과 정적/동적 분리 지원. chat_completions.py:868 cached_tokens/creation_tokens 추출. 실제 Nous/NVIDIA cache hit는 별도 증거 없으므로 미확인.
- gateway config 파일의 model은 Nous meituan/longcat-2.0:free / max_tokens8192; routing_preference.yaml에는 Nous inclusionai/ling-3.0-flash-sante:free /131072. 값 차이는 병합/우선순위 가능성이 있어 현재 실제 provider 모델로 단정 불가.
- Antigravity 4개 bot.py는 build_autonomy_prompt → agy --model + 대화 재개 경로. 브리지 1호출 안의 모델 호출수/provider usage는 CLI 내부여서 브리지 코드만으로 산출 불가.
- Codex bot.py:1292 build_autonomy_prompt → codex exec [resume session] → 결과. --ignore-rules로 workspace hook의 전체 planning history 재삽입 방지 이미 적용. 실제 모델은 selected_model(chat_state).

## 확인된 낭비/측정 결함
1. scripts/hermes/autonomy_prompt.py:178: 모든 CLI 브리지 user turn마다 정책 전문 2546자+지도 후보 부착. resume 세션에는 반복 정책이 사용자 기록에 누적될 가능성. provider prompt cache와 compact 영향 미측정. 안전 정책 재주입 계약 때문에 이번 변경 제외.
2. scripts/llm_usage_report.py:48: admitted+completed/failed에 동일 estimated_tokens가 있어 누적 시 이중 합산. scripts/llm_proxy.py:1231,1237에서 같은 요청값 기록 확인. provider usage 아님. root에 별도 수정 전달.
3. libs/core/llm_endpoint.py:1064-1094: text caller의 explicit max_tokens 유실; 뉴스는 explicit 존재하면 default도 제거되어 상한 통째로 유실. 이미지에서만 전달. 최소 수정 적용(아래).
4. profiles/hermes_codex_bot/bot.py:617 usage 계산은 token_usage_record만 파싱. 최신 Codex event_msg/token_count 포맷 지원 여부 확인 필요. root 계측 영역으로 전달.

## 정기작업
- gateway/run.py:27050 multiplex profile cron home 순회 구현 확인. root cron/jobs.json은 최근 실행이 9/15이며 10월 현재 실행이라 단정하면 안 됨.
- profiles/jiwoo_hermes_bot/cron/jobs.json:23개 중 enabled7, enabled no_agent4, enabled agent3.
- telegram-knowledge-bridge-cron(f2280f784ae1):30분, 이미 완결 script 실행+processed 출력인데 no_agent=False. 최근 last_error는 config drift 보호로 'No inference call was made'. 현재 토큰비용 0이며 변경으로 얻을 실측 절감률 없음. no_agent 전환은 모델 불필요 단계 제거+기능복구 후보.
- investment-replay-cron(df8feda44058):매일, 위와 동일. script는 DB sync하고 결과 출력. 현재 drift guard 실패.
- sync-nvidia-models(69a200cf94dd):주간, script가 모델 설정을 자동 교체함. no_agent=False며 최근 Nous 인증 오류. 외부 모델 호출 제거 가능하나 모델설정 변경 부작용 검토 필요.
- cron/scheduler.py:2814의 기존 no_agent는 agent 생성 이전 분기이며 stdout 전달, empty/wakeAgent=false 침묵, 실패 알림 계약 보존. 새 scheduler 필요 없음.

## 적용 변경과 검증
- libs/core/llm_endpoint.py: 명시 max_tokens를 text/image 공통 payload에 그대로 전달. news 미지정 default4096 보존; 다른 task 미지정은 한도 추가 없음. 모델/출력 품질 기준/라우팅 변경 없음.
- tests/test_chart_vision_contract.py: 기존 mock HTTP 계약에 text news1200/textbook4096/summary16384 각각 wire 전달, 일반 미지정 유지 추가. 기존 이미지2000 및 뉴스기본4096도 검사.
- python -m py_compile libs/core/llm_endpoint.py tests/test_chart_vision_contract.py PASS.
- python -m pytest -q tests/test_chart_vision_contract.py →13 passed 0.40s.
- 실제 provider 호출 없음. 변경 전후 provider 토큰절감·품질효과 미측정. 동일 mock 요청의 호출 횟수는 요청당1회 그대로이며 payload 계약만 수정. 실행 중 프로세스 적용 여부는 재기동 없이 보장 못함.


---

# 교재·PDF·독서 조사 및 검증 (2026-10-23)

범위: 현재 코드의 생성/재시도/체크포인트 경로. 공급자 실사용량은 본 하위 조사에서 조회하지 않았으므로 아래 호출수는 코드상 수 또는 mock 실측이며 provider token 실측이 아니다. 운영 재시작/전송/실제 모델 호출 없음.

## 기존 정본 재사용
공유 정책, investigation_lookup 결과, investment-knowledge-pipeline 및 session-retro-20260911-youtube-textbook-root-cause 문서, llm-endpoint-router, knowledge-dedup-ops, pdf-study-pipeline, book-report 스킬을 읽었다. 오래된 스킬의 모델 목록보다 현재 코드/라우터를 우선했다.

## 실행 경로
- 유튜브: youtube_textbook_service.py:919 source_digest+rule_version 작업 키, 실행 ledger 및 공유 전달 구독 → textbook_builder.build_textbook_sectionwise:257. 자막 18,000자 이하 9개 섹션 각각 전체 원문/규칙 전송, 섹션당 정상 1회·짧은 응답 1회 보완(:468). 18,000자 초과는 12,000자 청크당 근거 추출 1회(요청 max_tokens=1200), 이후 청크 노트 합본을 각 9개 섹션에 전송. 섹션 요청 max_tokens=4096, 내부 프록시 시도 max_attempts=5. 교재 이해지도 claim/numbers만 추가하므로 evidence_notes가 별도로 이중 삽입되지는 않는다(textbook_prompt.py:206-230).
- 기존 캐시: textbook_builder.py:367-405 근거청크 source hash 체크/완료청크 재사용 및 매 청크 checkpoint, :414-421 섹션 source_hash+rule_version 재사용. 신규 캐시 필요 없음. 현재 state metadata 총92개(완료44/실패48), section_checkpoint 보유2개. 이 수치는 누적 파일 상태이며 7일 실패율/중복률이 아님.
- 독서: book_report_service.py:1360-1426 판본 book_id+evidence snapshot 기반 chapter cache; chapter_writer.py:90-166 장별 1회 집필, 설명 부족만 1회 보완, source/validation 실패는 재집필 차단, 체크포인트 즉시 저장. 장 전용 근거 최대8000자(:45), 종합합성은 장별 균형 digest6000자(book_report_service.py:574) 사용. 기본 writer 모델은 writer_adapter.py:13 gpt-5.6-sol, medium reasoning, 합성은 low; 실제 환경 override 여부 미확인. 성공 경로 기본 C개 미캐시 장+필요한 보완+합성1회. proxy opt-in 외 중복 fallback 기본 비활성(:681). 정규식 주장추출 기본이며 BOOK_REPORT_MODEL_CLAIMS=1 때만 LLM 추출(:419).
- 독서 research_pipeline.py:864-1127 판본 검증/근거역할/출처를 유지하는 기존 캐시 사용. 24시간 TTL(:1169). chapter 내용과 원본은 구분됨.
- PDF/NAS: nas_ocr_pipeline_v3.py:296-415 PyMuPDF/pdftotext 및 Tesseract 로컬 OCR, 이 경로 LLM 호출0. :214-219 파일 source hash로 변경 감지; :436-481 기존 결과 재사용. document_pipeline_core.py는 deterministic 문서ID/hash/지식DB 저장 파이프라인이며 직접 LLM 호출 미발견. 모든 NAS downstream 분석이 0회라는 의미는 아님.

## 확인된 결함 및 적용 변경
1. textbook_builder.py:149-255 외부 retry 2회가 요청 오류/프록시 후보 소진도 재호출하여 각 내부 최대5회 budget을 새로 열었다. 본 수정은 provider_budget_blocked, HTTP400/401/403/404/413/422, HTTP503 all candidates failed만 즉시 종료. HTTP502·일반503·빈 응답·기존 timeout 복구는 유지. 품질 규칙, 원문, 출력량, 전달로직 불변.
2. libs/core/llm_endpoint.py:1064-1094 텍스트 explicit max_tokens가 누락되고 image_url 경로만 전달되는 결함을 root에 전달. 근거추출1200/섹션4096 지정이 실제 payload에 반영되지 않는 구조. 이 파일은 본 에이전트가 수정하지 않음.

## 동일조건 검증
수정전/후 synthetic evidence와 동일 fake dispatcher 오류 반환 비교: HTTP400 2→1, admission budget 2→1, exhausted503 2→1. 이 값은 dispatcher 호출수이며 provider tokens 절감량은 측정하지 않음. 원래 admission 차단은 실제 provider 호출0이므로 토큰절감으로 산정 불가.
py_compile builder/test 통과. python -m pytest -q scripts/knowledge_base/test_textbook_pipeline.py scripts/knowledge_base/test_youtube_textbook_service.py => 42 passed (9.80s). _call_llm 정본 동기 entrypoint를 통한 영구오류4경우/일시실패3경우 회귀 포함. 전체 유튜브 서비스 캐시/공유전달/전달실패 테스트 함께 통과.

## 미확인과 다음 순서
- 실제 provider usage에 기반한 7일 작업 TOP10/절감 토큰/품질 비교는 root 계측과 결합해야 함. mock 검증으로 설명깊이 개선이나 실제 절감률을 주장하면 안 됨.
- 가장 안전한 운영 재사용 확인은 youtube_textbook_service의 기존 완료물 조회/검증 경로 또는 source_hash+rule_version 일치 섹션 checkpoint 조회이며 force=True는 기존 검증 근거를 버리고 재호출하므로 피한다. 실제 원문을 출력/로그로 내보내지 않는다.
- 후속 1순위: root의 explicit max_tokens 전송 수정 및 proxy payload 회귀. 기존 상한을 회복하여 불필요한 output 방지.
- 후속 2순위: evidence digest가 사례·조건·인과 설명을 보존하는지 실제 기존 긴 교재 샘플 품질평가. 9번 반복문맥은 현재 근거충실도 계약이므로 측정 없는 축소 금지.


---


# 뉴스 7일 반복 호출 원인 감사

기간: 2026-10-16T14:53:35.752760+00:00 ~ 2026-10-23T14:53:35.752760+00:00. 기존 /tmp/hermes-token-news-data.json 및 usage 감사 재사용. DB 트랜잭션 READ ONLY, 집계만 출력. 원문·API 키 출력 없음.

## 확인된 근거
- llm_audit_log 6,255행 / 원본 3,342건. 유효 2,467, provider_failed 2,921, validation_failed 867.
- 동일 원본+동일 prompt_text 재시도 추가 2,913행 / 반복 원본450건. 여기서 prompt_text는 추출기에서 뉴스 title+body만 저장한 것으로 실제 시스템 템플릿 전체가 아님.
- 성공 후 추가 분석 0, 중복 성공 원본 0. 실패 후 성공한 원본 360건. 따라서 반복 2,913건 모두 낭비 또는 제거 가능이라고 단정할 수 없음.
- provider_failed 중 budget 문자열 1,666행은 모두 정확히 provider_budget_blocked:secondary_not_allowed_for_lane. prompt_budget_exceeded, all_nous_models_cooldown, proxy attempt budget은 각각 0.
- lane 차단 1,666행의 UTC 일자: 10/16 1,508, 10/17 158, 이후 0. 현재 libs/core/llm_budget_gate.py:8-10은 모든 lane secondary_allowed=True. 과거 정책 문제를 현재 미해결 장애로 보고하지 말 것.
- 이 차단은 libs/core/llm_endpoint.py:1128-1140에서 _call_nous_secondary가 HTTP 요청 전에 반환한 결과. secondary provider 실제 호출이나 과금 토큰 소비를 의미하지 않음. 이전 primary 시도 여부는 해당 감사 행만으로 미확인(회로 차단 경로에서는 primary 호출도 생략).
- audit의 provider_failed에는 로컬 admission 실패가 섞임. 원장 news admitted5,041와 audit6,255는 동일 단위가 아니므로 합산하거나 1:1 대응하지 말 것.
- audit 867 validation_failed는 현재 extract_with_retry에서 quality_rejected로 처리되어 재시도 안 함. 실제 validator가 낮은 신뢰도 외 JSON 형식 실패도 None을 반환할 수 있어 상세 품질 원인은 별도 분리 필요.

## 실제 코드와 판단
- libs/core/news_consumer_v2.py:96-120: 실패 분류는 degraded 여부만 나눠 admission까지 provider_failed로 기록. 계측상 실패 발생 단계 구분 공백.
- 같은 파일 :180-209: FAILED를 3/10/30분 및 이후 1시간 뒤 재활성화. 현재 실패는 :372-378에서 extraction_failed로 일반화. 영구 오류와 일시 오류 구분 부족하지만 이를 일괄 FAILED_FINAL로 바꾸면 복구 가능한360건의 성공을 해칠 수 있으므로 즉시 변경 부적합.
- 같은 파일 :66-81: timeout시 dispatcher.call을 _force_direct_nous_fallback=True로 다시 호출. llm_endpoint.py:831은 이 호출에도 proxy를 먼저 호출하므로 '보조 경로 즉시1회' 주석과 실제 경로 불일치. Proxy 소유 fallback이 정본이면 이 consumer 차원의 재호출 제거가 최소 변경 후보. 부모가 수행하는 proxy 재시도 정책 수정 및 기존 테스트와 함께 판단해야 함.
- 성공 결과 재사용: 소비자의 ledger/event 체크가 존재하고 성공후재분석0이라는 관측과 부합. 새 캐시 추가 근거 없음.

## 변경·검증 및 남은 한계
초기 조사 단계에서는 운영 코드를 수정하지 않았고, 아래 후속 절에서 현재 최종 수정을 기록한다. READ ONLY DB 집계와 호출 코드 경로 확인. 모델 실호출·재시작·메시지 전송 없음. 입력/출력 provider usage가 audit에 없어 뉴스 실제 토큰 절감률, 전체 시도수 및 품질 전후 비교는 미측정.

우선순위1: 기존 timeout 이중 재호출 경로를 proxy 정본 정책과 일치시키고 fake transport로 동일 입력의 호출수 및 성공fallback을 검증. 우선순위2: 기존 audit에 admission과 provider 실패를 구분하여 로컬 거절을 과금 실패로 오인하지 않도록 개선(새DB 불필요).

## 후속 승인된 최소 수정 및 회귀 검증
부모 승인 후 libs/core/news_consumer_v2.py:_call_proxy의 timeout 전체 dispatcher 재호출만 제거. 현재 dispatcher/proxy 정본이 fallback을 소유하므로 소비자는 원래 실패를 보존하여 기존 큐 지연 재시도로 넘긴다. 큐 회복·성공 보존·전송 코드는 변경하지 않음.
- 신규 tests/test_news_consumer_timeout_budget.py: timeout 단1회 및 provider_failed 유지, 성공 내용/parsed event 불변, 일반 오류 보존 검증.
- py_compile 성공, 신규3개+기존ledger2개 = 5 passed(0.16s).
- /tmp/news_timeout_compare.py: 제거 전 분기를 복원한 비교 코드와 변경 후 production class AST를 같은 ReadTimeout mock으로 실행. dispatcher 호출2→1, 반환값 둘 다 ('ReadTimeout',False). 이는 dispatcher 경계의 통제된 mock 비교이며 provider 호출수·과금토큰·운영지연 절감으로 환산하지 않음.
- 역사적 secondary_not_allowed_for_lane 1,666행은 현재 코드의 secondary_allowed=True로 해결된 정책 상태이며 최근 관측5일 발생0. 이를 신규 수정의 절감효과에 포함하지 않음.
- 실제 운영서비스 재시작하지 않음. 실행중인 뉴스 소비자에 새 코드 적용 여부와 운영 성공률 변화 미확인.

## 2026-10-24 09:21 KST 운영 후속 관측

관측 구간: 배포 07:28:19~09:21:47 KST, 약1시간53분. 원장·DB 읽기전용 집계이며 모델 호출/서비스 재시작/재처리/외부 전송 없이 확인했다.

- 프록시 news admitted61, completed54, failed8. completed 중1건은 구간 시작 전 접수된 경계 요청이므로 admitted와 단순 합산하지 않는다. usage가 있는 뉴스 성공응답53건: 입력63,993, 출력72,967, 합계136,960토큰. 최종 성공응답 usage만 포함하며 실패한 공급자 내부시도 비용은 미포함이다.
- 뉴스 audit58행/원본52건: 유효42, provider_failed8, validation_failed8. 실제 provider 호출 원장과 audit는 측정 단위·기록 시점·fallback 경로가 달라 일대일 대응하지 않는다.
- 같은 원본·저장된 뉴스 본문 재시도 추가6건/원본4개. 성공 이후 추가 분석0, 중복 성공0. 과거 실패 후 이번 구간 성공으로 회복한 원본4건. 불필요한 성공 결과 재생성 없이 복구 경로가 작동함을 관측했다.
- provider_failed8건은 timeout 계열. validation_failed8건은 기존 응답 파서로 원문을 메모리에서 검사한 결과 모두 기존 confidence 임계값 미달이었다. 파싱 실패가 아니며 기존 품질 기준은 유지된다. 이는 내용 정확성·근거충실도의 독립 평가를 대신하지 않는다. 원문/응답은 출력하지 않았다.
- 동일 길이의 배포 전 구간(05:34:50~07:28:19 KST): audit11행/원본10건, 유효9, provider_failed2, 추가재시도1, 성공후재분석0. 배포 후 원본52건으로 입력 구성과 처리량이 다르므로 실패율·토큰 절감률의 인과 비교에 사용할 수 없다. 배포 전 provider usage도 없어 동일 조건 토큰절감률은 계속 미확인이다.

판정: 실제 뉴스 분석·사용량 기록·실패 복구·품질 게이트가 운영에서 작동한다. 전체 절감률과 설명 품질의 전후 동등성은 아직 확정할 수 없다. 추가 코드 변경은 하지 않았다.
다음 우선순위: timeout8건의 공급자 시도·지연을 기존 원장과 대응해 분석한다. 복구 가능한 요청을 차단하지 않으면서 남은 재시도 비용을 찾는 것이 목적이다.

<details><summary>민감 원문 없는 관측 집계</summary>

```json
{
  "start": "2026-10-23T22:28:19+00:00",
  "end": "2026-10-24T00:21:47.838155+00:00",
  "by_task": {
    "news": {
      "completed": 54,
      "admitted": 61,
      "usage_calls": 53,
      "input": 63993,
      "output": 72967,
      "failed": 8
    },
    "general": {
      "admitted": 1,
      "completed": 1,
      "usage_calls": 1,
      "input": 45,
      "output": 66
    },
    "investment_image": {
      "rejected": 3
    }
  }
}
```
```json
{
  "start": "2026-10-23T22:28:19+00:00",
  "end": "2026-10-24T00:21:47.838155+00:00",
  "overview": [
    {
      "audits": 58,
      "sources": 52,
      "valid": 42,
      "invalid": 16
    }
  ],
  "repeat": [
    {
      "repeated_sources": 4,
      "repeat_attempts": "6",
      "max_attempts": 4,
      "repeat_without_success": 1,
      "multi_success_sources": 0
    }
  ],
  "after_success": [
    {
      "attempts_after_success": 0,
      "sources_after_success": 0,
      "successes_after_success": 0
    }
  ],
  "error_categories": [
    {
      "category": "provider_failed",
      "n": 8
    },
    {
      "category": "valid",
      "n": 42
    },
    {
      "category": "validation_failed",
      "n": 8
    }
  ],
  "provider_failure_signatures": [
    {
      "category": "timeout",
      "n": 8
    }
  ],
  "queue_current_for_window_sources": [
    {
      "status": "COMPLETED",
      "n": 49,
      "attempts": 26,
      "max_attempts": 15
    },
    {
      "status": "FAILED",
      "n": 2,
      "attempts": 5,
      "max_attempts": 4
    }
  ],
  "prompt_repeat": [
    {
      "same_source_prompt_groups": 4,
      "repeated_same_prompt_attempts": "6"
    }
  ],
  "failed_then_success": [
    {
      "successes_after_failure": 4,
      "recovered_sources": 4
    }
  ]
}
```
```json
{
  "matched_duration_before": {
    "start": "2026-10-23T20:34:50.161845+00:00",
    "end": "2026-10-23T22:28:19+00:00",
    "overview": [
      {
        "audits": 11,
        "sources": 10,
        "valid": 9,
        "invalid": 2
      }
    ],
    "error_categories": [
      {
        "category": "provider_failed",
        "n": 2
      },
      {
        "category": "valid",
        "n": 9
      }
    ],
    "repeat": [
      {
        "repeated_sources": 1,
        "repeat_attempts": "1",
        "max_attempts": 2,
        "repeat_without_success": 0,
        "multi_success_sources": 0
      }
    ],
    "after_success": [
      {
        "attempts_after_success": 0,
        "sources_after_success": 0,
        "successes_after_success": 0
      }
    ]
  },
  "post_validation_rejection_reasons": {
    "below_confidence": 8
  }
}
```
</details>

## 2026-10-24 09:26 KST 타임아웃8건 원인 및 최소 수정

기존 고정 관측창 07:28:19~09:21:47 KST의 프록시 correlation_id별 admitted→failed 시간을 확인했다. 8건 모두 HTTPException이며 처리시간45.13~45.15초. 같은 구간 소비자 journal의 ReadTimeout8건, ConnectTimeout0건. 뉴스 호출자는 request_deadline_seconds=45를 프록시에 보내고 HTTP 클라이언트 read timeout도45초로 사용했다. 프록시 deadline은 큐 접수 이후 시작하므로 큐 대기 및 최종 실패응답 전송 전에 클라이언트가 끊길 수 있다. source_id가 correlation에 없으므로 원본별 일대일 매핑은 미확인이나 시간경합은 코드와 관측으로 확인했다.

변경: libs/core/llm_endpoint.py _call_via_proxy에서 기존 routing_preference.yaml의 proxy.queue_timeout_seconds와 처리 deadline을 사용해 HTTP read timeout만 처리예산+큐대기+5초로 계산한다. 뉴스는45+30+5=80초. 모델 처리예산45초·출력한도·max_attempts·큐 정책은 변경하지 않았다. 미지정 요청은 기존 서버 설정 deadline을 참조한다. 새 설정파일/서비스/라우터 없음. Connect/write/pool timeout은 기존 값 유지.

의도: 서버가 이미 생성한 최종 응답 또는 명확한504/503 오류를 수신해 로컬 ReadTimeout과 구분한다. 공급자45초 처리 실패 자체를 해결했다거나 토큰 절감률을 달성했다고 주장하지 않는다. 클라이언트가 큐 포함 최대80초까지 읽기를 기다릴 수 있다는 동작 변화가 있다.

검증: tests/test_chart_vision_contract.py에 실제 dispatcher+HTTP mock 회귀 추가. 큐30초+관측된45.14초보다 read timeout이 긴지, 전송 deadline45/max_attempts1이 유지되는지, 단1회 호출로504 오류 내용/상태를 보존하는지 검사. 이미지·텍스트·뉴스 timeout 기존회귀 포함17 passed(0.53초), py_compile 통과.

운영: 추가 서비스 재시작 없음. 수정파일 mtime09:25:04 이후 뉴스 배치09:25:33 시작 확인. 신규 프로세스가 변경 코드 경로를 사용하도록 되어 있으나 새로운 실제 timeout 처리 결과까지 관측한 것은 아니다. 장기 실행 중인 다른 caller는 기존 코드를 보유할 수 있다. 프록시는 변경하지 않았다. 현재 proxy 설정은 deadline240/attempt_timeout120/max_attempts2이며 뉴스의 명시45초가 우선한다. 이전 조사 시점의 기본 설정과 혼동하지 않는다.

다음 우선순위: 다음 자연 발생 timeout에서 소비자 오류가 ReadTimeout 대신 프록시의504/503으로 보존되는지 확인하고, 실제 provider 시도 지연을 분석한다. 동일 요청을 인위적으로 재실행하지 않는다.

## 2026-10-24 후속 교재 deadline 처리
운영 뉴스 새5건: 유효4,로컬ReadTimeout0,프록시504 deadline1 확인. textbook_builder에서 명시적504 proxy request deadline exceeded만 재호출차단 추가. 일반504 upstream timeout 복구유지. 동일 모의응답 dispatcher2→1,교재/service44 PASS(9.16초),문법PASS. 실제 토큰절감미측정. 서비스재시작없음.
