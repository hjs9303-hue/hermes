#!/bin/bash
# memory_watchdog.sh - memory usage watchdog
set -euo pipefail
THRESHOLD=${MEMORY_THRESHOLD:-90}
USAGE=$(free | awk '/Mem:/ {printf "%.0f", $3/$2*100}')
if [ "$USAGE" -ge "$THRESHOLD" ]; then
  echo "[ALERT] Memory usage ${USAGE}% >= ${THRESHOLD}%"
  exit 1
else
  echo "[OK] Memory usage ${USAGE}%"
  exit 0
fi
