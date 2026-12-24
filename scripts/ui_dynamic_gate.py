#!/usr/bin/env python3
"""실제 브라우저(Playwright) 동적 UI 불변식 검사기 + 외부 Funnel 접속 검사 + 0건 의심 카나리아 + 복리 학습기."""
from __future__ import annotations
import fcntl
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

_REAL_USER_SITE = Path(f"/home/fred9303/.local/lib/python3.{sys.version_info.minor}/site-packages")
if _REAL_USER_SITE.exists() and str(_REAL_USER_SITE) not in sys.path:
    sys.path.append(str(_REAL_USER_SITE))
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and Path("/home/fred9303/.cache/ms-playwright").exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"

from playwright.sync_api import sync_playwright

FORBIDDEN_DEBUG = [".py", "부분 수정 적용됨", "다크 테마 보호", "실측 검증됨"]
PRIV_WORDS = ["N100", "NAS", "부전역", "7급 10호봉", "이지우"]
WEIRD_SCREEN_WORDS = ["Bad Gateway", "502 ", "504 ", "404 Not Found", "Cannot GET", "Internal Server Error", "Application error"]
PUBLIC_ROUTES = {"/music", "/shift", "/study", "/watch"}
EXT_BASE = "https://musewave.tail62e386.ts.net:8443"
LEARNING_LOG = Path("/home/fred9303/.hermes/state/ui_audit_learnings.jsonl")
LOCK_FILE = Path.home() / ".hermes/state/.ui_gate_chromium.lock"
PASS_CACHE_FILE = Path.home() / ".hermes/state/ui_gate_pass_cache.json"
PASS_CACHE_TTL = 60
DASHBOARD_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard")

UI_GATE_FAST_V1 = os.environ.get("UI_GATE_FAST_V1", "1") != "0"
UI_PROBE20_V1 = os.environ.get("UI_PROBE20_V1", "1") != "0"

DESTRUCTIVE_BTN_RE = re.compile(r"(삭제|초기화|로그아웃|탈퇴|리셋|delete|reset|logout|remove)", re.I)
IGNORED_API_RE = re.compile(r"(favicon\.|apple-touch-icon|google-analytics|googletagmanager|gtag/js|sentry\.io|clarity\.ms)", re.I)
# 261224 GATEFIX: 숨김 누수(모달·시트가 닫히지 않고 화면에 남음) + 명도대비 2.2 미만 결함을
#   실제 검사에 연결한다(예전에는 훅 상수만 있고 evaluate 에 쓰이지 않았다).
LEAKED_SHEET_SELECTOR = ".modal,.sheet,.drawer,[role=dialog],#study-settings-sheet"
LEAKED_SHEETS_JS = """(sel) => {
    const out = [];
    for (const el of document.querySelectorAll(sel)) {
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) continue;
        const r = el.getBoundingClientRect();
        if (r.width >= 40 && r.height >= 40) out.push(((el.id || el.className || el.tagName) + '').trim().slice(0, 32));
    }
    return out.slice(0, 5);
}"""

