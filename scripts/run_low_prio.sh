#!/usr/bin/env bash
# Run heavy batch jobs politely on 4-core N100
set -euo pipefail
if command -v ionice >/dev/null 2>&1; then
  exec nice -n 15 ionice -c3 "$@"
else
  exec nice -n 15 "$@"
fi
