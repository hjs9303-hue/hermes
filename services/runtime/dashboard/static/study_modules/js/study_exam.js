/* study_exam.js — 실전 CBT 진행: 시험지 만들기·타이머·OMR·제출·결과
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
function exmBuild(modeKey) {
  var m = EXM_MODES[modeKey] || EXM_MODES.real;
  var jobs = EXM_AREAS.map(function (a) {
    return getJSON(api("/api/study/ncs-modules?area=" + a.k + "&kind=problems"), { timeout: 15000 })
      .then(function (d) {
        var good = ((d && d.problems) || []).filter(function (p) { return p && p.q && (p.choices || []).length >= 3 && p.a; });
        return { subj: "ncs", area: a, list: exmShuffle(good).slice(0, m.ncsPer) };
      })
      .catch(function () { return { subj: "ncs", area: a, list: [] }; });
  });
  jobs.push(getJSON(api("/api/study/major-questions"), { timeout: 15000 }).then(function (d) {
    var rounds = ((d && d.rounds) || []).filter(function (r) {
      var rawCount = r && r.count;
      var count = typeof rawCount === "number" ? rawCount
        : (typeof rawCount === "string" && /^\s*\d+\s*$/.test(rawCount) ? Number(rawCount) : NaN);
      return !!(r && r.label) && isFinite(count) && Math.floor(count) === count && count >= m.major;
    });
    var picks = exmShuffle(rounds).slice(0, 4), out = [];
    function take(k) {
      if (k >= picks.length || out.length >= m.major) return Promise.resolve();
      return getJSON(api("/api/study/major-questions?round=" + encodeURIComponent(picks[k].label)), { timeout: 15000 })
        .then(function (dd) {
          var qs = ((dd && dd.items) || []).filter(function (q) { return q && q.q && (q.choices || []).length >= 3 && q.a; });
          out = out.concat(qs);
          return take(k + 1);
        }).catch(function () { return take(k + 1); });
    }
    return take(0).then(function () { return { subj: "major", area: null, list: exmShuffle(out).slice(0, m.major) }; });
  }).catch(function () { return { subj: "major", area: null, list: [] }; }));
  jobs.push(Promise.resolve({ subj: "law", area: null, list: exmShuffle(EXM_LAW_BANK).slice(0, m.law) }));
  return Promise.all(jobs).then(function (groups) {
    var items = [];
    groups.forEach(function (g) {
      g.list.forEach(function (q, k) {
        if (g.subj === "ncs") {
          items.push({ id: String(q.id || ("ncs-" + g.area.k + "-" + k)), subj: "ncs",
            areaKey: g.area.k, areaLabel: g.area.label,
            section: String(q.section || q.title || "").replace(/\s*[—–-]\s*\d+\s*문항\s*$/, ""), q: q.q, choices: q.choices || [], a: q.a,
            why: q.explain || "", src: "NCS " + g.area.label });
        } else if (g.subj === "major") {
          items.push({ id: String(q.id || ("major-" + k)), subj: "major", areaKey: "", areaLabel: q.book || "",
            section: q.unit || "", q: q.q, choices: q.choices || [], a: q.a,
            why: q.explain || "", src: q.source || ("전공 " + (q.book || "")) });
        } else {
          items.push({ id: String(q.id || ("law-" + k)), subj: "law", areaKey: "", areaLabel: q.unit || "",
            section: q.unit || "", q: q.q, choices: q.choices || [], a: q.a,
            why: q.why || "", src: q.src || "" });
        }
      });
    });
    if (items.length < 20) throw new Error("문항을 충분히 모으지 못했어요");
    return { mode: m.key, label: m.label, minutes: m.minutes, madeAt: Date.now(), items: items, answers: {}, flags: {}, timing: {}, timingAt: 0, timingCurId: "" };
  });
}

/* ---------- 시작 · 이어서 ---------- */
function exmStart(modeKey) {
  if (EXM.busy) return;
  if (typeof modeKey !== "string" || !Object.prototype.hasOwnProperty.call(EXM_MODES, modeKey)) return; /* 261221-2000E 정해진 방식 아니면 실전 100문항 시작 방지 */
  var m = EXM_MODES[modeKey];
  EXM.busy = true;
  toast("시험지를 만드는 중이에요");
  exmBuild(m.key).then(function (paper) {
    EXM.busy = false;
    EXM.paper = paper; EXM.i = 0; EXM.result = null; EXM.omr = false;
    EXM.paper.deadline = Date.now() + paper.minutes * 60000;
    exmSave();
    exmOpen();
  }).catch(function (err) {
    EXM.busy = false;
    toast((err && err.message) || "시험지를 만들지 못했어요");
  });
}

