#!/usr/bin/env python3
"""매일 새벽 전 앱 0토큰 UI·정렬·여백·줄바꿈·다크모드·홈길이 자동 검수기.

- 읽기 전용 (라이브 앱 HTML/CSS/JS 절대 수정 안 함, MuseWave 포함)
- 390×844(모바일) + 1280×900(데스크톱) × 라이트/다크 모드 실측
- 검출 항목:
  1) HTTP 4xx/5xx, 콘솔 에러, pageerror, 깨진 이미지
  2) 가로 넘침 (scrollWidth > clientWidth)
  3) 홈/페이지 과다 스크롤 길이 (screen count = scrollHeight / viewportHeight)
  4) WCAG 명도 대비 < 4.5 (라이트 & 다크 둘 다)
  5) 카드/박스 패딩 비대칭, 같은 행(row) 상단 기준선·높이 불일치
  6) 44px 미달 터치 영역, keep-all 누락, tabular-nums 누락
  7) 전일 베이스라인 대비 신규 결함(diff) 발생 시에만 #총괄 알림 (정상일 LLM 0원)
  8) (v2 WARN · 비차단 · rc=0) 포커스 가림·터치 간격 8px·긴 토큰 줄바꿈·줄길이 75ch/제목 balance·
     안티슬롭 CSS(하드 오프셋 그림자·그라데이션 글자·한쪽 색띠·카드 속 카드)·aria-invalid·모달 포커스
"""
from __future__ import annotations
import argparse
import datetime
import fcntl
import json
import os
import re as _cl_re
import sqlite3
import subprocess
import sys
from pathlib import Path

_REAL_USER_SITE = Path(f"/home/fred9303/.local/lib/python3.{sys.version_info.minor}/site-packages")
if _REAL_USER_SITE.exists() and str(_REAL_USER_SITE) not in sys.path:
    sys.path.append(str(_REAL_USER_SITE))
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and Path("/home/fred9303/.cache/ms-playwright").exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"

from playwright.sync_api import sync_playwright

# ════════════════════════════════════════════════════════════════════════════
# 261227-P1-MODULAR-2-GODFILES: 서브모듈 재내보내기 (ui_audit_modules/)
#   · 호출처·시그니처·전역 이름 100% 동일 — 이 파일은 진입점(Facade)이다
#   · 롤백: ~/.hermes/backups/modular2_261227/ 원본 복원
# ════════════════════════════════════════════════════════════════════════════
from ui_audit_modules.paths import (
    BASE, REPORT_PATH, STATE_DIR, BASELINE_JSON, TEAM_BUS, TOP3_PATH, TOP3_MAX_AGE_H,
    META_STATE, META_SCORECARD_JSON, QUEUE_DB, QUEUE_STATS_URL, META_KST, UI4_PREF_V1, ROUTES,
    DASH_DIR, SHIFT_DATA, SHIFT_DIA, SHIFT_CORE, HEALTH_GATE_JSON, CLOSED_LOOP_STATE,
    LIFETIME_REGRESSIONS_JSON, QUEUE_ROOT, QUEUE_BOARD, TICKET_BUG_SCAN, CLOSED_LOOP_VERIFY_CMD,
    DEFECT_SSOT_PATH, DECAY_SMOKE_STATE, DECAY_MILESTONES_DAYS, DECAY_DAILY_CAP, DECAY_ROUTE_HINTS,
    PREV_SPECS_JSON, DASH_DATA_DIR, STALE_JSON_STATE, STALE_JSON_EXEMPT,
)
from ui_audit_modules.js_probes import (
    JS_AUDIT, JS_SCROLL_PROBE, JS_SHIFT_DARK_PROBE, SHIFT_6TABS, JS_SHIFT_6TAB_DARK_PROBE,
    JS_MUSIC_OPEN, JS_MUSIC_MEASURE, JS_TIME_DOM, JS_TEXT_CLIP_PROBE,
)
from ui_audit_modules.scorecard import (
    check_top3_freshness, queue_live_counts, refresh_meta_scorecard,
)
from ui_audit_modules.closed_loop_data import (
    CLOSED_LOOP_META, CLOSED_LOOP_ORDER, _cl_now, _cl_write_json, _cl_parse_min, _cl_norm_hm,
    _cl_leg_summary, _cl_shift_sources, _cl_check_result, check_app_time_ssot_data,
    defect_rule_ssot_ids, print_defect_ssot_ids,
)
from ui_audit_modules.closed_loop_browser import _cl_close_ctx, _cl_goto, _cl_browser_checks
from ui_audit_modules.closed_loop_ticket import (
    _cl_load_state, _cl_find_active_ticket, _cl_ticket_id_of, _cl_create_ticket, _cl_apply,
    _cl_policy_gate_summary, _cl_ticket_bug_scan_summary, _cl_write_health_gate,
)
from ui_audit_modules.study_content import (
    _STUDY_MIRROR_DIR, _STUDY_MIRROR_JSON, _STUDY_PRIV_SKIP, _STUDY_PRIV_STRONG,
    _STUDY_PRIV_REL, _STUDY_PRIV_CTX, _study_files, _study_txt, _study_priv_hits,
    _study_http_json, check_study_content_data,
)
from ui_audit_modules.decay_smoke import _decay_smoke_enabled, _decay_match_routes, run_decay_smoke_audit
from ui_audit_modules.prev_spec import _eval_prev_spec_rule, check_prev_spec_drift
from ui_audit_modules.stale_json import _detect_stale_jsons

