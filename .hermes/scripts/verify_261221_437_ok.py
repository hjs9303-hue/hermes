#!/usr/bin/env python3
"""261221-437 검증: 뉴스 채널 선택지 출처 공백·중복·ALL 겹침 방지(261221-0101B)가 조각·라이브에 있는지."""
import subprocess, sys

D = "/home/fred9303/.hermes/services/runtime/dashboard"
SRC = D + "/news_src/modules/05-channel-cards.js"
LIVE = D + "/news-feed.js"
fails = []
def chk(n, c, d=""):
    print(("OK  " if c else "FAIL"), n, d)
    if not c: fails.append(n)

s = open(SRC, encoding="utf-8").read()
live = open(LIVE, encoding="utf-8").read()
chk("조각에 _seenCh Set", "_seenCh=new Set()" in s)
chk("조각에 _src trim + toLowerCase 키", "const _k=_src.toLowerCase()" in s)
chk("조각에 ALL 제외", "_k==='all'" in s)
chk("조각에 261221-0101B 표식", "261221-0101B" in s)
chk("라이브에 0101B 반영", "261221-0101B" in live and "match=True" in subprocess.run(
    [sys.executable, "build.py", "--check"], cwd=D + "/news_src", capture_output=True, text=True).stdout)

# 합성: 조각 로직을 그대로 옮긴 필터
def pick(channels):
    out, seen = [], set()
    for c in channels:
        if not isinstance(c, dict):
            continue
        src = c.get("source")
        src = src.strip() if isinstance(src, str) else ""
        k = src.lower()
        if not src or k == "all" or k in seen:
            continue
        seen.add(k)
        name = c.get("name")
        label = name.strip() if isinstance(name, str) and name.strip() else "미확인 채널"
        out.append((src, label))
    return out

cases = [
    ([{"source": " MBC ", "name": "MBC"}, {"source": "mbc", "name": "MBC2"}, {"source": "ALL", "name": "전체"}, {"source": "", "name": "빈"}, {"source": "SBS", "name": "SBS"}],
     [("MBC", "MBC"), ("SBS", "SBS")], "공백·중복·ALL 제거"),
    ([{"source": "KBS", "name": " "}, {"source": "kbs ", "name": "KBS"}], [("KBS", "미확인 채널")], "이름 공백은 미확인 채널"),
    ([{"source": "CNN", "name": "CNN"}], [("CNN", "CNN")], "정상 채널 유지"),
]
ok = True
for inp, want, nm in cases:
    got = pick(inp)
    if got != want:
        ok = False; print("  case", nm, got, "!=", want)
chk("합성 3건", ok)

r = subprocess.run(["node", "--check", SRC], capture_output=True, text=True)
chk("node --check 조각", r.returncode == 0, (r.stderr or "")[:100])
r2 = subprocess.run(["node", "--check", LIVE], capture_output=True, text=True)
chk("node --check 라이브", r2.returncode == 0, (r2.stderr or "")[:120])
print("VERDICT", "OK" if not fails else "FAIL:" + ",".join(fails))
sys.exit(0 if not fails else 1)
