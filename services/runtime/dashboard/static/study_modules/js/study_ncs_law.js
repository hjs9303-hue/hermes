/* study_ncs_law.js — NCS 허브·법령 허브·복습 카드·법령 비교 카드·법령 학습
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
function _nlArr(x){return Array.isArray(x)?x.filter(function(v){return v&&typeof v==="object"&&!Array.isArray(v);}):[];}
function _nlObj(x){return x&&typeof x==="object"&&!Array.isArray(x)?x:{};}
function _nlStr(x){return typeof x==="string"?x:"";}
function _nlNum(x){/* 261221-S1179A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */var n=(typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN);return isFinite(n)&&n>0?Math.floor(n):0;}
function renderNcsHub() {
  ensure("ncsIdx", api("/api/study/ncs-modules")).then(function (d) {
    if (typeof S === "undefined" || !S || S.seg !== "study" || S.subject !== "ncs") return;
    d = _nlObj(d); var areas = _nlArr(d.areas), tot = _nlObj(d.totals);
    var unitTotal = areas.reduce(function (a, x) { return a + _nlArr(x.modules).length; }, 0);
    var prog = {}; try { prog = _nlObj(storeJSON("study.unitprog")); } catch (e) { prog = {}; }
    $("hubTop").innerHTML = '<div class="kicker">NCS</div><h1 class="h1" style="margin-top:4px">5대 영역 ' + unitTotal + "단원</h1>" +
      '<p class="lead" style="margin-top:8px">영역을 고르고 단원을 열면, 이론 요약 → 핵심 숫자 → 단원 문제까지 이어집니다.</p>' +
      corpChipsHtml([areas.length + "개 영역", unitTotal + "개 단원", (_nlNum(tot.problems) || 376) + "문항", "영역 전체 풀기 가능"]);
    $("hubBody").innerHTML = '<div class="exm-card" style="margin:12px 0"><h3>2027 NCS 개편</h3><p>의사소통·수리·문제해결·자원관리 네 영역 모듈을 보강했어요. 자원관리는 시간관리 중심으로 자기관리에 흡수되고, 디지털·AI 활용이 새로 생겨요.</p><p><b>부산교통공사 적용 여부는 아직 확인 안 됨</b>이라 기존 문제는 그대로 두고 병행해서 봐 주세요.</p></div>' + '<div class="vgrid">' + areas.map(function (a, ai) {
      var mods = _nlArr(a.modules), solved = 0;
      mods.forEach(function (m) { var pr = _nlObj(prog["ncs-" + a.key + "-" + m.id]); solved += Math.min(_nlNum(pr.solved), _nlNum(pr.total)); });
      var _pc = _nlNum(a.problem_count);
      var pct = _pc ? Math.max(0, Math.min(100, Math.round(solved / _pc * 100))) : 0;
      return '<button class="vcard tint' + ((ai % 7) + 1) + '" data-act="ncs-area" data-k="' + esc(a.key || "") + '">' +
        '<div class="vtop"><span class="vno">' + esc(a.label) + '</span><span class="vunits">' + mods.length + "단원</span></div>" +
        '<div class="vname">' + _pc + '문항</div>' +
        '<div class="pbar"><i style="width:' + pct + '%"></i></div>' +
        '<div class="vmeta">' + esc(a.exam || "") + (solved ? " · " + solved + "문항 풂" : " · 시작 전") + "</div></button>";
    }).join("") + "</div>" +
      '<div class="strip"><button class="btn sm primary" data-act="ncs-textbook">NCS 교재로 보기</button><button class="btn sm soft" data-act="ncs-theory">모듈 이론</button>' +
      '<button class="btn sm soft" data-act="ncs-sheet">영역별 요약</button><button class="btn sm soft" data-act="aa012-mock" data-k="ncs">모의 문제 영역별 276</button></div>';
  }).catch(function () { $("hubBody").innerHTML = '<div class="err">NCS 데이터를 불러오지 못했습니다.</div>'; });
}

