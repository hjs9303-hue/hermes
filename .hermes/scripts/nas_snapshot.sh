#!/bin/bash
# 261220 muse_4: ext4 NAS용 하드링크 스냅샷 (공유 폴더, 14일 보관)
set -uo pipefail
SRC=/mnt/nas_10tb/hermes/04_에이전트_협업/공유
BASE=/mnt/nas_10tb/hermes/99_시스템_운영_백업/공유_스냅샷
LOG=/home/fred9303/.hermes/logs/nas_snapshot.log
TODAY=$(date +%F)
mkdir -p "$BASE"
mountpoint -q /mnt/nas_10tb || { echo "$(date -Is) SKIP nas" >> "$LOG"; exit 0; }
[ -d "$BASE/$TODAY" ] && { echo "$(date -Is) skip exists $TODAY" >> "$LOG"; exit 0; }
LAST=$(ls -d "$BASE"/20* 2>/dev/null | sort | tail -1)
if [ -n "$LAST" ]; then LINK="--link-dest=$LAST"; else LINK=""; fi
nice -n 15 rsync -a $LINK --exclude='.__smb*' --exclude='._*' --exclude='@eaDir/' \
  --no-owner --no-group --timeout=120 "$SRC/" "$BASE/$TODAY/" >> "$LOG" 2>&1
RC=$?
chmod -R a-w "$BASE/$TODAY" 2>/dev/null
find "$BASE" -maxdepth 1 -type d -name '20*' -mtime +14 | while read -r d; do
  chmod -R u+w "$d" 2>/dev/null; rm -rf "$d"
done
echo "$(date -Is) snapshot $TODAY rc=$RC" >> "$LOG"
exit $RC
