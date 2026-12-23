/* study_handle.js — 액션 디스패처(handle): data-act → 기능 연결
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
/* 261220-S2131A: 요소·응답 모양이 깨져도 액션 연결이 동기 던지지 않게 */
function _hdArr(x) { return Array.isArray(x) ? x : []; }
function _hdObj(x) { return (x && typeof x === "object" && !Array.isArray(x)) ? x : null; }
function _hdItems(x) { return _hdArr(x).filter(function (v) { return _hdObj(v); }); }
function _hdUnitVU(v,u){ /* 261221-2015B 빈값·깨진표기 방지 권1-7 단원1-16 */ return (typeof v==="string"&&typeof u==="string"&&/^[1-7]$/.test(v.trim())&&/^(?:[1-9]|1[0-6])$/.test(u.trim()))?[v.trim(),u.trim()]:null; }
function _hdUnitMatch(x) { return (typeof x === "string") ? x.match(/^v(\d+)-u(.+)$/) : null; } /* 261221-S1224A: 배열·덩어리 단원번호는 글자로 둔갑시키지 않는다 */
function handle(act, el) {
  if (!_hdObj(el) || !_hdObj(el.dataset)) el = { dataset: {}, getAttribute: function () { return null; }, parentNode: null };
  if (String(act || "").indexOf("exm-") === 0) { exmAct(act, el); return; }
  if (String(act || "").indexOf("commute-") === 0) {
    if (window.STUDY_COMMUTE) {
      if (act === "commute-start") STUDY_COMMUTE.start();
      else if (act === "commute-reload") STUDY_COMMUTE.paint();
      return;
    }
  }
  if (String(act || "").indexOf("today-") === 0 || act === "home-more") {
    if (window.STUDY_TODAY) {
      if (act === "today-start") STUDY_TODAY.start();
      else if (act === "today-reload") STUDY_TODAY.paint();
      else if (act === "today-wrong") STUDY_TODAY.startWrong();
      else if (act === "home-more") STUDY_TODAY.toggleMore(el);
      return;
    }
  }
  switch (act) {
    case "nav": setView(el.dataset.view); break;
    case "subject":
      S.subject = el.dataset.k; S.seg = "study"; S.volume = null;
      renderTabs(); setView("hub");
      break;
    case "quick": S.subject = el.dataset.k; S.seg = "study"; renderTabs(); setView("hub"); break;
    case "today-review":
      getJSON(api("/api/study/today-review")).then(function (d) {
        var items = _hdItems(_hdObj(d) ? d.items : null).map(function (x) { x.subject = x.subject || "machine"; return x; });
        if (!items.length) { toast("복습할 문제가 없습니다"); return; }
        var withChoices = items.filter(function (x) { return _hdArr(x.choices).length; });
        if (withChoices.length >= 1) startRun(withChoices, { label: "오늘 5분 복습", subject: items[0].subject });
        else openReviewCards(items);
      }).catch(function () { toast("복습 문제를 불러오지 못했습니다"); });
      break;
    case "seg-lib": S.seg = "library"; renderHub(); break;
    case "design-open": if (window.AppShared && AppShared.design && AppShared.design.openSheet) AppShared.design.openSheet(); break;
    case "settings": layer($("settings"), true); applyView(); break;
    case "settings-close": layer($("settings"), false); break;
    case "set-theme": VIEW.theme = el.dataset.v; applyView(); break;
    case "set-design": VIEW.design = el.dataset.v; applyView(); break;
    case "set-size": VIEW.size = el.dataset.v; applyView(); break;
    case "set-font": VIEW.font = el.dataset.v; applyView(); break;
    case "set-lh": VIEW.lh = el.dataset.v; applyView(); break;
    case "set-pad": VIEW.pad = el.dataset.v; applyView(); break;
    case "libscope": S.libScope = !S.libScope; renderLib(); break;
    case "libq-clear": clearLibQ(); break;
    case "fav": {
      var on = toggleFav(el.dataset.rel);
      toast(on ? "즐겨찾기 상단 고정" : "즐겨찾기 해제");
      renderLib();
      break;
    }
    case "open-doc": openDoc(el.dataset.rel, el.dataset.ext); break;
    case "resume": { var l = storeJSON("study.last"); if (l && l.rel) openDoc(l.rel, l.type === "pdf" ? "pdf" : "md"); break; }
    case "volume":
      S.volume = el.dataset.v;
      if (!S.units) ensure("units", api("/api/study/units")).then(function () { setView("units"); });
      else setView("units");
      break;
    case "back-hub": setView("hub"); break;
    case "unit": case "open-unit": { var _vu=_hdUnitVU(el.dataset.v,el.dataset.u); if(!_vu){toast("단원 정보가 없습니다");break;} openUnit(_vu[0],_vu[1]); break; }
    case "unit-check": { var _vc=_hdUnitVU(el.dataset.v,el.dataset.u); if(!_vc) break; closeFocus(); startUnitChecks(_vc[0],_vc[1]); break; }
    case "unit-concept": { var _vn=_hdUnitVU(el.dataset.v,el.dataset.u); if(!_vn) break; closeFocus(); openUnitConcepts("v"+_vn[0]+"-u"+_vn[1]); break; }
    case "volume-start": if (S.volume) startVolumeChecks(S.volume); break;
    case "focus-close": closeFocus(); break;
    case "major-random": startMajorRandom(20); break;
    case "major-rounds": openRounds(); break;
    case "ox-hub": openOxHub(); break;
    case "major-round": startMajorRound(el.dataset.r); break;
    case "ox-set": startOxSet(el.dataset.k); break;
    case "ncs-area": openNcsArea(el.dataset.k); break;
    case "ncs-start": startNcsProblems(el.dataset.k, el.dataset.l); break;
    case "ncs-theory": openNcsTheory(); break;
    case "ncs-sheet": openNcsSheet(); break;
    case "aa012-mock": _aa012MockOpen(el.dataset.k); break;
    case "aa012-mock-start": _aa012MockStart(el.dataset.k, el.dataset.s); break;
    case "ncs-unit": openNcsUnit(el.dataset.k, el.dataset.u); break;
    case "ncs-unit-start": startNcsUnit(el.dataset.k, el.dataset.u); break;
    case "ncs-sheet-open": { var _ns = el.dataset.idx; openNcsSheetItem((typeof _ns === "string" && /^\d+$/.test(_ns.trim())) ? Number(_ns.trim()) : NaN); break; } /* 261221-1720A 요약 위치값 빈값·16진이 첫 항목 열기 방지 */
    case "law-study": openLawStudy(el.dataset.k); break;
    case "law-unit-sec": { var _ls = el.dataset.idx; openLawStudy(el.dataset.k, (typeof _ls === "string" && /^\d+$/.test(_ls.trim())) ? Number(_ls.trim()) : NaN); break; } /* 261221-1727A 법령 단원 위치값 빈값·16진이 첫 장 열기 방지 */
    case "law-unit-toc": openLawStudy(el.dataset.k); break;
    case "law-unit-all": openLawStudy(el.dataset.k, "all"); break;
    case "law-study-ox": startOxSet("ox80l"); break;
    case "law-diff": openLawDiffCards("all"); break;
    case "law-diff-filter": openLawDiffCards(el.getAttribute("data-f") || "all"); break;
    case "law-traps": startOxSet("lawtraps"); break;
    case "law-act": openLawAct(el.dataset.k); break;
    case "law-article": openLawArticle(el.dataset.actId, el.dataset.no); break;
    case "law-back": openLawAct(el.dataset.actId); break;
    case "law-mask": MASK = !MASK; reRenderArticle(); break;
    case "law-search-open": openLawSearch(); break;
    case "law-do-search": lawDoSearch(); break;
    case "law-upcoming": openLawUpcoming(); break;
    case "law-ox": startOxSet("ox80l"); break;
    case "law-concept": openLawConcept(); break;
    case "law-rel-unit": {
      var _qt = el.dataset.t || "";
      getJSON(api("/api/study/related?q=" + encodeURIComponent(_qt) + "&cat=major&limit=3"), { timeout: 8000 }).then(function (d) {
        var _u = _hdItems(_hdObj(d) ? d.units : null)[0];
        if (_u) { if ($("reader") && $("reader").classList.contains("on")) closeReader(); openUnit(_u.volume, _u.no); }
        else { var _c = _hdItems(_hdObj(d) ? d.concepts : null)[0]; if (_c) openConcept(_c.id); else toast("관련 단원을 찾지 못했습니다"); }
      }).catch(function () { toast("관련 단원을 찾지 못했습니다"); });
      break;
    }
    case "unit-textbook": openUnitTextbook(); break;
    case "unit-tb-style": S.tbStyle = el.dataset.s || "brief"; renderUnitTextbook(); break;
    case "tb-unit-check": { var _vt=_hdUnitVU(el.dataset.v,el.dataset.u); if(!_vt) break; closeReader(); closeFocus(); startUnitChecks(_vt[0],_vt[1]); break; }
    case "tb-wrong": closeReader(); closeFocus(); setView("wrong"); break;
    case "tb-next-unit": { var _vx=_hdUnitVU(el.dataset.v,el.dataset.u); if(_vx) openUnitNeighbor(_vx[0],_vx[1],1,true); break; }
    case "tb-prev-unit": { var _vp=_hdUnitVU(el.dataset.v,el.dataset.u); if(_vp) openUnitNeighbor(_vp[0],_vp[1],-1,true); break; }
    case "unit-tb-open": { var _vo=_hdUnitVU(el.dataset.v,el.dataset.u); if(!_vo) break; closeReader(); closeFocus(); S.autoTb=true; openUnit(_vo[0],_vo[1]); break; }
    case "jinri-unit-list": openJinriUnitList(el.dataset.uid); break;
    case "jinri-open": openJinriQuestion(el.dataset.uid, el.dataset.id); break;
    case "jinri-unit-solve": startJinriUnit(el.dataset.uid); break;
    case "jinri-solve-one": startJinriOne(el.dataset.uid, el.dataset.id); break;
    case "result-textbook": {
      var _rtm = _hdUnitMatch((_hdObj(typeof R !== "undefined" ? R : null) || {}).unitId);
      closeRun();
      if (_rtm) { S.autoTb = true; openUnit(_rtm[1], _rtm[2]); }
      break;
    }
    case "result-next-unit": {
      var _rnm = _hdUnitMatch((_hdObj(typeof R !== "undefined" ? R : null) || {}).unitId);
      var _rv = _rnm ? _rnm[1] : "", _rn = _rnm ? _rnm[2] : "";
      closeRun();
      if (_rnm) openUnitNeighbor(_rv, _rn, 1, false);
      break;
    }
    case "ncs-tb-area-open": openNcsTextbook(ncsAreaIdx(el.dataset.k)); break;
    case "ncs-tb-module-open": openNcsTbModule(el.dataset.k, el.dataset.u); break;
    case "law-tb-article": openLawArticleTextbook(el.dataset.actId, el.dataset.no); break;
    case "iv-tb-from-kw": {
      /* 261221-1746A: 모르는 키워드·constructor·비정수/음수 단원값이면 첫 단원·목록이 대신 열리지 않게 한다 */
      var _ik = (el && el.dataset && typeof el.dataset.k === "string") ? el.dataset.k : "";
      var _imap = (typeof IV_KW_UNIT === "object" && IV_KW_UNIT !== null) ? IV_KW_UNIT : null;
      var _iu2 = (_imap && Object.prototype.hasOwnProperty.call(_imap, _ik)) ? _imap[_ik] : null;
      if (typeof _iu2 !== "number" || !isFinite(_iu2) || Math.floor(_iu2) !== _iu2 || _iu2 < 0) { toast("이 주제의 교재 단원을 찾지 못했습니다"); break; }
      openIvTextbook(_iu2);
      break;
    }
    case "subject-tb":
      if (["machine", "ncs", "law", "interview", "corp"].indexOf(el.dataset.k) < 0) break;
      S.subject = el.dataset.k; S.seg = "study"; S.volume = null;
      renderTabs(); setView("hub");
      break;
    case "unit-law": openUnitLaw(); break;
    case "law-quick": {
      var _qq = $("lawQ");
      if (_qq) { _qq.value = el.dataset.q || ""; }
      lawDoSearch();
      break;
    }
    case "rel-law": {
      var _rq = _hdArr(_hdObj(typeof R !== "undefined" ? R : null) ? R.q : null)[R.i];
      if (!_rq) break;
      openLawSearch();
      var _lq2 = $("lawQ");
      if (_lq2) { _lq2.value = String(_rq.section || _rq.q || "").slice(0, 20); lawDoSearch(); }
      break;
    }
    case "uni-search": doUniSearch(); break;
    case "mock-20": startMock(20, 20); break;
    case "mock-40": startMock(40, 40); break;
    case "memo-save": {
      var _ta = $("memoBox");
      if (!_ta) break;
      var _k = _ta.dataset.memoKey || "";
      fetch(api("/api/study/memos"), { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: _k, text: _ta.value }) }).then(function () {
          var _st = $("memoState"); if (_st) _st.textContent = "저장했어요";
          toast("메모 저장했어요");
        }).catch(function () { toast("메모 저장에 실패했어요"); });
      break;
    }
    case "resume-recent": {
      var _k2 = el.dataset.kind, _r = String(el.dataset.ref || "");
      if (_k2 === "unit") { var _m = _r.match(/^v(\d+)-u(.+)$/); if (_m) openUnit(_m[1], _m[2]); }
      else if (_k2 === "law") { var _p = _r.split("/"); if (_p.length >= 2) openLawArticle(_p[0], _p.slice(1).join("/")); }
      else if (_k2 === "doc") { openDoc(_r, /\.pdf$/i.test(_r) ? "pdf" : "md"); }
      else if (_k2 === "quiz") {
        if (_r.indexOf("unit:") === 0) { var _u2 = _r.slice(5).match(/^v(\d+)-u(.+)$/); if (_u2) startUnitChecks(_u2[1], _u2[2]); }
        else { S.subject = "machine"; S.seg = "study"; renderTabs(); setView("hub"); }
      }
      break;
    }
    case "corp-sec": { var _cs = el.dataset.idx; openCorpSec((typeof _cs === "string" && /^\d+$/.test(_cs.trim())) ? Number(_cs.trim()) : NaN); break; } /* 261221-1720A 기업정보 위치값 빈값·16진이 첫 항목 열기 방지 */
    case "ncs-textbook": openNcsTextbook(); break;
    case "ncs-tb-area": { var _ta = el.dataset.a; openNcsTextbook((typeof _ta === "string" && /^\d+$/.test(_ta.trim())) ? Number(_ta.trim()) : NaN); break; } /* 261221-1738A 교재 영역 위치값 빈값·16진이 첫 영역 열기 방지 */
    case "ncs-tb-unit": { var _ta2 = el.dataset.a, _tu = el.dataset.u; openNcsTextbook((typeof _ta2 === "string" && /^\d+$/.test(_ta2.trim())) ? Number(_ta2.trim()) : NaN, (typeof _tu === "string" && /^\d+$/.test(_tu.trim())) ? Number(_tu.trim()) : NaN); break; } /* 261221-1738A 교재 단원 위치값 빈값·16진이 첫 단원 열기 방지 */
    case "iv-textbook": openIvTextbook(); break;
    case "iv-tb-unit": { var _iu = el.dataset.u; openIvTextbook((typeof _iu === "string" && /^\d+$/.test(_iu.trim())) ? Number(_iu.trim()) : NaN); break; } /* 261221-1738A 면접 교재 단원 위치값 빈값·16진이 첫 단원 열기 방지 */
    case "iv-list": renderInterviewList(el.dataset.k); break;
    case "iv-kw": openInterviewKeyword(el.dataset.k); break;
    case "iv-home": renderHub(); break;
    case "iv-open": openInterviewCard(el.dataset.id, el.dataset.k); break;
    case "iv-done": toggleIvDone(el.dataset.id); break;
    case "iv-save-memo": {
      var memo = _hdObj(storeJSON("study.ivmemo")) || {}, ta = $("ivMemo");
      if (ta) {
        memo[el.dataset.id] = ta.value; storeJSON("study.ivmemo", memo);
        fetch(api("/api/study/memos"), { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ key: "iv:" + el.dataset.id, text: ta.value }) }).catch(function () {});
        toast("메모 저장");
      }
      break;
    }
    case "ans": selectChoice(el.dataset.v); break;
    case "ans-reset": resetAnswer(); break;
    case "run-next": confirmQ(); break;
    case "run-close": closeRun(); break;
    case "why-more": {
      var w = $("whyBody");
      if (w) { w.classList.remove("clamp"); }
      if (el && el.parentNode) el.parentNode.removeChild(el);
      break;
    }
    case "result-wrong": closeRun(); setView("wrong"); break;
    case "result-weak": {
      getJSONSWR(api("/api/study/weak-plan?limit=3&per=3"), { timeout: 10000 }).then(function (d) {
        var qs = _hdItems(_hdObj(d) ? d.due_review : null).slice();
        _hdItems(_hdObj(d) ? d.sections : null).forEach(function (s) { _hdItems(s.questions).forEach(function (q) { qs.push(q); }); });
        if (!qs.length) { toast("약점 재출제 문항이 없습니다"); return; }
        startRun(qs.slice(0, 10), { label: "약점 단원 자동 재출제", subject: "machine" });
      }).catch(function () { toast("약점 문항을 불러오지 못했습니다"); });
      break;
    }
    case "resume-quiz": resumeSavedQuiz(); break;
    case "uni-qbank": {
      var qkw = el.dataset.q || "";
      getJSONSWR(api("/api/study/question-bank?answered_only=1&limit=10&q=" + encodeURIComponent(qkw)), { timeout: 8000 }).then(function (d) {
        var _qi = _hdItems(_hdObj(d) ? d.items : null); if (_qi.length) startRun(_qi, { label: "통합검색 문항", subject: "machine" });
        else toast("문항을 찾지 못했습니다");
      }).catch(function () { toast("문항을 불러오지 못했습니다"); });
      break;
    }
    case "uni-file": toast(el.dataset.path ? String(el.dataset.path).split("/").slice(-2).join("/") : "자료 색인"); break;
    case "story-cards-open": {
      openReader("비유 암기 카드", "명료체 핵심 요약");
      if ($("rdTools")) $("rdTools").innerHTML = '<button class="tbtn" data-act="rd-close">닫기</button>';
      if ($("rdBody")) $("rdBody").innerHTML = '<div class="rd-wrap" id="storyCardsBox"><div class="empty">불러오는 중…</div></div>';
      getJSONSWR(api("/api/study/story-cards"), {}, function (d) {
        var box = $("storyCardsBox");
        if (box && _hdObj(d) && Array.isArray(d.cards)) box.innerHTML = _hdItems(d.cards).map(renderStoryCardHtml).join("");
      }).then(function (d) {
        var box = $("storyCardsBox");
        if (box && _hdObj(d) && Array.isArray(d.cards)) box.innerHTML = _hdItems(d.cards).map(renderStoryCardHtml).join("");
      }).catch(function () {
        var box = $("storyCardsBox");
        if (box) box.innerHTML = '<div class="err">비유 카드를 불러오지 못했습니다.</div>';
      });
      break;
    }
    case "result-again": { var _R = _hdObj(typeof R !== "undefined" ? R : null) || {}; var qs = _hdArr(_R.q).slice(); if (qs.length) startRun(qs, { label: _R.label, subject: _R.subject, defer: _R.defer, mockMin: _R.mockMin }); break; }
    case "concept-open": openConcept(el.dataset.id); break;
    case "concept-unit": openUnitConcepts(el.dataset.u); break;
    case "rd-close": closeReader(); break;
    case "rd-list": if ($("reader")) $("reader").classList.toggle("list-on"); paintReaderList(); break;
    case "md-font": applyFont(el.dataset.v); break;
    case "md-theme": applyTheme(el.dataset.v); renderMdTools(); break;
    case "pdf-zoom": pdfZoom(el.dataset.v); break;
    case "pdf-fit": pdfFit(); break;
    case "pdf-goto": pdfGoto(el.dataset.v); break;
    case "pdf-raw": if (RD.rel) window.open(api("/api/study/file?path=" + encodeURIComponent(RD.rel)), "_blank"); break;
    case "wrong-solve": { var it = wrongItem(el.dataset.id); if (it) startRun([wrongToQ(it)], { label: "오답 다시 풀기", subject: it.subject }); break; }
    case "wrong-solve-all": {
      var items = _hdItems(_hdObj(typeof S !== "undefined" ? S : null) && _hdObj(S.wrong) ? S.wrong.items : null);
      if (!items.length) { toast("오답이 없습니다"); break; }
      startRun(items.map(wrongToQ), { label: "오답노트", subject: items[0].subject || "machine" });
      break;
    }
    case "wrong-concept": { var it2 = wrongItem(el.dataset.id); if (it2) openWrongConcept(it2); break; }
    case "wrong-save-current": { var cq = _hdArr(_hdObj(typeof R !== "undefined" ? R : null) ? R.q : null)[R.i]; if (cq) { saveWrong(cq, R.sel); toast("오답노트에 저장했습니다"); } break; }
    case "wrong-del":
      fetch(api("/api/study/wrong-notes"), { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "remove", id: el.dataset.id }) })
        .then(function () { toast("오답노트에서 뺐습니다"); loadWrong(); });
      break;
    case "plan-all": openPlanAll(); break;
    case "plan-jump": {
      var sub = String(el.dataset.k || "");
      S.subject = sub.indexOf("법") >= 0 ? "law" : sub.indexOf("NCS") >= 0 ? "ncs" : sub.indexOf("면접") >= 0 ? "interview" : "machine";
      S.seg = "library"; renderTabs(); setView("hub");
      break;
    }
    case "mynote-quiz-all": if (typeof startMyNotesQuiz === "function") startMyNotesQuiz({}); break;
    case "mynote-mock-20": if (typeof startMyNotesQuiz === "function") startMyNotesQuiz({ mock20: true }); break;
    case "mynote-quiz-one": if (typeof startMyNotesQuiz === "function") startMyNotesQuiz({ noteId: el.dataset.noteId || "", noteTitle: el.dataset.title || "" }); break;
    case "mynote-filter": S._myNoteSub = el.dataset.sub || "all"; if (typeof renderMyNotesHub === "function") renderMyNotesHub(); break;
    case "mynote-toggle": if (typeof toggleMyNoteCard === "function") toggleMyNoteCard(el.dataset.noteId || ""); break;
    case "jump-my-note": if (typeof jumpToSourceNote === "function") jumpToSourceNote(el.dataset.noteId || "", el.dataset.sectionId || "", el.dataset.paraId || ""); break;
    case "mynote-return-quiz": S._returnToQuiz = null; if (typeof resumeSavedQuiz === "function") resumeSavedQuiz(); break;
    default: break;
  }
}
