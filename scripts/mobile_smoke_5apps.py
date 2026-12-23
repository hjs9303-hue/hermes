#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mobile_smoke_5apps.py — 8082 5대 앱 390x844 모바일 스모크 (0토큰, LLM 호출 0회)

티켓 261220-V3B. 만든 사람: keyring_4.

보는 것 (앱마다)
  1) HTTP 200 으로 열리는가
  2) pageerror 0건
  3) console.error 0건
  4) 가로 넘침 없음: documentElement.scrollWidth <= clientWidth + 2
  5) 본문 글자가 실제로 그려졌는가

쓰는 법
  ~/.hermes/venvs/ui-check/bin/python ~/.hermes/scripts/mobile_smoke_5apps.py
  ... --only study,music     # 일부 앱만
  ... --json /tmp/x.json     # 결과 저장
  ... --shots /tmp/shots     # 화면 사진 저장 폴더
종료 코드: 모두 통과 0, 하나라도 FAIL 1.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8082"
DEFAULT_SHOTS = Path.home() / ".hermes" / "scripts" / "mobile_smoke_out"

# (키, 주소, 표시 이름) — 5대 앱
APPS = [
    ("study", "/study-app", "공부방"),
    ("shift", "/shift-app", "교번표"),
    ("music", "/music-app", "뮤직앱"),
    ("invest", "/invest.html", "투자노트"),
    ("collab", "/collab.html", "협업관제"),
]

IGNORE_CONSOLE = (
    "favicon",
    "net::ERR_ABORTED",
    "Failed to load resource: the server responded with a status of 404",
)

OVERFLOW_JS = """() => {
  const de = document.documentElement;
  return {
    sw: de.scrollWidth,
    cw: de.clientWidth,
    bodyText: (document.body ? document.body.innerText : '').trim().length
  };
}"""


def check_one(browser, key, path, name, shots_dir, wait_ms):
    errors, failed_reqs = [], []
    res = {"app": key, "path": path, "name": name, "ok": False}

    ctx = browser.new_context(viewport={"width": 390, "height": 844},
                              device_scale_factor=2, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append({"type": "pageerror", "text": str(e)}))
    page.on("console", lambda m: (
        errors.append({"type": "console." + m.type, "text": m.text})
        if m.type == "error" and not any(s in m.text for s in IGNORE_CONSOLE) else None))
    page.on("requestfailed", lambda r: failed_reqs.append(r.url))

    t0 = time.time()
    try:
        resp = page.goto(BASE + path, wait_until="domcontentloaded", timeout=25000)
        status = resp.status if resp else 0
        page.wait_for_timeout(wait_ms)
        info = page.evaluate(OVERFLOW_JS)
    except Exception as e:
        res.update({"fatal": str(e)[:200], "seconds": round(time.time() - t0, 1)})
        ctx.close()
        return res

    overflow = max(0, int(info["sw"]) - int(info["cw"]))
    shots_dir.mkdir(parents=True, exist_ok=True)
    shot = shots_dir / f"390_{key}.png"
    try:
        page.screenshot(path=str(shot), full_page=False)
    except Exception:
        shot = None
    ctx.close()

    ok = (status == 200 and not errors and not failed_reqs
          and overflow <= 2 and info["bodyText"] > 0)
    res.update({
        "status": status, "error_count": len(errors),
        "failed_request_count": len(failed_reqs), "overflow_px": overflow,
        "body_text_chars": info["bodyText"], "ok": ok,
        "errors": errors[:5], "failed_requests": failed_reqs[:5],
        "shot": str(shot) if shot else "", "seconds": round(time.time() - t0, 1),
    })
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--only", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--shots", default=str(DEFAULT_SHOTS))
    ap.add_argument("--wait", type=int, default=1200)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    only = {s.strip() for s in args.only.split(",") if s.strip()}
    targets = [a for a in APPS if not only or a[0] in only]
    shots = Path(args.shots) / datetime.now().strftime("%Y%m%d_%H%M%S")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        results = [check_one(browser, k, u, n, shots, args.wait) for k, u, n in targets]
        browser.close()

    ok_all = all(r["ok"] for r in results)
    summary = {
        "when": datetime.now().isoformat(timespec="seconds"),
        "base": args.base, "viewport": "390x844 (DPR2, mobile/touch)",
        "passed": sum(1 for r in results if r["ok"]), "total": len(results),
        "ok": ok_all, "apps": results, "screenshots": str(shots),
    }
    if not args.quiet:
        print(f"5대 앱 390x844 모바일 스모크 — {summary['passed']}/{summary['total']} 통과")
        for r in results:
            if r.get("fatal"):
                print(f"  [FAIL] {r['name']:<6} {r['path']:<13} 열기 실패: {r['fatal']}")
                continue
            flag = "OK  " if r["ok"] else "FAIL"
            print(f"  [{flag}] {r['name']:<6} {r['path']:<13} {r['status']} · "
                  f"오류 {r['error_count']} · 실패요청 {r['failed_request_count']} · "
                  f"가로넘침 {r['overflow_px']}px · 글자 {r['body_text_chars']}자 · {r['seconds']}초")
            for e in r.get("errors", [])[:3]:
                print(f"         · {e['type']}: {e['text'][:140]}")
        print(f"화면 사진: {shots}")
    if args.json:
        Path(args.json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
