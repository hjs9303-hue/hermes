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


# ---- 270101-APPQA1: CSS 겹침 증가 차단 (!important 기준선) ----
# 실측 기준선(2027-01-01, 주석 포함 원문 셈): 교번 4210 · 공부 5 · 업무 29. 늘면 실패로 올려 새 층 얹기를 막는다.
# 기준선을 올리려면 이 표를 의식적으로 고쳐야 한다(롤백: CSS_IMPORTANT_GUARD=0).
_DASH = HOME / ".hermes" / "services" / "runtime" / "dashboard"
CSS_IMPORTANT_BASELINE = {
    "shift": (["shift-app/assets/shared-head.css", "shift-app/assets/shared-ui.css",
               "shift-app/assets/shift-styles.css", "shift-app/assets/design_systems_5.css",
               "shift-app/assets/shift_mono_v2.css", "static/shared/ui_kit_5/ui_kit_5.css",
               "static/shared/ui_kit_5/design_combo.css", "static/shared/primo-v4/unified_theme.css",
               "static/shared/primo-v4/primo_v4_sheet.css", "static/shared/primo-v4/primo_v4_bridge.css",
               "shift-app/assets/sgu-261230.css"], "shift.html", 4210),
    "study": (["static/shared/design_ss_b2_study60/css/study_b2_tokens.css", "study-v2/tokens/b2-bridge.css",
               "study-v2/layout/shell.css", "study-v2/components/core.css", "study-v2/layout/responsive.css",
               "study-v2/components/b2.css", "study-v2/components/concepts.css",
               "static/shared/ui_kit_5/ui_kit_5.css"], "study-v2/index.html", 5),
    "work": ([], "work-app/index.html", 29),
    # 270101-APPQA1 대시보드·투자 갈래: 번들 완전중복 규칙 24개 제거 뒤 실측 기준선(2151·946)
    "dashboard": (["static/css/ux_home_bundle_a63ba22d66.css", "static/shared/ui_kit_5/ui_kit_5.css",
                   "static/shared/ui_kit_5/design_combo.css"]
                  + ["static/shared/index-app-%02d.css" % i for i in range(1, 12)], "index.html", 2151),
    "invest": (["shared_tokens.css", "shared/modules/apps/invest_base.css", "static/shared/app-shell.css",
                "static/css/dashboard-mobile.css", "static/shared/design-theme.css",
                "static/shared/common_design_v2.css", "static/css/hermes-paper-ui.css",
                "static/shared/invest_editorial_v2.css", "shared/multi-style-tokens.css",
                "shared/paper-tokens.css", "static/shared/ui_scale_80.css",
                "static/shared/design_systems_5.css", "static/shared/trio_mono_v2.css",
                "static/shared/invest_masters.css", "static/shared/invest_slim2_261225.css",
                "shared/modules/signature_parts.css", "static/shared/ui_kit_5/ui_kit_5.css",
                "static/shared/inv_precalc_108.css", "shared/modules/ui4_pref.css",
                "shared/modules/apps/invest_overrides.css"], "invest.html", 946),
}

def css_important_count(files, inline_html=None, base=None):
    """CSS 파일들 + HTML 인라인 <style> 안 !important 총수."""
    import re as _re
    base = base or _DASH
    n = 0
    for f in files:
        try:
            n += (base / f).read_text(encoding="utf-8", errors="ignore").count("!important")
        except Exception:
            pass
    if inline_html:
        try:
            html = (base / inline_html).read_text(encoding="utf-8", errors="ignore")
            n += sum(b.count("!important") for b in _re.findall(r"<style[^>]*>(.*?)</style>", html, _re.S))
        except Exception:
            pass
    return n

def css_important_guard():
    """{앱: (현재, 기준선)} 중 기준선 초과만 반환. 꺼져 있으면 빈 dict."""
    if os.getenv("CSS_IMPORTANT_GUARD", "1") == "0":
        return {}
    out = {}
    for app, (files, inline_html, baseline) in CSS_IMPORTANT_BASELINE.items():
        cur = css_important_count(files, inline_html)
        if cur > baseline:
            out[app] = (cur, baseline)
    return out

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


def _net_changed_only(errs, fail_reasons):
    """261230: 모든 오류가 일시 네트워크 변경(ERR_NETWORK_CHANGED)뿐이면 오탐 후보(재시도 1회용)."""
    return (bool(errs) and bool(fail_reasons)
            and all("ERR_NETWORK_CHANGED" in str(e) for e in errs)
            and all("ERR_NETWORK_CHANGED" in str(f) for f in fail_reasons))


def _netretry_enabled():
    """1초 롤백: NIGHTLY_6APP_NETRETRY_V1=0 → 재시도 안 함(기존 100% 그대로)."""
    return os.getenv("NIGHTLY_6APP_NETRETRY_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def browser_check(browser, key, path):
    errs, failed, failed_err = [], [], []
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                              is_mobile=True, has_touch=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errs.append(str(e)[:200]))
    page.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" and not any(s in m.text for s in IGNORE) else None)
    def _on_reqfail(r):
        failed.append(r.url[:160])
        try:
            failed_err.append(str(r.failure or ""))
        except Exception:
            failed_err.append("")
    page.on("requestfailed", _on_reqfail)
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
            "net_changed_only": _net_changed_only(errs, failed_err),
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
                    res = browser_check(br, key, path)
                    # 261230: ERR_NETWORK_CHANGED만 전부 나온 순간 오탐(도커 veth churn 등) → 1회만 재시도. 롤백 NIGHTLY_6APP_NETRETRY_V1=0
                    if res.get("net_changed_only") and _netretry_enabled():
                        time.sleep(1.0)
                        res2 = browser_check(br, key, path)
                        res2["transient_net_changed_retried"] = True
                        res2["first_try_error_count"] = res.get("error_count")
                        res = res2
                    apps[key].update(res)
                else:
                    apps[key]["ok"] = False
            br.close()
    except Exception as e:
        for k in apps:
            apps[k].setdefault("browser_error", str(e)[:200])
    fails = [k for k, v in apps.items() if not v.get("ok")]
    css_growth = css_important_guard()
    for _app, (_cur, _base) in css_growth.items():
        fails.append("css_important_growth:%s:%d>%d" % (_app, _cur, _base))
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


