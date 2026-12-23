#!/usr/bin/env python3
"""261223-QA-HOME-05 verify: 대시보드 index.html 11px 하한·터치 49px·명도대비 보정 반영 + build 정합 + 200."""
import os, subprocess, sys, urllib.request
LIVE = "/home/fred9303/.hermes/services/runtime/dashboard/index.html"
SRC = "/home/fred9303/.hermes/services/runtime/dashboard/index_src"
h = open(LIVE, encoding="utf-8").read()
ok = True
for needle in ("261223-QA-HOME-05", "html body #topbar-jobs-btn, html body #ds-search-btn{min-width:49px!important",
               "html body .fold-caret{min-width:49px!important", "html body button.dt-fab{width:49px!important",
               "safe-bottom-pad-261223"):
    if needle not in h:
        print("MISSING:", needle[:60]); ok = False
if "app-backup-layout.js" in h:
    print("MISSING: app-backup-layout 404 tag still present"); ok = False
r = subprocess.run(["python3", os.path.join(SRC, "build.py"), "--check"], capture_output=True, text=True)
print(r.stdout.strip()[:200])
if "match=True" not in (r.stdout or ""):
    ok = False
code200 = urllib.request.urlopen("http://127.0.0.1:8082/", timeout=10).status
print("http /", code200)
if code200 != 200:
    ok = False
print("QA-HOME-05 verify", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
