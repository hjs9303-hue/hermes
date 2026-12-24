#!/bin/bash
# restic 정기 백업 — NAS 핵심 사본을 N100 NVMe(~/restic-repo)에 이중 보관
# (261212-177 / 261213-61 / 261212-219: 지우님 2026-12-14 결정 반영 — 매일 7일·주간 4주·월간 3개월)
# 인우/ 폴더, flag, 비밀 파일(.env, auth.json, *.key)은 백업 대상에서 제외한다.
set -uo pipefail
export RESTIC_REPOSITORY="${RESTIC_REPOSITORY:-$HOME/restic-repo}"
export RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.restic-password}"
SOURCES=(
  "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
  "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습기록_백업"
  "/mnt/nas_10tb/hermes/02_투자_자산/리서치"
  "/mnt/nas_10tb/hermes/02_투자_자산/브리프"
  "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치"
  "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료"
)
LOG="$HOME/.hermes/logs/restic_backup_share.log"
MAX_LOAD="${MAX_LOAD:-12.0}"  # 261221 갈래C: 6.0은 상시 초과로 영구 건너뜀

log() { printf '%s %s\n' "$(date '+%F %T%z')" "$*" >> "$LOG"; }

# 2026-12-21 muse_2 (261221-555): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
exec 9>"$HOME/.hermes/backup_src.lock"
if ! flock -w 1800 9; then
  log "SKIP: lock wait exceeded 1800s (다른 백업이 같은 원본을 읽는 중, 성공 아님, exit 75)"; exit 75
fi

if ! mountpoint -q /mnt/nas_10tb; then
  log "SKIP: /mnt/nas_10tb not mounted (성공 아님, exit 75)"; exit 75
fi

VALID_SOURCES=()
for s in "${SOURCES[@]}"; do
  if [ -d "$s" ]; then
    VALID_SOURCES+=("$s")
  else
    log "WARN: source missing $s"
  fi
done
if [ ${#VALID_SOURCES[@]} -eq 0 ]; then
  log "SKIP: no valid sources (성공 아님, exit 75)"; exit 75
fi

LOAD1=$(cut -d' ' -f2 /proc/loadavg)  # 261224 GATEFIX: load5
if awk -v l="$LOAD1" -v m="$MAX_LOAD" 'BEGIN{exit !(l>m)}'; then
  log "SKIP: load5 ${LOAD1} > ${MAX_LOAD} (성공 아님, exit 75)"; exit 75
fi

log "START backup sources=${#VALID_SOURCES[@]} load=$LOAD1"
restic backup "${VALID_SOURCES[@]}" \
  --exclude='인우' --exclude='flag' \
  --exclude='.env' --exclude='auth.json' --exclude='*.key' \
  --exclude='.__smb*' --exclude='.DS_Store' --exclude='._*' --exclude='~$*' \
  --tag scheduled-261213-61 --tag n100-offnas-261212-219 --host n100 \
  --one-file-system --quiet >> "$LOG" 2>&1
rc=$?

# restic: 0=성공, 3=일부 파일 못 읽음(스냅샷은 생성됨), 그 외=실패
case "$rc" in
  0) log "BACKUP OK" ;;
  3) log "BACKUP OK(with unreadable-file warning, rc=3)" ;;
  *) log "BACKUP FAIL rc=$rc"; exit "$rc" ;;
esac

if restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 3 --prune --quiet >> "$LOG" 2>&1; then
  log "FORGET/PRUNE OK"
else
  log "FORGET/PRUNE FAIL rc=$?"; exit 1
fi
log "DONE"
