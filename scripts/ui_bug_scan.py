#!/usr/bin/env python3
"""Unified 0-token Playwright UI bug scanner with PER-APP domain checks
(shared standard: skills/ui-bug-scan/SKILL.md).
Whenever a new app-specific bug is found (broken album cover, lyric mismatch, SVG zero height,
shift NaN time, etc.), add it to APP_CHECKS below -> compound growth forever!
"""
import json, os, re, sys, time
from pathlib import Path
for _sp in ("/home/fred9303/.local/lib/python3.14/site-packages", "/home/fred9303/.hermes/venvs/ui-check/lib/python3.14/site-packages"):
    if os.path.isdir(_sp) and _sp not in sys.path:
        sys.path.insert(0, _sp)
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and os.path.isdir("/home/fred9303/.cache/ms-playwright"):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"
from playwright.sync_api import sync_playwright as _pw_ctx  # FW-001 helper

BASE = "http://127.0.0.1:8082"

def _fast_v1():
    """261228 UI_BUG_SCAN_FAST_V1: 탭(앱) 병렬 + 고정 대기 축소. 0 → 원래 순차 경로(1초 롤백)."""
    return os.getenv("UI_BUG_SCAN_FAST_V1", "1").strip() != "0"


def _fast_ms(fast_ms, slow_ms):
    return fast_ms if _fast_v1() else slow_ms


DEFAULT_APPS = ("/", "collab", "invest.html", "music.html", "study.html", "shift.html", "watch")
PUBLIC_APPS = ("music.html", "shift.html", "study.html", "watch")
_HERMES_HOME = Path(os.environ.get("HOME", "/home/fred9303")) / ".hermes"
if not (_HERMES_HOME / "scripts" / "ui_bug_scan.py").exists():
    _HERMES_HOME = Path("/home/fred9303/.hermes")
APPQA1_STATE = _HERMES_HOME / "state" / "appqa_appqa1.json"
APPQA4_STATE = _HERMES_HOME / "state" / "appqa_appqa4.json"
APPQA6_STATE = _HERMES_HOME / "state" / "appqa_appqa6.json"
APPQA6_LAYOUT_BASE = _HERMES_HOME / "state" / "appqa6_layout_baseline.json"

COMMON_JS = r"""() => {
  const vw = window.innerWidth, vh = window.innerHeight, sw = document.documentElement.scrollWidth;
  const fonts = new Set(), btnH = new Set();
  let realClipped = 0, tinyHtml = 0, dupFold = 0;
  let wordWrapBreak = 0, btnSizeOutOfRange = 0, gridMisaligned = 0;
  let deadButtons = 0, transparentOverlayBlock = 0, btnOverlapCard = 0;
  const inScrollX = (el) => {
    let p = el.parentElement;
    while (p && p !== document.body) {
      const ov = getComputedStyle(p).overflowX;
      if (ov === 'auto' || ov === 'scroll') return true;
      p = p.parentElement;
    }
    return false;
  };
  const btnRects = [];
  document.querySelectorAll('body *').forEach(el => {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return;
    const hasText = el.childNodes.length && [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (hasText && !el.closest('svg')) {
      const fs = parseFloat(cs.fontSize);
      fonts.add(Math.round(fs));
      if (fs < 10) tinyHtml++;
      if (r.height > fs * 2.6 && r.width < 48 && el.textContent.trim().length >= 3 && cs.whiteSpace !== 'nowrap') {
        wordWrapBreak++;
      }
    }
    if (el.tagName === 'BUTTON' || el.getAttribute('role') === 'button') {
      if (r.height < 80) btnH.add(Math.round(r.height));
      if (r.height > 0 && (r.height < 36 || r.height > 44) && r.height < 80) btnSizeOutOfRange++;
      if ((el.textContent || '').trim() === '접기') dupFold++;
      if (!el.disabled && cs.pointerEvents === 'none') deadButtons++;
      if (cs.position === 'fixed' || cs.position === 'absolute') btnRects.push(r);
    }
    if (r.right > vw + 1 && !inScrollX(el)) realClipped++;
    if ((cs.position === 'fixed' || cs.position === 'absolute') && parseFloat(cs.opacity || '1') === 0 && cs.pointerEvents !== 'none' && r.width > 80 && r.height > 80) {
      transparentOverlayBlock++;
    }
  });
  document.querySelectorAll('[style*="grid"], .grid').forEach(g => {
    const kids = [...g.children].filter(c => getComputedStyle(c).display !== 'none');
    if (kids.length >= 2) {
      const ys = kids.slice(0, 4).map(k => Math.round(k.getBoundingClientRect().top));
      if (Math.max(...ys) - Math.min(...ys) > 2 && Math.max(...ys) - Math.min(...ys) < 16) gridMisaligned++;
    }
  });
  document.querySelectorAll('.card, article').forEach(c => {
    const cr = c.getBoundingClientRect();
    if (!cr.width || !cr.height) return;
    for (const br of btnRects) {
      if (br.left < cr.right && br.right > cr.left && br.top < cr.bottom && br.bottom > cr.top) {
        btnOverlapCard++;
        break;
      }
    }
  });
  const navTabs = document.querySelectorAll('nav a, nav button, .bottom-nav a, .bottom-nav button, .tab-bar button').length;
  const mobile5TabCrowded = vw <= 400 && navTabs >= 5;
  const watch8BezelClip = vw === 480 && vh === 480 && sw > 480;
  const vscrollStuck = document.documentElement.scrollHeight > vh + 20 && getComputedStyle(document.body).overflowY === 'hidden' && getComputedStyle(document.documentElement).overflowY === 'hidden';
  const txt = document.body ? (document.body.innerText || '') : '';
  // Visual-polish ('투박함 감지기') 5 checks
  let textWalls = 0, tightPads = 0, flatBoxes = 0, lowContrast = 0;
  const parseRgb = (s) => (s.match(/\d+/g) || []).slice(0,3).map(Number);
  const lum = (r,g,b) => 0.2126*r + 0.7152*g + 0.0722*b;
  document.querySelectorAll('section, article, main > div, .card, p').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width < 120 || r.height < 28) return;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return;
    const ownTxt = (el.innerText || '').trim();
    const hasVis = !!el.querySelector('img, svg, canvas, button, .badge, .chip');
    if (ownTxt.length >= 400 && !hasVis) textWalls++;
    if (el.classList.contains('card') || el.tagName === 'SECTION') {
      const pL = parseFloat(cs.paddingLeft) || 0, pT = parseFloat(cs.paddingTop) || 0;
      if (pL < 8 && pT < 8) tightPads++;
      if ((cs.borderTopWidth === '0px' || cs.borderTopColor === 'rgba(0, 0, 0, 0)') && cs.boxShadow === 'none') flatBoxes++;
    }
    const fg = parseRgb(cs.color), bg = parseRgb(cs.backgroundColor);
    if (fg.length === 3 && bg.length === 3 && cs.backgroundColor !== 'rgba(0, 0, 0, 0)') {
      if (Math.abs(lum(...fg) - lum(...bg)) < 45 && ownTxt.length > 8) lowContrast++;
    }
  });
  const visCount = document.querySelectorAll('img, svg, canvas').length;
  const links = [...document.querySelectorAll('link[rel="stylesheet"]')].map(l => l.getAttribute('href') || '');

  // 261223-CORE-091: 개발자 디버그 문구, 하단 고정바 투명/배너 중복, 깨진 SVG, 거대 숫자, 500자 텍스트 벽
  const debugMatches = txt.match(/(?:\.py\b|READ_ONLY|부분 수정 적용됨|검증됨)/g) || [];
  let fixedBotTransparent = 0;
  document.querySelectorAll('body *').forEach(el => {
    const cs = getComputedStyle(el);
    if (cs.position !== 'fixed' || cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') === 0) return;
    const r = el.getBoundingClientRect();
    if (r.height < 28 || r.width < 160 || r.bottom <= vh - 160 || r.top <= vh * 0.5) return;
    const bg = cs.backgroundColor || '';
    const m = bg.match(/rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+(?:\s*,\s*([\d.]+))?\s*\)/);
    if (bg === 'transparent' || (m && m[1] !== undefined && parseFloat(m[1]) < 0.8)) {
      fixedBotTransparent++;
    }
  });
  const installBannerCount = [...document.querySelectorAll('[id*="install" i], [class*="install" i], [id*="pwa" i]')].filter(el => {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity || '1') > 0 && r.height > 10 && /설치|홈 화면/.test(el.innerText || '');
  }).length;
  const isElHidden = (el) => {
    for (let p = el; p && p !== document.body; p = p.parentElement) {
      if (getComputedStyle(p).display === 'none') return true;
    }
    return false;
  };
  const brokenZeroSvgs = [...document.querySelectorAll('svg')].filter(s => {
    const r = s.getBoundingClientRect();
    return (r.width === 0 || r.height === 0) && !isElHidden(s) && !s.closest('details:not([open])');
  }).length;
  const giantNumbers = [...document.querySelectorAll('body *')].filter(el => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    return parseFloat(cs.fontSize) > 72 && (el.innerText || '').trim().length > 0;
  }).length;
  const textWall500 = [...document.querySelectorAll('section, article, main > div, .card, p, div')].filter(el => {
    if (el.children.length > 3) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    const t = (el.innerText || '').trim();
    return t.length >= 500 && !t.includes('\n');
  }).length;

  // 261223-MUSIC-006 Rule 1: sticky/fixed 헤더·하단바 겹침 (overlap_fixed_bar)
  let overlapFixedBar = 0;
  const fixedTopRects = [], fixedBotRects = [];
  document.querySelectorAll('.hdr, .search-box, header, nav, .tabbar, .bottom-nav, .mini, [class*="sticky"]').forEach(el => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') === 0) return;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    if (cs.position === 'fixed' || cs.position === 'sticky' || el.classList.contains('hdr') || el.classList.contains('search-box')) {
      if (r.top < 200 && r.bottom < vh * 0.45) fixedTopRects.push(r);
      else if (r.bottom > vh - 220 && r.top > vh * 0.55) fixedBotRects.push(r);
    }
  });
  const scrollBox = document.querySelector('#view') || document.querySelector('main') || document.scrollingElement || document.body;
  if (scrollBox) {
    const topLimit = fixedTopRects.length ? Math.max(...fixedTopRects.map(r => r.bottom)) : 0;
    const botLimit = fixedBotRects.length ? Math.min(...fixedBotRects.map(r => r.top)) : vh;
    const kids = [...scrollBox.children].filter(c => {
      const cs = getComputedStyle(c);
      const r = c.getBoundingClientRect();
      return cs.display !== 'none' && cs.visibility !== 'hidden' && cs.position !== 'fixed' && r.height > 4 && r.width > 4;
    });
    if (kids.length && topLimit > 0) {
      const prevTop = scrollBox.scrollTop;
      scrollBox.scrollTop = 0;
      const firstR = kids[0].getBoundingClientRect();
      if (firstR.top < topLimit - 2) overlapFixedBar++;
      if (scrollBox.scrollHeight > scrollBox.clientHeight + 2) {
        scrollBox.scrollTop = scrollBox.scrollHeight;
        const lastR = kids[kids.length - 1].getBoundingClientRect();
        if (lastR.bottom > botLimit + 2) overlapFixedBar++;
      }
      scrollBox.scrollTop = prevTop;
    }
  }

  // 261223-MUSIC-006 Rule 2: 텍스트·배지 잘림 및 인접 img bbox 교차 (clipped_text)
  let clippedText = 0;
  document.querySelectorAll('.trend-badge, .badge, .rank, .chip, .sec-ttl, button').forEach(el => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    if (cs.textOverflow !== 'ellipsis' && cs.overflowX !== 'hidden' && el.scrollWidth > el.clientWidth + 2 && !inScrollX(el)) {
      clippedText++;
    }
    const row = el.closest('.row, .rk-row');
    if (row && (el.classList.contains('trend-badge') || el.classList.contains('rank'))) {
      const sibImg = row.querySelector('img, .thumb');
      if (sibImg) {
        const ir = sibImg.getBoundingClientRect();
        if (ir.width && ir.height && r.right > ir.left + 1 && r.left < ir.right - 1 && r.bottom > ir.top + 1 && r.top < ir.bottom - 1) {
          clippedText++;
        }
      }
    }
  });

  return {
    hscroll: sw > vw + 1,
    vscroll_stuck: vscrollStuck,
    real_clipped: realClipped,
    overlap_fixed_bar: overlapFixedBar,
    clipped_text: clippedText,
    word_wrap_break: wordWrapBreak,
    btn_size_out_of_range: btnSizeOutOfRange,
    grid_misaligned: gridMisaligned,
    dead_buttons: deadButtons,
    transparent_overlay_block: transparentOverlayBlock,
    btn_overlap_card: btnOverlapCard,
    watch8_bezel_clip: watch8BezelClip,
    mobile_5tab_crowded: mobile5TabCrowded,
    tiny_html: tinyHtml,
    font_count: fonts.size,
    btn_h_count: btnH.size,
    iso_raw_date: (txt.match(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/g) || []).length,
    dup_fold_btn: dupFold,
    has_shared_css: links.some(u => u.includes('hermes-paper-ui.css')) || !!document.querySelector('style[data-inline*="hermes-paper-ui.css"]'),
    debug_text_leak: debugMatches.length,
    debug_text_samples: [...new Set(debugMatches)].slice(0, 3),
    fixed_bot_transparent: fixedBotTransparent,
    install_banner_dup: installBannerCount >= 2,
    broken_zero_svgs: brokenZeroSvgs,
    giant_numbers: giantNumbers,
    text_wall_500: textWall500,
    polish: { text_walls: textWalls, tight_pads: tightPads, flat_boxes: flatBoxes, low_contrast: lowContrast, vis_elements: visCount },
  };
}"""

