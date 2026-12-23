#!/usr/bin/env bash
# Generic observation JSON verification helper
# Usage: verify_obs_json.sh <report_json> [<script_path>]
set -euo pipefail

REPORT="${1:?report json path required}"
SCRIPT="${2:-}"

if [ ! -f "$REPORT" ]; then
  echo "FAIL: report not found: $REPORT"
  exit 1
fi

# 1) Parse check
python3 -m json.tool "$REPORT" > /dev/null

# 2) Field range checks (generic)
python3 -c "
import json, sys
d = json.load(open('$REPORT'))
fail = d.get('compaction_failures_1h')
if fail is not None and (not isinstance(fail, int) or fail < 0):
    sys.exit(1)
"

# 3) Known artifact check: stray bare '0' line from `grep -c || echo 0`
if grep -Eq '^[[:space:]]*0[[:space:]]*$' "$REPORT"; then
  echo "FAIL: JSON contains stray '0' line artifact"
  exit 1
fi

# 4) If script provided, rerun and compare freshness
if [ -n "$SCRIPT" ] && [ -f "$SCRIPT" ]; then
  bash "$SCRIPT"
  NEW_REPORT=$(ls -t $(dirname "$REPORT")/multiplex_obs_*.json 2>/dev/null | head -n1 || true)
  if [ -n "$NEW_REPORT" ] && [ "$NEW_REPORT" != "$REPORT" ]; then
    python3 -m json.tool "$NEW_REPORT" > /dev/null || { echo "FAIL: rerun produced invalid JSON"; exit 1; }
  fi
fi

echo "VERIFY_OK"
