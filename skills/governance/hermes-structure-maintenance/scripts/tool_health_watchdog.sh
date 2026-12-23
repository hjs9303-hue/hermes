#!/usr/bin/env bash
# tool_health_watchdog.sh — check_fn/skill/relay 에러 누적 감시
# 출력이 있으면 Telegram 알림, 없으면 silent.
set -euo pipefail
HERMES_BASE="/home/fred9303/.hermes"
LOG="$HERMES_BASE/profiles/supervisor_bot/logs/errors.log"
[ -f "$LOG" ] || exit 0
SINCE=$(date -d '24 hours ago' '+%Y-%m-%d %H:%M:%S' 2>/dev/null || date -u -d '24 hours ago' '+%Y-%m-%d %H:%M:%S')
TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
awk -v since="$SINCE" '$0 ~ /^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}/ { ts=substr($0,1,19); if (ts >= since) print }' "$LOG" > "$TMP" || true
CHECK_CNT=$(grep -c 'check_fn' "$TMP" 2>/dev/null || true)
RELAY_CNT=$(grep -c 'Relay turn finalization failed' "$TMP" 2>/dev/null || true)
SKILL_DESC_CNT=$(grep -c 'Description is' "$TMP" 2>/dev/null || true)
SKILL_YAML_CNT=$(grep -c 'YAML frontmatter parse error' "$TMP" 2>/dev/null || true)
if [ "$CHECK_CNT" -gt 0 ] || [ "$RELAY_CNT" -gt 0 ] || [ "$SKILL_DESC_CNT" -gt 0 ] || [ "$SKILL_YAML_CNT" -gt 0 ]; then
  echo "⚠️ Hermes 헬스워치: 최근 24시간 이슈"
  [ "$CHECK_CNT" -gt 0 ] && echo "- check_fn 실패: ${CHECK_CNT}회"
  [ "$RELAY_CNT" -gt 0 ] && echo "- Relay 종료 실패: ${RELAY_CNT}회"
  [ "$SKILL_DESC_CNT" -gt 0 ] && echo "- 스킬 description 초과: ${SKILL_DESC_CNT}회"
  [ "$SKILL_YAML_CNT" -gt 0 ] && echo "- 스킬 YAML parse 오류: ${SKILL_YAML_CNT}회"
fi