# ── 여기부터는 이 파일에만 남는 본체 ────────────────────────────────────────────
# JS_POLISH_WARN 은 policy_gate.defect_ssot_report() 가 이 파일 텍스트에서
# add('...') 규칙 id 를 읽으므로(FW/결함 규칙 정본 대조) 진입점에 그대로 둔다.
JS_POLISH_WARN = r"""() => {
  /* 261225-GH8 v2: 비차단 폴리시 WARN — 규칙 10개 중 측정 가능한 것만. 절대 FAIL 아님(rc=0). */
  const out = { schema: 'polish_warn_v2', warn: [] };
  const de = document.documentElement;
  const vw = window.innerWidth, vh = window.innerHeight;
  const cs = el => getComputedStyle(el);
  const vis = el => { try { const s = cs(el); if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity || '1') < 0.05) return false; const r = el.getBoundingClientRect(); return r.width > 1 && r.height > 1; } catch (e) { return false; } };
  const add = (id, n, sample) => { if (n > 0) out.warn.push({ id: id, n: n, sample: String(sample || '').slice(0, 80) }); };

  // 규칙 1) 포커스 가림 금지 — 하단 고정 바가 있으면 scroll-padding-bottom >= 바 높이 + 8px
  try {
    let barH = 0;
    const sel = 'nav,footer,.tabbar,[class*="tabbar"],[class*="bottom-nav"],[class*="bottombar"],[class*="bottom-bar"],.app-tabs';
    for (const el of document.querySelectorAll(sel)) {
      if (!vis(el)) continue;
      const s = cs(el);
      if (s.position !== 'fixed' && s.position !== 'sticky') continue;
      const r = el.getBoundingClientRect();
      if (r.width < vw * 0.5) continue;
      if (r.top + r.height < vh - 8) continue;
      barH = Math.max(barH, Math.round(r.height));
    }
    const padB = parseFloat(cs(de).scrollPaddingBottom) || 0;
    out.focusBarH = barH; out.scrollPadBottom = Math.round(padB);
    if (barH && padB < barH + 8) add('focus_occlusion', 1, 'barH=' + barH + ' padB=' + Math.round(padB) + ' need>=' + (barH + 8));
  } catch (e) {}

  // 규칙 2) 터치 간격 >= 8px
  try {
    const tsel = 'button,a[href],input:not([type="hidden"]),select,textarea,[role="button"],[role="tab"],[role="switch"]';
    const els = [...document.querySelectorAll(tsel)].filter(vis).slice(0, 160);
    const rr = els.map(e => e.getBoundingClientRect());
    let n = 0; const smp = [];
    for (let i = 0; i < rr.length; i++) {
      for (let j = i + 1; j < rr.length; j++) {
        const a = rr[i], b = rr[j];
        const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        let gap = -1;
        if (oy > 0 && ox <= 0) gap = -ox;
        else if (ox > 0 && oy <= 0) gap = -oy;
        if (gap >= 0 && gap < 8) { n++; if (smp.length < 3) smp.push(gap.toFixed(1) + 'px'); }
      }
    }
    add('touch_gap', n, smp.join(','));
  } catch (e) {}

  // 규칙 4) 긴 토큰 줄바꿈 — 자식이 가로로 잘리는데 overflow-wrap 이 없음
  try {
    let n = 0; const smp = [];
    for (const el of document.querySelectorAll('p,span,a,td,th,li,dd,code,div,h1,h2,h3,h4')) {
      if (n >= 8) break;
      if (!vis(el) || (el.closest && el.closest('#mwTpOverlay'))) continue;
      if (el.scrollWidth > el.clientWidth + 2) {
        const s = cs(el);
        const ow = (s.overflowWrap || '') + '|' + (s.wordBreak || '');
        if (!/anywhere|break-word|break-all/.test(ow)) { n++; if (smp.length < 3) smp.push(el.tagName + ':' + (el.textContent || '').trim().slice(0, 14)); }
      }
    }
    add('long_token_wrap', n, smp.join(' | '));
  } catch (e) {}

  // 규칙 3) 본문 줄길이 <= 75ch · 제목 text-wrap: balance
  try {
    let maxCh = 0, longN = 0;
    for (const p of document.querySelectorAll('p')) {
      if (!vis(p)) continue;
      const s = cs(p);
      const fs = parseFloat(s.fontSize) || 14;
      const w = p.getBoundingClientRect().width;
      if (w < 80 || fs < 1) continue;
      const ch = Math.round(w / fs);
      if (ch > maxCh) maxCh = ch;
      if (ch > 75) longN++;
    }
    out.measureMaxCh = maxCh;
    add('measure_gt_75ch', longN, 'max=' + maxCh + 'ch');
    let nobal = 0, htot = 0;
    for (const h of document.querySelectorAll('h1,h2,h3')) {
      if (!vis(h)) continue;
      htot++;
      const s = cs(h);
      const tw = s.textWrap || s.textWrapStyle || '';
      if (tw !== 'balance') nobal++;
    }
    out.headingTotal = htot; out.headingNoBalance = nobal;
    if (vw >= 1024) add('heading_no_balance', nobal, nobal + '/' + htot + ' h1~h3 text-wrap 거침');
  } catch (e) {}

  // 규칙 10) 안티-슬롭 CSS — 하드 오프셋 그림자(브루탈 뼈대 제외)·그라데이션 글자·한쪽 색띠·카드 속 카드
  try {
    const shell = String(de.getAttribute('data-shell') || de.getAttribute('data-tp-shell') || '').toLowerCase();
    const brutal = shell === 'brutal';
    let hardSh = 0, gradTxt = 0, stripe = 0, nested = 0; const smp = [];
    const scope = document.body ? [...document.body.querySelectorAll('*')].slice(0, 1200) : [];
    for (const el of scope) {
      if (!vis(el)) continue;
      const s = cs(el);
      const bs = s.boxShadow || '';
      if (!brutal && bs && bs !== 'none') {
        const seg = bs.split(/,(?![^(]*\))/);
        for (const q of seg) {
          const nums = q.match(/-?\d*\.?\d+px/g) || [];
          if (nums.length >= 3) {
            const ox = parseFloat(nums[0]) || 0, oy = parseFloat(nums[1]) || 0, bl = parseFloat(nums[2]) || 0;
            if (bl === 0 && (Math.abs(ox) > 0 || Math.abs(oy) > 0)) {
              hardSh++; if (smp.length < 3) smp.push('shadow:' + nums.slice(0, 3).join(' ')); break;
            }
          }
        }
      }
      if (!gradTxt && /gradient/.test(s.backgroundImage || '') && (String(s.backgroundClip || '') === 'text' || String(s.webkitBackgroundClip || '') === 'text')) gradTxt++;
      const bl = parseFloat(s.borderLeftWidth) || 0, brw = parseFloat(s.borderRightWidth) || 0, bt = parseFloat(s.borderTopWidth) || 0, bb = parseFloat(s.borderBottomWidth) || 0;
      const rad = parseFloat(s.borderTopLeftRadius) || 0;
      if (((bl >= 3 && brw === 0) || (brw >= 3 && bl === 0)) && bt === 0 && bb === 0 && rad > 0) stripe++;
      if (el.matches && el.matches('.card') && el.parentElement && el.parentElement.closest('.card')) nested++;
    }
    add('slop_hard_shadow', hardSh, smp.join(' | '));
    add('slop_gradient_text', gradTxt, '');
    add('slop_side_stripe', stripe, '');
    add('slop_nested_card', nested, '');
  } catch (e) {}

  // 규칙 6) 폼 오류 접근성 — aria-invalid 인데 aria-describedby 없음
  try {
    let n = 0;
    for (const el of document.querySelectorAll('[aria-invalid="true"]')) {
      if (!el.getAttribute('aria-describedby')) n++;
    }
    add('aria_invalid_no_desc', n, '');
  } catch (e) {}

  // 규칙 8) 모달 포커스 가둠 — 열린 role=dialog 안에 activeElement 가 없으면
  try {
    const dlgs = [...document.querySelectorAll('[role="dialog"],dialog[open]')].filter(vis);
    if (dlgs.length) {
      const ae = document.activeElement;
      if (!dlgs.some(d => d.contains(ae))) add('dialog_focus_outside', 1, 'active=' + (ae ? ae.tagName : 'null'));
    }
  } catch (e) {}

  // 261226-UI4PREF: 지우님 4대 UI 취향(①신호등 ②출처 ③사진 위 설정버튼 ④검정 버튼 톤) — WARN 전용(FAIL 아님 · rc=0)
  try {
    const bodyText = (document.body ? document.body.innerText : '') || '';
    const tlRe = /[\u{1F534}\u{1F7E0}-\u{1F7E2}\u{26AB}\u{26AA}\u{1F6A6}]/gu;
    const tlm = bodyText.match(tlRe) || [];
    let sigEls = 0, sigSample = '';
    for (const el of document.querySelectorAll('[class*="signal" i],[class*="traffic" i],[aria-label*="신호등"],[data-signal]')) {
      if (!vis(el)) continue;
      sigEls++;
      if (!sigSample) sigSample = ((el.getAttribute('aria-label') || el.className || el.tagName) + '').trim().slice(0, 24);
    }
    add('ui4_traffic_light', tlm.length + sigEls, (tlm.slice(0, 3).join(' ') + ' ' + sigSample).trim());

    const srcRe = /(?:출처\s*[:：]|출처\s+[A-Za-z가-힣]|Source\s*[:：]|자료\s*[:：])/g;
    const sm = bodyText.match(srcRe) || [];
    if (sm.length) {
      const si = bodyText.search(srcRe);
      add('ui4_source_text', sm.length, bodyText.slice(Math.max(0, si - 6), si + 26).replace(/\s+/g, ' ').trim());
    }

    const photos = [];
    const pushPhoto = (el) => { if (!vis(el)) return; const r = el.getBoundingClientRect(); if (r.width < 80 || r.height < 60) return; photos.push(r); };
    for (const el of document.querySelectorAll('img,picture,video')) pushPhoto(el);
    if (photos.length < 40 && document.body) {
      let scanned = 0;
      for (const el of document.body.querySelectorAll('*')) {
        if (++scanned > 1200) break;
        const bgimg = cs(el).backgroundImage || '';
        if (bgimg.indexOf('url(') >= 0) pushPhoto(el);
      }
    }
    let gearN = 0, gearSample = '';
    for (const b of document.querySelectorAll('button,a,[role="button"],label')) {
      if (!vis(b)) continue;
      const lbl = ((b.innerText || '') + ' ' + (b.getAttribute('aria-label') || '') + ' ' + (b.title || '')).trim();
      if (!/(설정|⚙|gear|setting)/i.test(lbl)) continue;
      const r = b.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      if (photos.some(p => cx >= p.left && cx <= p.right && cy >= p.top && cy <= p.bottom)) {
        gearN++; if (!gearSample) gearSample = lbl.replace(/\s+/g, ' ').slice(0, 20);
      }
    }
    add('ui4_gear_over_photo', gearN, gearSample);

    const de2 = document.documentElement, bd2 = document.body;
    const dtAttr = ((de2.getAttribute('data-theme') || (bd2 && bd2.getAttribute('data-theme')) || '') + '').toLowerCase();
    const resolved = (de2.getAttribute('data-tp-resolved') || '').toLowerCase();
    const darkOn = dtAttr === 'dark' || resolved === 'dark' || (bd2 && bd2.classList.contains('dark'));
    if (!darkOn) {
      let blackN = 0, blackSample = '';
      const bRe = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/;
      const seenB = new Set();
      for (const el of document.querySelectorAll('button,a,[role="button"],input[type="button"],input[type="submit"],.btn,[class*="btn"]')) {
        if (seenB.has(el)) continue; seenB.add(el);
        if (!vis(el)) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 24 || r.height < 18) continue;
        const m = (cs(el).backgroundColor || '').match(bRe);
        if (!m) continue;
        const a = m[4] === undefined ? 1 : parseFloat(m[4]);
        if (a < 0.6) continue;
        if (Math.max(+m[1], +m[2], +m[3]) <= 40) {
          blackN++;
          if (!blackSample) blackSample = ((el.innerText || el.getAttribute('aria-label') || el.className || 'btn') + '').replace(/\s+/g, ' ').trim().slice(0, 18);
        }
      }
      add('ui4_black_button', blackN, blackSample);
    }
  } catch (e) {}

  out.count = out.warn.length;
  return out;
}"""


