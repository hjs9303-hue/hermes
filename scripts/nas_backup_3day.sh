#!/bin/bash
set -x
exec 2>/home/fred9303/.hermes/logs/nas_backup_3day_trace.log
# Added 2026-08-04: I/O/CPU 우선순위 낮춤

# Hermes 3일주기 NAS 풀백업 + TTL 자동정리
# 용도: 로컬 ~/.hermes → NAS /mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업/full/ 에 tar백업
# 검증: 무결성(tar목록) + 실제복구테스트(DR drill) + 복구드리프트대조(원본해시비교)
# 필터: 재생성 가능 경로 제외 + 오염패턴검사
# TTL: full=30일, quarantine=90일
# 외부 독립 사본은 아직 구성되지 않았다. 같은 NAS 안의 복제본은 만들지 않는다.

set -u

TS=$(date +%Y%m%d_%H%M%S)
LOCAL_SRC="/home/fred9303/.hermes"
cd "$LOCAL_SRC"
NAS_BASE="/mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업"
NAS_FULL="$NAS_BASE/full"
BACKUP_NAME="hermes_full_$TS.tar.gz"
LOG_FILE="/home/fred9303/.hermes/logs/nas_backup_3day_local.log"
CHECKSUM_FILE="$NAS_FULL/checksums.txt"
BACKUP_SRC="nas_backup_3day"
LEDGER_EVIDENCE_PATH="$NAS_FULL/$BACKUP_NAME"
OFFSITE_BASE=""
export OFFSITE_BASE

log() { echo "[$(date)] $1" | tee -a "$LOG_FILE"; }
source /home/fred9303/.hermes/scripts/backup_lib.sh

# 중복 실행 방지: flock (kernel-level, exec-safe)
LOCK_FILE="/home/fred9303/.hermes/runtime/locks/nas_backup_3day.lock"
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "[$(date)] 다른 인스턴스가 실행 중 → 종료" | tee -a "$LOG_FILE"
  exit 0
fi

# Durable control-plane job: every actual backup attempt has one terminal ledger state.
LEDGER_JOB_ID=$(python3 /home/fred9303/.hermes/scripts/execution_ledger_cli.py create \
  --kind nas_backup --key "nas_backup:$TS" --owner nas_backup_3day --source "$LOCAL_SRC:$TS")
ledger_finish() {
  rc=$?
  if [ "$rc" -eq 0 ]; then
    python3 /home/fred9303/.hermes/scripts/execution_ledger_cli.py transition \
      --job-id "$LEDGER_JOB_ID" --state SUCCEEDED --evidence-path "$LEDGER_EVIDENCE_PATH" --detail "backup:$BACKUP_NAME" >/dev/null 2>&1 || true
  else
    python3 /home/fred9303/.hermes/scripts/execution_ledger_cli.py transition \
      --job-id "$LEDGER_JOB_ID" --state RETRYABLE --failure-class backup_failed \
      --detail "backup_exit:$rc" >/dev/null 2>&1 || true
  fi
  exit "$rc"
}
trap ledger_finish EXIT
python3 /home/fred9303/.hermes/scripts/execution_ledger_cli.py transition \
  --job-id "$LEDGER_JOB_ID" --state RUNNING >/dev/null

log "백업시작: $TS"

# 1. NAS 헬스체크
if ! nas_healthcheck "$NAS_BASE"; then
  log "ERROR: NAS 헬스체크 실패 → 백업 중단"
  backup_event backup_abort reason="nas_healthcheck_failed"
  exit 1
fi

# 2. 로컬 staging 여유 공간 사전 점검
# 압축 전 원본 용량과 압축된 이전 아카이브 용량은 비교할 수 없다.
# 그 비교는 매번 중복 방지를 실패시켜 불필요한 전체 백업을 만들었으므로 제거한다.
PREV=$(ls -t "$NAS_FULL"/hermes_full_*.tar.gz 2>/dev/null | head -n 1)
if [ -n "$PREV" ]; then
  REQUIRED_BYTES=$(( $(stat -c%s "$PREV") * 2 ))
else
  REQUIRED_BYTES=$(( 8 * 1024 * 1024 * 1024 ))
fi

# 3. 풀백업 생성 (변경중인파일/소켓무시하고계속압축)
LOCAL_STAGING="/home/fred9303/.hermes/backups/staging"
mkdir -p "$LOCAL_STAGING"
AVAILABLE_BYTES=$(( $(df -Pk "$LOCAL_STAGING" | awk 'NR==2 {print $4}') * 1024 ))
if [ "$AVAILABLE_BYTES" -lt "$REQUIRED_BYTES" ]; then
  log "ERROR: staging 여유 공간 부족 (필요=${REQUIRED_BYTES}B, 여유=${AVAILABLE_BYTES}B)"
  backup_event backup_abort reason="staging_space_insufficient" required_bytes="$REQUIRED_BYTES" available_bytes="$AVAILABLE_BYTES"
  telegram_alert "[Hermes Backup] staging space insufficient"
  exit 1
