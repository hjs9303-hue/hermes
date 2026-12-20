#!/bin/bash
# 같은 NAS 안의 복제본은 독립 백업이 아니며 용량만 이중으로 사용한다.
# 외부 목적지가 구성되기 전에는 절대 이 경로로 미러를 재생성하지 않는다.
LOG="/home/fred9303/.hermes/logs/offsite-mirror.log"
mkdir -p "$(dirname "$LOG")"

log() { echo "[$(date)] $1" >> "$LOG"; }
log "OFFSITE_UNAVAILABLE: independent destination is not configured; same-NAS mirror skipped"
exit 0
