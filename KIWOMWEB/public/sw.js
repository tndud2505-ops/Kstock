self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.map((key) => caches.delete(key)));

      await self.clients.claim();

      const clients = await self.clients.matchAll({
        type: "window",
        includeUncontrolled: true,
      });

      for (const client of clients) {
        try {
          await client.navigate(client.url);
        } catch {
          // Ignore navigation failures while unregistering the stale worker.
        }
      }

      await self.registration.unregister();
    })(),
  );
});
