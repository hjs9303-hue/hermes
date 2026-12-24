#!/bin/bash
# 부하에 따라 일을 어디에 맡길지 정해요. (2원칙 중 2번)
# 부하 = 1분 평균. 10 아래면 헤르메스, 10~15면 가벼운 일만 헤르메스, 15 넘으면 클라우드 일꾼만.
# 사용: load_gate.sh [--json]
# 나갈 때 번호: 0=헤르메스 OK / 1=가벼운 일만 / 2=클라우드만
set -u
LOAD1=$(awk '{print $1}' /proc/loadavg)
LOAD5=$(awk '{print $2}' /proc/loadavg)
# 261224 GATEFIX: 순간값 load1 대신 load5(5분 평균)로 길을 정한다.
if awk -v l="$LOAD5" 'BEGIN { exit !(l < 10) }'; then
  ROUTE="HERMES_OK"; MSG="부하가 낮아요. 헤르메스한테 맡겨요."; CODE=0
elif awk -v l="$LOAD5" 'BEGIN { exit !(l < 15) }'; then
  ROUTE="HERMES_LIGHT"; MSG="부하가 조금 높아요. 헤르메스는 가벼운 일만, 무거운 일은 클라우드 일꾼이 해요."; CODE=1
else
  ROUTE="CLOUD_ONLY"; MSG="부하가 너무 높아요. N100에서는 무거운 일을 시작하지 말아요. 클라우드 일꾼이 해요."; CODE=2
fi
if [ "${1:-}" = "--json" ]; then
  printf '{"load1": %s, "load5": %s, "route": "%s", "code": %d}\n' "$LOAD1" "$LOAD5" "$ROUTE" "$CODE"
else
  echo "부하 1분=$LOAD1 5분=$LOAD5 -> $ROUTE"
  echo "$MSG"
fi
exit "$CODE"
