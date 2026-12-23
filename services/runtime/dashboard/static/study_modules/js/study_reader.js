/* study_reader.js — 리더: 마크다운·PDF·테마·글꼴·페이지 이동
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var RD = { rel: "", type: "", doc: null, page: 1, zoom: 1, fit: true, task: null, toc: [], fontSize: "normal", theme: "white" };
function _rdObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : null; }
function _rdStr(x) { return typeof x === "string" ? x : ""; }
function _rdNum(x, dflt, lo, hi) { /* 261221-S1189A: 참값·배열·16진수 문자열은 숫자로 보지 않는다 */ var n = (typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN); if (!isFinite(n)) return dflt; return Math.max(lo, Math.min(hi, n)); }
function mdClass() { return RD.fontSize === "normal" ? "" : RD.fontSize; }
function openReader(title, meta) {
  if ($("rdTitle")) $("rdTitle").textContent = _rdStr(title) || "자료";
  if ($("rdMeta")) $("rdMeta").textContent = _rdStr(meta);
  if ($("rdTools")) $("rdTools").innerHTML = "";
  if ($("rdBody")) $("rdBody").innerHTML = "";
  if ($("reader")) layer($("reader"), true);
}
function closeReader() {
  try { if (RD.doc) RD.doc.destroy(); } catch (e) {}
  RD.doc = null; RD.task = null; RD.rel = "";
  var nav = document.getElementById("pdfNav");
  if (nav && nav.parentNode) nav.parentNode.removeChild(nav);
  if ($("reader")) { layer($("reader"), false); $("reader").classList.remove("list-on"); }
}
function applyTheme(t) {
  var _t = String(t == null ? "" : t).trim().toLowerCase(); /* 261221-S0745B 테마값 공백·대문자 정규화 */
  RD.theme = _t === "sepia" ? "sepia" : "white";
  document.body.classList.toggle("theme-sepia", RD.theme === "sepia");
  document.body.classList.toggle("theme-white", RD.theme !== "sepia");
  store("study.mdtheme", RD.theme);
}
function applyFont(f) {
  var _f = String(f == null ? "" : f).trim().toLowerCase(); /* 261221-S0745B 글꼴값 공백·대문자 정규화 */
  RD.fontSize = ["small", "normal", "large", "xl"].indexOf(_f) >= 0 ? _f : "normal";
  store("study.mdfont", RD.fontSize);
  var md = document.querySelector("#rdBody .md");
  if (md) md.className = "md " + mdClass();
  renderMdTools();
}
function saveLast(rec) {
  var o = { ts: new Date().toISOString() };
  rec = _rdObj(rec) || {};
  for (var k in rec) o[k] = rec[k];
  storeJSON("study.last", o);
}
function pdfMem() { return _rdObj(storeJSON("study.pdfmem")) || {}; }
function setPdfMem(rel, page, zoom) {
  if (!_rdStr(rel)) return;
  var m = pdfMem(); m[rel] = { page: Math.floor(_rdNum(page, 1, 1, 100000)), zoom: _rdNum(zoom, 0, 0, 3), ts: Date.now() };
  var keys = Object.keys(m);
  if (keys.length > 40) delete m[keys[0]];
  storeJSON("study.pdfmem", m);
}
function openDoc(rel, ext) {
  if (!_rdStr(rel)) return;
  var _ext = String(_rdStr(ext) || rel.split(".").pop() || "").trim().toLowerCase(); /* 261221-S0745B 확장자값 공백·대문자 정규화 */
  var isPdf = _ext === "pdf";
  RD.rel = rel; RD.type = isPdf ? "pdf" : "md";
  logRecent("doc", rel, rel.split("/").pop(), "");
  openReader(rel.split("/").pop(), rel);
  if (isPdf) openPdf(rel); else openMd(rel);
}
function renderMdTools() {
  var toc = (Array.isArray(RD.toc) ? RD.toc : []).map(function (x, i) { return _rdObj(x) && _rdStr(x.t) ? { t: x.t, i: i } : null; }).filter(Boolean);
  var h = '<button class="tbtn" data-act="rd-close">닫기</button>' +
    ["small", "normal", "large", "xl"].map(function (f) {
      var label = { small: "작게", normal: "보통", large: "크게", xl: "아주 크게" }[f];
      return '<button class="tbtn' + (RD.fontSize === f ? " on" : "") + '" data-act="md-font" data-v="' + f + '">' + label + "</button>";
    }).join("") +
    '<button class="tbtn' + (RD.theme === "white" ? " on" : "") + '" data-act="md-theme" data-v="white">종이</button>' +
    '<button class="tbtn' + (RD.theme === "sepia" ? " on" : "") + '" data-act="md-theme" data-v="sepia">세피아</button>';
  if (toc.length) {
    h += '<select id="tocSel" class="tbtn"><option value="">목차 ' + toc.length + '</option>' +
      toc.map(function (x) { return '<option value="' + x.i + '">' + esc(_rdStr(x.t).slice(0, 40)) + "</option>"; }).join("") + "</select>";
  }
  if (!$("rdTools")) return;
  $("rdTools").innerHTML = h;
  var sel = $("tocSel");
  if (sel) sel.addEventListener("change", function () {
    /* 261221-1636A: 빈값(안내 항목 "목차 N")을 고르면 Number("")===0 이라 첫 제목으로 튀던 것 방지 */
    var raw = _rdStr(sel.value).trim();
    if (!raw) { sel.value = ""; return; }
    var i = /^\d+$/.test(raw) ? Number(raw) : NaN; /* 261221-1915C 목차 이동값 지수·16진·소수면 엉뚱한 제목 이동 방지 */
    if (!isNaN(i) && Array.isArray(RD.toc) && RD.toc[i]) {
      var el = document.getElementById("hsec-" + i);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    sel.value = "";
  });
}
function openMd(rel) {
  if (!_rdStr(rel) || !$("rdTools") || !$("rdBody")) return;
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  $("rdBody").innerHTML = '<div class="empty">여는 중…</div>';
  fetch(api("/api/study/file?path=" + encodeURIComponent(rel)), { cache: "no-store", credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); })
    .then(function (txt) {
      RD.toc = [];
      $("rdBody").innerHTML = '<div class="rd-wrap"><div class="md ' + mdClass() + '" id="mdRoot">' + prettyMd(txt) + "</div></div>";
      var root = $("mdRoot"), i = 0;
      if (root) Array.prototype.forEach.call(root.querySelectorAll("h2"), function (h) {
        RD.toc.push({ t: h.textContent });
        h.id = "hsec-" + (i++);
      });
      renderMdTools();
      try {
        var fb = document.createElement("div");
        fb.setAttribute("data-textbook-feedback", "");
        fb.setAttribute("data-scope", "study_exam");
        fb.setAttribute("data-doc-id", rel);
        var wr = $("rdBody").querySelector(".rd-wrap");
        if (wr) wr.appendChild(fb);
        if (window.TextbookFeedback && window.TextbookFeedback.mount) window.TextbookFeedback.mount(fb);
      } catch (e) {}
      $("rdBody").scrollTop = 0;
      saveLast({ type: "md", rel: rel, title: rel.split("/").pop(), page: null });
    })
    .catch(function (e) { if ($("rdBody")) $("rdBody").innerHTML = '<div class="err">열기 실패: ' + esc((e && e.message) || e) + "</div>"; });
}
function ensurePdfjs() {
  if (window.__pdfjs) return Promise.resolve(window.__pdfjs);
  if (!window.__pdfjsLoading) {
    window.__pdfjsLoading = import(api("/static/vendor/pdfjs/6.5.438/build/pdf.mjs")).then(function (pdfjs) {
      pdfjs.GlobalWorkerOptions.workerSrc = api("/static/vendor/pdfjs/6.5.438/build/pdf.worker.mjs");
      window.__pdfjs = pdfjs;
      window.PDF_BASE = api("/static/vendor/pdfjs/6.5.438");
      return pdfjs;
    });
  }
  return window.__pdfjsLoading;
}
function pdfTools() {
  return '<button class="tbtn" data-act="rd-close">닫기</button>' +
    '<button class="tbtn" data-act="pdf-zoom" data-v="-">−</button>' +
    '<span class="tbtn" id="pdfZoomLabel" style="pointer-events:none">100%</span>' +
    '<button class="tbtn" data-act="pdf-zoom" data-v="+">+</button>' +
    '<button class="tbtn" data-act="pdf-fit">폭 맞춤</button>' +
    '<span class="pg">쪽 <input id="pdfPageInput" inputmode="numeric" value="1"> / <b id="pdfPages">-</b></span>' +
    '<button class="tbtn" data-act="pdf-goto" data-v="prev">◀</button>' +
    '<button class="tbtn" data-act="pdf-goto" data-v="next">▶</button>' +
    '<button class="tbtn" data-act="pdf-raw">새 창</button>';
}
function openPdf(rel) {
  if (!_rdStr(rel) || !$("rdTools") || !$("rdBody")) return;
  $("rdTools").innerHTML = pdfTools();
  $("rdBody").innerHTML = '<div class="pdf-host"><div class="pdf-hint">PDF를 여는 중…</div></div>';
  var base = window.PDF_BASE || api("/static/vendor/pdfjs/6.5.438");
  var raw = api("/api/study/file?path=" + encodeURIComponent(rel));
  var mem = _rdObj(pdfMem()[rel]) || {};
  RD.zoom = _rdNum(mem.zoom, 1, 0.5, 3);
  RD.fit = !_rdNum(mem.zoom, 0, 0, 3);
  RD.page = Math.floor(_rdNum(mem.page, 1, 1, 100000));
  ensurePdfjs().then(function (pdfjs) {
    var task = pdfjs.getDocument({
      url: raw, cMapUrl: base + "/web/cmaps/", cMapPacked: true,
      standardFontDataUrl: base + "/web/standard_fonts/", wasmUrl: base + "/web/wasm/"
    });
    RD.task = task;
    return task.promise;
  }).then(function (doc) {
    RD.doc = doc;
    if ($("pdfPages")) $("pdfPages").textContent = doc.numPages;
    if (!(RD.page >= 1) || RD.page > doc.numPages) RD.page = 1;
    return renderPdfPage();
  }).catch(function (e) {
    if (!$("rdBody")) return;
    $("rdBody").innerHTML = '<div class="pdf-host"><div class="pdf-hint">PDF를 바로 그리지 못했습니다.<br>' +
      esc((e && e.message) || e) + '<br><br><a class="btn primary" style="text-decoration:none" href="' + esc(raw) + '" target="_blank" rel="noopener">PDF 새 창에서 열기</a></div></div>';
  });
}
function renderPdfPage() {
  if (!RD.doc || !$("rdBody")) return Promise.resolve();
  var host = $("rdBody");
  RD.page = Math.max(1, Math.min(RD.doc.numPages || 1, Math.floor(_rdNum(RD.page, 1, 1, 100000))));
  RD.zoom = _rdNum(RD.zoom, 1, 0.5, 3);
  return RD.doc.getPage(RD.page).then(function (page) {
    var vp0 = page.getViewport({ scale: 1 });
    var avail = Math.max(220, host.clientWidth - 24);
    var fit = avail / vp0.width;
    var scale = RD.fit ? fit : fit * RD.zoom;
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    var vp = page.getViewport({ scale: scale * dpr });
    var canvas = document.createElement("canvas");
    canvas.className = "pdf-canvas";
    canvas.width = Math.floor(vp.width);
    canvas.height = Math.floor(vp.height);
    canvas.style.width = Math.floor(vp.width / dpr) + "px";
    canvas.style.height = "auto";
    var wrap = document.createElement("div");
    wrap.className = "pdf-host";
    wrap.appendChild(canvas);
    host.innerHTML = "";
    host.appendChild(wrap);
    var rt = page.render({ canvasContext: canvas.getContext("2d"), viewport: vp, canvas: canvas });
    if (RD.task) RD.task._renderTask = rt;
    return rt.promise;
  }).then(function () {
    if ($("pdfPageInput")) $("pdfPageInput").value = RD.page;
    if ($("pdfZoomLabel")) $("pdfZoomLabel").textContent = Math.round((RD.fit ? 1 : RD.zoom) * 100) + "%";
    setPdfMem(RD.rel, RD.page, RD.fit ? 0 : RD.zoom);
    saveLast({ type: "pdf", rel: RD.rel, title: _rdStr(RD.rel).split("/").pop(), page: RD.page });
    var nav = document.getElementById("pdfNav");
    if (!nav) {
      nav = document.createElement("div");
      nav.className = "pdf-nav"; nav.id = "pdfNav";
      nav.innerHTML = '<button data-act="pdf-goto" data-v="prev">◀ 이전</button><span class="mid" id="pdfNavMid"></span><button data-act="pdf-goto" data-v="next">다음 ▶</button>';
      if ($("reader")) $("reader").appendChild(nav);
    }
    var mid = document.getElementById("pdfNavMid");
    if (mid) mid.textContent = RD.page + " / " + RD.doc.numPages;
    host.scrollTop = 0;
  }).catch(function (e) {
    if (String((e && e.name) || "") !== "RenderingCancelledException") {
      var h = $("rdBody");
      if (h) h.innerHTML = '<div class="pdf-hint">페이지를 그리지 못했습니다: ' + esc((e && e.message) || e) + "</div>";
    }
  });
}
function pdfGoto(dir) {
  if (!RD.doc) return;
  if (dir === "next" && RD.page < RD.doc.numPages) RD.page++;
  else if (dir === "prev" && RD.page > 1) RD.page--;
  else return;
  renderPdfPage();
}
function pdfSetPage(n) {
  if (!RD.doc) return;
  RD.page = Math.floor(Math.max(1, Math.min(RD.doc.numPages || 1, _rdNum(n, 1, 1, 100000))));
  renderPdfPage();
}
function pdfZoom(dir) {
  if (!RD.doc) return;
  RD.fit = false;
  if (dir !== "+" && dir !== "-") return; /* 261221-1950A 확대·축소 버튼값 깨지면 무조건 축소 방지 */
  RD.zoom = Math.max(0.5, Math.min(3, _rdNum(RD.zoom, 1, 0.5, 3) + (dir === "+" ? 0.15 : -0.15)));
  renderPdfPage();
}
function pdfFit() { if (!RD.doc) return; RD.fit = true; RD.zoom = 1; renderPdfPage(); }

/* 법령 */
