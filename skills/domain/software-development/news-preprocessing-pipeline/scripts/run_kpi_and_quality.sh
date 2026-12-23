#!/usr/bin/env bash
set -euo pipefail

export DATABASE_URL="postgresql://hermes:hermes@127.0.0.1:5434/hermes"
export PGPASSWORD="hermes"
BOT_VENV="/home/fred9303/bot/venv/bin/python"
KPI_SCRIPT="/home/fred9303/bot/scripts/daily_kpi_report.py"
QUALITY_SCRIPT="/home/fred9303/bot/scripts/keyword_quality_report.py"
LOG_DIR="/home/fred9303/.hermes/runtime/logs/news_pipeline"
mkdir -p "$LOG_DIR"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] ===== KPI Report ====="
"$BOT_VENV" "$KPI_SCRIPT" 2>"$LOG_DIR/kpi_stderr.log" | tee "$LOG_DIR/kpi_stdout.log"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] ===== Quality Report ====="
"$BOT_VENV" "$QUALITY_SCRIPT" 2>"$LOG_DIR/quality_stderr.log" | tee "$LOG_DIR/quality_stdout.log"

echo "[$(date '+%Y-%m-%d %H:%M:%S')] ===== DONE ====="
