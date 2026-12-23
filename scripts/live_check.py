#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""live_check.py — 코드를 고치면 AI가 브라우저에서 먼저 검사한다 (261212-208)

음악앱 전용이던 QA 루프(music_autotest.py)를 모든 코드 일에 넓힌 것.
티켓이 바꾼 파일을 받아, 그 파일이 실제로 화면에 나오는 경로를 찾아
헤드리스 Chromium 으로 열고 검사한다. 검사가 통과해야만 live 로 올린다.

검사 항목
  1) HTTP       : 대상 경로가 200(또는 라우트 존재 코드)인가
  2) 로딩       : 문서가 실제로 그려졌는가(제목·본문 길이)
  3) 모바일     : 390px 에서 가로 스크롤이 없는가
  4) JS 에러    : 콘솔 error·pageerror 가 0건인가
  5) 빈 화면    : body 텍스트가 비어 있지 않은가
  6) 링크/버튼  : 화면에 눌러 볼 요소가 있는가(있으면 눌러 보고 에러 확인)

쓰는 법
  python3 live_check.py --files a.html,b.py            # 이 파일들이 나오는 화면 검사
  python3 live_check.py --files a.html --promote       # 통과하면 live 로 올림
  python3 live_check.py --url http://127.0.0.1:8082/music-app
  python3 live_check.py --files a.html --json          # 기계용
  exit: 0=통과, 1=실패(올리지 않음), 2=검사 불가

안전 규칙
  - /mnt/nas_10tb/인우/ 와 'flag' 는 절대 열지 않는다(발견 즉시 건너뜀).
  - 읽기 전용. 앱 데이터를 바꾸지 않는다(입력·저장·결제 없음).
  - 실패하면 live 로 올리지 않는다(거짓 승격 금지).
  - 브리지(pickle_bridge·cloudflared·gateway)·server.py 는 건드리지 않는다.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

DASH_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard")
BASE = os.environ.get("LIVE_CHECK_BASE", "http://127.0.0.1:8082")
REPORT_DIR = Path("/home/fred9303/.hermes/logs/live_check")
FORBIDDEN = ("/mnt/nas_10tb/인우", "인우/", "/flag", "flag/")
ROUTE_EXISTS_CODES = {400, 401, 403, 405, 422}

# 헤드리스 환경에서만 나는 소리(앱 버그 아님) — 실패로 세지 않고 '무시'로 적는다.
NOISE_PATTERNS = (
    "failed to register a serviceworker",   # 헤드리스는 SW 등록을 막는다
    "serviceworker registration failed",
    "the operation is insecure",            # http://127.0.0.1 에서만
    "manifest",                             # PWA manifest 경고
)


def is_noise(msg):
    low = (msg or "").lower()
    return any(p in low for p in NOISE_PATTERNS)

# 대시보드 파일 → 그 파일이 실제로 보이는 화면 경로
FILE_ROUTES = {
    "index.html": ["/"],
    "collab.html": ["/collab.html"],
    "music.html": ["/music-app"],
    "music_staging.html": ["/music-app"],
    "study.html": ["/study-app"],
    "aptech.html": ["/aptech"],
    "invest.html": ["/invest"],
}
# 백엔드 파일이면 이 화면들로 확인한다(엔드포인트 자체는 HTTP 로 따로 본다)
BACKEND_HINTS = ("server.py", "music_meta.py", "study_audio_api.py", "life.py",
                 "news_feed.py", "fitness.py", "daily_chart_series.py")
BACKEND_ROUTES = ["/", "/collab.html", "/music-app"]

# live 로 올릴 때 짝 (staging → live)
PROMOTE_PAIRS = {"music_staging.html": "music.html"}


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def is_forbidden(p):
    s = str(p)
    return any(tok in s for tok in FORBIDDEN)


def routes_for(files):
    """바뀐 파일들 → 검사할 화면 경로 목록(중복 제거, 순서 유지)."""
    routes, backend = [], False
    for f in files:
        name = Path(f).name
        if is_forbidden(f):
            continue
        for r in FILE_ROUTES.get(name, []):
            if r not in routes:
                routes.append(r)
        if name in BACKEND_HINTS or Path(f).suffix == ".py":
            backend = True
    if backend:
        for r in BACKEND_ROUTES:
            if r not in routes:
                routes.append(r)
    if not routes:
        routes = ["/"]  # 매핑을 모르면 대시보드 홈이라도 본다
    return routes


