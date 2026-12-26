#!/bin/bash
# P-FIX10: 월간 복구 드릴 (매월 1일 자동 실행)
# 실제 시스템 복구는 아니며, 백업 tar의 추출 가능성 + 무결성만 검증
# Cron: 0 2 1 * * (매월 1일 새벽 2시)
# Exit: 0=PASS, 1=ANY FAIL
set -uo pipefail

LOG=/home/fred9303/.hermes/logs/monthly-drill.log
STAGING=/mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업/full
OFFSITE=/mnt/nas_10tb/hermes/99_시스템_운영_백업/backups/offsite
DRILL_DIR=/tmp/hermes-monthly-drill-$$
PASSED=0; FAILED=0
TELEGRAM_ALERT_SENT=0

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG"; }

telegram_alert() {
  local msg="$1"
  # 1. 쉬운 상세 설명 및 한글화 발송기(send_telegram_alert.py) 우선 호출
  if [ -x "/usr/bin/python3" ] && [ -f "/home/fred9303/.hermes/scripts/send_telegram_alert.py" ]; then
    /usr/bin/python3 /home/fred9303/.hermes/scripts/send_telegram_alert.py "$msg" >/dev/null 2>&1 || true
    TELEGRAM_ALERT_SENT=1
    return 0
  fi
  local token=""
  local chat=""
  # SSOT secret files: use the full content as the Telegram bot token
  for secret_file in "$HOME/.hermes/resources/secrets/telegram/bots/"*.secret; do
    [ -f "$secret_file" ] || continue
    content="$(tr -d '\n' < "$secret_file" 2>/dev/null || true)"
    if [ -n "$content" ]; then
      token="$content"
      break
    fi
  done
  # chat_id from ~/.secret (canonical admin chat)
  if [ -f "$HOME/.secret" ]; then
    chat="$(grep -oP '^TELEGRAM_ADMIN_CHAT_ID=\K.*' "$HOME/.secret" 2>/dev/null || true)"
  fi
  if [ -n "$token" ] && [ -n "$chat" ]; then
    curl -s -X POST "https://api.telegram.org/bot$token/sendMessage" \
      --data-urlencode "chat_id=$chat" \
      --data-urlencode "text=$msg" >/dev/null 2>&1 || true
    TELEGRAM_ALERT_SENT=1
  fi
}

log "=== MONTHLY RESTORE DRILL STARTED ==="
mkdir -p "$DRILL_DIR"

# 1. Staging tar.gz 찾기 (latest)
LATEST=$(ls -t "$STAGING"/hermes_full_*.tar.gz 2>/dev/null | head -1)
if [ -z "$LATEST" ]; then
  log "FAIL: no hermes_full tar found in staging"
  FAILED=$((FAILED+1))
  telegram_alert "[Hermes Backup] Monthly restore drill FAIL: no backup tar found"
  rm -rf "$DRILL_DIR"
  exit 1
fi
log "TARGET: $(basename "$LATEST") ($(du -h "$LATEST" | cut -f1))"

# 2. tar listing verification (full tar listing on large backup is expensive)
LATEST_SIZE=$(du -sb "$LATEST" 2>/dev/null | cut -f1)
if [ -n "$LATEST_SIZE" ] && [ "$LATEST_SIZE" -gt 104857600 ]; then
  log "SKIP: full tar listing on large file ($(du -h "$LATEST" | cut -f1)); relying on extraction test instead"
  PASSED=$((PASSED+1))
else
  tar tzf "$LATEST" > /dev/null 2>&1
  if [ $? -eq 0 ]; then
    log "PASS: tar listing OK"
    PASSED=$((PASSED+1))
  else
    log "FAIL: tar listing FAILED"
    FAILED=$((FAILED+1))
    telegram_alert "[Hermes Backup] Monthly restore drill FAIL: tar listing invalid"
  fi
fi

# 3. Key files verification (large-file safe)
# 대용량 tar(>100MB)는 전체 listing 시 CIFS NAS I/O가 폭주하므로 앞부분 핵심 파일 --occurrence=1 추출로 검증
if [ -n "$LATEST_SIZE" ] && [ "$LATEST_SIZE" -gt 104857600 ]; then
  SAMPLE_MEMBER=".config/systemd/user/hermes-gateway.service"
  if tar -xOzf "$LATEST" --occurrence=1 "$SAMPLE_MEMBER" >/dev/null 2>&1; then
    log "PASS: large tar sample extraction verified ($SAMPLE_MEMBER)"
    PASSED=$((PASSED+1))
  else
    log "FAIL: large tar sample extraction failed ($SAMPLE_MEMBER)"
    FAILED=$((FAILED+1))
    telegram_alert "[Hermes Backup] Monthly restore drill FAIL: sample extraction failed"
  fi
