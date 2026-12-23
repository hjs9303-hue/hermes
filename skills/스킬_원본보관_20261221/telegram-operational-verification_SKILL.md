---
name: telegram-operational-verification
description: 텔레그램 봇이 정상인지 판단할 때는 프로세스 존재 여부가 아니라 **실제 발신 가능 여부**를 기준으로 한다.
index_description: 텔레그램 봇이 정상인지 판단할 때는 프로세스 존재 여부가 아니라 **실제 발신 가능 여부**를 기준으로 한다.
trigger:
- 텔레그램 연결 재설정
- flood control
- 텔레그램 작동안함
- 텔레그램 멈춤
- 봇이
- 때는
category: ops
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- local-llm-script-integration
- db-canonical-role-separation
- gateway-restart-with-verification
- systemd-operational-verification
- youtube-pipeline-runtime-verification
- news-knowledge-pipeline-operations
- service-restart-loop-investigation
- model-provider-policy
---

skill_view(name='5435-knowledge-quality-monitoring')
# Telegram Operational Verification

텔레그램 봇이 정상인지 판단할 때는 프로세스 존재 여부가 아니라 **실제 발신 가능 여부**를 기준으로 한다.

## 현재 운영 구조
- `hermes-gateway.service` 단일 유닛이 6개 워커를 멀티플렉스 실행한다.
- 각 워커는 `hermes_cli.main --profile <profile> gateway run` 이고, cwd는 `/home/fred9303/.hermes` 이다.
- 환경은 `Worker._load_profile_env()` 가 profile `.env` → `..env` 순으로 읽어 `HERMES_HOME`, `HERMES_PROFILE`, `TELEGRAM_BOT_TOKEN` 등을 주입한다.
- 토큰 정본 경로는 `/home/fred9303/.hermes/resources/secrets/telegram/bots/*.secret` 뿐 아니라 **각 profile `.env`의 `TELEGRAM_BOT_TOKEN`** 도 실제 로드 경로다. 401/권한 오류 때는 두 경로를 혼동하지 말고 실제 로드된 env부터 확인한다.

## 검증 순서

1. **토큰 로드 경로 확인**
   - 각 profile `.env` 의 `TELEGRAM_BOT_TOKEN` 값을 확인한다.
   - `/proc/<worker_pid>/environ` 으로 실제 환경변수에 어떤 토큰이 들어가 있는지 교차확인한다.
2. **활성 어댑터 존재 확인**
   - `_create_adapter()` 에 `Platform.TELEGRAM` built-in 경로가 있는지 확인
   - `gateway/adapters/telegram.py` 가 15줄 stub인지, 실제 inbound 핸들러가 있는지 확인
   - 어댑터가 없으면 inbound 경로 자체가 없는 것이므로 발신 성공과 수신 성공을 분리해서 보고한다
3. **실제 inbound 메시지 수신 확인 (필수)**
   - 사용자에게 Telegram에서 직접 봇에게 메시지를 보내도록 요청한다.
   - `journalctl --user -u hermes-gateway.service --since 'YYYY-MM-DD HH:MM:SS' --no-pager | rg 'inbound message:'` 로 최신 구간에서 `inbound message:` 라인이 찍히는지 확인한다.
   - 최신 구간에 sudo/psql 등 non-gateway 라인이 섞여 있으면, 실제 gateway 라인만 필터링한다.
   - 최근 구간에서 빈 결과가 나오면, 시간 범위를 넓히거나 직접 로그 파일을 확인한다. `getUpdates API 결과가 비어있는 것`만으로 inbound 정상을 판단하지 않는다. polling 중이어도 stale session이면 getUpdates가 비어 있을 수 있다.
4. **실제 발신 테스트**
   - 다음 CLI 경로로 각 profile 발신을 검증한다:
     ```
     /home/fred9303/.hermes/hermes-agent/.venv/bin/python -m hermes_cli.main --profile <profile> send --to telegram "<profile> E2E test"
     ```
   - 성공하면 `Sent to telegram home channel (chat_id: ...)` 출력이 나온다.
   - 실패하면 exit code와 stderr를 분리해 기록한다.
5. **모델 호출 확인**
   - `journalctl --user -u hermes-gateway.service --no-pager | grep -E 'provider=nous|model=stepfun/step-3.7-flash:free|attempt [0-9]+/3'` 로 실제 모델 요청/응답 로그를 확인한다.
   - `attempt 1/3` 같은 재시도 로그가 보이면 provider 응답 자체는 있었으나 500/429 등으로 재시도한 경로로 분류한다.
