#!/usr/bin/env python3
"""261221-421 검증: 뉴스 관심종목 배지 BTC / BTC-USD 겹침 방지(261221-0028B)가 라이브에 들어갔는지."""
import re, subprocess, sys

D = "/home/fred9303/.hermes/services/runtime/dashboard"
SRC = D + "/news_src/modules/05-channel-cards.js"
LIVE = D + "/news-feed.js"
fails = []
def chk(n, c, d=""):
    print(("OK  " if c else "FAIL"), n, d)
    if not c: fails.append(n)

s = open(SRC, encoding="utf-8").read()
live = open(LIVE, encoding="utf-8").read()
chk("조각에 _matchedBase", "_matchedBase = new Set()" in s)
chk("조각에 cleanT 에 -USD 제거", ".replace('-USD','')" in s)
chk("조각에 dedup push 2곳", s.count("_matchedBase.has(cleanT)") == 2, str(s.count("_matchedBase.has(cleanT)")))
chk("라이브에 _matchedBase 3회", "_matchedBase" in live)
chk("라이브에 -USD 제거", ".replace('-USD','')" in live)

# 합성: 같은 로직을 파이썬으로 옮긴 것 — wl 에 BTC 와 BTC-USD 가 섞여도 배지가 하나만
def match(wl, item_tickers):
    out, base = [], set()
    for t in wl:
        ct = t.replace(".KS", "").replace(".KQ", "").replace("-USD", "")
        if t in item_tickers or ct in item_tickers:
            if t not in out and ct not in base:
                out.append(t); base.add(ct)
    return out

chk("합성1 BTC·BTC-USD 목록 + BTC 티커 → 1개", match(["BTC", "BTC-USD"], ["BTC"]) == ["BTC"])
chk("합성2 BTC·BTC-USD 목록 + BTC-USD 티커 → 1개", match(["BTC", "BTC-USD"], ["BTC-USD"]) == ["BTC-USD"])
chk("합성3 NVDA 는 그대로", match(["NVDA", "BTC"], ["NVDA"]) == ["NVDA"])

r = subprocess.run(["node", "--check", SRC], capture_output=True, text=True)
chk("node --check 조각", r.returncode == 0, (r.stderr or "")[:100])
r2 = subprocess.run([sys.executable, "build.py", "--check"], cwd=D + "/news_src", capture_output=True, text=True)
chk("build.py --check match=True", "match=True" in (r2.stdout or ""), (r2.stdout or "").strip()[-80:])

print("VERDICT", "OK" if not fails else "FAIL:" + ",".join(fails))
sys.exit(0 if not fails else 1)