/* 261220-1903A: 저장 시험지 모양이 깨져도 이어풀기·채점이 죽지 않게 */
function _exmObj(x) { return (x && typeof x === "object" && !Array.isArray(x)) ? x : {}; }
function _exmArr(x) { return Array.isArray(x) ? x : []; }
function _exmPaperFix() {
  var p = EXM.paper;
  if (!p || typeof p !== "object" || Array.isArray(p)) { EXM.paper = null; return null; }
  p.items = _exmArr(p.items).filter(function (it) { return it && typeof it === "object" && !Array.isArray(it); });
  p.items.forEach(function (it, k) {
    if (it.id === undefined || it.id === null || it.id === "") it.id = "q-" + k;
    if (["ncs", "major", "law"].indexOf(it.subj) < 0) it.subj = "major";
    it.choices = _exmArr(it.choices);
  });
  p.answers = _exmObj(p.answers); p.flags = _exmObj(p.flags); p.timing = _exmObj(p.timing);
  var _exmI = (typeof EXM.i === "number") ? EXM.i : (typeof EXM.i === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(EXM.i.trim()) ? Number(EXM.i.trim()) : NaN); /* 261221-S1193A: 참값·배열·16진수 문자열은 이어풀기 위치로 보지 않는다 */
  if (!isFinite(_exmI) || _exmI < 0) _exmI = 0;
  EXM.i = Math.min(Math.floor(_exmI), Math.max(0, p.items.length - 1));
  return p;
}
function exmResume() {
  var d = exmSaved();
  if (!d) { toast("이어서 풀 시험지가 없어요"); renderExam(); return; }
  EXM.paper = d.paper; EXM.i = d.i || 0; EXM.result = null; EXM.omr = false;
  if (!_exmPaperFix() || !EXM.paper.items.length) { EXM.paper = null; toast("이어서 풀 시험지가 없어요"); renderExam(); return; }
  EXM.paper.deadline = d.deadline;
  EXM.paper.timingAt = Date.now(); /* STUDY-CBT1: 닫아 둔 시간은 체류시간에 넣지 않음 */
  exmOpen();
}
function exmOpen() {
  $("exmTimer").hidden = false;
  layer($("exam"), true);
  exmRenderQ();
  exmStartTick();
}
function exmSave() {
  if (!EXM.paper || EXM.result) return;
  storeJSON(EXM_KEY, { paper: EXM.paper, deadline: EXM.paper.deadline, i: EXM.i, ts: Date.now() });
}
function exmStartTick() {
  if (EXM.tick) { clearInterval(EXM.tick); EXM.tick = null; }
  exmPaintTimer();
  EXM.tick = setInterval(function () {
    if (!EXM.paper || EXM.result) { clearInterval(EXM.tick); EXM.tick = null; return; }
    exmPaintTimer();
    if (EXM.paper.deadline - Date.now() <= 0) {
      clearInterval(EXM.tick); EXM.tick = null;
      toast("시간이 끝났어요. 자동으로 채점할게요.");
      exmSubmit(true);
    }
  }, 1000);
}
function exmPaintTimer() {
  var el = $("exmTimer");
  if (!el || !EXM.paper) return;
  var left = EXM.paper.deadline - Date.now();
  el.textContent = exmClock(left);
  el.classList.toggle("low", left <= 300000);
}


/* 261221-STUDY-CBT1: 문항별 체류시간·과목별 시간배분 1장 리포트.
   STUDY_CBT_TIMING_V1=0 또는 STUDY_LOOP_V1=0 이면 기록·카드 모두 즉시 OFF.
   오래 고민한 단원은 틀린 문항 기준으로만 집계한다(정답 문항 감점 금지). */
