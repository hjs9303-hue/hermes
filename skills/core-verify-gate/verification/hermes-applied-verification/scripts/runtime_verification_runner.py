#!/usr/bin/env python3
"""
runtime_verification_runner.py - Runtime Verification Gate Runner
완료 검증 3단계를 순차 실행한다:
 1. completion_verification_gate pre-snapshot
 2. change apply (사용자별)
 3. completion_verification_gate verify

직접 실행용 CLI.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).resolve()
SCRIPTS = HERMES_HOME / "scripts"
GATE = SCRIPTS / "completion_verification_gate.py"
DUP_GUARD = SCRIPTS / "duplicate_process_guard.py"
OWNERSHIP = SCRIPTS / "service_ownership_registry.py"


def _run(cmd: list, label: str) -> dict:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    out = {"label": label, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr}
    try:
        out["json"] = json.loads(p.stdout)
    except Exception:
        out["json"] = None
    return out


def run_pre(change_id: str, description: str) -> dict:
    return _run(
        [sys.executable, str(GATE), "pre-snapshot", change_id, description],
        "pre_snapshot",
    )


def run_verify(change_id: str, expected: list) -> dict:
    return _run(
        [sys.executable, str(GATE), "verify", change_id] + expected,
        "completion_verify",
    )


def run_duplicate_guard() -> dict:
    return _run([sys.executable, str(DUP_GUARD)], "duplicate_process_guard")


def run_service_ownership() -> dict:
    return _run([sys.executable, str(OWNERSHIP)], "service_ownership_registry")


def main():
    if len(sys.argv) < 2:
        print("Usage: runtime_verification_runner.py <pre|verify|all> [change_id] [description] [expected_paths...]")
        sys.exit(1)

    mode = sys.argv[1]
    results = {"timestamp": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}

    if mode == "pre":
        cid = sys.argv[2] if len(sys.argv) > 2 else "default"
        desc = sys.argv[3] if len(sys.argv) > 3 else ""
        results["pre"] = run_pre(cid, desc)
    elif mode == "verify":
        cid = sys.argv[2] if len(sys.argv) > 2 else "default"
        expected = sys.argv[3:]
        results["verify"] = run_verify(cid, expected)
    elif mode == "all":
        cid = sys.argv[2] if len(sys.argv) > 2 else "default"
        desc = sys.argv[3] if len(sys.argv) > 3 else ""
        results["pre"] = run_pre(cid, desc)
        results["duplicate"] = run_duplicate_guard()
        results["ownership"] = run_service_ownership()
    else:
        print(f"Unknown mode: {mode}")
        sys.exit(1)

    print(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
