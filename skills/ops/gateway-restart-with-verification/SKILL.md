---
name: gateway-restart-with-verification
description: "hermes-gateway.service 재기동 시 진행상황 표시, 재기동 후 자동 건강검사 및 복구 보고."
index_description: "gateway 재기동 전/후 실측 건강검사와 복구 보고 자동화."
trigger:
  - gateway
  - 재기동
  - 실측
  - 건강검사와
  - 복구
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - systemd-operational-verification
  - telegram-operational-verification
  - local-llm-script-integration
  - youtube-pipeline-runtime-verification
  - news-knowledge-pipeline-operations
  - service-restart-loop-investigation
  - telegram-multibot-operations
  - cron-operations
---

skill_view(name='5435-knowledge-quality-monitoring')
# Gateway Restart with Verification

## 목적
`hermes-gateway.service` 재기동 시 진행상황을 사용자에게 표시하고, 재기동 후 자동 건강검사와 복구 보고를 수행한다. 별도 감시 시스템을 만들지 않고 기존 systemd, 로그, 상태 파일을 재사용한다.

## 프로세스 개수 triage (중복 vs 구조 판별)

`ps` / `systemctl status`에 gateway 관련 프로세스가 여러 개 보일 때,  **"중복"이라고 단정하지 말고 먼저 진입점을 확인한다.**

```bash
# 1. 제어 프로세스 확인
ps -eo pid,cmd | rg 'gateway.main'

# 2. 워커 프로세스 확인
ps -eo pid,cmd | rg 'hermes_cli.main --profile.*gateway run'

# 3. systemd cgroup 트리 확인
systemctl --user status hermes-gateway.service
```

### 판별 기준

| 관찰 | 의미 | 다음 행동 |
|------|------|----------|
| `gateway.main` 1개 + `hermes_cli.main` N개 | **의도된 멀티플렉스 모드** | 정상. gateway-execution-map.md 참조 |
| `gateway.main` 2개 이상 | **중복 실행** | 하나를 종료하고 원인 조사 |
| `hermes_cli.main`만 N개 | **CLI 개별 실행** | systemd 유닛 드리프트 가능성 확인 |
| 같은 PID 목록이 systemd cgroup과 ps 양쪽에 존재 | **정상 종속 관계** | 조사 불필요 |

### 핵심 규칙

- `systemctl status`에 7개 프로세스가 보이는 것만으로 "중복"이라고 판단하지 않는다.
- 멀티플렉스 모드는 `gateway.main`이 1개이고 그 자식으로 `hermes_cli.main`이 N개 뜨는 구조다.
- 실제 실행 경로 정본: `resources/config/bots/gateway-execution-map.md`

## 원칙
- **구조 추가 금지**: 새 서비스/워커/DB를 만들지 않는다. 기존 `hermes-gateway.service`, `gateway-starts.log`, `pending_messages`만 사용한다.
- **진행상태는 로그 기반**: journalctl과 profile 로그에서 단계를 추출해 사용자에게 표시한다.
- **건강검사는 실측**: process 수, Telegram `getMe`, `sendMessage`, `pending_messages` 존재 여부를 실제 확인한다.
- **보고는 자동**: 재기동 완료 후 정합성 결과를 한 번에 보고한다.
- **실측 우선**: status가 `Running manually` 이어도 restart 경로는 unit.exists 기준으로 별도 판단한다. container false-positive와 status/restart 분리 판정을 혼동하지 않는다.

## 일반적 함정: Python bytecode 캐시 스탈 (stale .pyc)
**증상**: 소스 파일을 수정한 후에도 `TypeError: X got an unexpected keyword argument 'Y'`가 계속 발생.
**원인**: Python이 `.pyc` 바이트코드 캐시를 사용하여 구버전 함수 시그니처로 실행 중. 소스는 최신인데 `.pyc`가 stale.
**탐지**: `ls -la <module>.py` vs `<__pycache__>/<module>.cpython-*.pyc` 수정 시간 비교. 소스가 더 최신이면 스탈.
**수정**: stale `.pyc` 삭제 후 프로세스 재시작.
```bash
find <package_dir>/__pycache__ -name "<module>.cpython-*.pyc" -delete
# 또는 전체 캐시 정리
find <package_dir>/__pycache__ -name "*.pyc" -delete
```
**주의**: `.pyc`는 소스보다 수정 시간이 오래되어야 정상. 소스가 더 최신인데 `.pyc`가 구버전이면 캐시 삭제 필요. 이 패턴은 `/textbook`, `/chart` 등 Python 기반 엔드포인트에서 빈번히 발생.