function _exmTimingOff() {
  try { if (window.STUDY_CBT_TIMING_V1 === 0 || window.STUDY_CBT_TIMING_V1 === "0" ||
            window.STUDY_LOOP_V1 === 0 || window.STUDY_LOOP_V1 === "0") return true; } catch (e) {}
  try { return localStorage.getItem("STUDY_CBT_TIMING_V1") === "0" ||
               localStorage.getItem("STUDY_LOOP_V1") === "0"; } catch (e) { return false; }
}
function _exmTimingMs(x) { var n = _exmMs(x); return (isFinite(n) && n > 0) ? Math.min(n, 100 * 60000) : 0; }
function _exmTimingTouch(p) {
  if (!p || EXM.result || _exmTimingOff()) return;
  p.timing = _exmObj(p.timing);
  var now = Date.now(), prev = _exmMs(p.timingAt), curId = String(p.timingCurId || "");
  if (curId && isFinite(prev) && now > prev)
    p.timing[curId] = _exmTimingMs(p.timing[curId]) + Math.min(now - prev, 100 * 60000);
  var cur = p.items && p.items[EXM.i];
  p.timingCurId = cur ? String(cur.id) : "";
  p.timingAt = now;
}
function _exmTimingFmt(ms) {
  var s = Math.round(_exmTimingMs(ms) / 1000);
  if (s < 60) return s + "초";
  return Math.floor(s / 60) + "분 " + exmPad(s % 60) + "초";
}
function _exmTimingReport(p) {
  if (!p || _exmTimingOff()) return "";
  var timing = _exmObj(p.timing), bySubj = {}, timed = [], slowSec = {}, total = 0;
  (p.items || []).forEach(function (it, idx) {
    var ms = _exmTimingMs(timing[it.id]);
    if (!ms) return;
    total += ms;
    var b = bySubj[it.subj] || (bySubj[it.subj] = { ms: 0, n: 0 });
    b.ms += ms; b.n += 1;
    timed.push({ idx: idx, it: it, ms: ms });
    if (!it.ok) {
      var sec = String(it.section || it.areaLabel || "일반").trim() || "일반";
      var k = it.subj + "::" + sec;
      var x = slowSec[k] || (slowSec[k] = { subj: it.subj, sec: sec, ms: 0, n: 0 });
      x.ms += ms; x.n += 1;
    }
  });
  if (!total) return '<div class="exm-card"><h3>시간 배분 리포트</h3><p>이번 시험은 문항별 체류시간 기록이 없어요. 다음 모의고사부터 자동으로 쌓입니다.</p></div>';
  var subjRows = ["ncs", "major", "law"].filter(function (k) { return bySubj[k]; }).map(function (k) {
    var b = bySubj[k];
    return "<tr><td>" + esc(EXM_SUBJ[k]) + '</td><td class="n">' + _exmTimingFmt(b.ms) + '</td><td class="n">' +
      _exmTimingFmt(b.ms / Math.max(1, b.n)) + '</td><td class="n">' + Math.round(b.ms / total * 100) + "%</td></tr>";
  }).join("");
  var fast = timed.filter(function (x) { return x.it.picked; })
    .sort(function (a, b) { return a.ms - b.ms; }).slice(0, 3);
  var fastHtml = fast.length ? fast.map(function (x) {
    return "<tr><td>" + (x.idx + 1) + "번 · " + esc(EXM_SUBJ[x.it.subj]) + (x.it.ok ? " · 정답" : " · 오답") +
      '</td><td class="n">' + _exmTimingFmt(x.ms) + "</td></tr>";
  }).join("") : '<tr><td>답한 문항 기록 없음</td><td class="n">-</td></tr>';
  var slow = Object.keys(slowSec).map(function (k) { return slowSec[k]; })
    .sort(function (a, b) { return b.ms - a.ms; }).slice(0, 3);
  var slowHtml = slow.length ? slow.map(function (x) {
    return "<tr><td>" + esc(EXM_SUBJ[x.subj] + " · " + x.sec) + " (틀린 " + x.n + '문항)</td><td class="n">' +
      _exmTimingFmt(x.ms) + "</td></tr>";
  }).join("") : '<tr><td>틀린 문항 중 오래 고민한 단원 없음</td><td class="n">-</td></tr>';
  return '<div class="exm-card"><h3>시간 배분 리포트 · 총 ' + _exmTimingFmt(total) + "</h3>" +
    '<table class="exm-tbl"><tr><th>과목별 소요시간</th><th style="text-align:right">소요</th><th style="text-align:right">문항당</th><th style="text-align:right">비중</th></tr>' + subjRows + "</table>" +
    '<table class="exm-tbl"><tr><th>빠르게 푼 문항</th><th style="text-align:right">소요</th></tr>' + fastHtml + "</table>" +
    '<table class="exm-tbl"><tr><th>오래 고민한 단원 (틀린 문항 기준)</th><th style="text-align:right">소요</th></tr>' + slowHtml + "</table></div>";
}