/* 법령 */
function renderLawHub() {
  Promise.all([ensure("lawIdx", api("/api/study/law-acts")), ensure("lawStudy", api("/api/study/law-study"))]).then(function (res) {
    var d = _nlObj(res && res[0]), ls = _nlObj(res && res[1]);
    if (typeof S === "undefined" || !S || S.seg !== "study" || S.subject !== "law") return;
    var acts = _nlArr(d.acts), amd = _nlArr(d.amendments);
    (function () {
      var units = _nlArr(ls.units).filter(function (u) { return u.key !== "etc"; });
      var cards = units.map(function (u) {
        var act = null;
        for (var i = 0; i < acts.length; i++) if (acts[i].id === u.key) act = acts[i];
        return '<button class="vcard tint3" data-act="law-study" data-k="' + esc(u.key) + '">' +
          '<div class="vtop"><span class="vno">법령 교재</span></div>' + /* 261221-STUDY-UI-CLEAN1: 항목/장/단원 숫자 3중 중복·동일 설명 반복 제거 */
          '<div class="vname">' + esc(_nlStr(u.title).replace(/^\d+\.\s*/, "")) + "</div>" +
          corpChipsHtml([_nlNum(u.section_count) + "개 단원"].concat(act ? [_nlNum(act.article_count) + "조"] : [])) +
          '<div class="corp-open">법령 교재로 보기 →</div></button>';
      }).join("");
      var artTotal = acts.reduce(function (a, x) { return a + _nlNum(x.article_count); }, 0);
      var secTotal = units.reduce(function (a, x) { return a + _nlNum(x.section_count); }, 0);
      $("hubTop").innerHTML = '<div class="kicker">법령</div>' +
        '<h1 class="h1" style="margin-top:4px">관계법령 교재</h1>' +
        '<p class="lead" style="margin-top:8px">조문을 통째로 읽지 않습니다. 단원별 요약 → 빈출 숫자 → 2026·2027 개정 → OX 순서로 공부합니다.</p>' +
        corpChipsHtml([units.length + "개 법령", secTotal + "개 단원", artTotal + "조", "개정 " + amd.length + "건", "법령 OX 80문항"]);
      $("hubBody").innerHTML = '<div class="vgrid" style="grid-template-columns:1fr">' + cards + "</div>" +
        '<div class="strip"><button class="btn sm primary" data-act="law-study" data-k="law_intro">법령 교재로 보기</button>' +
        '<button class="btn sm soft" data-act="law-study" data-k="amend">개정 ' + amd.length + "건</button>" +
        '<button class="btn sm soft" data-act="law-diff">개정 비교 카드</button>' +
        '<button class="btn sm soft" data-act="law-ox">법령 OX 80</button>' +
        '<button class="btn sm soft" data-act="law-traps">법령 함정 목록</button>' +
        '<button class="btn sm soft" data-act="law-search-open">조문 원문 검색(336조)</button><button class="btn sm soft" data-act="aa012-mock" data-k="law">모의 문제 단원별 234</button></div>' +
        '<p class="sm" style="margin:14px 2px 0">조문 원문은 공부하다 궁금할 때만 — 위 버튼에서 찾아봅니다.</p>';
    })();
  }).catch(function () { $("hubBody").innerHTML = '<div class="err">법령 데이터를 불러오지 못했습니다.</div>'; });
}

function openReviewCards(items) {
  items = _nlArr(items);
  if (typeof openReader !== "function" || typeof $ !== "function" || !$("rdTools") || !$("rdBody")) return;
  openReader("오늘 5분 복습", items.length + "문항 · 정답 확인");
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  $("rdBody").innerHTML = '<div class="rd-wrap">' + items.map(function (it, i) {
    return '<div class="excard"><span class="exlabel">복습 ' + (i + 1) + " · " + esc(_nlStr(it.section)) + "</span>" +
      '<div class="md">' + prettyMd(_nlStr(it.q)) + "</div>" +
      "<details><summary>정답 · 해설 보기</summary><div class=\"md\"><p><b>정답 " + esc(_nlStr(it.a)) + "</b></p>" +
      prettyMd(_nlStr(it.why) || "해설이 저장되어 있지 않습니다.") + "</div></details></div>";
  }).join("") + "</div>";
}

