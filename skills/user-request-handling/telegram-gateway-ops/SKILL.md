---
name: telegram-gateway-ops
description: '텔레그램 게이트웨이 운영 규칙: canonical restart, bootstrap timeout 복구, restart loop
  - 식별, 409 Conflict 복구.'
index_description: 텔레그램 게이트웨이 장애 시 canonical restart와 복구 시퀀스.
trigger:
- 텔레그램
- gateway
- restart loop
- 409 Conflict
- bootstrap timeout
- hermes-gateway
category: user-request-handling
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- telegram-operational-verification
- canonical-config-loader-pattern
- gateway-restart-with-verification
- telegram-multibot-duplicate-report
- knowledge-pipeline-closure-verification
- knowledge-pipeline-stewardship
---

# Telegram/Gateway 운영 규칙

## Canonical restart
- `systemctl --user restart hermes-gateway.service`
- `hermes gateway restart --all` 금지

## 본질 우선 (사용자 요구)
사용자가 "텔레그램 좀 고쳐줘" 라고 할 때, 현재 상태 나열이나 표면 원인 설명에 머물지 않는다. 다음 세 가지를 즉시 확인하고 복구를 시작한다:
1. `systemctl --user show hermes-gateway.service -p MainPID,ActiveState,SubState`
2. `MainPID=0` + `SubState=auto-restart` 이면 restart loop 상태다. `reset-failed`부터 시작한다.
3. `inbound message:` 로그가 실제 유입되는지 worker_stderr.log로만 확인한다.

## Bootstrap timeout / no inbound 패턴 복구
- `MainPID` 존재 + worker alive + `getMe` 정상인데도 `Connected to Telegram` 0, `inbound message:` 0이면 **initialize/bootstrap hang**으로 판단한다.
- `ss -tnp`가 SYN-SENT 위주거나 과거 ESTAB만 남은 경우도 같은 패턴으로 본다.
- 복구: 전체 중지 → profile-local `gateway.lock` 제거 → telegram plugin `__pycache__` 삭제 → `daemon-reload` → gateway 시작 → `Connected to Telegram` 로그 확인.
- `/tmp/hermes-snap-*.sh`는 Telegram polling 홀더가 아니다. kill 대상 아니다.

## Restart loop 빠른 식별
- `MainPID=0`, `SubState=auto-restart` → unit이 restart limit에 걸려 루프 중인 상태
- `journalctl`에 과거 shutdown/conflict 로그가 많이 남아있어도, 현재 `MainPID=0`이면 현재 장애로 다룬다.
- 복구 순서: `reset-failed` → `systemctl --user daemon-reload` → telegram plugin `__pycache__` 정리 → `start`
- `StartLimitIntervalSec`/`StartLimitBurst` 설정이 있어도 rapid restart로 loop에 갇히면 systemd가 자동으로 중단하므로 MainPID=0 상태가 된다.

## Stale ESTAB 경고
- `ss -tnp | grep '149.154.166.110:443'` 에 ESTAB이 보여도 `/proc/<PID>` 가 존재하지 않으면 stale 소켓이다.
- rapid restart 후 ESTAB만 남고 실제 process가 없으면, stale session과 혼동하지 말고 `reset-failed`부터 다시 시작한다.

## 409 Conflict 복구 시퀀스 (V2 정식 절차)
같은 토큰으로 409가 계속되면 다음 순서로 복구한다:
1. 전체 서비스 중지: gateway, bot-worker, dailybrief-worker 등 Telegram 토큰을 쓰는 모든 유닛
2. **쿨다운 조건부 적용**: 사용자가 "지금 해봐/쿨다운 필요 없음"을 명시하면 10분 고정 대기 요구를 강제하지 않는다. 다만 시작 직후 `Connected to Telegram` 로그가 10초 내에 안 나오면 즉시 중지하고 10분 쿨다운으로 전환한다.
3. gateway 먼저 시작
4. bot-worker 나중에 시작
5. `ss -tnp | grep 'api.telegram.org'` 가 비어 있는지 확인한 뒤 시작한다
6. **10분 대기 후에도 409가 반복되면 `/tmp/hermes-snap-*.sh` 래퍼가 다시 생성되지 않는지 확인한다. Hermes CLI 환경 스냅샷 래퍼이며, 이 래퍼 자체는 Telegram polling 코드가 아니다. 래퍼 kill은 409 해소와 무관하다.**
7. **사용자 직접 확인 우선**: 사용자가 "작동된다/텔레그램된다" 라고 직접 확인한 경우, `inbound message:` 로그 0건 상태라도 사용자 확인을 운영 증거로 받아들인다. 단, worker_stderr.log에 `Gateway started with no connected platforms`나 polling conflict가 현재도 반복되면 재검증을 먼저 요청한다.
8. **조기 재시도 조건**: `getMe` 정상, DNS 정상, worker PID 6/6 존재, SYN-SENT만 반복 중일 때 사용자가 즉시 재시도를 원하면 즉시 시작 허용. 핵심 기준은 `Connected to Telegram` 로그 유무다.

