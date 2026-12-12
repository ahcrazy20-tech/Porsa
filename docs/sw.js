// Service worker: the app works offline with the last files it saw.
// Network first, so a new version shows up on the next open with internet.
const CACHE = "porsa-v13";
const SHELL = ["./", "index.html", "css/style.css", "js/app.js", "js/calc.js", "js/charts.js", "js/explain.js", "js/ai.js", "js/news.js", "js/groq.js", "js/tracker.js", "js/quick.js", "js/version.js", "js/learn.js",
  "manifest.webmanifest", "icons/icon-192.png", "icons/icon-512.png", "data/sample.json"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin) return; // daily data: app.js keeps its own copy
  e.respondWith(
    fetch(e.request)
      .then((r) => {
        if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
        return r;
      })
      .catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