APP_CHECKS = {
    "music.html": r"""() => {
      const vh = window.innerHeight;
      const imgs = [...document.querySelectorAll('#view img, img')].filter(i => {
        const cs = getComputedStyle(i);
        return cs.display !== 'none' && cs.visibility !== 'hidden';
      });
      const brokenImgs = imgs.filter(i => {
        const src = i.getAttribute('src') || '';
        if (/cdn\.guyso\.me/i.test(src)) return true;
        const r = i.getBoundingClientRect();
        const inView = r.height > 0 && r.top < vh && r.bottom > 0;
        return src && i.complete && i.naturalWidth === 0 && (inView || i.getAttribute('loading') !== 'lazy');
      }).length;
      const missingAltSrc = imgs.filter(i => (i.getAttribute('src') || '').includes('undefined') || (i.getAttribute('src') || '').includes('null')).length;
      const txt = document.body ? (document.body.innerText || '') : '';
      const badLyrics = /가사\s*(불러오기\s*실패|오류|mismatch|undefined)/i.test(txt);

      // 261223-MUSIC-006 Rule 3 + CORE-091 #5: 차트·목록 상위 30곡+ 플레이스홀더/깨진 커버 전수 비율 (누락 > 10% 불합격)
      const thumbs = [...document.querySelectorAll('#view .row .thumb, #view .rk-row .thumb, #view .ex-alb-btn')];
      let missingCovers = 0;
      const checkThumbs = thumbs.slice(0, Math.max(thumbs.length, 30));
      checkThumbs.forEach(th => {
        const im = th.querySelector('img');
        if (!im) {
          if (th.querySelector('svg, .newalb-ic')) missingCovers++;
        } else {
          const src = im.getAttribute('src') || '';
          if (!src || /cdn\.guyso\.me/i.test(src) || src.includes('undefined') || src.includes('null') || (im.complete && im.naturalWidth === 0)) {
            missingCovers++;
          }
        }
      });
      const coverRatio = checkThumbs.length ? Number((missingCovers / checkThumbs.length).toFixed(3)) : 0;

      // 261223-MUSIC-006 Rule 4: 리스트 중복 항목 (duplicate_list_row)
      const artistMap = { "illit": "아일릿", "newjeans": "뉴진스", "ive": "아이브", "aespa": "에스파", "le sserafim": "르세라핌", "nmixx": "엔믹스", "rescene": "리센느", "day6": "데이식스", "bts": "방탄소년단", "iu": "아이유", "blackpink": "블랙핑크", "bestie": "베스티" };
      const normT = s => String(s || '').replace(/\s*\((?:feat|ft|with|prod)\.?\s+[^)]*\)/gi, '').replace(/\s+/g, ' ').trim().toLowerCase();
      const normA = s => {
        const a = String(s || '').replace(/\s*\([^)]*\)/g, '').split(/,|&|\bfeat\.?\b|\bft\.?\b/i)[0].replace(/\s+/g, ' ').trim().toLowerCase();
        return artistMap[a] || a.replace(/\s+/g, '');
      };
      let dupRows = 0;
      document.querySelectorAll('#view .list, #view .rank-list, #view .ex-bundle-list').forEach(list => {
        const seen = new Set();
        list.querySelectorAll(':scope > .row, :scope > .rk-row').forEach(row => {
          const tEl = row.querySelector('.title');
          const aEl = row.querySelector('.sub');
          if (!tEl) return;
          const k = normT(tEl.innerText) + '|' + normA(aEl ? (aEl.innerText || '').split('·')[0] : '');
          if (k !== '|') {
            if (seen.has(k)) dupRows++;
            else seen.add(k);
          }
        });
      });

      const dirtyTagRe = /(?:official\s*(?:music\s*)?video|가수확인필요|수트댄스|suit\s*dance|performance|퍼포먼스|예매\s*관심|관심\s*속|케이팝\s*트렌드|kpop\s*trend|하이라이트|한도초과|직캠|fancam|티저|teaser|속보|화제|근황|실시간\s*검색|검색어\s*순위|모아보기|몰아보기|됐다며|비주얼\s*쇼크|관심도)/i;
      let dirtyTitleTags = 0;
      document.querySelectorAll('#view .row .title, #view .rk-row .title, #view .row .sub, #fTitle, .mini-title').forEach(el => {
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden') return;
        if (dirtyTagRe.test(el.innerText || '')) dirtyTitleTags++;
      });
      const activeTitleEl = document.querySelector('#fTitle, .mini-title');
      const activeTitle = activeTitleEl ? (activeTitleEl.innerText || '').trim() : '';
      const playerSyncOk = (!activeTitle || activeTitle === '-') ? !badLyrics : (!badLyrics && !/undefined|null/i.test(activeTitle));

      return {
        total_imgs: imgs.length,
        broken_album_imgs: brokenImgs,
        bad_img_src: missingAltSrc,
        bad_lyrics_err: badLyrics,
        dirty_title_tags_cnt: dirtyTitleTags,
        player_sync_ok: playerSyncOk,
        cover_total: checkThumbs.length,
        missing_cover_cnt: missingCovers,
        missing_cover_ratio: coverRatio,
        missing_cover_warn: coverRatio > 0.10,
        missing_cover_fail: coverRatio > 0.10,
        duplicate_list_row: dupRows
      };
    }""",
    "invest.html": r"""() => {
      const txt = document.body ? (document.body.innerText || '') : '';
      const hasPlainCard = !!document.querySelector('#plain-4pillar-card, .plain-4pillar, [id*="plain"]');
      const zeroBuy = /0\.00\s*[→\-]\s*매수/.test(txt);
      const nanCount = (txt.match(/\bNaN\b/g) || []).length;
      const mCnt = txt.match(/오늘 10초 요약[^\n]*?(\d+)\s*종목/);
      const mDate = txt.match(/오늘 10초 요약[^\n]*?\((\d{4}-\d{2}-\d{2})\)/);
      const summaryTickerCnt = mCnt ? parseInt(mCnt[1], 10) : 0;
      const freshnessDate = mDate ? mDate[1] : '';
      return {
        has_top_card: hasPlainCard || txt.includes('오늘 10초 요약'),
        zero_buy_bug: zeroBuy,
        nan_count: nanCount,
        summary_ticker_count: summaryTickerCnt,
        freshness_date: freshnessDate,
        summary_match_ok: summaryTickerCnt > 0 && Boolean(freshnessDate),
      };
    }""",
    "study.html": r"""() => {
      const svgs = [...document.querySelectorAll('svg')];
      const isHidden = (el) => {
        for (let p = el; p && p !== document.body; p = p.parentElement) {
          if (getComputedStyle(p).display === 'none') return true;
        }
        return false;
      };
      const zeroSvgs = svgs.filter(s => s.getBoundingClientRect().height === 0 && !isHidden(s) && !s.closest('details:not([open])')).length;
      const txt = document.body ? (document.body.innerText || '') : '';
      const diffSourceBadges = [...document.querySelectorAll('.g50-diff, .g50-diff-l, [class*="source"], [data-diff]')].filter(el => {
        const cs = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0;
      }).length;
      let designToggleOverlap = 0;
      const toggles = [...document.querySelectorAll('.ds-fab, .ds-panel, #g50ThemeOpen0, [data-act="design-open"], [class*="slot-picker"]')].filter(el => {
        const cs = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        return cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity || '1') > 0 && r.width > 0 && r.height > 0;
      });
      if (toggles.length) {
        const textEls = [...document.querySelectorAll('p, h1, h2, h3, span, a, label')].filter(el => {
          const cs = getComputedStyle(el);
          const r = el.getBoundingClientRect();
          return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0 && (el.innerText || '').trim().length >= 2;
        }).slice(0, 120);
        for (const tg of toggles) {
          const a = tg.getBoundingClientRect();
          for (const te of textEls) {
            if (tg.contains(te) || te.contains(tg)) continue;
            const b = te.getBoundingClientRect();
            if (a.left < b.right - 2 && a.right > b.left + 2 && a.top < b.bottom - 2 && a.bottom > b.top + 2) {
              designToggleOverlap++;
              break;
            }
          }
        }
      }
      return {
        total_svgs: svgs.length,
        broken_zero_svgs: zeroSvgs,
        nan_count: (txt.match(/\bNaN\b/g) || []).length,
        diff_source_badge_cnt: diffSourceBadges,
        design_toggle_overlap: designToggleOverlap,
      };
    }""",
    "shift.html": r"""async () => {
      const txt = document.body ? (document.body.innerText || '') : '';
      const invalidDate = /Invalid\s*Date/i.test(txt);
      const nanCount = (txt.match(/\bNaN\b/g) || []).length;
      const toMin = (t) => {
        const p = String(t || '').trim().split(':');
        if (p.length < 2) return null;
        const h = Number(p[0]), m = Number(p[1]);
        return (isFinite(h) && isFinite(m)) ? h * 60 + m : null;
      };
      let dia = (typeof DIA_D !== 'undefined' && DIA_D) ? DIA_D : null;
      if (!dia) {
        try { const r = await fetch('/shift-app/dia.json', { cache: 'no-cache' }); if (r.ok) dia = await r.json(); } catch (e) {}
      }
      let diaLongWait = 0, diaDupTime = 0, diaBadTerminal = 0, diaSourceChecked = 0;
      if (dia && typeof dia === 'object') {
        for (const off of Object.keys(dia)) {
          for (const kind of Object.keys(dia[off] || {})) {
            for (const num of Object.keys(dia[off][kind] || {})) {
              const rec = dia[off][kind][num];
              if (!rec || !Array.isArray(rec.legs) || !rec.legs.length) continue;
              diaSourceChecked++;
              const base = toMin(rec.legs[0].dep) || 0;
              const legs = [];
              for (const l of rec.legs) {
                const d = toMin(l.dep), a = toMin(l.arr);
                if (d === null || a === null) continue;
                const dur = (a - d + 1440) % 1440, rdur = (d - a + 1440) % 1440;
                const swap = rdur < dur && rdur < 180;
                const st = swap ? a : d, en = swap ? d : a;
                let om = st - base; if (om < -360) om += 1440;
                legs.push({ board: !!l.board, from: swap ? l.toStation : l.fromStation, to: swap ? l.fromStation : l.toStation, start: st, end: en, off: om });
              }
              legs.sort((x, y) => x.off - y.off);
              const groups = []; let cur = null;
              for (const l of legs) { if (l.board || !cur) { cur = []; groups.push(cur); } cur.push(l); }
              const seenSt = new Set();
              const metaTxt = String(rec.title || '') + ' ' + String(rec.note || '');
              const allowJangsan = /장산입고|장산출고/.test(metaTxt);
              for (let i = 0; i < groups.length; i++) {
                const k = groups[i][0].off;
                if (seenSt.has(k)) diaDupTime++;
                seenSt.add(k);
                if (i < groups.length - 1) {
                  const last = groups[i][groups[i].length - 1];
                  const endOff = last.off + ((last.end - last.start + 1440) % 1440);
                  if (groups[i + 1][0].off - endOff >= 720) diaLongWait++;
                }
                if (!allowJangsan) {
                  const fs = groups[i][0].from, ts = groups[i][groups[i].length - 1].to;
                  if (['장산', '양산', '양산중앙'].includes(fs) && ['장산', '양산', '양산중앙'].includes(ts) && groups[i].length === 1) {
                    diaBadTerminal++;
                  }
                }
              }
            }
          }
        }
      }
      // 2호선 노선도 홀짝(상선=홀수, 하선=짝수) 및 라벨 겹침 검출
      let line2DirRev = 0, line2Overlap = 0;
      const l2Svg = document.querySelector('#line2Body svg');
      if (l2Svg) {
        const texts = [...l2Svg.querySelectorAll('text')].map(t => ({ txt: (t.textContent || '').trim(), r: t.getBoundingClientRect() })).filter(x => x.r.width > 0 && x.r.height > 0);
        const trainTexts = texts.filter(x => /^\d{4}$/.test(x.txt));
        for (const tt of trainTexts) {
          const n = parseInt(tt.txt, 10);
          const isOdd = n % 2 === 1;
          const cy = tt.r.top + tt.r.height / 2;
          const svgR = l2Svg.getBoundingClientRect();
          const relY = cy - svgR.top;
          // 상선(yUp ~72)은 홀수, 하선(yDown ~166)은 짝수
          if (isOdd && relY > 120) line2DirRev++;
          if (!isOdd && relY < 118) line2DirRev++;
        }
        for (let i = 0; i < texts.length; i++) {
          for (let j = i + 1; j < texts.length; j++) {
            const a = texts[i].r, b = texts[j].r;
            if (a.left < b.right - 2 && a.right > b.left + 2 && a.top < b.bottom - 2 && a.bottom > b.top + 2) {
              line2Overlap++;
            }
          }
        }
      }
      const noimgEl = document.querySelector('.noimg');
      const isOffDayView = !!(noimgEl && /휴무일이에요|비번이에요/.test(noimgEl.innerText || ''));
      let offDayWorkCardLeak = 0;
      if (isOffDayView) {
        document.querySelectorAll('.wcard').forEach(w => {
          const cs = getComputedStyle(w);
          const r = w.getBoundingClientRect();
          if (cs.display !== 'none' && cs.visibility !== 'hidden' && r.height > 0 && !w.closest('details:not([open])')) {
            offDayWorkCardLeak++;
          }
        });
      }
      return {
        invalid_date: invalidDate,
        nan_count: nanCount,
        has_shift_words: /출근|퇴근|교번|다이아/.test(txt),
        dia_source_checked: diaSourceChecked,
        off_day_work_card_leak: offDayWorkCardLeak,
        dia_long_wait_count: diaLongWait,
        dia_dup_time_count: diaDupTime,
        dia_bad_terminal_count: diaBadTerminal,
        line2_dir_reversal: line2DirRev,
        line2_label_overlap: line2Overlap,
      };
    }""",
    "/": r"""async () => {
      const se = document.scrollingElement || document.documentElement;
      let scrollBlocked = false;
      if (se.scrollHeight > se.clientHeight + 20) {
        const prev = se.scrollTop;
        se.scrollTo({ top: 80, behavior: 'instant' });
        if (se.scrollTop === prev && prev === 0) scrollBlocked = true;
        se.scrollTo({ top: prev, behavior: 'instant' });
      }
      const hdr = document.querySelector('header, .hdr, .top-bar');
      const header2RowBloat = hdr ? (hdr.getBoundingClientRect().height > 150) : false;
      const tabs = [...document.querySelectorAll('[role="tab"]')].filter(el => {
        const cs = getComputedStyle(el);
        const r = el.getBoundingClientRect();
        return !el.disabled && cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0;
      }).slice(0, 4);
      let tabDistinctOk = true;
      if (tabs.length >= 2) {
        const snaps = new Set();
        const orig = tabs.find(t => t.getAttribute('aria-selected') === 'true') || tabs[0];
        for (const t of tabs) {
          t.click();
          await new Promise(r => setTimeout(r, 80));
          snaps.add((document.body ? document.body.innerText : '').slice(0, 400));
        }
        if (orig) orig.click();
        tabDistinctOk = snaps.size >= 2;
      }
      let installableOk = false;
      const mf = document.querySelector('link[rel="manifest"]');
      if (mf && mf.getAttribute('href')) {
        try {
          const mr = await fetch(mf.getAttribute('href'), { cache: 'no-cache' });
          if (mr.ok) {
            const mj = await mr.json();
            installableOk = Boolean(mj && (mj.name || mj.short_name));
          }
        } catch (e) {}
      }
      let devAddrOk = false;
      try {
        const dr = await fetch('/', { cache: 'no-cache' });
        devAddrOk = dr.ok;
      } catch (e) {}
      return {
        scroll_blocked: scrollBlocked,
        header_2row_bloat: header2RowBloat,
        tab_distinct_ok: tabDistinctOk,
        installable_ok: installableOk,
        dev_addr_ok: devAddrOk,
      };
    }""",
    "collab": r"""() => {
      const se = document.scrollingElement || document.documentElement;
      let scrollBlocked = false;
      if (se.scrollHeight > se.clientHeight + 20) {
        const prev = se.scrollTop;
        se.scrollTo({ top: 80, behavior: 'instant' });
        if (se.scrollTop === prev && prev === 0) scrollBlocked = true;
        se.scrollTo({ top: prev, behavior: 'instant' });
      }
      const hdr = document.querySelector('header, .hdr, .top-bar');
      const header2RowBloat = hdr ? (hdr.getBoundingClientRect().height > 150) : false;
      return { scroll_blocked: scrollBlocked, header_2row_bloat: header2RowBloat };
    }""",
    "watch": r"""() => {
      const txt = document.body ? (document.body.innerText || '') : '';
      const sw = document.documentElement.scrollWidth;
      return { bezel_clip: sw > 480, nan_count: (txt.match(/\bNaN\b/g) || []).length, has_watch_text: /시계|교번|투자|공부|음악|관제/.test(txt) };
    }""",
}