JS_CHECK = """async (args) => {
    const dbg = args[0], priv = args[1], checkPriv = args[2], weird = args[3], probe20 = !!args[4];
    const t0 = performance.now();
    const bodyTxt = (document.body.innerText || '').trim();
    const foundDbg = dbg.filter(w => bodyTxt.includes(w));
    const foundPriv = checkPriv ? priv.filter(w => bodyTxt.includes(w)) : [];
    const foundWeird = weird.filter(w => bodyTxt.includes(w));
    const blankScreen = bodyTxt.length < 30;
    const htmlSt = getComputedStyle(document.documentElement);
    const bodySt = getComputedStyle(document.body);
    const hScroll = document.documentElement.scrollWidth > window.innerWidth + 2;
    const scrollLockedCss = (htmlSt.overflowY === 'hidden' || bodySt.overflowY === 'hidden');

    let winScrollOk = false;
    if (document.documentElement.scrollHeight > window.innerHeight + 5) {
        const before = window.scrollY;
        /* 261223-UI-003: html{scroll-behavior:smooth} 때문에 window.scrollTo 직후 scrollY 가 0 이라 스크롤 가능을 못 잡았다 */
        window.scrollTo({top: 120, left: 0, behavior: 'instant'});
        const after = window.scrollY;
        window.scrollTo({top: before, left: 0, behavior: 'instant'});
        winScrollOk = after > before;
    }
    let innerScrollOk = false;
    if (!winScrollOk) {
        const containers = [...document.querySelectorAll('main, .main, #main, .content, #content, #app, .app, [data-scroll-container], div, section')];
        for (const el of containers) {
            const st = getComputedStyle(el);
            if ((st.overflowY === 'auto' || st.overflowY === 'scroll') && el.clientHeight > 120 && el.scrollHeight > el.clientHeight + 5) {
                const before = el.scrollTop;
                el.scrollTop = before + 120;
                const after = el.scrollTop;
                el.scrollTop = before;
                if (after > before) { innerScrollOk = true; break; }
            }
        }
    }
    const needsScroll = document.documentElement.scrollHeight > window.innerHeight + 5;
    const canVScroll = (winScrollOk || innerScrollOk) ? true : (!needsScroll && !scrollLockedCss);

    const btns = [...document.querySelectorAll('button, [role="button"], [role="tab"], .tab-btn, a.nav-link')].filter(el => {
        const r = el.getBoundingClientRect();
        return r.width > 5 && r.height > 5 && getComputedStyle(el).display !== 'none' && getComputedStyle(el).visibility !== 'hidden';
    });
    let coveredBtns = [];
    for (const b of btns.slice(0, 35)) {
        const r = b.getBoundingClientRect();
        if (r.top >= 0 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= window.innerWidth) {
            const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
            if (topEl && topEl !== b && !b.contains(topEl) && !topEl.contains(b)) {
                coveredBtns.push({
                    btn: (b.innerText || b.id || b.className || 'btn').trim().slice(0, 24),
                    by: (topEl.id || topEl.className || topEl.tagName || 'overlay').toString().trim().slice(0, 32)
                });
            }
        }
    }
    let muts = 0, shifts = 0, cls = 0;
    const obs = new MutationObserver(l => { muts += l.length; });
    obs.observe(document.body, {childList:true, subtree:true, characterData:true});
    try {
        new PerformanceObserver(l => {
            for (const e of l.getEntries()) if (!e.hadRecentInput) { shifts++; cls += e.value; }
        }).observe({type:'layout-shift', buffered:true});
    } catch(e) {}
    await new Promise(r => setTimeout(r, 1000));
    obs.disconnect();
    const brokenImgs = [...document.querySelectorAll('img')].filter(i => !i.complete || i.naturalWidth === 0).length;
    const textWalls = [...document.querySelectorAll('p, div, li, article, section')].filter(el => {
        if (el.closest('[data-prose-allowed], code, pre')) return false;
        if (el.children.length > 3) return false;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        if (r.width < 100 || r.height < 20) return false;
        const t = (el.innerText || '').trim();
        return t.length >= 220 && !t.includes('\\n\\n');
    }).map(el => (el.innerText || '').trim().slice(0, 36)).slice(0, 6);
    const smallFonts = [...document.querySelectorAll('p, span, button, div')].filter(el => {
        const st = getComputedStyle(el);
        return el.innerText && el.innerText.trim().length > 2 && parseFloat(st.fontSize) < 11;
    }).length;

    let badLiterals = [];
    let smallTouchTargets = 0, lowContrastCount = 0, lowContrastSevere = 0, fixedOverlaps = 0, domBloatUnlazy = false, mediaErrors = 0;
    const domNodes = document.querySelectorAll('*').length;

    if (probe20) {
        // #19 bad_data_literal
        const badRe = /\\b(NaN|undefined|Invalid Date)\\b|\\[object Object\\]/;
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        let tn;
        while ((tn = walker.nextNode())) {
            const pe = tn.parentElement;
            if (!pe || pe.closest('script, style, noscript, code, pre, [data-prose-allowed]')) continue;
            const st = getComputedStyle(pe);
            if (st.display === 'none' || st.visibility === 'hidden') continue;
            const val = (tn.nodeValue || '').trim();
            if (val && badRe.test(val)) {
                const m = val.match(badRe);
                badLiterals.push(m ? m[0] : val.slice(0, 24));
                if (badLiterals.length >= 5) break;
            }
        }

        // #14 touch_target_small (<44x44px)
        for (const el of btns) {
            const r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0 && (r.width < 43.5 || r.height < 43.5)) {
                smallTouchTargets++;
            }
        }

        // #15 wcag_contrast_low
        const parseRgb = (c) => {
            const m = (c || '').match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
            if (!m) return null;
            return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10), m[4] === undefined ? 1 : parseFloat(m[4])];
        };
        const lum = (rgb) => {
            const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
            return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
        };
        const getBg = (el) => {
            let cur = el;
            while (cur && cur.nodeType === 1) {
                const p = parseRgb(getComputedStyle(cur).backgroundColor);
                if (p && p[3] > 0.1) return p;
                cur = cur.parentElement;
            }
            return [255, 255, 255, 1];
        };
        const textEls = [...document.querySelectorAll('p, span, button, h1, h2, h3, a, label')].slice(0, 40);
        for (const el of textEls) {
            const st = getComputedStyle(el);
            if (st.display === 'none' || st.visibility === 'hidden') continue;
            if (!el.innerText || el.innerText.trim().length < 2) continue;
            const fg = parseRgb(st.color);
            if (!fg) continue;
            const bg = getBg(el);
            const l1 = lum(fg), l2 = lum(bg);
            const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
            const fs = parseFloat(st.fontSize) || 14;
            const fw = parseInt(st.fontWeight, 10) || 400;
            const threshold = (fs >= 24 || (fs >= 18.66 && fw >= 700)) ? 3.0 : 4.5;
            if (ratio < threshold) lowContrastCount++;
            if (ratio < 2.2) lowContrastSevere++;  // 261224: 대비 결함(심각)
        }

        // #16 fixed_bar_overlap
        const fixedBars = [...document.querySelectorAll('*')].filter(el => {
            const st = getComputedStyle(el);
            if (st.position !== 'fixed' && st.position !== 'sticky') return false;
            if (st.display === 'none' || st.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.height >= 24 && r.width >= 150;
        });
        if (fixedBars.length > 0) {
            for (const b of btns.slice(0, 25)) {
                const r = b.getBoundingClientRect();
                if (r.top < 0 || r.bottom > window.innerHeight) continue;
                const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
                if (topEl && topEl !== b && !b.contains(topEl) && !topEl.contains(b)) {
                    if (fixedBars.some(fb => fb === topEl || fb.contains(topEl))) {
                        fixedOverlaps++;
                    }
                }
            }
        }

        // #18 dom_bloat_unlazy
        domBloatUnlazy = domNodes > 1200 && document.querySelectorAll('[loading="lazy"], [data-virtualized]').length === 0;

        // #20 media_audio_error
        mediaErrors = [...document.querySelectorAll('audio, video')].filter(
            m => m.error !== null || (m.networkState === 3 && !!m.currentSrc)
        ).length;
    }

    return {
        foundDbg, foundPriv, foundWeird, blankScreen, scrollLockedCss, innerScrollOk, hScroll, canVScroll,
        coveredBtns: coveredBtns.slice(0, 8), muts2s: muts,
        cls: Math.round(cls * 10000) / 10000, shifts, brokenImgs, smallFonts, textWalls,
        badLiterals, smallTouchTargets, lowContrastCount, lowContrastSevere, fixedOverlaps, domBloatUnlazy, mediaErrors,
        domNodes,
        auditMs: Math.round(performance.now() - t0)
    };
}"""


