#!/usr/bin/env python3
"""music_src 조각 되붙이기 검사 수리 검증."""
import os, sys
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import queue_auto_verify as qav
import queue_board_verify as qbv
from pathlib import Path

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard/music_src")
ok = True

# 1) 실제 조각 파일이 이제 통과해야 한다
for f in ("03-chart.js", "00-core.js", "07-settings.js"):
    p = DASH / "modules" / f
    r = qav._check_mw_slice(p)
    print("auto_verify %-14s -> %s | %s" % (f, r[0], r[1]))
    ok = ok and r[0]

# 2) queue_board_verify 쪽 helper 도 같은 판정을 내야 한다
import subprocess, json
br = subprocess.run([sys.executable, str(DASH / "build.py"), "--check"], capture_output=True,
                    text=True, timeout=180, cwd=str(DASH))
same = qbv._body_matches_dist_asset(DASH, br.stdout or "")
print("board_verify _body_matches_dist_asset ->", same)
ok = ok and same

# 3) 회귀: 일반 .py 는 그대로 통과
pyok, why = qav.check_file(Path("/home/fred9303/.hermes/scripts/queue_auto_verify.py"))
print("일반 py check ->", pyok, "|", why)
ok = ok and pyok

print("RESULT", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
