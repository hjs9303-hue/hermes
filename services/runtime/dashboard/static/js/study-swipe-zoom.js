/* study-swipe-zoom.js (261216-87) - full-width no-hscroll, swipe prev/next, image zoom */
(function () {
  if (window.__studySwipeZoomInit) return;
  window.__studySwipeZoomInit = true;
  var style = document.createElement("style");
  style.id = "study-swipe-zoom-style";
  style.textContent = [
    "html, body { width: 100%; max-width: 100vw; overflow-x: clip; box-sizing: border-box; }",
    "*, *::before, *::after { box-sizing: border-box; }",
    ".ssz-zoomable { cursor: zoom-in; max-width: 100%; height: auto; border-radius: 10px; }",
    "pre, code { white-space: pre-wrap; word-break: break-word; overflow-wrap: anywhere; }",
    ".ssz-table-wrap { width: 100%; max-width: 100%; overflow: visible; }",
    "#ssz-lightbox { position: fixed; inset: 0; z-index: 99999; background: rgba(0,0,0,.86); display: none; align-items: center; justify-content: center; padding: 16px; touch-action: pinch-zoom; }",
    "#ssz-lightbox.open { display: flex; }",
    "#ssz-lightbox img { max-width: 96vw; max-height: 88vh; width: auto; height: auto; object-fit: contain; border-radius: 8px; box-shadow: 0 10px 30px rgba(0,0,0,.5); background: #fff; }",
    "#ssz-lightbox-close { position: fixed; top: 14px; right: 14px; z-index: 100000; border: 0; border-radius: 999px; background: rgba(255,255,255,.92); color: #111; font-size: 16px; font-weight: 700; padding: 8px 14px; cursor: pointer; }",
    "@media (prefers-color-scheme: dark) { #ssz-lightbox img { background: #1e1e1e; } }"
  ].join("\n");
  document.head.appendChild(style);
  var lb = document.createElement("div");
  lb.id = "ssz-lightbox";
  lb.setAttribute("role", "dialog");
  lb.setAttribute("aria-modal", "true");
  lb.setAttribute("aria-label", "이미지 확대 보기");
  var lbImg = document.createElement("img");
  lbImg.alt = "확대 이미지";
  var lbClose = document.createElement("button");
  lbClose.id = "ssz-lightbox-close";
  lbClose.type = "button";
  lbClose.textContent = "닫기 ✕";
  lb.appendChild(lbImg); lb.appendChild(lbClose);
  function mountLb() { if (!document.getElementById("ssz-lightbox") && document.body) document.body.appendChild(lb); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mountLb); else mountLb();
  function closeLb() { lb.classList.remove("open"); lbImg.removeAttribute("src"); }
  lbClose.addEventListener("click", closeLb);
  lb.addEventListener("click", function (e) { if (e.target === lb) closeLb(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeLb(); });
  document.addEventListener("click", function (e) {
    var t = e.target;
    if (!t || t.tagName !== "IMG") return;
    if (t.closest("#ssz-lightbox") || (t.width < 60 && t.height < 60)) return;
    mountLb(); lbImg.src = t.currentSrc || t.src; lbImg.alt = t.alt || "확대 이미지"; lb.classList.add("open");
  });
  var sx = 0, sy = 0, st = 0, tracking = false;
  function findNavBtn(dir) {
    var sels = dir < 0
      ? ["#btn-prev", "#q-prev", "#prev-btn", "[data-action='prev']", "button[aria-label*='이전']"]
      : ["#btn-next", "#q-next", "#next-btn", "[data-action='next']", "button[aria-label*='다음']"];
    for (var i = 0; i < sels.length; i++) {
      var el = document.querySelector(sels[i]);
      if (el && !el.disabled && el.offsetParent !== null) return el;
    }
    return null;
  }
  document.addEventListener("touchstart", function (e) {
    if (!e.touches || e.touches.length !== 1) return;
    var tg = e.target;
    if (tg && (tg.closest("input,textarea,select,table,.ssz-table-wrap,#ssz-lightbox") || lb.classList.contains("open"))) { tracking = false; return; }
    sx = e.touches[0].clientX; sy = e.touches[0].clientY; st = Date.now(); tracking = true;
  }, { passive: true });
  document.addEventListener("touchend", function (e) {
    if (!tracking || !e.changedTouches || e.changedTouches.length !== 1) return;
    tracking = false;
    var dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy, dt = Date.now() - st;
    if (dt > 700 || Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.6) return;
    var btn = findNavBtn(dx < 0 ? 1 : -1);
    if (btn) btn.click();
  }, { passive: true });
})();
