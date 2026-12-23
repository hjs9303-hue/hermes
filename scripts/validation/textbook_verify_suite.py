#!/usr/bin/env python3
"""
textbook_verify_suite — 교재 파이프라인 사전/사중/사후 검증 스위트

실행 순서:
1. generate_prompt_sync_check
2. import_graph_check
3. runtime_contract_verify
4. readability_check

종료 코드:
- 0: 모두 PASS/WARN/DRAFT 허용 범위
- 1: FAIL 또는 심각 오류
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
_TASKS = [
    ("generate_prompt_sync_check", "PASS 0"),
    ("import_graph_check", "PASS 0"),
    ("runtime_contract_verify", "PASS 0"),
    ("readability_check", "PASS 0"),
]


def main() -> int:
    failures = []
    for name, ok_marker in _TASKS:
        script = _SCRIPTS / f"{name}.py"
        if not script.exists():
            failures.append(f"missing {name}.py")
            continue
        proc = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(_SCRIPTS),
            capture_output=True,
            text=True,
            timeout=300,
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        if proc.returncode != 0 or ok_marker not in out:
            failures.append(f"{name}: rc={proc.returncode} missing={ok_marker!r}")
            if err:
                failures.append(f"  stderr: {err[:300]}")
        else:
            print(f"[ok] {name}")
    if failures:
        print("\n[suite] FAIL")
        for line in failures:
            print(line)
        return 1
    print("\n[suite] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
