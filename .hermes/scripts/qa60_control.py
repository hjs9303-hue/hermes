#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261212-60 대조 시험 — 같은 순간에 '분리 전(인라인)' 화면과 '분리 후' 화면을 번갈아 열어
loadPriceSourceStatus 실패가 이번 변경 때문인지, 서버가 느릴 때 원래 나는 것인지 가른다.
사용: python3 qa60_control.py /  /_qa60_baseline.html
"""
import json
import sys
import time

BASE = "http://127.0.0.1:8082"


def probe(path, rounds=2):
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        for i in range(rounds):
            page = ctx.new_page()
            errs, failed = [], []
            page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" else None)
            page.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)[:160]))
            page.on("requestfailed", lambda r: failed.append("%s %s" % (r.url[:110], r.failure)))
            t0 = time.time()
            page.goto(BASE + path, wait_until="load", timeout=45000)
            # price-sources 호출이 끝날 시간을 넉넉히 준다(서버가 느릴 때 7초 이상)
            page.wait_for_timeout(15000)
            ms = int((time.time() - t0) * 1000)
            badge = page.evaluate("() => { const b = document.getElementById('price-source-badge'); "
                                  "return b ? b.textContent.trim().slice(0, 40) : null }")
            out.append({"path": path, "round": i + 1, "ms_until_idle": ms, "console_errors": errs[:6],
                        "request_failed": failed[:8], "price_badge": badge})
            page.close()
        browser.close()
    return out


if __name__ == "__main__":
    res = []
    for p in sys.argv[1:]:
        res += probe(p)
    print(json.dumps(res, ensure_ascii=False, indent=1))
