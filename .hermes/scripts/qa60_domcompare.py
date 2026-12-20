#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261212-60 동등성 확인 — 분리 전(백업 사본)과 분리 후(/)를 같은 조건으로 열어
 화면 글자·DOM 구조·주요 요소 계산 스타일이 같은지 본다.
사용: python3 qa60_domcompare.py
"""
import hashlib
import json

BASE = "http://127.0.0.1:8082"
PAIRS = [("/", "/_qa60_baseline.html")]
PROBES = ["#tab-home", ".app-tabs", "#price-source-badge", "body"]


def snap(path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        errs = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)[:160]))
        page.goto(BASE + path, wait_until="load", timeout=45000)
        page.wait_for_timeout(6000)
        d = page.evaluate("""(probes) => {
            const t = document.body.innerText.replace(/\\s+/g, ' ').trim();
            const styles = {};
            for (const sel of probes) {
                const el = document.querySelector(sel);
                if (!el) { styles[sel] = null; continue; }
                const s = getComputedStyle(el);
                styles[sel] = [s.display, s.color, s.backgroundColor, s.fontSize, s.fontWeight].join('|');
            }
            return {
                text_len: t.length,
                text_md5: null,
                text_head: t.slice(0, 300),
                html_len: document.body.innerHTML.length,
                style_tags: document.querySelectorAll('style').length,
                script_tags: document.querySelectorAll('script').length,
                nodes: document.querySelectorAll('*').length,
                styles: styles,
                sheet_rules: Array.from(document.styleSheets).reduce((a, s) => {
                    try { return a + s.cssRules.length } catch (e) { return a; } }, 0),
            };
        }""", PROBES)
        d["text_md5"] = hashlib.md5(
            page.evaluate("() => document.body.innerText.replace(/\\s+/g, ' ').trim()").encode()).hexdigest()
        d["console_errors"] = errs[:5]
        b.close()
    return d


if __name__ == "__main__":
    res = {}
    for after, before in PAIRS:
        res["after"] = snap(after)
        res["before"] = snap(before)
    a, b = res["after"], res["before"]
    same = {k: (a.get(k) == b.get(k)) for k in ["text_len", "text_md5", "nodes", "style_tags", "styles", "sheet_rules"]}
    res["same"] = same
    print(json.dumps(res, ensure_ascii=False, indent=1))
