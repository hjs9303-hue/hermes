#!/usr/bin/env python3
"""V2 설계 역설 테스트 2단계 - 기능 설명 테스트

현재 운영 중인 기능 10개가 V2 Service/Resource/Workflow/State로
각각 하나씩 설명되는지 검증.
"""

import sys
from pathlib import Path

V2_DIR = Path("/home/fred9303/.hermes-v2")


def read(name):
    path = V2_DIR / name
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


FEATURES = [
    "투자 판단",
    "뉴스 수집",
    "Telegram 응답",
    "NAS 학습",
    "Health Score",
    "Cron 실행",
    "Memory",
    "Scheduler",
    "Registry",
    "Secrets",
]


def check_feature_coverage():
    services = read("SERVICES.md")
    resources = read("RESOURCES.md")
    bot_model = read("BOT_MODEL.md")
    inventory = read("INVENTORY.md")
    migration = read("MIGRATION_MAP.md")

    results = []
    for feature in FEATURES:
        evidence = []
        docs = {
            "SERVICES.md": services,
            "RESOURCES.md": resources,
            "BOT_MODEL.md": bot_model,
            "INVENTORY.md": inventory,
            "MIGRATION_MAP.md": migration,
        }

        for doc_name, content in docs.items():
            if feature in content or any(kw in content for kw in feature.split()):
                evidence.append(doc_name)

        results.append({
            "feature": feature,
            "covered": len(evidence) >= 2,
            "evidence": evidence,
        })

    return results


def main():
    print("=" * 60)
    print("V2 역설 테스트 2단계: 기능 설명 테스트")
    print("=" * 60)
    print("목표: 현재 운영 기능 10개가 V2 모델로 설명되는가?")
    print()

    results = check_feature_coverage()
    passed = sum(1 for r in results if r["covered"])
    failed = len(results) - passed

    for r in results:
        status = "PASS" if r["covered"] else "FAIL"
        print(f"[{status}] {r['feature']}")
        print(f"  Evidence: {', '.join(r['evidence'])}")

    print("\n" + "=" * 60)
    print(f"결과: {passed}/{len(results)} 기능 설명 가능")

    if failed > 0:
        print("\nWARN: 일부 기능이 V2 모델로 설명되지 않음")
        print("→ 설계 보완 필요")
    else:
        print("\nOK: 모든 기능이 V2 모델로 설명됨")

    print("=" * 60)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