6. **모델 응답/파싱 확인**
   - 응답 로그 다음에 실제 답장 전송 로그가 있는지 확인한다.
   - `openai.InternalServerError`, `openai.APIStatusError`, timeout, parse error 등은 각각 단계를 분리해 기록한다.
7. **dispatcher 상태 확인**
   - `telegram_dispatcher.py` 로그에 `Loaded N bot tokens from canonical secrets` 확인
   - `Telegram dispatcher started (telebot)` 로그 확인
8. **필요 시 재시작**
   - `systemctl --user restart hermes-gateway.service`

## 분류 기준
- **Telegram 수신 실패**: `inbound message:` 로그 미발생 + 사용자 미확인
- **모델 호출 실패**: provider 요청 전/중 오류(401/429/500/timeout/parse error)
- **답장 전송 실패**: outbound sendMessage 오류(403/404/network error)

## polling restart 후 inbound 검증 표준 (2026-08-18 회고 추가)
polling restart 직후에는 **실제 inbound message 수신**을 반드시 직접 확인한다.

### 검증 순서
1. **재시작 대기**: `systemctl --user restart hermes-gateway.service` 후 `sleep 300` (5분)
2. **테스트 메시지 전송**: 사용자가 Telegram에서 각 봇에게 직접 메시지 전송
3. **inbound message 직접 캡처**:
   ```
   journalctl --user -u hermes-gateway.service --since 'YYYY-MM-DD HH:MM:SS' --no-pager | rg 'inbound message:'
   ```
4. **봇별 로그 직접 확인** (fallback 아님):
   - 현재 probe 스크립트(`telegram_inbound_probe.sh`)는 jiwoo_hermes_bot 로그만 직접 확인하고, 나머지 봇은 `getMe` fallback을 사용한다.
   - `getMe` 200은 outbound 인증만 증명한다. inbound 정상은 `inbound message:` 로그로만 확인한다.
   - **polling restart 후에는 모든 봇에 대해 gateway journalctl에서 `inbound message:` 라인을 직접 확인한다.**

### probe 스크립트 한계
- `/home/fred9303/.hermes/scripts/automation/telegram_inbound_probe.sh`는 현재 jiwoo_hermes_bot의 `worker_stderr.log`만 직접 확인한다.
- 다른 봇은 `getMe` fallback으로 `INBOUND_FALLBACK_OK`를 반환한다.
- **fallback은 inbound 정상이 아니다.** restart 후에는 probe 결과에 관계없이 직접 로그 확인을 추가로 수행한다.

## 멀티플렉스 restart 폭풍 패턴 (2026-08-18 회고 추가)
gateway supervisor가 6개 워커를 동시에 재시작할 때 **모든 워커가 -9 종료 후 순차 재시작**되는 패턴이 반복된다.

확인 신호:
- `journalctl`에 6개 profile 모두 `exited with code -9` + `reconciling dead worker` + `worker ... restarted`가 1분 내에 연속 발생
- 시간 순서: supervisor_bot → jiwoo_investing_bot → jiwoo_hermes_bot → hermes_gpt3_bot → hermes_gpt4_bot → hermes_gpt12_bot → supervisor_bot
- 재시작 후 `inbound message:` 로그가 예상보다 오랫동안 0건

원인:
- `RestartForceExitStatus=75` 설정 + 짧은 `RestartSec` 조합
- Telegram 서버 측 stale-session + 빠른 재시작이 conflict를 유발

영향도:
- 단일 봇 문제로 가정하지 말고, **6봇 전체 inbound 검증**을 표준으로 한다.
- restart 후 5분 대기 + 테스트 메시지 + 6봇 각각 `inbound message:` 로그 확인 필수.

## watcher 복구 절차 (운용 검증 확장)
`hermes-telegram-ingest.service`가 없거나 실패하면 다음 순서로 복구한다.

1. **유닛 생성/복원**
   - `/home/fred9303/.config/systemd/user/hermes-telegram-ingest.service` 가 없으면 생성한다.
   - `WorkingDirectory`는 `/home/fred9303/.hermes` 로 고정한다.
2. **import 경로 수정**
   - `run_watcher.py`는 `sys.path.insert(0, "/home/fred9303")` 를 쓰지만 실제 `libs` 패키지는 `/home/fred9303/.hermes/libs` 에 존재한다.
   - `/home/fred9303/libs` 디렉터리는 현재 없으므로, `run_watcher.py` 의 sys.path를 `/home/fred9303/.hermes` 로 수정한다.
