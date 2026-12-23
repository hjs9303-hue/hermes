/* muse2 모바일 최적화: 표를 옆으로 넘겨 보기 (2026-12-13) */
(function () {
  "use strict";
  function wrapTables() {
    document.querySelectorAll("table").forEach(function (table) {
      if (table.parentElement && table.parentElement.classList.contains("table-scroll")) return;
      var wrap = document.createElement("div");
      wrap.className = "table-scroll";
      table.parentNode.insertBefore(wrap, table);
      wrap.appendChild(table);
    });
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wrapTables);
  } else { wrapTables(); }
  var timer = null;
  new MutationObserver(function () {
    if (timer) return;
    timer = setTimeout(function () { timer = null; wrapTables(); }, 300);
  }).observe(document.body, { childList: true, subtree: true });
})();
