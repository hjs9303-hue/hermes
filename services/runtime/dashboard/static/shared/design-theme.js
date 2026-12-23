/* ============================================================
   261217-DS01 · 공통 디자인 테마 모듈
   - 설정: AppShared.design.openSheet() / set('toss'|'default')
   - 저장: localStorage 'dt_theme', 'dt_mode'  (같은 주소의 모든 앱이 함께 쓴다)
   - 즉시 전환: html[data-dt], html[data-dt-mode] 만 바꾼다. 새로고침해도 유지.
   - iframe(투자·뉴스 앱 창) 안쪽까지 storage 이벤트 + 직접 호출로 전파.
   ============================================================ */
(function (global) {
  'use strict';
  /* 261217-DS03(keyring1)의 app-design.js 와 같은 페이지에 실릴 수 있어,
     두 번 실려도 한 번만 돌고, 그쪽 AppShared.design 은 건드리지 않는다. */
  if (global.__dtThemeLoaded) return;
  global.__dtThemeLoaded = true;
  var AppShared = global.AppShared = global.AppShared || {};
  var KEY = 'dt_theme', MODE_KEY = 'dt_mode';
  var NAME = 'toss', FALLBACK = 'default';
  /* 261222-UI-DESIGNMD1: awesome-design-md 프리셋 3종(기본 웜아이보리 유지, 선택 시에만 적용) */
  var PRESETS = ['toss', 'claude', 'linear', 'vercel'];
  var PRESET_BG = { toss:['#F2F4F6','#17171C'], claude:['#FAF9F5','#181715'], linear:['#F5F6F6','#0F1011'], vercel:['#FAFAFA','#0A0A0A'] };
  var root = document.documentElement;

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

  /* --- 지금 화면이 어두운지: 앱마다 다르게 표시하므로 아는 표시를 모두 본다 --- */
  function appSaysDark() {
    var h = root, b = document.body;
    if (h.getAttribute('data-theme') === 'dark') return true;
    if (h.getAttribute('data-ds-theme') === 'dark') return true;
    if (h.getAttribute('data-design') === 'dark') return true;
    if (b) {
      if (b.getAttribute('data-design') === 'dark') return true;
      if (b.getAttribute('data-theme') === 'dark') return true;
      if (b.classList.contains('light')) return false;
      if (b.classList.contains('dark')) return true;
    }
    return null;
  }
  function systemDark() {
    try { return !!(global.matchMedia && global.matchMedia('(prefers-color-scheme: dark)').matches); }
    catch (e) { return false; }
  }
  function resolveMode() {
    var m = lsGet(MODE_KEY, 'auto');
    if (m === 'light' || m === 'dark') return m;
    var said = appSaysDark();
    if (said !== null) return said ? 'dark' : 'light';
    return systemDark() ? 'dark' : 'light';
  }

  function current() {
    var v = lsGet(KEY, FALLBACK);
    return PRESETS.indexOf(v) >= 0 ? v : FALLBACK;
  }

  function apply() {
    var name = current();
    var mode = resolveMode();
    root.setAttribute('data-dt', name);
    root.setAttribute('data-dt-mode', mode);
    // 브라우저 UI 색(아이폰 상태바)도 배경에 맞춘다
    try {
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta && PRESET_BG[name]) meta.setAttribute('content', PRESET_BG[name][mode === 'dark' ? 1 : 0]);
    } catch (e) {}
    try {
      global.dispatchEvent(new CustomEvent('dt:change', { detail: { theme: name, mode: mode } }));
    } catch (e) {}
    return { theme: name, mode: mode };
  }

  function syncFrames() {
    try {
      for (var i = 0; i < global.frames.length; i++) {
        var w = global.frames[i];
        try {
          if (w.AppShared && w.AppShared.design && w.AppShared.design.apply) w.AppShared.design.apply();
          else if (w.document && w.document.documentElement) {
            w.document.documentElement.setAttribute('data-dt', current());
            w.document.documentElement.setAttribute('data-dt-mode', resolveMode());
          }
        } catch (e) { /* 다른 주소 프레임은 건드리지 않는다 */ }
      }
    } catch (e) {}
  }

  function set(name, mode) {
    var v = (PRESETS.indexOf(name) >= 0) ? name : FALLBACK;
    lsSet(KEY, v);
    if (mode) lsSet(MODE_KEY, (mode === 'light' || mode === 'dark') ? mode : 'auto');
    var out = apply();
    syncFrames();
    return out;
  }
  function setMode(m) { return set(current(), m); }

  /* --- 설정 시트 --- */
  var ui = { scrim: null, sheet: null, fab: null, lastFocus: null };

  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function refreshUI() {
    if (!ui.sheet) return;
    var t = current(), m = lsGet(MODE_KEY, 'auto');
    var btn = ui.sheet.querySelectorAll('[data-dt-theme]');
    for (var i = 0; i < btn.length; i++) {
      btn[i].setAttribute('aria-pressed', btn[i].getAttribute('data-dt-theme') === t ? 'true' : 'false');
    }
    var mb = ui.sheet.querySelectorAll('[data-dt-mode]');
    for (var j = 0; j < mb.length; j++) {
      mb[j].setAttribute('aria-pressed', mb[j].getAttribute('data-dt-mode') === m ? 'true' : 'false');
    }
  }

  function buildSheet() {
    if (ui.sheet) return;
    var scrim = el('div', 'dt-scrim');
    var sheet = el('div', 'dt-sheet');
    sheet.setAttribute('role', 'dialog');
    sheet.setAttribute('aria-modal', 'true');
    sheet.setAttribute('aria-label', '디자인 테마 설정');
    sheet.innerHTML =
      '<div class="dt-sheet-grip"></div>' +
      '<h2>디자인 테마</h2>' +
      '<p class="dt-sheet-lead">화면 분위기를 고르면 이 기기의 모든 앱에 함께 적용돼요.</p>' +
      '<div class="dt-field-label">디자인</div>' +
      '<div class="dt-opts">' +
      '  <button class="dt-opt" data-dt-theme="default" aria-pressed="false">기본<small>지금까지 쓰던 디자인</small></button>' +
      '  <button class="dt-opt" data-dt-theme="toss" aria-pressed="false">토스<small>카드·여백·숫자 강조</small></button>' +
      '  <button class="dt-opt" data-dt-theme="claude" aria-pressed="false">클로드<small>따뜻한 크림·코랄</small></button>' +
      '  <button class="dt-opt" data-dt-theme="linear" aria-pressed="false">리니어<small>차분한 보라·촘촘</small></button>' +
      '  <button class="dt-opt" data-dt-theme="vercel" aria-pressed="false">버셀<small>흑백·파란 링크</small></button>' +
      '</div>' +
      '<div class="dt-field-label">밝기</div>' +
      '<div class="dt-seg">' +
      '  <button data-dt-mode="auto" aria-pressed="false">기기 설정</button>' +
      '  <button data-dt-mode="light" aria-pressed="false">라이트</button>' +
      '  <button data-dt-mode="dark" aria-pressed="false">다크</button>' +
      '</div>' +
      '<p class="dt-sheet-note">바로 적용되고, 앱을 닫았다 열어도 그대로 남아요. 기본을 고르면 원래 디자인으로 돌아갑니다.</p>' +
      '<button class="dt-btn dt-btn--ghost dt-sheet-close" data-dt-close="1">닫기</button>';

    sheet.addEventListener('click', function (ev) {
      var t = ev.target.closest ? ev.target.closest('[data-dt-theme],[data-dt-mode],[data-dt-close]') : null;
      if (!t) return;
      if (t.hasAttribute('data-dt-theme')) { set(t.getAttribute('data-dt-theme')); refreshUI(); }
      else if (t.hasAttribute('data-dt-mode')) { setMode(t.getAttribute('data-dt-mode')); refreshUI(); }
      else closeSheet();
    });
    scrim.addEventListener('click', closeSheet);
    document.body.appendChild(scrim);
    document.body.appendChild(sheet);
    ui.scrim = scrim; ui.sheet = sheet;
    refreshUI();
  }

  function openSheet() {
    buildSheet();
    ui.lastFocus = document.activeElement;
    ui.scrim.classList.add('on');
    ui.sheet.classList.add('on');
    refreshUI();
    var first = ui.sheet.querySelector('[data-dt-theme="toss"]');
    if (first && first.focus) { try { first.focus({ preventScroll: true }); } catch (e) {} }
    document.addEventListener('keydown', onKey);
  }
  function closeSheet() {
    if (!ui.sheet) return;
    ui.scrim.classList.remove('on');
    ui.sheet.classList.remove('on');
    document.removeEventListener('keydown', onKey);
    if (ui.lastFocus && ui.lastFocus.focus) { try { ui.lastFocus.focus({ preventScroll: true }); } catch (e) {} }
  }
  function onKey(e) { if (e.key === 'Escape' && ui.sheet && ui.sheet.classList.contains('on')) closeSheet(); }

  /* 작은 버튼 하나로 모든 앱에서 같은 자리에서 연다 */
  function mountFab() {
    if (AppShared.design && AppShared.design.unified) return;
    if (ui.fab || root.hasAttribute('data-dt-nofab')) return;
    var b = el('button', 'dt-fab');
    b.type = 'button';
    b.setAttribute('aria-label', '디자인 테마 설정');
    b.title = '디자인 테마';
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<circle cx="12" cy="12" r="3.2"/><path d="M12 3.5v2M12 18.5v2M4.9 7.5l1.7 1M17.4 15.5l1.7 1M4.9 16.5l1.7-1M17.4 8.5l1.7-1"/></svg>';
    b.addEventListener('click', openSheet);
    document.body.appendChild(b);
    ui.fab = b;
  }

  /* 앱 안의 설정 칸에 직접 한 줄로 넣고 싶을 때: AppShared.design.mount(엘리먼트) */
  function mount(target, opts) {
    var host = typeof target === 'string' ? document.querySelector(target) : target;
    if (!host) return false;
    var row = el('div', 'dt-card dt-card--tight');
    row.style.margin = '0 0 12px';
    row.innerHTML = '<div class="dt-row"><div><b style="font-size:14px;font-weight:800;letter-spacing:-.02em">디자인 테마</b>' +
      '<div style="font-size:12.5px;color:var(--dt-ink2);margin-top:2px">카드·여백·숫자 강조를 바꿔요</div></div>' +
      '<button class="dt-btn" style="min-height:40px;padding:0 14px;font-size:13.5px" data-dt-open="1">고르기</button></div>';
    row.addEventListener('click', function (e) {
      if (e.target.closest && e.target.closest('[data-dt-open]')) openSheet();
    });
    host.insertBefore(row, host.firstChild);
    return true;
  }

  var api = {
    version: '1.0.0',
    NAME: NAME, PRESETS: PRESETS, KEY: KEY, MODE_KEY: MODE_KEY,
    get: current,
    mode: function () { return lsGet(MODE_KEY, 'auto'); },
    set: set,
    setMode: setMode,
    apply: apply,
    openSheet: openSheet,
    closeSheet: closeSheet,
    mount: mount,
    mountFab: mountFab,
    refresh: refreshUI
  };
  AppShared.tossTheme = api;
  /* DS03 모듈이 없을 때만 옛 이름을 쓴다(있으면 그쪽 것을 덮지 않는다). */
  if (!AppShared.design) AppShared.design = api;
  global.DesignTheme = api;

  /* --- 화면에 닿기 전에 바로 적용 --- */
  var qp = param('dt');
  var qm = param('dtm');
  if (qp) {
    // 검수용 주소(?dt=toss&dtm=dark)는 저장하지 않는다. dtsave=1 이면 저장한다.
    root.setAttribute('data-dt', PRESETS.indexOf(qp) >= 0 ? qp : FALLBACK);
    root.setAttribute('data-dt-mode', (qm === 'dark' || qm === 'light') ? qm : resolveMode());
    if (param('dtsave') === '1') { lsSet(KEY, qp); if (qm) lsSet(MODE_KEY, qm); }
  } else {
    apply();
  }

  function boot() {
    mountFab();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  /* --- 다른 탭·앱 창에서 바꾸면 따라간다 --- */
  global.addEventListener('storage', function (e) {
    if (!e.key || e.key === KEY || e.key === MODE_KEY) { apply(); refreshUI(); }
  });
  try {
    var mq = global.matchMedia('(prefers-color-scheme: dark)');
    var onMq = function () { if (lsGet(MODE_KEY, 'auto') === 'auto') { apply(); refreshUI(); } };
    if (mq.addEventListener) mq.addEventListener('change', onMq);
    else if (mq.addListener) mq.addListener(onMq);
  } catch (e) {}
  /* 앱이 스스로 밤/낮을 바꾸면(설정 화면) 따라간다 */
  try {
    if (global.MutationObserver) {
      var mo = new MutationObserver(function () {
        if (lsGet(MODE_KEY, 'auto') === 'auto') apply();
      });
      mo.observe(root, { attributes: true, attributeFilter: ['data-theme', 'data-ds-theme', 'data-design', 'class'] });
    }
  } catch (e) {}
})(window);
