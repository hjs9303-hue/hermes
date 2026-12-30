#!/bin/bash
# 261220 muse_4 / 261221 갈래C 수리: 핵심 데이터 암호화 오프사이트 백업 (restic -> 구글 드라이브)
# 수리: 동시 실행 잠금, --retry-lock, 저장소 없을 때만 init, forget 실패를 성공으로 위장 금지
set -uo pipefail
# 261230 P0: 공통 가드 헬퍼(flock·심링크 계약). 롤백: BACKUP_P0_GUARD_V1=0
source /home/fred9303/.hermes/scripts/backup_lib.sh
export RESTIC_REPOSITORY="rclone:jiwoo:"
export RESTIC_PASSWORD_FILE=/home/fred9303/.hermes/config/restic_offsite_password
LOG=/home/fred9303/.hermes/logs/offsite_backup.log
exec 9>"$HOME/.hermes/offsite_backup.lock"
if ! flock -n 9; then echo "$(date -Is) SKIP already running" >> "$LOG"; exit 75; fi
# 261230 P0: 공통 heavy_backup.lock 직렬화 — 4tb/PG/nvme 와 동시 쓰기 경합 차단
#   순서: 전용 락 → heavy 락 → backup_src 락 (역순 대기로 인한 교착 방지). 롤백: OFFSITE_HEAVY_LOCK_V1=0
if [ "${BACKUP_P0_GUARD_V1:-1}" != "0" ] && [ "${OFFSITE_HEAVY_LOCK_V1:-1}" != "0" ]; then
  _hl_t0=$(date +%s)
  if ! heavy_lock_acquire "offsite_backup" "${HEAVY_BACKUP_LOCK_WAIT_OFFSITE:-1800}"; then
    echo "$(date -Is) SKIP heavy_backup.lock 대기 초과(${HEAVY_BACKUP_LOCK_WAIT_OFFSITE:-1800}s) — 다른 백업 실행 중 (rc=75)" >> "$LOG"
    exit 75
  fi
  _hl_wait=$(( $(date +%s) - _hl_t0 ))
  if [ "$_hl_wait" -ge 1 ]; then echo "$(date -Is) heavy_backup.lock 대기 ${_hl_wait}s 후 시작" >> "$LOG"; fi
fi
# 2026-12-21 muse_2 (261221-555): 같은 원본(공유 폴더)을 읽는 백업끼리 겹치지 않게 한 줄로 세운다.
exec 8>"$HOME/.hermes/backup_src.lock"
if ! flock -w 1800 8; then echo "$(date -Is) SKIP lock wait exceeded 1800s (다른 백업이 같은 원본을 읽는 중)" >> "$LOG"; exit 75; fi
if [ ! -f "$RESTIC_PASSWORD_FILE" ]; then
  echo "$(date -Is) FAIL password file missing (자동 생성 금지: 기존 저장소와 불일치 위험)" >> "$LOG"; exit 1
fi
if ! restic cat config --no-lock >/dev/null 2>&1; then
  echo "$(date -Is) repo config not found, init 시도" >> "$LOG"
  restic init >> "$LOG" 2>&1 || { echo "$(date -Is) FAIL init" >> "$LOG"; exit 1; }
