/* Offline-first service worker: app shell, Tailwind, htmx, catalog and key staff pages. */
const VERSION = 'v1';
const STATIC = `pos-static-${VERSION}`, PAGES = `pos-pages-${VERSION}`, DATA = `pos-data-${VERSION}`;
const PRECACHE = ['/static/css/app.css', '/static/js/htmx.min.js', '/static/js/app.js', '/static/js/offline-sync.js',
  '/static/js/printer.js', '/static/js/pos.js', '/static/js/kds.js', '/static/js/menu.js', '/static/js/orders.js', '/static/js/inventory.js', '/static/js/recipes.js', '/static/js/owner.js', '/static/js/menu-manage.js',
  '/static/icons/icon.svg', '/static/icons/icon-192.png', '/offline/'];
const PAGE_PATHS = ['/pos/', '/menu/', '/orders/', '/kds/', '/inventory/'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(STATIC).then((c) => Promise.all(PRECACHE.map((u) => c.add(u).catch(() => {})))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => ![STATIC, PAGES, DATA].includes(k)).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('message', (e) => {            // sent on sign-out so a shared tablet keeps no cached screens
  if (e.data && e.data.type === 'purge') e.waitUntil(Promise.all([caches.delete(PAGES), caches.delete(DATA)]));
});

async function networkFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const res = await fetch(req);
    if (res.ok && !res.redirected) cache.put(req, res.clone());
    return res;
  } catch (_) {
    return (await cache.match(req, { ignoreVary: true })) || null;
  }
}
async function staleWhileRevalidate(req) {
  const cache = await caches.open(STATIC);
  const hit = await cache.match(req);
  const net = fetch(req).then((res) => { if (res.ok) cache.put(req, res.clone()); return res; }).catch(() => hit);
  return hit || net;
}

self.addEventListener('fetch', (e) => {
  const req = e.request; if (req.method !== 'GET') return;
  const url = new URL(req.url); if (url.origin !== location.origin) return;
  if (url.pathname.startsWith('/static/')) return e.respondWith(staleWhileRevalidate(req));
  if (url.pathname === '/pos/api/catalog/') return e.respondWith(networkFirst(req, DATA).then((r) => r || new Response('{}', { status: 503, headers: { 'Content-Type': 'application/json' } })));
  if (req.mode === 'navigate') {
    e.respondWith((PAGE_PATHS.includes(url.pathname) ? networkFirst(req, PAGES) : fetch(req).catch(() => null))
      .then((r) => r || caches.match('/offline/')));
  }
});