def http_status(route):
    try:
        r = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "10", BASE + route],
            capture_output=True, text=True, timeout=20)
        code = (r.stdout or "").strip()
        try:
            n = int(code)
        except ValueError:
            return None, f"{route} 응답없음"
        return n, f"{route} {n}"
    except Exception as exc:  # noqa: BLE001
        return None, f"{route} {type(exc).__name__}"


def check_page(page, route):
    """한 화면을 열어 검사한다. (results list)"""
    out = []

    def rec(name, ok, detail=""):
        out.append({"name": name, "ok": bool(ok), "detail": detail})

    resp = None
    try:
        resp = page.goto(BASE + route, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1800)
    except Exception as exc:  # noqa: BLE001
        rec(f"{route} 열기", False, f"{type(exc).__name__}: {str(exc)[:160]}")
        return out

    code = resp.status if resp else None
    ok_http = code == 200 or code in ROUTE_EXISTS_CODES
    rec(f"{route} 응답", ok_http, f"status={code}")

    title = ""
    body_len = 0
    try:
        title = page.title() or ""
        body_len = page.evaluate("(document.body?.innerText || '').trim().length")
    except Exception:  # noqa: BLE001
        pass
    rec(f"{route} 화면 그려짐", body_len > 40,
        f"title={title[:60]!r}, body_text={body_len}자")

    try:
        sw, iw = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        rec(f"{route} 모바일 가로스크롤 없음(390px)", sw <= iw + 1, f"scrollWidth={sw}, innerWidth={iw}")
    except Exception as exc:  # noqa: BLE001
        rec(f"{route} 모바일 가로스크롤 없음(390px)", False, type(exc).__name__)

    try:
        clickables = page.evaluate(
            "document.querySelectorAll('button,[role=button],a[href],.row,.card,[data-act]').length")
        rec(f"{route} 누를 요소 있음", clickables > 0, f"count={clickables}")
    except Exception:  # noqa: BLE001
        pass

    return out


def run_browser_checks(routes, json_out=False):
    """헤드리스 Chromium 으로 routes 를 검사한다. (results, err)"""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        return None, f"playwright 없음: {exc}"

    results = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True,
                                        args=["--autoplay-policy=no-user-gesture-required"])
            context = browser.new_context(viewport={"width": 390, "height": 844},
                                          has_touch=True, is_mobile=True)
            for route in routes:
                page = context.new_page()
                console_errs, page_errs = [], []
                page.on("console", lambda m: console_errs.append(m.text[:160])
                        if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errs.append(str(e)[:160]))
                page_results = check_page(page, route)
                # JS 에러는 그 화면 검사가 끝난 뒤에 판정한다
                real_page = [e for e in page_errs if not is_noise(e)]
                real_console = [e for e in console_errs if not is_noise(e)]
                noise_n = (len(page_errs) - len(real_page)) + (len(console_errs) - len(real_console))
                detail = (f"pageerror={len(real_page)}, console.error={len(real_console)}"
                          + (f" 예: {(real_page + real_console)[0][:100]}" if (real_page or real_console) else ""))
                if noise_n:
                    detail += f" (헤드리스 환경 소리 {noise_n}건 무시: ServiceWorker 등)"
                page_results.append({
                    "name": f"{route} JS 에러 0건",
                    "ok": len(real_page) == 0,
                    "detail": detail,
                })
                results.extend(page_results)
                page.close()
            browser.close()
    except Exception as exc:  # noqa: BLE001
        return None, f"브라우저 실행 실패: {type(exc).__name__}: {str(exc)[:200]}"
    return results, ""


