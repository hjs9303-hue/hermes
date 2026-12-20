#!/usr/bin/env python3
import glob, os
MAX_B = 20 * 1024 * 1024
rotated = 0
for p in glob.glob("/tmp/*.log"):
    try:
        if os.path.getsize(p) > MAX_B:
            lines = open(p, "r", errors="ignore").read().splitlines()[-5000:]
            open(p, "w").write("\n".join(lines) + "\n")
            rotated += 1
    except Exception: pass
print("ROTATED_LOGS:", rotated)
