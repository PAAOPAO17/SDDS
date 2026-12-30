const CACHE = "pcr-v2";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(
  caches.keys().then(l => Promise.all(l.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));

// Open the app even when the PC is off (it will show "PC offline"). Only the app itself is kept, never a PhoneDeck page.
self.addEventListener("fetch", e => {
  if (e.request.mode !== "navigate") return;
  const live = fetch(e.request).then(r => {
    if (r.headers.get("X-PCR-Home")) { const c = r.clone(); caches.open(CACHE).then(x => x.put("/", c)); }
    return r;
  });
  const kept = () => caches.match("/").then(r => r || live);
  e.respondWith(Promise.race([live, new Promise(ok => setTimeout(ok, 8000))]).then(r => r || kept()).catch(kept));
});

self.addEventListener("push", e => {
  const d = e.data ? e.data.json() : {};
  e.waitUntil(self.registration.showNotification(d.title || "Master Control", {
    body: d.body || "", icon: "/icon-192.png", badge: "/icon-192.png", tag: d.tag || "pc-status", renotify: true, ...(d.alarm ? {requireInteraction: true, vibrate: [400, 150, 400, 150, 800]} : {})
  }));
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({type: "window"}).then(l => l.length ? l[0].focus() : self.clients.openWindow("/")));
});
