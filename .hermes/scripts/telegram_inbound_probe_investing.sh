#!/bin/bash
# Telegram 인바운드 probe: 장애일 때만 stdout으로 알림
# 정상 상태는 no_agent 크론에서 사용자에게 전달하지 않는다.
LOG="/home/fred9303/.hermes/logs/jiwoo_hermes_bot/worker_stderr.log"
STDERR_TARGET=$(systemctl --user show hermes-gateway.service -p StandardError --value 2>/dev/null || echo "journal")
if [ "$STDERR_TARGET" = "journal" ] || [ -z "$STDERR_TARGET" ]; then
  RECENT=$(journalctl --user -u hermes-gateway --since '10 minutes ago' --no-pager 2>/dev/null | grep "inbound message:" | tail -1)
else
  [ -f "$LOG" ] || { echo "누락:$LOG"; exit 2; }
  RECENT=$(tail -200 "$LOG" | grep "inbound message:" | tail -1)
fi
if [ -z "$RECENT" ]; then
  # fallback: getMe 200이면 auth+outbound 정상
  TOKEN=$(cat /home/fred9303/.hermes/resources/secrets/telegram/bots/jiwoo_hermes_bot.secret 2>/dev/null || true)
  if [ -n "$TOKEN" ]; then
    CODE=$(curl -s -o /dev/null -w "%{http_code}" "https://api.telegram.org/bot${TOKEN}/getMe" 2>/dev/null || true)
    if [ "$CODE" = "200" ]; then
      exit 0
    fi
  fi
  echo "NO_INBOUND_RECENT"
  exit 1
else
  exit 0
fi
