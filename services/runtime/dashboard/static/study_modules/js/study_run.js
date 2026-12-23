/* study_run.js — 문제 풀이: 문제 세팅·채점·해설·결과·오답 저장
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var R = { q: [], i: 0, right: 0, sel: null, answered: false, defer: false, label: "", subject: "machine", unitId: "", lock: 0, mockMin: 0, mockEnd: 0, mockTimer: null, mockDone: false, combo: 0, bestCombo: 0 };

function _runObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : {}; }
function _runStr(x) { return typeof x === "string" ? x : (typeof x === "number" && isFinite(x) ? String(x) : ""); }
function _runNum(x, cap) { /* 261221-S1207A: 참값·배열·16진수·지수 표기는 풀이 개수로 보지 않는다 */ var n = (typeof x === "number") ? x : (typeof x === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return isFinite(n) && n > 0 ? Math.min(Math.floor(n), cap || 100000) : 0; }
function normalizeQ(x) {
  x = _runObj(x);
  var choices = (Array.isArray(x.choices) ? x.choices : []).filter(function (c) { return typeof c === "string" || (typeof c === "number" && isFinite(c)); }).map(String);
  var ans = _runStr(x.a || x.answer);
  var kind = (x.kind === "mc" || x.kind === "ox") ? x.kind : (choices.length ? "mc" : (ans === "O" || ans === "X" ? "ox" : "mc"));
  if (kind === "mc" && !choices.length && (ans === "O" || ans === "X")) kind = "ox";
  return {
    id: _runStr(x.id) || ("q" + Math.random().toString(36).slice(2, 8)),
    q: _runStr(x.q), choices: choices, a: ans,
    why: _runStr(x.explain || x.why), source: _runStr(x.source || x.file),
    section: _runStr(x.section || x.unit), subject: _runStr(x.subject) || (typeof S !== "undefined" && S ? _runStr(S.subject) : "") || "machine", kind: kind,
    src: _runStr(x.src), law_updated: (typeof x.law_updated === "string" ? x.law_updated : (x.law_updated ? "1" : "")),
    no: _runNum(x.no || x.n, 100000) || null,
    area_total: _runNum(x.area_total, 100000),
    source_note_id: _runStr(x.source_note_id),
    section_id: _runStr(x.section_id),
    para_id: _runStr(x.para_id)
  };
}
var RESUME_QUIZ_KEY = "study.resume_quiz_v1";
function saveQuizProgress() {
  try {
    if (!R.q || !R.q.length || R.i >= R.q.length) { localStorage.removeItem(RESUME_QUIZ_KEY); return; }
    localStorage.setItem(RESUME_QUIZ_KEY, JSON.stringify({
      q: R.q, i: R.i, right: R.right, combo: R.combo || 0, bestCombo: R.bestCombo || 0,
      defer: !!R.defer, label: R.label || "", subject: R.subject || S.subject, unitId: R.unitId || "", ts: Date.now()
    }));
  } catch (e) {}
}
function clearQuizProgress() { try { localStorage.removeItem(RESUME_QUIZ_KEY); } catch (e) {} }
function resumeSavedQuiz() {
  var saved = _runObj(storeJSON(RESUME_QUIZ_KEY));
  var _qs = (Array.isArray(saved.q) ? saved.q : []).filter(function (x) { return !!x && typeof x === "object" && !Array.isArray(x); }).map(normalizeQ).filter(function (x) { return !!x.q.trim(); });
  var _i = _runNum(saved.i, 100000);
  if (!_qs.length || _i >= _qs.length) { toast("이어풀 문제가 없습니다"); return; }
  R.q = _qs; R.i = _i; R.right = Math.min(_runNum(saved.right, 100000), _qs.length);
  R.combo = Math.min(_runNum(saved.combo, 100000), _qs.length); R.bestCombo = Math.min(_runNum(saved.bestCombo, 100000), _qs.length);
  R.defer = !!saved.defer; R.label = _runStr(saved.label) || "이어풀기";
  R.subject = _runStr(saved.subject) || (typeof S !== "undefined" && S ? _runStr(S.subject) : "") || "machine"; R.unitId = _runStr(saved.unitId);
  R.sel = null; R.answered = false; R.mockMin = 0; R.mockEnd = 0; R.mockDone = false;
  $("runLabel").textContent = R.label;
  if ($("reader").classList.contains("on")) closeReader();
  if ($("focus").classList.contains("on")) closeFocus();
  layer($("run"), true);
  renderRun();
}
function startRun(items, opts) {
  opts = _runObj(opts);
  items = (Array.isArray(items) ? items : []).filter(function (x) { return !!x && typeof x === "object" && !Array.isArray(x); });
  if (!items.length) { toast("문항이 없습니다"); return; }
  R.q = items.map(normalizeQ);
  R.i = 0; R.right = 0; R.sel = null; R.answered = false;
  R.combo = 0; R.bestCombo = 0;
  R.defer = !!opts.defer; R.label = _runStr(opts.label); R.subject = _runStr(opts.subject) || (typeof S !== "undefined" && S ? _runStr(S.subject) : "") || "machine"; R.unitId = _runStr(opts.unitId);
  R.mockMin = _runNum(opts.mockMin, 600); R.mockDone = false;
  R.mockEnd = R.mockMin ? Date.now() + R.mockMin * 60000 : 0;
  if (R.mockTimer) { clearInterval(R.mockTimer); R.mockTimer = null; }
  if (R.mockEnd) { R.mockTimer = setInterval(mockTick, 1000); }
  saveQuizProgress();
  if (R.unitId) {
    logRecent("quiz", "unit:" + R.unitId, R.label, "");
    saveLast({ kind: "quiz", ref: "unit:" + R.unitId, title: R.label, meta: "" });
  }
  else if (R.mockMin) logRecent("quiz", "subject:" + R.subject, R.label, "");
  $("runLabel").textContent = R.label;
  if ($("reader").classList.contains("on")) closeReader();
  if ($("focus").classList.contains("on")) closeFocus();
  layer($("run"), true);
  renderRun();
}
function mockTick() {
  var el = $("runTimer");
  if (!R.mockEnd || !$("run").classList.contains("on")) { if (el) el.hidden = true; return; }
  var left = Math.max(0, R.mockEnd - Date.now());
  var s = Math.ceil(left / 1000);
  var mm = Math.floor(s / 60), ss = ("0" + (s % 60)).slice(-2);
  if (el) { el.hidden = false; el.textContent = "남은 " + mm + ":" + ss; el.classList.toggle("low", s <= 300); }
  if (left <= 0) {
    if (R.mockTimer) { clearInterval(R.mockTimer); R.mockTimer = null; }
    R.mockDone = true;
    toast("시간이 끝났어요. 자동 채점할게요.");
    renderResult();
  }
}
function splitQuestion(text) {
  var s = String(text || "").trim();
  if (!s) return { stem: "", passage: "" };
  if (s.length < 90) return { stem: s, passage: "" };
  var qi = s.lastIndexOf("?");
  var cut = -1;
  if (qi > 20 && qi >= s.length - 8) {
    var head = s.slice(0, qi);
    var m = head.match(/[\n]|(?:다\.\s)|(?:\.\s)(?=[^.]*$)/g);
    cut = Math.max(head.lastIndexOf("\n"), head.lastIndexOf("다. "), head.lastIndexOf(". "));
    if (cut > 40 && cut < head.length - 5) cut += 1;
    else cut = -1;
  }
  if (cut > 40) return { stem: s.slice(cut).trim(), passage: s.slice(0, cut).trim() };
  return { stem: s, passage: "" };
}

