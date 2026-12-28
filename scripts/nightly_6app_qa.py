#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nightly_6app_qa.py — 매일 03시 6대 앱 무인 회귀 점검 (0토큰, LLM 호출 0)

261223-QA-NIGHTLY1. 보는 것 (앱마다):
  1) HTTP 상태코드 (200 기대)
  2) JS 콘솔 에러 / pageerror 0
  3) 390x844 모바일 가로 넘침 <= 2px
  4) 폰 눈확인 보강(261228-PHONE-QA1): 빈 화면 · 버튼 눌림 반응 · 다크모드 글자 대비(4.5:1)
     - 결과는 앱마다 phone_check / warns 에 남는다. 빈 화면만 ok 를 떨어뜨리고,
       버튼 무반응(low 3.0 미만 대비 포함)은 warns 로만 올린다(처음 켜는 검사라 소음 방지).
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

# ---- 261228-PHONE-QA1: 폰 눈확인 자동 보강 (빈 화면·버튼 눌림·다크모드 대비) ----
TAP_SETUP_JS = """() => {
  window.__qmTap = {muta: 0, url: location.href};
  try { if (window.__qmTapMO) window.__qmTapMO.disconnect(); } catch (e) {}
  window.__qmTapMO = new MutationObserver(ms => { window.__qmTap.muta += ms.length; });
  if (document.body) window.__qmTapMO.observe(document.body, {childList: true, subtree: true, attributes: true, characterData: true});
  return true;
}"""
TAP_STATS_JS = """() => ({
  muta: (window.__qmTap && window.__qmTap.muta) || 0,
  url_changed: !!window.__qmTap && location.href !== window.__qmTap.url
})"""
DARK_CONTRAST_JS = """() => {
  function rgb(s) {
    const m = String(s || '').match(/rgba?\\(([^)]+)\\)/);
    if (!m) return null;
    const p = m[1].split(',').map(x => parseFloat(x.trim()));
    return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1};
  }
  function lum(c) {
    const f = v => { v = v / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  }
  function bgOf(el) {
    let n = el;
    while (n && n.nodeType === 1) {
      const c = rgb(getComputedStyle(n).backgroundColor);
      if (c && c.a >= 0.9) return c;
      n = n.parentElement;
    }
    return {r: 0, g: 0, b: 0, a: 1};
  }
  const els = Array.from(document.querySelectorAll('p, span, h1, h2, h3, li, button, a, label, td, th'))
    .filter(e => (e.innerText || '').trim().length >= 2 && e.children.length <= 2 &&
                 (() => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4; })())
    .slice(0, 120);
  let mn = 99, worst = '', n = 0;
  for (const e of els) {
    const cs = getComputedStyle(e);
    if (parseFloat(cs.opacity) < 0.5) continue;
    const fg = rgb(cs.color); if (!fg) continue;
    const bg = bgOf(e);
    const L1 = lum(fg), L2 = lum(bg);
    const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    n++;
    if (ratio < mn) { mn = ratio; worst = (e.innerText || '').trim().slice(0, 30); }
  }
  return {sampled: n, min_ratio: n ? Math.round(mn * 100) / 100 : null, worst: worst};
}"""
# 누르면 안 되는 말이 든 버튼은 건너뛴다(야간 자동 검사가 상태를 바꾸지 않게)
TAP_SKIP_WORDS = ("삭제", "초기화", "로그아웃", "결제", "전송", "저장", "해지", "탈퇴", "구매", "주문", "보내기")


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


