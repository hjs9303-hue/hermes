#!/usr/bin/env bash
set -uo pipefail

# telegram_409_verify.sh
# Verify Telegram 409 recovery: ESTAB sockets, webhook, 409 log absence, and inbound log.
# Returns 0 only when real inbound evidence is observed.
# This does not restart anything.

WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mapfile -t PROFILES < <(
  PYTHONPATH="$WORKSPACE_DIR" python3 -c 'from scripts.gateway_topology import MULTIPLEX_PROFILES; print("\n".join(MULTIPLEX_PROFILES))'
)
SECRETS_DIR="${WORKSPACE_DIR}/resources/secrets/telegram/bots"
LOG_DIR="${WORKSPACE_DIR}/runtime/logs"
FAIL=0

echo "[telegram_409_verify] checking Telegram ESTAB sockets via ss"
count=$(ss -tnp 2>/dev/null | grep -c '149.154.166.110:443' || true)
echo "[telegram_409_verify] ESTAB count=${count}"

echo "[telegram_409_verify] checking getWebhookInfo + getUpdates per bot"
for profile in "${PROFILES[@]}"; do
  token_file="${SECRETS_DIR}/${profile}.secret"
  if [ ! -f "${token_file}" ]; then
    echo "[telegram_409_verify] SKIP ${profile}: secret missing"
    continue
  fi
  token=$(tr -d '\n' < "${token_file}")
  webhook=$(curl -s "https://api.telegram.org/bot${token}/getWebhookInfo" || true)
  echo "[telegram_409_verify] ${profile} webhook=${webhook}"
  updates=$(curl -s "https://api.telegram.org/bot${token}/getUpdates?timeout=0&limit=1" || true)
  echo "[telegram_409_verify] ${profile} updates=${updates}"
  if echo "${updates}" | grep -q '"error_code":409'; then
    echo "[telegram_409_verify] FAIL ${profile}: 409 still present"
    FAIL=1
  fi
done

echo "[telegram_409_verify] checking worker_stderr for 409 / inbound"
inbound_found=0
for profile in "${PROFILES[@]}"; do
  log="${LOG_DIR}/${profile}/worker_stderr.log"
  if [ ! -f "${log}" ]; then
    continue
  fi
  if grep -q 'Telegram polling conflict' "${log}"; then
    echo "[telegram_409_verify] FAIL ${profile}: 409 log still present"
    FAIL=1
  fi
  if grep -q 'inbound message:' "${log}"; then
    echo "[telegram_409_verify] PASS ${profile}: inbound message log present"
    inbound_found=1
  fi
done

if [ "${inbound_found}" -eq 0 ]; then
  echo "[telegram_409_verify] FAIL: no inbound message log found. send a Telegram message and rerun."
  FAIL=1
fi

if [ "${FAIL}" -ne 0 ]; then
  echo "[telegram_409_verify] RESULT=FAIL"
  exit 1
fi

echo "[telegram_409_verify] RESULT=PASS"
exit 0