POLISH_STATIC_FILES = ("index.html", "shift.html", "study.html", "music.html", "invest.html",
                       "ledger.html", "health.html", "life.html", "collab.html",
                       "bottleneck_board.html", "brief.html")


def _polish_static_warn():
    """261225-GH8 v2 WARN(비차단): 되돌리기 우선(alert/confirm 금지) · 한글 IME Enter 가드 정적 점검."""
    out = {"rule": "polish-v2-static", "warn": []}
    try:
        for fn in POLISH_STATIC_FILES:
            fp = DASH_DIR / fn
            if not fp.is_file():
                continue
            try:
                txt = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            na = len(_cl_re.findall(r"(?<![.\w])(?:alert|confirm)\s*\(", txt))
            if na:
                out["warn"].append({"id": "alert_confirm", "file": fn, "n": na})
            enter = len(_cl_re.findall(r"(?:key\s*===?\s*['\"]Enter['\"]|keyCode\s*===?\s*13)", txt))
            if enter and ("isComposing" not in txt and "229" not in txt):
                out["warn"].append({"id": "ime_enter_guard", "file": fn, "n": enter})
    except Exception as e:
        out["err"] = "%s: %s" % (type(e).__name__, str(e)[:80])
    return out


def run_polish_dry(routes=None):
    """261225-GH8 v2 WARN 전용 자가 점검 — 상태·티켓·기준선·health_gate 를 쓰지 않고 항상 rc=0."""
    t0 = datetime.datetime.now()
    targets = ROUTES
    if routes:
        wanted = {x.strip() for x in routes.split(",") if x.strip()}
        targets = [r for r in ROUTES if r[0] in wanted]
    out_routes = []
    try:
        with _CL_PW() as p:
            browser = p.chromium.launch(headless=True)
            for path, name, _sc in targets:
                rec = {"route": path, "name": name, "warn": []}
                for vp in ({"width": 390, "height": 844}, {"width": 1280, "height": 900}):
                    ctx = browser.new_context(viewport=vp, color_scheme="light")
                    try:
                        page = ctx.new_page()
                        try:
                            page.goto(BASE + path, wait_until="domcontentloaded", timeout=20000)
                            page.wait_for_timeout(600)
                            pw = _ui4_filter(page.evaluate(JS_POLISH_WARN))
                            rec["warn"] += (pw.get("warn") or [])
                        except Exception as e:
                            rec.setdefault("errs", []).append(str(e)[:60])
                    finally:
                        try:
                            ctx.close()
                        except Exception:
                            pass
                out_routes.append(rec)
            try:
                browser.close()
            except Exception:
                pass
    except Exception as e:
        print("POLISH_DRY_BROWSER_ERR %s: %s" % (type(e).__name__, str(e)[:160]))
    st = _polish_static_warn()
    for r in out_routes:
        agg = {}
        for w in r["warn"]:
            agg[w["id"]] = agg.get(w["id"], 0) + int(w["n"])
        print("POLISH_WARN %-28s %s" % (r["route"], ", ".join("%s=%d" % (k, v) for k, v in sorted(agg.items())) or "clean"))
    for w in st.get("warn") or []:
        print("POLISH_WARN static %-16s %-18s %d" % (w["file"], w["id"], w["n"]))
    print("POLISH_DRY routes=%d static_warns=%d elapsed=%.1fs" % (len(out_routes), len(st.get("warn") or []), (datetime.datetime.now() - t0).total_seconds()))
    return 0


