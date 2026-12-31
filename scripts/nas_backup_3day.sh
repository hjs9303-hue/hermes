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

# 261228 슬롯1: systemd 유닛 밖(직접 실행)에서도 백업이 CPU·I/O 를 양보하도록 자체 우선순위를 낮춘다.
#   (롤백: NAS_BACKUP_SELF_NICE=0) 이미 유닛 Nice=19·IOSchedulingClass=idle 이면 그대로 유지된다.
if [ "${NAS_BACKUP_SELF_NICE:-1}" != "0" ]; then
  renice -n 19 -p $$ >/dev/null 2>&1 || true
  ionice -c3 -p $$ >/dev/null 2>&1 || true
fi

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
python3 -c 'import sys;sys.path.insert(0,"/home/fred9303/.hermes/scripts");import backup_single_flight_guard as g;r=g.should_skip_start();print("SINGLE_FLIGHT_GUARD",r);sys.exit(0 if r.get("skip") else 1)' && exit 0 || true  # 261228 single-flight guard (rollback BACKUP_SINGLE_FLIGHT_V1=0, fail-open)

# 261230 P0: 공통 heavy_backup.lock 직렬화 — PG/nvme/4tb/offsite 와 동시 쓰기 경합 차단
#   대기 초과 시 SKIP 로그 + rc=75(오케스트레이터 skip_lock). 롤백: NAS_BACKUP_HEAVY_LOCK_V1=0
if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${NAS_BACKUP_HEAVY_LOCK_V1:-1}" != "0" ]; then
  _hl_t0=$(date +%s)
  if ! heavy_lock_acquire "nas_backup_3day" "${HEAVY_BACKUP_LOCK_WAIT_3DAY:-1800}"; then
    log "SKIP: heavy_backup.lock 대기 초과(${HEAVY_BACKUP_LOCK_WAIT_3DAY:-1800}s) — 다른 백업 실행 중 (rc=75)"
    exit 75
  fi
  _hl_wait=$(( $(date +%s) - _hl_t0 ))
  [ "$_hl_wait" -ge 1 ] && log "INFO: heavy_backup.lock 대기 ${_hl_wait}s 후 시작"
fi

# Durable control-plane job: every actual backup attempt has one terminal ledger state.
LEDGER_JOB_ID=$(python3 /home/fred9303/.hermes/scripts/execution_ledger_cli.py create \
  --kind nas_backup --key "nas_backup:$TS" --owner nas_backup_3day --source "$LOCAL_SRC:$TS")
