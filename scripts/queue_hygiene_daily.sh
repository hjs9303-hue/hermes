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
