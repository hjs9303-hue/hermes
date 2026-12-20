#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261218-9944 검증: aptech_src 로 조립한 결과가 라이브와 바이트까지 같고,
   모듈이 기능별로 나뉘어 있는가."""
import glob
import os
import subprocess
import sys

D = "/home/fred9303/.hermes/services/runtime/dashboard"
SRC = os.path.join(D, "aptech_src")
LIVE = os.path.join(D, "aptech.html")

ok = True
mods = sorted(glob.glob(os.path.join(SRC, "04_body", "01_script_0*.js")))
print("script modules:", len(mods))
if len(mods) < 5:
    print("FAIL: 모듈 수 부족")
    ok = False

r = subprocess.run([sys.executable, "build.py", "--check"], cwd=SRC,
                   capture_output=True, text=True, timeout=60)
print(r.stdout.strip()[-200:])
if r.returncode != 0:
    print("FAIL: build != live")
    ok = False

# 라이브 파일은 그대로인지(바이트 수)
print("live size:", os.path.getsize(LIVE))
if os.path.getsize(LIVE) != 48120:
    print("WARN: live size changed", os.path.getsize(LIVE))

# 인라인 스크립트 문법 검사(node 있으면)
js = "".join(open(f, encoding="utf-8").read() for f in mods)
try:
    body = js[js.index(">") + 1:js.rindex("</script>")]
    open("/tmp/_aptech_verify.js", "w", encoding="utf-8").write(body)
    node = "/home/fred9303/.local/bin/node"
    if os.path.exists(node):
        rr = subprocess.run([node, "--check", "/tmp/_aptech_verify.js"],
                            capture_output=True, text=True)
        print("node --check rc", rr.returncode)
        if rr.returncode != 0:
            print(rr.stderr[-300:])
            ok = False
except ValueError:
    print("FAIL: script wrapper not found")
    ok = False

# 서버 응답
try:
    import urllib.request
    resp = urllib.request.urlopen("http://127.0.0.1:8082/aptech.html", timeout=8)
    print("HTTP", resp.status, len(resp.read()))
    if resp.status != 200:
        ok = False
except Exception as e:
    print("HTTP FAIL", e)
    ok = False

print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
