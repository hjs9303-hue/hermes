/* study_library.js — 자료실: 목록 불러오기·정리·렌더·허브·단원 목록
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
function _libArr(x) { return Array.isArray(x) ? x.filter(function (v) { return !!v && typeof v === "object"; }) : []; }
function _libObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : {}; }
function _libStr(x) { return typeof x === "string" ? x : ""; }
function _libNum(x, dflt) { var n = (typeof x === "number") ? x : ((typeof x === "string" && /^\d+(\.\d+)?$/.test(x.trim())) ? Number(x.trim()) : NaN); return isFinite(n) && n > 0 ? Math.floor(n) : (dflt || 0); } /* 261221-1547A 16진·지수·참값·배열 개수가 엉뚱하게 보임 방지 */
function _libPct(done, total) { done = _libNum(done); total = _libNum(total); return total ? Math.max(0, Math.min(100, Math.round(done / total * 100))) : 0; }
function loadLibrary(force) {
  var url = api("/api/study/library") + (force ? "?refresh=1" : "");
  return getJSONSWR(url, {}, function (d) {
      if (force) return;
      S.library = d;
      renderTabs();
      if (S.view === "hub" && S.seg === "library") renderLib();
    })
    .then(function (d) { S.library = d; })
    .catch(function (e) { S.library = { ok: false, error: String((e && e.message) || e), subjects: [] }; })
    .then(function () { renderTabs(); if (S.view === "hub" && S.seg === "library") renderLib(); });
}
function currentLib() {
  var subs = _libArr(_libObj(S.library).subjects);
  for (var i = 0; i < subs.length; i++) if (subs[i].key === S.subject) return subs[i];
  return { items: [], count: 0, core_count: 0 };
}
var LIB_HIDE = /교차검증|조사|보고|백업|\.bak|진도표|md5|색인|목차|디버그|임시|tmp/i;

function curateItem(it) {
  if (!it || typeof it !== "object") return null;
  var n = _libStr(it.name);
  if (LIB_HIDE.test(n)) return null;
  if (/올인원/.test(n)) return { k: "allinone", title: "기계일반 올인원 기본서", sub: "1~7권 합본", order: 1 };
  var m = n.match(/기본서[\s_]*([1-7])권/);
  if (m) return { k: "vol" + m[1], title: m[1] + "권 기본서", sub: (["", "기계재료", "기계공작법", "재료역학", "열역학", "유체역학", "기계설계", "유압기기"])[Number(m[1])], order: 10 + Number(m[1]) };
  if (/단권화/.test(n)) return { k: "dan", title: "단권화 요약집", sub: "90단원 압축", order: 2 };
  if (/모의고사|봉투/.test(n)) return { k: "mock", title: "실전 모의고사 · 문제은행", sub: "타이머 연습", order: 4 };
  if (/스킬북/.test(n)) return { k: "ncs-skill", title: "NCS 스킬북", sub: "시간단축 실전", order: 5 };
  if (/NCS|직업기초|ncs/i.test(n)) return { k: "ncs", title: "NCS 교재", sub: "", order: 6 };
  if (/관계법령|법령|철도사업법/.test(n)) return { k: "law", title: "관계법령 교재", sub: "", order: 7 };
  if (/면접/.test(n)) return { k: "iv", title: "면접 교재", sub: "", order: 8 };
  if (/OX|함정|암기카드/.test(n)) return { k: "ox", title: "OX · 함정 카드", sub: "", order: 9 };
  if (/요점정리|정리/.test(n)) return { k: "sum", title: "요점 정리", sub: "", order: 11 };
  return { k: "ref", title: "", sub: "", order: 99 };
}

function onLibQ() {
  var el = $("libQ");
  S.libQ = el ? el.value : "";
  renderLib();
}
function clearLibQ() {
  S.libQ = "";
  var el = $("libQ");
  if (el) el.value = "";
  renderLib();
}

