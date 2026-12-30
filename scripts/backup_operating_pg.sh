#!/usr/bin/env bash
#
# backup_operating_pg.sh — Operating OS PostgreSQL Backup (5434 Core + 5435 Alert)
# Cycle 3-Hardening Phase 2 Stage 3 용. Stage 1에서는 작성+검토만, 실행 금지.
#
# 설계 원칙 (CYCLE3_HARDENING_PHASE2_SCOPE_FREEZE.md / Stage 1):
#   - 절대경로 사용 (cron minimal PATH 대비)
#   - HOME 명시 (.pgpass 크론 환경에서도 읽히도록)
#   - 5434: docker exec pg_dump (env 비번만 사용, password 추출/저장 금지)
#   - 5435: .pgpass 또는 alert_db_auth.py 경로 사용 (신규 credential 생성 금지)
#   - set -euo pipefail + dump 실패 시 NAS 복사 중단 (fail-soft)
#   - 운영 보호: listen/pg_hba/compose/service 접근 없음 (read-only dump만)
#
# 주의: 이 파일은 매일 04:00 systemd timer로 실행 중.

set -euo pipefail
# 261230 P0: 공통 가드 헬퍼(flock·.partial). 롤백: BACKUP_P0_GUARD_V1=0
source /home/fred9303/.hermes/scripts/backup_lib.sh

# ===== 환경 고정 (S1-F: cron 환경차이 제거) =====
export HOME="/home/fred9303"
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
DOCKER="/usr/bin/docker"
RSYNC="/usr/bin/rsync"
SHA256SUM="/usr/bin/sha256sum"
PG_DUMP="/usr/bin/pg_dump"

# ===== 설정 =====
BACKUP_ROOT="/home/fred9303/db_backup/operating_os"
LOCAL_BACKUP_DIR="${BACKUP_ROOT}"
NAS_BACKUP_DIR="/mnt/nas_backup/hermes_backup/operating_os"
LOG_FILE="${BACKUP_ROOT}/backup_operating_pg.log"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"

# 5434 Core (host port discovers the running container; dump client must
# match the server major version so an isolated restore is reproducible).
CORE_HOST="127.0.0.1"
CORE_PORT="5434"
CORE_DB="hermes"
CORE_USER="hermes"
CORE_DUMP="${LOCAL_BACKUP_DIR}/operating_5434_${TIMESTAMP}.dump"

# 5435 Alert (Host)
ALERT_DB="personalos"
ALERT_DUMP="${LOCAL_BACKUP_DIR}/operating_5435_${TIMESTAMP}.dump"

# ===== 로그 함수 =====
log() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $1"
    echo "$msg" | tee -a "$LOG_FILE"
    logger -t backup_operating_pg "$1" 2>/dev/null || true
}

prune_expired_backups() {
    # Retention must run before a new dump as well as after a successful one.
    # Otherwise one failed dump prevents the next run from reclaiming the
    # already-expired files and turns a transient capacity error into a loop.
    find "$LOCAL_BACKUP_DIR" -maxdepth 1 \( -name 'operating_*.dump' -o -name 'checksums_*.sha256' \) -mtime +7 -exec rm -f {} + || true
    if [ -d "$NAS_BACKUP_DIR" ]; then
      find "$NAS_BACKUP_DIR" -maxdepth 1 \( -name 'operating_*.dump' -o -name 'checksums_*.sha256' \) -mtime +7 -exec rm -f {} + || true
    fi
}

# ===== 단일 실행 잠금 (261224-DR-BACKUP1) =====
# 같은 백업이 동시에 두 번 돌면 같은 NAS 파일에 두 rsync 가 붙어 CIFS 쓰기가
# 깨질 수 있다. 겹치면 뒤쪽 인스턴스는 조용히 물러난다(75 = 오케스트레이터 skip_lock).
LOCK_FILE="${BACKUP_ROOT}/.backup_operating_pg.lock"
mkdir -p "$BACKUP_ROOT" 2>/dev/null || true
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  log "SKIP: 다른 운영 PG 백업이 실행 중 → 중복 실행 생략 (lock=$LOCK_FILE)"
  exit 75
fi

