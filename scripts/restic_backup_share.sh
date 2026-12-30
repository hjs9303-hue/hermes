#!/bin/bash
# restic 정기 백업 — NAS 핵심 사본을 N100 NVMe(~/restic-repo)에 이중 보관
# (261212-177 / 261213-61 / 261212-219: 지우님 2026-12-14 결정 반영 — 매일 7일·주간 4주·월간 3개월)
# 인우/ 폴더, flag, 비밀 파일(.env, auth.json, *.key)은 백업 대상에서 제외한다.
set -uo pipefail
export RESTIC_REPOSITORY="${RESTIC_REPOSITORY:-$HOME/restic-repo}"
export RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.restic-password}"
SOURCES=(
  "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
  "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습기록_백업"
  "/mnt/nas_10tb/hermes/02_투자_자산/리서치"
  "/mnt/nas_10tb/hermes/02_투자_자산/브리프"
  "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치"
  "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료"
)
LOG="$HOME/.hermes/logs/restic_backup_share.log"
MAX_LOAD="${MAX_LOAD:-12.0}"  # 261221 갈래C: 6.0은 상시 초과로 영구 건너뜀

log() { printf '%s %s\n' "$(date '+%F %T%z')" "$*" >> "$LOG"; }

# 2026-12-21 muse_2 (261221-555): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
# 261230 Astra R6: 공통 heavy_backup.lock 직렬화 — PG·4TB·nvme·offsite·3day 와 한 줄로 선다(순서 heavy fd6 → backup_src fd9).
#   롤백(1초): RESTIC_HEAVY_LOCK_V1=0 또는 BACKUP_P0_GUARD_V1=0 (전체 공통 가드와 같은 규약).
HEAVY_LOCK_FILE="${HEAVY_BACKUP_LOCK_FILE:-$HOME/.hermes/state/heavy_backup.lock}"
if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${RESTIC_HEAVY_LOCK_V1:-1}" != "0" ]; then
  mkdir -p "$(dirname "$HEAVY_LOCK_FILE")" 2>/dev/null || true
  exec 6>>"$HEAVY_LOCK_FILE"
  _hl_t0=$(date +%s)
  if ! flock -w "${RESTIC_HEAVY_WAIT_SEC:-600}" 6; then
    log "SKIP: heavy_backup.lock 대기 초과 ${RESTIC_HEAVY_WAIT_SEC:-600}s — 다른 백업 실행 중 (성공 아님, exit 75)"; exit 75
  fi
  printf '%s heavy_lock acquired owner=restic_backup_share waited=%ss lock=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$(( $(date +%s) - _hl_t0 ))" "$HEAVY_LOCK_FILE" >> "${HEAVY_LOCK_FILE}.log" 2>/dev/null || true
fi
exec 9>"$HOME/.hermes/backup_src.lock"
if ! flock -w "${BACKUP_LOCK_WAIT_SEC:-300}" 9; then
  log "SKIP: lock wait exceeded ${BACKUP_LOCK_WAIT_SEC:-300}s (다른 백업이 같은 원본을 읽는 중, 성공 아님, exit 75)"; exit 75
fi

if ! mountpoint -q /mnt/nas_10tb; then
  log "SKIP: /mnt/nas_10tb not mounted (성공 아님, exit 75)"; exit 75
fi

VALID_SOURCES=()
for s in "${SOURCES[@]}"; do
  if [ -d "$s" ]; then
    VALID_SOURCES+=("$s")
  else
    log "WARN: source missing $s"
  fi
