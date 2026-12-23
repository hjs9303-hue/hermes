/* aptech-sw.js — 앱테크(/aptech.html) 전용 서비스워커 — 화면 껍데기만 저장한다(포인트·출석 기록은 저장 안 함). (261216-146, 공용 뼈대 포함) */
self.PWA_CONFIG = {
  cache: 'aptech-shell-v2-261221-pwa',
  prefix: 'aptech-shell-',
  fallback: '/aptech.html',
  shell: [
    '/aptech.html',
    '/manifest-aptech.json',
    '/aptech-icon-192.png',
    '/aptech-icon-512.png',
    '/aptech-maskable-512.png',
    '/aptech-icon-180.png',
    '/static/shared/pwa-install.js'
  ]
};

/* sw-shell.js — 앱별 서비스워커 공통 뼈대 (261216-146)
 *
 * 각 앱의 sw.js 는 이렇게 쓴다:
 *   self.PWA_CONFIG = {cache:'shift-shell-v1', prefix:'shift-shell-', fallback:'/shift-app/',
 *                     shell:['/shift-app/','/shift-app/manifest.json', ...]};
 *   importScripts('/static/shared/sw-shell.js?v=1');
 *
 * 지키는 선: 껍데기(화면·매니페스트·아이콘)만 저장한다.
 * API 응답과 개인 기록(/api/, /dash-api/)은 절대 저장하지 않고 그대로 통과시킨다.
 * 오프라인이면 저장해 둔 껍데기를 돌려주고, 없으면 연결 끊김 화면을 보낸다.
 */
(function () {
  var C = self.PWA_CONFIG || {};
  var CACHE = C.cache || 'pwa-shell-v1';
  var PREFIX = C.prefix || CACHE.replace(/-v[0-9].*$/, '-');
  var SHELL = C.shell || [];
  var FALLBACK = C.fallback || (SHELL.length ? SHELL[0] : null);
  var OFFLINE_HTML = C.offlineHtml ||
    '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>연결 끊김</title><body style="margin:0;min-height:100vh;display:grid;place-items:center;' +
    'background:#15140f;color:#f3efe3;font:15px/1.6 -apple-system,BlinkMacSystemFont,\'Apple SD Gothic Neo\',sans-serif;text-align:center;padding:24px">' +
    '<div><b style="font-size:16px">연결이 끊겼어요</b><p style="margin:8px 0 0;color:#bdb6a6">' +
    '인터넷이 돌아오면 이 화면이 다시 채워져요. 개인 기록은 저장하지 않습니다.</p></div></body>';

  self.addEventListener('install', function (e) {
    e.waitUntil(
      caches.open(CACHE).then(function (c) {
        return Promise.all(SHELL.map(function (u) {
          return c.add(new Request(u, { cache: 'reload' })).catch(function () {});
        }));
      }).then(function () { return self.skipWaiting(); })
    );
  });

  self.addEventListener('activate', function (e) {
    e.waitUntil(
      caches.keys().then(function (ks) {
        return Promise.all(ks.filter(function (k) {
          return k !== CACHE && k.indexOf(PREFIX) === 0;
        }).map(function (k) { return caches.delete(k); }));
      }).then(function () { return self.clients.claim(); })
    );
  });

  self.addEventListener('message', function (e) {
    if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting();
  });

  self.addEventListener('fetch', function (e) {
    var req = e.request;
    if (req.method !== 'GET') return;
    var url;
    try { url = new URL(req.url); } catch (err) { return; }
    if (url.origin !== self.location.origin) return;
    // 개인 기록·API 는 손대지 않는다
    if (url.pathname.indexOf('/api/') === 0 || url.pathname.indexOf('/dash-api/') === 0) return;
    var p = url.pathname;
    var isShell = SHELL.indexOf(p) >= 0;
    if (!isShell) return;
    e.respondWith(
      fetch(req).then(function (res) {
        if (res && res.status === 200) {
          var copy = res.clone();
          caches.open(CACHE).then(function (c) { c.put(req, copy); }).catch(function () {});
        }
        return res;
      }).catch(function () {
        return caches.match(req).then(function (hit) {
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
