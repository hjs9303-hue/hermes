#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261212-60 — index.html 분리 전/후 실브라우저 검증 (pickle_2)

사용: python3 qa_261212_60.py --label baseline|after [--shots]
 - PC 1280x900 / 모바일 390x844 두 화면에서 대시보드를 연다
 - 콘솔 오류·페이지 예외·404 응답·가로 넘침(px)·탭 전환을 확인한다
 - 결과는 JSON 한 덩어리로 stdout에 찍는다
"""
import argparse
import json
import time
import urllib.request

BASE = "http://127.0.0.1:8082"
TABS = [
    ("홈", "tab-home"),
    ("투자", "tab-charts"),
    ("유튜브", "tab-youtube"),
    ("성장", "tab-fitness"),
    ("운영", "tab-ops"),
    ("교재", "tab-textbooks"),
    ("브리핑", "tab-briefing"),
    ("비전", "tab-vision"),
    ("NAS", "tab-nas"),
    ("계정", "tab-account"),
    ("설정", "tab-settings"),
    ("더보기", "tab-more"),
]
VIEWPORTS = [("PC", 1280, 900), ("MOBILE", 390, 844)]
PAGES = ["/", "/collab.html", "/study-app", "/music-app", "/api/backlog", "/api/worker-status"]
ASSETS = ["/static/css/app.css", "/static/js/boot-fetch.js", "/static/js/boot-pwa-theme.js",
          "/static/js/app-main.js", "/static/js/theme-toggle.js", "/static/js/home-core.js"]


def http_check(paths):
    out = {}
    for p in paths:
        url = BASE + p
        try:
            req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=20) as r:
                body = r.read()
                out[p] = {"status": r.status, "ctype": r.headers.get("Content-Type"),
                          "enc": r.headers.get("Content-Encoding"),
                          "cache": r.headers.get("Cache-Control"),
                          "wire_bytes": len(body), "ms": int((time.time() - t0) * 1000)}
        except Exception as e:
            out[p] = {"error": "%s: %s" % (type(e).__name__, str(e)[:120])}
    return out


def run(label, shots=False):
    from playwright.sync_api import sync_playwright
    res = {"label": label, "http": http_check(PAGES + ASSETS), "viewports": {}}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        for name, w, h in VIEWPORTS:
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            errs, pageerrs, bad = [], [], []
            page.on("console", lambda m: errs.append(m.text[:240]) if m.type == "error" else None)
            page.on("pageerror", lambda e: pageerrs.append(str(e)[:240]))
            page.on("response", lambda r: bad.append("%s %s" % (r.status, r.url[:120]))
                    if r.status >= 400 else None)
            rec = {"console_errors": [], "page_errors": [], "bad_responses": [], "tabs": {}}
            t0 = time.time()
            page.goto(BASE + "/", wait_until="load", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            rec["load_ms"] = int((time.time() - t0) * 1000)
            rec["transfer_first"] = page.evaluate(
                "() => { const es = performance.getEntriesByType('resource'); "
                "return {n: es.length, bytes: es.reduce((a, e) => a + (e.transferSize || 0), 0)} }")
            # 두 번째 로딩(브라우저 캐시 사용) — 정적 파일 분리의 효과를 본다
            try:
                page.reload(wait_until="load", timeout=45000)
                page.wait_for_timeout(2500)
                rec["transfer_reload"] = page.evaluate(
                    "() => { const es = performance.getEntriesByType('resource'); "
                    "return {n: es.length, bytes: es.reduce((a, e) => a + (e.transferSize || 0), 0), "
                    "from_cache: es.filter(e => e.transferSize === 0 && e.decodedBodySize > 0).length} }")
                rec["reload_ms"] = int((time.time() - t0) * 1000) - rec["load_ms"]
            except Exception as e:
                rec["reload_error"] = str(e)[:120]
            rec["title"] = (page.title() or "")[:80]
            rec["globals"] = page.evaluate(
                "() => ({navTo: typeof navTo, switchTab: typeof switchTab, "
                "mainInit: typeof window.__hermesFetchDeduped !== 'undefined'})")
            rec["overflow_px"] = page.evaluate(
                "() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
            rec["tab_panels"] = page.evaluate(
                "() => Array.from(document.querySelectorAll('[id^=\"tab-\"]')).map(e => e.id)")
            for label_t, tid in TABS:
                before = len(errs) + len(pageerrs)
                sel = "[onclick*=\"switchTab('%s'\"]" % tid
                how = None
                try:
                    if page.locator(sel).count() > 0:
                        page.locator(sel).first.click(timeout=2500)
                        how = "click"
                except Exception:
                    how = None
                if how is None:
                    try:
                        page.evaluate("(t) => { switchTab(t) }", tid)
                        how = "switchTab()"
                    except Exception as e:
                        rec["tabs"][label_t] = {"opened": False, "error": str(e)[:160]}
                        continue
                page.wait_for_timeout(900)
                vis = page.evaluate("(t) => { const el = document.getElementById(t); "
                                    "if (!el) return null; const s = getComputedStyle(el); "
                                    "return {display: s.display, visible: !(s.display === 'none' || s.visibility === 'hidden'), "
                                    "h: el.getBoundingClientRect().height} }", tid)
                rec["tabs"][label_t] = {
                    "opened": True, "how": how, "panel": tid, "state": vis,
                    "overflow_px": page.evaluate("() => Math.max(0, document.documentElement.scrollWidth "
                                                 "- document.documentElement.clientWidth)"),
                    "new_errors": (len(errs) + len(pageerrs)) - before,
                }
            page.wait_for_timeout(300)
            rec["console_errors"] = errs[:25]
            rec["page_errors"] = pageerrs[:15]
            rec["bad_responses"] = bad[:25]
            rec["overflow_px_final"] = page.evaluate(
                "() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)")
            if shots:
                try:
                    page.evaluate("() => { try { switchTab('tab-home') } catch (e) {} }")
                    page.wait_for_timeout(400)
                    page.screenshot(path="/tmp/qa60_%s.png" % name, full_page=False)
                    rec["shot"] = "/tmp/qa60_%s.png" % name
                except Exception as e:
                    rec["shot_error"] = str(e)[:120]
            res["viewports"][name] = rec
            ctx.close()
        browser.close()
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="after")
    ap.add_argument("--shots", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(a.label, a.shots), ensure_ascii=False, indent=1))
