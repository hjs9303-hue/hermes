#!/bin/bash
# 261220 muse_4: ext4 NAS용 하드링크 스냅샷 (공유 폴더, 14일 보관)
set -uo pipefail
# 2026-12-21 muse_2 (261221-75): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
# 스냅샷(cron 02:40)과 4TB daily(02:00)가 겹쳐 NAS 읽기가 경합, 4TB가 1시간 timeout으로 죽었다.
# 261230 Astra R6: 공통 heavy_backup.lock 직렬화 — PG·4TB·nvme·offsite·3day 와 한 줄로 선다(순서 heavy fd6 → backup_src fd9).
#   롤백(1초): NAS_SNAPSHOT_HEAVY_LOCK_V1=0 또는 BACKUP_P0_GUARD_V1=0 (전체 공통 가드와 같은 규약).
HEAVY_LOCK_FILE="${HEAVY_BACKUP_LOCK_FILE:-$HOME/.hermes/state/heavy_backup.lock}"
if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${NAS_SNAPSHOT_HEAVY_LOCK_V1:-1}" != "0" ]; then
  mkdir -p "$(dirname "$HEAVY_LOCK_FILE")" 2>/dev/null || true
  exec 6>>"$HEAVY_LOCK_FILE"
  _hl_t0=$(date +%s)
  if ! flock -w "${NAS_SNAPSHOT_HEAVY_WAIT_SEC:-600}" 6; then
    echo "$(date -Is) SKIP: heavy_backup.lock 대기 초과(${NAS_SNAPSHOT_HEAVY_WAIT_SEC:-600}s) — 다른 백업 실행 중 (성공 아님, exit 75)" >> "$HOME/.hermes/logs/nas_snapshot.log"
    exit 75
  fi
  printf '%s heavy_lock acquired owner=nas_snapshot waited=%ss lock=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$(( $(date +%s) - _hl_t0 ))" "$HEAVY_LOCK_FILE" >> "${HEAVY_LOCK_FILE}.log" 2>/dev/null || true
fi
exec 9>"$HOME/.hermes/backup_src.lock"
# 261230 NAS_LOCK_TIMEOUT_V1 (롤백 NAS_LOCK_TIMEOUT_V1=0): 무한 blocking flock 이 02:40 restic 회차를
#   900초(hub timeout)까지 막아 rc=75(SKIP: lock wait exceeded)를 만들었다. 기본 300초(restic 과 같은 값)만
#   기다리고 양보한다(성공 아님=75). restic 은 지금 45초 안에 끝나므로 차례는 보통 온다.
if [ "${NAS_LOCK_TIMEOUT_V1:-1}" = "0" ]; then
  flock 9
else
  if ! flock -w "${NAS_SNAPSHOT_LOCK_WAIT_SEC:-300}" 9; then
    echo "$(date -Is) SKIP: lock wait exceeded ${NAS_SNAPSHOT_LOCK_WAIT_SEC:-300}s (다른 백업이 같은 원본을 읽는 중, 성공 아님, exit 75)" >> "$HOME/.hermes/logs/nas_snapshot.log"
    exit 75
  fi
fi
SRC=/mnt/nas_10tb/hermes/04_에이전트_협업/공유
BASE=/mnt/nas_10tb/hermes/99_시스템_운영_백업/공유_스냅샷
LOG=/home/fred9303/.hermes/logs/nas_snapshot.log
TODAY=$(date +%F)
mkdir -p "$BASE"
mountpoint -q /mnt/nas_10tb || { echo "$(date -Is) SKIP nas (성공 아님)" >> "$LOG"; exit 75; }
[ -f "$BASE/$TODAY/.complete" ] && { echo "$(date -Is) skip complete $TODAY" >> "$LOG"; exit 0; }
LAST=$(ls -d "$BASE"/20* 2>/dev/null | grep -v "/$TODAY$" | sort | tail -1)
if [ -n "$LAST" ]; then LINK="--link-dest=$LAST"; else LINK=""; fi
# 261230 NAS_EXCLUDE_AUTODIGEST_V1 (롤백 NAS_EXCLUDE_AUTODIGEST_V1=0): 공유/아카이브/2026-12-25_나스자료_자동분석/원본/
#   나스자료_자동분석 은 평면 324,933파일(CIFS readdir 수십 초~분)이라 rsync 가 매번 hub timeout(900s)을 넘겨
#   5회 연속 timeout 이었다. restic_backup_share.sh 와 같은 제외(같은 폴더는 tar.gz·색인으로 이미 백업됨).
EXCL=(--exclude='.__smb*' --exclude='._*' --exclude='@eaDir/')
if [ "${NAS_EXCLUDE_AUTODIGEST_V1:-1}" != "0" ]; then
  EXCL+=(--exclude='나스자료_자동분석')
fi
nice -n 15 rsync -a $LINK "${EXCL[@]}" \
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
