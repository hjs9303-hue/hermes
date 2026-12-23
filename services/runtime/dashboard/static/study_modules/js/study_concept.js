/* study_concept.js — 개념 찾기·전역 이벤트(클릭·변경·키보드)·PDF 스와이프
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
function _ccObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : {}; }
function _ccStr(x) { return typeof x === "string" ? x : ""; }
/* 261220-S2201A: 불러오기·칸·도우미가 동기 던져도 개념찾기와 입력이 죽지 않게 한다 */
function _ccCall(fn, fb) { try { var v = fn(); return v === undefined ? fb : v; } catch (e) { return fb; } }
function _ccEl(id) { return _ccCall(function () { return $(id); }, null); }
function _ccEsc(x) { return _ccCall(function () { return esc(_ccStr(x)); }, _ccStr(x)); }
function _ccInline(x) { return _ccCall(function () { return inline(_ccStr(x)); }, _ccEsc(x)); }
function _ccFetch(url) {
  try {
    if (typeof getJSON !== "function" || typeof api !== "function") return Promise.reject(new Error("no-loader"));
    var r = getJSON(api(url), { timeout: 8000 });
    return (r && typeof r.then === "function") ? r : Promise.reject(new Error("bad-loader"));
  } catch (e) { return Promise.reject(e); }
}
function _ccRd() { return (typeof RD !== "undefined" && RD && typeof RD === "object") ? RD : null; }
/* 261220-S1953A: 권·단원 번호가 정상 정수일 때만 단원 카드로 그린다 */
function _ccInt(x, hi) { var n = (typeof x === "number") ? x : (typeof x === "string" && /^\d+$/.test(x.trim()) ? Number(x.trim()) : NaN); return (isFinite(n) && Math.floor(n) === n && n >= 1 && n <= hi) ? n : 0; } /* 261221-S1222A: 참값·배열·16진·지수 표기는 권·단원 번호로 보지 않는다 */
function openLawConcept() {
  var c = _ccObj(window.__curArticle), art = _ccObj(c.art);
  var q = (_ccStr(art.header) + " " + _ccStr(art.body).slice(0, 80)).trim();
  if (typeof openReader !== "function" || !_ccEl("rdTools") || !_ccEl("rdBody")) return;
  _ccCall(function () { openReader("관련 개념", ""); });
  if (!_ccEl("rdTools") || !_ccEl("rdBody")) return;
  _ccEl("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>' +
    '<button class="tbtn" data-act="law-back" data-act-id="' + _ccEsc(c.actId) + '">← 조문</button>';
  _ccEl("rdBody").innerHTML = '<div class="rd-wrap" id="lawConceptBox"><div class="empty">찾는 중…</div></div>';
  _ccFetch("/api/study/concept?q=" + encodeURIComponent(q) + "&cat=law&limit=5").then(function (d) {
    var items = (d && Array.isArray(d.items)) ? d.items.filter(function(it){return it && typeof it==="object";}) : [];
    var _box = _ccEl("lawConceptBox"); if (!_box) return;
    _box.innerHTML = items.length ? items.map(function (it) {
      /* 261220-S2034B: 개념 카드 글자는 글자일 때만 그린다 */
      return '<button class="ucard" data-act="concept-open" data-id="' + _ccEsc(it.id) + '"><span class="u1">' + _ccEsc(it.source) + '</span><span class="u2">' + _ccEsc(it.title) + '</span><span class="u3">' + _ccInline(_ccStr(it.snippet).replace(/^[—\-\s]+/, "")) + '</span><span class="u4">이 개념 펼치기 →</span></button>';
    }).join("") : '<div class="empty">관련 개념을 찾지 못했습니다.</div>';
  }).catch(function () { var _b = _ccEl("lawConceptBox"); if (_b) _b.innerHTML = '<div class="err">불러오지 못했습니다.</div>'; });
}
function openWrongConcept(it) {
  it = _ccObj(it);
  var q = [_ccStr(it.q).slice(0, 60), _ccStr(it.section)].filter(Boolean).join(" ");
  if (typeof openReader !== "function" || !_ccEl("rdTools") || !_ccEl("rdBody")) return;
  _ccCall(function () { openReader("관련 개념", _ccStr(it.section)); });
  if (!_ccEl("rdTools") || !_ccEl("rdBody")) return;
  _ccEl("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  _ccEl("rdBody").innerHTML = '<div class="rd-wrap" id="wConceptBox"><div class="empty">찾는 중…</div></div>';
  _ccFetch("/api/study/related?q=" + encodeURIComponent(q) + "&cat=" + _ccCall(function () { return (typeof CAT !== "undefined" && CAT && CAT[it.subject]) || "major"; }, "major") + "&limit=5").then(function (d) {
    var html = "";
    ((d && Array.isArray(d.units)) ? d.units.filter(function(u){return u && typeof u==="object" && _ccInt(u.volume, 20) && _ccInt(u.no, 999);}) : []).slice(0, 1).forEach(function (u) {
      var _vol = _ccInt(u.volume, 20), _no = _ccInt(u.no, 999);
      html += '<button class="ucard" data-act="open-unit" data-v="' + _vol + '" data-u="' + _no + '">' +
        '<span class="u1">기본서 ' + _vol + "권 " + _no + "단원</span><span class=\"u2\">" + _ccEsc(u.title) + "</span>" +
        (_ccStr(u.summary) ? '<span class="u3">' + _ccEsc(u.summary) + "</span>" : "") + "</button>";
    });
    html += ((d && Array.isArray(d.concepts)) ? d.concepts.filter(function(c){return c && typeof c==="object";}) : []).map(function (c) {
      return '<button class="ucard" data-act="concept-open" data-id="' + _ccEsc(c.id) + '"><span class="u1">핵심 · ' + _ccEsc(c.source) + '</span><span class="u2">' + _ccEsc(c.title) + '</span><span class="u3">' + _ccInline(_ccStr(c.snippet).replace(/^[—\-\s]+/, "")) + '</span><span class="u4">이 개념 펼치기 →</span></button>';
    }).join("");
    var _box2 = _ccEl("wConceptBox"); if (_box2) _box2.innerHTML = html || '<div class="empty">관련 개념을 찾지 못했습니다.</div>';
  }).catch(function () { var _b2 = _ccEl("wConceptBox"); if (_b2) _b2.innerHTML = '<div class="err">불러오지 못했습니다.</div>'; });
}

/* 이벤트 */
document.addEventListener("click", function (e) {
  var el = _ccCall(function () { return (e.target && e.target.closest) ? e.target.closest("[data-act]") : null; }, null);
  if (!el) return;
  var act = _ccCall(function () { return el.dataset.act; }, null);
  if (!act) return;
  Promise.resolve().then(function () { handle(act, el); }).catch(function (err) {
    console.log("[study]", act, err && err.message);
    _ccCall(function () { toast("다시 한 번 눌러 주세요"); });
  });
});
document.addEventListener("change", function (e) {
  if (e.target && e.target.id === "pdfPageInput") _ccCall(function () { pdfSetPage(e.target.value); });
  if (e.target && e.target.id === "set-blue") _ccCall(function () { if (typeof VIEW !== "undefined" && VIEW) VIEW.blue = !!e.target.checked; applyView(); });
});
document.addEventListener("keydown", function (e) {
  if (e.target && e.target.id === "uniQ") { if (e.key === "Enter") _ccCall(function () { doUniSearch(); }); return; }
  /* 261220-1499: 화면 칸이 없어도 키보드 입력마다 죽지 않게 한다 */
  var _run=_ccEl("run"), _reader=_ccEl("reader"), _focus=_ccEl("focus");
  if (_run && _ccCall(function () { return _run.classList.contains("on"); }, false)) {
    if (e.key === "ArrowRight" || e.key === "Enter") _ccCall(function () { confirmQ(); });
    var _oxRow = _ccEl("oxRow"); /* 261221-1756A 객관식에서 1·2 키가 O·X로 들어가 오답 처리 방지 */
    if (e.key === "1" || e.key === "o" || e.key === "O") { if (_oxRow) _ccCall(function () { selectChoice("O"); }); else if (e.key === "1" && _ccCall(function () { return document.querySelector("#runBody [data-act='ans'][data-v='①']"); }, null)) _ccCall(function () { selectChoice("①"); }); }
    if (e.key === "2" || e.key === "x" || e.key === "X") { if (_oxRow) _ccCall(function () { selectChoice("X"); }); else if (e.key === "2" && _ccCall(function () { return document.querySelector("#runBody [data-act='ans'][data-v='②']"); }, null)) _ccCall(function () { selectChoice("②"); }); }
    if (e.key === "Escape") _ccCall(function () { closeRun(); });
    return;
  }
  if (_reader && _ccCall(function () { return _reader.classList.contains("on"); }, false)) {
    if (_ccRd() && _ccRd().type === "pdf") {
      if (e.key === "ArrowRight") _ccCall(function () { pdfGoto("next"); });
      if (e.key === "ArrowLeft") _ccCall(function () { pdfGoto("prev"); });
    }
    if (e.key === "Escape") _ccCall(function () { closeReader(); });
  } else if (_focus && _ccCall(function () { return _focus.classList.contains("on"); }, false) && e.key === "Escape") _ccCall(function () { closeFocus(); });
});
(function swipe() {
  var x0 = 0, y0 = 0, t0 = 0;
  document.addEventListener("touchstart", function (e) {
    var _r=_ccEl("reader"); if (!_ccRd() || _ccRd().type !== "pdf" || !_r || !_ccCall(function () { return _r.classList.contains("on"); }, false)) return;
    var t = e.touches && e.touches[0]; if (!t) return; x0 = t.clientX; y0 = t.clientY; t0 = Date.now();
  }, { passive: true });
  document.addEventListener("touchend", function (e) {
    var _r=_ccEl("reader"); if (!_ccRd() || _ccRd().type !== "pdf" || !_r || !_ccCall(function () { return _r.classList.contains("on"); }, false)) return;
    var t = e.changedTouches && e.changedTouches[0];
    if (!t || Date.now() - t0 > 800) return;
    var dx = t.clientX - x0, dy = t.clientY - y0;
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.4) { if (dx < 0) _ccCall(function () { pdfGoto("next"); }); else _ccCall(function () { pdfGoto("prev"); }); }
  }, { passive: true });
})();