SHAPE_JS = r"""() => {
  const vw = window.innerWidth, de = document.documentElement;
  const parse = c => { const m = (c||'').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/); if(!m) return null; return [+m[1],+m[2],+m[3], m[4]===undefined?1:+m[4]]; };
  const lum = rgb => { const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);}; return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2]); };
  const bgOf = el => { let c=el; while(c&&c.nodeType===1){ const p=parse(getComputedStyle(c).backgroundColor); if(p&&p[3]>0.1) return p; c=c.parentElement;} return [255,255,255,1]; };
  let contrastLow=0, contrastSevere=0, contrastChecked=0;
  const els=[...document.querySelectorAll('p,span,button,h1,h2,h3,a,label,li,td,th')].slice(0,120);
  for (const el of els){
    const st=getComputedStyle(el);
    if (st.display==='none'||st.visibility==='hidden') continue;
    const t=(el.innerText||'').trim(); if(t.length<2) continue;
    const fg=parse(st.color); if(!fg) continue;
    const a=lum(fg), b=lum(bgOf(el));
    const ratio=(Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
    contrastChecked++;
    const fs=parseFloat(st.fontSize)||14, fw=parseInt(st.fontWeight,10)||400;
    const th=(fs>=24||(fs>=18.66&&fw>=700))?3.0:4.5;
    if(ratio<th) contrastLow++;
    if(ratio<2.2) contrastSevere++;
  }
  let btnRatioBad=0, btnChecked=0;
  document.querySelectorAll('button,[role="button"],a.btn,.btn').forEach(b=>{
    const r=b.getBoundingClientRect(); if(!r.width||!r.height) return;
    const fs=parseFloat(getComputedStyle(b).fontSize)||14;
    btnChecked++;
    const ratio=r.height/fs;
    if (ratio<1.6 || ratio>4.5) btnRatioBad++;
  });
  const groups={};
  document.querySelectorAll('.badge,.chip,.rank,.trend-badge').forEach(el=>{
    const r=el.getBoundingClientRect(); if(!r.width||!r.height) return;
    const key=(el.className||'')+'|'+((el.parentElement&&el.parentElement.className)||'');
    (groups[key]=groups[key]||[]).push(Math.round(r.top));
  });
  let badgeInconsistent=0;
  Object.values(groups).forEach(arr=>{ if(arr.length>=3 && (Math.max(...arr)-Math.min(...arr))>24) badgeInconsistent++; });
  return {
    shape_contrast_checked: contrastChecked,
    shape_contrast_low: contrastLow,
    shape_contrast_severe: contrastSevere,
    shape_btn_checked: btnChecked,
    shape_btn_ratio_bad: btnRatioBad,
    shape_badge_groups: Object.keys(groups).length,
    shape_badge_inconsistent: badgeInconsistent,
    shape_hscroll: de.scrollWidth > vw + 1,
    shape_vw: vw,
    shape_dark: matchMedia('(prefers-color-scheme: dark)').matches,
  };
}"""


