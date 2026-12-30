#!/usr/bin/env bash
set -euo pipefail
# 261230 P0: 공통 가드 헬퍼(flock·.partial·심링크 계약). 롤백: BACKUP_P0_GUARD_V1=0
source /home/fred9303/.hermes/scripts/backup_lib.sh
# 2026-12-21 muse_2 (261221-75): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
# 2026-12-21 keyring_4 (261221-75): 실행 시간 계측·30분 초과 경고·마지막 결과 기록 추가.
# 2026-12-23 (261223-CORE-049): core·immich·shared 3모듈 분리 및 모듈별 상태 기록(backup_modules_status.json) 추가.
#   BACKUP_MOD_049=0 설정 시 기존 단일 잠금/단일 흐름으로 즉시 롤백된다.
T0=$SECONDS
# 261228 슬롯1: systemd 유닛 밖(직접 실행)에서도 백업이 CPU·I/O 를 양보하도록 자체 우선순위를 낮춘다.
#   (롤백: HERMES_4TB_SELF_NICE=0) 이미 유닛 Nice=19·IOSchedulingClass=idle 이면 그대로 유지된다.
if [[ "${HERMES_4TB_SELF_NICE:-1}" != "0" ]]; then
  renice -n 19 -p $$ >/dev/null 2>&1 || true
  ionice -c3 -p $$ >/dev/null 2>&1 || true
fi
T_START=$(date '+%Y-%m-%d %H:%M:%S')
HERMES_BASE="/home/fred9303/.hermes"
STATE_FILE="$HERMES_BASE/state/hermes_4tb_backup.last"
MODULE_STATUS_FILE="$HERMES_BASE/state/backup_modules_status.json"
mkdir -p "$(dirname "$STATE_FILE")" 2>/dev/null || true

BACKUP_MOD_049="${BACKUP_MOD_049:-1}"
DEST_ROOT="/mnt/nas_4tb/hermes_backup/daily"
WEEKLY_ROOT="/mnt/nas_4tb/hermes_backup/weekly_media"
DRY_FLAG=""
MODE="daily"
MODULE=""

if [[ "${ARCH_5Y_34_V1:-1}" == "0" ]]; then
  MODE="all"
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_FLAG="--dry-run"; shift ;;
    --mode=daily) MODE="daily"; shift ;;
    --mode=weekly) MODE="weekly"; shift ;;
    --mode=all) MODE="all"; shift ;;
    --module)
      if [[ $# -lt 2 ]]; then
        echo "[hermes_4tb_backup] ERROR: --module requires an argument (core|immich|shared|all)" >&2
        exit 2
      fi
      MODULE="$2"; shift 2 ;;
    --module=*) MODULE="${1#--module=}"; shift ;;
    *) shift ;;
  esac
done

write_state() {  # write_state <rc> <total_seconds>
  if [[ -n "$DRY_FLAG" ]]; then
    return 0
  fi
  printf 'started=%s\nfinished=%s\nseconds=%s\nrc=%s\n' \
    "$T_START" "$(date '+%Y-%m-%d %H:%M:%S')" "$2" "$1" > "$STATE_FILE" 2>/dev/null || true
}

update_module_status() {  # update_module_status <module> <rc> <duration_sec>
  local mod="$1" rc="$2" dur="$3"
  if [[ -n "$DRY_FLAG" ]]; then
    return 0
  fi
  python3 - "$MODULE_STATUS_FILE" "$mod" "$rc" "$dur" <<'PY' 2>/dev/null || true
import datetime
import fcntl
import json
import os
import sys
import tempfile

path, mod, rc_s, dur_s = sys.argv[1:5]
rc = int(rc_s)
dur = int(dur_s)
now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
status = "ok" if rc == 0 else ("skip" if rc == 75 else "fail")

os.makedirs(os.path.dirname(path), exist_ok=True)
lock_path = path + ".lock"
with open(lock_path, "w", encoding="utf-8") as lf:
    fcntl.flock(lf, fcntl.LOCK_EX)
    data = {"updated_at": now, "modules": {}}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            pass
    modules = data.setdefault("modules", {})
    prev = modules.get(mod, {})
    if not isinstance(prev, dict):
        prev = {}
    entry = {
        "last_run_at": now,
        "last_duration_sec": dur,
        "last_rc": rc,
        "status": status,
        "last_success_at": prev.get("last_success_at"),
        "last_success_duration_sec": prev.get("last_success_duration_sec"),
    }
    if rc == 0:
        entry["last_success_at"] = now
        entry["last_success_duration_sec"] = dur
    modules[mod] = entry
    data["updated_at"] = now
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp_mod_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            json.dump(data, tf, ensure_ascii=False, indent=2)
            tf.write("\n")
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
PY
}

