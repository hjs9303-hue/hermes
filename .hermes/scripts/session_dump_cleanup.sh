#!/usr/bin/env bash
# session_dump_cleanup.sh — 14일 경과 세션 덤프 압축/삭제
set -euo pipefail
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
DUMP_DIR="$HERMES_HOME/runtime/sessions/dumps"
[ -d "$DUMP_DIR" ] || exit 0
find "$DUMP_DIR" -type f -name 'request_dump_*.json' -mtime +14 -delete 2>/dev/null || true
exit 0