def _shape_pass(br, key, pg=None):
    """261224-5YR-APPQA1: 360·390 두 폭 + 라이트/다크에서 화면 모양 수치를 잰다.

    새 context 를 열지 않고 기존 페이지의 뷰포트·색재현 모드를 바꿔 잰다(빠르고 메모리 적게).
    """
    out = {}
    if pg is None:
        return out
    try:
        cur_vp = pg.viewport_size
    except Exception:
        cur_vp = None
    try:
        out["w390_light"] = pg.evaluate(SHAPE_JS)
        pg.set_viewport_size({"width": 360, "height": 844})
        pg.wait_for_timeout(_fast_ms(50, 120))
        out["w360_light"] = pg.evaluate(SHAPE_JS)
        pg.set_viewport_size({"width": 390, "height": 844})
        pg.emulate_media(color_scheme="dark")
        pg.wait_for_timeout(_fast_ms(50, 120))
        out["w390_dark"] = pg.evaluate(SHAPE_JS)
        pg.emulate_media(color_scheme="light")
        if cur_vp:
            pg.set_viewport_size(cur_vp)
    except Exception as e:
        out["err"] = str(e)[:80]
    return out


def _write_appqa1_state(res, ts):
    """261224-5YR-APPQA1: 화면 모양 탐지 결과를 지문과 함께 한 파일로 남긴다."""
    try:
        old = json.loads(APPQA1_STATE.read_text(encoding="utf-8")) if APPQA1_STATE.exists() else {}
    except Exception:
        old = {}
    fps = dict(old.get("fingerprints") or {})
    apps_out = {}
    detected = 0
    for app, d in (res or {}).items():
        s = d.get("shape") if isinstance(d, dict) else None
        if not isinstance(s, dict) or not s:
            continue
        agg = {}
        for name, v in s.items():
            if not isinstance(v, dict) or "err" in v:
                continue
            agg[name] = {k: v.get(k) for k in (
                "shape_contrast_checked", "shape_contrast_low", "shape_contrast_severe",
                "shape_btn_checked", "shape_btn_ratio_bad", "shape_badge_groups",
                "shape_badge_inconsistent", "shape_hscroll", "shape_dark")}
        apps_out[app] = agg
        cats = {
            "contrast_severe": sum(v.get("shape_contrast_severe") or 0 for v in agg.values()),
            "contrast_low": sum(v.get("shape_contrast_low") or 0 for v in agg.values()),
            "btn_ratio_bad": sum(v.get("shape_btn_ratio_bad") or 0 for v in agg.values()),
            "badge_inconsistent": sum(v.get("shape_badge_inconsistent") or 0 for v in agg.values()),
            "hscroll": sum(1 for v in agg.values() if v.get("shape_hscroll")),
        }
        for cat, n in cats.items():
            if n:
                detected += 1
                fp = f"{app}|{cat}"
                prev = fps.get(fp) or {}
                fps[fp] = {"app": app, "category": cat, "count": n,
                           "seen_at": ts, "hits": (prev.get("hits") or 0) + 1}
    payload = {
        "ts": ts,
        "kind": "appqa_appqa1_shape",
        "counts": {"detected": detected, "apps_scanned": len(apps_out),
                   "fingerprints": len(fps)},
        "apps": apps_out,
        "fingerprints": fps,
    }
    try:
        APPQA1_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = APPQA1_STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(APPQA1_STATE)
    except Exception:
        pass
    return payload


def _write_appqa4_state(res, ts):
    """261224-5YR-APPQA4: 5개 앱 핵심 내용 자동 탐지 결과를 지문과 함께 한 파일로 남긴다."""
    try:
        old = json.loads(APPQA4_STATE.read_text(encoding="utf-8")) if APPQA4_STATE.exists() else {}
    except Exception:
        old = {}
    fps = dict(old.get("fingerprints") or {})
    apps_out = {}
    detected = 0
    blocked = 0
    skipped = 0
    for app, d in (res or {}).items():
        if not isinstance(d, dict):
            continue
        if d.get("skipped"):
            skipped += 1
            continue
        ac = d.get("app_checks") if isinstance(d.get("app_checks"), dict) else {}
        if not ac:
            continue
        apps_out[app] = ac
        cats = {}
        if "music" in app:
            if ac.get("dirty_title_tags_cnt"):
                cats["dirty_title_tags"] = int(ac["dirty_title_tags_cnt"])
            if ac.get("player_sync_ok") is False:
                cats["player_sync_fail"] = 1
            if ac.get("bad_lyrics_err"):
                cats["bad_lyrics_err"] = 1
            if ac.get("missing_cover_fail"):
                cats["missing_cover_fail"] = int(ac.get("missing_cover_cnt") or 1)
        elif "shift" in app:
            if ac.get("off_day_work_card_leak"):
                cats["off_day_work_card_leak"] = int(ac["off_day_work_card_leak"])
            if ac.get("dia_long_wait_count"):
                cats["dia_long_wait"] = int(ac["dia_long_wait_count"])
            if ac.get("dia_dup_time_count"):
                cats["dia_dup_time"] = int(ac["dia_dup_time_count"])
            if ac.get("dia_bad_terminal_count"):
                cats["dia_bad_terminal"] = int(ac["dia_bad_terminal_count"])
            if ac.get("line2_dir_reversal"):
                cats["line2_dir_reversal"] = int(ac["line2_dir_reversal"])
            if ac.get("line2_label_overlap"):
                cats["line2_label_overlap"] = int(ac["line2_label_overlap"])
            if ac.get("invalid_date") or ac.get("nan_count"):
                cats["shift_invalid_or_nan"] = int(ac.get("nan_count") or 1)
        elif "study" in app:
            if ac.get("design_toggle_overlap"):
                cats["design_toggle_overlap"] = int(ac["design_toggle_overlap"])
            if ac.get("broken_zero_svgs"):
                cats["broken_zero_svgs"] = int(ac["broken_zero_svgs"])
        elif "invest" in app:
            if ac.get("zero_buy_bug"):
                cats["zero_buy_bug"] = 1
            if ac.get("summary_match_ok") is False:
                cats["summary_mismatch"] = 1
            if ac.get("nan_count"):
                cats["invest_nan"] = int(ac["nan_count"])
        elif app == "/":
            if ac.get("tab_distinct_ok") is False:
                cats["tab_not_distinct"] = 1
            if ac.get("installable_ok") is False:
                cats["installable_fail"] = 1
            if ac.get("dev_addr_ok") is False:
                cats["dev_addr_fail"] = 1
            if ac.get("scroll_blocked"):
                cats["scroll_blocked"] = 1
        elif "watch" in app:
            if ac.get("bezel_clip"):
                cats["watch_bezel_clip"] = 1
            if ac.get("nan_count"):
                cats["watch_nan"] = int(ac["nan_count"])
            if ac.get("has_watch_text") is False:
                cats["watch_no_text"] = 1
        elif "collab" in app:
            if ac.get("scroll_blocked"):
                cats["collab_scroll_blocked"] = 1
            if ac.get("header_2row_bloat"):
                cats["collab_header_bloat"] = 1
        for cat, n in cats.items():
            detected += 1
            fp = f"{app}|{cat}"
            prev = fps.get(fp) or {}
            if prev:
                skipped += 1
            fps[fp] = {
                "app": app,
                "category": cat,
                "count": n,
                "seen_at": ts,
                "hits": (prev.get("hits") or 0) + 1,
            }
        if d.get("fail_screenshot") or d.get("err"):
            blocked += 1

    z32_counts = {}
    try:
        z32 = json.loads((_HERMES_HOME / "state" / "zero_32_report.json").read_text(encoding="utf-8"))
        z32_counts = z32.get("counts") or {}
    except Exception:
        pass

    payload = {
        "ts": ts,
        "kind": "appqa_appqa4_content",
        "counts": {
            "detected": detected,
            "blocked": blocked,
            "skipped": skipped,
            "apps_scanned": len(apps_out),
            "fingerprints": len(fps),
        },
        "apps": apps_out,
        "fingerprints": fps,
        "existing_links": {
            "music": "zero_music_qa.py",
            "shift": "zero_shift_qa.py",
            "invest": "261223-QA-INVEST-01~05",
            "dashboard": "261224-5YR-ZERO10",
            "zero_32_counts": z32_counts,
        },
        "phone_eye_check": {
            "done": False,
            "reason": "폰 눈확인 미실시 (Playwright 390x844 자동 검수만 수행)",
        },
    }
    try:
        APPQA4_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = APPQA4_STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(APPQA4_STATE)
    except Exception:
        pass
    return payload


