#!/bin/bash
# 뉴토끼 수집 실행기: 쿨다운(PACE_COOLDOWN.json)을 지켜 재개한다.
# usage: kr3_toki_run.sh <대기초> <id> [id ...]
LOG=/tmp/kr3_toki_run.log
COLL=/home/fred9303/.hermes/scripts/kr3_toki_collect4.py
SLEEP_EP=${SLEEP_EP:-5.0}
wait_s="$1"; shift

echo "[$(date +%H:%M:%S)] runner start wait=${wait_s}s ids=$*" >> $LOG
sleep "$wait_s"

for id in "$@"; do
  for attempt in $(seq 1 40); do
    echo "[$(date +%H:%M:%S)] collect $id attempt $attempt" >> $LOG
    python3 "$COLL" "$id" --sleep "$SLEEP_EP" --log $LOG >> $LOG 2>&1
    rc=$?
    if [ $rc -eq 0 ] || [ $rc -eq 3 ]; then
      echo "[$(date +%H:%M:%S)] $id done rc=$rc" >> $LOG
      break
    fi
    if [ $rc -eq 4 ]; then
      # 쿨다운: retryAfter 만큼 쉰다 (+30초 여유)
      w=$(python3 - "$id" <<'EOF'
import json,glob,sys
for p in glob.glob('/mnt/nas_10tb/hermes/03_소설/뉴토끼/*/PACE_COOLDOWN.json'):
    try:
        d=json.load(open(p))
        if str(d.get('novel'))==sys.argv[1]:
            print(int(d.get('retry_after',600))+30); break
    except Exception: pass
else: print(630)
EOF
)
      if [ "$w" -lt 1800 ]; then w=1800; fi
      echo "[$(date +%H:%M:%S)] $id cooldown -> sleep ${w}s" >> $LOG
      sleep "$w"
      continue
    fi
    if [ $rc -eq 5 ]; then
      # 인증서/호스트 불일치 = 도메인 사망. 재시도해도 안 풀리고 나머지 권도 같은 도메인이라 전체 중단.
      echo "[$(date +%H:%M:%S)] DOMAIN_DEAD $id — 인증서 불일치/도메인 사망, 남은 권 포함 전체 중단(사용자 확인 필요)" >> $LOG
      exit 5
    fi
    echo "[$(date +%H:%M:%S)] $id rc=$rc (other) -> sleep 60" >> $LOG
    sleep 60
  done
done
echo "[$(date +%H:%M:%S)] ALLDONE" >> $LOG