stage() {  # stage <name> — 경과 초를 남긴다
  echo "[hermes_4tb_backup] elapsed=$((SECONDS-T0))s after $1"
}

if ! mountpoint -q /mnt/nas_4tb; then
  echo "[hermes_4tb_backup] ERROR: /mnt/nas_4tb is not mounted" >&2
  write_state 1 $((SECONDS-T0))
  exit 1
fi

# 261230 P0: 공통 heavy_backup.lock 직렬화 — PG DR(2.7GB)·nvme·offsite 와 동시 쓰기 경합 차단
#   대기 초과 시 SKIP 로그 + rc=75(오케스트레이터 skip_lock). 롤백: HERMES_4TB_HEAVY_LOCK_V1=0
if [[ "${BACKUP_P0_GUARD_V1:-1}" != "0" && "${HERMES_4TB_HEAVY_LOCK_V1:-1}" != "0" ]]; then
  _hl_t0=$SECONDS
  if ! heavy_lock_acquire "hermes_4tb_backup" "${HEAVY_BACKUP_LOCK_WAIT_4TB:-3600}"; then
    echo "[hermes_4tb_backup] SKIP: heavy_backup.lock 대기 초과(${HEAVY_BACKUP_LOCK_WAIT_4TB:-3600}s) — 다른 백업 실행 중 (rc=75)" >&2
    write_state 75 $((SECONDS-T0))
    exit 75
  fi
  _hl_wait=$((SECONDS - _hl_t0))
  if [[ "$_hl_wait" -ge 1 ]]; then echo "[hermes_4tb_backup] heavy_backup.lock 대기 ${_hl_wait}s 후 시작"; fi
fi
# 261230 P0: 심링크 계약 검증 — (원래경로, 실경로, 크기, SHA256)만 기록(비밀 원문 0)
if [[ "${BACKUP_P0_GUARD_V1:-1}" != "0" && "${BACKUP_SYMLINK_CONTRACT_V1:-1}" != "0" ]]; then
  while IFS= read -r _scline; do echo "[hermes_4tb_backup] $_scline"; done < <(symlink_contract_check_all 2>&1 || true)
fi

mkdir -p "$DEST_ROOT/dashboard" "$DEST_ROOT/scripts" "$DEST_ROOT/systemd_user" "$DEST_ROOT/collab_shared" "$DEST_ROOT/local_queue" "$WEEKLY_ROOT/immich/upload" "$WEEKLY_ROOT/study_yt" "$WEEKLY_ROOT/cover_cache"

RSYNC_OPTS=(-a --copy-links --delete --delete-excluded --no-owner --no-group)
if [[ -n "$DRY_FLAG" ]]; then
  RSYNC_OPTS+=("$DRY_FLAG" --stats)
fi

