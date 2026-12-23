#!/bin/bash
# V2 변경 게이트: 운영 장애 미해결 시 구조 변경 차단
# 409 최근 발생 여부 + dead timer 존재 여부 + inbound probe 결과
set -e
INBOUND=$(/home/fred9303/.hermes/scripts/automation/telegram_inbound_probe.sh 2>/dev/null || true)
if echo "$INBOUND" | grep -q "NO_INBOUND_RECENT"; then
  echo "V2_CHANGE_BLOCKED:inbound not working"
  exit 2
fi
DEAD_TIMERS=$(systemctl --user list-timers --no-pager 2>/dev/null | grep -c 'hermes-news-consumer.timer' || true)
if [ "$DEAD_TIMERS" -gt 0 ]; then
  echo "V2_CHANGE_BLOCKED:dead timer enabled"
  exit 2
fi
CONFLICTS=$(journalctl --user -u hermes-gateway --since '1 hour ago' --no-pager 2>/dev/null | grep -c '409\|polling conflict' || true)
if [ "$CONFLICTS" -gt 0 ]; then
  echo "V2_CHANGE_BLOCKED:409 conflict"
  exit 2
fi
echo "V2_CHANGE_ALLOWED"
exit 0
