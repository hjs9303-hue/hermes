/* study_svg_diag.js — 261223-STUDY-009: 인라인 SVG 도식화 64종(37탄 기계 40 + 38탄 NCS/법령 24)
   해설 카드·요약 카드에 키워드 매칭으로 도식 1~2개를 바로 붙인다.
   롤백: window.STUDY_SVG_V1=0 또는 STUDY_SVG_DIAG_V1=0 (localStorage 포함) */
"use strict";
(function () {
  var CACHE = null;
  var LOADING = null;

  function _off() {
    try {
      if (window.STUDY_SVG_V1 === 0 || window.STUDY_SVG_V1 === "0") return true;
      if (window.STUDY_SVG_DIAG_V1 === 0 || window.STUDY_SVG_DIAG_V1 === "0") return true;
      if (localStorage.getItem("STUDY_SVG_V1") === "0") return true;
      if (localStorage.getItem("STUDY_SVG_DIAG_V1") === "0") return true;
    } catch (e) {}
    return false;
  }

  function _css() {
    try {
      if (!document.head || document.getElementById("svgd-style")) return;
      var st = document.createElement("style");
      st.id = "svgd-style";
      st.textContent = [
        ".svgd-box{margin:12px 0 4px;padding:10px 12px;border-radius:14px;background:var(--card,#fff);border:1px solid rgba(15,23,42,.10)}",
        ".svgd-hd{font-size:.82rem;font-weight:700;color:var(--ink,#0f172a);margin-bottom:6px;display:flex;align-items:center;justify-content:space-between;gap:8px}",
        ".svgd-hd span.svgd-k{font-size:.7rem;font-weight:600;color:#8a8378}",
        ".svgd-item{padding:8px 0}",
        ".svgd-item+.svgd-item{border-top:1px dashed rgba(15,23,42,.12)}",
        ".svgd-t{font-size:.84rem;font-weight:700;color:#b45309;margin-bottom:4px}",
        ".svgd-svg{width:100%;overflow:hidden}",
        ".svgd-svg svg{max-width:100%;height:auto;display:block}",
        ".svgd-cap{font-size:.78rem;line-height:1.5;color:#4b463d;margin-top:5px}",
        "@media print{.svgd-box{break-inside:avoid;page-break-inside:avoid}.svgd-svg svg{max-width:100%;height:auto}}"
      ].join("\n");
      document.head.appendChild(st);
    } catch (e) {}
  }

  function _load() {
    if (CACHE) return Promise.resolve(CACHE);
    if (LOADING) return LOADING;
    var url = (typeof api === "function") ? api("/api/study/svg-diagrams") : "/api/study/svg-diagrams";
    LOADING = fetch(url).then(function (r) { return r.json(); }).then(function (d) {
      var items = (d && Array.isArray(d.items)) ? d.items : [];
      CACHE = items.filter(function (it) { return it && it.svg && it.id; });
      return CACHE;
    }).catch(function () { CACHE = []; return CACHE; });
    return LOADING;
  }

  function _esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function _match(items, text, maxN) {
    var hay = String(text || "").toLowerCase();
    if (!hay) return [];
    var scored = [];
    items.forEach(function (it) {
      var kws = Array.isArray(it.keywords) ? it.keywords : [];
      var score = 0;
      kws.forEach(function (kw) {
        var k = String(kw || "").toLowerCase().trim();
        if (k && k.length >= 2 && hay.indexOf(k) >= 0) score += 1;
      });
      if (score >= 1) scored.push({ score: score, it: it });
    });
    scored.sort(function (a, b) { return b.score - a.score || String(a.it.id).localeCompare(String(b.it.id)); });
    return scored.slice(0, maxN || 2).map(function (x) { return x.it; });
  }

  function _render(hits) {
    if (!hits || !hits.length) return "";
    var html = '<div class="svgd-box" data-svgd="1"><div class="svgd-hd">그림으로 보기<span class="svgd-k">' + hits.length + "개</span></div>";
    hits.forEach(function (it) {
      html += '<div class="svgd-item"><div class="svgd-t">' + _esc(it.title || "") + "</div>" +
        '<div class="svgd-svg">' + String(it.svg) + "</div>" +
        (it.caption_1line ? '<div class="svgd-cap">' + _esc(it.caption_1line) + "</div>" : "") + "</div>";
    });
    html += "</div>";
    return html;
  }

  function _fillInto(box, q) {
    if (!box || !q) return;
    if (box.querySelector(".svgd-box")) return;
    _load().then(function (items) {
      if (!items || !items.length) return;
      var text = [q.q, q.why, q.section, q.unit, q.subject].filter(Boolean).join(" ");
      var hits = _match(items, text, 2);
      if (!hits.length) return;
      if (box.querySelector(".svgd-box")) return;
      var d = document.createElement("div");
      d.innerHTML = _render(hits);
      var node = d.firstChild;
      if (node) box.appendChild(node);
    });
  }

  function _decorateFb() {
    try {
      var fb = document.getElementById("fb");
      if (!fb || !window.R || !R.q || R.i >= R.q.length) return;
      _fillInto(fb, R.q[R.i]);
    } catch (e) {}
  }

  function _install() {
    _css();
    try {
      if (typeof window.explainHtml === "function" && !window.explainHtml.__svgdWrapped) {
        var orig = window.explainHtml;
        window.explainHtml = function () {
          var h = orig.apply(this, arguments);
          try {
            if (!_off()) {
              if (typeof h === "string" && h.indexOf("svgd-box") < 0) h += '<div class="svgd-slot"></div>';
              setTimeout(_decorateFb, 0);
            }
          } catch (e) {}
          return h;
        };
        window.explainHtml.__svgdWrapped = true;
      }
    } catch (e) {}
    try {
      if (typeof window.renderRun === "function" && !window.renderRun.__svgdWrapped) {
        var or2 = window.renderRun;
        window.renderRun = function () {
          var r = or2.apply(this, arguments);
          try { if (!_off()) setTimeout(_decorateFb, 0); } catch (e) {}
          return r;
        };
        window.renderRun.__svgdWrapped = true;
      }
    } catch (e) {}
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", _install);
  else _install();
  window.__studySvgDiag = { load: _load, match: _match, render: _render, off: _off };
})();