function renderLib() {
  var sub = currentLib(), all = _libArr(sub.items), host = $("libList");
  if (!host) return;
  var q = String(S.libQ || "").trim().toLowerCase();
  if (q) {
    all = all.filter(function (it) {
      var c = curateItem(it) || {};
      var hay = (_libStr(it.name) + " " + (c.title || "") + " " + (c.sub || "")).toLowerCase();
      return hay.indexOf(q) >= 0;
    });
  }
  var _scope = $("libScope");
  if (_scope) _scope.textContent = S.libScope ? "핵심만" : "전체 " + _libNum(sub.count);
  if (!S.library) { host.innerHTML = '<div class="empty">자료를 불러오는 중…</div>'; return; }
  var qEl = $("libQ");
  if (qEl && qEl.value !== String(S.libQ || "")) qEl.value = String(S.libQ || "");
  if (S.library.ok === false) { host.innerHTML = '<div class="err">자료를 불러오지 못했습니다.</div>'; return; }
  if (!all.length) {
    host.innerHTML = q
      ? '<div class="empty">"' + esc(String(S.libQ || "")) + '" 로는 찾지 못했어요. 다른 말로 찾아보세요.</div>'
      : '<div class="empty">표시할 자료가 없습니다.</div>';
    return;
  }

  var groups = {}, rest = [];
  all.forEach(function (it) {
    var c = curateItem(it);
    if (c === null) return;
    if (c.k === "ref" || !c.title) { rest.push(it); return; }
    var g = groups[c.k] || (groups[c.k] = { meta: c, items: [] });
    g.items.push(it);
  });
  var keys = Object.keys(groups).sort(function (a, b) { return groups[a].meta.order - groups[b].meta.order; });
  var html = "";
  /* AA034: 과목별 교재로 바로 가기 */
  html += '<div class="sect"><span class="t" style="font-size:.92rem">과목별 교재로 보기</span><span class="n">단원별 교재</span></div>' +
    '<div style="display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px">' +
    [["machine", "기계 단원 교재"], ["ncs", "NCS 교재"], ["law", "법령 교재"], ["interview", "면접 교재"], ["corp", "부교공 교재"]].map(function (x) {
      return '<button class="btn sm soft" data-act="subject-tb" data-k="' + x[0] + '">' + x[1] + "</button>";
    }).join("") + "</div>";

  // 즐겨찾기
  var favRel = Array.isArray(getFavs()) ? getFavs() : [], favs = [];
  all.forEach(function (it) { if (favRel.indexOf(it.rel) >= 0) favs.push(it); });
  if (favs.length) {
    html += '<div class="sect"><span class="t" style="font-size:.92rem">★ 즐겨찾기</span><span class="n">' + favs.length + "</span></div>";
    html += favs.map(function (it) {
      return '<div class="lrow"><button class="lmain" data-act="open-doc" data-rel="' + esc(it.rel) + '" data-ext="' + esc(it.ext) + '">' +
        '<span class="bd"><span class="nm">' + esc((curateItem(it) || {}).title || _libStr(it.name).replace(/\.(pdf|md|txt)$/i, "")) + '</span>' +
        '<span class="mt">' + esc((curateItem(it) || {}).sub || "") + '</span></span><span class="pill hl">열기</span></button>' +
        '<button class="star on" data-act="fav" data-rel="' + esc(it.rel) + '"><svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2.6l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.4l-5.8 3.1 1.1-6.5L2.6 9.4l6.5-.9z"/></svg></button></div>';
    }).join("");
  }

  html += '<div class="sect"><span class="t" style="font-size:.92rem">교재</span><span class="n">' + keys.length + "종</span></div>";
  html += keys.map(function (k) {
    var g = groups[k], m = g.meta;
    // 아이패드 판을 우선, 없으면 A4/PDF
    var primary = g.items.filter(function (x) { return /아이패드/.test(_libStr(x.name)); })[0] ||
                  g.items.filter(function (x) { return /A4/.test(_libStr(x.name)); })[0] ||
                  g.items.filter(function (x) { return _libStr(x.ext).toLowerCase() === "pdf"; })[0] || g.items[0];
    var chips = [];
    if (g.items.some(function (x) { return /아이패드/.test(_libStr(x.name)); })) chips.push("아이패드");
    if (g.items.some(function (x) { return /A4/.test(_libStr(x.name)); })) chips.push("A4");
    if (g.items.some(function (x) { return _libStr(x.ext).toLowerCase() === "pdf"; })) chips.push("PDF");
    if (g.items.length > 1) chips.push(g.items.length + "종");
    var isMd = _libStr(primary.ext).toLowerCase() === "md" || _libStr(primary.ext).toLowerCase() === "txt";
    return '<div class="lrow"><button class="lmain" data-act="open-doc" data-rel="' + esc(primary.rel) + '" data-ext="' + esc(primary.ext) + '">' +
      '<span class="bd"><span class="nm">' + esc(m.title) + '</span>' +
      '<span class="mt">' + esc(m.sub || "") + (chips.length ? " · " + chips.join(" · ") : "") + '</span></span>' +
      '<span class="pill' + (isMd ? " hl" : "") + '">' + (isMd ? "읽기" : "열기") + "</span></button>" +
      '<button class="star' + (isFav(primary.rel) ? " on" : "") + '" data-act="fav" data-rel="' + esc(primary.rel) + '">' + (isFav(primary.rel) ? '<svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2.6l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.4l-5.8 3.1 1.1-6.5L2.6 9.4l6.5-.9z"/></svg>' : '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.6l2.9 5.9 6.5.9-4.7 4.6 1.1 6.5L12 17.4l-5.8 3.1 1.1-6.5L2.6 9.4l6.5-.9z"/></svg>') + "</button></div>";
  }).join("");

  // 기타 원본 자료 (접힘)
  if (rest.length) {
    html += '<details class="rest"><summary>기타 원본 자료 보기 (' + rest.length + ")</summary>" +
      rest.map(function (it) {
        return '<div class="lrow"><button class="lmain" data-act="open-doc" data-rel="' + esc(it.rel) + '" data-ext="' + esc(it.ext) + '">' +
          '<span class="bd"><span class="nm">' + esc(_libStr(it.name).replace(/\.(pdf|md|txt)$/i, "")) + '</span>' +
          '<span class="mt">' + esc(_libStr(it.folder).split("/").slice(-1)[0] || "") + '</span></span>' +
          '<span class="pill">' + esc(_libStr(it.ext).toUpperCase()) + "</span></button></div>";
      }).join("") + "</details>";
  }
  html += '<details class="rest" id="goodnotesDrawer"><summary>아내 굿노트 요약집 (보조 요약 서랍)</summary><div id="goodnotesBody"><div class="empty">불러오는 중…</div></div></details>';
  host.innerHTML = html || (q
    ? '<div class="empty">"' + esc(String(S.libQ || "")) + '" 로는 찾지 못했어요. 다른 말로 찾아보세요.</div>'
    : '<div class="empty">표시할 자료가 없습니다.</div>');
  loadGoodnotesDrawer(q);
}

