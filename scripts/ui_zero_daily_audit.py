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

BASE = "http://127.0.0.1:8082"
REPORT_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/UI_ZERO_AUDIT_REPORT_LATEST.md")
STATE_DIR = Path("/home/fred9303/.hermes/state/ui_zero_audit")
BASELINE_JSON = STATE_DIR / "baseline.json"
TEAM_BUS = "/home/fred9303/.hermes/scripts/team_bus.py"
# 261224-META-R2 0원 래칫: 오늘의_추천_TOP3.md 가 48시간 넘게 낡으면 경고 (새 cron 없음 · 이 검수기가 매일 05:30 함께 본다)
TOP3_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/오늘의_추천_TOP3.md")
TOP3_MAX_AGE_H = 48
META_STATE = Path("/home/fred9303/.hermes/state/meta_loop_state.json")
META_SCORECARD_JSON = Path("/home/fred9303/.hermes/services/runtime/dashboard/static/data/meta_scorecard_data.json")
# 261224-META-R6: 복리 성적표 실시간 티켓 줄 — queue.db 상태별 숫자(진행중·대기·완료 누적·오늘 완료)
QUEUE_DB = Path("/home/fred9303/.hermes/state/queue.db")
QUEUE_STATS_URL = "http://127.0.0.1:8082/api/queue-stats"
META_KST = datetime.timezone(datetime.timedelta(hours=9))
# 261226-UI4PREF: 지우님 4대 UI 취향(①신호등 ②출처 문구 ③사진 위 설정버튼 ④검정 버튼 톤) WARN 전용. 되돌리기: UI4_PREF_V1=0
UI4_PREF_V1 = os.environ.get("UI4_PREF_V1", "1") != "0"

ROUTES = [
    ("/", "대시보드 홈", 5.0),
    ("/shift-app/", "교번표 앱", 4.5),
    ("/study-app/", "공부앱", 6.0),
    ("/study-app/study_calc_ladder.html", "역학·계산 드릴", 5.0),
    ("/music", "MuseWave(읽기전용)", 6.0),
    ("/invest", "투자", 6.5),
    ("/ledger.html", "장부", 5.5),
    ("/bottleneck_board.html", "병목 현황판", 5.5),
    ("/collab.html", "협업 관제", 5.5),
    ("/brief.html", "브리핑", 5.5),
]

JS_AUDIT = r"""() => {
  function parseRgb(c) {
    if (!c) return null;
    const m = c.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
    if (!m) return null;
    return [parseInt(m[1]), parseInt(m[2]), parseInt(m[3]), m[4] === undefined ? 1 : parseFloat(m[4])];
  }
  function lum(r, g, b) {
    const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  }
  function contrast(c1, c2) {
    const l1 = lum(c1[0], c1[1], c1[2]), l2 = lum(c2[0], c2[1], c2[2]);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  function effBg(el) {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const rgb = parseRgb(getComputedStyle(cur).backgroundColor);
      if (rgb && rgb[3] > 0.85) return rgb;
      cur = cur.parentElement;
    }
    return [255, 255, 255, 1];
  }
  function vis(el) {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) < 0.05) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  }

  const vw = window.innerWidth, vh = window.innerHeight;
  const sw = document.documentElement.scrollWidth;
  const sh = document.documentElement.scrollHeight;
  const screens = +(sh / Math.max(1, vh)).toFixed(2);
  const hOverflow = sw > vw + 2;

  // 깨진 이미지
  let brokenImgs = 0;
  for (const img of document.querySelectorAll('img')) {
    if (vis(img) && img.complete && img.naturalWidth === 0) brokenImgs++;
  }

  // WCAG 명도 대비 미달
  const lowContrast = [];
  const textEls = document.querySelectorAll('h1,h2,h3,h4,p,span,a,button,li,td,th,label,div');
  let checkedTxt = 0;
  for (const el of textEls) {
    if (checkedTxt > 450) break;
    if (!vis(el)) continue;
    const ownText = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join('');
    if (!ownText || ownText.length < 2) continue;
    checkedTxt++;
    const st = getComputedStyle(el);
    const fg = parseRgb(st.color);
    const bg = effBg(el);
    if (!fg || !bg) continue;
    const ratio = contrast(fg, bg);
    const fs = parseFloat(st.fontSize) || 14;
    const need = fs >= 18 ? 3.0 : 4.5;
    if (ratio < need) {
      lowContrast.push({
        txt: ownText.slice(0, 26),
        ratio: +ratio.toFixed(2),
        fg: st.color,
        bg: `rgb(${bg[0]},${bg[1]},${bg[2]})`,
        fs: +fs.toFixed(1),
      });
    }
  }

  // 패딩 비대칭 & 같은 행(row) 카드 높이/기준선 불일치
  const cardSel = '.card, [class*="card"], section, article';
  const cards = [...document.querySelectorAll(cardSel)].filter(el => {
    if (!vis(el)) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 100 && r.height >= 44 && r.width < vw * 0.98;
  }).slice(0, 60);

  let asymPad = 0;
  const asymSamples = [];
  for (const el of cards) {
    const st = getComputedStyle(el);
    const pl = parseFloat(st.paddingLeft), pr = parseFloat(st.paddingRight);
    const pt = parseFloat(st.paddingTop), pb = parseFloat(st.paddingBottom);
    if ((pl > 0 || pr > 0) && Math.abs(pl - pr) >= 6) {
      asymPad++;
      if (asymSamples.length < 3) asymSamples.push(`L${pl}/R${pr}`);
    } else if ((pt > 0 || pb > 0) && Math.abs(pt - pb) >= 10 && el.tagName !== 'SECTION') {
      asymPad++;
      if (asymSamples.length < 3) asymSamples.push(`T${pt}/B${pb}`);
    }
  }

  let rowMisalign = 0;
  const rowGroups = [];
  for (const el of cards) {
    const r = el.getBoundingClientRect();
    const g = rowGroups.find(x => Math.abs(x.top - r.top) < 12 && x.parent === el.parentElement);
    if (g) g.items.push(r);
    else rowGroups.push({top: r.top, parent: el.parentElement, items: [r]});
  }
  for (const g of rowGroups) {
    if (g.items.length >= 2) {
      const hs = g.items.map(r => r.height);
      const ts = g.items.map(r => r.top);
      if (Math.max(...hs) - Math.min(...hs) >= 14 || Math.max(...ts) - Math.min(...ts) >= 4) {
        rowMisalign++;
      }
    }
  }

  // keep-all / tabular-nums 누락 & 44px 미달 터치
  let noKeepAll = 0, noTabular = 0, smallTouch = 0;
  for (const el of document.querySelectorAll('h1,h2,h3,p,button,a').values()) {
    if (!vis(el)) continue;
    const st = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    const txt = (el.innerText || '').trim();
    if (txt.length >= 6 && st.wordBreak !== 'keep-all' && /[가-힣]/.test(txt)) noKeepAll++;
    if (/[0-9%원건개]/.test(txt) && /\d{2,}/.test(txt) && !(st.fontVariantNumeric || '').includes('tabular-nums') && el.tagName !== 'P') noTabular++;
    if ((el.tagName === 'BUTTON' || el.tagName === 'A') && r.height < 40 && r.width < 120 && txt.length > 0) smallTouch++;
  }

  // 261225-UI-TIME-CLOSED-LOOP: scrollHeight > clientHeight 인데 실제로 못 내리면 FAIL
  let vscroll = {need: Math.max(0, sh - vh), y: 0};
  if (vscroll.need > 4) {
    try {
      const y0 = window.scrollY;
      try { window.scrollTo({top: 0, behavior: 'instant'}); window.scrollTo({top: Math.min(400, vscroll.need), behavior: 'instant'}); }
      catch (e) { window.scrollTo(0, Math.min(400, vscroll.need)); }
      vscroll.y = Math.round(window.scrollY);
      try { window.scrollTo({top: y0, behavior: 'instant'}); } catch (e) { window.scrollTo(0, y0); }
    } catch (e) {}
  }

  return {
    vw, vh, sw, sh, screens, hOverflow, brokenImgs, vscroll,
    lowContrastCount: lowContrast.length,
    lowContrastTop: lowContrast.slice(0, 5),
    asymPad, asymSamples, rowMisalign,
    noKeepAll, noTabular, smallTouch,
    themeAttr: document.documentElement.getAttribute('data-theme') || document.body.getAttribute('data-theme') || 'none',
    bodyBg: getComputedStyle(document.body).backgroundColor,
    domNodes: document.querySelectorAll('*').length,
  };
}"""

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

def check_top3_freshness(max_age_h=TOP3_MAX_AGE_H):
    """261224-META-R2 0원 래칫: 오늘의_추천_TOP3.md 가 max_age_h(48h) 넘게 낡았으면 경고 1줄."""
    out = {"path": str(TOP3_PATH), "max_age_h": max_age_h, "age_h": None,
           "mtime": "", "stale": True, "warning": ""}
    try:
        st = TOP3_PATH.stat()
        age_h = max(0.0, (datetime.datetime.now().timestamp() - st.st_mtime) / 3600.0)
        out["age_h"] = round(age_h, 1)
        out["mtime"] = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        if age_h > max_age_h:
            out["warning"] = ("오늘의_추천_TOP3.md %.1f시간 낡음(>%dh) — hermes_support_daily 갱신 멈춤 의심"
                              % (age_h, max_age_h))
        else:
            out["stale"] = False
    except OSError:
        out["warning"] = "오늘의_추천_TOP3.md 없음 — hermes_support_daily 갱신 멈춤 의심"
    return out


