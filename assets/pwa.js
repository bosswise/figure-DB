/* 샐러맨더 PWA: 서비스워커 등록 + 앱 설치 안내 배너.
   설치 배너는 한 번 닫으면 14일 동안 다시 뜨지 않는다. */
(function () {
  "use strict";
  var script = document.currentScript;
  var root = script && script.src
    ? script.src.replace(/assets\/pwa\.js(\?.*)?$/, "")
    : new URL("./", location.href).href;

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register(root + "sw.js", { scope: root })
        .catch(function () { /* 오프라인 기능만 꺼지고 사이트는 그대로 동작 */ });
    });
  }

  var standalone = window.matchMedia("(display-mode: standalone)").matches
    || window.navigator.standalone === true;
  if (standalone) return;

  var DISMISS_KEY = "pwaInstallDismissedAt";
  try {
    var dismissed = Number(localStorage.getItem(DISMISS_KEY) || 0);
    if (dismissed && Date.now() - dismissed < 14 * 24 * 3600 * 1000) return;
  } catch (e) { /* localStorage 불가 환경이면 배너만 생략 */ return; }

  function dismiss(banner) {
    try { localStorage.setItem(DISMISS_KEY, String(Date.now())); } catch (e) {}
    if (banner && banner.parentNode) banner.parentNode.removeChild(banner);
  }

  function showBanner(message, actionLabel, onAction) {
    if (document.querySelector(".pwa-banner")) return;
    var banner = document.createElement("div");
    banner.className = "pwa-banner";
    banner.setAttribute("role", "region");
    banner.setAttribute("aria-label", "앱 설치 안내");
    var text = document.createElement("span");
    text.className = "pwa-banner-text";
    text.textContent = message;
    banner.appendChild(text);
    if (actionLabel && onAction) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pwa-banner-btn";
      btn.textContent = actionLabel;
      btn.addEventListener("click", function () { onAction(banner); });
      banner.appendChild(btn);
    }
    var close = document.createElement("button");
    close.type = "button";
    close.className = "pwa-banner-close";
    close.setAttribute("aria-label", "설치 안내 닫기");
    close.textContent = "닫기";
    close.addEventListener("click", function () { dismiss(banner); });
    banner.appendChild(close);
    document.body.appendChild(banner);
  }

  var deferredPrompt = null;
  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    showBanner("샐러맨더를 앱으로 설치하면 홈 화면에서 바로 열 수 있어요.",
      "앱 설치", function (banner) {
        if (!deferredPrompt) { dismiss(banner); return; }
        deferredPrompt.prompt();
        deferredPrompt.userChoice.then(function () {
          deferredPrompt = null;
          dismiss(banner);
        });
      });
  });

  window.addEventListener("appinstalled", function () {
    var banner = document.querySelector(".pwa-banner");
    if (banner) dismiss(banner);
  });

  // iOS 사파리는 설치 프롬프트가 없어 수동 안내를 띄운다.
  var isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent)
    || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  if (isIOS) {
    window.addEventListener("load", function () {
      setTimeout(function () {
        showBanner("앱으로 설치하려면 공유 버튼을 누르고 ‘홈 화면에 추가’를 선택하세요.");
      }, 1200);
    });
  }
})();