def _appqa6_enabled():
    """261224-5YR-APPQA6: 롤백 플래그 APPQA6_UNATTENDED_V1=0 이면 무인 집계를 끈다."""
    return os.getenv("APPQA6_UNATTENDED_V1", "1").strip() != "0"


_COMMON_SHAPE_PATTERNS = (
    "common_design_tokens.css",
    "hermes-paper-ui.css",
    "static/shared/",
    "static/css/",
    "ui_bug_scan.py",
)

_APP_FILE_MAP = (
    ("invest", "invest.html"),
    ("music", "music.html"),
    ("study", "study.html"),
    ("shift", "shift.html"),
    ("collab", "collab"),
    ("watch", "watch"),
    ("index", "/"),
)


def _resolve_changed_apps(changed_files):
    """261224-5YR-APPQA6: 바뀐 파일이 닿는 화면만 고르되 공통 모양이 닿으면 모든 앱을 함께 고른다."""
    files = [str(f).strip() for f in (changed_files or []) if str(f).strip()]
    if not files:
        return list(DEFAULT_APPS), False
    low_files = [f.lower() for f in files]
    if any(pat in f for f in low_files for pat in _COMMON_SHAPE_PATTERNS):
        return list(DEFAULT_APPS), True
    picked = []
    for f in low_files:
        for needle, app in _APP_FILE_MAP:
            if needle in f and app not in picked:
                picked.append(app)
    if not picked:
        return list(DEFAULT_APPS), False
    return picked, False


def _extract_layout_sig(pg):
    """261224-5YR-APPQA6: 승인된 버튼 배열·탭 순서를 비교하기 위한 경량 시그니처 추출."""
    try:
        return pg.evaluate("""() => {
            const vis = (el) => {
                const cs = getComputedStyle(el);
                const r = el.getBoundingClientRect();
                return !el.disabled && cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0;
            };
            const clean = (el) => (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 24);
            const tabs = [...document.querySelectorAll('[role="tab"], .tabbar button, .subnav button, .tabs button')]
                .filter(vis).map(clean).filter(Boolean).slice(0, 12);
            const buttons = [...document.querySelectorAll('button, [role="button"]')]
                .filter(vis).map(clean).filter(Boolean).slice(0, 20);
            return { tabs, buttons };
        }""") or {"tabs": [], "buttons": []}
    except Exception:
        return {"tabs": [], "buttons": []}


def _detect_layout_drift(base_sig, cur_sig):
    """261224-5YR-APPQA6: 고치기 전후 탭 순서·버튼 배열 이동 여부를 탐지한다."""
    if not isinstance(base_sig, dict) or not isinstance(cur_sig, dict):
        return {"drift": False, "tabs_moved": False, "buttons_moved": False}
    b_tabs = list(base_sig.get("tabs") or [])
    c_tabs = list(cur_sig.get("tabs") or [])
    b_btns = list(base_sig.get("buttons") or [])
    c_btns = list(cur_sig.get("buttons") or [])
    tabs_moved = bool(b_tabs and c_tabs != b_tabs)
    buttons_moved = bool(b_btns and c_btns != b_btns)
    return {
        "drift": bool(tabs_moved or buttons_moved),
        "tabs_moved": tabs_moved,
        "buttons_moved": buttons_moved,
        "base_tabs": b_tabs[:6],
        "cur_tabs": c_tabs[:6],
    }


def _compute_phone_eye_summary(nightly_data=None, done_data=None):
    """261224-5YR-APPQA6 / 261224-5YR-PHONE1: 자동 검수 뒤 폰 눈확인 잔여 건수를 예외로 분리한다."""
    if nightly_data is None:
        try:
            nightly_data = json.loads((_HERMES_HOME / "state" / "nightly_6app_qa.json").read_text(encoding="utf-8"))
        except Exception:
            nightly_data = {}
    if done_data is None:
        try:
            done_data = json.loads((_HERMES_HOME / "state" / "phone_eye_check_done.json").read_text(encoding="utf-8"))
        except Exception:
            done_data = {}
    apps = (nightly_data or {}).get("apps") or {}
    pending_apps = []
    done_apps = []
    for k, v in apps.items():
        name = (v or {}).get("name") or k
        if (done_data or {}).get(k) or (done_data or {}).get(name):
            done_apps.append(k)
        else:
            pending_apps.append(k)
    return {
        "pending_count": len(pending_apps),
        "done_count": len(done_apps),
        "pending_apps": pending_apps,
        "counted_as_done": False if pending_apps or not apps else True,
        "reason": "폰 눈확인 미완료 건은 예외로 분리하며 완료로 세지 않음" if pending_apps else "폰 눈확인 완료 또는 대상 없음",
    }


def _write_appqa6_state(res, ts, changed_meta=None):
    """261224-5YR-APPQA6: 야간회귀·바뀐범위·배열비교·폰눈확인예외·탐지/막음/건너뜀 횟수를 한곳에 모은다."""
    if not _appqa6_enabled():
        return None
    try:
        old = json.loads(APPQA6_STATE.read_text(encoding="utf-8")) if APPQA6_STATE.exists() else {}
    except Exception:
        old = {}
    try:
        lbase = json.loads(APPQA6_LAYOUT_BASE.read_text(encoding="utf-8")) if APPQA6_LAYOUT_BASE.exists() else {}
    except Exception:
        lbase = {}
    try:
        nightly = json.loads((_HERMES_HOME / "state" / "nightly_6app_qa.json").read_text(encoding="utf-8"))
    except Exception:
        nightly = {}
    try:
        meta_st = json.loads((_HERMES_HOME / "logs" / "meta_loop_qa" / "state.json").read_text(encoding="utf-8"))
    except Exception:
        meta_st = {}

    fps = dict(old.get("fingerprints") or {})
    detected = 0
    blocked = 0
    skipped = 0
    layout_drifts = 0
    drift_apps = {}
    lbase_updated = False

    for app, d in (res or {}).items():
        if not isinstance(d, dict):
            continue
        if d.get("skipped"):
            skipped += 1
            continue
        has_err = bool(d.get("err") or d.get("fail_screenshot") or d.get("console_err") or d.get("http_fail"))
        if has_err:
            blocked += 1
            detected += 1
            fp = f"{app}|scan_fail"
            prev = fps.get(fp) or {}
            if prev:
                skipped += 1
            fps[fp] = {"app": app, "category": "scan_fail", "count": 1, "seen_at": ts, "hits": (prev.get("hits") or 0) + 1}

        lsig = d.get("layout_sig")
        if isinstance(lsig, dict) and (lsig.get("tabs") or lsig.get("buttons")):
            if app not in lbase and not has_err:
                lbase[app] = {"tabs": lsig.get("tabs") or [], "buttons": lsig.get("buttons") or [], "saved_at": ts}
                lbase_updated = True
            elif app in lbase:
                dr = _detect_layout_drift(lbase[app], lsig)
                if dr["drift"]:
                    layout_drifts += 1
                    detected += 1
                    drift_apps[app] = dr
                    fp = f"{app}|layout_order_drift"
                    prev = fps.get(fp) or {}
                    if prev:
                        skipped += 1
                    fps[fp] = {"app": app, "category": "layout_order_drift", "count": 1, "seen_at": ts, "hits": (prev.get("hits") or 0) + 1}

    new_nightly_failures = []
    nightly_fails = 0
    for napp, nd in ((nightly.get("apps") or {}).items()):
        if isinstance(nd, dict) and nd.get("ok") is False:
            nightly_fails += 1
            fp = f"nightly|{napp}|fail"
            prev = fps.get(fp) or {}
            if prev:
                skipped += 1
            else:
                new_nightly_failures.append({"app": napp, "error_count": nd.get("error_count"), "overflow_px": nd.get("overflow_px")})
                detected += 1
            fps[fp] = {
                "app": napp,
                "category": "nightly_fail",
                "count": int(nd.get("error_count") or 1),
                "seen_at": nightly.get("ts") or ts,
                "hits": (prev.get("hits") or 0) + 1,
            }

    phone_exc = _compute_phone_eye_summary(nightly_data=nightly)
    shots_base_dir = _HERMES_HOME / "logs" / "meta_loop_qa" / "shots_baseline"
    baseline_shots_cnt = len(list(shots_base_dir.glob("*.png"))) if shots_base_dir.exists() else 0

    if lbase_updated:
        try:
            APPQA6_LAYOUT_BASE.parent.mkdir(parents=True, exist_ok=True)
            ltmp = APPQA6_LAYOUT_BASE.with_suffix(".json.tmp")
            ltmp.write_text(json.dumps(lbase, ensure_ascii=False, indent=1), encoding="utf-8")
            ltmp.replace(APPQA6_LAYOUT_BASE)
        except Exception:
            pass

    payload = {
        "ts": ts,
        "kind": "appqa_appqa6_unattended",
        "counts": {
            "detected": detected,
            "blocked": blocked,
            "skipped": skipped,
            "apps_scanned": len(res or {}),
            "fingerprints": len(fps),
            "nightly_fails": nightly_fails,
            "new_nightly_failures": len(new_nightly_failures),
            "layout_drifts": layout_drifts,
            "phone_eye_pending": phone_exc["pending_count"],
            "phone_eye_done": phone_exc["done_count"],
            "baseline_shots": baseline_shots_cnt,
            "meta_loop_tickets": len(meta_st.get("tickets") or {}),
        },
        "changed_scope": changed_meta or {"files": [], "common_shape": False, "apps": list((res or {}).keys())},
        "nightly_regression": {
            "source_ts": nightly.get("ts"),
            "passed": nightly.get("passed"),
            "total": nightly.get("total"),
            "fails": nightly.get("fails") or [],
            "new_failures": new_nightly_failures,
        },
        "layout_drift": drift_apps,
        "phone_eye_exception": phone_exc,
        "fingerprints": fps,
        "existing_links": {
            "NIGHTLY1": "261223-QA-NIGHTLY1 (nightly_6app_qa.json)",
            "PHONE1": "261224-5YR-PHONE1 (phone_eye_check_list.py)",
            "LOOP1": "261224-5YR-LOOP1 (appqa_compound5.json / meta_loop_qa)",
            "APPQA1": "appqa_appqa1.json",
            "APPQA4": "appqa_appqa4.json",
        },
    }
    try:
        APPQA6_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = APPQA6_STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(APPQA6_STATE)
    except Exception:
        pass
    return payload