def check_external(route: str) -> dict:
    url = f"{EXT_BASE}{route}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PickleAudit/1.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            body = r.read(4096).decode("utf-8", errors="replace")
            weird = [w for w in WEIRD_SCREEN_WORDS if w in body]
            return {"http": r.status, "ok": r.status == 200 and not weird and len(body) > 200, "weird": weird}
    except Exception as e:
        return {"http": 0, "ok": False, "err": str(e)[:60]}


def _capture_click_state(page, x: float, y: float) -> dict | None:
    try:
        return page.evaluate("""([cx, cy]) => {
            const el = document.elementFromPoint(cx, cy);
            const target = el ? (el.closest('button, [role="button"], [role="tab"], a, .tab-btn') || el) : null;
            const ctx = target ? (target.closest('[role], .btn, .tab, .card, li, nav, header') || target.parentElement) : null;
            const pick = (node) => node ? {
                pressed: node.getAttribute('aria-pressed') || '',
                selected: node.getAttribute('aria-selected') || '',
                expanded: node.getAttribute('aria-expanded') || '',
                checked: node.getAttribute('aria-checked') || '',
                cls: (node.className || '').toString(),
                txt: (node.innerText || '').trim().slice(0, 40)
            } : null;
            const media = [...document.querySelectorAll('audio, video')].map(
                m => `${m.paused}:${m.currentSrc}:${m.readyState}`
            ).join('|');
            return {
                bodyLen: (document.body.innerText || '').length,
                href: location.href,
                target: pick(target),
                ctx: pick(ctx),
                media,
                domCount: document.querySelectorAll('*').length
            };
        }""", [x, y])
    except Exception:
        return None