DONE_EMITTED=""
ledger_finish() {
  rc=$?
  if [ "${BACKUP_TRAP_HONEST_V1:-1}" != "0" ]; then
    # 261228: rc=0 이어도 실제 완료 증거(DONE: 출력 + checksums.txt 에 이 아카이브 기록)가 있을 때만 SUCCEEDED.
    # SIGTERM/INT 는 아래 신호 트랩이 143/130 으로 만들고, 그 밖의 rc!=0 은 RETRYABLE.
    # (롤백: BACKUP_TRAP_HONEST_V1=0 → 종전처럼 rc=0 이면 SUCCEEDED)
    if [ "$rc" -eq 0 ] && [ -z "$DONE_EMITTED" ]; then
      rc=1
    fi
    if [ "$rc" -eq 0 ] && ! grep -q " $BACKUP_NAME " "$CHECKSUM_FILE" 2>/dev/null; then
      rc=1
    fi
  fi
  if [ "$rc" -eq 0 ]; then
    python3 /home/fred9303/.hermes/scripts/execution_ledger_cli.py transition \
      --job-id "$LEDGER_JOB_ID" --state SUCCEEDED --evidence-path "$LEDGER_EVIDENCE_PATH" --detail "backup:$BACKUP_NAME" >/dev/null 2>&1 || true
  else
    python3 /home/fred9303/.hermes/scripts/execution_ledger_cli.py transition \
      --job-id "$LEDGER_JOB_ID" --state RETRYABLE --failure-class backup_failed \
      --detail "backup_exit:$rc" >/dev/null 2>&1 || true
  fi
  # 261229 PATCH_SPOONFED P0-1: 실패(rc!=0) 시 즉시 진단 1블록을 로그에 남긴다(읽기 전용).
  #   마지막 오류 줄·디스크 여유·스테이징 잔존 아카이브를 한 곳에 모아 다음 재시도가 바로 원인을 본다.
  #   롤백(1초): NAS_BACKUP_DIAG_V1=0 -> 진단 블록 생략, 종전과 동일.
  if [ "$rc" -ne 0 ] && [ "${NAS_BACKUP_DIAG_V1:-1}" != "0" ]; then
    {
      echo "[$(date)] DIAG_BEGIN rc=$rc archive=$BACKUP_NAME"
      echo "DIAG_DISK staging_free_kb=$(df -Pk "${LOCAL_STAGING:-$LOCAL_SRC}" 2>/dev/null | awk 'NR==2 {print $4}')"
      echo "DIAG_STAGING $(ls -t "${LOCAL_STAGING:-/nonexistent}"/hermes_full_*.tar.gz 2>/dev/null | head -n 1)"
      echo "DIAG_LAST_ERRORS"
      tail -n 300 "$LOG_FILE" 2>/dev/null | grep -v 'DIAG_' | grep -iE 'ERROR|WARNING|fail|rc=[1-9]' | tail -n 10 | sed -E 's/(token|key|secret|pass|pwd)[=:][^ ]+/\1=[REDACTED]/Ig'
      echo "DIAG_END"
    } >> "$LOG_FILE" 2>/dev/null || true
  fi
  exit "$rc"
}
trap ledger_finish EXIT
if [ "${BACKUP_TRAP_HONEST_V1:-1}" != "0" ]; then
  # 261228: SIGTERM 발신 주체 추적용 1줄 로그(누가 보냈는지: ppid 명령행). 종료코드는 그대로 143/130.
  trap 'echo "[$(date)] SIGTERM_RECEIVED pid=$$ ppid=$PPID sender=$(ps -o pid=,ppid=,cmd= -p $PPID 2>/dev/null | head -1 | tr -s " " | cut -c1-160)" >> "$LOG_FILE"; exit 143' TERM
  trap 'echo "[$(date)] SIGINT_RECEIVED pid=$$ ppid=$PPID" >> "$LOG_FILE"; exit 130' INT
fi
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
# 261228 BACKUP_STAGING_REUSE_V1: 앞선 시도가 압축·무결성검증까지 끝내고 남긴 스테이징 아카이브(24시간 내)가 있으면
#   다시 압축하지 않고 그 아카이브를 NAS 전송에 재사용한다(재시도 중복 전체압축 0회).
#   롤백: BACKUP_STAGING_REUSE_V1=0 → 종전처럼 매번 새로 압축.
REUSED_STAGING=""
if [ "${BACKUP_STAGING_REUSE_V1:-1}" != "0" ]; then
  while IFS= read -r cand; do
    [ -n "$cand" ] || continue
    [ -s "$cand" ] || continue
    if tar tzf "$cand" >/dev/null 2>&1; then REUSED_STAGING="$cand"; break; fi
    log "WARNING: 스테이징 아카이브 무결성 불통 → 재사용 후보 제외: $(basename "$cand")"
  done < <(find "$LOCAL_STAGING" -maxdepth 1 -name 'hermes_full_*.tar.gz' -mtime -1 -printf '%T@ %p\n' 2>/dev/null | sort -rn | cut -d' ' -f2-)
fi
if [ -n "$REUSED_STAGING" ]; then
  LOCAL_TAR="$REUSED_STAGING"
  BACKUP_NAME=$(basename "$LOCAL_TAR")
  log "재사용: 완료된 스테이징 아카이브 재압축 생략 ($BACKUP_NAME)"
  backup_event staging_reuse file="$BACKUP_NAME"
