#!/usr/bin/env bash
set -euo pipefail

# telegram_409_recovery.sh
# Telegram 409 polling conflict recovery automation.
# full stop -> wait -> gateway first -> bot-worker later -> verify.
# This script does NOT restart in 409 loop. It follows the skill:
# ops/telegram-polling-conflict-recovery

WAIT_SECONDS="${1:-600}"  # default 10 minutes for repeated 409

echo "[telegram_409_recovery] stopping gateway + bot-worker + dailybrief-worker"
systemctl --user stop hermes-gateway.service || true
systemctl --user stop bot-worker.service || true
systemctl --user stop hermes-dailybrief-worker.service || true

echo "[telegram_409_recovery] full stop done. waiting ${WAIT_SECONDS}s for server-side stale session expiry"
sleep "${WAIT_SECONDS}"

echo "[telegram_409_recovery] starting gateway first"
systemctl --user start hermes-gateway.service

echo "[telegram_409_recovery] waiting for gateway ready + Telegram ESTAB sockets"
for i in $(seq 1 60); do
  count=$(ss -tnp 2>/dev/null | grep -c '149.154.166.110:443' || true)
  if [ "${count}" -ge 12 ]; then
    echo "[telegram_409_recovery] ESTAB sockets ready: ${count}"
    break
  fi
  sleep 2
done

if [ "${count}" -lt 12 ]; then
  echo "[telegram_409_recovery] WARN: ESTAB sockets only ${count}, expected 12. continuing anyway."
fi

echo "[telegram_409_recovery] starting bot-worker"
systemctl --user start bot-worker.service

echo "[telegram_409_recovery] recovery sequence complete."
echo "[telegram_409_recovery] next: run telegram_409_verify.sh and send a real Telegram message."
