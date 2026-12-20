#!/bin/bash
# 261221 갈래C: cron 백업 실패 알림 연결. 사용: run_with_alert.sh <이름> -- <명령...>
NAME="$1"; shift; [ "$1" = "--" ] && shift
LOG="$HOME/.hermes/logs/cron_backup_alert.log"
"$@"; RC=$?
if [ "$RC" -ne 0 ]; then
  echo "$(date -Is) FAIL $NAME rc=$RC cmd=$*" >> "$LOG"
  python3 "$HOME/.hermes/scripts/team_bus.py" send '#총괄' "[cron 백업 실패] $NAME rc=$RC — 로그 확인 필요" --from muse_4 --kind wake >> "$LOG" 2>&1
  echo "$(date -Is) alert $NAME team_bus rc=$?" >> "$LOG"
else
  echo "$(date -Is) ok $NAME" >> "$LOG"
fi
exit "$RC"