/* 261217-9925: 정답 콤보 · 단원 숙련도 게이지 피드백 */
function ensureRunHud() {
  var top = document.querySelector("#run .run-top");
  if (top && !document.getElementById("runCombo")) {
    var cmb = document.createElement("span");
    cmb.id = "runCombo"; cmb.className = "run-combo"; cmb.hidden = true;
    var rc = document.getElementById("runCount");
    if (rc && rc.parentNode === top) top.insertBefore(cmb, rc); else top.appendChild(cmb);
  }
  var prog = document.querySelector("#run .run-prog");
  if (prog && prog.parentNode && !document.getElementById("runMastery")) {
    var mh = document.createElement("div");
    mh.id = "runMastery"; mh.className = "run-mastery"; mh.hidden = true;
    mh.innerHTML = '<span class="rm-lb">단원 숙련도</span><span class="rm-bar"><i id="runMasteryBar"></i></span><span class="rm-pc" id="runMasteryPc"></span>';
    prog.parentNode.insertBefore(mh, prog.nextSibling);
  }
}
function unitMasteryPct() {
  if (!R.unitId) return null;
  var prog = _runObj(storeJSON("study.unitprog"));
  var u = _runObj(prog[R.unitId]);
  var total = _runNum(u.total, 1000000), right = Math.min(_runNum(u.right, 1000000), total);
  if (!total) return 0;
  return Math.max(0, Math.min(100, Math.round(right / total * 100)));
}
function paintRunHud(animateCombo) {
  var cmb = document.getElementById("runCombo");
  if (cmb) {
    if (R.combo >= 2) { cmb.hidden = false; cmb.textContent = "🔥 " + R.combo + "콤보"; }
    else { cmb.hidden = true; cmb.textContent = ""; }
    if (animateCombo && R.combo >= 2) {
      cmb.classList.remove("pop"); void cmb.offsetWidth; cmb.classList.add("pop");
    }
  }
  var mh = document.getElementById("runMastery"), bar = document.getElementById("runMasteryBar"), pc = document.getElementById("runMasteryPc");
  var p = unitMasteryPct();
  if (!mh || p === null) { if (mh) mh.hidden = true; return; }
  mh.hidden = false;
  if (pc) pc.textContent = p + "%";
  if (bar) bar.style.width = p + "%";
}
/* 261221-STUDY-LAW1: 최신 개정 반영 문항 배지+요지 1줄 (STUDY_LAW_BADGE_V1=0 즉시 OFF) */
function lawBadgeOff() {
  try { if (window.STUDY_LAW_BADGE_V1 === 0 || window.STUDY_LAW_BADGE_V1 === "0") return true; } catch (e) {}
  try { return localStorage.getItem("STUDY_LAW_BADGE_V1") === "0"; } catch (e) { return false; }
}
function lawUpdatedInfo(q) {
  if (!q || lawBadgeOff()) return null;
  var tag = _runStr(q.law_updated);
  var hay = [_runStr(q.src), _runStr(q.source), _runStr(q.section)].join(" ");
  var hit = !!tag || /시행\s*2026|2026\s*[.\-~]\s*2027\s*개정|개정분|최신\s*개정|2026[^ ]*\s*개정/.test(hay);
  if (!hit) return null;
  var note = (tag && tag !== "1") ? tag : (_runStr(q.src) || _runStr(q.source) || "최신 개정 조문 기준 문항 — 구법 숫자와 구분하세요.");
  return { note: note.slice(0, 90) };
}
function renderRun() {
  if (R.i >= R.q.length) return renderResult();
  var q = R.q[R.i];
  R.sel = null; R.answered = false;
  ensureRunHud();
  $("runProg").style.width = Math.round(R.i / R.q.length * 100) + "%";
  $("runCount").textContent = (R.i + 1) + " / " + R.q.length + " · 정답 " + R.right;
  paintRunHud(false);
  var typeLabel = q.kind === "ox" ? "OX" : "기출·응용";
  if (/NCS/i.test(R.label)) typeLabel = "모듈형";
  else if (/확인문제/.test(R.label)) typeLabel = "확인문제";
  else if (/기출|회/.test(R.label)) typeLabel = "기출·응용";
  else if (/함정/.test(R.label)) typeLabel = "함정카드";
  var chips = '<span class="qtype">' + esc(typeLabel) + "</span>";
  if (q.section) {
    var _secTxt = String(q.section);
    // NCS 모듈 문항: '의사소통 — 24문항'은 그 단원 문항 수라서 영역 전체 수와 헷갈린다.
    if (q.area_total) _secTxt = "단원 · " + _secTxt.replace(/\s*[—–-]\s*\d+\s*문항\s*$/, "");
    chips += '<span class="pill">' + esc(cutEnd(_secTxt, 30)) + "</span>";
  }
  if (q.area_total) chips += '<span class="pill">영역 전체 ' + q.area_total + "문항</span>";
  if (q.source) chips += '<span class="pill">' + esc(cutEnd(String(q.source), 30)) + "</span>";
  var _lawUp = lawUpdatedInfo(q);
  if (_lawUp) chips += '<span class="pill" data-law-badge="STUDY-LAW1" style="background:#fdeee7;color:#c24b27;font-weight:700">최신 개정</span>';
  var split = splitQuestion(q.q);
  var answerArea;
  if (q.kind === "ox") {
    answerArea = '<div class="oxrow" id="oxRow"><button data-act="ans" data-v="O">O</button><button data-act="ans" data-v="X">X</button></div>';
  } else if (!(q.choices && q.choices.length)) {
    answerArea = '<div class="empty" style="padding:18px 2px">이 문제는 보기가 아직 없어요. 원본에서 보기를 복원하는 중이에요. 다음 문제로 넘어가세요.</div>';
  } else {
    answerArea = '<div class="choices" id="choiceBox">' + q.choices.map(function (c, idx) {
      var mk = (String(c).match(/^([①②③④⑤⑥])/) || [])[1] || String.fromCharCode(0x2460 + idx);
      var tx = String(c).replace(/^[①②③④⑤⑥]\s*/, "");
      return '<button class="choice" data-act="ans" data-v="' + mk + '"><span class="mk">' + mk + "</span><span>" + esc(tx) + "</span></button>";
    }).join("") + "</div>";
  }
  $("runBody").innerHTML = '<div class="qk">' + chips + "</div>" +
    (_lawUp ? '<div data-law-note="STUDY-LAW1" style="font-size:12.5px;color:#c24b27;margin:2px 0 8px;overflow-wrap:anywhere">개정 요지 · ' + esc(_lawUp.note) + "</div>" : "") +
    '<div class="stem">' + esc(split.stem) + "</div>" +
    (split.passage ? '<div class="passage"><div class="md">' + mdRender(split.passage) + "</div></div>" : "") +
    answerArea + '<div class="fb" id="fb"></div>';
  /* 261220-SCARD1: 이전·다음 이동과 현재 위치(위 runCount) 표시 */
  $("runBottom").innerHTML = '<button class="btn soft" data-act="run-close">그만하기</button>' +
    '<button class="btn soft" id="runPrevBtn"' + (R.i === 0 ? " disabled" : "") + '>이전</button>' +
    '<button class="btn primary" data-act="run-next">' + (R.i + 1 >= R.q.length ? "결과 보기" : "다음 문제") + "</button>";
  var _rp = document.getElementById("runPrevBtn");
  if (_rp) _rp.onclick = function () { if (R.i > 0) { R.i--; R.answered = false; R.sel = null; renderRun(); } };
  var sc = document.querySelector("#run .run-scroll");
  if (sc) sc.scrollTop = 0;
}

