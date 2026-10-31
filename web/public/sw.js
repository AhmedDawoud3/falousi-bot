// Keeps the app shell on the phone, so screens appear at once while the backend wakes up. API answers are never cached.
const CACHE = "falousi-shell-v1";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  const skip = event.request.method !== "GET" || url.origin !== location.origin;
  if (skip || url.pathname.startsWith("/api/") || url.pathname === "/login") return;

  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const key = event.request.mode === "navigate" ? "/" : event.request;
      const cached = await cache.match(key);
      const fresh = fetch(event.request).then((response) => {
        if (response.ok) cache.put(key, response.clone());
        return response;
      });
      if (!cached) return fresh;
      fresh.catch(() => {});
      return cached;
    }),
  );
});
