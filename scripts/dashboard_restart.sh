#!/usr/bin/env bash
# 대시보드 재시작을 '고친 뒤 한 번'으로 모으는 헬퍼 (261213 제안 승인 · 261214-13 수리)
# 쓰는 법:  ~/.hermes/scripts/dashboard_restart.sh
#   - 120초 안에 이미 재시작했으면 '건너뛰지' 않고 **미뤄서 한 번 더** 한다(마지막 수정이 반영되게).
#   - 정각·30분 배치(±90초)에는 검사가 끝날 때까지 기다렸다 재시작
#   - 재시작 뒤 8082 응답을 확인하고 결과를 한 줄로 출력
#
# 2026-12-14 (티켓 261214-13) 수리 내역
#   증상: 12-14 10:07~11:13 사이 20분 동안 재시작 17회, 그중 10:09·10:10·10:37 두 번씩 겹침.
#   원인: 예전 스크립트는 120초 안 재호출이면 "건너뜀" 하고 끝났다.
#         → 고친 뒤 곧바로 또 고치면 **두 번째 수정이 라이브에 안 올라간 채** 남았다.
#   고침: 요청 시각을 남기고, 조용해질 때까지 기다렸다가 **딱 한 번** 재시작한다(trailing debounce).
set -uo pipefail
SVC=${SVC:-hermes-dashboard-web.service}
SERVER_PY=${SERVER_PY:-/home/fred9303/.hermes/services/runtime/dashboard/server.py}
UNLOCK_STAMP=${UNLOCK_STAMP:-/tmp/.server_py_unlocked_since}
STAMP=/tmp/.dashboard_last_restart      # 마지막 재시작 시각
REQ=/tmp/.dashboard_restart_req         # 마지막 재시작 요청 시각
META=/tmp/.dashboard_restart_meta       # 지연 재시작 시 호출자·사유 보존
LOCK=/tmp/.dashboard_restart_trail.lock # 미뤄 둔 재시작이 중복으로 뜨지 않게
LOG=~/.hermes/scripts/dashboard_restart.log
if [ "${1:-}" = "--trail" ]; then
  if [ -f "$META" ]; then
    # shellcheck disable=SC1090
    . "$META" 2>/dev/null || true
  fi
  RESTART_REASON="${RESTART_REASON:-지연반영}"
  WHO="${RESTART_WHO:-$(id -un)}"
else
  RESTART_REASON="${RESTART_REASON:-${1:-수동}}"   # 261215-53: 누가·무엇 때문에
  WHO="${RESTART_WHO:-$(id -un)}"
fi
WINDOW=300   # 5분 쿨다운 (261215-53)
QUIET=15   # 마지막 요청 뒤 이만큼 조용하면 '수정이 끝났다'로 본다
SELF=$(readlink -f "$0")

relock_server_py() {
  # 261215-53 (문제패턴 합침): 수정 종료 후 재시작 창구에서 server.py 444 자동 재잠금
  [ -f "$SERVER_PY" ] || return 0
  local mode
  mode=$(stat -c '%a' "$SERVER_PY" 2>/dev/null || echo "")
  if [ -n "$mode" ] && [ "$mode" != "444" ]; then
    if chmod 444 "$SERVER_PY" 2>/dev/null; then
      echo "server.py 자동 재잠금 완료 (${mode} -> 444)"
      rm -f "$UNLOCK_STAMP" 2>/dev/null || true
      echo "relock=${mode}->444"
      return 0
    else
      echo "relock=FAIL(${mode})"
      return 1
    fi
  fi
  rm -f "$UNLOCK_STAMP" 2>/dev/null || true
  echo "relock=already444"
  return 0
}

do_restart() {
  local relock_tag
  relock_tag=$(relock_server_py | tail -n 1)
  systemctl --user restart "$SVC"
  date +%s > "$STAMP"
  local code=000 i
  for i in $(seq 1 15); do
    code=$(curl -s -o /dev/null -w "%{http_code}" -m 2 http://127.0.0.1:8082/ 2>/dev/null || echo 000)
    if [ "$code" = "200" ]; then
      echo "재시작 완료 · 대시보드 정상(200) · $relock_tag"
      echo "$(date '+%F %T') ok who=$WHO why=$RESTART_REASON $relock_tag" >> "$LOG"
      return 0
    fi
    sleep 1
  done
  echo "재시작했지만 응답이 이상함 (마지막 코드 $code) — 로그를 확인하세요"
  echo "$(date '+%F %T') FAIL $code who=$WHO why=$RESTART_REASON $relock_tag" >> "$LOG"
  return 1
}

# 뒷단: 조용해질 때까지 기다렸다 한 번만 재시작
trailing() {
  exec 9>"$LOCK"
  if ! flock -n 9; then
    echo "미뤄 둔 재시작이 이미 대기 중 — 그쪽이 처리합니다"
    return 0
  fi
  local last_req cur last_restart
  while :; do
    last_req=$(cat "$REQ" 2>/dev/null || echo 0)
    cur=$(date +%s)
    last_restart=$(cat "$STAMP" 2>/dev/null || echo 0)
    if [ $((cur - last_req)) -ge "$QUIET" ] && [ $((cur - last_restart)) -ge "$WINDOW" ]; then
      do_restart
      return $?
    fi
    sleep 5
  done
}

if [ "${1:-}" = "--trail" ]; then
  trailing
  exit $?
fi

now=$(date +%s)
date +%s > "$REQ"
printf 'RESTART_WHO=%q\nRESTART_REASON=%q\n' "$WHO" "$RESTART_REASON" > "$META" 2>/dev/null || true
relock_server_py >/dev/null 2>&1 || true

# 정각·30분 배치 회피: 분이 58~59 또는 28~29, 초가 30 이상이면 잠깐 대기
m=$(date +%M); s=$(date +%S)
if { [ "$m" = "59" ] || [ "$m" = "29" ]; } && [ "$s" -ge 30 ]; then
  wait=$((62 - 10#$s))
  echo "정각 배치 검사 회피: ${wait}초 대기"
  sleep "$wait"
fi

if [ -f "$STAMP" ]; then
  last=$(cat "$STAMP" 2>/dev/null || echo 0)
  if [ $((now - last)) -lt "$WINDOW" ]; then
    echo "미룸: $((now-last))초 전에 재시작함 — 조용해지면 한 번 더 재시작합니다(마지막 수정 반영)"
    setsid nohup bash "$SELF" --trail >>/tmp/.dashboard_trail.out 2>&1 &
    exit 0
  fi
fi

do_restart
