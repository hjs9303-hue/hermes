#!/usr/bin/env bash
set -euo pipefail

# symlink_guard.sh - 심링크 생성/수정 전/후 구조적 검증 + 안전한 자동수정
# 용도: 무한루프, 깨진 심링크, self-symlink, write_file 영향 경로 보호
# 위치: ~/.hermes/scripts/symlink_guard.sh (정본)
# 5년 유지: 자동 백업, 변경 로그, dry-run, 롤링, 감사 추적

GUARD_VERSION="2.1"
HERMES_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="$HERMES_HOME/backups/symlink_backups"
LOG_DIR="$HERMES_HOME/logs/symlink_audit"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

log() { echo "[symlink_guard] $*"; }
warn() { echo "[symlink_guard] WARN: $*" >&2; }
fail() { echo "[symlink_guard] FAIL: $*" >&2; exit 1; }

# 디렉터리 초기화
init_dirs() {
  mkdir -p "$BACKUP_DIR" "$LOG_DIR"
}

# 사용법
usage() {
  cat <<EOF
Usage: $(basename "$0") <pre|post|fix|rollback> [options] <src> <target>
  pre   - 심링크 생성/수정 전 검증
  post  - 심링크 생성/수정 후 검증
  fix   - 자동수정 (백업 후 수정)
  rollback - 특정 백업에서 롤백
Options:
  --dry-run   - 실제 수정 없이 시뮬레이션
  --force     - 확인 없이 실행
  --backup-id - 특정 백업 ID 지정 (rollback용)
EOF
  exit 1
}

# 백업 생성
backup_symlink() {
  local link="$1"
  local backup_path="$BACKUP_DIR/$(basename "$link").bak_${TIMESTAMP}"
  
  if [ -L "$link" ]; then
    cp -a "$link" "$backup_path"
    log "백업 생성: $backup_path"
    echo "$backup_path"
  else
    log "심링크가 아니어서 백업 생략: $link"
    echo ""
  fi
}

# 변경 로그 기록
log_change() {
  local action="$1"
  local link="$2"
  local old_target="$3"
  local new_target="$4"
  local status="$5"
  
  local log_file="$LOG_DIR/symlink_changes_$(date +%Y%m%d).log"
  mkdir -p "$LOG_DIR"
  
  echo "$(date '+%Y-%m-%d %H:%M:%S') | $action | $link | $old_target -> $new_target | $status" >> "$log_file"
}

# 타겟 존재 확인
check_target_exists() {
  local target="$1"
  if [ ! -e "$target" ]; then
    fail "타겟이 존재하지 않습니다: $target"
  fi
}

