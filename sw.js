const version = "cadence-shell-v15";
const files = [
  "./",
  "index.html",
  "styles.css",
  "app.js",
  "converter.js",
  "converter.css",
  "filter.js",
  "adblock/rules.json",
  "links.js",
  "youtube.js",
  "spotify.js",
  "csv.js",
  "ytapi.js",
  "archive.js",
  "panel.js",
  "sound.js",
  "icons.svg",
  "vendor/lamejs.js",
  ...Array.from({ length: 8 }, (_, i) => "images/" + i + ".jpg"),
];
const urls = files.map((f) => new URL(f, self.registration.scope).href);
self.addEventListener("install", (event) =>
  event.waitUntil(caches.open(version).then((cache) => cache.addAll(urls))),
);
self.addEventListener("activate", (event) => {
  event.waitUntil(
    Promise.all([
      self.clients.claim(),
      caches.delete("cadence-shell-v1"),
      caches.delete("cadence-shell-v2"),
      caches.delete("cadence-shell-v3"),
      caches.delete("cadence-shell-v4"),
      caches.delete("cadence-shell-v5"),
      caches.delete("cadence-shell-v6"),
      caches.delete("cadence-shell-v7"),
      caches.delete("cadence-shell-v8"),
      caches.delete("cadence-shell-v9"),
      caches.delete("cadence-shell-v10"),
      caches.delete("cadence-shell-v11"),
      caches.delete("cadence-shell-v12"),
      caches.delete("cadence-shell-v13"),
      caches.delete("cadence-shell-v14"),
    ]),
  );
});
// Only the app's own cross-origin requests reach this worker. A third-party
// player's document has a different origin and needs the desktop page filter.
let adHosts;
async function external(request, hostname) {
  const cache = await caches.open(version);
  if (!adHosts) {
    const rules = await cache.match("./adblock/rules.json");
    if (rules) {
      adHosts = (await rules.json())
        .filter((rule) => rule.action.type === "block")
        .flatMap((rule) => rule.condition.requestDomains);
    }
  }
  if (
    adHosts?.some((host) => hostname === host || hostname.endsWith("." + host))
  ) {
    const settings = await caches.open("cadence-settings");
    if (!(await settings.match("./filter-disabled"))) return Response.error();
  }
  return fetch(request);
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (
    url.origin !== self.location.origin &&
    ["http:", "https:"].includes(url.protocol)
  ) {
    event.respondWith(external(event.request, url.hostname.replace(/\.$/, "")));
  } else if (urls.includes(event.request.url))
    event.respondWith(
      (async () => {
        const saved = await (await caches.open(version)).match(event.request);
        if (!saved) return fetch(event.request);
        // One bar of signal can hang for minutes, so fall back after 3 s.
        return Promise.race([
          fetch(event.request).catch(() => saved),
          new Promise((done) => setTimeout(done, 3000, saved)),
        ]);
      })(),
    );
});
