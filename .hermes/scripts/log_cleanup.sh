#!/usr/bin/env bash
# log_cleanup.sh — 30일 경과 로그 자동 삭제
set -euo pipefail
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
LOG_DIR="$HERMES_HOME/logs"
find "$LOG_DIR" -type f -mtime +30 -delete 2>/dev/null || true
find "$LOG_DIR" -type d -empty -delete 2>/dev/null || true
exit 0
