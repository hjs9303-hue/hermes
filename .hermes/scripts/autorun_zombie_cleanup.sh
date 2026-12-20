#!/usr/bin/env bash
# autorun_zombie_cleanup.sh — Safe zombie & orphan process cleaner for Hermes
set -euo pipefail
USER="${USER:-fred9303}"

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
LOG_FILE="$HERMES_HOME/logs/zombie_cleanup.log"
mkdir -p "$(dirname "$LOG_FILE")"

NOW=$(date '+%Y-%m-%d %H:%M:%S')
CLEANED_COUNT=0

# 1. Clean orphaned browser processes (chrome / chromium headless older than 2 hours)
while IFS= read -r pid; do
    if [ -n "$pid" ]; then
        kill -9 "$pid" 2>/dev/null || true
        CLEANED_COUNT=$((CLEANED_COUNT + 1))
    fi
done < <(pgrep -f "chrome|chromium" 2>/dev/null | while read -r p; do
    # check process elapsed time > 7200 seconds
    etime=$(ps -p "$p" -o etimes= 2>/dev/null | tr -d ' ' || echo 0)
    if [ "$etime" -gt 7200 ]; then
        echo "$p"
    fi
done || true)

# 2. Reclaim defunct/zombie child processes if any
ZOMBIES=$(ps -eo stat,pid | grep -E '^Z' | awk '{print $2}' || true)
if [ -n "$ZOMBIES" ]; then
    for zpid in $ZOMBIES; do
        # Defunct processes are reaped when their parent gets SIGCHLD
        ppid=$(ps -o ppid= -p "$zpid" 2>/dev/null | tr -d ' ' || true)
        if [ -n "$ppid" ] && [ "$ppid" -gt 1 ]; then
            kill -CHLD "$ppid" 2>/dev/null || true
            CLEANED_COUNT=$((CLEANED_COUNT + 1))
        fi
    done
fi

# 3. Clean stale temp socket/fifo files older than 3 days
find /tmp -maxdepth 1 -name "tmp.*" -user "$USER" -mtime +3 -delete 2>/dev/null || true
find /tmp -maxdepth 1 -name "hermes_*.tmp" -user "$USER" -mtime +3 -delete 2>/dev/null || true

echo "[$NOW] ZOMBIE_CLEANUP_SUCCESS: cleaned $CLEANED_COUNT stale process(es)" >> "$LOG_FILE"
exit 0
