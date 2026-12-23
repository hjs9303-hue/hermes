/* shared_app_core.js — 4대 앱(교번·공부·MuseWave·8082) 공통 뼈대 (261218-46)
 *
 * 한 파일로 네 가지 공통 기능을 맡는다. 기존 app-core.js / app-settings.js / app-gesture.js /
 * app-design.js 는 그대로 두고, 그 위에 AppShared.core 를 덧붙인다(하위호환 유지).
 *
 *   ① 캐시          AppShared.cache  — 작은 JSON 의 TTL 캐시(localStorage), 실패하면 옛값,
 *                                       주소에 버전 붙이기, 새 서비스워커 막대
 *   ② 모바일 2줄    AppShared.mobile — [data-two-line] 에 2줄 제한 적용, 가로 넘침 픽셀 잽기
 *   ③ 팝업(다시 보지 않기) AppShared.notice — HermesDismiss 호환(같은 저장 키 hd_dismiss_*)
 *   ④ 에러 감지     AppShared.errors — window error / unhandledrejection 수집, 첫 오류에만 안내 막대
 *
 * 쓰는 법:
 *   AppShared.notice.show({id:'shift-guide', title:'안내', body:'...'});
 *   AppShared.cache.fetchJSON('/api/x', {cacheKey:'x', ttlMs:60000});
 *   AppShared.errors.list(); AppShared.errors.total;
 *
 * 지키는 선: 개인정보·PIN·내부 파일 이름을 화면에 쓰지 않는다. API 응답 전체를 오래 쌓지 않는다.
 */
