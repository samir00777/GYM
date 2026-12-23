{% load static %}// Keeps the design files and an offline page on the phone. Personal pages are never stored.
const CACHE = "gainzfit-{{ version }}";
const OFFLINE = "{% url 'core:offline' %}";
const FILES = [
  OFFLINE,
{% for file in files %}  "{% static file %}",
{% endfor %}];

self.addEventListener("install", (event) => {
  // Fetched without cookies, so the stored offline page is the logged-out one.
  const requests = FILES.map((url) => new Request(url, { credentials: "omit", cache: "reload" }));
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(requests)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE)));
  } else if (url.pathname.startsWith("{% get_static_prefix %}")) {
    // Newest file when online, stored copy when not.
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(request).then((hit) => hit || Response.error()))
    );
  }
});
