// 아침열기 앱 서비스워커: 기사 화면은 항상 새것 먼저(매일 새벽 갱신), 안 되면 마지막으로 본 화면.
const VERSION = 'v20';
const CACHE = 'achim-' + VERSION;
const CORE = ['./', './index.html', './app.css', './app.js', './site.css', './site.js', './history.js', './columns.js', './archive.js', './yakgwan.js', './background.js', './manifest.webmanifest',
  './icons/icon-192.png', './icons/icon-512.png', './icons/apple-touch-icon.png', './icons/favicon-32.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(CORE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith('achim-') && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const sameOrigin = url.origin === self.location.origin;

  // 기사 화면: 네트워크 먼저, 실패하면 저장해 둔 화면
  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put('./index.html', copy));
      return res;
    }).catch(() => caches.match('./index.html').then((r) => r || caches.match('./'))));
    return;
  }

  // 카드 보관함 주소는 늘 새로 받음
  if (sameOrigin && url.pathname.endsWith('/card_api.json')) return;

  // 지난 기사·배경자료(매일 늘어남): 새것 먼저, 인터넷이 안 되면 마지막으로 받은 것
  if (sameOrigin && (url.pathname.includes('/data/history/') || url.pathname.includes('/data/background/') || url.pathname.includes('/background/'))) {
    e.respondWith(fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
      return res;
    }).catch(() => caches.match(req, { ignoreSearch: true })));
    return;
  }

  // 앱 파일(같은 주소)·글꼴: 저장본을 먼저 쓰고 뒤에서 새로 받아 둠
  const isFont = url.hostname === 'cdn.jsdelivr.net' && url.pathname.includes('/pretendard');
  if (sameOrigin || isFont) {
    e.respondWith(caches.match(req).then((cached) => {
      const net = fetch(req).then((res) => {
        if (res && (res.ok || res.type === 'opaque')) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copy));
        }
        return res;
      }).catch(() => cached);
      return cached || net;
    }));
  }
  // 그 밖(기사 원문, 유튜브 등)은 손대지 않음
});

// 아침 알림: 보관함 서버가 보낸 알림을 띄우고, 누르면 사이트를 연다
self.addEventListener('push', (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {}; }
  e.waitUntil(self.registration.showNotification(d.title || '아침열기 News', {
    body: d.body || '오늘 기사가 올라왔어요.',
    icon: 'icons/icon-192.png',
    badge: 'icons/icon-192.png',
    tag: d.tag || 'achim',
    data: { url: d.url || './' },
  }));
});

self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || './';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((list) => {
    for (const c of list) {
      if (c.url.startsWith(self.registration.scope) && 'focus' in c) return c.navigate(url).then((w) => (w || c).focus()).catch(() => c.focus());
    }
    return self.clients.openWindow(url);
  }));
});
