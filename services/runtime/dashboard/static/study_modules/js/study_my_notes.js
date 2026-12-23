/* study_my_notes.js — [내 요약집] 웜아이보리 줄노트 · 빈칸 4지선다 · 미니 모의고사 · 원문 1탭 점프
   《기계의 진리》 1,493제 본진 DB와 물리 격리된 study_my_notes.json / study_my_quiz.json 만 사용. */
"use strict";

(function () {
  function _mnOff() {
    try {
      if (window.STUDY_GOODNOTES_V1 === 0 || window.STUDY_GOODNOTES_V1 === "0") return true;
      if (localStorage.getItem("STUDY_GOODNOTES_V1") === "0") return true;
    } catch (e) {}
    return false;
  }

  function _mnObj(x) { return (x && typeof x === "object" && !Array.isArray(x)) ? x : {}; }
  function _mnArr(x) { return Array.isArray(x) ? x : []; }
  function _mnStr(x) { return typeof x === "string" ? x : (typeof x === "number" && isFinite(x) ? String(x) : ""); }

  window.studySwitchTab = function (tabKey) {
    if (!tabKey || typeof S === "undefined") return;
    S.subject = tabKey;
    S.seg = "study";
    S.volume = null;
    if (typeof renderTabs === "function") renderTabs();
    if (typeof setView === "function") setView("hub");
  };

  function _applyHighlightNow(sourceNoteId, paraId) {
    var sel = '[data-note-id="' + String(sourceNoteId).replace(/"/g, "") + '"][data-para-id="' + String(paraId).replace(/"/g, "") + '"]';
    var el = document.querySelector(sel);
    if (!el) return false;
    Array.prototype.forEach.call(document.querySelectorAll(".my-note-para.highlighted"), function (n) {
      n.classList.remove("highlighted");
    });
    el.classList.add("highlighted");
    try { el.scrollIntoView({ behavior: "smooth", block: "center" }); } catch (e) { el.scrollIntoView(); }
    return true;
  }

  window.jumpToSourceNote = function (sourceNoteId, sectionId, paraId) {
    if (!sourceNoteId || !paraId) return;
    var runEl = $("run");
    if (runEl && runEl.classList.contains("on") && typeof R !== "undefined" && R.q && R.q.length) {
      if (typeof saveQuizProgress === "function") {
        try { saveQuizProgress(); } catch (e) {}
      }
      S._returnToQuiz = {
        label: R.label || "오늘 분량",
        pos: (R.i + 1) + "/" + R.q.length
      };
    }
    if (typeof closeRun === "function") {
      try { closeRun(); } catch (e) {}
    }
    S._myNoteOpenId = sourceNoteId;
    S._myNoteSub = "all";
    S._myNoteQ = "";
    S._myNoteHighlight = { noteId: sourceNoteId, sectionId: sectionId || "", paraId: paraId };
    window.studySwitchTab("my_notes");
    requestAnimationFrame(function () {
      if (!_applyHighlightNow(sourceNoteId, paraId)) {
        setTimeout(function () { _applyHighlightNow(sourceNoteId, paraId); }, 220);
      }
    });
  };

  function loadMyNotesAll() {
    if (S.myNotes && S.myQuiz) {
      return Promise.resolve({ notes: S.myNotes, quiz: S.myQuiz });
    }
    var pNotes = fetch(api("/static/study_modules/data/study_my_notes.json"), { cache: "no-store", credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { items: {} }; })
      .catch(function () { return { items: {} }; });
    var pQuiz = fetch(api("/static/study_modules/data/study_my_quiz.json"), { cache: "no-store", credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { items: {} }; })
      .catch(function () { return { items: {} }; });
    return Promise.all([pNotes, pQuiz]).then(function (res) {
      S.myNotes = _mnObj(res[0]);
      S.myQuiz = _mnObj(res[1]);
      return { notes: S.myNotes, quiz: S.myQuiz };
    });
  }

  window.loadMyNotesAll = loadMyNotesAll;

  var _STOPWORDS = { "다음": 1, "설명": 1, "대한": 1, "옳은": 1, "아닌": 1, "틀린": 1, "경우": 1, "가장": 1, "무엇": 1, "어느": 1, "해당": 1, "특징": 1, "방법": 1, "원리": 1, "내용": 1, "이유": 1, "정답": 1, "해설": 1, "문제": 1 };
  function _extractTokens(text) {
    var raw = _mnStr(text).toLowerCase().replace(/[^가-힣a-z0-9\s]/g, " ").split(/\s+/);
    var seen = {}, out = [];
    for (var i = 0; i < raw.length && out.length < 18; i++) {
      var w = raw[i];
      if (w.length < 2 || _STOPWORDS[w] || seen[w]) continue;
      seen[w] = 1;
      out.push(w);
    }
    return out;
  }

  window.findMatchingMyNotePara = function (q) {
    q = _mnObj(q);
    if (q.source_note_id && q.para_id) {
      return {
        noteId: _mnStr(q.source_note_id),
        sectionId: _mnStr(q.section_id),
        paraId: _mnStr(q.para_id),
        title: _mnStr(q.section) || "내 요약집",
        page: 0,
        snippet: ""
      };
    }
    if (!S.myNotes || !S.myNotes.items) return null;
    var tokens = _extractTokens(_mnStr(q.q) + " " + _mnStr(q.section) + " " + _mnStr(q.why).slice(0, 120));
    if (!tokens.length) return null;
    var preferSub = q.subject === "machine" ? "기계일반" : (q.subject === "ncs" ? "NCS" : "");
    var notesObj = _mnObj(S.myNotes.items);
    var best = null, bestScore = 0;
    Object.keys(notesObj).forEach(function (nid) {
      var n = _mnObj(notesObj[nid]);
      if (preferSub && n.subject && n.subject !== preferSub) return;
      var titleLow = _mnStr(n.title).toLowerCase();
      var titleHit = 0;
      tokens.forEach(function (t) { if (titleLow.indexOf(t) >= 0) titleHit += 2; });
      _mnArr(n.sections).forEach(function (sec) {
        var secLow = _mnStr(sec.heading).toLowerCase();
        var secHit = titleHit;
        tokens.forEach(function (t) { if (secLow.indexOf(t) >= 0) secHit += 3; });
        _mnArr(sec.paragraphs).forEach(function (p) {
          var score = secHit;
          var pLow = _mnStr(p.text).toLowerCase();
          var emps = _mnArr(p.emphasized).join(" ").toLowerCase();
          var kws = _mnArr(p.keywords).join(" ").toLowerCase();
          tokens.forEach(function (t) {
            if (emps.indexOf(t) >= 0) score += 4;
            else if (kws.indexOf(t) >= 0) score += 3;
            else if (pLow.indexOf(t) >= 0) score += 2;
          });
          if (score > bestScore) {
            bestScore = score;
            best = {
              noteId: nid,
              sectionId: _mnStr(sec.section_id),
              paraId: _mnStr(p.para_id),
              title: _mnStr(n.title) || "내 요약집",
              page: p.page || 1,
              snippet: _mnStr(p.text).slice(0, 88)
            };
          }
        });
      });
    });
    return bestScore >= 4 ? best : null;
  };

  window.renderMyNoteJump = function (q, ok, hostId) {
    if (_mnOff()) return;
    var host = $(hostId);
    if (!host) return;
    loadMyNotesAll().then(function () {
      var target = $(hostId);
      if (!target) return;
      var m = window.findMatchingMyNotePara(q);
      if (!m) { target.innerHTML = ""; return; }
      var snip = m.snippet ? ('<div class="mn-jump-snip">' + esc(m.snippet) + (m.snippet.length >= 88 ? "…" : "") + "</div>") : "";
      target.innerHTML = '<div class="mn-jump-box">' +
        '<button class="btn sm ' + (ok ? "soft" : "primary") + '" data-act="jump-my-note" data-note-id="' + esc(m.noteId) + '" data-section-id="' + esc(m.sectionId) + '" data-para-id="' + esc(m.paraId) + '">' +
        '요약 원문 1초 점프 · ' + esc(m.title) + (m.page ? " (p." + m.page + ")" : "") +
        '</button>' + snip + '</div>';
    }).catch(function () {});
  };

  window.pickMyNotesForToday = function (count, rand) {
    if (_mnOff()) return Promise.resolve([]);
    return loadMyNotesAll().then(function (data) {
      var notesMap = _mnObj(_mnObj(data.notes).items);
      var allQ = _quizListFromDb(data.quiz, "", "all");
      if (!allQ.length) return [];
      var arr = allQ.slice();
      var r = typeof rand === "function" ? rand : Math.random;
      for (var i = arr.length - 1; i > 0; i--) {
        var j = Math.floor(r() * (i + 1));
        var t = arr[i]; arr[i] = arr[j]; arr[j] = t;
      }
      return _toRunItems(arr.slice(0, count || 3), notesMap);
    }).catch(function () { return []; });
  };

  function _quizListFromDb(quizDb, noteId, subjectFilter) {
    var itemsObj = _mnObj(_mnObj(quizDb).items);
    var out = [];
    Object.keys(itemsObj).forEach(function (qid) {
      var q = _mnObj(itemsObj[qid]);
      if (q.active === false) return;
      if (noteId && q.source_note_id !== noteId) return;
      if (subjectFilter && subjectFilter !== "all" && q.subject !== subjectFilter) return;
      var ch = _mnArr(q.choices).map(_mnStr).filter(Boolean);
      var ai = Number(q.answer_index);
      if (!q.stem || ch.length < 2 || !isFinite(ai) || ai < 0 || ai >= ch.length) return;
      out.push(q);
    });
    return out;
  }

  function _toRunItems(rawQuizzes, notesMap) {
    return rawQuizzes.map(function (q) {
      var note = _mnObj(notesMap[q.source_note_id]);
      var mkChoices = _mnArr(q.choices).map(function (c, idx) {
        return String.fromCharCode(0x2460 + idx) + " " + _mnStr(c);
      });
      var ansMark = String.fromCharCode(0x2460 + Number(q.answer_index));
      var origin = _mnStr(q.origin_text);
      var pageStr = q.page ? (" (p." + q.page + ")") : "";
      return {
        id: _mnStr(q.quiz_id),
        q: _mnStr(q.stem),
        choices: mkChoices,
        a: ansMark,
        explain: "원문 요약: " + origin + pageStr,
        section: _mnStr(note.title) || _mnStr(q.subject) || "내 요약집",
        subject: "my_notes",
        kind: "mc",
        source_note_id: _mnStr(q.source_note_id),
        section_id: _mnStr(q.section_id),
        para_id: _mnStr(q.para_id)
      };
    });
  }

  window.startMyNotesQuiz = function (opts) {
    opts = _mnObj(opts);
    if (_mnOff()) { toast("내 요약집 기능이 일시 중지되어 있어요"); return; }
    loadMyNotesAll().then(function (data) {
      var notesMap = _mnObj(_mnObj(data.notes).items);
      var list = _quizListFromDb(data.quiz, opts.noteId || "", opts.subject || "all");
      if (!list.length) { toast("출제할 빈칸 문제가 아직 없어요"); return; }
      if (opts.mock20) {
        list = list.slice().sort(function () { return Math.random() - 0.5; }).slice(0, 20);
      }
      var runItems = _toRunItems(list, notesMap);
      var label = opts.mock20
        ? "내 요약집 미니 모의고사 " + runItems.length + "제"
        : (opts.noteTitle ? (opts.noteTitle + " · 빈칸 문제") : "내 요약집 전체 문제집");
      if (typeof startRun === "function") {
        startRun(runItems, {
          label: label,
          subject: "my_notes",
          mockMin: opts.mock20 ? 20 : 0
        });
      }
    });
  };

  window.onMyNoteSearch = function () {
    var inp = $("myNoteQ");
    S._myNoteQ = inp ? inp.value : "";
    renderMyNotesBody();
  };

  function _renderParaHtml(noteId, secId, p, hi) {
    var isHi = hi && hi.noteId === noteId && hi.paraId === p.para_id;
    var text = _mnStr(p.text);
    var emps = _mnArr(p.emphasized);
    var kws = _mnArr(p.keywords);
    var badgeHtml = "";
    var showKws = emps.length ? emps : kws.slice(0, 3);
    if (showKws.length) {
      badgeHtml = '<div class="mn-kws">' + showKws.map(function (k) {
        return '<span class="mn-kw">' + esc(_mnStr(k)) + "</span>";
      }).join("") + "</div>";
    }
    return '<div class="my-note-para' + (isHi ? " highlighted" : "") + '" data-note-id="' + esc(noteId) + '" data-section-id="' + esc(secId) + '" data-para-id="' + esc(p.para_id) + '">' +
      '<div class="mn-ptxt">' + esc(text) + '<span class="mn-pg">p.' + (p.page || 1) + "</span></div>" +
      badgeHtml +
      "</div>";
  }

  function renderMyNotesBody() {
    var host = $("myNotesCards");
    if (!host || !S.myNotes) return;
    var notesObj = _mnObj(_mnObj(S.myNotes).items);
    var quizList = _quizListFromDb(S.myQuiz, "", "all");
    var qCountByNote = {};
    quizList.forEach(function (q) {
      qCountByNote[q.source_note_id] = (qCountByNote[q.source_note_id] || 0) + 1;
    });

    var subFilter = S._myNoteSub || "all";
    var qText = _mnStr(S._myNoteQ).trim().toLowerCase();
    var hi = S._myNoteHighlight || null;

    var notes = Object.keys(notesObj).map(function (k) { return _mnObj(notesObj[k]); }).filter(function (n) {
      if (!n.source_note_id) return false;
      if (subFilter !== "all" && n.subject !== subFilter) return false;
      if (qText) {
        var hay = (_mnStr(n.title) + " " + _mnStr(n.subject)).toLowerCase();
        var secMatch = _mnArr(n.sections).some(function (sec) {
          if (_mnStr(sec.heading).toLowerCase().indexOf(qText) >= 0) return true;
          return _mnArr(sec.paragraphs).some(function (p) { return _mnStr(p.text).toLowerCase().indexOf(qText) >= 0; });
        });
        if (hay.indexOf(qText) < 0 && !secMatch) return false;
      }
      return true;
    }).sort(function (a, b) {
      return _mnStr(a.subject).localeCompare(_mnStr(b.subject)) || _mnStr(a.title).localeCompare(_mnStr(b.title));
    });

    if (!notes.length) {
      host.innerHTML = '<div class="empty">표시할 요약 노트가 없어요.</div>';
      return;
    }

    host.innerHTML = notes.map(function (n) {
      var nid = _mnStr(n.source_note_id);
      var secs = _mnArr(n.sections);
      var paraCnt = secs.reduce(function (acc, s) { return acc + _mnArr(s.paragraphs).length; }, 0);
      var qCnt = qCountByNote[nid] || 0;
      var isOpen = (S._myNoteOpenId === nid) || !!qText;
      var bodyHtml = "";
      if (isOpen) {
        bodyHtml = secs.map(function (s) {
          var sid = _mnStr(s.section_id);
          var paras = _mnArr(s.paragraphs);
          return '<div class="mn-sec">' +
            '<div class="mn-sh">' + esc(_mnStr(s.heading)) + '</div>' +
            paras.map(function (p) { return _renderParaHtml(nid, sid, p, hi); }).join("") +
            "</div>";
        }).join("");
      }
      return '<div class="my-note-card' + (isOpen ? " open" : "") + '" data-card-note="' + esc(nid) + '">' +
        '<div class="mn-head">' +
          '<button class="mn-toggle" type="button" data-act="mynote-toggle" data-note-id="' + esc(nid) + '">' +
            '<span class="mn-subj">' + esc(_mnStr(n.subject) || "기계일반") + '</span>' +
            '<span class="mn-title">' + esc(_mnStr(n.title)) + '</span>' +
            '<span class="mn-meta">' + secs.length + '단원 · ' + paraCnt + '문단 · ' + qCnt + '문제</span>' +
          '</button>' +
          (qCnt > 0 ? '<button class="btn sm primary" type="button" data-act="mynote-quiz-one" data-note-id="' + esc(nid) + '" data-title="' + esc(_mnStr(n.title)) + '">문제 ' + qCnt + '</button>' : '') +
        '</div>' +
        (isOpen ? '<div class="mn-body">' + bodyHtml + '</div>' : '') +
      '</div>';
    }).join("");

    if (hi && hi.noteId && hi.paraId) {
      requestAnimationFrame(function () {
        if (_applyHighlightNow(hi.noteId, hi.paraId)) {
          S._myNoteHighlight = null;
        }
      });
    }
  }

  window.renderMyNotesHub = function () {
    if (_mnOff()) {
      $("hubTop").innerHTML = '<div class="kicker">내 요약집</div><h1 class="h1" style="margin-top:4px">일시 중지됨</h1><p class="lead">STUDY_GOODNOTES_V1=0 설정으로 내 요약집 기능이 비활성화되어 있어요.</p>';
      $("hubBody").innerHTML = "";
      return;
    }
    loadMyNotesAll().then(function (data) {
      if (S.seg !== "study" || S.subject !== "my_notes") return;
      var notesCount = Object.keys(_mnObj(_mnObj(data.notes).items)).length;
      var quizCount = _quizListFromDb(data.quiz, "", "all").length;
      var curSub = S._myNoteSub || "all";

      var retBtn = S._returnToQuiz
        ? '<button class="btn sm primary" data-act="mynote-return-quiz">← 풀이로 돌아가기 (' + esc(_mnStr(S._returnToQuiz.pos)) + ')</button>'
        : '';

      $("hubTop").innerHTML = '<div class="kicker">아내 굿노트 · 본진 1,493제 분리</div>' +
        '<h1 class="h1" style="margin-top:4px">내 요약집 · ' + notesCount + '권</h1>' +
        '<p class="lead" style="margin-top:8px">《기계의 진리》 본진과 섞이지 않는 나만의 굿노트 요약집과 빈칸·4지선다 문제집(' + quizCount + '제)이에요.</p>' +
        '<div class="strip">' +
          retBtn +
          '<button class="btn sm primary" data-act="mynote-mock-20">미니 모의고사 20제</button>' +
          '<button class="btn sm soft" data-act="mynote-quiz-all">전체 문제 ' + quizCount + '제</button>' +
          '<button class="btn sm ' + (curSub === "all" ? "primary" : "soft") + '" data-act="mynote-filter" data-sub="all">전체</button>' +
          '<button class="btn sm ' + (curSub === "기계일반" ? "primary" : "soft") + '" data-act="mynote-filter" data-sub="기계일반">기계일반</button>' +
          '<button class="btn sm ' + (curSub === "NCS" ? "primary" : "soft") + '" data-act="mynote-filter" data-sub="NCS">NCS</button>' +
        '</div>';

      $("hubBody").innerHTML = '<div class="continue" style="padding:9px 12px;box-shadow:none;background:var(--soft);margin:8px 0 12px">' +
        '<input id="myNoteQ" value="' + esc(_mnStr(S._myNoteQ || "")) + '" placeholder="요약집 제목·키워드 찾기" oninput="onMyNoteSearch()" style="flex:1;border:0;background:transparent;font:inherit;outline:none;min-width:0" enterkeyhint="search" aria-label="요약집 검색">' +
        '</div><div id="myNotesCards"></div>';

      renderMyNotesBody();
    });
  };

  window.toggleMyNoteCard = function (noteId) {
    S._myNoteOpenId = (S._myNoteOpenId === noteId) ? "" : noteId;
    renderMyNotesBody();
  };
})();
