# 실행 원장 5434 전환 — 현재 정본과 인계

- 상태: 진행중. DB 전환·파일 복구 최적화 보류. 기존 파일 전송의 불확실 결과 보호 수정·격리 검증 완료, 실제 운영 검증 미완료.
- 마지막 검증: 2026-10-23
- 범위: 실행 기록의 저장·복구. 실제 차트 생성·전송 재실행이나 12개 봇 전체 DB 전환이 아니다.
- 목적: 파일 기반 작업 기록을 검증 가능한 5434 운영 DB 계약으로 옮기고 전환 후 중복 관리 경로를 없앤다.

## 다음 세션이 먼저 알아야 할 사실

| 구분 | 현재 기준 |
|---|---|
| 운영 실행 상태 정본 | scripts/execution_ledger.py → runtime/execution/jobs.jsonl |
| DB 기록의 유일한 일반 진입점 | scripts.execution_ledger_replay.replay_batch |
| DB 내부 writer | scripts.execution_ledger_postgres.mirror_snapshot. 순서 번호와 외부 트랜잭션 없이는 거부 |
| 즉시 이중 기록 | 제거됨. HERMES_EXECUTION_DUAL_WRITE_KINDS는 현재 파일 writer에서 사용하지 않음 |
| 자동 실행 | 미연결. 서비스 시작이나 새 기록 발생 시 자동 재생하지 않음 |
| DB | 5434에 migrations/005와 006 적용. 5435 지식 DB와 processing_queue는 사용하지 않음 |
| 배포 | 이번 세션 서비스 재시작 없음. 이미 실행 중인 프로세스의 코드 재적용은 입증하지 않음 |
| 금지 | 예전 dual-write flag로 활성화, 무승인 대량 backfill, 무승인 서비스 재시작 |
| 다음 미완료 작업 | 지정 테스트 채팅의 실제 전송·제한 배포 시험. 일반 텍스트 후속 입력·웹훅 수신은 별도 미검증. 파일 복구 최적화 중단 유지 |

## 확정한 구조

운영 봇 → 공통 파일 원장 → 순서 보존 재생 → 5434 작업 상태·이벤트·처리 위치.

재생은 작업·이벤트·처리 위치를 한 트랜잭션으로 저장한다. 실패하면 모두 취소한다.
중복 여부는 job ID + sequence + 전체 원본 payload로 판정하며, 같은 sequence의 다른 내용은 거부한다.
시간이 같아도 파일 순서로 구분한다. 파일 중간의 미완성 줄은 소비하지 않는다.

장기 목표는 DB를 운영 실행 상태의 단일 정본으로 만들고, 파일은 감사·이관용으로 퇴역시키는 것이다.
현재 이관용 파일·DB 병행 구조를 영구 운영 구조로 확정하지 않는다.
DB claim/lease와 caller 전환 검증 전까지 파일 정본은 유지한다.

## 원본 보존

replay_batch는 읽기 전에 원본 옆에 .replay-protected 표식을 영속 저장한다.
공통 compact_ledger는 같은 원본 잠금 안에서 표식을 확인하고 압축·덮어쓰기를 거부한다.
DB 연결 실패나 재생 실패 후에도 표식은 유지된다. 임의로 삭제하지 않는다.
symlink 경로도 실제 경로로 정규화한다. 외부 스크립트의 직접 삭제·교체까지 막는 장치는 아니다.
따라서 대규모 운영 원장에 재생을 시작하기 전에 보존 공간과 이관 표본 범위를 확정해야 한다.

## 검증 근거와 한계

- 최신 관련 테스트: 32개 통과, 문법 검사 통과.
- 실제 PostgreSQL session-local 임시 테이블에서 중간 예외 → 작업·cursor rollback,
  재시도 → RECEIVED/RUNNING/SUCCEEDED 3개, cursor 유실 후 재생 → 중복 0 확인.
- 같은 sequence의 payload 충돌 거부, 미완성 줄 미소비, prefix 변경 거부 확인.
- 퇴역 환경변수가 설정돼도 파일 writer는 DB에 쓰지 않는 회귀 검사 통과.
- 보호 원본의 compaction 차단과 symlink 우회 차단 검사 통과.
- 이전 테스트 35개에서 수가 바뀐 이유는 퇴역한 즉시 기록 경로의 테스트를 제거하고
  단일 경로·원본 보호 계약으로 교체했기 때문이다.
