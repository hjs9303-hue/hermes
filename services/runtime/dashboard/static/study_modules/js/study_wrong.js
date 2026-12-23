/* study_wrong.js — 오답노트: 목록·문항 변환·관련 개념·개념 열기
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
/* 261220-S2023A: 복습 숫자는 정수·상한으로, 글자는 글자일 때만 그린다 */
function _wrStr(x) { return typeof x === "string" ? x : ""; }
function _wrCount(x) { /* 261221-S1180A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */ var n = (typeof x === 'number') ? x : (typeof x === 'string' && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return (isFinite(n) && n > 0) ? Math.min(9999, Math.floor(n)) : 0; }
function _wrId(x) { /* 261221-S1197A: 참값·거짓값은 문항 번호로 보지 않는다 */ return (typeof x === "string" && x) ? x : (typeof x === "number" && isFinite(x) ? String(Math.floor(x)) : ""); }
/* 261221-S1219A: 개념 본문·관련 카드 글자는 글자일 때만, 번호는 정상 번호일 때만 그린다 */
function loadRelated(q, hostId) {
  var host = $(hostId);
  if (!host) return;
  /* 261220-1515: 빈 문항이어도 관련 개념 찾기가 죽지 않게 한다 */
  q = (q && typeof q === "object") ? q : {};
  var query = [_wrStr(q.q).slice(0, 60), _wrStr(q.section)].filter(Boolean).join(" ");
  var _cat = (typeof CAT !== "undefined" && CAT && typeof CAT === "object" && typeof CAT[q.subject] === "string") ? CAT[q.subject] : "major";
  getJSON(api("/api/study/related?q=" + encodeURIComponent(query) + "&cat=" + _cat + "&limit=3"), { timeout: 8000 })
    .then(function (d) {
      var items = (d && Array.isArray(d.concepts) ? d.concepts : []).filter(function (x) { return x && typeof x === "object"; });
      var units = (d && Array.isArray(d.units) ? d.units : []).filter(function (x) { return x && typeof x === "object"; }), html = "";
      units.slice(0, 1).forEach(function (u) {
        html += '<button class="ucard" data-act="open-unit" data-v="' + _wrCount(u.volume) + '" data-u="' + _wrCount(u.no) + '">' +
          '<span class="u1">기본서 ' + _wrCount(u.volume) + "권 " + _wrCount(u.no) + "단원</span>" +
          '<span class="u2">' + esc(_wrStr(u.title)) + "</span>" +
          (_wrStr(u.summary) ? '<span class="u3">' + esc(_wrStr(u.summary)) + "</span>" : "") +
          '<span class="u4">이 단원 본문 열기 →</span></button>';
      });
      html += items.slice(0, 2).map(function (it) {
        return '<button class="ucard" data-act="concept-open" data-id="' + esc(_wrId(it.id)) + '">' +
          '<span class="u1">핵심 개념 · ' + esc(_wrStr(it.source)) + "</span>" +
          '<span class="u2">' + esc(_wrStr(it.title)) + "</span>" +
          '<span class="u3">' + inline(_wrStr(it.snippet).replace(/^[—\-\s]+/, "").slice(0, 150)) + "</span>" +
          '<span class="u4">이 개념 펼치기 →</span></button>';
      }).join("");
      host.innerHTML = html || '<div class="sm">관련 개념을 찾지 못했습니다. 단원 목록에서 직접 찾아보세요.</div>';
    })
    .catch(function () { host.innerHTML = '<div class="sm">관련 개념을 불러오지 못했습니다.</div>'; });
}
function openConcept(id) {
  id = _wrId(id);
  if (!id) { toast("개념을 찾지 못했습니다"); return; }
  openReader("개념", "");
  var _tools = $("rdTools"); if (_tools) _tools.innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  getJSON(api("/api/study/concept?id=" + encodeURIComponent(id))).then(function (d) {
    d = (d && typeof d === "object") ? d : {};
    var s = (d.section && typeof d.section === "object") ? d.section : {};
    var _t = $("rdTitle"); if (_t) _t.textContent = _wrStr(s.title) || "개념";
    var _m = $("rdMeta"); if (_m) _m.textContent = _wrStr(s.source) + (_wrStr(d.unit_title) ? " · " + _wrStr(d.unit_title) : "");
    if (_wrId(s.unit_id) && _tools) _tools.innerHTML += '<button class="tbtn" data-act="concept-unit" data-u="' + esc(_wrId(s.unit_id)) + '">이 단원 전체</button>';
    var txt = _wrStr(s.text);
    var _b = $("rdBody"); if (!_b) return;
    _b.innerHTML = '<div class="rd-wrap"><div class="md ' + mdClass() + '">' + mdRender(txt) + "</div>" +
      '<div id="conceptMore"></div>' + memoBoxHtml("concept:" + id) + '</div>';
    loadMemoInto("concept:" + id);
    if (txt.length < 140 && _wrId(s.unit_id)) {
      getJSON(api("/api/study/concept?unit=" + encodeURIComponent(_wrId(s.unit_id)))).then(function (u) {
        var items = (u && Array.isArray(u.items) ? u.items : []).filter(function (x) { return x && typeof x === "object" && x.title !== s.title; }).slice(0, 3);
        if (!items.length) return;
        var _cm = $("conceptMore"); if (!_cm) return;
        _cm.innerHTML = '<div class="sect"><span class="t" style="font-size:.92rem">같은 단원 개념</span></div>' +
          items.map(function (x) {
            return '<button class="jrow" data-act="concept-open" data-id="' + esc(_wrId(x.id)) + '"><span class="jt">' + esc(_wrStr(x.title)) + "</span></button>";
          }).join("");
      }).catch(function () {});
    }
  }).catch(function () { var _b = $("rdBody"); if (_b) _b.innerHTML = '<div class="err">개념을 불러오지 못했습니다.</div>'; });
}
function openUnitConcepts(unitId) {
  openReader("단원", "");
  var _tools = $("rdTools"); if (_tools) _tools.innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  getJSON(api("/api/study/concept?unit=" + encodeURIComponent(_wrId(unitId)))).then(function (d) {
    var items = (d && Array.isArray(d.items) ? d.items : []).filter(function (x) { return x && typeof x === "object"; });
    var _b = $("rdBody"); if (!_b) return;
    if (!items.length) { _b.innerHTML = '<div class="empty">이 단원의 개념을 찾지 못했습니다.</div>'; return; }
    var _t = $("rdTitle"); if (_t) _t.textContent = _wrStr(items[0].unit) || "단원";
    var _m = $("rdMeta"); if (_m) _m.textContent = _wrStr(items[0].source);
    _b.innerHTML = '<div class="rd-wrap"><div class="md ' + mdClass() + '">' +
      items.map(function (it) { return "<h2>" + esc(_wrStr(it.title)) + "</h2>" + mdRender(_wrStr(it.text)); }).join("<hr>") + "</div></div>";
  }).catch(function () { var _b = $("rdBody"); if (_b) _b.innerHTML = '<div class="err">불러오지 못했습니다.</div>'; });
}

/* 오답 */
function loadWrong() {
  var _wl = $("wrongList"); if (!_wl) return;
  _wl.innerHTML = '<div class="skel"></div><div class="skel"></div>';
  getJSON(api("/api/study/wrong-notes")).then(function (d) {
    /* 261220-1515: 깨진 항목만 걸러 정상 오답은 그대로 보여 준다 */
    var raw = (d && Array.isArray(d.items) ? d.items : []).filter(function (x) { return x && typeof x === "object"; });
    if (typeof S !== "undefined" && S && typeof S === "object") S.wrong = { items: raw };
    var fsrs = (window.StudyFsrs && typeof window.StudyFsrs.sort === "function") ? window.StudyFsrs : null;
    var drawn = false;

    function draw(items, sum) {
      drawn = true;
      items = (Array.isArray(items) ? items : []).filter(function (x) { return x && typeof x === "object"; });
      var _wn = $("wrongN"); if (_wn) _wn.textContent = items.length ? items.length + "문항" : "";
      var fsrsNote = $("wrongFsrsNote");
      if (fsrsNote) {
        if (sum && _wrCount(sum.total) > 0) {
          fsrsNote.textContent = "오늘 복습 " + _wrCount(sum.due) + "문항" + (_wrCount(sum.overdue) ? " (밀린 " + _wrCount(sum.overdue) + ")" : "");
          fsrsNote.hidden = false;
        } else { fsrsNote.hidden = true; }
      }
      if (!items.length) { var _l = $("wrongList"); if (_l) _l.innerHTML = '<div class="empty">아직 틀린 문제가 없습니다. 문제를 풀다 틀리면 자동으로 쌓입니다.</div>'; return; }
      var groups = Object.create(null);
      items.forEach(function (it) {
        var k = (typeof it.subject === "string" && it.subject && it.subject !== "__proto__" && it.subject !== "constructor" && it.subject !== "prototype") ? it.subject : "machine";
        (groups[k] = groups[k] || []).push(it);
      });
      var html = "";
      Object.keys(groups).forEach(function (k) {
        var _subj = (typeof SUBJECTS !== "undefined" && SUBJECTS && typeof SUBJECTS === "object" && typeof SUBJECTS[k] === "string") ? SUBJECTS[k] : k;
        html += '<div class="sect"><span class="t" style="font-size:.92rem">' + esc(_subj) + '</span><span class="n">' + groups[k].length + "</span></div>";
        html += groups[k].map(function (it) {
          var due = "";
          if (it.fsrs && fsrs) {
            try { due = fsrs.dueLabel(it); } catch (e) { due = ""; }
          }
          return '<div class="wn"><div class="m">' + esc(_wrStr(it.section)) + (_wrStr(it.source) ? " · " + esc(_wrStr(it.source).slice(0, 30)) : "") +
            (_wrCount(it.wrong_count) > 1 ? " · " + _wrCount(it.wrong_count) + "회" : "") +
            (_wrStr(due) ? ' · <span class="fsrsdue' + ((function(){var _d=it.fsrs&&typeof it.fsrs==="object"?it.fsrs.dueInDays:null;var _n=(typeof _d==="number")?_d:(typeof _d==="string"&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(_d.trim())?Number(_d.trim()):NaN);return isFinite(_n)&&_n<=0;})() ? " now" : "") /* 261221-S1199A: 참값·배열·16진수 문자열은 복습기한 일수로 보지 않는다 */ + '">' + esc(_wrStr(due)) + "</span>" : "") + "</div>" +
            '<div class="q">' + esc(_wrStr(it.q)) + "</div>" +
            '<div class="a">정답 <b style="color:var(--ok)">' + esc(_wrStr(it.a)) + '</b> · 내 답 <b style="color:var(--err)">' + esc(_wrStr(it.picked) || "-") + "</b></div>" +
            '<div class="bs"><button class="btn sm primary" data-act="wrong-solve" data-id="' + esc(_wrId(it.id)) + '">다시 풀기</button>' +
            '<button class="btn sm soft" data-act="wrong-concept" data-id="' + esc(_wrId(it.id)) + '">관련 개념</button>' +
            '<button class="btn sm ghost" data-act="wrong-del" data-id="' + esc(_wrId(it.id)) + '">빼기</button></div></div>';
        }).join("");
      });
      var _l2 = $("wrongList"); if (_l2) _l2.innerHTML = html;
    }

    // 1차: 바로 그린다(라이브러리가 아직 없으면 due 없이).
    var first = raw, firstSum = null;
    if (fsrs && raw.length) {
      try { first = fsrs.sort(raw); firstSum = fsrs.summary(first); } catch (e) { first = raw; firstSum = null; }
    }
    draw(first, firstSum);

    // 2차: ts-fsrs 가 늦게 도착하면 복습일 계산본으로 다시 그린다.
    if (fsrs && raw.length) {
      var ready = false;
      try { ready = !!fsrs.ready(); } catch (e) { ready = false; }
      if (!ready) {
        Promise.resolve().then(function () { return fsrs.ensureVendor(); }).then(function () {
          var list = raw, sum = null;
          try {
            list = fsrs.sort(((typeof S !== "undefined" && S && S.wrong && S.wrong.items) || raw));
            sum = fsrs.summary(list);
          } catch (e) { return; }
          draw(list, sum);
        }).catch(function () { /* 계산 없이 그대로 둔다 */ });
      }
    }
  }).catch(function () { var _l = $("wrongList"); if (_l) _l.innerHTML = '<div class="err">오답노트를 불러오지 못했습니다.</div>'; });
}
function wrongToQ(it) {
  it = (it && typeof it === "object") ? it : {};
  var isOx = (it.a === "O" || it.a === "X");
  var ch = Array.isArray(it.choices) ? it.choices : [];
  return normalizeQ({ id: it.id, q: it.q, a: it.a, choices: ch, why: it.why, source: it.source, section: it.section,
    subject: it.subject, kind: isOx ? "ox" : "mc", no: it.qno });
}
function wrongItem(id) {
  /* 261220-S2124D: 버튼 번호는 글자로 오므로 숫자 번호 문항도 같은 번호로 찾는다 */
  var want = _wrId(id);
  if (!want) return null;
  var items = (typeof S !== "undefined" && S && S.wrong && Array.isArray(S.wrong.items)) ? S.wrong.items : [];
  for (var i = 0; i < items.length; i++) if (items[i] && typeof items[i] === "object" && _wrId(items[i].id) === want) return items[i];
  return null;
}

/* 플래너 (AP004) */
/* 261220-1854B */
