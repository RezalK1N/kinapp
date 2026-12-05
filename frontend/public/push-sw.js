/* Notifications push de Kinapp, chargé par le service worker (workbox importScripts).
   Le serveur envoie {title, body, url, tag, important} (backend/notifs/push.py). */
self.addEventListener("push", (event) => {
  let d = {};
  try {
    d = event.data ? event.data.json() : {};
  } catch (e) {
    d = { body: event.data ? event.data.text() : "" };
  }
  const important = !!d.important;
  event.waitUntil(
    self.registration.showNotification(d.title || "Kinapp", {
      body: d.body || "",
      tag: d.tag || undefined,
      icon: "/pwa-192.png",
      badge: "/favicon-96.png",
      data: { url: d.url || "/" },
      // Une info épinglée reste à l'écran jusqu'à ce qu'on la touche, et vibre plus.
      requireInteraction: important,
      vibrate: important ? [200, 100, 200, 100, 200] : [120],
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  // Toujours une page de Kinapp : on ne garde que le chemin.
  const target = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin);
  const url = self.location.origin + target.pathname + target.search;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const c of list) {
        if (c.url.startsWith(self.location.origin) && "focus" in c) {
          return c.focus().then((w) => (w && "navigate" in w ? w.navigate(url) : w));
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});
