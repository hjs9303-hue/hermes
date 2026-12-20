#!/bin/bash
# 주 1회(일요일) NVMe 백업 .tar.zst 최신 2개를 4TB NAS 미러 폴더로 복제한다.
# - 10TB NAS(원본 일일 스냅샷)와 별개로 4TB 볼륨에 이중 보관.
# - 복제 후 크기 비교, 실패 시 종료코드 1. 오래된 미러는 최근 2개만 남기고 정리.
set -u
SRC=/home/fred9303/nvme_backups
DST=/mnt/nas_4tb/hermes_backup_mirror
KEEP=2
LOG=/home/fred9303/.hermes/logs/nas_mirror_weekly.log

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG"; }

if ! mountpoint -q /mnt/nas_4tb; then
  log "SKIP: /mnt/nas_4tb not mounted"
  exit 1
fi
mkdir -p "$DST" || { log "FAIL: cannot create $DST"; exit 1; }

mapfile -t files < <(ls -1t "$SRC"/hermes_core_*.tar.zst 2>/dev/null | head -n "$KEEP")
if [ ${#files[@]} -eq 0 ]; then
  log "SKIP: no local hermes_core_*.tar.zst in $SRC"
  exit 1
fi

rc=0
for f in "${files[@]}"; do
  base=$(basename "$f")
  # 이미 같은 크기로 있으면 건너뛴다 (부분 복사 방지)
  if [ -f "$DST/$base" ] && [ "$(stat -c%s "$f")" = "$(stat -c%s "$DST/$base" 2>/dev/null || echo 0)" ]; then
    log "OK(already) $base $(du -h "$DST/$base" | cut -f1)"
    continue
  fi
  tmp="$DST/.$base.part"
  if cp -f "$f" "$tmp" && mv -f "$tmp" "$DST/$base"; then
    a=$(stat -c%s "$f"); b=$(stat -c%s "$DST/$base")
    if [ "$a" = "$b" ]; then
      log "COPIED $base $(du -h "$DST/$base" | cut -f1)"
    else
      log "FAIL size mismatch $base local=$a remote=$b"; rc=1
    fi
  else
    log "FAIL copy $base"; rm -f "$tmp"; rc=1
  fi
done

# 최근 KEEP개만 남기고 정리 (hermes_core_* 만 대상)
mapfile -t keep < <(ls -1t "$DST"/hermes_core_*.tar.zst 2>/dev/null | head -n "$KEEP")
for f in "$DST"/hermes_core_*.tar.zst; do
  [ -e "$f" ] || continue
  keepit=0
  for k in "${keep[@]}"; do [ "$f" = "$k" ] && keepit=1; done
  if [ "$keepit" -eq 0 ]; then
    rm -f "$f" && log "PRUNED $(basename "$f")"
  fi
done

log "DONE files=$(ls -1 "$DST"/hermes_core_*.tar.zst 2>/dev/null | wc -l) rc=$rc"
exit $rc
