#!/bin/bash
# 261220 muse_4 / 261221 갈래C 수리: 핵심 데이터 암호화 오프사이트 백업 (restic -> 구글 드라이브)
# 수리: 동시 실행 잠금, --retry-lock, 저장소 없을 때만 init, forget 실패를 성공으로 위장 금지
set -uo pipefail
export RESTIC_REPOSITORY="rclone:jiwoo:"
export RESTIC_PASSWORD_FILE=/home/fred9303/.hermes/config/restic_offsite_password
LOG=/home/fred9303/.hermes/logs/offsite_backup.log
exec 9>"$HOME/.hermes/offsite_backup.lock"
if ! flock -n 9; then echo "$(date -Is) SKIP already running" >> "$LOG"; exit 75; fi
# 2026-12-21 muse_2 (261221-555): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
exec 8>"$HOME/.hermes/backup_src.lock"
if ! flock -w 1800 8; then echo "$(date -Is) SKIP lock wait exceeded 1800s (다른 백업이 같은 원본을 읽는 중)" >> "$LOG"; exit 75; fi
if [ ! -f "$RESTIC_PASSWORD_FILE" ]; then
  echo "$(date -Is) FAIL password file missing (자동 생성 금지: 기존 저장소와 불일치 위험)" >> "$LOG"; exit 1
fi
if ! restic cat config --no-lock >/dev/null 2>&1; then
  echo "$(date -Is) repo config not found, init 시도" >> "$LOG"
  restic init >> "$LOG" 2>&1 || { echo "$(date -Is) FAIL init" >> "$LOG"; exit 1; }
fi
restic backup --retry-lock 10m --tag weekly \
  --exclude '/home/fred9303/.hermes/config/restic_offsite_password' \
  --exclude '**/dist' --exclude '**/backups' --exclude '**/__pycache__' \
  --exclude '**/restic_repo' \
  /home/fred9303/.hermes/local_queue \
  /home/fred9303/.hermes/state \
  /home/fred9303/.hermes/scripts \
  /home/fred9303/.hermes/config \
  /home/fred9303/.hermes/services/runtime/dashboard/music_src \
  /home/fred9303/.hermes/services/runtime/dashboard/index_src \
  /home/fred9303/.hermes/services/actual/data \
  /home/fred9303/.hermes/services/beszel/beszel_data \
  /home/fred9303/.hermes/services/changedetection/datastore \
  /home/fred9303/.hermes/services/yuvomi/data \
  /home/fred9303/.hermes/services/yuvomi/backups \
  /home/fred9303/.hermes/services/navidrome/data \
  /home/fred9303/.hermes/services/opengym/data \
  /home/fred9303/.hermes/*.md \
  /mnt/nas_10tb/hermes/04_에이전트_협업/공유 \
  >> "$LOG" 2>&1
RC=$?
if [ "$RC" -ne 0 ] && [ "$RC" -ne 3 ]; then
  echo "$(date -Is) FAIL backup rc=$RC" >> "$LOG"; exit "$RC"
fi
echo "$(date -Is) snapshot ok rc=$RC" >> "$LOG"
if restic forget --retry-lock 10m --keep-weekly 4 --keep-monthly 3 --prune >> "$LOG" 2>&1; then
  echo "$(date -Is) offsite ok" >> "$LOG"
else
  echo "$(date -Is) FAIL forget/prune rc=$? (스냅샷은 있으나 정리 실패)" >> "$LOG"; exit 1
fi
