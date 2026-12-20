#!/usr/bin/env bash
set -euo pipefail
python3 /home/fred9303/.hermes/scripts/knowledge_promoter.py >/tmp/promoter.out 2>&1 || true
count=$(python3 - <<'PY'
from pathlib import Path
print(len(list(Path('/home/fred9303/.hermes/governance/knowledge/PROMOTION_QUEUE').glob('*.json'))))
PY
)
echo "promotion_queue_count=${count}"
if [ "${count}" -eq 0 ]; then
  echo "PROMOTION_QUEUE refill 필요. 새 후보를 추가하세요."
fi
