#!/usr/bin/env python3
"""261214-212 확인 — 쪽지함 읽기 규칙이 '지침 글'만이 아니라 실제 코드에서 도는지 검사한다.

통과 조건(전부):
 1) checkin.py 가 inbox.py 를 실제로 부른다(문자열 호출)
 2) checkin.py --agent <이름> 출력에 '### 내 쪽지' 칸과 쪽지 줄이 나온다
 3) SOUL_COMMON.md 세션 시작 절에 inbox.py 확인 줄이 있다
 4) 공유 00_README_에이전트_필독.md 에 inbox.py 확인 줄이 있다
"""
import os
import subprocess
import sys

S = "/home/fred9303/.hermes/scripts"
SOUL = "/home/fred9303/.hermes/governance/SOUL_COMMON.md"
README = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/00_README_에이전트_필독.md"
fails = []

src = open(os.path.join(S, "checkin.py"), encoding="utf-8").read()
if "inbox.py" not in src:
    fails.append("checkin.py 가 inbox.py 를 부르지 않는다")

out = subprocess.run(["python3", os.path.join(S, "checkin.py"), "--agent", "keyring_2"],
                     capture_output=True, text=True, timeout=90)
o = (out.stdout or "") + (out.stderr or "")
if "### 내 쪽지" not in o:
    fails.append("checkin.py 출력에 '### 내 쪽지' 칸이 없다")
elif "쪽지 " not in o and "새 쪽지 없음" not in o:
    fails.append("쪽지 칸은 있으나 결과가 비었다")

for path, label in ((SOUL, "SOUL_COMMON.md"), (README, "00_README_에이전트_필독.md")):
    try:
        t = open(path, encoding="utf-8").read()
    except Exception as e:
        fails.append("%s 읽기 실패: %s" % (label, e))
        continue
    if "inbox.py" not in t:
        fails.append("%s 에 inbox.py 안내가 없다" % label)

if fails:
    print("VERDICT FAIL")
    for f in fails:
        print("  -", f)
    sys.exit(1)

print("VERDICT OK — 쪽지함 읽기가 실제 코드(checkin.py)와 지침 2곳에 걸려 있다")
