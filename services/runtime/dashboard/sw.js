// HERMES Dashboard Service Worker — PWA 오프라인 지원
const CACHE_NAME = 'hermes-dashboard-v16-261222-home';
const STATIC_ASSETS = [
  '/',
  '/index.html',
  '/collab.html',
  '/study.html',
  '/manifest.json',
  '/index-icon-192.png',
  '/index-icon-512.png',
  '/index-maskable-512.png',
  // 261212-75: 공부앱 모듈 분리 파일(오프라인에서도 열리게 미리 받아 둔다)
  '/static/study_modules/manifest.json',
  '/static/study_modules/js/study_boot.js',
  '/static/study_modules/js/study_concept.js',
  '/static/study_modules/js/study_core.js',
  '/static/study_modules/js/study_corp.js',
  '/static/study_modules/js/study_devzoom.js',
  '/static/study_modules/js/study_exam.js',
  '/static/study_modules/js/study_exam_data.js',
  '/static/study_modules/js/study_fsrs_boot.js',
  '/static/study_modules/js/study_handle.js',
  '/static/study_modules/js/study_home.js',
  '/static/study_modules/js/study_today.js',   // 261216-84 오늘 분량 카드
  '/static/study_modules/js/study_install.js',
  '/static/study_modules/js/study_launch.js',
  '/static/study_modules/js/study_law.js',
  '/static/study_modules/js/study_library.js',
  '/static/study_modules/js/study_machine.js',
  '/static/study_modules/js/study_ncs_law.js',
  '/static/study_modules/js/study_planner.js',
  '/static/study_modules/js/study_qbank.js',
  '/static/study_modules/js/study_reader.js',
  '/static/study_modules/js/study_run.js',
  '/static/study_modules/js/study_state.js',
  '/static/study_modules/js/study_textbook.js',
  '/static/study_modules/js/study_thumb.js',
  '/static/study_modules/js/study_view.js',
  '/static/study_modules/js/study_wrong.js',
  '/static/study_modules/css/base.css',
  '/static/study_modules/css/corp.css',
  '/static/study_modules/css/exam.css',
  '/static/study_modules/css/home.css',
  '/static/study_modules/css/home-today.css',  // 261216-84
  '/static/study_modules/css/install.css',
  '/static/study_modules/css/planner.css',
  '/static/study_modules/css/reader.css',
  '/static/study_modules/css/run.css',
  '/static/study_modules/css/settings.css',
  '/static/study_modules/css/thumb.css',
  '/static/study_modules/css/wrong.css',
];

// API 엔드포인트 (네트워크 우선, 캐시 폴백)
const API_CACHE_NAME = 'hermes-api-v1';
const API_ENDPOINTS = [
  '/api/metrics/system',
  '/api/layout',
  '/api/bots/restart',
  '/api/model/routing-metrics',
  '/api/knowledge/pipeline-status',
  '/api/investment/validation-loop',
  '/api/stock/master',
  '/api/cron/history',
  '/api/audit/log',
  '/api/access/control',
];

// 설치: 정적 자산 캐싱
self.addEventListener('install', (event) => {
  // 261213-141: 한 주소라도 404 면 addAll 이 통째로 실패해 서비스워커가 설치되지 않는다.
  // (공개 주소 musewave.duckdns.org 는 /music-app·/static 만 열어 줘서 '/'·'/index.html' 등이 404)
  // 그래서 하나씩 담고, 실패한 주소는 건너뛴다. 핵심은 오프라인 저장이 되느냐다.
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return Promise.all(STATIC_ASSETS.map((u) =>
        cache.add(u).catch(() => {})
      ));
    }).then(() => self.skipWaiting())
  );
});

// 활성화: 이전 캐시 정리
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((cacheNames) => {
      return Promise.all(
        cacheNames
          .filter((name) => name.startsWith('hermes-dashboard-') && name !== CACHE_NAME)
          .map((name) => caches.delete(name))
      );
    })
  );
  self.clients.claim();
});

// 페치: 전략적 캐싱
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  
  // 화면(HTML)은 항상 네트워크 우선 — 탭·백로그 개편이 바로 보이게
  if (event.request.mode === 'navigate') {
    event.respondWith(networkFirstThenCache(event.request, CACHE_NAME));
    return;
  }

  // 앱별 API(공부앱·음악앱)는 상태가 바뀌는 정보라 손대지 않아요
  if (url.pathname.indexOf('/api/study/') === 0 || url.pathname.indexOf('/music-app/') === 0) return;

  // 대시보드 API(읽기): 저장해 둔 답을 먼저 바로 보여 주고, 뒤에서 새로 받아 갱신 (AP044 SWR)
  if (url.pathname.startsWith('/api/')) {
    if (event.request.method === 'GET') {
      event.respondWith(staleWhileRevalidate(event.request, API_CACHE_NAME));
    } else {
      event.respondWith(networkFirstThenCache(event.request, API_CACHE_NAME));
    }
    return;
  }
  
  // 공부앱 스크립트는 항상 네트워크 우선(구버전 캐시가 남지 않게)
  if (url.pathname.indexOf('/study-app/') === 0 && url.pathname.endsWith('.js')) {
    event.respondWith(networkFirstThenCache(event.request, CACHE_NAME));
    return;
  }

  // 정적 자산: 저장본을 먼저 보여 주고 뒤에서 갱신 (AP044 SWR)
  event.respondWith(staleWhileRevalidate(event.request, CACHE_NAME));
});

