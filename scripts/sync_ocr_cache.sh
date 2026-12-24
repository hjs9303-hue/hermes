#!/bin/bash
# N100 로컬 OCR 결과를 NAS 거울로 복사해요. (2원칙 중 1번)
# 부하가 15 넘으면 안 해요. 내용이 같은 파일은 건너뛰고, 덜 복사된 파일은 다시 복사해요.
# 사용: sync_ocr_cache.sh [--dry-run]
# 로그: /home/fred9303/.hermes/logs/sync_ocr_cache.log
set -u
SRC="/home/fred9303/.hermes/ocr_extraction/unified_output"
DST="/mnt/nas_10tb/hermes/01_부산교통공사_운전직/처리자료/OCR_캐시/unified_output"
LOG="/home/fred9303/.hermes/logs/sync_ocr_cache.log"
mkdir -p "$(dirname "$LOG")"
LOAD1=$(awk '{print $2}' /proc/loadavg)  # 261224 GATEFIX: load5
if awk -v l="$LOAD1" 'BEGIN { exit !(l >= 15) }'; then
  echo "$(date '+%F %T') 부하 $LOAD1 — 너무 높아서 미뤄요." >> "$LOG"
  exit 0
fi
mkdir -p "$DST"
if [ "${1:-}" = "--dry-run" ]; then
  ionice -c3 nice -n 10 rsync -a --checksum --dry-run "$SRC/" "$DST/" | tail -5
  exit 0
fi
mkdir -p "$(dirname "$LOG")"
COPIED=$(ionice -c3 nice -n 10 rsync -a --checksum --itemize-changes "$SRC/" "$DST/" 2>>"$LOG" | grep -c '^>f')
echo "$(date '+%F %T') 부하 $LOAD1 — 새로 복사한 파일: ${COPIED}개" >> "$LOG"
echo "새로 복사한 파일: ${COPIED}개 (자세한 건 $LOG)"