/* 해설 구조화 */
function explainParts(text) {
  var s = String(text || "");
  var source = "";
  var srcM = s.match(/\[출처[:：][^\]]*\]/g);
  if (srcM) { source = srcM.join(" · "); s = s.replace(/\[출처[:：][^\]]*\]/g, ""); }
  var tips = [];
  s = s.replace(/(^|\n)\s*(풀이\)|풀이\s*:|정답\s*:|해설\s*:)\s*/g, "$1$2 ");
  s = s.replace(/(^|\n)\s*※\s*/g, "$1\n\n※ ");
  s = s.replace(/\s*(∴)\s*/g, " $1 ");
  s = s.replace(/\*\*(암기|주의|함정|포인트|TIP|팁)[^*\n]*\*\*\s*[—:-]?\s*([^\n]*)/g, function (m0, label, rest) {
    if (rest && rest.trim()) tips.push({ label: label, text: rest.trim() });
    return "";
  });
  s = s.replace(/\*\*왜 이 선지를 넣었나\*\*\s*[—:-]?\s*([^\n]*)/g, function (m0, rest) {
    if (rest && rest.trim()) tips.push({ label: "함정", text: rest.trim() });
    return "";
  });
  s = s.replace(/\*\*([^*\n]{2,20})\*\*/g, "$1");
  s = s.replace(/^[-–—]\s*/gm, "");
  return { main: s.trim(), tips: tips, source: source.replace(/^\[|\]$/g, "") };
}
function explainHtml(q, ok) {
  var parts = explainParts(q.why);
  var main = parts.main;
  var longMain = main.length > 260;
  var html = '<div class="fbhead"><span class="badge ' + (ok ? "ok" : "no") + '">' + (ok ? "정답" : "오답") + "</span>" +
    '<span class="ansline">정답 ' + (q.kind === "ox" ? (String(q.a) === "O" ? "O · 맞다" : "X · 틀리다") : esc(String(q.a))) + "</span>" +
    '<span class="grow"></span><button class="reset" data-act="ans-reset">다시 고르기</button></div>';
  html += '<div class="why"><div class="' + (longMain ? "clamp" : "") + '" id="whyBody">' + mdRender(main || "해설이 없습니다.") + "</div>" +
    (longMain ? '<button class="more" data-act="why-more">해설 더 보기</button>' : "") + "</div>";
  if (parts.tips.length) {
    html += '<div class="tipbox">' + parts.tips.map(function (t) {
      return '<p><span class="tl">' + esc(t.label) + "</span>" + inline(t.text) + "</p>";
    }).join("") + "</div>";
  }
  if (parts.source) html += '<div class="srcline">' + esc(parts.source) + "</div>";
  if (q.source_note_id && q.para_id) {
    html += '<div class="mn-jump-box">' +
      '<button class="btn sm ' + (ok ? "soft" : "primary") + '" data-act="jump-my-note" data-note-id="' + esc(q.source_note_id) + '" data-section-id="' + esc(q.section_id || "") + '" data-para-id="' + esc(q.para_id) + '">요약 원문 1초 점프 · ' + esc(q.section || "내 요약집") + '</button>' +
      '</div>';
  } else {
    html += '<div id="myNoteJumpBox"></div>';
  }
  if (!ok) html += '<div style="margin-top:10px"><button class="btn sm primary" data-act="wrong-save-current">오답노트에 지정 저장</button></div>';
  html += '<div class="relwrap"><div class="rh">관련 개념 · 핵심 바로 보기</div><div id="relBox"><div class="sm">찾는 중…</div></div></div>' +
    '<div style="margin-top:10px"><button class="btn sm soft" data-act="rel-law">관련 법령 찾기</button></div>';
  return html;
}

