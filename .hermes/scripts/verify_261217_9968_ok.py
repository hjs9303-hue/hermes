#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261217-9968 검증: 로그인 화면 대비 색이 반영됐고 서버가 200 인가."""
import sys
import urllib.request

P = "/home/fred9303/.hermes/services/runtime/dashboard/server.py"
s = open(P, encoding="utf-8").read()
checks = {
    "button_bg_b4532a": "background:#B4532A;color:#fff" in s,
    "small_6f6a5f": s.count("color:#6F6A5F") >= 2,
    "dark_small_a6a294": "color:#A6A294;margin-top:16px" in s,
    "logout_6f6a5f": 'background:#6F6A5F' in s,
    "no_old_d97757_btn": "background:#D97757;color:#fff" not in s,
    "no_old_9c9889": "#9C9889" not in s,
}
ok = all(checks.values())
for k, v in checks.items():
    print(("OK  " if v else "FAIL"), k)
try:
    r = urllib.request.urlopen("http://127.0.0.1:8082/", timeout=5)
    print("HTTP", r.status)
    ok = ok and r.status == 200
except Exception as e:
    print("HTTP FAIL", e)
    ok = False
sys.exit(0 if ok else 1)
