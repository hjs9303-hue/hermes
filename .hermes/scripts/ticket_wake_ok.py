#!/usr/bin/env python3
"""261216-70 확인 명령 — 깨우기 스크립트가 '빈 깨우기 없이' 판단하는지 본다.

마지막 줄에 JSON 한 줄을 찍는다(hq_check_all.py 묶음 규약).
"""
import json
import os
import subprocess
import sys

SCRIPT = "/home/fred9303/.hermes/scripts/ticket_wake.py"
VERIFY = "/home/fred9303/.hermes/scripts/ticket_wake_selftest.py"

fails = []
if not os.path.exists(SCRIPT):
    fails.append("ticket_wake.py 없음")

# 1) 문법
r = subprocess.run([sys.executable, "-m", "py_compile", SCRIPT], capture_output=True, text=True)
if r.returncode != 0:
    fails.append("py_compile 실패: " + (r.stderr or "")[:120])

# 2) 단위 시험(임시 폴더에서만 돈다 — 운영 대기열을 건드리지 않는다)
if os.path.exists(VERIFY):
    r2 = subprocess.run([sys.executable, VERIFY], capture_output=True, text=True, timeout=120)
    if "VERDICT OK" not in (r2.stdout or ""):
        fails.append("자체시험 실패: " + (r2.stdout or r2.stderr or "")[-200:].replace("\n", " "))
else:
    fails.append("자체시험 스크립트 없음")

# 3) 유닛이 실제로 걸려 있는가
for unit in ("ticket-wake.path", "ticket-wake.timer"):
    rr = subprocess.run(["systemctl", "--user", "is-enabled", unit], capture_output=True, text=True)
    if rr.returncode != 0:
        fails.append("유닛 미등록: " + unit)

print("VERDICT", "OK" if not fails else "FAIL")
print(json.dumps({"ok": not fails, "실패": fails}, ensure_ascii=False))
sys.exit(0 if not fails else 1)