fi
# 261230 P0-2: 오프사이트 누락 보강 — research.db(WAL 온라인 백업 스냅샷)·.env·실제 llm-proxy.env(심링크 원본).
#   state/scan_registry.json·state/llm_router.json·config/providers.yaml 은 이미 state·config 경로로 포함됨.
#   롤백(1초): OFFSITE_P0_COVER_V1=0
EXTRA_PATHS=()
if [ "${OFFSITE_P0_COVER_V1:-1}" != "0" ]; then
  RESEARCH_SNAP=/home/fred9303/nvme_backups/research_db.snapshot.db
  if [ -s /home/fred9303/.hermes/data/research.db ] \
     && /usr/bin/sqlite3 /home/fred9303/.hermes/data/research.db ".backup '${RESEARCH_SNAP}.tmp.offsite'" 2>/dev/null \
     && mv -f "${RESEARCH_SNAP}.tmp.offsite" "$RESEARCH_SNAP"; then
    EXTRA_PATHS+=("$RESEARCH_SNAP")
  else
    echo "$(date -Is) WARN research.db snapshot failed — offsite research.db skipped" >> "$LOG"
  fi
  for _p in /home/fred9303/.hermes/.env /home/fred9303/.hermes/runtime/config/llm-proxy.env; do
    if [ -s "$_p" ] && [ ! -L "$_p" ]; then
      EXTRA_PATHS+=("$_p")
    else
      echo "$(date -Is) WARN offsite source missing/0B/symlink: $_p" >> "$LOG"
    fi
  done
  # 261230 P0: 심링크 계약 검증 — config/* 심링크의 (원래경로, 실경로, 크기, SHA256)을 기록하고
  #   실파일이 있으면 담을 대상에 추가한다(config 디렉터리에는 0B 심링크만 담기던 문제 보강).
  #   비밀 원문은 출력하지 않는다. 롤백: BACKUP_SYMLINK_CONTRACT_V1=0
  if [ "${BACKUP_SYMLINK_CONTRACT_V1:-1}" != "0" ]; then
    while IFS= read -r _cl; do
      echo "$(date -Is) $_cl" >> "$LOG"
      case "$_cl" in
        SYMLINK_CONTRACT_OK*|SYMLINK_CONTRACT_FAIL*)
          _link="${_cl#*link=}"; _link="${_link%% *}"
          _real="$(readlink -f "$_link" 2>/dev/null || true)"
          if [ -n "$_real" ] && [ -s "$_real" ] && [ ! -L "$_real" ]; then
            _dup=0
            for _e in "${EXTRA_PATHS[@]}"; do [ "$_e" = "$_real" ] && _dup=1; done
            [ "$_dup" -eq 1 ] || EXTRA_PATHS+=("$_real")
          fi
          ;;
      esac
    done < <(symlink_contract_check_all 2>&1 || true)
  fi
fi
restic backup --retry-lock 10m --tag weekly \
  --exclude '/home/fred9303/.hermes/config/restic_offsite_password' \
  --exclude '**/dist' --exclude '**/backups' --exclude '**/__pycache__' \
  --exclude '**/restic_repo' \
  /home/fred9303/.hermes/local_queue \
  /home/fred9303/.hermes/state \
  /home/fred9303/.hermes/scripts \
  /home/fred9303/.hermes/config \
  /home/fred9303/.hermes/services/runtime/dashboard/music_src \
  /home/fred9303/.hermes/services/runtime/dashboard/index_src \
  /home/fred9303/.hermes/services/actual/data \
  /home/fred9303/.hermes/services/beszel/beszel_data \
  /home/fred9303/.hermes/services/changedetection/datastore \
  /home/fred9303/.hermes/services/yuvomi/data \
  /home/fred9303/.hermes/services/yuvomi/backups \
  /home/fred9303/.hermes/services/navidrome/data \
  /home/fred9303/.hermes/services/opengym/data \
  /home/fred9303/.hermes/*.md \
  /mnt/nas_10tb/hermes/04_에이전트_협업/공유 \
  "${EXTRA_PATHS[@]}" \
  >> "$LOG" 2>&1
RC=$?
if [ "$RC" -ne 0 ] && [ "$RC" -ne 3 ]; then
  echo "$(date -Is) FAIL backup rc=$RC" >> "$LOG"; exit "$RC"
fi
echo "$(date -Is) snapshot ok rc=$RC" >> "$LOG"
if restic forget --retry-lock 10m --keep-weekly 4 --keep-monthly 3 --prune >> "$LOG" 2>&1; then
  echo "$(date -Is) offsite ok" >> "$LOG"
else
  echo "$(date -Is) FAIL forget/prune rc=$? (스냅샷은 있으나 정리 실패)" >> "$LOG"; exit 1
fi
