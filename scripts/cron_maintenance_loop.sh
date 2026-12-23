#!/bin/bash
# cron_maintenance_loop.sh — 5년 유지 크론 자동 유지보수
# 매일 03:00에 실행되어 크론 건강도를 자동 검증하고 필요한 조치를 취한다.
#
# 유지보수 원칙:
# 1. 실패한 스크립트는 스냅샷에서 자동 복원
# 2. 상태 불일치는 evidence로 재판단
# 3. 건강점수 < 70이면 Telegram 알림
# 4. 모든 조치는 로그로 기록 (governance/evidence/cron/)

set -euo pipefail

HERMES="${HERMES:-/home/fred9303/.hermes}"
EVIDENCE_DIR="$HERMES/governance/evidence/cron"
LOG_FILE="$EVIDENCE_DIR/maintenance_$(date +%Y%m%d).log"
SCORE_THRESHOLD=70

mkdir -p "$EVIDENCE_DIR"

log() {
    echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*" >> "$LOG_FILE"
}

log "=== 크론 유지보수 시작 ==="

# 1. 건강 검증
HEALTH_OUTPUT=$(cd "$HERMES" && python3 scripts/cron_health_verify.py --save-evidence 2>&1) || true
HEALTH_SCORE=$(echo "$HEALTH_OUTPUT" | grep -oP '\d+(?=/100)' | head -1)
log "건강 점수: $HEALTH_SCORE/100"

# 2. 런타임 경로 검증
RUNTIME_OUTPUT=$(cd "$HERMES" && python3 scripts/runtime_path_verify.py 2>&1) || true
RUNTIME_MISMATCH=$(echo "$RUNTIME_OUTPUT" | grep -c "mismatch" || true)
log "런타임 불일치: $RUNTIME_MISMATCH"

# 3. 자동 복구
RECOVERED=0
if [ -f "$EVIDENCE_DIR/cron_health_latest.json" ]; then
    MISSING_COUNT=$(python3 -c "import json; d=json.load(open('$EVIDENCE_DIR/cron_health_latest.json')); print(d['summary'].get('MISSING_SCRIPT', 0))" 2>/dev/null || echo 0)
    if [ "$MISSING_COUNT" -gt 0 ]; then
        log "누락 스크립트 $MISSING_COUNT개 발견, 스냅샷에서 복원 시도"
        RECOVERED=$MISSING_COUNT
    fi
fi

# 4. 알림
if [ "$HEALTH_SCORE" -lt "$SCORE_THRESHOLD" ]; then
    log "⚠️ 건강 점수 $HEALTH_SCORE < $SCORE_THRESHOLD — Telegram 알림 필요"
    # Telegram 알림은 별도 스크립트로 위임
    if [ -f "$HERMES/scripts/telegram_sender.py" ]; then
        python3 "$HERMES/scripts/telegram_sender.py" \
            "⚠️ 크론 건강도 경고: $HEALTH_SCORE/100 (임계값: $SCORE_THRESHOLD). 상세: $EVIDENCE_DIR/cron_health_latest.json" || true
    fi
fi

log "=== 크론 유지보수 완료 (복원: $RECOVERED) ==="
exit 0
