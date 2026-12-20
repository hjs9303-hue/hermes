#!/usr/bin/env bash
# session_lib.sh — 세션 정리/하베스트 공용 라이브러리
# 5년 유지: append-only, 격리 실패 처리, HOME 오염 방지
set -euo pipefail

resolve_hermes_home() {
  local raw="${HERMES_HOME:-$HOME/.hermes}"
  case "$raw" in
    */profiles/*)
      echo "${raw%/profiles/*}"
      ;;
    *)
      echo "$raw"
      ;;
  esac
}

resolve_profile() {
  local hermes_home="$1"
  local profile="${HERMES_PROFILE:-jiwoo_hermes_bot}"
  if [[ -d "$hermes_home/profiles/$profile" ]]; then
    echo "$profile"
  else
    # fallback: profiles/ 첫 항목
    local first
    first="$(find "$hermes_home/profiles" -mindepth 1 -maxdepth 1 -type d | head -n1 | xargs basename)"
    echo "${first:-jiwoo_hermes_bot}"
  fi
}

log_info() { echo "[INFO] $*"; }
log_warn() { echo "[WARN] $*" >&2; }