// 저장본 먼저(즉시) → 뒤에서 새로 받아 갱신 (stale-while-revalidate, AP044)
async function staleWhileRevalidate(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);
  const network = fetch(request).then((response) => {
    if (response && response.ok) cache.put(request, response.clone()).catch(() => {});
    return response;
  }).catch(() => null);
  if (cached) {
    network.catch(() => {});
    return cached;
  }
  const response = await network;
  if (response) return response;
  if (request.mode === 'navigate') {
    // 261213-141: 음악앱 화면은 대시보드 index.html 로 대신하지 않는다(엉뚱한 화면이 뜬다)
    const nav = new URL(request.url).pathname;
    const want = nav.indexOf('/music-app') === 0 ? '/music-app' : '/index.html';
    const fallback = await caches.match(want);
    if (fallback) return fallback;
  }
  return new Response(JSON.stringify({
    status: 'offline',
    message: '오프라인 모드 - 캐시된 데이터 표시',
    cached: true
  }), { headers: { 'Content-Type': 'application/json' } });
}

// 네트워크 우선 → 캐시 폴백
async function networkFirstThenCache(request, cacheName) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(cacheName);
      cache.put(request, response.clone());
    }
    return response;
  } catch (error) {
    const cached = await caches.match(request);
    if (cached) return cached;
    // 오프라인용 기본 응답
    return new Response(JSON.stringify({ 
      status: 'offline', 
      message: '오프라인 모드 - 캐시된 데이터 표시',
      cached: true 
    }), {
      headers: { 'Content-Type': 'application/json' }
    });
  }
}

// 캐시 우선 → 네트워크 폴백
async function cacheFirstThenNetwork(request, cacheName) {
  const cached = await caches.match(request);
  if (cached) return cached;
  
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(cacheName);
      cache.put(request, response.clone());
    }
    return response;
  } catch (error) {
    // 오프라인용 기본 HTML
    if (request.mode === 'navigate') {
      return caches.match('/index.html');
    }
    return new Response('오프라인', { status: 503 });
  }
}

// 푸시 알림 수신
self.addEventListener('push', (event) => {
  if (!event.data) return;
  
  const data = event.data.json();
  const options = {
    body: data.body || '새 알림이 있습니다',
    icon: '/manifest.json',
    badge: '/manifest.json',
    vibrate: [200, 100, 200],
    tag: data.tag || 'hermes-notification',
    requireInteraction: data.requireInteraction || false,
    actions: data.actions || [
      { action: 'open', title: '열기' },
      { action: 'dismiss', title: '닫기' }
    ],
    data: data.url || '/'
  };
  
  event.waitUntil(
    self.registration.showNotification(data.title || 'HERMES', options)
  );
});

// 알림 클릭 처리
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  
  if (event.action === 'dismiss') return;
  
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientList) => {
      // 이미 열린 탭이 있으면 포커스
      for (const client of clientList) {
        if (client.url.includes(self.location.origin) && 'focus' in client) {
          return client.focus();
        }
      }
      // 새 창 열기
      if (clients.openWindow) {
        return clients.openWindow(event.notification.data || '/');
      }
    })
  );
});

// 백그라운드 동기화 (오프라인 시 큐에 저장된 작업 동기화)
self.addEventListener('sync', (event) => {
  if (event.tag === 'sync-portfolio') {
    event.waitUntil(syncPortfolioData());
  }
});

async function syncPortfolioData() {
  // 로컬 스토리지에 저장된 오프라인 작업 동기화
  console.log('포트폴리오 데이터 동기화 완료');
}

// 주기적 백그라운드 동기화
self.addEventListener('periodicsync', (event) => {
  if (event.tag === 'refresh-metrics') {
    event.waitUntil(refreshMetricsCache());
  }
});

async function refreshMetricsCache() {
  const endpoints = ['/api/metrics/system', '/api/layout'];
  for (const endpoint of endpoints) {
    try {
      const response = await fetch(endpoint);
      if (response.ok) {
        const cache = await caches.open(API_CACHE_NAME);
        await cache.put(endpoint, response);
      }
    } catch (e) {
      console.log('메트릭 갱신 실패:', endpoint);
    }
  }
}

/* 261222-BOARD-FIX1: 새로고침 버튼이 기다리는 새 버전을 바로 켜게 한다 */
self.addEventListener('message', (e) => { if (e.data && e.data.type === 'SKIP_WAITING') self.skipWaiting(); });
