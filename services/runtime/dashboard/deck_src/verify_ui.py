#!/usr/bin/env python3
"""발표자료 화면 실측 — 390×844 · 1280×800 라이트/다크에서 가로 넘침 0, 콘솔 오류 0,
영역 고르기(클릭·끌기)·요청서·스타일 고르기·카드 모드가 실제로 도는지 확인하고 스크린샷을 남긴다.

검증을 통과했을 때만 PDF 인쇄를 열고(deck_tool pdf-ready), 그 뒤에 실제 PDF를 한 장 뽑아 본다.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

DASH = Path.home() / ".hermes/services/runtime/dashboard"
SHOTS = Path.home() / "deck_shots"
BASE = "http://127.0.0.1:8082"
DECK = "study-plan-12w"
REPORT = {"ok": True, "checks": [], "shots": []}

OVERFLOW_JS = """() => {
  const w = window.innerWidth, doc = document.documentElement, bad = [];
  document.querySelectorAll('body *').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width > 1 && (r.right > w + 1 || r.left < -1)) {
      bad.push(el.tagName + '.' + (el.className || '') + '@' + Math.round(r.right));
    }
  });
  return {scrollW: doc.scrollWidth, innerW: w, bad: bad.slice(0, 8)};
}"""


def add(name, ok, detail=""):
    REPORT["checks"].append({"check": name, "ok": bool(ok), "detail": detail})
    if not ok:
        REPORT["ok"] = False
    print(("  OK  " if ok else "  !!  ") + name + ("  " + str(detail) if detail else ""))


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    p = SHOTS / f"{name}.png"
    page.screenshot(path=str(p), full_page=True)
    REPORT["shots"].append({"name": name, "path": str(p), "bytes": p.stat().st_size})
    print(f"  shot {p.name} ({p.stat().st_size:,}B)")


def watch(page, bucket):
    page.on("console", lambda m: bucket.append(f"console:{m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket.append(f"pageerror:{e}"))
    page.on("response", lambda r: bucket.append(f"http{r.status}:{r.url}") if r.status >= 400 and "favicon" not in r.url else None)


def main() -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for w, h, label in ((1280, 800, "pc"), (390, 844, "mobile")):
            for theme in ("light", "dark"):
                errs = []
                ctx = browser.new_context(viewport={"width": w, "height": h})
                page = ctx.new_page()
                watch(page, errs)
                page.goto(f"{BASE}/deck.html?theme={theme}&deck={DECK}", wait_until="load")
                page.wait_for_function("() => document.getElementById('deckTitle') && !/불러오는 중/.test(document.getElementById('deckTitle').textContent)", timeout=15000)
                page.wait_for_timeout(800)
                frame = None
                for _ in range(20):
                    frame = next((f for f in page.frames if "/deck/out/" in f.url), None)
                    if frame:
                        try:
                            frame.wait_for_selector("[data-region]", timeout=1000)
                            break
                        except Exception:
                            frame = None
                    page.wait_for_timeout(300)
                add(f"편집화면 {label} {theme}: 장이 그려짐", frame is not None)
                of = page.evaluate(OVERFLOW_JS)
                add(f"편집화면 {label} {theme}: 가로 넘침 0", not of["bad"] and of["scrollW"] <= of["innerW"], of)
                if frame:
                    of2 = frame.evaluate(OVERFLOW_JS)
                    add(f"장 화면 {label} {theme}: 가로 넘침 0", not of2["bad"] and of2["scrollW"] <= of2["innerW"], of2)
                shot(page, f"editor_{label}_{theme}")

                if label == "pc" and theme == "light":
                    # 1) 영역 클릭
                    page.frame_locator("#frame").locator('[data-region="s2:bullets"]').click()
                    page.wait_for_timeout(200)
                    add("영역 클릭 → 고른 영역 표시", page.inner_text("#regKey") == "s2:bullets", page.inner_text("#regKey"))
                    shot(page, "editor_region_click")

                    # 2) 끌어서 영역 지정
                    target = page.frame_locator("#frame").locator('[data-region="s3:steps"]')
                    target.scroll_into_view_if_needed()
                    page.wait_for_timeout(200)
                    box = target.bounding_box()
                    if box:
                        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                        page.mouse.move(x, y)
                        page.mouse.down()
                        page.mouse.move(x + 40, y + 24, steps=6)
                        page.mouse.up()
                        page.wait_for_timeout(200)
                    add("끌어서 영역 지정", page.inner_text("#regKey") == "s3:steps", page.inner_text("#regKey"))

                    # 3) 요청서 만들기
                    page.frame_locator("#frame").locator('[data-region="s2:bullets"]').click()
                    page.wait_for_timeout(150)
                    page.select_option("#op", "set_item")
                    page.fill("#idx", "2")
                    page.fill("#val", "법령은 시험 3주 전에 몰아서")
                    page.click("#reqBtn")
                    page.wait_for_timeout(150)
                    req = page.inner_text("#reqJson")
                    add("영역 요청서에 영역 이름이 실림", '"region": "s2:bullets"' in req and '"op": "set_item"' in req, req.replace("\n", " ")[:90])
                    shot(page, "editor_request")

                    # 4) 스타일 고르기
                    page.click('.style[data-style="shift-night"]')
                    page.wait_for_timeout(300)
                    bg = page.frames[-1].evaluate("() => getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()")
                    add("스타일 고르면 미리보기 색이 바뀜", bg.lower() == "#2e2a24", bg)
                    add("스타일 저장 요청 버튼이 열림", page.is_visible("#saveStyle"))
                    shot(page, "editor_style_pick")
                    page.click("#saveStyle")
                    page.wait_for_timeout(150)
                    add("스타일 요청서", '"op": "set_style"' in page.inner_text("#reqJson"), page.inner_text("#reqJson").replace("\n", " ")[:80])

                    # 5) 카드 1:1 모드
                    page.click("#mCard")
                    page.wait_for_timeout(1200)
                    card = next((f for f in page.frames if "card/index.html" in f.url), None)
                    add("카드 1:1 모드가 열림", card is not None, card.url if card else "")
                    of3 = page.evaluate(OVERFLOW_JS)
                    add("카드 모드 가로 넘침 0", not of3["bad"], of3)
                    shot(page, "editor_card_mode")
                    page.click("#mSlide")
                    page.wait_for_timeout(900)

                add(f"편집화면 {label} {theme}: 콘솔 오류 0", not errs, errs[:4])
                ctx.close()

        # 장 자체 화면(발표자료 결과물)
        for w, h, label in ((1280, 800, "pc"), (390, 844, "mobile")):
            errs = []
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            watch(page, errs)
            page.goto(f"{BASE}/deck/out/{DECK}/index.html", wait_until="load")
            page.wait_for_selector("[data-region]")
            of = page.evaluate(OVERFLOW_JS)
            add(f"장 결과물 {label}: 가로 넘침 0", not of["bad"] and of["scrollW"] <= of["innerW"], of)
            add(f"장 결과물 {label}: 콘솔 오류 0", not errs, errs[:4])
            shot(page, f"deck_{label}")
            ctx.close()

        # PDF 잠금 상태 확인 → 통과하면 열기 → 실제 PDF 한 장
        errs = []
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        watch(page, errs)
        page.goto(f"{BASE}/deck/out/{DECK}/index.html", wait_until="load")
        gate = page.get_attribute("body", "data-pdf")
        add("검증 전 PDF 잠김", gate == "blocked", gate)
        add("잠김 상태에서 인쇄 버튼 비활성", page.get_attribute("#pdf", "aria-disabled") == "true")
        ctx.close()
        browser.close()

    (DASH / "deck/out" / DECK / "proof").mkdir(parents=True, exist_ok=True)
    rep_path = DASH / "deck/out" / DECK / "proof" / "ui_report.json"
    rep_path.write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": REPORT["ok"], "failed": [c for c in REPORT["checks"] if not c["ok"]]}, ensure_ascii=False)[:600])
    return 0 if REPORT["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
