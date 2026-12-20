#!/bin/bash
# 261221 muse_4: 드라이브 제미나이_함 -> NAS 공유/제미나이_함 동기화 (무토큰 감시 연결)
set -uo pipefail
DST=/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함
LOG=/home/fred9303/.hermes/logs/gemini_box_sync.log
mountpoint -q /mnt/nas_10tb || exit 0
mkdir -p "$DST"
nice -n 15 rclone copy gemini_box: "$DST" --drive-export-formats md --max-age 7d --timeout 120s >> "$LOG" 2>&1
echo "$(date -Is) sync rc=$?" >> "$LOG"