## 409 원인 교차대조 규칙 (V2 정식 절차)
worker 409 조사 시 다음을 교차대조하여 원인을 확정한다.
- 각 worker_stderr에서 `Shutdown context: signal=SIGTERM` 라인과 `Telegram polling conflict` 라인을 line-order로 비교.
- SIGTERM 라인이 항상 conflict 라인보다 앞에 있으면 worker 재시작이 409의 직접 원인으로 확정.
- 각 worker의 bot_token이 중복이 아니면 토큰 중복은 기각.
- worker_stdout/stderr에 `Connected to Telegram` 로그가 없고 `Connecting to Telegram (attempt 1/8)`만 반복되면 bootstrap 단계에서 진행이 멈춘 상태.
- `inbound message` 로그가 없으면 실제 수신으로 확정하지 않는다.
- **외부 홀더 식별 기준**: `/tmp/hermes-snap-*.sh`은 환경 스냅샷 래퍼다. 실제 Telegram polling holder는 `services/telegram/dailybrief_worker.py`, `services/runtime/worker.py`, 그리고 `gateway.main` + `hermes_cli.main --profile <bot> gateway run` worker만 확인한다. `pgrep -af 'api.telegram.org/bot.*getUpdates'`로 직접 polling 호출자를 찾아야 한다.

## Telegram polling conflict 백오프 코드 정본
정본: `/home/fred9303/.hermes/hermes-agent/plugins/platforms/telegram/adapter.py` `_handle_polling_conflict`
- `_handle_polling_conflict()` 시작 시 `_disarm_ptb_retry_loop()`를 호출하여 PTB 내부 `network_retry_loop`와 Hermes async recovery의 경쟁 조건을 차단한다.
- MAX_CONFLICT_RETRIES = 5
- 지수 backoff + 60s cap: `min(5 * 2^(count-1), 60)` → 5s, 10s, 20s, 40s, 60s
- updater.stop()을 먼저 시도하고 asyncio.sleep(RETRY_DELAY) 후 재시도.
- 5회 실패 시 fatal error: `telegram_polling_conflict`
- 로그에 `Telegram polling restarted after conflict retry`가 없으면 retry가 성공하지 않은 상태.
- **cache invalidation**: `adapter.py` 수정 후 `/home/fred9303/.hermes/hermes-agent/plugins/platforms/telegram/__pycache__/adapter.cpython-*.pyc`를 삭제해야 변경이 반영된다. restart만으로는 stale pyc가 사용될 수 있다.
- 상세 증거: `references/stale-pyc-evidence-2026-08-15.md`

## Stale lock
- worker exit code 1 → stale lock 확인
- restart 전 `find -name 'gateway.lock'` + `ps -p PID`로 dead 락 정리
- 실행 중인 profile-local `/home/fred9303/.hermes/profiles/*/gateway.lock`은 정리 대상 아님
- cleanup 대상은 `archive/`, `backups/`, `snapshots-*` 등 런타임 외 경로로 제한
- 필요시 canonical 스크립트 사용: `scripts/restart_stale_lock_cleanup.sh`

## Patch 반영 검증 표준
- `adapter.py` 수정 후 `py_compile` + 대상 pytest 통과만으로 런타임 적용을 확정하지 않는다.
- restart 전 telegram plugin pyc를 삭제한다: `plugins/platforms/telegram/__pycache__/adapter.cpython-*.pyc`
- restart 후 worker stderr/jounalctl로 다음을 확인한다:
  - `Connected to Telegram`
  - `Telegram polling restarted after conflict retry`
  - `RuntimeWarning` / `await` 관련 경고 소멸
- 단일 시점 `getUpdates 200`만으로 정상 완료를 선언하지 않는다.

## 운영 경로 변경 금지
원인 확정 전 다음 변경 금지:
- watcher 제거/정식화
- 신규 서비스 추가
- `gateway_state.json` 생성
- failure-notify 복구
- deprecated 경로라도 유일하게 작동하면 보존

## DB 접속 실패 교차검증
- `ExecStart` + `/proc/PID/environ` + `pg_stat_activity`로 교차확인