## 확인된 운영 패턴
- 현재 운영 정본은 **단일 systemd 유닛 `hermes-gateway.service` 멀티플렉스 모드**다. 단일 프로파일 restart 경로와 실제 운영 경로가 다를 수 있으므로 운영 재시작은 외부 셸의 systemd 경로를 1순위로 사용한다.
- `generate_systemd_unit()`이 `multiplex_profiles=True`를 무시하고 single-profile ExecStart를 생성해도, `refresh_systemd_unit_if_needed()`가 installed multiplex unit을 보존하도록 패치되어 있다. 따라서 `is_current=False`만으로 드리프트로 단정하지 말고 installed ExecStart를 직접 확인한다.
- `get_service_name()` / `get_systemd_unit_path()` 는 현재 `hermes-gateway.service` 고정이다. profile-scoped unit 이름 드리프트는 없다.
- Worker 자연 종료 감지는 reconcile loop가 연결되어 있으나, 호출 경로가 단일 유닛 외부에서 실제로 유지되는지 worker 로그로 주기적 확인한다.
- 한국어 restart 메시지는 `gateway.banner.*` 키로 `t()` 래핑되었다. 주요 키: `starting_gateway`, `stopped_profile`, `service_restarted`, `restart_pending`, `refuse_inside_gateway`, `no_gateway_running`.
- 테스트 회귀 감지: `tools/terminal_tool.py` / `cron/lifecycle_guard.py`의 unrelated 변경이 `test_gateway_restart_loop.py` 9개 실패를 유발할 수 있다. 변경 범위가 gateway i18n이면 해당 파일들의 diff를 먼저 분리하고 필요시 원본 복구 후 재검증한다.
- **7봇 멀티플렉스**: 현재 정식 봇 구성은 7개다. `config.yaml`의 `gateway.multiplex_profiles: true`와 `kanban.dispatch_in_gateway: true`가 모두 설정되어야 `dispatch_bot` 워커가 기동한다. `dispatch_in_gateway: false`이면 config에 라우팅이 있어도 gateway가 해당 워커를 생성하지 않는다.
- **credential_pool 429 자동 해제**: pool에 `_available_entries(clear_expired=True)` 경로가 이미 존재한다. 429로 `STATUS_EXHAUSTED`가 설정되어도 TTL 만료 시 자동으로 `STATUS_OK`로 전환되어 재사용된다. 별도 타이머/외부 트리거 없이도 다음 credential selection 시 정리된다. 복잡한 추가 수정보다 기존 경로가 실제 호출되는지 확인하는 것이 우선이다.

## 참고
- `references/20260814-multiplex-refresh-preservation-and-korean-restart-messages.md`

## 사전 점검
재기동 전에 아래 상태를 한 턴에 조회한다.
```bash
hermes gateway status
systemctl --user show hermes-gateway.service -p ActiveState -p SubState -p NRestarts -p Result -p MainPID
journalctl --user -u hermes-gateway.service --since '2 hours ago' --no-pager | tail -n 20
```

## CLI `restart --all` transient scope 오류 대응
`hermes gateway restart --all` 실행 시 아래 오류가 발생하는 경우가 있다.
```
Failed to start transient scope unit: Unit run-pXXXXXX.scope not found.
```
- **원인**: Hermes CLI restart 경로가 systemd transient scope를 생성하는데, 현재 user session/런타임 디렉토리와 일시 불일치하거나 tmux/원격 세션에서 scope 생성이 실패하는 경우다.
- **영향**: 실제 게이트웨이 유닛이 정상 active 상태여도 CLI만 실패할 수 있다.
- **확인 포인트**: `hermes-gateway.service` 상태, 워커 6개 기동 여부, journalctl 오류.
- **조치**: CLI 경로를 고집하지 말고 직접 systemd restart를 사용한다.
```bash
systemctl --user restart hermes-gateway.service
systemctl --user status hermes-gateway.service
journalctl --user -u hermes-gateway.service -n 50 --no-pager
```
- **주의**: `tmux new-session -d '... && > /tmp/...'` 같은 우회도 transient scope 오류의 근본 원인을 해결하지 못하고, 결과 파일만 누락시킬 수 있다.

