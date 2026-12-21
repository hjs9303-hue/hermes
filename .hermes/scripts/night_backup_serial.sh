#!/usr/bin/env bash
set -euo pipefail
if [ "${NIGHT_BACKUP_SERIAL:-1}" = "0" ]; then
  echo "NIGHT_BACKUP_SERIAL=0 disabled"; exit 0
fi
exec 9>/tmp/hermes_nas_io.flock
flock -w 3600 9
exec nice -n 19 ionice -c 3 "$@"
# 261221-N100-NIGHT-NVME: flock -n + timeout 1500s + rsync --bwlimit=30000 지원 헬퍼
run_serial_rsync() {
  flock -n /tmp/hermes_night_backup.flock timeout 1500s rsync -a --bwlimit=30000 "$@"
}
