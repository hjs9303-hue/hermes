#!/bin/bash
set -u
# backup_lib.sh — 공통 백업 유틸리티
# 사용: source /home/fred9303/.hermes/scripts/backup_lib.sh

JSONL_LOG="/home/fred9303/.hermes/logs/backup_events.jsonl"
export JSONL_LOG

jsonl_log() {
  local event="$1"; shift
  local ts
  ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
  printf '{"ts":"%s","event":"%s","src":"%s","backup":"%s","data":{%s}}\n' \
    "$ts" "$event" "${BACKUP_SRC:-unknown}" "${BACKUP_NAME:-unknown}" "$*" >> "$JSONL_LOG"
}

telegram_alert() {
  local msg="$1"
  # 1. 쉬운 상세 설명 및 한글화 발송기(send_telegram_alert.py) 우선 호출
  if [ -x "/usr/bin/python3" ] && [ -f "/home/fred9303/.hermes/scripts/send_telegram_alert.py" ]; then
    /usr/bin/python3 /home/fred9303/.hermes/scripts/send_telegram_alert.py "$msg" >/dev/null 2>&1 || true
  else
    local token="${TELEGRAM_BOT_TOKEN:-}"
    local chat="${TELEGRAM_CHAT_ID:-}"
    if [ -n "$token" ] && [ -n "$chat" ]; then
      curl -s -X POST "https://api.telegram.org/bot$token/sendMessage" \
        --data-urlencode "chat_id=$chat" \
        --data-urlencode "text=$msg" >/dev/null 2>&1 || true
    fi
  fi
  jsonl_log telegram_alert "message=$(echo "$msg" | tr '"' "'" | sed 's/"/\\"/g')"
}

nas_healthcheck() {
  local nas_base="${1:-/mnt/nas_10tb/hermes/99_시스템_운영_백업/backups}"
  local nas_full="$nas_base/full"
  jsonl_log nas_healthcheck_start
  if ! mountpoint -q /mnt/nas_10tb; then
    jsonl_log nas_healthcheck_fail reason="not_mounted"
    telegram_alert "[Hermes Backup] NAS not mounted"
    return 1
  fi
  mkdir -p "$nas_full"
  local test_file="$nas_full/.hermes_backup_write_test"
  if ! printf 'hermes-backup-test' > "$test_file" 2>/dev/null; then
    jsonl_log nas_healthcheck_fail reason="write_denied"
    telegram_alert "[Hermes Backup] NAS write denied"
    return 1
  fi
  rm -f "$test_file" 2>/dev/null || true
  local usage
  usage=$(df -h /mnt/nas_10tb | awk 'NR==2{print $5}' | tr -d '%')
  if [ -n "$usage" ] && [ "$usage" -ge 95 ]; then
    jsonl_log nas_healthcheck_warn usage_pct="$usage"
  else
    jsonl_log nas_healthcheck_ok usage_pct="${usage:-unknown}"
  fi
  return 0
}

check_3_2_1() {
  local t1=0 t2=0 t3=0
  [ -f "${1:-}" ] && t1=1 || t1=0
  [ -d "${2:-}" ] && t2=1 || t2=0
  if [ -n "${OFFSITE_BASE:-}" ] && [ -d "${OFFSITE_BASE:-}" ]; then
    t3=1
  else
    t3=0
  fi
  jsonl_log "321_check" t1="$t1" t2="$t2" t3="$t3"
  if [ "$t1" -eq 1 ] && [ "$t2" -eq 1 ] && [ "$t3" -eq 1 ]; then
    return 0
  else
    telegram_alert "[Hermes Backup] 3-2-1 FAIL t1=$t1 t2=$t2 t3=$t3 backup=${BACKUP_NAME:-unknown}"
    return 1
  fi
}

backup_event() {
  jsonl_log "$@"
}