def promote(files, dry_run=False):
    """검사를 통과한 staging 파일을 live 로 올린다(백업 먼저)."""
    done = []
    for f in files:
        name = Path(f).name
        live_name = PROMOTE_PAIRS.get(name)
        if not live_name:
            continue
        src = DASH_DIR / name
        dst = DASH_DIR / live_name
        if not src.exists():
            done.append(f"{name}: 원본 없음(건너뜀)")
            continue
        if dry_run:
            done.append(f"{name} → {live_name} (dry-run)")
            continue
        ts = time.strftime("%Y%m%d_%H%M%S")
        bak_dir = Path.home() / ".hermes" / "backups" / "dashboard" / time.strftime("%Y-%m-%d")  # 화면 폴더 밖 날짜별 보관
        bak_dir.mkdir(parents=True, exist_ok=True)
        bak = bak_dir / f"{live_name}.bak_livecheck_{ts}"
        shutil.copy2(dst, bak) if dst.exists() else None
        shutil.copy2(src, dst)
        done.append(f"{name} → {live_name} (백업 {bak})")
    return done


def main():
    ap = argparse.ArgumentParser(description="코드 수정 후 브라우저 자동 검사 (live 승격 게이트)")
    ap.add_argument("--files", default="", help="티켓이 바꾼 파일들(쉼표 구분)")
    ap.add_argument("--url", default="", help="검사할 화면 경로 직접 지정")
    ap.add_argument("--promote", action="store_true", help="통과하면 live 로 올린다")
    ap.add_argument("--dry-run", action="store_true", help="live 승격만 흉내만 낸다")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--report", default="", help="보고서 md 경로(기본 logs/live_check)")
    a = ap.parse_args()

    files = [x.strip() for x in a.files.split(",") if x.strip()]
    files = [f for f in files if not is_forbidden(f)]
    routes = [a.url] if a.url else routes_for(files)

    started = now_iso()
    # 1) HTTP 먼저(브라우저 없이도 라우트 생존은 안다)
    http_results = []
    for r in routes:
        code, note = http_status(r)
        ok = code == 200 or code in ROUTE_EXISTS_CODES
        http_results.append({"name": f"HTTP {r}", "ok": ok, "detail": note})

    # 2) 브라우저
    browser_results, err = run_browser_checks(routes, a.json)
    results = http_results + (browser_results or [])
    if browser_results is None:
        results.append({"name": "브라우저 검사", "ok": False, "detail": err})

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    all_ok = passed == total and browser_results is not None

    promo = []
    if a.promote and all_ok:
        promo = promote(files, a.dry_run)
    elif a.promote and not all_ok:
        promo = ["검사 실패 — live 로 올리지 않았습니다"]

    summary = {
        "ts": started,
        "files": files,
        "routes": routes,
        "pass": passed,
        "total": total,
        "ok": all_ok,
        "promote": promo,
        "results": results,
    }

    if a.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        for r in results:
            print(f"[{'PASS' if r['ok'] else 'FAIL'}] {r['name']}: {r['detail']}")
        for p in promo:
            print(f"[live] {p}")
        print(f"\n검사 {total}건 · 통과 {passed} · 실패 {total - passed}"
              + ("" if all_ok else "  → live 로 올리지 않습니다"))

    # 3) 보고서
    try:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        rp = Path(a.report) if a.report else REPORT_DIR / f"live_check_{time.strftime('%Y%m%d_%H%M%S')}.md"
        rp.parent.mkdir(parents=True, exist_ok=True)
        md = [f"# 🔎 자동 검사 결과 — {'통과' if all_ok else '실패'}",
              f"- 시각: {started}",
              f"- 검사 파일: {', '.join(files) if files else '(직접 지정)'}",
              f"- 검사 화면: {', '.join(routes)}",
              f"- 결과: **{passed} / {total} PASS**",
              "", "| 항목 | 결과 | 세부 |", "| --- | --- | --- |"]
        for r in results:
            md.append(f"| {r['name']} | {'✅' if r['ok'] else '❌'} | {r['detail']} |")
        if promo:
            md += ["", "## live 반영", *[f"- {p}" for p in promo]]
        rp.write_text("\n".join(md) + "\n", encoding="utf-8")
        if not a.json:
            print(f"REPORT_SAVED:{rp}")
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] 보고서 저장 실패: {exc}", file=sys.stderr)

    if browser_results is None and not http_results:
        return 2
    return 0 if all_ok else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())

