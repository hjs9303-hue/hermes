/* 261220-2150A 제목키 오염·장식실패 잠금 방어 */
/* ===== 29-ax34-home-fold.js — 모바일 투자 홈 접기펴기·즐겨찾기 고정 (261217-AX34) =====
   홈 카드마다 접기/펴기와 즐겨찾기 고정을 붙이고, 상태는 이 기기에 저장한다.
   고정된 카드는 접히지 않고 위쪽에 남는다. */
(function () {
  if (window.__ax34HomeFoldLoaded) return;
  window.__ax34HomeFoldLoaded = true;
  var KEY = "ax34-home-fold-v1";
  function load() { // 261220-2032A
    try { var v = JSON.parse(localStorage.getItem(KEY) || "{}"); return (v && typeof v === "object" && !Array.isArray(v)) ? v : {}; } catch (e) { return {}; }
  }
  function _obj(v) { return (v && typeof v === "object" && !Array.isArray(v)) ? v : {}; }
  function _own(o,k){ return Object.prototype.hasOwnProperty.call(o,k) && !!o[k]; } /* 261220-2319A constructor 제목이 저장 없이 고정·접힘 방지 */
  function _set(o,k,v){ if(k==="__proto__"){ Object.defineProperty(o,k,{value:v,enumerable:true,writable:true,configurable:true}); } else { o[k]=v; } }
  function save(state) {
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {}
  }
  function titleOf(card) {
    try { var h = card.querySelector("h2"); if (!h) return ""; var s = String(h.textContent || "").replace(/\s+/g, " ").trim(); s = s.replace(/(☆\s*고정|★\s*고정됨)\s*(접기|펴기)\s*$/, "").trim(); return s.slice(0, 40); } catch (e) { return ""; }
  }
  function apply(card, state) {
    try {
    state = _obj(state); state.folded = _obj(state.folded); state.pinned = _obj(state.pinned);
    var title = titleOf(card);
    if (!title) return;
    var pinned = _own(state.pinned,title);
    var folded = !pinned && _own(state.folded,title);
    try { card.style.maxWidth = "100%"; card.style.overflowX = "hidden"; card.style.boxSizing = "border-box"; } catch (e) {}
    try { Array.prototype.forEach.call(card.children || [], function (child) {
      try { if (!child || child.tagName === "H2") return; if (child.style) child.style.display = folded ? "none" : ""; } catch (e) {}
    }); } catch (e) {}
    var foldBtn = null, pinBtn = null;
    try { foldBtn = card.querySelector("[data-ax34-fold]"); } catch (e) {}
    try { pinBtn = card.querySelector("[data-ax34-pin]"); } catch (e) {}
    try { if (foldBtn) foldBtn.textContent = folded ? "펴기" : "접기"; } catch (e) {}
    try { if (pinBtn) pinBtn.textContent = pinned ? "★ 고정됨" : "☆ 고정"; } catch (e) {}
    try { card.setAttribute("data-ax34-pinned", pinned ? "1" : "0"); } catch (e) {}
    } catch (e) {}
  }
  function decorate() {
    try { if (document.documentElement.getAttribute("data-ui-slim") === "1") return false; } catch (e) {}
    var home = null, cards = null;
    try { home = document.getElementById("homeOut"); } catch (e) { return false; }
    if (!home) return false;
    try { cards = home.querySelectorAll(".card"); } catch (e) { return false; }
    if (!cards || !cards.length) return false;
    var state = load();
    state.folded = _obj(state.folded); state.pinned = _obj(state.pinned);
    Array.prototype.forEach.call(cards, function (card) { var _ax34Done = false; try {
      if (card.getAttribute("data-ax34")) { apply(card, state); return; }
      var h = card.querySelector("h2");
      if (!h) return;
      card.setAttribute("data-ax34", "1");
      var bar = document.createElement("span");
      bar.style.cssText = "float:right;display:inline-flex;gap:6px";
      bar.innerHTML = '<button type="button" data-ax34-pin style="font:inherit;font-size:12px;padding:4px 8px;border-radius:999px;border:1px solid var(--line,#ddd);background:var(--inp-bg,#fff);color:inherit;cursor:pointer">☆ 고정</button>' +
        '<button type="button" data-ax34-fold style="font:inherit;font-size:12px;padding:4px 8px;border-radius:999px;border:1px solid var(--line,#ddd);background:var(--inp-bg,#fff);color:inherit;cursor:pointer">접기</button>';
      h.appendChild(bar); _ax34Done = true;
      var _fb = null, _pb = null;
      try { _fb = bar.querySelector("[data-ax34-fold]"); } catch (e) {}
      try { _pb = bar.querySelector("[data-ax34-pin]"); } catch (e) {}
      if (_fb && typeof _fb.addEventListener === "function") _fb.addEventListener("click", function (ev) {
        try { if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation(); } catch (e) {}
        var s = load(); s.folded = _obj(s.folded);
        var t = titleOf(card); if (t) _set(s.folded,t,!_own(s.folded,t)); save(s); apply(card, s);
      });
      if (_pb && typeof _pb.addEventListener === "function") _pb.addEventListener("click", function (ev) {
        try { if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation(); } catch (e) {}
        var s = load(); s.pinned = _obj(s.pinned); s.folded = _obj(s.folded);
        var t = titleOf(card); if (t) _set(s.pinned,t,!_own(s.pinned,t));
        if (t && _own(s.pinned,t)) { _set(s.folded,t,false); try { if (card.parentNode) card.parentNode.insertBefore(card, card.parentNode.firstChild); } catch (e) {} }
        save(s); apply(card, s);
      });
      apply(card, state);
      } catch (e) { if (!_ax34Done) { try { card.removeAttribute("data-ax34"); } catch (_) {} } }
    });
    return true;
  }
  window.AX34HomeFold = { load: load, save: save, titleOf: titleOf, decorate: decorate };
  var timer = null;
  try { timer = setInterval(function () { try { decorate(); } catch (e) {} }, 1500); } catch (e) {}
  try { setTimeout(function () { try { clearInterval(timer); } catch (e) {} }, 120000); } catch (e) {}
  try { if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { try { decorate(); } catch (e) {} }); else decorate(); } catch (e) {}
})();