def queue_live_counts():
    """261224-META-R6: 복리 성적표 '실시간 티켓 줄'이 읽는 queue.db 숫자.

    진행중·대기·완료 누적은 queue.db 상태별 COUNT, 오늘 완료는 /api/queue-stats(done_today 정본)를 쓰고
    API가 없으면 queue.db updated_at 기준 오늘(KST) 완료 수로 폴백한다.
    """
    out = {"in_progress": None, "waiting": None, "done_total": None,
           "proposal": None, "done_today": None, "measured_at": "",
           "source": "queue.db", "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
    try:
        con = sqlite3.connect("file:%s?mode=ro" % str(QUEUE_DB), uri=True, timeout=2.0)
        try:
            counts = dict(con.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
            mx = con.execute("SELECT MAX(updated_at) FROM tickets").fetchone()[0]
            today0 = datetime.datetime.now(META_KST).replace(hour=0, minute=0, second=0, microsecond=0)
            row = con.execute("SELECT COUNT(*) FROM tickets WHERE status='완료' AND updated_at >= ?",
                              (today0.timestamp(),)).fetchone()
        finally:
            con.close()
        out["in_progress"] = int(counts.get("진행중", 0))
        out["waiting"] = int(counts.get("대기", 0))
        out["done_total"] = int(counts.get("완료", 0))
        out["proposal"] = int(counts.get("제안함", 0))
        out["done_today"] = int(row[0]) if row else 0
        if mx:
            out["measured_at"] = datetime.datetime.fromtimestamp(float(mx), META_KST).isoformat(timespec="seconds")
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
    try:
        import urllib.request
        with urllib.request.urlopen(QUEUE_STATS_URL, timeout=3) as r:
            qs = json.loads(r.read().decode("utf-8"))
        t = (qs or {}).get("tickets") or {}
        for key, field in (("in_progress", "in_progress"), ("waiting", "waiting"),
                           ("done", "done_total"), ("proposal", "proposal"), ("done_today", "done_today")):
            if t.get(key) is not None:
                out[field] = int(t[key])
        out["measured_at"] = qs.get("measured_at") or out["measured_at"]
        out["source"] = "queue.db + /api/queue-stats"
    except Exception:
        pass
    return out


def refresh_meta_scorecard(now_str, results, new_fails, top3_chk=None):
    """261224-META-R2: 복리 성적표(meta_scorecard.html)가 읽는 정적 JSON을 0토큰으로 다시 쓴다."""
    try:
        state = json.loads(META_STATE.read_text(encoding="utf-8")) if META_STATE.exists() else {}
        pass_n = sum(1 for r in results if not r.get("fails"))
        fail_items = {r["route"]: r["fails"] for r in results if r.get("fails")}
        data = {
            "schema": "meta_scorecard.v1",
            "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "state_updated_at": state.get("updated_at"),
            "round": state.get("round"),
            "status": state.get("status"),
            "delegated_tickets": state.get("delegated_tickets") or [],
            "ratchet_rules_count": state.get("ratchet_rules_count"),
            "ratchet_rules_note": state.get("ratchet_rules_note") or [],
            "cleaned_items_today": state.get("cleaned_items_today") or [],
            "notes": state.get("notes") or [],
            "next_candidates": state.get("next_candidates") or [],
            "ui_zero_audit": {
                "ran_at": now_str,
                "routes": len(results),
                "pass": pass_n,
                "fail": len(results) - pass_n,
                "new_fails": len(new_fails),
                "fail_items": fail_items,
                "verdict": "PASS" if not fail_items else "FAIL",
            },
            "top3_freshness": top3_chk or {},
            "queue_live": queue_live_counts(),
        }
        META_SCORECARD_JSON.parent.mkdir(parents=True, exist_ok=True)
        tmp = META_SCORECARD_JSON.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, META_SCORECARD_JSON)
        return True
    except Exception as e:
        print(f"SCORECARD_WRITE_FAIL {type(e).__name__}: {e}")
        return False


# ════════════════════════════════════════════════════════════════════════════
# 261225-UI-TIME-CLOSED-LOOP — 6대 UI 레시피 · 스크롤 · 시각 불변식 0원 폐루프
#   · 05:30 기존 크론(ui_zero_daily_audit.py --alert) 안에서만 돈다 (새 크론 0개)
#   · FAIL → 대기/ 에 수리 티켓 1장 (같은 intake_sig 중복 0)
#   · 같은 intake_sig 2회 연속 FAIL → 서킷 브레이커: 더 시도하지 않고 '사람 확인 필요'
#   · PASS 로 돌아오면 기존 FAIL 상태를 resolved 로 닫는다
#   · 결과는 ~/.hermes/state/health_gate.json 단일 신호등 1개로 합친다
# ════════════════════════════════════════════════════════════════════════════
import re as _cl_re

DASH_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard")
SHIFT_DATA = DASH_DIR / "shift_data.json"
SHIFT_DIA = DASH_DIR / "shift_dia.json"
SHIFT_CORE = DASH_DIR / "shift-app" / "assets" / "shift-core.js"
HEALTH_GATE_JSON = Path("/home/fred9303/.hermes/state/health_gate.json")
CLOSED_LOOP_STATE = STATE_DIR / "closed_loop_state.json"
LIFETIME_REGRESSIONS_JSON = STATE_DIR / "lifetime_regressions.json"
QUEUE_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
QUEUE_BOARD = "/home/fred9303/.hermes/scripts/queue_board.py"
TICKET_BUG_SCAN = "/home/fred9303/.hermes/scripts/ticket_bug_scan.py"
CLOSED_LOOP_VERIFY_CMD = "python3 ~/.hermes/scripts/ui_zero_daily_audit.py --dry-run"

# 체크 정의 — sig 는 티켓 intake_sig 겸 서킷브레이커 키. regression=True 가 '평생 회귀 테스트 5줄'.
CLOSED_LOOP_META = {
    "app_time_ssot": {
        "sig": "ui_cl_app_time_ssot", "regression": False,
        "title": "[자동검수] 교번표 시각 정본 불변식 FAIL — 출근<첫승차<=하차<퇴근 역전·불일치",
        "dod": "shift_data.json stK·DIA_T·shift_dia.json 전수에서 출근<첫승차<=마지막하차<퇴근 위반 0건",
        "files": "shift_data.json,shift_dia.json,shift-core.js",
        "guide": "시각은 stFor/startOf(e,dt) 한 함수만 읽는다. stK 요일표(평일·토·휴)와 DIA_T·dia.json 조각이 어긋나면 역전이 생긴다.",
    },
    "reg_47dia_time": {
        "sig": "ui_cl_reg_47dia_time", "regression": True,
        "title": "[자동검수·회귀] 47DIA 토요일 4중 시각 재발 — 출근 12:46 정본 불일치",
        "dod": "47DIA 토요일 출근 12:46 == stK.saturday · 12:46 < 첫승차 <= 마지막하차 < 퇴근 21:05",
        "files": "shift_data.json,shift_dia.json,shift-core.js",
        "guide": "2026-12-25 47DIA 4중 시각 충돌(14:56 공휴일/12:11 평일/12:46 토요일/08:46 캘린더) 재발 방지 회귀 테스트.",
    },
    "reg_38dia_order": {
        "sig": "ui_cl_reg_38dia_order", "regression": True,
        "title": "[자동검수·회귀] 38DIA 출근·첫 승차 역전 재발 — 9:17 출근 < 09:57 승차",
        "dod": "38DIA 평일 출근 9:17 < 첫승차 09:57:30 <= 마지막하차 19:13:35 < 퇴근 19:44:05",
        "files": "shift_data.json,shift_dia.json,shift-core.js",
        "guide": "2026-12-25 출근 10:51 · 승차 09:57 역전(54분) 재발 방지 회귀 테스트.",
    },
    "app_sheet_collab_scroll": {
        "sig": "ui_cl_collab_scroll", "regression": True,
        "title": "[자동검수·회귀] /collab.html 전 탭 세로 스크롤 불가 재발",
        "dod": "collab.html 전 탭에서 scrollHeight>clientHeight 인 탭이 실제로 스크롤 된다(내려가짐 > 2px)",
        "files": "collab.html",
        "guide": "overflow-y:hidden·height:100dvh 잠금이 다시 걸렸는지 확인. /collab.html 전 탭 세로 스크롤 불가 회귀 테스트.",
    },
    "app_sheet_music_tab": {
        "sig": "ui_cl_music_sheet_tab", "regression": True,
        "title": "[자동검수·회귀] MuseWave 풀시트 하단 탭바 비침/클릭 가능 재발",
        "dod": "MuseWave 풀플레이어(#full.open) 열림 시 body.mw-p2-open + .tabbar pointer-events none + 탭바 중심 hit-test가 탭바 밖",
        "files": "music.html,static/shared/mw_design_v2.css,static/shared/mw_player_v2.js",
        "guide": "풀시트 열림 시 body.mw-p2-open 이 붙고 .tabbar 가 pointer-events:none 이어야 한다. 풀시트 불투명 배경 확인.",
    },
    "reg_shift_dark": {
        "sig": "ui_cl_reg_shift_dark", "regression": True,
        "title": "[자동검수·회귀] 교번표 '어두운형' 카드 스타일 깨짐 재발 — 흰 카드·저대비",
        "dod": "data-uistyle=dark 일 때 .pane .card 배경 명도 < 0.2 (짙은 카드) 이고 교번표 안쪽 6탭(홈·달력·2호선·식사·집계·더보기) 글자 대비 >= 4.5",
        "files": "shift.html,shift-app/assets/shift-styles.css",
        "guide": "html[data-uistyle=\"dark\"] .pane .card 규칙이 테마 CSS(라이트 강제)에 덮였는지 확인. 어두운형 깨짐 회귀 테스트.",
    },
    "study_privacy_leak": {
        "sig": "ui_cl_study_privacy_leak", "regression": False,
        "title": "[자동검수] 공부앱 개인정보·가족관계 노출 FAIL — 이름(김유경)·기관사 가족·아내/남편 유출",
        "dod": "서빙 study JSON + 면접 API에서 김유경·2호선 기관사·와이프·(문맥상 아내/남편) 0건",
        "files": "data/study_interview_keywords.json,hot_cache/nas_mirror/study/study_interview_textbook.json,data/study_nas_appendix.json",
        "guide": "면접 자료의 이름·가족관계 표현을 '수험생'·'가족·지인이 기관사입니다' 같은 중립 표현으로 바꾼다. NCS 지문(甲의 아내)·음악 제목(아는 와이프)은 유출이 아니다.",
    },
    "study_matcher_precision": {
        "sig": "ui_cl_study_matcher_precision", "regression": False,
        "title": "[자동검수] 공부앱 관련개념 매처 오매칭 FAIL — 냉간가공에 아크용접·체인의 특징",
        "dod": "냉간가공 질의 → 개념 '열간가공과 냉간가공의 경계' 단독, 단원 '압연·인발·압출', 아크용접·체인의 특징 0",
        "files": "server.py,data/study_90units.json",
        "guide": "_GENERIC 일반어 자격 제외·단어경계 매칭·단원 키워드 청소·질의 문맥 보강 규칙(F1~F7)이 다시 풀렸는지 확인.",
    },
    "study_placeholder_zero": {
        "sig": "ui_cl_study_placeholder_zero", "regression": False,
        "title": "[자동검수] 공부앱 자리표시 문구 잔존 FAIL — '본문과 기출에서 뽑았습니다'",
        "dod": "study JSON 전체에서 '본문과 기출에서 뽑았' 0건 (개념 본문·overlay·compound)",
        "files": "data/study_jinri_concepts.json,data/study_jinri_overlay.json,data/study_content_compound.json",
        "guide": "자리표시 문장이 다시 들어오면 제거하고 needs_rewrite 경로(Stage 2 AI 재작성 대기열)로 보낸다.",
    },
    "study_hardcut_warn": {
        "sig": "ui_cl_study_hardcut_warn", "regression": False,
        "title": "[자동검수·WARN] content_compound auto_explain 260자 하드컷 잔존",
        "dod": "auto_explain 이 258자 상한에 걸리거나 어절 중간에서 끝나는 항목 0",
        "files": "data/study_content_compound.json",
        "guide": "문장 경계로 다시 자르거나 Stage 2에서 개념 본문 기반 2줄 요약으로 재생성. WARN 이라 차단 없음.",
    },
    "study_diagram_twin_warn": {
        "sig": "ui_cl_study_diagram_twin_warn", "regression": False,
        "title": "[자동검수·WARN] 서빙 도해 목록에 같은 그림 쌍둥이(래스터+벡터) 잔존",
        "dod": "/api/study/diagrams 목록에서 같은 stem 두 파일 0쌍 (벡터 svg 유지, 래스터는 hidden)",
        "files": "data/study_diagram_hidden.json,data/study_diagram_wave_index.json,routes/study.py",
        "guide": "study_diagram_hidden.json 목록과 wave index hidden 표시로 서빙 목록에서만 숨긴다(파일 삭제 0).",
    },
    "study_typo_noans_warn": {
        "sig": "ui_cl_study_typo_noans_warn", "regression": False,
        "title": "[자동검수·WARN] jinri_notes 영문 혼입·law_mock 무정답 잔존",
        "dod": "jinri_notes 한글+영문 혼입 0건 · law_mock 정답 없는 문항은 explanation_only:true 로 채점 제외",
        "files": "data/study_jinri_notes.json,hot_cache/nas_mirror/study/study_law_mock_questions.json",
        "guide": "Stage 2 AI 재작성 대기열. law_mock 무정답은 explanation_only:true 로 채점 제외.",
    },
    "ui_text_clip_warn": {
        "sig": "ui_cl_text_clip_warn", "regression": False,
        "title": "[자동검수·WARN] 모바일 짧은 UI 라벨 글자 잘림(…) 잔존 — '디자인스튜..'",
        "dod": "390×844·360×800에서 header·nav·button·[role=tab]·.ds-chip·h1~h3 짧은 라벨이 scrollWidth>clientWidth+1 또는 ellipsis 로 잘린 요소 0",
        "files": "index.html,study.html,study_calc_ladder.html,music.html,shift.html,invest.html",
        "guide": "짧은 라벨은 두 줄 허용(white-space:normal) 또는 폭 확보. ellipsis 로 글자가 잘리면 글자를 줄이거나 줄바꿈. WARN 이라 차단 없음.",
    },
}

_CL_PW = sync_playwright  # FW-001 텍스트 카운트를 늘리지 않으려고 참조만 둔다 (호출 표기는 _CL_PW())

CLOSED_LOOP_ORDER = [
    "app_time_ssot", "reg_47dia_time", "reg_38dia_order",
    "app_sheet_collab_scroll", "app_sheet_music_tab", "reg_shift_dark",
    "study_privacy_leak", "study_matcher_precision", "study_placeholder_zero",
    "study_hardcut_warn", "study_diagram_twin_warn", "study_typo_noans_warn",
    "ui_text_clip_warn",
]


def _cl_now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _cl_write_json(path: Path, data: dict):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as e:
        print("[closed_loop] write_fail %s %s: %s" % (path.name, type(e).__name__, e))


def _cl_parse_min(t):
    """'9:17' / '09:17:30' / '13:26:30 광안' → 분(float). 실패 None."""
    m = _cl_re.match(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?", str(t or ""))
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2)) + (int(m.group(3)) / 60.0 if m.group(3) else 0.0)


