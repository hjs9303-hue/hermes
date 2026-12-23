#!/usr/bin/env bash
# regression_check.sh — Stage 5: 실행자(gpt12) 전용 회귀검사팩
# 로컬 불변식(local invariants)만 점검. LLM 호출 없음.
# 실패(FAIL) 시 exit 1 → 변경 적용 전/후로 이 팩을 돌려 회귀 여부 판정.
set -uo pipefail
PROFILE_DIR="${HERMES_HOME:-$HOME/.hermes/profiles/hermes_gpt12_bot}"
PASS=0; FAIL=0; WARN=0
ck() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "PASS  $n"; PASS=$((PASS+1)); else echo "FAIL  $n"; FAIL=$((FAIL+1)); fi; }

ck "change_ledger.sh 존재/실행권"  test -x "$PROFILE_DIR/skills/verification/hermes-applied-verification/scripts/change_ledger.sh"
ck "stage_change.sh 존재/실행권"   test -x "$PROFILE_DIR/skills/verification/hermes-applied-verification/scripts/stage_change.sh"
# ledger.json: 없으면 빈 장부로 유효(신규 환경 정상). 손상된 JSON만 FAIL.
if [[ ! -f "$PROFILE_DIR/changes/ledger.json" ]]; then
  echo "PASS  ledger.json 유효 JSON (신규 환경: 파일 없음=빈 장부)"; PASS=$((PASS+1))
else
  if python3 -c "import json;json.load(open('$PROFILE_DIR/changes/ledger.json'))" 2>/dev/null; then
    echo "PASS  ledger.json 유효 JSON"; PASS=$((PASS+1))
  else echo "FAIL  ledger.json 유효 JSON (손상됨)"; FAIL=$((FAIL+1)); fi
fi
ck "hermes-language-policy 스킬"   test -f "$HOME/.hermes/skills/hermes-language-policy/SKILL.md"
ck "헌법 v8.1 존재"                test -f "$HOME/.hermes/governance/constitution.md"
ck "hermes-applied-verification SKILL" test -f "$PROFILE_DIR/skills/verification/hermes-applied-verification/SKILL.md"

# orphan executor_poller (정상이면 0)
op=$(pgrep -f executor_poller.py | wc -l)
if [[ "$op" -eq 0 ]]; then echo "PASS  orphan executor_poller 없음"; PASS=$((PASS+1)); else echo "WARN  executor_poller 프로세스 ${op}개 (정상일 수 있음)"; WARN=$((WARN+1)); fi

# canary_check(언어정책 주입) 있는 경우만 INFO (팩 실패 요인 아님)
if [[ -x "$HOME/.hermes/shared/scripts/canary_check.sh" ]]; then
  if bash "$HOME/.hermes/shared/scripts/canary_check.sh" >/dev/null 2>&1; then echo "INFO  canary_check 통과"; else echo "INFO  canary_check 미통과(별도 판정)"; fi
else echo "INFO  canary_check 미존재(별도 판정)"; fi

echo "----"; echo "PASS=$PASS FAIL=$FAIL WARN=$WARN"
[[ $FAIL -eq 0 ]]
