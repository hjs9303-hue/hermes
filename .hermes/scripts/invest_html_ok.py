#!/usr/bin/env python3
"""261215-100 검사: invest.html 이 공통 규칙을 붙이고 리다이렉트를 유지하는지."""
import sys

if len(sys.argv) > 1:
    if sys.argv[1] in ("-h", "--help") and len(sys.argv) == 2:
        print("사용법: invest_html_ok.py [--help]")
        print("인자 없이 실행하면 투자 화면 공통 규칙과 리다이렉트를 검사합니다.")
        sys.exit(0)
    print("모르는 인자입니다. 사용법: invest_html_ok.py [--help]", file=sys.stderr)
    sys.exit(2)

import urllib.request

try:
    h = urllib.request.urlopen("http://127.0.0.1:8082/invest.html", timeout=10).read().decode("utf-8", "replace")
except Exception as e:
    print("FAIL fetch:", e)
    sys.exit(1)

need = [
    "dashboard-mobile.css",
    "dashboard-mobile.js",
    'location.replace("/#tab-charts")',
    'http-equiv="refresh"',
]
miss = [n for n in need if n not in h]
if len(h) <= 1000:
    miss.append("len>1000")
if miss:
    print("FAIL missing:", miss)
    sys.exit(1)
print("OK len=%d" % len(h))
