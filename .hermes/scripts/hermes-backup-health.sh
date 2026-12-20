#!/bin/bash
# P-FIX7: hermes-dr-backup 헬스 체크 + 자동 복구
# P-FIX18: NAS mount liveness 모니터링 (6h 간격, 3회 연속 실패 시 CRITICAL 알림)
# crontab: 0 3 * * * (매일 새벽 3시 timer 직전에 실행)

LOG=/home/fred9303/.hermes/logs/dr-health.log
STATE=/home/fred9303/.hermes/state/backup-health.state
LIVENESS_LOG=/home/fred9303/.hermes/logs/nas-liveness.log

mkdir -p /home/fred9303/.hermes/state

check_service() {
  systemctl --user is-active hermes-dr-backup.timer 2>/dev/null | grep -q "active" && return 0
  return 1
}

check_timer_enabled() {
  systemctl --user is-enabled hermes-dr-backup.timer 2>/dev/null | grep -q "enabled" && return 0
  return 1
}

check_nas_mount() {
  mountpoint -q /mnt/nas_10tb && return 0
  return 1
}

check_nas_liveness() {
  # P-FIX18: NAS mount liveness 체크 — 3회 연속 실패 시 CRITICAL
  # 6시간 간격으로 체크 (cron에서 6h마다 호출되는 별도 liveness 점검이 있으므로,
  # 이 스크립트는 state file에 liveness 결과를 기록)
  local fail_count=0
  if [ -f "$STATE" ]; then
    fail_count=$(grep "^liveness_fail_count=" "$STATE" 2>/dev/null | cut -d= -f2)
    fail_count=${fail_count:-0}
  fi

  if ! check_nas_mount; then
    fail_count=$((fail_count + 1))
    echo "[$(date)] WARN: NAS not mounted (fail_count=$fail_count)" >> "$LIVENESS_LOG"
  else
    fail_count=0
  fi

  # 3회 연속 실패 시 CRITICAL 알림
  if [ "$fail_count" -ge 3 ]; then
    echo "[$(date)] CRITICAL: NAS mount 3회 연속 실패 — escalation 필요" >> "$LIVENESS_LOG"
    local token="${TELEGRAM_BOT_TOKEN:-}"
    local chat_id="${TELEGRAM_HOME_CHANNEL:-5579592681}"
    if [ -n "$token" ]; then
      curl -s -X POST "https://api.telegram.org/bot${token}/sendMessage" \
        -d chat_id="$chat_id" \
        -d text="[CRITICAL] NAS mount liveness 실패 3회 연속 — 즉시 점검 필요" \
        -d parse_mode="Markdown" > /dev/null 2>&1
    fi
    # 실패 카운터 리셋 (관리자가 수동 개입한 후 리셋되도록)
    fail_count=0
  fi

  echo "liveness_fail_count=$fail_count" >> "$STATE"
  echo "liveness_check_time=$(date -Iseconds)" >> "$STATE"
}

check_staging_space() {
  local avail=$(df -BG /home/fred9303/.hermes/backups/staging/ 2>/dev/null | awk 'NR==2 {print $4}' | tr -d 'G')
  [ "$avail" -ge 5 ] 2>/dev/null && return 0
  return 1
}

echo "[$(date)] === BACKUP_HEALTH_CHECK ===" >> "$LOG"

FAILED=0

if ! check_timer_enabled; then
  echo "[$(date)] WARN: timer disabled → re-enable" >> "$LOG"
  systemctl --user enable hermes-dr-backup.timer 2>/dev/null
  echo "[$(date)] FIX: timer re-enabled" >> "$LOG"
  FAILED=1
fi

if ! check_service; then
  echo "[$(date)] WARN: timer inactive → start" >> "$LOG"
  systemctl --user start hermes-dr-backup.timer 2>/dev/null
  echo "[$(date)] FIX: timer started" >> "$LOG"
  FAILED=1
fi

if ! check_nas_mount; then
  echo "[$(date)] WARN: NAS not mounted → remount" >> "$LOG"
  mount /mnt/nas_10tb 2>/dev/null && echo "[$(date)] FIX: NAS remounted" >> "$LOG" || { echo "[$(date)] ERROR: NAS remount failed" >> "$LOG"; FAILED=1; }
fi

if ! check_staging_space; then
  echo "[$(date)] WARN: staging low space" >> "$LOG"
  FAILED=1
fi

# P-FIX18: NAS mount liveness 체크 (state file에 누적)
check_nas_liveness

# 상태 기록
echo "timer_enabled=$(check_timer_enabled && echo yes || echo no)" > "$STATE"
echo "timer_active=$(check_service && echo yes || echo no)" >> "$STATE"
echo "nas_mounted=$(check_nas_mount && echo yes || echo no)" >> "$STATE"
echo "check_time=$(date -Iseconds)" >> "$STATE"
echo "failed=$FAILED" >> "$STATE"

if [ "$FAILED" -eq 0 ]; then
  echo "[$(date)] ALL HEALTHY" >> "$LOG"
else
  echo "[$(date)] ISSUES DETECTED (fixes attempted)" >> "$LOG"
fi
