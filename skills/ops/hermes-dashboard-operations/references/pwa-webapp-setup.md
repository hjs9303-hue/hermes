# PWA + Telegram WebApp Setup — Hermes Dashboard

Manifest, Service Worker, Telegram WebApp SDK integration, and settings toggles.

## Manifest (`manifest.json`)
```json
{
  "name": "HERMES 2.0 개인 AI 연구소",
  "short_name": "HERMES",
  "description": "개인 AI 연구소 및 통합 인텔리전스 대시보드",
  "start_url": "/?webapp=true",
  "scope": "/",
  "display": "standalone",
  "orientation": "portrait-primary",
  "background_color": "#090d16",
  "theme_color": "#090d16",
  "icons": [
    {
      "src": "data:image/svg+xml,...",
      "sizes": "512x512",
      "type": "image/svg+xml",
      "purpose": "any maskable"
    },
    {
      "src": "data:image/svg+xml,...",
      "sizes": "192x192",
      "type": "image/svg+xml",
      "purpose": "any maskable"
    }
  ],
  "categories": ["finance", "productivity", "utilities"],
  "shortcuts": [
    {
      "name": "투자 브리핑",
      "short_name": "브리핑",
      "url": "/?tab=investment&webapp=true",
      "icons": [{"src": "data:image/svg+xml,...", "sizes": "96x96"}]
    },
    {
      "name": "차트 분석",
      "short_name": "차트",
      "url": "/?tab=charts&webapp=true",
      "icons": [{"src": "data:image/svg+xml,...", "sizes": "96x96"}]
    },
    {
      "name": "모닝 브리핑",
      "short_name": "모닝",
      "url": "/?tab=briefing&webapp=true",
      "icons": [{"src": "data:image/svg+xml,...", "sizes": "96x96"}]
    }
  ],
  "prefer_related_applications": false
}
```

## Service Worker (`sw.js`)
```javascript
const CACHE_NAME = 'hermes-dashboard-v2';
const STATIC_ASSETS = [
  '/',
  '/index.html',
  '/manifest.json',
  '/sw.js'
];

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
  '/api/webapp/info'
];

// Install
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(STATIC_ASSETS))
  );
  self.skipWaiting();
});

// Activate
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then(keys => 
      Promise.all(keys.filter(k => k !== CACHE_NAME && k !== API_CACHE_NAME).map(k => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// Fetch
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  
  // API: Network first, cache fallback
  if (API_ENDPOINTS.some(e => url.pathname.startsWith(e))) {
    event.respondWith(networkFirstThenCache(event.request));
    return;
  }
  
  // Static: Cache first, network fallback
  event.respondWith(cacheFirstThenNetwork(event.request));
});

async function networkFirstThenCache(request) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(API_CACHE_NAME);
      cache.put(request, response.clone());
    }
    return response;
  } catch (e) {
    const cached = await caches.match(request);
    return cached || new Response('Offline', { status: 503 });
  }
}

async function cacheFirstThenNetwork(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(CACHE_NAME);
      cache.put(request, response.clone());
    }
    return response;
  } catch (e) {
    return new Response('Offline', { status: 503 });
  }
}

// Push notifications
self.addEventListener('push', (event) => {
  if (!event.data) return;
  const data = event.data.json();
  event.waitUntil(
    self.registration.showNotification(data.title || 'HERMES', {
      body: data.body || '',
      icon: data.icon || '/manifest.json',
      badge: data.badge || '/manifest.json',
      data: data.url || '/',
      actions: data.actions || []
    })
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil(
    clients.matchAll({ type: 'window' }).then(clients => {
      for (const client of clients) {
        if (client.url === event.notification.data && 'focus' in client) {
          return client.focus();
        }
      }
      return clients.openWindow(event.notification.data);
    })
  );
});

// Periodic sync
self.addEventListener('periodicsync', (event) => {
  if (event.tag === 'refresh-metrics') {
    event.waitUntil(fetch('/api/metrics/system').then(r => r.ok && caches.open(API_CACHE_NAME).then(c => c.put('/api/metrics/system', r))));
  }
});
```

## Telegram WebApp SDK Integration (`index.html` head)
```html
<!-- Telegram WebApp SDK -->
<script src="https://telegram.org/js/telegram-web-app.js"></script>

<script>
// Telegram WebApp 초기화
window.TelegramWebApp = null;
function initTelegramWebApp() {
  if (window.Telegram && window.Telegram.WebApp) {
    window.TelegramWebApp = window.Telegram.WebApp;
    const tg = window.TelegramWebApp;
    
    // 초기화
    tg.ready();
    tg.expand(); // 풀스크린
    
    // 메인 버튼
    tg.MainButton.setParams({
      text: '📈 투자 브리핑 열기',
      color: '#3b82f6',
      text_color: '#ffffff',
      is_visible: true
    });
    tg.MainButton.onClick(() => {
      window.location.href = '/?tab=investment&webapp=true';
    });
    tg.MainButton.show();
    
    // 백 버튼
    tg.BackButton.onClick(() => {
      if (window.location.pathname !== '/') window.history.back();
      else tg.close();
    });
    
    // 햅틱
    window.hapticFeedback = (type = 'light') => {
      if (tg.HapticFeedback) tg.HapticFeedback.impactOccurred(type);
    };
    
    // 테마 동기화
    document.documentElement.dataset.theme = tg.colorScheme || 'dark';
    
    // 사용자 정보
    window.tgUser = tg.initDataUnsafe?.user || null;
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initTelegramWebApp);
} else {
  initTelegramWebApp();
}
</script>
```

