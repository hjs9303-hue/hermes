#!/bin/bash
# Compatibility wrapper. Canonical implementation: scripts/telegram_probe.py.
RESULT=$(python3 /home/fred9303/.hermes/scripts/telegram_probe.py)
echo "$RESULT"
python3 -c 'import json,sys; raise SystemExit(0 if json.load(sys.stdin).get("status") == "PASS" else 1)' <<<"$RESULT"
