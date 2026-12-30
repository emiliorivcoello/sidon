// SPDX-FileCopyrightText: 2026 the owner of https://github.com/emiliorivcoello/sidon and the contributors
// SPDX-License-Identifier: AGPL-3.0-only
// Keeps the locked page for use without a connection. It never sees readable data.
// Other pages can share this address, so the name of the cache holds the path of this page.
const MINE = "sidon:" + new URL("./", location).pathname + ":";
const CACHE = MINE + "{{VERSION}}";
const FILES = ["./", "./index.html", "./manifest.json", "./icon-180.png", "./icon-192.png", "./icon-512.png"];
self.addEventListener("install", (e) => { self.skipWaiting(); e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES))); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((all) => Promise.all(all.filter((k) => k.startsWith(MINE) && k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  const saved = () => caches.open(CACHE).then((c) => c.match(e.request, { ignoreSearch: true }).then((r) => r || c.match("./index.html")));
  e.respondWith(fetch(e.request, { cache: "no-cache" }).then((r) => {
    if (r.ok && !new URL(e.request.url).search) { const copy = r.clone(); e.waitUntil(caches.open(CACHE).then((c) => c.put(e.request, copy))); }
    return r;
  }).catch(saved));
});
