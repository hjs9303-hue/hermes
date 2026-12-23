#!/usr/bin/env python3
"""0-token queue self-healer (CORE-071, read-only dry-run by default)."""
import json, pathlib, subprocess, sys

H = pathlib.Path.home() / ".hermes"
QING = H / "local_queue/백로그_큐/진행중"

def main() -> int:
    root_inflight = [p.name for p in QING.glob("*.md") if p.name != "index.md"] if QING.exists() else []
    qd = subprocess.run(["python3", str(H / "scripts/queue_dup_scan.py")], capture_output=True, text=True, timeout=15)
    ig = subprocess.run(["python3", str(H / "scripts/infra_guard_scan.py")], capture_output=True, text=True, timeout=15)
    out = {
        "mode": "dry_run",
        "root_inflight_orphans": root_inflight,
        "queue_dup_rc": qd.returncode,
        "infra_guard_rc": ig.returncode,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0 if (qd.returncode == 0 and ig.returncode == 0) else 1

if __name__ == "__main__":
    sys.exit(main())
