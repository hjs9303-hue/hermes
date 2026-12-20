#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261218-04 화면 검사: 390x844 라이트/다크 — 수익률 추이 차트·MDD·거래일지 표, 가로 넘침 0, 콘솔 오류 0, 스크린샷."""
import json
import os

from playwright.sync_api import sync_playwright

OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/증거/261218-04"
os.makedirs(OUT, exist_ok=True)
res = {}

EVAL = """() => {
  const de = document.documentElement;
  const perf = document.getElementById('investPerfCard');
  const trade = document.getElementById('investTradeCard');
  const svg = document.getElementById('perfChartSvg');
  const rows = trade ? trade.querySelectorAll('tbody tr').length : 0;
  const over = [...document.querySelectorAll('body *')].filter(e => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.right > window.innerWidth + 1 && !e.closest('.scroll');
  }).map(e => e.tagName + '.' + (e.className || '').toString().slice(0, 40)).slice(0, 10);
  const perfTxt = perf ? perf.innerText : '';
  const tradeTxt = trade ? trade.innerText : '';
  const box = e => e ? {w: Math.round(e.getBoundingClientRect().width), h: Math.round(e.getBoundingClientRect().height)} : null;
  const poly = svg ? svg.querySelector('polyline') : null;
  return {
    scrollWidth: de.scrollWidth, clientWidth: de.clientWidth, innerWidth: window.innerWidth,
    overflowX: de.scrollWidth > window.innerWidth, over,
    perf: box(perf), trade: box(trade),
    svg: svg ? {w: Math.round(svg.getBoundingClientRect().width), h: Math.round(svg.getBoundingClientRect().height),
                polyPoints: poly ? poly.getAttribute('points') : null, hasCircle: !!svg.querySelector('circle')} : null,
    rows,
    has: {
      perfTitle: perfTxt.includes('수익률 추이'),
      mdd: perfTxt.includes('고점 대비 낙폭 (MDD)'),
      mddValue: perfTxt.includes('0.00%'),
      firstDay: perfTxt.includes('누적 1일차'),
      snapDays: perfTxt.includes('스냅샷'),
      tradeTitle: tradeTxt.includes('매매 거래일지'),
      tradeCols: tradeTxt.includes('일시') && tradeTxt.includes('종목') && tradeTxt.includes('수량') && tradeTxt.includes('가격'),
      buyLabel: tradeTxt.includes('매수'),
      basis: perfTxt.includes('기준') && tradeTxt.includes('기준'),
      window: tradeTxt.includes('최근 30일')
    },
    perfTxt: perfTxt,
    tradeTxtHead: tradeTxt.slice(0, 600)
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    for scheme in ("light", "dark"):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, color_scheme=scheme, device_scale_factor=2)
        pg = ctx.new_page()
        pageerrors, console_errors = [], []
        pg.on("pageerror", lambda e: pageerrors.append(str(e)[:200]))
        pg.on("console", lambda m: console_errors.append(m.text[:200]) if m.type == "error" else None)
        pg.goto("http://127.0.0.1:8082/invest2.html", wait_until="load", timeout=30000)
        try:
            pg.wait_for_selector("#investPerfCard", timeout=15000)
            pg.wait_for_selector("#investTradeCard", timeout=15000)
            pg.wait_for_selector("#perfChartSvg", timeout=10000)
        except Exception as e:  # noqa
            pageerrors.append("wait: " + str(e)[:120])
        pg.wait_for_timeout(1200)
        info = pg.evaluate(EVAL)
        pg.screenshot(path=os.path.join(OUT, "screen_390_%s.png" % scheme), full_page=True)
        el = pg.query_selector("#investJournal")
        if el:
            el.screenshot(path=os.path.join(OUT, "investJournal_390_%s.png" % scheme))
        el2 = pg.query_selector("#investPerfCard")
        if el2:
            el2.screenshot(path=os.path.join(OUT, "investPerfCard_390_%s.png" % scheme))
        el3 = pg.query_selector("#investTradeCard")
        if el3:
            el3.screenshot(path=os.path.join(OUT, "investTradeCard_390_%s.png" % scheme))
        res[scheme] = {"info": info, "pageerrors": pageerrors, "console_errors": console_errors}
        ctx.close()
    b.close()

json.dump(res, open(os.path.join(OUT, "screen_qa.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for scheme in ("light", "dark"):
    x = res[scheme]
    i = x["info"]
    print(scheme, "overflowX:", i["overflowX"], "scrollW:", i["scrollWidth"], "innerW:", i["innerWidth"],
          "over:", i["over"], "perf:", i["perf"], "trade:", i["trade"], "svg:", i["svg"], "rows:", i["rows"],
          "allHas:", all(i["has"].values()), "missing:", [k for k, v in i["has"].items() if not v],
          "pageerrors:", len(x["pageerrors"]), "console_errors:", len(x["console_errors"]))