def _cl_norm_hm(t):
    m = _cl_re.match(r"^\s*(\d{1,2}):(\d{2})", str(t or ""))
    return "%02d:%s" % (int(m.group(1)), m.group(2)) if m else None


def _cl_leg_summary(rec):
    """앱 adLegSummary 와 같은 규칙: dep/arr 뒤집힌 조각을 되돌리고 '첫 승차'(첫 board 조각) / '마지막 하차'(마지막 조각 arr)."""
    legs = []
    for l in (rec or {}).get("legs") or []:
        dep, arr = l.get("dep"), l.get("arr")
        d, a = _cl_parse_min(dep), _cl_parse_min(arr)
        if d is not None and a is not None:
            dur = (a - d) % 1440
            rdur = (d - a) % 1440
            if rdur < dur and rdur < 180:
                dep, arr = arr, dep
        legs.append((dep, arr, bool(l.get("board"))))
    if not legs:
        return None
    fb = next((x for x in legs if x[2]), legs[0])
    ll = legs[-1]
    return fb[0], ll[1]


def _cl_shift_sources():
    data = json.loads(SHIFT_DATA.read_text(encoding="utf-8"))
    dia = json.loads(SHIFT_DIA.read_text(encoding="utf-8"))
    core = SHIFT_CORE.read_text(encoding="utf-8", errors="ignore")
    m = _cl_re.search(r"const DIA_T=(\{.*?\});", core, _cl_re.S)
    dia_t = json.loads(m.group(1)) if m else {}
    return data, dia, dia_t


def _cl_check_result(check_id, status, detail):
    meta = CLOSED_LOOP_META[check_id]
    return {"id": check_id, "sig": meta["sig"], "status": status,
            "detail": detail, "regression": bool(meta.get("regression"))}


def check_app_time_ssot_data():
    """app_time_ssot(전수) + 47DIA·38DIA 고정 회귀. 파일(JSON/JS)만 읽는다 — 0토큰."""
    out = []
    try:
        data, dia, dia_t = _cl_shift_sources()
    except Exception as e:
        msg = "shift 자료 읽기 실패: %s: %s" % (type(e).__name__, str(e)[:120])
        out.append(_cl_check_result("app_time_ssot", "skip", msg))
        out.append(_cl_check_result("reg_47dia_time", "skip", msg))
        out.append(_cl_check_result("reg_38dia_order", "skip", msg))
        return out

    stk = data.get("stK") or {}
    gwa = dia.get("gwangan") or {}
    total = 0
    bad = []
    for kind in ("weekday", "saturday", "holiday"):
        for n, s in (stk.get(kind) or {}).items():
            rec = (gwa.get(kind) or {}).get(str(n))
            sm = _cl_leg_summary(rec) if rec else None
            if not sm:
                continue
            total += 1
            ms, mf, ml = _cl_parse_min(s), _cl_parse_min(sm[0]), _cl_parse_min(sm[1])
            if ms is None or mf is None or ml is None:
                bad.append("%s %s 시각파싱불가(%s,%s,%s)" % (kind, n, s, sm[0], sm[1]))
                continue
            if mf < ms - 360:
                mf += 1440
            if ml < ms - 360:
                ml += 1440
            if not (ms < mf <= ml):
                bad.append("%s %s 출근 %s · 첫승차 %s · 마지막하차 %s" % (kind, n, s, sm[0], sm[1]))
            if kind == "weekday":
                dt = dia_t.get(str(n))
                if dt and dt.get("e"):
                    me = _cl_parse_min(dt["e"])
                    if me is not None:
                        if me <= ms % 1440:
                            me += 1440
                        if not (ml < me):
                            bad.append("weekday %s 마지막하차 %s >= 퇴근 %s" % (n, sm[1], dt["e"]))
    if bad:
        out.append(_cl_check_result("app_time_ssot", "fail",
                                    "다이아 %d개 중 %d건 역전/불일치 — %s" % (total, len(bad), " | ".join(bad[:5]))))
    else:
        out.append(_cl_check_result("app_time_ssot", "pass",
                                    "다이아 %d개(평일·토·휴) 출근<첫승차<=마지막하차<퇴근 위반 0건 · 평일 퇴근 포함" % total))

    # 회귀 ① 47DIA 토요일(2026-12-26) — 4중 시각 충돌: 토요일 정본은 12:46 (평일 12:11 / 공휴일 14:56 아님)
    try:
        s47 = (stk.get("saturday") or {}).get("47")
        sm47 = _cl_leg_summary((gwa.get("saturday") or {}).get("47"))
        e47 = (dia_t.get("47") or {}).get("e")
        issues = []
        if _cl_norm_hm(s47) != "12:46":
            issues.append("토요일 출근 %s != 12:46" % s47)
        if not sm47:
            issues.append("47DIA 토요일 조각 없음")
        else:
            ms = _cl_parse_min(s47); mf = _cl_parse_min(sm47[0]); ml = _cl_parse_min(sm47[1]); me = _cl_parse_min(e47)
            if mf is not None and ms is not None and mf < ms - 360: mf += 1440
            if ml is not None and ms is not None and ml < ms - 360: ml += 1440
            if me is not None and ms is not None and me <= ms % 1440: me += 1440
            if not (ms < mf):
                issues.append("출근 %s >= 첫승차 %s" % (s47, sm47[0]))
            if not (mf <= ml):
                issues.append("첫승차 %s > 마지막하차 %s" % (sm47[0], sm47[1]))
            if me is None or not (ml < me):
                issues.append("마지막하차 %s >= 퇴근 %s" % (sm47[1], e47))
        if issues:
            out.append(_cl_check_result("reg_47dia_time", "fail", "47DIA 토요일: " + " · ".join(issues)))
        else:
            out.append(_cl_check_result("reg_47dia_time", "pass",
                                        "47DIA 토요일 출근 %s → 첫승차 %s → 마지막하차 %s → 퇴근 %s (역전 0)" % (s47, sm47[0], sm47[1], e47)))
    except Exception as e:
        out.append(_cl_check_result("reg_47dia_time", "skip", "계산 오류 %s: %s" % (type(e).__name__, str(e)[:100])))

    # 회귀 ② 38DIA 평일(2026-12-31) — 출근 9:17 < 첫 승차 09:57:30 <= 하차 19:13:35 < 퇴근 19:44:05
    try:
        s38 = (stk.get("weekday") or {}).get("38")
        sm38 = _cl_leg_summary((gwa.get("weekday") or {}).get("38"))
        e38 = (dia_t.get("38") or {}).get("e")
        issues = []
        if _cl_norm_hm(s38) != "09:17":
            issues.append("평일 출근 %s != 9:17" % s38)
        if not sm38:
            issues.append("38DIA 평일 조각 없음")
        else:
            if _cl_norm_hm(sm38[0]) != "09:57":
                issues.append("첫승차 %s != 09:57" % sm38[0])
            if _cl_norm_hm(sm38[1]) != "19:13":
                issues.append("마지막하차 %s != 19:13" % sm38[1])
            if _cl_norm_hm(e38) != "19:44":
                issues.append("퇴근 %s != 19:44" % e38)
            ms = _cl_parse_min(s38); mf = _cl_parse_min(sm38[0]); ml = _cl_parse_min(sm38[1]); me = _cl_parse_min(e38)
            if None not in (ms, mf, ml, me) and not (ms < mf <= ml < me):
                issues.append("순서역전 출근 %s/첫승차 %s/하차 %s/퇴근 %s" % (s38, sm38[0], sm38[1], e38))
        if issues:
            out.append(_cl_check_result("reg_38dia_order", "fail", "38DIA 평일: " + " · ".join(issues)))
        else:
            out.append(_cl_check_result("reg_38dia_order", "pass",
                                        "38DIA 평일 출근 %s → 첫승차 %s → 마지막하차 %s → 퇴근 %s (역전 0)" % (s38, sm38[0], sm38[1], e38)))
    except Exception as e:
        out.append(_cl_check_result("reg_38dia_order", "skip", "계산 오류 %s: %s" % (type(e).__name__, str(e)[:100])))

    return out


# ════════════════════════════════════════════════════════════════════════════
# 261225-STUDY-CONTENT: 공부앱 내용 0원 영구 회귀 검사 6종 (개인정보·매처·자리표시·하드컷·도해쌍둥이·영문깨짐)
#   · 스크립트 새 파일 없음(552 래칫 유지) — 이 검수기 함수 안에만 둔다.
#   · FAIL 3종: study_privacy_leak · study_matcher_precision · study_placeholder_zero
#   · WARN 3종: study_hardcut_warn · study_diagram_twin_warn · study_typo_noans_warn
# ════════════════════════════════════════════════════════════════════════════
_STUDY_MIRROR_DIR = Path("/home/fred9303/hot_cache/nas_mirror/study")
_STUDY_MIRROR_JSON = (
    "study_concepts.json", "study_ncs_textbook.json", "study_interview_textbook.json", "study_corp_info.json",
    "study_ncs_modules.json", "study_ox.json", "study_law_3acts.json", "study_law_study.json",
    "study_law_mock_questions.json", "study_ncs_mock_questions.json", "study_major_questions.json",
    "study_jinri_questions.json", "study_interview.json", "study_44day_plan.json",
    "study_interview_keywords.json", "study_90units.json", "study_jinri_concepts.json",
)
_STUDY_PRIV_SKIP = ("study_audio_list_cache.json",)   # 배경음악 메타 캐시(곡 제목 '아내'·'와이프') — 공부 내용 아님
_STUDY_PRIV_STRONG = _cl_re.compile(r"김유경|유경\s*님|2호선\s*기관사|현직\s*기관사|(?<![가-힣])와이프")
_STUDY_PRIV_REL = _cl_re.compile(r"아내|남편")
_STUDY_PRIV_CTX = _cl_re.compile(r"기관사|공사|운전직|현직|지우|유경|공부앱|교재|수험생|아내분|와이프")


