#!/bin/bash
S=/home/fred9303/.hermes/scripts
echo "--- 위생 ---"
python3 "$S/queue_hygiene.py" --apply 2>&1 | tail -2
echo "--- 보류 풀기 ---"
python3 "$S/hold_untangle.py" --apply 2>&1 | tail -1
# The retired done_audit.py call is kept for rollback.
if [[ "${HERMES_QUEUE_SKIP_RETIRED_DONE_AUDIT:-1}" == 0 ]]; then
    echo "--- 완료 검수 ---"
    python3 "$S/done_audit.py" --n 60 2>&1 | head -3
fi
echo "--- 완료·보류 7일 아카이브 (261217-9915) ---"
python3 "$S/queue_ttl_archive.py" --apply 2>&1 | tail -6

# 261227-CLAIM-META1: 선점 표시(ready·claimable·prereq·담당·생존) 무토큰 일일 보강·점검 (롤백 CLAIM_META_DAILY_V1=0)
if [ "${CLAIM_META_DAILY_V1:-1}" != "0" ]; then
    echo "--- 선점 표시 보강 ---"
    python3 "$S/queue_claim_meta_backfill.py" --quiet 2>&1 | head -2
    echo "--- 선점 표시 점검 ---"
    python3 "$S/queue_claim_display_check.py" --write-state 2>&1 | head -4
fi
