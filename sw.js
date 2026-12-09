// Tiki offline support: the app and its fonts are kept so it opens with no internet.
const CACHE = "tiki-standalone-v31";
const MEDIA = "tiki-media-keep"; // pictures, fonts and voice saved for offline; kept across updates
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "fonts/fonts.css", "voice/index.json", "offline.json"];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => Promise.all(SHELL.map(u => c.add(u).catch(() => {})))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith("tiki-") && k !== CACHE && k !== MEDIA).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET" || req.headers.has("range")) return;
  const url = new URL(req.url);
  if (url.origin !== location.origin && !url.host.startsWith("fonts.")) return;
  const fresh = url.origin === location.origin && !/\.(mp3|png|webp|woff2)$/.test(url.pathname);
  if (!fresh && url.origin === location.origin) {
    // Pictures, fonts and voice clips: use the saved copy first so the app works offline.
    // Look only in the media cache by exact URL: ignoreSearch makes Chrome scan every saved file, which is slow with thousands of clips.
    e.respondWith(caches.open(MEDIA).then(c => c.match(req)).then(hit => hit || caches.match(req)).then(hit => hit || fetch(req).then(res => {
      if (res.ok) { const copy = res.clone(); caches.open(MEDIA).then(c => c.put(req, copy)).catch(() => {}); }
      return res;
    })));
    return;
  }
  // Network first, but if the network is missing or slow (Wi-Fi with no internet), open the saved copy after 3 seconds.
  const saved = () => caches.open(CACHE).then(c => c.match(req, { ignoreSearch: true })).then(r => r || (req.mode === "navigate" ? caches.match("index.html").then(i => i || caches.match("./")) : undefined));
  const net = fetch(req, fresh ? { cache: "no-cache" } : undefined).then(res => {
    if (res.ok || res.type === "opaque") { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {}); }
    return res;
  });
  const slow = new Promise(ok => setTimeout(ok, 3000)).then(saved);
  e.respondWith(Promise.race([net.catch(() => saved()), slow.then(r => r || net)]).then(r => r || net).catch(() => saved()));
});
