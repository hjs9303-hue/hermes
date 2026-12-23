/* invest-sw.js — 투자앱(/invest.html) 전용 서비스 워커 (261213-24)
   범위는 /invest.html 하나뿐이라 대시보드 공용 sw.js 와 겹치지 않는다.
   네트워크 우선, 실패하면 마지막으로 받아 둔 화면을 보여 준다(오프라인에서도 열림). */
const CACHE = "invest-shell-v5-261221-lwc";
const SHELL = ["/invest.html", "/manifest-invest.json", "/invest-icon-192.png", "/invest-icon-512.png", "/static/shared/pwa-install.js", "/static/vendor/lightweight-charts/5.4.0/lightweight-charts.standalone.production.js"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).catch(() => {}).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE && k.startsWith("invest-shell")).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  const isShell = SHELL.includes(url.pathname);
  if (!isShell) return; // API·다른 페이지는 건드리지 않는다
  e.respondWith(
    fetch(req).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
      return res;
    }).catch(() => caches.match(req).then((hit) => hit || caches.match("/invest.html")))
  );
});

/* 261222-BOARD-FIX1: 새로고침 버튼이 기다리는 새 버전을 바로 켜게 한다 */
self.addEventListener('message', (e) => { if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting(); });
