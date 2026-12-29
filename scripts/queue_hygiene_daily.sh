#!/bin/bash
# 261229 Day4-C: `python3 … | tail/head` 는 마지막 명령 rc(0)가 남아 생산자(python) 실패가 숨는다.
#   pipefail 로 파이프라인 rc 를 살리고, 실패는 RC 에 모아 맨 끝에서 한 번만 실패한다(롤백: 아래 2줄 삭제).
#   head 는 먼저 닫혀 생산자에 SIGPIPE(120)를 내므로, 앞 1~N줄만 보는 자리는 sed -n 으로 바꿨다.
set -o pipefail
RC=0
S=/home/fred9303/.hermes/scripts
echo "--- 위생 ---"
python3 "$S/queue_hygiene.py" --apply 2>&1 | tail -2 || RC=$?
echo "--- 보류 풀기 ---"
python3 "$S/hold_untangle.py" --apply 2>&1 | tail -1 || RC=$?
# The retired done_audit.py call is kept for rollback.
if [[ "${HERMES_QUEUE_SKIP_RETIRED_DONE_AUDIT:-1}" == 0 ]]; then
    echo "--- 완료 검수 ---"
    python3 "$S/done_audit.py" --n 60 2>&1 | sed -n '1,3p' || RC=$?
fi
echo "--- 완료·보류 7일 아카이브 (261217-9915) ---"
python3 "$S/queue_ttl_archive.py" --apply 2>&1 | tail -6 || RC=$?

# 261227-CLAIM-META1: 선점 표시(ready·claimable·prereq·담당·생존) 무토큰 일일 보강·점검 (롤백 CLAIM_META_DAILY_V1=0)
if [ "${CLAIM_META_DAILY_V1:-1}" != "0" ]; then
    echo "--- 선점 표시 보강 ---"
    python3 "$S/queue_claim_meta_backfill.py" --quiet 2>&1 | sed -n '1,2p' || RC=$?
    echo "--- 선점 표시 점검 ---"
    python3 "$S/queue_claim_display_check.py" --write-state 2>&1 | sed -n '1,4p' || RC=$?
fi
[ "$RC" -ne 0 ] && echo "[queue_hygiene_daily] 실패 rc=$RC" >&2
exit $RC