def test_clickable_buttons(page, probe20: bool = True) -> tuple[list[str], list[str]]:
    """주요 탭/버튼 최대 3개를 실제로 클릭해 예외 및 무반응(#11 dead_click_action) 검증."""
    click_errors: list[str] = []
    dead_clicks: list[str] = []
    try:
        candidates = page.evaluate("""() => {
            const sels = '[role="tab"], .tab-btn, [data-tab], nav button, .nav-link, button';
            const out = [];
            for (const el of document.querySelectorAll(sels)) {
                const st = getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden' || el.disabled) continue;
                if (el.classList.contains('active') || el.classList.contains('selected') || el.getAttribute('aria-selected') === 'true' || el.getAttribute('aria-current') === 'page') continue;
                const r = el.getBoundingClientRect();
                if (r.width < 8 || r.height < 8 || r.top < 0 || r.bottom > window.innerHeight || r.left < 0 || r.right > window.innerWidth) continue;
                const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
                if (topEl && topEl !== el && !el.contains(topEl) && !topEl.contains(el)) continue;
                const label = (el.innerText || el.getAttribute('aria-label') || el.id || 'btn').trim().slice(0, 24);
                out.push({label, x: r.left + r.width/2, y: r.top + r.height/2});
                if (out.length >= 6) break;
            }
            return out;
        }""")
    except Exception as e:
        return [f"후보수집실패:{str(e)[:60]}"], []

    clicked = 0
    for item in candidates:
        label = item.get("label", "")
        if DESTRUCTIVE_BTN_RE.search(label):
            continue
        before = _capture_click_state(page, item["x"], item["y"]) if probe20 else None
        try:
            page.mouse.click(item["x"], item["y"])
            page.wait_for_timeout(180)
            clicked += 1
        except Exception as e:
            click_errors.append(f"{label}:{str(e)[:60]}")
            if clicked >= 3:
                break
            continue

        if probe20 and before is not None:
            after = _capture_click_state(page, item["x"], item["y"])
            if after is not None and before == after:
                dead_clicks.append(label)

        if clicked >= 3:
            break
    return click_errors, dead_clicks


def test_modal_close(page) -> list[str]:
    """#12 modal_close_stuck: 닫기/건너뛰기 클릭 후 300ms 내 visible 유지 시 FAIL."""
    try:
        target = page.evaluate("""() => {
            const modalSels = '[role="dialog"], [aria-modal="true"], .modal, .overlay, [class*="modal"], [class*="onboard"], [id*="modal" i], [id*="onboard" i]';
            const closeRe = /(닫기|건너뛰기|close|skip|dismiss|확인|취소|×|✕)/i;
            for (const m of document.querySelectorAll(modalSels)) {
                const mst = getComputedStyle(m);
                const mr = m.getBoundingClientRect();
                if (mst.display === 'none' || mst.visibility === 'hidden' || mst.opacity === '0' || mr.width < 40 || mr.height < 40) continue;
                for (const b of m.querySelectorAll('button, [role="button"], a')) {
                    const bst = getComputedStyle(b);
                    const br = b.getBoundingClientRect();
                    if (bst.display === 'none' || bst.visibility === 'hidden' || br.width < 8 || br.height < 8) continue;
                    const label = (b.innerText || b.getAttribute('aria-label') || b.id || '').trim();
                    if (closeRe.test(label)) {
                        m.setAttribute('data-hp-modal-probe', '1');
                        return {label: label.slice(0, 24), x: br.left + br.width/2, y: br.top + br.height/2};
                    }
                }
            }
            return null;
        }""")
        if not target:
            return []
        page.mouse.click(target["x"], target["y"])
        page.wait_for_timeout(300)
        still_visible = page.evaluate("""() => {
            const m = document.querySelector('[data-hp-modal-probe="1"]');
            if (!m) return false;
            m.removeAttribute('data-hp-modal-probe');
            const st = getComputedStyle(m);
            const r = m.getBoundingClientRect();
            return st.display !== 'none' && st.visibility !== 'hidden' && st.opacity !== '0' && r.width > 40 && r.height > 40;
        }""")
        return [target["label"]] if still_visible else []
    except Exception:
        return []


