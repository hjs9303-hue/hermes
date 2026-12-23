#!/usr/bin/env python3
"""390x844 모바일 화면 스모크 테스트.

만든 사람: pickle_2 (백로그 261213-70)
쓰는 법:
    ~/.hermes/venvs/ui-check/bin/python ~/.hermes/scripts/ui_smoke_390.py
    ... --only music          # 한 페이지만
    ... --url /music-app      # 임의 주소 하나
    ... --json /tmp/ui.json   # 결과를 파일로도 저장

각 화면마다 보는 것
  1) 문서 응답이 200인가
  2) 자바스크립트 예외(pageerror)·콘솔 error가 없는가
  3) 404 같은 실패 요청이 없는가
  4) 가로 스크롤이 생기지 않는가(넘침)
  5) 화면에 글자가 실제로 그려졌는가
그리고 화면 사진을 남긴다. 하나라도 어긋나면 종료 코드 1.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

DEFAULT_BASE = "http://127.0.0.1:8082"
DEFAULT_OUT = Path.home() / ".hermes" / "scripts" / "ui_smoke_out"

PAGES = [
    ("/", "홈 대시보드"),
    ("/collab.html", "협업관제"),
    ("/study-app", "공부방"),
    ("/music-app", "뮤직앱"),
]

# 콘솔에서 흔히 나오지만 화면과 상관없는 잡음
IGNORE_CONSOLE = (
    "favicon",
    "Failed to load resource: the server responded with a status of 404",
    "net::ERR_ABORTED",
)

TINY_FONT_JS = """
() => {
  const bad = [];
  for (const el of document.querySelectorAll('body *')) {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || !el.textContent.trim()) continue;
    const fs = parseFloat(st.fontSize);
    if (fs && fs < 10) bad.push(Math.round(fs * 10) / 10);
  }
  return bad.length;
}
"""

SMALL_TAP_JS = """
() => {
  let n = 0;
  for (const el of document.querySelectorAll('a,button,[role=button],input,select,textarea')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.width < 32 || r.height < 32) n++;
  }
  return n;
}
"""


def check_page(browser, base, path, name, out_dir, wait_ms, timeout_ms):
    errors, failed_reqs = [], []
    result = {"path": path, "name": name, "ok": False}

    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=2,
        is_mobile=True,
        has_touch=True,
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
        ),
    )
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append({"type": "pageerror", "text": str(e)[:300]}))
    page.on("console", lambda m: (
        errors.append({"type": "console." + m.type, "text": m.text[:300]})
        if m.type == "error" and not any(s in m.text for s in IGNORE_CONSOLE) else None
    ))
    page.on("requestfailed", lambda r: failed_reqs.append(
        {"url": r.url[:160], "why": (r.failure or "")[:120]}))
    page.on("response", lambda r: failed_reqs.append(
        {"url": r.url[:160], "why": f"HTTP {r.status}"}) if r.status >= 400 else None)

    started = time.time()
    try:
        resp = page.goto(base + path, wait_until="load", timeout=timeout_ms)
        status = resp.status if resp else None
        try:
            page.wait_for_load_state("networkidle", timeout=4000)
        except Exception:
            pass
        page.wait_for_timeout(wait_ms)

        metrics = page.evaluate("""() => ({
            title: document.title,
            scrollWidth: document.documentElement.scrollWidth,
            innerWidth: window.innerWidth,
            innerHeight: window.innerHeight,
            scrollHeight: document.documentElement.scrollHeight,
            bodyText: (document.body.innerText || '').trim().length,
            visibleEls: document.querySelectorAll('body *').length,
        })""")
        tiny = page.evaluate(TINY_FONT_JS)
        small_tap = page.evaluate(SMALL_TAP_JS)

        shot = out_dir / (path.strip("/").replace("/", "_") or "home")
        shot = shot.with_suffix(".png")
        page.screenshot(path=str(shot), full_page=False)

        overflow = metrics["scrollWidth"] - metrics["innerWidth"]
        result.update({
            "status": status,
            "title": metrics["title"],
            "overflow_px": overflow,
            "body_text_chars": metrics["bodyText"],
            "tiny_font_els": tiny,
            "small_tap_targets": small_tap,
            "errors": errors[:12],
            "error_count": len(errors),
            "failed_requests": failed_reqs[:8],
            "failed_request_count": len(failed_reqs),
            "screenshot": str(shot),
            "seconds": round(time.time() - started, 2),
        })
        result["ok"] = (
            status == 200
            and not errors
            and not failed_reqs
            and overflow <= 1
            and metrics["bodyText"] > 0
        )
    except Exception as exc:  # 로딩 자체가 실패한 경우
        result.update({"status": None, "fatal": str(exc)[:300],
                       "seconds": round(time.time() - started, 2)})
    finally:
        ctx.close()
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="390x844 모바일 화면 스모크 테스트")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--only", help="이름 일부로 고르기 (study, music, collab, home)")
    ap.add_argument("--url", action="append", default=[], help="검사할 경로 (여러 번 가능)")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--wait", type=int, default=1200, help="로드 뒤 더 기다릴 ms")
    ap.add_argument("--timeout", type=int, default=25000)
    ap.add_argument("--json", dest="json_path")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    targets = [(p, n) for p, n in PAGES]
    if args.only:
        key = args.only.lower()
        targets = [(p, n) for p, n in targets if key in p.lower() or key in n.lower()]
    if args.url:
        targets = [(u if u.startswith("/") else "/" + u, u) for u in args.url]
    if not targets:
        print("검사할 화면이 없습니다. --only/--url 값을 확인하세요.", file=sys.stderr)
        return 2

    out_dir = Path(args.out) / datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        results = [check_page(browser, args.base, path, name, out_dir,
                              args.wait, args.timeout) for path, name in targets]
        browser.close()

    ok_all = all(r["ok"] for r in results)
    summary = {
        "when": datetime.now().isoformat(timespec="seconds"),
        "base": args.base,
        "viewport": "390x844 (DPR 2, mobile/touch)",
        "passed": sum(1 for r in results if r["ok"]),
        "total": len(results),
        "ok": ok_all,
        "pages": results,
        "screenshot_dir": str(out_dir),
    }

    if not args.quiet:
        print(f"모바일 390x844 스모크 테스트 — {summary['passed']}/{summary['total']} 통과")
        for r in results:
            flag = "OK  " if r["ok"] else "FAIL"
            if r.get("fatal"):
                print(f"  [{flag}] {r['name']:<8} {r['path']:<14} 열기 실패: {r['fatal']}")
                continue
            print(f"  [{flag}] {r['name']:<8} {r['path']:<14} "
                  f"{r['status']} · 오류 {r.get('error_count', 0)}건 · "
                  f"실패요청 {r.get('failed_request_count', 0)}건 · "
                  f"가로넘침 {r['overflow_px']}px · 글자 {r['body_text_chars']}자 · "
                  f"{r.get('seconds')}초")
            for e in r.get("errors", [])[:3]:
                print(f"         · {e['type']}: {e['text'][:120]}")
        print(f"화면 사진: {out_dir}")

    if args.json_path:
        Path(args.json_path).write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
