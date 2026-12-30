#!/usr/bin/env bash
# 2026-12-27 STRUCT-C 수리:
#   - rsync rc=24(사라진 파일)는 경고로 처리하고 계속 진행
#   - rsync 3단계(local_queue·state·dashboard)와 restic(backup·forget)을 분리 —
#     한 단계의 경고/실패가 뒤 단계를 막지 않음
#   - 1초 롤백: NIGHTLY_RSYNC_FIX_V1=0 (기존 동작 그대로)
# 2026-12-29 검사코어-2 수리:
#   - restic backup·forget 실패도 FAIL=1 로 반영 → 최종 exit 1 (전에는 경고만 찍고 exit 0)
#   - restic 에 --retry-lock 5m, 출력(stderr 포함)은 logs/nas_rsync_restic.log 에 남김
# 2026-12-30 슬롯2: restic forget 에 --group-by host 추가(그룹 분열로 제거 0 → 6.20GiB 누적 수리).
#   롤백(1초): RESTIC_GROUP_HOST_V1=0
set -euo pipefail

HERMES_ROOT="/home/fred9303/.hermes"
DEST="/mnt/nas_10tb/hermes/05_야간백업"
RESTIC_BIN="/home/fred9303/.local/bin/restic"
RESTIC_KEY="/home/fred9303/.hermes/state/.restic_key"
RESTIC_REPO="/home/fred9303/.hermes/state/restic_repo"
RESTIC_LOG="$HERMES_ROOT/logs/nas_rsync_restic.log"
RESTIC_RETRY_LOCK="5m"
FIX_V1="${NIGHTLY_RSYNC_FIX_V1:-1}"

# 261230 슬롯2: restic forget 기본 그룹(host,paths)은 스냅샷마다 paths 구성이 달라 그룹이 쪼개져
#   제거 0 → prune 미실행 → 미참조 팩 6.20GiB 누적. --group-by host 로 묶어 노후 스냅샷을 실제 제거.
#   롤백(1초): RESTIC_GROUP_HOST_V1=0
GROUP_HOST_ARGS=()
if [[ "${RESTIC_GROUP_HOST_V1:-1}" != "0" ]]; then
  GROUP_HOST_ARGS=(--group-by host)
fi

run_restic() {
  RESTIC_PASSWORD_FILE="$RESTIC_KEY" RESTIC_REPOSITORY="$RESTIC_REPO" "$RESTIC_BIN" "$@"
}

log_restic() {  # restic 출력(stdout+stderr)을 로그 파일에 append
  mkdir -p "$(dirname "$RESTIC_LOG")" 2>/dev/null || true
  echo "=== $(date -Iseconds) restic $*" >> "$RESTIC_LOG" 2>/dev/null || true
  run_restic "$@" >> "$RESTIC_LOG" 2>&1
}

if [[ "$FIX_V1" == "0" ]]; then
  # ── 기존 동작(롤백 경로): set -e 그대로 ─────────────────────────
  mkdir -p "$DEST/local_queue" "$DEST/state" "$DEST/dashboard"
  rsync -a --timeout=60 "$HERMES_ROOT/local_queue/" "$DEST/local_queue/"
  rsync -a --timeout=60 "$HERMES_ROOT/state/" "$DEST/state/"
  rsync -a --timeout=60 "$HERMES_ROOT/services/runtime/dashboard/" "$DEST/dashboard/"
  echo "NAS_NIGHTLY_RSYNC_OK $(date -Iseconds)"
  run_restic backup "$HERMES_ROOT/scripts" "$HERMES_ROOT/state/error_immunity.json" >/dev/null 2>&1 || echo "WARN rollback-path restic backup rc=$? (NIGHTLY_RSYNC_FIX_V1=0)" >&2
  run_restic forget --keep-daily 7 --keep-weekly 4 --prune >/dev/null 2>&1 || echo "WARN rollback-path restic forget rc=$? (NIGHTLY_RSYNC_FIX_V1=0)" >&2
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

# restic 암호화 스냅샷 — rsync 결과와 무관하게 항상 실행.
# 구조개선-60: restic rc=11(저장소 잠금)은 오래된 stale lock 때문에 난다 —
#   한 번 unlock 하고 1회만 다시 시도한다(롤백: RESTIC_LOCK_RETRY_V1=0).
# 검사코어-2(261229): 실패는 WARN 만 찍지 않고 FAIL=1 로 반영해 최종 exit 1.
LOCK_RETRY="${RESTIC_LOCK_RETRY_V1:-1}"
rc=0
log_restic backup --retry-lock "$RESTIC_RETRY_LOCK" "$HERMES_ROOT/scripts" "$HERMES_ROOT/state/error_immunity.json" || rc=$?
if [[ "$rc" -eq 11 && "$LOCK_RETRY" != "0" ]]; then
  echo "WARN restic backup rc=11 (잠금) — stale lock 정리 후 1회 재시도" >&2
  log_restic unlock || true
  rc=0
  log_restic backup --retry-lock "$RESTIC_RETRY_LOCK" "$HERMES_ROOT/scripts" "$HERMES_ROOT/state/error_immunity.json" || rc=$?