def test_theme_switch(page) -> list[str]:
    """#13 theme_switch_noop: 테마 토글 전후 body 배경 RGB 변화 0 시 FAIL (모달/선택기 열림 제외)."""
    try:
        info = page.evaluate("""() => {
            const themeRe = /(다크|라이트|테마|theme|dark|light|◐|🌙|☀)/i;
            const pickerRe = /(고르기|선택|설정|메뉴|picker|menu)/i;
            for (const b of document.querySelectorAll('button, [role="button"], input[type="checkbox"]')) {
                const st = getComputedStyle(b);
                const r = b.getBoundingClientRect();
                if (st.display === 'none' || st.visibility === 'hidden' || r.width < 8 || r.height < 8) continue;
                if (r.top < 0 || r.bottom > window.innerHeight || r.left < 0 || r.right > window.innerWidth) continue;
                const txt = (b.innerText || b.getAttribute('aria-label') || b.title || b.id || b.className || '').toString().trim();
                if (themeRe.test(txt) && !pickerRe.test(txt)) {
                    const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
                    if (topEl && topEl !== b && !b.contains(topEl) && !topEl.contains(b)) continue;
                    return {
                        label: (b.innerText || b.getAttribute('aria-label') || b.id || 'theme').trim().slice(0, 20),
                        x: r.left + r.width/2,
                        y: r.top + r.height/2,
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                        htmlBg: getComputedStyle(document.documentElement).backgroundColor,
                        bodyLen: (document.body.innerText || '').length
                    };
                }
            }
            return null;
        }""")
        if not info:
            return []
        page.mouse.click(info["x"], info["y"])
        page.wait_for_timeout(150)
        after = page.evaluate("""() => ({
            bodyBg: getComputedStyle(document.body).backgroundColor,
            htmlBg: getComputedStyle(document.documentElement).backgroundColor,
            bodyLen: (document.body.innerText || '').length
        })""")
        # 원래 테마 복구 시도
        try:
            page.mouse.click(info["x"], info["y"])
            page.wait_for_timeout(80)
        except Exception:
            pass
        if after["bodyBg"] == info["bodyBg"] and after["htmlBg"] == info["htmlBg"] and after["bodyLen"] == info["bodyLen"]:
            return [info["label"]]
        return []
    except Exception:
        return []