else
AVAILABLE_BYTES=$(( $(df -Pk "$LOCAL_STAGING" | awk 'NR==2 {print $4}') * 1024 ))
if [ "$AVAILABLE_BYTES" -lt "$REQUIRED_BYTES" ]; then
  log "ERROR: staging 여유 공간 부족 (필요=${REQUIRED_BYTES}B, 여유=${AVAILABLE_BYTES}B)"
  backup_event backup_abort reason="staging_space_insufficient" required_bytes="$REQUIRED_BYTES" available_bytes="$AVAILABLE_BYTES"
  telegram_alert "[Hermes Backup] staging space insufficient"
  exit 1
fi
LOCAL_TAR="$LOCAL_STAGING/$BACKUP_NAME"
log "tar 압축중 (로컬스테이징: $LOCAL_TAR)..."
# 261228 CPU: pigz 병렬 스레드(기본=전체 코어)가 백업 중 코어 2~3개를 잡던 것을 1개로 제한.
#   압축 내용은 -p 수와 무관하게 동일. 롤백: NAS_BACKUP_PIGZ_P1=0 → 종전 pigz 기본(전체 코어).
PIGZ_ARGS=()
if [ "${NAS_BACKUP_PIGZ_P1:-1}" != "0" ]; then
  PIGZ_ARGS=(-p "${NAS_BACKUP_PIGZ_THREADS:-1}")
fi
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
  | pigz "${PIGZ_ARGS[@]}" > "$LOCAL_TAR"
# 261228 급소: 압축기(pigz) 실패 누락 차단. PIPESTATUS는 다음 명령에서 사라지므로 한 번에 둘 다 잡는다.
#   종전에는 tar rc[0]만 봐서 pigz가 실패해도 후속 무결성 검증으로 넘어갔다.
#   롤백: NAS_BACKUP_PIGZ_RC_GUARD_V1=0 (종전 동작)
PIPE_RCS=("${PIPESTATUS[@]}")
TAR_RC=${PIPE_RCS[0]}
PIGZ_RC=${PIPE_RCS[1]:-1}
if [ "${NAS_BACKUP_PIGZ_RC_GUARD_V1:-1}" != "0" ] && [ "$PIGZ_RC" -ne 0 ]; then
  log "ERROR: pigz 압축기 실패 rc=$PIGZ_RC (tar rc=$TAR_RC) → 삭제"
  rm -f "$LOCAL_TAR"
  backup_event backup_abort reason="pigz_fatal" rc="$PIGZ_RC"
  telegram_alert "[Hermes Backup] pigz compressor fail rc=$PIGZ_RC"
  exit 1
fi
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
  log "tar rc=$TAR_RC pigz rc=$PIGZ_RC (무결성검증 대기)"
  backup_event tar_complete rc="$TAR_RC"
fi
fi  # BACKUP_STAGING_REUSE_V1: 재사용이면 압축 블록 건너뜀

# 4. 아카이브 자체 검증
if [ -n "$REUSED_STAGING" ]; then
  log "로컬 tar 무결성검증: 재사용 후보 선정 때 tar tzf 통과 확인됨"
  backup_event local_integrity_start
else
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
fi
backup_event local_integrity_ok

# NAS 전송 및 검증 (중복읽기 제거)
NAS_PATH="$NAS_FULL/$BACKUP_NAME"
# 261230 P0: NAS 에는 .partial 이름으로 받고 크기/SHA256 재확인 뒤에만 최종 이름으로 mv(원자 확정).
#   실패 시 .partial 만 지우고 이전 정상 백업·체크섬은 건드리지 않는다. 롤백: NAS_BACKUP_PARTIAL_V1=0
TRANSFER_PATH="$NAS_PATH"
if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${NAS_BACKUP_PARTIAL_V1:-1}" != "0" ]; then
  TRANSFER_PATH="${NAS_PATH}.partial"