done
if [ ${#VALID_SOURCES[@]} -eq 0 ]; then
  log "SKIP: no valid sources (성공 아님, exit 75)"; exit 75
fi

LOAD1=$(cut -d' ' -f2 /proc/loadavg)  # 261224 GATEFIX: load5
if awk -v l="$LOAD1" -v m="$MAX_LOAD" 'BEGIN{exit !(l>m)}'; then
  log "SKIP: load5 ${LOAD1} > ${MAX_LOAD} (성공 아님, exit 75)"; exit 75
fi

# 261229 BACKUP_SPLIT_RESUME_V1 (261229-206/218 흡수, 261228-144 후속):
#   뿌리: 원본 6곳을 스냅샷 1개로 묶어 30분 제한에 끊기면 완료분이 없어 재시도가 전체 재스캔.
#   수리: 공유는 하위 항목을 6조각으로, 나머지는 원본별로 나눠 조각마다 스냅샷을 확정한다.
#   재시도는 20시간 내 완료 조각을 건너뛰고 남은 조각만 이어간다. 예산(기본 25분)을 넘기면
#   새 조각을 시작하지 않고 부분실패로 끝내 다음 회차가 이어받는다. 정리는 예산이 남을 때만.
#   롤백: BACKUP_SPLIT_RESUME_V1=0 (종전 단일 스냅샷), 잠금 대기는 BACKUP_LOCK_WAIT_SEC.
SPLIT_V1="${BACKUP_SPLIT_RESUME_V1:-1}"
BUDGET_SEC="${BACKUP_BUDGET_SEC:-1500}"
FRESH_SEC="${BACKUP_FRESH_SEC:-72000}"
START_EPOCH=$(date +%s)
# 261229 슬롯4: 나스자료_자동분석 원본 제외(롤백 RESTIC_EXCLUDE_AUTODIGEST_RAW_V1=0)
if [ "${RESTIC_EXCLUDE_AUTODIGEST_RAW_V1:-1}" != "0" ]; then
  _AUTODIGEST_EXCL=(--exclude='나스자료_자동분석')
else
  _AUTODIGEST_EXCL=()
fi
EXCLUDES=(--exclude='인우' --exclude='flag' --exclude='.env' --exclude='auth.json'
  --exclude='*.key' --exclude='.__smb*' --exclude='.DS_Store' --exclude='._*' --exclude='~$*'
  --exclude='__pycache__' --exclude='*.pyc' --exclude='node_modules'
  --exclude='.pytest_cache' --exclude='.mypy_cache'
  --exclude='*.tmp' --exclude='*.log' --exclude='*.bak*' --exclude='queue_metrics.jsonl'
  # 261229 슬롯4: 나스자료_자동분석 원본(평면 324,933개 파일·341MB, 공유/아카이브/2026-12-25_나스자료_자동분석/원본)
  #   은 CIFS readdir 이 수십 초~분 단위로 막혀 share5 스캔이 25분 예산을 매번 넘기고 타임아웃·실패·재시작
  #   알림 루프의 뿌리였다. 같은 아카이브 폴더에 tar.gz(62.5MB, sha256 검증·324,933항목)와 INDEX_261225.jsonl.gz
  #   가 이미 백업 대상으로 남으므로 원본 제외로 백업 범위 손실 0(원본은 3개 소스 폴더에서 재생성 가능).
  "${_AUTODIGEST_EXCL[@]}")
TAGS=(--tag scheduled-261213-61 --tag n100-offnas-261212-219)

if [ "$SPLIT_V1" = "0" ]; then
  log "START backup sources=${#VALID_SOURCES[@]} load=$LOAD1 (split=off rollback)"
  restic backup "${VALID_SOURCES[@]}" "${EXCLUDES[@]}" "${TAGS[@]}" \
    --host n100 --one-file-system --quiet >> "$LOG" 2>&1
  rc=$?
  case "$rc" in
    0) log "BACKUP OK" ;;
    3) log "BACKUP OK(with unreadable-file warning, rc=3)" ;;
    *) log "BACKUP FAIL rc=$rc"; exit "$rc" ;;
  esac
  if restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 3 --prune --quiet >> "$LOG" 2>&1; then
    log "FORGET/PRUNE OK"
  else
    log "FORGET/PRUNE FAIL rc=$?"; exit 1
  fi
  log "DONE"; exit 0
fi