3. **DB URL 불일치 수정**
   - `libs/ims/watcher.py` 에 하드코딩된 DB URL은 과거 `localhost:5433/im_db` 이다.
   - 현재 운영 hermes-postgres.service는 `localhost:5434/hermes` 로 매핑한다.
   - 실제 리스닝 포트/컨테이너 ExecStart와 코드 DB URL을 교차확인 후 일치시킨다.
4. **Telethon 비대화형 인증 수정**
   - systemd 환경에서는 stdin 입력이 불가하므로 `client.start()` 가 `EOFError` 로 죽는다.
   - `client.start(bot_token=...)` 로 자동 로그인하도록 `main()` 을 수정한다.
   - unit에 `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_BOT_TOKEN` 환경변수를 주입한다.
   - 기존 user-session 경로는 권한/인증 문제를 유발하므로, bot_token 세션용 별도 경로로 전환한다.
5. **검증**
   - `python3 -m py_compile` 으로 문법 오류를 먼저 확인한다.
   - `systemctl --user is-active` + `journalctl` 에 `Successfully logged in` / `Watcher started` 메시지가 보이는지 확인한다.
   - `getMe`/`sendMessage` outbound 검증도 별도로 수행한다.

## watcher 뉴스 필터 검증 패턴 (2026-08-15 회고 추가)
watcher에 `_is_news_like()` 필터가 적용된 경우 다음으로 검증한다.

1. **필터 적용 위치 확인**: `store_message_safe()` 메시지 저장 전에 `_is_news_like()`가 호출되는지 코드 경로로 확인.
2. **실제 채널 로그 확인**: `journalctl --user -u <watcher> --since '...' | grep -E 'SKIP non-news|Stored message'` 로 차단/저장 로그 확인.
3. **DB 저장 여부 확인**: 차단된 메시지가 `raw_messages`에 저장되지 않았는지 카운트로 확인.
4. **채널 테스트 실패 시 우회**: `send_message` 테스트가 `ChatAdminRequiredError`로 실패하면, 채널 관리자 권한이 없는 것이므로 테스트 실패가 아니다. 로그 기반 검증으로 대체.

판정 규칙:
- `SKIP non-news msg <id>` 로그 + DB 저장 0건 → 필터 정상 동작.
- `Stored message <id>` 로그 + DB 저장 1건 이상 → 뉴스 정상 통과.

## health check + 알람봇 디스패치 패턴 (2026-08-15 회고 추가)
health check 크론잡은 **PASS일 때는 출력/전송하지 않고, FAIL일 때만 알람봇으로 전송**한다.

- 알람봇은 `_get_bot()` 기본값을 사용한다.
- 스크립트는 개별 actor 오버라이드를 쓰지 않고 canonical 헬퍼로만 발송한다.
- 크론잡 프롬프트도 "PASS는 출력하지 말고 FAIL만 보고"로 작성한다.

## flood control 후 gateway 재시작 검증 표준
flood control 차단 후 `systemctl --user restart hermes-gateway.service` 로 연결을 재설정한 경우, 다음으로 실제 전송 가능 여부를 검증한다.

1. **gateway 상태 확인**
   - `systemctl --user status hermes-gateway.service` 로 active(running) 확인
   - `journalctl --user -u hermes-gateway.service --since 'YYYY-MM-DD HH:MM:SS' --no-pager` 에서 flood control 오류 라인이 더 이상 없어야 한다.
2. **실제 Telegram ESTAB 소켓 확인**
   - `ss -tnp | grep <gateway_pid> | grep '149.154.166.110:443'` 로 TCP ESTAB 소켓이 존재하는지 확인한다.
   - gateway PID는 `systemctl status` 또는 `pgrep -f 'gateway run'` 으로 확인한다.
   - **이것만으로 inbound 정상을 확정하지 않는다.** outbound 연결만 확인된 것이다.
3. **실제 sendMessage 테스트 (필수)**
   - 다음 CLI 경로로 실제 발신을 검증한다:
     ```
     /home/fred9303/.hermes/hermes-agent/.venv/bin/python -m hermes_cli.main --profile <profile> send --to telegram "<profile> E2E test"
     ```
   - 성공하면 `Sent to telegram home channel (chat_id: ...)` 출력이 나온다.
   - **`getMe` 200만 보고 발신 가능으로 확정하지 않는다.**
4. **chat_id 확인**
   - config.yaml의 telegram 섹션에서 `home_channel`/`chat_id` 경로를 먼저 확인한다.
   - 직접 발송 테스트 전에 config에 chat_id 경로가 실제로 존재하는지 검증한다.
