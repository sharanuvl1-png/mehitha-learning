// Tiki offline support: the app and its fonts are kept so it opens with no internet.
const CACHE = "tiki-standalone-v32";
const MEDIA = "tiki-media-keep"; // pictures, fonts and voice saved for offline; kept across updates
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "fonts/fonts.css", "voice/index.json", "offline.json"];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => Promise.all(SHELL.map(u => c.add(u).catch(() => {})))).then(() => self.skipWaiting()));
});
// Voice clips that were re-recorded (letter names like "A for apple" were said wrongly): drop the old saved copies.
const REDO = "10nrf61 11rhd7a 11vkzfr 12pn63f 12srrbr 13s3lef 14tcztz 15ko431 15o0qjl 172hjc 197hmen 19e0q5u 19u38sp 1apt5dq 1d4w0tf 1dsi7yv 1elcmuz 1fdpb8d 1gs5q03 1haat8g 1hua0me 1ie980c 1jwpl5f 1kyze5g 1lej09v 1me83xl 1mw372v 1no1o6t 1o3cgf4 1oedrjs 1pkm8uu 1rqfave 1sgg23d 1ti79ph 1tis4te 1tm0kor 1tm6vop 1tu1jqy 1uhhobn 1uychc4 1vn7lv7 1vshpql 1waq2j7 1wz61m6 1x6gx2 1yw1wq0 1yz956t 2x8ouh 36ze2i 38dsia 4afwy2 4l0bt7 4z23jr 5b0dn9 5b6on7 5f5438 5js07i 5jyb7g 5kzzc8 7embs3 7rusxo 7ydwq 84owo 893xo 8x1inu 8zk20a 9ps0sh bs0uz9 e3hi5 e69bs5 gb400l h6mch0 kow20i ms357c mvad59 mvvhqv mx4wg2 n25vbz nc3xdq ndwvw3 oabhsc oc9f2b p34ibj pg0s3k q1oi2i qkear9 qnkllf rcl01f rmhvy7 thq0t to10r u0a50m u394wd uboxk8 uiexk8 uueq8z uyjf9t vjxx0c vvdrqj w6b176 w6dens w9qh35 wf6qyg wrsbqv x25rnb xcaqyc xgtffg yhabbe ytpct2 za2zxo zqw4p2".split(" ");
self.addEventListener("activate", e => {
  e.waitUntil(caches.open(MEDIA).then(c => Promise.all(REDO.map(k => c.delete(new URL("voice/en/" + k + ".mp3", self.registration.scope).href).catch(() => {})))).catch(() => {}).then(() => caches.keys()).then(keys => Promise.all(keys.filter(k => k.startsWith("tiki-") && k !== CACHE && k !== MEDIA).map(k => caches.delete(k))))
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
