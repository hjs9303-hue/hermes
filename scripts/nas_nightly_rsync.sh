#!/usr/bin/env bash
# 2026-12-27 STRUCT-C 수리:
#   - rsync rc=24(사라진 파일)는 경고로 처리하고 계속 진행
#   - rsync 3단계(local_queue·state·dashboard)와 restic(backup·forget)을 분리 —
#     한 단계의 경고/실패가 뒤 단계를 막지 않음
#   - 1초 롤백: NIGHTLY_RSYNC_FIX_V1=0 (기존 동작 그대로)
set -euo pipefail

HERMES_ROOT="/home/fred9303/.hermes"
DEST="/mnt/nas_10tb/hermes/05_야간백업"
RESTIC_BIN="/home/fred9303/.local/bin/restic"
RESTIC_KEY="/home/fred9303/.hermes/state/.restic_key"
RESTIC_REPO="/home/fred9303/.hermes/state/restic_repo"
FIX_V1="${NIGHTLY_RSYNC_FIX_V1:-1}"

run_restic() {
  RESTIC_PASSWORD_FILE="$RESTIC_KEY" RESTIC_REPOSITORY="$RESTIC_REPO" "$RESTIC_BIN" "$@"
}

if [[ "$FIX_V1" == "0" ]]; then
  # ── 기존 동작(롤백 경로): set -e 그대로 ─────────────────────────
  mkdir -p "$DEST/local_queue" "$DEST/state" "$DEST/dashboard"
  rsync -a --timeout=60 "$HERMES_ROOT/local_queue/" "$DEST/local_queue/"
  rsync -a --timeout=60 "$HERMES_ROOT/state/" "$DEST/state/"
  rsync -a --timeout=60 "$HERMES_ROOT/services/runtime/dashboard/" "$DEST/dashboard/"
  echo "NAS_NIGHTLY_RSYNC_OK $(date -Iseconds)"
  run_restic backup "$HERMES_ROOT/scripts" "$HERMES_ROOT/state/error_immunity.json" >/dev/null 2>&1 || true
  run_restic forget --keep-daily 7 --keep-weekly 4 --prune >/dev/null 2>&1 || true
  exit 0
fi

FAIL=0
WARNED=0

sync_stage() {  # sync_stage <label> <src/> <dst>
  local label="$1" src="$2" dst="$3" rc=0
  if ! mkdir -p "$dst"; then
    echo "ERROR mkdir failed: $dst" >&2
    FAIL=1
    return 0
  fi
  rsync -a --timeout=60 "$src" "$dst/" || rc=$?
  case "$rc" in
    0)  echo "RSYNC_OK $label" ;;
    24) echo "WARN rsync rc=24 (사라진 파일) — 계속 진행: $label" >&2; WARNED=1 ;;
    *)  echo "ERROR rsync rc=$rc — 계속 진행: $label" >&2; FAIL=1 ;;
  esac
  return 0
}

if mountpoint -q /mnt/nas_10tb; then
  sync_stage "local_queue" "$HERMES_ROOT/local_queue/" "$DEST/local_queue"
  sync_stage "state" "$HERMES_ROOT/state/" "$DEST/state"
  sync_stage "dashboard" "$HERMES_ROOT/services/runtime/dashboard/" "$DEST/dashboard"
else
  echo "ERROR /mnt/nas_10tb not mounted — NAS rsync 3단계 건너뜀" >&2
  FAIL=1
fi

if [[ "$FAIL" -eq 0 ]]; then
  echo "NAS_NIGHTLY_RSYNC_OK $(date -Iseconds) warn=$WARNED"
else
  echo "NAS_NIGHTLY_RSYNC_FAIL $(date -Iseconds) warn=$WARNED" >&2
fi

# restic 암호화 스냅샷 — rsync 결과와 무관하게 항상 실행 (실패는 경고만, 기존과 동일)
rc=0
run_restic backup "$HERMES_ROOT/scripts" "$HERMES_ROOT/state/error_immunity.json" >/dev/null 2>&1 || rc=$?
if [[ "$rc" -ne 0 ]]; then echo "WARN restic backup rc=$rc" >&2; fi

rc=0
run_restic forget --keep-daily 7 --keep-weekly 4 --prune >/dev/null 2>&1 || rc=$?
if [[ "$rc" -ne 0 ]]; then echo "WARN restic forget rc=$rc" >&2; fi

exit "$FAIL"
