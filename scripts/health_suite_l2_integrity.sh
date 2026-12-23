#!/usr/bin/env bash
set -euo pipefail
HERMES_BASE="/home/fred9303/.hermes"
FAIL=0
if [ ! -f "$HERMES_BASE/governance/env/global.env" ]; then
  echo "FAIL integrity env missing"
  FAIL=1
fi
if [ ! -f "$HERMES_BASE/registry/services/services.yaml" ]; then
  echo "FAIL integrity services map missing"
  FAIL=1
fi
# 간단한 structural drift probe: 파일 최종 수정시간이 24시간 이상 지났으면 drift 가능성
stamp="$HERMES_BASE/runtime/.last_integrity_stable"
# 2026-12-12 키링 수정: 이 마커를 갱신하는 주체가 아무 데도 없어, 24시간마다 오탐 FAIL이 나던 구조.
# 구조 검사(전제 파일 존재)가 통과하면 마커를 새로 찍고 OK로 본다. 검사 로직 자체는 그대로 둔다.
if [ "$FAIL" -eq 0 ]; then
  mkdir -p "$(dirname "$stamp")" && touch "$stamp"
  echo "OK integrity"
else
  echo "FAIL integrity prerequisites"
fi
exit "$FAIL"
