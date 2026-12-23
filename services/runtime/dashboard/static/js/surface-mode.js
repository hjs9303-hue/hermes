/* 2026-12-14 웹/앱 구별 (뮤즈2)
   홈 화면에 설치해 연 화면(앱)과 브라우저로 연 화면(웹)을 가려
   <html data-surface="app|web"> 로 표시합니다. 모양 값은 surface-mode.css 한곳에서 따로 고쳐요.
   강제 시험: ?surface=app / ?surface=web, 저장 강제: setSurfaceMode('app'|'web'|null) */
(function () {
  "use strict";
  var KEY = "surface-mode-override";

  function forced() {
    try {
      var q = new URLSearchParams(location.search).get("surface");
      if (q === "app" || q === "web") return q;
      var saved = localStorage.getItem(KEY);
      if (saved === "app" || saved === "web") return saved;
    } catch (e) {}
    return null;
  }

  function detect() {
    var f = forced();
    if (f) return f;
    try {
      var q = new URLSearchParams(location.search);
      if (q.get("webapp") === "true") return "app";
      if (window.matchMedia) {
        if (matchMedia("(display-mode: standalone)").matches) return "app";
        if (matchMedia("(display-mode: fullscreen)").matches) return "app";
        if (matchMedia("(display-mode: minimal-ui)").matches) return "app";
      }
      if (window.navigator && navigator.standalone === true) return "app";
      if (document.referrer && document.referrer.indexOf("android-app://") === 0) return "app";
    } catch (e) {}
    return "web";
  }

  function apply() {
    var mode = detect();
    var root = document.documentElement;
    root.setAttribute("data-surface", mode);
    root.classList.toggle("is-app", mode === "app");
    root.classList.toggle("is-web", mode === "web");
    window.__surfaceMode = mode;

    /* 확대 설정도 따로: 앱은 확대 잠금, 웹도 자동 확대·가로 밀림은 막되
       입력칸 16px(surface-mode.css)로 사파리 자동 확대를 없앤다. */
    try {
      var meta = document.querySelector('meta[name="viewport"]');
      if (meta) {
        meta.setAttribute(
          "content",
          "width=device-width,initial-scale=1,viewport-fit=cover"
        );
      }
    } catch (e) {}
    return mode;
  }

  window.setSurfaceMode = function (mode) {
    try {
      if (mode === "app" || mode === "web") localStorage.setItem(KEY, mode);
      else localStorage.removeItem(KEY);
    } catch (e) {}
    return apply();
  };
  window.getSurfaceMode = function () { return window.__surfaceMode || apply(); };

  apply();

  /* 설치 화면으로 바뀌거나 전체화면이 풀리면 다시 판별 */
  try {
    ["standalone", "fullscreen", "minimal-ui"].forEach(function (m) {
      var mq = matchMedia("(display-mode: " + m + ")");
      if (mq.addEventListener) mq.addEventListener("change", apply);
      else if (mq.addListener) mq.addListener(apply);
    });
  } catch (e) {}
})();
