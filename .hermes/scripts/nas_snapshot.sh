#!/bin/bash
# 261220 muse_4: ext4 NAS용 하드링크 스냅샷 (공유 폴더, 14일 보관)
set -uo pipefail
# 2026-12-21 muse_2 (261221-75): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
# 스냅샷(cron 02:40)과 4TB daily(02:00)가 겹쳐 NAS 읽기가 경합, 4TB가 1시간 timeout으로 죽었다.
exec 9>"$HOME/.hermes/backup_src.lock"
flock 9
SRC=/mnt/nas_10tb/hermes/04_에이전트_협업/공유
BASE=/mnt/nas_10tb/hermes/99_시스템_운영_백업/공유_스냅샷
LOG=/home/fred9303/.hermes/logs/nas_snapshot.log
TODAY=$(date +%F)
mkdir -p "$BASE"
mountpoint -q /mnt/nas_10tb || { echo "$(date -Is) SKIP nas (성공 아님)" >> "$LOG"; exit 75; }
[ -f "$BASE/$TODAY/.complete" ] && { echo "$(date -Is) skip complete $TODAY" >> "$LOG"; exit 0; }
LAST=$(ls -d "$BASE"/20* 2>/dev/null | grep -v "/$TODAY$" | sort | tail -1)
if [ -n "$LAST" ]; then LINK="--link-dest=$LAST"; else LINK=""; fi
nice -n 15 rsync -a $LINK --exclude='.__smb*' --exclude='._*' --exclude='@eaDir/' \
  --no-owner --no-group --timeout=120 "$SRC/" "$BASE/$TODAY/" >> "$LOG" 2>&1
RC=$?
if [ "$RC" -eq 0 ]; then
  # 261221 갈래C: .complete 실재를 검증한다 (SMB 읽기전용 속성으로 생성이 막히는 경우 탐지)
  chmod u+w "$BASE/$TODAY" 2>/dev/null
  touch "$BASE/$TODAY/.complete" 2>>"$LOG"
  if [ ! -f "$BASE/$TODAY/.complete" ]; then
    echo "$(date -Is) FAIL .complete 생성 실패 $TODAY" >> "$LOG"; RC=1
  fi
  chmod -R a-w "$BASE/$TODAY" 2>/dev/null
else
  chmod u+w "$BASE/$TODAY" 2>/dev/null; touch "$BASE/$TODAY/.incomplete" 2>/dev/null
  echo "$(date -Is) INCOMPLETE $TODAY rc=$RC (.incomplete 표시)" >> "$LOG"
fi
find "$BASE" -maxdepth 1 -type d -name '20*' -mtime +14 | while read -r d; do
  chmod -R u+w "$d" 2>/dev/null; rm -rf "$d"
done
echo "$(date -Is) snapshot $TODAY rc=$RC" >> "$LOG"
exit $RC