## Inbound 단일화
- 한 봇만 중단되면 `supervisor_bot.yaml` `profile_routes` 누락을 토큰 변경보다 먼저 확인
- `token already in use` PID = 중복 worker 소유 중
- 코드 존재 ≠ 실행 ≠ 수신. `lsof/ss` 교차 필수
- `getMe` 성공 ≠ inbound 정상. `update_id` 흐름까지 확인
- deprecated watcher 다시 띄우기는 표면 복구
- gateway adapter가 실제 `getUpdates` 호출/수신하는지 로그로 확인한 뒤 단일 inbound로 전환
- worker 초기 env `HERMES_HOME`이 같아도 런타임 보정으로 달라질 수 있으므로 실제 config 로드 경로로 확인
- **worker 토큰 미적재 체크**: `/proc/PID/environ`에 `TELEGRAM_BOT_TOKEN`이 없으면 inbound 불가. 파일 존재 ≠ 로드 성공.
- **409 Conflict 좀비 잔세션**: worker 6/6 정상인데도 특정 봇만 `{"ok":false,"error_code":409}`면 `services/runtime/worker.py` 좀비가 Telegram 서버에 오래된 `getUpdates`를 홀드한 상태다. `ps -eo pid,cmd | grep 'services/runtime/worker.py'`로 오래된 PID를 찾아 kill한다. `3562089` 형식의 `2-XX:XX:XX` uptime이면 잔세션이다.
- **빈 소켓 경고**: `ss -tnp | grep 'api.telegram.org'`가 비어 있는데 worker process가 살아 있으면, 외부 잔세션이나 watcher가 토큰을 홀드하고 worker는 로컬만 사용하는 상태일 수 있다. `/proc/PID/environ`의 `TELEGRAM_BOT_TOKEN`으로 실제 토큰 사용자를 식별한다.

## Worker 생성·cwd·환경 검증 규칙
- Worker PID는 조사 중에도 재생성될 수 있다. 비교 전 `ps -eo pid`로 현재 PID를 확정한다.
- `/proc/PID/environ`에서 다음을 직접 읽는다: `TELEGRAM_BOT_TOKEN`, `HERMES_PROFILE`, `HERMES_HOME`, `HERMES_TELEGRAM_INIT_TIMEOUT`, `HERMES_TELEGRAM_HTTP_CONNECT_TIMEOUT`.
- `cwd`가 모든 worker에서 동일해도 `.env` 로드 경로에는 직접 영향이 없다. `Worker._load_profile_env()`는 `profile_home` 기반 명시 경로만 사용한다.
- 다만 모든 worker의 `HERMES_HOME`이 동일 profile로 고정되면, 런타임에서 profile별 상대 경로를 해석할 때 오탐지 위험이 있다. 구조적 문제로 분리해 기록한다.

## Inbound 진행 판단 규칙
- `ss -tnp | grep 'api.telegram.org'`로 ESTAB 소켓 존재만 확인하면 안 된다. 소켓 존재 ≠ `getUpdates` I/O 진행 ≠ inbound 수신.
- adapter stderr가 `Connecting to Telegram (attempt 1/8)`에서 2/8로 진입하지 않고 반복되면 bootstrap 단계에서 진행이 멈춘 상태다.
- `Connected to Telegram` 로그 1건만 있어도 progress. `inbound message`/`update`/`handler`/`model reply` 로그가 실제로 나와야 수신으로 확정한다.
- **주의: restart 후 `Connected` 1건만 있고 그 이후 `inbound message` 0건이면, polling bootstrap이 시작된 후 실제 getUpdates 루프가 조용히 정지한 상태다. `Connected` 로그 1건만으로 진행 중으로 단정하지 말고, inbound 로그 실제 유입 여부로 판단한다.**
- `curl .../getMe` 성공은 worker 내부 bootstrap 경로 성공이 아니다. worker stderr/journal의 `inbound message` 로그로만 확인한다.
- **로그 신선도 규칙**: gateway start 후 runtime stderr mtime이 갱신되지 않고 최신 라인이 여전히 과거 `Shutdown context`/`polling conflict`면, fresh evidence가 없는 상태다. 이 경우 `getMe` 200, ESTAB 소켓 존재와 무관하게 E2E 수신을 선언하지 않는다.
- **일부 봇만 409 지속 + supervisor_bot fatal connect**: supervisor_bot의 `Failed to connect to Telegram`이 6개 중 일부에서만 나타나고 다른 봇이 ESTAB을 유지하면, 해당 봇의 conflict retry ladder가 실패한 별도 상태다. 6/6 inbound 전까지 정상으로 판단하지 않는다.
- **worker_stderr 오탐 방지**: worker_stderr.log는 시간 순으로 쌓이므로, gateway restart 전/종료 흔적 라인을 현재 활성 worker의 장애로 혼동하지 않는다. 현재 장애 판단은 gateway start 직후 최신 로그만 사용한다. 과거 `Shutdown context: signal=SIGTERM` 라인은 dead worker의 종료 흔적일 뿐, 현재 active worker의 polling conflict 원인이 아니다. 조사지도 상태와 runtime 상태가 불일치하면 먼저 runtime 증거로 확정한다.

