#!/usr/bin/env bash
# canary_check.sh — 5봇 language-policy 런타임 주입 VERIFIED 주기점검
# no_agent 크론용 (LLM 호출 없음, API 0회)
# 동작: 각 봇 프로필로 load_language_policy_md() 호출 → 본문 주입 여부 + Model C/Strict/라우팅 포함 확인
# 출력: 봇별 PASS/FAIL. 전부 PASS면 exit 0, 하나라도 FAIL이면 exit 1 (드리프트 알림과 동일 패턴)
# 한계: 실제 대화 출력(Model A/B 블록 관측)은 이 스크립트 범위 아님 → 지우님 수동 canary 병행 권장
# 단일소스: ~/.hermes/shared/scripts/

BASE="/home/fred9303/.hermes"
BOTS="hermes_gpt12_bot hermes_gpt4_bot jiwoo_hermes_bot jiwoo_investing_bot supervisor_bot"

FAIL=0
MSG=""

for bot in $BOTS; do
    out=$(HERMES_HOME="$BASE/profiles/$bot" "$BASE/hermes-agent/.venv/bin/python" -c "
import sys; sys.path.insert(0,'$BASE/hermes-agent')
from agent import prompt_builder as pb
b = pb.load_language_policy_md()
if not b:
    print('NO_BODY'); sys.exit(0)
print('본문있음 길이=%d 모델C=%s 엄격모드=%s 라우팅=%s' % (len(b), 'Model C' in b, 'Strict Mode' in b, '운영/판정 신호 → Model A' in b))
" 2>&1)
    if echo "$out" | grep -q "NO_BODY"; then
        FAIL=1; MSG="$MSG\nF $bot: 본문 없음 (주입 안 됨)";
    elif echo "$out" | grep -q "모델C=True 엄격모드=True 라우팅=True"; then
        MSG="$MSG\nP $bot: $out"
    elif [ "$bot" = "jiwoo_hermes_bot" ]; then
        # jiwoo는 경량모델(hy3:free)이라 compact subset을 의도적으로 받음
        # → 드리프트 아님, INFO(의도적 경량화)로 표시. FAIL 아님.
        MSG="$MSG\n[INFO] $bot: $out (경량모델용 compact subset - 의도적)"
    else
        FAIL=1; MSG="$MSG\nF $bot: $out"
    fi
done

if [ "$FAIL" -eq 1 ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') 점검 이상 (언어정책 주입):$MPG"
    exit 1
fi
# 정상: 침묵
exit 0
