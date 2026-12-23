#!/bin/bash
# 제안서 환류 매일 훑기+확인 (261214-53)
# 완료 훅(hq_do)은 완료만 잡으므로, 취소됐거나 훅을 놓친 티켓은 여기서 매일 소급해 붙인다.
# 승인 대기 14일 지난 제안은 만료 후보로 표시한다. 그 뒤 판정이 살아있는지 확인한다.
S=/home/fred9303/.hermes/scripts
OUT=/home/fred9303/.hermes/hq/backflow_ok_last.txt
python3 "$S/proposal_backflow.py" --apply >> "$OUT" 2>&1
python3 "$S/proposal_backflow.py" --stale --apply >> "$OUT" 2>&1
python3 "$S/backflow_ok.py" > "$OUT.tmp" 2>&1; rc=$?
cat "$OUT.tmp" >> "$OUT"; mv "$OUT.tmp" "$OUT.last" 2>/dev/null
tail -3 "$OUT"
exit $rc