# ===== 하루 1회 가드 (2026-12-25 keyring1 / 2026-12-25 DR-BACKUP1 보강) =====
# 오케스트레이터 ok_today() 가 systemd InactiveEnterTimestamp 빈 값 때문에
# "오늘 성공"을 못 알아보고 같은 날 여러 번 재실행했다
# (12-24 8회 · 12-25 3회 → 로컬/NAS 각 51GB 적체).
# 261224-DR-BACKUP1: 로컬 덤프+체크섬만 보고 건너뛰면 "로컬은 있고 NAS 복사본이
# 없는" 실패한 날(12-25 02:15)을 완료로 오인한다. NAS 사본이 같은 크기로 있을
# 때만 완료로 본다.
# 강제 실행: FORCE_OPERATING_PG_BACKUP=1
RESUME_DUMP=""
if [ "${FORCE_OPERATING_PG_BACKUP:-0}" != "1" ]; then
  _TODAY="$(date +%Y%m%d)"
  _DONE="$(find "$LOCAL_BACKUP_DIR" -maxdepth 1 -type f -name "operating_5435_${_TODAY}_*.dump" -size +1000M 2>/dev/null | sort | tail -n 1)"
  if [ -n "$_DONE" ]; then
    _TS="$(basename "$_DONE" | sed -E 's/^operating_5435_([0-9]+_[0-9]+)\.dump$/\1/')"
    _NAS_DONE="$NAS_BACKUP_DIR/$(basename "$_DONE")"
    _LOCAL_SZ="$(stat -c%s "$_DONE" 2>/dev/null || echo 0)"
    _NAS_SZ="$(stat -c%s "$_NAS_DONE" 2>/dev/null || echo 0)"
    if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${PG_RESUME_VERIFY_V1:-1}" != "0" ]; then
      # 261230 P0: '검증된 로컬 덤프'만 재사용·완료 판정한다.
      #   체크섬 파일의 SHA256 과 로컬 덤프 해시가 같을 때만 로컬 검증 OK,
      #   완료(SKIP)는 NAS 사본 SHA256 까지 같을 때만 인정한다(검증 전 확정 방지).
      _WANT_SHA=""
      _LOCAL_SHA_OK=0
      if [ -f "${BACKUP_ROOT}/checksums_${_TS}.sha256" ]; then
        _WANT_SHA="$(awk -v n="$(basename "$_DONE")" '$2==n {print $1; exit}' "${BACKUP_ROOT}/checksums_${_TS}.sha256")"
        if [ -n "$_WANT_SHA" ] && [ "$(file_sha256 "$_DONE")" = "$_WANT_SHA" ]; then _LOCAL_SHA_OK=1; fi
      fi
      if [ "$_LOCAL_SHA_OK" -eq 1 ] && [ -f "$_NAS_DONE" ] && [ "$_LOCAL_SZ" = "$_NAS_SZ" ]; then
        if [ "$(file_sha256 "$_NAS_DONE")" = "$_WANT_SHA" ]; then
          log "SKIP: 오늘(${_TODAY}) 백업 이미 완료(로컬 체크섬+NAS SHA256 일치) → 재실행 생략 ($(basename "$_DONE"))"
          exit 0
        fi
        log "WARN: 오늘(${_TODAY}) NAS 사본 SHA256 불일치 — 완료로 보지 않고 검증된 로컬 덤프로 재복사 (${_TS})"
      fi
      if [ "$_LOCAL_SHA_OK" -eq 1 ]; then
        RESUME_DUMP="$_DONE"
        log "RESUME: 오늘(${_TODAY}) 로컬 덤프 체크섬 검증 OK, NAS 사본만 미완 → 재덤프 생략하고 NAS 복사·검증부터 (${_TS})"
      else
        log "WARN: 오늘(${_TODAY}) 로컬 덤프가 체크섬 파일과 불일치하거나 체크섬 없음 — 재사용하지 않고 재덤프 (${_TS})"
      fi
    else
      if [ -f "${BACKUP_ROOT}/checksums_${_TS}.sha256" ] && [ -f "$_NAS_DONE" ] && [ "$_LOCAL_SZ" = "$_NAS_SZ" ]; then
        log "SKIP: 오늘(${_TODAY}) 백업 이미 완료(로컬 체크섬+NAS 사본 크기 일치) → 재실행 생략 ($(basename "$_DONE"))"
        exit 0
      fi
      RESUME_DUMP="$_DONE"
      log "RESUME: 오늘(${_TODAY}) 로컬 덤프·체크섬은 정상, NAS 사본만 미완 → 재덤프 생략하고 NAS 복사·검증부터 (${_TS})"
    fi
  fi