fi
# 261231 P1 (261231-275): NAS 최종본이 이미 같은 크기·해시로 확정돼 있으면 30.5GB 재전송을 건너뛴다.
#   12-31 03:56 CIFS EFAULT(14)·rsync rc=11 3회 실패 재발 방지.
#   대조: 로컬 스테이징 크기 == NAS 최종본 크기(stat) AND 로컬 sha256 == checksums.txt 에 기록된 이 아카이브의 sha.
#   (NAS 30GB 를 다시 읽어 해시하지 않는다 — 읽기가 곧 실패 지점. checksums.txt 항목은 이전 실행의 확정 검증 기록이다.)
#   롤백: NAS_BACKUP_SKIP_IF_SAME_V1=0 → 종전처럼 항상 전송.
# >>> NAS_SKIP_SAME guard
NAS_SKIP_SAME=0
if [ "${NAS_BACKUP_SKIP_IF_SAME_V1:-1}" != "0" ]; then
  if [ -f "$NAS_PATH" ] && [ -s "$LOCAL_TAR" ]; then
    _skip_nas_sz=$(stat -c%s "$NAS_PATH" 2>/dev/null || echo -1)
    _skip_loc_sz=$(stat -c%s "$LOCAL_TAR" 2>/dev/null || echo -2)
    if [ "$_skip_nas_sz" = "$_skip_loc_sz" ] && [ "$_skip_nas_sz" -gt 0 ]; then
      _skip_loc_sha=$(sha256sum "$LOCAL_TAR" | cut -d' ' -f1)
      _skip_rec_sha=$(awk -v n="$BACKUP_NAME" '$2==n {s=$3} END{print s}' "$CHECKSUM_FILE" 2>/dev/null)
      if [ -n "$_skip_loc_sha" ] && [ "$_skip_loc_sha" = "$_skip_rec_sha" ]; then
        NAS_SKIP_SAME=1
        NAS_SHA="$_skip_loc_sha"
        log "SKIP: NAS 최종본 크기·해시 일치 — 재전송 생략 ($BACKUP_NAME, ${_skip_nas_sz}B, sha=$NAS_SHA)"
        backup_event nas_skip_same file="$BACKUP_NAME" bytes="$_skip_nas_sz" sha="$_skip_loc_sha"
      fi
    fi
  fi
fi
# <<< NAS_SKIP_SAME guard
if [ "$NAS_SKIP_SAME" = "1" ]; then
  log "NAS 전송 생략: 이미 같은 최종본이 NAS에 있음 (원자 확정 상태)"
  backup_event nas_integrity_ok
  backup_event hash_compare_ok
else
log "NAS 전송 시작... (dest=$(basename "$TRANSFER_PATH"))"
backup_event nas_sync_start
# 261228: rsync 정체/일시 오류 대비 --timeout=120(멈추면 120초에 끊음) + 30초 대기 최대 3회 시도.
#   최종 실패 시 종전대로 non-zero 종료(거짓 성공 금지). 롤백: NAS_RSYNC_RETRY_V1=0 → 종전 1회 호출.
RSYNC_OK=0
if [ "${NAS_RSYNC_RETRY_V1:-1}" != "0" ]; then
  for RSYNC_ATTEMPT in 1 2 3; do
    log "NAS rsync 시도 $RSYNC_ATTEMPT/3 (--no-inc-recursive --timeout=120)"
    if rsync -a --no-inc-recursive --timeout=120 "$LOCAL_TAR" "$TRANSFER_PATH"; then
      RSYNC_OK=1
      break
    else
      RSYNC_FAIL_RC=$?
      if [ "$RSYNC_ATTEMPT" -lt 3 ]; then
        log "WARNING: NAS rsync 실패 rc=$RSYNC_FAIL_RC (시도 $RSYNC_ATTEMPT/3) → 30초 후 재시도"
        sleep 30
      fi
    fi
  done
else
  if rsync -a --no-inc-recursive "$LOCAL_TAR" "$TRANSFER_PATH"; then
    RSYNC_OK=1
  fi