- 기존 12-worker 시험은 단계별 동시 생성·claim 시험이다. 임의 시점 장애와
  전체 운영 동등성까지 증명하지 않는다.
- 실제 프로세스 강제 종료 시험·운영 트래픽 두 주기 검증·DB 기반 claim 전환은 미완료.
- 실제 jobs.jsonl 대량 재생과 사용자 전송은 수행하지 않았다.

읽기 전용 비교:
    python3 -m scripts.execution_ledger_postgres --path runtime/execution/jobs.jsonl

이 명령은 DB에 존재하는 작업만 비교한다. 전체 요청 누락과 전체 이벤트 내용 일치의 증명은 아니다.
표본 0개는 no_samples이며 성공으로 판정하지 않는다.

## 남은 위험

1. 재생은 batch마다 소비 prefix를 다시 읽고 shared file lock을 잡는다.
   대규모 파일에서 느려지고 writer를 기다리게 할 수 있으므로 매 요청마다 붙이지 않는다.
2. 자동 소비자 미연결. 원본 압축·보존·공간 정책까지 합의해야 운영 연결이 가능하다.
3. DB 성공 제약은 evidence_path와 delivery_receipt의 존재만 검사한다.
   Telegram의 실제 전송 여부를 DB가 독립 검증하는 것은 아니다.
4. 즉시 기록 방식의 과거 DB event는 source_payload가 없어 새 재생 경로에서 충돌할 수 있다.
   이를 자동으로 동일 기록이라 간주하거나 덮어쓰지 않는다.
5. 단위·임시 DB 시험 통과는 5년 유지 보장이 아니다. 운영 부하·복구·퇴역 기준이 남아 있다.

## 보존할 과거 조사 결과

2026-10-22 감사 당시 파일은 58,726,318 bytes, 144,725 events, 34,752 logical jobs였다.
증거 경로 없는 과거 성공 213개(Chart 211, Telegram 파일 2)를 발견했다.
독립 provider receipt가 없어 unverifiable_legacy로 분류했다. 성공/실패를 소급 확정하지 않는다.
이는 당시 수치이며 최신 운영 집계로 재사용하지 않는다.
migrations/005는 작업·이벤트·과거 예외 테이블, 006은 source_payload·재생 cursor를 추가했다.

과거의 즉시 이중 기록 canary와 관련 환경변수 안내는 퇴역했다.
현재 판단은 이 문서 상단과 실행 코드·최신 검증 결과를 따른다.

## 다음 행동과 완료 기준

1. 차트 요청 ID는 봇 ID+채팅 ID+메시지 ID 또는 callback ID의 hash로 교정했다. 지정 테스트 채팅과 운영 프로세스에서 적용을 검증한다.
2. 파일 복구기의 증분 최적화·자동 소비자 개발은 중단한다. DB가 요청을 내구성 있게 접수하기 전에 외부 실행하지 않고, DB 장애 중 수신 요청도 보존한다는 실측 전까지 파일 정본을 제거하지 않는다.
3. 기존 cron.executions의 interrupted→unknown 복구를 재사용한다. 새 원장으로 덮거나 새 서비스·큐를 추가하지 않는다.
4. 실제 전송과 자동 정기 실행 검증, 운영 코드 적용 여부를 확인한다. 재시작은 대상·영향을 확정하고 실행 직전 승인받는다.

현재 코드·테스트 단순화 완료와 전체 전환 완료를 구분한다.

## 근본 재검토 결과 — 이번 단계 종료 여부: 미완료

### 실제 확인한 경로

- Chart: _claim_chart_job → 파일 create/claim → 결과 생성·검증 → Telegram callbacks → complete_delivery. 과거 분 단위 key는 퇴역했고 현재 소스는 요청 이벤트 ID를 사용한다. 실행 중 프로세스 적용은 미확인이다.
- 일반 파일 발송: telegram_sender._send_media_with_ledger → 파일 create/claim → send_telegram_alert.direct_send_file. 기존 boolean 반환은 provider 영수증을 버렸으므로 선택적 receipt 반환으로 수정했다.
- 정기 작업: hermes-agent/cron/scheduler_provider.py → cron.jobs.claim_job_for_fire → cron.executions.create_execution → run_one_job. 기존 profile-local SQLite 실행 이력이 있으며 중단 소유자는 unknown으로 남긴다. 이것을 새로운 저장소로 오해해 추가/교체하지 않는다.
- scripts/investigation_maintenance_runner.py는 파일 원장의 create/claim 후 subprocess.run을 호출한다. 따라서 현재 실행 상태가 시스템 전체에서 한 저장소에 통합됐다고 말할 수 없다.
- Gateway 서비스는 조사 당시 active, MainPID 37315, 시작 시각 2026-10-13 09:24:03 KST. 이번 코드의 프로세스 내 반영은 미확인.

