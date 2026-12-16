/* 샐러맨더 서비스워커 — 오프라인 기본 캐시.
   범위(scope)는 이 파일이 있는 폴더(/figure-DB/)다.
   - 페이지 이동: 네트워크 우선, 실패하면 캐시, 그래도 없으면 offline.html
   - 정적 자산(css/js/아이콘): 캐시 우선 + 뒤에서 갱신(stale-while-revalidate)
   - 피규어 사진: 캐시 우선, 개수 상한을 두고 오래된 것부터 정리
   - 다른 출처(Supabase 등)와 GET이 아닌 요청은 건드리지 않는다. */
var VERSION = "salamander-v1";
var SHELL = VERSION + "-shell";
var RUNTIME = VERSION + "-runtime";
var IMAGES = VERSION + "-images";
var IMAGE_LIMIT = 300;
var PRECACHE = [
  "./",
  "index.html",
  "offline.html",
  "manifest.webmanifest",
  "assets/style.css",
  "assets/app.js",
  "assets/pwa.js",
  "assets/icons/icon-192.png",
  "assets/icons/icon-512.png"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(SHELL).then(function (cache) {
      return cache.addAll(PRECACHE);
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (key) {
        if (key.indexOf(VERSION) !== 0) return caches.delete(key);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

function trimCache(name, limit) {
  return caches.open(name).then(function (cache) {
    return cache.keys().then(function (keys) {
      if (keys.length <= limit) return;
      return Promise.all(keys.slice(0, keys.length - limit).map(function (k) {
        return cache.delete(k);
      }));
    });
  });
}

self.addEventListener("fetch", function (event) {
  var req = event.request;
  if (req.method !== "GET") return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).then(function (res) {
        var copy = res.clone();
        caches.open(RUNTIME).then(function (cache) { cache.put(req, copy); });
        return res;
      }).catch(function () {
        return caches.match(req, { ignoreSearch: true }).then(function (hit) {
          return hit || caches.match("offline.html");
        });
      })
    );
    return;
  }

  var isImage = /\.(webp|png|jpg|jpeg|gif|svg)$/i.test(url.pathname);
  if (isImage) {
    event.respondWith(
      caches.match(req).then(function (hit) {
        if (hit) return hit;
        return fetch(req).then(function (res) {
          if (res.ok) {
            var copy = res.clone();
            caches.open(IMAGES).then(function (cache) {
              cache.put(req, copy).then(function () { trimCache(IMAGES, IMAGE_LIMIT); });
            });
          }
          return res;
        });
      })
    );
    return;
  }

  event.respondWith(
    caches.match(req).then(function (hit) {
      var network = fetch(req).then(function (res) {
        if (res.ok) {
          var copy = res.clone();
          caches.open(RUNTIME).then(function (cache) { cache.put(req, copy); });
        }
        return res;
      }).catch(function () { return hit; });
      return hit || network;
    })
  );
});