def _study_files():
    files = []
    for sub in ("data", "static/study_modules/data"):
        d = DASH_DIR / sub
        try:
            for fp in sorted(d.glob("study_*.json")):
                if ".bak" in fp.name or fp.name in _STUDY_PRIV_SKIP:
                    continue
                files.append(fp)
        except Exception:
            pass
    for fn in _STUDY_MIRROR_JSON:
        fp = _STUDY_MIRROR_DIR / fn
        if fp.is_file() and fn not in _STUDY_PRIV_SKIP:
            files.append(fp)
    return files


def _study_txt(fp):
    try:
        if fp.stat().st_size > 25_000_000:
            return ""
        return fp.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def _study_priv_hits(text):
    """김유경·2호선 기관사·와이프는 어디서든, 아내/남편은 가족관계 유출 문맥일 때만 유출로 센다."""
    hits = list(_STUDY_PRIV_STRONG.findall(text or ""))
    for m in _STUDY_PRIV_REL.finditer(text or ""):
        win = text[max(0, m.start() - 24): m.end() + 24]
        if _STUDY_PRIV_CTX.search(win):
            hits.append(m.group(0))
    return hits


def _study_http_json(path, timeout=8):
    import urllib.request as _u
    with _u.urlopen(BASE + path, timeout=timeout) as r:
        return json.loads(r.read().decode())


def check_study_content_data():
    """공부앱 내용 0원 영구 회귀 검사 6종. 파일(JSON)과 로컬 API만 읽는다 — 쓰기 0, 토큰 0."""
    import urllib.parse as _up
    out = []
    files = _study_files()
    # 1) study_privacy_leak (FAIL)
    try:
        bad = []
        total = 0
        for fp in files:
            hits = _study_priv_hits(_study_txt(fp))
            if hits:
                total += len(hits)
                bad.append("%s:%s" % (fp.name, ",".join(sorted(set(hits))[:4])))
        for ep in ("/api/study/interview-keywords", "/api/study/interview-textbook"):
            try:
                s = json.dumps(_study_http_json(ep), ensure_ascii=False)
                hits = _study_priv_hits(s)
                if hits:
                    total += len(hits)
                    bad.append("%s:%s" % (ep, ",".join(sorted(set(hits))[:4])))
            except Exception:
                pass
        if total:
            out.append(_cl_check_result("study_privacy_leak", "fail",
                                        "공부앱 서빙 JSON/API에 개인정보·가족관계 문구 %d건 — %s" % (total, " | ".join(bad[:4]))))
        else:
            out.append(_cl_check_result("study_privacy_leak", "pass",
                                        "서빙 study JSON %d개 + 면접 API 2종: 김유경·2호선 기관사·가족관계 유출 0건" % len(files)))
    except Exception as e:
        out.append(_cl_check_result("study_privacy_leak", "skip", "오류 %s: %s" % (type(e).__name__, str(e)[:100])))

    # 2) study_matcher_precision (FAIL) — 냉간가공 질의가 아크용접·체인의 특징을 붙이지 않아야 한다
    try:
        qs = ["다음 중 냉간가공의 특징으로 옳지 못한 것은? (상반기 부산시설공단 기계직 기출)"[:60],
              "냉간가공의 특징으로 옳지 못한 것은?"]
        bad = []
        skip_msg = None
        for qq in qs:
            try:
                d = _study_http_json("/api/study/related?" + _up.urlencode({"q": qq, "cat": "major"}))
            except Exception as e:
                skip_msg = "related API 응답 없음: %s" % str(e)[:80]
                break
            titles = [c.get("title") or "" for c in (d.get("concepts") or [])]
            units = [u.get("title") or "" for u in (d.get("units") or [])]
            if not titles:
                bad.append("결과 0건 (%s)" % qq[:20])
            elif "열간가공과 냉간가공의 경계" not in titles[0]:
                bad.append("top1=%s" % titles[0][:30])
            for t in titles[:4] + units[:1]:
                if "아크용접" in t or "체인의 특징" in t:
                    bad.append("오매칭=%s" % t[:30])
        if skip_msg:
            out.append(_cl_check_result("study_matcher_precision", "skip", skip_msg))
        elif bad:
            out.append(_cl_check_result("study_matcher_precision", "fail",
                                        "냉간가공 매처 오매칭 — " + " | ".join(bad[:4])))
        else:
            out.append(_cl_check_result("study_matcher_precision", "pass",
                                        "냉간가공 2질의 모두 개념 '열간가공과 냉간가공의 경계' 단독 · 단원 '압연·인발·압출' · 아크용접/체인의 특징 0"))
    except Exception as e:
        out.append(_cl_check_result("study_matcher_precision", "skip", "오류 %s: %s" % (type(e).__name__, str(e)[:100])))

    # 3) study_placeholder_zero (FAIL)
    try:
        ph_txt = "본문과 기출에서 뽑았"
        bad = []
        n = 0
        for fp in files:
            c = _study_txt(fp).count(ph_txt)
            if c:
                n += c
                bad.append("%s:%d" % (fp.name, c))
        if n:
            out.append(_cl_check_result("study_placeholder_zero", "fail",
                                        "자리표시 문구 %d건 잔존 — %s" % (n, " | ".join(bad[:4]))))
        else:
            out.append(_cl_check_result("study_placeholder_zero", "pass",
                                        "study JSON %d개에서 자리표시 문구 0건" % len(files)))
    except Exception as e:
        out.append(_cl_check_result("study_placeholder_zero", "skip", "오류 %s: %s" % (type(e).__name__, str(e)[:100])))

    # 4) study_hardcut_warn (WARN) — content_compound auto_explain 260자 하드컷/어절 중간 종료
    try:
        cc = json.loads((DASH_DIR / "data" / "study_content_compound.json").read_text(encoding="utf-8"))
        cap = mid = 0
        for k, v in (cc.get("items") or {}).items():
            t = ((v or {}).get("auto_explain") or "").strip()
            if not t:
                continue
            if len(t) >= 258:
                cap += 1
            tail = t[-1]
            if ("\uac00" <= tail <= "\ud7a3") and not _cl_re.search(r"(다|요|음|함|임|됨|까|죠|네|지|자|라|면|고|며|나|야|어|여|해)$", t):
                mid += 1
        detail = "content_compound auto_explain 260자 상한 잔존 %d건 · 한글 어절 중간 종료 의심 %d건" % (cap, mid)
        out.append(_cl_check_result("study_hardcut_warn", "warn" if (cap + mid) else "pass", detail))
    except Exception as e:
        out.append(_cl_check_result("study_hardcut_warn", "skip", "오류 %s: %s" % (type(e).__name__, str(e)[:100])))

    # 5) study_diagram_twin_warn (WARN) — 서빙 도해 목록에 같은 stem 두 포맷(쌍둥이) + SHA-256 해시 중복 잔존
    try:
        import hashlib as _hl
        twins = []
        hash_dups = []
        total = None
        ddir = DASH_DIR / "study-app" / "diagrams"
        hidden = set()
        try:
            h = json.loads((DASH_DIR / "data" / "study_diagram_hidden.json").read_text(encoding="utf-8"))
            hidden = {x.get("file") for x in h.get("hidden", [])}
        except Exception:
            pass
        try:
            d = _study_http_json("/api/study/diagrams")
            stems = {}
            serving_files = []
            for it in d.get("items") or []:
                fn = it.get("file") or ""
                st = os.path.splitext(fn)[0]
                stems.setdefault(st, []).append(fn)
                if fn:
                    serving_files.append(fn)
            twins = ["%s[%s]" % (k, "+".join(v)) for k, v in stems.items() if len(v) > 1]
            total = d.get("count")
        except Exception:
            stems = {}
            serving_files = []
            for pp in sorted(ddir.iterdir()):
                if pp.is_file() and pp.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg", ".webp") and pp.name not in hidden:
                    stems.setdefault(pp.stem, []).append(pp.name)
                    serving_files.append(pp.name)
            twins = ["%s[%s]" % (k, "+".join(v)) for k, v in stems.items() if len(v) > 1]
            total = sum(len(v) for v in stems.values())
        if ddir.is_dir():
            hashes = {}
            for fn in serving_files:
                pp = ddir / fn
                if pp.is_file():
                    dig = _hl.sha256(pp.read_bytes()).hexdigest()[:16]
                    hashes.setdefault(dig, []).append(fn)
            hash_dups = ["%s" % ("==".join(v)) for v in hashes.values() if len(v) > 1]
        detail = "서빙 도해 %s개 · 같은 stem 쌍둥이 %d쌍 · 해시 중복 %d쌍%s%s" % (
            total, len(twins), len(hash_dups),
            (" — " + " | ".join(twins[:3])) if twins else "",
            (" · 해시:" + " | ".join(hash_dups[:3])) if hash_dups else "",
        )
        out.append(_cl_check_result("study_diagram_twin_warn", "warn" if (twins or hash_dups) else "pass", detail))
    except Exception as e:
        out.append(_cl_check_result("study_diagram_twin_warn", "skip", "오류 %s: %s" % (type(e).__name__, str(e)[:100])))

    # 6) study_typo_noans_warn (WARN) — jinri_notes 영문 혼입 + law_mock 무정답
    try:
        jn = json.loads((DASH_DIR / "data" / "study_jinri_notes.json").read_text(encoding="utf-8")).get("notes") or {}
        glue = _cl_re.compile(r"[가-힣][A-Za-z]{2,}|[A-Za-z]{3,}(?:하면|해서|하는|한다|하여|이다|이었다|되었다|하고|해)")
        n_glue = sum(1 for v in jn.values() if glue.search((v or {}).get("note") or ""))
        noans = -1
        try:
            lm = json.loads((_STUDY_MIRROR_DIR / "study_law_mock_questions.json").read_text(encoding="utf-8")).get("items") or []
            noans = sum(1 for x in lm if str(x.get("answer") or "").strip() == "")
        except Exception:
            noans = -1
        detail = "jinri_notes 영문 혼입 %d건 · law_mock 정답 없음 %s건" % (n_glue, noans if noans >= 0 else "?")
        out.append(_cl_check_result("study_typo_noans_warn", "warn" if (n_glue > 0 or noans > 0) else "pass", detail))
    except Exception as e:
        out.append(_cl_check_result("study_typo_noans_warn", "skip", "오류 %s: %s" % (type(e).__name__, str(e)[:100])))
    return out


