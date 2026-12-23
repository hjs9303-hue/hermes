#!/usr/bin/env python3
"""Verify runner_cycle.py does not auto-call session_pipeline_runner.py."""
import os
import subprocess
import sys
from pathlib import Path

TARGET = Path("/home/fred9303/.hermes/scripts/runner_cycle.py")
checks = []

# Check 1: py_compile
import py_compile
py_compile.compile(str(TARGET), doraise=True)
checks.append(("py_compile", True, "runner_cycle.py compiles"))

# Check 2: session_pipeline_runner.py not referenced
text = TARGET.read_text()
ref_removed = "session_pipeline_runner.py" not in text
checks.append(("no_pipeline_reference", ref_removed, "session_pipeline_runner.py reference removed"))

# Check 3: dry-run output does not contain PROMOTE/APPROVE
env = {**os.environ, "HERMES_HOME": str(Path.home()/".hermes"), "HERMES_PROFILE": "jiwoo_hermes_bot"}
r = subprocess.run(
    [sys.executable, str(TARGET), "--cycle=auto", "--dry-run"],
    env=env, capture_output=True, text=True, timeout=30
)
no_pipeline_output = "PROMOTE:" not in r.stdout and "APPROVE:" not in r.stdout
checks.append(("no_pipeline_output", no_pipeline_output, "PROMOTE/APPROVE absent from dry-run stdout"))

# Report
passed = sum(1 for _, ok, _ in checks if ok)
for name, ok, msg in checks:
    print(f"{'PASS' if ok else 'FAIL'}: {msg} [{name}]")
print(f"\nResult: {passed}/{len(checks)} passed")
sys.exit(0 if passed == len(checks) else 1)