5. **복구 완료 선언 기준**
   - gateway active + flood control 오류 라인 없음 + ESTAB 소켓 존재 + 실제 sendMessage 성공이 있어야 복구 완료로 선언한다.

## 토큰 이중 소스 문제 (2026-09-09 추가)

`read_file` 툴로는 `.secret`와 `.env` 파일 내용이 **redacted(*** 표시)**되어 실제 토큰을 확인할 수 없습니다.

**문제 시그널**:
|- `getMe` API에서 "Not Found" 또는 401 Unauthorized
|- `sendMessage` 테스트가 실패하지만 파일에는 토큰이 보임

**해결 패턴**:
1. Secret 파일에서 실제 토큰 추출: `xxd <file> | head -5` 또는 Python `open(file, 'rb')`
2. Profile `.env`의 `TELEGRAM_BOT_TOKEN`과 비교
3. **불일치 시 profile `.env`도 업데이트** (This is critical for standalone profiles like hermes_gpt12_bot)
4. `systemctl --user restart hermes-gateway.service` 후 verification

**중요**: hermes_gpt12_bot은 gateway 멀티플렉스 아웃사이드(별도 프로세스) 프로필입니다.
Secret 파일만 업데이트하면 `sendMessage`는 401 Unauthorized을 반환합니다.
Profile `.env`도 반드시 업데이트해야 합니다.

### 함정 4: antigravity bot bot.py 타임아웃이 agy `--print-timeout`보다 짧으면 Python이 agy를 먼저 죽인다
- `asyncio.wait_for(proc.communicate(), timeout=300)`이 agy `--print-timeout 900s`보다 짧으면 Python이 300초에 agy를 강제 종료
- 타임아웃을 900으로 늘려도 **agy 자체가 멈춰있으면 의미 없다**
- 판정: 간단한 입력에도 응답 없으면 → 타임아웃 문제 아님, agy/모델 장애
- 확인: `agy -p "test" --model <model> --print-timeout 60s` 직접 실행으로 응답 여부 분리
- 이 패턴은 2026-09-14 antigravity_bot에서 발생

**참고**: `references/telegram-token-dual-source-verification.md`, 
`references/standalone-profile-token-update.md`

### 토큰 검증 스크립트
```bash
python3 /home/fred9303/.hermes/skills/user-request-handling/telegram-operational-verification/scripts/token_dual_source_verify.py
```

- **어댑터 존재를 가정하지 않는다.** 코드에 `Platform.TELEGRAM` 경로가 없으면 inbound이 작동하지 않는다.
- **409 Conflict 원인을 "duplicate getUpdates"로 단정하지 않는다.** ps/environ/cmdline/gateway·dispatcher 로그 교차확인 후 원인을 구분한다.
- **`getUpdates` 외부 probe 결과 0을 inbound 장애 증거로 사용하지 않는다.** 워커가 정상 polling 중일 때도 getUpdates가 비어 있을 수 있다. 반대로 stale session이어도 getUpdates probe 자체가 200일 수 있으므로, 외부 API 결과만 보고 inbound 정상/비정상을 판단하지 않는다.
- **문서상 연결 ≠ inbound 정상.** `Connected to Telegram (polling mode)` 로그, `getMe` 200, `sendMessage` 성공은 outbound 경로만 증명한다. inbound 정상은 `inbound message:` 로그 실시간 유입으로만 확인한다. 사용자가 "문서상으론 정상"이라고 해도, 실제 inbound 로그가 일정 시간 동안 없으면 stale-session 가능성을 먼저 조사한다.
- **stale-session 강력 신호**: (1) gateway.log에 `Telegram polling conflict (1/5)` 반복, (2) 재시작 후 `inbound message:` 로그가 예상보다 오랫동안 0건, (3) 워커 PID별 Telegram fd 중 CLOSE-WAIT가 남아 있음. 이 3개가 동시에 있으면 Telegram 서버 측 stale getUpdates session을 1순위 원인으로 다룬다.
- **조사 범위를 사용자 메시지 1회로 축소하지 않는다.** 코드·환경·프로세스·로그 수준에서 할 수 있는 조사를 먼저 끝내고, 마지막 증거로 실제 inbound 1건을 배치한다.
- **여러 서비스의 문제를 텔레그램 장애로 혼동하지 않는다.** gateway / bot-worker / dailybrief-worker / 5434 / 5435는 서로 다른 실행 경계다. 각각의 증거를 분리해서 보고한다.
- **단일 증거로 전체 정상/비정상 판단하지 않는다.** outbound 성공만으로 inbound 정상을 단정하지 않고, 로그 0건만으로 inbound 실패를 단정하지 않는다.

