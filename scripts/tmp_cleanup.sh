#!/usr/bin/env bash
# tmp_cleanup.sh — 3일 경과 /tmp hermes 임시파일 삭제
set -euo pipefail
find /tmp -maxdepth 1 -type f \( -name 'hermes_*' -o -name 'dispatcher_*' -o -name 'hermes_dispatcher.lock' \) -mtime +3 -delete 2>/dev/null || true
exit 0
