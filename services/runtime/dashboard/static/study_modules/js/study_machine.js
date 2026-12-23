/* study_machine.js — 기계 허브: 단원 집중 화면·도해 그림·본문·확인문제 시작
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
function _mcArr(x){return Array.isArray(x)?x.filter(function(v){return v&&typeof v==="object"&&!Array.isArray(v);}):[];}
function _mcObj(x){return x&&typeof x==="object"&&!Array.isArray(x)?x:{};}
function _mcStr(x){return typeof x==="string"?x:"";}
function _mcNum(x){var n=(typeof x==="number")?x:((typeof x==="string"&&/^\d+(\.\d+)?$/.test(x.trim()))?Number(x.trim()):NaN);return isFinite(n)&&n>0?Math.floor(n):0;} /* 261221-1547B 16진·지수·참값·배열 개수가 엉뚱하게 보임 방지 */
var DIAG_IDS = ["proptree", "lattice", "solidify", "ironcarb", "heattreat", "phase", "phase_diagram",
  "crystal", "cooling", "stress", "beam", "mohr", "pump", "valve", "gear", "bearing"];

function diagramFigure(id, caption, name) {
  return '<figure class="diagram"><img src="' + api("/static/diagrams/" + encodeURIComponent(id) + ".png") + '" alt="' +
    esc(caption || id) + '" loading="lazy" onerror="this.closest(\'figure\').style.display=\'none\'">' +
    (caption ? "<figcaption>" + esc(caption) + "</figcaption>" : "") + "</figure>";
}

/* AA034: 상자와 화살표 도식 — 좋은 것 초록·나쁜 것 빨강·보통 회색, 상자 한 칸은 제목+한 줄 */
function flowHtml(flow) {
  if (!flow || typeof flow !== "object" || !Array.isArray(flow.chains) || !flow.chains.length) return "";
  function tone(t) { return t === "good" ? "ff-good" : (t === "bad" ? "ff-bad" : "ff-n"); }
  var h = '<div class="flowfig"><div class="ff-t">' + esc(flow.title || "") + "</div>";
  flow.chains.forEach(function (ch) {
    h += '<div class="ff-row">' + _mcArr(ch).map(function (b) {
      return '<span class="ff-box ' + tone(b.tone) + '"><b>' + esc(b.t || "") + "</b>" +
        (b.d ? "<i>" + esc(b.d) + "</i>" : "") + "</span>";
    }).join('<span class="ff-ar" aria-hidden="true">→</span>') + "</div>";
  });
  if (flow.note) h += '<div class="ff-note">' + esc(flow.note) + "</div>";
  return h + "</div>";
}
function tbFigureHtml(f) {
  if (!f) return "";
  if (f.flow) return flowHtml(f.flow);
  if (f.name) return diagramFigure(f.name, f.caption || "", f.name);
  return "";
}

function bodyHtml(md, figures) {
  var all = _mcArr(figures).filter(function (f) { return (typeof f.name === "string" && f.name) || f.flow; });
  var figs = all.filter(function (f) { return typeof f.name === "string" && f.name; });
  var topFlows = all.filter(function (f) { return f.flow; }).map(tbFigureHtml).join("");
  var src = String(md || "");
  if (!figs.length) return topFlows + mdRender(src);
  var pat = figs.map(function (f) { return f.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }).join("|");
  var re = new RegExp("(?:^|\\n)[ \\t]*(" + pat + ")[ \\t]*(?=\\n|$)", "g");
  var cleanSrc = src.replace(re, "");
  var figHtml = topFlows + '<div class="fig-top" style="margin:6px 0 14px">' + figs.map(function (f) {
    return diagramFigure(f.name, f.caption || "", f.name);
  }).join("") + '</div>';
  return figHtml + mdRender(cleanSrc);
}

