#!/bin/bash
set -u
# backup_lib.sh — 공통 백업 유틸리티
# 사용: source /home/fred9303/.hermes/scripts/backup_lib.sh

JSONL_LOG="/home/fred9303/.hermes/logs/backup_events.jsonl"
export JSONL_LOG

jsonl_log() {
  local event="$1"; shift
  local ts
  ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
  printf '{"ts":"%s","event":"%s","src":"%s","backup":"%s","data":{%s}}\n' \
    "$ts" "$event" "${BACKUP_SRC:-unknown}" "${BACKUP_NAME:-unknown}" "$*" >> "$JSONL_LOG"
}

telegram_alert() {
  local msg="$1"
  # 1. 쉬운 상세 설명 및 한글화 발송기(send_telegram_alert.py) 우선 호출
  if [ -x "/usr/bin/python3" ] && [ -f "/home/fred9303/.hermes/scripts/send_telegram_alert.py" ]; then
    /usr/bin/python3 /home/fred9303/.hermes/scripts/send_telegram_alert.py "$msg" >/dev/null 2>&1 || true
  else
    local token="${TELEGRAM_BOT_TOKEN:-}"
    local chat="${TELEGRAM_CHAT_ID:-}"
    if [ -n "$token" ] && [ -n "$chat" ]; then
      curl -s -X POST "https://api.telegram.org/bot$token/sendMessage" \
        --data-urlencode "chat_id=$chat" \
        --data-urlencode "text=$msg" >/dev/null 2>&1 || true
    fi
  fi
  jsonl_log telegram_alert "message=$(echo "$msg" | tr '"' "'" | sed 's/"/\\"/g')"
}

nas_healthcheck() {
  local nas_base="${1:-/mnt/nas_10tb/hermes/99_시스템_운영_백업/backups}"
  local nas_full="$nas_base/full"
  jsonl_log nas_healthcheck_start
  if ! mountpoint -q /mnt/nas_10tb; then
    jsonl_log nas_healthcheck_fail reason="not_mounted"
    telegram_alert "[Hermes Backup] NAS not mounted"
    return 1
  fi
  mkdir -p "$nas_full"
  local test_file="$nas_full/.hermes_backup_write_test"
  if ! printf 'hermes-backup-test' > "$test_file" 2>/dev/null; then
    jsonl_log nas_healthcheck_fail reason="write_denied"
    telegram_alert "[Hermes Backup] NAS write denied"
    return 1
  fi
  rm -f "$test_file" 2>/dev/null || true
  local usage
  usage=$(df -h /mnt/nas_10tb | awk 'NR==2{print $5}' | tr -d '%')
  if [ -n "$usage" ] && [ "$usage" -ge 95 ]; then
    jsonl_log nas_healthcheck_warn usage_pct="$usage"
  else
    jsonl_log nas_healthcheck_ok usage_pct="${usage:-unknown}"
  fi
  return 0
}

check_3_2_1() {
  local t1=0 t2=0 t3=0
  [ -f "${1:-}" ] && t1=1 || t1=0
  [ -d "${2:-}" ] && t2=1 || t2=0
  if [ -n "${OFFSITE_BASE:-}" ] && [ -d "${OFFSITE_BASE:-}" ]; then
    t3=1
  else
    t3=0
  fi
  jsonl_log "321_check" t1="$t1" t2="$t2" t3="$t3"
  if [ "$t1" -eq 1 ] && [ "$t2" -eq 1 ] && [ "$t3" -eq 1 ]; then
    return 0
  else
    telegram_alert "[Hermes Backup] 3-2-1 FAIL t1=$t1 t2=$t2 t3=$t3 backup=${BACKUP_NAME:-unknown}"
    return 1
  fi
}

backup_event() {
  jsonl_log "$@"
}