## 토큰 소스 분리 경고: systemd env vs file fallback
운영 토큰 정본은 **systemd 환경변수**다. `.secret`, `registry/secrets/*.secret`는 fallback일 뿐 운영 정본이 아니다.
스크립트가 토큰을 읽을 때 file 기반 parser만 의존하면, 실제 운영 gateway와 토큰 소스가 불일치하여 404/401이 발생한다.

### 확인 순서
1. `/proc/<gateway_pid>/environ` 에서 실제 `TELEGRAM_BOT_TOKEN` 값을 확인한다.
2. 코드가 토큰을 읽는 위치: 환경변수 우선인지, file fallback인지 확인한다.
3. 운영 gateway의 토큰과 스크립트가 읽는 토큰 소스가 다르면, **토큰 자체를 변경하기 전에 소스 통일부터 검토**한다.
4. `/getMe` 404가 file 토큰에서만 발생하고 운영 env 토큰에서는 정상이면, file 토큰을 무효로 단정하지 말고 소스 불일치로 분리한다.

### 교정 패턴
- `send_telegram_alert.py`는 이미 환경변수 우선 로직을 가진다.
- `telegram_sender.py` 등 래퍼 스크립트도 **환경변수 우선 → file fallback** 순서로 토큰을 로드하도록 수정한다.
- 운영 발송 경로는 gateway → environment variable → Telegram API로 고정하고, file 기반 경로는 fallback으로만 사용한다.

### 금지
- file 토큰 `/getMe` 404만 보고 토큰 무효로 단정하지 않는다.
- 운영 경로의 토큰과 file 토큰을 섞어서 판단하지 않는다.
- `/getMe` 성공만 보고 발신 가능을 확정하지 않는다. `sendMessage` 테스트를 생략한 채 복구 완료를 선언하지 않는다.

## 5434 trust paradox — 비밀번호 불일치로 단정 금지
PostgreSQL `pg_hba.conf`에 `127.0.0.1/32 trust`가 있어도 인증 실패가 발생하면, **비밀번호 불일치로 즉시 결론하지 말고 연결 경로부터 재확인**한다.

### 확인 순서
1. **localhost 실제 해석**
   - `getent hosts localhost`
   - `/etc/hosts`의 localhost 항목
   - Python `socket.getaddrinfo('localhost', 5434)` 로 IPv4/IPv6 실제 resolve 결과 확인
2. **실제 TCP 연결 경로**
   - `ss -ltnp | grep ':5434'` 로 리스닝 소유자 확인
   - `docker ps --filter ancestor=<postgres image>` + `docker port` 로 호스트:컨테이너 포트 매핑 확인
   - `ss -tnp state established '( dport = :5434 or sport = :5434 )'` 로 현재 연결의 실제 양단 IP/포트 확인
3. **PostgreSQL이 실제 읽는 pg_hba.conf**
   - 컨테이너/호스트 각각에서 `psql -c "SHOW hba_file;"` 로 실제 적용 파일 경로 확인
   - `SHOW listen_addresses;` / `SHOW port;` 로 실제 바인드 주소 확인
   - `SELECT * FROM pg_hba_file_rules;` 로 현재 인스턴스에 실제 적용된 규칙 확인
4. **컨테이너 경로 분리**
   - Docker 포트 전달 환경에서는 **호스트의 127.0.0.1과 컨테이너 PostgreSQL이 인식하는 client_addr이 다를 수 있다**
   - `pg_stat_activity`의 `client_addr` 컬럼으로 실제 인식된 원본 주소 확인
   - `inet_server_addr()` / `inet_client_addr()` 로 서버/클라이언트 측 인식 주소 비교
5. **동일 조건 비교**
   - `psql -h localhost -p 5434 -U hermes -d hermes` 실패 메시지의 정확한 원인(`fe_sendauth: no password supplied` vs `password authentication failed`) 기록
   - bot-worker의 `DATABASE_URL`과 동일 호스트/포트/사용자/DB로 `psql` 재시도
   - 환경변수에서 실제 비밀번호를 추출해 `PGPASSWORD`로 전달한 연결과 미전달 연결을 구분해 테스트

### 판정 규칙
- `127.0.0.1/32 trust`가 적용된 인스턴스에서 비밀번호 요구가 발생하면, **파일 내용 오류보다 실제 적용 파일/연결 주소/클라이언트 인식 주소 불일치를 1순위로 의심**한다.
- `client_addr`이 비어 있으면 localhost trust가 적용된 경로이고, 비어 있지 않으면 TCP host 기반 인증 규칙이 적용된 것이다.
- Docker bridge 환경에서는 `172.17.0.1` 또는 컨테이너 내부 IP로 client_addr이 찍힐 수 있다.