BROKEN_SYMLINKS=0
rsync() {
  local args=("$@") src="" dst="" extra=() rc=0
  dst="${args[-1]}"; src="${args[-2]}"
  if [[ "$src" == /home/* && -d "$src" ]]; then
    local link rel
    while IFS= read -r -d '' link; do
      rel="${link#"$src"}"; rel="${rel#/}"
      echo "[hermes_4tb_backup] WARN broken symlink excluded: $link" >&2
      extra+=("--exclude=/$rel")
      BROKEN_SYMLINKS=$((BROKEN_SYMLINKS+1))
    done < <(find "$src" -path '*/_archive' -prune -o -path '*/__pycache__' -prune -o -xtype l -print0 2>/dev/null)
  fi
  command rsync "${extra[@]}" "$@" || rc=$?
  if [[ $rc -eq 24 ]]; then
    echo "[hermes_4tb_backup] WARN rsync rc=24 (vanished files) treated as ok: $src" >&2
    return 0
  fi
  return $rc
}

put_file_atomic() {  # put_file_atomic <src_file> <dst_file> — 261230 P0: .partial→검증→mv
  local _s="$1" _d="$2"
  if [[ -n "$DRY_FLAG" ]]; then
    rsync "${RSYNC_OPTS[@]}" "$_s" "$_d"
  elif [[ "${BACKUP_P0_GUARD_V1:-1}" != "0" && "${HERMES_4TB_PARTIAL_V1:-1}" != "0" ]]; then
    nas_rsync_partial_commit "$_s" "$_d"
  else
    rsync "${RSYNC_OPTS[@]}" "$_s" "$_d"
  fi
}

run_core_steps() {
  echo "[core 1/4] dashboard (lightweight) -> $DEST_ROOT/dashboard"
  rsync "${RSYNC_OPTS[@]}" \
    --exclude='_bak_archive/' \
    --exclude='*.bak*' \
    --exclude='__pycache__/' \
    --exclude='*.pyc' \
    --exclude='data/study_yt/' \
    --exclude='data/cover_cache/' \
    /home/fred9303/.hermes/services/runtime/dashboard/ \
    "$DEST_ROOT/dashboard/"
  stage "[core 1/4] dashboard"

  echo "[core 2/4] scripts -> $DEST_ROOT/scripts"
  rsync "${RSYNC_OPTS[@]}" \
    --exclude='__pycache__/' \
    --exclude='*.pyc' \
    --exclude='_archive/' \
    --exclude='_meta_loop_out/' \
    /home/fred9303/.hermes/scripts/ \
    "$DEST_ROOT/scripts/"
  stage "[core 2/4] scripts"

  echo "[core 3/4] systemd/user -> $DEST_ROOT/systemd_user"
  rsync "${RSYNC_OPTS[@]}" \
    --exclude='*.bak*' \
    /home/fred9303/.config/systemd/user/ \
    "$DEST_ROOT/systemd_user/"
  stage "[core 3/4] systemd_user"

  echo "[core 4/4] local_queue -> $DEST_ROOT/local_queue"
  if [[ -d /home/fred9303/.hermes/local_queue ]]; then
    rsync "${RSYNC_OPTS[@]}" \
      --exclude='*.bak*' \
      --exclude='_backups/' \
      /home/fred9303/.hermes/local_queue/ \
      "$DEST_ROOT/local_queue/"
  fi
  stage "[core 4/4] local_queue"

  # 261230 P0-2: 연구 DB·상태·LLM 설정(비밀 아닌 것만) 4TB 일일 편입
  #   비밀(.env·llm-proxy.env)은 NVMe tar(600 보존)·restic(암호화)로만 담는다(CIFS는 chmod 미반영).
  #   롤백(1초): HERMES_4TB_P0_COVER_V1=0
  if [[ "${HERMES_4TB_P0_COVER_V1:-1}" != "0" ]]; then
    echo "[core 5/5] state_config_data -> $DEST_ROOT/state_config_data"
    mkdir -p "$DEST_ROOT/state_config_data"
    local _snap=/home/fred9303/nvme_backups/research_db.snapshot.db _rc5=0 _rel _src
    if [[ -z "$DRY_FLAG" ]]; then
      if /usr/bin/sqlite3 /home/fred9303/.hermes/data/research.db ".backup '${_snap}.tmp.4tb'" 2>/dev/null \
         && mv -f "${_snap}.tmp.4tb" "$_snap"; then
        :
      else
        echo "[hermes_4tb_backup] WARN research.db snapshot failed — live file instead" >&2
      fi
    fi
    if [[ -s "$_snap" ]]; then
      put_file_atomic "$_snap" "$DEST_ROOT/state_config_data/research.db" || _rc5=$?
    elif [[ -s /home/fred9303/.hermes/data/research.db ]]; then
      put_file_atomic /home/fred9303/.hermes/data/research.db "$DEST_ROOT/state_config_data/research.db" || _rc5=$?
    else
      echo "[hermes_4tb_backup] WARN source missing/0B: .hermes/data/research.db" >&2
    fi
    for _rel in .hermes/state/scan_registry.json .hermes/state/llm_router.json .hermes/config/providers.yaml; do
      _src="/home/fred9303/$_rel"
      if [[ -s "$_src" && ! -L "$_src" ]]; then
        put_file_atomic "$_src" "$DEST_ROOT/state_config_data/$(basename "$_rel")" || _rc5=$?
      else
        echo "[hermes_4tb_backup] WARN source missing/0B/symlink: $_rel" >&2
      fi
    done
    if [[ "$_rc5" -ne 0 ]]; then return "$_rc5"; fi
    stage "[core 5/5] state_config_data"
  fi
}

run_shared_step() {
  echo "[shared] collab_shared -> $DEST_ROOT/collab_shared"
  if mountpoint -q /mnt/nas_10tb; then
    local rc=0
    rsync "${RSYNC_OPTS[@]}" \
      --exclude='*.bak*' \
      --exclude='.__smb*' \
      --exclude='인우' \
      --exclude='flag' \
      --exclude='아카이브/*/원본/' \
      --exclude='__pycache__/' \
      --exclude='*.pyc' \
      --exclude='*.tmp' \
      --exclude='*.temp' \
      --exclude='*.swp' \
      --exclude='*.part' \
      --exclude='*.crdownload' \
      --exclude='.cache/' \
      --exclude='cache/' \
      --exclude='.DS_Store' \
      --exclude='Thumbs.db' \
      /mnt/nas_10tb/hermes/04_에이전트_협업/공유/ \
      "$DEST_ROOT/collab_shared/" || rc=$?
    if [[ $rc -ne 0 && $rc -ne 24 ]]; then
      stage "[shared] collab_shared (rc=$rc)"
      return "$rc"
    fi
  else
    echo "[hermes_4tb_backup] WARN: /mnt/nas_10tb not mounted, skipped collab_shared" >&2
  fi
  stage "[shared] collab_shared"
  return 0
}

run_immich_step() {
  echo "[immich] DB + upload -> $WEEKLY_ROOT/immich"
  if [[ -z "$DRY_FLAG" ]]; then
    if docker ps --format '{{.Names}}' | grep -qx immich_postgres; then
      docker exec immich_postgres pg_dumpall --clean --if-exists --username=postgres > "$WEEKLY_ROOT/immich/immich_db.sql.tmp" \
        && mv -f "$WEEKLY_ROOT/immich/immich_db.sql.tmp" "$WEEKLY_ROOT/immich/immich_db.sql"
    fi
  fi
  if [[ -d /home/fred9303/immich/upload ]]; then
    rsync "${RSYNC_OPTS[@]}" \
      /home/fred9303/immich/upload/ \
      "$WEEKLY_ROOT/immich/upload/"
  fi
  stage "[immich]"
}

run_weekly_media_step() {
  echo "[media] study_yt & cover_cache -> $WEEKLY_ROOT"
  if [[ -d /home/fred9303/.hermes/services/runtime/dashboard/data/study_yt ]]; then
    rsync "${RSYNC_OPTS[@]}" \
      /home/fred9303/.hermes/services/runtime/dashboard/data/study_yt/ \
      "$WEEKLY_ROOT/study_yt/"
  fi
  if [[ -d /home/fred9303/.hermes/services/runtime/dashboard/data/cover_cache ]]; then
    rsync "${RSYNC_OPTS[@]}" \
      /home/fred9303/.hermes/services/runtime/dashboard/data/cover_cache/ \
      "$WEEKLY_ROOT/cover_cache/"
  fi
  stage "[media]"
}

# BACKUP_MOD_049=0: 기존 단일 잠금/단일 흐름으로 롤백
if [[ "$BACKUP_MOD_049" == "0" ]]; then
  LOCK_WAIT_START=$SECONDS
  exec 9>"$HERMES_BASE/backup_src.lock"
  if ! flock -w 1800 9; then
    echo "[hermes_4tb_backup] SKIP: lock wait exceeded 1800s (다른 백업이 같은 원본을 읽는 중)" >&2
    write_state 75 $((SECONDS-T0))
    exit 75
  fi
  LOCK_WAIT=$((SECONDS-LOCK_WAIT_START))
  if [[ $LOCK_WAIT -ge 60 ]]; then
    echo "[hermes_4tb_backup] lock wait ${LOCK_WAIT}s (다른 백업이 같은 원본을 읽는 중이었음)"
  fi
  if [[ "$MODE" == "daily" || "$MODE" == "all" ]]; then
    run_core_steps
    rc=0
    run_shared_step || rc=$?
    if [[ $rc -ne 0 ]]; then
      write_state "$rc" $((SECONDS-T0))
      exit "$rc"
    fi
  fi
  if [[ "$MODE" == "weekly" || "$MODE" == "all" ]]; then
    run_immich_step
    run_weekly_media_step
  fi
  TOTAL=$((SECONDS-T0))
  if [[ $TOTAL -ge 1800 ]]; then
    echo "[hermes_4tb_backup] WARN slow run: ${TOTAL}s (>=1800s) — NAS 읽기 경합 또는 대량 변경 의심" >&2
  fi
  if [[ $BROKEN_SYMLINKS -gt 0 ]]; then
    echo "[hermes_4tb_backup] FAIL broken symlinks excluded: $BROKEN_SYMLINKS (backup copied, fix links)" >&2
    echo "[hermes_4tb_backup] total ${TOTAL}s" >&2
    write_state 2 "$TOTAL"
    exit 2
  fi
  echo "[hermes_4tb_backup] total ${TOTAL}s (lock wait ${LOCK_WAIT}s)"
  write_state 0 "$TOTAL"
  echo "[hermes_4tb_backup] OK $(date '+%Y-%m-%d %H:%M:%S')"
  exit 0
fi

# BACKUP_MOD_049=1: 3모듈(core, immich, shared) 분리 실행
RUN_CORE=0
RUN_IMMICH=0
RUN_SHARED=0
RUN_MEDIA=0

if [[ -n "$MODULE" ]]; then
  case "$MODULE" in
    core) RUN_CORE=1 ;;
    immich) RUN_IMMICH=1 ;;
    shared) RUN_SHARED=1 ;;
    all) RUN_CORE=1; RUN_IMMICH=1; RUN_SHARED=1 ;;
    *)
      echo "[hermes_4tb_backup] ERROR: unknown module '$MODULE' (expected core|immich|shared|all)" >&2
      exit 2
      ;;
  esac