# ============================================================================
# 261230 P0 공통 가드 (flock 직렬화 · .partial 원자 확정 · 심링크 계약 검증)
#   - 모든 백업 스크립트가 같은 락(~/.hermes/state/heavy_backup.lock)으로 한 줄로 선다.
#   - NAS 전송은 .partial 임시이름 → 크기/SHA256 재확인 → mv 최종 확정(실패 시 이전 정상본 보존).
#   - 심링크는 (원래경로, 실경로, 크기, SHA256)만 기록한다. 비밀 원문은 절대 출력하지 않는다.
#   - 전체 롤백(1초): BACKUP_P0_GUARD_V1=0  (호출 스크립트가 이 블록 호출을 건너뜀)
# ============================================================================
HEAVY_BACKUP_LOCK_DEFAULT="/home/fred9303/.hermes/state/heavy_backup.lock"
HEAVY_BACKUP_LOCK_FD="${HEAVY_BACKUP_LOCK_FD:-6}"
SYMLINK_CONTRACT_LOG="${BACKUP_SYMLINK_CONTRACT_LOG:-/home/fred9303/.hermes/logs/backup_symlink_contract.jsonl}"

export HEAVY_BACKUP_LOCK_DEFAULT HEAVY_BACKUP_LOCK_FD SYMLINK_CONTRACT_LOG

heavy_lock_file() {
  printf '%s' "${HEAVY_BACKUP_LOCK_FILE:-$HEAVY_BACKUP_LOCK_DEFAULT}"
}

file_sha256() {  # 파일 내용을 출력하지 않고 해시만 낸다
  /usr/bin/sha256sum "$1" 2>/dev/null | cut -d' ' -f1
}

# heavy_lock_acquire <owner> [wait_sec]
#   공통 heavy_backup.lock 을 fd 6 으로 잡는다. 0=획득, 75=대기 초과(경합).
#   대기/획득/초과는 락 옆 .log(json 아님 평문)에 한 줄 남긴다.
heavy_lock_acquire() {
  local owner="${1:-backup}" wait_s="${2:-${HEAVY_BACKUP_LOCK_WAIT:-1800}}"
  local lock_file fd t0 t1
  lock_file="$(heavy_lock_file)"
  fd="${HEAVY_BACKUP_LOCK_FD}"
  mkdir -p "$(dirname "$lock_file")" 2>/dev/null || true
  eval "exec ${fd}>>\"\$lock_file\"" || return 75
  t0=$(date +%s)
  if flock -w "$wait_s" "$fd"; then
    t1=$(date +%s)
    HEAVY_LOCK_WAITED=$((t1 - t0))
    printf '%s heavy_lock acquired owner=%s waited=%ss lock=%s\n' \
      "$(date '+%Y-%m-%d %H:%M:%S')" "$owner" "$HEAVY_LOCK_WAITED" "$lock_file" >> "${lock_file}.log" 2>/dev/null || true
    return 0
  fi
  HEAVY_LOCK_WAITED="$wait_s"
  printf '%s heavy_lock TIMEOUT owner=%s waited=%ss lock=%s\n' \
    "$(date '+%Y-%m-%d %H:%M:%S')" "$owner" "$wait_s" "$lock_file" >> "${lock_file}.log" 2>/dev/null || true
  return 75
}

# nas_partial_verify_commit <src> <partial> <final>
#   partial 의 크기와 SHA256 이 src 와 모두 같을 때만 final 로 mv(원자 확정).
#   불일치/누락이면 final 을 건드리지 않고 1 반환(이전 정상 백업 보존).
#   내용은 출력하지 않는다.
nas_partial_verify_commit() {
  local src="$1" partial="$2" final="$3" ssz psz ssha psha
  [ -s "$src" ] || return 1
  [ -f "$partial" ] || return 1
  ssz=$(stat -c%s "$src" 2>/dev/null || echo -1)
  psz=$(stat -c%s "$partial" 2>/dev/null || echo -2)
  [ "$ssz" = "$psz" ] || return 1
  ssha=$(file_sha256 "$src")
  psha=$(file_sha256 "$partial")
  [ -n "$ssha" ] && [ "$ssha" = "$psha" ] || return 1
  mv -f "$partial" "$final"
}