### 최소 변경

- execution_ledger: 기존 상태에 delivery_pending 필드를 보존. 전송 시작을 durable 기록한 뒤 callback 실행. pending 작업은 lease 만료·retry_terminal·batch 경로로 재실행하지 못하게 차단한다. 성공은 provider receipt가 있을 때만 pending을 해제한다.
- chart_delivery: 두 전달 경로에 전송 시작 기록을 추가. 결과 불확실 안내와 자동 재전송 보류를 표시한다. 개별 파일 영수증의 실시간 영속화는 아직 하지 않으므로 중단 시 일부 전달 여부는 미확인으로 남는다.
- telegram_sender / send_telegram_alert: provider message_id를 complete_delivery에 전달. 진행 중/불확실 작업을 조용히 성공 반환하지 않고 오류로 알린다.
- 이 보호는 동일 job ID에 대한 것이다. 임의 새 key·다른 호출자가 우회하는 중복까지 해결했다고 주장하지 않는다. 차트는 시각에 따라 key가 바뀌는 문제를 수정했다.
- 새 DB·테이블·서비스·큐·감시 작업은 이번 단계에서 추가하지 않았다. 기존 replay는 운영 미연결 오프라인 검증 도구로 보존하며 최종 필수 기능으로 확정하지 않는다.

### PASS / FAIL / 미확인

| 검증 | 판정 | 범위 |
|---|---|---|
| 관련 회귀·DB 임시테이블·문법 | PASS | 43 tests, 실제 운영 전체 E2E 아님 |
| 파일 전송 직후 프로세스 종료 | PASS | 실제 sender 호출, 로컬 모형 전송 후 자식 os._exit(23), 재시작 요청 재전송 0·허위 성공 0 |
| 정기 실행 소유자 종료 복구 | PASS | 실제 cron.executions 코드, 격리 HERMES_HOME, 자식 os._exit(24), 새 프로세스 recover 1건 unknown |
| 12봇 구조·Gateway 사전검사 | PASS | 구조 검사이며 모든 봇 실제 기능 시험 아님 |
| Chart 요청 ID 구분 | PASS | 로컬 실제 create/claim으로 동시 동일 요청 1건, 다른 메시지·클릭은 별도 작업. 운영 반영 미확인 |
| DB 전환 전 접수 보존·수신 확인 경계 | 미확인 | DB 정본 전환 보류 |
| 실제 PDF 품질·Telegram 전송 중단 시험 | 미확인 | 로컬 모형이므로 실제 provider 전달 증명 아님 |
| 작업 시작 전·생성 직후 종료 | 미확인 | 이번 실험에 포함하지 않음 |
| 실제 정기 작업 실행·서비스 재시작 복구 | 미확인 | cron 실행 이력 복구 코드만 격리 검증 |
| DB 장애 후 실제 운영 요청 보존 | 미확인 | DB 정본 미활성. 기존 파일 경로는 DB 미호출 |

백업: /tmp/hermes-execution-review-tILZ1aDT (변경 전 코드·테스트·인계 문서). 임시 보관이므로 장기 백업이 아니다.
기존 profiles/jiwoo_hermes_bot/config.yaml 변경은 수정하지 않았다.
잔여 위험 때문에 운영 완료·5년 보장을 선언하지 않는다. 최초 목표의 후속 후보는 요청 식별/공통 진입점, 설정·실행 일치, 출처 보존 지식화이며 이번 실행 안전 단계의 미확인 항목을 숨기지 않는다.

## 요청 식별·수신 경계 후속 변경

