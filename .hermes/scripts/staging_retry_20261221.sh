#!/bin/bash
# muse4-261221-STAGE1: 부하 게이트(rc4)면 5분 간격 재시도, 최대 24회(2시간)
for i in $(seq 1 24); do
  out=$(/usr/bin/python3 /home/fred9303/.hermes/scripts/staging_pipeline.py --force --apps aptech,deck,work,index,collab,study,music 2>&1)
  echo "$(date +%F_%T) try=$i $out" >> /home/fred9303/.hermes/logs/staging_retry_20261221.log
  echo "$out" | grep -q SKIPPED_LOAD || break
  sleep 300
done
