/* collab-sw.js — 협업관제(/collab.html) 전용 서비스 워커 (261216-146)
   범위는 /collab.html 하나뿐라 대시보드 공용 sw.js 와 겹치지 않는다.
   꾸데기(화면·마니페스트·아이콘)만 저장하고 API 응답은 절대 저장하지 않는다
   — 공용 기기에서 개인 기록이 남지 않게. */
const CACHE = "collab-shell-v4-261221-pwa";
const SHELL = [
  "/collab.html",
  "/manifest-collab.json",
  "/collab-icon-192.png",
  "/collab-icon-512.png",
  "/collab-icon-180.png",
  "/collab-maskable-512.png",
  "/static/shared/pwa-install.js",
];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => Promise.all(SHELL.map((u) => c.add(u).catch(() => {}))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => k.startsWith("collab-shell-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // API · 이벤트 스트림은 손대지 않는다 (개인 기록 노출 방지)
  if (url.pathname.startsWith("/api/")) return;
  if (!SHELL.includes(url.pathname)) return;
  e.respondWith(
    fetch(req).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
      return res;
    }).catch(() => caches.match(req).then((hit) => hit || caches.match("/collab.html")))
  );
});

/* 261222-BOARD-FIX1: 새로고침 버튼이 기다리는 새 버전을 바로 켜게 한다 */
self.addEventListener('message', (e) => { if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting(); });
