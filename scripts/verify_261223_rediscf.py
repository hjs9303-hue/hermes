#!/usr/bin/env python3
"""261223-CORE-REDIS-CF verify: 4 부품 존재 + redis_lock 스모크(읽기 전용 확인)."""
import shutil, subprocess, sys, pathlib

bins = ["redis-server", "cloudflared", "rclone", "gh"]
missing = [b for b in bins if not shutil.which(b)]
print("bins", {b: shutil.which(b) for b in bins})
if missing:
    print("MISSING", missing); sys.exit(1)
p = pathlib.Path.home() / ".hermes/scripts/redis_lock.py"
if not p.is_file():
    print("redis_lock.py 없음"); sys.exit(1)
r = subprocess.run([sys.executable, str(p), "smoke"], capture_output=True, text=True, timeout=60)
print((r.stdout or "").strip()[:200])
sys.exit(0 if r.returncode == 0 and "REDIS_LOCK_SMOKE_OK" in (r.stdout or "") else 1)
