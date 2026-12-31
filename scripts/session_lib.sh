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
  local profile="${HERMES_PROFILE:-}"
  if [[ -z "$profile" && -f "$hermes_home/active_profile" ]]; then
    profile="$(tr -d '[:space:]' < "$hermes_home/active_profile")"
  fi
  profile="${profile:-supervisor_bot}"
  if [[ -d "$hermes_home/profiles/$profile" ]]; then
    echo "$profile"
  else
    # fallback: config.yaml 이 있는 활성 프로필 첫 항목(.deleted·은퇴 폴더 제외)
    local d first=""
    for d in "$hermes_home"/profiles/*/; do
      if [[ -f "${d}config.yaml" ]]; then first="$(basename "$d")"; break; fi
    done
    echo "${first:-$profile}"
  fi
}

log_info() { echo "[INFO] $*"; }
log_warn() { echo "[WARN] $*" >&2; }
