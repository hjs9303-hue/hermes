#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261218-05 검증: 시장 온도계·계좌 건강검진 데이터, 화면 모듈, 200 응답, 계좌번호 미노출."""
import hashlib
import json
import os
import sys
import urllib.request

H = os.path.expanduser("~")
D = os.path.join(H, ".hermes/services/runtime/dashboard")
ok = True


def chk(name, cond):
    global ok
    print(("OK   " if cond else "FAIL ") + name)
    ok = ok and bool(cond)


def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


p = os.path.join(H, "invest/invest_market.json")
d = json.load(open(p, encoding="utf-8"))
pd = os.path.join(D, "invest_market.json")
chk("invest_market.json · 대시보드 사본 같음",
    os.path.exists(pd) and hashlib.md5(open(p, "rb").read()).hexdigest() == hashlib.md5(open(pd, "rb").read()).hexdigest())

m = d.get("market", {})
ix = m.get("indices", [])
chk("지수 2개(코스피·코스닥)", len(ix) == 2 and {i.get("symbol") for i in ix} == {"KOSPI", "KOSDAQ"})
chk("지수 값·등락률 숫자", all(num(i.get("last")) and num(i.get("change_pct")) for i in ix))
chk("지수 기준 시각·지연 표시", bool(m.get("as_of_label")) and ("마감" in (m.get("delay_note") or "") or "지연" in (m.get("delay_note") or "")))

r = d.get("rankings", {})
ta = r.get("trading_amount", {})
chk("거래대금 상위 3", len(ta.get("top", [])) == 3 and all(x.get("name") and num(x.get("trading_amount")) for x in ta["top"]))
chk("거래대금 하위 3", len(ta.get("bottom", [])) == 3 and all(x.get("name") and num(x.get("trading_amount")) for x in ta["bottom"]))
chk("거래대금 rankedAt 있음", bool(r.get("as_of")))
chk("등락률 상위/하위 3", len(r.get("gainers", {}).get("items", [])) == 3 and len(r.get("losers", {}).get("items", [])) == 3)

s = d.get("sectors", {})
chk("섹터 상위 3", len(s.get("top", [])) == 3 and all(x.get("name") and num(x.get("change_pct")) for x in s["top"]))
chk("섹터 하위 3", len(s.get("bottom", [])) == 3 and all(x.get("name") and num(x.get("change_pct")) for x in s["bottom"]))

h = d.get("health", {})
fee = h.get("fee", {})
chk("이번 달 수수료 합계 숫자", num(fee.get("total_krw")) and fee.get("total_krw") >= 0)
chk("수수료율 목록 있음", isinstance(fee.get("rates"), list) and len(fee.get("rates", [])) >= 1)
chk("회전율 숫자", num(h.get("turnover", {}).get("pct")) and h["turnover"]["pct"] > 0)
chk("현금 비중 숫자", num(h.get("cash", {}).get("ratio_pct")) and 0 < h["cash"]["ratio_pct"] < 100)
chk("현금·총자산 숫자", num(h.get("cash", {}).get("total_krw")) and h["cash"]["total_krw"] > 0
    and num(h.get("assets", {}).get("total_krw")) and h["assets"]["total_krw"] > 0)
chk("건강검진 기준 시각 표시", bool(h.get("delay_note")) and bool(h.get("month")))
chk("거래 필터 근거 기록", bool(h.get("month_filter", {}).get("api_date_field")))

raw = open(p, encoding="utf-8").read()
chk("지연/마감 문구 있음", ("지연" in raw) and ("마감" in raw))
chk("계좌번호 키 없음(accountNo)", "accountNo" not in raw and "계좌번호" not in raw)

js = open(os.path.join(D, "invest-market.js"), encoding="utf-8").read()
chk("모듈에 시장 온도계", "시장 온도계" in js)
chk("모듈에 계좌 건강검진", "계좌 건강검진" in js)
chk("모듈에 항목 문구", all(x in js for x in ("이번 달 수수료", "회전율", "현금 비중", "기준", "거래대금", "섹터", "invest_market.json")))
html = open(os.path.join(D, "invest2.html"), encoding="utf-8").read()
chk("invest2.html 이 모듈을 한 번 불러옴", html.count("invest-market.js") == 1)
chk("invest-market.js 계좌번호 없음", "accountNo" not in js)

for u in ("invest2.html", "invest_market.json", "invest-market.js", "invest-news.js", "invest_state.json"):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8082/" + u, timeout=8) as rp:
            body = rp.read()
            chk(u + " 200 (" + str(len(body)) + "B)", rp.status == 200 and len(body) > 100)
    except Exception as e:  # noqa
        chk(u + " 200 (" + type(e).__name__ + ")", False)

print("VERDICT", "OK" if ok else "FAIL",
      {"kospi": ix[0].get("last") if len(ix) == 2 else None,
       "kosdaq": ix[1].get("last") if len(ix) == 2 else None,
       "fee": fee.get("total_krw"), "turnover": h.get("turnover", {}).get("pct"),
       "cash": h.get("cash", {}).get("ratio_pct")})
sys.exit(0 if ok else 1)