(function (global) {
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};
  if (AppShared.core && AppShared.core.__installed) return;

  var VERSION = '1.0.0';
  var doc = global.document;

  function lsGet(k, fb) { try { var v = global.localStorage.getItem(k); return v == null ? fb : v; } catch (e) { return fb; } }
  function lsSet(k, v) { try { global.localStorage.setItem(k, String(v)); return true; } catch (e) { return false; } }
  function lsDel(k) { try { global.localStorage.removeItem(k); } catch (e) {} }
  function jsonGet(k, fb) { try { var raw = global.localStorage.getItem(k); return raw == null ? fb : JSON.parse(raw); } catch (e) { return fb; } }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function dateKey(d) { d = d || new Date(); return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
  function escHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function onReady(fn) {
    if (!doc) return;
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', fn);
    else fn();
  }

  /* ============================================================
   * ① 캐시 — localStorage TTL 캐시 + 옛값 살리기 + 주소 버전 + 새 버전 막대
   * ============================================================ */
  var CACHE_NS = 'ac.core.cache.';
  var cache = {};
  cache.ns = CACHE_NS;
  cache.key = function (name) { return CACHE_NS + String(name); };
  cache.get = function (name, fallback) {
    var rec = jsonGet(CACHE_NS + String(name), null);
    if (!rec || typeof rec !== 'object') return fallback;
    if (rec.exp && rec.exp > 0 && rec.exp < Date.now()) { lsDel(CACHE_NS + String(name)); return fallback; }
    return rec.value === undefined ? fallback : rec.value;
  };
  cache.peek = function (name, fallback) {
    var rec = jsonGet(CACHE_NS + String(name), null);
    if (!rec || typeof rec !== 'object' || rec.value === undefined) return fallback;
    return rec.value;
  };
  cache.set = function (name, value, ttlMs) {
    var rec = { v: 1, at: Date.now(), exp: ttlMs ? Date.now() + Math.max(0, Number(ttlMs) || 0) : 0, value: value };
    try { lsSet(CACHE_NS + String(name), JSON.stringify(rec)); } catch (e) {}
    return value;
  };
  cache.del = function (name) { lsDel(CACHE_NS + String(name)); };
  cache.clear = function () {
    try {
      var out = [], i, k;
      for (i = 0; i < global.localStorage.length; i++) {
        k = global.localStorage.key(i);
        if (k && k.indexOf(CACHE_NS) === 0) out.push(k);
      }
      for (i = 0; i < out.length; i++) global.localStorage.removeItem(out[i]);
      return out.length;
    } catch (e) { return 0; }
  };
  cache.purge = function () {
    var n = 0;
    try {
      var out = [], i, k, rec;
      for (i = 0; i < global.localStorage.length; i++) {
        k = global.localStorage.key(i);
        if (k && k.indexOf(CACHE_NS) === 0) out.push(k);
      }
      for (i = 0; i < out.length; i++) {
        rec = jsonGet(out[i], null);
        if (!rec || (rec.exp && rec.exp > 0 && rec.exp < Date.now())) { global.localStorage.removeItem(out[i]); n++; }
      }
    } catch (e) {}
    return n;
  };
  cache.bust = function (url) {
    url = String(url || '');
    if (!url) return url;
    if (/[?&]v=/.test(url)) return url;
    return url + (url.indexOf('?') >= 0 ? '&' : '?') + 'v=' + Date.now();
  };
  cache.fetchJSON = function (url, opts) {
    opts = opts || {};
    var ck = opts.cacheKey || String(url);
    var ttl = opts.ttlMs == null ? 60000 : opts.ttlMs;
    var force = !!opts.force;
    if (!force) {
      var hit = cache.get(ck, undefined);
      if (hit !== undefined) return Promise.resolve(hit);
    }
    var fopts = {}, k;
    for (k in opts) {
      if (Object.prototype.hasOwnProperty.call(opts, k) && k !== 'cacheKey' && k !== 'ttlMs' && k !== 'force') fopts[k] = opts[k];
    }
    if (!fopts.cache) fopts.cache = 'no-store';
    return global.fetch(url, fopts).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (data) {
      if (ttl > 0) cache.set(ck, data, ttl);
      return data;
    }).catch(function (err) {
      var old = cache.peek(ck, undefined);
      if (old !== undefined) return old;
      throw err;
    });
  };

  /* 새 버전(서비스워커) 막대 — pwa-install.js 가 이미 띄운 막대가 있으면 그걸 쓴다 */
  cache.showUpdateBar = function (reg, force) {
    var UPD_KEY = 'pwa.upd.dismissed.shared'; /* 261222-BOARD-FIX1 */
    if (!reg || !reg.waiting) { try { global.localStorage.removeItem(UPD_KEY); } catch (e) {} return null; }
    if (!doc || !doc.body) return null;
    try { if (!force && global.localStorage.getItem(UPD_KEY) === '1') return null; } catch (e) {}
    var b = doc.getElementById('pwa-upd');
    if (!b) {
      b = doc.getElementById('ac-upd');
      if (!b) {
        b = doc.createElement('div');
        b.id = 'ac-upd';
        b.innerHTML = '<span>새 버전이 준비됐어요</span><button type="button" class="ac-upd-go">새로고침</button><button type="button" class="ac-upd-x" aria-label="닫기">닫기</button>';
        doc.body.appendChild(b);
        b.querySelector('.ac-upd-go').addEventListener('click', function () {
          try { global.localStorage.setItem(UPD_KEY, '1'); } catch (e) {}
          b.classList.remove('on');
          var done = false;
          function go() { if (!done) { done = true; global.location.reload(); } }
          try { global.navigator.serviceWorker.addEventListener('controllerchange', go, { once: true }); } catch (e) {}
          try { if (reg.waiting) reg.waiting.postMessage({ type: 'SKIP_WAITING' }); } catch (e) {}
          setTimeout(go, 1500);
        });
        b.querySelector('.ac-upd-x').addEventListener('click', function () {
          try { global.localStorage.setItem(UPD_KEY, '1'); } catch (e) {}
          b.classList.remove('on');
        });
      }
      b.classList.add('on');
      return b;
    }
    b.classList.add('on');
    return b;
  };
  cache.registerSW = function (swUrl, scope) {
    if (!swUrl || !('serviceWorker' in global.navigator)) return Promise.resolve(null);
    var opts = scope ? { scope: scope } : undefined;
    return global.navigator.serviceWorker.register(swUrl, opts).then(function (reg) {
      cache.showUpdateBar(reg);
      try {
        reg.addEventListener('updatefound', function () {
          var w = reg.installing;
          if (!w) return;
          w.addEventListener('statechange', function () {
            if (w.state === 'installed' && global.navigator.serviceWorker.controller) { try { global.localStorage.removeItem('pwa.upd.dismissed.shared'); } catch (e) {} cache.showUpdateBar(reg, true); }
          });
        });
      } catch (e) {}
      return reg;
    }).catch(function () { return null; });
  };

  /* ============================================================
   * ② 모바일 2줄 — 2줄 제한 부품 + 가로 넘침 잽기
   * ============================================================ */
  var mobile = {};
  mobile.breakpoint = 480;
  mobile.isMobile = function () { return (global.innerWidth || 0) <= mobile.breakpoint; };
  mobile.overflowPx = function () {
    try {
      var d = doc.documentElement;
      var w = global.innerWidth || d.clientWidth || 0;
      var sw = d.scrollWidth || 0;
      return Math.max(0, sw - w);
    } catch (e) { return 0; }
  };
  mobile.applyTwoLine = function (root) {
    var scope = root || doc;
    if (!scope || !scope.querySelectorAll) return 0;
    var els = scope.querySelectorAll('[data-two-line], [data-app-2line]');
    for (var i = 0; i < els.length; i++) {
      els[i].classList.add('app-2line');
      els[i].setAttribute('data-app-2line', '1');
    }
    return els.length;
  };
  mobile.scan = function (root) { return mobile.applyTwoLine(root); };
  mobile.onOverflowChange = function (cb) {
    if (typeof cb !== 'function' || !global.addEventListener) return;
    var last = -1, t = null;
    function check() {
      var px = mobile.overflowPx();
      if (px !== last) { last = px; try { cb(px); } catch (e) {} }
    }
    global.addEventListener('resize', function () { clearTimeout(t); t = setTimeout(check, 120); });
    onReady(check);
  };

  /* ============================================================
   * ③ 팝업(다시 보지 않기) — HermesDismiss 와 같은 저장 키(hd_dismiss_*)를 쓴다
   * ============================================================ */
  var NOTICE_PREFIX = 'hd_dismiss_';
  var notice = {};

  notice.isDismissed = function (id) {
    if (!id) return false;
    try {
      var v = global.localStorage.getItem(NOTICE_PREFIX + id);
      if (!v) return false;
      if (v === 'forever') return true;
      return v === dateKey();
    } catch (e) { return false; }
  };
  notice.dismiss = function (id, mode) {
    if (!id) return;
    lsSet(NOTICE_PREFIX + id, mode === 'forever' ? 'forever' : dateKey());
  };
  notice.reset = function (id) { if (id) lsDel(NOTICE_PREFIX + id); };

  /* 기존 [data-dismiss-id] 요소에 '오늘 하루 보지 않기'·'다시 보지 않기' 버튼을 붙인다 */
  notice.attachControls = function (el) {
    if (!el || el.__hdAttached) return;
    var id = el.getAttribute && el.getAttribute('data-dismiss-id');
    if (!id) return;
    if (notice.isDismissed(id)) { el.style.display = 'none'; return; }
    el.__hdAttached = true;
    var bar = doc.createElement('div');
    bar.className = 'ac-note-bar';
    bar.style.cssText = 'display:flex;gap:8px;justify-content:flex-end;margin-top:6px;font-size:12px;opacity:.88;';
    var bToday = doc.createElement('button');
    bToday.type = 'button'; bToday.className = 'ac-note-btn ac-note-today'; bToday.textContent = '오늘 하루 보지 않기';
    var bForever = doc.createElement('button');
    bForever.type = 'button'; bForever.className = 'ac-note-btn ac-note-forever'; bForever.textContent = '다시 보지 않기';
    [bToday, bForever].forEach(function (b) {
      b.style.cssText = 'border:1px solid currentColor;background:transparent;color:inherit;border-radius:6px;padding:3px 8px;cursor:pointer;';
    });
    bToday.addEventListener('click', function () { notice.dismiss(id, 'today'); el.style.display = 'none'; });
    bForever.addEventListener('click', function () { notice.dismiss(id, 'forever'); el.style.display = 'none'; });
    bar.appendChild(bToday); bar.appendChild(bForever); el.appendChild(bar);
  };
  notice.scan = function (root) {
    var scope = root || doc;
    if (!scope || !scope.querySelectorAll) return;
    var els = scope.querySelectorAll('[data-dismiss-id]');
    for (var i = 0; i < els.length; i++) notice.attachControls(els[i]);
  };
  /* 한 줄 안내 배너 — 기존 dismiss-notice.js 의 showBanner 와 같은 모양 */
  notice.showBanner = function (opts) {
    if (!opts || !opts.id || notice.isDismissed(opts.id) || !doc || !doc.body) return null;
    var box = doc.createElement('div');
    box.className = 'ac-banner';
    box.setAttribute('data-dismiss-id', opts.id);
    box.style.cssText = 'margin:8px 12px;padding:10px 12px;border-radius:10px;border:1px solid rgba(128,128,128,.35);background:rgba(128,128,128,.08);font-size:13px;line-height:1.45;';
    var h = doc.createElement('div'); h.style.fontWeight = '700'; h.textContent = opts.title || '안내';
    var p = doc.createElement('div'); p.textContent = opts.body || '';
    box.appendChild(h); box.appendChild(p);
    doc.body.insertBefore(box, doc.body.firstChild);
    notice.attachControls(box);
    return box;
  };

  var noteState = { el: null, timer: null };
  notice.close = function () {
    clearTimeout(noteState.timer);
    if (noteState.el && noteState.el.parentNode) noteState.el.parentNode.removeChild(noteState.el);
    noteState.el = null;
  };
  /* 팝업 하나 — opts: {id, title, body, actionLabel, onAction, autoCloseMs, dismissible} */
  notice.show = function (opts) {
    opts = opts || {};
    if (opts.id && notice.isDismissed(opts.id)) return null;
    if (!doc || !doc.body) return null;
    notice.close();

    var el = doc.createElement('div');
    el.id = 'ac-note';
    el.className = 'ac-note on';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-live', 'polite');
    el.setAttribute('data-notice-id', opts.id || '');

    var head = doc.createElement('div'); head.className = 'ac-note-h';
    var title = doc.createElement('b'); title.className = 'ac-note-title'; title.textContent = opts.title || '안내';
    var x = doc.createElement('button'); x.type = 'button'; x.className = 'ac-note-x'; x.setAttribute('aria-label', '닫기'); x.textContent = '✕';
    head.appendChild(title); head.appendChild(x);

    var body = doc.createElement('div'); body.className = 'ac-note-b';
    if (opts.bodyHtml != null) body.innerHTML = String(opts.bodyHtml); else body.textContent = opts.body || '';

    var acts = doc.createElement('div'); acts.className = 'ac-note-acts';
    if (opts.actionLabel !== false) {
      var main = doc.createElement('button');
      main.type = 'button'; main.className = 'ac-note-btn ac-note-main';
      main.textContent = opts.actionLabel || '확인';
      main.addEventListener('click', function () {
        try { if (typeof opts.onAction === 'function') opts.onAction(); } catch (e) {}
        notice.close();
      });
      acts.appendChild(main);
    }
    if (opts.dismissible !== false && opts.id) {
      var today = doc.createElement('button');
      today.type = 'button'; today.className = 'ac-note-btn ac-note-today'; today.textContent = '오늘 하루 보지 않기';
      today.addEventListener('click', function () { notice.dismiss(opts.id, 'today'); notice.close(); });
      var forever = doc.createElement('button');
      forever.type = 'button'; forever.className = 'ac-note-btn ac-note-forever'; forever.textContent = '다시 보지 않기';
      forever.addEventListener('click', function () { notice.dismiss(opts.id, 'forever'); notice.close(); });
      acts.appendChild(today); acts.appendChild(forever);
    }
    x.addEventListener('click', function () { notice.close(); });

    el.appendChild(head); el.appendChild(body);
    if (acts.childNodes.length) el.appendChild(acts);
    doc.body.appendChild(el);
    noteState.el = el;
    if (opts.autoCloseMs) noteState.timer = setTimeout(notice.close, Number(opts.autoCloseMs) || 0);
    return { el: el, close: notice.close };
  };

  /* 기존 dismiss-notice.js 와 같은 API — 화면이 이미 HermesDismiss 를 불러도 이 한 벌만 쓴다 */
  var compatDismiss = {
    isDismissed: function (id) { return notice.isDismissed(id); },
    dismiss: function (id, mode) { notice.dismiss(id, mode); },
    reset: function (id) { notice.reset(id); },
    attachControls: function (el) { notice.attachControls(el); },
    scan: function () { notice.scan(); },
    showBanner: function (opts) { return notice.showBanner(opts); }
  };

  /* ============================================================
   * ④ 에러 감지 — window error / unhandledrejection 을 한 곳에 모은다
   * ============================================================ */
  var errors = {
    total: 0,
    entries: [],
    installed: false,
    max: 30,
    _cbs: []
  };
  var errBarShown = false;
  function showErrorBar() {
    if (errBarShown || !doc || !doc.body) return;
    errBarShown = true;
    if (doc.getElementById('ac-err')) return;
    var bar = doc.createElement('div');
    bar.id = 'ac-err';
    bar.setAttribute('role', 'status');
    bar.innerHTML = '<span>화면에 문제가 생겼어요. 계속 그러면 새로고침해 주세요.</span>' +
      '<span class="ac-err-acts"><button type="button" class="ac-err-reload">새로고침</button>' +
      '<button type="button" class="ac-err-x" aria-label="닫기">✕</button></span>';
    doc.body.appendChild(bar);
    bar.querySelector('.ac-err-reload').addEventListener('click', function () { try { global.location.reload(); } catch (e) {} });
    bar.querySelector('.ac-err-x').addEventListener('click', function () { if (bar.parentNode) bar.parentNode.removeChild(bar); });
  }
  function recordError(kind, message, source, line, col) {
    var entry = {
      kind: kind,
      message: String(message == null ? '' : message).slice(0, 300),
      source: String(source || '').slice(0, 200),
      line: Number(line) || 0,
      col: Number(col) || 0,
      at: Date.now()
    };
    errors.entries.push(entry);
    if (errors.entries.length > errors.max) errors.entries.shift();
    errors.total = Number(errors.total) + 1;
    try {
      global.sessionStorage.setItem('ac.core.errors', JSON.stringify({ total: errors.total, last: errors.entries.slice(-5) }));
    } catch (e) {}
    for (var i = 0; i < errors._cbs.length; i++) {
      try { errors._cbs[i](entry); } catch (e) {}
    }
    /* 그림·영상 하나 못 불러온 것은 조용히 넘긴다 — 알림 막대는 코드 오류에만 */
    if (kind !== 'resource') showErrorBar();
    return entry;
  }
  errors.install = function () {
    if (errors.installed) return errors;
    errors.installed = true;
    if (!global.addEventListener) return errors;
    global.addEventListener('error', function (ev) {
      try {
        var t = ev && ev.target;
        if (t && t !== global && t.tagName) {
          recordError('resource', t.tagName + ' ' + (t.currentSrc || t.src || t.href || ''), '', 0, 0);
          return;
        }
        var err = ev && ev.error;
        recordError('error', (ev && ev.message) || (err && err.message) || 'error',
          (ev && ev.filename) || '', (ev && ev.lineno) || 0, (ev && ev.colno) || 0);
      } catch (e) {}
    }, true);
    global.addEventListener('unhandledrejection', function (ev) {
      try {
        var r = ev && ev.reason;
        var msg = (r && (r.message || r)) || 'rejection';
        recordError('rejection', msg, '', 0, 0);
      } catch (e) {}
    });
    return errors;
  };
  errors.onError = function (cb) { if (typeof cb === 'function') errors._cbs.push(cb); };
  errors.list = function () { return errors.entries.slice(); };
  errors.last = function () { return errors.entries[errors.entries.length - 1] || null; };
  errors.clear = function () { errors.entries = []; errors.total = 0; };
  errors.report = function () {
    var kinds = { error: 0, rejection: 0, resource: 0 }, i;
    for (i = 0; i < errors.entries.length; i++) kinds[errors.entries[i].kind] = (kinds[errors.entries[i].kind] || 0) + 1;
    return { total: errors.total, kinds: kinds, last: errors.last() };
  };

  /* ============================================================
   * 붙이기
   * ============================================================ */
  AppShared.cache = cache;
  AppShared.ui = AppShared.ui || {};
  AppShared.ui.withButtonBusy = function (button, asyncFn) {
    if (!button || typeof asyncFn !== "function") return Promise.resolve();
    if (button.getAttribute && button.getAttribute("aria-busy") === "true") return Promise.resolve();
    var originalText = button.textContent;
    var originalDisabled = !!button.disabled;
    var originalAriaBusy = button.getAttribute ? button.getAttribute("aria-busy") : null;
    var originalWidth = button.style ? button.style.width : "";
    var shown = false;
    var timer = setTimeout(function () {
      shown = true;
      if (button.style && button.offsetWidth) button.style.width = button.offsetWidth + "px";
      button.textContent = "처리중...";
      button.disabled = true;
      if (button.setAttribute) button.setAttribute("aria-busy", "true");
    }, 300);
    function restore() {
      clearTimeout(timer);
      if (!shown) return;
      button.textContent = originalText;
      button.disabled = originalDisabled;
      if (button.style) button.style.width = originalWidth || "";
      if (button.setAttribute) {
        if (originalAriaBusy == null) button.removeAttribute("aria-busy");
        else button.setAttribute("aria-busy", originalAriaBusy);
      }

    }
    return Promise.resolve().then(asyncFn).then(function (result) { restore(); return result; }, function (err) { restore(); throw err; });
  };

  AppShared.mobile = mobile;
  AppShared.notice = notice;
  AppShared.errors = errors;
  AppShared.core = {
    version: VERSION,
    __installed: true,
    cache: cache,
    mobile: mobile,
    notice: notice,
    errors: errors,
    esc: escHtml,
    dateKey: dateKey
  };
  if (AppShared.version == null) AppShared.version = VERSION;

  /* 기존 dismiss-notice.js 보다 먼저 자리를 잡아 한 벌만 쓰게 한다(API·저장 키 그대로) */
  global.HermesDismiss = compatDismiss;

  errors.install();

  onReady(function () {
    try { doc.documentElement.setAttribute('data-ac', VERSION); } catch (e) {}
    mobile.scan();
    notice.scan();
    cache.purge();
  });
})(window);