fi
if [[ "$rc" -ne 0 ]]; then echo "WARN restic backup rc=$rc" >&2; FAIL=1; fi

rc=0
log_restic forget --retry-lock "$RESTIC_RETRY_LOCK" "${GROUP_HOST_ARGS[@]}" --keep-daily 7 --keep-weekly 4 --prune || rc=$?
if [[ "$rc" -eq 11 && "$LOCK_RETRY" != "0" ]]; then
  echo "WARN restic forget rc=11 (잠금) — stale lock 정리 후 1회 재시도" >&2
  log_restic unlock || true
  rc=0
  log_restic forget --retry-lock "$RESTIC_RETRY_LOCK" "${GROUP_HOST_ARGS[@]}" --keep-daily 7 --keep-weekly 4 --prune || rc=$?
fi
if [[ "$rc" -ne 0 ]]; then echo "WARN restic forget rc=$rc" >&2; FAIL=1; fi

# 261229 master44_s4: 백업 빈 날짜 자동 감시 — 어제까지 최근 7일(스냅샷 시작일 이후) 달력 결번을 찾아 경고+실패로 연결.
#   결번이 있으면 FAIL=1 → 허브 회로차단기가 연속 2회에 Apprise 알림(기존 알림 경로 재사용, 새 알림장치 0).
#   롤백(1초): RESTIC_GAP_WATCH_V1=0
# 261230 S4 수리: 12-25(Permission denied)·12-26/28(rsync rc=24)로 비었던 과거 결번은 원인 수리 완료,
#   감시 기준일 state/restic_gap_watch_since(YYYY-MM-DD) 이후의 빈 날짜만 FAIL 로 본다.
#   (기준일 파일 없으면 기존처럼 스냅샷 시작일부터 감시 · 기준일보다 과거 날짜는 이미 조사·수리된 결번)
GAP_WATCH="${RESTIC_GAP_WATCH_V1:-1}"
if [[ "$GAP_WATCH" != "0" ]]; then
  GAP_OUT="$( { RESTIC_PASSWORD_FILE="$RESTIC_KEY" RESTIC_REPOSITORY="$RESTIC_REPO" "$RESTIC_BIN" snapshots --no-lock --json 2>/dev/null || echo "[]"; } | python3 -c '
import sys, json, datetime
try: snaps = json.load(sys.stdin)
except Exception: snaps = []
dates = sorted({str(s.get("time") or "")[:10] for s in (snaps or []) if isinstance(s, dict) and str(s.get("time") or "")[:10]})
if not dates:
    print("NO_SNAPSHOTS"); raise SystemExit(0)
today = datetime.datetime.now().astimezone().date()
first = datetime.date.fromisoformat(dates[0])
try:
    _since = open("/home/fred9303/.hermes/state/restic_gap_watch_since").read().strip()[:10]
except Exception: _since = ""
if _since: first = max(first, datetime.date.fromisoformat(_since))
lo = max(first, today - datetime.timedelta(days=7))
miss = []
d = lo
while d < today:
    if d.isoformat() not in dates: miss.append(d.isoformat())
    d += datetime.timedelta(days=1)
print(("MISSING:" + ",".join(miss)) if miss else "OK")
' 2>/dev/null || true )"
  if [[ "$GAP_OUT" == "NO_SNAPSHOTS" ]]; then
    echo "WARN restic 스냅샷 0건 — 빈 날짜 감시 불가" >&2
  elif [[ "$GAP_OUT" == MISSING:* ]]; then
    echo "WARN restic 스냅샷 빈 날짜: ${GAP_OUT#MISSING:} — 백업 점검 필요" >&2
    FAIL=1
  fi
fi

if [[ "$FAIL" -eq 0 ]]; then
  echo "NAS_NIGHTLY_RSYNC_OK $(date -Iseconds) warn=$WARNED"
else
  echo "NAS_NIGHTLY_RSYNC_FAIL $(date -Iseconds) warn=$WARNED" >&2
fi

exit "$FAIL"
