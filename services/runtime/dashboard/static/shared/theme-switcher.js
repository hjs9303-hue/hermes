/* theme-switcher.js — 전 앱 공용 테마 전환기 (2026-12-22, 261222-UI-W1-TOK / keyring_3)
   짝: /static/shared/common_design_tokens.css
   - 기본값 warm-ivory, 야간 dark. localStorage 에 저장하고 다른 탭·iframe 에도 알린다.
   - 롤백 스위치: window.PAPER_THEME_V1 = '0' (또는 <html data-paper-theme-v1="0">) → 아무것도 하지 않는다.
   - 이 파일이 없어도 앱은 그대로 동작한다(테마만 안 바뀜). */
(function (global) {
  'use strict';
  if (global.__ptThemeLoaded) return;
  global.__ptThemeLoaded = true;

  var KEY = 'pt_theme';          /* warm-ivory | dark */
  var MODE_KEY = 'pt_mode';      /* auto | light | dark */
  var DEFAULT = 'warm-ivory';
  var THEMES = ['warm-ivory', 'dark'];
  var root = document.documentElement;
  var AppShared = global.AppShared = global.AppShared || {};

  function off() {
    try {
      if (String(global.PAPER_THEME_V1) === '0') return true;
      if (root.getAttribute('data-paper-theme-v1') === '0') return true;
    } catch (e) {}
    /* 이미 다른 테마 체계를 '실제로 고른' 상태면 양보한다 — 그쪽 선택을 우리가 덮어쓰지 않는다.
       design-theme.js 는 안 고른 상태를 data-dt="default" 로 두므로 그것까지 양보하진 않는다.
       (data-ds-theme 는 surface-mode 가 무조건 붙이는 값이라 판단 근거로 쓰지 않는다.) */
    try {
      var dt = root.getAttribute('data-dt');
      if (dt && dt !== 'default') return true;            /* shared/design-theme.css (toss) */
    } catch (e) {}
    return false;
  }
  function lsGet(k, d) { try { var v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } }
  function lsSet(k, v) { try { localStorage.setItem(k, String(v)); return true; } catch (e) { return false; } }
  function param(n) {
    try { var m = new RegExp('[?&]' + n + '=([^&#]*)').exec(global.location.search || ''); return m ? decodeURIComponent(m[1]) : null; }
    catch (e) { return null; }
  }
  function systemDark() {
    try { return !!(global.matchMedia && global.matchMedia('(prefers-color-scheme: dark)').matches); }
    catch (e) { return false; }
  }

  /* 화면이 지금 어둡다고 말하는지 (앱마다 표시가 다르다) */
  function appSaysDark() {
    var b = document.body;
    if (root.getAttribute('data-theme') === 'dark') return true;
    if (root.getAttribute('data-dt-mode') === 'dark') return true;
    if (root.getAttribute('data-ds-theme') === 'dark') return true;
    if (root.getAttribute('data-design') === 'dark') return true;
    if (b) {
      if (b.getAttribute('data-design') === 'dark') return true;
      if (b.getAttribute('data-theme') === 'dark') return true;
      if (b.classList.contains('dark')) return true;
      if (b.classList.contains('light')) return false;
    }
    return null;
  }

  /* 저장된 모드(auto/light/dark)를 실제 테마 이름으로 */
  function resolveTheme() {
    var mode = lsGet(MODE_KEY, 'auto');
    if (mode === 'light') return DEFAULT === 'dark' ? 'warm-ivory' : DEFAULT;
    if (mode === 'dark') return 'dark';
    var said = appSaysDark();
    if (said !== null) return said ? 'dark' : DEFAULT;
    return systemDark() ? 'dark' : DEFAULT;
  }

  function normalize(v) { return THEMES.indexOf(v) >= 0 ? v : null; }

  function apply(theme, quiet) {
    if (off()) return null;
    var t = normalize(theme) || resolveTheme();
    root.setAttribute('data-pt', t);
    /* 앱 자체 다크 표시도 같이 맞춰 준다(한 화면에 두 테마가 섞이지 않게) */
    if (t === 'dark') {
      if (root.hasAttribute('data-theme') || !root.hasAttribute('data-dt-mode')) root.setAttribute('data-theme', 'dark');
      root.setAttribute('data-dt-mode', 'dark');
    } else {
      if (root.getAttribute('data-theme') === 'dark') root.setAttribute('data-theme', 'light');
      root.setAttribute('data-dt-mode', 'light');
    }
    if (!quiet) {
      try {
        global.dispatchEvent(new CustomEvent('pt-theme-change', { detail: { theme: t } }));
      } catch (e) {}
    }
    return t;
  }

  function current() { return normalize(root.getAttribute('data-pt')) || resolveTheme(); }

  /* 바꾸고 저장. 다른 탭·iframe 에 알린다. */
  function set(theme) {
    var t = normalize(theme);
    if (!t) return current();
    lsSet(KEY, t);
    lsSet(MODE_KEY, t === 'dark' ? 'dark' : 'light');
    apply(t);
    try { global.dispatchEvent(new StorageEvent('storage', { key: KEY, newValue: t })); } catch (e) {}
    return t;
  }

  function toggle() { return set(current() === 'dark' ? 'warm-ivory' : 'dark'); }

  /* 첫 페인트 전에 한 번, 그리고 body 가 생기면 한 번 더(앱이 body 에 다크를 늦게 붙이는 경우 대비) */
  function boot() {
    if (off()) { root.removeAttribute('data-pt'); return; }
    var fromUrl = param('pt');
    apply(fromUrl ? normalize(fromUrl) : lsGet(KEY, null), true);
    if (document.body) apply(current(), true);
    else if (document.addEventListener) {
      document.addEventListener('DOMContentLoaded', function () { apply(current(), true); }, { once: true });
    }
    try {
      if (global.matchMedia) {
        var mq = global.matchMedia('(prefers-color-scheme: dark)');
        var onChange = function () { if (lsGet(MODE_KEY, 'auto') === 'auto') apply(null, true); };
        if (mq.addEventListener) mq.addEventListener('change', onChange);
        else if (mq.addListener) mq.addListener(onChange);
      }
    } catch (e) {}
  }

  boot();

  /* 다른 탭·iframe 에서 바뀌면 따라간다 */
  global.addEventListener('storage', function (e) {
    if (!e || e.key !== KEY) return;
    apply(e.newValue, true);
  });

  var api = { get: current, set: set, toggle: toggle, themes: THEMES.slice(), key: KEY, off: off, apply: apply };
  global.PaperTheme = api;
  AppShared.theme = AppShared.theme || api;
})(typeof window !== 'undefined' ? window : this);
