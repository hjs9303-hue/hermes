/* common_ui_v2.js — 261223-DESIGN-002 [디자인·29탄]
   4대 앱(study·invest·music·collab) 단일 테마/스타일 코어 및 즉시 동기화
   - 롤백 가드: window.DESIGN_COMMON_V2 === '0' 또는 localStorage DESIGN_COMMON_V2 === '0'
     또는 <html data-design-common-v2="0"> 또는 ?design_v2=0 이면 비활성화(기존 화면 100% 유지).
   - 1곳에서 테마(warm-ivory|sepia|dark) 또는 5대 스타일(default|hig|notion|toss|linear|spotify)
     전환 시 localStorage + BroadcastChannel + StorageEvent + /api/layout/save 로 4대 앱 동시 반영. */
(function (global) {
  'use strict';
  if (global.__designCoreV2Loaded) return;
  global.__designCoreV2Loaded = true;

  var root = document.documentElement;
  var THEME_KEY = 'dv2_theme';
  var STYLE_KEY = 'dv2_style';
  var THEMES = ['warm-ivory', 'sepia', 'dark'];
  var STYLES = ['default', 'hig', 'notion', 'toss', 'linear', 'spotify'];
  var bc = null;
  try {
    if (typeof global.BroadcastChannel === 'function') {
      bc = new global.BroadcastChannel('design_v2_sync');
    }
  } catch (e) {}

  function lsGet(k, d) {
    try { var v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; }
  }
  function lsSet(k, v) {
    try { localStorage.setItem(k, String(v)); return true; } catch (e) { return false; }
  }
  function param(name) {
    try {
      var m = new RegExp('[?&]' + name + '=([^&#]*)').exec(global.location.search || '');
      return m ? decodeURIComponent(m[1]) : null;
    } catch (e) { return null; }
  }

  function isDisabled() {
    try {
      if (String(global.DESIGN_COMMON_V2) === '0') return true;
      if (root.getAttribute('data-design-common-v2') === '0') return true;
      if (lsGet('DESIGN_COMMON_V2', '') === '0') return true;
      if (param('design_v2') === '0') return true;
    } catch (e) {}
    return false;
  }

  function normTheme(t) {
    if (t === 'light' || t === 'white' || t === 'ivory' || t === 'warmivory') return 'warm-ivory';
    return THEMES.indexOf(t) >= 0 ? t : 'warm-ivory';
  }
  function normStyle(s) {
    return STYLES.indexOf(s) >= 0 ? s : 'default';
  }

  function applyState(theme, style, quiet) {
    if (isDisabled()) {
      root.removeAttribute('data-design-v2');
      root.removeAttribute('data-theme-v2');
      root.removeAttribute('data-style-v2');
      return null;
    }
    var t = normTheme(theme || lsGet(THEME_KEY, lsGet('pt_theme', 'warm-ivory')));
    var s = normStyle(style || lsGet(STYLE_KEY, 'default'));

    root.setAttribute('data-design-v2', '1');
    root.setAttribute('data-theme-v2', t);
    root.setAttribute('data-style-v2', s);

    /* 기존 앱 테마 속성과도 호환 유지 */
    if (t === 'dark') {
      root.setAttribute('data-theme', 'dark');
      root.setAttribute('data-dt-mode', 'dark');
    } else {
      if (root.getAttribute('data-theme') === 'dark') root.setAttribute('data-theme', 'light');
      root.setAttribute('data-dt-mode', 'light');
    }

    if (!quiet) {
      try {
        global.dispatchEvent(new CustomEvent('design-v2-change', { detail: { theme: t, style: s } }));
      } catch (e) {}
    }
    return { theme: t, style: s };
  }

  function syncServer(theme, style) {
    try {
      var payload = JSON.stringify({ theme_v2: theme, style_v2: style, theme: theme === 'dark' ? 'dark' : 'light' });
      var url = '/api/layout/save?global=' + encodeURIComponent(payload);
      if (typeof global.fetch === 'function') {
        global.fetch(url, { method: 'POST', credentials: 'same-origin' }).catch(function () {});
      }
    } catch (e) {}
  }

  function broadcast(theme, style) {
    if (bc) {
      try { bc.postMessage({ theme: theme, style: style }); } catch (e) {}
    }
  }

  function setTheme(theme, opts) {
    var t = normTheme(theme);
    var s = normStyle(lsGet(STYLE_KEY, 'default'));
    lsSet(THEME_KEY, t);
    lsSet('pt_theme', t === 'dark' ? 'dark' : 'warm-ivory');
    var res = applyState(t, s, false);
    if (!opts || !opts.localOnly) {
      broadcast(t, s);
      syncServer(t, s);
    }
    return res;
  }

  function setStyle(style, opts) {
    var t = normTheme(lsGet(THEME_KEY, 'warm-ivory'));
    var s = normStyle(style);
    lsSet(STYLE_KEY, s);
    var res = applyState(t, s, false);
    if (!opts || !opts.localOnly) {
      broadcast(t, s);
      syncServer(t, s);
    }
    return res;
  }

  function getState() {
    return {
      enabled: !isDisabled(),
      theme: normTheme(root.getAttribute('data-theme-v2') || lsGet(THEME_KEY, 'warm-ivory')),
      style: normStyle(root.getAttribute('data-style-v2') || lsGet(STYLE_KEY, 'default')),
      app: root.getAttribute('data-app') || 'unknown'
    };
  }

  /* 설정 1곳 공용 전환 모달 */
  function openSwitcher() {
    if (isDisabled()) return;
    var id = 'dv2-switcher-backdrop';
    var bd = document.getElementById(id);
    if (!bd) {
      bd = document.createElement('div');
      bd.id = id;
      bd.className = 'dv2-modal-backdrop';
      bd.setAttribute('role', 'dialog');
      bd.setAttribute('aria-modal', 'true');
      bd.setAttribute('aria-label', '공통 테마 및 디자인 설정');
      bd.innerHTML =
        '<div class="dv2-modal">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">' +
            '<strong style="font-size:16px">공통 디자인 설정 (4대 앱 동시 반영)</strong>' +
            '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-close style="min-height:36px;padding:0 12px">닫기 <span class="dv2-kbd">Esc</span></button>' +
          '</div>' +
          '<div style="margin-bottom:14px">' +
            '<div style="font-size:12px;font-weight:700;margin-bottom:6px">테마 (1~3 단축키)</div>' +
            '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-theme="warm-ivory">웜아이보리 <span class="dv2-kbd">1</span></button>' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-theme="sepia">세피아 <span class="dv2-kbd">2</span></button>' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-theme="dark">다크 <span class="dv2-kbd">3</span></button>' +
            '</div>' +
          '</div>' +
          '<div>' +
            '<div style="font-size:12px;font-weight:700;margin-bottom:6px">외부 디자인 5종 스타일</div>' +
            '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-style="default">통합 기본</button>' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-style="hig">Apple HIG</button>' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-style="notion">Notion/GoodNotes</button>' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-style="toss">Toss</button>' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-style="linear">Linear</button>' +
              '<button type="button" class="dv2-btn dv2-btn--ghost" data-dv2-style="spotify">Spotify</button>' +
            '</div>' +
          '</div>' +
        '</div>';
      document.body.appendChild(bd);

      bd.addEventListener('click', function (ev) {
        if (ev.target === bd || ev.target.closest('[data-dv2-close]')) {
          bd.hidden = true;
          return;
        }
        var tb = ev.target.closest('[data-dv2-theme]');
        if (tb) { setTheme(tb.getAttribute('data-dv2-theme')); return; }
        var sb = ev.target.closest('[data-dv2-style]');
        if (sb) { setStyle(sb.getAttribute('data-dv2-style')); return; }
      });

      document.addEventListener('keydown', function (ev) {
        if (bd.hidden) return;
        if (ev.key === 'Escape') bd.hidden = true;
        else if (ev.key === '1') setTheme('warm-ivory');
        else if (ev.key === '2') setTheme('sepia');
        else if (ev.key === '3') setTheme('dark');
      });
    }
    bd.hidden = false;
  }

  /* 다른 탭/앱에서 바뀌면 즉시 따라가기 */
  global.addEventListener('storage', function (e) {
    if (!e) return;
    if (e.key === THEME_KEY || e.key === STYLE_KEY) {
      applyState(lsGet(THEME_KEY, 'warm-ivory'), lsGet(STYLE_KEY, 'default'), true);
    }
  });
  if (bc) {
    bc.onmessage = function (ev) {
      if (ev && ev.data) applyState(ev.data.theme, ev.data.style, true);
    };
  }

  /* 초기 부팅 (즉시 적용 + 서버 저장값 동기화) */
  applyState(null, null, true);
  if (!isDisabled() && typeof global.fetch === 'function') {
    try {
      global.fetch('/api/layout/get', { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          var g = d && d.config && d.config.global;
          if (!g) return;
          if (!lsGet(THEME_KEY, '') && g.theme_v2) lsSet(THEME_KEY, normTheme(g.theme_v2));
          if (!lsGet(STYLE_KEY, '') && g.style_v2) lsSet(STYLE_KEY, normStyle(g.style_v2));
          applyState(null, null, true);
        })
        .catch(function () {});
    } catch (e) {}
  }

  /* 261223-DESIGN-001: [data-dv2-open] 버튼이면 공용 테마 전환기를 연다 */
  document.addEventListener('click', function (ev) {
    var t = ev.target && ev.target.closest ? ev.target.closest('[data-dv2-open]') : null;
    if (t) { ev.preventDefault(); openSwitcher(); }
  });

  /* 261223-DESIGN-001: 앱 설정의 테마 버튼(공부 set-theme / 교번 data-thm)을 공용 v2 테마로 잇는다 */
  var _THEME_MAP = { 'ivory': 'warm-ivory', 'white': 'warm-ivory', 'light': 'warm-ivory', 'warm-ivory': 'warm-ivory',
                     'sepia': 'sepia', 'dark': 'dark' };
  document.addEventListener('click', function (ev) {
    var t = ev.target && ev.target.closest ? ev.target.closest('[data-act="set-theme"][data-v], [data-thm]') : null;
    if (!t) return;
    var v = t.getAttribute('data-v') || t.getAttribute('data-thm') || '';
    if (!Object.prototype.hasOwnProperty.call(_THEME_MAP, v)) return;
    var mapped = _THEME_MAP[v];
    if (mapped !== lsGet(THEME_KEY, 'warm-ivory')) setTheme(mapped);
  });

  global.DesignCoreV2 = {
    version: '2.0.0',
    themes: THEMES.slice(),
    styles: STYLES.slice(),
    isDisabled: isDisabled,
    getState: getState,
    setTheme: setTheme,
    setStyle: setStyle,
    openSwitcher: openSwitcher,
    apply: applyState
  };
})(typeof window !== 'undefined' ? window : this);