FAIL_SHOT_DIR = Path("/tmp/ui_bug_scan_fail")


PROTECTED_APP_RE = re.compile(r"(?:^|/)(?:health|auth|login|secret|env)(?:\b|\.html|$)", re.I)

def _is_protected_app(app_key):
    return bool(PROTECTED_APP_RE.search(str(app_key or "").strip()))

def _extract_text_tree(pg, max_lines=40, max_chars=1200):
    """#8: 이미지 캡처 전 접근성 텍스트 트리를 우선 추출한다."""
    raw = ""
    try:
        raw = pg.locator("body").aria_snapshot(timeout=800) or ""
    except Exception:
        raw = ""
    if not raw.strip():
        try:
            raw = pg.evaluate("() => (document.body && document.body.innerText) ? document.body.innerText : ''") or ""
        except Exception:
            raw = ""
    lines = [ln.rstrip() for ln in str(raw).splitlines() if ln.strip()][:max_lines]
    tree = "\n".join(lines)[:max_chars]
    return tree, len(lines)

def _observe_idle_3s(pg, wait_ms=3000):
    """3초 무조작 관측: DOM 변이 횟수, CLS(레이아웃 흔들림), 무한 반복 애니메이션을 측정한다."""
    try:
        pg.evaluate("""() => {
            window.__idleScan = { mutations: 0, cls: 0, shifts: 0 };
            if (window.__idleMO) try { window.__idleMO.disconnect(); } catch (e) {}
            if (window.__idlePO) try { window.__idlePO.disconnect(); } catch (e) {}
            window.__idleMO = new MutationObserver(ms => { window.__idleScan.mutations += ms.length; });
            if (document.body) window.__idleMO.observe(document.body, { childList: true, subtree: true, attributes: true, characterData: true });
            try {
                window.__idlePO = new PerformanceObserver(list => {
                    for (const e of list.getEntries()) {
                        if (!e.hadRecentInput) { window.__idleScan.cls += e.value; window.__idleScan.shifts++; }
                    }
                });
                window.__idlePO.observe({ type: 'layout-shift' });
            } catch (e) {}
        }""")
        pg.wait_for_timeout(wait_ms)
        return pg.evaluate("""() => {
            if (window.__idleMO) try { window.__idleMO.disconnect(); } catch (e) {}
            if (window.__idlePO) try { window.__idlePO.disconnect(); } catch (e) {}
            const infAnim = (document.getAnimations ? document.getAnimations() : []).filter(a => {
                try { return a.playState === 'running' && a.effect && a.effect.getTiming && a.effect.getTiming().iterations === Infinity; }
                catch (e) { return false; }
            }).length;
            const s = window.__idleScan || { mutations: 0, cls: 0, shifts: 0 };
            const cls = Number((s.cls || 0).toFixed(4));
            return {
                idle_dom_mutations: s.mutations || 0,
                idle_dom_mutation_warn: (s.mutations || 0) > 30,
                cls_score: cls,
                layout_shifts: s.shifts || 0,
                cls_fail: cls > 0.01,
                infinite_animations: infAnim,
            };
        }""")
    except Exception:
        return {"idle_dom_mutations": 0, "idle_dom_mutation_warn": False, "cls_score": 0.0, "layout_shifts": 0, "cls_fail": False, "infinite_animations": 0}

def _check_interaction(pg):
    """클릭 전후 body 배경색·테마 속성·본문/활성 탭 변화 여부를 검증한다."""
    try:
        res = pg.evaluate("""() => {
            const sels = [
                '[data-theme-toggle]', '#themeBtn', '.theme-btn', 'button[aria-label*="테마"]', 'button[title*="테마"]',
                '.tabbar button:not(.on):not(.active)', '[role="tab"][aria-selected="false"]',
                '.subnav button:not(.on):not(.active)', '.tabs button:not(.on):not(.active)'
            ];
            let target = null, usedSel = '';
            for (const s of sels) {
                const cand = [...document.querySelectorAll(s)].find(el => {
                    const cs = getComputedStyle(el);
                    const r = el.getBoundingClientRect();
                    return !el.disabled && cs.display !== 'none' && cs.visibility !== 'hidden' && cs.pointerEvents !== 'none' && r.width > 0 && r.height > 0;
                });
                if (cand) { target = cand; usedSel = s; break; }
            }
            if (!target) return { interaction_checked: false, dead_interaction: false, interaction_target: null };
            const snap = () => {
                const h = document.documentElement;
                const m = document.querySelector('#view, main') || document.body;
                const act = document.querySelector('.tabbar .on, .tabbar .active, [role="tab"][aria-selected="true"], .subnav .on');
                return JSON.stringify({
                    bg: document.body ? getComputedStyle(document.body).backgroundColor : '',
                    bcls: document.body ? document.body.className : '',
                    hattr: [h.getAttribute('data-theme'), h.getAttribute('data-ds-theme'), h.getAttribute('data-design'), h.className].join('|'),
                    mtxt: m ? (m.innerText || '').slice(0, 240) : '',
                    atxt: act ? (act.innerText || '').trim() : ''
                });
            };
            const before = snap();
            target.click();
            return { before, usedSel, label: (target.innerText || target.getAttribute('aria-label') || usedSel).trim().slice(0, 32) };
        }""")
        if not res or res.get("interaction_checked") is False:
            return {"interaction_checked": False, "dead_interaction": False, "interaction_target": None}
        pg.wait_for_timeout(_fast_ms(60, 150))
        after = pg.evaluate("""() => {
            const h = document.documentElement;
            const m = document.querySelector('#view, main') || document.body;
            const act = document.querySelector('.tabbar .on, .tabbar .active, [role="tab"][aria-selected="true"], .subnav .on');
            return JSON.stringify({
                bg: document.body ? getComputedStyle(document.body).backgroundColor : '',
                bcls: document.body ? document.body.className : '',
                hattr: [h.getAttribute('data-theme'), h.getAttribute('data-ds-theme'), h.getAttribute('data-design'), h.className].join('|'),
                mtxt: m ? (m.innerText || '').slice(0, 240) : '',
                atxt: act ? (act.innerText || '').trim() : ''
            });
        }""")
        changed = (after != res.get("before"))
        return {"interaction_checked": True, "dead_interaction": not changed, "interaction_target": res.get("label")}
    except Exception:
        return {"interaction_checked": False, "dead_interaction": False, "interaction_target": None}

def _check_public_pii(pg, app_key):
    if app_key not in PUBLIC_APPS:
        return {"public_pii_leak": 0, "public_pii_samples": []}
    try:
        return pg.evaluate("""() => {
            const txt = document.body ? (document.body.innerText || '') : '';
            const m = txt.match(/(?:지우|유경|부전|7급|N100|NAS|\\.py\\b)/g) || [];
            return { public_pii_leak: m.length, public_pii_samples: [...new Set(m)].slice(0, 3) };
        }""")
    except Exception:
        return {"public_pii_leak": 0, "public_pii_samples": []}