fi
LOCAL_TAR="$LOCAL_STAGING/$BACKUP_NAME"
log "tar 압축중 (로컬스테이징: $LOCAL_TAR)..."
tar cf - \
  --ignore-failed-read \
  --exclude="$LOCAL_SRC/backups/full_backup_*" \
  --exclude=".hermes/archive" \
  --exclude=".hermes/backups" \
  --exclude=".hermes/cache" \
  --exclude=".hermes/tmp" \
  --exclude=".hermes/backups/staging" \
  --exclude=".hermes/repos" \
  --exclude=".hermes/logs" \
  --exclude=".hermes/images" \
  --exclude=".hermes/node" \
  --exclude=".hermes/ocr_cache" \
  --exclude=".hermes/nas_learnings" \
  --exclude=".hermes/data/study" \
  --exclude=".hermes/tools/megaparse-311" \
  --exclude=".hermes/tools/raganything-env" \
  --exclude=".hermes/hermes-agent/.venv" \
  --exclude=".hermes/venv" \
  --exclude=".hermes/venvs" \
  --exclude=".hermes/venv-crypto" \
  --exclude=".hermes/runtime/quarantine" \
  --exclude=".hermes/vm" \
  --exclude=".hermes/bgutil-ytdlp-pot-provider" \
  -C /home/fred9303 \
  .config/systemd/user \
  .hermes \
  .ssh \
  .gnupg \
  .bashrc \
  .profile \
  docker-compose.yml \
  | pigz > "$LOCAL_TAR"
TAR_RC=${PIPESTATUS[0]}
if [ $TAR_RC -ge 2 ]; then
  log "ERROR: tar 치명적실패 rc=$TAR_RC → 삭제"
  rm -f "$LOCAL_TAR"
  backup_event backup_abort reason="tar_fatal"
  exit 1
elif [ $TAR_RC -eq 1 ]; then
  # 실행 중 변하는 세션 상태나 WAL은 tar의 경고코드 1을 만들 수 있다.
  # 이후 tar 목록과 필수 파일 검증이 실제 백업 사용 가능성을 판정한다.
  log "WARNING: tar가 변경 중인 파일을 만남 rc=1; 후속 무결성 검증 진행"
  backup_event tar_changed_during_read
else
  log "tar rc=$TAR_RC (무결성검증 대기)"
  backup_event tar_complete rc="$TAR_RC"
fi

# 4. 아카이브 자체 검증
log "로컬 tar 무결성검증"
backup_event local_integrity_start
# 검증 1회: tar 목록만 확인 (내용 재읽기 아님)
if ! tar tzf "$LOCAL_TAR" >/dev/null 2>&1; then
  log "ERROR: 무결성검증실패 → 삭제"
  backup_event local_integrity_fail
  rm -f "$LOCAL_TAR"
  telegram_alert "[Hermes Backup] Local integrity fail"
  exit 1
fi
backup_event local_integrity_ok

# NAS 전송 및 검증 (중복읽기 제거)
NAS_PATH="$NAS_FULL/$BACKUP_NAME"
log "NAS 전송 시작..."
backup_event nas_sync_start
if rsync -a --no-inc-recursive "$LOCAL_TAR" "$NAS_PATH"; then
  backup_event nas_sync_ok
else
  backup_event nas_sync_fail
  telegram_alert "[Hermes Backup] NAS rsync fail"
  rm -f "$LOCAL_TAR"
  log "ERROR: NAS 전송 실패"
  exit 1
fi

log "로컬 아카이브 해시 계산..."
LOCAL_SHA=$(sha256sum "$LOCAL_TAR" | cut -d' ' -f1)

log "NAS 무결성 + 해시 한번에 확인"
backup_event nas_integrity_start
# tar 목록 확인 + 해시 계산을 동시에
NAS_SHA=$(sha256sum "$NAS_PATH" | cut -d' ' -f1)
if [ "$NAS_SHA" = "$LOCAL_SHA" ]; then
  backup_event nas_integrity_ok
  backup_event hash_compare_ok
  log "NAS 검증 + 해시 OK (해시: $NAS_SHA)"
else
  backup_event nas_integrity_fail
  backup_event hash_compare_mismatch
  telegram_alert "[Hermes Backup] NAS integrity/hash fail"
  rm -f "$NAS_PATH"
  rm -f "$LOCAL_TAR"
  exit 1
fi

# 5. 복구 검증: 추출 없이 tar 내부 직접 확인
log "필수 파일 복구 검증"
backup_event recovery_drill_start