UNIT_LABELS=(); UNIT_PATHS=()
for idx in "${!VALID_SOURCES[@]}"; do
  src="${VALID_SOURCES[$idx]}"
  if [ "$(basename "$src")" = "공유" ] && [ "${BACKUP_SHARE_BUCKETS:-6}" -gt 1 ]; then
    buckets="${BACKUP_SHARE_BUCKETS:-6}"
    declare -a bucket_paths=()
    shopt -s nullglob dotglob
    for entry in "$src"/*; do
      base="$(basename "$entry")"
      case "$base" in
        인우|flag|.env|auth.json|*.key|.__smb*|.DS_Store|._*|'~$'*) continue ;;
      esac
      b=$(( $(printf %s "$base" | cksum | cut -d' ' -f1) % buckets ))
      bucket_paths[$b]+="$entry"$'\n'
    done
    shopt -u dotglob
    for b in "${!bucket_paths[@]}"; do
      UNIT_LABELS+=("share$b"); UNIT_PATHS+=("${bucket_paths[$b]}")
    done
  else
    UNIT_LABELS+=("src$idx"); UNIT_PATHS+=("$src")
  fi
done

# 261229-623 (261230): restic snapshots --latest 1 은 (host, paths) 묶음마다 1개를 돌려준다.
#   경로 목록이 회차마다 달라지면 오래된 묶음이 snaps[0] 에 와서, 신선한 스냅샷이 있어도 매번 재스캔했다
#   (261230 08:09 회차 done=11 fresh=0 실측). 돌려받은 것 전부 중 가장 최신 시각으로 판정한다.
#   롤백: RESTIC_UNIT_FRESH_MAX_V1=0 → 예전 snaps[0] 판정.
unit_fresh() {
  restic snapshots --no-lock --json --tag "split-$1" --latest 1 2>/dev/null \
    | FRESH_SEC="$FRESH_SEC" RESTIC_UNIT_FRESH_MAX_V1="${RESTIC_UNIT_FRESH_MAX_V1:-1}" python3 -c '
import json, os, sys, datetime
try:
    snaps = json.load(sys.stdin)
    if isinstance(snaps, dict):
        snaps = [snaps]
    if os.environ.get("RESTIC_UNIT_FRESH_MAX_V1", "1") == "0":
        times = [datetime.datetime.fromisoformat(snaps[0]["time"].replace("Z", "+00:00"))]
    else:
        times = [datetime.datetime.fromisoformat(s["time"].replace("Z", "+00:00")) for s in snaps]
    if not times:
        sys.exit(1)
    t = max(times)
except Exception:
    sys.exit(1)
age = (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds()
sys.exit(0 if age < float(os.environ["FRESH_SEC"]) else 1)
'
}

total=${#UNIT_LABELS[@]}
done_n=0; fresh_n=0; fail_n=0; defer_n=0
log "START backup units=$total sources=${#VALID_SOURCES[@]} load=$LOAD1 budget=${BUDGET_SEC}s"
for i in "${!UNIT_LABELS[@]}"; do
  label="${UNIT_LABELS[$i]}"
  elapsed=$(( $(date +%s) - START_EPOCH ))
  remaining=$(( BUDGET_SEC - elapsed ))
  if [ "$remaining" -lt "${BACKUP_MIN_UNIT_SEC:-120}" ]; then
    defer_n=$(( total - i ))
    log "DEFER remaining_units=$defer_n budget_exhausted elapsed=${elapsed}s (다음 재시도가 완료 조각 건너뛰고 이어감)"
    break
  fi
  if unit_fresh "$label"; then
    fresh_n=$(( fresh_n + 1 ))
    log "REUSE unit=$label fresh_snapshot_skip"
    continue
  fi
  paths=()
  while IFS= read -r line; do [ -n "$line" ] && paths+=("$line"); done <<< "${UNIT_PATHS[$i]}"
  log "START unit=$label paths=${#paths[@]} remaining_budget=${remaining}s"
  timeout -k 30 "${remaining}s" restic backup "${paths[@]}" "${EXCLUDES[@]}" "${TAGS[@]}" \
    --tag "split-$label" --host n100 --one-file-system --quiet >> "$LOG" 2>&1
  rc=$?
  case "$rc" in
    0|3) done_n=$(( done_n + 1 )); log "UNIT OK unit=$label rc=$rc" ;;
    124|137)
      fail_n=$(( fail_n + 1 )); defer_n=$(( total - i - 1 ))
      log "UNIT TIMEOUT unit=$label budget=${remaining}s (완료 조각 재사용, 이 조각만 다음 재시도)"
      break ;;
    *) fail_n=$(( fail_n + 1 )); log "UNIT FAIL unit=$label rc=$rc" ;;
  esac
done

if [ "$fail_n" -gt 0 ] || [ "$defer_n" -gt 0 ]; then
  log "BACKUP PARTIAL done=$done_n fresh=$fresh_n failed=$fail_n deferred=$defer_n total=$total"
  exit 1
fi
log "BACKUP OK done=$done_n fresh=$fresh_n total=$total"

elapsed=$(( $(date +%s) - START_EPOCH ))
if [ "$elapsed" -lt $(( BUDGET_SEC - 300 )) ]; then
  if restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 3 --prune --quiet >> "$LOG" 2>&1; then
    log "FORGET/PRUNE OK"
  else
    log "FORGET/PRUNE FAIL rc=$?"; exit 1
  fi
else
  log "PRUNE DEFER elapsed=${elapsed}s (백업 성공, 정리는 다음 회차)"
fi
log "DONE"