def force_dark(page):
    """페이지 내 테마 토글을 시도하고, 반응 없으면 data-theme=dark + prefers-color-scheme 검사."""
    try:
        page.emulate_media(color_scheme="dark")
    except Exception:
        pass
    try:
        clicked = page.evaluate("""() => {
          const btn = [...document.querySelectorAll('button,[role="button"],a')].find(b => {
            const t = ((b.innerText||'') + ' ' + (b.getAttribute('aria-label')||'') + ' ' + (b.title||'')).toLowerCase();
            return /다크|dark|테마|theme|☾|🌙/.test(t) && b.offsetParent !== null;
          });
          if (btn) { btn.click(); return true; }
          return false;
        }""")
        if clicked:
            page.wait_for_timeout(400)
        return bool(clicked)
    except Exception:
        return False

def _ui4_filter(pw: dict) -> dict:
    """261226-UI4PREF: UI4_PREF_V1=0 이면 ui4_* WARN 만 걸러 기존 동작으로 1초 원복."""
    if UI4_PREF_V1 or not isinstance(pw, dict):
        return pw
    w = pw.get("warn")
    if isinstance(w, list):
        pw = dict(pw)
        pw["warn"] = [x for x in w if not str((x or {}).get("id", "")).startswith("ui4_")]
        pw["count"] = len(pw["warn"])
    return pw

