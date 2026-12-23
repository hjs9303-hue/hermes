# telegram-operational-verification — 상세 2/3

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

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

