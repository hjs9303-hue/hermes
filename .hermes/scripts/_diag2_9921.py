#!/usr/bin/env python3
import json
import sys

from playwright.sync_api import sync_playwright

JS = r"""
() => {
  const de = document.documentElement;
  const out = {cards: [], worst: []};
  document.querySelectorAll('.grid > .card').forEach((c, i) => {
    const h2 = c.querySelector('h2');
    let w = null;
    c.querySelectorAll('*').forEach(e => {
      const r = e.getBoundingClientRect();
      if (!w || r.right > w.right) w = {tag: e.tagName, cls: String(e.className||'').slice(0,30), right: Math.round(r.right), w: Math.round(r.width)};
    });
    out.cards.push({i, title: h2 ? h2.innerText.slice(0, 24) : '', cw: c.clientWidth, sw: c.scrollWidth, widest: w});
  });
  // 그리드 자체
  const g = document.querySelector('.grid');
  out.grid = {cw: g.clientWidth, sw: g.scrollWidth, cols: getComputedStyle(g).gridTemplateColumns};
  // 모든 요소 중 rect.right 가장 큰 것
  let top = [];
  document.querySelectorAll('body *').forEach(e => {
    const r = e.getBoundingClientRect();
    if (r.right > de.clientWidth) top.push({tag: e.tagName, cls: String(e.className||'').slice(0,30), right: Math.round(r.right), w: Math.round(r.width)});
  });
  out.worst = top.slice(0, 10);
  return out;
}
"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844})
    pg = ctx.new_page()
    pg.goto(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8082/bottleneck.html", wait_until="load", timeout=30000)
    pg.wait_for_timeout(1800)
    print(json.dumps(pg.evaluate(JS), ensure_ascii=False, indent=1)[:3500])
    b.close()