### 절대 금지
- trust 규칙 존재만으로 비밀번호 관련 문제를 배제하지 않는다.
- `127.0.0.1`로 resolve된다고 해서 PostgreSQL이 클라이언트를 127.0.0.1로 인식한다고 가정하지 않는다.
- `psql` 성공/실패와 bot-worker 성공/실패를 **호스트/포트/사용자/DB/주소 체계가 서로 다른 조건으로 비교하지 않는다**.

## 환경 특수성
- 이 환경에서 watcher는 Telethon user-session/bot_token 경로가 깨졌으면 메시지 발신이 불가하다고 판단한다.
- **활성 gateway의 Telegram inbound adapter가 없으면, sendMessage 성공과 별개로 receive 경로는 실패로 분리한다.**

## systemd ExecStartPost 래퍼 스크립트 검증
- 유닛에 알림 스크립트가 등록되어 있어도 **성공과 별도로 실행 결과를 확인**해야 한다.
- 확인 항목: 호출 파일 경로, 인터프리터, 인자, `EnvironmentFile` 로드 여부, 실행 사용자, stdout/stderr 결과.
- `ignore_errors=yes` 설정이 있으면 서비스 시작은 성공해도 알림 실패가 숨겨질 수 있다.

## 토큰 로딩 경로 진단
- 스크립트가 토큰을 읽는 **실제 코드 경로**를 먼저 확인한다. `.env`/`EnvironmentFile`에 변수가 존재해도 스크립트가 읽지 않으면 401이 발생한다.
- 401일 때 가능한 원인을 구분한다:
  - 잘못된 토큰 값
  - 잘못된 환경변수 이름 사용
  - 환경파일 미로드 또는 스크립트가 환경변수를 읽지 않는 구조
  - 공백/개행 등 형식 문제
  - 다른 secret 파일을 우선 읽고 있음
- 토큰 값 자체는 출력하지 않고, **어느 파일/환경변수에서 어떤 형식으로 읽히는지**만 기록한다.

## 멀티봇 E2E 검증
여러 워커/봇을 한번에 검증할 때는 다음 CLI 경로를 사용한다.
```
for p in <profile1> <profile2> ...; do
  /home/fred9303/.hermes/hermes-agent/.venv/bin/python -m hermes_cli.main --profile $p send --to telegram "$p E2E test"
done
```
- 발신/수신/모델/답장 단계를 분리한다.
- 결과는 X/6 형식으로 기록한다.
- 단일 증거로 전체 정상 판단하지 않는다.
- 실패한 봇은 Telegram 수신 실패 / 모델 호출 실패 / 답장 전송 실패 중 어느 단계에서 실패했는지 분리한다.

## 모델 호출 확인
- 실제 요청: `journalctl --user -u hermes-gateway.service --no-pager | grep -E 'provider=nous|model=stepfun/step-3.7-flash:free|attempt [0-9]+/3'`
- 재시도 로그 예: `WARNING agent.conversation_loop: API call failed (attempt 1/3) ... provider=nous base_url=https://inference-api.nousresearch.com/v1 model=stepfun/step-3.7-flash:free`
- 500/429/401/timeout/parse error 는 각각 단계를 분리해 기록한다.
- 텔레그램이 답장을 안 하는 경우, Telegram 수신 실패와 모델 호출 실패를 먼저 분리한다. 두 장애는 독립이다.

## Nous runtime credential 경로 검증
6개 핵심 봇은 Nous OAuth 경로로 모델 호출 키를 resolve한다.
- 정책 정본: `model-provider-policy`
- 실제 키 소스: `/home/fred9303/.hermes/auth.json` 의 `providers.nous.access_token` / `refresh_token`
- 런타임 코드 경로: `run_agent.py:_try_refresh_nous_client_credentials()` → `hermes_cli.auth.resolve_nous_runtime_credentials()`
- worker `.env`/`/proc/<pid>/environ`에 `OPENAI_API_KEY` 등 모델 키가 보이지 않아도 정상이다.
- 토큰 만료/재발급 후에는 다음을 교차확인한다:
  1. `auth.json`의 `providers.nous.obtained_at`, `expires_at`
  2. worker_stderr / worker_stdout의 `401`, `429`, `token expired`, `RateLimitError`
  3. gateway restart 후 새 토큰이 실제 호출에 반영되는지 요청/응답 로그로 확인

