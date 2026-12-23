#!/bin/bash
# state_verify.sh — 6프로필 구조 검증 (멀티플렉스/단독 호환)
set -euo pipefail
HERMES_BASE="/home/fred9303/.hermes"
PROFILES=(jiwoo_hermes_bot hermes_gpt4_bot hermes_gpt3_bot hermes_gpt12_bot jiwoo_investing_bot supervisor_bot)
FAIL=0
for p in "${PROFILES[@]}"; do
  PROFILE_DIR="$HERMES_BASE/profiles/$p"
  [ -d "$PROFILE_DIR" ] || continue
  alive=0
  # 1) 단독 실행 모델
  if pgrep -f "hermes_cli.main --profile $p gateway run" >/dev/null 2>&1; then
    alive=1
  # 2) 멀티플렉스 게이트웨이 산하 worker
  elif pgrep -f "gateway.main --config" >/dev/null 2>&1 && \
       pgrep -f "profile=$p" >/dev/null 2>&1; then
    alive=1
  # 3) 멀티플렉스 기본 프로파일로 게이트웨이 config에 노출된 경우
  elif pgrep -f "gateway.main --config" >/dev/null 2>&1; then
    # supervisor config에 default_profile가 p와 일치하면 기본 프로파일로 동작 중
    if grep -Rqs "default_profile:\\s*$p" "$HERMES_BASE/profiles" 2>/dev/null; then
      alive=1
    fi
  fi
  if [ "$alive" -eq 1 ]; then
    echo "[PASS] $p gateway alive"
  else
    echo "[FAIL] $p gateway process not running"
    FAIL=1
  fi
done
exit $FAIL
