#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261224-GEM67 Playwright 검증 — 모바일 390x844, http://127.0.0.1:8082/health.html"""
import json
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8082/health.html"
OUT = Path("/home/fred9303/.hermes/state/gem67_evidence")
OUT.mkdir(parents=True, exist_ok=True)


def main():
    res = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        console_errs, page_errs, failed = [], [], []
        page.on("console", lambda m: console_errs.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errs.append(str(e)))
        page.on("requestfailed", lambda r: failed.append(r.url + " " + str(r.failure)))
        resp = page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        res["http_status"] = resp.status if resp else None
        page.wait_for_timeout(1200)
        # gauge wait
        try:
            page.wait_for_function("document.getElementById('gem67-score') && document.getElementById('gem67-score').textContent.trim() !== '--'", timeout=8000)
        except Exception as e:
            res["gauge_wait_error"] = str(e)[:200]
        res["console_errors"] = console_errs
        res["page_errors"] = page_errs
        res["request_failed"] = failed
        # ui_dynamic_gate.py 와 같은 기준: documentElement.scrollWidth > innerWidth + 2
        res["overflow_x"] = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
        res["scrollWidth"] = page.evaluate("document.documentElement.scrollWidth")
        res["innerWidth"] = page.evaluate("window.innerWidth")
        res["gauge"] = page.evaluate("""() => ({
            score: (document.getElementById('gem67-score')||{}).textContent,
            mode: (document.getElementById('gem67-mode')||{}).textContent,
            mode_cls: (document.getElementById('gem67-mode')||{}).className,
            advice: (document.getElementById('gem67-advice')||{}).textContent,
            src: (document.getElementById('gem67-src')||{}).textContent,
            arc_offset: (document.getElementById('gem67-arc')||{}).getAttribute ? document.getElementById('gem67-arc').getAttribute('stroke-dashoffset') : null,
            days: Array.from(document.querySelectorAll('#gem67-3day .gem-day')).map(d => d.innerText.replace(/\\n/g,' | ')),
            visible: !!(document.getElementById('gem67-card') && document.getElementById('gem67-card').offsetHeight > 0),
            card_h: document.getElementById('gem67-card') ? document.getElementById('gem67-card').offsetHeight : 0
        })""")
        res["btn_boxes"] = page.evaluate("""() => Array.from(document.querySelectorAll('#gem67-card .gem-tbtn, #gem67-card .gem-tstop')).map(b => {
            const r = b.getBoundingClientRect(); return {t:b.textContent.trim(), w:Math.round(r.width), h:Math.round(r.height)};
        })""")
        # timer: 60s
        page.click("#gem67-card .gem-tbtn[data-sec='60']")
        page.wait_for_timeout(300)
        res["timer60_t0"] = page.text_content("#gem67-clock")
        res["timer60_state"] = page.text_content("#gem67-tstate")
        page.wait_for_timeout(1600)
        res["timer60_t2"] = page.text_content("#gem67-clock")
        res["timer60_fill"] = page.evaluate("document.getElementById('gem67-fill').style.width")
        # 90s
        page.click("#gem67-card .gem-tbtn[data-sec='90']")
        page.wait_for_timeout(250)
        res["timer90_t0"] = page.text_content("#gem67-clock")
        # stop
        page.click("#gem67-stop")
        page.wait_for_timeout(200)
        res["timer_stop"] = page.text_content("#gem67-clock")
        res["timer_stop_state"] = page.text_content("#gem67-tstate")
        # 120s then let it run a bit and ensure stays counting (no console err)
        page.click("#gem67-card .gem-tbtn[data-sec='120']")
        page.wait_for_timeout(300)
        res["timer120_t0"] = page.text_content("#gem67-clock")
        page.click("#gem67-stop")
        # screenshots light
        page.screenshot(path=str(OUT / "gem67_light_390.png"), full_page=False)
        ctx.close()
        # dark mode check — theme-switcher 는 localStorage(pt_theme=dark) 로 켠다
        ctxd = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        ctxd.add_init_script("try{localStorage.setItem('pt_theme','dark');localStorage.setItem('pt_mode','dark');}catch(e){}")
        paged = ctxd.new_page()
        derrs = []
        paged.on("console", lambda m: derrs.append(m.text) if m.type == "error" else None)
        paged.on("pageerror", lambda e: derrs.append("PAGEERR " + str(e)))
        paged.goto(URL, wait_until="domcontentloaded", timeout=20000)
        paged.wait_for_timeout(1200)
        res["dark"] = paged.evaluate("""() => {
            const cs = (el) => el ? getComputedStyle(el) : null;
            const card = document.getElementById('gem67-card');
            const mode = document.getElementById('gem67-mode');
            const clk = document.getElementById('gem67-clock');
            return {pt: document.documentElement.getAttribute('data-pt'), card_bg: cs(card).backgroundColor, card_ink: cs(clk).color, mode_bg: cs(mode).backgroundColor, mode_fg: cs(mode).color};
        }""")
        res["dark_console_errors"] = derrs
        paged.screenshot(path=str(OUT / "gem67_dark_390.png"), full_page=False)
        ctxd.close()
        # rollback check
        ctx2 = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        page2 = ctx2.new_page()
        errs2 = []
        page2.on("console", lambda m: errs2.append(m.text) if m.type == "error" else None)
        page2.on("pageerror", lambda e: errs2.append("PAGEERR " + str(e)))
        page2.goto(URL + "?HEALTH_GEM67_V1=0", wait_until="domcontentloaded", timeout=20000)
        page2.wait_for_timeout(800)
        res["rollback_card_display"] = page2.evaluate("getComputedStyle(document.getElementById('gem67-card')).display")
        res["rollback_console_errors"] = errs2
        ctx2.close()
        b.close()
    ok = (res.get("http_status") == 200 and not res["console_errors"] and not res["page_errors"]
          and res["overflow_x"] is False
          and str(res["gauge"].get("score")) == "90" and "휴무 고강도" in str(res["gauge"].get("mode"))
          and len(res["gauge"].get("days") or []) == 3
          and res.get("timer60_t0") == "01:00" and res.get("timer60_t2") in ("00:59", "00:58")
          and res.get("timer90_t0") == "01:30" and res.get("timer120_t0") == "02:00"
          and res.get("timer_stop") == "00:00"
          and all(x["h"] >= 43.5 and x["w"] >= 43.5 for x in res["btn_boxes"])
          and res.get("dark", {}).get("pt") == "dark" and res["dark"].get("card_bg") not in ("rgb(255, 255, 255)", None)
          and not res.get("dark_console_errors")
          and res.get("rollback_card_display") == "none")
    res["ALL_OK"] = ok
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
