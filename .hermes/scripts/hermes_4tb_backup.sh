#!/usr/bin/env bash
set -euo pipefail

DEST_ROOT="/mnt/nas_4tb/hermes_backup/daily"
DRY_FLAG=""
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_FLAG="--dry-run"
fi

if ! mountpoint -q /mnt/nas_4tb; then
  echo "[hermes_4tb_backup] ERROR: /mnt/nas_4tb is not mounted" >&2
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

echo "[2/4] scripts -> $DEST_ROOT/scripts"
rsync "${RSYNC_OPTS[@]}" \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  --exclude='_archive/' \
  --exclude='_meta_loop_out/' \
  /home/fred9303/.hermes/scripts/ \
  "$DEST_ROOT/scripts/"

echo "[3/4] systemd/user -> $DEST_ROOT/systemd_user"
rsync "${RSYNC_OPTS[@]}" \
  --exclude='*.bak*' \
  /home/fred9303/.config/systemd/user/ \
  "$DEST_ROOT/systemd_user/"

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
    exit $rc
  fi
else
  echo "[hermes_4tb_backup] WARN: /mnt/nas_10tb not mounted, skipped collab_shared" >&2
fi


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

if [[ $BROKEN_SYMLINKS -gt 0 ]]; then
  echo "[hermes_4tb_backup] FAIL broken symlinks excluded: $BROKEN_SYMLINKS (backup copied, fix links)" >&2
  exit 2
fi
echo "[hermes_4tb_backup] OK $(date '+%Y-%m-%d %H:%M:%S')"

