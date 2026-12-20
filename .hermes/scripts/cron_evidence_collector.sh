#!/bin/bash
# cron_evidence_collector.sh — 크론 실행 후 증거 수집
# 용도: 각 크론 job 실행 후 실제 산출물/로그를 evidence dir에 기록
# 운영 원칙: 수정 없이 기록만 한다. 검증은 별도 스크립트가 수행.

set -euo pipefail

EVIDENCE_DIR="${HERMES:-/home/fred9303/.hermes}/governance/evidence/cron"
JOB_NAME="${CRON_JOB_NAME:-unknown}"
RUN_TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
mkdir -p "$EVIDENCE_DIR/runs"

OUT="$EVIDENCE_DIR/runs/${JOB_NAME}_${RUN_TS}.json"

# 수집 항목
SCRIPT="${CRON_SCRIPT:-}"
WORKDIR="${CRON_WORKDIR:-}"
EXIT_CODE="${CRON_EXIT_CODE:-0}"
STDOUT_SIZE=0
STDERR_TAIL=""

if [ -n "${CRON_STDOUT_FILE:-}" ] && [ -f "$CRON_STDOUT_FILE" ]; then
    STDOUT_SIZE=$(wc -c < "$CRON_STDOUT_FILE" 2>/dev/null || echo 0)
    STDERR_TAIL=$(tail -c 500 "$CRON_STDOUT_FILE" 2>/dev/null || echo "")
fi

# 증거 파일 작성
cat > "$OUT" <<JSON
{
  "job_name": "$JOB_NAME",
  "run_ts": "$RUN_TS",
  "exit_code": $EXIT_CODE,
  "script": "$SCRIPT",
  "workdir": "$WORKDIR",
  "stdout_bytes": $STDOUT_SIZE,
  "stderr_tail": "$STDERR_TAIL",
  "status": "collected"
}
JSON

echo "evidence=$OUT"
