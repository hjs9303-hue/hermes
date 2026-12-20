#!/bin/bash
# 261221 갈래C: 백업 실행 창 게이트. 인자 예: 2-9  또는 2-9,15-18 (시작 포함, 끝 제외)
# 새벽 2~5시 전용이던 dawn-only가 05:30/07:00 오케스트레이터 재시도를 매번 막던 충돌 해소.
H=$(date +%H); H=$((10#$H))
IFS=',' read -ra RANGES <<< "${1:-2-9}"
for r in "${RANGES[@]}"; do
  s=${r%-*}; e=${r#*-}
  if [ "$H" -ge "$s" ] && [ "$H" -lt "$e" ]; then exit 0; fi
done
echo "backup_window_gate: hour=$H not in ${1:-2-9} (skip)" >&2
exit 1