def evaluate_issues_and_improvements(
    route: str,
    data: dict,
    js_errors: list[str],
    ext: dict,
    click_errors: list[str] | None = None,
    dead_clicks: list[str] | None = None,
    modal_stuck: list[str] | None = None,
    theme_noop: list[str] | None = None,
    api_errors: list[str] | None = None,
    leaked_sheets: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    issues, imps = [], []
    if not ext.get("ok"):
        issues.append(f"외부접속이상({ext.get('http')}:{ext.get('err') or ext.get('weird')})")
    if data.get("blankScreen"):
        issues.append("빈화면")
    if data.get("foundWeird"):
        issues.append(f"이상화면문구({','.join(data['foundWeird'])})")
    if data.get("foundDbg"):
        issues.append(f"디버그문구노출({','.join(data['foundDbg'])})")
    if data.get("foundPriv"):
        issues.append(f"공용앱개인정보노출({','.join(data['foundPriv'])})")
    if (data.get("scrollLockedCss") and not data.get("innerScrollOk")) or not data.get("canVScroll", True):
        issues.append("세로스크롤잠금")
    if data.get("hScroll"):
        issues.append("가로스크롤삐져나옴")
    if data.get("coveredBtns"):
        sample = data["coveredBtns"][0]
        issues.append(f"버튼가림({len(data['coveredBtns'])}개:{sample['btn']}<-{sample['by']})")
    if click_errors:
        issues.append(f"버튼클릭실패({len(click_errors)}건:{click_errors[0]})")
    if dead_clicks:
        issues.append(f"무반응버튼({len(dead_clicks)}건:{','.join(dead_clicks[:3])})")
    if modal_stuck:
        issues.append(f"모달닫기먹통({','.join(modal_stuck[:2])})")
    if theme_noop:
        issues.append(f"테마전환무반응({','.join(theme_noop[:2])})")
    if api_errors:
        issues.append(f"API오류({len(api_errors)}건:{api_errors[0]})")
    if leaked_sheets:
        issues.append(f"숨김시트누수({','.join(leaked_sheets[:3])})")
    if data.get("lowContrastSevere", 0) > 0:
        issues.append(f"대비결함(2.2미만 {data['lowContrastSevere']}곳)")
    if data.get("badLiterals"):
        issues.append(f"불량데이터노출({','.join(data['badLiterals'][:3])})")
    if data.get("muts2s", 0) > 10:
        issues.append(f"무조작깜빡임({data['muts2s']}회)")
    elif data.get("muts2s", 0) > 0:
        imps.append(f"경미한 DOM 변이({data['muts2s']}회) 더 줄여 완전 정적화 권장")
    if data.get("cls", 0) >= 0.05:
        issues.append(f"화면흔들림(CLS={data['cls']})")
    elif data.get("cls", 0) > 0:
        imps.append(f"미세 CLS({data['cls']}) 0.000 도전 권장")
    if data.get("brokenImgs", 0) > 0:
        issues.append(f"이미지엑박({data['brokenImgs']}장)")
    if js_errors:
        issues.append(f"JS에러({len(js_errors)}건:{js_errors[0][:80]})")
    if data.get("textWalls"):
        issues.append(f"줄글벽노출({len(data['textWalls'])}곳:{data['textWalls'][0][:20]}...)")

    # P2 잔여 5종 프로브 (초기 WARN -> 검증 후 FAIL 승격)
    if data.get("smallTouchTargets", 0) > 0:
        imps.append(f"[WARN #14 touch_target_small] 44px 미만 터치영역 {data['smallTouchTargets']}곳")
    if data.get("lowContrastCount", 0) > 0:
        imps.append(f"[WARN #15 wcag_contrast_low] 명도대비 미달 {data['lowContrastCount']}곳")
    if data.get("fixedOverlaps", 0) > 0:
        imps.append(f"[WARN #16 fixed_bar_overlap] 고정바 버튼겹침 {data['fixedOverlaps']}곳")
    if data.get("domBloatUnlazy"):
        imps.append(f"[WARN #18 dom_bloat_unlazy] DOM {data.get('domNodes', 0)}개 지연렌더 미적용")
    elif data.get("domNodes", 0) > 1200:
        imps.append(f"DOM 노드 {data['domNodes']}개 경량화(가상화/지연렌더) 권장")
    if data.get("mediaErrors", 0) > 0:
        imps.append(f"[WARN #20 media_audio_error] 미디어 오류 {data['mediaErrors']}건")

    if data.get("smallFonts", 0) > 5:
        imps.append(f"11px 미만 작은 글씨 {data['smallFonts']}곳 가독성 상향 권장")
    if not issues and not imps:
        imps.append("현재 무결 — 다음 복리 과제로 첫 화면 로딩·접근성/키보드 단축키 정밀 검사 권장")
    return issues, imps


def _attach_error_listeners(page, errs: list[str], api_errs: list[str] | None = None) -> None:
    page.on("pageerror", lambda e: errs.append(f"pageerror:{str(e)[:100]}"))
    page.on("console", lambda msg: errs.append(f"console.error:{msg.text[:100]}") if msg.type == "error" else None)
    if api_errs is not None:
        def _on_resp(resp):
            try:
                if resp.status >= 400 and not IGNORED_API_RE.search(resp.url):
                    rtype = resp.request.resource_type
                    if rtype in ("xhr", "fetch", "document") or "/api/" in resp.url or resp.status >= 500:
                        api_errs.append(f"{resp.status}:{resp.url[:70]}")
            except Exception:
                pass
        page.on("response", _on_resp)


def canary_self_test(browser) -> bool:
    """카나리아 Self-Test: NaN·반응없는 버튼·줄글벽·API오류·숨김시트누수·대비결함 포함 10종 이상 검출 시만 통과."""
    page = browser.new_page(viewport={"width": 390, "height": 844})
    errs: list[str] = []
    api_errs: list[str] = []
    _attach_error_listeners(page, errs, api_errs)
    prose_250 = "이 문장은 카나리아 테스트를 위한 250자 이상의 연속 줄글벽 샘플입니다. " * 7
    html = f"""<!doctype html><html style="overflow-y:hidden"><body style="height:1500px">
    <button id="b1" style="position:fixed;top:10px;left:10px;width:100px;height:40px">클릭</button>
    <div id="ov" style="position:fixed;inset:0;height:52px;z-index:999"></div>
    <button id="deadBtn" type="button" style="position:fixed;top:70px;left:10px;width:120px;height:44px">죽은버튼</button>
    <img src="/__nonexistent_canary__.png">
    <img src="/api/__canary_error__">
    <div style="margin-top:130px">부분 수정 적용됨 N100 Bad Gateway</div>
    <div id="nanBox">값: NaN</div>
    <div id="leakSheet" class="sheet" style="position:fixed;left:10px;top:200px;width:200px;height:120px;background:#fff;z-index:5">시트</div>
    <div style="background:#fff"><span id="lowC" style="color:#fcfcfc">저대비글자</span></div>
    <p style="width:320px">{prose_250}</p>
    <script>console.error("canary_console_err"); throw new Error("canary_page_err");</script>
    </body></html>"""
    # 261224 GATEFIX: set_content(about:blank) 페이지에서는 외부 자원 요청/응답 이벤트가
    #   발생하지 않아 API 오류를 잡지 못했다. 같은 출처의 가상 주소를 route 로 응답해
    #   실제 페이지처럼 로드하게 한다.
    canary_url = "http://127.0.0.1:8082/__ui_canary__.html"
    page.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
               if route.request.url == canary_url else route.continue_())
    try:
        page.goto(canary_url, wait_until="domcontentloaded", timeout=7000)
    except Exception:
        page.set_content(html)
    page.wait_for_timeout(500)
    d = page.evaluate(JS_CHECK, [FORBIDDEN_DEBUG, PRIV_WORDS, True, WEIRD_SCREEN_WORDS, True])
    leaked_sheets = page.evaluate(LEAKED_SHEETS_JS, LEAKED_SHEET_SELECTOR)
    click_errs, dead_clicks = test_clickable_buttons(page, probe20=True)
    iss, _ = evaluate_issues_and_improvements(
        "/music", d, errs, {"ok": False, "http": 502, "err": "canary"},
        click_errors=click_errs, dead_clicks=dead_clicks,
        api_errors=api_errs, leaked_sheets=leaked_sheets,
    )
    page.close()
    joined = " | ".join(iss)
    required = ["세로스크롤잠금", "버튼가림", "JS에러", "불량데이터노출", "무반응버튼", "줄글벽노출",
                "API오류", "숨김시트누수", "대비결함"]
    return len(iss) >= 10 and all(k in joined for k in required)


