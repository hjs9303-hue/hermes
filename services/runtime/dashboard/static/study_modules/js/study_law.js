/* study_law.js — 법령: 조문·목록·검색·즐겨찾기·시행 예정
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var MASK = false;
function _lawObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : null; }
function _lawArr(x) { return Array.isArray(x) ? x.filter(function (v) { return !!_lawObj(v); }) : []; }
function _lawStr(x) { return typeof x === "string" ? x : (typeof x === "number" && isFinite(x) ? String(x) : ""); }
/* 261220-S2138B: 칸이 없거나 불러오기가 동기 던져도 법령 화면이 죽지 않게 */
function _lawEsc(x) { try { return String(esc(_lawStr(x))); } catch (e) { return _lawStr(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); } }
function _lawCall(fn, fb) { try { var v = fn(); return v === undefined ? fb : v; } catch (e) { return fb; } }
function _lawLoad(fn) { try { return Promise.resolve(fn()); } catch (e) { return Promise.reject(e); } }
function _lawEl(id) { var el = null; try { el = $(id); } catch (e) { el = null; } return el || { innerHTML: "", textContent: "", value: "", addEventListener: function () {}, classList: { toggle: function () {} } }; }
function _lawMdClass() { return _lawCall(function () { return String(mdClass() || ""); }, ""); }
function _lawPretty(x) { return _lawCall(function () { return String(prettyMd(_lawStr(x)) || ""); }, _lawEsc(x)); }
function _lawMdRender(x) { return _lawCall(function () { return String(mdRender(_lawStr(x)) || ""); }, _lawEsc(x)); }
function _lawCut(x, n) { return _lawCall(function () { return String(cutEnd(_lawStr(x), n) || ""); }, _lawStr(x).slice(0, n)); }
function maskKeywords(text) {
  return String(text)
    .replace(/(\d+(?:\.\d+)?)\s*(%|퍼센트)/g, "（　）%")
    .replace(/(\d+(?:\.\d+)?)\s*(년|개월|일|시간|분|미터|m|cm|mm|톤|t|원|만원|천만원|억원)/g, "（　）$2")
    .replace(/(제\s?\d+조(?:의\s?\d+)?)/g, "제（　）조");
}
function lawArticleHtml(art, label) {
  art = _lawObj(art) || {};
  var body = _lawStr(art.body);
  if (MASK) body = maskKeywords(body);
  var up = _lawArr(art.__upcoming);
  return '<div class="rd-wrap"><div class="md ' + _lawMdClass() + '">' +
    "<h2>" + _lawEsc(_lawStr(art.header) || (_lawStr(art.no) + "(" + _lawStr(art.title) + ")")) + "</h2>" +
    '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px">' +
    (_lawStr(label) ? '<span class="pill">' + _lawEsc(_lawStr(label)) + "</span>" : "") +
    (_lawStr(art.chapter) ? '<span class="pill">' + _lawEsc(_lawStr(art.chapter)) + "</span>" : "") +
    (MASK ? '<span class="pill hl">키워드 가림</span>' : "") + "</div>" +
    _lawPretty(body) +
    (up.length ? "<hr><h3>개정 예정</h3>" + up.map(function (u) { return _lawMdRender("- " + _lawStr(u.title) + " — 시행 " + _lawStr(u.enforced)); }).join("") : "") +
    "</div></div>";
}
function lawListHtml(arts, actId) {
  return _lawArr(arts).map(function (a) {
    return '<button class="urow" data-act="law-article" data-act-id="' + _lawEsc(_lawStr(actId)) + '" data-no="' + _lawEsc(_lawStr(a.no)) + '">' +
      '<span class="uno">조</span><span class="ub"><b>' + _lawEsc(_lawStr(a.header) || _lawStr(a.no)) + "</b><span>" + _lawEsc(_lawStr(a.chapter)) + "</span></span></button>";
  }).join("") || '<div class="empty">조문이 없습니다.</div>';
}
function openLawAct(actId) {
  _lawCall(function () { S.lastLawAct = actId; });
  _lawCall(function () { openReader("법령", ""); });
  _lawEl("rdBody").innerHTML = '<div class="empty">조문을 불러오는 중…</div>';
  _lawLoad(function () { return getJSON(api("/api/study/law-acts?act=" + encodeURIComponent(actId))); }).then(function (d) {
    d = _lawObj(d) || {};
    var chapters = _lawArr(d.chapters), arts = _lawArr(d.articles);
    _lawEl("rdTitle").textContent = _lawStr(d.label) || "법령";
    _lawEl("rdMeta").textContent = _lawStr(_lawObj(d.meta) ? d.meta.version : "") + " · " + arts.length + "조";
    _lawEl("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>' +
      '<button class="tbtn' + (MASK ? " on" : "") + '" data-act="law-mask">키워드 가리기</button>' +
      '<button class="tbtn" data-act="law-search-open">조문 검색</button>' +
      '<select id="lawChap" class="tbtn"><option value="">전체 장</option>' +
      chapters.map(function (c) { return '<option value="' + _lawEsc(_lawStr(c.no)) + '">' + _lawEsc(_lawStr(c.no) + " " + _lawStr(c.title)) + "</option>"; }).join("") + "</select>";
    _lawEl("rdBody").innerHTML = '<div class="rd-wrap" id="lawListWrap">' + lawListHtml(arts, actId) + "</div>";
    var sel = _lawCall(function () { return $("lawChap"); }, null);
    if (sel && sel.addEventListener) _lawCall(function () { sel.addEventListener("change", function () {
      var ch = sel.value;
      if (ch && !chapters.some(function (c) { return c && _lawStr(c.no) === ch; })) return; /* 261221-2050C 실제 장 아니면 조문 전부 사라짐 방지 */
      var rows = ch ? arts.filter(function (a) { return _lawStr(a.chapter).indexOf(ch) === 0; }) : arts;
      if (_lawCall(function () { return $("lawListWrap"); }, null)) _lawEl("lawListWrap").innerHTML = lawListHtml(rows, actId);
    }); });
  }).catch(function () { _lawEl("rdBody").innerHTML = '<div class="err">법령을 불러오지 못했습니다.</div>'; });
}
function openLawArticle(actId, no) {
  _lawLoad(function () { return getJSON(api("/api/study/law-acts?act=" + encodeURIComponent(actId) + "&no=" + encodeURIComponent(no))); }).then(function (d) {
    d = _lawObj(d) || {};
    var art = _lawObj(d.article) || {};
    window.__curArticle = { art: art, label: _lawStr(d.label), actId: actId };
    _lawEl("rdTitle").textContent = _lawStr(art.header) || _lawStr(no);
    _lawEl("rdMeta").textContent = _lawStr(d.label) + (_lawStr(art.chapter) ? " · " + _lawStr(art.chapter) : "");
    _lawEl("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>' +
      '<button class="tbtn" data-act="law-tb-article" data-act-id="' + _lawEsc(actId) + '" data-no="' + _lawEsc(no) + '">교재로 보기</button>' +
      '<button class="tbtn" data-act="law-back" data-act-id="' + _lawEsc(actId) + '">← 목록</button>' +
      '<button class="tbtn' + (MASK ? " on" : "") + '" data-act="law-mask">키워드 가리기</button>' +
      '<button class="tbtn" data-act="law-concept">관련 개념</button>' +
      '<button class="tbtn" data-act="law-study-ox">법령 OX 풀기</button>';
    _lawEl("rdBody").innerHTML = lawArticleHtml(art, d.label);
    _lawEl("rdBody").innerHTML += _lawCall(function () { return String(memoBoxHtml("law:" + actId + ":" + no) || ""); }, "");
    _lawCall(function () { loadMemoInto("law:" + actId + ":" + no); });
    _lawCall(function () { logRecent("law", actId + "/" + no, _lawStr(art.header) || _lawStr(no), _lawStr(d.label)); });
    _lawCall(function () { saveLast({ kind: "law", ref: actId + "/" + no, title: _lawStr(art.header) || _lawStr(no), meta: _lawStr(d.label) }); });
  }).catch(function () { _lawCall(function () { toast("조문을 열지 못했습니다"); }); });
}
function reRenderArticle() {
  var c = _lawObj(window.__curArticle);
  if (c && _lawCall(function () { return $("rdBody"); }, null)) _lawEl("rdBody").innerHTML = lawArticleHtml(c.art, c.label);
  var b = _lawCall(function () { return document.querySelector('#rdTools [data-act="law-mask"]'); }, null);
  if (b && b.classList) _lawCall(function () { b.classList.toggle("on", MASK); });
}
/* AA034: 법령 조문 화면 → 그 조문이 나오는 법령 교재 장으로 바로 이동 */
var LAW_TB_KEY = { rail_safety_act: "law_rail", metro_act: "law_metro", local_public_act: "law_local_public" };
function openLawArticleTextbook(actId, no) {
  var key = LAW_TB_KEY[actId] || "law_intro";
  var m = String(no || "").match(/\d+/);
  var jo = m ? ("제" + m[0] + "조") : "";
  var _lc = ((_lawObj(typeof S !== "undefined" ? S : null) && _lawObj(S.lawUnitCache)) || {})[key];
  var p = _lc ? Promise.resolve(_lc) : _lawLoad(function () { return getJSON(api("/api/study/law-study?unit=" + encodeURIComponent(key))); }).then(function (dd) {
    _lawCall(function () { (S.lawUnitCache = _lawObj(S.lawUnitCache) || {})[key] = dd; }); return dd;
  });
  p.then(function (d) {
    var secs = _lawArr(_lawObj(_lawObj(d) ? d.unit : null) ? d.unit.sections : null), found = -1;
    if (jo) {
      for (var i = 0; i < secs.length; i++) {
        var hay = _lawStr(secs[i].title) + " " + _lawStr(secs[i].body);
        if (hay.indexOf(jo) >= 0) { found = i; break; }
      }
    }
    _lawCall(function () { openLawStudy(key, found >= 0 ? found : 0); });
  }).catch(function () { _lawCall(function () { openLawStudy(key, 0); }); });
}
function openLawSearch() {
  _lawCall(function () { openReader("조문 검색", "철도안전법 · 도시철도법 · 지방공기업법"); });
  _lawEl("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  _lawEl("rdBody").innerHTML = '<div class="rd-wrap"><div class="continue" style="padding:9px 12px;box-shadow:none;background:var(--soft)">' +
    '<input id="lawQ" placeholder="음주 · 과징금 · 양벌 …" style="flex:1;border:0;background:transparent;font:inherit;outline:none">' +
    '<button class="btn sm primary" data-act="law-do-search">검색</button></div><div id="lawHits" style="margin-top:12px"></div></div>';
}
function lawHitRow(it) {
  it = _lawObj(it) || {};
  return '<button class="urow" data-act="law-article" data-act-id="' + _lawEsc(_lawStr(it.act)) + '" data-no="' + _lawEsc(_lawStr(it.no)) + '">' +
    '<span class="uno">조</span><span class="ub"><b>' + _lawEsc(_lawStr(it.label) + " " + _lawStr(it.no) + " " + _lawStr(it.title)) + "</b>" +
    "<span>" + _lawEsc(_lawCut(_lawStr(it.snippet), 100)) + "</span></span></button>";
}
var LAW_QUICK = ["운전", "신호", "안전", "음주", "과징금", "벌칙"];
function lawQuickChips() {
  return '<div style="display:flex;gap:6px;flex-wrap:wrap;margin:14px 2px 4px">' +
    LAW_QUICK.map(function (w) {
      return '<button class="btn sm soft" data-act="law-quick" data-q="' + _lawEsc(w) + '">' + _lawEsc(w) + "</button>";
    }).join("") + "</div>";
}
function unitLawQueries() {
  var u = _lawObj(_lawObj(typeof S !== "undefined" ? S : null) ? S.curUnit : null) || {}, out = [], seen = {};
  function add(w) {
    w = String(w || "").replace(/\([^)]*\)/g, " ").replace(/[（(].*?[)）]/g, " ").trim();
    if (w.length < 2 || seen[w]) return;
    seen[w] = 1; out.push(w);
  }
  (Array.isArray(u.kw) ? u.kw : []).forEach(function (k) { add(k); });
  _lawStr(u.title).split(/[—\-·,\/]/).forEach(function (t) { add(t); });
  return out.slice(0, 5);
}
function openUnitLaw() {
  var u = _lawObj(_lawObj(typeof S !== "undefined" ? S : null) ? S.curUnit : null) || {};
  openLawSearch();
  var host = _lawCall(function () { return $("lawHits"); }, null);
  var qs = unitLawQueries();
  var head = '<p class="sm" style="margin:2px 2px 10px">' + _lawEsc(u.title || "이 단원") + "</p>";
  if (!qs.length) { if (host) host.innerHTML = head + '<div class="empty">조문을 찾을 낱말이 없어요.</div>' + lawQuickChips(); return; }
  if (host) host.innerHTML = head + '<div class="empty">이 단원 낱말로 조문을 찾는 중…</div>';
  var jobs = qs.map(function (q) {
    return _lawLoad(function () { return getJSON(api("/api/study/law-acts?q=" + encodeURIComponent(q))); }).then(function (d) {
      return { q: q, items: _lawArr(_lawObj(d) ? d.items : null) };
    }).catch(function () { return { q: q, items: [] }; });
  });
  Promise.all(jobs).then(function (res) {
    var seen = {}, rows = [], byq = [];
    res.forEach(function (r) {
      var n = 0;
      (r.items || []).forEach(function (it) {
        var key = _lawStr(it.act) + "/" + _lawStr(it.no);
        if (seen[key]) return;
        var ttl = _lawStr(it.label) + " " + _lawStr(it.title);
        if (ttl.indexOf(r.q) < 0) return;
        seen[key] = 1; rows.push(it); n++;
      });
      if (n) byq.push(r.q + " " + n);
    });
    var html = head;
    html += '<p class="sm" style="margin:0 2px 8px">' + (rows.length
      ? ("낱말 " + _lawEsc(byq.join(" · ")) + " 로 찾은 조문 " + rows.length + "건")
      : "이 단원과 바로 이어지는 조문은 없어요. 아래 말로 찾아보세요.") + "</p>";
    html += rows.slice(0, 12).map(lawHitRow).join("");
    html += lawQuickChips();
    if (host) host.innerHTML = html;
    var lq = _lawCall(function () { return $("lawQ"); }, null); if (lq) lq.value = qs[0] || "";
  }).catch(function () {
    if (host) host.innerHTML = head + '<div class="err">조문을 불러오지 못했어요.</div>' + lawQuickChips();
  });
}
function lawDoSearch() {
  var q = _lawStr(_lawCall(function () { return $("lawQ") && $("lawQ").value; }, "")).trim();
  if (!q) return;
  if (!_lawCall(function () { return $("lawHits"); }, null)) return;
  _lawEl("lawHits").innerHTML = '<div class="empty">찾는 중…</div>';
  _lawLoad(function () { return getJSON(api("/api/study/law-acts?q=" + encodeURIComponent(q))); }).then(function (d) {
    var items = _lawArr(_lawObj(d) ? d.items : null);
    if (_lawCall(function () { return $("lawHits"); }, null)) _lawEl("lawHits").innerHTML = items.length ? items.map(lawHitRow).join("") : '<div class="empty">검색 결과가 없습니다.</div>';
  }).catch(function () { if (_lawCall(function () { return $("lawHits"); }, null)) _lawEl("lawHits").innerHTML = '<div class="err">검색에 실패했습니다.</div>'; });
}
function openLawUpcoming() {
  _lawCall(function () { openReader("2026 → 2027 개정", ""); });
  _lawEl("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
  _lawEl("rdBody").innerHTML = '<div class="empty">불러오는 중…</div>';
  _lawLoad(function () { return ensure("lawIdx", api("/api/study/law-acts")); }).then(function (d) {
    var amds = _lawArr(_lawObj(d) ? d.amendments : null);
    if (!_lawCall(function () { return $("rdBody"); }, null)) return;
    _lawEl("rdBody").innerHTML = '<div class="rd-wrap"><div class="md ' + _lawMdClass() + '">' + (amds.length ? amds.map(function (a) {
      return "<h2>" + _lawEsc(_lawStr(a.law_label) + " " + _lawStr(a.article) + " · " + _lawStr(a.title)) + "</h2>" +
        '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
        /* 261221-STUDY-LAW1: 시행된 개정은 최신 개정 배지+요지 1줄 (STUDY_LAW_BADGE_V1=0 OFF) */
        ((function () { try { return !(window.STUDY_LAW_BADGE_V1 === 0 || window.STUDY_LAW_BADGE_V1 === "0" || localStorage.getItem("STUDY_LAW_BADGE_V1") === "0"); } catch (e) { return true; } })() && _lawStr(a.enforced) && _lawStr(a.enforced) <= new Date().toISOString().slice(0, 10)
          ? '<span class="pill" data-law-badge="STUDY-LAW1" style="background:#fdeee7;color:#c24b27;font-weight:700">최신 개정</span>' : "") +
        '<span class="pill">' + _lawEsc(_lawStr(a.kind)) + "</span>" +
        '<span class="pill">시행 ' + _lawEsc(_lawStr(a.enforced)) + '</span><span class="pill ok">' + _lawEsc(_lawStr(a.status_by_exam)) + "</span></div>" +
        (_lawStr(a.exam_tip) ? '<p data-law-note="STUDY-LAW1" style="font-size:13px;color:#c24b27;margin:6px 0;overflow-wrap:anywhere">개정 요지 · ' + _lawEsc(_lawCut(_lawStr(a.exam_tip), 90)) + "</p>" : "") +
        (_lawStr(a.before) ? _lawPretty("**개정 전** " + _lawStr(a.before)) : "") +
        (_lawStr(a.after) ? _lawPretty("**개정 후** " + _lawStr(a.after)) : "") +
        (_lawStr(a.exam_tip) ? _lawPretty("**시험 포인트** " + _lawStr(a.exam_tip)) : "");
    }).join("<hr>") : '<div class="empty">개정 예정이 없습니다.</div>') + "</div></div>";
  }).catch(function () {});
}

/* 면접 카드 */