## 세션 고정 모델 경고
- 텔레그램이 "설정은 stepfun인데 실제로 zai/glm로 나간다"고 보고할 때, 먼저 `runtime/state/<profile>/state.db` `sessions.model`을 확인한다.
- 런타임은 세션별 `/model` 오버라이드를 config.default보다 우선한다. 파일 설정만 보고 기본 모델로 판단하면 안 된다.
- 교정/검증 방법은 별도 세션에서 다룬다.

## Inbound 조사 시 금지 사항
- **같은 봇 토큰으로 `curl getUpdates` 금지**: 조사 중에 실제 게이트웨이 worker와 같은 Telegram 봇 토큰으로 `getUpdates`를 호출하면, Hermes worker의 polling session과 경쟁하여 update_id를 소비한다. 이 경우 게이트웨이 inbound 로그에는 메시지가 기록되지 않아 "수신 안 됨"으로 오판하게 된다.
- **대신**: `inbound message:` 로그, `update_id` 흐름, adapter 내부 핸들러 로그로만 수신 경로를 검증한다.

## 멀티플렉스 공통 채팅 현실
- 6개 봇이 같은 Telegram chat_id(`home_channel`)를 공유하는 경우, inbound message 로그에는 `profile=<bot>`과 함께 수신 기록이 남는다.
- 같은 chat_id로 여러 worker가 폴링하더라도 Telegram 서버는 각 bot_token별로 update를 독립 전달하므로, 같은 DM이 여러 profile로 로그에 남는 것은 정상이다.
- "어느 봇으로 가는 것 같아" 판단은 **가장 마지막 `inbound message` 로그의 profile** 기준으로 한다. 메시지 내용이 아니라 runtime 로그의 실제 routing 결과로 판단한다.

## Telegram initialize 장애 분리 규칙
- **initialize 장애**: adapter bootstrap이 `Application.initialize()`/`start_polling()`에서 진행 없음. PTB 22.6 + httpx 0.28.1 + httpcore 1.0.9 조합에서 shielded hang / #63309 패턴일 가능성이 높다.
- **모델 429 장애**: `openai.RateLimitError: 429`가 worker_stderr에 있으면 Telegram과 무관하게 모델 호출 경로가 차단된 별도 장애다.
- 두 장애는 독립이다. initialize만 복구해도 429 때문에 실제 답장은 불가하다.

## 디버깅 한계
- `strace -f -p PID` attach가 `ptrace: Operation not permitted`로 차단될 수 있다. 시도 후 권한 문제로 판단하면 즉시 중단한다.
- `SIGUSR1` 덤프는 도구 블록/출력 크기 제한으로 관측이 어려울 수 있다. 관측 불가 상태를 계속 시도하지 않고 코드 경로 추적으로 전환한다.

## Watcher
- `hermes-telegram-ingest.service` 유지
- 같은 인증 실패 루프는 반복 재시도하지 않는다

## 텔레그램 분석자료 수집기 (Telethon watcher)
게이트웨이와 별도로, 공개 채널 수집은 Telethon 기반 watcher가 담당한다.

- 정본 실행: `/opt/stacks/investment-os/watcher/main.py`
- systemd 유닛: `hermes-news-collector.service`
- 현재 상태: `Active: active (running)` / `MainPID` 확인
- 채널 설정: `main.py` 내 `CHANNELS` 리스트에 정수 ID로 하드코딩
  - `TG_TARGET_CHANNELS` 환경변수는 현재 비어 있으면 하드코딩 리스트가 기본값
  - 운영 채널 추가/변경 시 `CHANNELS` 리스트 수정과 서비스 재시작이 필요
- 인증: `.secrets` 파일의 `TG_API_ID/HASH/PHONE` 사용
- 수집 대상: 공개 채널의 `channel_post` 메시지
- 저장:
  - 원문 JSONL: `/opt/stacks/investment-os/watcher_data/messages.jsonl`
  - 미디어: `/opt/stacks/investment-os/watcher_data/media/<safe_channel>/<message_id>/`
    - `message.media` 존재 시 `download_media()`로 저장
    - 상대 경로를 `media_path`로 DB에 기록
  - DB: `DATABASE_URL` 환경변수에 지정된 PostgreSQL
    - 최소 필요 스키마: `raw_messages`, `processing_queue`
