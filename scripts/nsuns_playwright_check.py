#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261224-NSUNS_V1 Playwright 검증 — 모바일 390x844, http://127.0.0.1:8082/health.html"""
import datetime
import json
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8082/health.html"
OUT = Path("/home/fred9303/.hermes/state/nsuns_evidence")
OUT.mkdir(parents=True, exist_ok=True)
TODAY = (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).strftime("%Y-%m-%d")

STATE_JS = """() => {
  const q = s => document.querySelector(s);
  const qa = s => Array.from(document.querySelectorAll(s));
  const vis = el => !!(el && el.getClientRects().length && getComputedStyle(el).display !== 'none' && !el.hidden);
  const rows = s => qa(s).map(r => ({
    idx: r.querySelector('.ns-idx') ? r.querySelector('.ns-idx').textContent : null,
    load: r.querySelector('.ns-load') ? r.querySelector('.ns-load').textContent : null,
    reps: r.querySelector('.ns-reps') ? r.querySelector('.ns-reps').textContent : null,
    amrap: r.classList.contains('amrap'), done: r.classList.contains('done'),
    h: Math.round(r.getBoundingClientRect().height), w: Math.round(r.getBoundingClientRect().width)
  }));
  const card = q('#nsuns-card');
  return {
    card_exists: !!card, card_visible: vis(card), card_h: card ? card.offsetHeight : 0,
    card_display: card ? getComputedStyle(card).display : null,
    badge: (q('#nsuns-condbadge')||{}).textContent,
    badge_cls: (q('#nsuns-condbadge')||{}).className,
    condline: (q('#nsuns-condline')||{}).textContent,
    banner_hidden: q('#nsuns-banner') ? q('#nsuns-banner').hidden : null,
    banner_text: q('#nsuns-banner') ? q('#nsuns-banner').innerText.replace(/\\s+/g,' ').trim() : '',
    t1_title: (q('#nsuns-t1-title')||{}).textContent,
    t1_sub: (q('#nsuns-t1-sub')||{}).textContent,
    t1_visible: vis(q('#nsuns-t1-block')),
    t1_rows: rows('#nsuns-t1-list .ns-set'),
    t2_title: (q('#nsuns-t2-title')||{}).textContent,
    t2_sub: (q('#nsuns-t2-sub')||{}).textContent,
    t2_visible: vis(q('#nsuns-t2-block')),
    t2_rows: rows('#nsuns-t2-list .ns-set'),
    amrap_visible: vis(q('#nsuns-amrap-box')),
    amrap_title: (q('#nsuns-amrap-title')||{}).textContent,
    rec: (q('#nsuns-rec')||{}).innerText,
    apply_btns: qa('#nsuns-apply-zone .ns-apply').map(x => x.innerText.replace(/\\s+/g,' ').trim()),
    apply_zone_text: q('#nsuns-apply-zone') ? q('#nsuns-apply-zone').innerText.replace(/\\s+/g,' ').trim() : '',
    focus_checked: q('#nsuns-focus') ? q('#nsuns-focus').checked : null,
    focus_hidden: q('#nsuns-focus-wrap') ? q('#nsuns-focus-wrap').hidden : null,
    focus_note_hidden: q('#nsuns-focus-note') ? q('#nsuns-focus-note').hidden : null,
    chips: qa('#nsuns-daychips .ns-daychip').map(x => x.innerText.trim()),
    chip_on: qa('#nsuns-daychips .ns-daychip.on').map(x => x.innerText.trim()),
    layout5_cls: (q('#nsuns-layout5')||{}).className,
    layout4_cls: (q('#nsuns-layout4')||{}).className,
    noamrap_hidden: q('#nsuns-noamrap') ? q('#nsuns-noamrap').hidden : null,
    timer_live: (q('#nsuns-timer-live')||{}).textContent,
    tbtn_on: qa('#nsuns-card .ns-tbtn.on').map(x => x.innerText.trim()),
    tm_vals: ['#nsTmSquat','#nsTmBench','#nsTmDeadlift','#nsTmOhp'].map(s => q(s) ? q(s).value : null),
    tm_store: (() => { try { return JSON.parse(localStorage.getItem('nsuns_tm_v1')||'null'); } catch(e) { return 'ERR'; } })(),
    overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
    scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
    gem_clock: (q('#gem67-clock')||{}).textContent,
    gem_state: (q('#gem67-tstate')||{}).textContent,
    gem_score: (q('#gem67-score')||{}).textContent,
    gem_mode: (q('#gem67-mode')||{}).textContent,
    toast: (q('#healthToast')||{}).textContent,
    dark: document.documentElement.getAttribute('data-pt'),
    card_bg: card ? getComputedStyle(card).backgroundColor : null,
    card_ink: q('#nsuns-condline') ? getComputedStyle(q('#nsuns-condline')).color : null
  };
}"""

