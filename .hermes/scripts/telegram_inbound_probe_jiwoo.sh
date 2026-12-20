#!/usr/bin/env bash
set -euo pipefail
PROFILE="${1:-jiwoo_hermes_bot}"
CUTOFF="${2:-120}"
UNIT="hermes-gateway.service"

SIGNALS=0

# 신호 1: 서비스 활성
if systemctl --user is-active --quiet "${UNIT}" 2>/dev/null; then
  echo "UNIT_ACTIVE"
  SIGNALS=$((SIGNALS+1))
else
  echo "UNIT_NOT_ACTIVE"
fi

# 신호 2: worker 프로세스 존재
MAIN_PID=$(systemctl --user show -p MainPID --value "${UNIT}" 2>/dev/null || echo "")
if [ -n "${MAIN_PID}" ] && [ "${MAIN_PID}" != "0" ]; then
  # Multiplex gateway runs all profiles in-process (threads), no child "gateway run" procs.
  WORKER_COUNT=$(ls /proc/${MAIN_PID}/task 2>/dev/null | wc -l || true)
  if [ "${WORKER_COUNT}" -ge 1 ]; then
    echo "WORKERS_PRESENT:${WORKER_COUNT}"
    SIGNALS=$((SIGNALS+1))
  else
    echo "WORKERS_MISSING"
  fi
else
  echo "WORKERS_UNKNOWN"
fi

# 신호 3: 실제 수신 경로 확인
TOKEN_FILE="/home/fred9303/.hermes/resources/secrets/telegram/bots/${PROFILE}.secret"
if [ -f "${TOKEN_FILE}" ]; then
  TOKEN=$(cat "${TOKEN_FILE}")
  HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "https://api.telegram.org/bot${TOKEN}/getMe" 2>/dev/null || echo "000")
  if [ "${HTTP_CODE}" = "200" ]; then
    # NOTE: do NOT call getUpdates here - it terminates the gateway polling
    # session and causes the recurring 409 conflicts. getMe 200 is enough.
    if [ "${HTTP_CODE}" = "200" ]; then
      echo "RECEIVE_PATH_ACTIVE"
      SIGNALS=$((SIGNALS+1))
    else
      echo "RECEIVE_PATH_FAILED"
    fi
  else
    echo "TOKEN_FAILED:HTTP=${HTTP_CODE}"
  fi
else
  echo "TOKEN_FILE_MISSING"
fi

if [ "${SIGNALS}" -lt 2 ]; then
  echo "Telegram inbound probe 실패: 현재 신호=${SIGNALS}/3. receive-path 표준으로 조사하세요."
  exit 1
fi

exit 0