fi

if [ -n "${RESUME_DUMP:-}" ] && [ -s "$RESUME_DUMP" ]; then
  _RTS="$(basename "$RESUME_DUMP" | sed -E 's/^operating_5435_([0-9]+_[0-9]+)\.dump$/\1/')"
  TIMESTAMP="$_RTS"
  CORE_DUMP="${LOCAL_BACKUP_DIR}/operating_5434_${TIMESTAMP}.dump"
  ALERT_DUMP="${LOCAL_BACKUP_DIR}/operating_5435_${TIMESTAMP}.dump"
fi

# ===== 261230 P0: 공통 heavy_backup.lock 직렬화 =====
# 02:13 PG 백업과 02:25 4TB 백업이 동시에 돌던 경합을 한 줄로 세운다(순서: 전용 락 → heavy → 작업).
# 대기 초과 시 SKIP 로그 + rc=75(오케스트레이터 skip_lock). 롤백: PG_HEAVY_LOCK_V1=0
if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${PG_HEAVY_LOCK_V1:-1}" != "0" ]; then
  _hl_t0=$(date +%s)
  if ! heavy_lock_acquire "backup_operating_pg" "${HEAVY_BACKUP_LOCK_WAIT_PG:-600}"; then
    log "SKIP: heavy_backup.lock 대기 초과(${HEAVY_BACKUP_LOCK_WAIT_PG:-600}s) — 다른 백업 실행 중 (rc=75)"
    exit 75
  fi
  _hl_wait=$(( $(date +%s) - _hl_t0 ))
  if [ "$_hl_wait" -ge 1 ]; then log "INFO: heavy_backup.lock 대기 ${_hl_wait}s 후 시작"; fi
fi

# ===== 사전 조건 =====
log "=========================================="
log "운영 PG 백업 시작 (Stage 3)"
log "5434 Core dump: ${CORE_DUMP}"
log "5435 Alert dump: ${ALERT_DUMP}"

mkdir -p "$LOCAL_BACKUP_DIR"
mkdir -p "${BACKUP_ROOT}/tmp"

# Run the established seven-day retention before allocating a new dump.
prune_expired_backups

# A compressed dump can grow sharply with the knowledge DB. Reserve twice the
# latest successful dump (or 8 GiB for the first run) to fail before writing a
# partial database backup.
LATEST_DUMP="$(find "$LOCAL_BACKUP_DIR" -maxdepth 1 -type f -name 'operating_5435_*.dump' -printf '%T@ %s\n' 2>/dev/null | sort -nr | head -n 1 | awk '{print $2}')"
if [ -n "$LATEST_DUMP" ]; then
    REQUIRED_BYTES=$((LATEST_DUMP * 2))
else
    REQUIRED_BYTES=$((8 * 1024 * 1024 * 1024))
fi
AVAILABLE_BYTES=$(( $(df -Pk "$LOCAL_BACKUP_DIR" | awk 'NR==2 {print $4}') * 1024 ))
if [ "$AVAILABLE_BYTES" -lt "$REQUIRED_BYTES" ]; then
    log "ERROR: DB backup staging space insufficient (required=${REQUIRED_BYTES}B available=${AVAILABLE_BYTES}B)"
    exit 1
fi

# ===== 5434 Core: server-major-matched pg_dump (S1-A) =====
# The service container name is not stable, so discover it by the canonical
# loopback port.  Running its bundled client avoids a host-client upgrade
# silently creating a dump that the PostgreSQL 16 recovery server cannot read.
if [ -n "${RESUME_DUMP:-}" ] && [ -s "${RESUME_DUMP}" ]; then
    log "RESUME: 기존 로컬 덤프 재사용 (재덤프 생략): core=$(stat -c%s "$CORE_DUMP" 2>/dev/null || echo 0)B alert=$(stat -c%s "$ALERT_DUMP" 2>/dev/null || echo 0)B"
    if [ -s "$CORE_DUMP" ]; then CORE_FAIL=0; else CORE_FAIL=1; fi
    if [ -s "$ALERT_DUMP" ]; then ALERT_FAIL=0; else ALERT_FAIL=1; fi
