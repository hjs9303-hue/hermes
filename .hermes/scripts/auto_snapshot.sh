#!/bin/bash
# auto_snapshot.sh
# 용도: cron/타이머로 자동 실행되는 정기 스냅샷
# 변경이 예상되기 전에 항상 최신 L0 백업을 유지
# cron: 매일 02:00 (백업 저널리즘 + 변경 직전 자동 백업)

set -uo pipefail

SNAPSHOT_DIR="${HERMES_BACKUP_DIR:-$HOME/.hermes/backups/staging}"
KEEP_COUNT="${HERMES_BACKUP_KEEP:-7}"  # 최근 7개만 유지
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
SNAP_NAME="auto_${TIMESTAMP}"
SNAP_TAR="$SNAPSHOT_DIR/${SNAP_NAME}.tar.gz"
SNAP_SHA="$SNAPSHOT_DIR/${SNAP_NAME}.tar.gz.sha256"
INDEX="$SNAPSHOT_DIR/auto_backup_index.txt"
MANIFEST="$SNAPSHOT_DIR/auto_backup_manifest.jsonl"

mkdir -p "$SNAPSHOT_DIR"

# 기존 오래된 스냅샷 정리
BACKUP_COUNT=$(find "$SNAPSHOT_DIR" -name "auto_*.tar.gz" | wc -l)
if [ "$BACKUP_COUNT" -ge "$KEEP_COUNT" ]; then
  REMOVE_COUNT=$((BACKUP_COUNT - KEEP_COUNT + 1))
  find "$SNAPSHOT_DIR" -name "auto_*.tar.gz" -type f -printf '%T@ %p\n' | \
    sort -n | head -n "$REMOVE_COUNT" | cut -d' ' -f2- | while read -r old; do
      rm -f "$old" "${old}.sha256"
      echo "[$(date '+%Y-%m-%d %H:%M:%S')] ROTATED_OUT $(basename "$old")" >> "$MANIFEST"
    done
fi

# 스냅샷 생성
echo "[$(date '+%Y-%m-%d %H:%M:%S')] AUTO_SNAPSHOT_START name=$SNAP_NAME" >> "$MANIFEST"

if ! tar czf "$SNAP_TAR" \
  -C "$HOME" \
  .hermes \
  --exclude='.hermes/logs/*' \
  --exclude='.hermes/backups/*' \
  --exclude='.hermes/state/*' \
  --exclude='.hermes/cache/*' \
  --exclude='.hermes/tmp/*' \
  --exclude='.hermes/_reports/*' \
  --exclude='.hermes/_meta_loop_out/*' \
  2>/dev/null; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] AUTO_SNAPSHOT_FAILED" >> "$MANIFEST"
  exit 1
fi

sha256sum "$SNAP_TAR" > "$SNAP_SHA"
SHA_VAL=$(cut -d' ' -f1 "$SNAP_SHA")
SIZE=$(du -h "$SNAP_TAR" | cut -f1)

echo "[$(date '+%Y-%m-%d %H:%M:%S')] AUTO_SNAPSHOT_OK name=$SNAP_NAME sha=$SHA_VAL size=$SIZE" >> "$MANIFEST"
echo "$SNAP_NAME|$SHA_VAL|$SIZE|$(date '+%Y-%m-%d %H:%M:%S')" >> "$INDEX"

# 최신 자동 롤링 링크 갱신
ln -sf "$SNAP_TAR" "$SNAPSHOT_DIR/latest_auto.tar.gz"
ln -sf "$SNAP_SHA" "$SNAPSHOT_DIR/latest_auto.tar.gz.sha256"

echo "AUTO_BACKUP_OK name=$SNAP_NAME sha=$SHA_VAL size=$SIZE"