function paintChoices() {
  var q = R.q[R.i];
  if (!q) return;
  Array.prototype.forEach.call(document.querySelectorAll("#runBody [data-act='ans']"), function (b) {
    var bv = String(b.dataset.v);
    b.classList.remove("sel-o", "sel-x", "right", "wrong", "sel");
    if (R.sel === null) return;
    if (q.kind === "ox") {
      if (bv === String(q.a) && bv === R.sel) b.classList.add(String(q.a) === "O" ? "sel-o" : "sel-x");
      else if (bv === R.sel) b.classList.add(String(bv) === "O" ? "sel-o" : "sel-x");
      else if (bv === String(q.a)) b.classList.add(String(q.a) === "O" ? "sel-o" : "sel-x");
    } else {
      if (bv === R.sel) b.classList.add(String(q.a) === bv ? "right" : "wrong");
      if (bv === String(q.a)) b.classList.add("right");
    }
  });
}

function selectChoice(v) {
  var q = R.q[R.i];
  if (!q) return;
  if (typeof v !== "string" || (q.kind === "ox" ? !/^[OX]$/.test(v) : !/^[①②③④⑤⑥]$/.test(v))) return; /* 261221-2045A 정해진 보기표시 아니면 오답 저장 방지 */
  if (R.sel !== null && String(R.sel) === String(v)) {
    R.sel = null;
    var fb0 = $("fb");
    if (fb0) { fb0.className = "fb"; fb0.innerHTML = ""; }
    paintChoices();
    return;
  }
  R.sel = String(v);
  R.answered = true;
  paintChoices();
  var ok = String(R.sel) === String(q.a);
  if (ok) {
    var hit = document.querySelector("#runBody [data-act='ans'][data-v='" + R.sel + "']");
    if (hit) { hit.classList.remove("pop"); void hit.offsetWidth; hit.classList.add("pop"); }
  }
  var fb = $("fb");
  if (fb) { fb.className = "fb on"; fb.innerHTML = explainHtml(q, ok); }
  if ((!q.source_note_id || !q.para_id) && typeof renderMyNoteJump === "function") {
    renderMyNoteJump(q, ok, "myNoteJumpBox");
  }
  loadRelated(q, "relBox");
}

