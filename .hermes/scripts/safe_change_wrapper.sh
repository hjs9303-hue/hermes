#!/bin/bash
# safe_change_wrapper.sh
# 용도: 변경 전 L0 스냅샷 + 변경 명령 실행 + 변경 후 검증 + 롤백 스크립트 생성
# 사용법: bash safe_change_wrapper.sh "<변경 명령>" ["검증_명령"]
# 예: bash safe_change_wrapper.sh "cp config.yaml config.yaml.new" "test -f config.yaml.new"

set -uo pipefail

SNAPSHOT_DIR="${HERMES_BACKUP_DIR:-$HOME/.hermes/backups/staging}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
SNAP_NAME="pre_change_${TIMESTAMP}"
SNAP_TAR="$SNAPSHOT_DIR/${SNAP_NAME}.tar.gz"
SNAP_SHA="$SNAPSHOT_DIR/${SNAP_NAME}.tar.gz.sha256"
ROLLBACK_SCRIPT="$SNAPSHOT_DIR/rollback_${TIMESTAMP}.sh"
MANIFEST="$SNAPSHOT_DIR/change_manifest.jsonl"

CHANGE_CMD="${1:-}"
VERIFY_CMD="${2:-}"

if [ -z "$CHANGE_CMD" ]; then
  echo "ERROR: 변경 명령이 필요합니다."
  echo "사용법: $0 \"<변경 명령>\" [\"<검증 명령>\"]"
  exit 1
fi

mkdir -p "$SNAPSHOT_DIR"

# Phase 1: 변경 전 스냅샷
echo "[$(date '+%Y-%m-%d %H:%M:%S')] SNAPSHOT_START name=$SNAP_NAME" | tee -a "$MANIFEST"
tar czf "$SNAP_TAR" \
  -C "$HOME" \
  .hermes \
  --exclude='.hermes/logs/*' \
  --exclude='.hermes/backups/*' \
  --exclude='.hermes/state/*' \
  --exclude='.hermes/cache/*' \
  --exclude='.hermes/tmp/*' \
  --exclude='.hermes/_reports/*' \
  --exclude='.hermes/_meta_loop_out/*' \
  2>/dev/null

if [ ! -f "$SNAP_TAR" ]; then
  echo "ERROR: 스냅샷 생성 실패"
  exit 1
fi

sha256sum "$SNAP_TAR" > "$SNAP_SHA"
SNAP_SHA_VAL=$(cut -d' ' -f1 "$SNAP_SHA")
SNAP_SIZE=$(du -h "$SNAP_TAR" | cut -f1)

echo "[$(date '+%Y-%m-%d %H:%M:%S')] SNAPSHOT_OK sha=$SNAP_SHA_VAL size=$SNAP_SIZE" | tee -a "$MANIFEST"

# 롤백 스크립트 생성
cat > "$ROLLBACK_SCRIPT" << ROLLBACK_EOF
#!/bin/bash
# 자동 생성 롤백 스크립트
# 생성시각: $(date '+%Y-%m-%d %H:%M:%S')
# 실행: bash $ROLLBACK_SCRIPT
set -euo pipefail
SNAP_TAR="$SNAP_TAR"
SNAP_SHA="$SNAP_SHA"
ROLLBACK_DIR="\${HOME}/.hermes/backups/_rollback_${TIMESTAMP}"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] ROLLBACK_START"
mkdir -p "\$ROLLBACK_DIR"
# 1. 현재 상태 임시 백업
tar czf "\$ROLLBACK_DIR/post_change.tar.gz" -C "\$HOME" .hermes \
  --exclude='.hermes/logs/*' --exclude='.hermes/backups/*' \
  --exclude='.hermes/state/*' --exclude='.hermes/cache/*' \
  2>/dev/null || true
# 2. 스냅샷 복구
tar xzf "\$SNAP_TAR" -C "\$HOME" 2>/dev/null
echo "[$(date '+%Y-%m-%d %H:%M:%S')] ROLLBACK_OK restored=$SNAP_NAME"
ROLLBACK_EOF

chmod +x "$ROLLBACK_SCRIPT"

# Phase 2: 변경 실행
echo "[$(date '+%Y-%m-%d %H:%M:%S')] CHANGE_START cmd=$CHANGE_CMD" | tee -a "$MANIFEST"
eval "$CHANGE_CMD"
CHANGE_RC=$?

if [ $CHANGE_RC -ne 0 ]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] CHANGE_FAILED rc=$CHANGE_RC" | tee -a "$MANIFEST"
  echo "변경 실패. 롤백: bash $ROLLBACK_SCRIPT"
  exit 2
fi

echo "[$(date '+%Y-%m-%d %H:%M:%S')] CHANGE_OK rc=$CHANGE_RC" | tee -a "$MANIFEST"

# Phase 3: 검증
if [ -n "$VERIFY_CMD" ]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] VERIFY_START cmd=$VERIFY_CMD" | tee -a "$MANIFEST"
  eval "$VERIFY_CMD"
  VERIFY_RC=$?
  if [ $VERIFY_RC -ne 0 ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] VERIFY_FAILED rc=$VERIFY_RC — 롤백 권장" | tee -a "$MANIFEST"
    echo "검증 실패. 롤백: bash $ROLLBACK_SCRIPT"
    exit 3
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] VERIFY_OK rc=$VERIFY_RC" | tee -a "$MANIFEST"
fi

# 완료
echo "[$(date '+%Y-%m-%d %H:%M:%S')] CHANGE_COMPLETE snap=$SNAP_NAME rollback=$ROLLBACK_SCRIPT"
echo ""
echo "SUCCESS"
echo "스냅샷: $SNAP_TAR"
echo "SHA256:  $SNAP_SHA_VAL"
echo "롤백:    bash $ROLLBACK_SCRIPT"
echo "매니페스트: $MANIFEST"