var LAW_DIFF_CARDS = [
  { law: "철도안전법", exam: "in", art: "제41조제3항제1호", eff: "2026-12-17",
    title: "여객승무원 음주 판단 기준 변경",
    before: "혈중알코올농도 0.02% 이상 (제4호~제6호만 0.03%)",
    after: "운전·관제(1·2호) 0.02% / 여객승무원·점검정비 포함 제3호~제7호 0.03%",
    point: "여객승무원(3호)이 0.02% → 0.03% 집단으로 이동" },
  { law: "철도안전법", exam: "in", art: "제41조제4항·제79조의2제1항", eff: "2026-12-17",
    title: "음주측정방해행위 금지 및 처벌",
    before: "측정 불응: 2년 이하 징역 또는 2천만 원 이하 벌금 (방해행위 규정 없음)",
    after: "측정 불응·방해행위: 1년 이상 5년 이하 징역 또는 500만 원 이상 2천만 원 이하 벌금",
    point: "하한형(1년/500만 원) 신설 및 술 더 마시기·의약품 사용 금지" },
  { law: "철도안전법", exam: "in", art: "제79조의2제2항", eff: "2026-12-17",
    title: "음주 업무 3단계 차등 벌칙 신설",
    before: "일률 3년 이하 징역 또는 3천만 원 이하 벌금 (제79조제2항제5호 삭제)",
    after: "0.2%↑: 2~5년 / 0.08~0.2%: 1~2년 / 0.02(0.03)~0.08%: 1년↓ (직군별 벌금 차등)",
    point: "농도 3구간 × 직군 2갈래(운전·관제 vs 제3~7호) 세분화" },
  { law: "철도안전법", exam: "in", art: "제80조제1항·제2항", eff: "2026-12-17",
    title: "음주·약물 10년 내 재범 가중처벌",
    before: "재범 가중처벌 규정 없음",
    after: "벌금 이상 형 확정일로부터 10년 내 재범 시 상한 6년·벌금 4천만 원까지 가중",
    point: "형 실효자 및 법 시행 전 확정자도 시행 후 재범 시 적용" },
  { law: "철도안전법", exam: "in", art: "제41조제5항·제82조제2항", eff: "2026-12-17",
    title: "운영자 즉시 신고 의무 및 미신고 과태료",
    before: "신고 의무 및 미신고 과태료 규정 없음",
    after: "수사기관 즉시 신고 의무 · 미신고/거짓신고 500만 원 이하 과태료 (1회 150/2회 300/3회 450만)",
    point: "시행령 별표 횟수별 과태료 + 철도특별사법경찰대장 위임" },
  { law: "철도안전법", exam: "in", art: "제45조의2·제82조제4항", eff: "2026-12-17",
    title: "보호지구(30m) 타인 토지 출입·일시사용",
    before: "신설 조문 (규정 없음)",
    after: "출입 3일 전 통지, 일시사용 사전동의, 일출전·일몰후 승낙없이 담장 토지 출입금지 · 거부시 100만 원↓ 과태료(30/60/90만)",
    point: "3일 전 통지 vs 사전동의 구분 주의" },
  { law: "철도안전법", exam: "in", art: "제5조제2항제9호", eff: "2026-12-17",
    title: "철도안전 종합계획 기재사항 추가",
    before: "기후변화 영향·대응방안 항목 없음",
    after: "제9호 '철도안전 관련 기후변화의 영향 및 대응방안' 신설 (기존 9호는 10호로)",
    point: "선지 출제 빈출: 종합계획에 기후변화 대응 포함" },
  { law: "철도안전법", exam: "out", art: "제39조의3제1항제6호", eff: "2027-06-17",
    title: "선로 영상기록장치 설치·운영 의무",
    before: "사고 우려 선로 영상기록장치 의무 없음",
    after: "안전사고 우려 선로에 영상기록장치 설치(시행 후 6년 이내) — 단, 2027.6.17 시행",
    point: "2027년 5월 예상 필기시험일 기준 아직 시행 전(시험범위 제외)" },
  { law: "도시철도법", exam: "in", art: "시행령 제28조(제36500호)", eff: "2026-07-07",
    title: "도시철도망 구축계획 승인 권한 위임",
    before: "국토교통부장관이 승인·변경승인·고시",
    after: "대도시권광역교통위원회(대광위)로 위임 (부산·울산권 등 6개 대도시권)",
    point: "제28조제1항제1호 신설, 기존 기본계획은 제1호의2로 이동" },
  { law: "지방공기업법", exam: "in", art: "제63조의7제6항(제21672호)", eff: "2026-05-19",
    title: "채용·승진 비위행위자 취소 효력 소급",
    before: "합격·승진·임용 취소 처분의 효력 발생 시점 불분명",
    after: "합격·승진·임용 당시로 소급하여 효력 발생 명시",
    point: "소급효 명문화 (2026-05-19 시행)" },
  { law: "지방공기업법", exam: "in", art: "제2조(제20868호)", eff: "2026-01-01",
    title: "지방공기업 적용 대상 사업 확대",
    before: "신·재생에너지 및 내항 정기 여객운송사업 미포함",
    after: "신에너지·재생에너지 기술개발·발전·보급 사업 + 내항 정기 여객운송사업 추가",
    point: "궤도·도시철도사업은 기존부터 적용 대상" }
];