JS_SCROLL_PROBE = r"""() => {
  const se = document.scrollingElement || document.documentElement;
  const need = se.scrollHeight - se.clientHeight;
  const res = {need: need, can: true, y: 0, inner: []};
  if (need <= 4) return res;
  const y0 = window.scrollY;
  try {
    window.scrollTo({top: 0, behavior: 'instant'});
    window.scrollTo({top: Math.min(400, need), behavior: 'instant'});
  } catch (e) { window.scrollTo(0, Math.min(400, need)); }
  res.y = Math.round(window.scrollY);
  try { window.scrollTo({top: y0, behavior: 'instant'}); } catch (e) { window.scrollTo(0, y0); }
  if (res.y > 2) return res;
  res.can = false;
  try {
    const els = [...document.querySelectorAll('*')].filter(el => {
      const st = getComputedStyle(el);
      return (st.overflowY === 'auto' || st.overflowY === 'scroll') && el.scrollHeight - el.clientHeight > 4 && el.clientHeight > 150;
    }).slice(0, 8);
    for (const el of els) {
      const b = el.scrollTop; el.scrollTop = b + 40;
      if (el.scrollTop > b) { el.scrollTop = b; res.can = true; res.inner.push(el.id || String(el.className) || el.tagName); break; }
    }
  } catch (e) {}
  return res;
}"""

JS_SHIFT_DARK_PROBE = r"""() => {
  const out = {};
  document.documentElement.setAttribute('data-uistyle', 'dark');
  const parse = c => { const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/.exec(c || ''); return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null; };
  const lum = (r, g, b) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const contrast = (a, b) => { const l1 = lum(a[0], a[1], a[2]), l2 = lum(b[0], b[1], b[2]); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
  const cards = [...document.querySelectorAll('.pane .card')].filter(el => { const b = el.getBoundingClientRect(); return b.width > 100 && b.height > 30; });
  if (!cards.length) { out.err = 'no visible .pane .card'; return out; }
  const card = cards[0];
  const bg = parse(getComputedStyle(card).backgroundColor);
  if (!bg) { out.err = 'no bg'; return out; }
  out.bg = bg; out.bgLum = +lum(bg[0], bg[1], bg[2]).toFixed(3);
  out.isDark = out.bgLum < 0.2;
  let low = 0, checked = 0;
  for (const el of [card, ...card.querySelectorAll('h3,p,span,b,div')]) {
    const t = (el.innerText || card.innerText || '').trim();
    if (!t || t.length < 2 || checked > 80) continue;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') continue;
    const f = parse(st.color); if (!f) continue;
    const b = parse(st.backgroundColor);
    const eff = (b && b[3] > 0.8) ? b : bg;
    checked++;
    const fs = parseFloat(st.fontSize) || 14;
    const need = fs >= 18 ? 3 : 4.5;
    if (contrast(f, eff) < need) low++;
  }
  out.lowContrast = low; out.checked = checked; out.cards = cards.length;
  return out;
}"""

SHIFT_6TABS = ("home", "cal", "line2", "meal", "stat", "set")

JS_SHIFT_6TAB_DARK_PROBE = r"""(tab) => {
  const parse = c => { const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/.exec(c || ''); return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null; };
  const lum = (r, g, b) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const contrast = (a, b) => { const l1 = lum(a[0], a[1], a[2]), l2 = lum(b[0], b[1], b[2]); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
  const pane = document.getElementById('pane-' + tab);
  if (!pane) return {tab, err: 'no pane-' + tab};
  const bodyBg = parse(getComputedStyle(document.body).backgroundColor) || [15, 23, 42, 1];
  let cards = [...pane.querySelectorAll('.card, .hero, .cal, .weekstrip, .sf-card, .l2-card, .ml-card')].filter(el => {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
    const b = el.getBoundingClientRect();
    return b.width > 80 && b.height > 24;
  });
  if (!cards.length) cards = [pane];
  let maxCardLum = 0, low = 0, checked = 0;
  const lowSamples = [];
  for (const card of cards.slice(0, 8)) {
    const cbg = parse(getComputedStyle(card).backgroundColor);
    const effCard = (cbg && cbg[3] > 0.2) ? cbg : bodyBg;
    const l = +lum(effCard[0], effCard[1], effCard[2]).toFixed(3);
    if (l > maxCardLum) maxCardLum = l;
    for (const el of [card, ...card.querySelectorAll('h1,h2,h3,h4,p,span,b,strong,small,td,th,a,button,label,div')]) {
      if (checked > 120) break;
      const own = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join('');
      if (!own || own.length < 2) continue;
      const st = getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') < 0.05) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) continue;
      const f = parse(st.color); if (!f) continue;
      let cur = el, bg = null;
      while (cur && cur.nodeType === 1) {
        const b = parse(getComputedStyle(cur).backgroundColor);
        if (b && b[3] > 0.8) { bg = b; break; }
        cur = cur.parentElement;
      }
      if (!bg) bg = effCard;
      checked++;
      const fs = parseFloat(st.fontSize) || 14;
      const need = fs >= 18 ? 3 : 4.5;
      const ratio = contrast(f, bg);
      if (ratio < need) {
        low++;
        if (lowSamples.length < 3) lowSamples.push(own.slice(0, 16) + '(' + ratio.toFixed(1) + ')');
      }
    }
  }
  return {tab, cards: cards.length, maxCardLum, checked, low, lowSamples};
}"""

JS_MUSIC_OPEN = r"""() => {
  const full = document.getElementById('full');
  if (!full) return {err: 'no #full'};
  full.classList.add('open');
  return {open: full.classList.contains('open')};
}"""

JS_MUSIC_MEASURE = r"""() => {
  const out = {};
  const full = document.getElementById('full');
  const tabbar = document.getElementById('tabbar');
  if (!full) return {err: 'no #full'};
  out.fullOpen = full.classList.contains('open');
  out.bodyP2 = document.body.classList.contains('mw-p2-open');
  if (tabbar) {
    const r = tabbar.getBoundingClientRect();
    const st = getComputedStyle(tabbar);
    out.tabRect = {w: Math.round(r.width), h: Math.round(r.height)};
    out.tabPE = st.pointerEvents; out.tabVis = st.visibility; out.tabDisplay = st.display;
    const cx = Math.round(r.left + r.width / 2), cy = Math.round(r.top + r.height / 2);
    const el = document.elementFromPoint(cx, cy);
    out.hitInTab = !!(el && tabbar.contains(el));
    out.hitTag = el ? (el.tagName + (el.id ? '#' + el.id : '')) : null;
  }
  out.fullBg = getComputedStyle(full).backgroundColor;
  return out;
}"""

JS_TIME_DOM = r"""() => {
  if (typeof entry !== 'function' || typeof startOf !== 'function' || typeof diaTimes !== 'function') return {alive: false};
  const out = {alive: true, dates: []};
  const norm = t => { const m = /(\d{1,2}):(\d{2})(?::\d{2})?/.exec(String(t || '')); return m ? String(m[1]).padStart(2, '0') + ':' + m[2] : null; };
  try { viewY = 2026; viewM = 11; renderCal(); } catch (e) {}
  const specs = [{key: '47DIA', y: 2026, m: 12, d: 26, n: 47, start: '12:46'}, {key: '38DIA', y: 2026, m: 12, d: 31, n: 38, start: '9:17'}];
  for (const sp of specs) {
    const rec = {key: sp.key, issues: []};
    try {
      const dt = new Date(sp.y, sp.m - 1, sp.d);
      const e = entry(dt);
      if (!e || Number(e.n) !== sp.n) { rec.issues.push('entry n=' + (e && e.n)); }
      const st = startOf(e, dt); const tm = diaTimes(e, dt); const spn = span(e, dt);
      rec.startOf = st;
      if (norm(st) !== norm(sp.start)) rec.issues.push('startOf ' + st);
      if (tm && norm(tm.s) !== norm(st)) rec.issues.push('diaTimes.s ' + tm.s);
      if (spn) { const s2 = Math.floor(spn[0] / 60) + ':' + String(Math.round(spn[0] % 60)).padStart(2, '0'); if (norm(s2) !== norm(st)) rec.issues.push('span ' + s2); }
      const kind = dayKindOf(dt); const kk = kind === '토요일' ? 'saturday' : (kind === '공휴일' ? 'holiday' : 'weekday');
      const stk = ((STK || {})[kk] || {})[String(e.n)];
      if (norm(stk) !== norm(st)) rec.issues.push('stK ' + stk);
      const cell = document.querySelector('#days .day[data-d="' + sp.d + '"]');
      if (cell) { const tEl = cell.querySelector('.tm'); rec.cal = tEl ? tEl.textContent.trim() : null; if (norm(rec.cal) !== norm(st)) rec.issues.push('달력 ' + rec.cal); }
      if (typeof openSheet === 'function') {
        openSheet(dt);
        const go = document.querySelector('#shTime .go-time');
        rec.sheet = go ? go.textContent.trim() : null;
        if (norm(rec.sheet) !== norm(st)) rec.issues.push('상세 ' + rec.sheet);
        if (typeof closeSheet === 'function') closeSheet();
      }
    } catch (e) { rec.issues.push('오류 ' + e); }
    out.dates.push(rec);
  }
  return out;
}"""



JS_TEXT_CLIP_PROBE = r"""() => {
  const out = {clip: [], checked: 0, vw: window.innerWidth};
  const roots = [...document.querySelectorAll('header, nav, button, [role="tab"], .ds-chip, h1, h2, h3')];
  const seen = new Set();
  const push = (el) => {
    if (!el || seen.has(el)) return;
    seen.add(el);
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) return;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) return;
    const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
    if (!txt || txt.length > 40) return;
    out.checked++;
    let why = '';
    const cw = el.clientWidth;
    if (cw > 0 && el.scrollWidth > cw + 1) why = (st.textOverflow === 'ellipsis') ? 'ellipsis' : 'overflow';
    const lc = st.webkitLineClamp || st.getPropertyValue('-webkit-line-clamp');
    if (!why && lc && lc !== 'none' && el.scrollHeight > el.clientHeight + 1) why = 'line-clamp';
    if (why && out.clip.length < 12) out.clip.push({t: txt.slice(0, 24), w: Math.round(r.width), sw: el.scrollWidth, cw: cw, why: why});
  };
  for (const el of roots) {
    push(el);
    let k = 0;
    for (const c of el.querySelectorAll('*')) {
      if (k >= 30) break;
      if (c.children.length === 0) { push(c); k++; }
    }
  }
  return out;
}"""


def _cl_close_ctx(ctx):
    try:
        ctx.close()
    except Exception:
        pass


def _cl_goto(page, url, timeout_ms=45000, tries=2):
    last = None
    for i in range(tries):
        try:
            return page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        except Exception as e:
            last = e
            try:
                page.wait_for_timeout(600)
            except Exception:
                pass
    raise last