else
CORE_CONTAINER="$($DOCKER ps --filter "publish=${CORE_PORT}" --format '{{.ID}}' | head -n1)"
log "5434 Core 덤프 시작 (${CORE_HOST}:${CORE_PORT}, container=${CORE_CONTAINER:-none})"
if [ -z "$CORE_CONTAINER" ]; then
    log "ERROR: 5434 Core container not found on port ${CORE_PORT}"
    CORE_FAIL=1
elif ! "$DOCKER" exec "$CORE_CONTAINER" pg_dump -U "$CORE_USER" -Fc "$CORE_DB" \
     > "$CORE_DUMP" 2>>"$LOG_FILE"; then
    log "ERROR: 5434 Core 덤프 실패 — 5435 백업은 계속 진행"
    rm -f "$CORE_DUMP" 2>/dev/null || true
    CORE_FAIL=1
else
    chmod 600 "$CORE_DUMP"
    log "5434 Core 덤프 완료: $(stat -c%s "$CORE_DUMP" 2>/dev/null || echo N/A) bytes"
    CORE_FAIL=0
fi

# ===== 5435 Alert: host pg_dump (S1-B) =====
# .pgpass(600) 또는 alert_db_auth.py 경로 사용 (신규 credential 생성 금지)
# 5434 실패와 독립적으로 실행
log "5435 Alert 덤프 시작 (host pg_dump via .pgpass)"
if ! PGPASSWORD="" "$PG_DUMP" -h localhost -p 5435 -U osuser -Fc "$ALERT_DB" > "$ALERT_DUMP" 2>>"$LOG_FILE"; then
    log "ERROR: 5435 Alert 덤프 실패 — 로컬 덤프는 유지"
    rm -f "$ALERT_DUMP" 2>/dev/null || true
    ALERT_FAIL=1
else
    chmod 600 "$ALERT_DUMP"
    log "5435 Alert 덤프 완료: $(stat -c%s "$ALERT_DUMP" 2>/dev/null || echo N/A) bytes"
    ALERT_FAIL=0
fi
fi

# ===== 결과 요약 =====
log "5434 Core: $([ "$CORE_FAIL" -eq 0 ] && echo 'OK' || echo 'FAIL')"
log "5435 Alert: $([ "$ALERT_FAIL" -eq 0 ] && echo 'OK' || echo 'FAIL')"

# ===== 로컬 무결성 (checksum) — rsync 보다 먼저 (261224-DR-BACKUP1) =====
# 예전에는 rsync 뒤에 체크섬 파일을 만들어서 당일 체크섬 파일이 NAS 에 한 회차
# 늦게 도착했다(10:36 PASS 인데 NAS 에 checksums_... 가 없는 모양). 이제 로컬
# 체크섬을 먼저 만들고 rsync 가 그 파일까지 함께 보낸다.
log "무결성 검증 (sha256)"
CHECKSUM_FILE="${BACKUP_ROOT}/checksums_${TIMESTAMP}.sha256"
: > "${CHECKSUM_FILE}.part"
CORE_SHA=""
ALERT_SHA=""
if [ "$CORE_FAIL" -eq 0 ]; then
  CORE_SHA="$("$SHA256SUM" "$CORE_DUMP" | cut -d' ' -f1)"
  printf '%s %s\n' "$CORE_SHA" "$(basename "$CORE_DUMP")" >> "${CHECKSUM_FILE}.part"
fi
if [ "$ALERT_FAIL" -eq 0 ]; then
  ALERT_SHA="$("$SHA256SUM" "$ALERT_DUMP" | cut -d' ' -f1)"
  printf '%s %s\n' "$ALERT_SHA" "$(basename "$ALERT_DUMP")" >> "${CHECKSUM_FILE}.part"
fi
mv -f "${CHECKSUM_FILE}.part" "${CHECKSUM_FILE}"
log "로컬 체크섬 기록: $(basename "$CHECKSUM_FILE") 5434=${CORE_SHA:-FAIL} 5435=${ALERT_SHA:-FAIL}"