function loadGoodnotesDrawer(q) {
  var box = $("goodnotesBody");
  if (!box) return;
  function _render(d) {
    var b = $("goodnotesBody");
    if (!b) return;
    var items = _libArr(_libObj(d).items);
    if (q) {
      items = items.filter(function (it) {
        var hay = (_libStr(it.name) + " " + _libStr(it.folder) + " " + _libStr(it.subject) + " " + _libStr(it.excerpt)).toLowerCase();
        return hay.indexOf(q) >= 0;
      });
    }
    var sumEl = document.querySelector("#goodnotesDrawer > summary");
    if (sumEl) sumEl.textContent = "아내 굿노트 요약집 · " + items.length + "종 (보조 요약 서랍)";
    if (!items.length) {
      b.innerHTML = '<div class="empty">표시할 굿노트 요약이 없습니다.</div>';
      return;
    }
    b.innerHTML = items.map(function (it) {
      var title = _libStr(it.name).replace(/\.pdf$/i, "");
      var lines = Array.isArray(it.summary_lines) ? it.summary_lines.slice(0, 8) : [];
      return '<details style="margin:6px 0;padding:8px 10px;border:1px solid var(--line,#e5e2da);border-radius:10px;background:var(--card,#fff)">' +
        '<summary style="cursor:pointer;font-weight:700;font-size:.88rem">[' + esc(_libStr(it.subject || "NCS")) + '] ' + esc(title) + '</summary>' +
        '<div style="margin-top:6px;font-size:.82rem;color:var(--muted,#6b675e)">폴더: ' + esc(_libStr(it.folder)) + ' · ' + _libNum(it.chars) + '자</div>' +
        (lines.length ? '<ul style="margin:6px 0 0;padding-left:18px;font-size:.84rem;line-height:1.5">' + lines.map(function (ln) { return '<li>' + esc(ln) + '</li>'; }).join("") + '</ul>' : '') +
        '</details>';
    }).join("");
  }
  if (S.goodnotes) { _render(S.goodnotes); return; }
  fetch(api("/static/study_modules/data/study_goodnotes_summary.json"))
    .then(function (r) { return r.ok ? r.json() : { items: [] }; })
    .then(function (d) { S.goodnotes = d; _render(d); })
    .catch(function () { var b = $("goodnotesBody"); if (b) b.innerHTML = '<div class="empty">굿노트 요약을 불러오지 못했습니다.</div>'; });
}

/* 허브 */
function renderHub() {
  $("hubLib").hidden = S.seg !== "library";
  $("hubTop").hidden = S.seg === "library";
  $("hubBody").hidden = S.seg === "library";
  if (S.seg === "library") { renderLib(); return; }
  $("hubTop").innerHTML = "";
  $("hubBody").innerHTML = '<div class="skel"></div><div class="skel"></div>';
  if (S.subject === "machine") renderMachineHub();
  else if (S.subject === "ncs") renderNcsHub();
  else if (S.subject === "law") renderLawHub();
  else if (S.subject === "corp") renderCorpHub();
  else if (S.subject === "my_notes") { if (typeof renderMyNotesHub === "function") renderMyNotesHub(); }
  else renderInterviewHub();
}
function ensure(key, url) {
  if (S[key]) return Promise.resolve(S[key]);
  /* AA027: 30일 프로젝트·홈이 이미 받은 주소(units·plan 등)는 공용 캐시에서 재사용합니다. */
  var _p = (typeof getJSONFast === "function") ? getJSONFast(url, 60000) : getJSON(url);
  return _p.then(function (d) { S[key] = d; return d; });
}