else
  case "$MODE" in
    daily) RUN_CORE=1; RUN_SHARED=1 ;;
    weekly) RUN_IMMICH=1; RUN_MEDIA=1 ;;
    all) RUN_CORE=1; RUN_IMMICH=1; RUN_SHARED=1; RUN_MEDIA=1 ;;
  esac
fi

FINAL_RC=0
LOCK_WAIT=0

if [[ $RUN_CORE -eq 1 ]]; then
  CORE_T0=$SECONDS
  BROKEN_BEFORE=$BROKEN_SYMLINKS
  exec 8>"$HERMES_BASE/backup_4tb_core.lock"
  if ! flock -w 300 8; then
    echo "[hermes_4tb_backup] SKIP core: lock wait exceeded 300s" >&2
    update_module_status "core" 75 $((SECONDS-CORE_T0))
    [[ $FINAL_RC -eq 0 ]] && FINAL_RC=75
  else
    rc=0
    run_core_steps || rc=$?
    CORE_DUR=$((SECONDS-CORE_T0))
    if [[ $rc -eq 0 && $((BROKEN_SYMLINKS-BROKEN_BEFORE)) -gt 0 ]]; then
      rc=2
    fi
    update_module_status "core" "$rc" "$CORE_DUR"
    echo "[hermes_4tb_backup] module=core rc=$rc duration=${CORE_DUR}s"
    if [[ $rc -ne 0 ]]; then
      FINAL_RC=$rc
    fi
  fi