function resetAnswer() {
  if (R.sel === null) return;
  R.sel = null; R.answered = false;
  paintChoices();
  var fb = $("fb");
  if (fb) { fb.className = "fb"; fb.innerHTML = ""; }
}

function confirmQ() {
  var q = R.q[R.i];
  if (q && R.sel !== null) {
    var ok = String(R.sel) === String(q.a);
    if (ok) { R.right++; R.combo = (R.combo || 0) + 1; if (R.combo > (R.bestCombo || 0)) R.bestCombo = R.combo; }
    else R.combo = 0;
    store("study.solved", String(_runNum(store("study.solved"), 100000000) + 1));
    /* AA030: 틀렸다고 자동 저장하지 않는다. 해설의 지정 저장 버튼을 눌러야 오답노트에 들어간다. */
    markUnitProgress(ok);
    paintRunHud(ok);
    logAttempt(q, ok);
    if (R.label === "오답 다시 풀기" || R.label === "오답노트") {
      try {
        document.dispatchEvent(new CustomEvent("study:wrong-answered", { detail: { id: q.id, correct: ok } }));
      } catch (e) { /* 무시 */ }
    }
    $("runCount").textContent = (R.i + 1) + " / " + R.q.length + " · 정답 " + R.right;
  }
  R.i++;
  saveQuizProgress();
  renderRun();
}

