#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$SCRIPT_DIR/../shared/scripts/session_end_auto_verify.py"
if [[ -f "$PY" ]]; then
  exec python3 "$PY" "${1:-}"
else
  echo "MISSING_VERIFY_SCRIPT: $PY" >&2
  exit 1
fi
