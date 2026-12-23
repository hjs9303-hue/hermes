/* study_weak.js — 261217-OS04 맞춤형 교육: 취약 개념 복습 구성
   /api/study/weak-plan (오답노트 + 풀이기록 + 문제은행 + DB04 review) → 취약 개념별 복습 세트.
   study.html 오답 화면 맨 위 #weakPlan 에 그린다. */
"use strict";
/* 261220-S1953B: 오답수·점수는 정수·상한으로, 문제는 글자일 때만 그린다 */
function _wkCount(x) { /* 261221-S1175A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */ var n = (typeof x === 'number') ? x : (typeof x === 'string' && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return (isFinite(n) && n > 0) ? Math.min(9999, Math.floor(n)) : 0; }
function _wkScore(x) { var n = (typeof x === 'number') ? x : (typeof x === 'string' && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return isFinite(n) ? Math.max(-9999, Math.min(9999, Math.round(n * 10) / 10)) : null; }
/* 261220-S2043A: 과목·개념은 글자일 때만 그린다. 객체는 빈칸으로 본다 */
function _wkStr(x) { return typeof x === "string" ? x : ""; }
function _wkIdx(x) { /* 261221-S1205A: 뒤 글자·16진수·빈 번호는 개념 번호로 보지 않는다 */ if (typeof x === "number") return isFinite(x) && x >= 0 && Math.floor(x) === x ? Math.min(9999, x) : -1; if (typeof x !== "string" || !/^\d+$/.test(x.trim())) return -1; var n = Number(x.trim()); return n <= 9999 ? n : -1; }
function weakToQ(x) {
  x = (x && typeof x === "object") ? x : {};
  /* 261221-S0006B: 공백뿐인 선택지는 없는 것으로 본다(빈 객관식 방지) */
  var _ch = (Array.isArray(x.choices) ? x.choices : []).filter(function (c) { return (typeof c === "string" && c.trim()) || (typeof c === "number" && isFinite(c)); }).map(function (c) { return String(c).trim(); });
  return normalizeQ({ id: x.qid, q: x.q, a: x.answer, choices: _ch,
    why: x.explain || "", source: x.source || "", section: x.section || "",
    subject: x.subject || "", kind: _ch.length ? "mc" : "ox", no: x.no });
}
function loadWeakPlan() {
  var host = $("weakPlan");
  if (!host) return;
  host.innerHTML = '<div class="skel"></div>';
  getJSON(api("/api/study/weak-plan?limit=5&per=3"), { timeout: 12000 }).then(function (d) {
    if (!d || !d.ok) throw new Error("bad");
    /* 261220-1500: 깨진 항목만 걸러 정상 개념·오답은 그대로 보여 준다 */
    var secs = (Array.isArray(d.sections) ? d.sections : []).filter(function(s){return s && typeof s==="object";});
    var due = (Array.isArray(d.due_review) ? d.due_review : []).filter(function(x){return x && typeof x==="object" && typeof x.q==="string" && x.q;});
    if (!secs.length && !due.length) {
      host.innerHTML = '<div class="sm">아직 취약 개념이 없습니다. 문제를 풀면 틀린 곳에서 만들어집니다.</div>';
      return;
    }
    var html = '<div class="sect"><span class="t" style="font-size:.92rem">취약 개념 복습</span>' +
      '<span class="n">' + secs.length + '개념</span></div>' +
      '<div class="sm">틀린 문제와 오답 빈도로 고른 개념이에요. 눌러서 복습 세트를 풀어 보세요.</div>';
    if (due.length) {
      html += '<div class="wn"><div class="m">오늘 복습할 오답 ' + due.length + '문항</div>' +
        due.map(function (x) { return '<div class="q">' + esc(x.q) + '</div>'; }).join("") +
        '<div class="bs"><button class="btn sm primary" data-act="weak-due">오늘 오답 풀기</button></div></div>';
    }
    secs.forEach(function (s, i) {
      var qs = (Array.isArray(s.questions) ? s.questions : []).filter(function(q){return q && typeof q==="object";});
      html += '<div class="wn"><div class="m">' + esc(_wkStr(s.subject)) + ' · ' + esc(_wkStr(s.concept)) +
        (_wkCount(s.wrong_items) ? ' · 오답 ' + _wkCount(s.wrong_items) + '개' : '') +
        (_wkCount(s.fail_attempts) ? ' · 틀림 ' + _wkCount(s.fail_attempts) + '번' : '') +
        (_wkScore(s.score) !== null ? ' · 점수 ' + _wkScore(s.score) : '') + '</div>' +
        '<div class="q">' + qs.filter(function(q){return typeof q.q==="string" && q.q;}).slice(0, 2).map(function (q) { return '· ' + esc(q.q); }).join('<br>') + '</div>' +
        '<div class="bs"><button class="btn sm primary" data-act="weak-start" data-i="' + i + '">복습 세트 ' +
        qs.length + '문항 풀기</button></div></div>';
    });
    host.innerHTML = html;
    host._plan = d;
  }).catch(function () {
    host.innerHTML = '<div class="sm">취약 개념을 불러오지 못했습니다.</div>';
  });
}
document.addEventListener("click", function (e) {
  var el = e.target && e.target.closest ? e.target.closest("[data-act='weak-start'],[data-act='weak-due']") : null;
  if (!el) return;
  var host = $("weakPlan"), d = host && host._plan;
  if (!d) return;
  if (el.getAttribute("data-act") === "weak-due") {
    var qs = (Array.isArray(d.due_review) ? d.due_review : []).filter(function(x){return x && typeof x==="object";}).map(function (x) { return weakToQ(x); });
    if (qs.length) startRun(qs, { label: "오늘 오답", subject: qs[0].subject });
    return;
  }
  var i = _wkIdx(el.getAttribute("data-i"));
  var sec = (Array.isArray(d.sections) ? d.sections.filter(function(s){return s && typeof s==="object";}) : [])[i];
  if (!sec) return;
  var list = (Array.isArray(sec.questions) ? sec.questions : []).filter(function(x){return x && typeof x==="object";}).map(function (x) { return weakToQ(x); });
  if (list.length) startRun(list, { label: "취약 복습" + (_wkStr(sec.concept) ? " · " + _wkStr(sec.concept) : ""), subject: _wkStr(sec.subject) });
}, true);
(function () {
  var orig = window.loadWrong;
  if (typeof orig === "function" && !window.__weakPatched) {
    window.__weakPatched = true;
    window.loadWrong = function () { try { loadWeakPlan(); } catch (e) {} return orig.apply(this, arguments); };
  }
})();