function renderResult() {
  clearQuizProgress();
  if (R.mockTimer) { clearInterval(R.mockTimer); R.mockTimer = null; }
  var _rt = $("runTimer"); if (_rt) _rt.hidden = true;
  var total = R.q.length, pct = total ? Math.round(R.right / total * 100) : 0;
  $("runProg").style.width = "100%";
  $("runCount").textContent = total + "문항 완료";
  var _note = R.mockMin ? (R.mockDone ? "시간이 끝나서 자동 채점했어요. 못 푼 문제는 틀린 걸로 쳤어요." : ("제한 시간 " + R.mockMin + "분 안에 끝냈어요. 잘했어요.")) : "틀린 문제는 자동으로 저장되지 않습니다. 해설에서 「오답노트에 지정 저장」을 누른 것만 저장됩니다.";
  $("runBody").innerHTML = '<div class="result"><div class="big">' + (pct >= 80 ? "합격" : pct >= 50 ? "힘내요" : "복습") + "</div>" +
    '<div class="sc">' + R.right + " / " + total + " · " + pct + "%</div>" +
    '<p class="lead" style="margin-top:10px">' + _note + '</p>' +
    '<div style="display:flex;gap:8px;justify-content:center;margin-top:22px;flex-wrap:wrap">' +
    (/^v\d+-u/.test(String(R.unitId || "")) ? '<button class="btn soft" data-act="result-textbook">이 단원 교재 보기</button>' +
      '<button class="btn soft" data-act="result-next-unit">다음 단원 →</button>' : "") +
    '<button class="btn soft" data-act="result-weak">약점 재출제</button>' +
    '<button class="btn soft" data-act="result-wrong">오답노트</button>' +
    '<button class="btn soft" data-act="result-again">다시 풀기</button>' +
    '<button class="btn primary" data-act="run-close">끝내기</button></div></div>';
  $("runBottom").innerHTML = '<button class="btn wide" data-act="run-close">닫기</button>';
}
function markUnitProgress(ok) {
  if (!R.unitId) return;
  var prog = storeJSON("study.unitprog") || {};
  var u = prog[R.unitId] || { solved: 0, right: 0, total: R.q.length };
  u.solved += 1; if (ok) u.right += 1; u.total = R.q.length;
  prog[R.unitId] = u;
  storeJSON("study.unitprog", prog);
}
function saveWrong(q, picked) {
  var url = api("/api/study/wrong-notes");
  var payload = { action: "add", item: {
    id: q.id, subject: q.subject || S.subject, source: q.source || "", qno: q.no,
    section: q.section || "", q: q.q, a: q.a, choices: q.choices || [], picked: picked, why: q.why || ""
  } };
  fetch(url, {
    method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  }).then(function () { S.wrong = null; }).catch(function () {
    if (typeof offlineQueuePush === "function") offlineQueuePush(url, payload);
  });
}
function closeRun() {
  if (R.mockTimer) { clearInterval(R.mockTimer); R.mockTimer = null; }
  var _rt = $("runTimer"); if (_rt) _rt.hidden = true;
  layer($("run"), false); R.q = []; R.i = 0;
}

/* ═══════════════ 실전 CBT 모의고사 ═══════════════ */

/* run-swipe 261219-1084 */
(function(){var x0=0,y0=0,t0=0;
document.addEventListener("touchstart",function(e){var r=document.getElementById("run");if(!r||!r.classList.contains("on"))return;var t=e.touches[0];x0=t.clientX;y0=t.clientY;t0=Date.now();},{passive:true});
document.addEventListener("touchend",function(e){var r=document.getElementById("run");if(!r||!r.classList.contains("on")||!window.R)return;var t=e.changedTouches&&e.changedTouches[0];if(!t||Date.now()-t0>700)return;var dx=t.clientX-x0,dy=t.clientY-y0;if(Math.abs(dx)>60&&Math.abs(dx)>Math.abs(dy)*1.6){if(dx<0){if(typeof confirmQ==="function")confirmQ();}else if(R.i>0){R.i--;renderRun();}}},{passive:true});
})();

/* ═══════════ 261220-SCARD1: 1문제씩 카드 풀이 (공통 부품) ═══════════
   문제 묶음(140제·OX·모의·함정·문제은행)을 한 장씩 넘기며 풀고 바로 해설을 본다.
   items: 배열. 모양은 자동으로 읽는다 —
     · {q, choices[], answer, explain}           (문제은행)
     · {question, choices[], answer_index, explanation} (140제)
     · {statement, answer, explanation, trap_note}      (OX)
     · {title, trap_wrong, truth_right, mnemonic}       (함정카드)
     · {question, answer_3step:{conclusion,...}}        (면접)
   opts: {label, onClose} */
