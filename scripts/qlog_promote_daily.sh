#!/bin/bash
S=/home/fred9303/.hermes/scripts
OUT=/home/fred9303/.hermes/qlog_promote_last.json
python3 "$S/qlog_promote.py" --apply > "$OUT" 2>&1
tail -1 "$OUT"