def phone_checks(page):
    """261228-PHONE-QA1: 빈 화면 · 버튼 눌림 반응 · 다크모드 글자 대비."""
    out = {"blank": None, "tap_ok": None, "tap_buttons": 0, "dark_min_contrast": None, "dark_worst": ""}
    try:
        info = page.evaluate("() => ({chars: (document.body ? document.body.innerText : '').trim().length, h: (document.body ? document.body.scrollHeight : 0)})")
        out["blank"] = bool(int(info.get("chars") or 0) < 30)
        out["blank_chars"] = int(info.get("chars") or 0)
        # 버튼 눌림: 위험한 말이 없는 보이는 버튼 하나를 톡 눌러 DOM 변화·이동이 있는지 본다
        try:
            btns = page.locator("button:visible, [role=button]:visible")
            n = btns.count()
            out["tap_buttons"] = int(n)
            picked = None
            for i in range(min(n, 8)):
                try:
                    tx = (btns.nth(i).inner_text(timeout=400) or "").strip()
                except Exception:
                    tx = ""
                if any(w in tx for w in TAP_SKIP_WORDS):
                    continue
                picked = btns.nth(i)
                out["tap_label"] = tx[:30]
                break
            if picked is not None:
                page.evaluate(TAP_SETUP_JS)
                try:
                    picked.scroll_into_view_if_needed(timeout=1200)
                except Exception:
                    pass
                done_tap = False
                for how in ("tap", "click", "js"):
                    try:
                        if how == "tap":
                            picked.tap(timeout=2000)
                        elif how == "click":
                            picked.click(timeout=2000, force=True)
                        else:
                            picked.evaluate("el => el.click()")
                        done_tap = True
                        out["tap_how"] = how
                        break
                    except Exception:
                        continue
                out["tap_pressed"] = done_tap
                page.wait_for_timeout(450)
                st = page.evaluate(TAP_STATS_JS)
                out["tap_ok"] = bool(int(st.get("muta") or 0) > 0 or st.get("url_changed"))
                out["tap_muta"] = int(st.get("muta") or 0)
        except Exception as e:
            out["tap_error"] = str(e)[:120]
        # 다크모드 대비
        try:
            page.emulate_media(color_scheme="dark")
            page.wait_for_timeout(350)
            dc = page.evaluate(DARK_CONTRAST_JS)
            out["dark_min_contrast"] = dc.get("min_ratio")
            out["dark_worst"] = (dc.get("worst") or "")[:30]
            out["dark_sampled"] = dc.get("sampled")
            page.emulate_media(color_scheme="light")
        except Exception as e:
            out["dark_error"] = str(e)[:120]
    except Exception as e:
        out["error"] = str(e)[:200]
    return out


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
        pc = phone_checks(page)
    except Exception as e:
        ctx.close()
        return {"status": 0, "error_count": 1, "overflow_px": 0, "body_text_chars": 0, "fatal": str(e)[:200], "ok": False}
    ctx.close()
    overflow = max(0, int(info["sw"]) - int(info["cw"]))
    ok = (status == 200 and not errs and overflow <= 2 and int(info["bt"]) > 0 and not pc.get("blank"))
    warns = []
    if pc.get("tap_ok") is False:
        warns.append("tap_no_response")
    mc = pc.get("dark_min_contrast")
    if isinstance(mc, (int, float)) and mc < 4.5:
        warns.append("dark_contrast_low:%.2f" % mc)
    return {"status": status, "error_count": len(errs), "failed_request_count": len(failed),
            "overflow_px": overflow, "body_text_chars": int(info["bt"]), "errors": errs[:3],
            "phone_check": pc, "warns": warns, "ok": ok}


def run():
    if os.getenv("NIGHTLY_6APP_QA", "1") == "0":
        return {"ok": True, "skipped": "NIGHTLY_6APP_QA=0"}
    apps = {}
    for key, path, name in APPS:
        code, ms = http_check(path)
        apps[key] = {"name": name, "path": path, "http": code, "ms": ms, "ok": code == 200}
    try:
        from playwright.sync_api import sync_playwright
        try:  # 261228-Q4: 크롬 직렬 가드(롤백 UI_CHROME_SERIAL_GUARD=0) — 다른 경로에서 불러도 찾게
            from chrome_serial_guard import chrome_slot
        except Exception:
            sys.path.insert(0, str(Path.home() / ".hermes" / "scripts"))
            from chrome_serial_guard import chrome_slot
        with chrome_slot("nightly_6app_qa"), sync_playwright() as p:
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
    warn_apps = {k: v.get("warns") for k, v in apps.items() if v.get("warns")}
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "ts_epoch": int(time.time()),
           "passed": len(apps) - len(fails), "total": len(apps), "fails": fails,
           "warns": warn_apps, "ok": not fails, "apps": apps}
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
    # 앱별 폰 눈확인 목록은 QA 결과를 기록한 뒤 같은 회차에 갱신한다.
    try:
        import subprocess
        lp = HOME / ".hermes" / "scripts" / "phone_eye_check_list.py"
        if lp.exists():
            lr = subprocess.run([sys.executable, str(lp), "--write"], capture_output=True,
                                text=True, timeout=20)
            rec["phone_list_updated"] = (lr.returncode == 0 and "written:" in (lr.stdout or ""))
            if lr.returncode != 0:
                rec["phone_list_error"] = (lr.stderr or lr.stdout or "")[-300:]
            try:
                tmp2 = OUT.with_suffix(".tmp")
                tmp2.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
                os.replace(tmp2, OUT)
            except Exception:
                pass
    except Exception as e:
        rec["phone_list_updated"] = False
        rec["phone_list_error"] = str(e)[:200]
    return rec


def main():
    r = run()
    print(json.dumps({k: r.get(k) for k in ("ok", "passed", "total", "fails", "skipped")}, ensure_ascii=False))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
