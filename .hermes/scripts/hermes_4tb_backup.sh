#!/usr/bin/env bash
set -euo pipefail
# 2026-12-21 muse_2 (261221-75): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
# 스냅샷(cron 02:40)과 4TB daily(02:00)가 겹쳐 NAS 읽기가 경합, 4TB가 1시간 timeout으로 죽었다.
# 2026-12-21 keyring_4 (261221-75): 실행 시간 계측·30분 초과 경고·마지막 결과 기록 추가.
T0=$SECONDS
T_START=$(date '+%Y-%m-%d %H:%M:%S')
STATE_FILE="$HOME/.hermes/state/hermes_4tb_backup.last"
mkdir -p "$(dirname "$STATE_FILE")" 2>/dev/null || true

write_state() {  # write_state <rc> <total_seconds>
  printf 'started=%s\nfinished=%s\nseconds=%s\nrc=%s\n' \
    "$T_START" "$(date '+%Y-%m-%d %H:%M:%S')" "$2" "$1" > "$STATE_FILE" 2>/dev/null || true
}

stage() {  # stage <name> — 경과 초를 남긴다
  echo "[hermes_4tb_backup] elapsed=$((SECONDS-T0))s after $1"
}

LOCK_WAIT_START=$SECONDS
exec 9>"$HOME/.hermes/backup_src.lock"
# 2026-12-21 keyring_4 (261221-75): 무한 대기 대신 1800초 상한.
#   상한을 넘기면 systemd TimeoutStartSec(3600)에 잘리기 전에 스스로 exit 75(건너뜀)로 물러난다.
if ! flock -w 1800 9; then
  echo "[hermes_4tb_backup] SKIP: lock wait exceeded 1800s (다른 백업이 같은 원본을 읽는 중)" >&2
  write_state 75 $((SECONDS-T0))
  exit 75
fi
LOCK_WAIT=$((SECONDS-LOCK_WAIT_START))
if [[ $LOCK_WAIT -ge 60 ]]; then
  echo "[hermes_4tb_backup] lock wait ${LOCK_WAIT}s (다른 백업이 같은 원본을 읽는 중이었음)"
fi

DEST_ROOT="/mnt/nas_4tb/hermes_backup/daily"
DRY_FLAG=""
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_FLAG="--dry-run"
fi

if ! mountpoint -q /mnt/nas_4tb; then
  echo "[hermes_4tb_backup] ERROR: /mnt/nas_4tb is not mounted" >&2
  write_state 1 $((SECONDS-T0))
  exit 1
fi

mkdir -p "$DEST_ROOT/dashboard" "$DEST_ROOT/scripts" "$DEST_ROOT/systemd_user" "$DEST_ROOT/collab_shared"

RSYNC_OPTS=(-a --copy-links --delete --delete-excluded --no-owner --no-group)
if [[ -n "$DRY_FLAG" ]]; then
  RSYNC_OPTS+=("$DRY_FLAG" --stats)
fi