## Settings Feature Toggles (localStorage keys)
| Toggle | Key | Default | Off Behavior |
|--------|-----|---------|--------------|
| WebSocket | `hermes-env-websocket` | `true` | Close WS, no reconnect |
| PWA | `hermes-env-pwa` | `true` | Unregister SW |
| WebApp | `hermes-env-webapp` | `true` | Hide buttons, disable haptic/biometric |
| SW Auto-reg | `hermes-env-sw` | `true` | Skip auto-register |

```javascript
// Load settings on settings tab activation
function loadAppEnvSettings() {
  const wsEnabled = localStorage.getItem('hermes-env-websocket') !== 'false';
  document.getElementById('toggle-websocket').checked = wsEnabled;
  if (!wsEnabled && window.wsClient) { window.wsClient.close(); window.wsClient = null; }
  
  const pwaEnabled = localStorage.getItem('hermes-env-pwa') !== 'false';
  document.getElementById('toggle-pwa').checked = pwaEnabled;
  if (!pwaEnabled && 'serviceWorker' in navigator) {
    navigator.serviceWorker.getRegistrations().then(regs => regs.forEach(r => r.unregister()));
  }
  
  const webappEnabled = localStorage.getItem('hermes-env-webapp') !== 'false';
  document.getElementById('toggle-webapp').checked = webappEnabled;
  if (!webappEnabled && window.TelegramWebApp) {
    window.TelegramWebApp.BackButton.hide();
    window.TelegramWebApp.MainButton.hide();
  }
  
  const swEnabled = localStorage.getItem('hermes-env-sw') !== 'false';
  document.getElementById('toggle-sw').checked = swEnabled;
}

// Toggle handlers
function toggleWebSocket(enabled) {
  localStorage.setItem('hermes-env-websocket', enabled);
  if (enabled) connectWebSocket(); else if (window.wsClient) { window.wsClient.close(); window.wsClient = null; }
}

function togglePWA(enabled) {
  localStorage.setItem('hermes-env-pwa', enabled);
  if (enabled && 'serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js');
  else if ('serviceWorker' in navigator) navigator.serviceWorker.getRegistrations().then(regs => regs.forEach(r => r.unregister()));
}

function toggleWebApp(enabled) {
  localStorage.setItem('hermes-env-webapp', enabled);
  if (enabled && window.TelegramWebApp) { window.TelegramWebApp.expand(); window.TelegramWebApp.MainButton.show(); }
  else if (window.TelegramWebApp) { window.TelegramWebApp.BackButton.hide(); window.TelegramWebApp.MainButton.hide(); }
}

function toggleSW(enabled) {
  localStorage.setItem('hermes-env-sw', enabled);
  if (enabled && 'serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js');
}
```

## CSS Toggle Switch
```css
.toggle-switch {
  position: relative; display: inline-block; width: 48px; height: 28px; flex-shrink: 0;
}
.toggle-switch input { opacity: 0; width: 0; height: 0; }
.toggle-slider {
  position: absolute; cursor: pointer; top: 0; left: 0; right: 0; bottom: 0;
  background-color: #374151; border: 1px solid var(--border);
  transition: .3s; border-radius: 28px;
}
.toggle-slider:before {
  position: absolute; content: ""; height: 20px; width: 20px; left: 3px; bottom: 3px;
  background-color: #9ca3af; transition: .3s; border-radius: 50%;
}
.toggle-switch input:checked + .toggle-slider { background-color: #3b82f6; border-color: #3b82f6; }
.toggle-switch input:checked + .toggle-slider:before { transform: translateX(20px); background-color: #fff; }
```

## HTML Toggle Markup
```html
<label class="toggle-switch">
  <input type="checkbox" id="toggle-websocket" checked onchange="toggleWebSocket(this.checked)">
  <span class="toggle-slider"></span>
</label>
```

## Key Integration Points
1. **Manifest** served at `/manifest.json` (static file)
2. **Service Worker** registered at `/sw.js` (auto on load if enabled)
3. **Telegram SDK** loaded from `telegram.org/js/telegram-web-app.js`
4. **Settings** stored in `localStorage` with `hermes-env-*` prefix
5. **Default ON** — all features enabled unless user disables
6. **Settings tab** calls `loadAppEnvSettings()` on activation