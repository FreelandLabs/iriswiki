// KidzNook service worker: pages you open keep working offline. No data leaves the device.
const VERSION = 'kidznook-v2'; // bumping this clears every device's old cache
const SHELL = ['/', '/offline/', '/manifest.webmanifest', '/icons/icon-192.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.pathname.startsWith('/api/')) return; // reports and hidden list: always live

  if (req.mode === 'navigate') {
    // Pages: network first so updates show, cache as a fallback.
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          if (res.ok) caches.open(VERSION).then((c) => c.put(req, copy));
          return res;
        })
        .catch(() => caches.match(req).then((hit) => hit || caches.match('/offline/'))),
    );
    return;
  }

  // Scripts, styles, fonts, search index and images: cache first.
  // Pictures come from img.kidznook.org, and the browser hides whether those responses worked
  // ("opaque"). A failed one cached once would show as a missing picture forever, so a cached
  // opaque response is always refreshed in the background and fixes itself on the next view.
  const save = (res) => {
    if (res.ok || res.type === 'opaque') {
      const copy = res.clone();
      caches.open(VERSION).then((c) => c.put(req, copy));
    }
    return res;
  };
  event.respondWith(
    caches.match(req).then((hit) => {
      if (hit && hit.type === 'opaque') event.waitUntil(fetch(req).then(save).catch(() => {}));
      return hit || fetch(req).then(save);
    }),
  );
});
