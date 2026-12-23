#!/usr/bin/env python3
"""Verify that protection gates are wired into actual runtime execution paths.

This script is part of the canonical-structure-governance skill's runtime
verification loop. It checks that diagnostic gates are not just implemented
and tested, but actually called from the execution paths they protect.

Usage:
    python3 scripts/verify_gate_wiring.py
    # Returns exit 0 if all gates wired, 1 if any missing
"""

from __future__ import annotations

import sys
from pathlib import Path

# Hermes root is always at ~/.hermes regardless of where this script lives
HERMES_HOME = Path("/home/fred9303/.hermes").resolve()

# Gate wiring checks: each gate must be imported/called from its execution paths
GATE_WIRING_CHECKS = [
    {
        "gate": "strategy_contract_gate",
        "module": "scripts.strategy_contract_gate",
        "function": "validate",
        "import_patterns": [
            "from scripts.strategy_contract_gate import",
            "import scripts.strategy_contract_gate",
            "strategy_contract_gate",
        ],
        "execution_paths": [
            "libs/core/hxl_loop.py",
            "libs/core/paper_trader.py",
            "libs/core/news_consumer_v2.py",
        ],
    },
    {
        "gate": "approval_token",
        "module": "libs.core.approval_token.ApprovalToken.validate",
        "import_patterns": [
            "ApprovalToken.validate",
            "from libs.core.approval_token import ApprovalToken",
        ],
        "execution_paths": [
            "libs/core/paper_trader.py",
        ],
    },
    {
        "gate": "telegram_approval",
        "module": "scripts.telegram_approval.request_approval",
        "import_patterns": [
            "from scripts.telegram_approval import request_approval",
            "request_approval",
        ],
        "execution_paths": [
            "libs/core/hxl_loop.py",
        ],
    },
    {
        "gate": "session_start_check",
        "module": "scripts.session_start_check",
        "import_patterns": ["session_start_check"],
        "execution_paths": [
            # Cron entry points - check the cron job that runs session_start_check
            "scripts/session_start_check.py",
        ],
    },
]


def check_gate_wiring(check: dict) -> list[str]:
    """Check if a gate is wired into its execution paths."""
    issues = []
    for path_str in check["execution_paths"]:
        path = HERMES_HOME / path_str
        if not path.exists():
            issues.append(f"path_missing:{path_str}")
            continue
        content = path.read_text(encoding="utf-8")
        # Check if any import pattern is present
        found = any(pattern in content for pattern in check["import_patterns"])
        if not found:
            issues.append(f"gate_not_wired:{check['gate']}:{path_str}")
    return issues


def main() -> int:
    all_issues = []
    for check in GATE_WIRING_CHECKS:
        issues = check_gate_wiring(check)
        if issues:
            print(f"[FAIL] {check['gate']}: {', '.join(issues)}")
            all_issues.extend(issues)
        else:
            print(f"[PASS] {check['gate']} wired in all execution paths")

    if all_issues:
        print(f"\nTotal issues: {len(all_issues)}")
        return 1

    print("\nAll gates wired correctly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())