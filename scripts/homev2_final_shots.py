#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""homev2_final_shots.py — 최종 스크린샷 + 기존 기능 무손상 + brief-v2 연동 + 8443 외부 렌더 검수."""
import json, os, sys
sys.path.append("/home/fred9303/.local/lib/python3.14/site-packages")
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/home/fred9303/.cache/ms-playwright")
from playwright.sync_api import sync_playwright

OUT = "/tmp/homev2_final"
os.makedirs(OUT, exist_ok=True)
URL = "http://127.0.0.1:8082/home-v2/"
res = {}

STATE_JS = """() => {
  const q=s=>document.querySelector(s); const t=s=>q(s)?q(s).textContent.trim():null;
  return {
    theme: document.documentElement.getAttribute('data-theme'),
    state: q('#hv-hero')?q('#hv-hero').getAttribute('data-state'):null,
    label: t('#hv-state-label'), title: t('#hv-hero-h'), delta: t('#hv-delta'),
    cont: Array.from(document.querySelectorAll('#continue-grid a')).map(a=>a.getAttribute('data-app')),
    stats: ['st-progress','st-wait','st-decision','st-done'].map(id=>t('#'+id)),
    topApps: document.querySelectorAll('#top-apps a').length,
    restApps: document.querySelectorAll('#all-apps-grid a').length,
    briefNum: t('.brief-num'),
    ops: ['ops-done','ops-doing','ops-blocked','ops-decision'].map(id=>t('#'+id)),
    detailsAgents: document.querySelectorAll('#ops-agent-list .hv-agent').length,
    detailsProjects: document.querySelectorAll('#ops-projects .hv-proj').length,
    detailsTimeline: document.querySelectorAll('#ops-timeline li').length,
    alertHidden: q('#hv2-alert')?q('#hv2-alert').hidden:null,
    overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
    tabbar: document.querySelectorAll('.tabbar a').length,
    refreshBtn: !!document.getElementById('refreshBtn'),
    themeBtn: !!document.getElementById('themeToggle'),
    heroH: Math.round(q('#hv-hero').getBoundingClientRect().height),
    bodyH: document.body.scrollHeight
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()

    # ── 모바일 390×844 ──
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
    page = ctx.new_page()
    errs, bad = [], []
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("response", lambda r: bad.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.goto(URL, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1200)
    page.screenshot(path=f"{OUT}/homev2_shift_brief_mobile.png")
    m_top = page.evaluate(STATE_JS)
    # 협업관제 요약 카드
    page.evaluate("window.scrollTo(0, Math.max(0, document.getElementById('hv-ops').offsetTop - 14))")
    page.wait_for_timeout(400)
    page.screenshot(path=f"{OUT}/homev2_ops_summary_mobile.png")
    # 상세 펼침
    page.evaluate("document.getElementById('ops-details').open = true")
    page.wait_for_timeout(400)
    page.evaluate("window.scrollTo(0, Math.max(0, document.getElementById('ops-details').offsetTop - 10))")
    page.wait_for_timeout(300)
    page.screenshot(path=f"{OUT}/homev2_ops_details_mobile_top.png")
    page.locator("#hv-ops").screenshot(path=f"{OUT}/homev2_ops_details_mobile_full.png")
    m_det = page.evaluate(STATE_JS)
    # 다크 모드 토글
    page.evaluate("window.scrollTo(0,0); document.getElementById('themeToggle').click()")
    page.wait_for_timeout(400)
    page.screenshot(path=f"{OUT}/homev2_shift_brief_mobile_dark.png")
    m_dark = page.evaluate(STATE_JS)
    res["mobile"] = {"top": m_top, "details": m_det, "dark": m_dark, "errors": errs, "bad": bad}
    ctx.close()

    # ── PC 1440×900 ──
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page = ctx.new_page()
    errs2, bad2 = [], []
    page.on("console", lambda m: errs2.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs2.append("pageerror: " + str(e)))
    page.on("response", lambda r: bad2.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.goto(URL, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1200)
    page.screenshot(path=f"{OUT}/homev2_shift_brief_desktop.png")
    d_top = page.evaluate(STATE_JS)
    page.evaluate("window.scrollTo(0, Math.max(0, document.getElementById('hv-ops').offsetTop - 14))")
    page.wait_for_timeout(400)
    page.screenshot(path=f"{OUT}/homev2_ops_summary_desktop.png")
    page.evaluate("document.getElementById('ops-details').open = true")
    page.wait_for_timeout(400)
    page.locator("#hv-ops").screenshot(path=f"{OUT}/homev2_ops_details_desktop_full.png")
    d_det = page.evaluate(STATE_JS)
    res["desktop"] = {"top": d_top, "details": d_det, "errors": errs2, "bad": bad2}
    ctx.close()

    # ── /brief-v2/ 연동 확인 ──
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errs3, bad3 = [], []
    page.on("console", lambda m: errs3.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs3.append("pageerror: " + str(e)))
    page.on("response", lambda r: bad3.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.goto("http://127.0.0.1:8082/brief-v2/", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1000)
    bv = page.evaluate("""() => ({
      linkHome: Array.from(document.querySelectorAll('a')).filter(a => (a.getAttribute('href')||'').indexOf('/home-v2') >= 0).map(a => a.getAttribute('href')),
      title: document.title,
      bodyLen: document.body.innerText.trim().length,
      sections: Array.from(document.querySelectorAll('main section, main article, main h2')).length
    })""")
    page.screenshot(path=f"{OUT}/briefv2_desktop.png")
    # 링크 클릭 → home-v2 도착 확인
    if bv["linkHome"]:
        page.locator("a[href='/home-v2/']").first.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(600)
        bv["afterClickUrl"] = page.url
        bv["afterClickHero"] = page.evaluate("() => document.getElementById('hv-state-label') ? document.getElementById('hv-state-label').textContent : null")
    bv["errors"] = errs3
    bv["bad"] = bad3
    res["brief_v2"] = bv
    ctx.close()

    # ── 8443 외부 퍼널 실렌더 ──
    ctx = b.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    errs4 = []
    page.on("pageerror", lambda e: errs4.append(str(e)))
    try:
        page.goto("https://musewave.tail62e386.ts.net:8443/home-v2/", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(1500)
        ext = page.evaluate(STATE_JS)
        ext["url"] = page.url
        ext["errors"] = errs4
    except Exception as e:
        ext = {"error": str(e)[:200], "errors": errs4}
    res["external_8443"] = ext
    ctx.close()
    b.close()

json.dump(res, open(f"{OUT}/final_checks.json", "w"), ensure_ascii=False, indent=1)
m = res["mobile"]
print("MOBILE top:", {k: m["top"][k] for k in ("state", "label", "title", "delta", "cont", "stats", "topApps", "briefNum", "ops", "alertHidden", "overflowX", "tabbar")})
print("MOBILE details: agents", m["details"]["detailsAgents"], "projects", m["details"]["detailsProjects"], "timeline", m["details"]["detailsTimeline"])
print("MOBILE dark:", {k: m["dark"][k] for k in ("theme", "label", "title", "overflowX")})
print("MOBILE errors:", m["errors"], "bad:", m["bad"])
d = res["desktop"]
print("DESKTOP top:", {k: d["top"][k] for k in ("state", "label", "title", "delta", "overflowX", "topApps")}, "heroH", d["top"]["heroH"])
print("DESKTOP details: agents", d["details"]["detailsAgents"], "projects", d["details"]["detailsProjects"], "timeline", d["details"]["detailsTimeline"], "errors", d["errors"], "bad", d["bad"])
print("BRIEF-V2:", {k: res["brief_v2"].get(k) for k in ("linkHome", "title", "bodyLen", "sections", "afterClickUrl", "afterClickHero", "errors", "bad")})
e = res["external_8443"]
print("EXT 8443:", {k: e.get(k) for k in ("error", "state", "label", "title", "overflowX", "errors")})