# 2026-12-21 muse_4: 끊긴 심링크 1개가 --copy-links rsync를 rc23으로 죽여
# 뒤 단계(immich 등)까지 전부 막던 문제(12/20,12/21 연속 실패) 수리.
# 로컬 원본의 끊긴 심링크는 경고+제외하고 나머지는 끝까지 복사한 뒤,
# 마지막에 exit 2로 실패를 기록한다(조용한 성공으로 숨기지 않음).
BROKEN_SYMLINKS=0
rsync() {
  local args=("$@") src="" dst="" extra=() rc=0
  dst="${args[-1]}"; src="${args[-2]}"
  if [[ "$src" == /home/* && -d "$src" ]]; then
    local link rel
    while IFS= read -r -d '' link; do
      rel="${link#"$src"}"; rel="${rel#/}"
      echo "[hermes_4tb_backup] WARN broken symlink excluded: $link" >&2
      extra+=("--exclude=/$rel")
      BROKEN_SYMLINKS=$((BROKEN_SYMLINKS+1))
    done < <(find "$src" -path '*/_archive' -prune -o -path '*/__pycache__' -prune -o -xtype l -print0 2>/dev/null)
  fi
  command rsync "${extra[@]}" "$@" || rc=$?
  if [[ $rc -eq 24 ]]; then
    echo "[hermes_4tb_backup] WARN rsync rc=24 (vanished files) treated as ok: $src" >&2
    return 0
  fi
  return $rc
}

echo "[1/4] dashboard -> $DEST_ROOT/dashboard"
rsync "${RSYNC_OPTS[@]}" \
  --exclude='_bak_archive/' \
  --exclude='*.bak*' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  --exclude='data/study_yt/' \
  --exclude='data/cover_cache/' \
  /home/fred9303/.hermes/services/runtime/dashboard/ \
  "$DEST_ROOT/dashboard/"
stage "[1/4] dashboard"

echo "[2/4] scripts -> $DEST_ROOT/scripts"
rsync "${RSYNC_OPTS[@]}" \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  --exclude='_archive/' \
  --exclude='_meta_loop_out/' \
  /home/fred9303/.hermes/scripts/ \
  "$DEST_ROOT/scripts/"
stage "[2/4] scripts"

echo "[3/4] systemd/user -> $DEST_ROOT/systemd_user"
rsync "${RSYNC_OPTS[@]}" \
  --exclude='*.bak*' \
  /home/fred9303/.config/systemd/user/ \
  "$DEST_ROOT/systemd_user/"
stage "[3/4] systemd_user"

echo "[4/4] collab_shared -> $DEST_ROOT/collab_shared"
if mountpoint -q /mnt/nas_10tb; then
  rc=0
  rsync "${RSYNC_OPTS[@]}" \
    --exclude='*.bak*' \
    --exclude='.__smb*' \
    --exclude='인우' \
    --exclude='flag' \
    /mnt/nas_10tb/hermes/04_에이전트_협업/공유/ \
    "$DEST_ROOT/collab_shared/" || rc=$?
  if [[ $rc -ne 0 && $rc -ne 24 ]]; then
    write_state "$rc" $((SECONDS-T0))
    exit $rc
  fi
else
  echo "[hermes_4tb_backup] WARN: /mnt/nas_10tb not mounted, skipped collab_shared" >&2
fi
stage "[4/4] collab_shared"


echo "[5/5] immich (DB + upload) -> $DEST_ROOT/immich"
mkdir -p "$DEST_ROOT/immich/upload"
if [[ -z "$DRY_FLAG" ]]; then
  if docker ps --format '{{.Names}}' | grep -qx immich_postgres; then
    docker exec immich_postgres pg_dumpall --clean --if-exists --username=postgres > "$DEST_ROOT/immich/immich_db.sql.tmp"       && mv -f "$DEST_ROOT/immich/immich_db.sql.tmp" "$DEST_ROOT/immich/immich_db.sql"
  fi
fi
if [[ -d /home/fred9303/immich/upload ]]; then
  rsync "${RSYNC_OPTS[@]}"     /home/fred9303/immich/upload/     "$DEST_ROOT/immich/upload/"
fi
stage "[5/5] immich"

TOTAL=$((SECONDS-T0))
# 2026-12-21 keyring_4: 예전에는 1시간을 넘겨도 조용했다. 30분 초과는 경고로 남긴다.
if [[ $TOTAL -ge 1800 ]]; then
  echo "[hermes_4tb_backup] WARN slow run: ${TOTAL}s (>=1800s) — NAS 읽기 경합 또는 대량 변경 의심" >&2
fi

if [[ $BROKEN_SYMLINKS -gt 0 ]]; then
  echo "[hermes_4tb_backup] FAIL broken symlinks excluded: $BROKEN_SYMLINKS (backup copied, fix links)" >&2
  echo "[hermes_4tb_backup] total ${TOTAL}s" >&2
  write_state 2 "$TOTAL"
  exit 2
fi
echo "[hermes_4tb_backup] total ${TOTAL}s (lock wait ${LOCK_WAIT}s)"
write_state 0 "$TOTAL"
echo "[hermes_4tb_backup] OK $(date '+%Y-%m-%d %H:%M:%S')"