/* ---------- 문제 화면 ---------- */
function exmSplitQ(text) {
  var s = String(text || "").trim();
  if (s.length < 170) return { stem: s, passage: "" };
  var head = s.slice(0, 130), qi = head.indexOf("?");
  if (qi > 10) return { stem: s.slice(0, qi + 1).trim(), passage: s.slice(qi + 1).trim() };
  var fs = s.slice(0, 170), dot = fs.search(/[.!]\s/);
  if (dot > 15) {
    var first = s.slice(0, dot + 1);
    if (/고르|읽고|보기|다음 글|다음 자료|설명으로/.test(first)) {
      return { stem: first.trim(), passage: s.slice(dot + 1).trim() };
    }
  }
  var tail = s.slice(-150);
  var mo = tail.match(/([^.\n]{10,130}(?:고르세요|고르시오|고르십니까|것은\?|것인가\?|무엇인가\?|옳지\s*않은\s*것|적절한\s*것|아닌\s*것))\s*\.?\s*$/);
  if (mo) {
    var idx = s.lastIndexOf(mo[1]);
    if (idx > 40) return { stem: s.slice(idx).trim(), passage: s.slice(0, idx).trim() };
  }
  if (s.length > 300) return { stem: "", passage: s };
  return { stem: s, passage: "" };
}
function exmRenderQ() {
  var p = _exmPaperFix();
  if (!p) return;
  _exmTimingTouch(p); /* STUDY-CBT1: 이전 문항 체류시간 확정 후 현재 문항으로 전환 */
  if (exmOmrOpen()) exmOmrPaint();
  var q = p.items[EXM.i];
  if (!q) return;
  var answered = 0;
  p.items.forEach(function (it) { if (p.answers[it.id]) answered++; });
  if ($("exmProg")) $("exmProg").style.width = Math.round(answered / p.items.length * 100) + "%";
  if (!$("exmLb") || !$("exmBody") || !$("exmBottom")) return;
  $("exmLb").textContent = EXM_SUBJ[q.subj] + " · " + (EXM.i + 1) + "/" + p.items.length;
  var chips = '<span class="qtype">' + (q.subj === "ncs" ? "NCS " + esc(q.areaLabel) : esc(EXM_SUBJ[q.subj])) + "</span>";
  if (q.section) chips += '<span class="pill">' + esc(cutEnd(String(q.section).replace(/\s*[—–-]\s*\d+\s*문항\s*$/, ""), 26)) + "</span>";
  if (p.flags[q.id]) chips += '<span class="pill hl">표시함</span>';
  var sel = p.answers[q.id] || null;
  var choices = (q.choices || []).map(function (c, idx) {
    var mk = (String(c).match(/^([①②③④⑤⑥])/) || [])[1] || String.fromCharCode(0x2460 + idx);
    var tx = String(c).replace(/^[①②③④⑤⑥]\s*/, "");
    return '<button class="choice' + (String(sel) === mk ? " sel" : "") + '" data-act="exm-pick" data-v="' + mk + '">' +
      '<span class="mk">' + mk + "</span><span>" + esc(tx) + "</span></button>";
  }).join("");
  var split = exmSplitQ(q.q);
  $("exmBody").innerHTML = '<div class="qk">' + chips + "</div>" +
    (split.stem ? '<div class="stem">' + esc(split.stem) + "</div>" : "") +
    (split.passage ? '<div class="passage"><div class="md">' + mdRender(split.passage) + "</div></div>" : "") +
    '<div class="choices" id="exmChoiceBox">' + choices + "</div>" +
    '<div class="exm-note" id="exmPickNote">' + (sel ? "고른 답 " + esc(sel) + " · 바꾸려면 다시 누르세요." : "답을 고르고 다음으로 넘어가세요. 표시해 두고 나중에 OMR에서 바로 돌아올 수 있어요.") + "</div>";
  $("exmBottom").innerHTML =
    '<button class="btn soft" data-act="exm-prev"' + (EXM.i === 0 ? " disabled" : "") + ">이전</button>" +
    '<button class="btn soft" data-act="exm-flag">' + (p.flags[q.id] ? "표시 해제" : "표시") + "</button>" +
    (EXM.i + 1 >= p.items.length
      ? '<button class="btn primary" data-act="exm-submit">제출하고 채점</button>'
      : '<button class="btn primary" data-act="exm-next">다음</button>');
  var sc = document.querySelector("#exam .run-scroll");
  if (sc) sc.scrollTop = 0;
  exmSave();
}
function exmPick(v) {
  if (typeof v !== "string" || !/^[①②③④⑤⑥]$/.test(v)) return; /* 261221-2030C 정해진 보기표시 아니면 답 엉뚱하게 저장 방지 */
  var p = _exmPaperFix(); if (!p || EXM.result) return;
  var q = p.items[EXM.i]; if (!q) return;
  p.answers[q.id] = String(v);
  _exmTimingTouch(p); /* STUDY-CBT1: 답 고른 시점까지 체류시간 확정·저장 */
  Array.prototype.forEach.call(document.querySelectorAll("#exmChoiceBox .choice"), function (b) {
    b.classList.toggle("sel", String(b.dataset.v) === String(v));
  });
  var note = $("exmPickNote");
  if (note) note.textContent = "고른 답 " + v + " · 바꾸려면 다시 누르세요.";
  exmSave();
  if (exmOmrOpen()) exmOmrPaint();
  var answered = 0;
  p.items.forEach(function (it) { if (p.answers[it.id]) answered++; });
  $("exmProg").style.width = Math.round(answered / p.items.length * 100) + "%";
}
function exmToggleFlag() {
  var p = _exmPaperFix(); if (!p || EXM.result) return;
  var q = p.items[EXM.i]; if (!q) return;
  if (p.flags[q.id]) delete p.flags[q.id]; else p.flags[q.id] = 1;
  exmRenderQ();
}
function exmStep(d) {
  var p = _exmPaperFix(); if (!p || EXM.result) return;
  var n = EXM.i + d;
  if (n < 0) return;
  if (n >= p.items.length) { exmSubmit(); return; }
  EXM.i = n;
  exmRenderQ();
}
function exmGoto(i) {
  if (!_exmPaperFix() || typeof i !== "number" || !isFinite(i) || Math.floor(i) !== i || i < 0 || i >= EXM.paper.items.length) return;
  EXM.i = i;
  exmOmrHide();
  exmRenderQ();
}
function exmOmrOpen() { return $("exmOmr") && $("exmOmr").classList.contains("on"); }
function exmOmrHide() { if ($("exmOmr")) $("exmOmr").classList.remove("on"); EXM.omr = false; }
function exmToggleOmr() {
  if (!EXM.paper || EXM.result) return;
  if (exmOmrOpen()) { exmOmrHide(); _exmTimingTouch(EXM.paper); return; }
  _exmTimingTouch(EXM.paper); EXM.paper.timingCurId = ""; /* STUDY-CBT1: OMR 보는 시간은 문항 체류에서 제외 */
  $("exmOmr").classList.add("on"); EXM.omr = true;
  exmOmrPaint();
}
function exmOmrPaint() {
  var p = _exmPaperFix(); if (!p || !$("exmOmrBody")) return;
  var html = "", lastSubj = null, start = 1;
  var groups = [];
  p.items.forEach(function (it, idx) {
    var g = groups[groups.length - 1];
    if (!g || g.subj !== it.subj) { g = { subj: it.subj, items: [] }; groups.push(g); }
    g.items.push({ it: it, idx: idx });
  });
  groups.forEach(function (g) {
    var from = g.items[0].idx + 1, to = g.items[g.items.length - 1].idx + 1;
    html += '<div class="og">' + esc(EXM_SUBJ[g.subj]) + " · " + (to - from + 1) + "문항 (" + from + "~" + to + ")</div><div class=\"exm-grid\">";
    html += g.items.map(function (x) {
      var cls = "exm-num";
      if (p.answers[x.it.id]) cls += " done";
      if (x.idx === EXM.i) cls += " cur";
      if (p.flags[x.it.id]) cls += " flag";
      return '<button class="' + cls + '" data-act="exm-goto" data-i="' + x.idx + '">' + (x.idx + 1) + "</button>";
    }).join("");
    html += "</div>";
  });
  var answered = 0;
  p.items.forEach(function (it) { if (p.answers[it.id]) answered++; });
  html += '<div class="exm-legend"><span><i style="background:#FBEFE9"></i>답함</span><span><i style="background:var(--soft)"></i>안 함</span><span><i style="background:var(--err)"></i>표시</span></div>' +
    '<div style="display:flex;gap:8px;margin-top:14px"><button class="btn soft" style="flex:1" data-act="exm-omr">닫기</button>' +
    '<button class="btn primary" style="flex:1.4" data-act="exm-submit">제출 (' + answered + "/" + p.items.length + ")</button></div>";
  $("exmOmrBody").innerHTML = html;
}

