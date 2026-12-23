/* study_today.js — 홈 '오늘 분량' 카드 (백로그 261216-84, pickle_2)
   하루 10문항 = 복습(오답 FSRS 도래분) + 기계·NCS·법령 새 문항.
   날짜(한국 시간)로 계산하므로 자정이 지나면 다음 날 분량으로 바뀝니다. 새 타이머를 만들지 않습니다.
   기존 자료(문제은행·NCS 문제·법령 OX)를 그대로 쓰고, 화면에 내부 파일명·로그 문구는 쓰지 않습니다. */
"use strict";
(function () {
  var HOST_ID = "homeToday";
  var TOTAL = 10;
  var REVIEW_CAP = 4;
  var st = { key: "", items: [], review: 0, loading: false, err: "", solved: null, tried: false };

  function pad(n) { return ("0" + n).slice(-2); }
  function kstToday() {
    var now = new Date();
    var utc = now.getTime() + now.getTimezoneOffset() * 60000;
    var k = new Date(utc + 9 * 3600000);
    return k.getFullYear() + "-" + pad(k.getMonth() + 1) + "-" + pad(k.getDate());
  }
  function validKey(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || ""));
    if (!m) return false;
    var d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    return d.getFullYear() === Number(m[1]) && d.getMonth() === Number(m[2]) - 1 && d.getDate() === Number(m[3]);
  }
  function todayKey() {
    var m = String(location.search || "").match(/[?&]today=(\d{4}-\d{2}-\d{2})/);
    return m && validKey(m[1]) ? m[1] : kstToday();
  }
  function arrOf(x) { return Array.isArray(x) ? x : []; }
  function objOf(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : {}; }
  function strOf(x, fb) { return typeof x === "string" && x.trim() ? x : (fb || ""); } /* 261221-1314 참값·배열·덩어리 값이 분량 카드 글자로 둔갑 방지 */
  function numOf(x, cap) { /* 261221-S1191A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */ var n = (typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN); if (!isFinite(n) || n <= 0) return 0; n = Math.floor(n); return cap ? Math.min(n, cap) : n; }
  function hasQ(x) { return !!x && typeof x === "object" && typeof x.q === "string" && !!x.q.trim(); }
  function hasChoices(x) { return Array.isArray(x.choices) && x.choices.length >= 2; }
  function hash32(s) {
    var h = 2166136261 >>> 0, i;
    for (i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    return h >>> 0;
  }
  function mulberry32(a) {
    var s = a >>> 0;
    return function () {
      s = (s + 0x6D2B79F5) >>> 0;
      var t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function pickN(arr, n, rand) {
    var a = (arr || []).slice(), i, j, t, out = [];
    for (i = a.length - 1; i > 0; i--) { j = Math.floor(rand() * (i + 1)); t = a[i]; a[i] = a[j]; a[j] = t; }
    for (i = 0; i < n && i < a.length; i++) out.push(a[i]);
    return out;
  }
  function escH(s) {
    return String(typeof s === "string" || typeof s === "number" ? s : "") /* 261221-1314 */.replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c];
    });
  }
  function jget(url) {
    if (typeof getJSON === "function") return getJSON(url);
    return fetch(url, { credentials: "same-origin" }).then(function (r) { return r.json(); });
  }
  function label(key) {
    var p = key.split("-");
    var d = new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
    var wd = ["일", "월", "화", "수", "목", "금", "토"][d.getDay()] || "";
    return Number(p[1]) + "월 " + Number(p[2]) + "일 (" + wd + ")";
  }

  /* ── 오늘 분량 만들기: 복습 먼저, 모자란 만큼 세 과목에서 ── */
  function reviewItems() {
    return jget(api("/api/study/today-review?limit=" + REVIEW_CAP)).then(function (d) {
      var items = arrOf(objOf(d).items);
      items = items.filter(hasQ).slice(0, REVIEW_CAP);
      items.forEach(function (x) {
        x.subject = strOf(x.subject, "machine");
        x.section = strOf(x.section);
        x.explain = strOf(x.explain) || strOf(x.why);
        x.review = true;
      });
      return items;
    }).catch(function () { return []; });
  }
  function machineItems(rand, want) {
    if (!want) return Promise.resolve([]);
    return jget(api("/api/study/question-bank?answered_only=1&limit=1")).then(function (d) {
      var total = numOf(objOf(d).total_matched, 1000000);
      if (!total) return [];
      var win = Math.min(80, total);
      var off = Math.floor(rand() * Math.max(1, total - win + 1));
      return jget(api("/api/study/question-bank?answered_only=1&limit=" + win + "&offset=" + off)).then(function (p) {
        var items = arrOf(objOf(p).items).filter(function (x) {
          return hasQ(x) && x.answer && hasChoices(x);
        });
        return pickN(items, want, rand).map(function (x) {
          /* 문제은행의 세부 과목명(기계설계 등)은 화면 구분용으로만 두고, 시도·오답 기록은 '기계'로 모은다 */
          x.group_label = strOf(x.subject);
          x.subject = "machine";
          x.section = strOf(x.section) || strOf(x.unit);
          return x;
        });
      });
    }).catch(function () { return []; });
  }
  function ncsItems(rand, want) {
    if (!want) return Promise.resolve([]);
    var areas = ["communication", "numeracy", "problem_solving", "resource", "information"];
    var pick = areas[Math.floor(rand() * areas.length)];
    return jget(api("/api/study/ncs-modules?area=" + pick + "&kind=problems&limit=60")).then(function (d) {
      var items = arrOf(objOf(d).problems).filter(function (x) {
        /* 표·자료형은 폰에서 옆으로 넘치므로 오늘 분량에서는 뺀다 */
        return hasQ(x) && x.a && hasChoices(x) && String(x.q).indexOf("| ---") < 0;
      });
      return pickN(items, want, rand).map(function (x) {
        x.subject = "ncs";
        x.section = strOf(x.section) || strOf(x.title);
        return x;
      });
    }).catch(function () { return []; });
  }
  function lawItems(rand, want) {
    if (!want) return Promise.resolve([]);
    return jget(api("/api/study/ox?set=ox80l")).then(function (d) {
      var items = arrOf(objOf(d).items).filter(function (x) { return hasQ(x) && x.a; });
      return pickN(items, want, rand).map(function (x) {
        return { id: x.id || ("ox80l-" + x.n), q: x.q, a: x.a, choices: [],
                 explain: strOf(x.why) || strOf(x.explain), subject: "law", section: strOf(x.section) };
      });
    }).catch(function () { return []; });
  }
  function buildMission(key) {
    /* AA038: 서버가 만든 오늘의 10문제(날짜 시드 고정)를 먼저 쓴다. 없으면 기존 조립. */
    return jget(api("/api/study/today10")).then(function (d) {
      var its = arrOf(objOf(d).items);
      its = its.filter(function (x) {
        return hasQ(x) && String(x.answer || x.a || "").trim() && hasChoices(x);
      });
      if (its.length) {
        its.forEach(function (x) {
          x.id = x.id || x.qid || "";
          x.a = x.a || x.answer || "";
          x.subject = strOf(x.subject, "machine");
          x.section = strOf(x.section);
          x.explain = strOf(x.explain) || strOf(x.why);
        });
        return { items: its.slice(0, TOTAL), review: numOf(objOf(d).review, TOTAL) };
      }
      return null;
    }).catch(function () { return null; }).then(function (fast) {
      var baseP = fast ? Promise.resolve(fast) : buildMissionLocal(key);
      return baseP.then(function (res) {
        if (typeof pickMyNotesForToday !== "function") return res;
        var rand = mulberry32(hash32("study-today-mn:" + key));
        return pickMyNotesForToday(3, rand).then(function (mnItems) {
          if (!mnItems || !mnItems.length) return res;
          var list = (res.items || []).slice();
          var replaceCnt = Math.min(mnItems.length, Math.max(0, list.length - (res.review || 0)));
          if (replaceCnt > 0 && list.length >= TOTAL) {
            list = list.slice(0, list.length - replaceCnt);
          }
          list = list.concat(mnItems.slice(0, Math.max(1, TOTAL - list.length)));
          return { items: list.slice(0, TOTAL), review: res.review || 0 };
        });
      });
    });
  }
  function buildMissionLocal(key) {
    var seed = hash32("study-today:" + key);
    var rand = mulberry32(seed);
    return reviewItems().then(function (rev) {
      var rest = Math.max(0, TOTAL - rev.length);
      var nM = rest ? Math.max(1, Math.round(rest * 0.6)) : 0;
      var nN = rest >= 3 ? Math.max(1, Math.round(rest * 0.2)) : 0;
      var nL = Math.max(0, rest - nM - nN);
      return Promise.all([machineItems(rand, nM), ncsItems(rand, nN), lawItems(rand, nL)])
        .then(function (res) {
          var items = rev.concat(res[0] || [], res[1] || [], res[2] || []);
          return { items: items, review: rev.length };
        });
    });
  }
  function counts(items) {
    var c = { machine: 0, ncs: 0, law: 0, my_notes: 0 };
    arrOf(items).forEach(function (x) {
      if (!x || typeof x !== "object" || x.review) return;                       /* 복습은 따로 세므로 과목 칩에서 뺀다 */
      var s = strOf(x.subject, "machine");
      c[s] = (c[s] || 0) + 1;
    });
    return c;
  }

  /* ── 그리기 ── */
  function paint() {
    var host = document.getElementById(HOST_ID);
    if (!host) return;
    var key = todayKey();
    if (st.key !== key) { st.key = key; st.items = []; st.err = ""; st.tried = false; }
    if (st.loading) return;
    if (!st.items.length && !st.err) {
      st.loading = true;
      host.innerHTML = '<div class="ht-card"><div class="ht-kick">오늘 분량</div>' +
        '<div class="ht-title">' + escH(label(key)) + '</div>' +
        '<div class="ht-sub">문제를 고르는 중…</div></div>';
      buildMission(key).then(function (r) {
        st.loading = false;
        st.items = r.items; st.review = r.review;
        if (!st.items.length) st.err = "지금은 문제를 불러오지 못했어요.";
        paintCard();
        paintSolved();
      }).catch(function () {
        st.loading = false; st.err = "지금은 문제를 불러오지 못했어요."; paintCard();
      });
      return;
    }
    paintCard();
    paintSolved();
  }
  function paintCard() {
    var host = document.getElementById(HOST_ID);
    if (!host) return;
    var key = st.key || todayKey();
    var c = counts(st.items);
    var n = st.items.length;
    var mins = Math.max(3, Math.round(n * 0.9));
    var tried = false;
    try { tried = String(localStorage.getItem("study.today.started." + key) || "").trim() === "1"; } catch (e) {} /* 261221-S1150A */
    var gone = st.solved !== null && n && st.solved >= n;
    var btn = !n ? "다시 불러오기" : gone ? "오늘 분량 한 번 더 풀기" : tried ? "이어서 풀기" : "오늘 분량 시작";
    var chips = [];
    if (st.review) chips.push("복습 " + st.review);
    if (c.machine) chips.push("기계 " + c.machine);
    if (c.ncs) chips.push("NCS " + c.ncs);
    if (c.law) chips.push("법령 " + c.law);
    if (c.my_notes) chips.push("내 요약집 " + c.my_notes);
    var html = '<div class="ht-card">' +
      '<div class="ht-kick">오늘 분량 · ' + escH(label(key)) + '</div>' +
      '<div class="ht-title">' + (n ? (n + "문항 · 약 " + mins + "분") : "준비 중") + '</div>' +
      '<div class="ht-sub">' + (st.err ? escH(st.err)
        : "굿노트 요약집과 《기계의 진리》를 연결한 오늘 10문제예요. 오답 시 요약 원문으로 바로 점프해요.") + '</div>' +
      (chips.length ? '<div class="ht-chips">' + chips.map(function (t) {
        return '<span class="ht-chip">' + escH(t) + '</span>';
      }).join("") + '</div>' : '') +
      '<div class="ht-prog" id="htProg"></div>' +
      '<button class="btn primary ht-start" data-act="' + (n ? "today-start" : "today-reload") + '">' + escH(btn) + '</button>' +
      '<div class="ht-alt">' +
        '<button class="btn sm soft" data-act="today-wrong">오답노트</button>' +
        '<button class="btn sm soft" data-act="nav" data-view="hub">과목에서 고르기</button>' +
      '</div>' +
      '<div class="ht-note">틀린 문항은 다음 날 다시 나옵니다. 내일 다시 열면 새 분량이 준비돼 있어요.</div>' +
      (FIELD_QUIZ_ON ? '<div id="htFieldQuiz"></div>' : '') +
      '</div>';
    host.innerHTML = html;
    if (FIELD_QUIZ_ON) paintField();
  }
  function paintSolved() {
    var el = document.getElementById("htProg");
    if (!el) return;
    var _progP = (typeof getJSONFast === "function") ? getJSONFast(api("/api/study/progress"), 45000) : jget(api("/api/study/progress"));
    _progP.then(function (d) {
      var t = objOf(objOf(d).today);
      var n = st.items.length;
      st.solved = numOf(t.solved, 10000);
      if (!n) { el.innerHTML = ""; return; }
      var done = Math.min(n, st.solved || 0);
      var pc = Math.round(done / n * 100);
      el.innerHTML = '<div class="ht-bar"><i style="width:' + pc + '%"></i></div>' +
        '<div class="ht-bar-t">오늘 푼 ' + (st.solved || 0) + '문항' + (done >= n ? " · 오늘 몫 다 했어요" : "") + '</div>';
      if (done >= n) paintCard();
    }).catch(function () { el.innerHTML = ""; });
  }

  /* ── 시작 ── */
  function start() {
    if (!st.items.length) { paint(); return; }
    try { localStorage.setItem("study.today.started." + (st.key || todayKey()), "1"); } catch (e) {}
    var items = st.items.map(function (x) { return x; });
    var subj = strOf(items[0] && items[0].subject, "machine");
    if (typeof startRun === "function") {
      startRun(items, { label: "오늘 분량 · " + label(st.key || todayKey()), subject: subj });
    }
  }
  /* ── 261221-SGEM2: 실무퀴즈 숨김 고정(자료·함수 보존, 삭제 금지).
     다시 켜려면 STUDY_SHOW_PRACTICAL_QUIZ 를 1 로 바꾸면 된다. 0 이면 숨김 복구 상태. ── */
  var STUDY_SHOW_PRACTICAL_QUIZ = 0;
  window.STUDY_SHOW_PRACTICAL_QUIZ = STUDY_SHOW_PRACTICAL_QUIZ;
  var FIELD_QUIZ_ON = (STUDY_SHOW_PRACTICAL_QUIZ === 1);
  /* ── 261219-919: 2호선 비상 6종 → 오늘의 실무 1퀴즈 (0원) ── */
  var fq = { key: "", item: null, done: false, err: "" };
  function paintField() {
    var box = document.getElementById("htFieldQuiz");
    if (!box) return;
    var key = todayKey();
    if (fq.key !== key) { fq.key = key; fq.item = null; fq.done = false; fq.err = ""; }
    if (!fq.item && !fq.err) {
      box.innerHTML = "";
      jget(api("/api/study/field-quiz")).then(function (d) {
        var _it = objOf(d).item;
        fq.item = hasQ(_it) ? _it : null;
        if (!fq.item) fq.err = "오늘의 실무 퀴즈를 불러오지 못했어요.";
        paintField();
      }).catch(function () { fq.err = "오늘의 실무 퀴즈를 불러오지 못했어요."; paintField(); });
      return;
    }
    if (fq.err || !fq.item) {
      box.innerHTML = '<div class="ht-fq"><div class="ht-fq-k">오늘의 실무 1퀴즈</div>'
        + '<div class="ht-sub">' + escH(fq.err || "") + '</div></div>';
      return;
    }
    var it = fq.item;
    var kind = it.kind === "ox" ? "OX" : "4지선다";
    box.innerHTML = '<div class="ht-fq">' +
      '<div class="ht-fq-k">오늘의 실무 1퀴즈 · ' + escH(kind) + '</div>' +
      '<div class="ht-fq-s">' + escH(it.section || "2호선 비상 대응") + '</div>' +
      '<div class="ht-fq-q">' + escH(it.q) + '</div>' +
      '<button class="btn sm primary ht-fq-btn" data-fq="1">' +
        (fq.done ? "한 번 더 풀기" : "실무 퀴즈 풀기") + '</button>' +
      '<div class="ht-note">2호선 현업 비상 대응 6종에서 하루 한 문항씩 나와요.</div>' +
      '</div>';
    var b = box.querySelector("[data-fq]");
    if (b) b.onclick = function () { startField(it); };
  }
  function startField(it) {
    if (!it || typeof startRun !== "function") return;
    try { fq.done = true; } catch (e) {}
    var one = { id: it.id, q: it.q, a: it.answer, choices: arrOf(it.choices),
                explain: it.explain || "", subject: "field",
                section: strOf(it.section, "2호선 비상 대응"), kind: strOf(it.kind, "mc") };
    startRun([one], { label: "오늘의 실무 1퀴즈 · " + label(todayKey()), subject: "field" });
  }
  function startWrong() {
    if (typeof S === "undefined" || typeof startRun !== "function") return;
    jget(api("/api/study/wrong-notes")).then(function (d) {
      var its = [];
      var box = objOf(objOf(d).items);
      Object.keys(box).forEach(function (k) { var v = box[k]; if (hasQ(v)) its.push(v); });
      its = its.map(function (x) {
        return { id: x.id, q: x.q, a: x.a, choices: arrOf(x.choices), explain: x.why || "",
                 subject: strOf(x.subject, "machine"), section: strOf(x.section) };
      }).filter(function (x) { return x.choices.length >= 2 || String(x.a) === "O" || String(x.a) === "X"; });
      if (!its.length) { if (typeof toast === "function") toast("오답노트가 비어 있어요"); return; }
      startRun(its.slice(0, 20), { label: "오답 다시 풀기", subject: its[0].subject || "machine" });
    }).catch(function () { if (typeof toast === "function") toast("오답노트를 불러오지 못했어요"); });
  }
  function toggleMore(btn) {
    var box = document.getElementById("homeMore");
    if (!box) return;
    var open = box.classList.toggle("open");
    if (btn) btn.textContent = open ? "접기" : "다른 메뉴 보기 · 과목·문제은행·통계";
  }
  function markPhone() {
    /* 폰(<=680px)에서 처음 열면 오늘 분량 카드만 보이게 */
    try {
      document.body.classList.toggle("home-simple", window.matchMedia("(max-width:680px)").matches);
    } catch (e) {}
  }

  window.STUDY_TODAY = { paint: paint, start: start, startWrong: startWrong, toggleMore: toggleMore, state: st };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { markPhone(); paint(); });
  } else { markPhone(); paint(); }
  window.addEventListener("resize", markPhone);
})();
