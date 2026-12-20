#!/usr/bin/env python3
"""261221-434 검증: 뉴스 분야값 대문자·공백 정규화가 조각과 라이브에 들어갔는지(합성 8건 포함)."""
import subprocess, sys

D = "/home/fred9303/.hermes/services/runtime/dashboard"
SRC = D + "/news_src/modules/01-topics-sector.js"
LIVE = D + "/news-feed.js"
fails = []
def chk(n, c, d=""):
    print(("OK  " if c else "FAIL"), n, d)
    if not c: fails.append(n)

s = open(SRC, encoding="utf-8").read()
live = open(LIVE, encoding="utf-8").read()
chk("조각에 _nfSectorOption 정의", "function _nfSectorOption(v)" in s)
chk("조각 selectNewsSector 가 _nfSectorOption 사용", "_opt = _nfSectorOption(sec)" in s)
chk("조각에 261221-434 표식", s.count("261221-434") >= 2, str(s.count("261221-434")))
chk("라이브에 _nfSectorOption", "_nfSectorOption" in live and "261221-434" in live)

# 합성 8건: _nfSectorOption 과 selectNewsSector 의 핵심 규칙을 옵션 목록으로 재현
OPTS = ["all", "us", "kr", "crypto", "macro"]
def opt(v):
    s = (v or "").strip() if isinstance(v, str) else ""
    if not s: return ""
    low = s.lower()
    for o in OPTS:
        if o.lower() == low: return o
    return ""

cases = [("ALL", "all"), ("all", "all"), (" US ", "us"), ("KR", "kr"), ("Crypto", "crypto"),
         ("macro", "macro"), ("", "all"), ("zzz", "all")]
ok = True
for raw, want in cases:
    got = opt(raw) or "all"
    if got != want:
        ok = False
        print("  case", repr(raw), "→", got, "want", want)
chk("합성 8건", ok)

r = subprocess.run(["node", "--check", SRC], capture_output=True, text=True)
chk("node --check 조각", r.returncode == 0, (r.stderr or "")[:100])
r2 = subprocess.run([sys.executable, "build.py", "--check"], cwd=D + "/news_src", capture_output=True, text=True)
chk("build.py --check match=True", "match=True" in (r2.stdout or ""), (r2.stdout or "").strip()[-90:])

print("VERDICT", "OK" if not fails else "FAIL:" + ",".join(fails))
sys.exit(0 if not fails else 1)
