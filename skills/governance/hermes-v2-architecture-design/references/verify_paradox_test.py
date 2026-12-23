#!/usr/bin/env python3
"""V2 설계 역설 테스트 (Paradox Test)

실제 v2 설계 문서를 읽어서 다음 테스트를 실행한다:
1. 새 투자봇 추가 - 파일 복사 0개?
2. 투자 정책 변경 - 1개 파일 수정?
3. 텔레그램 토큰 변경 - 1곳만?
4. 새 기능 추가 - 기존 Bot 구조 수정 없음?
"""

import sys
from pathlib import Path

V2_DIR = Path("/home/fred9303/.hermes-v2")


def read(name):
    path = V2_DIR / name
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def test_1_new_bot_no_copy():
    """새 투자봇 추가시 파일 복사 0개"""
    bot_model = read("BOT_MODEL.md")
    rules = read("RULES.md")
    system = read("SYSTEM.md")
    evidence_yaml = ("YAML" in bot_model and "추가" in bot_model) or ("10~15줄" in bot_model)
    no_copy = ("새 봇을 위해 기존 파일을 복사하지 않는다" in rules or
               "새 봇을 위해 기존 파일을 복사하지 않는다" in system)
    return {
        "test": "새 투자봇 추가 - 파일 복사 0개",
        "passed": evidence_yaml and no_copy,
        "evidence": f"BOT_MODEL.yaml_evidence: {evidence_yaml}, 복사금지규칙: {no_copy}"
    }


def test_2_policy_change_single_file():
    """투자 정책 변경 - 1개 Resource만 수정"""
    resources = read("RESOURCES.md")
    no_duplicate = ("같은 데이터를 여러 곳에 저장하지 않는다" in read("SYSTEM.md") or
                    "같은 데이터" in read("SYSTEM.md"))
    return {
        "test": "투자 정책 변경 - 1개 파일 수정",
        "passed": "Policy" in resources and no_duplicate,
        "evidence": f"RESOURCES.md Policy: {'Policy' in resources}, 중복저장금지: {no_duplicate}"
    }


def test_3_telegram_token_single_location():
    """텔레그램 토큰 변경 - 1곳만"""
    resources = read("RESOURCES.md")
    return {
        "test": "텔레그램 토큰 변경 - 1곳만",
        "passed": "Telegram Token" in resources,
        "evidence": f"RESOURCES.md Telegram Token 등록: {'Telegram Token' in resources}"
    }


def test_4_new_feature_no_bot_change():
    """새 기능 추가 - 기존 Bot 구조 수정 없음"""
    system = read("SYSTEM.md")
    rules = read("RULES.md")
    no_structure_change = "새 기능을 추가할 때 기존 구조를 수정하지 않고" in system or "새 기능을 추가해도" in system
    concept_gate = "개념 추가 심사" in rules
    return {
        "test": "새 기능 추가 - 기존 Bot 구조 수정 없음",
        "passed": no_structure_change and concept_gate,
        "evidence": f"SYSTEM.md 규칙: {no_structure_change}, RULES.md 심사: {concept_gate}"
    }


def main():
    print("=" * 60)
    print("V2 설계 역설 테스트")
    print("=" * 60)

    tests = [
        test_1_new_bot_no_copy(),
        test_2_policy_change_single_file(),
        test_3_telegram_token_single_location(),
        test_4_new_feature_no_bot_change(),
    ]

    passed = sum(1 for t in tests if t["passed"])
    failed = len(tests) - passed

    for t in tests:
        status = "PASS" if t["passed"] else "FAIL"
        print(f"\n[{status}] {t['test']}")
        print(f"  Evidence: {t['evidence']}")

    print("\n" + "=" * 60)
    print(f"테스트 결과: {passed}/{len(tests)} 통과")

    if failed > 0:
        print("\nWARN: 일부 테스트 실패 - 설계 보완 필요")

    print("=" * 60)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
