/* MuseWave 서비스 워커 — 앱 껍데기(이미지·아이콘)만 저장해둬요. 음악·검색·차트는 항상 새로 가져와요. */
var BUILD_STAMP = "__BUILD_STAMP__";
var SHELL_CACHE = "musewave-shell-v18-" + BUILD_STAMP;
var IMG_CACHE = "musewave-img-v5"; /* 261222: 플레이스홀더 캐시 폐기 */
var SHELL_URLS = ["/music-app", "/music-app/", "/music-app/manifest.json", "/static/shared/pwa-install.js"];

self.addEventListener("install", function (e) {
  e.waitUntil(
    caches.open(SHELL_CACHE).then(function (c) {
      return c.addAll(SHELL_URLS);
    }).catch(function () {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (k) {
        if (k.indexOf("musewave-") === 0 && k !== SHELL_CACHE && k !== IMG_CACHE) return caches.delete(k);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (e) {
  var req = e.request;
  if (req.method !== "GET") return;
  var url = new URL(req.url);
  // 음악·검색·차트 API는 절대 가로채지 않아요 (상태가 바뀌는 정보라서, 저장해두면 낡은 답이 나와요)
  if (url.pathname.indexOf("/music-app/api/") === 0) return;
  // 앱 화면 자체는 항상 새로 가져와요 (바뀐 화면이 바로 보이게, pages.dev 루트 포함)
  if (url.pathname === "/" || url.pathname === "/music" || url.pathname === "/music-app" || url.pathname === "/music-app/") {
    /* 화면은 새것을 먼저 보여 주고, 네트워크가 끊겼을 때만 저장해둔 것을 씁니다.
       (예전엔 저장본을 먼저 줘서 폰에서 고친 화면이 안 보였어요) */
    e.respondWith(
      fetch(req).then(function (res) {
        var copy = res.clone();
        caches.open(SHELL_CACHE).then(function (c) { c.put(req, copy); }).catch(function () {});
        return res;
      }).catch(function () { return caches.match(req); })
    );
    return;
  }
  // 앨범 그림은 저장해뒀다가 빨리 보여줘요
  if (url.hostname === "i.ytimg.com" || url.hostname === "cdnimg.melon.co.kr" || url.hostname.indexOf("melon.co.kr") >= 0) {
    e.respondWith(
      caches.open(IMG_CACHE).then(function (c) {
        return c.match(req).then(function (hit) {
          var net = fetch(req).then(function (res) {
            if (res && res.status === 200) c.put(req, res.clone()).catch(function () {}); /* opaque 404 플레이스홀더를 캐시하지 않음 */
            return res;
          }).catch(function () { return hit; });
          return hit || net;
        });
      })
    );
    return;
  }
  // 설명 파일(manifest)은 항상 새로 가져와요 (바뀐 설명이 바로 보이게)
  if (url.pathname === "/music-app/manifest.json") {
    e.respondWith(
      fetch(req).then(function (res) {
        var copy = res.clone();
        caches.open(SHELL_CACHE).then(function (c) { c.put(req, copy); }).catch(function () {});
        return res;
      }).catch(function () {
        return caches.match(req);
      })
    );
    return;
  }
  // 껍데기 파일(아이콘)은 저장해둔 것부터 보여줘요
  if (url.pathname.indexOf("/music-app/") === 0) {
    e.respondWith(
      caches.match(req).then(function (hit) {
        return hit || fetch(req).then(function (res) {
          var copy = res.clone();
          caches.open(SHELL_CACHE).then(function (c) { c.put(req, copy); }).catch(function () {});
          return res;
        });
      })
    );
  }
});

/* 261222-BOARD-FIX1: 새로고침 버튼이 기다리는 새 버전을 바로 켜게 한다 */
self.addEventListener('message', (e) => { if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting(); });