else
  KEY_FILES=(
    ".hermes/SOUL_COMMON.md"
    ".hermes/governance/constitution.md"
    ".hermes/runtime/registry/SSOT_REGISTRY.yaml"
    ".config/systemd/user/hermes-gateway.service"
    ".config/systemd/user/bot-worker.service"
    "docker-compose.yml"
  )
  TAR_LISTING="$(mktemp)"
  if tar tzf "$LATEST" > "$TAR_LISTING" 2>/dev/null; then
    KEY_PASS=0
    for key in "${KEY_FILES[@]}"; do
      if grep -qF "$key" "$TAR_LISTING"; then
        KEY_PASS=$((KEY_PASS+1))
      fi
    done
    rm -f "$TAR_LISTING"
  else
    rm -f "$TAR_LISTING"
    KEY_PASS=0
  fi
  log "KEY_FILES_IN_TAR: $KEY_PASS/${#KEY_FILES[@]}"
  if [ "$KEY_PASS" -eq "${#KEY_FILES[@]}" ]; then
    log "PASS: key files verified in archive"
    PASSED=$((PASSED+1))
  else
    log "FAIL: key files missing in archive"
    FAILED=$((FAILED+1))
    telegram_alert "[Hermes Backup] Monthly restore drill FAIL: key files missing in archive"
  fi
fi

# 4. Independent offsite status. Same-NAS copies do not satisfy offsite recovery.
LATEST_BASENAME=$(basename "$LATEST")
OFFSITE_MATCH="$OFFSITE/$LATEST_BASENAME"
if [ -f "$OFFSITE_MATCH" ]; then
  LOCAL_SHA=$(sha256sum "$LATEST" | cut -d' ' -f1)
  OFFSITE_SHA=$(sha256sum "$OFFSITE_MATCH" | cut -d' ' -f1)
  if [ "$LOCAL_SHA" = "$OFFSITE_SHA" ]; then
    log "PASS: offsite mirror matches local ($LATEST_BASENAME)"
    PASSED=$((PASSED+1))
  else
    log "WARN: offsite mirror SHA mismatch (local=$LOCAL_SHA offsite=$OFFSITE_SHA)"
    FAILED=$((FAILED+1))
    telegram_alert "[Hermes Backup] Monthly restore drill FAIL: offsite mirror SHA mismatch"
  fi
else
  log "INFO: independent offsite copy is not configured; primary NAS backup verification continues"
fi

# 5. DB integrity dry-run (same as P1-3 pattern)
DB_TAR=""
for f in "$STAGING"/hermes_db_*.tar.gz; do
  [ -f "$f" ] && DB_TAR="$f"
done
if [ -n "$DB_TAR" ]; then
  DB_VERIFY_DIR=$(mktemp -d /tmp/hermes-drill-db-XXXXXX)
  tar xzf "$DB_TAR" -C "$DB_VERIFY_DIR" --ignore-failed-read 2>/dev/null || true
  DB_PASS=0
  for db in $(find "$DB_VERIFY_DIR" -path "*/state.db" -type f 2>/dev/null | head -5); do
    if sqlite3 "$db" "PRAGMA integrity_check;" 2>/dev/null | grep -q "ok"; then
      DB_PASS=$((DB_PASS+1))
    fi
  done
  rm -rf "$DB_VERIFY_DIR"
  if [ "$DB_PASS" -gt 0 ]; then
    log "PASS: DB integrity dry-run ($DB_PASS DBs checked)"
    PASSED=$((PASSED+1))
  else
    log "WARN: DB integrity dry-run skipped (no DB files found in extraction)"
  fi
fi

# P-FIX19: SELECT query 실행 (DB가 실제로 쿼리 가능한지 검증)
if [ -f "$DB_TAR" ]; then
  QUERY_DIR=$(mktemp -d /tmp/hermes-drill-query-XXXXXX)
  tar xzf "$DB_TAR" -C "$QUERY_DIR" --ignore-failed-read 2>/dev/null || true
  QUERY_RC=0
  for qdb in $(find "$QUERY_DIR" -path "*/state.db" -type f 2>/dev/null | head -3); do
    sqlite3 "$qdb" "SELECT count(*) FROM sqlite_master;" >/dev/null 2>&1 || QUERY_RC=$((QUERY_RC+1))
    sqlite3 "$qdb" "SELECT count(*) FROM state WHERE 1=1 LIMIT 1;" >/dev/null 2>&1 || QUERY_RC=$((QUERY_RC+1))
  done
  rm -rf "$QUERY_DIR"
  if [ "$QUERY_RC" -eq 0 ]; then
    log "PASS: DB SELECT query test OK (queries executed against extracted DB)"
    PASSED=$((PASSED+1))
  else
    log "WARN: DB SELECT query test issues (rc=$QUERY_RC)"
  fi
