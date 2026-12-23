#!/bin/bash
PID_FILE="/tmp/nvidia_upgrade_daemon.pid"
LOG_FILE="/home/fred9303/.hermes/scripts/knowledge_base/nvidia_upgrade.log"

# Check if already running
if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if ps -p "$PID" > /dev/null 2>&1; then
        echo "Already running with PID $PID"
        exit 0
    fi
fi

nohup python3 -u /home/fred9303/.hermes/scripts/knowledge_base/run_nvidia_full_batch_upgrade.py >> "$LOG_FILE" 2>&1 &
NEW_PID=$!
echo "$NEW_PID" > "$PID_FILE"
echo "Started NVIDIA daemon with PID $NEW_PID"
