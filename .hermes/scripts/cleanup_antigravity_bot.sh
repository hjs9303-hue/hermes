#!/bin/bash
# Clean up any existing antigravity bot processes before starting
BOT_NAME="$1"
if [ -z "$BOT_NAME" ]; then
    exit 1
fi

# Find and kill the entire process tree for this bot
# First, find the main python process
MAIN_PIDS=$(pgrep -f "profiles/${BOT_NAME}/bot.py" 2>/dev/null || true)

for MAIN_PID in $MAIN_PIDS; do
    # Kill the entire process group (recursive children)
    if [ -n "$MAIN_PID" ]; then
        # Kill all descendants recursively
        pkill -9 -P "$MAIN_PID" 2>/dev/null || true
        # Wait briefly for children to die
        sleep 2
        # Kill the main process
        kill -9 "$MAIN_PID" 2>/dev/null || true
    fi
done

# Also kill any agy processes that might be orphaned from this bot
# agy is started from the bot's workspace directory
pkill -f "agy.*${BOT_NAME}" 2>/dev/null || true

# Wait for processes to terminate (up to 20 seconds)
for i in {1..20}; do
    REMAINING=$(pgrep -f "profiles/${BOT_NAME}/bot.py" 2>/dev/null | wc -l)
    if [ "$REMAINING" -eq 0 ]; then
        break
    fi
    sleep 1
done

# Force kill any remaining
REMAINING_PIDS=$(pgrep -f "profiles/${BOT_NAME}/bot.py" 2>/dev/null || true)
for PID in $REMAINING_PIDS; do
    kill -9 "$PID" 2>/dev/null || true
    pkill -9 -P "$PID" 2>/dev/null || true
done

sleep 2
exit 0