#!/usr/bin/env python3
"""261214-213 확인 명령 — 화면에 긴급도 3단계·읽음·새 쪽지·부드러운 표시가 살아 있는지 소스와 실제 화면으로 확인한다.

사용법: python3 collab_chat_213_ok.py   (인자 없이 실행하면 확인을 돌린다)
"""
import sys

USAGE = "사용법: python3 collab_chat_213_ok.py  (인자 없음=협업관제 쪽지 화면 확인, -h/--help=이 도움말)"


def main():
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if sys.argv[1:]:
        print(USAGE, file=sys.stderr)
        return 2
    import json
    import re
    import urllib.request

    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print("VERDICT FAIL")
        print(f" - playwright 를 불러오지 못함: {exc}")
        return 1

    JS_PATH = "/home/fred9303/.hermes/services/runtime/dashboard/static/js/collab.js"
    HTML_PATH = "/home/fred9303/.hermes/services/runtime/dashboard/collab.html"
    BASE = "http://127.0.0.1:8082"
    fails = []

    try:
        js = open(JS_PATH, encoding="utf-8").read()
    except OSError as exc:
        js = ""
        fails.append(f"collab.js 를 읽지 못함: {exc}")
    try:
        html = open(HTML_PATH, encoding="utf-8").read()
    except OSError as exc:
        html = ""
        fails.append(f"collab.html 을 읽지 못함: {exc}")

    for marker, why in [
        ("function chLevelOf", "긴급도 3단계 판정 함수"),
        ("chLevelBadge", "긴급도 배지"),
        ("chMarkRead", "읽음 기록"),
        ("chIsUnread", "읽음 판정"),
        ("CH.newIds", "새 쪽지 집합"),
        ("chRestoreScroll", "스크롤 유지"),
        ("ch-new-tag", "새 쪽지 표시"),
    ]:
        if marker not in js:
            fails.append(f"collab.js 에 {why}({marker}) 가 없음")

    for marker in (".ch-lev.lv-now", ".ch-lev.lv-next", "chNewIn", ".cmsg.ch-new"):
        if marker not in html:
            fails.append(f"collab.html 에 {marker} 스타일이 없음")

    # 실제 화면 (서버·브라우저가 죽어도 traceback 대신 판정으로 남긴다)
    n = lvn = lvx = rep = hs = 0
    errs = []  # 브라우저 실행이 launch 단계에서 실패해도 NameError 없이 판정으로 남긴다
    lvf = lvmap = "MISSING"
    try:
        # 실제 화면
        with sync_playwright() as p:
            b = p.chromium.launch(args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 390, "height": 844})
            page = ctx.new_page()
            page.on("pageerror", lambda e: errs.append(str(e)[:150]))
            page.on("console", lambda m: errs.append(m.text[:150]) if m.type == "error" else None)
            page.goto(BASE + "/collab.html#chat", wait_until="load", timeout=30000)
            page.wait_for_timeout(3500)
            page.evaluate("() => { if (typeof activate === 'function') activate('chat'); }")
            page.wait_for_timeout(2500)
            n = page.evaluate("() => document.querySelectorAll('#ch-list .cmsg').length")
            lvn = page.evaluate("() => document.querySelectorAll('#ch-list .ch-lev.lv-now').length")
            lvx = page.evaluate("() => document.querySelectorAll('#ch-list .ch-lev.lv-next').length")
            rep = page.evaluate("() => (document.querySelector('#ch-input') && document.querySelector('#ch-send')) ? 1 : 0")  # 답장 버튼은 2026-12-15 지시로 제거, 말 보내기 입력칸·보내기 버튼으로 확인 (261220-1028)
            lvf = page.evaluate("() => typeof chLevelOf === 'function' ? [chLevelOf({status:'failed'}),chLevelOf({status:'doing'}),chLevelOf({status:'note'})].join('/') : 'MISSING'")
            lvmap = page.evaluate("() => typeof chLoadReadMap === 'function' ? typeof chLoadReadMap() : 'MISSING'")
            hs = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            ctx.close(); b.close()

    except Exception as exc:
        fails.append(f"실제 화면 확인 실패: {type(exc).__name__}: {str(exc)[:150]}")

    if n < 1:
        fails.append("대화 목록이 비었음")
    if lvf != "now/next/digest":
        fails.append(f"긴급도 판정이 틀림: {lvf}")
    # 261220-1751B: 읽음 저장소 확인값을 판정에도 넣는다
    if lvmap != "object":
        fails.append(f"읽음 기록 저장소가 없음: {lvmap}")
    if lvn + lvx < 1:
        fails.append("긴급도 배지가 화면에 하나도 안 보임")
    if rep < 1:
        fails.append("말 보내기 입력칸·보내기 버튼이 없음")
    if hs != 0:
        fails.append(f"폰 너비 가로넘침 {hs}px")
    if errs:
        fails.append("화면 오류: " + "; ".join(errs[:3]))

    print("쪽지 %d개 · 지금 %d · 다음 %d · 말보내기 %d · 판정 %s · 읽음map %s · 가로넘침 %dpx"
          % (n, lvn, lvx, rep, lvf, lvmap, hs))
    if fails:
        print("VERDICT FAIL")
        for f in fails:
            print(" -", f)
        return 1
    print("VERDICT OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
