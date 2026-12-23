#!/usr/bin/env bash
set -euo pipefail
HERMES_HOME="/home/fred9303/.hermes"
# 5435 접속정보 정본: db5435.env
if [ -f "${HERMES_HOME}/runtime/config/db5435.env" ]; then
  set -a
  # shellcheck disable=SC1090
  source "${HERMES_HOME}/runtime/config/db5435.env"
  set +a
else
  echo "db5435.env not found: ${HERMES_HOME}/runtime/config/db5435.env" >&2
  exit 1
fi
if [ -z "${DB_PASSWORD:-}" ]; then
  echo "DB_PASSWORD is empty in db5435.env" >&2
  exit 1
fi
_ENCODED_PASSWORD=$(python3 - <<'PY'
import os, urllib.parse
print(urllib.parse.quote(os.environ["DB_PASSWORD"]))
PY
)
export DATABASE_URL="postgresql://${DB_USER}:${_ENCODED_PASSWORD}@${DB_HOST}:${DB_PORT}/${DB_NAME}"
export PGPASSWORD="${DB_PASSWORD}"
export PYTHONPATH="${HERMES_HOME}"
cd "${HERMES_HOME}"
# Silent on success: capture output, only emit on failure
output=$("${HERMES_HOME}/hermes-agent/.venv/bin/python3" "${HERMES_HOME}/libs/core/signal_outcome_tracker.py" 2>&1) && code=0 || code=$?
if [ $code -ne 0 ]; then
    echo "$output"
    exit $code
fi
