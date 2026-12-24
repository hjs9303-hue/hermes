#!/bin/bash
# 261217-CPU02 (keyring_3_2): 부하 1분 평균이 임계(기본 15)를 넘으면 exit 1 → systemd 가 이번 회차를 건너뛴다.
# ExecCondition 으로 쓰인다: /bin/bash load15_gate.sh [임계값]
L=$1
[ -z "$L" ] && L=15
read -r _ l _ < /proc/loadavg  # 261224 GATEFIX: load5
awk -v l="$l" -v t="$L" 'BEGIN{exit !(l<=t)}'
