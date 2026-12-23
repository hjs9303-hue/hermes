#!/bin/bash
# dead 상태 서비스의 timer를 자동 disable
SERVICE="$1"
if [ -z "$SERVICE" ]; then
  echo "USAGE: $0 <service-name>"
  exit 2
fi
ACTIVE=$(systemctl --user is-active "$SERVICE" 2>/dev/null || true)
if [ "$ACTIVE" = "inactive" ] || [ "$ACTIVE" = "failed" ]; then
  TIMER="${SERVICE}.timer"
  systemctl --user is-enabled "$TIMER" 2>/dev/null | grep -q enabled
  if [ $? -eq 0 ]; then
    systemctl --user disable --now "$TIMER" 2>/dev/null
    echo "DISABLED:$TIMER"
    exit 0
  else
    echo "ALREADY_DISABLED:$TIMER"
    exit 0
  fi
else
  echo "ACTIVE:$SERVICE=$ACTIVE"
  exit 0
fi