function openUnit(vol, no) {
  layer($("focus"), true);
  $("fcKicker").textContent = vol + "권 · " + no + "단원";
  $("fcTitle").textContent = "여는 중…";
  $("fcBody").innerHTML = '<div class="skel"></div><div class="skel"></div>';
  $("fcBottom").innerHTML = "";
  getJSON(api("/api/study/units?volume=" + vol + "&unit=" + encodeURIComponent(no)))
    .then(function (d) {
      d = _mcObj(d); var u = _mcObj(d.unit);
      $("fcKicker").textContent = vol + "권 · " + (u.no || no) + "단원 · " + (VOL_NAMES[vol] || "");
      $("fcTitle").textContent = u.title || "";
      S.curUnit = { vol: vol, no: no, title: _mcStr(u.title), kw: Array.isArray(d.keywords) ? d.keywords : (Array.isArray(u.keywords) ? u.keywords : []),
        tb: { vol: vol, no: no, title: _mcStr(u.title), summary: _mcStr(u.summary), body_md: _mcStr(d.body_md), key_points: _mcArr(d.key_points), figures: _mcArr(d.figures) } };
      var html = '<div class="fc-wrap">';
      var kps = _mcArr(d.key_points);
      var leadTxt = _mcStr(u.summary).trim();
      var firstKp = kps.length ? String(kps[0].md || "").replace(/\*\*/g, "").trim() : "";
      if (leadTxt && firstKp.indexOf(leadTxt.slice(0, 24)) < 0) html += '<p class="lead">' + esc(leadTxt) + "</p>";
      kps.forEach(function (k) {
        html += '<div class="callout"><div class="cl">' + esc(k.label || "핵심") + "</div>" + mdRender(k.md || "") + "</div>";
      });
      if (_mcStr(d.body_md)) html += '<details class="study-card"><summary><span class="sc-title">이론 본문</span><span class="sc-chev">▾</span></summary><div class="sc-body prose">' + bodyHtml(busanText(d.body_md), d.figures || []) + "</div></details>";
      else if (!kps.length) html += '<div class="empty">이 단원 본문이 아직 준비되지 않았습니다. 교재 PDF를 열어 보세요.</div>';
      _mcArr(d.figures).forEach(function (f) {
        if ((typeof f.name !== "string" || !f.name) || f.flow) return;
        var inBody = new RegExp("(^|\\n)\\s*" + f.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s+").test(String(d.body_md || ""));
        if (!inBody) html += diagramFigure(f.name, f.caption || "", f.name);
      });
      var jr = _mcArr(d.jinri);
      if (jr.length) {
        html += '<div class="sect"><span class="t" style="font-size:.94rem">핵심 개념</span><span class="n">' + jr.length + "</span></div>";
        html += jr.map(function (j) {
          return '<button class="jrow" data-act="concept-open" data-id="' + esc(j.concept_id || j.id || "") + '">' +
            '<span class="jt">' + esc(j.title || "") + "</span>" +
            (j.status ? '<span class="pill">' + esc(j.status) + "</span>" : "") + "</button>";
        }).join("");
      }
      html += '<div id="fcJinri"></div>';
      html += "</div>";
      $("fcBody").innerHTML = html;
      $("fcBody").innerHTML += memoBoxHtml("unit:v" + vol + "-u" + no);
      loadMemoInto("unit:v" + vol + "-u" + no);
      logRecent("unit", "v" + vol + "-u" + no, u.title || "", vol + "권 " + no + "단원");
      saveLast({ kind: "unit", ref: "v" + vol + "-u" + no, title: u.title || "", meta: vol + "권 " + no + "단원" });
      $("fcBody").scrollTop = 0;
      var checkCount = (_mcArr(d.checks).length || _mcNum(u.check_count));
      $("fcBottom").innerHTML = '<button class="btn soft" data-act="focus-close">목록</button>' +
        '<button class="btn soft" data-act="unit-textbook">교재로 보기</button>' +
        (checkCount ? '<button class="btn primary" data-act="unit-check" data-v="' + vol + '" data-u="' + esc(no) + '">확인문제 ' + checkCount + "문항 풀기</button>"
          : '<button class="btn primary" data-act="unit-concept" data-v="' + vol + '" data-u="' + esc(no) + '">개념 더 보기</button>') +
        '<button class="btn soft" data-act="unit-law">관련 법령</button>';
      paintJinriUnitBlock(vol, no);
      if (S.autoTb) { S.autoTb = false; openUnitTextbook("brief"); }
    })
    .catch(function (e) {
      var _fb = $("fcBody"); if (_fb) _fb.innerHTML = '<div class="err">단원을 불러오지 못했습니다: ' + esc((e && e.message) || e || "") + "</div>";
    });
}
function closeFocus() { layer($("focus"), false); }

function startVolumeChecks(vol) {
  getJSON(api("/api/study/major-questions?volume=" + vol)).then(function (d) {
    var items = _mcArr(_mcObj(d).items).map(function (x) { x.subject = "machine"; return x; });
    if (!items.length) { toast("확인문제가 없습니다"); return; }
    startRun(items, { label: vol + "권 확인문제", subject: "machine" });
  }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}
function startUnitChecks(vol, no) {
  getJSON(api("/api/study/major-questions?volume=" + vol + "&unit=" + encodeURIComponent(no))).then(function (d) {
    var items = _mcArr(_mcObj(d).items).map(function (x) { x.subject = "machine"; return x; });
    if (!items.length) { toast("이 단원 확인문제가 없습니다"); return; }
    startRun(items, { label: vol + "권 " + no + "단원 확인문제", subject: "machine", unitId: "v" + vol + "-u" + no });
  }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}

/* ── AA034: 단원별 이웃(이전·다음) 찾기 ── */
function unitNavList() {
  var out = [], vols = _mcArr(typeof S !== "undefined" && S && S.units ? S.units.volumes : []);
  vols.forEach(function (v) {
    _mcArr(v.units).forEach(function (u) { out.push({ vol: v.volume, no: u.no, title: _mcStr(u.title) }); });
  });
  return out;
}
function unitByRef(vol, no) {
  var list = unitNavList();
  for (var i = 0; i < list.length; i++) if (String(list[i].vol) === String(vol) && String(list[i].no) === String(no)) return { cur: list[i], prev: list[i - 1] || null, next: list[i + 1] || null, i: i };
  return null;
}
function openUnitNeighbor(vol, no, dir, autoTb) {
  function go() {
    var nb = unitByRef(vol, no);
    var t = nb && (dir > 0 ? nb.next : nb.prev);
    if (!t) { toast(dir > 0 ? "마지막 단원입니다" : "첫 단원입니다"); return; }
    closeReader();
    if (autoTb) S.autoTb = true;
    openUnit(t.vol, t.no);
  }
  if (S.units && S.units.volumes) { go(); return; }
  getJSON(api("/api/study/units")).then(function (d) { S.units = d; go(); }).catch(function () { toast("단원 목록을 불러오지 못했습니다"); });
}

/* ── AA034: 기계의 진리 문제 연동 (단원별 키워드 매칭, 정적 JSON 두 개) ── */
var JINRI_IDX_URL = api("/static/study_modules/data/study_unit_jinri_index.json");
var JINRI_DATA_URL = api("/static/study_modules/data/study_unit_jinri.json");
function jinriIndex() {
  if (window.__aa034JinriIdx) return Promise.resolve(window.__aa034JinriIdx);
  return getJSON(JINRI_IDX_URL).then(function (d) { window.__aa034JinriIdx = d; return d; });
}
function jinriData() {
  if (window.__aa034JinriData) return Promise.resolve(window.__aa034JinriData);
  return getJSON(JINRI_DATA_URL).then(function (d) { window.__aa034JinriData = d; return d; });
}
function jinriUnitList(uid) {
  return jinriData().then(function (d) { return _mcArr(_mcObj(_mcObj(d).units)[uid]); });
}
function paintJinriUnitBlock(vol, no) {
  var uid = "v" + vol + "-u" + no;
  jinriIndex().then(function (ix) {
    var host = $("fcJinri");
    if (!host) return;
    var n = _mcNum(_mcObj(_mcObj(ix).counts)[uid]);
    if (!n) { host.innerHTML = ""; return; }
    host.innerHTML = '<div class="sect" style="margin-top:20px"><span class="t" style="font-size:.94rem">기계의 진리 문제</span><span class="n">' + n + '문항 연동</span></div>' +
      '<button class="btn soft wide" data-act="jinri-unit-list" data-uid="' + esc(uid) + '">이 단원 기계의 진리 문제 ' + n + '문항 보기 →</button>';
  }).catch(function () {});
}
function jinriSourceLine(it, uid) {
  it = _mcObj(it); uid = _mcStr(uid);
  var c = _mcObj(typeof S !== "undefined" && S ? S.curUnit : null);
  var volNo = uid ? uid.replace(/^v(\d+)-u(.+)$/, "$1권 $2단원") : "";
  var parts = [];
  if (volNo) parts.push(volNo);
  if (c.title && uid && ("v" + c.vol + "-u" + c.no) === uid) parts.push(c.title);
  if (it.book) parts.push(it.book);
  if (it.chapter) parts.push(it.chapter);
  if (it.page) parts.push("p." + it.page);
  if (it.no) parts.push(it.no + "번");
  return parts.join(" · ");
}
function openJinriUnitList(uid) {
  openReader("기계의 진리 문제", "단원 연동 문제");
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  $("rdBody").innerHTML = '<div class="skel"></div><div class="skel"></div>';
  jinriUnitList(uid).then(function (arr) {
    arr = _mcArr(arr);
    var u = (typeof S !== "undefined" && S && S.curUnit && ("v" + S.curUnit.vol + "-u" + S.curUnit.no) === uid) ? S.curUnit : null;
    $("rdTitle").textContent = (u ? u.title : "기계의 진리 문제");
    $("rdMeta").textContent = arr.length + "문항 · 기계의 진리에서 이 단원에 붙는 문제";
    if (!arr.length) { $("rdBody").innerHTML = '<div class="rd-wrap"><div class="empty">이 단원에 연동된 기계의 진리 문제가 없습니다.</div></div>'; return; }
    $("rdBody").innerHTML = '<div class="rd-wrap">' +
      '<p class="sm" style="margin:0 0 10px">출처는 책·장·쪽·번 순서입니다. 누르면 그 문제의 해설을 보고, 바로 풀 수도 있습니다.</p>' +
      '<button class="btn primary wide" data-act="jinri-unit-solve" data-uid="' + esc(uid) + '" style="margin-bottom:12px">연동 ' + arr.length + "문항 한 번에 풀기</button>" +
      arr.map(function (it, i) {
        return '<button class="urow" data-act="jinri-open" data-uid="' + esc(uid) + '" data-id="' + esc(it.id) + '" style="width:100%;text-align:left">' +
          '<span class="uno">' + ("0" + (i + 1)).slice(-2) + '</span>' +
          '<span class="ub"><b>' + esc(String(it.q || "").slice(0, 78)) + '</b>' +
          '<span>' + esc(jinriSourceLine(it, uid)) + '</span></span>' +
          '<span class="chk">' + esc(it.answer || "") + '</span></button>';
      }).join("") + "</div>";
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">기계의 진리 문제를 불러오지 못했습니다.</div>'; });
}
function jinriFind(uid, id) {
  return jinriUnitList(uid).then(function (arr) {
    arr = _mcArr(arr);
    for (var i = 0; i < arr.length; i++) if (String(arr[i].id) === String(id)) return arr[i];
    return null;
  });
}
function openJinriQuestion(uid, id) {
  jinriFind(uid, id).then(function (it) {
    if (!it) { toast("문제를 찾지 못했습니다"); return; }
    openReader("기계의 진리 · " + (it.book || ""), jinriSourceLine(it, uid));
    $("rdTools").innerHTML = '<button class="tbtn" data-act="jinri-unit-list" data-uid="' + esc(uid) + '">← 단원 문제</button>' +
      '<button class="tbtn" data-act="rd-close">닫기</button>';
    var html = '<div class="rd-wrap">' +
      '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px"><span class="pill">' + esc(jinriSourceLine(it, uid)) + '</span>' +
      '<span class="pill hl">정답 ' + esc(it.answer || "") + '</span></div>' +
      '<div class="md ' + mdClass() + '">' + mdRender(it.q || "") + '</div>' +
      '<div style="margin-top:10px">' + (Array.isArray(it.choices) ? it.choices.filter(function (c) { return typeof c === "string" || typeof c === "number"; }) : []).map(function (c) {
        return '<div style="padding:8px 10px;border:1px solid var(--line,#e8e4dc);border-radius:10px;margin-bottom:6px">' + esc(c) + "</div>";
      }).join("") + "</div>" +
      (it.explain ? '<details open style="margin-top:12px"><summary style="font-weight:700;cursor:pointer">해설 보기</summary><div class="md ' + mdClass() + '" style="margin-top:8px">' + mdRender(it.explain) + "</div></details>" : "") +
      '<div style="display:flex;gap:8px;margin-top:16px;flex-wrap:wrap">' +
      '<button class="btn primary" data-act="jinri-solve-one" data-uid="' + esc(uid) + '" data-id="' + esc(it.id) + '">이 문제 풀기</button>' +
      '<button class="btn soft" data-act="jinri-unit-list" data-uid="' + esc(uid) + '">← 단원 문제 목록</button></div></div>';
    $("rdBody").innerHTML = html;
    $("rdBody").scrollTop = 0;
  }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}
function startJinriRun(uid, arr, label) {
  arr = _mcArr(arr);
  if (!arr.length) { toast("연동된 문제가 없습니다"); return; }
  var u = (typeof S !== "undefined" && S && S.curUnit && ("v" + S.curUnit.vol + "-u" + S.curUnit.no) === uid) ? S.curUnit : null;
  var items = arr.map(function (it) {
    return { id: it.id, q: _mcStr(it.q), choices: Array.isArray(it.choices) ? it.choices : [], a: it.answer || "", explain: _mcStr(it.explain),
      source: jinriSourceLine(it, uid), subject: "machine", section: u ? u.title : (it.book || "기계의 진리"), kind: "mc" };
  });
  startRun(items, { label: label || ("기계의 진리 · " + (u ? u.title : "단원 연동")), subject: "machine", unitId: uid });
}
function startJinriUnit(uid) {
  jinriUnitList(uid).then(function (arr) { startJinriRun(uid, arr); }).catch(function () { toast("문제를 불러오지 못했습니다"); });
}
function startJinriOne(uid, id) {
  jinriFind(uid, id).then(function (it) { if (it) startJinriRun(uid, [it], "기계의 진리 · " + (it.source || "한 문제")); }).catch(function () {});
}

/* ── AA034: 교재 여러 스타일 (핵심 요약 / 상세 본문 / 도식·비교) ── */
var TB_STYLES = [["brief", "핵심 요약"], ["full", "상세 본문"], ["diagram", "도식·비교"]];
var _tbStyleCur = "brief";
function openUnitTextbook(style) {
  var c = S.curUnit;
  if (!c || !c.tb) { toast("먼저 단원을 열어 주세요"); return; }
  var tb = c.tb;
  if (!String(tb.body_md || "").trim() && !(tb.key_points || []).length && !(tb.figures || []).length) {
    toast("이 단원은 교재 본문이 아직 없습니다"); return;
  }
  _tbStyleCur = style || S.tbStyle || "brief";
  if (!TB_STYLES.some(function (x) { return x[0] === _tbStyleCur; })) _tbStyleCur = "brief";
  S.tbStyle = _tbStyleCur;
  renderUnitTextbook();
}
function renderUnitTextbook() {
  var c = S.curUnit;
  if (!c || !c.tb) return;
  var tb = c.tb, st = S.tbStyle || "brief";
  var lbl = ({ brief: "핵심 요약", full: "상세 본문", diagram: "도식·비교" })[st] || "핵심 요약";
  openReader(tb.title || (c.vol + "권 " + c.no + "단원"), c.vol + "권 " + c.no + "단원 교재 · " + lbl);
  var html = '<div class="rd-wrap tb-wrap">' +
    '<div class="tb-styles" role="tablist" aria-label="교재 스타일">' + TB_STYLES.map(function (x) {
      return '<button class="tb-style' + (st === x[0] ? " on" : "") + '" data-act="unit-tb-style" data-s="' + x[0] + '" role="tab" aria-selected="' + (st === x[0]) + '">' + x[1] + "</button>";
    }).join("") + "</div>";
  var kps = _mcArr(tb.key_points);
  var figs = _mcArr(tb.figures);
  var body = String(tb.body_md || "");
  if (st === "brief") {
    var lead = String(tb.summary || "").trim();
    if (!lead && kps.length) lead = String(kps[0].md || "").replace(/\*\*/g, "").trim();
    if (lead) html += '<p class="lead">' + esc(lead) + "</p>";
    kps.forEach(function (k) {
      html += '<div class="callout"><div class="cl">' + esc(k.label || "핵심") + "</div>" + mdRender(k.md || "") + "</div>";
    });
    html += '<p class="sm" style="margin-top:12px">한 줄 요약부터. 아래 <b>상세 본문</b>에서 풀어 읽고, <b>도식·비교</b>에서 그림으로 다시 잡으세요.</p>';
  } else if (st === "full") {
    kps.forEach(function (k) {
      html += '<div class="callout"><div class="cl">' + esc(k.label || "핵심") + "</div>" + mdRender(k.md || "") + "</div>";
    });
    if (body) html += '<details class="study-card" open><summary><span class="sc-title">상세 본문</span><span class="sc-chev">▾</span></summary><div class="sc-body prose">' + bodyHtml(busanText(body), figs) + "</div></details>";
    else html += '<div class="empty">이 단원 상세 본문이 아직 없습니다.</div>';
  } else {
    var figHtml = (figs || []).map(tbFigureHtml).join("");
    if (figHtml) html += '<div class="tb-figgrid">' + figHtml + "</div>";
    else html += '<div class="empty">이 단원에 준비된 도식이 없습니다. 상세 본문을 보세요.</div>';
    var tables = body.match(/(?:^\|.*\|\s*$\n?)+/gm) || [];
    if (tables.length) {
      html += '<div class="sect" style="margin-top:16px"><span class="t" style="font-size:.94rem">한눈에 비교표</span><span class="n">' + tables.length + "개</span></div>" +
        '<div class="md ' + mdClass() + '">' + mdRender(tables.slice(0, 3).join("\n\n")) + "</div>";
    }
    var nums = body.split("\n").filter(function (ln) {
      return /\d/.test(ln) && /\*\*/.test(ln) && ln.trim().indexOf("|") < 0;
    }).slice(0, 8);
    if (nums.length) {
      html += '<div class="sect" style="margin-top:16px"><span class="t" style="font-size:.94rem">숫자로 기억할 것</span><span class="n">' + nums.length + "</span></div>" +
        '<div class="md ' + mdClass() + '">' + nums.map(function (ln) { return mdRender(ln.trim()); }).join("") + "</div>";
    }
    html += '<p class="sm" style="margin-top:12px">그림의 초록 상자는 옳은 길, 빨간 상자는 틀리기 쉬운 길입니다.</p>';
  }
  html += '<div id="tbJinri"></div>';
  var uid = "v" + c.vol + "-u" + c.no;
  html += '<div class="tb-flow">' +
    '<button class="btn primary" data-act="tb-unit-check" data-v="' + c.vol + '" data-u="' + esc(c.no) + '">개념 다음엔 문제 → 확인문제 풀기</button>' +
    '<button class="btn soft" data-act="tb-wrong">오답 복습</button>' +
    '<button class="btn soft" data-act="tb-prev-unit" data-v="' + c.vol + '" data-u="' + esc(c.no) + '">← 이전 단원</button>' +
    '<button class="btn soft" data-act="tb-next-unit" data-v="' + c.vol + '" data-u="' + esc(c.no) + '">다음 단원 교재 →</button>' +
    "</div></div>";
  $("rdBody").innerHTML = html;
  $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>' +
    '<button class="tbtn" data-act="tb-unit-check" data-v="' + c.vol + '" data-u="' + esc(c.no) + '">확인문제</button>' +
    '<button class="tbtn" data-act="tb-next-unit" data-v="' + c.vol + '" data-u="' + esc(c.no) + '">다음 단원 →</button>';
  paintTbJinri(uid);
  $("rdBody").scrollTop = 0;
}
function paintTbJinri(uid) {
  jinriIndex().then(function (ix) {
    var host = $("tbJinri");
    if (!host) return;
    var n = _mcNum(_mcObj(_mcObj(ix).counts)[uid]);
    if (!n) {
      host.innerHTML = '<div class="sect" style="margin-top:18px"><span class="t" style="font-size:.94rem">기계의 진리 문제</span><span class="n">0문항</span></div>' +
        '<p class="sm" style="margin:0 2px 8px">이 단원에 바로 붙는 기계의 진리 문제는 아직 없습니다. 아래 확인문제로 연습하세요.</p>';
      return;
    }
    host.innerHTML = '<div class="sect" style="margin-top:18px"><span class="t" style="font-size:.94rem">기계의 진리 연동 문제</span><span class="n">' + n + "문항</span></div>" +
      '<div id="tbJinriList"><div class="skel"></div></div>';
    jinriUnitList(uid).then(function (arr) {
      var box = $("tbJinriList");
      if (!box) return;
      box.innerHTML = _mcArr(arr).slice(0, 5).map(function (it, i) {
        return '<button class="urow" data-act="jinri-open" data-uid="' + esc(uid) + '" data-id="' + esc(it.id) + '" style="width:100%;text-align:left">' +
          '<span class="uno">' + ("0" + (i + 1)).slice(-2) + '</span>' +
          '<span class="ub"><b>' + esc(String(it.q || "").slice(0, 70)) + '</b>' +
          "<span>" + esc(jinriSourceLine(it, uid)) + "</span></span>" +
          '<span class="chk">' + esc(it.answer || "") + "</span></button>";
      }).join("") +
        '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">' +
        '<button class="btn primary" data-act="jinri-unit-solve" data-uid="' + esc(uid) + '">' + n + "문항 풀기</button>" +
        '<button class="btn soft" data-act="jinri-unit-list" data-uid="' + esc(uid) + '">전체 목록 보기</button></div>';
    }).catch(function () { var b = $("tbJinriList"); if (b) b.innerHTML = ""; });
  }).catch(function () {});
}
