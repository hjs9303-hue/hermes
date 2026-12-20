#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261218-05 화면 검사: 390x844 라이트/다크 — 카드 표시, 가로 넘침 0, 콘솔 오류 0, 스크린샷."""
import json
import os

from playwright.sync_api import sync_playwright

OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/증거/261218-05"
os.makedirs(OUT, exist_ok=True)
res = {}

EVAL = """() => {
  const de = document.documentElement;
  const cards = [...document.querySelectorAll('#marketThermo, #accountHealth')].map(e => {
    const r = e.getBoundingClientRect();
    return {id: e.id, w: Math.round(r.width), h: Math.round(r.height), visible: r.width > 0 && r.height > 0};
  });
  const over = [...document.querySelectorAll('body *')].filter(e => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.right > window.innerWidth + 1 && !e.closest('.scroll');
  }).map(e => e.tagName + '.' + (e.className || '').toString().slice(0, 40)).slice(0, 10);
  const txt = document.body.innerText;
  return {
    scrollWidth: de.scrollWidth, clientWidth: de.clientWidth, innerWidth: window.innerWidth,
    bodyScrollWidth: document.body.scrollWidth, overflowX: de.scrollWidth > window.innerWidth,
    overflowersOutsideScroll: over,
    cards,
    has: {
      thermo: txt.includes('시장 온도계'), health: txt.includes('계좌 건강검진'),
      kospi: txt.includes('코스피'), kosdaq: txt.includes('코스닥'),
      taTop: txt.includes('거래대금 상위 3'), taBottom: txt.includes('거래대금 하위 3'),
      sectorTop: txt.includes('섹터 등락률 상위 3'), sectorBottom: txt.includes('섹터 등락률 하위 3'),
      gainTop: txt.includes('등락률 상위 3'), gainBottom: txt.includes('등락률 하위 3'),
      fee: txt.includes('이번 달 수수료'), turnover: txt.includes('회전율'), cash: txt.includes('현금 비중'),
      basis: txt.includes('기준'), delay: (txt.includes('지연') || txt.includes('마감')),
      estimate: txt.includes('추정'), fund: txt.includes('유가증권') || txt.includes('주식평가')
    },
    textLen: txt.length,
    thermoText: (document.getElementById('marketThermo') || {}).innerText || '',
    healthText: (document.getElementById('accountHealth') || {}).innerText || ''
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
            pg.wait_for_selector("#marketThermo", timeout=15000)
            pg.wait_for_selector("#accountHealth", timeout=15000)
        except Exception as e:  # noqa
            pageerrors.append("wait: " + str(e)[:120])
        pg.wait_for_timeout(1500)
        info = pg.evaluate(EVAL)
        pg.screenshot(path=os.path.join(OUT, "screen_390_%s.png" % scheme), full_page=True)
        el = pg.query_selector("#investMarket")
        if el:
            el.screenshot(path=os.path.join(OUT, "investMarket_390_%s.png" % scheme))
        res[scheme] = {"info": info, "pageerrors": pageerrors, "console_errors": console_errors}
        ctx.close()
    b.close()

json.dump(res, open(os.path.join(OUT, "screen_qa.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for scheme in ("light", "dark"):
    x = res[scheme]
    i = x["info"]
    print(scheme, "overflowX:", i["overflowX"], "scrollW:", i["scrollWidth"], "innerW:", i["innerWidth"],
          "cards:", [(c["id"], c["w"], c["h"]) for c in i["cards"]],
          "allHas:", all(i["has"].values()), "missing:", [k for k, v in i["has"].items() if not v],
          "pageerrors:", len(x["pageerrors"]), "console_errors:", len(x["console_errors"]))