# nas_rsync_partial_commit <src_file> <dst_file>
#   단일 파일 rsync 전송을 <dst>.partial 로 받고 크기/SHA256 검증 뒤에만 <dst> 로 확정.
#   실패 시 <dst>.partial 만 정리하고 기존 <dst> 는 보존하며 rc!=0 반환.
nas_rsync_partial_commit() {
  local src="$1" dst="$2" tmp="${2}.partial" rc=0
  mkdir -p "$(dirname "$dst")" 2>/dev/null || true
  /usr/bin/rsync -a --timeout=600 "$src" "$tmp" || rc=$?
  if [ "$rc" -ne 0 ]; then
    rm -f "$tmp" 2>/dev/null || true
    return "$rc"
  fi
  if nas_partial_verify_commit "$src" "$tmp" "$dst"; then
    return 0
  fi
  rm -f "$tmp" 2>/dev/null || true
  return 1
}

# 기본 심링크 계약 목록: "<원래(심링크)경로>|<기대 실경로>"
backup_symlink_contracts() {
  printf '%s\n' \
    "/home/fred9303/.hermes/config/llm-proxy.env|/home/fred9303/.hermes/runtime/config/llm-proxy.env" \
    "/home/fred9303/.hermes/config/investment_automation.yaml|/home/fred9303/.hermes/runtime/config/investment_automation.yaml" \
    "/home/fred9303/.hermes/config/llm-proxy-tuning.md|/home/fred9303/.hermes/runtime/config/llm-proxy-tuning.md" \
    "/home/fred9303/.hermes/config/hermes_runtime_policy.md|/home/fred9303/.hermes/governance/HERMES_RUNTIME_POLICY.md"
}

# symlink_contract_check <link_path> [expected_real_path]
#   (원래경로, 실경로, 크기, SHA256) 계약을 확인해 JSONL 로 기록하고 한 줄 요약을 낸다.
#   비밀 원문은 읽어서 해시만 계산하며 절대 출력/기록하지 않는다. 0=PASS, 1=FAIL
symlink_contract_check() {
  local link="$1" expected="${2:-}" real="" size=0 sha="" status="OK" reason="" ts line
  if [ -L "$link" ]; then
    real="$(readlink -f "$link" 2>/dev/null || true)"
  elif [ -e "$link" ]; then
    real="$(readlink -f "$link" 2>/dev/null || true)"
    status="FAIL"; reason="not_symlink"
  else
    status="FAIL"; reason="missing"
  fi
  if [ "$status" = "OK" ]; then
    if [ -z "$real" ] || [ ! -f "$real" ]; then
      status="FAIL"; reason="broken_or_not_file"
    elif [ -n "$expected" ] && [ "$real" != "$expected" ]; then
      status="FAIL"; reason="target_mismatch"
    else
      size=$(stat -c%s "$real" 2>/dev/null || echo 0)
      if [ "$size" -le 0 ]; then
        status="FAIL"; reason="zero_size"
      else
        sha=$(file_sha256 "$real")
        [ -n "$sha" ] || { status="FAIL"; reason="sha_failed"; }
      fi
    fi
  fi
  ts="$(date -Is)"
  line=$(printf '{"ts":"%s","status":"%s","link":"%s","real":"%s","size":%s,"sha256":"%s","reason":"%s"}' \
    "$ts" "$status" "$link" "${real:-}" "${size:-0}" "${sha:-}" "${reason:-}")
  printf '%s\n' "$line" >> "$SYMLINK_CONTRACT_LOG" 2>/dev/null || true
  if [ "$status" = "OK" ]; then
    printf 'SYMLINK_CONTRACT_OK link=%s real=%s size=%s sha256=%s\n' "$link" "$real" "$size" "$sha"
    return 0
  fi
  printf 'SYMLINK_CONTRACT_FAIL link=%s real=%s reason=%s\n' "$link" "${real:-}" "${reason:-}" >&2
  return 1
}

symlink_contract_check_all() {  # 기본 계약 4건 일괄 확인(하나라도 실패면 1)
  local ok=0 link exp
  while IFS='|' read -r link exp; do
    [ -n "$link" ] || continue
    if ! symlink_contract_check "$link" "$exp"; then ok=1; fi
  done < <(backup_symlink_contracts)
  return "$ok"
}
