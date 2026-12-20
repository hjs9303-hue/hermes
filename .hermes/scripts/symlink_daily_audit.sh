#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-python3}"
LOG_DIR="/home/fred9303/.hermes/logs/symlink_audit"
mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/daily_audit_$(date +%Y%m%d).log"

"$PYTHON" /home/fred9303/.hermes/scripts/ssot_symlink_audit.py 2>&1 | tee "$LOG_FILE"
exit ${PIPESTATUS[0]}