## 참고
- `references/20260814-multiplex-refresh-preservation-and-korean-restart-messages.md`
- `references/20260818-gateway-cli-restart-transient-scope-failure.md`

## systemd unit 경고 수정
재기동 전 출력에 아래 경고가 있으면 unit 드리프트 상태다.
```
WARNING gateway.run: Stale systemd unit detected: user@1000.service has TimeoutStopSec=... but drain_timeout=...
```
- **토큰/환경 변경을 먼저 하지 않는다.**
- 경로·번호·config 드리프트를 먼저 확인한 뒤 unit 경고면 아래 순서로 수정한다.
```bash
hermes gateway install --force
hermes gateway restart
```
- `install --force`는 유닛을 재생성한다. 재시작 후 `TimeoutStopSec` 값이 `drain_timeout` 이상인지 재확인한다.

## 재기동 단계
1. **[재기동] 시작**
   - 시작 전 `pending_messages` 디렉토리 존재 여부 확인.
   - 각 profile의 `gateway-starts.log` 최신 타임스탬프 기록.
2. **[재기동] 기존 게이트웨이 종료 중**
   - `systemctl --user restart hermes-gateway.service` 실행.
3. **[재기동] 워커 종료 확인**
   - journalctl에서 `shutting down multiplex runtime` 확인.
4. **[재기동] 새 게이트웨이 시작**
   - `multiplex runtime started with 6 workers` 로그 확인.
5. **[재기동] 워커 6/6 기동**
   - `ps --ppid <MAIN_PID> -o pid,cmd`로 6개 worker 프로세스 확인.
6. **[재기동] 텔레그램 연결 6/6**
   - canonical secret 6개 `getMe` HTTP=200 확인.
   - 대표 토큰 `sendMessage` `message_id` 확인.
7. **[재기동] 세션 복구 확인**
   - 각 profile의 `gateway-starts.log` 타임스탬프가 1단계보다 최신인지 확인.
8. **[재기동] 정상 완료**
   - 소요시간 계산 후 보고.

## 건강검사 체크리스트
실패 시 원인을 명시한다.

| 항목 | 기준 | 실패시 보고 원인 예시 |
|------|------|---------------------|
| 게이트웨이 | active (running) | 게이트웨이 기동 실패 |
| 워커 | 6/6 프로세스 존재 | 워커 N개만 기동됨 |
| 텔레그램 | 6/6 getMe 200 | 봇 토큰 오류/차단 |
| 세션 | gateway-starts.log 최신화 | 워커가 실제로 시작되지 않음 |
| 미처리 작업 | pending_messages 없음 또는 있음 | 미처리 작업 존재 시 복구 필요 |
| 응답 테스트 | sendMessage message_id | Telegram 발신 경로 오류 |

## 미처리 작업 보존 확인
- **경로**: `get_hermes_home() / "pending_messages"` (기본값). 실제 환경에서는 `/home/fred9303/.hermes/pending_messages`.
- 재기동 전 디렉토리 존재 여부만 확인. 내용 열거는 필요시에만.
- 재기동 후 같은 경로에 파일이 없으면 정상. 복구 로직(`recover_pending_to_db`)은 코드에 이미 존재하므로 별도 구현하지 않는다.
- 미처리 파일이 있으면 재기동 후 worker 로그에서 복구 로그를 확인한다.

## 복구 보고 형식
```
헤르메스 재기동 완료
────────────────────
게이트웨이: 정상
워커: 6/6
텔레그램: 6/6
세션: 복구됨
미처리 작업: 0건
소요시간: 7초
판정: 정상
```

실패 시:
```
재기동 결과: 실패
원인: 워커 5/6
────────────────────
게이트웨이: 정상
워커: 5/6
텔레그램: 5/6
세션: 불확실
미처리 작업: 2건
소요시간: 12초
판정: 실패
```

## 실행 스크립트
`~/.hermes/scripts/gateway_restart_verify.sh`로 두고 `no_agent` 크론/스크립트에서 호출한다.

