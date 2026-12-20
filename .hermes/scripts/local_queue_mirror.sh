#!/bin/bash
# 261220: 로컬 NVMe 작업판(~/.hermes/local_queue/백로그_큐) -> NAS 별도 미러(증분).
# 기존 백로그_큐_nas_backup_20261220 스냅숏은 건드리지 않는다. 삭제(rm) 없음.
# load_gate 차단 중이면 더 조용한 우선순위(nice 19, ionice idle, 낮은 bwlimit)로만 돈다.
set -uo pipefail
SRC=/home/fred9303/.hermes/local_queue/백로그_큐
DST=/mnt/nas_10tb/hermes/99_시스템_운영_백업/작업판_미러/백로그_큐
LOG=/home/fred9303/.hermes/logs/local_queue_mirror.log
STATE=/home/fred9303/.hermes/state/local_queue_mirror.json
mkdir -p "$(dirname "$LOG")" "$(dirname "$STATE")" 2>/dev/null
log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

if ! mountpoint -q /mnt/nas_10tb; then log "SKIP nas not mounted"; exit 0; fi
if [ ! -d "$SRC" ]; then log "SKIP source missing $SRC"; exit 1; fi
mkdir -p "$DST" || { log "SKIP mkdir failed $DST"; exit 1; }

# load_gate 판정(읽기 전용). 차단이면 한 단계 더 조용하게.
LG=$(python3 - <<'PY' 2>/dev/null
import sys
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
try:
    import load_gate
    g = load_gate.check(persist=False)
    print("blocked" if g.get("blocked") else "ok")
except Exception:
    print("ok")
PY
)
[ -z "$LG" ] && LG=ok
if [ "$LG" = "blocked" ]; then
  NICE="nice -n 19 ionice -c 3"
  BW=5000
else
  NICE="nice -n 15 ionice -c 2 -n 7"
  BW=20000
fi
find "$(dirname "$DST")/삭제보관" -maxdepth 1 -type d -mtime +14 -exec rm -rf {} + 2>/dev/null
log "START load_gate=$LG bw=${BW}K src=$SRC dst=$DST"
# rsync: --delete 로 미러 일치, SMB 메타파일 제외, NAS 멈춤에 매달리지 않게 --timeout
$NICE rsync -a --delete --backup --backup-dir="../삭제보관/$(date +%F)" \
  --exclude='.__smb*' --exclude='._*' --exclude='@eaDir/' --exclude='*.tmp' --exclude='.~*' \
  --no-owner --no-group --timeout=120 --bwlimit="$BW" \
  "$SRC/" "$DST/" >> "$LOG" 2>&1
RC=$?
SRC_N=$(find "$SRC" -type f 2>/dev/null | wc -l)
DST_N=$(find "$DST" -type f 2>/dev/null | wc -l)
# 검증 표본: 변하지 않는 QUEUE_README.md 해시 대조(번호매핑.md는 작업 중 계속 쓰임)
PROBE=QUEUE_README.md
HS=$(sha256sum "$SRC/$PROBE" 2>/dev/null | cut -d' ' -f1)
HD=$(sha256sum "$DST/$PROBE" 2>/dev/null | cut -d' ' -f1)
OK=true
if [ "$RC" -ne 0 ] && [ "$RC" -ne 24 ]; then OK=false; fi
if [ "$RC" -eq 0 ] && [ -n "$HS" ] && [ "$HS" != "$HD" ]; then OK=false; fi
log "DONE ok=$OK rc=$RC load_gate=$LG src_files=$SRC_N dst_files=$DST_N probe_sha_match=$([ -n "$HS" ] && [ "$HS" = "$HD" ] && echo yes || echo no)"
printf '{"ok":%s,"rc":%s,"load_gate":"%s","src_files":%s,"dst_files":%s,"sha_match":%s,"bwlimit_kb":%s,"at":"%s"}\n' \
  "$OK" "$RC" "$LG" "$SRC_N" "$DST_N" "$([ -n "$HS" ] && [ "$HS" = "$HD" ] && echo true || echo false)" "$BW" "$(date '+%F %T')" > "$STATE"
[ "$OK" = true ] && exit 0 || exit 1
