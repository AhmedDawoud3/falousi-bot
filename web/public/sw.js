const SHELL = "falousi-shell-v6";
const SHELL_URLS = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-180.png", "/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL).then((cache) => cache.addAll(SHELL_URLS).catch(() => {})),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((n) => n !== SHELL).map((n) => caches.delete(n)))),
  );
  self.clients.claim();
});

function isHtmlAssetPoison(url, response) {
  const ctype = (response.headers.get("content-type") || "").toLowerCase();
  return url.pathname.startsWith("/assets/") && ctype.includes("text/html");
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname === "/login" || url.pathname === "/logout") {
    return;
  }

  const isHtmlEntry =
    request.mode === "navigate" || url.pathname === "/" || url.pathname === "/index.html";
  const isImmutableAsset = url.pathname.startsWith("/assets/");

  event.respondWith(
    caches.open(SHELL).then(async (cache) => {
      if (isHtmlEntry) {
        try {
          const response = await fetch(request);
          if (response && response.ok && response.type === "basic") {
            cache.put(request, response.clone()).catch(() => {});
          }
          return response;
        } catch {
          return (await cache.match(request)) || (await cache.match("/"));
        }
      }

      if (isImmutableAsset) {
        const cached = await cache.match(request);
        if (cached) return cached;
        const response = await fetch(request);
        if (
          response &&
          response.ok &&
          response.type === "basic" &&
          !isHtmlAssetPoison(url, response)
        ) {
          cache.put(request, response.clone()).catch(() => {});
        }
        return response;
      }

      const cached = await cache.match(request);
      const network = fetch(request)
        .then((response) => {
          if (
            response &&
            response.ok &&
            response.type === "basic" &&
            !isHtmlAssetPoison(url, response)
          ) {
            cache.put(request, response.clone()).catch(() => {});
          }
          return response;
        })
        .catch(() => cached);
      return cached || network;
    }),
  );
});