# self-referential 확인
check_not_self_referential() {
  local src="$1"
  local target="$2"

  local abs_target
  if [[ "$target" = /* ]]; then
    abs_target="$target"
  else
    abs_target="$(cd "$(dirname "$src")" && pwd)/$target"
  fi

  if [ "$abs_target" = "$src" ]; then
    fail "self-referential 심링크 감지: $src -> $target"
  fi
}

# 체인 깊이 확인
check_chain_depth() {
  local src="$1"
  local max_depth="${2:-3}"
  local current="$src"
  local depth=0

  while [ -L "$current" ]; do
    depth=$((depth + 1))
    if [ "$depth" -gt "$max_depth" ]; then
      warn "심링크 체인 깊이가 ${max_depth}를 초과합니다: $src (깊이: $depth)"
      return 1
    fi
    local target
    target=$(readlink "$current")
    if [[ "$target" = /* ]]; then
      current="$target"
    else
      current="$(dirname "$current")/$target"
    fi
  done

  return 0
}

# write_file 보호 확인
check_write_file_protection() {
  local src="$1"

  if [[ "$src" =~ ^${HERMES_HOME}/scripts/.*\.(py|sh)$ ]]; then
    warn "write_file 보호 경로: $src"
    warn "  -> write_file 대신 /tmp에 작성 후 cp/Path.write_text()로 복사해야 합니다."
    return 1
  fi

  return 0
}

# 심링크 전체 검증
verify_links() {
  local broken_count=0
  local self_ref_count=0
  local deep_chain_count=0

  while IFS= read -r link; do
    if [ ! -e "$link" ]; then
      warn "broken 심링크: $link"
      broken_count=$((broken_count + 1))
    fi

    if [ -L "$link" ] && [ ! -e "$link" ]; then
      raw_target=$(readlink "$link" 2>/dev/null || echo "")
      abs_link="$(cd "$(dirname "$link")" && pwd)/$(basename "$link")"
      if [ "$raw_target" = "$abs_link" ]; then
        warn "self-referential 심링크: $link"
        self_ref_count=$((self_ref_count + 1))
      fi
    else
      resolved=$(readlink -f "$link" 2>/dev/null || echo "")
      if [ "$resolved" = "$link" ]; then
        warn "self-referential 심링크: $link"
        self_ref_count=$((self_ref_count + 1))
      fi
    fi

    if check_chain_depth "$link"; then
      :
    else
      deep_chain_count=$((deep_chain_count + 1))
    fi
  done < <(find "$HERMES_HOME" -path "*/backups/*" -prune -o -type l -print 2>/dev/null)

  log "검증 완료: broken=$broken_count, self_ref=$self_ref_count, deep_chain=$deep_chain_count"

  if [ "$broken_count" -gt 0 ] || [ "$self_ref_count" -gt 0 ]; then
    return 1
  fi
  return 0
}

# 자동수정: broken/self-ref 정리, deep chain 평탄화
fix_links() {
  local dry_run="${1:-false}"
  local force="${2:-false}"
  local fixed=0
  local removed=0
  local skipped=0

  init_dirs

  while IFS= read -r link; do
    # broken 심링크 수정
    if [ ! -e "$link" ]; then
      target=$(readlink "$link" 2>/dev/null || echo "")
      if [ -z "$target" ]; then
        warn "타겟을 읽을 수 없어 삭제합니다: $link"
        if [ "$dry_run" = "false" ]; then
          backup_symlink "$link"
          rm -f "$link"
          log_change "fix" "$link" "(unknown)" "(deleted)" "removed"
          removed=$((removed + 1))
        else
          log "[dry-run] 삭제 예정: $link"
          skipped=$((skipped + 1))
        fi
      else
        local abs_target
        if [[ "$target" = /* ]]; then
          abs_target="$target"
        else
          abs_target="$(cd "$(dirname "$link")" && pwd)/$target"
        fi

        if [ -e "$abs_target" ]; then
          if [ "$dry_run" = "false" ]; then
            backup_symlink "$link"
            rm -f "$link"
            ln -s "$abs_target" "$link"
            log "fix: $link -> $abs_target"
            log_change "fix" "$link" "$target" "$abs_target" "fixed"
            fixed=$((fixed + 1))
          else
            log "[dry-run] 재생성 예정: $link -> $abs_target"
            skipped=$((skipped + 1))
          fi
        else
          warn "타겟이 없어 삭제합니다: $link -> $abs_target"
          if [ "$dry_run" = "false" ]; then
            backup_symlink "$link"
            rm -f "$link"
            log_change "fix" "$link" "$target" "(deleted)" "removed"
            removed=$((removed + 1))
          else
            log "[dry-run] 삭제 예정: $link"
            skipped=$((skipped + 1))
          fi
        fi
      fi
    fi

    # self-referential 수정
    if [ -L "$link" ] && [ ! -e "$link" ]; then
      raw_target=$(readlink "$link" 2>/dev/null || echo "")
      abs_link="$(cd "$(dirname "$link")" && pwd)/$(basename "$link")"
      if [ "$raw_target" = "$abs_link" ]; then
        warn "self-referential 심링크 제거: $link"
        if [ "$dry_run" = "false" ]; then
          backup_symlink "$link"
          rm -f "$link"
          log_change "fix_self_ref" "$link" "$raw_target" "(deleted)" "removed"
          removed=$((removed + 1))
        else
          log "[dry-run] self-ref 제거 예정: $link"
          skipped=$((skipped + 1))
        fi
      fi
    fi
  done < <(find "$HERMES_HOME" -type l 2>/dev/null)

  # deep chain 평탄화
  local max_depth=3
  while IFS= read -r link; do
    local depth=0
    local current="$link"
    local chain=()

    while [ -L "$current" ]; do
      chain+=("$current")
      depth=$((depth + 1))
      if [ "$depth" -gt "$max_depth" ]; then
        break
      fi
      local target
      target=$(readlink "$current")
      if [[ "$target" = /* ]]; then
        current="$target"
      else
        current="$(dirname "$current")/$target"
      fi
    done

    if [ "$depth" -gt "$max_depth" ]; then
      local final_target="$current"
      if [ "$dry_run" = "false" ]; then
        backup_symlink "${chain[0]}"
        rm -f "${chain[0]}"
        ln -s "$final_target" "${chain[0]}"
        log "flatten: ${chain[0]} -> $final_target (깊이: $depth)"
        log_change "flatten" "${chain[0]}" "(chain_depth_$depth)" "$final_target" "flattened"
        fixed=$((fixed + 1))
      else
        log "[dry-run] flatten 예정: ${chain[0]} -> $final_target (깊이: $depth)"
        skipped=$((skipped + 1))
      fi
    fi
  done < <(find "$HERMES_HOME" -type l 2>/dev/null)

  log "fix 완료: fixed=$fixed, removed=$removed, skipped=$skipped (dry_run=$dry_run)"
  return 0
}

# 롤백
rollback_backup() {
  local backup_id="$1"
  local backup_path="$BACKUP_DIR/$backup_id"

  if [ ! -f "$backup_path" ] && [ ! -L "$backup_path" ]; then
    fail "백업을 찾을 수 없습니다: $backup_path"
  fi

  # 심링크 이름 추출
  local link_name
  link_name=$(echo "$backup_id" | sed 's/\.bak_[0-9]\{8\}_[0-9]\{6\}$//')
  
  if [ -z "$link_name" ]; then
    fail "백업 ID에서 심링크 이름을 추출할 수 없습니다: $backup_id"
  fi

  # 심링크 찾기 (없으면 생성)
  local found=0
  while IFS= read -r link; do
    if [[ "$(basename "$link")" = "$link_name" ]]; then
      log "롤백: $link -> $backup_path"
      rm -f "$link"
      cp -a "$backup_path" "$link"
      log_change "rollback" "$link" "(backup)" "$backup_path" "rolled_back"
      found=$((found + 1))
    fi
  done < <(find "$HERMES_HOME" -type l 2>/dev/null)
  
  # 심링크가 없으면 생성
  if [ "$found" -eq 0 ]; then
    # 백업 파일이 심링크인지 확인
    if [ -L "$backup_path" ]; then
      local target
      target=$(readlink "$backup_path")
      # 가장 가능성 높은 위치에 생성
      local likely_path="$HERMES_HOME/scripts/$link_name"
      if [ ! -e "$likely_path" ]; then
        log "롤백(생성): $likely_path -> $target"
        ln -s "$target" "$likely_path"
        log_change "rollback_create" "$likely_path" "(none)" "$target" "rolled_back"
        found=1
      fi
    fi
  fi

  if [ "$found" -eq 0 ]; then
    warn "롤백할 심링크를 찾을 수 없습니다: $link_name"
    return 1
  fi

  log "롤백 완료: $found 개 심링크 복원"
  return 0
}

# 메인 로직
action="${1:-}"
shift || true

dry_run=false
force=false
backup_id=""

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run)
      dry_run=true
      shift
      ;;
    --force)
      force=true
      shift
      ;;
    --backup-id)
      backup_id="$2"
      shift 2
      ;;
    *)
      break
      ;;
  esac
done

src="${1:-}"
target="${2:-}"

if [ -z "$action" ]; then
  usage
fi

case "$action" in
  pre)
    if [ -z "$src" ] || [ -z "$target" ]; then
      usage
    fi

    log "pre-check: $src -> $target"

    check_target_exists "$target"
    check_not_self_referential "$src" "$target"

    if ! check_chain_depth "$src"; then
      warn "pre-check: 깊은 체인 감지됨. 계속 진행합니다."
    fi

    if ! check_write_file_protection "$src"; then
      warn "pre-check: write_file 보호 경고"
    fi

    log "pre-check PASS"
    ;;

  post)
    log "post-check: 전체 심링크 검증 실행"
    init_dirs
    if verify_links; then
      log "post-check PASS"
      exit 0
    else
      warn "post-check: 문제 발견"
      exit 1
    fi
    ;;

  fix)
    if [ "$force" != "true" ]; then
      echo "fix 모드는 심링크를 자동으로 수정합니다."
      echo "계속하려면 --force 옵션을 사용하세요."
      echo "미리보기: --dry-run"
      usage
    fi

    log "fix 모드: 자동수정 시작 (dry_run=$dry_run)"
    init_dirs
    fix_links "$dry_run" "$force"
    
    if [ "$dry_run" = "false" ]; then
      log "fix 완료. post-check 실행..."
      if verify_links; then
        log "fix + post-check PASS"
        exit 0
      else
        warn "fix 후에도 문제가 남았습니다. 로그를 확인하세요."
        exit 1
      fi
    else
      log "dry-run 완료. 실제 수정은 실행되지 않았습니다."
      exit 0
    fi
    ;;

  rollback)
    if [ -z "$backup_id" ]; then
      fail "rollback에는 --backup-id가 필요합니다."
    fi

    log "rollback 모드: $backup_id"
    init_dirs
    rollback_backup "$backup_id"
    ;;

  *)
    usage
    ;;
esac