function openLawDiffCards(filter) {
  filter = filter || "all";
  if (["all", "in", "out", "철도안전법", "도시철도법", "지방공기업법"].indexOf(filter) < 0) return; /* 261221-2105C 정해진 구분 아니면 카드 전부 사라짐 방지 */
  var list = LAW_DIFF_CARDS.filter(function (c) {
    if (filter === "all") return true;
    if (filter === "in" || filter === "out") return c.exam === filter;
    return c.law === filter;
  });
  openReader("2026~2027 법령 개정 비교 카드", "원문대조 검증 · " + list.length + "건");
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  var filters = [
    { k: "all", l: "전체 (" + LAW_DIFF_CARDS.length + ")" },
    { k: "철도안전법", l: "철도안전법" },
    { k: "도시철도법", l: "도시철도법" },
    { k: "지방공기업법", l: "지방공기업법" },
    { k: "in", l: "시험범위 (26.12.17)" },
    { k: "out", l: "시행전 제외 (27.6.17)" }
  ];
  var fHtml = '<div class="strip" style="margin-bottom:14px">' + filters.map(function (f) {
    return '<button class="btn sm ' + (filter === f.k ? "primary" : "soft") + '" data-act="law-diff-filter" data-f="' + esc(f.k) + '">' + esc(f.l) + "</button>";
  }).join("") + "</div>";
  var cHtml = list.map(function (c) {
    /* 261221-STUDY-LAW1: 시험범위 개정 카드에 최신 개정 배지 (STUDY_LAW_BADGE_V1=0 OFF) */
    var _lawOff = false;
    try { _lawOff = window.STUDY_LAW_BADGE_V1 === 0 || window.STUDY_LAW_BADGE_V1 === "0" || localStorage.getItem("STUDY_LAW_BADGE_V1") === "0"; } catch (e) {}
    var badge = (!_lawOff && c.exam !== "out" ? '<span class="tag" data-law-badge="STUDY-LAW1" style="background:#fdeee7;color:#c24b27;font-weight:700">최신 개정</span>' : "") + (c.exam === "out"
      ? '<span class="tag" style="background:rgba(217,119,6,.14);color:#b45309">2027.6.17 시행(시험제외)</span>'
      : '<span class="tag" style="background:rgba(16,185,129,.14);color:#047857">' + esc(c.eff) + " 시행</span>");
    return '<details class="excard study-card" style="margin-bottom:12px"><summary><span class="sc-title">' + esc(busanText(c.title)) + '</span><span class="sc-chev">▾</span></summary><div class="sc-body">' +
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px">' +
      '<span class="exlabel">' + esc(c.law) + " · " + esc(c.art) + "</span>" + badge + "</div>" +
      '<div style="font-weight:700;font-size:15px;margin-bottom:8px">' + esc(c.title) + "</div>" +
      '<div style="display:grid;grid-template-columns:1fr;gap:6px;font-size:13px;line-height:1.5">' +
      '<div style="padding:8px 10px;border-radius:8px;background:rgba(148,163,184,.12)"><b style="color:var(--muted)">개정 전</b><br>' + esc(c.before) + "</div>" +
      '<div style="padding:8px 10px;border-radius:8px;background:rgba(37,99,235,.09);border-left:3px solid #2563eb"><b style="color:#1d4ed8">개정 후 (핵심)</b><br>' + esc(c.after) + "</div>" +
      '<div style="font-size:12px;color:var(--muted);padding-top:2px">💡 <b>시험 포인트:</b> ' + esc(c.point) + "</div>" +
      "</div></div></details>";
  }).join("");
  $("rdBody").innerHTML = '<div class="rd-wrap">' + fHtml + cHtml + "</div>";
}

