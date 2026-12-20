#!/usr/bin/env bash
set -euo pipefail
HERMES_BASE="/home/fred9303/.hermes"
FAIL=0
if [ ! -d "$HERMES_BASE/skills" ]; then
  echo "FAIL quality skills dir missing"
  FAIL=1
fi
if [ ! -d "$HERMES_BASE/resources/state/memories/active" ]; then
  echo "FAIL quality memory dir missing"
  FAIL=1
fi
if [ ! -d "$HERMES_BASE/governance/DECISION" ]; then
  echo "FAIL quality decisions dir missing"
  FAIL=1
fi
if [ "$FAIL" -eq 0 ]; then
  echo "OK quality"
fi
exit "$FAIL"
