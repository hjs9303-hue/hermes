#!/bin/bash
# 261220 muse_4: 오프사이트 저장소 무결성 + 표본 복구 시험 (월 1회)
set -uo pipefail
export RESTIC_REPOSITORY="rclone:jiwoo:"
export RESTIC_PASSWORD_FILE=/home/fred9303/.hermes/config/restic_offsite_password
LOG=/home/fred9303/.hermes/logs/offsite_restore_test.log
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
if restic check --read-data-subset=5% >> "$LOG" 2>&1 && \
   restic restore latest --target "$TMP" --include '/home/fred9303/.hermes/state' >> "$LOG" 2>&1 && \
   [ -n "$(find "$TMP" -type f | head -1)" ]; then
  echo "$(date -Is) restore test ok" >> "$LOG"
else
  echo "$(date -Is) restore test FAIL" >> "$LOG"
  python3 /home/fred9303/.hermes/scripts/team_bus.py send '#긴급비상' '[백업 점검] 오프사이트 복구 시험 실패' --from muse_4 >/dev/null 2>&1
  exit 1
fi