- 직접 봇의 register_common_features에서 기존 get_updates 반환 직전에 명시적 /chart·/차트 및 chart: callback을 기존 원장에 저장한다. Telegram bot ID와 chat/event ID로 식별하며 토큰은 저장하지 않는다.
- Gateway의 기존 getUpdates 응답 관측 지점에서도 같은 preserve_chart_update를 호출한다. 저장 오류는 전파되어 PTB가 batch를 수신/offset 갱신하기 전에 실패한다. 최초 접속의 drop_pending_updates도 False로 변경해 미처리 업데이트를 버리지 않는다.
- 확인된 라이브러리 순서: AsyncTeleBot은 get_updates 반환 → offset 증가 → process_new_updates task; PTB는 getUpdates 반환 → 메모리 큐 → last_update_id 증가. 새 저장 지점은 두 반환보다 앞이다.
- 범위 제한: plain-text 종목 후속 입력·edited_message·webhook 수신 보존은 이번 gate 대상이 아니다. 모든 Telegram 요청 유실을 해결했다고 표현하지 않는다. 기록된 미시작 요청은 진단 화면에서 확인하고 수동 검토한다. 자동 재실행하지 않는다.
- ChartController callback은 query.id를, 일반 메시지는 message_id를 전달한다. Gateway chart callback도 MessageEvent에 callback ID를 보존한다. 다른 봇/채팅도 key가 다르다. 식별자 없는 내부 호출은 임의 ID를 만들지 않고 거부한다.
- 서로 다른 요청의 동일 종목 산출물 덮어쓰기를 막기 위해 공통 chart 생성~전송 구간에 OS 파일 잠금 하나를 사용한다. 최대 대기 300초이며 프로세스 종료 시 해제된다. 이는 새로운 상시 서비스가 아니다. 이미 실행 중인 구버전 프로세스까지 잠금이 적용됐다는 뜻은 아니다.
- control_plane_projection에 delivery_unconfirmed / request_not_started 및 job ID·증거 경로를 표시한다. 기존 doctor/dashboard가 이를 사용한다. unknown의 자동 성공 승격·재전송은 하지 않는다. 이 표시만으로 운영자의 확인 완료나 알림 전달을 보장하지 않는다.
- message_id는 Telegram API가 메시지를 접수했다는 증거이며 사용자 열람 증거가 아니다.
- 이번 검증: 관련 테스트 56개 및 Gateway polling/connect 9개 PASS. 추가 DB 불가·공유 산출물 직렬화 검증은 후속 결과 참조. 실제 Telegram 테스트 채팅 정보는 질문했으며 아직 응답 미수신. 실제 외부 전송·서비스 재시작은 하지 않았다.
- 현재 Gateway PID 37315, Codex bridge PID 864066 모두 active(조회 시점). 실제 운영 적용/재기동 검증은 미확인.
- 백업: /tmp/hermes-request-boundary-TChkQgTh. 기존 루트 저장소 외 hermes-agent 별도 저장소의 gateway/slash_commands.py 및 plugins/platforms/telegram/adapter.py도 변경했으므로 함께 배포해야 한다.

### 수신 기록 재시도 보완과 재개 지점

- fsync 실패 후 재시도하면 파일에 남은 줄만 읽고 성공 반환하는 결함을 실제 회귀 시험으로 재현(FAIL)했다. _append_unique의 신규·기존 기록 반환 모두 파일 fsync와 부모 디렉터리 fsync를 수행하도록 수정했다. 저장 장애가 계속되면 재시도도 실패해 수신 확인으로 넘어가지 않는다.
- 수정 후 관련 테스트 59개 PASS. 앞서 Gateway polling/connect 9개 PASS. 이번 검증은 운영 송수신 시험이 아니다.
- 현재 세션 환경에는 테스트 chat ID/봇 프로필이 없고 CODEX_SESSION_ID만 확인됐다. 사용자에게 실제 시험 봇 이름과 테스트 채팅 ID를 요청했으나 아직 확인되지 않았다. 임의 운영 채팅을 선택하지 않는다.
- 다음 재개 지점: 시험 봇·채팅을 확인 → 해당 봇의 현재 요청/작업 및 재시작 영향 확인 → 필요한 경우 실행 직전 재시작 승인 → 제한된 실제 전송과 provider message_id 대조. 대상 확인 전 실전송·재시작을 완료로 보고하지 않는다.

## 2026-10-23 차트 파일별 전달 증거 보완

상태: CODE_VERIFIED_RUNTIME_PENDING. 전체 5대 구조 개선 또는 차트 전체 입력 경로 완료를 뜻하지 않는다.