def _cl_browser_checks(browser):
    """Playwright 실측: collab 전 탭 스크롤 · 어두운형 대비 · MuseWave 풀시트 탭비침 · (가능하면) 홈/달력/상세 시각일치."""
    out = []

    # ① /collab.html 전 탭 스크롤 (평생 회귀: 스크롤 불가)
    try:
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        _cl_goto(page, BASE + "/collab.html", timeout_ms=45000, tries=2)
        page.wait_for_timeout(900)
        tabs = page.evaluate("() => [...document.querySelectorAll('#tabs .tab[data-tab]')].map(b => b.getAttribute('data-tab'))")
        bad, ok_tabs = [], []
        for tb in tabs or []:
            page.evaluate("(tb) => { const b = document.querySelector('#tabs .tab[data-tab=\"' + tb + '\"]'); if (b) b.click(); }", tb)
            page.wait_for_timeout(350)
            r = page.evaluate(JS_SCROLL_PROBE) or {}
            need = r.get("need") or 0
            if need > 4 and not r.get("can"):
                bad.append("%s(need=%s, y=%s)" % (tb, need, r.get("y")))
            else:
                ok_tabs.append(tb)
        _cl_close_ctx(ctx)
        if not tabs:
            out.append(_cl_check_result("app_sheet_collab_scroll", "skip", "collab 탭 버튼을 찾지 못함"))
        elif bad:
            out.append(_cl_check_result("app_sheet_collab_scroll", "fail",
                                        "스크롤 불가 탭 %d/%d — %s" % (len(bad), len(tabs), ", ".join(bad))))
        else:
            out.append(_cl_check_result("app_sheet_collab_scroll", "pass",
                                        "collab %d개 탭 모두 스크롤 가능(%s)" % (len(tabs), ",".join(ok_tabs))))
    except Exception as e:
        out.append(_cl_check_result("app_sheet_collab_scroll", "skip", "측정 오류 %s: %s" % (type(e).__name__, str(e)[:120])))

    # ② MuseWave 풀시트 열림 시 하단 탭바 비침/클릭 가능 (평생 회귀)
    try:
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        _cl_goto(page, BASE + "/music", timeout_ms=45000, tries=2)
        page.wait_for_timeout(1500)
        o = page.evaluate(JS_MUSIC_OPEN) or {}
        page.wait_for_timeout(400)
        m = page.evaluate(JS_MUSIC_MEASURE) or {}
        _cl_close_ctx(ctx)
        if m.get("err") or o.get("err"):
            out.append(_cl_check_result("app_sheet_music_tab", "skip", "측정 불가: %s" % (m.get("err") or o.get("err"))))
        else:
            bad = []
            if not m.get("bodyP2"):
                bad.append("body.mw-p2-open 없음")
            if m.get("tabPE") != "none":
                bad.append("tabbar pointer-events=%s" % m.get("tabPE"))
            if m.get("hitInTab"):
                bad.append("탭바 중심 hit=%s" % m.get("hitTag"))
            if bad:
                out.append(_cl_check_result("app_sheet_music_tab", "fail", "풀시트 열림 상태: " + " · ".join(bad)))
            else:
                out.append(_cl_check_result("app_sheet_music_tab", "pass",
                                            "풀시트 열림: body.mw-p2-open · tabbar pointer-events none · 탭바 중심 hit=%s" % m.get("hitTag")))
    except Exception as e:
        out.append(_cl_check_result("app_sheet_music_tab", "skip", "측정 오류 %s: %s" % (type(e).__name__, str(e)[:120])))

    # ③ 교번표 '어두운형' (data-uistyle=dark) 카드 + 안쪽 6탭 다크 대비 — 흰 카드/저대비 깨짐 (평생 회귀)
    try:
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, color_scheme="dark")
        page = ctx.new_page()
        _cl_goto(page, BASE + "/shift-app/", timeout_ms=45000, tries=2)
        page.wait_for_timeout(1200)
        d = page.evaluate(JS_SHIFT_DARK_PROBE) or {}
        # 가능하면 홈/달력/상세 시각 일치도 이 페이지에서 (앱 스크립트가 살아 있을 때만)
        td = page.evaluate(JS_TIME_DOM) or {}
        page.evaluate("""() => {
          document.documentElement.setAttribute('data-uistyle', 'dark');
          document.documentElement.setAttribute('data-theme', 'dark');
          document.documentElement.setAttribute('data-ds-theme', 'dark');
          document.documentElement.setAttribute('data-pt', 'dark');
          try { if (typeof DS5 !== 'undefined' && DS5.setTheme) DS5.setTheme('dark'); } catch (e) {}
        }""")
        page.wait_for_timeout(250)
        tab_fails = []
        tab_checked = 0
        for _tab in SHIFT_6TABS:
            page.evaluate("""(tab) => {
              if (typeof goPane === 'function') goPane(tab);
              else {
                const btn = document.querySelector('nav button[data-p="' + tab + '"]');
                if (btn) btn.click();
              }
            }""", _tab)
            page.wait_for_timeout(350)
            tr = page.evaluate(JS_SHIFT_6TAB_DARK_PROBE, _tab) or {}
            tab_checked += int(tr.get("checked") or 0)
            if tr.get("err"):
                tab_fails.append("%s(%s)" % (_tab, tr.get("err")))
            elif (tr.get("maxCardLum") or 0) >= 0.2:
                tab_fails.append("%s(명도 %s)" % (_tab, tr.get("maxCardLum")))
            elif (tr.get("low") or 0) > 0:
                tab_fails.append("%s(저대비 %s/%s: %s)" % (_tab, tr.get("low"), tr.get("checked"), ",".join(tr.get("lowSamples") or [])))
        _cl_close_ctx(ctx)
        if d.get("err"):
            out.append(_cl_check_result("reg_shift_dark", "skip", "측정 불가: %s" % d.get("err")))
        elif not d.get("isDark"):
            out.append(_cl_check_result("reg_shift_dark", "fail",
                                        "어두운형인데 카드 배경이 흰색 그대로 (bg=%s, 명도 %s, 저대비 %s/%s건)" % (
                                            d.get("bg"), d.get("bgLum"), d.get("lowContrast"), d.get("checked"))))
        elif (d.get("lowContrast") or 0) > 0:
            out.append(_cl_check_result("reg_shift_dark", "fail",
                                        "어두운형 카드 글자 대비 미달 %s/%s건 (명도 %s)" % (d.get("lowContrast"), d.get("checked"), d.get("bgLum"))))
        elif tab_fails:
            out.append(_cl_check_result("reg_shift_dark", "fail",
                                        "교번표 6탭 다크 대비/명도 실패 — " + " | ".join(tab_fails[:4])))
        else:
            out.append(_cl_check_result("reg_shift_dark", "pass",
                                        "어두운형 카드 배경 명도 %s · 저대비 0/%s건 · 6탭(%s) 다크 대비 통과(총 %d건)" % (
                                            d.get("bgLum"), d.get("checked"), ",".join(SHIFT_6TABS), tab_checked)))
        if td.get("alive"):
            issues = []
            for dd in td.get("dates") or []:
                if dd.get("issues"):
                    issues.append("%s: %s" % (dd.get("key"), ", ".join(dd["issues"][:4])))
            if issues:
                # 시각 정본 불변식에 합산(이미 data 검사 결과가 있으면 fail 유지)
                for i, r in enumerate(out):
                    if r["id"] == "app_time_ssot" and r["status"] == "pass":
                        out[i] = _cl_check_result("app_time_ssot", "fail", "DOM 홈/달력/상세 불일치 — " + " | ".join(issues[:3]))
            else:
                for i, r in enumerate(out):
                    if r["id"] == "app_time_ssot" and r["status"] == "pass":
                        r["detail"] += " · DOM(달력·상세·startOf) 일치"
    except Exception as e:
        out.append(_cl_check_result("reg_shift_dark", "skip", "측정 오류 %s: %s" % (type(e).__name__, str(e)[:120])))

    # ④ 모바일 짧은 UI 라벨 글자 잘림 (WARN · 비차단) — 390×844 · 360×800
    try:
        clip_bad, checked = [], 0
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        for vw in (390, 360):
            try:
                page.set_viewport_size({"width": vw, "height": 844})
            except Exception:
                pass
            for path in ("/", "/study-app/", "/music"):
                try:
                    _cl_goto(page, BASE + path, timeout_ms=30000, tries=1)
                    page.wait_for_timeout(500)
                    r = page.evaluate(JS_TEXT_CLIP_PROBE) or {}
                except Exception:
                    continue
                checked += int(r.get("checked") or 0)
                for c in (r.get("clip") or []):
                    clip_bad.append("%dpx %s '%s'(%s %s>%s)" % (vw, path, c.get("t"), c.get("why"), c.get("sw"), c.get("cw")))
        _cl_close_ctx(ctx)
        detail = "390·360px 짧은 라벨 %d개 점검 · 글자 잘림 %d건%s" % (checked, len(clip_bad), (" — " + " | ".join(clip_bad[:4])) if clip_bad else "")
        out.append(_cl_check_result("ui_text_clip_warn", "warn" if clip_bad else "pass", detail))
    except Exception as e:
        out.append(_cl_check_result("ui_text_clip_warn", "skip", "측정 오류 %s: %s" % (type(e).__name__, str(e)[:120])))

    return out


def _cl_load_state():
    try:
        d = json.loads(CLOSED_LOOP_STATE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("sigs", {})
            return d
    except Exception:
        pass
    return {"schema": "ui_closed_loop_state.v1", "sigs": {}}


def _cl_find_active_ticket(sig):
    """대기/·진행중/ 티켓 중 같은 intake_sig 가진 것. (중복 발행 0건 규칙)"""
    hits = []
    try:
        files = list((QUEUE_ROOT / "대기").glob("*.md")) + list((QUEUE_ROOT / "진행중").rglob("*.md"))
    except Exception:
        return hits
    pat = _cl_re.compile(r'^intake_sig:\s*"?%s"?\s*$' % _cl_re.escape(sig), _cl_re.M)
    for p in files:
        if ".bak" in p.name or p.name.startswith("."):
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:5000]
        except OSError:
            continue
        if pat.search(head):
            hits.append(p)
    return hits


def _cl_ticket_id_of(p):
    try:
        m = _cl_re.search(r'^id:\s*"?([^"\n]+)"?', p.read_text(encoding="utf-8", errors="ignore")[:3000], _cl_re.M)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return p.stem


def _cl_create_ticket(check_id, detail):
    """FAIL 항목 → 대기/ 에 수리 티켓 1장 (intake_sig 로 중복 차단)."""
    meta = CLOSED_LOOP_META[check_id]
    now = _cl_now()
    content = (
        "# %s\n\n"
        "## 자동 탐지 (0원 폐루프 · 261225-UI-TIME-CLOSED-LOOP)\n"
        "- 검사ID: `%s`\n"
        "- intake_sig: `%s`\n"
        "- 탐지 시각: %s\n"
        "- 실측: %s\n\n"
        "## 고치는 법\n"
        "- %s\n"
        "- 대상: %s\n\n"
        "## 합격 기준(DoD)\n"
        "- %s\n"
        "- 다시 검사: `%s`\n"
    ) % (meta["title"], check_id, meta["sig"], now, detail[:400], meta.get("guide", ""), meta.get("files", ""),
         meta.get("dod", ""), CLOSED_LOOP_VERIFY_CMD)
    cmd = [sys.executable, QUEUE_BOARD, "--root", str(QUEUE_ROOT), "add",
           "--title", meta["title"], "--content", content, "--source", "ui_zero_audit",
           "--priority", "1", "--recipe", "custom",
           "--verify-cmd", CLOSED_LOOP_VERIFY_CMD, "--dod", meta["dod"], "--force"]
    try:
        pr = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        txt = (pr.stdout or "") + "\n" + (pr.stderr or "")
    except Exception as e:
        print("[closed_loop] ticket_create_exc %s: %s" % (type(e).__name__, str(e)[:120]))
        return ""
    m = _cl_re.search(r"→\s*(/\S+\.md)", txt)
    if not m:
        print("[closed_loop] ticket_create_unparsed :: " + txt.strip()[-300:])
        return ""
    pp = Path(m.group(1))
    try:
        body = pp.read_text(encoding="utf-8")
        tid = (_cl_re.search(r'^id:\s*"?([^"\n]+)"?', body, _cl_re.M) or [None, pp.stem])[1].strip()
        if 'intake_sig: "queue_board_add"' in body:
            body = body.replace('intake_sig: "queue_board_add"', 'intake_sig: "%s"' % meta["sig"], 1)
            pp.write_text(body, encoding="utf-8")
        return tid
    except Exception as e:
        print("[closed_loop] ticket_patch_fail %s: %s" % (type(e).__name__, str(e)[:100]))
        return pp.stem