BTN_JS = """() => Array.from(document.querySelectorAll('#nsuns-card button, #nsuns-focus-wrap')).filter(el => el.getClientRects().length).map(el => {
  const r = el.getBoundingClientRect();
  return {t: (el.innerText || el.id || '').trim().slice(0, 16), w: Math.round(r.width), h: Math.round(r.height)};
})"""


def new_page(b):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    errs = {"console": [], "page": [], "failed": []}
    page.on("console", lambda m: errs["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs["page"].append(str(e)))
    page.on("requestfailed", lambda r: errs["failed"].append(r.url + " " + str(r.failure)))
    return ctx, page, errs


def scroll_to(page, sel):
    page.evaluate("(sel) => { const el = document.querySelector(sel); if(!el) return; const y = el.getBoundingClientRect().top + window.scrollY - 78; window.scrollTo(0, Math.max(0, y)); }", sel)


def state(page):
    return page.evaluate(STATE_JS)


def wait_gem(page):
    page.wait_for_function(
        "document.getElementById('nsuns-card') && document.getElementById('gem67-score') && document.getElementById('gem67-score').textContent.trim() !== '--'",
        timeout=8000)


def main():
    res = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch()

        # ================= A: happy path (real condition high 90) =================
        ctx, page, errs = new_page(b)
        resp = page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        res["http_status"] = resp.status if resp else None
        try:
            wait_gem(page)
        except Exception as e:
            res["wait_error"] = str(e)[:200]
        page.wait_for_timeout(350)
        res["today_overflow"] = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
        res["card_hidden_on_today_tab"] = page.evaluate("(()=>{const c=document.getElementById('nsuns-card'); return !c || !c.getClientRects().length;})()")
        page.click("nav button[data-tab='workout']")
        page.wait_for_timeout(300)
        s0 = state(page)
        res["A0_initial"] = {k: s0[k] for k in ["badge", "condline", "t1_title", "t1_sub", "t1_visible", "t2_visible", "chips", "chip_on", "layout5_cls", "tm_vals", "tm_store", "overflow", "gem_score", "gem_mode", "card_visible", "card_h"]}

        # empty-TM baseline before entering TMs
        res["A0_empty_tm_rows"] = [r["load"] for r in s0["t1_rows"]]

        # TM input
        for sel, val in [("#nsTmSquat", "120"), ("#nsTmBench", "100"), ("#nsTmDeadlift", "150"), ("#nsTmOhp", "60")]:
            page.fill(sel, val)
        page.evaluate("document.getElementById('nsTmOhp').blur()")
        page.wait_for_timeout(300)
        s1 = state(page)
        res["A1_tm"] = {
            "tm_store": s1["tm_store"], "tm_vals": s1["tm_vals"],
            "t1_title": s1["t1_title"], "t1_sub": s1["t1_sub"], "t1_visible": s1["t1_visible"],
            "t1_loads": [r["load"] for r in s1["t1_rows"]], "t1_reps": [r["reps"] for r in s1["t1_rows"]],
            "t1_amrap_idx": [r["idx"] for r in s1["t1_rows"] if r["amrap"]],
            "t2_title": s1["t2_title"], "t2_sub": s1["t2_sub"], "t2_visible": s1["t2_visible"],
            "t2_loads": [r["load"] for r in s1["t2_rows"]], "t2_reps": [r["reps"] for r in s1["t2_rows"]],
            "amrap_visible": s1["amrap_visible"], "amrap_title": s1["amrap_title"],
            "overflow": s1["overflow"], "focus_checked": s1["focus_checked"], "focus_hidden": s1["focus_hidden"]
        }

        # checklist toggle
        page.click("#nsuns-t1-list .ns-set:nth-child(1)")
        page.click("#nsuns-t1-list .ns-set:nth-child(2)")
        page.wait_for_timeout(150)
        s2 = state(page)
        res["A2_checked"] = {"done": [r["done"] for r in s2["t1_rows"]], "timer_live": s2["timer_live"], "toast": s2["toast"]}
        page.click("#nsuns-t1-list .ns-set:nth-child(2)")
        page.wait_for_timeout(120)
        res["A2_uncheck_second_done"] = [r["done"] for r in state(page)["t1_rows"]]
        page.click("#nsuns-t1-list .ns-set:nth-child(2)")  # re-check for screenshot

        # AMRAP rules
        amr = {}
        for reps in ["1", "3", "4", "6"]:
            page.fill("#nsuns-amrap-reps", reps)
            page.wait_for_timeout(150)
            s = state(page)
            amr[reps] = {"rec": s["rec"], "btns": s["apply_btns"]}
        # step buttons
        page.fill("#nsuns-amrap-reps", "3")
        page.wait_for_timeout(100)
        page.click("#nsuns-amrap-box .ns-step:last-of-type") if False else None
        page.evaluate("nsunsAmrapStep(1)")
        page.wait_for_timeout(120)
        amr["step_plus_from3"] = state(page)["rec"]
        page.evaluate("nsunsAmrapStep(-1)")
        page.wait_for_timeout(120)
        res["A3_amrap_rules"] = amr
        res["A3_rec_at3"] = state(page)["rec"]
        res["A3_btns_at3"] = state(page)["apply_btns"]

        # screenshot: card top + amrap section before applying
        scroll_to(page, '#nsuns-card')
        page.wait_for_timeout(250)
        page.screenshot(path=str(OUT / "nsuns_workout_top_390.png"))
        scroll_to(page, '#nsuns-amrap-box')
        page.wait_for_timeout(250)
        page.screenshot(path=str(OUT / "nsuns_amrap_390.png"))

        # apply +2.5kg
        page.click("#nsuns-apply-zone .ns-apply")
        page.wait_for_timeout(300)
        s4 = state(page)
        res["A4_applied"] = {
            "tm_store": s4["tm_store"], "tm_vals": s4["tm_vals"], "rec": s4["rec"],
            "apply_zone_text": s4["apply_zone_text"], "toast": s4["toast"],
            "t1_loads_after": [r["load"] for r in s4["t1_rows"]], "t1_sub": s4["t1_sub"],
            "undo_btn": s4["apply_btns"]
        }
        page.screenshot(path=str(OUT / "nsuns_applied_390.png"))
        # undo
        page.click("#nsuns-apply-zone .ns-apply.alt")
        page.wait_for_timeout(250)
        s5 = state(page)
        res["A5_undone"] = {"tm_store": s5["tm_store"], "tm_vals": s5["tm_vals"], "toast": s5["toast"], "btns": s5["apply_btns"], "rec": s5["rec"]}
        # 4~5 reps: second button +5kg
        page.fill("#nsuns-amrap-reps", "4")
        page.wait_for_timeout(150)
        page.click("#nsuns-apply-zone .ns-apply.alt")
        page.wait_for_timeout(250)
        s6 = state(page)
        res["A6_plus5"] = {"tm_store": s6["tm_store"], "tm_vals": s6["tm_vals"], "toast": s6["toast"]}
        page.click("#nsuns-apply-zone .ns-apply.alt")
        page.wait_for_timeout(200)
        res["A6_undone_tm"] = state(page)["tm_store"]
        page.fill("#nsuns-amrap-reps", "3")
        page.wait_for_timeout(150)

        # rest timer linkage
        page.click("#nsuns-card .ns-tbtn[data-rest='90']")
        page.wait_for_timeout(350)
        t0 = state(page)
        page.wait_for_timeout(1300)
        t1 = state(page)
        res["A7_timer"] = {"t0_clock": t0["gem_clock"], "t0_live": t0["timer_live"], "t0_on": t0["tbtn_on"], "t0_toast": t0["toast"],
                           "t1_clock": t1["gem_clock"], "t1_live": t1["timer_live"], "t1_gem_state": t1["gem_state"]}
        page.screenshot(path=str(OUT / "nsuns_timer_390.png"))
        page.click("#nsuns-rest-stop")
        page.wait_for_timeout(250)
        t2 = state(page)
        res["A7_stop"] = {"clock": t2["gem_clock"], "live": t2["timer_live"], "on": t2["tbtn_on"], "gem_state": t2["gem_state"]}

        # focus toggle manual (was off in high)
        scroll_to(page, '#nsuns-card')
        page.click("#nsuns-focus-wrap")
        page.wait_for_timeout(200)
        sf = state(page)
        res["A8_focus_manual_on"] = {"checked": sf["focus_checked"], "t1_rows": len(sf["t1_rows"]), "t1_sub": sf["t1_sub"],
                                    "t2_visible": sf["t2_visible"], "focus_note_hidden": sf["focus_note_hidden"], "overflow": sf["overflow"]}
        page.click("#nsuns-focus-wrap")
        page.wait_for_timeout(200)
        sf2 = state(page)
        res["A8_focus_manual_off"] = {"checked": sf2["focus_checked"], "t1_rows": len(sf2["t1_rows"]), "t2_visible": sf2["t2_visible"], "focus_note_hidden": sf2["focus_note_hidden"]}

        # touch targets
        res["A9_btn_boxes"] = page.evaluate(BTN_JS)

        # condition modes via gem67OnMode hook
        cond = {}
        for mode, score in [("maintain", 60), ("prepare", 50), ("recovery", 25), ("moderate", 75), ("high", 90)]:
            page.evaluate("([m,s]) => window.gem67OnMode(m,s)", [mode, score])
            page.wait_for_timeout(250)
            s = state(page)
            cond[mode] = {
                "badge": s["badge"], "badge_cls": s["badge_cls"], "condline": s["condline"],
                "banner_hidden": s["banner_hidden"], "banner_text": s["banner_text"][:140],
                "t1_visible": s["t1_visible"], "t1_rows": len(s["t1_rows"]), "t1_sub": s["t1_sub"],
                "t2_visible": s["t2_visible"], "amrap_visible": s["amrap_visible"],
                "focus_checked": s["focus_checked"], "focus_hidden": s["focus_hidden"],
                "focus_note_hidden": s["focus_note_hidden"], "overflow": s["overflow"]
            }
            if mode == "maintain":
                scroll_to(page, '#nsuns-card')
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT / "nsuns_maintain_390.png"))
            if mode == "recovery":
                scroll_to(page, '#nsuns-card')
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT / "nsuns_recovery_390.png"))
        res["A10_cond_modes"] = cond

        # 4-day layout & day switching (still high 90)
        page.click("#nsuns-layout4")
        page.wait_for_timeout(250)
        sL4 = state(page)
        res["A11_layout4"] = {"layout4_cls": sL4["layout4_cls"], "layout5_cls": sL4["layout5_cls"], "chips": sL4["chips"], "chip_on": sL4["chip_on"],
                              "t1_title": sL4["t1_title"], "t1_sub": sL4["t1_sub"],
                              "t1_loads": [r["load"] for r in sL4["t1_rows"]], "t1_reps": [r["reps"] for r in sL4["t1_rows"]],
                              "t2_title": sL4["t2_title"], "t2_loads": [r["load"] for r in sL4["t2_rows"]],
                              "amrap_visible": sL4["amrap_visible"], "overflow": sL4["overflow"]}
        # Day1 (bench volume) has no 1+ set
        page.click("#nsuns-daychips .ns-daychip[data-day='0']")
        page.wait_for_timeout(200)
        sD1 = state(page)
        res["A12_day1_bench_vol"] = {"t1_title": sD1["t1_title"], "t1_loads": [r["load"] for r in sD1["t1_rows"]],
                                     "last_rep": sD1["t1_rows"][-1]["reps"] if sD1["t1_rows"] else None,
                                     "amrap_visible": sD1["amrap_visible"], "noamrap_hidden": sD1["noamrap_hidden"]}
        # Day2 squat
        page.click("#nsuns-daychips .ns-daychip[data-day='1']")
        page.wait_for_timeout(200)
        sD2 = state(page)
        res["A13_day2_squat"] = {"t1_title": sD2["t1_title"], "t1_loads": [r["load"] for r in sD2["t1_rows"]],
                                 "t2_title": sD2["t2_title"], "t2_loads": [r["load"] for r in sD2["t2_rows"]],
                                 "amrap_visible": sD2["amrap_visible"]}
        # back to 5-day
        page.click("#nsuns-layout5")
        page.wait_for_timeout(200)
        sBack = state(page)
        res["A14_back_5day"] = {"chip_on": sBack["chip_on"], "t1_title": sBack["t1_title"]}

        # persistence across reload
        page.reload(wait_until="domcontentloaded")
        try:
            wait_gem(page)
        except Exception:
            pass
        page.wait_for_timeout(300)
        page.click("nav button[data-tab='workout']")
        page.wait_for_timeout(250)
        sR = state(page)
        res["A15_reload_persist"] = {"tm_vals": sR["tm_vals"], "tm_store": sR["tm_store"], "t1_title": sR["t1_title"],
                                      "t1_loads": [r["load"] for r in sR["t1_rows"]], "chip_on": sR["chip_on"],
                                      "overflow": sR["overflow"]}
        res["A_errors"] = {"console": errs["console"], "page": errs["page"], "failed": errs["failed"]}
        ctx.close()

        # ================= B: route-intercepted condition (fetch -> setGauge -> hook) =================
        brief_base = {"today": TODAY, "days": [
            {"date": TODAY, "dow": "목", "rel": "오늘", "type": "off", "badge": "휴1", "type_label": "휴무1"},
            {"dow": "금", "badge": "휴2", "type_label": "휴무2"}, {"dow": "토", "badge": "S", "type_label": "대기"}]}
        rb = {}
        for mode, score in [("maintain", 60), ("recovery", 25)]:
            ctxb, pageb, errsb = new_page(b)
            brief = dict(brief_base)
            brief["condition"] = {"mode": mode, "score": score, "title": "t", "advice": "a"}
            body = json.dumps(brief, ensure_ascii=False)
            def _make_handler(body_text):
                def _h(route):
                    route.fulfill(status=200, content_type="application/json", body=body_text)
                return _h
            ctxb.route("**/shift_3day_brief.json", _make_handler(body))
            respb = pageb.goto(URL, wait_until="domcontentloaded", timeout=20000)
            try:
                wait_gem(pageb)
            except Exception as e:
                rb[mode] = {"wait_error": str(e)[:150]}
            pageb.wait_for_timeout(350)
            pageb.click("nav button[data-tab='workout']")
            pageb.wait_for_timeout(250)
            sb = state(pageb)
            rb[mode] = {
                "status": respb.status if respb else None, "gem_score": sb["gem_score"], "gem_mode": sb["gem_mode"],
                "badge": sb["badge"], "condline": sb["condline"], "banner_hidden": sb["banner_hidden"],
                "banner_text": sb["banner_text"][:120], "t1_visible": sb["t1_visible"], "t1_rows": len(sb["t1_rows"]),
                "t2_visible": sb["t2_visible"], "amrap_visible": sb["amrap_visible"],
                "focus_checked": sb["focus_checked"], "focus_hidden": sb["focus_hidden"],
                "tm_vals": sb["tm_vals"], "first_load": sb["t1_rows"][0]["load"] if sb["t1_rows"] else None,
                "overflow": sb["overflow"], "errs": {"console": errsb["console"], "page": errsb["page"]}
            }
            ctxb.close()
        res["B_route_condition"] = rb

        # ================= C: rollback ?NSUNS_V1=0 =================
        ctxc, pagec, errsc = new_page(b)
        pagec.goto(URL + "?NSUNS_V1=0", wait_until="domcontentloaded", timeout=20000)
        pagec.wait_for_timeout(900)
        res["C_rollback_query"] = pagec.evaluate("""() => ({
            nsuns_display: document.getElementById('nsuns-card') ? getComputedStyle(document.getElementById('nsuns-card')).display : 'missing',
            gem67_visible: !!document.getElementById('gem67-card') && document.getElementById('gem67-card').getClientRects().length > 0,
            gem_score: (document.getElementById('gem67-score')||{}).textContent,
            overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
            console_errors: 0, page_errors: 0
        })""")
        res["C_rollback_query"]["errs"] = {"console": errsc["console"], "page": errsc["page"]}
        ctxc.close()

        # ================= D: rollback localStorage.NSUNS_V1='0' =================
        ctxd = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        ctxd.add_init_script("try{localStorage.setItem('NSUNS_V1','0');}catch(e){}")
        paged = ctxd.new_page()
        errsd = {"console": [], "page": []}
        paged.on("console", lambda m: errsd["console"].append(m.text) if m.type == "error" else None)
        paged.on("pageerror", lambda e: errsd["page"].append(str(e)))
        paged.goto(URL, wait_until="domcontentloaded", timeout=20000)
        paged.wait_for_timeout(900)
        res["D_rollback_ls"] = paged.evaluate("""() => ({
            nsuns_display: document.getElementById('nsuns-card') ? getComputedStyle(document.getElementById('nsuns-card')).display : 'missing',
            gem67_visible: !!document.getElementById('gem67-card') && document.getElementById('gem67-card').getClientRects().length > 0,
            overflow: document.documentElement.scrollWidth > window.innerWidth + 2
        })""")
        res["D_rollback_ls"]["errs"] = errsd
        ctxd.close()

        # ================= E: dark mode sanity =================
        ctxe = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        ctxe.add_init_script("try{localStorage.setItem('pt_theme','dark');localStorage.setItem('pt_mode','dark');}catch(e){}")
        pagee = ctxe.new_page()
        errse = {"console": [], "page": []}
        pagee.on("console", lambda m: errse["console"].append(m.text) if m.type == "error" else None)
        pagee.on("pageerror", lambda e: errse["page"].append("PAGEERR " + str(e)))
        pagee.goto(URL, wait_until="domcontentloaded", timeout=20000)
        try:
            wait_gem(pagee)
        except Exception:
            pass
        pagee.wait_for_timeout(350)
        pagee.click("nav button[data-tab='workout']")
        pagee.wait_for_timeout(250)
        pagee.fill("#nsTmSquat", "120")
        pagee.fill("#nsTmDeadlift", "150")
        pagee.wait_for_timeout(200)
        se = state(pagee)
        res["E_dark"] = {"pt": se["dark"], "card_bg": se["card_bg"], "card_ink": se["card_ink"],
                         "overflow": se["overflow"], "t1_rows": len(se["t1_rows"]), "errs": errse}
        scroll_to(pagee, '#nsuns-card')
        pagee.wait_for_timeout(200)
        pagee.screenshot(path=str(OUT / "nsuns_dark_390.png"))
        ctxe.close()

        b.close()

    # ================= verdict =================
    A = res
    a1 = A["A1_tm"]
    exp_t1_loads = ["112.5 kg", "127.5 kg", "142.5 kg", "135 kg", "127.5 kg", "120 kg", "112.5 kg", "105 kg", "97.5 kg"]
    exp_t1_reps = ["× 5 · 75%", "× 3 · 85%", "× 1+ · 95%", "× 3 · 90%", "× 3 · 85%", "× 3 · 80%", "× 3 · 75%", "× 3 · 70%", "× 3+ · 65%"]
    exp_t2_loads = ["42.5 kg", "55 kg", "65 kg", "65 kg", "65 kg", "65 kg", "65 kg", "65 kg"]
    exp_t2_reps = ["× 5 · 35%", "× 5 · 45%", "× 3 · 55%", "× 5 · 55%", "× 7 · 55%", "× 4 · 55%", "× 6 · 55%", "× 8 · 55%"]
    cond = A["A10_cond_modes"]
    rb = A["B_route_condition"]
    checks = {
        "http_200": A["http_status"] == 200,
        "no_console_errors": not A["A_errors"]["console"] and not A["A_errors"]["page"],
        "today_overflow_false": A["today_overflow"] is False,
        "card_hidden_on_today_tab": A["card_hidden_on_today_tab"] is True,
        "card_visible_on_workout": A["A0_initial"]["card_visible"] is True,
        "initial_cond_high": "휴무 고강도" in (A["A0_initial"]["badge"] or "") and "90" in (A["A0_initial"]["badge"] or ""),
        "auto_day_thu_5day": "Day4" in (A["A0_initial"]["chip_on"][0] if A["A0_initial"]["chip_on"] else "") and "데드리프트" in (A["A1_tm"]["t1_title"] or ""),
        "empty_tm_dash": all(x == "— kg" for x in A["A0_empty_tm_rows"]) and len(A["A0_empty_tm_rows"]) == 9,
        "tm_stored": a1["tm_store"] == {"squat": 120, "bench": 100, "deadlift": 150, "ohp": 60},
        "t1_loads": a1["t1_loads"] == exp_t1_loads,
        "t1_reps": a1["t1_reps"] == exp_t1_reps,
        "t1_amrap_set3": a1["t1_amrap_idx"] == ["3"],
        "t2_loads": a1["t2_loads"] == exp_t2_loads,
        "t2_reps": a1["t2_reps"] == exp_t2_reps,
        "t2_title": "프론트 스쿼트" in (a1["t2_title"] or "") and a1["t2_visible"] is True,
        "counts_9_8": len(a1["t1_loads"]) == 9 and len(a1["t2_loads"]) == 8,
        "checklist_toggle": A["A2_checked"]["done"][:2] == [True, True] and A["A2_uncheck_second_done"][1] is False,
        "amrap_1_hold": "TM 유지" in A["A3_amrap_rules"]["1"]["rec"] and A["A3_amrap_rules"]["1"]["btns"] == [],
        "amrap_3_plus25": "+2.5kg" in A["A3_amrap_rules"]["3"]["rec"] and A["A3_amrap_rules"]["3"]["btns"] == ["다음 주 TM +2.5kg 올리기"] and "150 → 152.5kg" in A["A3_amrap_rules"]["3"]["rec"],
        "amrap_4_range": "+2.5~5kg" in A["A3_amrap_rules"]["4"]["rec"] and len(A["A3_amrap_rules"]["4"]["btns"]) == 2,
        "amrap_6_plus5": "+5kg" in A["A3_amrap_rules"]["6"]["rec"] and A["A3_amrap_rules"]["6"]["btns"] == ["다음 주 TM +5kg 올리기"] and "150 → 155kg" in A["A3_amrap_rules"]["6"]["rec"],
        "step_button": "4회" in (A["A3_amrap_rules"].get("step_plus_from3") or ""),
        "apply_plus25": A["A4_applied"]["tm_store"] == {"squat": 120, "bench": 100, "deadlift": 152.5, "ohp": 60} and A["A4_applied"]["tm_vals"][2] == "152.5" and "반영 완료" in (A["A4_applied"]["rec"] or "") and "152.5" in (A["A4_applied"]["toast"] or "") and "되돌리기" in A["A4_applied"]["apply_zone_text"],
        "apply_recalc": A["A4_applied"]["t1_loads_after"][0] == "115 kg" and A["A4_applied"]["t1_loads_after"][2] == "145 kg",
        "undo": A["A5_undone"]["tm_store"] == {"squat": 120, "bench": 100, "deadlift": 150, "ohp": 60} and A["A5_undone"]["tm_vals"][2] == "150",
        "apply_plus5": A["A6_plus5"]["tm_store"]["deadlift"] == 155 and A["A6_undone_tm"]["deadlift"] == 150,
        "rest_timer_link": A["A7_timer"]["t0_clock"] in ("01:30", "01:29") and ("휴식 타이머 작동" in (A["A7_timer"]["t0_live"] or "")) and A["A7_timer"]["t0_on"] == ["90초"] and A["A7_timer"]["t1_clock"] in ("01:29", "01:28"),
        "rest_timer_stop": A["A7_stop"]["clock"] == "00:00" and "정지" in (A["A7_stop"]["live"] or "") and A["A7_stop"]["on"] == [],
        "focus_manual_on": A["A8_focus_manual_on"]["checked"] is True and A["A8_focus_manual_on"]["t1_rows"] == 5 and A["A8_focus_manual_on"]["t2_visible"] is False and A["A8_focus_manual_on"]["focus_note_hidden"] is False,
        "focus_manual_off": A["A8_focus_manual_off"]["checked"] is False and A["A8_focus_manual_off"]["t1_rows"] == 9 and A["A8_focus_manual_off"]["t2_visible"] is True,
        "cond_maintain": cond["maintain"]["focus_checked"] is True and cond["maintain"]["t1_rows"] == 5 and cond["maintain"]["t2_visible"] is False and "주간 근무일" in cond["maintain"]["badge"] and cond["maintain"]["banner_hidden"] is True,
        "cond_prepare": cond["prepare"]["focus_checked"] is True and cond["prepare"]["t1_rows"] == 5 and cond["prepare"]["t2_visible"] is False,
        "cond_recovery": cond["recovery"]["banner_hidden"] is False and "회복일" in cond["recovery"]["banner_text"] and "스트레칭" in cond["recovery"]["banner_text"] and cond["recovery"]["t1_visible"] is False and cond["recovery"]["t2_visible"] is False and cond["recovery"]["amrap_visible"] is False and cond["recovery"]["focus_hidden"] is True,
        "cond_moderate_full": cond["moderate"]["t1_rows"] == 9 and cond["moderate"]["t2_visible"] is True and cond["moderate"]["focus_checked"] is False and cond["moderate"]["banner_hidden"] is True,
        "cond_high_full": cond["high"]["t1_rows"] == 9 and cond["high"]["t2_visible"] is True and cond["high"]["amrap_visible"] is True and cond["high"]["focus_checked"] is False,
        "layout4_bench_heavy": "벤치프레스 (고중량)" in (A["A11_layout4"]["t1_title"] or "") and A["A11_layout4"]["t1_loads"] == ["75 kg", "85 kg", "95 kg", "90 kg", "85 kg", "80 kg", "75 kg", "70 kg", "65 kg"] and "클로즈그립" in (A["A11_layout4"]["t2_title"] or "") and len(A["A11_layout4"]["chips"]) == 4,
        "day1_bench_vol_no_amrap": "볼륨" in (A["A12_day1_bench_vol"]["t1_title"] or "") and A["A12_day1_bench_vol"]["last_rep"] == "× 8+ · 65%" and A["A12_day1_bench_vol"]["amrap_visible"] is False and A["A12_day1_bench_vol"]["noamrap_hidden"] is False,
        "day2_squat": A["A13_day2_squat"]["t1_title"] == "T1 · 스쿼트" and A["A13_day2_squat"]["t1_loads"] == ["90 kg", "102.5 kg", "115 kg", "107.5 kg", "102.5 kg", "95 kg", "90 kg", "85 kg", "77.5 kg"] and A["A13_day2_squat"]["t2_title"] == "T2 · 스모 데드리프트" and A["A13_day2_squat"]["t2_loads"][:3] == ["75 kg", "90 kg", "105 kg"],
        "back_5day": "Day4" in (A["A14_back_5day"]["chip_on"][0] if A["A14_back_5day"]["chip_on"] else "") and "데드리프트" in (A["A14_back_5day"]["t1_title"] or ""),
        "reload_persist": A["A15_reload_persist"]["tm_vals"] == ["120", "100", "150", "60"] and A["A15_reload_persist"]["t1_loads"][0] == "112.5 kg" and A["A15_reload_persist"]["overflow"] is False,
        "btn_size": all(x["h"] >= 36 and x["w"] >= 36 for x in A["A9_btn_boxes"]),
        "route_maintain": rb.get("maintain", {}).get("focus_checked") is True and rb.get("maintain", {}).get("t1_rows") == 5 and "주간 근무일" in (rb.get("maintain", {}).get("badge") or "") and rb.get("maintain", {}).get("gem_score") == "60" and rb.get("maintain", {}).get("errs", {}).get("console") == [] and rb.get("maintain", {}).get("overflow") is False,
        "route_recovery": rb.get("recovery", {}).get("banner_hidden") is False and "회복일" in (rb.get("recovery", {}).get("banner_text") or "") and rb.get("recovery", {}).get("t1_visible") is False and rb.get("recovery", {}).get("gem_score") == "25" and rb.get("recovery", {}).get("errs", {}).get("console") == [] and rb.get("recovery", {}).get("overflow") is False,
        "rollback_query": A["C_rollback_query"]["nsuns_display"] == "none" and A["C_rollback_query"]["gem67_visible"] is True and not A["C_rollback_query"]["errs"]["console"] and not A["C_rollback_query"]["errs"]["page"],
        "rollback_ls": A["D_rollback_ls"]["nsuns_display"] == "none" and A["D_rollback_ls"]["gem67_visible"] is True and not A["D_rollback_ls"]["errs"]["console"] and not A["D_rollback_ls"]["errs"]["page"],
        "dark_mode": A["E_dark"]["pt"] == "dark" and A["E_dark"]["card_bg"] not in ("rgb(255, 255, 255)", None) and not A["E_dark"]["errs"]["console"] and not A["E_dark"]["errs"]["page"] and A["E_dark"]["overflow"] is False,
    }
    res["CHECKS"] = checks
    res["ALL_OK"] = all(checks.values())
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res["ALL_OK"] else 1


if __name__ == "__main__":
    sys.exit(main())
