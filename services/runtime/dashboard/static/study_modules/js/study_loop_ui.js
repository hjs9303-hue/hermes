/* study_loop_ui.js — 261221-STUDY-LOOP-C: 레인 C UI 모듈
   TERM1(용어 하이라이트+2줄 비유 팝업) · TTS1(3분 800자 Web Speech/텍스트 폴백) · PACE1(홈 주간 목표 1줄)
   STUDY_LOOP_V1=0 (window 또는 localStorage) 이면 전부 즉시 OFF. 기존 함수는 감싸기만 하고 대체하지 않는다. */
"use strict";

/* ---------- 공통 ---------- */
function _slFlagOff(name) {
  try {
    if (window[name] === 0 || window[name] === "0") return true;
  } catch (e) {}
  try { return localStorage.getItem(name) === "0"; } catch (e) { return false; }
}
function _slOff() {
  try { if (window.STUDY_LOOP_V1 === 0 || window.STUDY_LOOP_V1 === "0") return true; } catch (e) {}
  return _slFlagOff("STUDY_LOOP_V1");
}
function _slTermOff() { return _slOff() || _slFlagOff("STUDY_TERM_POPUP_V1"); }
function _slTtsOff() { return _slOff() || _slFlagOff("STUDY_TTS1"); }
function _slPaceOff() { return _slOff() || _slFlagOff("STUDY_PACE1"); }
function _slTxt(x) { return typeof x === "string" ? x : ""; }
function _slPost(url, body) {
  try {
    if (typeof api !== "function") return;
    var u = api(url);
    if (window.fetch) fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).catch(function () {});
  } catch (e) {}
}
function _slLoadJSON(url) {
  try {
    if (typeof getJSON === "function" && typeof api === "function") return getJSON(api(url), { timeout: 8000 });
  } catch (e) {}
  return Promise.reject(new Error("no-loader"));
}

/* ---------- STUDY-TERM1: 용어 사전 + 하이라이트 + 2줄 비유 팝업 ---------- */
var _SL_TERM = null;      /* {key: {t,d,e}} */
var _SL_TERM_KEYS = [];   /* 길이 내림차순 키 */
var _SL_TERM_RE = null;

function _slTermReady() {
  if (_SL_TERM) return Promise.resolve(_SL_TERM);
  return _slLoadJSON("/static/study_modules/data/study_term_dict.json").then(function (d) {
    var t = (d && d.terms && typeof d.terms === "object") ? d.terms : {};
    _SL_TERM = t;
    _SL_TERM_KEYS = Object.keys(t).filter(function (k) { return k.length >= 3; })
      .sort(function (a, b) { return b.length - a.length; });
    if (_SL_TERM_KEYS.length) {
      _SL_TERM_RE = new RegExp("(" + _SL_TERM_KEYS.map(function (k) {
        return k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      }).join("|") + ")", "g");
    }
    return t;
  }).catch(function () { _SL_TERM = {}; return {}; });
}

/* 한 텍스트에서 최장 일치로 최대 maxN개 구간을 찾는다(겹침 없음) */
function _slTermSpans(text, maxN) {
  var s = _slTxt(text), out = [];
  if (!s || !_SL_TERM_RE) return out;
  _SL_TERM_RE.lastIndex = 0;
  var m, guard = 0;
  while ((m = _SL_TERM_RE.exec(s)) && guard++ < 200) {
    var k = m[1], a = m.index, b = a + k.length;
    var dup = false;
    for (var i = 0; i < out.length; i++) { if (!(b <= out[i].a || a >= out[i].b)) { dup = true; break; } }
    if (!dup) out.push({ a: a, b: b, k: k });
    if (out.length >= maxN) break;
    if (m[0] === "") _SL_TERM_RE.lastIndex++;
  }
  out.sort(function (x, y) { return x.a - y.a; });
  return out.slice(0, maxN);
}

