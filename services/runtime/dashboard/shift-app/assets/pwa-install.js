/* pwa-install.js — 모든 앱 공용 설치 안내 · 버전 안내 · 오프라인 안내 (261216-146)
 *
 * 쓰는 법(앱 HTML 끝에 한 줄):
 *   script 태그로 /static/shared/pwa-install.js 를 data-app="collab" 로 붙인다
 *           data-sw="/collab-sw.js" data-scope="/collab.html"
 *           data-name="협업관제" data-color="#2F5D3F" data-offline="lock" defer></script>
 *
 * 지키는 선:
 *  - 설치는 첫 방문에 한 번만 안내하고, 닫으면 다시 띄우지 않는다(localStorage).
 *  - 이미 홈 화면 앱으로 열렸으면(standalone) 안내를 아예 띄우지 않는다.
 *  - 개인 기록·API 응답은 저장하지 않는다. 서비스워커에는 껍데기만 맡긴다.
 *  - 오프라인이면 "연결 끊김" 안내만 띄우고, 결정·승인 버튼은 잠근다(앱이 lock을 켠 경우).
 */
(function () {
  var me = document.currentScript;
  if (!me) return;
  var cfg = {
    app: me.getAttribute('data-app') || (location.pathname.replace(/[^a-z0-9]+/gi, '-') || 'app'),
    sw: me.getAttribute('data-sw') || '',
    scope: me.getAttribute('data-scope') || '',
    name: me.getAttribute('data-name') || document.title.split('·')[0].trim(),
    color: me.getAttribute('data-color') || '#2F5D3F',
    offline: me.getAttribute('data-offline') || '',
    snapshot: me.getAttribute('data-snapshot') || '',
    ui: me.getAttribute('data-ui') || 'auto'
  };
  var KEY = 'pwa.install.' + cfg.app;
  var standalone = (window.matchMedia && matchMedia('(display-mode: standalone)').matches) ||
                   window.navigator.standalone === true;
  var isiOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
  var isAndroid = /android/i.test(navigator.userAgent);
  var deferred = null;
  var ANDROID_UI = false;

  function ls(k, v) {
    try {
      if (v === undefined) return localStorage.getItem(k);
      localStorage.setItem(k, v);
    } catch (e) {}
  }

  /* ---------- 모양 ---------- */
  function css() {
    if (document.getElementById('pwa-install-css')) return;
    var s = document.createElement('style');
    s.id = 'pwa-install-css';
    s.textContent =
      '#pwa-card{position:fixed;left:10px;right:10px;bottom:calc(10px + env(safe-area-inset-bottom,0px));' +
      'z-index:2147483000;background:#fffdf7;color:#241f18;border:1px solid #e6dfcc;border-radius:16px;' +
      'padding:13px 14px;box-shadow:0 12px 34px rgba(0,0,0,.22);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard",sans-serif;' +
      'max-width:520px;margin:0 auto;display:none}' +
      '#pwa-card.on{display:block;pointer-events:none;touch-action:pan-y}' +
      '#pwa-card button{pointer-events:auto;touch-action:manipulation}' +
      '#pwa-card .pwa-h{font-weight:800;font-size:14.5px;margin:0 0 3px;display:flex;align-items:center;gap:7px}' +
      '#pwa-card .pwa-h .dot{width:9px;height:9px;border-radius:99px;background:' + cfg.color + ';flex:0 0 auto}' +
      '#pwa-card .pwa-p{margin:0;color:#5c5648;font-size:12.5px}' +
      '#pwa-card .pwa-steps{display:none;margin:8px 0 0;padding:0;list-style:none;font-size:12.5px;color:#3f3a30}' +
      '#pwa-card .pwa-steps.on{display:block}' +
      '#pwa-card .pwa-steps li{margin:5px 0;padding-left:20px;position:relative}' +
      '#pwa-card .pwa-steps li b{color:#241f18}' +
      '#pwa-card .pwa-steps li .n{position:absolute;left:0;top:1px;width:16px;height:16px;border-radius:99px;' +
      'background:' + cfg.color + ';color:#fff;font-size:10.5px;font-weight:800;text-align:center;line-height:16px}' +
      '#pwa-card .pwa-b{display:flex;gap:8px;margin-top:10px}' +
      '#pwa-card button{font:inherit;font-weight:800;font-size:13px;border-radius:11px;padding:9px 14px;cursor:pointer;border:1px solid transparent}' +
      '#pwa-card .pwa-go{background:' + cfg.color + ';color:#fff;flex:1 1 auto;min-height:42px}' +
      '#pwa-card .pwa-no{background:transparent;border-color:#ded6c4;color:#6b6252;min-height:42px}' +
      '#pwa-upd{position:fixed;left:10px;right:10px;top:calc(8px + env(safe-area-inset-top,0px));z-index:2147483000;display:none;' +
      'background:#1f3a2a;color:#eafbf1;border-radius:12px;padding:9px 12px;font:13px/1.4 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif;' +
      'box-shadow:0 8px 22px rgba(0,0,0,.28);max-width:520px;margin:0 auto;align-items:center;gap:10px}' +
      '#pwa-upd.on{display:flex}' +
      '#pwa-upd .pwa-upd-go{margin-left:auto;background:#eafbf1;color:#173322;border:0;border-radius:9px;padding:6px 11px;font:inherit;font-weight:800;cursor:pointer;white-space:nowrap}' +
      '#pwa-upd .pwa-upd-x{background:transparent;color:#eafbf1;border:1px solid rgba(234,251,241,.45);border-radius:9px;padding:6px 9px;font:inherit;font-weight:700;cursor:pointer;white-space:nowrap}' +
      '#pwa-off{position:fixed;left:0;right:0;bottom:0;z-index:2147482999;display:none;background:#3a2f1f;color:#ffeccd;' +
      'padding:calc(7px + env(safe-area-inset-bottom,0px)) 12px 7px;font:12.5px/1.45 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif;text-align:center}' +
      '#pwa-off.on{display:block}' +
      'body.pwa-offline [data-pwa-lock]{pointer-events:none;opacity:.45}' +
      'html[data-ds-theme="dark"] #pwa-card,html[data-theme="dark"] #pwa-card,body.dark #pwa-card{background:#22211c;color:#f2ede3;border-color:#3a3833}' +
      'html[data-ds-theme="dark"] #pwa-card .pwa-p,html[data-theme="dark"] #pwa-card .pwa-p,body.dark #pwa-card .pwa-p{color:#c3bdae}' +
      'html[data-ds-theme="dark"] #pwa-card .pwa-no,html[data-theme="dark"] #pwa-card .pwa-no,body.dark #pwa-card .pwa-no{color:#c3bdae;border-color:#4a4438}' +
      'html[data-ds-theme="dark"] #pwa-card .pwa-steps,html[data-theme="dark"] #pwa-card .pwa-steps,body.dark #pwa-card .pwa-steps{color:#d6d0c2}' +
      'html[data-ds-theme="dark"] #pwa-card .pwa-steps li b,html[data-theme="dark"] #pwa-card .pwa-steps li b,body.dark #pwa-card .pwa-steps li b{color:#f2ede3}' +
      '@media (prefers-color-scheme:dark){#pwa-card{background:#22211c;color:#f2ede3;border-color:#3a3833}' +
      '#pwa-card .pwa-p{color:#c3bdae}#pwa-card .pwa-no{color:#c3bdae;border-color:#4a4438}' +
      '#pwa-card .pwa-steps{color:#d6d0c2}#pwa-card .pwa-steps li b{color:#f2ede3}}';
    document.head.appendChild(s);
  }

  function card(html) {
    var d = document.getElementById('pwa-card');
    if (!d) {
      d = document.createElement('div');
      d.id = 'pwa-card';
      d.setAttribute('role', 'dialog');
      d.setAttribute('aria-label', '앱 설치 안내');
      document.body.appendChild(d);
    }
    d.innerHTML = html;
    return d;
  }

  /* 앱이 이미 자기 설치 안내를 그리고 있으면(학습지·음악앱) 두 번 띄우지 않는다 */
  function appHasOwnGuide() {
    return !!(document.getElementById('installBanner') || document.getElementById('ibBanner') ||
              document.querySelector('.mw-install-btn'));
  }

  /* 아래 고정 탭바가 있는 앱에서는 설치 카드가 탭 버튼을 덮지 않게 그만큼 띄운다.
     업무매뉴얼 겹침 9건·공부방 5건이 전부 이 카드가 탭바를 덮은 것이었다(261219-WSOV1). */
  function liftAboveBottomBar(d) {
    function place() {
      var vh = window.innerHeight, vw = window.innerWidth, lift = 10;
      var els = document.querySelectorAll('body *');
      for (var i = 0; i < els.length; i++) {
        var e = els[i];
        if (e === d || d.contains(e) || e.id === 'pwa-off' || e.id === 'pwa-upd') continue;
        var r = e.getBoundingClientRect();
        if (r.height < 30 || r.height > 160 || r.width < vw * 0.5) continue;
        if (r.bottom < vh - 2 || r.top < vh * 0.5) continue;
        var pos = getComputedStyle(e).position;
        if (pos !== 'fixed' && pos !== 'sticky') continue;
        if (e.querySelector('button, a[href]')) lift = Math.max(lift, Math.round(vh - r.top) + 10);
      }
      /* 탭바 위에 떠 있는 둥근 버튼(dt-fab 등)과도 겹치지 않게 그 위로 띄운다 */
      var cr = d.getBoundingClientRect();
      for (var j = 0; j < els.length; j++) {
        var f = els[j];
        if (f === d || d.contains(f) || f.id === 'pwa-off' || f.id === 'pwa-upd') continue;
        if (f.tagName !== 'BUTTON' && f.tagName !== 'A') continue;
        var fr = f.getBoundingClientRect();
        if (fr.height < 24 || fr.height > 90 || fr.top < vh * 0.55 || fr.bottom > vh - 20) continue;
        if (fr.right < cr.left || fr.left > cr.right) continue;
        var fp = getComputedStyle(f).position, anc = f.parentElement, fixed = (fp === 'fixed' || fp === 'sticky');
        while (!fixed && anc && anc !== document.body) {
          var ap = getComputedStyle(anc).position;
          if (ap === 'fixed' || ap === 'sticky') fixed = true;
          anc = anc.parentElement;
        }
        if (fixed) lift = Math.max(lift, Math.round(vh - fr.top) + 10);
      }
      d.style.bottom = 'calc(' + lift + 'px + env(safe-area-inset-bottom,0px))';
    }
    place();
    setTimeout(place, 350);
    if (!d.dataset.liftBound) {
      d.dataset.liftBound = '1';
      window.addEventListener('resize', function () { if (d.classList.contains('on')) place(); });
    }
  }

  function showGuide(force) {
    if (standalone || cfg.ui === 'off') return;
    if (!force && (ls(KEY) === 'no' || (appHasOwnGuide() && isiOS))) return;
    css();
    var steps = isiOS
      ? '<li><span class="n">1</span>사파리 아래 <b>공유</b> 버튼을 눌러요</li>' +
        '<li><span class="n">2</span><b>홈 화면에 추가</b>를 골라요</li>' +
        '<li><span class="n">3</span>오른쪽 위 <b>추가</b>를 누르면 끝나요</li>'
      : '<li><span class="n">1</span>브라우저 오른쪽 위 <b>⋮ 메뉴</b>를 눌러요</li>' +
        '<li><span class="n">2</span><b>앱 설치</b>(또는 홈 화면에 추가)를 골라요</li>' +
        '<li><span class="n">3</span>홈 화면 아이콘으로 주소창 없이 열려요</li>';
    var d = card(
      '<div class="pwa-h"><span class="dot"></span>' + cfg.name + ' 앱으로 열기</div>' +
      '<p class="pwa-p">홈 화면에 두면 주소창 없이 한 번에 열려요.</p>' +
      '<ul class="pwa-steps" id="pwa-steps">' + steps + '</ul>' +
      '<div class="pwa-b"><button type="button" class="pwa-go" id="pwa-go">' +
      (deferred ? '설치하기' : (isiOS ? '방법 보기' : '설치 방법')) + '</button>' +
      '<button type="button" class="pwa-no" id="pwa-no">닫기</button></div>'
    );
    d.classList.add('on');
    liftAboveBottomBar(d);
    document.getElementById('pwa-no').addEventListener('click', function () {
      d.classList.remove('on');
      ls(KEY, 'no');
    });
    document.getElementById('pwa-go').addEventListener('click', function () {
      if (deferred) {
        deferred.prompt();
        deferred.userChoice.then(function (r) {
          if (r && r.outcome === 'accepted') { ls(KEY, 'no'); d.classList.remove('on'); }
        });
        deferred = null;
        return;
      }
      var st = document.getElementById('pwa-steps');
      if (st) st.classList.toggle('on');
    });
  }

  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferred = e;
    ANDROID_UI = true;
    var go = document.getElementById('pwa-go');
    if (go) go.textContent = '설치하기';
    if (!standalone && (ls(KEY) !== 'no') && !(appHasOwnGuide() && isiOS)) showGuide(true);
  });
  window.addEventListener('appinstalled', function () {
    ls(KEY, 'no');
    var d = document.getElementById('pwa-card');
    if (d) d.classList.remove('on');
  });

  /* ---------- 새 버전 안내 한 줄 ---------- */
  var UPD_KEY = 'pwa.upd.dismissed.' + cfg.app; /* 261222-BOARD-FIX1 닫으면 같은 새 버전은 다시 안 띄운다 */
  function updateBar(reg, force) {
    if (!reg || !reg.waiting) { ls(UPD_KEY, ''); return; }
    if (!force && ls(UPD_KEY) === '1') return;
    var b = document.getElementById('pwa-upd');
    if (!b) {
      b = document.createElement('div');
      b.id = 'pwa-upd';
      b.innerHTML = '<span>새 버전이 준비됐어요</span><button type="button" class="pwa-upd-go">새로고침</button><button type="button" class="pwa-upd-x" aria-label="닫기">닫기</button>';
      document.body.appendChild(b);
      b.querySelector('.pwa-upd-go').addEventListener('click', function () {
        ls(UPD_KEY, '1'); b.classList.remove('on');
        var done = false;
        function go() { if (!done) { done = true; location.reload(); } }
        try { navigator.serviceWorker.addEventListener('controllerchange', go, { once: true }); } catch (e) {}
        try { if (reg.waiting) reg.waiting.postMessage({ type: 'SKIP_WAITING' }); } catch (e) {}
        setTimeout(go, 1500);
      });
      b.querySelector('.pwa-upd-x').addEventListener('click', function () {
        ls(UPD_KEY, '1'); b.classList.remove('on');
      });
    }
    b.classList.add('on');
  }

  /* ---------- 서비스워커: 껍데기만 맡긴다 ---------- */
  function registerSw() {
    if (!cfg.sw || !('serviceWorker' in navigator)) return;
    var opts = cfg.scope ? { scope: cfg.scope, updateViaCache: 'none' } : { updateViaCache: 'none' };
    navigator.serviceWorker.register(cfg.sw, opts).then(function (reg) {
      updateBar(reg); reg.update().catch(function () {});
      reg.addEventListener('updatefound', function () {
        var w = reg.installing;
        if (!w) return;
        w.addEventListener('statechange', function () {
          if (w.state === 'installed' && navigator.serviceWorker.controller) { ls(UPD_KEY, ''); updateBar(reg, true); }
        });
      });
      // 새 서비스워커는 스스로 기다리지 않고 바로 켜진다(다음 방문에 새 껍데기).
      var hadController = !!navigator.serviceWorker.controller; navigator.serviceWorker.addEventListener("controllerchange", function () { if (hadController && (cfg.app === "study" || cfg.app === "shift") && !sessionStorage.getItem("pwa-reloaded")) { sessionStorage.setItem("pwa-reloaded","1"); location.reload(); } }); document.addEventListener("visibilitychange", function () { if (!document.hidden) reg.update().catch(function () {}); });
    }).catch(function () {});
  }

  /* ---------- 마지막으로 본 숫자 ----------
     오프라인에서도 "마지막 숫자"만 보이게, 화면의 숫자 칸 글자만 저장한다.
     API 응답이나 개인 기록은 저장하지 않는다(숫자 칸 텍스트만). */
  function snapSave() {
    if (!cfg.snapshot || navigator.onLine === false) return;
    try {
      var els = document.querySelectorAll(cfg.snapshot);
      if (!els.length) return;
      var arr = [];
      for (var i = 0; i < els.length; i++) arr.push(els[i].innerHTML);
      localStorage.setItem('pwa.snap.' + cfg.app, JSON.stringify(arr));
    } catch (e) {}
  }
  function snapRestore() {
    if (!cfg.snapshot) return false;
    try {
      var raw = localStorage.getItem('pwa.snap.' + cfg.app);
      if (!raw) return false;
      var arr = JSON.parse(raw), els = document.querySelectorAll(cfg.snapshot);
      if (els.length !== arr.length) return false;
      for (var i = 0; i < els.length; i++) {
        els[i].innerHTML = arr[i];
        els[i].setAttribute('data-pwa-snap', '1');
      }
      return true;
    } catch (e) { return false; }
  }

  /* ---------- 오프라인: 안내만, 결정은 잠근다 ---------- */
  function offlineLock(on) {
    var el = document.getElementById('pwa-off');
    if (on) {
      if (!el) {
        el = document.createElement('div');
        el.id = 'pwa-off';
        var snap = snapRestore();
        el.textContent = (snap ? '연결이 끊겼어요 · 숫자는 마지막으로 본 값이에요' : '연결이 끊겼어요 · 마지막으로 본 화면만 보여요') +
          (cfg.offline === 'lock' ? ' (결정 버튼은 잠시 꺼 둡니다)' : '');
        document.body.appendChild(el);
      }
      el.classList.add('on');
      document.body.classList.add('pwa-offline');
      if (cfg.offline === 'lock') {
        var btns = document.querySelectorAll('button, a.btn, .btn');
        for (var i = 0; i < btns.length; i++) {
          var t = (btns[i].textContent || '').replace(/\s+/g, '');
          if (/결정|승인|반려|보류|처리|저장/.test(t) && !btns[i].dataset.pwaLocked) {
            btns[i].dataset.pwaLocked = '1';
            btns[i].setAttribute('data-pwa-lock', '');
            if (btns[i].tagName === 'BUTTON') btns[i].disabled = true;
          }
        }
      }
    } else if (el) {
      el.classList.remove('on');
      document.body.classList.remove('pwa-offline');
      var locked = document.querySelectorAll('[data-pwa-lock]');
      for (var j = 0; j < locked.length; j++) {
        locked[j].removeAttribute('data-pwa-lock');
        if (locked[j].tagName === 'BUTTON') locked[j].disabled = false;
        delete locked[j].dataset.pwaLocked;
      }
    }
  }

  /* ---------- 바로가기(?tab=, ?view=) ---------- */
  function deepLink() {
    var m = /[?&](?:tab|view)=([a-z0-9_-]+)/i.exec(location.search);
    var key = m ? m[1] : '';
    if (!key) return;
    var tries = 0;
    (function poke() {
      var el = document.querySelector('[data-tab="' + key + '"],[data-view="' + key + '"],#tab-' + key);
      if (el) {
        try { el.click(); } catch (e) {}
        // 눌러도 화면이 안 바뀌는 앱은 자기 전환 함수를 부른다(음악앱 switchTab).
        setTimeout(function () {
          var on = document.querySelector('[data-tab="' + key + '"],[data-view="' + key + '"]');
          var active = on && /(^|\s)(on|active|sel|selected)(\s|$)/.test(on.className || '');
          if (!active && typeof window.switchTab === 'function') {
            try { window.switchTab(key); } catch (e) {}
          }
        }, 350);
        return;
      }
      if (++tries < 20) setTimeout(poke, 150);
    })();
  }

  function boot() {
    css();
    registerSw();
    deepLink();
    offlineLock(navigator.onLine === false);
    window.addEventListener('online', function () { offlineLock(false); });
    window.addEventListener('offline', function () { offlineLock(true); });
    if (!standalone && ls(KEY) !== 'no' && !(appHasOwnGuide() && isiOS)) {
      setTimeout(function () { showGuide(false); }, 1200);
    }
    // 숫자 칸 기억(온라인일 때만) — 오프라인에 '마지막 숫자'로 보여 준다
    if (cfg.snapshot) {
      snapSave();
      setTimeout(snapSave, 2500);
      setTimeout(snapSave, 6000);
      setInterval(snapSave, 15000);
    }
    // navigator.onLine 이 못 믿을 때를 대비해 실제 요청으로 한 번 더 확인한다
    if (!standalone) {
      setTimeout(function () {
        try {
          fetch((/\.pages\.dev$/.test(location.hostname) && cfg.scope ? cfg.scope : '/health') + '?pwa_ping=' + Date.now(), { cache: 'no-store', credentials: 'omit' })
            .then(function (r) { if (r && r.ok) offlineLock(false); })
            .catch(function () { offlineLock(true); });
        } catch (e) {}
      }, 800);
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
