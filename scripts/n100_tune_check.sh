#!/usr/bin/env bash
set -euo pipefail
# N100_TUNE_V1: 읽기 전용 실측 점검 (delete=0) — 261223-58 반영
FLAG="${N100_TUNE_V1:-1}"
if [[ "$FLAG" == "0" ]]; then echo '{"status":"disabled","flag":"N100_TUNE_V1=0"}'; exit 0; fi
LOADAVG=$(cat /proc/loadavg 2>/dev/null || echo "0 0 0")
SWAPPINESS=$(cat /proc/sys/vm/swappiness 2>/dev/null || echo "unknown")
FREE_MEM=$(free -h 2>/dev/null | awk '/Mem:/ {print "used="$3" avail="$7}' || echo "unknown")
FREE_SWAP=$(free -h 2>/dev/null | awk '/Swap:/ {print "used="$3" total="$2}' || echo "unknown")
FTS_DB="/home/fred9303/.hermes/data/nvme_fts_index.db"
FTS="missing"
if [[ -f "$FTS_DB" ]]; then FTS=$(python3 -c "import sqlite3;c=sqlite3.connect('$FTS_DB');print(c.execute('SELECT COUNT(*) FROM docs_fts').fetchone()[0])" 2>/dev/null || echo error); fi
DISK=$(df -h / 2>/dev/null | awk 'NR==2 {print "used="$3" avail="$4" pct="$5}' || echo "unknown")
echo "loadavg=${LOADAVG} swappiness=${SWAPPINESS} mem=[${FREE_MEM}] swap=[${FREE_SWAP}] disk=[${DISK}] fts_docs=${FTS}"