fi

if [[ $RUN_IMMICH -eq 1 ]]; then
  IMMICH_T0=$SECONDS
  exec 7>"$HERMES_BASE/backup_4tb_immich.lock"
  if ! flock -w 600 7; then
    echo "[hermes_4tb_backup] SKIP immich: lock wait exceeded 600s" >&2
    update_module_status "immich" 75 $((SECONDS-IMMICH_T0))
    [[ $FINAL_RC -eq 0 ]] && FINAL_RC=75
  else
    rc=0
    run_immich_step || rc=$?
    IMMICH_DUR=$((SECONDS-IMMICH_T0))
    update_module_status "immich" "$rc" "$IMMICH_DUR"
    echo "[hermes_4tb_backup] module=immich rc=$rc duration=${IMMICH_DUR}s"
    if [[ $rc -ne 0 ]]; then
      FINAL_RC=$rc
    fi
  fi
fi

if [[ $RUN_MEDIA -eq 1 ]]; then
  run_weekly_media_step || FINAL_RC=$?
fi

if [[ $RUN_SHARED -eq 1 ]]; then
  SHARED_T0=$SECONDS
  LOCK_WAIT_START=$SECONDS
  exec 9>"$HERMES_BASE/backup_src.lock"
  if ! flock -w 1800 9; then
    echo "[hermes_4tb_backup] SKIP shared: lock wait exceeded 1800s (다른 백업이 같은 원본을 읽는 중)" >&2
    update_module_status "shared" 75 $((SECONDS-SHARED_T0))
    [[ $FINAL_RC -eq 0 ]] && FINAL_RC=75
  else
    LOCK_WAIT=$((SECONDS-LOCK_WAIT_START))
    if [[ $LOCK_WAIT -ge 60 ]]; then
      echo "[hermes_4tb_backup] shared lock wait ${LOCK_WAIT}s (다른 백업이 같은 원본을 읽는 중이었음)"
    fi
    rc=0
    run_shared_step || rc=$?
    SHARED_DUR=$((SECONDS-SHARED_T0))
    update_module_status "shared" "$rc" "$SHARED_DUR"
    echo "[hermes_4tb_backup] module=shared rc=$rc duration=${SHARED_DUR}s"
    if [[ $rc -ne 0 ]]; then
      FINAL_RC=$rc
    fi
  fi
fi

TOTAL=$((SECONDS-T0))
if [[ $TOTAL -ge 1800 ]]; then
  echo "[hermes_4tb_backup] WARN slow run: ${TOTAL}s (>=1800s) — NAS 읽기 경합 또는 대량 변경 의심" >&2
fi

if [[ $BROKEN_SYMLINKS -gt 0 ]]; then
  echo "[hermes_4tb_backup] FAIL broken symlinks excluded: $BROKEN_SYMLINKS (backup copied, fix links)" >&2
  echo "[hermes_4tb_backup] total ${TOTAL}s" >&2
  write_state "$FINAL_RC" "$TOTAL"
  exit "$FINAL_RC"
fi

echo "[hermes_4tb_backup] total ${TOTAL}s (lock wait ${LOCK_WAIT}s)"
write_state "$FINAL_RC" "$TOTAL"
if [[ $FINAL_RC -eq 0 ]]; then
  echo "[hermes_4tb_backup] OK $(date '+%Y-%m-%d %H:%M:%S')"
fi
exit "$FINAL_RC"
