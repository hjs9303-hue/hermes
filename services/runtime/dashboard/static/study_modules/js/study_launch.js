/* study_launch.js — 시작점: 면접 카드·모의고사·기출 라운드·NCS 문제·OX·이론
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
/* 261220-1912A: 응답 모양이 깨져도 NCS 분류·자료목록이 죽지 않게 */
function _lnArr(x) { return Array.isArray(x) ? x : []; }
function _lnObj(x) { return (x && typeof x === "object" && !Array.isArray(x)) ? x : {}; }
function _lnItems(x) { return _lnArr(x).filter(function (it) { return it && typeof it === "object" && !Array.isArray(it); }); }
function _lnNum(x) { /* 261221-S1204A: 참값·배열·16진수·뒤 글자 문자열은 기출·OX·진도 개수로 보지 않는다 */ var n = (typeof x === "number") ? x : (typeof x === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return isFinite(n) && n > 0 ? Math.min(100000, Math.floor(n)) : 0; }
function openInterviewCard(id, kind, _retried) {
  S.iv = _lnObj(S.iv); S.iv.situations = _lnItems(S.iv.situations); S.iv.pressure = _lnItems(S.iv.pressure);
  if (!S.iv.situations.length && !S.iv.pressure.length) {
    if (_retried) { toast("카드를 찾지 못했습니다"); return; }
    getJSON(api("/api/study/interview")).then(function (d) {
      S.iv = _lnObj(d);
      openInterviewCard(id, kind, true);
    }).catch(function () { toast("면접 카드를 불러오지 못했습니다"); });
    return;
  }
  var iv = S.iv || {};
  var arr = kind === "sit" ? _lnItems(iv.situations) : _lnItems(iv.pressure), it = null;
  for (var i = 0; i < arr.length; i++) if (arr[i].id === id) it = arr[i];
  if (!it) { toast("카드를 찾지 못했습니다"); return; }
  openReader(it.title, "");
  var done = _lnObj(storeJSON("study.ivdone"));
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>' +
    '<button class="tbtn' + (done[id] ? " on" : "") + '" data-act="iv-done" data-id="' + esc(id) + '">연습 완료</button>';
  var rows = [];
  if (it.situation) rows.push(["상황", it.situation]);
  if (it.intent) rows.push([kind === "sit" ? "면접관이 보는 것" : "의도", it.intent]);
  if (it.ban) rows.push(["하면 안 되는 답", it.ban]);
  if (it.frame) rows.push([kind === "sit" ? "뼈대" : "답의 방향", it.frame]);
  if (it.rule) rows.push(["규정 한 줄", it.rule]);
  var memo = _lnObj(storeJSON("study.ivmemo"))[id] || "";
  $("rdBody").innerHTML = '<div class="rd-wrap"><div style="margin-bottom:10px"><span class="pill">' + (kind === "sit" ? "상황면접" : "압박질문") + '</span></div><div class="md ' + mdClass() + '">' +
    rows.map(function (r) { return "<h3>" + esc(r[0]) + "</h3>" + mdRender(r[1]); }).join("") +
    (it.detail ? "<h3>질문 뜯어보기</h3>" + prettyMd(it.detail) : "") +
    (it.answer ? "<h3>예시 답변</h3>" + prettyMd(it.answer) : "") +
    '<h3>내 한 줄 답변</h3><textarea id="ivMemo" style="width:100%;min-height:80px;border-radius:12px;border:1px solid var(--line);padding:12px;font:inherit;font-size:.94rem;background:#fff">' + esc(memo) + "</textarea>" +
    '<div style="margin-top:10px"><button class="btn sm primary" data-act="iv-save-memo" data-id="' + esc(id) + '">메모 저장</button></div>' +
    "</div></div>";
  getJSON(api("/api/study/memos?key=" + encodeURIComponent("iv:" + id))).then(function (d) {
    var ta = $("ivMemo"); if (ta && d && d.text) ta.value = d.text;
  }).catch(function () {});
}
function toggleIvDone(id) {
  var done = storeJSON("study.ivdone") || {};
  if (done[id]) delete done[id]; else done[id] = 1;
  storeJSON("study.ivdone", done);
  toast(done[id] ? "연습 완료" : "완료 취소");
  var b = document.querySelector('#rdTools [data-act="iv-done"]');
  if (b) b.classList.toggle("on", !!done[id]);
}

/* 문제 세트 */
function startMock(n, min) {
  toast("모의고사 문제를 고르는 중…");
  getJSON(api("/api/study/major-questions?view=all")).then(function (d) {
    var items = _lnItems(d.items).map(function (x) { x.subject = "machine"; return x; });
    for (var i = items.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = items[i]; items[i] = items[j]; items[j] = t; }
    startRun(items.slice(0, n), { label: "실전 모의고사 " + n + "문항", subject: "machine", mockMin: min });
  }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}
function startMajorRandom(n) {
  toast("문제를 고르는 중…");
  getJSON(api("/api/study/major-questions?view=all")).then(function (d) {
    var items = _lnItems(d.items).map(function (x) { x.subject = "machine"; return x; });
    for (var i = items.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = items[i]; items[i] = items[j]; items[j] = t; }
    startRun(items.slice(0, n || 20), { label: "기계 랜덤 " + (n || 20), subject: "machine" });
  }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}
function startMajorRound(label) {
  getJSON(api("/api/study/major-questions?round=" + encodeURIComponent(label))).then(function (d) {
    startRun(_lnItems(d.items).map(function (x) { x.subject = "machine"; return x; }), { label: "기출 " + label, subject: "machine", defer: true });
  }).catch(function () { toast("회차를 불러오지 못했습니다"); });
}
function startNcsProblems(areaKey, label) {
  getJSON(api("/api/study/ncs-modules?area=" + encodeURIComponent(areaKey) + "&kind=problems")).then(function (d) {
    startRun(_lnItems(d.problems).map(function (x) { x.subject = "ncs"; x.area_total = d.problem_count || d.problems_total || 0; return x; }), { label: "NCS " + (label || areaKey), subject: "ncs" });
  }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}
function startOxSet(key) {
  if (key === "lawtraps") {
    /* 법령 함정: 법령 OX 중 함정 단원만 (기계 함정카드와 섞지 않는다) */
    getJSON(api("/api/study/ox?set=ox80l")).then(function (d) {
      var items = _lnItems(d.items).filter(function (x) { return /함정/.test(x.section || ""); });
      if (!items.length) { toast("법령 함정 문항이 없습니다"); return; }
      startRun(items.map(function (x) { x.subject = "law"; x.kind = "ox"; return x; }),
        { label: "법령 함정 목록 " + items.length + "문항", subject: "law" });
    }).catch(function () { toast("법령 함정을 불러오지 못했습니다"); });
    return;
  }
  getJSON(api("/api/study/ox?set=" + encodeURIComponent(key))).then(function (d) {
    var sub = d.subject || (key === "ox80l" ? "law" : "machine");
    startRun(_lnItems(d.items).map(function (x) { x.subject = sub; x.kind = "ox"; return x; }),
      { label: d.title || (key === "traps" ? "기계 함정카드 30선" : "OX"), subject: sub });
  }).catch(function () { toast("OX를 불러오지 못했습니다"); });
}
function openRounds() {
  ensure("units", api("/api/study/units"));
  getJSON(api("/api/study/major-questions")).then(function (d) {
    var _tot = _lnItems(d.rounds).reduce(function (a, r) { return a + _lnNum(r.count); }, 0);
    openReader("기출 회차", "전체 " + _tot + "문항 · 회차당 40문항 · 한 번에 채점");
    $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
    $("rdBody").innerHTML = '<div class="rd-wrap">' + _lnItems(d.rounds).map(function (r) {
      return '<button class="urow" data-act="major-round" data-r="' + esc(r.label) + '"><span class="uno">' + esc(r.label) + "</span>" +
        '<span class="ub"><b>' + esc(r.label) + "</b><span>" + _lnNum(r.count) + "문항</span></span></button>";
    }).join("") + "</div>";
  });
}
function openOxHub() {
  getJSON(api("/api/study/ox")).then(function (d) {
    openReader("OX · 함정", (d.totals ? _lnNum(_lnObj(d.totals).questions) + "제 · 함정 " + _lnNum(_lnObj(d.totals).traps) : ""));
    $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
    var subName = { machine: "기계", law: "법령", ncs: "NCS" };
    $("rdBody").innerHTML = '<div class="rd-wrap">' + _lnItems(d.sets).map(function (s) {
      return '<button class="urow" data-act="ox-set" data-k="' + s.key + '"><span class="uno">OX</span>' +
        '<span class="ub"><b>' + esc((subName[s.subject] ? subName[s.subject] + " · " : "") + s.title) + "</b><span>" + _lnNum(s.count) + "문항</span></span></button>";
    }).join("") + '<button class="urow" data-act="ox-set" data-k="traps"><span class="uno">함</span>' +
      '<span class="ub"><b>기계 · 함정카드 30선</b><span>기계일반 시험 전날 30분 회독</span></span></button>' +
      '<button class="urow" data-act="ox-set" data-k="lawtraps"><span class="uno">함</span>' +
      '<span class="ub"><b>법령 · 함정 목록</b><span>법령 OX 중 함정 단원만</span></span></button></div>';
  }).catch(function () { toast("OX 목록을 불러오지 못했습니다"); });
}
function theorySection(title, body) {
  var t = String(title || ""), b = String(body || "");
  var cls = "tsec";
  if (/함정|주의|실수/.test(t)) cls += " tsec-warn";
  else if (/암기|팁|공식|요령/.test(t)) cls += " tsec-tip";
  else if (/용어|경향|기준|패스|출제/.test(t)) cls += " tsec-paper";
  var head = '<summary><span class="sc-title">' + esc(busanText(t)) + '</span><span class="sc-chev">▾</span></summary>';
  var idx = b.search(/정답\s*[:：]|정답\s*[①②③④⑤]/);
  if (idx > 30) {
    var qpart = b.slice(0, idx).trim(), apart = b.slice(idx).trim();
    return '<details class="excard study-card ' + cls + '">' + head + '<div class="sc-body">' +
      '<div class="md">' + prettyMd(qpart) + "</div>" +
      "<details><summary>정답 · 해설 보기</summary><div class=\"md\">" + prettyMd(apart) + "</div></details></div></details>";
  }
  return '<details class="study-card ' + cls + '">' + head + '<div class="sc-body md">' + prettyMd(b) + "</div></details>";
}

/* NCS 영역 → 단원 → 문제 (기계 탭 권·단원 구조와 같은 흐름)
   단원 구분 근거: 문항 section이 단원 제목과 같으면 그 단원, 아니면 단원 핵심어로 분류,
   어디에도 안 걸리면 "영역 종합"으로 둔다. 합계는 영역 전체 문항 수와 같다. */
var NCS_UNIT_KW = {
  m7: "문서 읽기 요약 보고서 문단 주제 이메일 공지 매뉴얼 지시문 글쓴이",
  m8: "듣기 말하기 대화 발표 회의 경청 질문 설명 면담 전달 구두",
  m9: "계산 연산 평균 비율 확률 통계 합계 환산 속도 거리 퍼센트",
  m10: "도표 그래프 표 자료 추이 증가 감소 비교 순위 차트",
  m11: "원인 해결 대안 의사결정 창의 논리 추론 문제해결",
  m12: "예산 비용 인력 자원 우선순위 물적 시간관리 계획",
  m2: "도구 파일 폴더 검색 정보처리 컴퓨터 소프트웨어",
  m3: "데이터 분석 시각화 엑셀 차트 통계 그래프",
  m4: "AI 인공지능 프롬프트 오류 환각 모델",
  m5: "개인정보 저작권 보안 비밀번호 책임",
  m6: "엑셀 단축키 오류값 함수 셀 수식"
};
function ncsAreaData(areaKey) {
  S.ncsAreaCache = S.ncsAreaCache || {};
  if (S.ncsAreaCache[areaKey]) return Promise.resolve(S.ncsAreaCache[areaKey]);
  return getJSON(api("/api/study/ncs-modules?area=" + encodeURIComponent(areaKey))).then(function (d) {
    S.ncsAreaCache[areaKey] = d; return d;
  });
}
function ncsClassify(d) {
  d = _lnObj(d);
  var mods = _lnItems(d.modules).filter(function (m) { return m.id !== undefined && m.id !== null && m.id !== ""; }), groups = {}, order = [];
  mods.forEach(function (m) { groups[m.id] = []; order.push(m.id); });
  groups._all = [];
  _lnItems(d.problems).forEach(function (pr) {
    var hit = null;
    mods.forEach(function (m) { if (m.title === pr.section) hit = m; });
    if (!hit) {
      var hay = String(pr.title || "") + " " + String(pr.q || ""), best = 0;
      mods.forEach(function (m) {
        var kws = String(NCS_UNIT_KW[m.id] || m.title || "").split(/\s+/), s = 0;
        kws.forEach(function (k) { if (k && hay.indexOf(k) >= 0) s++; });
        if (s > best) { best = s; hit = m; }
      });
      if (!best) hit = null;
    }
    groups[hit ? hit.id : "_all"].push(pr);
  });
  return { groups: groups, order: order };
}
function ncsUnitTitle(m) { return String(_lnObj(m).title || "").replace(/^[^—]*—\s*/, ""); }
/* AA034: NCS 과목 화면 → 그 영역·단원 교재로 바로 열기 */
var NCS_AREA_IDX = { communication: 0, numeracy: 1, problem_solving: 2, resource: 3, information: 4 };
function ncsAreaIdx(key) { return (typeof key === "string" && Object.prototype.hasOwnProperty.call(NCS_AREA_IDX, key)) ? NCS_AREA_IDX[key] : NaN; } /* 261221-1951B 정해진 다섯 영역 아니면 첫 영역 열림 방지 */
function openNcsTbModule(areaKey, unitId) {
  ensure("ncsTb", api("/api/study/ncs-textbook")).then(function (d) {
    var ai = ncsAreaIdx(areaKey), ar = _lnItems(d.areas)[ai];
    if (!ar) { openNcsTextbook(); return; }
    var ui = -1;
    _lnItems(ar.units).forEach(function (u, i) { if (u.id === unitId) ui = i; });
    if (ui < 0) openNcsTextbook(ai); else openNcsTextbook(ai, ui);
  }).catch(function () { openNcsTextbook(); });
}
function openNcsArea(areaKey) {
  openReader("NCS", "");
  $("rdBody").innerHTML = '<div class="skel"></div><div class="skel"></div>';
  ncsAreaData(areaKey).then(function (d) {
    var mods = _lnItems(d && d.modules), cls = ncsClassify(d), prog = storeJSON("study.unitprog") || {};
    var total = _lnItems(d.problems).length;
    $("rdTitle").textContent = d.label || "NCS";
    $("rdMeta").textContent = mods.length + "개 단원 · " + total + "문항";
    $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">← NCS 영역</button>' +
      '<button class="tbtn" data-act="ncs-tb-area-open" data-k="' + esc(areaKey) + '">교재로 보기</button>' +
      '<button class="tbtn" data-act="ncs-start" data-k="' + esc(areaKey) + '" data-l="' + esc(d.label || "") + '">영역 전체 문제</button>' +
      '<button class="tbtn" data-act="rd-close">닫기</button>';
    var cards = mods.map(function (m, mi) {
      var n = (cls.groups[m.id] || []).length, pr = prog["ncs-" + areaKey + "-" + m.id];
      var pct = pr && _lnNum(pr.total) ? Math.min(100, Math.round(_lnNum(pr.solved) / _lnNum(pr.total) * 100)) : 0;
      var heads = _lnItems(m.theory).map(function (x) { return x.h || ""; }).filter(Boolean).slice(0, 3);
      return '<button class="vcard tint' + ((mi % 7) + 1) + '" data-act="ncs-unit" data-k="' + esc(areaKey) + '" data-u="' + esc(m.id) + '" style="width:100%;text-align:left">' +
        '<div class="vtop"><span class="vno">' + (mi + 1) + '단원</span><span class="corp-count">이론 ' + _lnItems(m.theory).length + '개 항목</span>' +
        '<span class="vunits">' + n + "문항</span></div>" +
        '<div class="vname">' + esc(ncsUnitTitle(m)) + "</div>" +
        (heads.length ? '<div class="corp-sum">' + esc(heads.join(" · ")) + "</div>" : "") +
        '<div class="pbar"><i style="width:' + pct + '%"></i></div>' +
        '<div class="vmeta">' + (pr ? _lnNum(pr.solved) + "문항 풂" : "시작 전") + " · 이론 읽고 바로 문제 풀기</div>" +
        '<div class="corp-open">열어보기 →</div></button>';
    }).join("");
    if (cls.groups._all.length) {
      cards += '<button class="vcard tint3" data-act="ncs-unit" data-k="' + esc(areaKey) + '" data-u="_all" style="width:100%;text-align:left">' +
        '<div class="vtop"><span class="vno">종합</span><span class="vunits">' + cls.groups._all.length + "문항</span></div>" +
        '<div class="vname">영역 종합 문제</div>' +
        '<div class="corp-sum">단원 하나로 가르기 어려운 영역 전체 유형 문제입니다.</div>' +
        '<div class="corp-open">문제 풀기 →</div></button>';
    }
    $("rdBody").innerHTML = '<div class="rd-wrap">' +
      (d.exam ? '<p class="lead" style="margin:0 0 12px">' + esc(d.exam) + "</p>" : "") +
      corpChipsHtml([mods.length + "개 단원", total + "문항", "이론 " + mods.reduce(function (a, m) { return a + _lnItems(m.theory).length; }, 0) + "개 항목"]) +
      '<div class="vgrid" style="grid-template-columns:1fr;margin-top:12px">' + cards + "</div>" +
      (_lnItems(d.techniques).length ? '<div class="sect" style="margin-top:20px"><span class="t" style="font-size:.94rem">실전 스킬</span><span class="n">' + d.techniques.length + "</span></div>" +
        _lnItems(d.techniques).map(function (tc, ti) {
          return '<details class="excard study-card"><summary><span class="exlabel">실전 스킬 ' + (ti + 1) + '</span><span class="sc-title">' + esc(busanText(tc.title || "")) + '</span><span class="sc-chev">▾</span></summary><div class="sc-body">' +
            _lnItems(tc.steps).map(function (s) { return prettyMd("### " + (s.h || "") + "\n" + (s.body || "")); }).join("") + "</div></details>";
        }).join("") : "") +
      "</div>";
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">NCS 영역을 불러오지 못했습니다.</div>'; });
}
function openNcsUnit(areaKey, unitId) {
  ncsAreaData(areaKey).then(function (d) {
    var mods = _lnItems(d && d.modules), m = null, cls = ncsClassify(d);
    mods.forEach(function (x) { if (x.id === unitId) m = x; });
    var n = (cls.groups[unitId] || []).length;
    if (!m && unitId !== "_all") { toast("단원을 찾지 못했습니다"); return; }
    openReader(m ? ncsUnitTitle(m) : "영역 종합 문제", (d.label || "NCS") + " · " + n + "문항");
    $("rdTools").innerHTML = '<button class="tbtn" data-act="ncs-area" data-k="' + esc(areaKey) + '">← 단원 목록</button>' +
      '<button class="tbtn" data-act="ncs-tb-module-open" data-k="' + esc(areaKey) + '" data-u="' + esc(unitId) + '">교재로 보기</button>' +
      '<button class="tbtn" data-act="ncs-unit-start" data-k="' + esc(areaKey) + '" data-u="' + esc(unitId) + '">이 단원 문제 ' + n + "문항</button>" +
      '<button class="tbtn" data-act="rd-close">닫기</button>';
    var theory = m ? _lnItems(m.theory) : [];
    var allText = theory.map(function (x) { return (x.h || "") + " " + (x.body || ""); }).join(" ");
    var first = theory.length ? corpSentences(String(theory[0].body || ""))[0] || "" : "";
    if (first.length > 90) first = first.slice(0, 90) + "…";
    $("rdBody").innerHTML = '<div class="rd-wrap">' +
      (first ? '<p class="lead" style="margin:0 0 10px">' + esc(first) + "</p>" : "") +
      corpChipsHtml([theory.length + "개 이론 항목", n + "문항"].concat(corpChips(allText, 4))) +
      '<div class="md ' + mdClass() + '" style="margin-top:14px">' +
      (theory.length ? theory.map(function (x) { return theorySection(x.h || "", x.body || ""); }).join("")
        : '<div class="empty">이 단원은 이론 본문이 따로 없어 문제로 바로 연습합니다.</div>') +
      "</div>" +
      '<button class="btn primary wide" data-act="ncs-unit-start" data-k="' + esc(areaKey) + '" data-u="' + esc(unitId) + '" style="margin-top:16px">이 단원 문제 ' + n + "문항 풀기</button>" +
      "</div>";
    $("rdBody").scrollTop = 0;
  }).catch(function () { toast("단원을 불러오지 못했습니다"); });
}
function startNcsUnit(areaKey, unitId) {
  ncsAreaData(areaKey).then(function (d) {
    var cls = ncsClassify(d), items = (cls.groups[unitId] || []).slice();
    if (!items.length) { toast("이 단원 문제가 없습니다"); return; }
    var m = null;
    _lnItems(d.modules).forEach(function (x) { if (x.id === unitId) m = x; });
    startRun(items.map(function (x) { x.subject = "ncs"; return x; }),
      { label: "NCS " + (d.label || "") + " · " + (m ? ncsUnitTitle(m) : "영역 종합"),
        subject: "ncs", unitId: "ncs-" + areaKey + "-" + unitId });
  }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}
function openNcsTheory() {
  openReader("NCS 모듈 이론", "영역 → 단원 순서로 읽습니다");
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  $("rdBody").innerHTML = '<div class="skel"></div><div class="skel"></div>';
  ensure("ncsIdx", api("/api/study/ncs-modules")).then(function (idx) {
    var areas = _lnItems(idx && idx.areas), tot = idx.totals || {};
    $("rdBody").innerHTML = '<div class="rd-wrap">' +
      corpChipsHtml([areas.length + "개 영역", (tot.modules || 20) + "개 단원", (tot.problems || 376) + "문항"]) +
      areas.map(function (a, ai) {
        return '<div class="sect" style="margin-top:18px"><span class="t" style="font-size:.94rem">' + esc(a.label) + '</span><span class="n">' + _lnItems(a.modules).length + "단원 · " + (a.problem_count || 0) + "문항</span></div>" +
          '<div class="vgrid" style="grid-template-columns:1fr">' + _lnItems(a.modules).map(function (m, mi) {
            return '<button class="vcard tint' + ((ai % 7) + 1) + '" data-act="ncs-unit" data-k="' + esc(a.key) + '" data-u="' + esc(m.id) + '" style="width:100%;text-align:left">' +
              '<div class="vtop"><span class="vno">' + (mi + 1) + '단원</span><span class="corp-count">이론 ' + (m.theory_count || 0) + '개 항목</span></div>' +
              '<div class="vname">' + esc(ncsUnitTitle(m)) + "</div>" +
              '<div class="corp-open">이론 읽고 문제 풀기 →</div></button>';
          }).join("") + "</div>";
      }).join("") + "</div>";
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">모듈을 불러오지 못했습니다.</div>'; });
}
var NCS_SHEET_AREA = [
  [/정보|디지털/, "information"], [/수리/, "numeracy"], [/의사소통/, "communication"],
  [/문제해결/, "problem_solving"], [/자원관리/, "resource"]
];
function ncsSheetArea(title) {
  for (var i = 0; i < NCS_SHEET_AREA.length; i++) if (NCS_SHEET_AREA[i][0].test(title || "")) return NCS_SHEET_AREA[i][1];
  return "";
}
function openNcsSheet() {
  openReader("NCS 영역별 요약", "영역 카드 → 요약 → 단원 문제");
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  ensure("ncsIdx", api("/api/study/ncs-modules")).then(function (d) {
    var sheets = _lnItems(d && d.area_sheets);
    $("rdBody").innerHTML = '<div class="rd-wrap"><div class="vgrid" style="grid-template-columns:1fr">' +
      sheets.map(function (s, i) {
        var meta = corpSecMeta({ body: s.body || "" });
        var fold = /목차|출처/.test(s.title || "");
        return '<button class="vcard tint3" data-act="ncs-sheet-open" data-idx="' + i + '" style="width:100%;text-align:left">' +
          '<div class="vtop"><span class="vno">' + (fold ? "참고" : "요약") + '</span><span class="corp-count">항목 ' + meta.paras + "개</span></div>" +
          '<div class="vname">' + esc(s.title || "") + "</div>" +
          (meta.summary ? '<div class="corp-sum">' + esc(meta.summary) + "</div>" : "") +
          corpChipsHtml(meta.chips) +
          '<div class="corp-open">열어보기 →</div></button>';
      }).join("") + "</div></div>";
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">요약을 불러오지 못했습니다.</div>'; });
}
function openNcsSheetItem(idx) {
  ensure("ncsIdx", api("/api/study/ncs-modules")).then(function (d) {
    var s = _lnItems(d.area_sheets)[idx];
    if (!s) return;
    var areaKey = ncsSheetArea(s.title);
    openReader(s.title || "영역별 요약", "NCS 영역별 요약");
    $("rdTools").innerHTML = '<button class="tbtn" data-act="ncs-sheet">← 요약 목록</button>' +
      (areaKey ? '<button class="tbtn" data-act="ncs-area" data-k="' + areaKey + '">단원·문제 보기</button>' : "") +
      '<button class="tbtn" data-act="rd-close">닫기</button>';
    var meta = corpSecMeta({ body: s.body || "" });
    $("rdBody").innerHTML = '<div class="rd-wrap">' +
      (meta.summary ? '<p class="lead" style="margin:0 0 10px">' + esc(meta.summary) + "</p>" : "") +
      corpChipsHtml([meta.paras + "개 항목"].concat(meta.chips)) +
      '<div class="md ' + mdClass() + '" style="margin-top:14px">' + mdRender(s.body || "") + "</div>" +
      (areaKey ? '<button class="btn primary wide" data-act="ncs-area" data-k="' + areaKey + '" style="margin-top:16px">이 영역 단원·문제 보러 가기</button>' : "") +
      "</div>";
    $("rdBody").scrollTop = 0;
  }).catch(function () { toast("요약을 불러오지 못했습니다"); });
}
function openPlanAll() {
  openReader("진도표", "");
  ensure("plan", api("/api/study/plan")).then(function (d) {
    $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
    $("rdBody").innerHTML = '<div class="rd-wrap"><div class="md ' + mdClass() + '"><table><thead><tr><th>날짜</th><th>일차</th><th>과목</th><th>내용</th></tr></thead><tbody>' +
      _lnItems(d.days).map(function (x) {
        return "<tr><td>" + esc(x.date) + "</td><td>" + x.day + "</td><td>" + esc(x.subject || "") + "</td><td>" + esc(x.title || "") + "</td></tr>";
      }).join("") + "</tbody></table></div></div>";
  }).catch(function () {});
}
function paintReaderList() {
  if (!wide()) return;
  var host = $("rdList"), reader = $("reader");
  if (!host || !reader) return;
  if (!reader.classList.contains("list-on")) { host.innerHTML = ""; return; }
  var sub = _lnObj(currentLib()), items = _lnItems(sub.items).filter(function (it) { return S.libScope ? it.core : true; });
  host.innerHTML = '<div class="sect" style="margin:2px 0 8px"><span class="t" style="font-size:.9rem">' + esc(SUBJECTS[S.subject] || "") + " 자료</span></div>" +
    items.map(function (it) {
      return '<button class="urow" style="padding:11px 2px" data-act="open-doc" data-rel="' + esc(it.rel || "") + '" data-ext="' + esc(it.ext || "") + '">' +
        '<span class="ub"><b style="font-size:.84rem">' + esc(it.name || "") + "</b></span></button>";
    }).join("");
}

/* 액션 */
