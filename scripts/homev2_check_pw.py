#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""homev2_check_pw.py — /home-v2/ 교번 5상태 브리핑 + 협업관제 요약 실화면 검수 (읽기 전용)."""
import json, os, sys, time

REAL = "/home/fred9303/.local/lib/python3.14/site-packages"
if os.path.isdir(REAL) and REAL not in sys.path:
    sys.path.append(REAL)
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and os.path.isdir("/home/fred9303/.cache/ms-playwright"):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8082/home-v2/"
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/homev2_pw"
os.makedirs(OUT, exist_ok=True)

JS = r"""
() => {
  const q = (s) => document.querySelector(s);
  const t = (s) => q(s) ? q(s).textContent.trim() : null;
  const cont = Array.from(document.querySelectorAll('#continue-grid a')).map(a => a.getAttribute('data-app') + '|' + (a.querySelector('.hv-cont-sub')||{}).textContent);
  const oc = document.getElementById('ops-details');
  let details = null;
  if (oc) {
    details = {
      agents: document.querySelectorAll('#ops-agent-list .hv-agent').length,
      chips: Array.from(document.querySelectorAll('#ops-agent-chips .hv-ac')).map(x=>x.textContent),
      projects: Array.from(document.querySelectorAll('#ops-projects .hv-proj')).map(x=>x.textContent),
      timeline: Array.from(document.querySelectorAll('#ops-timeline li')).map(x=>x.textContent),
      rest: (q('.hv-agent-rest')||{}).textContent || ''
    };
  }
  const small = Array.from(document.querySelectorAll('body *')).filter(e => {
    const st = getComputedStyle(e);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
    if (!e.childNodes.length) return false;
    const hasText = Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
    if (!hasText) return false;
    return parseFloat(st.fontSize) < 12;
  }).map(e => (e.className||e.tagName) + ':' + getComputedStyle(e).fontSize);
  const tiny = Array.from(document.querySelectorAll('a,button,summary')).filter(e => {
    const r = e.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) return false;
    return r.height < 42;
  }).map(e => (e.tagName + '.' + e.className + ' ' + Math.round(e.getBoundingClientRect().height)));
  return {
    state: (q('#hv-hero')||{}).getAttribute ? q('#hv-hero').getAttribute('data-state') : null,
    tone: q('#hv-hero') ? q('#hv-hero').getAttribute('data-tone') : null,
    label: t('#hv-state-label'),
    heroTitle: t('#hv-hero-h'),
    heroBody: t('#hv-hero-body'),
    win: t('#hv-hero-win'),
    delta: t('#hv-delta'),
    deltaClass: q('#hv-delta') ? q('#hv-delta').className : null,
    rules: Array.from(document.querySelectorAll('#hv-rules li')).map(x=>x.textContent),
    meta: t('#hv-hero-meta'),
    cont, contMeta: t('#continue-meta'),
    ops: { done: t('#ops-done'), doing: t('#ops-doing'), blocked: t('#ops-blocked'), decision: t('#ops-decision'), dk: t('#ops-decision-k'), note: t('#ops-note'), meta: t('#ops-meta'), doneSub: t('#ops-done-sub') },
    details,
    alertHidden: q('#hv2-alert') ? q('#hv2-alert').hidden : null,
    alertText: t('#hv2-alert'),
    overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
    small, tiny,
    bodyH: document.body.scrollHeight
  };
}
"""

res = {}
with sync_playwright() as p:
    b = p.chromium.launch()
    for name, w, h in (("mobile", 390, 844), ("desktop", 1440, 900)):
        ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
        page = ctx.new_page()
        errs, bad = [], []
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
        page.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        page.goto(URL, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(1500)
        info = page.evaluate(JS)
        page.screenshot(path=f"{OUT}/homev2_{name}_top.png")
        # hero element shot
        page.locator("#hv-hero").screenshot(path=f"{OUT}/homev2_{name}_hero.png")
        # open details
        page.evaluate("document.getElementById('ops-details').open = true")
        page.wait_for_timeout(300)
        page.locator("#hv-ops").scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        page.locator("#hv-ops").screenshot(path=f"{OUT}/homev2_{name}_ops.png")
        info2 = page.evaluate(JS)
        page.screenshot(path=f"{OUT}/homev2_{name}_ops_details_full.png")
        info["details_open"] = info2.get("details")
        info["errors"] = errs
        info["bad_responses"] = bad
        res[name] = info
        ctx.close()
    b.close()

json.dump(res, open(f"{OUT}/result.json", "w"), ensure_ascii=False, indent=1)
for k, v in res.items():
    print("==", k, "state", v["state"], "label", v["label"], "| title:", v["heroTitle"])
    print("   body:", v["heroBody"])
    print("   win:", v["win"], "| delta:", v["delta"], "|", v["deltaClass"])
    print("   cont:", v["cont"])
    print("   ops:", v["ops"])
    print("   alertHidden:", v["alertHidden"], "|", (v["alertText"] or "")[:100])
    d = v["details_open"] or {}
    print("   details: agents", d.get("agents"), "chips", d.get("chips"))
    print("   projects:", d.get("projects"))
    print("   timeline:", d.get("timeline"))
    print("   overflowX:", v["overflowX"], "small:", v["small"], "tiny:", v["tiny"])
    print("   errors:", v["errors"], "bad:", v["bad_responses"])
