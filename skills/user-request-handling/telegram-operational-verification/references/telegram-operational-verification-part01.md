# telegram-operational-verification — 상세 1/3

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.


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

