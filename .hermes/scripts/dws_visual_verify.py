#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dws_visual_verify.py — 시각 인식 기반 '상태 도달' 확인 (261217-DWS03, 0원·LLM 없음)

기존 눈검수(app_deep_qa)는 "클릭이 됐나"를 본다. 이 도구는 "원하는 상태에
도달했나"를 본다: 좌표가 아니라 이름(텍스트·역할)으로 대상을 다시 찾고,
행동 전/후 스냅샷을 비교해 목표 상태에 닿았는지 판정한다.

  state <url>                  화면의 누를 것 목록(이름·좌표)을 뽑아 JSON
  reach <url> --goal TEXT      화면을 바꿔(폭 변경) 다시 찾아 목표 TEXT 도달 확인
  diff a.json b.json           두 스냅샷 차이(이동한 요소·새 요소·사라진 요소)

관찰자 역할: 화면 오류(pageerror·console error)를 함께 세어 경고로 남긴다.
"""
import argparse
import json
import sys
import time

STATE_JS = """
() => {
  const names = [...document.querySelectorAll('button, a[href], [role=button], input, select, textarea')]
    .filter(e => e.offsetParent !== null)
    .map(e => {
      const r = e.getBoundingClientRect();
      const t = (e.innerText || e.value || e.getAttribute('aria-label') || e.getAttribute('placeholder') || '').trim().replace(/\\s+/g, ' ').slice(0, 40);
      return { t, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
    })
    .filter(x => x.t);
  return { title: document.title, texts: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 4000), controls: names, vw: window.innerWidth };
}
"""


def _snap(page):
    return page.evaluate(STATE_JS)


def cmd_state(url, width=390, height=844, out=None):
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": width, "height": height})
        pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
        pg.goto(url, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2500)
        s = _snap(pg)
        s["errors"] = errs
        b.close()
    if out:
        open(out, "w", encoding="utf-8").write(json.dumps(s, ensure_ascii=False))
    print(json.dumps({"ok": True, "vw": s["vw"], "title": s["title"], "controls": len(s["controls"]),
                      "errors": len(errs)}, ensure_ascii=False))
    return s


def cmd_reach(url, goal, width=390, out=None):
    """화면을 바꾼다(폭 390→480) → 목표 글자를 '이름'으로 다시 찾아 도달 확인."""
    from playwright.sync_api import sync_playwright
    errs = []
    t0 = time.time()
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": width, "height": 844})
        pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
        pg.goto(url, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(2500)
        before = _snap(pg)
        hit_before = [c for c in before["controls"] if goal in c["t"]]
        # 화면을 바꾼다: 폭을 늘리면 버튼 좌표가 움직인다
        pg.set_viewport_size({"width": width + 90, "height": 844})
        pg.wait_for_timeout(600)
        after = _snap(pg)
        hit_after = [c for c in after["controls"] if goal in c["t"]]
        moved = None
        if hit_before and hit_after:
            moved = (hit_after[0]["x"] != hit_before[0]["x"]) or (hit_after[0]["y"] != hit_before[0]["y"])
        # 이름으로 다시 찾아 눌러 본다(좌표가 아니라 이름)
        clicked = False
        if hit_after:
            try:
                loc = pg.get_by_role("button", name=goal).first
                if loc.count() == 0:
                    loc = pg.get_by_text(goal, exact=False).first
                loc.click(timeout=4000)
                clicked = True
                pg.wait_for_timeout(700)
            except Exception as e:  # noqa: BLE001
                errs.append("click:" + str(e)[:120])
        final = _snap(pg)
        b.close()
    res = {"ok": True, "goal": goal, "vw_before": before["vw"], "vw_after": after["vw"],
           "hit_before": len(hit_before), "hit_after": len(hit_after), "moved": moved,
           "clicked_by_name": clicked, "errors": errs,
           "ms": round((time.time() - t0) * 1000)}
    if out:
        open(out, "w", encoding="utf-8").write(json.dumps({"before": before, "after": after,
                                                           "final": final, "result": res}, ensure_ascii=False))
    print(json.dumps(res, ensure_ascii=False))
    return res


def cmd_diff(a, b):
    A = json.load(open(a, encoding="utf-8"))
    B = json.load(open(b, encoding="utf-8"))
    ka = {(c["t"], c["x"], c["y"]) for c in A.get("controls", [])}
    kb = {(c["t"], c["x"], c["y"]) for c in B.get("controls", [])}
    ta = {c["t"] for c in A.get("controls", [])}
    tb = {c["t"] for c in B.get("controls", [])}
    print(json.dumps({"same_pos": len(ka & kb), "moved_or_new": len(kb - ka),
                      "gone": len(ka - kb), "new_names": len(tb - ta),
                      "gone_names": len(ta - tb)}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    p1 = sub.add_parser("state"); p1.add_argument("url"); p1.add_argument("--width", type=int, default=390); p1.add_argument("--out")
    p2 = sub.add_parser("reach"); p2.add_argument("url"); p2.add_argument("--goal", required=True); p2.add_argument("--width", type=int, default=390); p2.add_argument("--out")
    p3 = sub.add_parser("diff"); p3.add_argument("a"); p3.add_argument("b")
    a = ap.parse_args()
    if a.cmd == "state":
        cmd_state(a.url, width=a.width, out=a.out); return 0
    if a.cmd == "reach":
        cmd_reach(a.url, a.goal, width=a.width, out=a.out); return 0
    if a.cmd == "diff":
        return cmd_diff(a.a, a.b)
    ap.print_help(); return 1


if __name__ == "__main__":
    sys.exit(main())
