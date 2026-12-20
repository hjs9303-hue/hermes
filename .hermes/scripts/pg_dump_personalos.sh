#!/bin/bash
# 호스트 네이티브 postgres(5435) 운영 DB personalos 주 1회 덤프.
# 텍스트(pg_dumpall)로 뜨면 6GB라 -Fc(사용자 정의 형식, 압축)로 뜬다 → pg_restore 로 복원.
set -u
OUT=/home/fred9303/nvme_backups/pg_dump_personalos_latest.dump
LOG=/home/fred9303/.hermes/logs/pg_dump_personalos.log
log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG"; }
started=$(date +%s)
mkdir -p "$(dirname "$OUT")"
if sudo -n -u postgres pg_dump -p 5435 -d personalos -Fc -Z3 > "$OUT.part"; then
  mv -f "$OUT.part" "$OUT"
  elapsed=$(( $(date +%s) - started ))
  log "OK $(basename "$OUT") $(( $(stat -c%s "$OUT") /1024/1024 ))MB ${elapsed}s"
  exit 0
else
  log "FAIL personalos dump"
  rm -f "$OUT.part"
  exit 1
fi