/* 텍스트 → 하이라이트 HTML (남은 개수 rem 반환) */
function _slTermHtml(text, budget) {
  var s = _slTxt(text);
  var spans = _slTermSpans(s, budget);
  if (!spans.length) return { html: (typeof esc === "function" ? esc(s) : s), used: 0 };
  var html = "", pos = 0;
  spans.forEach(function (sp) {
    html += (typeof esc === "function" ? esc(s.slice(pos, sp.a)) : s.slice(pos, sp.a));
    html += '<button type="button" class="sl-term" data-act="sl-term" data-k="' + (typeof esc === "function" ? esc(sp.k) : sp.k) + '">' +
      (typeof esc === "function" ? esc(s.slice(sp.a, sp.b)) : s.slice(sp.a, sp.b)) + "</button>";
    pos = sp.b;
  });
  html += (typeof esc === "function" ? esc(s.slice(pos)) : s.slice(pos));
  return { html: html, used: spans.length };
}

/* 텍스트 노드 단위로만 치환해 기존 HTML 서식(문단·줄바꿈·굵게)을 보존한다 */
function _slTermifyEl(el, budget) {
  if (!el || budget <= 0 || !_SL_TERM_RE) return 0;
  var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null, false);
  var nodes = [], n;
  while ((n = walker.nextNode())) {
    if (!n.nodeValue || !n.nodeValue.trim()) continue;
    var p = n.parentNode;
    if (p && p.closest && p.closest(".sl-term, script, style, code, pre")) continue;
    nodes.push(n);
  }
  var used = 0;
  for (var i = 0; i < nodes.length && used < budget; i++) {
    var tn = nodes[i], s = tn.nodeValue;
    var spans = _slTermSpans(s, budget - used);
    if (!spans.length) continue;
    var frag = document.createDocumentFragment(), pos = 0;
    spans.forEach(function (sp) {
      if (sp.a > pos) frag.appendChild(document.createTextNode(s.slice(pos, sp.a)));
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sl-term";
      btn.setAttribute("data-act", "sl-term");
      btn.setAttribute("data-k", sp.k);
      btn.textContent = s.slice(sp.a, sp.b);
      frag.appendChild(btn);
      pos = sp.b;
    });
    if (pos < s.length) frag.appendChild(document.createTextNode(s.slice(pos)));
    if (tn.parentNode) tn.parentNode.replaceChild(frag, tn);
    used += spans.length;
  }
  return used;
}

/* 한 문제 안에서 최대 3개(지문+해설 합산). 보기(선택지)는 건드리지 않는다. */
function _slTermifyProblem() {
  if (_slTermOff() || !_SL_TERM) return;
  try {
    var root = document.getElementById("runBody");
    if (!root) return;
    var used = root.querySelectorAll(".sl-term").length; /* 이미 붙은 것도 예산에 포함 */
    if (used >= 3) return;
    var targets = root.querySelectorAll(".stem, .passage .md, #whyBody");
    Array.prototype.forEach.call(targets, function (el) {
      if (used >= 3) return;
      if (el.querySelector(".sl-term")) return;
      used += _slTermifyEl(el, 3 - used);
    });
  } catch (e) {}
}

function _slTermPopup(k) {
  if (_slTermOff()) return;
  try {
    var d = _SL_TERM && _SL_TERM[k];
    if (!d) return;
    var old = document.getElementById("slTermPop");
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var pop = document.createElement("div");
    pop.id = "slTermPop";
    pop.className = "sl-term-pop";
    pop.setAttribute("role", "dialog");
    var line1 = d.d || "개념사전에 설명이 아직 없어요.";
    var line2 = d.e ? ("예: " + d.e) : ("핵심: " + (d.t || k));
    pop.innerHTML = '<div class="sl-tp-h">' + (typeof esc === "function" ? esc(d.t || k) : k) + "</div>" +
      '<div class="sl-tp-1">' + (typeof esc === "function" ? esc(line1) : line1) + "</div>" +
      '<div class="sl-tp-2">' + (typeof esc === "function" ? esc(line2) : line2) + "</div>" +
      '<button type="button" class="sl-tp-x" data-act="sl-term-close">닫기</button>';
    document.body.appendChild(pop);
    _slPost("/api/study/events", { event_type: "term_tap", item_id: k, concept_key: k, meta: { mode: "term" } });
  } catch (e) {}
}
function _slTermClose() {
  try { var p = document.getElementById("slTermPop"); if (p && p.parentNode) p.parentNode.removeChild(p); } catch (e) {}
}

