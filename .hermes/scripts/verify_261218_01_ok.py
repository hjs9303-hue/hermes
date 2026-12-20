#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261218-01 검증: invest_state.json 실숫값 + invest2.html 200 + 타일 위치."""
import json
import os
import urllib.request

ok = True

# 1) 상태 파일
p = os.path.expanduser("~/invest/invest_state.json")
d = json.load(open(p, encoding="utf-8"))
sm = d.get("summary", {})
print("summary:", sm.get("total_value"), sm.get("pl"), sm.get("pl_pct"))
for k in ("total_buy", "total_value", "pl", "pl_pct"):
    if not isinstance(sm.get(k), (int, float)) or sm.get(k) == 0:
        print("FAIL: summary", k, "없음/0")
        ok = False
if len(d.get("holdings", [])) < 5:
    print("FAIL: holdings", len(d.get("holdings", [])))
    ok = False
w = d.get("watch", [])
print("watch:", [(x.get("symbol"), x.get("price"), len(x.get("candles", []))) for x in w])
if len(w) < 3 or not any(x.get("candles") for x in w):
    print("FAIL: 관심종목 타일/캔들 없음")
    ok = False

# 2) 화면 200
for path in ("/invest2.html", "/invest_state.json"):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8082" + path, timeout=8)
        body = r.read()
        print(path, r.status, len(body))
        if r.status != 200 or len(body) < 100:
            ok = False
    except Exception as e:
        print("FAIL", path, e)
        ok = False

# 3) 화면 문구 확인
h = urllib.request.urlopen("http://127.0.0.1:8082/invest2.html", timeout=8).read().decode("utf-8")
for s in ("총 자산", "관심종목", "보유 종목", "invest_state.json"):
    if s not in h:
        print("FAIL: 화면에 없음 —", s)
        ok = False

print("VERDICT", "OK" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
