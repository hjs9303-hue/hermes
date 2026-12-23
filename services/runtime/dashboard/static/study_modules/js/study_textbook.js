/* study_textbook.js — 교재 본문(NCS·면접)·면접 허브·키워드·목록
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
/* AA034: 면접 키워드 주제 → 면접 교재 단원 번호 (0부터) */
function _tbArr(x) { return Array.isArray(x) ? x.filter(function (v) { return !!v && typeof v === "object"; }) : []; }
function _tbObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : {}; }
function _tbStr(x) { return typeof x === "string" ? x : (typeof x === "number" && isFinite(x) ? String(x) : ""); }
function _tbCount(x, fallback) { var n = (typeof x === "number") ? x : ((typeof x === "string" && /^\d+(\.\d+)?$/.test(x.trim())) ? Number(x.trim()) : NaN); return isFinite(n) && n > 0 ? Math.min(Math.floor(n), 100000) : (fallback || 0); } /* 261221-1550A 16진·지수·참값·배열 개수가 엉뚱하게 보임 방지 */
var IV_KW_UNIT = { safety: 4, passenger: 6, ethics: 9, team: 8, motivation: 1, experience: 2, attitude: 11, work: 10, corp: 8, etc: 0 };
function openNcsTextbook(areaIdx, unitIdx) {
  openReader("NCS 교재 본문", "5대 영역 이론·공식·함정");
  $("rdBody").innerHTML = '<div class="empty">불러오는 중…</div>';
  ensure("ncsTb", api("/api/study/ncs-textbook")).then(function (d) {
    var areas = _tbArr(_tbObj(d).areas);
    if (Number.isInteger(areaIdx) && areas[areaIdx]) {
      var ar = areas[areaIdx], units = _tbArr(ar.units);
      if (Number.isInteger(unitIdx) && units[unitIdx]) {
        var u = units[unitIdx];
        $("rdTitle").textContent = _tbStr(ar.label) + " · " + _tbStr(u.title);
        $("rdTools").innerHTML = '<button class="tbtn" data-act="ncs-tb-area" data-a="' + areaIdx + '">← 단원 목록</button><button class="tbtn" data-act="rd-close">닫기</button>';
        $("rdBody").innerHTML = '<div class="rd-wrap"><div class="md ' + mdClass() + '">' + prettyMd(_tbStr(u.body) || _tbStr(u.body_md) || _tbStr(u.content)) + '</div></div>';
      } else {
        $("rdTitle").textContent = _tbStr(ar.label) || "NCS 교재";
        $("rdTools").innerHTML = '<button class="tbtn" data-act="ncs-textbook">← 5대 영역</button><button class="tbtn" data-act="rd-close">닫기</button>';
        $("rdBody").innerHTML = '<div class="rd-wrap">' + units.map(function (u, j) {
          return '<button class="uitem" data-act="ncs-tb-unit" data-a="' + areaIdx + '" data-u="' + j + '" style="width:100%;text-align:left;padding:13px 14px;margin-bottom:8px;background:var(--card,#fff);border:1px solid var(--line,#e8e4dc);border-radius:12px;cursor:pointer;font-weight:700">' +
            '<span style="color:var(--accent,#D97757);margin-right:8px">' + String(j + 1).padStart(2, "0") + '</span>' + esc(_tbStr(u.title) || ("단원 " + (j + 1))) + '</button>';
        }).join("") + '</div>';
      }
    } else {
      $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
      $("rdBody").innerHTML = '<div class="rd-wrap">' + areas.map(function (ar, i) {
        return '<button class="uitem" data-act="ncs-tb-area" data-a="' + i + '" style="width:100%;text-align:left;padding:14px;margin-bottom:8px;background:var(--card,#fff);border:1px solid var(--line,#e8e4dc);border-radius:12px;cursor:pointer;font-weight:700">' +
          '<span style="color:var(--accent,#D97757);margin-right:8px">0' + (i + 1) + '</span>' + esc(_tbStr(ar.label)) + ' (' + _tbArr(ar.units).length + '단원)</button>';
      }).join("") + '</div>';
    }
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">교재 본문을 불러오지 못했습니다.</div>'; });
}
function ivBodyMd(b) {
  if (b == null) return "";
  if (typeof b === "string") return b;
  if (!_tbObj(b) || Array.isArray(b)) return "";
  var out = [];
  (Array.isArray(b.core) ? b.core : []).forEach(function (c) { if (c != null && typeof c !== "object") out.push("- " + c); });
  var _how = _tbArr(b.how_to_answer);
  if (_how.length) {
    out.push("", "### 답변 뼈대");
    _how.forEach(function (s, i) {
      out.push("**" + (_tbCount(s.step, i + 1)) + ". " + _tbStr(s.title) + "** " + _tbStr(s.guide));
    });
  }
  var _watch = _tbArr(b.watch_out);
  if (_watch.length) {
    out.push("", "### 하면 안 되는 답");
    _watch.forEach(function (w) {
      out.push("- **" + _tbStr(w.bad) + "** — " + _tbStr(w.why) + (_tbStr(w.good) ? " / 이렇게: " + _tbStr(w.good) : ""));
    });
  }
  return out.join("\n");
}
function openIvTextbook(unitIdx) {
  openReader("면접·고장처치 본문", "5개년 대비서 · 2호선 매뉴얼");
  $("rdBody").innerHTML = '<div class="empty">불러오는 중…</div>';
  ensure("ivTb", api("/api/study/interview-textbook")).then(function (d) {
    var units = _tbArr(_tbObj(d).units);
    if (Number.isInteger(unitIdx) && units[unitIdx]) {
      var u = units[unitIdx];
      $("rdTitle").textContent = _tbStr(u.keyword) || _tbStr(u.label) || "면접 본문";
      $("rdTools").innerHTML = '<button class="tbtn" data-act="iv-textbook">← 목록</button><button class="tbtn" data-act="rd-close">닫기</button>';
      $("rdBody").innerHTML = '<div class="rd-wrap"><div class="md ' + mdClass() + '">' + prettyMd(ivBodyMd(u.body)) + '</div></div>';
    } else {
      $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
      $("rdBody").innerHTML = '<div class="rd-wrap">' + units.map(function (u, i) {
        return '<button class="uitem" data-act="iv-tb-unit" data-u="' + i + '" style="width:100%;text-align:left;padding:13px 14px;margin-bottom:8px;background:var(--card,#fff);border:1px solid var(--line,#e8e4dc);border-radius:12px;cursor:pointer">' +
          '<div style="font-weight:700;font-size:15px"><span style="color:var(--accent,#D97757);margin-right:8px">' + String(i + 1).padStart(2, "0") + '</span>' + esc(_tbStr(u.keyword) || _tbStr(u.label)) + '</div>' +
          '<div style="font-size:12.5px;color:var(--muted,#6e6a61);margin-top:3px">' + esc(_tbStr(u.one_line)) + '</div></button>';
      }).join("") + '</div>';
    }
    $("rdBody").scrollTop = 0;
  }).catch(function () { $("rdBody").innerHTML = '<div class="err">면접 본문을 불러오지 못했습니다.</div>'; });
}

function renderInterviewHub() {
  ensure("iv", api("/api/study/interview")).then(function (d) {
    if (S.seg !== "study" || S.subject !== "interview") return;
    var s = _tbArr(_tbObj(d).situations), p = _tbArr(_tbObj(d).pressure);
    getJSON(api("/api/study/interview-keywords")).then(function (kw) {
      if (S.seg !== "study" || S.subject !== "interview") return;
      var groups = _tbArr(_tbObj(kw).groups);
      $("hubTop").innerHTML = '<div class="kicker">면접</div>' +
        '<h1 class="h1" style="margin-top:4px">키워드로 공부</h1>' +
        '<p class="lead" style="margin-top:8px">교재를 주제별로 쪼갰습니다. 키워드를 누르면 그 주제의 질문·뼈대·모범답변이 이어집니다.</p>';
      $("hubBody").innerHTML =
        '<div class="pills" style="display:flex;flex-wrap:wrap;gap:8px;margin-top:6px">' +
        groups.map(function (g) {
          return '<button class="kwchip" data-act="iv-kw" data-k="' + esc(_tbStr(g.key)) + '">' + esc(_tbStr(g.label)) +
            '<span>' + _tbCount(g.count, _tbArr(g.items).length) + "</span></button>";
        }).join("") + "</div>" +
        '<div class="strip" style="margin-top:16px">' +
        '<button class="btn sm primary" data-act="iv-textbook">면접·고장처치 본문</button><button class="btn sm soft" data-act="iv-list" data-k="sit">상황면접 ' + s.length + "선</button>" +
        '<button class="btn sm soft" data-act="iv-list" data-k="pre">압박질문 ' + p.length + "선</button></div>";
    }).catch(function () {
      $("hubBody").innerHTML = '<div class="err">면접 키워드를 불러오지 못했습니다.</div>';
    });
  }).catch(function () { $("hubBody").innerHTML = '<div class="err">면접 데이터를 불러오지 못했습니다.</div>'; });
}

function openInterviewKeyword(key) {
  getJSON(api("/api/study/interview-keywords")).then(function (kw) {
    var g = null;
    _tbArr(_tbObj(kw).groups).forEach(function (x) { if (x.key === key) g = x; });
    if (!g) { toast("주제를 찾지 못했습니다"); return; }
    $("hubTop").innerHTML = '<div class="kicker">면접</div>' +
      '<h1 class="h1" style="margin-top:4px">' + esc(_tbStr(g.label)) + " <span class=\"sm\">" + _tbCount(g.count, _tbArr(g.items).length) + "문항</span></h1>";
    $("hubBody").innerHTML = '<div style="margin-top:8px">' + _tbArr(g.items).map(function (it) {
      return '<button class="urow" data-act="iv-open" data-id="' + esc(_tbStr(it.id)) + '" data-k="' + esc(_tbStr(it.kind) || "sit") + '">' +
        '<span class="ub"><b>' + esc(_tbStr(it.title)) + '</b><span>' + esc(_tbStr(it.summary)) + "</span></span></button>";
    }).join("") + '</div><div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm primary" data-act="iv-tb-from-kw" data-k="' + esc(_tbStr(key)) + '">면접 교재로 보기</button><button class="btn sm soft" data-act="iv-home">← 키워드 목록</button></div>';
  }).catch(function () { toast("주제를 불러오지 못했습니다"); });
}
function renderInterviewList(kind) {
  var iv = _tbObj(S.iv), arr = _tbArr(kind === "sit" ? iv.situations : iv.pressure);
  var done = _tbObj(storeJSON("study.ivdone"));
  $("hubTop").innerHTML = '<div class="kicker">면접</div><h1 class="h1" style="margin-top:4px">' + (kind === "sit" ? "상황면접" : "압박질문") + " " + arr.length + "선</h1>";
  $("hubBody").innerHTML = '<div style="margin-top:8px">' + arr.map(function (it) {
    return '<button class="urow" data-act="iv-open" data-id="' + esc(_tbStr(it.id)) + '" data-k="' + kind + '">' +
      '<span class="uno">' + esc(_tbStr(it.no)) + "</span>" +
      '<span class="ub"><b>' + esc(_tbStr(it.title)) + '</b><span>' + esc(cutEnd(_tbStr(it.situation) || _tbStr(it.intent), 60)) + "</span></span>" +
      (done[it.id] ? '<span class="chk">완료</span>' : "") + "</button>";
  }).join("") + "</div>";
}

/* 문제 풀이 */
