/* 261220-V3D: 2027 실전 함정 50선·치트시트 SVG 10종 설계·모의고사 3회분 연결
   자료 정본: 공유/공부앱_도식화/2026-12-20_공부앱_2027_실전함정50선_및_치트시트설계.json
   화면 사본: /static/study_modules/data/study_2027_traps50_cheatsheet.json
   2027 개편 세부·법령 개정 조문·교재 목차는 미확인으로 표시하고 검증 상태를 숨기지 않는다. */
"use strict";
(function () {
  /* 261220-S2034A: 글자·정상 숫자만 그린다. 객체는 빈칸, 거대 숫자는 상한으로 본다 */
  function esc(s) {
    if (typeof s === "number") s = isFinite(s) ? String(Math.max(-999999, Math.min(999999, s))) : "";
    else if (typeof s !== "string") s = "";
    return String(s).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }
  function arr(v) { return Array.isArray(v) ? v : []; }
  /* 261220-1517: 빈 항목은 개수에서 빼고 글자만 이어 붙인다 */
  function objs(v) { return arr(v).filter(function (x) { return x && typeof x === "object" && !Array.isArray(x); }); }
  function texts(v) { return arr(v).filter(function (x) { return typeof x === "string" || (typeof x === "number" && isFinite(x)); }).map(function (x) { return typeof x === "number" ? String(Math.max(-999999, Math.min(999999, x))) : x; }); }
  function obj(v) { return (v && typeof v === "object" && !Array.isArray(v)) ? v : {}; }
  function counts(d) {
    d = d || {};
    var traps = objs(d.traps_50);
    return {
      traps: traps.length,
      cheats: objs(d.cheatsheet_svgs_10).length,
      mocks: objs(d.mock_exams_3).length,
      needCheck: traps.filter(function (t) { return t && t.verification_status === "원문 대조 필요"; }).length
    };
  }
  function badge(status) {
    var need = status === "원문 대조 필요";
    return '<span style="display:inline-block;padding:1px 7px;border-radius:999px;font-size:.72rem;font-weight:700;' +
      (need ? "background:#fef3c7;color:#92400e" : "background:#dcfce7;color:#166534") + '">' + esc(status || "상태 미확인") + "</span>";
  }
  function trapHTML(t) {
    t = t || {};
    return '<details style="margin:6px 0;padding:8px 10px;border:1px solid rgba(15,23,42,.12);border-radius:10px;background:#fff;color:#0f172a">' +
      '<summary style="cursor:pointer;font-weight:700">' + esc(t.subject) + " · " + esc(t.trap_type) + " " + badge(t.verification_status) + "</summary>" +
      '<p style="margin:8px 0 4px"><b>자주 틀리는 생각</b><br>' + esc(t.common_wrong_belief) + "</p>" +
      '<p style="margin:4px 0"><b>맞는 개념</b><br>' + esc(t.correct_concept) + "</p>" +
      '<p style="margin:4px 0"><b>한 줄 암기</b><br>' + esc(t.one_line_memory_point) + "</p></details>";
  }
  function cheatHTML(c) {
    c = c || {};
    var formulas = texts(c.core_formulas_and_axes).map(function (f) { return "<li>" + esc(f) + "</li>"; }).join("");
    return '<details style="margin:6px 0;padding:8px 10px;border:1px solid rgba(15,23,42,.12);border-radius:10px;background:#fff;color:#0f172a">' +
      '<summary style="cursor:pointer;font-weight:700">' + esc(c.title) + " " + badge(c.verification_status) + "</summary>" +
      '<p style="margin:8px 0 4px">대상: ' + esc(texts(c.target_subjects).join(", ")) + "</p>" +
      (formulas ? '<ul style="margin:4px 0 4px 18px;padding:0">' + formulas + "</ul>" : "") +
      '<p style="margin:4px 0"><b>주의</b> ' + esc(c.cautions) + "</p></details>";
  }
  function mockHTML(m) {
    m = m || {};
    var dist = obj(m.subject_distribution);
    var distText = Object.keys(dist).filter(function (k) { return typeof dist[k] === "string" || (typeof dist[k] === "number" && isFinite(dist[k])); }).map(function (k) { var v = dist[k]; return k + " " + (typeof v === "number" ? Math.max(0, Math.min(9999, Math.floor(v))) : v); }).join(" · ");
    var time = obj(m.time_allocation_strategy);
    return '<details style="margin:6px 0;padding:8px 10px;border:1px solid rgba(15,23,42,.12);border-radius:10px;background:#fff;color:#0f172a">' +
      '<summary style="cursor:pointer;font-weight:700">' + esc(m.title) + "</summary>" +
      '<p style="margin:8px 0 4px">' + esc(m.total_questions_note) + "</p>" +
      '<p style="margin:4px 0">과목 배분: ' + esc(distText) + "<br>난이도: " + esc(m.difficulty_curve) + "</p>" +
      '<p style="margin:4px 0">시간 배분(' + esc(typeof time.total_minutes_practice === "number" && isFinite(time.total_minutes_practice) ? Math.max(0, Math.min(999, Math.floor(time.total_minutes_practice))) : time.total_minutes_practice) + "분 연습용): " + esc(time.plan) + "</p></details>";
  }
  function renderHTML(d) {
    d = d || {};
    var c = counts(d);
    var bySubject = {};
    objs(d.traps_50).forEach(function (t) {
      var k = (t && typeof t.subject === "string" && t.subject) ? t.subject : "기타";
      (bySubject[k] = bySubject[k] || []).push(t);
    });
    var trapGroups = Object.keys(bySubject).map(function (k) {
      return '<details style="margin:6px 0"><summary style="cursor:pointer;font-weight:700;color:#0f172a">' +
        esc(k) + " " + bySubject[k].length + "선</summary>" + bySubject[k].map(trapHTML).join("") + "</details>";
    }).join("");
    return '<div class="sect"><span class="t">2027 실전 함정·치트시트·모의고사</span><span class="grow"></span>' +
      '<span class="n">함정 ' + c.traps + " · 치트시트 " + c.cheats + " · 모의 " + c.mocks + "회</span></div>" +
      '<div style="padding:12px;border-radius:14px;background:#f8fafc;border:1px solid rgba(15,23,42,.1);color:#0f172a">' +
      '<p style="margin:0 0 8px;font-size:.86rem;line-height:1.55">부산교통공사 운전직 범위만 담았어요. ' +
      "2027 개편 세부·법령 개정 조문·교재 목차는 <b>미확인</b>이고, 원문 대조 필요 함정 " + c.needCheck +
      "건은 상태 표시를 그대로 뒀어요.</p>" +
      '<button type="button" id="traps2027CardPlay" style="margin:0 0 8px;min-height:36px;padding:6px 12px;border-radius:8px;border:1px solid rgba(15,23,42,.2);cursor:pointer;font-weight:700">실전 함정 ' + c.traps + "선 카드로 풀기</button>" +
      '<details><summary style="cursor:pointer;font-weight:800">실전 함정 ' + c.traps + "선 보기</summary>" + trapGroups + "</details>" +
      '<details style="margin-top:8px"><summary style="cursor:pointer;font-weight:800">치트시트 SVG 설계 ' + c.cheats + "종 보기</summary>" +
      objs(d.cheatsheet_svgs_10).map(cheatHTML).join("") + "</details>" +
      '<details style="margin-top:8px"><summary style="cursor:pointer;font-weight:800">모의고사 ' + c.mocks + "회분 설계 보기</summary>" +
      objs(d.mock_exams_3).map(mockHTML).join("") + "</details></div>";
  }
  function mount() {
    var host = document.getElementById("homeTraps2027");
    if (!host || (host.dataset && host.dataset.loaded)) return;
    if (host.dataset) host.dataset.loaded = "1";
    var url = api("/static/study_modules/data/study_2027_traps50_cheatsheet.json");
    /* 261220-S2152B: api/fetch 동기 던짐도 아래 catch로 보내 표시를 풀고 안내한다 */
    Promise.resolve().then(function () { return fetch(typeof api === "function" ? api(url) : url); })
      .then(function (r) { if (!r.ok) throw new Error("load " + r.status); return r.json(); })
      .then(function (d) {
        host.innerHTML = renderHTML(d);
        window.__traps2027Counts = counts(d);
        /* 261220-SCARD1: 실전 함정 50선을 1문제씩 카드로 넘겨 풀기 */
        var _cp = document.getElementById("traps2027CardPlay");
        if (_cp) _cp.onclick = function () {
          if (typeof studyCardPlay !== "function") return;
          var list = objs(d.traps_50).map(function (t) {
            return { title: (t.subject || "") + " · " + (t.trap_type || ""),
                     trap_wrong: t.common_wrong_belief, truth_right: t.correct_concept,
                     mnemonic: t.one_line_memory_point, unit: t.verification_status };
          });
          studyCardPlay(list, { label: "2027 실전 함정 " + list.length + "선" });
        };
      })
      .catch(function () {
        /* 261220-1517: 한 번 실패해도 다시 열 수 있게 표시를 푼다 */
        if (host.dataset) delete host.dataset.loaded;
        host.innerHTML = '<div class="sect"><span class="t">2027 실전 함정·치트시트·모의고사</span></div>' +
          '<p style="color:#0f172a">자료를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.</p>';
      });
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { esc: esc, counts: counts, renderHTML: renderHTML };
    return;
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();
