#!/usr/bin/env python3
"""261218-03 검증: 매핑 20종목, 생성 데이터 숫자, 화면 두 섹션, 200 응답."""
import json, os, sys, urllib.request
H = os.path.expanduser("~"); D = os.path.join(H, ".hermes/services/runtime/dashboard")
ok = True
def chk(name, cond):
    global ok
    print(("OK " if cond else "FAIL ") + name)
    ok = ok and cond
sym = json.load(open(os.path.join(H, "invest/symbol_names.json"), encoding="utf-8"))["symbols"]
chk("매핑 20종목", len(sym) == 20)
chk("보유 19종목 포함", sum(1 for s in sym if "보유" in s["kind"]) == 19)
data = json.load(open(os.path.join(D, "invest_news.json"), encoding="utf-8"))
c = data["counts"]
chk("오늘 내 종목 뉴스 숫자 있음", isinstance(c.get("matched_today"), int))
chk("시그널 카드 목록 있음", isinstance(data.get("signals"), list))
chk("수량·금액 필드 없음", "quantity" not in json.dumps(data) and "value_krw" not in json.dumps(data))
js = open(os.path.join(D, "invest-news.js"), encoding="utf-8").read()
chk("모듈에 두 섹션", "내 종목 뉴스" in js and "타점 시그널" in js)
html = open(os.path.join(D, "invest2.html"), encoding="utf-8").read()
chk("본 파일 한 줄 연결", html.count("invest-news.js") == 1)
for u in ["invest2.html", "invest-news.js", "invest_news.json"]:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8082/" + u, timeout=8) as r:
            chk(u + " 200", r.status == 200)
    except Exception as e:
        chk(u + " 200 (" + type(e).__name__ + ")", False)
print("VERDICT", "OK" if ok else "FAIL", c)
sys.exit(0 if ok else 1)
