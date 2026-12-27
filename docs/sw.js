// Lets the website be installed as an app and open without a connection. Only this
// site's own files are cached. Lookups to ScamSniffer and GoPlus always go to the
// network, so results are never stale.
const CACHE = "kestrel-site-v4";
const SHELL = [
  "./", "./index.html", "./site.css", "./favicon.svg", "./manifest.webmanifest", "./icon-192.png", "./icon-512.png", "./img/approvals.webp", "./img/paper.webp", "./img/ledger.webp",
  "./check/", "./check/index.html", "./check/app.js", "./check/checker.js", "./check/rules.js", "./check/model.js", "./check/signing.js",
  "./fonts/schibsted-grotesk-400.woff2", "./fonts/schibsted-grotesk-600.woff2", "./fonts/schibsted-grotesk-800.woff2",
  "./fonts/ibm-plex-mono-400.woff2",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()),
  );
});

// Network first, so a new release shows up straight away; the cache is the offline fallback.
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  event.respondWith(
    fetch(event.request)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(event.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(event.request, { ignoreSearch: true })),
  );
});