/* ---------- STUDY-TTS1: 3분 ≈ 800자 플레이리스트 ---------- */
var _SL_TTS = { text: "", idx: 0, chunks: [] };

function _slTtsClean(s) {
  s = _slTxt(s);
  s = s.replace(/[①②③④⑤⑥]/g, " ").replace(/\*\*/g, "").replace(/[#>*`_]/g, " ");
  s = s.replace(/\s+/g, " ").trim();
  return s;
}
/* today10/취약 목록 → 800자 예산 플레이리스트(오답·취약 우선은 서버 순서를 따른다) */
function _slTtsBuild(items, budget) {
  var lim = budget || 800, out = [], total = 0;
  (items || []).forEach(function (it) {
    if (!it || typeof it !== "object") return;
    var q = _slTtsClean(it.q || it.question || "");
    var a = _slTtsClean(it.answer || it.a || "");
    var e = _slTtsClean(it.explain || it.why || "");
    var seg = "문제. " + q + " 정답. " + a + ". " + e.slice(0, 160);
    if (total + seg.length > lim && out.length) return;
    if (seg.length > lim) seg = seg.slice(0, lim);
    out.push(seg); total += seg.length;
  });
  return { text: out.join("\n"), chars: total };
}
function _slTtsSpeak(text) {
  try {
    if (!window.speechSynthesis || typeof SpeechSynthesisUtterance === "undefined") return false;
    var voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
    var ko = null;
    for (var i = 0; i < voices.length; i++) { if (/^ko(-|_)?KR/i.test(voices[i].lang || "") || /ko/i.test(voices[i].lang || "")) { ko = voices[i]; break; } }
    if (!ko) return false;
    window.speechSynthesis.cancel();
    var chunks = text.split(/(?<=[.!?])\s+/).filter(Boolean).slice(0, 40);
    chunks.forEach(function (c) {
      var u = new SpeechSynthesisUtterance(c);
      u.lang = "ko-KR"; u.voice = ko; u.rate = 1.0;
      window.speechSynthesis.speak(u);
    });
    return true;
  } catch (e) { return false; }
}
function _slTtsStart() {
  if (_slTtsOff()) return;
  var box = document.getElementById("slTtsBox");
  if (!box) {
    box = document.createElement("div");
    box.id = "slTtsBox";
    box.hidden = true;
    var host = document.getElementById("runBody") || document.body;
    try { host.appendChild(box); } catch (e) {}
  }
  function paint(text, chars, spoke) {
    if (!box) return;
    box.hidden = false;
    box.innerHTML = '<div class="sl-tts-h">' + (spoke ? "3분 귀로 듣기 · " : "3분 텍스트 카드 · ") + chars + "자</div>" +
      '<div class="sl-tts-b" id="slTtsBody" style="max-height:120px;overflow:auto">' + (typeof esc === "function" ? esc(text) : text) + "</div>" +
      '<div class="sl-tts-f"><button type="button" class="btn sm soft" data-act="sl-tts-stop">멈춤</button>' +
      (spoke ? "" : '<span class="sl-tts-n">이 기기엔 한국어 음성이 없어 글로 보여 드려요.</span>') + "</div>";
    if (!spoke) { var b = document.getElementById("slTtsBody"); if (b) { try { b.scrollTop = 0; } catch (e) {} } }
  }
  _slLoadJSON("/api/study/today10").then(function (d) {
    var items = (d && Array.isArray(d.items)) ? d.items.slice() : [];
    var pk = _slTtsBuild(items, 800);
    if (!pk.chars) { if (typeof toast === "function") toast("읽을 문제가 없어요"); return; }
    var spoke = _slTtsSpeak(pk.text);
    paint(pk.text, pk.chars, spoke);
    _slPost("/api/study/events", { event_type: "tts_listen", item_id: "tts_3min", concept_key: "", duration_ms: pk.chars * 230, meta: { mode: "tts", chars: pk.chars, spoke: !!spoke } });
  }).catch(function () { if (typeof toast === "function") toast("오늘 문제를 불러오지 못했어요"); });
}
function _slTtsStop() {
  try { if (window.speechSynthesis) window.speechSynthesis.cancel(); } catch (e) {}
  var b = document.getElementById("slTtsBox"); if (b) b.hidden = true;
}

/* ---------- STUDY-PACE1: 시험일(2027-05-15) 역산 이번 주 기초 1단계 목표 1줄 (LOOP-C 구현이 정본, 중복 줄 제거 2026-12-22) ---------- */
function _slPaceCalc(tier1Active, solved, ddayDays) {
  var rem = Math.max(0, (Number(tier1Active) || 0) - (Number(solved) || 0));
  var weeks = Math.max(1, Math.ceil((Number(ddayDays) || 0) / 7));
  var per = Math.max(0, Math.ceil(rem / weeks));
  return { remaining: rem, weeks: weeks, perWeek: per };
}
function _slPaceText(perWeek, pct) {
  if (!isFinite(perWeek)) return "";
  return "이번 주 가볍게 " + perWeek + "문제 · 1단계 " + (isFinite(pct) ? pct : 0) + "%";
}
function _slPacePaint() {
  if (_slPaceOff()) return;
  var host = document.getElementById("homePace1");
  if (!host) {
    try {
      var meta = document.getElementById("homePlanMeta");
      if (!meta || !meta.parentNode) return;
      host = document.createElement("div");
      host.id = "homePace1";
      meta.parentNode.insertBefore(host, meta.nextSibling);
      var tb = document.createElement("button");
      tb.type = "button"; tb.className = "btn sm soft"; tb.setAttribute("data-act", "sl-tts-start");
      tb.textContent = "3분 귀로 듣기";
      tb.style.marginLeft = "8px";
      host.appendChild(tb);
      host.hidden = true;
    } catch (e) { return; }
  }
  Promise.all([
    _slLoadJSON("/static/study_modules/data/study_loop_pace.json").catch(function () { return null; }),
    _slLoadJSON("/api/study/progress").catch(function () { return null; })
  ]).then(function (arr) {
    var pace = arr[0], prog = arr[1];
    if (!pace || !host) return;
    var t1 = pace.tier_active ? Number(pace.tier_active["1"] || pace.tier_active[1] || 0) : 0;
    var solved = prog && prog.total ? Number(prog.total.solved || 0) : 0;
    var total = prog && prog.total ? Number(prog.total.total || 0) : 0;
    var dd = 0;
    try {
      var ex = String(pace.exam_date || "2027-05-15");
      var t0 = new Date(ex + "T00:00:00+09:00").getTime();
      var now = new Date();
      var today = new Date(now.getFullYear() + "-" + ("0" + (now.getMonth() + 1)).slice(-2) + "-" + ("0" + now.getDate()).slice(-2) + "T00:00:00+09:00").getTime();
      dd = Math.round((t0 - today) / 86400000);
    } catch (e) { dd = 0; }
    if (!isFinite(dd) || dd < 0) dd = 0;
    var c = _slPaceCalc(t1, solved, dd);
    var pct = total > 0 ? Math.round(solved / total * 100) : 0;
    var sp = host.querySelector(".sl-pace-txt");
    if (!sp) { sp = document.createElement("span"); sp.className = "sl-pace-txt"; host.insertBefore(sp, host.firstChild); }
    sp.textContent = _slPaceText(c.perWeek, pct);
    host.hidden = false;
  }).catch(function () {});
}

function _slStyle() {
  try {
    if (document.getElementById("slTermCss")) return;
    var st = document.createElement("style");
    st.id = "slTermCss";
    st.textContent = ".sl-term{background:none;border:0;padding:0;margin:0;font:inherit;color:inherit;cursor:pointer;border-bottom:1px dashed #6b8f71;text-align:left}" +
      ".sl-term-pop{position:fixed;left:12px;right:12px;bottom:14px;z-index:9999;background:#fff;color:#1b1b1b;border:1px solid #cfd8cf;border-radius:12px;padding:12px 14px;box-shadow:0 6px 24px rgba(0,0,0,.18);max-width:520px;margin:0 auto}" +
      ".sl-tp-h{font-weight:700;font-size:.92rem;margin-bottom:4px}.sl-tp-1{font-size:.86rem;line-height:1.45}.sl-tp-2{font-size:.82rem;color:#4c5c4c;margin-top:4px}.sl-tp-x{margin-top:8px;border:0;background:#2F5D3F;color:#fff;border-radius:8px;padding:6px 12px;font-size:.82rem}" +
      ".sl-tts-h{font-weight:700;font-size:.86rem;margin-bottom:4px}.sl-tts-b{font-size:.84rem;line-height:1.5;white-space:pre-wrap}.sl-tts-f{margin-top:6px;display:flex;gap:8px;align-items:center}.sl-tts-n{font-size:.78rem;color:#5a6a5a}" +
      "#homePace1{margin-top:8px;font-size:.86rem;color:#2F5D3F;font-weight:600}" +
      "#slTtsBox{margin-top:10px;border:1px solid #cfd8cf;border-radius:10px;padding:10px 12px}";
    (document.head || document.documentElement).appendChild(st);
  } catch (e) {}
}

/* ---------- 이벤트 위임 + 감싸기 ---------- */
function _slInstall() {
  if (window.__slLoopUiInstalled) return;
  window.__slLoopUiInstalled = true;
  _slStyle();
  try {
    document.addEventListener("click", function (e) {
      var el = e.target && e.target.closest ? e.target.closest("[data-act]") : null;
      if (!el) return;
      var act = el.dataset && el.dataset.act;
      if (act === "sl-term") { e.preventDefault(); _slTermPopup(el.dataset.k || ""); }
      else if (act === "sl-term-close") { e.preventDefault(); _slTermClose(); }
      else if (act === "sl-tts-start") { e.preventDefault(); _slTtsStart(); }
      else if (act === "sl-tts-stop") { e.preventDefault(); _slTtsStop(); }
    }, true);
  } catch (e) {}

  /* renderRun 감싸기: 원본 호출 뒤 용어 하이라이트만 얹는다 */
  try {
    if (typeof window.renderRun === "function" && !window.renderRun.__slWrapped) {
      var _origRun = window.renderRun;
      window.renderRun = function () {
        var r = _origRun.apply(this, arguments);
        try { if (!_slTermOff()) _slTermReady().then(function () { _slTermifyProblem(); }); } catch (e) {}
        return r;
      };
      window.renderRun.__slWrapped = true;
    }
  } catch (e) {}
  try {
    if (typeof window.explainHtml === "function" && !window.explainHtml.__slWrapped) {
      var _origEx = window.explainHtml;
      window.explainHtml = function () {
        var h = _origEx.apply(this, arguments);
        try {
          if (!_slTermOff() && h && typeof h === "string") {
            var box = document.getElementById("fb");
            if (box) setTimeout(function () { _slTermReady().then(function () { _slTermifyProblem(); }); }, 0);
          }
        } catch (e) {}
        return h;
      };
      window.explainHtml.__slWrapped = true;
    }
  } catch (e) {}
  try {
    if (typeof window.renderHome === "function" && !window.renderHome.__slWrapped) {
      var _origHome = window.renderHome;
      window.renderHome = function () {
        var r = _origHome.apply(this, arguments);
        try { if (!_slPaceOff()) _slPacePaint(); } catch (e) {}
        return r;
      };
      window.renderHome.__slWrapped = true;
    }
  } catch (e) {}

  try {
    if (!_slTermOff()) _slTermReady();
    if (!_slPaceOff()) _slPacePaint();
  } catch (e) {}
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", _slInstall);
else _slInstall();
