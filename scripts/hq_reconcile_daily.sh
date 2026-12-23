#!/bin/bash
# 저장소를 파일 정본에 매일 맞춘다 (2026-12-14).
S=/home/fred9303/.hermes/scripts
OUT=/home/fred9303/.hermes/hq/reconcile_last.json
python3 "$S/hq_reconcile.py" --apply > "$OUT" 2>&1
tail -1 "$OUT"
