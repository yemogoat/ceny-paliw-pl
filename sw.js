const CACHE_NAME = "ceny-paliw-v1.1";
const STATIC_ASSETS = ["./", "./index.html", "./manifest.json", "./icons/icon-192.svg"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  // Dla danych cenowych: najpierw sieć, przy braku zasięgu cache
  if (req.url.includes("data/ceny.json")) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy));
          return res;
        })
        .catch(() => caches.match(req))
    );
    return;
  }

  // Dla reszty: cache first, fallback do sieci
  event.respondWith(
    caches.match(req).then((cached) => cached || fetch(req))
  );
});
