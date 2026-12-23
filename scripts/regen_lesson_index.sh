#!/usr/bin/env bash
set -euo pipefail
cd /home/fred9303/.hermes
output=$(python3 governance/scripts/gen_lesson_index.py 2>&1)
code=$?
if [ $code -ne 0 ]; then
    echo "$output"
    exit $code
fi