### 429 분류 표준
- `Hold up for a bit, you've exceeded the rate limit on your API key.` → key/usage rate limit
- `The requested model is temporarily at capacity upstream. This is not your API key's rate limit` → upstream capacity
- 두 메시지는 원인이 다르므로 같은 429로 묶어서 분석하지 말고 분리 기록한다.
- 사용자가 토큰을 재발급받아도 upstream capacity 429는 즉시 해소되지 않을 수 있다.

## 자산 분석 엔진 종단 검증 최소화
Telegram stock chart 라우팅 경로가 **자동화 시뮬레이션 불가**하다는 점을 전제로 한다.
- 종단 검증은 **사용자 Telegram 입력 1회**로만 완료 가능하다.
- 자산 클래스 커버리지: 주식(`삼성전자`/`AAPL`), 원자재(`원유`/`금`), 환율(`USD/KRW`), 암호자산(`BTC`) 중 최소 2개 이상.
- 성공 기준: 차트 이미지 전송 + 교육형 보고서 전송 + `scope handle` 오류 미발생.

## 공통 분석 엔진 확인 (멀티플렉스 봇)
Hermes 6개 봇은 하나의 게이트웨이에서 동일 분석 코드를 공유한다.
- 공통 정본: `/home/fred9303/.hermes/libs/analysis/technical/technical_master.py`, `/home/fred9303/.hermes/libs/analysis/technical/telegram_chart_handler.py`, `/home/fred9303/.hermes/scripts/chart_image.py`
- config: 6개 봇 모두 `gateway.profile_routes` + `system_prompt` rule #7 존재 확인.
- 하나의 봇 종단 통과 → 6개 봇 공통 사용 구조 증명 완료. 추가 반복 테스트는 불필요하다.

## LLM 429 분리 규칙
- 429는 Telegram/릴레이/분석 장애와 **섞지 않는다**.
- Telegram 정상 + 분석 정상 + LLM 429 → 별도 rate limit 장애로 기록.
- 재시도 증가로 429를 숨기지 않는다. 필요 시 최소 변경으로 재시도 정책 재설정.

## exit code 75 의미
- `/home/fred9303/.config/systemd/user/hermes-gateway.service` 에 `RestartForceExitStatus=75` 가 설정되어 있다.
- gateway 코드 내 `_exit_code = 75` 는 restart/drain/shutdown 플로우의 정상 종료 코드로 사용된다.
- supervisor 로그의 `exited with code 75` 는 **재시작이 의도된 정상 경로**일 수 있으므로, 단일 증거로 장애로 단정하지 않는다.
- worker 재시작이 의도되었는지 확인하려면 systemd restart 카운터와 supervisor restart 로그를 함께 본다.

## 세션 검증 효율 규칙
- 같은 상태값은 1회 조회 후 재사용한다. 로그/상태를 반복 폴링하지 않는다.
- `sendMessage` 실패가 chat_id 추출 실패일 때는, 토큰/워커 재점검을 하지 않고 chat_id/경로만 집중한다.
- 로그에 과거 restart loop가 남아있어도, 현재 PID/cgroup과 `gateway_state.json`이 running/connected이면 현재 정상으로 분리한다. 과거 로그만으로 현재 장애로 단정하지 않는다.
- 사용자가 “쉽게” 요청하면 기술적 상세 대신 요약 모드로 전환한다.

## telegram 409 stale-session 복구 절차
원인이 adapter.py 변경이 아닌 Telegram 서버 측 stale getUpdates session으로 확인된 경우 사용한다.
1. 전체 서비스 중지: `systemctl --user stop hermes-gateway.service`, `bot-worker.service`, `hermes-dailybrief-worker.service`
2. 5분 대기
3. gateway 먼저 시작: `systemctl --user start hermes-gateway.service`
4. bot-worker 나중에 시작
5. `ss -tnp | grep '149.154.166.110:443'` 로 gateway worker들의 Telegram ESTAB 소켓이 복구되었는지 확인

## INBOUND_FALLBACK_OK 진단 기준

프로브 스크립트가 `INBOUND_FALLBACK_OK`를 반환하는 경우 **inbound 정상이 아니다**:

- `getMe` 200: outbound 인증만 증명
- `INBOUND_FALLBACK_OK`: getMe 200 + inbound 로그 미발견 = **비정상 상태**
- **실제 정상 확인 requires**: `inbound message:` 로그가 5분 내에 생성

**참고**: `references/inbound-fallback-ok-diagnosis.md`

