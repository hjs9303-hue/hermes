#!/bin/bash
# N100 로컬 OCR 결과를 NAS 거울로 복사해요. (2원칙 중 1번)
# 부하가 15 넘으면 안 해요. 내용이 같은 파일은 건너뛰고, 덜 복사된 파일은 다시 복사해요.
# 사용: sync_ocr_cache.sh [--dry-run]
# 로그: /home/fred9303/.hermes/logs/sync_ocr_cache.log
set -u
SRC="/home/fred9303/.hermes/ocr_extraction/unified_output"
DST="/mnt/nas_10tb/hermes/01_부산교통공사_운전직/처리자료/OCR_캐시/unified_output"
LOG="/home/fred9303/.hermes/logs/sync_ocr_cache.log"
# 261228 슬롯4: NAS(CIFS) 지연 때 rsync 가 허브 항목 상한(300s)을 넘겨 rc=124 TimeoutExpired →
#   허브 rc=1 → timer-hub-core038-15m.service failed 되던 문제. rsync 자체에 상한(기본 240s)을 걸어
#   넘기면 정상 종료(rc=2 소프트 경고, 허브 SuccessExitStatus=0 2)로 '다음 회차에 이어서'.
#   롤백(1초): SYNC_OCR_RSYNC_TIMEOUT=0 → 예전처럼 제한 없이 rsync.
RSYNC_TL="${SYNC_OCR_RSYNC_TIMEOUT:-240}"
mkdir -p "$(dirname "$LOG")"
# 261228 슬롯4(후속): NAS 풀백업(nas_backup_3day.sh 등 → /mnt/nas_10tb 로 쓰는 rsync)이 이미 돌고 있으면
#   같은 NAS 에 동시에 rsync 를 걸어 I/O 경합을 만들지 않고 우아하게 양보한다(exit 2 — 허브 SuccessExitStatus=0 2 규약).
#   롤백(1초): SYNC_OCR_YIELD_BACKUP_V1=0 → 예전처럼 그냥 동기화.
if [ "${SYNC_OCR_YIELD_BACKUP_V1:-1}" != "0" ]; then
  BK_WHY=""
  if pgrep -f 'nas_backup_3day\.sh' >/dev/null 2>&1; then
    BK_WHY="nas_backup_3day"
  elif pgrep -af 'rsync' 2>/dev/null | grep -v 'OCR_캐시/unified_output' | grep -q '/mnt/nas_10tb'; then
    BK_WHY="rsync_nas"
  fi
  if [ -n "$BK_WHY" ]; then
    echo "$(date '+%F %T') NAS 풀백업($BK_WHY) 진행 중 — OCR 캐시 동기화 양보" >> "$LOG"
    echo "SYNC SKIP: nas_backup_running"
    exit 2
  fi
fi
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
if [ "$RSYNC_TL" = "0" ]; then
  OUT=$(ionice -c3 nice -n 10 rsync -a --checksum --itemize-changes "$SRC/" "$DST/" 2>>"$LOG"); RC=$?
else
  OUT=$(timeout --signal=TERM --kill-after=10 "$RSYNC_TL" ionice -c3 nice -n 10 rsync -a --checksum --itemize-changes "$SRC/" "$DST/" 2>>"$LOG"); RC=$?
fi
if [ "$RC" = "124" ] || [ "$RC" = "137" ]; then
  echo "$(date '+%F %T') 부하 $LOAD1 — NAS 응답 지연으로 rsync ${RSYNC_TL}s 초과, 다음 회차로 미룸" >> "$LOG"
  echo "미룸: rsync 시간 초과(${RSYNC_TL}s) — 다음 회차"
  exit 2
fi
if [ "$RC" != "0" ]; then
  echo "$(date '+%F %T') 부하 $LOAD1 — rsync rc=$RC (부분 복사, 다음 회차에 이어서)" >> "$LOG"
fi
COPIED=$(printf '%s\n' "$OUT" | grep -c '^>f')
echo "$(date '+%F %T') 부하 $LOAD1 — 새로 복사한 파일: ${COPIED}개" >> "$LOG"
echo "새로 복사한 파일: ${COPIED}개 (자세한 건 $LOG)"