def _is_scan_failed(d, errs, http_fails):
    """#15 + CORE-091: 치명 오류·레이아웃 붕괴·CLS·먹통 인터랙션·디버그/개인정보 노출 시 실패 판정."""
    if not isinstance(d, dict) or "err" in d:
        return True
    if errs or http_fails:
        return True
    ac = d.get("app_checks") if isinstance(d.get("app_checks"), dict) else {}
    return bool(
        d.get("hscroll")
        or d.get("vscroll_stuck")
        or d.get("dead_buttons", 0) > 0
        or d.get("transparent_overlay_block", 0) > 0
        or d.get("cls_fail")
        or d.get("dead_interaction")
        or d.get("debug_text_leak", 0) > 0
        or d.get("fixed_bot_transparent", 0) > 0
        or d.get("install_banner_dup")
        or d.get("broken_zero_svgs", 0) > 0
        or d.get("giant_numbers", 0) > 0
        or d.get("text_wall_500", 0) > 0
        or d.get("public_pii_leak", 0) > 0
        or ac.get("missing_cover_fail")
        or ac.get("dia_long_wait_count", 0) > 0
        or ac.get("dia_dup_time_count", 0) > 0
        or ac.get("scroll_blocked")
    )

def _honest_exit(res):
    # 261231-786 체크2: 스캔 실패 있어도 rc0 거짓통과 금지. 실패 앱 있으면 1, 본 앱 없으면 2(NOT_SEEN).
    # 롤백 UI_BUG_SCAN_HONEST_V1=0 (구 상시 rc0). JSON 본문은 그대로라 파싱 소비자는 무영향.
    if os.getenv('UI_BUG_SCAN_HONEST_V1', '1') == '0':
        return 0
    if not isinstance(res, dict) or not res:
        return 2
    scanned = [d for d in res.values() if isinstance(d, dict) and not d.get('skipped')]
    if not scanned:
        return 2
    for d in scanned:
        if _is_scan_failed(d, [], []) or (d.get('console_err') or 0) > 0 or (d.get('http_fail') or 0) > 0:
            return 1
    return 0

def _capture_fail_shot(pg, app_key):
    """#15: 실패 시에만 스크린샷을 저장하고 경로를 반환한다."""
    if _is_protected_app(app_key):
        return None
    try:
        FAIL_SHOT_DIR.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(app_key or "unknown")).strip("_") or "unknown"
        shot_path = FAIL_SHOT_DIR / f"{safe}.png"
        pg.screenshot(path=str(shot_path), full_page=False, timeout=int(os.environ.get("UIBUG_SHOT_TIMEOUT_MS", "5000" if _fast_v1() else "30000")))
        return str(shot_path)
    except Exception:
        return None

def _scan_page(pg, app_key, with_idle=False, with_text_tree=True):
    if with_text_tree:
        text_tree, text_lines = _extract_text_tree(pg)
    else:
        text_tree, text_lines = "", 0
    d = pg.evaluate(COMMON_JS)
    d["text_tree"] = text_tree
    d["text_tree_lines"] = text_lines
    if with_text_tree:
        d["layout_sig"] = _extract_layout_sig(pg)
    if with_idle:
        d.update(_observe_idle_3s(pg, wait_ms=_fast_ms(1000, 3000)))
    d.update(_check_public_pii(pg, app_key))
    if app_key in APP_CHECKS:
        d["app_checks"] = pg.evaluate(APP_CHECKS[app_key])
    return d

def run_shape_canary_self_test():
    """261224-5YR-APPQA1: 깨진 사례(저대비·버튼비율·가로넘침)에서 shape 탐지가 실제로 잡히는지 시험한다."""
    bad_html = """<!doctype html><html><body style="margin:0;background:#fff">
      <p style="color:#f2f2f2;font-size:14px">아주 옅은 글자 샘플입니다</p>
      <button style="height:12px;font-size:14px">작은 버튼</button>
      <div style="width:900px;height:10px;background:#eee"></div>
    </body></html>"""
    good_html = """<!doctype html><html><body style="margin:0;background:#fff">
      <p style="color:#111;font-size:16px">진한 글자 샘플입니다</p>
      <button style="height:40px;font-size:16px">정상 버튼</button>
    </body></html>"""
    out = {}
    with _pw_ctx() as pw:
        br = pw.chromium.launch(headless=True)
        ctx = br.new_context(viewport={"width": 390, "height": 844})
        pg = ctx.new_page()
        pg.set_content(bad_html)
        bad = pg.evaluate(SHAPE_JS)
        pg.set_content(good_html)
        good = pg.evaluate(SHAPE_JS)
        br.close()
    caught = (bad.get("shape_contrast_low", 0) > 0 or bad.get("shape_contrast_severe", 0) > 0
              or bad.get("shape_btn_ratio_bad", 0) > 0 or bad.get("shape_hscroll"))
    clean = not (good.get("shape_contrast_low") or good.get("shape_btn_ratio_bad") or good.get("shape_hscroll"))
    out = {"shape_canary_ok": bool(caught and clean), "bad": {k: bad.get(k) for k in
           ("shape_contrast_low", "shape_contrast_severe", "shape_btn_ratio_bad", "shape_hscroll")},
           "good_clean": clean}
    return out


def run_canary_self_test():
    """0건 의심 절차(카나리아 Self-Test): 고의 불량 1건+정상 1건을 주입해 검수기 검출력을 검증한다."""
    bad_html = """<!doctype html><html><body style="margin:0">
      <div id="box">READ_ONLY test.py 부분 수정 적용됨</div>
      <div style="font-size:80px">999</div>
      <svg width="0" height="0"></svg>
      <button class="theme-btn" style="height:40px" onclick="void(0)">테마</button>
    </body></html>"""
    good_html = """<!doctype html><html><body style="margin:0;background:#fff">
      <main style="padding:16px"><h1>정상 화면</h1><p>일반 안내 문구입니다.</p>
      <button class="theme-btn" style="height:40px" onclick="document.body.style.background='#111'">테마</button></main>
    </body></html>"""
    with _pw_ctx() as pw:
        br = pw.chromium.launch(headless=True)
        ctx = br.new_context(viewport={"width": 390, "height": 844})
        pg = ctx.new_page()
        pg.set_content(bad_html)
        bad_d = _scan_page(pg, "canary_bad", with_idle=False)
        bad_d.update(_check_interaction(pg))
        bad_failed = _is_scan_failed(bad_d, [], [])
        pg.set_content(good_html)
        good_d = _scan_page(pg, "canary_good", with_idle=False)
        good_d.update(_check_interaction(pg))
        good_failed = _is_scan_failed(good_d, [], [])
        br.close()
    return {
        "canary_ok": bool(bad_failed and not good_failed),
        "bad_detected": bad_failed,
        "good_passed": not good_failed,
        "bad_signals": {k: bad_d.get(k) for k in ("debug_text_leak", "giant_numbers", "broken_zero_svgs", "dead_interaction")},
    }

def run_appqa4_canary_self_test():
    """261224-5YR-APPQA4: 깨진 사례(음악 지저분한 태그·공부 디자인토글 겹침·교번 휴무 근무카드 노출) 검출 시험."""
    bad_music = '<!doctype html><html><body><div id="view"><div class="row"><div class="title">테스트곡 (Official Video)</div></div></div></body></html>'
    bad_study = '<!doctype html><html><body style="margin:0"><p style="position:fixed;top:10px;left:10px;width:100px;height:30px">본문 글자입니다</p><button id="g50ThemeOpen0" style="position:fixed;top:10px;left:10px;width:100px;height:30px">테마</button></body></html>'
    bad_shift = '<!doctype html><html><body><div class="noimg">휴무일이에요</div><div class="wcard" style="height:40px">식사·휴식</div></body></html>'
    with _pw_ctx() as pw:
        br = pw.chromium.launch(headless=True)
        ctx = br.new_context(viewport={"width": 390, "height": 844})
        pg = ctx.new_page()
        pg.set_content(bad_music)
        m_bad = pg.evaluate(APP_CHECKS["music.html"])
        pg.set_content(bad_study)
        st_bad = pg.evaluate(APP_CHECKS["study.html"])
        pg.set_content(bad_shift)
        sh_bad = pg.evaluate(APP_CHECKS["shift.html"])
        br.close()
    ok = bool(
        m_bad.get("dirty_title_tags_cnt", 0) > 0
        and st_bad.get("design_toggle_overlap", 0) > 0
        and sh_bad.get("off_day_work_card_leak", 0) > 0
    )
    return {
        "appqa4_canary_ok": ok,
        "music_dirty": m_bad.get("dirty_title_tags_cnt"),
        "study_overlap": st_bad.get("design_toggle_overlap"),
        "shift_off_leak": sh_bad.get("off_day_work_card_leak"),
    }


def run_appqa6_canary_self_test():
    """261224-5YR-APPQA6: 바뀐범위·전후배열이동·폰눈확인예외분리 검출 시험."""
    apps_single, common_single = _resolve_changed_apps(["services/runtime/dashboard/music.html"])
    apps_common, common_flag = _resolve_changed_apps(["static/shared/common_design_tokens.css"])
    scope_ok = (apps_single == ["music.html"] and not common_single
                and len(apps_common) == len(DEFAULT_APPS) and common_flag)

    html_before = '<!doctype html><html><body><div role="tablist"><button role="tab">홈</button><button role="tab">탐색</button><button role="tab">차트</button></div><button>저장</button><button>취소</button></body></html>'
    html_after = '<!doctype html><html><body><div role="tablist"><button role="tab">차트</button><button role="tab">홈</button><button role="tab">탐색</button></div><button>취소</button><button>저장</button></body></html>'
    with _pw_ctx() as pw:
        br = pw.chromium.launch(headless=True)
        ctx = br.new_context(viewport={"width": 390, "height": 844})
        pg = ctx.new_page()
        pg.set_content(html_before)
        sig_before = _extract_layout_sig(pg)
        pg.set_content(html_after)
        sig_after = _extract_layout_sig(pg)
        br.close()
    drift = _detect_layout_drift(sig_before, sig_after)
    drift_ok = bool(drift["drift"] and drift["tabs_moved"] and drift["buttons_moved"])

    phone = _compute_phone_eye_summary(
        nightly_data={"apps": {"invest": {"name": "투자"}, "music": {"name": "음악"}}},
        done_data={"music": True},
    )
    phone_ok = (phone["pending_count"] == 1 and phone["done_count"] == 1 and phone["counted_as_done"] is False)
    return {
        "appqa6_canary_ok": bool(scope_ok and drift_ok and phone_ok),
        "scope_ok": scope_ok,
        "drift_ok": drift_ok,
        "phone_ok": phone_ok,
    }


