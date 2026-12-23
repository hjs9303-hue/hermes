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

# ===== 결과 요약 =====
log "5434 Core: $([ "$CORE_FAIL" -eq 0 ] && echo 'OK' || echo 'FAIL')"
log "5435 Alert: $([ "$ALERT_FAIL" -eq 0 ] && echo 'OK' || echo 'FAIL')"

# ===== NAS 복사 (성공한 덤프가 있으면 실행) =====
NAS_FAIL=0
if [ "$CORE_FAIL" -eq 0 ] || [ "$ALERT_FAIL" -eq 0 ]; then
  log "NAS 복사 시작"
  if ! "$RSYNC" -a --delete "${LOCAL_BACKUP_DIR}/" "${NAS_BACKUP_DIR}/" 2>>"$LOG_FILE"; then
    log "WARN: NAS 복사 실패 (호스트 덤프는 유지, 운영 영향 0)"
    NAS_FAIL=1
  fi
else
  log "SKIP: NAS 복사 (모든 덤프 실패)"
fi

# ===== 무결성 (checksum) =====
log "무결성 검증 (sha256)"
if [ "$CORE_FAIL" -eq 0 ]; then
  CORE_SHA="$("$SHA256SUM" "$CORE_DUMP" | cut -d' ' -f1)"
  printf '%s %s\n' "$CORE_SHA" "$(basename "$CORE_DUMP")" >> "${BACKUP_ROOT}/checksums_${TIMESTAMP}.sha256"
fi
if [ "$ALERT_FAIL" -eq 0 ]; then
  ALERT_SHA="$("$SHA256SUM" "$ALERT_DUMP" | cut -d' ' -f1)"
  printf '%s %s\n' "$ALERT_SHA" "$(basename "$ALERT_DUMP")" >> "${BACKUP_ROOT}/checksums_${TIMESTAMP}.sha256"
fi

# NAS 복사본과 로컬본 해시 일치 검증
NAS_CORE="$NAS_BACKUP_DIR/$(basename "$CORE_DUMP")"
NAS_ALERT="$NAS_BACKUP_DIR/$(basename "$ALERT_DUMP")"
if [ "$CORE_FAIL" -eq 0 ]; then
  if [ ! -f "$NAS_CORE" ]; then
    log "WARN: 5434 NAS 복사본 누락"
    NAS_FAIL=1
  else
    NAS_CORE_SHA="$("$SHA256SUM" "$NAS_CORE" | cut -d' ' -f1)"
    if [ "$CORE_SHA" != "$NAS_CORE_SHA" ]; then
      log "WARN: 5434 NAS 해시 불일치 (local=$CORE_SHA nas=$NAS_CORE_SHA)"
      NAS_FAIL=1
    fi
  fi
fi
if [ "$ALERT_FAIL" -eq 0 ]; then
  if [ ! -f "$NAS_ALERT" ]; then
    log "WARN: 5435 NAS 복사본 누락"
    NAS_FAIL=1
  else
    NAS_ALERT_SHA="$("$SHA256SUM" "$NAS_ALERT" | cut -d' ' -f1)"
    if [ "$ALERT_SHA" != "$NAS_ALERT_SHA" ]; then
      log "WARN: 5435 NAS 해시 불일치 (local=$ALERT_SHA nas=$NAS_ALERT_SHA)"
      NAS_FAIL=1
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