function studyCardPlay(items, opts) {
  opts = opts || {};
  items = (Array.isArray(items) ? items : []).filter(function (x) { return x && typeof x === "object" && !Array.isArray(x); });
  if (!items.length) { toast("문항이 없습니다"); return; }
  var old = document.getElementById("scpOverlay"); if (old) old.remove();
  var idx = 0;
  var ov = document.createElement("div");
  ov.id = "scpOverlay";
  ov.style.cssText = "position:fixed;inset:0;z-index:995;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;padding:12px";
  var box = document.createElement("div");
  box.style.cssText = "width:min(680px,100%);max-height:92vh;overflow:auto;background:var(--bg,#fff);color:var(--ink,#18181b);border-radius:16px;padding:16px;box-shadow:0 20px 50px rgba(0,0,0,.3)";
  ov.appendChild(box);
  document.body.appendChild(ov);
  ov.onclick = function (e) { if (e.target === ov) { ov.remove(); if (opts.onClose) opts.onClose(); } };

  function _s(v) { return (typeof v === "string") ? v : (typeof v === "number" && isFinite(v) ? String(v) : ""); }
  function _esc(v) { return _s(v).replace(/[&<>"]/g, function (c) { return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]; }); }

  function toCard(it) {
    // 문제은행
    if (typeof it.q === "string") {
      var ch = Array.isArray(it.choices) ? it.choices.filter(function (c) { return typeof c === "string" && c; }) : [];
      return { kind: "mc", meta: _s(it.source_kind) + (it.subject ? " · " + _s(it.subject) : ""),
               stem: it.q, choices: ch, answer: _s(it.answer),
               explain: [_s(it.answer_note), _s(it.explain)].filter(Boolean).join("\n") };
    }
    // 140제
    if (typeof it.question === "string" && Array.isArray(it.choices)) {
      var ch2 = it.choices.map(_s).filter(Boolean);
      var ai = Number(it.answer_index);
      return { kind: "mc", meta: _s(it.unit) + (it.difficulty ? " · 난이도 " + _s(it.difficulty) : ""),
               stem: it.question, choices: ch2, answer: (isFinite(ai) && ch2[ai]) ? ch2[ai] : _s(it.answer),
               explain: _s(it.explanation) };
    }
    // OX
    if (typeof it.statement === "string") {
      return { kind: "ox", meta: _s(it.subject), stem: it.statement, choices: ["O", "X"],
               answer: _s(it.answer), explain: [_s(it.explanation), it.trap_note ? "함정: " + _s(it.trap_note) : ""].filter(Boolean).join("\n") };
    }
    // 함정카드
    if (typeof it.trap_wrong === "string" || typeof it.truth_right === "string") {
      return { kind: "reveal", meta: _s(it.unit) + (it.severity ? " · 중요도 " + _s(it.severity) : ""),
               stem: _s(it.title) || "함정 카드", choices: [], answer: _s(it.truth_right),
               explain: ["자주 틀리는 생각: " + _s(it.trap_wrong), "맞는 개념: " + _s(it.truth_right),
                         it.mnemonic ? "외우기: " + _s(it.mnemonic) : ""].filter(Boolean).join("\n") };
    }
    // 면접
    if (typeof it.question === "string") {
      var a = (it.answer_3step && typeof it.answer_3step === "object") ? it.answer_3step : {};
      return { kind: "reveal", meta: _s(it.category), stem: it.question, choices: [], answer: "",
               explain: [_s(a.conclusion), _s(a.evidence), _s(a.application), it.follow_up ? "꼬리질문: " + _s(it.follow_up) : ""].filter(Boolean).join("\n") };
    }
    return { kind: "reveal", meta: "", stem: "(내용 없음)", choices: [], answer: "", explain: "" };
  }

  function render() {
    var it = items[idx], c = toCard(it);
    var h = '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px">' +
      '<strong style="font-size:.95rem">' + _esc(opts.label || "카드 풀이") + '</strong>' +
      '<span style="font-size:.8rem;color:var(--muted)">' + (idx + 1) + ' / ' + items.length + '</span>' +
      '<button class="btn sm soft" id="scpClose">닫기</button></div>' +
      '<div style="height:4px;border-radius:999px;background:var(--soft,#eee);margin-bottom:12px"><div style="height:4px;border-radius:999px;background:#FA2D48;width:' +
        Math.round((idx + 1) / items.length * 100) + '%"></div></div>';
    if (c.meta) h += '<div style="font-size:.75rem;color:var(--muted);margin-bottom:4px">' + _esc(c.meta) + '</div>';
    h += '<div style="font-weight:700;line-height:1.55;margin-bottom:10px">' + _esc(c.stem) + '</div>';
    if (c.kind === "mc") {
      h += '<div id="scpChoices">' + c.choices.map(function (ch, i) {
        return '<button class="choice" data-scp-i="' + i + '" style="text-align:left;padding:8px 10px;border-radius:8px;border:1px solid var(--line);margin-top:4px;width:100%">' + _esc(ch) + '</button>';
      }).join("") + '</div>';
    } else if (c.kind === "ox") {
      h += '<div id="scpChoices" style="display:flex;gap:8px">' +
        '<button class="choice" data-scp-i="0" style="flex:1;padding:10px;border-radius:10px;border:1px solid var(--line)">O</button>' +
        '<button class="choice" data-scp-i="1" style="flex:1;padding:10px;border-radius:10px;border:1px solid var(--line)">X</button></div>';
    }
    h += '<div style="margin-top:10px"><button class="btn sm primary" id="scpReveal">' + (c.kind === "reveal" ? "정답 보기" : "정답 확인") + '</button></div>' +
      '<div id="scpExp" hidden style="margin-top:10px;padding:10px;border-radius:10px;background:var(--soft,#f4f4f5);font-size:.85rem;line-height:1.55;white-space:pre-line">' +
        (c.answer ? '<div><strong>정답: ' + _esc(c.answer) + '</strong></div>' : '') +
        (c.explain ? '<div style="margin-top:4px">' + _esc(c.explain) + '</div>' : '') +
      '</div>' +
      '<div style="display:flex;gap:8px;justify-content:space-between;margin-top:14px">' +
        '<button class="btn soft" id="scpPrev"' + (idx === 0 ? " disabled" : "") + '>← 이전</button>' +
        '<button class="btn primary" id="scpNext">' + (idx + 1 >= items.length ? "마지막 문제" : "다음 →") + '</button>' +
      '</div>';
    box.innerHTML = h;
    var _cl = document.getElementById("scpClose"); if (_cl) _cl.onclick = function () { ov.remove(); if (opts.onClose) opts.onClose(); };
    var _pv = document.getElementById("scpPrev"); if (_pv) _pv.onclick = function () { if (idx > 0) { idx--; render(); } };
    var _nx = document.getElementById("scpNext"); if (_nx) _nx.onclick = function () { if (idx + 1 < items.length) { idx++; render(); } };
    var _rv = document.getElementById("scpReveal");
    if (_rv) _rv.onclick = function () { var e = document.getElementById("scpExp"); if (e) e.hidden = false; };
    var _ch = document.getElementById("scpChoices");
    if (_ch) {
      Array.prototype.forEach.call(_ch.querySelectorAll("[data-scp-i]"), function (b) {
        b.onclick = function () {
          var _rawI = b.getAttribute("data-scp-i");
          if (typeof _rawI !== "string" || !/^\d+$/.test(_rawI.trim())) return; /* 261221-2055C 깨진 보기번호면 첫 보기 채점 방지 */
          var i = Number(_rawI.trim());
          if (!Array.isArray(c.choices) || i >= c.choices.length) return;
          var picked = c.kind === "ox" ? c.choices[i] : c.choices[i];
          var ok = !!c.answer && (c.answer === picked || c.answer.indexOf(picked) !== -1);
          b.classList.add(ok ? "right" : "wrong");
          var e = document.getElementById("scpExp"); if (e) e.hidden = false;
        };
      });
    }
    var _sc = document.getElementById("scpOverlay");
    if (_sc) _sc.scrollTop = 0;
  }
  render();
}

/* 261223-STUDY-008: 블루투스 키보드 풀이 단축키 (1~4 보기 선택 · Enter 해설/원문 · Space 다음 문제) */
(function () {
  document.addEventListener("keydown", function (e) {
    var r = document.getElementById("run");
    if (!r || !r.classList.contains("on") || !window.R || !R.q || R.i >= R.q.length) return;
    var tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var q = R.q[R.i];
    if (!q) return;
    var key = e.key;
    if (key >= "1" && key <= "4") {
      e.preventDefault();
      if (q.kind === "ox") {
        if (key === "1") selectChoice("O");
        else if (key === "2") selectChoice("X");
      } else {
        var idx = Number(key) - 1;
        if (q.choices && idx < q.choices.length) {
          selectChoice(String.fromCharCode(0x2460 + idx));
        }
      }
      return;
    }
    if (key === " " || e.code === "Space") {
      e.preventDefault();
      if (typeof confirmQ === "function") confirmQ();
      return;
    }
    if (key === "Enter") {
      var fb = document.getElementById("fb");
      if (R.sel !== null && fb && fb.classList.contains("on")) {
        e.preventDefault();
        fb.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    }
  });
})();
