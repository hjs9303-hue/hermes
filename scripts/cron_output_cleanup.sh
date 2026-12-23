#!/usr/bin/env bash
# cron_output_cleanup.sh — 7일 경과 크론 출력 삭제
set -euo pipefail
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
OUT_DIR="$HERMES_HOME/runtime/cron/output"
[ -d "$OUT_DIR" ] || exit 0
find "$OUT_DIR" -type f -mtime +7 -delete 2>/dev/null || true
exit 0
