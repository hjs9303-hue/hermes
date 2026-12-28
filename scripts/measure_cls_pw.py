#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, sys
REAL = "/home/fred9303/.local/lib/python3.14/site-packages"
if os.path.isdir(REAL) and REAL not in sys.path:
    sys.path.append(REAL)
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/home/fred9303/.cache/ms-playwright")
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8082/home-v2/"
INIT = """
window.__ls = [];
try {
  new PerformanceObserver((list) => {
    for (const e of list.getEntries()) {
      if (!e.hadRecentInput) {
        window.__ls.push({v: e.value, t: Math.round(e.startTime), src: (e.sources||[]).map(s => ({
          node: s.node ? (s.node.id ? '#'+s.node.id : (s.node.className||s.node.tagName)) : '?',
          off: [s.previousRect ? Math.round(s.previousRect.top) : null, s.currentRect ? Math.round(s.currentRect.top) : null]
        }))});
      }
    }
  }).observe({type:'layout-shift', buffered:true});
} catch (e) {}
"""
with sync_playwright() as p:
    b = p.chromium.launch()
    for name, w, h in (("mobile", 390, 844), ("desktop", 1440, 900)):
        ctx = b.new_context(viewport={"width": w, "height": h})
        page = ctx.new_page()
        page.add_init_script(INIT)
        page.goto(URL, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(1500)
        out = page.evaluate("""() => {
            const q = s => document.querySelector(s);
            const r = s => q(s) ? Math.round(q(s).getBoundingClientRect().height) : null;
            return {ls: window.__ls, cls: window.__ls.reduce((a,b)=>a+b.v,0),
              heights: {alert: r('#hv2-alert'), hero: r('#hv-hero'), cont: r('#continue-grid'), stats: r('.stats'), top3: r('.sec[aria-labelledby=\"h-today\"]'), ops: r('#hv-ops')},
              alertHidden: q('#hv2-alert').hidden};
        }""")
        print(name, "CLS", round(out["cls"], 4), "heights", out["heights"], "alertHidden", out["alertHidden"])
        for e in out["ls"][:12]:
            print("  ", e["v"], "t=", e["t"], e["src"][:4])
        ctx.close()
    b.close()
