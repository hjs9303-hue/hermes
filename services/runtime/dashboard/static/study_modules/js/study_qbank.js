/* study_qbank.js — 홈 문제은행 요약 카드 (STUDY-JINRI-UI1)
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75).
   261221-STUDY-JINRI-UI1: 기계의 진리 전용 기본값 · 기초/실전/심화 3단계 탭 · 진행률 바 · ⚠ 이상해요 1탭 신고 */
"use strict";
(function () {
  var _qbTotals = null;
  var LS_SOLVED = "study_jinri_solved_ids_v1";
  var LS_HIDDEN = "study_jinri_hidden_ids_v1";
  var LS_RQUEUE = "study_jinri_report_queue_v1";

  function isObj(x) { return !!x && typeof x === "object" && !Array.isArray(x); }
  function arrOf(x) { return Array.isArray(x) ? x : []; }
  /* 261220-S2023B: 개수는 상한으로, 글자는 글자일 때만 그린다 */
  function numOf(x) { /* 261221-S1181A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */ var n = (typeof x === 'number') ? x : (typeof x === 'string' && /^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim()) ? Number(x.trim()) : NaN); return isFinite(n) && n > 0 ? Math.min(999999, Math.floor(n)) : 0; }
  function escH(s) {
    return (typeof s === "string" ? s : (typeof s === "number" && isFinite(s) ? String(s) : "")).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c];
    });
  }
  function lsGetArr(k) {
    try { var v = JSON.parse(localStorage.getItem(k) || "[]"); return Array.isArray(v) ? v : []; } catch (e) { return []; }
  }
  function lsAddUnique(k, val) {
    if (!val) return;
    var a = lsGetArr(k);
    if (a.indexOf(val) === -1) { a.push(val); try { localStorage.setItem(k, JSON.stringify(a.slice(-3000))); } catch (e) {} }
  }
  function lsRemoveVal(k, val) {
    var a = lsGetArr(k).filter(function (x) { return x !== val; });
    try { localStorage.setItem(k, JSON.stringify(a)); } catch (e) {}
  }
  function sendIssueReport(rec) {
    var url = (typeof api === "function") ? api("/api/study/report-issue") : "/api/study/report-issue";
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(rec)
    }).then(function (r) {
      if (!r.ok) throw new Error("http_" + r.status);
      return r.json();
    });
  }
  function flushReportQueue() {
    var q = lsGetArr(LS_RQUEUE);
    if (!q.length) return;
    var first = q[0];
    if (!isObj(first) || !first.qid) { q.shift(); try { localStorage.setItem(LS_RQUEUE, JSON.stringify(q)); } catch (e) {} return; }
    sendIssueReport(first).then(function () {
      var cur = lsGetArr(LS_RQUEUE).slice(1);
      try { localStorage.setItem(LS_RQUEUE, JSON.stringify(cur)); } catch (e) {}
    }).catch(function () {});
  }
  function tierLabel(t) {
    var s = String(t || "");
    if (s === "1") return "1단계 기초·필수";
    if (s === "2") return "2단계 실전";
    if (s === "3") return "3단계 심화";
    return "";
  }

  function loadQbankSummary() {
    var host = document.getElementById("homeQbankCard");
    if (!host) return;
    flushReportQueue();
    /* 261220-S2152A: 불러오기 입구가 동기 던져도 카드가 죽지 않게 거부로 바꾼다 */
    var _qbGet = Promise.resolve().then(function () {
      var _qbUrl = (typeof api === "function") ? api("/api/study/question-bank") : "/api/study/question-bank";
      return (typeof getJSONFast === "function") ? getJSONFast(_qbUrl, 120000)
        : fetch(_qbUrl).then(function (r) { return r.json(); });
    });
    _qbGet.then(function (d) {
      if (!isObj(d) || !d.ok || !isObj(d.totals)) return;
      _qbTotals = d.totals;
      var sk = isObj(d.totals.by_source_kind) ? d.totals.by_source_kind : {};
      var bt = isObj(d.totals.jinri_by_tier) ? d.totals.jinri_by_tier : {};
      var jinriActive = numOf(d.totals.jinri_active) || numOf(sk["기계의진리"]);
      var t1Total = numOf(bt["1"]) || 379;
      var solved = lsGetArr(LS_SOLVED).length;
      var pct = t1Total ? Math.min(100, Math.round((solved / t1Total) * 100)) : 0;
      host.innerHTML =
        '<div class="card" style="padding:14px;border:1px solid var(--line);border-radius:12px;background:var(--card)">' +
          '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">' +
            '<div style="flex:1;min-width:200px">' +
              '<div style="font-weight:800;font-size:.96rem">📘 《기계의 진리》 중심 문제은행 · ' + jinriActive.toLocaleString() + '제</div>' +
              '<div style="font-size:.78rem;color:var(--muted);margin-top:3px">1단계 기초 ' + numOf(bt["1"]) + ' · 2단계 실전 ' + numOf(bt["2"]) + ' · 3단계 심화 ' + numOf(bt["3"]) + ' (추가 610제·기본서 선택 가능)</div>' +
              '<div style="margin-top:6px;display:flex;align-items:center;gap:8px">' +
                '<div style="flex:1;height:6px;border-radius:999px;background:var(--soft,#eee);overflow:hidden">' +
                  '<div style="width:' + pct + '%;height:100%;background:var(--accent,#2563eb)"></div>' +
                '</div>' +
                '<span style="font-size:.72rem;color:var(--muted)">기초 풀이 ' + solved + '/' + t1Total + ' (' + pct + '%)</span>' +
              '</div>' +
            '</div>' +
            '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
              '<button class="btn sm primary" id="btnQbQuiz">기초 랜덤 20제</button>' +
              '<button class="btn sm soft" id="btnQbOpen">단계·과목 선택</button>' +
            '</div>' +
          '</div>' +
        '</div>';
      var _bq = document.getElementById("btnQbQuiz");
      if (_bq) _bq.onclick = function () { openQbankModal("기계의진리", "", "quiz", "1"); };
      var _bo = document.getElementById("btnQbOpen");
      if (_bo) _bo.onclick = function () { openQbankModal("기계의진리", "", "list", "1"); };
    }).catch(function () {});
  }

  function openQbankModal(initSk, initSubj, initMode, initTier) {
    var old = document.getElementById("qbankOverlay");
    if (old) old.remove();
    var useSk = initSk || "기계의진리";
    var useTier = (initTier !== undefined) ? String(initTier) : "1";
    var ov = document.createElement("div");
    ov.id = "qbankOverlay";
    ov.style.cssText = "position:fixed;inset:0;z-index:990;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;padding:12px";
    var subjects = ["", "기계재료", "기계공작법", "재료역학", "열역학", "유체역학", "기계설계", "유압기기", "기계일반", "전과목"];
    var subOpts = subjects.map(function (s) {
      return '<option value="' + escH(s) + '"' + (s === initSubj ? " selected" : "") + '>' + (s || "전체 과목") + '</option>';
    }).join("");
    var bt = (_qbTotals && isObj(_qbTotals.jinri_by_tier)) ? _qbTotals.jinri_by_tier : {};
    var t1Total = numOf(bt["1"]) || 379;
    var solved = lsGetArr(LS_SOLVED).length;
    var pct = t1Total ? Math.min(100, Math.round((solved / t1Total) * 100)) : 0;

    ov.innerHTML =
      '<div style="width:min(760px,100%);max-height:90vh;overflow:auto;background:var(--bg,#fff);color:var(--ink,#18181b);border-radius:16px;padding:16px;box-shadow:0 20px 50px rgba(0,0,0,.3)">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px">' +
          '<strong style="font-size:1rem">📘 《기계의 진리》 중심 문제은행</strong>' +
          '<button class="btn sm soft" id="qbCloseBtn">닫기</button>' +
        '</div>' +
        '<div style="margin-bottom:10px;padding:8px 10px;border-radius:10px;background:var(--soft,#f4f4f5)">' +
          '<div style="display:flex;justify-content:space-between;font-size:.76rem;margin-bottom:4px">' +
            '<span><strong>1단계 기초·필수 진행률</strong></span>' +
            '<span id="qbTier1Stat">' + solved + ' / ' + t1Total + ' (' + pct + '%)</span>' +
          '</div>' +
          '<div style="height:7px;border-radius:999px;background:rgba(0,0,0,.08);overflow:hidden">' +
            '<div id="qbTier1Bar" style="width:' + pct + '%;height:100%;background:var(--accent,#2563eb);transition:width .25s"></div>' +
          '</div>' +
        '</div>' +
        '<div id="qbTierTabs" style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:10px">' +
          '<button class="btn sm ' + (useTier === "1" ? "primary" : "soft") + '" data-tier="1">1단계 기초·필수</button>' +
          '<span id="qbAdvWrap" style="display:inline-flex;gap:6px;align-items:center">' +
            '<button class="btn sm soft" id="qbAdvToggle">2·3단계 실전·심화 ▸</button>' +
            '<span id="qbAdvBtns" style="display:' + ((useTier === "2" || useTier === "3" || useTier === "") ? "inline-flex" : "none") + ';gap:6px">' +
              '<button class="btn sm ' + (useTier === "2" ? "primary" : "soft") + '" data-tier="2">2단계 실전</button>' +
              '<button class="btn sm ' + (useTier === "3" ? "primary" : "soft") + '" data-tier="3">3단계 심화</button>' +
              '<button class="btn sm ' + (useTier === "" ? "primary" : "soft") + '" data-tier="">전체 단계</button>' +
            '</span>' +
          '</span>' +
          '<label style="margin-left:auto;font-size:.76rem;display:inline-flex;align-items:center;gap:4px;cursor:pointer">' +
            '<input type="checkbox" id="qbExtChk"' + (useSk !== "기계의진리" ? " checked" : "") + '> 추가 문제 포함(610제·기본서)' +
          '</label>' +
        '</div>' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">' +
          '<select id="qbSk" class="field" style="padding:6px 8px;border-radius:8px;border:1px solid var(--line)">' +
            '<option value="기계의진리"' + (useSk === "기계의진리" ? " selected" : "") + '>기계의 진리 (' + (numOf(_qbTotals && isObj(_qbTotals.by_source_kind) ? _qbTotals.by_source_kind["기계의진리"] : 0) || 1493).toLocaleString() + ')</option>' +
            '<option value="610제"' + (useSk === "610제" ? " selected" : "") + '>610제 (610)</option>' +
            '<option value="기본서_확인"' + (useSk === "기본서_확인" ? " selected" : "") + '>기본서 확인문제 (484)</option>' +
            '<option value=""' + (useSk === "" ? " selected" : "") + '>전체 출처</option>' +
          '</select>' +
          '<select id="qbSubj" class="field" style="padding:6px 8px;border-radius:8px;border:1px solid var(--line)">' + subOpts + '</select>' +
          '<input id="qbKw" placeholder="키워드 검색" style="flex:1;min-width:120px;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit">' +
          '<button class="btn sm primary" id="qbRunQuiz">랜덤 20제</button>' +
          '<button class="btn sm soft" id="qbRunList">목록 보기</button>' +
          /* 261220-SCARD1: 지금 불러온 문제들을 1문제씩 카드로 넘겨 풀기 */
          '<button class="btn sm primary" id="qbRunCard">카드로 풀기</button>' +
        '</div>' +
        '<div id="qbMeta" style="font-size:.78rem;color:var(--muted);margin-bottom:8px"></div>' +
        '<div id="qbBody" style="display:flex;flex-direction:column;gap:12px"></div>' +
        '<div id="qbPager" style="display:none;align-items:center;justify-content:center;gap:8px;margin-top:12px">' +
          '<button class="btn sm soft" id="qbPrev">← 이전 20문제</button>' +
          '<span id="qbPageInfo" style="font-size:.78rem;color:var(--muted)"></span>' +
          '<button class="btn sm soft" id="qbNext">다음 20문제 →</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(ov);
    var _qbClose = document.getElementById("qbCloseBtn");
    if (_qbClose) _qbClose.onclick = function () { ov.remove(); };
    ov.onclick = function (e) { if (e.target === ov) ov.remove(); };
    var QB_PAGE = 20;
    var _qbState = { mode: initMode || "quiz", offset: 0, tier: useTier };

    var advToggle = document.getElementById("qbAdvToggle");
    var advBtns = document.getElementById("qbAdvBtns");
    if (advToggle && advBtns) {
      advToggle.onclick = function () {
        var open = advBtns.style.display !== "none";
        advBtns.style.display = open ? "none" : "inline-flex";
        advToggle.textContent = open ? "2·3단계 실전·심화 ▸" : "2·3단계 접기 ▾";
      };
    }
    var tierTabEls = ov.querySelectorAll("#qbTierTabs [data-tier]");
    tierTabEls.forEach(function (tb) {
      tb.onclick = function () {
        _qbState.tier = String(tb.getAttribute("data-tier") || "");
        tierTabEls.forEach(function (x) {
          var active = (x === tb);
          x.classList.toggle("primary", active);
          x.classList.toggle("soft", !active);
        });
        runFetch(_qbState.mode, 0);
      };
    });
    var extChk = document.getElementById("qbExtChk");
    if (extChk) {
      extChk.onchange = function () {
        var skSel = document.getElementById("qbSk");
        if (skSel && !extChk.checked && skSel.value !== "기계의진리") skSel.value = "기계의진리";
        runFetch(_qbState.mode, 0);
      };
    }

    function runFetch(mode, offset) {
      if (offset === undefined) offset = 0;
      mode = mode || "quiz";
      if (mode !== "quiz" && mode !== "list") return; /* 261221-2115B 깨진 방식·쪽 위치면 엉뚱한 조회 방지 */
      if (typeof offset !== "number" || !isFinite(offset) || offset < 0 || Math.floor(offset) !== offset) return;
      _qbState.mode = mode;
      _qbState.offset = offset;
      var _skEl = document.getElementById("qbSk");
      var _subjEl = document.getElementById("qbSubj");
      var _kwEl = document.getElementById("qbKw");
      var _extEl = document.getElementById("qbExtChk");
      var sk = _skEl ? _skEl.value : "기계의진리";
      var incExt = (_extEl && _extEl.checked) || (sk && sk !== "기계의진리") || (sk === "");
      if (_extEl && !_extEl.checked && sk !== "기계의진리") incExt = false;
      var subj = _subjEl ? _subjEl.value : "";
      var kw = _kwEl ? String(_kwEl.value || "").trim() : "";
      var url = api("/api/study/question-bank") + "?limit=" + QB_PAGE + "&offset=" + offset + "&mode=" + encodeURIComponent(mode) +
        (mode === "quiz" ? "&answered_only=1" : "") +
        (sk ? "&source_kind=" + encodeURIComponent(sk) : "") +
        (incExt ? "&include_ext=1" : "") +
        (_qbState.tier ? "&tier=" + encodeURIComponent(_qbState.tier) : "") +
        (subj ? "&subject=" + encodeURIComponent(subj) : "") +
        (kw ? "&q=" + encodeURIComponent(kw) : "");
      var body = document.getElementById("qbBody");
      if (!body) return;
      var pager = document.getElementById("qbPager");
      if (pager) pager.style.display = "none";
      body.innerHTML = '<div style="padding:16px;color:var(--muted)">문제를 불러오는 중...</div>';
      Promise.resolve().then(function () { return fetch(url); }).then(function (r) { return r.json(); }).then(function (d) {
        if (document.getElementById("qbBody") !== body) return;
        if (!isObj(d) || !d.ok) { body.innerHTML = '<div>불러오기 실패</div>'; return; }
        var hiddenIds = lsGetArr(LS_HIDDEN);
        var _items = arrOf(d.items).filter(function (it) {
          return isObj(it) && typeof (it.q_display || it.q) === "string" && (it.q_display || it.q) && hiddenIds.indexOf(String(it.id || "")) === -1;
        });
        _lastItems = _items;  /* 261220-SCARD1: 카드로 풀기 버튼이 쓴다 */
        var _total = numOf(d.total_matched);
        var _shown = Math.min(numOf(d.count) || _items.length, _items.length);
        var _from = _shown ? offset + 1 : 0;
        var _to = offset + _shown;
        var _pageNo = Math.floor(offset / QB_PAGE) + 1;
        var _pageCnt = Math.max(1, Math.ceil(_total / QB_PAGE));
        var _meta = "검색 결과 " + _total.toLocaleString() + "문제 중 ";
        if (mode === "list" && _total > QB_PAGE) {
          _meta += _from + "~" + _to + "번 표시 (" + _pageNo + "/" + _pageCnt + "장)";
        } else {
          _meta += _shown + "문제 표시";
        }
        var _metaEl = document.getElementById("qbMeta");
        if (_metaEl) _metaEl.textContent = _meta;
        if (!_items.length) { body.innerHTML = '<div style="padding:16px;color:var(--muted)">조건에 맞는 문제가 없어요.</div>'; return; }
        if (pager && mode === "list" && _total > QB_PAGE) {
          pager.style.display = "flex";
          var prev = document.getElementById("qbPrev");
          var next = document.getElementById("qbNext");
          var _pi = document.getElementById("qbPageInfo");
          if (!prev || !next) { pager.style.display = "none"; }
          else {
            if (_pi) _pi.textContent = _pageNo + " / " + _pageCnt + "장";
            var hasPrev = offset > 0;
            var hasNext = offset + _shown < _total;
            prev.disabled = !hasPrev;
            next.disabled = !hasNext;
            prev.style.opacity = hasPrev ? "1" : ".45";
            next.style.opacity = hasNext ? "1" : ".45";
            prev.onclick = function () { if (hasPrev) { runFetch("list", Math.max(0, offset - QB_PAGE)); var w = document.getElementById("qbankOverlay"); if (w) w.scrollTop = 0; } };
            next.onclick = function () { if (hasNext) { runFetch("list", offset + QB_PAGE); var w2 = document.getElementById("qbankOverlay"); if (w2) w2.scrollTop = 0; } };
          }
        }
        body.innerHTML = _items.map(function (it, idx) {
          var qid = String(it.id || "");
          var qText = it.q_display || it.q || "";
          var tTag = tierLabel(it.tier);
          var chs = arrOf(it.choices).map(function (c, ci) {
            if (typeof c !== "string" || !c) return "";
            return '<button class="choice qb-ch" data-qid="' + escH(qid) + '" data-tier="' + escH(String(it.tier || "")) + '" data-ans="' + escH(it.answer) + '" data-idx="' + (ci + 1) + '" style="text-align:left;padding:8px 10px;border-radius:8px;border:1px solid var(--line);margin-top:4px;width:100%">' + escH(c) + '</button>';
          }).join("");
          return '<div class="qb-item" data-qid="' + escH(qid) + '" style="padding:12px;border:1px solid var(--line);border-radius:12px">' +
            '<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:4px">' +
              '<div style="font-size:.75rem;color:var(--muted)">[' + escH(it.source_kind) + ' · ' + escH(it.subject) + (tTag ? ' · ' + escH(tTag) : '') + '] ' + escH(it.source) + '</div>' +
              '<button class="btn sm soft qb-report-btn" data-qid="' + escH(qid) + '" style="font-size:.72rem;padding:2px 8px">⚠ 이상해요</button>' +
            '</div>' +
            '<div style="font-weight:700;line-height:1.5;margin-bottom:6px">' + (offset + idx + 1) + '. ' + escH(qText) + '</div>' +
            '<div>' + chs + '</div>' +
            '<div class="qb-exp" hidden style="margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--soft);font-size:.82rem;line-height:1.5">' +
              '<div><strong>정답: ' + escH(it.answer || "미확인") + '</strong></div>' +
              (it.answer_note ? '<div style="margin-top:2px;color:var(--muted)">' + escH(it.answer_note) + '</div>' : '') +
              (it.explain ? '<div style="margin-top:4px;white-space:pre-line">' + escH(it.explain) + '</div>' : '') +
            '</div>' +
          '</div>';
        }).join("");
        body.querySelectorAll(".qb-ch").forEach(function (btn) {
          btn.onclick = function () {
            var box = btn.closest ? btn.closest(".qb-item") : null;
            var exp = box ? box.querySelector(".qb-exp") : null;
            if (exp) exp.hidden = false;
            var ans = String(btn.getAttribute("data-ans") || "");
            var ci = btn.getAttribute("data-idx");
            if (typeof ci !== "string" || !/^[1-9]\d*$/.test(ci.trim())) return; /* 261221-2055B 깨진 보기번호면 빈값 정답 채점 방지 */
            ci = ci.trim();
            var circ = ["①","②","③","④","⑤"][Number(ci) - 1] || ci;
            if (!ans) { return; }
            var ok = (ans.indexOf(circ) !== -1 || ans === ci);
            btn.classList.add(ok ? "right" : "wrong");
            var qid = btn.getAttribute("data-qid") || "";
            /* 261221-STUDY-TWIN1: 틀렸을 때 같은 개념 쌍둥이 문제 1~2개 바로 풀기 (STUDY_TWIN_V1=0 끄기) */
            if (!ok && qid && exp && !exp.querySelector(".qb-twin-wrap")) {
              var _twinOff = false;
              try { _twinOff = localStorage.getItem("STUDY_TWIN_V1") === "0" || /[?&]twin_v1=0/.test(location.search || ""); } catch (e) {}
              if (!_twinOff) {
                var _tw = document.createElement("div");
                _tw.className = "qb-twin-wrap";
                _tw.style.marginTop = "8px";
                _tw.innerHTML = '<button type="button" class="btn sm primary qb-twin-btn" style="min-height:44px">비슷한 문제 바로 풀기</button><div class="qb-twin-body"></div>';
                exp.appendChild(_tw);
                _tw.querySelector(".qb-twin-btn").onclick = function () {
                  var _tb = _tw.querySelector(".qb-twin-body");
                  _tb.innerHTML = '<div style="margin-top:6px;color:var(--muted)">비슷한 문제를 찾는 중…</div>';
                  var _tu = (typeof api === "function") ? api("/api/study/twin-questions?qid=" + encodeURIComponent(qid)) : ("/api/study/twin-questions?qid=" + encodeURIComponent(qid));
                  fetch(_tu, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (d) {
                    var _items = (d && Array.isArray(d.items)) ? d.items.slice(0, 2) : [];
                    if (!_items.length) { _tb.innerHTML = '<div style="margin-top:6px;color:var(--muted)">비슷한 문제가 아직 없어요.</div>'; return; }
                    _tb.innerHTML = _items.map(function (ti) {
                      var _chs = arrOf(ti.choices).map(function (c, ci2) {
                        if (typeof c !== "string" || !c) return "";
                        return '<button type="button" class="choice qb-twin-ch" data-ans="' + escH(ti.answer) + '" data-idx="' + (ci2 + 1) + '" style="text-align:left;padding:8px 10px;border-radius:8px;border:1px solid var(--line);margin-top:4px;width:100%;min-height:44px">' + escH(c) + '</button>';
                      }).join("");
                      return '<div class="qb-twin-item" style="margin-top:8px;padding:10px;border:1px dashed var(--line);border-radius:10px;background:var(--card)">' +
                        '<div style="font-weight:700;line-height:1.5">' + escH(ti.q) + '</div><div>' + _chs + '</div>' +
                        '<div class="qb-twin-exp" hidden style="margin-top:6px"><strong>정답: ' + escH(ti.answer || "미확인") + '</strong>' +
                        (ti.explain ? '<div style="margin-top:2px;white-space:pre-line;color:var(--muted)">' + escH(ti.explain) + '</div>' : '') + '</div></div>';
                    }).join("");
                    _tb.querySelectorAll(".qb-twin-ch").forEach(function (cb) {
                      cb.onclick = function () {
                        var _box = cb.closest ? cb.closest(".qb-twin-item") : null;
                        var _e = _box ? _box.querySelector(".qb-twin-exp") : null;
                        if (_e) _e.hidden = false;
                        var _a = String(cb.getAttribute("data-ans") || "");
                        var _ci = String(cb.getAttribute("data-idx") || "");
                        var _circ = ["①", "②", "③", "④", "⑤"][Number(_ci) - 1] || _ci;
                        cb.classList.add((_a.indexOf(_circ) !== -1 || _a === _ci) ? "right" : "wrong");
                      };
                    });
                  }).catch(function () { _tb.innerHTML = '<div style="margin-top:6px;color:var(--muted)">비슷한 문제를 불러오지 못했어요.</div>'; });
                };
              }
            }
            if (qid && String(btn.getAttribute("data-tier") || "") === "1") {
              lsAddUnique(LS_SOLVED, qid);
              var sCnt = lsGetArr(LS_SOLVED).length;
              var pNow = t1Total ? Math.min(100, Math.round((sCnt / t1Total) * 100)) : 0;
              var stEl = document.getElementById("qbTier1Stat");
              var bEl = document.getElementById("qbTier1Bar");
              if (stEl) stEl.textContent = sCnt + " / " + t1Total + " (" + pNow + "%)";
              if (bEl) bEl.style.width = pNow + "%";
            }
          };
        });
        body.querySelectorAll(".qb-report-btn").forEach(function (rbtn) {
          rbtn.onclick = function () {
            var qid = rbtn.getAttribute("data-qid") || "";
            var box = rbtn.closest ? rbtn.closest(".qb-item") : null;
            if (!qid || !box) return;
            lsAddUnique(LS_HIDDEN, qid);
            var origHtml = box.innerHTML;
            var cancelled = false;
            box.innerHTML = '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:.82rem;color:var(--muted)">' +
              '<span>이 문제를 숨겼어요 (5초 후 신고 전송)</span>' +
              '<button class="btn sm soft qb-undo-btn">되돌리기</button>' +
            '</div>';
            var ubtn = box.querySelector(".qb-undo-btn");
            var timer = setTimeout(function () {
              if (cancelled) return;
              box.remove();
              var rec = { qid: qid, reason: "이상해요_1탭", source: "qbank" };
              sendIssueReport(rec).catch(function () {
                var q = lsGetArr(LS_RQUEUE);
                q.push(rec);
                try { localStorage.setItem(LS_RQUEUE, JSON.stringify(q.slice(-100))); } catch (e) {}
              });
            }, 5000);
            if (ubtn) {
              ubtn.onclick = function () {
                cancelled = true;
                clearTimeout(timer);
                lsRemoveVal(LS_HIDDEN, qid);
                box.innerHTML = origHtml;
              };
            }
          };
        });
      }).catch(function () { if (document.getElementById("qbBody") === body) body.innerHTML = '<div>조회 오류</div>'; });
    }
    var _lastItems = [];
    var _rq = document.getElementById("qbRunQuiz");
    if (_rq) _rq.onclick = function () { runFetch("quiz"); };
    var _rc = document.getElementById("qbRunCard");
    if (_rc) _rc.onclick = function () {
      if (typeof studyCardPlay !== "function") { toast("카드 풀이를 불러오지 못했어요"); return; }
      if (!_lastItems.length) { toast("먼저 문제를 불러와 주세요"); return; }
      studyCardPlay(_lastItems, { label: "문제은행 카드 풀이" });
    };
    var _rl = document.getElementById("qbRunList");
    if (_rl) _rl.onclick = function () { runFetch("list"); };
    runFetch(initMode || "quiz");
  }
  /* AA027: 문제은행 요약은 첫 화면 뒤 한가한 때 받습니다. */
  function scheduleQbankSummary() {
    var _run = function () {
      if (window.requestIdleCallback) requestIdleCallback(loadQbankSummary, { timeout: 2800 });
      else loadQbankSummary();
    };
    setTimeout(_run, 900);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", scheduleQbankSummary);
  } else {
    scheduleQbankSummary();
  }
})();
