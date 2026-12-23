#!/usr/bin/env bash
# send_failure_watchdog.sh — 최근 send failed 패턴을 감지하여 알림 발송
# 검색 윈도우: 기본 10분
set -euo pipefail
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
WINDOW_MIN="${1:-10}"
SINCE=$(date -d "-${WINDOW_MIN} minutes" '+%Y-%m-%dT%H:%M:%S' 2>/dev/null || date -u -d "-${WINDOW_MIN} min" '+%Y-%m-%dT%H:%M:%S')
LOG_DIR="$HERMES_HOME/logs"
COUNT=$(grep -RhiE "send failed|delivery failed|adapter.send failed" "$LOG_DIR" 2>/dev/null | grep -cE "$SINCE|$WINDOW_MIN" || true)
if [ "$COUNT" -gt 0 ]; then
  MSG="최근 ${WINDOW_MIN}분 내 전송 실패 ${COUNT}건 감지.\n마지막: $(grep -RhiE "send failed|delivery failed|adapter.send failed" "$LOG_DIR" 2>/dev/null | tail -1 | cut -c1-120)"
  python3 "$HERMES_HOME/ops_scripts/alert_dispatcher.py" --service send_failure --state WARN --msg "$MSG"
fi
exit 0
