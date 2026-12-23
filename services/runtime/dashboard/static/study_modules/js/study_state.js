/* study_state.js — 앱 상태(S)·과목표·화면 전환(setView)·레이어·하단 탭
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var FAV_KEY = "study_favs_v1";
function _stStr(x) { return typeof x === "string" ? x : ""; }
/* 261221-S0007A: 즐겨찾기 저장값 앞뒤 공백·중복·빈칸은 떼고 하나로 본다 */
function getFavs() { try { var v = JSON.parse(localStorage.getItem(FAV_KEY) || "[]"); if (!Array.isArray(v)) return []; var out = []; v.forEach(function (x) { var s = _stStr(x).trim(); if (s && out.indexOf(s) < 0) out.push(s); }); return out; } catch (e) { return []; } }
function isFav(rel) { var s = _stStr(rel).trim(); return !!s && getFavs().indexOf(s) >= 0; }
function toggleFav(rel) {
  rel = _stStr(rel).trim();
  if (!rel) return false;
  var f = getFavs(), i = f.indexOf(rel);
  if (i >= 0) f.splice(i, 1); else f.push(rel);
  try { localStorage.setItem(FAV_KEY, JSON.stringify(f)); } catch (e) {}
  return i < 0;
}

var S = {
  view: "home", subject: "machine", seg: "study",
  library: null, plan: null, units: null, ncsIdx: null, lawIdx: null, oxIdx: null, iv: null,
  wrong: null, libScope: true, libQ: "", volume: null, lastLawAct: null, curVolume: null,
  majorIdx: null, lawStudy: null, lawUnitCache: null, curUnit: null
};
var SUBJECTS = { ncs: "NCS", machine: "기계", law: "법령", interview: "면접", corp: "부교공", my_notes: "내 요약집" };
var CAT = { machine: "major", ncs: "ncs", law: "law", interview: "interview", corp: "corp", my_notes: "my_notes" };
var ORDER = ["ncs", "machine", "law", "interview", "corp", "my_notes"];
var VOL_NAMES = { 1: "기계재료", 2: "기계공작법", 3: "재료역학", 4: "열역학", 5: "유체역학", 6: "기계설계", 7: "유압기기" };

/* 화면 전환 */
function setView(v) {
  /* 261221-S1109A: 화면값 앞뒤 공백·대문자는 떼고 맞춰 본다 */
  if (typeof v === "string") v = v.trim().toLowerCase();
  if (["home", "hub", "units", "wrong", "planner", "exam"].indexOf(v) < 0) v = "home";
  S.view = v;
  /* 261220-S2112D: 탭·요소·렌더가 던져도 화면 전환 자체는 끝나게 한다 */
  var _try = function (fn) { try { fn(); } catch (e) {} };
  _try(function () {
    var _tabs = $("subjectTabs");
    if (_tabs && _tabs.style) _tabs.style.display = (v === "wrong" || v === "planner") ? "none" : "";
  });
  ["home", "hub", "units", "wrong", "planner", "exam"].forEach(function (k) {
    _try(function () { var el = $("view-" + k); if (el) el.hidden = (k !== v); });
  });
  _try(function () {
    Array.prototype.forEach.call(document.querySelectorAll("#nav button") || [], function (b) {
      if (b && b.classList && b.dataset) _try(function () { b.classList.toggle("on", b.dataset.view === v || (v === "units" && b.dataset.view === "hub")); });
    });
  });
  if (v === "hub" && typeof renderHub === "function") _try(function () { renderHub(); });
  if (v === "units" && typeof renderUnits === "function") _try(function () { renderUnits(); });
  if (v === "wrong" && typeof loadWrong === "function") _try(function () { loadWrong(); });
  if (v === "planner" && typeof renderPlanner === "function") _try(function () { renderPlanner(); });
  if (v === "home" && typeof renderHome === "function") _try(function () { renderHome(false); });
  if (v === "exam" && typeof renderExam === "function") _try(function () { renderExam(); });
  _try(function () { if (window.scrollTo) window.scrollTo({ top: 0, behavior: "auto" }); });
}
function layer(el, on) {
  if (!el || !el.classList) return;
  try { el.classList.toggle("on", !!on); } catch (e) {}
  try { if (el.setAttribute) el.setAttribute("aria-hidden", on ? "false" : "true"); } catch (e) {}
  try { syncLayer(); } catch (e) {}
}
function syncLayer() {
  var _on = function (id) { try { var e = $(id); return !!(e && e.classList && e.classList.contains("on")); } catch (err) { return false; } };
  var any = _on("reader") || _on("run") || _on("focus") || _on("settings") || _on("exam");
  try { if (document.body && document.body.classList) document.body.classList.toggle("on-layer", any); } catch (e) {}
}