# 261230 P0: 파일 1개를 NAS 에 .partial 이름으로 받고 크기/SHA256 재확인 뒤 mv 로 원자 확정한다.
#   실패하면 .partial 만 지우고 이전 정상 백업은 절대 건드리지 않는다(1=실패).
pg_nas_partial_commit() {  # <src_file> <dst_final>
  local src="$1" dst="$2" base tmp rc _try _ssz _psz
  base="$(basename "$dst")"
  if [ ! -s "$src" ]; then
    log "WARN: PG NAS 원본 누락/0B — 건너뜀: $base"
    return 1
  fi
  if [ -f "$dst" ] && [ ! -L "$dst" ]; then
    _ssz="$(stat -c%s "$src" 2>/dev/null || echo -1)"
    _psz="$(stat -c%s "$dst" 2>/dev/null || echo -2)"
    if [ "$_ssz" = "$_psz" ]; then
      if [ "$(file_sha256 "$src")" = "$(file_sha256 "$dst")" ]; then
        log "PG NAS 이미 검증됨(크기·SHA256 일치) — 전송 생략: $base"
        return 0
      fi
    fi
  fi
  tmp="${dst}.partial"
  rc=0
  for _try in 1 2 3; do
    rc=0
    "$RSYNC" -a --timeout=600 "$src" "$tmp" 2>>"$LOG_FILE" || rc=$?
    if [ "$rc" -eq 0 ]; then
      log "PG NAS .partial 전송 성공 (시도 ${_try}/3): $base"
      break
    fi
    log "WARN: PG NAS .partial 전송 시도 ${_try}/3 실패 rsync_rc=${rc} (호스트 덤프 유지): $base"
    if [ "$_try" -lt 3 ]; then sleep 15; fi
  done
  if [ "$rc" -ne 0 ]; then
    log "WARN: PG NAS .partial 전송 실패 rsync_rc=${rc} — 확정 안 함, 이전 정상 백업 보존: $base"
    rm -f "$tmp" 2>/dev/null || true
    return 1
  fi
  if nas_partial_verify_commit "$src" "$tmp" "$dst"; then
    log "PG NAS 원자 확정 OK: $base (size=$(stat -c%s "$dst" 2>/dev/null || echo N/A))"
    return 0
  fi
  log "WARN: PG NAS .partial 검증 불일치(크기/SHA256) — 확정 안 함, 이전 정상 백업 보존: $base"
  rm -f "$tmp" 2>/dev/null || true
  return 1
}

# ===== NAS 복사 (성공한 덤프가 있으면 실행) =====
NAS_FAIL=0
NAS_RSYNC_RC=0
if [ "$CORE_FAIL" -eq 0 ] || [ "$ALERT_FAIL" -eq 0 ]; then
  if [ ! -d "$NAS_BACKUP_DIR" ]; then
    log "WARN: NAS 복사 실패 — NAS 경로 없음/마운트 해제 (path=$NAS_BACKUP_DIR)"
    NAS_FAIL=1
  else
    log "NAS 복사 시작"
    if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${PG_PARTIAL_V1:-1}" != "0" ]; then
      # 261230 P0: 파일별 .partial → 크기/SHA256 검증 → mv 원자 확정(실패 시 이전 정상본 보존)
      _PG_FILES=()
      [ "$CORE_FAIL" -eq 0 ] && _PG_FILES+=("$CORE_DUMP")
      [ "$ALERT_FAIL" -eq 0 ] && _PG_FILES+=("$ALERT_DUMP")
      _PG_FILES+=("$CHECKSUM_FILE")
      # 이전 실패일의 로컬 정상 덤프가 NAS 에 없으면 함께 복구 전송
      while IFS= read -r _lf; do
        [ -n "$_lf" ] || continue
        if [ ! -f "$NAS_BACKUP_DIR/$(basename "$_lf")" ]; then _PG_FILES+=("$_lf"); fi
      done < <(find "$LOCAL_BACKUP_DIR" -maxdepth 1 -type f \( -name 'operating_*.dump' -o -name 'checksums_*.sha256' \) 2>/dev/null | sort)
      for _pf in "${_PG_FILES[@]}"; do
        if ! pg_nas_partial_commit "$_pf" "$NAS_BACKUP_DIR/$(basename "$_pf")"; then
          NAS_FAIL=1
        fi
      done
      NAS_RSYNC_RC=$NAS_FAIL
    else
      # 261224-DR-BACKUP1: CIFS 2.7GB 쓰기에서 간헐 write() EFAULT(Bad address 14)로
      # rsync receiver 가 code 11 로 죽었다(12-24 8회·12-25 02:15). --partial 로 이어받기를
      # 남기고 3회 재시도한다. 모든 실패 원인은 rsync_rc 와 함께 로그에 남긴다.
      # (--contimeout 은 rsync daemon 전용 옵션이라 local 경로에서는 rc=1 사용오류 — 뺐다)
      for _try in 1 2 3; do
        NAS_RSYNC_RC=0
        "$RSYNC" -a --delete --partial --timeout=600 \
          "${LOCAL_BACKUP_DIR}/" "${NAS_BACKUP_DIR}/" 2>>"$LOG_FILE" || NAS_RSYNC_RC=$?
        if [ "$NAS_RSYNC_RC" -eq 0 ]; then
          log "NAS 복사 성공 (시도 ${_try}/3)"
          break
        fi
        log "WARN: NAS 복사 시도 ${_try}/3 실패 rsync_rc=${NAS_RSYNC_RC} (호스트 덤프는 유지)"
        if [ "$_try" -lt 3 ]; then sleep 15; fi
      done
      if [ "$NAS_RSYNC_RC" -ne 0 ]; then
        log "WARN: NAS 복사 실패 (rsync_rc=${NAS_RSYNC_RC}, 호스트 덤프는 유지, 운영 영향 0)"
        NAS_FAIL=1
      fi
    fi
  fi
