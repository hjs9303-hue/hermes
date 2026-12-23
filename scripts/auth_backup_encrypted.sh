#!/bin/bash
# 인증 폴더 암호화 백업 (2026-12-21 muse_4, 지우님 승인)
# 기본안 B: 기존 오프사이트 restic 암호(지우님 외부 사본 보유)로 NAS 인증 전용 저장소 운영.
# 암호 파일 자체는 저장소에 넣지 않는다. 비밀값은 로그에 남기지 않는다.
set -u
export RESTIC_PASSWORD_FILE=/home/fred9303/.hermes/config/restic_offsite_password
REPO="/mnt/nas_10tb/hermes/99_시스템_운영_백업/인증_암호화_restic"
LOG=/home/fred9303/.hermes/logs/auth_backup_encrypted.log
mkdir -p "$(dirname "$LOG")"
log(){ echo "$(date '+%F %T') $1" | tee -a "$LOG"; }
if [ ! -r "$RESTIC_PASSWORD_FILE" ]; then log "AUTH_ENCRYPTED_FAIL password_file_missing"; exit 1; fi
if ! mountpoint -q /mnt/nas_10tb; then log "AUTH_ENCRYPTED_FAIL nas_not_mounted"; exit 1; fi
mkdir -p "$REPO"
if ! restic -r "$REPO" cat config --no-lock >/dev/null 2>&1; then
  log "repo init"
  restic -r "$REPO" init >>"$LOG" 2>&1 || { log "AUTH_ENCRYPTED_FAIL init"; exit 1; }
fi
PATHS=()
for p in /home/fred9303/.ssh /home/fred9303/.gnupg /home/fred9303/.hermes/config \
         /home/fred9303/.hermes/auth.json /home/fred9303/.hermes/bridge_keys \
         /home/fred9303/.hermes/runtime/config /home/fred9303/.config/rclone; do
  [ -e "$p" ] && PATHS+=("$p")
done
if restic -r "$REPO" backup --tag auth-encrypted \
     --exclude /home/fred9303/.hermes/config/restic_offsite_password \
     --exclude '/home/fred9303/.hermes/config/backups' \
     "${PATHS[@]}" >>"$LOG" 2>&1; then
  SNAP=$(restic -r "$REPO" snapshots --tag auth-encrypted --latest 1 --compact 2>/dev/null | awk 'NR>2 && $1 ~ /^[0-9a-f]+$/ {print $1}' | tail -1)
  log "AUTH_ENCRYPTED_OK snapshot=${SNAP:-unknown} paths=${#PATHS[@]}"
  # 보관: 최근 14개 스냅샷 유지 (삭제는 restic forget --prune, 아카이브 원칙상 개수 상한만)
  restic -r "$REPO" forget --tag auth-encrypted --keep-last 14 --prune >>"$LOG" 2>&1 \
    || log "AUTH_ENCRYPTED_WARN forget_failed"
  exit 0
else
  log "AUTH_ENCRYPTED_FAIL backup_rc=$?"
  exit 1
fi
