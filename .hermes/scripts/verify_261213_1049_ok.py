#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261213-1049 검사: 완료 티켓이 부르는 검사 파일이 실제로 있고, 9968 재검사가 통과하는가.

통과 조건
  1) 지목된 검사 파일 11개가 ~/.hermes/scripts/ 에 실제로 있다
  2) verify_261217_9968_ok.py 를 직접 돌려 rc=0
  3) 완료 티켓 402장의 verify_cmd 가 부르는 .py 경로 중 없는 것 0건
"""
import glob
import os
import re
import subprocess
import sys

SCR = "/home/fred9303/.hermes/scripts"
DONE = "/home/fred9303/.hermes/local_queue/백로그_큐/완료"
NAMED = [
    "verify_261217_9968_ok.py", "verify_261217_60.py", "verify_130_ok.py",
    "verify_261217_140_ok.py", "verify_261218_TD01_ok.py", "verify_261217_9913_ok.py",
    "verify_9932_life_modules.py", "verify_261217_121_ok.py", "verify_261217_124_ok.py",
    "verify_261217_109_ok.py", "verify_261217_112_ok.py",
]

fails = []

missing = [n for n in NAMED if not os.path.exists(os.path.join(SCR, n))]
print("1) 지목 검사 파일 %d개 중 없음 %d개" % (len(NAMED), len(missing)))
for m in missing:
    print("   MISS", m)
if missing:
    fails.append("검사 파일 없음 %d" % len(missing))

r = subprocess.run([sys.executable, os.path.join(SCR, "verify_261217_9968_ok.py")],
                   capture_output=True, text=True, timeout=180)
print("2) verify_261217_9968_ok.py rc=%d" % r.returncode)
if r.returncode != 0:
    print("   ", ((r.stdout or "") + (r.stderr or "")).strip()[-400:])
    fails.append("9968 재검사 실패 rc=%d" % r.returncode)

refs = 0
gone = []
for p in glob.glob(DONE + "/**/*.md", recursive=True):
    if ".bak" in os.path.basename(p):
        continue
    try:
        t = open(p, encoding="utf-8", errors="replace").read()
    except OSError:
        continue
    m = re.match(r"(?s)^---\n(.*?)\n---", t)
    if not m:
        continue
    mm = re.search(r'(?m)^verify_cmd:\s*"?(.*?)"?\s*$', m.group(1))
    if not mm:
        continue
    for path in re.findall(r'((?:/|~/)[\w./\-\uac00-\ud7a3]+\.py)', mm.group(1)):
        real = path.replace("~", "/home/fred9303", 1) if path.startswith("~") else path
        refs += 1
        if not os.path.exists(real):
            gone.append((os.path.basename(p), path))
print("3) 완료 티켓 verify_cmd 의 .py 참조 %d개 · 없는 파일 %d개" % (refs, len(set(gone))))
for g in sorted(set(gone)):
    print("   MISS", g[1], "<-", g[0])
if gone:
    fails.append("없는 검사 파일 참조 %d" % len(set(gone)))

print("RESULT", "FAIL" if fails else "PASS", fails if fails else "")
sys.exit(1 if fails else 0)
