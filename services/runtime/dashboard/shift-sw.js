/* shift-sw.js — 교번앱(/shift-app/) 전용 서비스워커 — 껍데기 + 최근 30일 교번(user_ov)·다이아·출퇴근 시각표 오프라인 캐시 (261222-SHIFT-PWA1) */
self.PWA_CONFIG = {
  cache: 'shift-shell-v5-261223',
  dataCache: 'shift-data-v1-261223',
  prefix: 'shift-shell-',
  dataPrefix: 'shift-data-',
  fallback: '/shift-app/',
  shell: [
    '/shift-app/',
    '/shift-app/manifest.json',
    '/shift-app/img/icon-192.png',
    '/shift-app/img/icon-512.png',
    '/shift-app/img/icon-maskable-512.png',
    '/static/shared/pwa-install.js',
    '/static/shift/shift-app.js',
    '/shared_tokens.css',
    '/static/shared/app-design.js',
    '/static/shared/design-theme.css',
    '/static/shared/design-theme.js',
    '/static/shared/app-shell.css',
    '/static/shared/app-core.js',
    '/static/shared/app-settings.js',
    '/static/shared/shared_app_core.css',
    '/static/shared/shared_app_core.js',
    '/static/css/hermes-paper-ui.css',
    '/static/js/hermes-paper-ui.js'
  ],
  dataUrls: [
    '/shift-app/data.json',
    '/shift-app/dia.json',
    '/shift-app/morning.json'
  ]
};

(function () {
  var C = self.PWA_CONFIG || {};
  var CACHE = C.cache || 'shift-shell-v5';
  var DATA_CACHE = C.dataCache || 'shift-data-v1';
  var PREFIX = C.prefix || 'shift-shell-';
  var DATA_PREFIX = C.dataPrefix || 'shift-data-';
  var SHELL = C.shell || [];
  var DATA_URLS = C.dataUrls || [];
  var FALLBACK = C.fallback || (SHELL.length ? SHELL[0] : null);
  var OFFLINE_HTML = C.offlineHtml ||
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>연결 끊김</title><body style="margin:0;min-height:100vh;display:grid;place-items:center;' +
    'background:#15140f;color:#f3efe3;font:15px/1.6 -apple-system,BlinkMacSystemFont,\'Apple SD Gothic Neo\',sans-serif;text-align:center;padding:24px">' +
    '<div><b style="font-size:16px">연결이 끊겼어요</b><p style="margin:8px 0 0;color:#bdb6a6">' +
    '인터넷이 돌아오면 이 화면이 다시 채워져요.</p></div></body>';

  function isShiftDataPath(p) {
    return DATA_URLS.indexOf(p) >= 0 ||
      p === '/shift-app/api/dia' ||
      p === '/shift-app/api/line2/timetable' ||
      p === '/shift-app/api/user';
  }

  function withOfflineHeader(res) {
    try {
      var h = new Headers(res.headers);
      h.set('X-Shift-Offline', '1');
      return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
    } catch (e) {
      return res;
    }
  }

  self.addEventListener('install', function (e) {
    e.waitUntil(
      Promise.all([
        caches.open(CACHE).then(function (c) {
          return Promise.all(SHELL.map(function (u) {
            return c.add(new Request(u, { cache: 'reload' })).catch(function () {});
          }));
        }),
        caches.open(DATA_CACHE).then(function (dc) {
          return Promise.all(DATA_URLS.map(function (u) {
            return dc.add(new Request(u, { cache: 'reload' })).catch(function () {});
          }));
        })
      ]).then(function () { return self.skipWaiting(); })
    );
  });

  self.addEventListener('activate', function (e) {
    e.waitUntil(
      caches.keys().then(function (ks) {
        return Promise.all(ks.filter(function (k) {
          return (k !== CACHE && k.indexOf(PREFIX) === 0) ||
                 (k !== DATA_CACHE && k.indexOf(DATA_PREFIX) === 0);
        }).map(function (k) { return caches.delete(k); }));
      }).then(function () { return self.clients.claim(); })
    );
  });

  self.addEventListener('message', function (e) {
    if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting();
    if (e.data && e.data.type === 'REFRESH_DATA') {
      caches.open(DATA_CACHE).then(function (dc) {
        DATA_URLS.forEach(function (u) {
          fetch(u, { cache: 'no-cache' }).then(function (res) {
            if (res && res.status === 200) dc.put(u, res);
          }).catch(function () {});
        });
      }).catch(function () {});
    }
  });

  self.addEventListener('fetch', function (e) {
    var req = e.request;
    if (req.method !== 'GET') return;
    var url;
    try { url = new URL(req.url); } catch (err) { return; }
    if (url.origin !== self.location.origin) return;
    var p = url.pathname;

    // 1) 교번·다이아·출퇴근 시각표·사번 조회: 네트워크 우선 + 오프라인 캐시 폴백
    if (isShiftDataPath(p)) {
      var ignoreQ = p.indexOf('/shift-app/api/') !== 0;
      e.respondWith(
        fetch(req).then(function (res) {
          if (res && res.status === 200) {
            var copy = res.clone();
            caches.open(DATA_CACHE).then(function (dc) { dc.put(req, copy); }).catch(function () {});
          }
          return res;
        }).catch(function () {
          return caches.open(DATA_CACHE).then(function (dc) {
            return dc.match(req, { ignoreSearch: ignoreQ });
          }).then(function (hit) {
            if (hit) return withOfflineHeader(hit);
            return new Response(JSON.stringify({ ok: false, offline: true, why: 'offline_no_cache' }), {
              status: 503,
              headers: { 'Content-Type': 'application/json; charset=utf-8', 'X-Shift-Offline': '1' }
            });
          });
        })
      );
      return;
    }

    // 그 외 API 는 손대지 않는다
    if (p.indexOf('/api/') === 0 || p.indexOf('/dash-api/') === 0 || p.indexOf('/shift-app/api/') === 0) return;

    var isShell = SHELL.indexOf(p) >= 0;
    var isAsset = (/\.(css|js)$/.test(p) && (p.indexOf('/static/') === 0 || p.indexOf('/shift-app/assets/') === 0 || p === '/shared_tokens.css'));
    if (!isShell && !isAsset) return;

    e.respondWith(
      fetch(req).then(function (res) {
        if (res && res.status === 200) {
          var copy = res.clone();
          caches.open(CACHE).then(function (c) { c.put(req, copy); }).catch(function () {});
        }
        return res;
      }).catch(function () {
        return caches.match(req, { ignoreSearch: true }).then(function (hit) {
          if (hit) return hit;
          if (FALLBACK) {
            return caches.match(FALLBACK).then(function (fb) {
              return fb || new Response(OFFLINE_HTML, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
            });
          }
          return new Response(OFFLINE_HTML, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
        });
      })
    );
  });
})();