def _compute_scan_hash(routes: list[str]) -> str:
    h = hashlib.sha256()
    h.update(f"routes={','.join(routes)}|probe20={int(UI_PROBE20_V1)}".encode("utf-8"))
    self_path = Path(__file__).resolve()
    try:
        st = self_path.stat()
        h.update(f"self:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
    except OSError:
        pass
    if DASHBOARD_DIR.exists():
        for ext in ("*.html", "*.js", "*.css"):
            for fp in sorted(DASHBOARD_DIR.rglob(ext)):
                s = str(fp)
                if "/backups/" in s or ".bak" in s:
                    continue
                try:
                    st = fp.stat()
                    h.update(f"{s}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
                except OSError:
                    continue
    return h.hexdigest()


def _load_pass_cache(scan_hash: str) -> dict | None:
    if not PASS_CACHE_FILE.exists():
        return None
    try:
        cache = json.loads(PASS_CACHE_FILE.read_text(encoding="utf-8"))
        entry = cache.get(scan_hash)
        if not isinstance(entry, dict):
            return None
        if (time.time() - float(entry.get("cached_epoch", 0))) >= PASS_CACHE_TTL:
            return None
        res = entry.get("result")
        if not isinstance(res, dict) or not res.get("canary_ok"):
            return None
        total_issues = sum(len(v.get("issues", [])) for v in res.get("routes", {}).values())
        if total_issues != 0:
            return None
        cached_out = dict(res)
        cached_out["cached"] = True
        return cached_out
    except Exception:
        return None


def _save_pass_cache(scan_hash: str, out: dict) -> None:
    if not out.get("canary_ok"):
        return
    if sum(len(v.get("issues", [])) for v in out.get("routes", {}).values()) != 0:
        return
    try:
        PASS_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        cache = {}
        if PASS_CACHE_FILE.exists():
            try:
                raw = json.loads(PASS_CACHE_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    cache = {
                        k: v for k, v in raw.items()
                        if isinstance(v, dict) and (now - float(v.get("cached_epoch", 0))) < PASS_CACHE_TTL
                    }
            except Exception:
                cache = {}
        cache[scan_hash] = {"cached_epoch": now, "result": out}
        PASS_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def run_scan(routes: list[str], canary_only: bool = False) -> dict:
    scan_hash = None
    if not canary_only and UI_GATE_FAST_V1:
        scan_hash = _compute_scan_hash(routes)
        cached = _load_pass_cache(scan_hash)
        if cached is not None:
            return cached

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    results = {}
    with LOCK_FILE.open("w", encoding="utf-8") as lock_f:
        fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        with sync_playwright() as p:
            b = p.chromium.launch()
            canary_ok = canary_self_test(b)
            if not canary_only:
                for route in routes:
                    page = b.new_page(viewport={"width": 390, "height": 844})
                    errs: list[str] = []
                    api_errs: list[str] = []
                    _attach_error_listeners(page, errs, api_errs if UI_PROBE20_V1 else None)
                    ext = check_external(route)
                    try:
                        resp = page.goto(f"http://127.0.0.1:8082{route}", wait_until="domcontentloaded", timeout=7000)
                        page.wait_for_timeout(500)
                        data = page.evaluate(JS_CHECK, [FORBIDDEN_DEBUG, PRIV_WORDS, route in PUBLIC_ROUTES, WEIRD_SCREEN_WORDS, UI_PROBE20_V1])
                        modal_stuck = test_modal_close(page) if UI_PROBE20_V1 else []
                        leaked_sheets = page.evaluate(LEAKED_SHEETS_JS, LEAKED_SHEET_SELECTOR) if UI_PROBE20_V1 else []
                        click_errs, dead_clicks = test_clickable_buttons(page, probe20=UI_PROBE20_V1)
                        theme_noop = test_theme_switch(page) if UI_PROBE20_V1 else []
                        issues, imps = evaluate_issues_and_improvements(
                            route, data, errs, ext,
                            click_errors=click_errs,
                            dead_clicks=dead_clicks,
                            modal_stuck=modal_stuck,
                            theme_noop=theme_noop,
                            api_errors=api_errs,
                            leaked_sheets=leaked_sheets,
                        )
                        results[route] = {
                            "http": resp.status if resp else 0,
                            "ext_http": ext.get("http"),
                            "js_errors": errs[:5],
                            "issues": issues,
                            "improvements": imps,
                        }
                    except Exception as e:
                        results[route] = {"http": 0, "ext_http": ext.get("http"), "issues": [f"접속실패({str(e)[:60]})"], "improvements": []}
                    finally:
                        page.close()
            b.close()

    out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "canary_ok": canary_ok, "routes": results}
    if not canary_only:
        if UI_GATE_FAST_V1 and scan_hash:
            _save_pass_cache(scan_hash, out)
        try:
            LEARNING_LOG.parent.mkdir(parents=True, exist_ok=True)
            with LEARNING_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(out, ensure_ascii=False) + "\n")
        except Exception:
            pass
    return out


if __name__ == "__main__":
    canary_only = "--canary-only" in sys.argv
    routes = [a for a in sys.argv[1:] if not a.startswith("--")] or ["/", "/music", "/shift", "/study", "/invest", "/watch"]
    out = run_scan(routes, canary_only=canary_only)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    total_issues = sum(len(v["issues"]) for v in out["routes"].values())
    sys.exit(0 if (out["canary_ok"] and total_issues == 0) else 1)
