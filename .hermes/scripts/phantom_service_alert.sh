#!/bin/bash
# phantom_service_alert.sh — 실패 서비스 텔레그램 알림
# Unified through Hermes Alert Hub wrapper; falls back to direct sendMessage if hub unavailable.
set -u
SECRET_FILE="${HERMES_ALERT_SECRET:-/home/fred9303/.hermes/resources/secrets/telegram/bots/dispatch_hermes_bot.secret}"
BOT_TOKEN=""
if [ -f "$SECRET_FILE" ]; then
  BOT_TOKEN="$(head -n 1 "$SECRET_FILE" | cut -d: -f2 | tr -d '[:space:]')"
fi
CHAT_ID="5579592681"
UNIT_NAME="${1:-unknown}"
STATE="${2:-failed}"
MSG="[Hermes] 서비스 실패: $UNIT_NAME — $(date '+%Y-%m-%d %H:%M')"
if [ -n "$BOT_TOKEN" ] && [ -n "$CHAT_ID" ]; then
  python3 /home/fred9303/.hermes/scripts/send_telegram_alert.py "$MSG" "$CHAT_ID" || \
    curl -s -X POST "https://api.telegram.org/bot${BOT_TOKEN}/sendMessage" \
      -d chat_id="$CHAT_ID" -d text="$MSG" -d parse_mode="Markdown" > /dev/null 2>&1 || true
fi
