const CACHE = 'work-manual-v3-261221-pwa';
const CORE = [
  '/work-app/',
  '/work-app/index.html',
  '/work-app/data.json',
  '/work-app/manifest.webmanifest',
  '/work-app/img/overview.png',
  '/work-app/img/overview_m.png',
  '/work-app/img/consist.png',
  '/work-app/img/emergency.png',
  '/work-app/img/flow.png',
  '/work-app/img/fault_air.png',
  '/work-app/img/fault_door.png',
  '/work-app/img/fault_power.png',
  '/work-app/img/work-icon-180.png',
  '/work-app/img/work-icon-192.png',
  '/work-app/img/work-icon-512.png',
  '/work-app/img/work-icon-maskable-512.png',
  '/static/shared/pwa-install.js'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => Promise.allSettled(CORE.map(url => cache.add(url))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const sameApp = url.origin === self.location.origin && url.pathname.startsWith('/work-app/');
  const isFont = url.hostname.includes('jsdelivr.net') || url.hostname.includes('fonts.googleapis.com') || url.hostname.includes('fonts.gstatic.com');
  if (!sameApp && !isFont) return;

  // 화면과 자료는 온라인이면 새것 먼저, 끊기면 저장본
  if (req.mode === 'navigate' || url.pathname.endsWith('/data.json') || url.pathname.endsWith('/index.html') || url.pathname === '/work-app/') {
    event.respondWith(
      fetch(req)
        .then(res => {
          const copy = res.clone();
          caches.open(CACHE).then(cache => cache.put(req, copy));
          return res;
        })
        .catch(() => caches.match(req).then(hit => hit || caches.match('/work-app/index.html')))
    );
    return;
  }

  // 사진과 글씨체는 저장본 먼저
  event.respondWith(
    caches.match(req).then(hit => hit || fetch(req).then(res => {
      const copy = res.clone();
      caches.open(CACHE).then(cache => cache.put(req, copy));
      return res;
    }))
  );
});

/* 261222-BOARD-FIX1: 새로고침 버튼이 기다리는 새 버전을 바로 켜게 한다 */
self.addEventListener('message', (e) => { if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting(); });
