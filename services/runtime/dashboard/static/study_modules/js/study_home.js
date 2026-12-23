/* study_home.js — 홈 화면: 인사·통계·어제·검색·약점 Top3·FSRS 배지·복습·계획 카드
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var HOME_TTL = 45000; /* AA027: 홈 데이터 메모리 캐시 유효시간 */
function _hmCnt(x) { /* 261221-S1206A: 홈 오늘·과목·기록 개수는 깨진 값을 0으로 본다 */ var n = _hmNum(x); return isFinite(n) ? n : 0; }
function _hmNum(x) { /* 261221-S1202A: 참값·배열·16진수·뒤 글자 문자열은 홈 개수로 보지 않는다 */ var n = (typeof x === "number") ? x : (typeof x === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return isFinite(n) && n >= 0 ? Math.min(100000, Math.floor(n)) : NaN; }
function _hmStr(x) { return typeof x === "string" ? x : (typeof x === "number" && isFinite(x) ? String(x) : ""); } /* 261221-S1220A: 이어보기 경로·제목·종류는 글자일 때만, 쪽수는 정상 숫자일 때만 */
function renderTabs() {
  var subs = (S.library && S.library.subjects) || [], byKey = {};
  subs.forEach(function (s) { byKey[s.key] = s; });
  $("subjectTabs").innerHTML = ORDER.map(function (k) {
    var s = byKey[k];
    var n = s ? _hmNum(s.count) : "";
    return '<button class="tab' + (S.subject === k ? " on" : "") + '" data-act="subject" data-k="' + k + '">' +
      SUBJECTS[k] + (n !== "" && isFinite(n) ? '<span class="c">' + n + "</span>" : "") + "</button>";
  }).join("");
  var _t = $("subjectTabs");
  if (_t.scrollWidth > _t.clientWidth + 2) {
    _t.classList.add("more");
    var _on = _t.querySelector(".tab.on");
    if (_on) _on.scrollIntoView({ inline: "nearest", block: "nearest" });
  } else { _t.classList.remove("more"); }
}

/* 홈 */
function paintHomeHead() {
  var next = S.plan && (S.plan.step || S.plan.next);
  if (next) {
    $("homeTitle").textContent = next.title || "오늘의 진도";
    $("homeLead").textContent = next.note || "";
  }
  var chip = $("hDday");
  if (chip) {
    chip.hidden = false;
    chip.textContent = "필기 " + dday("2027-05-15") + " 예상";
    chip.title = "2027-05-15 (예상)";
  }
}
function renderHome(force) {
  var _now = Date.now();
  var _fresh = !force && S._homeRenderedAt && (_now - S._homeRenderedAt < HOME_TTL);
  if (!_fresh) S._homeRenderedAt = _now;
  if (!S.plan) {
    getJSONSWR(api("/api/study/plan"), {}, function (d) { S.plan = d; paintHomeHead(); paintHomePlan(); })
      .then(function (d) { S.plan = d; paintHomeHead(); paintHomePlan(); })
      .catch(function () { S.plan = { ok: false, days: [] }; paintHomeHead(); paintHomePlan(); });
  }
  if (!S.wrong) {
    getJSONSWR(api("/api/study/wrong-notes"), {}, function (d) { S.wrong = d; })
      .then(function (d) { S.wrong = d; })
      .catch(function () { S.wrong = { items: [] }; });
  }
  $("homeKicker").textContent = "오늘 · " + todayStr();
  paintHomeHead();
  $("homeQuick").innerHTML = [
    { k: "machine", i: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l9 9-9 9-9-9z"/></svg>', t: "기계 · 7권 91단원", d: "단원별로 공부" },
    { k: "ncs", i: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.2"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.2"/></svg>', t: "NCS 5영역", d: "376문항" },
    { k: "law", i: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4.5c-3 0-4.5 1.6-4.5 3.7 0 2 1.5 3.1 3.3 3.6 2 .6 3.2 1.4 3.2 3.2 0 2.2-1.7 3.5-4.2 3.5"/></svg>', t: "법령 조문", d: "336조 · 가리기" },
    { k: "interview", i: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 7h4v6a4 4 0 0 1-4 4v-2a2 2 0 0 0 2-2H7V7zm7 0h4v6a4 4 0 0 1-4 4v-2a2 2 0 0 0 2-2h-2V7z"/></svg>', t: "면접 카드", d: "상황 106 · 압박 234" },
    { k: "", act: "exm-open", i: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17"/><path d="M8.5 9.5v10"/></svg>', t: "실전 모의고사", d: "100문항 · 100분" },
    { k: "", act: "story-cards-open", i: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6h16v12H4z"/><path d="M8 10h8M8 14h5"/></svg>', t: "비유 카드", d: "명료체 핵심 30" }
  ].map(function (q) {
    return '<button class="qtile" data-act="' + (q.act || "quick") + '" data-k="' + q.k + '"><div class="i">' + q.i + '</div>' +
      '<div class="t">' + q.t + '</div><div class="d">' + q.d + "</div></button>";
  }).join("");
  var savedQuiz = storeJSON("study.resume_quiz_v1");
  var last = storeJSON("study.last");
  var lastHtml = "";
  var _sqI = savedQuiz ? _hmNum(savedQuiz.i) : NaN;
  if (savedQuiz && Array.isArray(savedQuiz.q) && savedQuiz.q.length && isFinite(_sqI) && _sqI < savedQuiz.q.length) {
    lastHtml += '<button class="continue" data-act="resume-quiz" style="margin-bottom:8px"><div class="bd">' +
      '<span class="nm">' + esc(_hmStr(savedQuiz.label) || "풀던 문제") + '</span>' +
      '<span class="mt">' + (_sqI + 1) + ' / ' + savedQuiz.q.length + '번 · 오프라인 이어풀기</span></div>' +
      '<span class="pill hl">이어풀기</span></button>';
  }
  if (last && typeof last === "object" && !Array.isArray(last) && (_hmStr(last.rel) || _hmStr(last.kind))) {
    var _rel = _hmStr(last.rel), _isDoc = !!_rel;
    var _nm = _hmStr(last.title) || (_rel ? _rel.split("/").pop() : _hmStr(last.ref));
    var _pg = _hmNum(last.page);
    var _mt = _rel ? (_rel.split("/").slice(-2).join("/") + (isFinite(_pg) && _pg > 0 ? " · " + _pg + "쪽" : "")) : _hmStr(last.meta);
    $("homeLastMeta").textContent = (function (t) {
      var dt = new Date(t);
      if (isNaN(dt.getTime())) return String(t || "").slice(5, 16).replace("T", " ");
      function p(n) { return ("0" + n).slice(-2); }
      return p(dt.getMonth() + 1) + "-" + p(dt.getDate()) + " " + p(dt.getHours()) + ":" + p(dt.getMinutes());
    })(_hmStr(last.ts));
    lastHtml += '<button class="continue" ' + (_isDoc ? 'data-act="resume"' : 'data-act="resume-recent" data-kind="' + esc(_hmStr(last.kind)) + '" data-ref="' + esc(_hmStr(last.ref)) + '"') + '><div class="bd">' +
      '<span class="nm">' + esc(_nm) + "</span>" +
      '<span class="mt">' + esc(_mt) + "</span></div>" +
      '<span class="pill hl">이어보기</span></button>';
  }
  if (lastHtml) {
    $("homeLast").innerHTML = lastHtml;
  } else {
    $("homeLastMeta").textContent = "";
    $("homeLast").innerHTML = '<div class="empty">아직 연 자료가 없습니다. 기계 탭에서 1권 1단원을 열어 보세요.</div>';
  }
  paintHomePlan();
  /* AA027: FSRS 배지(ts-fsrs 34KB 라이브러리)와 취약 단원 TOP3(API 3개)는
     첫 화면이 뜬 뒤 한가한 때 그립니다. 첫 진입 체감 속도를 위해. */
  var _idlePaint = function () {
    /* AA027: 캐시가 살아 있는 재진입에서는 FSRS 배지(ts-fsrs 34KB)를 다시 그리지 않습니다. */
    if (!_fresh) { try { paintHomeFsrsBadge(); } catch (e) {} }
    try { paintHomeWeakTop3(); } catch (e) {}
  };
  var _idleStart = function () {
    if (window.requestIdleCallback) requestIdleCallback(_idlePaint, { timeout: 2500 });
    else _idlePaint();
  };
  setTimeout(_idleStart, 250);
  paintHomeReview();
  paintHomeStats();
  paintHomeYesterday();
  paintHomeProgress();
  if (window.STUDY_TODAY) { try { STUDY_TODAY.paint(); } catch (e) {} }
}
function paintHomeProgress() {
  var host = $("homeStudyProgress");
  if (!host) return;
  getJSONFast(api("/api/study/progress"), HOME_TTL).then(function (d) {
    if (!d || !d.ok || !(d.volumes || []).length) { host.innerHTML = ""; return; }
    var t = d.today || {};
    var html = '<div class="sect"><span class="t" style="font-size:.94rem">과목별 진행률</span>' +
      '<span class="n">오늘 ' + _hmCnt(t.solved) + '문항' + (_hmCnt(t.solved) ? (' · 정답 ' + _hmCnt(t.right)) : '') + '</span></div>';
    html += d.volumes.map(function (v) {
      var pc = Math.max(0, Math.min(100, _hmCnt(v.progress)));
      var nm = v.volume + '권 ' + (v.title || '');
      return '<div style="display:flex;align-items:center;gap:10px;padding:7px 2px;border-bottom:1px solid var(--line)">' +
        '<span style="width:82px;font-weight:700;font-size:.84rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + esc(nm) + '</span>' +
        '<span class="statbar" style="flex:1"><i style="width:' + pc + '%"></i></span>' +
        '<span style="font-size:.78rem;color:var(--muted);min-width:116px;text-align:right">' + _hmCnt(v.solved) + '/' + _hmCnt(v.total) + ' · ' + _hmCnt(v.rate) + '%' + (_hmCnt(v.wrong_waiting) ? (' · 오답 ' + _hmCnt(v.wrong_waiting)) : '') + '</span></div>';
    }).join("");
    host.innerHTML = html;
  }).catch(function () { host.innerHTML = ""; });
}
function paintHomeStats() {
  var host = $("homeStats");
  if (!host) return;
  getJSONFast(api("/api/study/stats"), HOME_TTL).then(function (d) {
    if (!d || d.ok === false) { host.innerHTML = ""; return; }
    var t = d.today || {};
    var left = Math.max(0, _hmCnt(t.goal_min) - _hmCnt(t.min));
    var html = '<div class="today" style="margin-top:4px"><div class="d">' + (_hmCnt(d.streak_days) ? ('연속 ' + _hmCnt(d.streak_days) + '일째 공부 중') : '오늘부터 연속 기록을 시작해요') + '</div>' +
      '<div class="t">오늘 ' + _hmCnt(t.min) + '분 · 목표 ' + _hmCnt(t.goal_min) + '분</div>' +
      '<div class="pbar" style="margin-top:10px"><i style="width:' + Math.min(100, _hmCnt(t.pct)) + '%"></i></div>' +
      '<div class="n">' + (left ? ("목표까지 " + left + "분 남았어요") : "오늘 목표를 채웠어요") + '</div></div>';
    if ((d.subjects || []).length) {
      html += '<div class="sect"><span class="t" style="font-size:.94rem">과목별 정답률</span></div>' +
        d.subjects.map(function (s) {
          return '<div style="display:flex;align-items:center;gap:10px;padding:9px 2px;border-bottom:1px solid var(--line)">' +
            '<span style="width:52px;font-weight:700;font-size:.9rem">' + esc(s.label) + '</span>' +
            '<span class="statbar" style="flex:1"><i style="width:' + Math.min(100, _hmCnt(s.rate)) + '%"></i></span>' +
            '<span style="font-size:.84rem;color:var(--muted);min-width:86px;text-align:right">' + _hmCnt(s.rate) + '% · ' + _hmCnt(s.right) + '/' + _hmCnt(s.solved) + '</span></div>';
        }).join("");
    }
    if ((d.weak_top5 || []).length) {
      html += '<div class="sect"><span class="t" style="font-size:.94rem">제일 약한 단원 TOP 5</span><span class="n">3문항 이상 푼 단원만</span></div>' +
        d.weak_top5.map(function (w, i) {
          return '<button class="weakrow" data-act="open-unit" data-v="' + _hmCnt(w.volume) + '" data-u="' + _hmCnt(w.no) + '">' +
            '<span class="pill hl">약점 ' + (i + 1) + '</span>' +
            '<span style="flex:1;min-width:0;text-align:left"><b style="font-size:.92rem">' + esc(w.title) + '</b>' +
            '<span style="display:block;font-size:.78rem;color:var(--muted)">' + _hmCnt(w.volume) + '권 ' + _hmCnt(w.no) + '단원 · ' + _hmCnt(w.rate) + '% (' + _hmCnt(w.right) + '/' + _hmCnt(w.solved) + ')</span></span>' +
            '<span style="font-size:.86rem;font-weight:800;color:var(--err)">' + _hmCnt(w.rate) + '%</span></button>';
        }).join("");
    }
    if (!_hmCnt(d.total)) {
      html += '<p class="sm" style="margin-top:10px">아직 푼 기록이 없어요. 문제를 풀면 과목별 정답률과 약한 단원이 여기에 나와요.</p>';
    }
    host.innerHTML = html;
    var m = $("homeStatsMeta");
    if (m) m.textContent = _hmCnt(d.total) ? ("기록 " + _hmCnt(d.total) + "건") : "";
  }).catch(function () { host.innerHTML = '<p class="sm">공부 기록을 불러오지 못했어요. 기록이 없는 게 아니라 조회가 실패한 거예요. 잠시 뒤 다시 열어 주세요.</p>'; });
}
function paintHomeYesterday() {
  var host = $("homeYesterday");
  if (!host) return;
  getJSONFast(api("/api/study/recent"), HOME_TTL).then(function (d) {
    var items = (d.items || []);
    var y = new Date(); y.setDate(y.getDate() - 1);
    var ys = y.getFullYear() + "-" + ("0" + (y.getMonth() + 1)).slice(-2) + "-" + ("0" + y.getDate()).slice(-2);
    var yest = items.filter(function (x) { return x && typeof x === "object" && !Array.isArray(x) && x.date === ys && (_hmStr(x.kind) || _hmStr(x.ref)); }).slice(0, 3);
    if (!yest.length) { host.innerHTML = ""; return; }
    host.innerHTML = '<div class="sect" style="margin-top:18px"><span class="t">어제 이어보기</span><span class="n">어제 본 것</span></div>' +
      yest.map(function (x) {
        return '<button class="continue" style="margin-bottom:8px" data-act="resume-recent" data-kind="' + esc(_hmStr(x.kind)) + '" data-ref="' + esc(_hmStr(x.ref)) + '">' +
          '<div class="bd"><span class="nm">' + esc(_hmStr(x.title) || _hmStr(x.ref)) + '</span>' +
          '<span class="mt">' + esc(_hmStr(x.meta)) + '</span></div><span class="pill hl">이어보기</span></button>';
      }).join("");
  }).catch(function () { host.innerHTML = ""; });
}
function doUniSearch() {
  var q = ($("uniQ") && $("uniQ").value || "").trim();
  if (!q) { toast("찾을 말을 넣어 주세요"); return; }
  var host = $("uniRes");
  host.innerHTML = '<div class="empty">찾는 중…</div>';
  getJSON(api("/api/study/unisearch?q=" + encodeURIComponent(q)), { timeout: 8000 }).then(function (d) {
    var groups = (d && Array.isArray(d.groups)) ? d.groups.filter(function (g) { return g && typeof g === "object" && !Array.isArray(g) && Array.isArray(g.items); }) : []; /* 261221-1843A 통합검색 결과 모양이 깨지면 검색 화면이 멈추는 것 방지 */
    if (!groups.length) { host.innerHTML = '<div class="empty">딱 맞는 게 없어요. 다른 말로 찾아보세요. (예: 베르누이, 음주, 스크린도어)</div>'; return; }
    host.innerHTML = '<p class="sm" style="margin:2px">찾는 데 ' + _hmCnt(d && d.ms) + 'ms · ' + _hmCnt(d && d.count) + '건</p>' + groups.map(function (g) {
      return '<div class="sect" style="margin-top:14px"><span class="t" style="font-size:.94rem">' + esc(g.label) + '</span><span class="n">' + g.items.length + '</span></div>' +
        g.items.map(function (it) { return uniRowHtml(it); }).join("");
    }).join("");
  }).catch(function () { host.innerHTML = '<div class="err">검색에 실패했어요. 다시 눌러 주세요.</div>'; });
}
function uniRowHtml(it) {
  if (!it || typeof it !== "object" || Array.isArray(it)) return "";
  var act = "";
  if (it.type === "unit") { act = 'data-act="open-unit" data-v="' + esc(_hmStr(it.volume)) + '" data-u="' + esc(_hmStr(it.no)) + '"'; }
  else if (it.type === "concept") { act = 'data-act="concept-open" data-id="' + esc(it.id) + '"'; }
  else if (it.type === "law") { act = 'data-act="law-article" data-act-id="' + esc(it.act) + '" data-no="' + esc(it.no) + '"'; }
  else if (it.type === "ncs") { act = 'data-act="ncs-area" data-k="' + esc(it.area) + '"'; }
  else if (it.type === "interview") { act = 'data-act="iv-open" data-id="' + esc(it.id) + '" data-k="' + esc(it.kind) + '"'; }
  else if (it.type === "corp") { act = 'data-act="corp-sec" data-idx="' + esc(_hmStr(it.idx)) + '"'; }
  else if (it.type === "qbank") { act = 'data-act="uni-qbank" data-q="' + esc(_hmStr(it.title).slice(0, 24)) + '"'; }
  else if (it.type === "file") { act = 'data-act="uni-file" data-path="' + esc(it.path || "") + '"'; }
  return '<button class="urow" ' + act + '><span class="ub"><b>' + esc(it.title || "") + '</b>' +
    '<span>' + esc(it.sub || "") + (it.snippet ? " · " + esc(it.snippet) : "") + '</span></span></button>';
}
function paintHomeWeakTop3() {
  var host = $("homeWeakTop3");
  if (!host) return;
  var SUBJ_5 = { law: "철도법", machine: "기계", driving: "운전이론", corp: "부교공·운전", ncs: "NCS", safety: "안전" };
  function inferSubjLabel(it) {
    var sec = String(it.section || "");
    if (/안전|사고|비상|방호/.test(sec)) return "안전";
    if (/운전|열차|신호|제동|속도/.test(sec)) return "운전이론";
    if (/철도|법|령|규칙|규정/.test(sec)) return "철도법";
    return SUBJ_5[it.subject] || SUBJECTS[it.subject] || it.subject || "기타";
  }
  Promise.all([
    getJSONFast(api("/api/study/weakness"), HOME_TTL).catch(function () { return null; }),
    getJSONFast(api("/api/study/wrong-notes"), HOME_TTL).catch(function () { return { items: [] }; }),
    getJSONFast(api("/api/study/stats"), HOME_TTL).catch(function () { return { weak_top5: [] }; })
  ]).then(function (res) {
    var weakRes = res[0];
    var wItems = (res[1] && res[1].items) || [];
    var sWeak = (res[2] && res[2].weak_top5) || [];
    var map = {};
    wItems.forEach(function (it) {
      var sLbl = inferSubjLabel(it);
      var sec = String(it.section || it.source || "일반").trim() || "일반";
      var key = sLbl + "::" + sec;
      if (!map[key]) map[key] = { subj: sLbl, unit: sec, count: 0, weight: 0, rate: null };
      map[key].count += 1;
      map[key].weight += (_hmNum(it.wrong_count) || 1);
    });
    sWeak.forEach(function (w) {
      var sLbl = SUBJ_5[w.subject] || w.subject || "기타";
      var unit = String(w.title || (w.volume + "권 " + w.no + "단원"));
      var key = sLbl + "::" + unit;
      var _sv = _hmNum(w.solved), _rt = _hmNum(w.right), _diff = (isFinite(_sv) && isFinite(_rt) && _sv > _rt) ? _sv - _rt : 1;
      if (!map[key]) map[key] = { subj: sLbl, unit: unit, count: _diff, weight: _diff, rate: w.rate };
      else map[key].rate = w.rate;
    });
    var top3 = Object.keys(map).map(function (k) { return map[k]; })
      .sort(function (a, b) {
        if (b.weight !== a.weight) return b.weight - a.weight;
        return b.count - a.count;
      }).slice(0, 3);
    if (!top3.length && weakRes && Array.isArray(weakRes.top3) && weakRes.top3.length) {
      top3 = weakRes.top3.map(function (w) {
        return { subj: SUBJ_5[w.subject] || SUBJECTS[w.subject] || w.subject || "기타", unit: w.section || "일반", count: _hmNum(w.count) || 1, weight: _hmNum(w.wrong_count) || _hmNum(w.count) || 1, rate: null };
      });
    }
    if (!top3.length) {
      host.innerHTML = '<div class="weak-card"><div class="wc-hd"><b>🎯 5과목 취약 단원 TOP 3</b><span>철도법·기계·운전이론·NCS·안전</span></div>' +
        '<div class="empty" style="padding:8px 0">누적 오답이 쌓이면 약한 단원 TOP 3를 자동으로 추천해 드려요.</div></div>';
      return;
    }
    host.innerHTML = '<div class="weak-card"><div class="wc-hd"><b>🎯 5과목 취약 단원 TOP 3</b><span>철도법·기계·운전이론·NCS·안전</span></div>' +
      top3.map(function (x, i) {
        var meta = x.subj + " · 오답 " + x.count + "문항 (누적 " + x.weight + "회)" + (x.rate !== null ? " · 정답률 " + x.rate + "%" : "");
        return '<button type="button" class="weak-row" data-act="nav" data-view="wrong">' +
          '<span class="wr-rk">' + (i + 1) + '</span>' +
          '<span class="wr-bd"><div class="wr-t">' + esc(x.unit) + '</div><div class="wr-s">' + esc(meta) + '</div></span>' +
          '<span class="wr-go">복습 →</span></button>';
      }).join("") + '</div>';
  }).catch(function () { host.innerHTML = ""; });
}
function paintHomeFsrsBadge() {
  var host = $("homeFsrsBadge");
  if (!host) return;
  try {
    var fsrs = window.StudyFsrs || (window.initStudyFsrs && window.initStudyFsrs({ api: api("/api/study/wrong-notes") }));
    if (!fsrs || typeof fsrs.refresh !== "function" || typeof fsrs.summary !== "function") {
      host.innerHTML = "";
      return;
    }
    fsrs.refresh().then(function (list) {
      var sum = fsrs.summary(list || []);
      if (!sum || !_hmCnt(sum.due)) { host.innerHTML = ""; return; }
      var sub = _hmCnt(sum.overdue) ? ("밀린 " + _hmCnt(sum.overdue) + "문항 포함 · 전체 오답 " + _hmCnt(sum.total) + "문항") : ("전체 오답 " + _hmCnt(sum.total) + "문항 중 지금 복습 추천");
      host.innerHTML = '<button type="button" class="fsrs-badge" data-act="nav" data-view="wrong">' +
        '<span class="fb-main"><div>🧠 FSRS 망각곡선 · <b>오늘 꼭 볼 오답 ' + _hmCnt(sum.due) + '문항</b></div>' +
        '<div class="fb-sub">' + esc(sub) + '</div></span>' +
        '<span class="fb-cta">복습하기 →</span></button>';
    }).catch(function () { host.innerHTML = ""; });
  } catch (e) {
    host.innerHTML = "";
  }
}
function paintHomeReview() {
  var host = $("homeReview");
  if (!host) return;
  getJSONFast(api("/api/study/today-review"), HOME_TTL).then(function (d) {
    var n = (d.items || []).length;
    if (!n) { host.innerHTML = ""; return; }
    host.innerHTML = '<button class="today" style="width:100%;text-align:left" data-act="today-review">' +
      '<div class="d">오늘 딱 5분 복습</div>' +
      '<div class="t">' + n + '문항 · 틀린 것부터 가볍게</div>' +
      '<div class="n">' + (["오답노트에서 골랐어요. 5분이면 끝나요.", "전공은 ★1~★2를 다 맞히면 35점이 나와요.", "법령 개정(26.12.17 음주 0.02%/0.03%) 꼭 챙기세요.", "NCS는 모르는 계산 붙잡지 말고 다음 문제로 넘어가세요.", "면접은 두괄식 + 안전 제일 원칙으로 답하세요.", "부교공 핵심가치: 공헌·소통·열정·혁신·신뢰!"][Math.floor(Math.random()*6)]) + '</div>' +
      '<div style="margin-top:14px"><span class="btn primary sm" style="border-radius:6px">바로 풀기</span></div></button>';
  }).catch(function () { host.innerHTML = ""; });
}
function paintHomePlan() {
  if (!S.plan) { $("homePlan").innerHTML = '<div class="empty">진도 정보를 불러오는 중…</div>'; return; }
  var cur = S.plan && (S.plan.step || S.plan.next);
  if (!cur) { $("homePlan").innerHTML = '<div class="empty">진도 정보를 불러오지 못했습니다.</div>'; return; }
  $("homePlanMeta").textContent = cur.date ? (cur.date + " · " + dday(cur.date)) : (cur.order ? cur.order + "번째 순서" : "");
  $("homePlan").innerHTML = '<div class="today"><div class="d">' + (cur.order ? cur.order + "번째 순서" : "다음 순서") + " · " + esc(cur.subject || "") + "</div>" +
    '<div class="t">' + esc(cur.title || "") + "</div>" +
    '<div class="n">' + esc(cur.note || "") + "</div>" +
    '<div style="display:flex;gap:8px;margin-top:16px"><button class="btn primary sm" data-act="plan-jump" data-k="' + esc(cur.subject || "") + '">그날 교재 열기</button></div></div>';
}

/* 자료실 */
