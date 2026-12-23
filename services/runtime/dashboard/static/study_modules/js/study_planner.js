/* study_planner.js — 플래너: 순공 타이머·달력·D-day·메모
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var PL = { data: null, timer: null, accSec: 0, running: false, startedAt: 0, calCursor: null, plan44: {} };
var PLW = false;
var PLT = { tab: "timer" };
function _plObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : null; }
function _plStr(x) { return typeof x === "string" ? x : ""; }
function _plNum(x) { if (typeof x !== "number" && !(typeof x === "string" && x.trim() !== "")) return 0; var n = Number(x); return isFinite(n) && n > 0 ? n : 0; } /* 261221-S1188A 참값·배열이 개수로 둔갑 방지 */
function _plSec(x) { return Math.min(86400, _plNum(x)); }
function _plElapsed() { var _s = PL.startedAt; var t = (typeof _s === "number") ? _s : ((typeof _s === "string" && /^\d+(\.\d+)?$/.test(_s.trim())) ? Number(_s.trim()) : NaN); if (!isFinite(t) || t <= 0 || t > Date.now()) return 0; /* 261221-1612A 참값·16진·지수·배열 시작값이 경과 하루로 튐 방지 */ return Math.min(86400, Math.max(0, (Date.now() - t) / 1000)); }
function _plDateOk(s) { var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || "")); if (!m) return false; var d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])); return d.getFullYear() === Number(m[1]) && d.getMonth() === Number(m[2]) - 1 && d.getDate() === Number(m[3]); }
function plShowTab(name) {
  var keys = ["timer", "cal", "note"];
  if (keys.indexOf(name) < 0) name = "timer";
  PLT.tab = name;
  keys.forEach(function (k) {
    var pane = $("pl-pane-" + k);
    if (pane) pane.hidden = (k !== name);
    var b = document.querySelector('.pltab[data-pltab="' + k + '"]');
    if (b) { b.classList.toggle("on", k === name); b.setAttribute("aria-selected", k === name ? "true" : "false"); }
  });
  try { localStorage.setItem("study.pltab", name); } catch (e) {}
  if (name === "cal") renderCalendar();
}
window.StudyPlannerTabs = { show: plShowTab };
function plSaveState(msg) {
  var el = $("planner-save-state"); if (!el) return;
  clearTimeout(plSaveState._t);
  if (!msg) { el.hidden = true; el.textContent = ""; el.classList.remove("err"); return; }
  el.hidden = false; el.textContent = msg;
  var bad = /실패|오류|못했|넣어|닿지/.test(msg);
  el.classList.toggle("err", bad);
  if (!bad) plSaveState._t = setTimeout(function () { el.hidden = true; el.textContent = ""; }, 2200);
}
function plPost(body) {
  return fetch(api("/api/study-planner"), { method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then(function (r) { return r.json(); })
    .then(function (d) {
      if (!d || d.ok === false) throw new Error((d && d.error) || "저장 실패");
      plSaveState("저장됨 · " + new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" }));
      return d;
    });
}
function plClock() {
  var el = $("pt-clock"); if (!el) return;
  var s = Math.floor(Math.min(86400, _plSec(PL.accSec) + (PL.running ? _plElapsed() : 0)));
  var hh = ("0" + Math.floor(s / 3600)).slice(-2), mm = ("0" + Math.floor((s % 3600) / 60)).slice(-2), ss = ("0" + (s % 60)).slice(-2);
  el.textContent = hh === "00" ? mm + ":" + ss : hh + ":" + mm + ":" + ss;
}
function plSetRunning(on) {
  PL.running = on;
  if ($("pt-start")) $("pt-start").disabled = on;
  if ($("pt-pause")) { $("pt-pause").disabled = !on && !(_plSec(PL.accSec) > 0); $("pt-pause").textContent = on ? "일시정지" : "다시 시작"; }
  if ($("pt-stop")) $("pt-stop").disabled = !(on || _plSec(PL.accSec) > 0);
  if (on) { PL.startedAt = Date.now(); if (PL.timer) clearInterval(PL.timer); PL.timer = setInterval(plClock, 250); }
  else { if (PL.timer) clearInterval(PL.timer); PL.timer = null; }
  plClock();
}
function plStopSave() {
  var sec = Math.round(Math.min(86400, _plSec(PL.accSec) + (PL.running ? _plElapsed() : 0)));
  plSetRunning(false);
  if (sec < 10) { PL.accSec = 0; plClock(); if ($("pt-state")) $("pt-state").textContent = "10초 미만이라 저장하지 않았어요."; return; }
  // 261220-2140: 저장 성공 전에는 잰 시간을 비우지 않는다. 실패하면 그대로 남아 다시 저장할 수 있다.
  PL.accSec = sec; plClock();
  ["pt-start", "pt-pause", "pt-stop"].forEach(function (id) { if ($(id)) $(id).disabled = true; });
  var saved = false, post;
  try { post = plPost({ action: "add_session", sec: sec, subject: ($("pt-subject") && $("pt-subject").value) || "" }); }
  catch (e) { post = Promise.reject(e); }
  post.then(function () { saved = true; PL.accSec = 0; plSetRunning(false); return renderPlanner(); })
    .then(function () { if ($("pt-state")) $("pt-state").textContent = fmtMin(sec) + " 저장했어요. 오늘 " + fmtMin(PL.data ? PL.data.today_sec : sec); })
    .catch(function (e) {
      if (!saved) PL.accSec = sec;
      plSetRunning(false);
      if ($("pt-state")) $("pt-state").textContent = saved ? "저장했어요. 화면 새로고침만 실패했어요." : "저장 실패: " + ((e && e.message) || e) + " 잰 시간은 그대로 있어요. 다시 눌러 저장해 보세요.";
    });
}
function ddayLabel(ds) {
  if (!ds) return "";
  var t = new Date(); t.setHours(0, 0, 0, 0);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(ds))) return "";
  var d = new Date(ds + "T00:00:00");
  if (isNaN(d.getTime())) return "";
  var diff = Math.round((d - t) / 86400000);
  if (diff > 0) return "D-" + diff;
  if (diff === 0) return "D-day";
  return (-diff) + "일 지남";
}
function hideExamDday() { /* 261219-1070 */
  var tab = document.querySelector('.pltab[data-pltab="note"]');
  if (tab) tab.textContent = "메모";
  ["exam-list", "exam-empty"].forEach(function (id) { var e = $(id); if (e) e.style.display = "none"; });
  document.querySelectorAll("#pl-pane-note .sect .t, #pl-pane-note .addrow").forEach(function (e) {
    if (/D-day|시험/.test(e.textContent) || e.classList.contains("addrow")) e.style.display = "none";
  });
}
function renderExams() { hideExamDday();
  var ul = $("exam-list"); if (!ul) return;
  var exams = Array.isArray(_plObj(PL.data) ? PL.data.exams : null) ? PL.data.exams : [];
  if ($("exam-empty")) $("exam-empty").style.display = "none"; /* 261220-92 숨긴 D-day 안내 다시 표시 금지 */
  ul.innerHTML = exams.map(function (e, i) {
    if (!_plObj(e)) return "";
    return '<li class="examrow"><span class="bd"><span class="nm">' + esc(_plStr(e.name) || _plStr(e.title) || "시험") + "</span>" +
      '<span class="mt">' + esc(_plStr(e.date)) + ((_plStr(e.memo) || _plStr(e.note)) ? " · " + esc(_plStr(e.memo) || _plStr(e.note)) : "") + "</span></span>" +

      '<button class="x" data-exam-del="' + i + '" aria-label="삭제"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></li>';
  }).join("");
  Array.prototype.forEach.call(ul.querySelectorAll("[data-exam-del]"), function (b) {
    b.addEventListener("click", function () {
      var _ed = b.dataset.examDel; var i = (typeof _ed === "string" && /^\d+$/.test(_ed.trim())) ? Number(_ed.trim()) : NaN; /* 261221-1700A 시험삭제 위치값 빈값·16진·소수가 엉뚱한 시험 삭제 방지 */
      if (!_plObj(PL.data) || !Array.isArray(PL.data.exams) || !(i >= 0 && i < PL.data.exams.length)) return;
      PL.data.exams.splice(i, 1);
      plPost({ action: "set_exams", exams: PL.data.exams }).then(function () { return renderPlanner(); })
        .catch(function (e) { plSaveState("삭제 실패: " + (e.message || e)); });
    });
  });
}
function renderCalendar() {
  var grid = $("cal-grid"); if (!grid) return;
  if (!PL.calCursor || isNaN(new Date(PL.calCursor).getTime())) { var n = new Date(); PL.calCursor = new Date(n.getFullYear(), n.getMonth(), 1); }
  var y = PL.calCursor.getFullYear(), m = PL.calCursor.getMonth();
  if ($("cal-title")) $("cal-title").textContent = y + "년 " + (m + 1) + "월";
  var firstDay = new Date(y, m, 1).getDay(), days = new Date(y, m + 1, 0).getDate();
  var plan = _plObj(_plObj(PL.data) ? PL.data.plan : null) || {}, todayS = todayStr();
  var html = ["일", "월", "화", "수", "목", "금", "토"].map(function (d) { return '<div class="dh">' + d + "</div>"; }).join("");
  for (var i = 0; i < firstDay; i++) html += "<div></div>";
  for (var d = 1; d <= days; d++) {
    var ds = y + "-" + ("0" + (m + 1)).slice(-2) + "-" + ("0" + d).slice(-2);
    var hasPlan = !!_plStr(plan[ds]).trim(), isToday = ds === todayS;
    html += '<button class="cd' + (isToday ? " today" : "") + (hasPlan ? " has" : "") + '" data-cal="' + ds + '">' + d + "</button>";
  }
  grid.innerHTML = html;
  Array.prototype.forEach.call(grid.querySelectorAll("[data-cal]"), function (b) {
    b.addEventListener("click", function () {
      var ds = b.dataset.cal;
      if (!_plDateOk(ds)) return; /* 261221-2045D 깨진 날짜면 엉뚱한 날 계획 열림 방지 */
      if (!$("cal-editor") || !$("cal-editor-text")) return;
      $("cal-editor").hidden = false;
      if ($("cal-editor-date")) $("cal-editor-date").textContent = ds;
      var _pv = _plStr((_plObj(_plObj(PL.data) ? PL.data.plan : null) || {})[ds]);
      $("cal-editor-text").value = _pv;
      var _hint = $("cal-editor-hint");
      if (_hint) _hint.hidden = !!_pv.trim();
      $("cal-editor-text").dataset.date = ds;
      $("cal-editor-text").focus();
    });
  });
}
function renderPlanner() {
  if (!PLW) { PLW = true; wirePlanner(); }
  if (!PL.tabset) { PL.tabset = true; plShowTab(store("study.pltab") || "timer"); }
  getJSON(api("/api/study-planner")).then(function (d) {
    if (!_plObj(d) || d.ok === false) throw new Error((_plObj(d) && _plStr(d.error)) || "응답 오류");
    PL.data = d;
    var g = _plObj(d.goals) || {};
    if ($("pt-today")) $("pt-today").textContent = fmtMin(_plNum(d.today_sec));
    if ($("pt-total")) $("pt-total").textContent = fmtMin(_plNum(d.total_sec));
    if ($("pt-goal")) $("pt-goal").textContent = _plNum(g.daily_min) + "분";
    var _dg = _plNum(g.daily_min), _tm = _plNum(d.today_sec) / 60;
    if ($("pt-bar")) $("pt-bar").style.width = _dg ? Math.max(0, Math.min(100, Math.round(_tm / _dg * 100))) + "%" : "0%";
    if ($("goal-daily")) $("goal-daily").value = _plNum(g.daily_min) || "";
    if ($("goal-weekly")) $("goal-weekly").value = _plNum(g.weekly_min) || "";
    if ($("goal-score")) $("goal-score").value = _plNum(g.target_score) || "";
    if ($("note-text")) $("note-text").value = _plStr(d.notes);
    renderExams(); renderCalendar();
    plShowTab(PLT.tab);
    plSaveState("");
  }).catch(function (e) {
    plSaveState("불러오지 못했어요: " + ((e && e.message) || e));
    if ($("pt-state")) $("pt-state").textContent = "서버에 닿지 않아요. 잠시 뒤 다시 열어 보세요.";
  });
}
function _plOn(id, fn) { var el = $(id); if (el) el.addEventListener("click", fn); }
function wirePlanner() {
  if (!$("pt-start")) return;
  Array.prototype.forEach.call(document.querySelectorAll(".pltab"), function (b) {
    b.addEventListener("click", function () { plShowTab(b.dataset.pltab); });
  });
  _plOn("pt-start", function () {
    if (!PL.running) { PL.running = true; PL.startedAt = Date.now(); if (PL.timer) clearInterval(PL.timer); PL.timer = setInterval(plClock, 250); plSetRunning(true); }
  });
  _plOn("pt-pause", function () {
    if (PL.running) { PL.accSec = Math.min(86400, _plSec(PL.accSec) + _plElapsed()); plSetRunning(false); }
    else if (_plSec(PL.accSec) > 0) { PL.accSec = _plSec(PL.accSec); plSetRunning(true); }
  });
  _plOn("pt-stop", plStopSave);
  _plOn("cal-prev", function () { PL.calCursor = new Date((PL.calCursor && !isNaN(new Date(PL.calCursor).getTime()) ? PL.calCursor : new Date()).getFullYear(), (PL.calCursor && !isNaN(new Date(PL.calCursor).getTime()) ? PL.calCursor : new Date()).getMonth() - 1, 1); renderCalendar(); });
  _plOn("cal-next", function () { PL.calCursor = new Date((PL.calCursor && !isNaN(new Date(PL.calCursor).getTime()) ? PL.calCursor : new Date()).getFullYear(), (PL.calCursor && !isNaN(new Date(PL.calCursor).getTime()) ? PL.calCursor : new Date()).getMonth() + 1, 1); renderCalendar(); });
  _plOn("cal-close", function () { if ($("cal-editor")) $("cal-editor").hidden = true; });
  _plOn("cal-save", function () {
    if (!$("cal-editor-text")) return;
    var ds = $("cal-editor-text").dataset.date; if (!_plDateOk(ds)) return;
    var plan = Object.assign({}, _plObj(_plObj(PL.data) ? PL.data.plan : null) || {});
    var v = $("cal-editor-text").value.trim();
    if (v) plan[ds] = v; else delete plan[ds];
    plPost({ action: "set_plan", plan: plan }).then(function () {
      if (PL.data) PL.data.plan = plan;
      renderCalendar(); if ($("cal-editor")) $("cal-editor").hidden = true;
    }).catch(function (e) { plSaveState("계획 저장 실패: " + (e.message || e)); });
  });
  _plOn("exam-add", function () {
    if (!$("exam-date") || !$("exam-name")) return;
    var date = $("exam-date").value, name = $("exam-name").value.trim();
    if (!_plDateOk(date) || !name) { plSaveState("날짜와 시험 이름을 같이 넣어 주세요."); return; }
    var exams = (Array.isArray(_plObj(PL.data) ? PL.data.exams : null) ? PL.data.exams : []).concat([{ date: date, name: name }]);
    plPost({ action: "set_exams", exams: exams }).then(function () { $("exam-name").value = ""; return renderPlanner(); })
      .catch(function (e) { plSaveState("시험 추가 실패: " + (e.message || e)); });
  });
  _plOn("goal-save", function () {
    var goals = { daily_min: _plNum($("goal-daily") ? $("goal-daily").value : 0), weekly_min: _plNum($("goal-weekly") ? $("goal-weekly").value : 0),
      target_score: _plNum($("goal-score") ? $("goal-score").value : 0) };
    plPost({ action: "set_goals", goals: goals }).then(function () { return renderPlanner(); })
      .catch(function (e) { plSaveState("목표 저장 실패: " + (e.message || e)); });
  });
  _plOn("note-save", function () {
    if (!$("note-text")) return;
    plPost({ action: "set_notes", notes: $("note-text").value })
      .catch(function (e) { plSaveState("메모 저장 실패: " + (e.message || e)); });
  });
  plClock();
}

/* 리더 */
