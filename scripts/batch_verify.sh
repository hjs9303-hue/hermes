#!/usr/bin/env bash
set -euo pipefail
# batch_verify: run multiple verification commands in one call
# Usage: batch_verify.sh "cmd1" "cmd2" ...
if [ $# -eq 0 ]; then
  echo "Usage: batch_verify.sh <check1> <check2> ..."
  exit 1
fi
FAIL=0
for check in "$@"; do
  echo "=== $check ==="
  if eval "$check" 2>&1; then
    echo "PASS: $check"
  else
    echo "FAIL: $check"
    FAIL=1
  fi
done
exit $FAIL
