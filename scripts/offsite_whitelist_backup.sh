#!/bin/bash
# 미개척지 Wave1 #5 — 오프사이트 restic 화이트리스트 백업 (기존 rclone:jiwoo: 저장소 재사용)
# - 새 계정·결제 없음: 기존 offsite_backup.sh 와 같은 저장소(rclone:jiwoo:)·비밀번호 파일을 쓴다.
# - 대상: ~/.hermes/state/offsite_include.txt (핵심 DB·설정·규칙, 10GB 이하)
# - 제외: ~/.hermes/state/offsite_exclude.txt (미디어·중첩 repo·비밀키 평문)
# - 신규 데몬/타이머 없음: 기존 오프사이트 창구에 수동/기존 스케줄에서 부를 수 있게만 둔다.
# - 롤백: OFFSITE_BACKUP_V1=0  → 아무 것도 하지 않고 rc=0
# - 시험: DRY_RUN=1  → restic --dry-run (저장소에 쓰지 않음)
set -uo pipefail

if [ "${OFFSITE_BACKUP_V1:-1}" = "0" ]; then
  echo "$(date -Is) disabled (OFFSITE_BACKUP_V1=0)"
  exit 0
fi

HERE="${HOME}/.hermes"
RESTIC_BIN="${RESTIC_BIN:-$HOME/.local/bin/restic}"
export RESTIC_REPOSITORY="${RESTIC_REPOSITORY:-rclone:jiwoo:}"
export RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HERE/config/restic_offsite_password}"
INCLUDE="${OFFSITE_INCLUDE:-$HERE/state/offsite_include.txt}"
EXCLUDE="${OFFSITE_EXCLUDE:-$HERE/state/offsite_exclude.txt}"
LOG="$HERE/logs/offsite_whitelist_backup.log"

log() { printf '%s %s\n' "$(date -Is)" "$*" >> "$LOG"; }

if [ ! -x "$RESTIC_BIN" ]; then
  RESTIC_BIN="$(command -v restic || true)"
fi
if [ -z "$RESTIC_BIN" ] || [ ! -x "$RESTIC_BIN" ]; then
  echo "FAIL restic not found"
  exit 1
fi
[ -f "$INCLUDE" ] || { log "FAIL include missing $INCLUDE"; echo "FAIL include missing $INCLUDE"; exit 1; }
[ -f "$EXCLUDE" ] || { log "FAIL exclude missing $EXCLUDE"; echo "FAIL exclude missing $EXCLUDE"; exit 1; }
[ -f "$RESTIC_PASSWORD_FILE" ] || { log "FAIL password file missing"; echo "FAIL password file missing"; exit 1; }

# 기존 offsite_backup.sh 와 같은 잠금 파일로 동시 실행을 막는다.
exec 9>"$HERE/offsite_backup.lock"
if ! flock -n 9; then
  log "SKIP already running (offsite_backup.lock)"
  echo "SKIP already running (offsite_backup.lock)"
  exit 75
fi

ARGS=(backup --retry-lock 10m --tag wave1-core --tag offsite-whitelist
      --files-from "$INCLUDE" --exclude-file "$EXCLUDE")
if [ "${DRY_RUN:-0}" = "1" ]; then
  ARGS+=(--dry-run)
fi

log "START restic ${ARGS[*]} repo=$RESTIC_REPOSITORY dry_run=${DRY_RUN:-0}"
"$RESTIC_BIN" "${ARGS[@]}" >> "$LOG" 2>&1
rc=$?
if [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ]; then
  log "OK rc=$rc (3=일부 파일 읽기 경고, 스냅샷은 생성됨)"
  echo "OK rc=$rc"
  exit 0
fi
log "FAIL rc=$rc"
echo "FAIL rc=$rc"
exit "$rc"