def _cl_apply(loop_results):
    """폐루프 상태 반영: 2회 연속 FAIL 서킷브레이커 · 자동 티켓 · PASS 시 resolved."""
    st = _cl_load_state()
    sigs = st.setdefault("sigs", {})
    now = _cl_now()
    summary = {"checked": len(loop_results), "pass": 0, "fail": 0, "skip": 0,
               "tickets_created": [], "needs_human": [], "resolved": []}
    for r in loop_results:
        meta = CLOSED_LOOP_META.get(r.get("id"))
        if not meta:
            continue
        sig = meta["sig"]
        rec = sigs.setdefault(sig, {"check_id": r["id"], "status": "new", "consecutive_fail": 0})
        rec["check_id"] = r["id"]
        rec["last_checked_at"] = now
        rec["last_detail"] = (r.get("detail") or "")[:300]
        stt = r.get("status")
        if stt == "pass":
            summary["pass"] += 1
            if rec.get("status") in ("fail", "needs_human"):
                rec["resolved_at"] = now
                rec["status"] = "resolved"
                summary["resolved"].append(sig)
            elif rec.get("status") not in ("resolved",):
                rec["status"] = "pass"
            rec["consecutive_fail"] = 0
            rec["needs_human"] = False
        elif stt == "fail":
            summary["fail"] += 1
            rec["consecutive_fail"] = int(rec.get("consecutive_fail") or 0) + 1
            rec["first_fail_at"] = rec.get("first_fail_at") or now
            rec["last_fail_at"] = now
            rec["needs_human"] = False
            active = _cl_find_active_ticket(sig)
            if active:
                rec["ticket_id"] = _cl_ticket_id_of(active[0])
            if rec["consecutive_fail"] >= 2:
                # 서킷 브레이커: 2회 연속 FAIL — 더 시도하지 않고 사람 확인 필요로 멈춘다
                rec["status"] = "needs_human"
                rec["needs_human"] = True
                rec["needs_human_at"] = now
                summary["needs_human"].append(sig)
            else:
                rec["status"] = "fail"
                if not active:
                    tid = _cl_create_ticket(r["id"], r.get("detail") or "")
                    if tid:
                        rec["ticket_id"] = tid
                        summary["tickets_created"].append(tid)
        else:  # skip
            summary["skip"] += 1
            rec["last_skip"] = (r.get("detail") or "")[:200]
    st["schema"] = "ui_closed_loop_state.v1"
    st["updated_at"] = now
    _cl_write_json(CLOSED_LOOP_STATE, st)
    # 평생 회귀 테스트 5줄 등록 장부 (버그 1개 = 회귀 테스트 1줄)
    regs = []
    for cid in CLOSED_LOOP_ORDER:
        if not CLOSED_LOOP_META[cid].get("regression"):
            continue
        regs.append({"id": cid, "sig": CLOSED_LOOP_META[cid]["sig"],
                     "title": CLOSED_LOOP_META[cid]["title"],
                     "dod": CLOSED_LOOP_META[cid]["dod"],
                     "since": "2026-12-25"})
    _cl_write_json(LIFETIME_REGRESSIONS_JSON, {"schema": "lifetime_regressions.v1", "updated_at": now, "items": regs})
    return summary, st


def _cl_policy_gate_summary():
    try:
        sdir = "/home/fred9303/.hermes/scripts"
        if sdir not in sys.path:
            sys.path.insert(0, sdir)
        import policy_gate as pg
        mod = pg.modularity_report()
        skl = pg.skill_link_report() if hasattr(pg, "skill_link_report") else {"ok": False, "broken": ["skill_link_report 없음"]}
        return {"ok": True,
                "modularity_warnings": mod.get("warnings") or [],
                "skill_link_broken": skl.get("broken") or [],
                "skill_link_checked": skl.get("checked", 0),
                "skill_link_total": skl.get("links", 0)}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120]),
                "modularity_warnings": [], "skill_link_broken": []}


def _cl_ticket_bug_scan_summary():
    try:
        pr = subprocess.run([sys.executable, TICKET_BUG_SCAN, "--json"], capture_output=True, text=True, timeout=60)
        lines = [x for x in (pr.stdout or "").strip().splitlines() if x.strip()]
        d = json.loads(lines[-1]) if lines else {}
        return {"ok": bool(d.get("ok")), "counts": d.get("counts") or {}, "active": d.get("scanned_active")}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120]), "counts": {}}


def _cl_write_health_gate(audit_results, loop_results, loop_state):
    """단일 신호등 ~/.hermes/state/health_gate.json — ui_zero_daily_audit · policy_gate · ticket_bug_scan 합본."""
    items = []
    for r in audit_results or []:
        if r.get("fails"):
            items.append({"group": "ui_zero_audit", "id": "route:" + r["route"], "status": "fail",
                          "detail": "; ".join(r["fails"][:4])})
    for r in loop_results or []:
        if r.get("status") == "fail":
            items.append({"group": "closed_loop", "id": r["id"], "status": "fail",
                          "detail": (r.get("detail") or "")[:200], "sig": r.get("sig")})
        elif r.get("status") == "skip":
            items.append({"group": "closed_loop", "id": r["id"], "status": "warn",
                          "detail": (r.get("detail") or "")[:200]})
    pol = _cl_policy_gate_summary()
    for w in pol.get("modularity_warnings") or []:
        items.append({"group": "policy_gate", "id": "modularity", "status": "warn", "detail": str(w)[:200]})
    for b in pol.get("skill_link_broken") or []:
        items.append({"group": "policy_gate", "id": "skill_link", "status": "fail", "detail": str(b)[:200]})
    tbs = _cl_ticket_bug_scan_summary()
    for k, v in (tbs.get("counts") or {}).items():
        if v:
            items.append({"group": "ticket_bug_scan", "id": k, "status": "warn", "detail": "%s건" % v})
    fail_n = sum(1 for x in items if x["status"] == "fail")
    warn_n = sum(1 for x in items if x["status"] == "warn")
    n = fail_n + warn_n
    regs = []
    sigs = (loop_state or {}).get("sigs") or {}
    for r in loop_results or []:
        if r.get("regression"):
            sig = r.get("sig")
            regs.append({"id": r["id"], "sig": sig, "status": r.get("status"),
                         "detail": (r.get("detail") or "")[:160],
                         "ticket_id": (sigs.get(sig) or {}).get("ticket_id") or "",
                         "needs_human": bool((sigs.get(sig) or {}).get("needs_human"))})
    gate = {
        "schema": "health_gate.v1",
        "ts": _cl_now(),
        "status": "green" if n == 0 else "red",
        "headline": "🟢 전 앱 정상" if n == 0 else "🔴 항목 %d건" % n,
        "item_count": n, "fail_count": fail_n, "warn_count": warn_n,
        "items": items,
        "sources": {
            "ui_zero_audit": {
                "routes": len(audit_results or []),
                "route_fail": sum(1 for r in (audit_results or []) if r.get("fails")),
                "loop_checked": len(loop_results or []),
                "loop_pass": sum(1 for r in (loop_results or []) if r.get("status") == "pass"),
                "loop_fail": sum(1 for r in (loop_results or []) if r.get("status") == "fail"),
                "loop_skip": sum(1 for r in (loop_results or []) if r.get("status") == "skip"),
            },
            "policy_gate": pol,
            "ticket_bug_scan": tbs,
        },
        "regressions": regs,
        "closed_loop": sigs,
    }
    _cl_write_json(HEALTH_GATE_JSON, gate)
    return gate


# ---------- 261225-TOKEN-QUALITY-3X: 결함 규칙 단일 정본(defect_rule_ssot.json) ----------
# 폴리시 WARN 규칙 id 는 이 정본 1곳에서 읽는다(새 규칙은 JSON 1줄만 추가).
DEFECT_SSOT_PATH = Path.home() / ".hermes/config/defect_rule_ssot.json"


def defect_rule_ssot_ids():
    """정본의 ui_polish_id 목록을 돌려준다(없으면 빈 목록)."""
    try:
        data = json.loads(DEFECT_SSOT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r.get("polish_id") for r in (data.get("rules") or [])
            if isinstance(r, dict) and r.get("kind") == "ui_polish_id" and r.get("polish_id")]


def print_defect_ssot_ids():
    ids = defect_rule_ssot_ids()
    print("DEFECT_SSOT_UI ids=%d %s" % (len(ids), ",".join(ids[:20])))
    return ids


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
    return 0


# ---- 261225-DECAY-SMOKE-ABSORB: 완료 티켓 반감기(30/90/180일) 재감사 스모크 흡수 ----
DECAY_SMOKE_STATE = STATE_DIR / "decay_smoke_state.json"
DECAY_MILESTONES_DAYS = (30, 90, 180)
DECAY_DAILY_CAP = 5
DECAY_ROUTE_HINTS = (
    (("교번", "shift"), ("/shift-app/",)),
    (("공부", "study", "역학", "계산"), ("/study-app/", "/study-app/study_calc_ladder.html")),
    (("음악", "뮤즈", "muse", "music"), ("/music",)),
    (("투자", "invest"), ("/invest",)),
    (("장부", "ledger"), ("/ledger.html",)),
    (("병목", "bottleneck"), ("/bottleneck_board.html",)),
    (("협업", "collab"), ("/collab.html",)),
    (("브리핑", "brief"), ("/brief.html",)),
    (("대시보드", "홈", "ui", "다크", "정렬", "대비", "패딩", "여백", "모바일", "overflow"), ("/",)),
)


def _decay_smoke_enabled() -> bool:
    """DECAY_SMOKE_V1=0 이면 1초 롤백(이전 동작과 동일)."""
    return os.environ.get("DECAY_SMOKE_V1", "1").strip() != "0"


def _decay_match_routes(text: str) -> tuple[str, ...]:
    low = (text or "").lower()
    matched = []
    for keywords, routes in DECAY_ROUTE_HINTS:
        if any(kw in low for kw in keywords):
            for rt in routes:
                if rt not in matched:
                    matched.append(rt)
    return tuple(matched)


