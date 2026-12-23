"""9개 프로필의 book 기능 등록 상태를 검사한다."""
from __future__ import annotations

import json
from pathlib import Path

from .contract import BOOK_PROFILES, CONTRACT_PATH


def audit() -> dict:
    profiles_root = CONTRACT_PATH.parents[2] / "profiles"
    existing = sorted(p.name for p in profiles_root.iterdir() if p.is_dir() and p.name in BOOK_PROFILES)
    missing = [p for p in BOOK_PROFILES if p not in existing]
    return {
        "contract": str(CONTRACT_PATH),
        "required_profiles": list(BOOK_PROFILES),
        "existing_profiles": existing,
        "missing_profiles": missing,
        "passed": not missing,
    }


if __name__ == "__main__":
    result = audit()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["passed"] else 1)
