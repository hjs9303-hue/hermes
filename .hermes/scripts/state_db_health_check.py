#!/usr/bin/env python3
"""state.db health check: deleted-but-open detection + size sanity."""
import subprocess
import os
import sys
from pathlib import Path

PROFILE = sys.argv[1] if len(sys.argv) > 1 else "jiwoo_hermes_bot"
STATE_DB = Path(f"/home/fred9303/.hermes/runtime/state/{PROFILE}/state.db")
MIN_SIZE_BYTES = 1024  # 1KB minimum; healthy operational DB is MB-range

issues = []

# 1. deleted-but-open must be checked BEFORE exists(),
#    because the path may be unlinked while fd is still held.
try:
    result = subprocess.run(
        ["lsof", "+L1", str(STATE_DB)],
        capture_output=True, text=True, timeout=10
    )
    lines = [l for l in result.stdout.strip().splitlines()
             if l and str(STATE_DB) in l and "(deleted)" in l]
    if not lines and not STATE_DB.exists():
        # file is gone from filesystem; scan all deleted fds for this path
        result = subprocess.run(
            ["lsof", "+L1"], capture_output=True, text=True, timeout=10
        )
        lines = [l for l in result.stdout.strip().splitlines()
                 if l and str(STATE_DB) in l and "(deleted)" in l]
    if lines:
        issues.append(f"DELETED_OPEN: {len(lines)} fd(s) on deleted inode")
except Exception as e:
    issues.append(f"LSOF_ERROR: {e}")

# 2. existence
if not STATE_DB.exists():
    issues.append(f"MISSING: {STATE_DB}")
    print(f"FAIL|{PROFILE}|state.db|{'; '.join(issues)}")
    sys.exit(1)

# 3. size
size = STATE_DB.stat().st_size
if size < MIN_SIZE_BYTES:
    issues.append(f"TOO_SMALL: {size} bytes (min {MIN_SIZE_BYTES})")

if issues:
    print(f"FAIL|{PROFILE}|state.db|{'; '.join(issues)}")
    sys.exit(1)

print(f"PASS|{PROFILE}|state.db|size={size} bytes|no deleted-open fds")