- 현재 제한: 없음. 텍스트 + 미디어 저장 지원.
- JSONL 키: `['date','id','message','out','peer_id','post','media_path']`
- `post: true` = 채널 게시물
- `peer_id` 형식: `PeerChannel(channel_id=<정수>)`

**주의**: watcher가 정상 작동해도 게이트웨이 inbound와는 무관하다.
- watcher 수신 ≠ Hermes 게이트웨이 inbound
- `inbound message:` 로그는 게이트웨이 경로만 검증
- watcher 수신 여부는 `messages.jsonl` 기록 + `raw_messages` 저장 + `find watcher_data/media -type f`로 확인

## watcher 미디어 저장 변경 노트
- `main.py` 수정으로 `message.media`가 있는 메시지의 미디어를 `download_media()`로 저장한다.
- `media_path`는 DB와 JSONL에 모두 기록된다.
- 저장 경로: `/opt/stacks/investment-os/watcher_data/media/<safe_channel>/<message_id>/`
- 저장 실패 시 warning 로그만 남기고 텍스트 수집은 계속 진행한다.
- 변경 후 systemd restart로 반영된다.

## watcher DB 연결 불일치 패턴
- `/proc/PID/environ`의 `DATABASE_URL=postgresql://hermes:***@localhost:5434/hermes` 라도, 외부에서 `psql -p 5434` 직접 연결이 실패하는 상태가 발생할 수 있다.
- watcher 내부 DB 연결이 성공하면 `messages.jsonl` 기록이 갱신되므로, 외부 연결 실패만으로 watcher 장애로 판단하지 않는다.
- 교차검증 순서: `/proc/PID/environ` → `journalctl`의 `Database pool initialized` → `find raw_messages -type f` equivalent → 실제 JSONL 기록 증가 여부.

## 봇 토큰 정본·실사용 검증 시퀀스
정본 canonical secret → YAML `telegram.bot_token` → env `TELEGRAM_BOT_TOKEN` → `/proc/PID/environ` → Telegram `getMe` 순으로 교차확인한다.
- canonical secret: `/home/fred9303/.hermes/resources/secrets/telegram/bots/<bot>.secret`
- canonical secret 형식: `bot_id:token` 전체 문자열. 파일에 trailing newline이 있어도 전체 내용을 토큰으로 사용한다.
- profile env: runtime에서 주입되는 `/home/fred9303/.hermes/runtime/config/bots/<bot>.env`의 `TELEGRAM_BOT_TOKEN`
- /proc 검증: `tr '\0' '\n' < /proc/<gateway PID>/environ | grep '^TELEGRAM_BOT_TOKEN='`

## getMe 404 해석 규칙
- 단일 봇 `getMe` 404는 해당 토큰 무효 가능성이 높다.
- **다중 봇 전체 404는 토큰 개별 문제보다 네트워크/프록시/DNS/Telegram API 접근 경로 문제를 먼저 의심한다.**
- `getWebhookInfo`가 성공하더라도, 같은 토큰의 `getMe`가 404면 토큰 경로 자체가 무효일 가능성이 높다.
- `curl`/`urllib` 외부 호출 404와 worker 내부 bootstrap 실패는 원인이 다를 수 있다. worker stderr의 `Connecting to Telegram` / `Connected to Telegram` 로그로 구분한다.
- **404 + 토큰 복구 불가 시**: 다음 순서로 원본 토큰을 추적한다.
  1. profile-local `.env`의 `TELEGRAM_BOT_TOKEN`
  2. `.hermes` 내 backup/bak/old 파일에서 동일 bot_id/token 검색
  3. git history에서 해당 bot profile 관련 commit 검색
  4. 모두 실패하면 @BotFather에서 새 봇 생성 안내
- **6봇 체제 기본**: supervisor_bot이 5봇 체제로의 축소를 요청하지 않는 한, 토큰 복구 후 원래 6봇 구조를 유지한다.

## 토큰 보고·취급 규칙
- 토큰 값을 채팅/보고서에 출력하지 않는다. 존재 여부, 형식, 경로, 유효성만 보고한다.
- 새 토큰 발급 시 사용자가 Hermes 정본 설정에 직접 입력하도록 안내한다.

## 알람봇
- `dispatch_hermes_bot.secret` 단일 경로
- `bot_id=8968461708`
- 연관 스킬 로드: `skill_view(name='telegram-operational-verification')`
