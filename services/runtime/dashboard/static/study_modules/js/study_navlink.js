/* study_navlink.js — AA033: 단원카드 ↔ 문제 바로가기 연동 + 단원 진도·약점 배지
   - 단원 목록(.urow)마다 진도율·약점 배지와 '문제' 바로가기 버튼을 붙인다.
   - 문제 풀이 해설에서 '이 단원으로 돌아가기' 버튼을 붙인다(문제 → 개념/단원 복귀).
   기존 함수(renderUnits·explainHtml)를 감싸기만 하고 원본 동작은 그대로 둔다. */
"use strict";
(function () {
  var WEAK = { secs: [], loaded: false };

  function norm(s) { return String(s == null ? "" : s).replace(/\s+/g, "").toLowerCase(); }

  function loadWeak() {
    if (WEAK.loaded) return;
    WEAK.loaded = true;
    try {
      getJSON(api("/api/study/weakness"), { timeout: 8000 }).then(function (d) {
        WEAK.secs = (d && Array.isArray(d.sections)) ? d.sections.filter(function (s) { return s && typeof s === "object"; }) : [];
        decorateUnits();
      }).catch(function () {});
    } catch (e) {}
  }

  function weakFor(unit, vol) {
    if (!unit || typeof unit !== "object") return null;
    var t = norm(unit.title).slice(0, 8), best = null;
    (Array.isArray(WEAK.secs) ? WEAK.secs : []).forEach(function (s) {
      if (!s || typeof s !== "object") return;
      var ns = norm(s.section);
      if (!ns) return;
      if ((t && ns.indexOf(t) >= 0) || ns.indexOf("v" + vol + "-u" + unit.no) >= 0) {
        var _wkNum = function (x) { var n = (typeof x === "number") ? x : (typeof x === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return isFinite(n) && n > 0 ? Math.floor(n) : 0; }; /* 261221-S1198A: 참값·배열·16진수 문자열은 틀린 횟수로 보지 않는다 */
        if (!best || _wkNum(s.wrong_count) > _wkNum(best.wrong_count)) best = s;
      }
    });
    return best;
  }

  function decorateUnits() {
    var host = $("unitList");
    if (!host) return;
    var prog = null;
    try { prog = storeJSON("study.unitprog") || {}; } catch (e) { prog = {}; }
    if (!prog || typeof prog !== "object" || Array.isArray(prog)) prog = {};
    var _S = (typeof S !== "undefined" && S && typeof S === "object") ? S : {};
    var vol = (_S.curVolume && _S.curVolume.volume) || _S.volume || "";
    var rows = host.querySelectorAll(".urow");
    Array.prototype.forEach.call(rows, function (row) {
      if (row.getAttribute("data-aa033")) return;
      var btn = row.querySelector("[data-act='unit']");
      if (!btn) return;
      row.setAttribute("data-aa033", "1");
      var no = btn.getAttribute("data-u");
      if (typeof no !== "string" || !/^[1-9]\d*$/.test(no.trim())) return; /* 261221-2110D 깨진 단원 번호면 엉뚱한 진도·문제 버튼 방지 */
      no = no.trim();
      var uid = "v" + vol + "-u" + no;
      var p = prog && prog[uid];
      var _nvNum = function (x) { var n = (typeof x === "number") ? x : (typeof x === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return isFinite(n) && n > 0 ? Math.floor(n) : 0; }; /* 261221-S1195A: 참값·배열·16진수 문자열은 진도 개수로 보지 않는다 */
      var _tot = (p && typeof p === "object" && !Array.isArray(p)) ? _nvNum(p.total) : 0, _sol = (p && typeof p === "object" && !Array.isArray(p)) ? _nvNum(p.solved) : 0;
      var pct = (_tot > 0 && isFinite(_tot) && isFinite(_sol)) ? Math.max(0, Math.min(100, Math.round(_sol / _tot * 100))) : 0;
      var tEl = btn.querySelector(".ub b");
      var unit = { no: no, title: tEl ? tEl.textContent : "" };
      var w = weakFor(unit, vol);

      var badge = document.createElement("span");
      badge.style.cssText = "flex:0 0 auto;font-size:.72rem;padding:3px 7px;border-radius:8px;white-space:nowrap;" +
        (w ? "background:rgba(214,73,58,.12);color:#B5402F;font-weight:600" : "background:rgba(47,93,63,.10);color:#2F5D3F");
      badge.textContent = w ? ("약점 " + pct + "%") : (pct ? pct + "%" : "시작 전");
      badge.title = w ? ("오답 " + _nvNum(w.count) + "문항 · 틀린 횟수 " + _nvNum(w.wrong_count)) : "이 단원 진도";

      var go = document.createElement("button");
      go.className = "btn sm soft";
      go.style.cssText = "flex:0 0 auto";
      go.setAttribute("data-act", "unit-check");
      go.setAttribute("data-v", vol);
      go.setAttribute("data-u", no);
      go.textContent = "문제";

      var tb = row.querySelector("[data-act='unit-tb-open']");
      row.insertBefore(badge, tb || null);
      row.insertBefore(go, tb || null);
    });
  }

  function wrapRender() {
    var orig = window.renderUnits;
    if (typeof orig !== "function" || orig.__aa033) return;
    var fn = function () {
      var r = orig.apply(this, arguments);
      try { decorateUnits(); loadWeak(); } catch (e) {}
      return r;
    };
    fn.__aa033 = 1;
    window.renderUnits = fn;
  }

  function wrapExplain() {
    var orig = window.explainHtml;
    if (typeof orig !== "function" || orig.__aa033) return;
    var fn = function () {
      var r = orig.apply(this, arguments);
      try {
        if (typeof r === "string" && window.R && R.unitId) {
          var m = String(R.unitId).match(/^v(\d+)-u(.+)$/);
          if (m) {
            r += '<div style="margin-top:8px"><button class="btn sm ghost" data-act="unit" data-v="' +
              m[1] + '" data-u="' + esc(m[2]) + '">이 단원으로 돌아가기</button></div>';
          }
        }
      } catch (e) {}
      return r;
    };
    fn.__aa033 = 1;
    window.explainHtml = fn;
  }

  function boot() { wrapRender(); wrapExplain(); }
  boot();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
})();

/* AA032 공부앱 뒤로가기·홈버튼·스와이프 연계
   - 상단바 홈 버튼은 항상 보이고 오늘 핵심 화면으로 간다.
   - 뒤로 버튼은 오른쪽 아래에 떠서 레이어 닫기 → 단원 목록 → 이전 화면 순서로 돌아간다.
   - 왼쪽 가장자리 오른쪽 스와이프는 뒤로, 본문 좌우 스와이프는 하단 탭 전환이다.
   기존 setView와 닫기 함수만 재사용하고 study.html은 건드리지 않는다. */
(function () {
  if (window.__aa032Nav) return;
  window.__aa032Nav = 1;
  var VIEWS = ["home", "hub", "exam", "wrong", "planner"];
  var stack = [];

  function el(id) { return document.getElementById(id); }
  function layerOn(id) { var n = el(id); return !!(n && n.classList.contains("on")); }
  function curView() { return (window.S && S.view) || "home"; }
  function anyLayer() {
    return layerOn("settings") || layerOn("reader") || layerOn("focus") || layerOn("run") || layerOn("exam");
  }

  function injectStyle() {
    if (el("aa032-nav-style")) return;
    var st = document.createElement("style");
    st.id = "aa032-nav-style";
    st.textContent = [
      "#aa032HomeBtn{flex:0 0 auto}",
      "#aa032BackBtn{position:fixed;right:16px;bottom:calc(86px + env(safe-area-inset-bottom,0px));z-index:140;display:none;align-items:center;gap:6px;padding:11px 16px;border-radius:999px;background:rgba(31,30,28,.88);color:#fff;font-size:13.5px;font-weight:700;border:1px solid rgba(255,255,255,.18);box-shadow:0 6px 18px rgba(0,0,0,.18);backdrop-filter:blur(8px);cursor:pointer}",
      "#aa032BackBtn.on{display:inline-flex}",
      "#aa032BackBtn:active{transform:scale(.96)}",
      "body.theme-dark #aa032BackBtn{background:rgba(245,242,235,.92);color:#1a1915;border-color:rgba(0,0,0,.12)}"
    ].join("\n");
    document.head.appendChild(st);
  }

  function closeTopLayer() {
    if (layerOn("settings")) { if (typeof layer === "function") layer(el("settings"), false); return true; }
    if (layerOn("reader")) { if (typeof closeReader === "function") closeReader(); return true; }
    if (layerOn("focus")) { if (typeof closeFocus === "function") closeFocus(); return true; }
    if (layerOn("run")) { if (typeof closeRun === "function") closeRun(); return true; }
    if (layerOn("exam")) {
      var q = document.querySelector('[data-act="exm-quit"]');
      if (q) q.click();
      return true;
    }
    return false;
  }

  function goHome() {
    var guard = 0;
    while (anyLayer() && guard++ < 5) {
      if (layerOn("exam")) break;
      if (!closeTopLayer()) break;
    }
    stack.length = 0;
    if (typeof setView === "function") setView("home");
    sync();
  }

  function goBack() {
    if (closeTopLayer()) { sync(); return true; }
    var v = curView();
    if (v === "units") { setView("hub"); sync(); return true; }
    while (stack.length && stack[stack.length - 1] === v) stack.pop();
    var prev = stack.pop();
    if (prev && prev !== v) { setView(prev); sync(); return true; }
    if (v !== "home") { setView("home"); sync(); return true; }
    sync();
    return false;
  }

  function sync() {
    var back = el("aa032BackBtn");
    if (!back) return;
    var show = anyLayer() || curView() !== "home";
    back.classList.toggle("on", !!show);
    back.setAttribute("aria-hidden", show ? "false" : "true");
  }

  function wrapSetView() {
    var orig = window.setView;
    if (typeof orig !== "function" || orig.__aa032) return;
    var fn = function (v) {
      var before = curView();
      var r = orig.apply(this, arguments);
      if (before && v && before !== v && stack[stack.length - 1] !== before) {
        stack.push(before);
        if (stack.length > 20) stack.shift();
      }
      setTimeout(sync, 0);
      return r;
    };
    fn.__aa032 = 1;
    window.setView = fn;
  }

  function ensureButtons() {
    injectStyle();
    var row = document.querySelector("header .toprow");
    if (row && !el("aa032HomeBtn")) {
      var home = document.createElement("button");
      home.id = "aa032HomeBtn";
      home.className = "ibtn";
      home.type = "button";
      home.setAttribute("aria-label", "홈으로");
      home.title = "홈으로";
      home.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 11.5 12 4l8 7.5"/><path d="M6.5 10v9h11v-9"/><path d="M10 19v-5h4v5"/></svg>';
      var settings = row.querySelector('[data-act="settings"]');
      row.insertBefore(home, settings || null);
      home.addEventListener("click", goHome);
    }
    if (!el("aa032BackBtn") && document.body) {
      var back = document.createElement("button");
      back.id = "aa032BackBtn";
      back.type = "button";
      back.setAttribute("aria-label", "뒤로가기");
      back.textContent = "← 뒤로";
      document.body.appendChild(back);
      back.addEventListener("click", goBack);
    }
    sync();
  }

  var sx = 0, sy = 0, st0 = 0, tracking = false;
  document.addEventListener("touchstart", function (e) {
    tracking = false;
    if (!e.touches || e.touches.length !== 1) return;
    var t = e.target;
    if (t && t.closest && t.closest("input,textarea,select,table,#nav,header,#aa032BackBtn,#aa032HomeBtn,[data-noswipe]")) return;
    sx = e.touches[0].clientX; sy = e.touches[0].clientY; st0 = Date.now(); tracking = true;
  }, { passive: true });
  document.addEventListener("touchend", function (e) {
    if (!tracking || !e.changedTouches || e.changedTouches.length !== 1) return;
    tracking = false;
    var dx = e.changedTouches[0].clientX - sx;
    var dy = e.changedTouches[0].clientY - sy;
    if (Date.now() - st0 > 700 || Math.abs(dx) < 70 || Math.abs(dx) < Math.abs(dy) * 1.6) return;
    if (sx < 30 && dx > 0) { goBack(); return; }
    if (anyLayer()) return;
    var v = curView();
    if (v === "units") { if (dx > 0) goBack(); return; }
    var i = VIEWS.indexOf(v);
    if (i < 0) return;
    var next = dx < 0 ? i + 1 : i - 1;
    if (next >= 0 && next < VIEWS.length && typeof setView === "function") setView(VIEWS[next]);
  }, { passive: true });

  function boot() { wrapSetView(); ensureButtons(); }
  boot();
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  setInterval(function () { ensureButtons(); }, 1000);
  window.__aa032GoBack = goBack;
  window.__aa032GoHome = goHome;
})();