## stale-session 재발방지 (systemd 경로)
Telegram stale-session은 코드 레벨 어댑터 재시도만으로는 막을 수 없다. **systemd 재시작 간격이 Telegram 서버 측 stale-session 만료 시간보다 짧으면**, 빠른 재시작이 새 세션을 열면서도 이전 세션을 서버가 계속 바인딩 → inbound가 지속적으로 먹통이 된다.

확인 신호:
- `gateway.log`에 `Telegram polling conflict (1/5)` 반복
- 재시작 후 `inbound message:` 로그가 예상보다 오랫동안 0건
- 워커 PID별 Telegram fd 중 CLOSE-WAIT 소켓이 남아 있음 (`ss -tnp`)
- `systemctl show` 결과 `RestartSec`이 5~30초처럼 매우 짧음

주의:
- Rapid restart 후에는 단일 worker가 아니라 **멀티플렉스된 6개 worker가 동시에 409 conflict**에 빠지는 패턴이 반복된다. conflict 로그가 1~2개 worker에서만 나오는 것이 아니라 6개 전부에서 나온다.
- 5분 쿨다운으로 해결되지 않으면 10분 추가 쿨다운을 적용한다. 무한정 재시작하면 conflict 세션이 누적되어 고착된다.

의도 대조:
- 어댑터 코드에 polling conflict 자동 복구가 있어도, 이는 "정상적 일시 충돌"만 처리한다.
- `Restart=always` + `RestartSec=5`는 **의도되지 않은 빠른 연속 재시작**을 만든다.
- 이 패턴은 adapter.py 변경과 무관하게 재발한다.

최소 변경 수정 (이 세션에서 검증됨):
- 텔레그램 관련 유닛 3개(`hermes-gateway.service`, `bot-worker.service`, `hermes-dailybrief-worker.service`)의 `RestartSec`을 `310`으로 변경
- `StartLimitIntervalSec=300`, `StartLimitBurst=3` 추가
- 변경 후 `systemd-analyze verify`와 `systemctl show`로 effective 값 확인

주의:
- `hermes-dailybrief-worker.service`는 별도로 `inactive (dead)` 상태일 수 있다. 텔레그램 inbound 장애와 혼동하지 말고 별도로 상태를 확인한다.
- `06:08 SIGTERM`이 `systemd`에서 온 정상 중지라면, 이는 복구 성공 후에도 발생할 수 있는 정상 shutdown이다. 과거 restart loop 로그만으로 현재 장애로 단정하지 않는다.

## 새 봇 온보딩/토큰 교체 패턴 (2026-09-05 회고 추가)
기존 profile 구조를 재사용해 새 봇을 추가하거나 토큰을 교체하는 표준 절차다.

1. **프로필 복사**
   - 운영 중인 profile 디렉터리를 전체 복사해 새 profile명으로 만든다.
   - `cp -r <src_profile> <dst_profile>`
2. **config.yaml 정리**
   - 내부 참조 `<src_profile>` → `<dst_profile>` 로 치환한다.
   - `gateway.profile_routes`에 새 항목을 추가한다.
   - `name`, `profile`, `bot_id` 필드를 정확히 맞춘다.
3. **.env 토큰 교체**
   - 새 profile `.env` 의 `TELEGRAM_BOT_TOKEN` 만 변경한다.
   - 다른 secret은 원본 profile 것을 그대로 두거나 필요시 별도 관리한다.
4. **토큰 유효성 검증**
   - 반드시 실제 Telegram API로 검증한다.
   - **401/404는 토큰이 revoke되었거나 활성화되지 않은 상태**다. 파일/환경변수 값만 보고 정상으로 단정하지 않는다.
5. **실제 inbound 확인**
   - 복사한 profile은 기존 gateway log prefix를 참조하지 않는다.
   - 새 봇으로 직접 메시지를 보내 `inbound message:` 로그가 생성되는지 확인한다.

## 참고
- `references/watcher-recovery-2026-08-14.md`: watcher 복구 체인과 수정 파일/검증 결과
- `references/multiplex-e2e-2026-08-15.md`: 6봇 multiplex E2E 검증 패턴과 CLI 경로
- `references/telegram-inbound-canary-2026-08-15.md`: getUpdates/ESTAB/inbound message 3-path canary 표준
- `references/new-bot-onboarding-2026-09-05.md`: supervisor/dispatch 7봇 온보딩 증거 및 검증 로그
- 연관 스킬 로드: ``
- 연관 스킬 로드: `skill_view(name='local-llm-script-integration')`