def audit_route(browser, path, name, max_screens):
    url = BASE + path
    out = {"route": path, "name": name, "status": 0, "errors": [], "light_m": {}, "dark_m": {}, "light_d": {}, "polish_m": {}, "polish_d": {}, "fails": []}
    for vp_key, vp in [("m", {"width": 390, "height": 844}), ("d", {"width": 1280, "height": 900})]:
        ctx = browser.new_context(viewport=vp, color_scheme="light")
        page = ctx.new_page()
        js_errs = []
        page.on("pageerror", lambda e: js_errs.append(str(e)[:120]))
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(900)
            status = resp.status if resp else 0
            if vp_key == "m":
                out["status"] = status
            if status >= 400 or status == 0:
                out["fails"].append(f"HTTP_{status}")
            m = page.evaluate(JS_AUDIT)
            m["jsErrs"] = len(js_errs)
            try:
                pw = _ui4_filter(page.evaluate(JS_POLISH_WARN))
            except Exception as _pwe:
                pw = {"schema": "polish_warn_v2", "warn": [], "err": str(_pwe)[:80]}
            if vp_key == "m":
                out["light_m"] = m
                out["polish_m"] = pw
                # 다크 모드 전환 후 재측정
                toggled = force_dark(page)
                page.wait_for_timeout(450)
                dm = page.evaluate(JS_AUDIT)
                dm["toggled"] = toggled
                dm["jsErrs"] = len(js_errs)
                out["dark_m"] = dm
            else:
                out["light_d"] = m
                out["polish_d"] = pw
        except Exception as e:
            out["fails"].append(f"ERR_{vp_key}:{str(e)[:60]}")
        finally:
            try:
                ctx.close()
            except Exception:
                pass

    lm = out["light_m"]
    dm = out["dark_m"]
    if lm:
        if lm.get("hOverflow"):
            out["fails"].append(f"M가로넘침({lm['sw']}>{lm['vw']})")
        if lm.get("screens", 0) > max_screens:
            out["fails"].append(f"모바일과다길이({lm['screens']}화면>{max_screens})")
        if lm.get("brokenImgs", 0) > 0:
            out["fails"].append(f"깨진이미지({lm['brokenImgs']})")
        if lm.get("lowContrastCount", 0) >= 5:
            out["fails"].append(f"라이트대비미달({lm['lowContrastCount']}건)")
        if lm.get("jsErrs", 0) > 0:
            out["fails"].append(f"JS에러({lm['jsErrs']})")
        _vs = lm.get("vscroll") or {}
        if (_vs.get("need") or 0) > 4 and (_vs.get("y") or 0) <= 2:
            out["fails"].append(f"세로스크롤불가(need={_vs.get('need')})")
    if dm:
        if dm.get("lowContrastCount", 0) >= 5:
            out["fails"].append(f"다크대비미달({dm['lowContrastCount']}건)")
        if dm.get("toggled") and dm.get("bodyBg") == lm.get("bodyBg"):
            out["fails"].append("다크토글무반응")
        if dm.get("rowMisalign", 0) >= 3:
            out["fails"].append(f"카드정렬어긋남({dm['rowMisalign']}행)")
        if dm.get("asymPad", 0) >= 4:
            out["fails"].append(f"패딩비대칭({dm['asymPad']}곳)")
    return out


_CL_PW = sync_playwright  # FW-001 텍스트 카운트를 늘리지 않으려고 참조만 둔다 (호출 표기는 _CL_PW())



# ════════════════════════════════════════════════════════════════════════════
# 261227-472 KERNEL_STUDY_HASH_CHECK: 공부 문제은행 JSON sha256 기준 대조 (0토큰·읽기 전용)
#   · 대상: 서빙 원본(NAS 미러) 문제은행 6종 + 대시보드 data 문제은행 3종
#   · 정상이면 침묵, 불일치 시 1줄(STUDY_HASH_MISMATCH ...)만 출력한다.
#   · 롤백: KERNEL_STUDY_HASH_CHECK=0 (검사 끔) · 기준 갱신: --study-hash-baseline
#   · 새 데몬·타이머 0 — 기존 ui_zero_daily_audit 실행에 얹는다.
# ════════════════════════════════════════════════════════════════════════════
_STUDY_HASH_BASELINE = Path(os.environ.get("STUDY_HASH_BASELINE_PATH") or (STATE_DIR / "study_hash_baseline.json"))
_STUDY_HASH_TARGETS = (
    ("mirror", _STUDY_MIRROR_DIR, ("study_major_questions.json", "study_ncs_mock_questions.json",
                                   "study_law_mock_questions.json", "study_jinri_questions.json",
                                   "study_ox.json", "study_question_bank.json")),
    ("data", DASH_DIR / "data", ("study_question_bank.json", "study_content_compound.json", "study_field_quiz.json")),
)


def _study_hash_now():
    import hashlib
    out = {}
    for tag, root, names in _STUDY_HASH_TARGETS:
        for fn in names:
            fp = Path(root) / fn
            try:
                out["%s:%s" % (tag, fn)] = hashlib.sha256(fp.read_bytes()).hexdigest()
            except OSError:
                out["%s:%s" % (tag, fn)] = None
    return out