def _scan_apps_parallel(apps):
    """261228 UI_BUG_SCAN_FAST_V1: 앱(탭)마다 자식 프로세스 1개를 동시에 띄워 병렬 스캔.

    - 자식은 기존 단일앱 경로 그대로(UIBUG_CHILD=1 → state 기록은 부모만).
    - 탭별 안전 타임아웃: 전체 자식 예산 UIBUG_CHILD_TIMEOUT_S(기본 125초, 호출측 150초보다 짧게).
      넘으면 그 자식만 중단하고 {"err": "child_timeout"} 로 기록 → 전체는 정상 rc=0 완주.
    - 검출 로직·JS·결과 키는 한 줄도 바꾸지 않는다(같은 함수 그대로 실행).
    """
    import subprocess
    try:
        budget = float(os.environ.get("UIBUG_CHILD_TIMEOUT_S", "125"))
    except Exception:
        budget = 125.0
    child_env = dict(os.environ)
    child_env["UIBUG_CHILD"] = "1"
    me = os.path.abspath(__file__)
    # 270102 UIBUG_MAX_PARALLEL: 동시에 띄우는 브라우저 수 상한(기본 2). 롤백: UIBUG_MAX_PARALLEL=7
    try:
        max_par = int(os.environ.get("UIBUG_MAX_PARALLEL", "2"))
    except Exception:
        max_par = 2
    max_par = max(1, min(max_par, max(1, len(apps))))
    t0 = time.monotonic()
    out = {}
    for i in range(0, len(apps), max_par):
        batch = apps[i:i + max_par]
        procs = []
        for app in batch:
            try:
                p = subprocess.Popen([sys.executable, me, app], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, env=child_env)
                procs.append((app, p, None))
            except Exception as e:
                procs.append((app, None, {"err": "spawn_fail:" + str(e)[:60], "fail_screenshot": None}))
        for app, p, pre in procs:
            if p is None:
                out[app] = pre
                continue
            left = max(1.0, budget - (time.monotonic() - t0))
            try:
                so, se = p.communicate(timeout=left)
            except Exception:
                try:
                    p.kill()
                    p.communicate(timeout=5)
                except Exception:
                    pass
                out[app] = {"err": "child_timeout_%ss" % int(budget), "fail_screenshot": None}
                continue
            d = None
            for line in reversed((so or "").splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        d = json.loads(line)
                    except Exception:
                        d = None
                    break
            if isinstance(d, dict) and app in d:
                out[app] = d[app]
            elif isinstance(d, dict) and len(d) == 1:
                out[app] = list(d.values())[0]
            else:
                out[app] = {"err": "child_parse_fail rc=%s" % p.returncode, "stderr": (se or "")[-120:],
                            "fail_screenshot": None}
    return out


def main():
    _known = ("--self-test", "--json", "--changed")
    _unknown = [a for a in sys.argv[1:] if a.startswith("-") and a not in _known and not a.startswith("--changed=")]
    if "--help" in sys.argv or "-h" in sys.argv:
        print("usage: ui_bug_scan.py [--self-test] [--json] [--changed file1,file2] [app ...]")
        return
    if _unknown:
        print(json.dumps({"err": "unknown_flag", "flags": _unknown}, ensure_ascii=False))
        sys.exit(2)
    if "--self-test" in sys.argv:
        out = run_canary_self_test()
        try:
            out["shape_canary"] = run_shape_canary_self_test()
        except Exception as e:
            out["shape_canary"] = {"shape_canary_ok": False, "err": str(e)[:80]}
        try:
            out["appqa4_canary"] = run_appqa4_canary_self_test()
        except Exception as e:
            out["appqa4_canary"] = {"appqa4_canary_ok": False, "err": str(e)[:80]}
        try:
            out["appqa6_canary"] = run_appqa6_canary_self_test()
        except Exception as e:
            out["appqa6_canary"] = {"appqa6_canary_ok": False, "err": str(e)[:80]}
        print(json.dumps(out, ensure_ascii=False))
        sys.exit(0 if out.get("canary_ok") and out["shape_canary"].get("shape_canary_ok") and out["appqa4_canary"].get("appqa4_canary_ok") and out["appqa6_canary"].get("appqa6_canary_ok") else 1)
    raw_args = [a for a in sys.argv[1:] if a != "--json"]
    changed_files = []
    args = []
    i = 0
    while i < len(raw_args):
        if raw_args[i] == "--changed" and i + 1 < len(raw_args):
            changed_files.extend([x.strip() for x in raw_args[i + 1].split(",") if x.strip()])
            i += 2
        elif raw_args[i].startswith("--changed="):
            changed_files.extend([x.strip() for x in raw_args[i].split("=", 1)[1].split(",") if x.strip()])
            i += 1
        else:
            args.append(raw_args[i])
            i += 1
    changed_meta = None
    if args:
        apps = args
    elif changed_files and _appqa6_enabled():
        apps, common_shape = _resolve_changed_apps(changed_files)
        changed_meta = {"files": changed_files, "common_shape": common_shape, "apps": apps}
    else:
        apps = list(DEFAULT_APPS)
    if _fast_v1() and os.getenv("UIBUG_CHILD", "") != "1" and len(apps) > 1:
        res = _scan_apps_parallel(apps)
        try:
            _ts_now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            _write_appqa1_state(res, _ts_now)
            _write_appqa4_state(res, _ts_now)
            _write_appqa6_state(res, _ts_now, changed_meta=changed_meta)
        except Exception:
            pass
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(_honest_exit(res))
    res = {}
    with _pw_ctx() as pw:
        br = pw.chromium.launch(headless=True)
        ctx_mobile = br.new_context(viewport={"width": 390, "height": 844})
        ctx_watch = br.new_context(viewport={"width": 480, "height": 480})
        for app in apps:
            raw = app.lstrip("/")
            if not raw:
                key = ""
            elif "." not in raw and "/" not in raw and raw not in ("watch", "collab"):
                key = f"{raw}.html"
            else:
                key = raw
            if _is_protected_app(key):
                res[app] = {
                    "protected": True,
                    "skipped": True,
                    "reason": "sensitive_app_protected",
                    "text_tree": "[PROTECTED]",
                    "fail_screenshot": None,
                }
                continue
            if key in ("", "index.html"):
                app_key = "/"
            elif key in ("collab", "collab.html"):
                app_key = "collab"
            elif "music" in key:
                app_key = "music.html"
            else:
                app_key = key
            ctx = ctx_watch if key == "watch" or key.startswith("watch/") else ctx_mobile
            pg = ctx.new_page()
            errs, http_fails = [], []
            pg.on("pageerror", lambda e: errs.append(str(e)[:80]))
            pg.on("response", lambda r: http_fails.append(f"{r.status}:{r.url.split('/')[-1][:28]}") if r.status >= 400 else None)
            try:
                pg.goto(f"{BASE}/{key}", wait_until="domcontentloaded", timeout=int(os.environ.get("UIBUG_GOTO_TIMEOUT_MS", "60000" if _fast_v1() else "20000")))
                pg.locator("body").wait_for(state="attached", timeout=int(os.environ.get("UIBUG_BODY_WAIT_MS", "45000" if _fast_v1() else "10000")))  # 261227 slot4: 홈 / 간헐 5s->10s, UIBUG_BODY_WAIT_MS=5000 롤백
                if app_key == "music.html":
                    pg.evaluate("""() => {
                        document.querySelectorAll('.ob-back, .ob-sheet, .ob-modal, [role="dialog"]').forEach(e => {
                            if ((e.innerText || '').includes('취향')) e.remove();
                        });
                    }""")
                d = _scan_page(pg, app_key, with_idle=True)
                try:
                    d["shape"] = _shape_pass(br, key or "", pg)
                except Exception as e:
                    d["shape"] = {"err": str(e)[:80]}
                if app_key == "music.html":
                    tabs_out = {}
                    for tab_id, tab_label in [("home", "홈"), ("explore", "탐색"), ("chart", "차트"), ("video", "영상"), ("mymusic", "내 음악")]:
                        pg.evaluate(f"() => document.querySelector('.tabbar button[data-tab=\"{tab_id}\"]')?.click()")
                        pg.wait_for_timeout(_fast_ms(60, 150))
                        tabs_out[tab_label] = _scan_page(pg, app_key, with_idle=False, with_text_tree=False)
                    d["tabs"] = tabs_out
                    d["overlap_fixed_bar"] = sum(t.get("overlap_fixed_bar", 0) for t in tabs_out.values())
                    d["clipped_text"] = sum(t.get("clipped_text", 0) for t in tabs_out.values())
                    d["duplicate_list_row"] = sum(t.get("app_checks", {}).get("duplicate_list_row", 0) for t in tabs_out.values())
                d.update(_check_interaction(pg))
                d["console_err"] = len(errs)
                d["http_fail"] = len(http_fails)
                if http_fails:
                    d["http_fail_sample"] = http_fails[:3]
                d["fail_screenshot"] = _capture_fail_shot(pg, key or "index") if _is_scan_failed(d, errs, http_fails) else None
                res[app] = d
            except Exception as e:
                res[app] = {
                    "err": str(e)[:100],
                    "fail_screenshot": _capture_fail_shot(pg, key or "index"),
                }
            finally:
                pg.close()
        br.close()
    try:
        import time as _t
        _ts_now = _t.strftime("%Y-%m-%dT%H:%M:%S%z")
        if os.getenv("UIBUG_CHILD", "") != "1":
            _write_appqa1_state(res, _ts_now)
            _write_appqa4_state(res, _ts_now)
            _write_appqa6_state(res, _ts_now, changed_meta=changed_meta)
    except Exception:
        pass
    print(json.dumps(res, ensure_ascii=False))
    sys.exit(_honest_exit(res))

if __name__ == "__main__":
    main()
