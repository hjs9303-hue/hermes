#!/usr/bin/env python3

import sys
from pathlib import Path
try:
    from scripts.validation.output_contract import emit, ok, fail, warn
except ModuleNotFoundError:
    from validation.output_contract import emit, ok, fail, warn

"""
Triage Gate(판단 게이트) — 입력을 자동 분류한다.

원칙:
  - 분석보다 선별이 먼저다.
  - 무시할 것은 무시하고, 중요한 것만 리소스를 쓴다.
  - 분류 기준: 관련 스킬 존재 여부 + 관련 교훈 존재 여부 + 키워드 신호

입력: 작업 설명/키워드 (stdin 또는 --query)
출력: triage_level + reason

triage_level:
  IGNORE   — 관련 없음, 토큰 쓰지 않음
  READ     — 읽기만, 저장 안 함
  SAVE     — 저장만, 분석 안 함
  ANALYZE  — 심층분석 필요
  ALERT    — 즉시 알림 필요
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from env_loader import HERMES_HOME, PROFILE

SCRIPTS = HERMES_HOME / "scripts"
LESSON_DIR = HERMES_HOME / "governance" / "lessons"

# 분류 키워드: ALERT/ANALYZE 신호
ALERT_KEYWORDS = [
    "fail", "critical", "emergency", "outage", "down",
    "보안", "침해", "유출", "장애", "다운", "긴급", "실패", "오류", "에러",
    "critical", "fail", "error"
]
ANALYZE_KEYWORDS = [
    "analyze", "분석", "설계", "개선", "root cause", "RCA",
    "optimize", "최적화", "trend", "패턴", "인사이트", "원인"
]
SAVE_KEYWORDS = [
    "save", "저장", "archive", "기록", "backup", "보관",
    "store", "keep", "참고", "정리", "retention"
]
IGNORE_KEYWORDS = [
    "noise", "spam", "ignore", "무시", "정상", "ok", "fine",
    "normal", "healthy"
]

def _load_capability(query: str) -> dict:
    """261227 슬롯D: capability_router.py는 사라졌다 → 정본 skill_router.py(--json --match) 결과 count를 관련 스킬 점수로 읽는다."""
    _env = {**os.environ, "HERMES_PROFILE": PROFILE, "HERMES_HOME": str(HERMES_HOME)}
    sr = SCRIPTS / "skill_router.py"
    if sr.exists():
        try:
            r = subprocess.run(
                [sys.executable, str(sr), "--json", query],
                capture_output=True, text=True, timeout=15, env=_env,
            )
            if r.returncode == 0 and r.stdout.strip():
                d = json.loads(r.stdout)
                n = d.get("count", d.get("matched", 0))
                return {"matches": int(n or 0), "skills": [x.get("name") for x in (d.get("skills") or [])[:3]]}
        except Exception:
            pass
    # 옛 라우터가 다시 생기면 그대로 쓴다
    cr_path = SCRIPTS / "capability_router.py"
    if cr_path.exists():
        try:
            cr = subprocess.run(
                [sys.executable, str(cr_path), query],
                capture_output=True, text=True, timeout=15, env=_env,
            )
            if cr.returncode == 0 and cr.stdout.strip():
                return json.loads(cr.stdout)
        except Exception:
            pass
    return {}


def _keyword_signal(text: str) -> list:
    """텍스트 내 키워드 신호 감지."""
    text_lower = text.lower()
    signals = []
    for kw in ALERT_KEYWORDS:
        if kw.lower() in text_lower:
            signals.append("ALERT")
            break
    for kw in ANALYZE_KEYWORDS:
        if kw.lower() in text_lower:
            signals.append("ANALYZE")
            break
    for kw in SAVE_KEYWORDS:
        if kw.lower() in text_lower:
            signals.append("SAVE")
            break
    for kw in IGNORE_KEYWORDS:
        if kw.lower() in text_lower:
            signals.append("IGNORE")
            break
    return signals


def triage(query: str) -> dict:
    """입력 쿼리를 triage_level로 분류."""
    signals = _keyword_signal(query)

    cap = _load_capability(query)

    cap_score = cap.get("matches", 0)

    # 판단 로직 (우선순위: 명시적 신호 > 스킬 매칭)
    if "ALERT" in signals:
        level = "ALERT"
        reason = "입력에 긴급/장애 신호 키워드가 포함되어 있습니다."
    elif "IGNORE" in signals:
        level = "IGNORE"
        reason = "무시 신호가 감지되어 처리하지 않습니다."
    elif "SAVE" in signals:
        level = "SAVE"
        reason = "저장 신호가 감지되어 기록만 수행합니다."
    elif "ANALYZE" in signals:
        level = "ANALYZE"
        reason = "분석 신호가 감지되었습니다."
    elif cap_score >= 3:
        level = "ANALYZE"
        reason = f"관련 스킬 {cap_score}개가 매칭되어 분석 가치가 있습니다."
    else:
        level = "READ"
        reason = "약한 신호만 있어 읽기만 하고 저장은 보류합니다."

    return {
        "query": query,
        "triage_level": level,
        "reason": reason,
        "signals": signals,
        "capability_matches": cap_score,
    }


def main():
    parser = argparse.ArgumentParser(description="Triage Gate")
    parser.add_argument("--query", type=str, default="", help="분류할 입력 텍스트")
    parser.add_argument("--json", action="store_true", help="JSON 출력")
    args = parser.parse_args()

    query = args.query or sys.stdin.read().strip()
    if not query:
        print("triage_gate: empty query → IGNORE", file=sys.stderr)
        sys.exit(1)

    result = triage(query)

    if args.json:
        sys.exit(emit(result))
    else:
        print(f"[{result['triage_level']}] {result['reason']}")
        print(f"  signals={result['signals']} cap={result['capability_matches']}")

    sys.exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