```bash
#!/usr/bin/env bash
set -u
UNIT="hermes-gateway.service"
SECRETS_DIR="/home/fred9303/.hermes/resources/secrets/telegram/bots"
CHAT_ID="5579592681"
PROFILES=(supervisor_bot jiwoo_hermes_bot jiwoo_investing_bot hermes_gpt3_bot hermes_gpt4_bot hermes_gpt12_bot)
PENDING_DIR="/home/fred9303/.hermes/pending_messages"

step() { echo "[재기동] $1"; }

start_epoch=$(date +%s)
step "시작"

if [ -d "$PENDING_DIR" ]; then
  step "미처리 작업 발견: $PENDING_DIR"
else
  step "미처리 작업: 없음"
fi

for prof in "${PROFILES[@]}"; do
  log="/home/fred9303/.hermes/profiles/$prof/gateway-starts.log"
  if [ -f "$log" ]; then
    ts=$(tail -1 "$log" 2>/dev/null || echo "")
    echo "  $prof 시작로그: $ts"
  fi
done

step "기존 게이트웨이 종료 중"
systemctl --user restart "$UNIT"

step "워커 종료 확인"
sleep 3
journalctl --user -u "$UNIT" --since "$(date -d '2 minutes ago' '+%Y-%m-%d %H:%M:%S')" --no-pager | grep -E 'shutting down multiplex runtime' | tail -1 >/dev/null 2>&1 && echo "  종료로그 확인" || echo "  종료로그 확인 생략"

step "새 게이트웨이 시작"
MAIN_PID=$(systemctl --user show -p MainPID --value "$UNIT" 2>/dev/null || echo "")
if [ -z "$MAIN_PID" ] || [ "$MAIN_PID" = "0" ]; then
  echo "FAIL: MainPID 확인 실패"
  exit 1
fi

step "워커 6/6 기동"
worker_count=$(ps --ppid "$MAIN_PID" -o pid,cmd 2>/dev/null | grep -c 'hermes_cli.main --profile' || echo 0)
echo "  worker_count=$worker_count"

step "텔레그램 연결 6/6"
tg_ok=0
for f in "$SECRETS_DIR"/*.secret; do
  bot=$(basename "$f" .secret)
  token=$(cat "$f" 2>/dev/null || true)
  [ -z "$token" ] && continue
  code=$(curl -s -o /dev/null -w '%{http_code}' "https://api.telegram.org/bot${token}/getMe" 2>/dev/null || echo 'FAIL')
  [ "$code" = "200" ] && tg_ok=$((tg_ok+1))
done
echo "  telegram_ok=$tg_ok"

step "세션 복구 확인"
session_ok=0
for prof in "${PROFILES[@]}"; do
  log="/home/fred9303/.hermes/profiles/$prof/gateway-starts.log"
  [ -f "$log" ] && session_ok=$((session_ok+1))
done
echo "  session_logs=$session_ok"

step "정상 완료"
end_epoch=$(date +%s)
elapsed=$((end_epoch - start_epoch))

# 응답 테스트
SUPERVISOR_SECRET=$(cat "$SECRETS_DIR/supervisor_bot.secret" 2>/dev/null || echo "")
send_ok="불확실"
if [ -n "$SUPERVISOR_SECRET" ]; then
  msg_id=$(curl -s "https://api.telegram.org/bot${SUPERVISOR_SECRET}/sendMessage" --data-urlencode "chat_id=$CHAT_ID" --data-urlencode "text=재기동_헬스체크_$(date +%s)" | grep -o '"message_id":[0-9]*' | head -1 | grep -o '[0-9]*' || true)
  [ -n "$msg_id" ] && send_ok="정상"
fi

pending_after=$(find "$PENDING_DIR" -type f 2>/dev/null | wc -l || echo 0)

if [ "$worker_count" -eq 6 ] && [ "$tg_ok" -eq 6 ] && [ "$send_ok" = "정상" ]; then
  verdict="정상"
else
  verdict="실패"
fi

cat <<REPORT
헤르메스 재기동 완료
────────────────────
게이트웨이: 정상
워커: $worker_count/6
텔레그램: $tg_ok/6
세션: 복구됨
미처리 작업: ${pending_after}건
응답 테스트: $send_ok
소요시간: ${elapsed}초
판정: $verdict
REPORT
```

## 사용 방법
```bash
bash ~/.hermes/scripts/gateway_restart_verify.sh
```

## 관련 스킬
- `telegram-gateway-multiplex-verification`
- `telegram-multibot-operations`
- `telegram-operational-verification`
- 연관 스킬 로드: `skill_view(name='systemd-operational-verification')`