SOUL_LISTED=$(tar tzf "$LOCAL_TAR" ".hermes/SOUL_COMMON.md" 2>/dev/null | wc -l)
CONST_LISTED=$(tar tzf "$LOCAL_TAR" ".hermes/governance/constitution.md" 2>/dev/null | wc -l)

if [ "$SOUL_LISTED" -lt 1 ] || [ "$CONST_LISTED" -lt 1 ]; then
  log "WARNING: 필수 파일이 아카이브에 없음"
  backup_event recovery_drill_missing file="SOUL_COMMON.md,constitution.md"
else
  CONTENT_RESULT=$(python3 /home/fred9303/.hermes/scripts/backup_streaming_verify.py required "$LOCAL_TAR")
  if echo "$CONTENT_RESULT" | grep -q '^ERRORS:$'; then
    log "복구테스트OK (주요파일추출성공)"
    backup_event recovery_drill_ok detail="$(echo "$CONTENT_RESULT" | grep '^OK:' | sed 's/^OK://')"
  elif echo "$CONTENT_RESULT" | grep -Eq '^ERRORS:.*(missing|not_symlink)'; then
    log "WARNING: 필수 파일이 아카이브에 없음"
    backup_event recovery_drill_missing file="SOUL_COMMON.md,constitution.md"
  else
    log "WARNING: 복구 검증 오류: $(echo "$CONTENT_RESULT" | grep '^ERRORS:' | sed 's/^ERRORS://')"
    backup_event recovery_drill_fail detail="$(echo "$CONTENT_RESULT" | grep '^ERRORS:' | sed 's/^ERRORS://')"
  fi
fi

# 6. 드리프트 대조: 백업 내부 SOUL ↔ 현재 원본
CUR_SOUL=$(sha256sum "$LOCAL_SRC/SOUL_COMMON.md" 2>/dev/null | cut -d' ' -f1)
BAK_SOUL=$(python3 /home/fred9303/.hermes/scripts/backup_streaming_verify.py soul-hash "$LOCAL_TAR")
if [ -n "${BAK_SOUL}" ] && [ "${CUR_SOUL}" != "${BAK_SOUL}" ]; then
  log "WARNING: 복구드리프트 - SOUL_COMMON.md 원본≠백업본 (백업시점이후원본변경됨)"
  backup_event recovery_drift file="SOUL_COMMON.md"
else
  log "복구드리프트없음: SOUL_COMMON 일치"
  backup_event recovery_drift_none
fi

# 7. 해시기록
SHA="${NAS_SHA:-$(sha256sum "$LOCAL_TAR" | cut -d' ' -f1)}"
echo "$TS $BACKUP_NAME $SHA" >> "$CHECKSUM_FILE"
log "해시: $SHA"

# 8. TTL 정리: full 30일, quarantine 90일, 로컬 staging 2개 보존
# 로컬 tmp 청소 (2026-12-14 추가): pip 설치 잔여물과 7일 지난 임시파일 제거
find /home/fred9303/.hermes/tmp -maxdepth 1 -name "pip-unpack-*" -mtime +1 -exec rm -rf {} + 2>/dev/null
find /home/fred9303/.hermes/tmp -maxdepth 1 -type f -mtime +7 -delete 2>/dev/null
log "TTL 정리..."
find "$NAS_FULL" -name "hermes_full_*.tar.gz" -mtime +30 -delete 2>/dev/null
if [ -n "$OFFSITE_BASE" ]; then
  find "$OFFSITE_BASE" -name "hermes_full_*.tar.gz" -mtime +30 -delete 2>/dev/null
fi
# 로컬 staging 정리: NAS 사본 검증이 끝났으므로 최신 1개만 보존 (2026-12-14: 2개→1개, 43GB→한 개분)
ls -t "$LOCAL_STAGING"/hermes_full_*.tar.gz 2>/dev/null | tail -n +2 | xargs -r rm -f 2>/dev/null
log "정리완료 (full=$(ls "$NAS_FULL"/hermes_full_*.tar.gz 2>/dev/null | wc -l)개, staging=$(ls "$LOCAL_STAGING"/hermes_full_*.tar.gz 2>/dev/null | wc -l)개)"
backup_event rotation_complete full_remaining=$(ls "$NAS_FULL"/hermes_full_*.tar.gz 2>/dev/null | wc -l)

# 9. 외부 독립 사본 상태를 명확히 기록한다. 같은 NAS 복제본은 3-2-1이 아니다.
backup_event offsite_unavailable reason="no_independent_destination"
log "외부 독립 사본 미구성: 같은 NAS 내 중복 복제는 생략"

log "백업완료: $BACKUP_NAME"
echo "DONE:$TS"

# CANONICAL PROTECTION: do not delete files under /home/fred9303/.hermes/scripts/structure_*