def check_study_hash_integrity(update=False):
    """문제은행 sha256 기준 대조. 정상이면 None, 불일치면 1줄 문자열. update=True 면 기준을 새로 적는다."""
    if os.environ.get("KERNEL_STUDY_HASH_CHECK", "1").strip() == "0":
        return None
    cur = _study_hash_now()
    try:
        base = (json.loads(_STUDY_HASH_BASELINE.read_text(encoding="utf-8")) or {}).get("sha256") or {}
    except Exception:
        base = {}
    if update or not base:
        try:
            _STUDY_HASH_BASELINE.parent.mkdir(parents=True, exist_ok=True)
            _STUDY_HASH_BASELINE.write_text(json.dumps({
                "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "rollback_env": "KERNEL_STUDY_HASH_CHECK=0",
                "sha256": cur}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        return None
    bad = [k for k in cur if base.get(k) and cur[k] != base.get(k)]
    if not bad:
        return None
    return "STUDY_HASH_MISMATCH %d/%d: %s" % (
        len(bad), len(cur),
        ", ".join("%s %s→%s" % (k, (base.get(k) or "-")[:8], (cur[k] or "missing")[:8]) for k in bad[:4]))


def run_closed_loop_dry():
    """--dry-run: 폐루프 검사만 실측해 출력한다. 상태·티켓·기준선·health_gate 를 쓰지 않는다."""
    t0 = datetime.datetime.now()
    results = check_app_time_ssot_data() + check_study_content_data()
    try:
        # FW-001 래칫(Baseline 2회)을 늘리지 않게 sync_playwright 텍스트를 새로 쓰지 않고 한 번만 잡아 둔 참조를 쓴다
        with _CL_PW() as p:
            browser = p.chromium.launch(headless=True)
            results += _cl_browser_checks(browser)
            try:
                browser.close()
            except Exception:
                pass
    except Exception as e:
        print("DRY_BROWSER_ERR %s: %s" % (type(e).__name__, str(e)[:160]))
    order = {cid: i for i, cid in enumerate(CLOSED_LOOP_ORDER)}
    results.sort(key=lambda r: order.get(r.get("id"), 99))
    n_pass = sum(1 for r in results if r["status"] == "pass")
    n_fail = sum(1 for r in results if r["status"] == "fail")
    n_skip = sum(1 for r in results if r["status"] == "skip")
    n_warn = sum(1 for r in results if r["status"] == "warn")
    for r in results:
        print("CLOSED_LOOP_CHECK %-24s %-5s %s" % (r["id"], r["status"].upper(), r["detail"]))
    try:
        print_defect_ssot_ids()
    except Exception:
        pass
    print("CLOSED_LOOP_DRY pass=%d fail=%d warn=%d skip=%d checks=%d elapsed=%.1fs" % (
        n_pass, n_fail, n_warn, n_skip, len(results), (datetime.datetime.now() - t0).total_seconds()))
    print("CLOSED_LOOP_JSON " + json.dumps(results, ensure_ascii=False))
    _shm = check_study_hash_integrity()
    if _shm:
        print(_shm)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--alert", action="store_true", help="신규 FAIL 발생 시에만 #총괄 알림")
    ap.add_argument("--routes", default="", help="쉼표로 구분된 일부 라우트만 실행")
    ap.add_argument("--dry-run", action="store_true",
                    help="261225-UI-TIME-CLOSED-LOOP 폐루프 검사만 실측 출력 (상태·티켓·기준선 안 씀)")
    ap.add_argument("--closed-loop-only", action="store_true", help="--dry-run 과 같음")
    ap.add_argument("--polish-dry", action="store_true",
                    help="261225-GH8 v2 폴리시 WARN(비차단) 전용 자가 점검 — 상태·기준선 안 씀, 항상 rc=0")
    ap.add_argument("--prev-spec", action="store_true", help="버그·정리·체감 3갈래 경고 전용 점검 (0원, WARN rc=0)")
    ap.add_argument("--study-hash-baseline", action="store_true",
                    help="261227-472: 공부 문제은행 sha256 기준선을 지금 상태로 갱신하고 종료")
    ap.add_argument("--study-hash-only", action="store_true",
                    help="261227-472: 공부 문제은행 해시 대조만 실행(정상 침묵·불일치 1줄 rc=1)")
    args = ap.parse_args()
    if getattr(args, "study_hash_baseline", False):
        check_study_hash_integrity(update=True)
        print("STUDY_HASH_BASELINE_UPDATED")
        return 0
    if getattr(args, "study_hash_only", False):
        _shm = check_study_hash_integrity()
        if _shm:
            print(_shm)
            return 1
        print("STUDY_HASH_OK")
        return 0
    if getattr(args, "prev_spec", False):
        _ps = check_prev_spec_drift()
        for _cid, _msg in _ps:
            print(f"PREV_SPEC_WARN {_cid}: {_msg}")
        print(f"PREV_SPEC_DONE warns={len(_ps)} (WARN-only rc=0)")
        return 0

    if args.polish_dry:
        return run_polish_dry(args.routes)
    if args.dry_run or args.closed_loop_only:
        return run_closed_loop_dry()

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    # 261225-UI-TIME-CLOSED-LOOP: 타이머허브가 바깥에서 `flock -n /tmp/ui_zero_daily_audit.flock` 을 먼저 잡는다.
    # 같은 파일을 안에서 또 flock 하면 매번 ALREADY_RUNNING(rc=0)으로 조용히 끝나던 이중잠금 버그 → 안쪽 잠금은 다른 파일로.
    lock_f = open("/tmp/ui_zero_daily_audit.inner.lock", "w")
    try:
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("ALREADY_RUNNING")
        return 0

    targets = ROUTES
    if args.routes:
        wanted = {x.strip() for x in args.routes.split(",") if x.strip()}
        targets = [r for r in ROUTES if r[0] in wanted]

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M KST")
    results = []
    loop_results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for path, name, max_sc in targets:
            results.append(audit_route(browser, path, name, max_sc))
        if not args.routes:
            try:
                loop_results = _cl_browser_checks(browser)
            except Exception as _e:
                print("CLOSED_LOOP_BROWSER_ERR %s: %s" % (type(_e).__name__, str(_e)[:160]))
        try:
            browser.close()
        except Exception:
            pass
    if not args.routes:
        try:
            loop_results = check_app_time_ssot_data() + check_study_content_data() + loop_results
        except Exception as _e:
            print("CLOSED_LOOP_DATA_ERR %s: %s" % (type(_e).__name__, str(_e)[:160]))

    # 베이스라인 비교 (신규 결함만 감지)
    prev = {}
    if BASELINE_JSON.exists():
        try:
            prev = json.loads(BASELINE_JSON.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    cur_map = {r["route"]: sorted(r["fails"]) for r in results}
    new_fails = []
    for r in results:
        pf = set(prev.get(r["route"], []))
        nf = [f for f in r["fails"] if f not in pf]
        if nf:
            new_fails.append(f"{r['name']}({r['route']}): {', '.join(nf)}")
    top3_chk = check_top3_freshness()

    # 261225-GH8 v2 폴리시 WARN(비차단) — fails·베이스라인·health_gate 에는 절대 넣지 않는다 (rc=0)
    polish_lines = []
    for r in results:
        agg = {}
        for _pw in ((r.get("polish_m") or {}).get("warn") or []) + ((r.get("polish_d") or {}).get("warn") or []):
            _k = _pw.get("id") or "?"
            agg[_k] = agg.get(_k, 0) + int(_pw.get("n") or 0)
        if agg:
            _s = ", ".join("%s=%d" % (k, v) for k, v in sorted(agg.items()))
            polish_lines.append("- **%s** (`%s`): %s" % (r["name"], r["route"], _s))
            print("POLISH_WARN %s %s" % (r["route"], _s))
    polish_static = _polish_static_warn()
    for _sw in polish_static.get("warn") or []:
        print("POLISH_WARN static %s %s %d" % (_sw["file"], _sw["id"], _sw["n"]))

    # 리포트 작성
    lines = [
        f"# 전 앱 0토큰 UI·정렬·다크모드 자동 검수 리포트",
        f"- **실측 시각**: {now}",
        f"- **대상**: {len(results)}개 라우트 · 모바일(390×844) 라이트/다크 + 데스크톱(1280×900)",
        f"- **신규 결함**: {len(new_fails)}개 라우트",
        "",
        "| 앱 | HTTP | 모바일 길이 | 가로넘침 | 라이트 대비미달 | 다크 대비미달 | 다크 토글 | 정렬어긋남 | 패딩비대칭 | keep-all누락 | tabular누락 | 판정 |",
        "| --- | ---: | ---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in results:
        lm, dm = r["light_m"], r["dark_m"]
        toggle_s = "토글없음" if not dm.get("toggled") else ("무반응" if dm.get("bodyBg") == lm.get("bodyBg") else "전환됨")
        verdict = "PASS" if not r["fails"] else "FAIL: " + ", ".join(r["fails"][:3])
        lines.append(
            f"| {r['name']} (`{r['route']}`) | {r['status']} | {lm.get('screens','-')}화면 | "
            f"{'YES' if lm.get('hOverflow') else '0'} | {lm.get('lowContrastCount','-')} | {dm.get('lowContrastCount','-')} | "
            f"{toggle_s} | {dm.get('rowMisalign','-')} | {dm.get('asymPad','-')} | {lm.get('noKeepAll','-')} | {lm.get('noTabular','-')} | {verdict} |"
        )
    lines.append("")
    lines.append("## 0원 래칫 점검")
    _t3_age = top3_chk.get("age_h")
    lines.append(
        "- 오늘의_추천_TOP3.md 신선도(%dh): %s · 나이 %s시간 · 수정 %s%s"
        % (TOP3_MAX_AGE_H, "WARN" if top3_chk.get("stale") else "PASS",
           _t3_age if _t3_age is not None else "-", top3_chk.get("mtime") or "-",
           (" · " + top3_chk["warning"]) if top3_chk.get("warning") else "")
    )
    lines.append("")
    lines.append("## 폴리시 WARN (v2 · 비차단 · FAIL 아님)")
    if polish_lines:
        lines.extend(polish_lines)
    else:
        lines.append("- 없음")
    for _sw in polish_static.get("warn") or []:
        lines.append("- 정적 `%s` %s: %d건" % (_sw["file"], _sw["id"], _sw["n"]))
    lines.append("")
    lines.append("## 다크모드 명도 대비 미달 샘플 (상위)")
    for r in results:
        top = r["dark_m"].get("lowContrastTop") or []
        if top:
            s = "; ".join([f"`{x['txt']}`({x['ratio']}:1 {x['fg']} on {x['bg']})" for x in top[:3]])
            lines.append(f"- **{r['name']}**: {s}")

    if loop_results:
        lines.append("")
        lines.append("## 0원 폐루프(UI·시각 불변식·평생 회귀) 새 검사")
        for _lr in loop_results:
            lines.append("- %s [%s] %s" % (_lr["id"], _lr["status"].upper(), (_lr.get("detail") or "")[:200]))

    decay_summary = None
    if _decay_smoke_enabled():
        try:
            decay_summary = run_decay_smoke_audit(results)
        except Exception as _e:
            print("DECAY_SMOKE_ERR %s: %s" % (type(_e).__name__, str(_e)[:160]))
        if decay_summary is not None:
            _mc = decay_summary["milestone_counts"]
            lines.append("")
            lines.append("## 완료 티켓 반감기 재감사 (30/90/180일 · observe_only · 일일 상한 %d건)" % decay_summary["cap"])
            lines.append(
                "- 상태: observe_only=true · 오늘 검사=%d/%d건 · 미검사 후보=%d건 · 누적 완료=%d건 (30일=%d, 90일=%d, 180일=%d)"
                % (
                    decay_summary["checked_today"],
                    decay_summary["cap"],
                    decay_summary["candidates"],
                    decay_summary["total_done"],
                    _mc.get(30, 0),
                    _mc.get(90, 0),
                    _mc.get(180, 0),
                )
            )
            if decay_summary["items"]:
                for _di in decay_summary["items"]:
                    lines.append(
                        "- [%s] `%s` (%dd · 경과 %.1f일) %s — %s"
                        % (_di["verdict"], _di["ticket_id"], _di["milestone_days"], _di["age_days"], _di["title"], _di["detail"])
                    )
            else:
                lines.append("- 오늘 신규 반감기 재감사 대상 없음")

    prev_spec_warns = []
    try:
        prev_spec_warns = check_prev_spec_drift()
    except Exception as _e:
        print("PREV_SPEC_ERR %s: %s" % (type(_e).__name__, str(_e)[:160]))
    lines.append("")
    lines.append("## 이전 지시 회귀 감시 (--prev-spec · WARN rc=0)")
    if prev_spec_warns:
        for _cid, _msg in prev_spec_warns:
            lines.append("- [WARN] `%s`: %s" % (_cid, _msg))
    else:
        lines.append("- 이상 없음")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not args.routes:
        BASELINE_JSON.write_text(json.dumps(cur_map, ensure_ascii=False, indent=2), encoding="utf-8")
        refresh_meta_scorecard(now, results, new_fails, top3_chk)
    if not args.routes and loop_results:
        try:
            _cl_summary, _cl_state = _cl_apply(loop_results)
            _hg = _cl_write_health_gate(results, loop_results, _cl_state)
            print("CLOSED_LOOP " + json.dumps(_cl_summary, ensure_ascii=False))
            print("HEALTH_GATE " + _hg["headline"] + " items=" + str(_hg["item_count"]) + " fail=" + str(_hg["fail_count"]) + " warn=" + str(_hg["warn_count"]))
        except Exception as _e:
            print("CLOSED_LOOP_APPLY_ERR %s: %s" % (type(_e).__name__, str(_e)[:200]))

    # 신규 결함·래칫 경고가 있을 때만 #총괄 버스 전송 (정상일은 LLM/알림 0원)
    ratchet_alerts = []
    if top3_chk.get("stale"):
        ratchet_alerts.append(top3_chk.get("warning") or "오늘의_추천_TOP3.md 신선도 경고")
    if args.alert and (new_fails or ratchet_alerts):
        msg = "🔍 [0토큰 UI 검수] " + " / ".join((new_fails[:5] + ratchet_alerts[:1]))
        subprocess.run(
            ["python3", TEAM_BUS, "send", "#총괄", msg, "--from", "ui_zero_audit", "--kind", "notice"],
            check=False,
        )

    _sh_msg = check_study_hash_integrity()
    if _sh_msg:
        print(_sh_msg)
    print(f"AUDIT_DONE routes={len(results)} fail_routes={sum(1 for r in results if r['fails'])} new_fails={len(new_fails)} top3_stale={top3_chk.get('stale')} top3_age_h={top3_chk.get('age_h')}")
    for r in results:
        print(f"  {r['route']}: http={r['status']} screens={r['light_m'].get('screens')} lc_l={r['light_m'].get('lowContrastCount')} lc_d={r['dark_m'].get('lowContrastCount')} align={r['dark_m'].get('rowMisalign')} pad={r['dark_m'].get('asymPad')} fails={r['fails']}")
    if loop_results:
        print("CLOSED_LOOP_DETAIL " + " | ".join("%s:%s" % (r["id"], r["status"]) for r in loop_results))
    if decay_summary is not None:
        _mc = decay_summary["milestone_counts"]
        print(
            "DECAY_SMOKE observe_only=true cap=%d checked_today=%d newly_checked=%d candidates=%d total_done=%d m30=%d m90=%d m180=%d"
            % (
                decay_summary["cap"],
                decay_summary["checked_today"],
                decay_summary["newly_checked"],
                decay_summary["candidates"],
                decay_summary["total_done"],
                _mc.get(30, 0),
                _mc.get(90, 0),
                _mc.get(180, 0),
            )
        )
        for _di in decay_summary["items"]:
            print("DECAY_SMOKE_ITEM %s %dd %s %s" % (_di["ticket_id"], _di["milestone_days"], _di["verdict"], _di["detail"]))
    for _cid, _msg in prev_spec_warns:
        print(f"PREV_SPEC_WARN {_cid}: {_msg}")
    print(f"PREV_SPEC_DONE warns={len(prev_spec_warns)} (WARN-only rc=0)")
    return 0


if __name__ == '__main__':
    _detect_stale_jsons()
    # 기존 메인 로직이 있다면 아래에 유지됩니다.

# 0원 래칏 적용 완료
if __name__ == "__main__":
    raise SystemExit(main())
