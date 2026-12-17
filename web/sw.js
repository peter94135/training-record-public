const CACHE = "training-shell-v34";
const SHELL = [
  "/",
  "/index.html",
  "/style.css?v=34",
  "/api.js?v=34",
  "/records.js?v=34",
  "/stats.js?v=34",
  "/training.js?v=34",
  "/timer.js?v=34",
  "/settings.js?v=34",
  "/missing.js?v=34",
  "/app.js?v=34",
  "/manifest.webmanifest?v=34",
  "/icons/icon-192.png?v=34",
  "/icons/icon-512.png?v=34",
  "/icons/icon-maskable-512.png?v=34",
  "/icons/apple-touch-icon.png?v=34",
];
self.addEventListener("install", (e) => {
  e.waitUntil(
    caches
      .open(CACHE)
      .then((c) => c.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith("training-shell-") && k !== CACHE)
            .map((k) => caches.delete(k)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (
    e.request.method !== "GET" ||
    url.origin !== location.origin ||
    (url.pathname === "/api" || url.pathname.startsWith("/api/")) ||
    url.pathname === "/healthz"
  )
    return;
  if (!SHELL.includes(url.pathname + url.search) && !e.request.mode.includes("navigate")) return;
  e.respondWith(
    fetch(e.request).catch(() =>
      caches
        .match(e.request)
        .then((r) => r || (e.request.mode === "navigate" ? caches.match("/") : Response.error())),
    ),
  );
});
self.addEventListener("push", (event) => {
  event.waitUntil(
    self.registration.showNotification("休息時間到", {
      body: "準備下一組",
      tag: "training-rest",
      icon: "/icons/icon-192.png?v=34",
    }),
  );
});
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then((windows) => (windows.length ? windows[0].focus() : clients.openWindow("/"))),
  );
});