else
  log "SKIP: NAS 복사 (모든 덤프 실패)"
fi

# NAS 복사본과 로컬본 해시 일치 검증
NAS_CORE="$NAS_BACKUP_DIR/$(basename "$CORE_DUMP")"
NAS_ALERT="$NAS_BACKUP_DIR/$(basename "$ALERT_DUMP")"
if [ "$CORE_FAIL" -eq 0 ]; then
  if [ ! -f "$NAS_CORE" ]; then
    log "WARN: 5434 NAS 복사본 누락 (path=$NAS_CORE, local_size=$(stat -c%s "$CORE_DUMP" 2>/dev/null || echo N/A))"
    NAS_FAIL=1
  else
    NAS_CORE_SHA="$("$SHA256SUM" "$NAS_CORE" | cut -d' ' -f1)"
    if [ "$CORE_SHA" != "$NAS_CORE_SHA" ]; then
      log "WARN: 5434 NAS 해시 불일치 (local=$CORE_SHA nas=$NAS_CORE_SHA)"
      NAS_FAIL=1
    else
      log "5434 NAS 해시 일치: $NAS_CORE_SHA"
    fi
  fi
fi
if [ "$ALERT_FAIL" -eq 0 ]; then
  if [ ! -f "$NAS_ALERT" ]; then
    log "WARN: 5435 NAS 복사본 누락 (path=$NAS_ALERT, local_size=$(stat -c%s "$ALERT_DUMP" 2>/dev/null || echo N/A))"
    NAS_FAIL=1
  else
    NAS_ALERT_SHA="$("$SHA256SUM" "$NAS_ALERT" | cut -d' ' -f1)"
    if [ "$ALERT_SHA" != "$NAS_ALERT_SHA" ]; then
      log "WARN: 5435 NAS 해시 불일치 (local=$ALERT_SHA nas=$NAS_ALERT_SHA)"
      NAS_FAIL=1
    else
      log "5435 NAS 해시 일치: $NAS_ALERT_SHA"
    fi
  fi
fi
if [ "$CORE_FAIL" -eq 0 ] && [ "$ALERT_FAIL" -eq 0 ] && [ "$NAS_FAIL" -eq 0 ]; then
  log "NAS 무결성 검증 PASS"
else
  log "NAS 무결성 검증 FAIL"
fi

if [ "$CORE_FAIL" -ne 0 ] || [ "$ALERT_FAIL" -ne 0 ] || [ "$NAS_FAIL" -ne 0 ]; then
  log "운영 PG 백업 실패 — 성공한 로컬 덤프는 보존"
  exit 1
fi

# ===== 보존 주기 정리 (최근 7일 초과 구형 백업 및 체크섬 삭제) =====
log "오래된 백업 정리 확인 (보존 주기: 7일)"
prune_expired_backups
log "오래된 백업 정리 완료"

log "운영 PG 백업 완료"
log "=========================================="
exit 0
