/* study_pilot.js — 공부앱 합격 효율 5선 (261219-907)
   ① 시험 D-day 역산 오늘의 핵심 3(기계·NCS·법령 배분)
   ② 오답 3일·7일 재출제 묶음
   ③ 헷갈리는 함정 비교표(모아보기)
   ④ 3분 OX 스피드 10문항
   ⑤ 취약 단원 1순위 추천
   기존 모듈의 함수(getJSON·api·startRun·dday)를 그대로 쓰고 전역은 STUDY_PILOT 하나만 만든다. */
"use strict";
(function () {
  var HOST_ID = "homePilot";
  var EXAM = "2027-05-15";
  var D = { loading: false, loaded: false, today: null, traps: [], weak: null, review: [] };

  /* 261220-S2043B: 글자·정상 숫자만 그린다. 객체는 빈칸, 거대 숫자는 상한으로 본다 */
  function escH(s) {
    if (typeof s === "number") s = isFinite(s) ? String(Math.max(-999999, Math.min(999999, s))) : "";
    else if (typeof s !== "string") s = "";
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function jget(u) {
    if (typeof getJSON === "function") return getJSON(u);
    return fetch(u, { credentials: "same-origin" }).then(function (r) { return r.json(); });
  }
  function go(p) { return (typeof api === "function") ? api(p) : (window.BASE || "") + p; }

  function daysLeft() {
    try {
      var t = new Date(EXAM + "T00:00:00+09:00").getTime();
      var n = new Date((typeof todayStr === "function" ? todayStr() : new Date().toISOString().slice(0, 10)) + "T00:00:00+09:00").getTime();
      var _dl = Math.round((t - n) / 86400000);
      return isFinite(_dl) ? _dl : null;
    } catch (e) { return null; }
  }
  function shuffle(a) {
    a = (Array.isArray(a) ? a : []).slice();
    for (var i = a.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = a[i]; a[i] = a[j]; a[j] = t; }
    return a;
  }
  /* 261220-1519: 깨진 항목·개수 모양에 홈 카드 전체가 죽지 않게 한다 */
  function objs(v) { return (Array.isArray(v) ? v : []).filter(function (x) { return x && typeof x === "object"; }); }
  function num(v) { /* 261221-S1187A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */ var n = (typeof v==='number')?v:(typeof v==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(v.trim())?Number(v.trim()):NaN); return (isFinite(n) && n > 0) ? Math.min(9999, Math.floor(n)) : 0; }
  function str(v) { return typeof v === "string" ? v : ""; }
  function asQ(x) {
    x = (x && typeof x === "object") ? x : {};
    return { id: (typeof x.qid === "string" && x.qid) || (typeof x.id === "string" && x.id) || (typeof x.n === "number" && isFinite(x.n) ? x.n : "") || ("hp" + Math.random().toString(36).slice(2, 7)),
      q: str(x.q), a: (typeof x.answer === "string" || typeof x.answer === "number") ? x.answer : ((typeof x.a === "string" || typeof x.a === "number") ? x.a : ""),
      choices: Array.isArray(x.choices) ? x.choices : [], explain: str(x.explain) || str(x.why),
      subject: str(x.subject) || "machine", section: str(x.section) || str(x.title) };
  }
  function start(items, opts) {
    items = objs(items).filter(function (x) { return x.q; });
    if (!items.length) { if (typeof toast === "function") toast("준비된 문항이 없어요"); return; }
    if (typeof startRun === "function") startRun(items, opts || {});
  }

  /* ── 데이터 ── */
  function load() {
    if (D.loading) return Promise.resolve();
    D.loading = true;
    var p1 = jget(go("/api/study/today10")).catch(function () { return null; });
    var p2 = jget(go("/api/study/ox?set=traps")).catch(function () { return null; });
    var p3 = jget(go("/api/study/weak-plan?limit=3&per=3")).catch(function () { return null; });
    var p4 = jget(go("/api/study/today-review?limit=20")).catch(function () { return null; });
    return Promise.all([p1, p2, p3, p4]).then(function (r) {
      D.today = (r[0] && typeof r[0] === "object") ? r[0] : null;
      D.traps = objs(r[1] && r[1].items);
      D.weak = (r[2] && typeof r[2] === "object") ? r[2] : null;
      D.review = objs(r[3] && r[3].items);
      D.loading = false; D.loaded = true; render();
    }).catch(function () { D.loading = false; render(); });
  }

  function reviewGroups() {
    var g3 = [], g7 = [];
    objs(D.review).forEach(function (x) {
      var od = num(x.overdue_days); /* 261221-S1196A: 참값·배열·16진수 문자열은 밀린 일수로 보지 않는다 */
      if (!isFinite(od)) return;
      if (od >= 7) g7.push(x); else if (od >= 3) g3.push(x);
    });
    return { g3: g3, g7: g7 };
  }
  function weakTop() {
    var s = objs(D.weak && D.weak.sections);
    return s.length ? s[0] : null;
  }

  /* ── 화면 ── */
  function render() {
    var host = document.getElementById(HOST_ID);
    if (!host) return;
    var dl = daysLeft();
    var t = (D.today && typeof D.today === "object") ? D.today : {};
    var c = (t.counts && typeof t.counts === "object") ? t.counts : {};
    var traps = objs(D.traps);
    var wt = weakTop(), rg = reviewGroups();
    var dtxt = dl == null ? "" : (dl >= 0 ? "D-" + dl : "D+" + (-dl));
    var html = "";
    html += '<div class="hp-card">';
    html += '<div class="hp-kick">오늘의 핵심 3</div>'; /* 261219-1070 */
    html += '<div class="hp-tasks">';
    html += '<button class="hp-task" data-hp="today-m">기계 <b>' + num(c.machine) + '</b></button>';
    html += '<button class="hp-task" data-hp="today-n">NCS <b>' + num(c.ncs) + '</b></button>';
    html += '<button class="hp-task" data-hp="today-l">법령 <b>' + num(c.law) + '</b></button>';
    html += '</div>';
    html += '<button class="btn sm primary hp-go" data-hp="today-all">오늘 핵심 3 시작</button>';

    html += '<div class="hp-row">';
    html += '<div class="hp-lab">취약 1순위</div>';
    html += wt ? ('<div class="hp-val">' + escH(str(wt.concept) || str(wt.section)) + ' · ' + num(wt.wrong_count) + '회 틀림</div>' +
      '<button class="btn sm soft" data-hp="weak">1순위 복습</button>')
      : '<div class="hp-val sm">아직 취약 데이터가 없어요</div>';
    html += '</div>';

    html += '<div class="hp-row">';
    html += '<div class="hp-lab">오답 재출제</div>';
    html += '<div class="hp-val">3일 지남 ' + rg.g3.length + ' · 7일 지남 ' + rg.g7.length + '</div>';
    html += (rg.g3.length || rg.g7.length)
      ? '<button class="btn sm soft" data-hp="review">재출제 ' + (rg.g3.length + rg.g7.length) + '문항</button>'
      : '<div class="hp-val sm">지금은 다시 볼 오답이 없어요</div>';
    html += '</div>';

    html += '<div class="hp-row">';
    html += '<div class="hp-lab">3분 OX 스피드</div>';
    html += '<div class="hp-val">함정 ' + Math.min(9999, traps.length) + '개 중 10문항 · 시간제한 3분</div>';
    html += '<button class="btn sm soft" data-hp="speed">10문항 시작</button>';
    html += '</div>';

    if (traps.length) {
      html += '<details class="hp-trap"><summary>헷갈리는 함정 비교표 ' + Math.min(9999, traps.length) + '개 모아보기</summary><div class="hp-trap-list">';
      traps.forEach(function (x) {
        html += '<div class="hp-trap-it"><b>' + escH(str(x.title) || ("함정 " + (typeof x.n === "number" && isFinite(x.n) ? Math.min(9999, Math.max(0, Math.floor(x.n))) : ""))) + '</b>' +
          '<span>' + escH(str(x.q)) + '</span>' +
          '<em class="' + (x.a === "O" ? "hp-o" : "hp-x") + '">' + escH((typeof x.a === "string" || typeof x.a === "number") ? x.a : "") + '</em>' +
          '<div class="hp-why">' + escH(str(x.why)) + '</div></div>';
      });
      html += '</div></details>';
    }
    html += '</div>';
    host.innerHTML = html;
  }

  /* ── 동작 ── */
  function todayItems() {
    var tt = window.STUDY_TODAY && window.STUDY_TODAY.state;
    if (tt && Array.isArray(tt.items) && tt.items.length) return objs(tt.items).map(asQ);
    return objs(D.today && D.today.items).map(asQ);
  }
  function click(act) {
    if (act === "today-all") { start(todayItems(), { label: "오늘의 핵심 3", subject: "machine" }); return; }
    if (act === "today-m" || act === "today-n" || act === "today-l") {
      var key = act === "today-m" ? "machine" : (act === "today-n" ? "ncs" : "law");
      var all = todayItems();
      var only = all.filter(function (x) { return (x.subject || "machine") === key; });
      start(only.length ? only : all, { label: "오늘 핵심 · " + (key === "machine" ? "기계" : (key === "ncs" ? "NCS" : "법령")), subject: key });
      return;
    }
    if (act === "weak") {
      var wt = weakTop();
      if (!wt) { if (typeof toast === "function") toast("취약 단원이 아직 없어요"); return; }
      var qs = objs(wt.questions).map(function (x) {
        if (typeof weakToQ === "function") return weakToQ(x);
        return asQ(x);
      });
      start(qs, { label: "취약 1순위" + (str(wt.concept) ? " · " + str(wt.concept) : ""), subject: str(wt.subject) || "machine" });
      return;
    }
    if (act === "review") {
      var rg = reviewGroups();
      var arr = rg.g7.concat(rg.g3).map(asQ);
      start(arr, { label: "오답 재출제 · 3일/7일", subject: arr.length ? arr[0].subject : "machine" });
      return;
    }
    if (act === "speed") {
      var pick = shuffle(objs(D.traps)).slice(0, 10).map(asQ);
      start(pick, { label: "3분 OX 스피드", subject: "machine", mockMin: 3 });
      return;
    }
  }
  document.addEventListener("click", function (e) {
    var el = e.target && e.target.closest ? e.target.closest("[data-hp]") : null;
    if (!el) return;
    click(el.getAttribute("data-hp"));
  }, true);

  window.STUDY_PILOT = { load: load, render: render, state: D };
  function boot() {
    if (!document.getElementById(HOST_ID)) return;
    render();
    load();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
