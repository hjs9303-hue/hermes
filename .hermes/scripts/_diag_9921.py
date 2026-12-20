#!/usr/bin/env python3
"""오버플로 진단 — 어느 요소가 가로를 밀어내는지 찾는다(390×844)."""
import json
import sys

from playwright.sync_api import sync_playwright

JS = r"""
() => {
  const de = document.documentElement;
  const out = {doc: [de.scrollWidth, de.clientWidth], body: [document.body.scrollWidth, document.body.clientWidth], wide: [], scrollers: []};
  for (const el of document.querySelectorAll('body, body *')) {
    const r = el.getBoundingClientRect();
    if (r.right > de.clientWidth + 1 || r.left < -1) {
      out.wide.push({tag: el.tagName, cls: String(el.className || '').slice(0, 40), left: Math.round(r.left), right: Math.round(r.right), w: Math.round(r.width), sw: el.scrollWidth, cw: el.clientWidth});
    }
    if (el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0) {
      out.scrollers.push({tag: el.tagName, cls: String(el.className || '').slice(0, 40), sw: el.scrollWidth, cw: el.clientWidth, txt: (el.innerText || '').trim().slice(0, 40)});
    }
    if (out.wide.length > 14 && out.scrollers.length > 14) break;
  }
  return out;
}
"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844})
    pg = ctx.new_page()
    pg.goto(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8082/bottleneck.html",
            wait_until="load", timeout=30000)
    pg.wait_for_timeout(1800)
    print(json.dumps(pg.evaluate(JS), ensure_ascii=False, indent=1)[:4000])
    b.close()