/* ---------- 채점 ---------- */
function exmSubmit(force) {
  var p = _exmPaperFix();
  if (!p || EXM.result) return;
  var un = 0;
  p.items.forEach(function (it) { if (!p.answers[it.id]) un++; });
  if (!force && un > 0 && !window.confirm("아직 " + un + "문항이 비어 있어요. 그대로 제출하고 채점할까요?")) return;
  _exmTimingTouch(p); p.timingCurId = ""; /* STUDY-CBT1: 제출 시점까지 마지막 문항 확정 */
  if (EXM.tick) { clearInterval(EXM.tick); EXM.tick = null; }
  exmOmrHide();
  var subs = { ncs: { r: 0, t: 0 }, major: { r: 0, t: 0 }, law: { r: 0, t: 0 } };
  var areas = {};
  var wrong = [];
  p.items.forEach(function (it) {
    var s = subs[it.subj]; s.t += 1;
    var picked = p.answers[it.id] || "";
    var ok = picked && String(picked) === String(it.a);
    it.picked = picked; it.ok = !!ok;
    if (ok) s.r += 1; else wrong.push(it);
    if (it.subj === "ncs") {
      var a = areas[it.areaKey] || (areas[it.areaKey] = { label: it.areaLabel, r: 0, t: 0 });
      a.t += 1; if (ok) a.r += 1;
    }
  });
  var total = p.items.length, right = total - wrong.length;
  var pct = total ? Math.round(right / total * 100) : 0;
  var rows = ["ncs", "major", "law"].map(function (k) {
    var s = subs[k], rate = s.t ? Math.round(s.r / s.t * 100) : 0;
    return { k: k, label: EXM_SUBJ[k], right: s.r, total: s.t, pct: rate, ok: rate >= 40 };
  });
  var failSub = rows.filter(function (r) { return !r.ok; });
  var pass = !failSub.length && pct >= 60;
  var timingMs = 0; p.items.forEach(function (it) { timingMs += _exmTimingMs(_exmObj(p.timing)[it.id]); });
  var res = { ts: Date.now(), timingMs: timingMs, mode: p.mode, label: p.label, minutes: p.minutes,
    total: total, right: right, pct: pct, pass: pass, rows: rows, wrong: wrong.length,
    unanswered: un, areas: Object.keys(areas).map(function (k) { return { k: k, label: areas[k].label, right: areas[k].r, total: areas[k].t }; }) };
  EXM.result = res;
  var hist = _exmArr(storeJSON(EXM_HKEY));
  hist.unshift({ ts: res.ts, timingMs: timingMs, mode: res.mode, label: res.label, total: total, right: right, pct: pct, pass: pass,
    rows: rows.map(function (r) { return { k: r.k, label: r.label, right: r.right, total: r.total, pct: r.pct, ok: r.ok }; }) });
  storeJSON(EXM_HKEY, hist.slice(0, 10));
  store(EXM_KEY, "");
  /* AA030: 모의고사 오답도 자동 저장하지 않는다. 결과 화면에서 지정한 것만 저장한다. */
  exmSendAttempts(p.items.filter(function (it) { return it.picked; }));
  exmRenderResult();
}
function exmSendWrong(list) {
  list = _exmArr(list).filter(function (it) { return it && typeof it === "object"; });
  if (!list.length) return;
  var pend = _exmArr(storeJSON(EXM_PKEY));
  list.forEach(function (it) {
    var body = { action: "add", item: {
      id: it.id, subject: exmSubjCode(it.subj), source: "모의고사" + (it.section ? " · " + it.section : ""),
      qno: null, section: it.section || "", q: it.q, a: it.a, choices: it.choices || [], picked: it.picked, why: it.why || "" } };
    fetch(api("/api/study/wrong-notes"), { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { if (!r.ok) throw new Error("fail"); S.wrong = null; })
      .catch(function () { pend.push(body); storeJSON(EXM_PKEY, pend.slice(-120)); });
  });
}
function exmSendAttempts(list) {
  list = _exmArr(list).filter(function (it) { return it && typeof it === "object"; });
  if (!list.length) return;
  var i = 0;
  function next() {
    if (i >= list.length) return;
    var it = list[i++];
    fetch(api("/api/study/attempt"), { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject: exmSubjCode(it.subj), unitId: "", section: it.section || "모의고사", ok: !!it.ok, qid: it.id || "" }) })
      .catch(function () {}).then(next);
  }
  next();
}
function exmFlushPending() {
  var pend = storeJSON(EXM_PKEY) || [];
  if (!pend.length) return;
  var keep = [];
  pend.forEach(function (body) {
    fetch(api("/api/study/wrong-notes"), { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { if (!r.ok) throw new Error("fail"); S.wrong = null; })
      .catch(function () { keep.push(body); });
  });
  storeJSON(EXM_PKEY, keep);
}
function exmRenderResult() {
  var r = EXM.result, p = EXM.paper;
  if (!r || !p) return;
  $("exmTimer").hidden = true;
  $("exmLb").textContent = "채점 결과";
  $("exmProg").style.width = "100%";
  var rowsHtml = r.rows.map(function (x) {
    return '<div class="exm-srow"><div class="nm">' + esc(x.label) + "<span>40% 과락 기준</span></div>" +
      '<div class="sc">' + x.right + "/" + x.total + " · " + x.pct + "%</div>" +
      '<span class="exm-badge ' + (x.ok ? "ok" : "no") + '">' + (x.ok ? "통과" : "과락") + "</span></div>";
  }).join("");
  var areaHtml = r.areas.length ? '<div class="exm-card"><h3>NCS 영역별</h3><table class="exm-tbl"><tr><th>영역</th><th style="text-align:right">맞은 수</th><th style="text-align:right">정답률</th></tr>' +
    r.areas.map(function (a) {
      return "<tr><td>" + esc(a.label) + '</td><td class="n">' + a.right + "/" + a.total + '</td><td class="n">' + Math.round(a.right / a.total * 100) + "%</td></tr>";
    }).join("") + "</table></div>" : "";
  var secMap = {};
  p.items.forEach(function (it) {
    var sName = EXM_SUBJ[it.subj] || it.subj || "기타";
    var sec = String(it.section || "일반").trim() || "일반";
    var k = sName + "::" + sec;
    if (!secMap[k]) secMap[k] = { subj: sName, sec: sec, total: 0, right: 0 };
    secMap[k].total += 1;
    if (it.ok) secMap[k].right += 1;
  });
  var weakSecs = Object.keys(secMap).map(function (k) {
    var x = secMap[k];
    x.wrong = x.total - x.right;
    x.wrongPct = Math.round(x.wrong / x.total * 100);
    return x;
  }).filter(function (x) { return x.wrong > 0; })
    .sort(function (a, b) { return (b.wrongPct - a.wrongPct) || (b.wrong - a.wrong); })
    .slice(0, 5);
  var weakSecHtml = weakSecs.length ? '<div class="exm-card"><h3>취약단원 리포트</h3><table class="exm-tbl"><tr><th>과목 · 단원</th><th style="text-align:right">오답</th><th style="text-align:right">오답률</th></tr>' +
    weakSecs.map(function (w) {
      return '<tr><td>' + esc(w.subj + " · " + w.sec) + '</td><td class="n">' + w.wrong + '/' + w.total + '</td><td class="n" style="color:var(--err)">' + w.wrongPct + '%</td></tr>';
    }).join("") + '</table></div>' : "";
  var wrongHtml = "";
  if (r.wrong) {
    var list = p.items.filter(function (it) { return !it.ok; });
    wrongHtml = '<div class="sect"><span class="t">틀린 문항 · 안 푼 문항</span><span class="n">' + list.length + "개</span></div>" +
      list.map(function (it, k) {
        var picked = it.picked ? "내 답 " + it.picked : "안 풀었어요";
        return '<details class="exm-wrong"><summary>' + (k + 1) + ". " + esc(cutEnd(String(it.q).replace(/\s+/g, " "), 80)) + " · " + esc(picked) + "</summary>" +
          '<div class="wb"><div class="row"><span class="lbl">정답</span><span>' + esc(it.a) + "</span></div>" +
          '<div class="row"><span class="lbl">내 답</span><span>' + esc(it.picked || "없음") + "</span></div>" +
          ((it.choices || []).length ? '<div class="row"><span class="lbl">보기</span><span>' + (it.choices || []).map(function (c) { return esc(String(c)); }).join("<br>") + "</span></div>" : "") +
          (it.why ? '<div style="margin-top:8px">' + mdRender(it.why) + "</div>" : "") +
          (it.src ? '<div class="srcline">' + esc(it.src) + "</div>" : "") + '<div style="margin-top:8px"><button class="btn sm primary" data-act="exm-wrong-save" data-id="' + esc(it.id) + '">오답노트에 지정 저장</button></div></div></details>';
      }).join("");
  }
  $("exmBody").innerHTML =
    '<div class="exm-verdict"><div class="big ' + (r.pass ? "pass" : "fail") + '">' + (r.pass ? "합격권" : "조금 더") + "</div>" +
    '<div class="sc">' + r.right + " / " + r.total + " · " + r.pct + "%</div>" +
    '<div class="sub">' + (r.pass ? "과목 40%와 총점 60%를 모두 넘었어요." : (r.rows.filter(function (x) { return !x.ok; }).length ? "40%에 못 미친 과목이 있어요." : "총점 60%에 조금 못 미쳤어요.")) +
    " · 걸린 시간 " + Math.max(1, Math.round((Date.now() - (p.madeAt || Date.now())) / 60000)) + "분</div></div>" +
    '<div class="exm-card"><h3>과목별</h3>' + rowsHtml + "</div>" + _exmTimingReport(p) + areaHtml + weakSecHtml +
    '<p class="exm-note">틀린 문항은 자동으로 저장되지 않습니다. 아래에서 지정 저장한 것만 오답노트에 들어갑니다.</p>' +
    wrongHtml;
  $("exmBottom").innerHTML = '<button class="btn soft" data-act="exm-wrong">오답노트</button>' +
    '<button class="btn soft" data-act="exm-again">다시 풀기</button>' +
    '<button class="btn primary" data-act="exm-close">닫기</button>';
  var sc = document.querySelector("#exam .run-scroll");
  if (sc) sc.scrollTop = 0;
}

/* ---------- 닫기 · 소개 화면 ---------- */
function exmClose() {
  if (EXM.tick) { clearInterval(EXM.tick); EXM.tick = null; }
  exmOmrHide();
  layer($("exam"), false);
  EXM.paper = null; EXM.result = null; EXM.i = 0;
  renderExam();
}
function exmQuit() {
  if (EXM.result) { exmClose(); return; }
  if (!window.confirm("시험을 그만둘까요? 지금까지 고른 답은 사라져요.")) return;
  if (EXM.tick) { clearInterval(EXM.tick); EXM.tick = null; }
  store(EXM_KEY, "");
  exmClose();
}
function exmAgain() {
  var mode = EXM.result ? EXM.result.mode : (EXM.paper && EXM.paper.mode) || "real";
  exmClose();
  exmStart(mode);
}
function exmGoWrong() { exmClose(); setView("wrong"); }

function renderExam() {
  var host = $("exmIntro");
  if (!host) return;
  exmFlushPending();
  var saved = exmSaved();
  /* 261220-S2124E: 지난 기록 모양이 깨져도 모의고사 첫 화면이 죽지 않게 거른다 */
  var hist = _exmArr(storeJSON(EXM_HKEY)).filter(function (h) { return !!h && typeof h === "object" && !Array.isArray(h); });
  function dt(t) {
    var d = new Date(t);
    if (isNaN(d.getTime())) return "";
    return exmPad(d.getMonth() + 1) + "-" + exmPad(d.getDate()) + " " + exmPad(d.getHours()) + ":" + exmPad(d.getMinutes());
  }
  function _histNum(x) { /* 261221-S1177A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */ var n = (typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN); return isFinite(n) && n > 0 ? Math.min(100000, Math.floor(n)) : 0; }
  var resumeHtml = saved ? '<button class="exm-mode strong" data-act="exm-resume"><div class="t">이어서 풀기 <span class="exm-badge ok">남은 ' + exmClock(saved.deadline - Date.now()) + "</span></div>" +
    '<div class="d">' + esc(saved.paper.label) + " · 답한 문항 " + Object.keys(saved.paper.answers || {}).length + "/" + saved.paper.items.length + " · 그만두면 답이 사라져요.</div></button>" : "";
  var histHtml = hist.length ? '<div class="exm-card"><h3>지난 기록</h3>' + hist.slice(0, 5).map(function (h) {
    return '<div class="exm-hist"><span class="d">' + dt(h.ts) + '</span><span class="m">' + esc(h.label) + '</span>' +
      '<span class="p" style="color:' + (h.pass ? "var(--ok)" : "var(--err)") + '">' + _histNum(h.right) + "/" + _histNum(h.total) + " · " + Math.min(100, _histNum(h.pct)) + "%</span></div>";
  }).join("") + "</div>" : "";
  host.innerHTML =
    '<div class="hi"><div class="kicker">실전 대비</div><h1 class="h1">모의고사</h1>' +
    '<p class="lead">실제 필기와 같은 시간·과목 구성으로 풀고, 제출하면 과목별 점수와 과락 여부까지 바로 나옵니다.</p></div>' +
    '<div class="exm-card"><h3>실제 시험 구성</h3><table class="exm-tbl"><tr><th>과목</th><th style="text-align:right">문항</th><th style="text-align:right">배점</th></tr>' +
    '<tr><td>NCS (5영역 · 영역별 10)</td><td class="n">50</td><td class="n">50점</td></tr>' +
    '<tr><td>전공 (기계일반)</td><td class="n">40</td><td class="n">40점</td></tr>' +
    '<tr><td>철도관계법령</td><td class="n">10</td><td class="n">10점</td></tr>' +
    '<tr><td><b>합계</b></td><td class="n"><b>100</b></td><td class="n"><b>100점 · 100분</b></td></tr></table>' +
    '<p>합격 기준은 매 과목 40% 이상, 가산점 포함 총점 60% 이상이에요. 법령 10문항은 5분 안에 끊는 게 실제 시험 요령입니다.</p></div>' +
    '<div class="exm-modes">' +
    '<button class="exm-mode strong" data-act="exm-start" data-mode="real"><div class="t">실전 모의고사 <span class="exm-dim">100문항 · 100분</span></div>' +
    '<div class="d">NCS 50 + 전공 40 + 법령 10. 실제 시험과 같은 구성으로 한 번에 풀어 봅니다.</div><span class="go">시작하기 →</span></button>' +
    '<button class="exm-mode" data-act="exm-start" data-mode="short"><div class="t">단축 모의고사 <span class="exm-dim">60문항 · 60분</span></div>' +
    '<div class="d">NCS 30 + 전공 20 + 법령 10. 시간이 없을 때 감각만 확인하는 코스예요.</div><span class="go">시작하기 →</span></button>' +
    resumeHtml + "</div>" + histHtml +
    '<p class="exm-note">문항은 지금까지 모은 NCS 376문항·전공 610제·법령 확인문제 40문항에서 뽑아 매번 새로 만듭니다. 제출하면 틀린 문항이 오답노트로 자동으로 들어가요.</p>';
}

function exmAct(act, el) {
  switch (act) {
    case "exm-start": exmStart(el.dataset.mode); break;
    case "exm-resume": exmResume(); break;
    case "exm-pick": exmPick(el.dataset.v); break;
    case "exm-next": exmStep(1); break;
    case "exm-prev": exmStep(-1); break;
    case "exm-flag": exmToggleFlag(); break;
    case "exm-omr": exmToggleOmr(); break;
    case "exm-goto": exmGoto((typeof el.dataset.i === "string" && /^\d+$/.test(el.dataset.i.trim())) ? Number(el.dataset.i.trim()) : NaN); break; /* 261221-1847A 문항 이동값 지수·16진·글자 섞인 표기 방지 */
    case "exm-submit": exmSubmit(false); break;
    case "exm-close": exmClose(); break;
    case "exm-quit": exmQuit(); break;
    case "exm-again": exmAgain(); break;
    case "exm-wrong": exmGoWrong(); break;
    case "exm-wrong-save": { var _it = ((EXM.paper && EXM.paper.items) || []).filter(function (x) { return String(x.id) === String(el.dataset.id); })[0]; if (_it) { exmSendWrong([_it]); if (typeof toast === "function") toast("오답노트에 저장했습니다"); } break; }
    case "exm-open": setView("exam"); break;
  }
}

/* 관련 개념 · 단원 */
