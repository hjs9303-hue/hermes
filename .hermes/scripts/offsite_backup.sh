#!/bin/bash
# 261220 muse_4: 핵심 데이터 암호화 오프사이트 백업 (restic -> 구글 드라이브)
set -euo pipefail
export RESTIC_REPOSITORY="rclone:jiwoo:"
export RESTIC_PASSWORD_FILE=/home/fred9303/.hermes/config/restic_offsite_password
LOG=/home/fred9303/.hermes/logs/offsite_backup.log
if [ ! -f "$RESTIC_PASSWORD_FILE" ]; then
  mkdir -p "$(dirname "$RESTIC_PASSWORD_FILE")"
  openssl rand -base64 32 > "$RESTIC_PASSWORD_FILE"
  chmod 600 "$RESTIC_PASSWORD_FILE"
  echo "$(date -Is) password created" >> "$LOG"
fi
restic snapshots --no-lock >/dev/null 2>&1 || restic init >> "$LOG" 2>&1
restic backup --tag weekly \
  --exclude '/home/fred9303/.hermes/config/restic_offsite_password' \
  --exclude '**/dist' --exclude '**/backups' --exclude '**/__pycache__' \
  /home/fred9303/.hermes/local_queue \
  /home/fred9303/.hermes/state \
  /home/fred9303/.hermes/scripts \
  /home/fred9303/.hermes/config \
  /home/fred9303/.hermes/services/runtime/dashboard/music_src \
  /home/fred9303/.hermes/services/runtime/dashboard/index_src \
  /home/fred9303/.hermes/*.md \
  /mnt/nas_10tb/hermes/04_에이전트_협업/공유 \
  >> "$LOG" 2>&1
restic forget --keep-weekly 4 --keep-monthly 3 --prune >> "$LOG" 2>&1
echo "$(date -Is) offsite ok" >> "$LOG"