- `execution_ledger.record_file_delivery`가 기존 파일 잠금·fsync 경로에서 파일명, 내용 SHA256, 대상 hash, 전송 시도와 provider message ID를 기록한다. 미확인 파일의 재시도와 완료 영수증 불일치를 거부한다.
- `chart_delivery._send_chart_file`을 단일/다중 종목의 PNG/PDF 호출 4곳에 연결했다. 전송 전 기록 실패 시 외부 callback을 실행하지 않는다. 전송 뒤 receipt 기록 실패는 성공으로 승격하지 않는다.
- 기존 control_plane_projection의 review_required에 파일별 accepted/pending과 message ID를 노출했다. pending은 전송 실패 확정이 아니라 결과 미확인이다. 자동 재전송은 허용하지 않는다.
- 검증: 관련 회귀 45 PASS, 2 SKIP(격리 PostgreSQL 명시 opt-in 필요). 수정 3개 운영 파일과 신규 테스트 문법 PASS. architecture_contract_verify PASS(12봇). 실제 전송 callback 모형 내부에서 자식 프로세스를 종료해 이전 파일 receipt 보존·현재 파일 pending·재claim 차단 확인. Telegram 운영 E2E가 아니다.
- 변경 전 세 파일 복귀 snapshot: `runtime/deploy_snapshots/20261023_110617_chart_file_receipts_before`, 기존 snapshot 도구 verify PASS. 새 테스트는 복귀 시 운영 실행에 영향을 주지 않는 별도 추가 파일이다.
- 변경 후 배포 후보 snapshot: `runtime/deploy_snapshots/20261023_110617_chart_file_receipts` (37 files), verify PASS. validation.json에 코드 검증/운영 미검증, 테스트 코드 hash, 복귀 snapshot 기록. 이것은 의존성·스키마를 포함한 완전 재현 릴리스 구현 완료가 아니다.
- 기존 코드의 7 PNG+PDF 전송 구성을 이번 변경에서 바꾸지 않았다. AGENTS의 기본 4종과 보조 산출물의 성공 기준 정합은 별도 남은 계약이다.
- 한계: plain-text 후속 입력·webhook 접수 보존, 작업별 산출물 디렉터리, 전체 릴리스 재현·프로세스 릴리스 ID, DB 전환은 미완료. 파일 원장의 요청별 전체 스캔 비용도 남아 있어 이 설계를 장기 저장 최종형으로 선언하지 않는다.
- 다음: 사용자에게 시험 봇·채팅 ID를 요청했다. 대상 확인 후 해당 프로세스·활성 작업·코드 적용 여부를 읽기 전용 확인하고, 필요한 재시작과 실제 차트 전송은 구체적 범위로 승인 후 수행한다. 이번 단계에서 재시작·외부 전송 없음.

## 차트 공통 진입점 실제 생성·전달 검증 완료

- 사용자 후속 진행 지시에 따라 현재 CODEX_SESSION_ID와 `profiles/hermes_codex_bot/session_state.json`의 정확 일치 1건으로 현재 대화 대상을 확인했다. 추가 대상 입력 없이 현재 채팅만 사용했다.
- 내부 프로필명은 hermes_codex_bot, Telegram getMe로 확인한 실제 계정명은 hermes_jiwoo_codex_bot이다. 초기 이름 일치 검사 실패들은 외부 발송 전에 중단했다. 해당 프로필 .env의 자격증명으로 계정을 확정했으며 비밀값은 증거에 저장하지 않았다.
- 별도 프로세스에서 기존 `deliver_chart_multi_timeframe`을 직접 사용해 NVDA 1건을 생성·전송했다. 운영 서비스 재시작·polling·getUpdates·강제 종료 없음.
- 실행 job: f2f537fe-166e-487a-b739-9e0086d3ca13. 실제 Telegram 메시지 ID 8개, 원장의 accepted 파일 8개, 최종 SUCCEEDED 확인. 파일별 SHA256과 현재 산출물, 최종 영수증 ID 목록 일치. 사용자 열람 확인을 뜻하지 않는다.
- 배포 후보 37개 파일의 현재 hash 대조: drift 0. 기존 Codex daemon은 PID 864066, 2026-10-14 시작 그대로 active이며 새 코드가 daemon에 로드됐다는 증거가 아니다.
- 증거: `runtime/deploy_snapshots/20261023_110617_chart_file_receipts/telegram_smoke.json`, `validation.json`, `telegram_smoke_runner.py`.
- 판정: COMMON_ENTRYPOINT_LIVE_VERIFIED_DAEMON_DEPLOY_PENDING. 실제 모델링/매매 판단 정확성 평가, Telegram polling ingress, 사용자 명령으로 시작한 전체 E2E, 12봇 전체 배포는 미완료다.
- 다음 단계: 현재 대화를 소유한 Codex service의 재시작은 별도 명시 승인 및 세션 영향 확인 후 수행한다. 이후 실제 `/chart` 명령 한 건의 수신 기록→작업→파일 영수증을 확인한다.