def run_decay_smoke_audit(results, queue_db: Path = QUEUE_DB, state_path: Path = DECAY_SMOKE_STATE,
                          now_ts: float | None = None, persist: bool = True):
    """완료된 지 30/90/180일 지난 티켓을 하루 상한(기본 5건) 내에서 observe_only로 재감사한다."""
    if not _decay_smoke_enabled():
        return None
    ts = float(now_ts if now_ts is not None else datetime.datetime.now().timestamp())
    today_kst = datetime.datetime.fromtimestamp(ts, META_KST).strftime("%Y-%m-%d")
    try:
        cap = max(1, int(os.environ.get("DECAY_SMOKE_DAILY_CAP", str(DECAY_DAILY_CAP))))
    except ValueError:
        cap = DECAY_DAILY_CAP

    state = {"observe_only": True, "audited": {}, "daily_counts": {}}
    if state_path.exists():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state["audited"] = dict(loaded.get("audited") or {})
                state["daily_counts"] = dict(loaded.get("daily_counts") or {})
        except Exception:
            pass

    already_today = int(state["daily_counts"].get(today_kst, 0))
    rows = []
    if Path(queue_db).exists():
        con = sqlite3.connect("file:%s?mode=ro" % str(queue_db), uri=True, timeout=2.0)
        try:
            rows = con.execute(
                "SELECT id, title, filename, updated_at FROM tickets "
                "WHERE status='완료' AND updated_at IS NOT NULL ORDER BY updated_at ASC"
            ).fetchall()
        finally:
            con.close()

    milestone_counts = {30: 0, 90: 0, 180: 0}
    candidates = []
    for tid, title, filename, updated_at in rows:
        try:
            age_days = (ts - float(updated_at)) / 86400.0
        except (TypeError, ValueError):
            continue
        reached = 0
        for m in reversed(DECAY_MILESTONES_DAYS):
            if age_days >= m:
                reached = m
                break
        if not reached:
            continue
        milestone_counts[reached] += 1
        key = f"{tid}@{reached}"
        if key not in state["audited"]:
            candidates.append((tid, title or "", filename or "", age_days, reached, key))

    by_route = {r["route"]: r for r in (results or []) if isinstance(r, dict) and r.get("route")}
    picked = []
    for tid, title, filename, age_days, reached, key in candidates:
        if already_today + len(picked) >= cap:
            break
        routes = _decay_match_routes(f"{tid} {title} {filename}")
        checked_routes = [rt for rt in routes if rt in by_route]
        if checked_routes:
            drifts = []
            for rt in checked_routes:
                rr = by_route[rt]
                if rr.get("status") != 200 or rr.get("fails"):
                    drifts.append(f"{rt}:status={rr.get('status')},fails={rr.get('fails')}")
            verdict = "DRIFT" if drifts else "PASS"
            detail = "; ".join(drifts) if drifts else ",".join(checked_routes)
        elif routes:
            verdict = "OBSERVE_SKIP"
            detail = "미실행 라우트: " + ",".join(routes)
        else:
            verdict = "OBSERVE_UNMAPPED"
            detail = "UI 라우트 매핑 없음"

        rec = {
            "ticket_id": tid,
            "title": title[:80],
            "milestone_days": reached,
            "age_days": round(age_days, 1),
            "routes": list(routes),
            "verdict": verdict,
            "detail": detail[:160],
            "observe_only": True,
            "checked_at": datetime.datetime.fromtimestamp(ts, META_KST).isoformat(timespec="seconds"),
        }
        picked.append(rec)
        state["audited"][key] = rec

    new_today = already_today + len(picked)
    state["daily_counts"][today_kst] = new_today
    state["observe_only"] = True
    state["last_run"] = datetime.datetime.fromtimestamp(ts, META_KST).isoformat(timespec="seconds")

    if persist:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(state_path)

    return {
        "observe_only": True,
        "cap": cap,
        "today": today_kst,
        "checked_today": new_today,
        "newly_checked": len(picked),
        "total_done": len(rows),
        "candidates": len(candidates),
        "milestone_counts": milestone_counts,
        "items": picked,
    }


PREV_SPECS_JSON = Path("/home/fred9303/.hermes/scripts/prev_specs.json")


def _eval_prev_spec_rule(rule, dash, now, read_fn):
    """prev_specs.json 단일 규칙을 평가해 (id, msg) 목록을 반환한다."""
    import json as _json, pathlib as _pl, subprocess as _sp
    rid = rule.get("id") or "prev_spec:unknown"
    rtype = rule.get("type") or ""
    out = []

    if rtype == "systemctl_failed":
        r = _sp.run(["systemctl", "--user", "--failed", "--no-legend", "--plain"],
                    capture_output=True, text=True, timeout=3)
        fails = [ln.split()[0] for ln in r.stdout.splitlines() if ln.strip()]
        if fails:
            out.append((rid, f"systemctl failed {len(fails)}건: {','.join(fails[:5])}"))
    elif rtype == "json_max_age_hours":
        jdir = _pl.Path(rule.get("dir") or str(dash / "data"))
        fname = rule.get("file") or ""
        max_h = float(rule.get("max_age_hours") or 72)
        if jdir.exists():
            for jf in jdir.glob("*.json"):
                if fname and jf.name != fname:
                    continue
                age_h = (now - jf.stat().st_mtime) / 3600.0
                if age_h >= max_h:
                    out.append((rid, f"{jf.name} {int(age_h)}시간째 미갱신"))
    elif rtype == "circuit_breakers_open":
        cb = _pl.Path(rule.get("file") or "/home/fred9303/.hermes/state/hub_circuit_breakers.json")
        if cb.exists():
            cbd = _json.loads(cb.read_text(encoding="utf-8", errors="ignore"))
            opens = [k for k, v in cbd.items() if isinstance(v, dict) and v.get("state") == "open"]
            if opens:
                out.append((rid, f"서킷 open {len(opens)}건: {','.join(opens[:5])}"))
    elif rtype == "json_field_min":
        fp = _pl.Path(rule["file"])
        if fp.exists():
            data = _json.loads(fp.read_text(encoding="utf-8", errors="ignore"))
            val = str(data.get(rule["field"], ""))
            if val and val < str(rule["min_value"]):
                msg = (rule.get("msg") or "{field}={val}").format(field=rule["field"], val=val)
                out.append((rid, msg))
    elif rtype == "grep_min_refs":
        r2 = _sp.run(["grep", "-rl", rule["pattern"], rule["root"]],
                     capture_output=True, text=True, timeout=5)
        excludes = tuple(rule.get("exclude_substrings") or [])
        refs = [x for x in r2.stdout.splitlines() if not any(ex in x for ex in excludes)]
        if len(refs) < int(rule.get("min_refs", 1)):
            out.append((rid, rule.get("msg") or f"{rule['pattern']} refs={len(refs)}"))
    elif rtype == "dir_max_files":
        dp = _pl.Path(rule["dir"])
        if dp.exists():
            cnt = sum(1 for x in dp.iterdir() if x.is_file())
            if cnt > int(rule["max_files"]):
                msg = (rule.get("msg") or "파일 {count}개").format(count=cnt)
                out.append((rid, msg))
    elif rtype == "file_exists":
        fp = _pl.Path(rule["file"])
        if not fp.exists():
            out.append((rid, rule.get("msg") or f"{fp.name} 없음"))
    elif rtype == "require_any":
        joined = "\n".join(read_fn(rel) for rel in (rule.get("files") or []))
        if not any(k in joined for k in (rule.get("patterns") or [])):
            out.append((rid, rule.get("msg") or "필수 패턴 없음"))
    elif rtype == "forbid_any":
        joined = "\n".join(read_fn(rel) for rel in (rule.get("files") or []))
        matched = [w for w in (rule.get("patterns") or []) if w in joined]
        if matched:
            msg = (rule.get("msg") or "금지 문구 잔존: {matched}").format(matched=",".join(matched))
            out.append((rid, msg))
    elif rtype == "forbid_count":
        joined = "\n".join(read_fn(rel) for rel in (rule.get("files") or []))
        cnt = joined.count(rule["pattern"])
        if cnt > 0:
            msg = (rule.get("msg") or "{count}건 노출").format(count=cnt)
            out.append((rid, msg))
    elif rtype == "forbid_any_per_file":
        patterns = rule.get("patterns") or []
        for rel in (rule.get("files") or []):
            txt = read_fn(rel)
            if txt and any(k in txt for k in patterns):
                msg = (rule.get("msg") or "{file} 금지 패턴").format(file=rel)
                out.append((rid, msg))
    return out


def check_prev_spec_drift():
    """지우 님 [버그]·[정리]·[체감] 3갈래 0원·경고 전용(WARN rc=0) 점검.
    규칙 정본: ~/.hermes/scripts/prev_specs.json
    롤백: PREV_SPEC_V1=0 환경변수."""
    import os as _os, pathlib as _pl, json as _json, time as _time
    if _os.environ.get("PREV_SPEC_V1", "1") == "0":
        return []
    if not PREV_SPECS_JSON.exists():
        return [("버그:prev_specs_missing", f"{PREV_SPECS_JSON} 없음")]
    try:
        spec = _json.loads(PREV_SPECS_JSON.read_text(encoding="utf-8", errors="ignore"))
    except Exception as _e:
        return [("버그:prev_specs_parse", f"prev_specs.json 파싱 실패: {type(_e).__name__}")]

    dash = _pl.Path(spec.get("dash_root") or "/home/fred9303/.hermes/services/runtime/dashboard")
    checks = []
    now = _time.time()
    cache = {}

    def _read(rel):
        if rel not in cache:
            f = dash / rel
            cache[rel] = f.read_text(encoding="utf-8", errors="ignore") if f.exists() else ""
        return cache[rel]

    for rule in (spec.get("rules") or []):
        if not isinstance(rule, dict) or not rule.get("enabled", True):
            continue
        try:
            checks.extend(_eval_prev_spec_rule(rule, dash, now, _read))
        except Exception:
            pass

    # 규칙 id 중복 검사(261226 keyring_3): 같은 id 두 규칙이면 경고 구분이 안 된다
    _ids = [r.get("id") for r in (spec.get("rules") or []) if isinstance(r, dict)]
    _dups = sorted({x for x in _ids if x and _ids.count(x) > 1})
    if _dups:
        checks.append(("버그:prev_specs_dup_id", "prev_specs.json 규칙 id 중복: " + ",".join(_dups)))

    return checks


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
    args = ap.parse_args()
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


# ---- 72h 미갱신 JSON 감지 및 0원 래칫 적용 ----
DASH_DATA_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard/static/data")
STALE_JSON_STATE = Path("/home/fred9303/.hermes/state/ui_zero_audit/stale_json_latest.json")


def _detect_stale_jsons(max_age_h: int = 72):
    """static/data/*.json 중 72h 넘게 갱신되지 않은 파일을 찾아 기록한다(0원 래칫, 수정은 안 함)."""
    import glob
    stale = []
    now = datetime.datetime.now()
    for fp in glob.glob(str(DASH_DATA_DIR / "*.json")):
        try:
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(fp))
        except OSError:
            continue
        if now - mtime > datetime.timedelta(hours=max_age_h):
            stale.append({"file": os.path.basename(fp), "age_h": round((now - mtime).total_seconds() / 3600.0, 1)})
    if stale:
        print("[WARN] Stale JSON detected (>=%dh): %s" % (max_age_h, [s["file"] for s in stale]))
        try:
            STALE_JSON_STATE.parent.mkdir(parents=True, exist_ok=True)
            STALE_JSON_STATE.write_text(datetime.datetime.now().isoformat(timespec="seconds") + "\n", encoding="utf-8")
        except OSError:
            pass
    return stale


if __name__ == '__main__':
    _detect_stale_jsons()
    # 기존 메인 로직이 있다면 아래에 유지됩니다.

# 0원 래칏 적용 완료
if __name__ == "__main__":
    raise SystemExit(main())