def primo_compile(preset, switches, *, touch, visible, slots, writable, colors):
    """Build a scoped candidate only. Evidence comes from the rendered page."""
    import re
    app = preset['app']
    theme = preset['id']
    if (set(switches) != {'data-'+k for k in ('app','theme','radius','font','density')}
            or app not in ('music','study','shift','invest','reading','home')
            or switches['data-app'] != app or switches['data-theme'] != theme
            or not re.fullmatch(app+r'\.[a-zA-Z0-9_-]+', theme)
            or switches['data-radius'] not in ('sharp','soft','round')
            or switches['data-font'] not in ('pretendard','noto_serif','mono')
            or switches['data-density'] not in ('compact','default','airy')):
        raise ValueError('switch')
    t = preset['tokens']
    def rgb(h):
        if not re.fullmatch('#[0-9a-fA-F]{6}', h):
            raise ValueError('color')
        return tuple(bytes.fromhex(h[1:]))
    def lum(h):
        parts = [n/255 for n in rgb(h)]
        return sum(w*(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                   for v,w in zip(parts, (.2126,.7152,.0722)))
    def ratio(a,b):
        x,y = sorted([lum(a),lum(b)])
        return (y+.05)/(x+.05)
    ink = t.get('accent_ink', max(('#FFFFFF','#000000'), key=lambda c:ratio(c,t['accent'])))
    if (any(ratio(t['text'], t[b]) < 7 or ratio(t['text_sub'], t[b]) < 4.5
            for b in ('bg','surface')) or ratio(ink,t['accent']) < 4.5):
        raise ValueError('contrast')
    if not visible.strip() or not touch or any(w < 44 or h < 44 for w,h in touch):
        raise ValueError('touch')
    palette = [rgb(c) for c in [*colors,t['text'],t['text_sub'],t['accent']]]
    if ((app == 'study' and (any(b > max(r,g)+30 for r,g,b in palette)
                             or re.search('교번|투자',visible)))
            or (app == 'music' and set(slots) & {'home-lp','home-eq'})
            or (app == 'shift' and re.search('개인|N100',visible,re.I))
            or (app == 'invest' and (writable or 'signal-neon' in slots
                or any((r>239 and max(g,b)<60) or (b>239 and max(r,g)<60)
                       for r,g,b in palette)))
            or (app == 'reading' and rgb(t['bg'])[0] <= rgb(t['bg'])[2])
            or (app == 'home' and (preset['mode'] != 'light' or lum(t['bg']) < .7))):
        raise ValueError('isolation')
    props = {k.replace('_','-'): t[k] for k in ('bg','surface','line','text','text_sub','accent')}
    props['on-accent'] = ink
    for color in props.values():
        rgb(color)
    return (f':root[data-app="{app}"][data-theme="{theme}"]' + '{' +
            ';'.join(f'--primo-{k}:{v}' for k,v in props.items()) + '}')


def primo_pack(html, before, after):
    """Only immutable public static bytes. No templating or HTML rewrites."""
    import gzip
    if not html or not before or before != after:
        raise ValueError('pixel drift')
    packed = gzip.compress(html, compresslevel=9, mtime=0)
    if gzip.decompress(packed) != html or len(packed) >= len(html):
        raise ValueError('no lossless gain')
    return packed


def primo_check(page, preset, switches, html):
    """Caller supplies a stable isolated staging page. No navigation or persistence."""
    def snap():
        page.evaluate('async () => { await document.fonts.ready }')
        return page.screenshot(full_page=True, animations='disabled')
    def evidence():
        return page.evaluate("""() => {
          const all = [...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length);
          const controls = all.filter(e=>e.matches('button,a[href],input,[role=button]'));
          return {visible:document.body.innerText, slots:all.map(e=>e.dataset.slot||''),
            touch:controls.map(e=>{const b=e.getBoundingClientRect();return [b.width,b.height]}),
            writable:controls.some(e=>e.matches('[data-write],button[type=submit]') ||
              /주문|매수|매도|저장/.test(e.innerText)),
            colors:[...new Set(all.filter(e=>e.innerText).map(e=>'#'+getComputedStyle(e).color
              .match(/[0-9]+/g).slice(0,3).map(x=>Number(x).toString(16).padStart(2,'0')).join('')))]};
        }""")
    try:
        if not page.evaluate('(s)=>Object.entries(s).every(([k,v])=>document.documentElement.getAttribute(k)===v)', switches):
            raise ValueError('inactive switches')
        before = snap()
        css = primo_compile(preset, switches, **evidence())
        node = page.add_style_tag(content=css)
        try:
            primo_compile(preset, switches, **evidence())
            after = snap()
            packed = primo_pack(html, before, after)
            return css, packed
        finally:
            node.evaluate('el => el.remove()')
    except (ValueError, KeyError, TypeError):
        if os.getenv('L5_PRIMO_GATE_ENFORCE') == '1':
            raise
        return 'WARN', None


def main():
    r = run()
    print(json.dumps({k: r.get(k) for k in ("ok", "passed", "total", "fails", "skipped")}, ensure_ascii=False))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
