/* team-sw.js — 팀 보드(/team.html) 전용 서비스 워커
   범위는 /team.html 하나뿐이라 대시보드 공용 sw.js 와 겹치지 않는다.
   껍데기(화면·매니페스트·아이콘)만 저장하고 API·화면 데이터는 저장하지 않는다.
   팀 보드는 티켓 폴더를 읽어 render_team.py 가 매번 다시 그리는 데이터 화면이라
   네트워크가 되면 항상 새 화면을 받고, 오프라인일 때만 마지막 껍데기를 보여 준다. */
const CACHE = "team-shell-v1-261220-DASH";
const SHELL = [
  "/team.html",
  "/manifest-team.json",
  "/team-icon-192.png",
  "/team-icon-512.png",
  "/team-icon-180.png",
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
      .then((ks) => Promise.all(ks.filter((k) => k.startsWith("team-shell-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;
  if (!SHELL.includes(url.pathname)) return;
  e.respondWith(
    fetch(req).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
      return res;
    }).catch(() => caches.match(req).then((hit) => hit || caches.match("/team.html")))
  );
});

/* 261222-BOARD-FIX1: 새로고침 버튼이 기다리는 새 버전을 바로 켜게 한다 */
self.addEventListener('message', (e) => { if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting(); });
