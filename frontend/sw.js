self.addEventListener("push", (e) => {
  let d = {};
  try {
    d = e.data.json();
  } catch (_) {
    d = { title: "House OS", body: e.data ? e.data.text() : "" };
  }
  e.waitUntil(
    self.registration.showNotification(d.title || "House OS", {
      body: d.body || "",
      data: { url: d.url || "/" },
      icon: "/icon-192.png",
      badge: "/icon-192.png",
    }),
  );
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(
    clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then((cs) => {
        for (const c of cs) if ("focus" in c) return c.focus();
        return clients.openWindow(url);
      }),
  );
});

// Offline shell only. Never cache credentials, API results or private downloads.
const shell = "house-shell-v5",
  assets = [
    "/",
    "/index.html",
    "/operations.js",
    "/plus.js",
    "/storage.js",
    "/meters.js",
    "/today.js",
    "/kitchen.js",
    "/home.svg",
    "/ui.css", "/living.css", "/living.js",
  ];
self.addEventListener("install", (e) =>
  e.waitUntil(
    caches
      .open(shell)
      .then((c) => c.addAll(assets))
      .then(() => self.skipWaiting()),
  ),
);
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (
    e.request.method !== "GET" ||
    u.origin !== location.origin ||
    u.search ||
    !assets.includes(u.pathname)
  )
    return;
  e.respondWith(
    fetch(e.request)
      .then(async (r) => {
        if (r.ok) {
          const c = await caches.open(shell);
          await c.put(e.request, r.clone());
        }
        return r;
      })
      .catch(() => caches.match(e.request)),
  );
});
