#!/usr/bin/env bash
set -euo pipefail

SCRIPT_NAME="${1:-}"
shift || true

if [ -z "$SCRIPT_NAME" ]; then
    echo "Usage: cron_wrapper.sh <script_name> [args...]" >&2
    exit 1
fi

# Find script in active search paths
find_script() {
    local search_name="$1"
    local dirs=(
        "$HOME/.hermes/profiles/supervisor_bot/scripts"
        "$HOME/.hermes/scripts"
        "$HOME/.hermes/profiles/jiwoo_hermes_bot/scripts"
        "$HOME/.hermes/profiles/jiwoo_investing_bot/scripts"
    )
    for d in "${dirs[@]}"; do
        if [ -f "$d/$search_name" ]; then
            echo "$d/$search_name"
            return 0
        fi
    done
    return 1
}

SCRIPT_PATH="$(find_script "$SCRIPT_NAME")"
if [ -z "$SCRIPT_PATH" ]; then
    echo "BLOCKED: script '$SCRIPT_NAME' not found in active search paths" >&2
    exit 1
fi

# Verify script is executable when needed
if [ ! -x "$SCRIPT_PATH" ]; then
    echo "BLOCKED: script '$SCRIPT_PATH' is not executable" >&2
    exit 1
fi

# Run script and capture output
OUTPUT_FILE=$(mktemp)
"$SCRIPT_PATH" "$@" >"$OUTPUT_FILE" 2>&1 || true
EXIT_CODE=$?

# Save evidence
EVIDENCE_DIR="$HOME/.hermes/governance/evidence/cron"
mkdir -p "$EVIDENCE_DIR"
TIMESTAMP=$(date -u +"%Y%m%dT%H%M%SZ")
EVIDENCE_FILE="$EVIDENCE_DIR/${SCRIPT_NAME%.*}_${TIMESTAMP}.json"

python3 -c "
import json
from pathlib import Path
output = Path('$OUTPUT_FILE').read_text(errors='ignore') if Path('$OUTPUT_FILE').exists() else ''
evidence = {
    'ts': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'script': '$SCRIPT_NAME',
    'script_path': '$SCRIPT_PATH',
    'exit_code': $EXIT_CODE,
    'output': output,
}
Path('$EVIDENCE_FILE').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
"
rm -f "$OUTPUT_FILE"

# Deliver original output
cat "$EVIDENCE_FILE" | python3 -c "import json,sys; print(json.load(sys.stdin).get('output',''))"
exit $EXIT_CODE