function renderMachineHub() {
  var prog = _libObj(storeJSON("study.unitprog"));
  ensure("units", api("/api/study/units")).then(function (d) {
    if (S.seg !== "study" || S.subject !== "machine") return;
    var vols = _libArr(_libObj(d).volumes), totalUnits = _libNum(_libObj(_libObj(d).totals).units, 91);
    $("hubTop").innerHTML = '<div class="kicker">기계일반</div>' +
      '<h1 class="h1" style="margin-top:4px">7권 ' + totalUnits + "단원</h1>" +
      '<p class="lead" style="margin-top:8px">권을 고르고 단원을 열면, 핵심 → 본문 → 핵심 개념 → 확인문제까지 이어집니다.</p>' +
      '<div class="strip"><button class="btn sm primary" data-act="major-random">랜덤 20문항</button>' +
      '<button class="btn sm soft" data-act="mock-20">모의고사 20문항·20분</button>' +
      '<button class="btn sm soft" data-act="mock-40">모의고사 40문항·40분</button>' +
      '<button class="btn sm soft" data-act="major-rounds" id="btnRounds">기출 회차</button>' +
      '<button class="btn sm soft" data-act="ox-hub">OX 260 · 함정 30</button>' +
      '<button class="btn sm soft" data-act="seg-lib">교재 · PDF</button></div>';
    ensure("majorIdx", api("/api/study/major-questions")).then(function (md) {
      var b = $("btnRounds");
      if (b && _libObj(md).totals) b.textContent = "기출 회차 · " + _libNum(_libObj(_libObj(md).totals).practice_610, 610) + "문항";
    }).catch(function () {});
    $("hubBody").innerHTML = '<div class="vgrid">' + vols.map(function (v) {
      var done = 0;
      _libArr(v.units).forEach(function (u) { if (prog[u.id]) done++; });
      var pct = _libPct(done, v.unit_count);
      return '<button class="vcard tint' + v.volume + '" data-act="volume" data-v="' + v.volume + '">' +
        '<div class="vtop"><span class="vno">' + v.volume + '권</span><span class="vunits">' + _libNum(v.unit_count) + "단원</span></div>" +
        '<div class="vname">' + esc(v.title || VOL_NAMES[v.volume] || "") + "</div>" +
        '<div class="pbar"><i style="width:' + pct + '%"></i></div>' +
        '<div class="vmeta">' + (_libNum(v.check_total) ? "확인 " + _libNum(v.check_total) + "문항 · " : "") + (done ? done + "단원 완료" : "시작 전") + "</div>" +
        "</button>";
    }).join("") + "</div>";
  }).catch(function (e) {
    $("hubBody").innerHTML = '<div class="err">단원 목록을 불러오지 못했습니다: ' + esc(e.message || e) + "</div>";
  });
}

function renderUnits() {
  if (!S.volume) { setView("hub"); return; }
  var prog = _libObj(storeJSON("study.unitprog")), v = null, vols = _libArr(_libObj(S.units).volumes);
  for (var i = 0; i < vols.length; i++) if (String(vols[i].volume) === String(S.volume)) v = vols[i];
  if (!v) { setView("hub"); return; }
  S.curVolume = v;
  $("uvTitle").textContent = v.volume + "권 " + (v.title || "");
  $("uvMeta").textContent = _libNum(v.unit_count) + "단원 · 확인 " + _libNum(v.check_total) + "문항";
  $("unitList").innerHTML = _libArr(v.units).map(function (u) {
    var p = _libObj(prog[u.id]), pct = _libPct(p.solved, p.total);
    return '<div class="urow">' +
      '<button style="flex:1;min-width:0;display:flex;align-items:center;gap:14px;border:0;background:transparent;text-align:left;font:inherit;color:inherit;cursor:pointer" data-act="unit" data-v="' + v.volume + '" data-u="' + esc(u.no) + '">' +
      '<span class="uno">' + ("0" + u.no).slice(-2) + "</span>" +
      '<span class="ub"><b>' + esc(u.title || "") + "</b><span>이론 " + _libNum(u.sections) + " · 핵심 " + _libNum(u.jinri) + " · 확인 " + _libNum(u.check_count) + "</span></span>" +
      '<span class="uprog"><i style="width:' + pct + '%"></i></span></button>' +
      '<button class="btn sm soft" data-act="unit-tb-open" data-v="' + v.volume + '" data-u="' + esc(u.no) + '" style="flex:0 0 auto">교재로 보기</button></div>';
  }).join("") || '<div class="empty">단원 정보가 없습니다.</div>';
}

/* 단원 집중 */
