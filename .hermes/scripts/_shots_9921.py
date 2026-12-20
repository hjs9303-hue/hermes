#!/usr/bin/env python3
"""새로 붙인 구역만 그림으로 남긴다(증거용)."""
import json

from playwright.sync_api import sync_playwright

TARGETS = [("#ba", "01_전후_카드"), ("#ba-bars", "02_기준vs지금_막대"),
           ("#ba-tl", "03_패치노트_타임라인")]

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    for scheme in ("light", "dark"):
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, color_scheme=scheme)
        pg = ctx.new_page()
        pg.goto("http://127.0.0.1:8082/bottleneck.html", wait_until="load", timeout=30000)
        pg.wait_for_timeout(2000)
        for sel, name in TARGETS:
            el = pg.query_selector(sel)
            if el:
                el.screenshot(path="/tmp/q9921/%s_%s.png" % (name, scheme))
        ctx.close()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, color_scheme="light")
    pg = ctx.new_page()
    pg.goto("http://127.0.0.1:8082/bottleneck_board.html", wait_until="load", timeout=30000)
    pg.wait_for_timeout(2000)
    el = pg.query_selector("#ba-mini")
    if el:
        el.screenshot(path="/tmp/q9921/04_숫자판_지금vs그때_mobile.png")
    tg = pg.query_selector("#ba-tl")
    targets_patchnote = [(".tl", "05_패치노트페이지_타임라인")]
    ctx.close()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, color_scheme="light")
    pg = ctx.new_page()
    pg.goto("http://127.0.0.1:8082/patchnote.html", wait_until="load", timeout=30000)
    pg.wait_for_timeout(1200)
    for sel, name in targets_patchnote:
        el = pg.query_selector(sel)
        if el:
            el.screenshot(path="/tmp/q9921/%s_mobile.png" % name)
    ctx.close()
    b.close()
print(json.dumps({"ok": True}, ensure_ascii=False))