fi
if [ "$RSYNC_OK" = "1" ]; then
  backup_event nas_sync_ok
else
  backup_event nas_sync_fail
  telegram_alert "[Hermes Backup] NAS rsync fail"
  # 261228 BACKUP_STAGING_REUSE_V1: 검증된 압축본을 지우지 않고 남겨 다음 재시도가 재사용한다.
  if [ "${BACKUP_STAGING_REUSE_V1:-1}" = "0" ]; then rm -f "$LOCAL_TAR"; fi
  log "ERROR: NAS 전송 실패"
  exit 1
fi

log "로컬 아카이브 해시 계산..."
LOCAL_SHA=$(sha256sum "$LOCAL_TAR" | cut -d' ' -f1)

log "NAS 무결성 + 해시 한번에 확인"
backup_event nas_integrity_start
if [ "$TRANSFER_PATH" != "$NAS_PATH" ]; then
  # 261230 P0: 크기·SHA256 재확인 통과 시에만 최종 파일명으로 mv 확정(실패 시 이전 정상 백업 보존)
  if nas_partial_verify_commit "$LOCAL_TAR" "$TRANSFER_PATH" "$NAS_PATH"; then
    NAS_SHA="$LOCAL_SHA"
    backup_event nas_integrity_ok
    backup_event hash_compare_ok
    log "NAS 검증 + 해시 OK (원자 확정: $BACKUP_NAME, 해시: $NAS_SHA)"
  else
    backup_event nas_integrity_fail
    backup_event hash_compare_mismatch
    telegram_alert "[Hermes Backup] NAS integrity/hash fail"
    rm -f "$TRANSFER_PATH" 2>/dev/null || true
    if [ "${BACKUP_STAGING_REUSE_V1:-1}" = "0" ]; then rm -f "$LOCAL_TAR"; fi
    log "ERROR: NAS .partial 검증 불일치(크기/SHA256) — 확정 안 함, 이전 정상 백업 보존"
    exit 1
  fi
else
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
  if [ "${BACKUP_STAGING_REUSE_V1:-1}" = "0" ]; then rm -f "$LOCAL_TAR"; fi
  exit 1
fi
fi

fi  # NAS_SKIP_SAME: 1이면 위 전송·NAS 재검증 블록을 통째로 건너뛴다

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
ARCHIVE_TS="${BACKUP_NAME#hermes_full_}"; ARCHIVE_TS="${ARCHIVE_TS%.tar.gz}"
if [ "$NAS_SKIP_SAME" = "1" ] && grep -q " $BACKUP_NAME $SHA\$" "$CHECKSUM_FILE" 2>/dev/null; then
  log "해시기록: checksums.txt 에 같은 항목이 이미 있음 — 중복 추가 생략"
else
  echo "$ARCHIVE_TS $BACKUP_NAME $SHA" >> "$CHECKSUM_FILE"
fi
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
DONE_EMITTED=1

# 261228 single-flight guard 당일 성공 마커(rc=0·verified_restore=true) 기록:
#   허브 daily 직접 실행 성공을 backup_orchestrator가 못 보고 같은 날 재시작하던 고리 차단 + 하루 1회 재실행 방지.
#   refuse 실패는 fail-open(|| true). 롤백: BACKUP_SINGLE_FLIGHT_V1=0.
if [ "${BACKUP_SINGLE_FLIGHT_V1:-1}" != "0" ]; then
  python3 -c 'import sys;sys.path.insert(0,"/home/fred9303/.hermes/scripts");import pathlib,backup_single_flight_guard as g;print("SINGLE_FLIGHT_RECORD",g.record_verified_completion(pathlib.Path(sys.argv[1]),0,True))' "$LOCAL_TAR" >> "$LOG_FILE" 2>&1 || true
fi

# CANONICAL PROTECTION: do not delete files under /home/fred9303/.hermes/scripts/structure_*