function openLawStudy(key, secIdx) {
  key = _nlStr(key);
  if (typeof openReader !== "function" || typeof $ !== "function" || !$("rdBody")) return;
  openReader("법령 교재", "");
  $("rdBody").innerHTML = '<div class="empty">불러오는 중…</div>';
  var _lc = (typeof S !== "undefined" && S ? _nlObj(S.lawUnitCache) : {})[key];
  var _lp = _lc ? Promise.resolve(_lc) : getJSON(api("/api/study/law-study?unit=" + encodeURIComponent(key))).then(function (dd) {
    if (typeof S !== "undefined" && S) (S.lawUnitCache = _nlObj(S.lawUnitCache))[key] = dd; return dd;
  });
  _lp.then(function (d) {
    var u = _nlObj(_nlObj(d).unit), secs = _nlArr(u.sections);
    var title = (_nlStr(u.title) || "법령").replace(/^\d+\.\s*/, "");
    $("rdTitle").textContent = title;
    if (typeof secIdx === "number" && secs[secIdx]) {
      var sec = secs[secIdx];
      $("rdMeta").textContent = (secIdx + 1) + " / " + secs.length + " · " + (sec.title || "");
      $("rdTools").innerHTML = '<button class="tbtn" data-act="law-unit-toc" data-k="' + esc(key) + '">← 단원 목록</button>' +
        '<button class="tbtn" data-act="law-study-ox">OX 80제</button>' +
        '<button class="tbtn" data-act="law-rel-unit" data-t="' + esc(sec.title || "") + '">관련 단원</button>' +
        '<button class="tbtn" data-act="rd-close">닫기</button>';
      var nav = '<div style="display:flex;justify-content:space-between;gap:8px;margin-top:20px;padding-top:14px;border-top:1px solid var(--line,#e8e4dc)">' +
        (secIdx > 0 ? '<button class="btn sm soft" data-act="law-unit-sec" data-k="' + esc(key) + '" data-idx="' + (secIdx - 1) + '">← 이전 장</button>' : '<span></span>') +
        (secIdx < secs.length - 1 ? '<button class="btn sm primary" data-act="law-unit-sec" data-k="' + esc(key) + '" data-idx="' + (secIdx + 1) + '">다음 장 →</button>' : '<span></span>') +
        '</div>';
      $("rdBody").innerHTML = '<div class="rd-wrap" data-law-toc-key="' + esc(key) + '"><div class="md ' + mdClass() + '"><h2>' + esc(sec.title || "") + '</h2>' + mdRender(sec.body || "") + '</div>' + nav + '</div>';
    } else if (secIdx === "all" || secs.length <= 1) {
      $("rdMeta").textContent = secs.length + "개 단원 · 전체 보기";
      $("rdTools").innerHTML = (secs.length > 1 ? '<button class="tbtn" data-act="law-unit-toc" data-k="' + esc(key) + '">← 목차</button>' : '') +
        '<button class="tbtn" data-act="law-study-ox">OX 80제</button>' +
        '<button class="tbtn" data-act="law-search-open">조문 원문</button>' +
        '<button class="tbtn" data-act="rd-close">닫기</button>';
      var html = '<div class="rd-wrap"><div class="md ' + mdClass() + '">';
      secs.forEach(function (sec) { html += "<h2>" + esc(_nlStr(sec.title)) + "</h2>" + mdRender(_nlStr(sec.body)); });
      html += "</div></div>";
      $("rdBody").innerHTML = html;
    } else {
      $("rdMeta").textContent = secs.length + "개 단원 · 볼 단원을 고르세요";
      $("rdTools").innerHTML = '<button class="tbtn" data-act="law-unit-all" data-k="' + esc(key) + '">전체 펼쳐보기</button>' +
        '<button class="tbtn" data-act="law-study-ox">OX 80제</button>' +
        '<button class="tbtn" data-act="law-search-open">조문 원문</button>' +
        '<button class="tbtn" data-act="rd-close">닫기</button>';
      var items = secs.map(function (sec, idx) {
        var preview = _nlStr(sec.body).replace(/[#|>`\-]/g, " ").replace(/\*/g, "").replace(/\s+/g, " ").trim().slice(0, 56);
        var isPractice = /확인문제|해설|난이도/.test(_nlStr(sec.title));
        var bdg = isPractice ? '<span style="margin-left:6px;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;background:#EAF0F7;color:#3D5A80">연습</span>'
          : (sec.badge ? '<span style="margin-left:6px;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:700;' + (sec.badge === "개정" ? 'background:#fdeee7;color:#c24b27' : 'background:#e8f5ee;color:#1f6f4a') + '">' + (sec.badge === "개정" ? "26·27 개정" : "★ 빈출") + '</span>' : '');
        return '<button class="uitem" data-act="law-unit-sec" data-k="' + esc(key) + '" data-idx="' + idx + '" style="width:100%;text-align:left;display:flex;align-items:center;gap:12px;padding:14px 14px;margin-bottom:8px;background:var(--card,#fff);border:1px solid var(--line,#e8e4dc);border-radius:12px;cursor:pointer">' +
          '<span class="uno" style="min-width:28px;font-weight:700;color:var(--accent,#D97757)">' + String(idx + 1).padStart(2, "0") + '</span>' +
          '<span style="flex:1;min-width:0"><div style="font-weight:700;font-size:15px;color:var(--ink,#1f1e1c);margin-bottom:3px">' + esc(sec.title || ("단원 " + (idx + 1))) + bdg + '</div>' +
          '<div style="font-size:12.5px;color:var(--muted,#6e6a61);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + esc(preview) + '</div></span></button>';
      }).join("");
      $("rdBody").innerHTML = '<div class="rd-wrap"><p class="sm" style="margin:0 0 10px">연습 표시가 있는 줄은 조문 뒤에 바로 풀어보는 문제예요. 순서는 그대로예요.</p>' + items + '</div>';
    }
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">법령 교재를 불러오지 못했습니다.</div>'; });
}
/* 면접 */


/* AA012: 자료 9개 모의 문제를 영역·단원별로 풀기 (정답·보기 깨끗한 것만, 겹친 것 제외)
   NCS 276문항(5영역) · 법령 234문항(4단원). 채점·해설·오답 저장은 기존 풀이 화면(startRun) 그대로. */
var _aa012MockCache = null;
function _aa012MockData() {
  if (_aa012MockCache) return Promise.resolve(_aa012MockCache);
  return getJSON(api("/static/study_modules/data/study_mock_units.json")).then(function (d) {
    _aa012MockCache = _nlObj(d); return _aa012MockCache;
  });
}
function _aa012MockOpen(subject) {
  var isNcs = subject !== "law";
  openReader(isNcs ? "NCS 모의 문제" : "법령 모의 문제", "영역·단원별로 골라 풀기");
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  $("rdBody").innerHTML = '<div class="skel"></div><div class="skel"></div>';
  _aa012MockData().then(function (d) {
    var items = _nlArr(isNcs ? _nlObj(d).ncs : _nlObj(d).law), groups = Object.create(null), order = [];
    items.forEach(function (x) {
      var sec = _nlStr(x.section) || "기타";
      if (!groups[sec]) { groups[sec] = 0; order.push(sec); }
      groups[sec]++;
    });
    $("rdMeta").textContent = order.length + (isNcs ? "개 영역 · " : "개 단원 · ") + items.length + "문항";
    $("rdBody").innerHTML = '<div class="rd-wrap">' +
      '<p class="lead" style="margin:0 0 12px">기존 단원 문제와 겹치는 것은 빼고, 정답과 보기가 또렷한 모의 문제만 모았습니다. 틀리면 오답노트에 저장됩니다.</p>' +
      '<div class="vgrid" style="grid-template-columns:1fr">' + order.map(function (sec, i) {
        return '<button class="vcard tint' + ((i % 7) + 1) + '" data-act="aa012-mock-start" data-k="' + (isNcs ? "ncs" : "law") + '" data-s="' + esc(sec) + '" style="width:100%;text-align:left">' +
          '<div class="vtop"><span class="vno">' + esc(sec) + '</span><span class="vunits">' + groups[sec] + '문항</span></div>' +
          '<div class="corp-open">문제 풀기 →</div></button>';
      }).join("") + '</div></div>';
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">모의 문제를 불러오지 못했습니다.</div>'; });
}
function _aa012MockStart(subject, section) {
  _aa012MockData().then(function (d) {
    var items = _nlArr(subject === "law" ? _nlObj(d).law : _nlObj(d).ncs).filter(function (x) { return (_nlStr(x.section) || "기타") === section; });
    if (!items.length) { toast("이 단원 문제가 없습니다"); return; }
    startRun(items.map(function (x) { return Object.assign({}, x); }),
      { label: (subject === "law" ? "법령 모의 · " : "NCS 모의 · ") + section,
        subject: subject, unitId: "aa012-" + subject + "-" + section });
  }).catch(function () { toast("모의 문제를 불러오지 못했습니다"); });
}