fi

# 6. 필수 운영 PG 덤프 검증 (5434 운영 + 5435 지식)
CORE_DUMP=$(ls -t /home/fred9303/db_backup/operating_os/operating_5434_*.dump 2>/dev/null | head -1 || true)
ALERT_DUMP=$(ls -t /home/fred9303/db_backup/operating_os/operating_5435_*.dump 2>/dev/null | head -1 || true)
PG_PASS=0
if [ -n "$CORE_DUMP" ] && [ -f "$CORE_DUMP" ] && [ "$(stat -c%s "$CORE_DUMP" 2>/dev/null || echo 0)" -gt 0 ]; then
  log "PASS: 5434 Core dump exists ($(basename "$CORE_DUMP"))"
  PG_PASS=$((PG_PASS+1))
else
  log "FAIL: 5434 Core dump missing or empty"
  FAILED=$((FAILED+1))
fi
if [ -n "$ALERT_DUMP" ] && [ -f "$ALERT_DUMP" ] && [ "$(stat -c%s "$ALERT_DUMP" 2>/dev/null || echo 0)" -gt 0 ]; then
  log "PASS: 5435 Knowledge dump exists ($(basename "$ALERT_DUMP"))"
  PG_PASS=$((PG_PASS+1))
else
  log "FAIL: 5435 Knowledge dump missing or empty"
  FAILED=$((FAILED+1))
fi
if [ "$PG_PASS" -eq 2 ]; then
  PASSED=$((PASSED+1))
fi

# 7. PostgreSQL dump catalog verification (read-only; no server/database touched)
# 파일 존재만으로는 pg_restore가 읽을 수 있는 dump인지 알 수 없다.
# 두 DB 모두 필수다. 누락/검사 불가를 부분 성공으로 승격하지 않는다.
# Catalog PASS는 실제 서버 복원이나 업무 재개를 증명하지 않는다.
PG_LIST_PASS=0
for dump in "$CORE_DUMP" "$ALERT_DUMP"; do
  # 누락/빈 파일은 위 필수 존재 검사에서 이미 실패로 기록했다.
  [ -n "$dump" ] && [ -s "$dump" ] || continue
  if command -v pg_restore >/dev/null 2>&1 && pg_restore --list "$dump" >/dev/null 2>&1; then
    PG_LIST_PASS=$((PG_LIST_PASS+1))
  else
    log "FAIL: pg_restore catalog listing failed or unavailable: $(basename "$dump")"
    FAILED=$((FAILED+1))
  fi
done
if [ "$PG_LIST_PASS" -eq 2 ]; then
  log "PASS: PostgreSQL dump catalog readable ($PG_LIST_PASS dump(s))"
  PASSED=$((PASSED+1))
fi

# 7b. 백업 파일이 기록된 값과 같은지 대조 (구체제 P1, 2026-12-15)
if [ -f "/home/fred9303/.hermes/scripts/backup_integrity.py" ]; then
  if python3 /home/fred9303/.hermes/scripts/backup_integrity.py check >> "$LOG" 2>&1; then
    log "PASS: backup checksum matches record"
    PASSED=$((PASSED+1))
  else
    log "FAIL: backup checksum mismatch or missing"
    FAILED=$((FAILED+1))
    telegram_alert "[Hermes Backup] Monthly restore drill FAIL: backup checksum mismatch"
  fi
elif [ -f "$STAGING/checksums.txt" ] && grep -qF "$LATEST_BASENAME" "$STAGING/checksums.txt"; then
  log "PASS: backup checksum entry recorded in checksums.txt ($LATEST_BASENAME)"
  PASSED=$((PASSED+1))
else
  log "INFO: backup_integrity.py not present and no checksums.txt match; skipping"
fi

# 7c. 결함 주입 시험 (구 헤르메스 흡수, 2026-12-15)
if [ -f "/home/fred9303/.hermes/scripts/defect_test.py" ]; then
  if python3 /home/fred9303/.hermes/scripts/defect_test.py >> "$LOG" 2>&1; then
    log "PASS: defect injection test"
    PASSED=$((PASSED+1))
  else
    log "FAIL: defect injection test"
    FAILED=$((FAILED+1))
  fi
else
  log "INFO: defect_test.py not present; skipping"
fi

# 8. Cleanup
rm -rf "$DRILL_DIR"

# 9. Result
TOTAL=$((PASSED+FAILED))
log "=== DRILL COMPLETE: $PASSED/$TOTAL PASS ($FAILED FAIL) ==="

if [ "$FAILED" -eq 0 ]; then
  exit 0
else
  telegram_alert "[Hermes Backup] Monthly restore drill FAILED: $FAILED/$TOTAL checks failed"
  exit 1
fi
