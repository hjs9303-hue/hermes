#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nightly_6app_qa.py — 매일 03시 6대 앱 무인 회귀 점검 (0토큰, LLM 호출 0)

261223-QA-NIGHTLY1. 보는 것 (앱마다):
  1) HTTP 상태코드 (200 기대)
  2) JS 콘솔 에러 / pageerror 0
  3) 390x844 모바일 가로 넘침 <= 2px
결과: ~/.hermes/state/nightly_6app_qa.json (+ system_health.json sections.nightly_6app 갱신, issues 에 nightly_6app_fail:N)
롤백: NIGHTLY_6APP_QA=0 이면 아무것도 안 한다.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request
from datetime import datetime
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".hermes" / "state"
OUT = STATE / "nightly_6app_qa.json"
HEALTH = STATE / "system_health.json"
BASE = "http://127.0.0.1:8082"
# (키, 경로, 이름) — 티켓의 /invest /study /music /shift /health /private 를 실제 라우트로 옮긴 것
APPS = [
    ("invest", "/invest", "투자"),
    ("study", "/study-app", "공부방"),
    ("music", "/music-app", "음악"),
    ("shift", "/shift-app", "교번"),
    ("health", "/health", "헬스"),
    ("private", "/life-app", "생활(private)"),
]
IGNORE = ("favicon", "net::ERR_ABORTED")
OVERFLOW_JS = """() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
 bt: (document.body ? document.body.innerText : '').trim().length})"""


def http_check(path: str):
    t0 = time.time()
    try:
        req = urllib.request.Request(BASE + path, headers={"User-Agent": "nightly-6app-qa"})
        with urllib.request.urlopen(req, timeout=10) as r:
            code = r.status
            r.read(1024)
    except Exception as e:
        code = getattr(e, "code", 0) or 0
    return code, int((time.time() - t0) * 1000)


def browser_check(browser, key, path):
    errs, failed = [], []
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                              is_mobile=True, has_touch=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errs.append(str(e)[:200]))
    page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" and not any(s in m.text for s in IGNORE) else None)
    page.on("requestfailed", lambda r: failed.append(r.url[:160]))
    try:
        resp = page.goto(BASE + path, wait_until="domcontentloaded", timeout=25000)
        status = resp.status if resp else 0
        page.wait_for_timeout(1200)
        info = page.evaluate(OVERFLOW_JS)
    except Exception as e:
        ctx.close()
        return {"status": 0, "error_count": 1, "overflow_px": 0, "body_text_chars": 0, "fatal": str(e)[:200], "ok": False}
    ctx.close()
    overflow = max(0, int(info["sw"]) - int(info["cw"]))
    ok = (status == 200 and not errs and overflow <= 2 and int(info["bt"]) > 0)
    return {"status": status, "error_count": len(errs), "failed_request_count": len(failed),
            "overflow_px": overflow, "body_text_chars": int(info["bt"]), "errors": errs[:3], "ok": ok}


def run():
    if os.getenv("NIGHTLY_6APP_QA", "1") == "0":
        return {"ok": True, "skipped": "NIGHTLY_6APP_QA=0"}
    apps = {}
    for key, path, name in APPS:
        code, ms = http_check(path)
        apps[key] = {"name": name, "path": path, "http": code, "ms": ms, "ok": code == 200}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch(headless=True, args=["--no-sandbox"])
            for key, path, name in APPS:
                if apps[key]["http"] == 200:
                    apps[key].update(browser_check(br, key, path))
                else:
                    apps[key]["ok"] = False
            br.close()
    except Exception as e:
        for k in apps:
            apps[k].setdefault("browser_error", str(e)[:200])
    fails = [k for k, v in apps.items() if not v.get("ok")]
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "ts_epoch": int(time.time()),
           "passed": len(apps) - len(fails), "total": len(apps), "fails": fails,
           "ok": not fails, "apps": apps}
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT)
    # system_health.json 에 섹션 반영 (있을 때만)
    try:
        if HEALTH.exists():
            d = json.loads(HEALTH.read_text(encoding="utf-8"))
            d.setdefault("sections", {})["nightly_6app"] = {
                "ok": rec["ok"], "passed": rec["passed"], "total": rec["total"],
                "fails": fails, "ts": rec["ts"]}
            iss = [i for i in d.get("issues", []) if not i.startswith("nightly_6app_fail")]
            if fails:
                iss.append("nightly_6app_fail:%d" % len(fails))
                if d.get("status") == "ok":
                    d["status"] = "warn"
            d["issues"] = iss
            htmp = HEALTH.with_suffix(".tmp")
            htmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(htmp, HEALTH)
    except Exception:
        pass
    return rec


def main():
    r = run()
    print(json.dumps({k: r.get(k) for k in ("ok", "passed", "total", "fails", "skipped")}, ensure_ascii=False))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
