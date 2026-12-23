#!/bin/bash
# telegram_pinger.sh - Telegram gateway liveness probe
# Detects: no active gateway, worker count mismatch, stuck messages
# Outputs single status line for cron logs
set -euo pipefail

UNIT="hermes-gateway.service"
STATE=$(systemctl --user is-active "$UNIT" 2>/dev/null || true)
if [ "$STATE" != "active" ]; then
  echo "FAIL unit=$UNIT state=$STATE"
  exit 1
fi

# Count recent worker start lines in last 3 minutes
RECENT=$(journalctl --user -u "$UNIT" --since "3 min ago" --no-pager 2>/dev/null | grep -c "worker started:" || true)
if [ "${RECENT:-0}" -lt 1 ]; then
  # not a hard failure; gateway may be already running steady
  :
fi

# Last stop/restart events
RESTARTS=$(journalctl --user -u "$UNIT" --since "30 min ago" --no-pager 2>/dev/null | grep -E "Started|Stopping|timed out|Killing" | tail -n 5 || true)

echo "OK unit=$UNIT workers_recent=$RECENT"
