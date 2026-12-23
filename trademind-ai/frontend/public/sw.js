// Caches only the app shell. API responses (your financial data) are never stored on the device.
const C = "tm-shell-1";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((k) => Promise.all(k.filter((x) => x !== C).map((x) => caches.delete(x)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api") || u.pathname === "/ws") return;
  const put = (r) => { if (r.ok) { const k = r.clone(); caches.open(C).then((c) => c.put(e.request.mode === "navigate" ? "/" : e.request, k)); } return r; };
  if (u.pathname.startsWith("/assets/")) e.respondWith(caches.match(e.request).then((m) => m || fetch(e.request).then(put)));
  else e.respondWith(fetch(e.request).then(put).catch(() => caches.match(e.request.mode === "navigate" ? "/" : e.request).then((m) => m || Response.error())));
});
