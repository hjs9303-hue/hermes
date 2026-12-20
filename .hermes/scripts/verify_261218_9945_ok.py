#!/usr/bin/env python3
"""261218-9945 검증 — 공부앱 study.html 모듈 분리 결과를 확인한다.

1) study_src/build.py --check 가 match=True (정본 == 라이브)
2) 모듈 14개가 모두 존재
3) 잠금을 푼 실제 화면이 렌더된다 (본문 300자 이상, JS 예외 0, 실패 요청 0, 가로 넘침 0)
4) 배포 전 UI 게이트 영수증이 PASS
통과면 exit 0, 아니면 exit 1.
"""
import json
import subprocess
import sys

D = "/home/fred9303/.hermes/services/runtime/dashboard"
SRC = D + "/study_src"
bad = []

# 1) 빌드 일치
r = subprocess.run([sys.executable, SRC + "/build.py", "--check"],
                   capture_output=True, text=True, timeout=120)
line = (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr).strip() else ""
if "match=True" not in line:
    bad.append("build --check 불일치: " + line[:160])
print("[1] build --check:", "OK" if "match=True" in line else "FAIL")

# 2) 모듈 14개
import os
mods = sorted(os.listdir(SRC + "/modules")) if os.path.isdir(SRC + "/modules") else []
html_mods = [m for m in mods if m.endswith(".html")]
print("[2] 모듈:", len(html_mods), "개")
if len(html_mods) < 14:
    bad.append("모듈이 14개 미만: %d" % len(html_mods))

# 3) 실제 화면 (잠금 해제)
try:
    sys.path.insert(0, D)
    import app_unlock as au
    tok = au.token_new(1)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        ctx.add_cookies([{"name": "unlock", "value": tok, "domain": "127.0.0.1", "path": "/"}])
        pg = ctx.new_page()
        errs, fails = [], []
        pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        pg.on("requestfailed", lambda q: fails.append(q.url[:80]))
        resp = pg.goto("http://127.0.0.1:8082/study-app", wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_timeout(2500)
        n = len(pg.inner_text("body"))
        ovf = pg.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")
        home = pg.eval_on_selector_all("#view-home", "e=>e.length")
        b.close()
    print("[3] 화면: status=%s 본문=%d자 넘침=%spx home=%d JS예외=%d 실패요청=%d"
          % (resp.status if resp else None, n, ovf, home, len(errs), len(fails)))
    if (resp.status if resp else 0) != 200:
        bad.append("화면 응답 %s" % (resp.status if resp else None))
    if n < 300:
        bad.append("본문이 너무 짧다(잠금 화면 의심): %d자" % n)
    if ovf != 0:
        bad.append("가로 넘침 %spx" % ovf)
    if home < 1:
        bad.append("view-home 없음")
    if errs:
        bad.append("JS 예외 %d건: %s" % (len(errs), errs[:2]))
    if fails:
        bad.append("실패 요청 %d건: %s" % (len(fails), fails[:2]))
except Exception as e:
    bad.append("화면 검사 실패: %s" % str(e)[:160])
    print("[3] 화면: FAIL", str(e)[:160])

# 4) UI 게이트 영수증
try:
    sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    import pre_deploy_ui_gate as g
    ok, why, _ = g.verify_receipt("study")
    print("[4] UI 게이트:", "OK" if ok else "FAIL", why[:90])
    if not ok:
        bad.append("UI 게이트: " + why[:120])
except Exception as e:
    bad.append("UI 게이트 확인 실패: %s" % str(e)[:120])

print()
if bad:
    print("VERDICT FAIL")
    for x in bad:
        print("  - " + x)
    sys.exit(1)
print("VERDICT OK — 모듈 분리 정본·화면·게이트 모두 통과")
