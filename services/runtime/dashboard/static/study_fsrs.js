/**
 * study_fsrs.js — 오답노트 망각곡선(FSRS) 복습 스케줄러 (독립 모듈)
 *
 * 결론: 오답노트의 틀린 시각을 첫 복습으로 삼아 FSRS(ts-fsrs 6.0.1)로
 *       다음 복습 추천일(due)을 계산하고, 급한 순서로 정렬해 줍니다.
 *       study.html · server.py 는 건드리지 않습니다. 파일 하나만 붙이면 됩니다.
 *
 * 붙이는 법 (나중에 study.html 에서):
 *   script 태그로 /study-app/static/study_fsrs.js 를 defer 로 붙인다
 *   <script>initStudyFsrs();</script>
 *   → 라이브러리(ts-fsrs)는 모듈이 없으면 스스로 불러옵니다.
 *
 * 쓰는 법:
 *   var S = initStudyFsrs();                      // 싱글턴 (window.StudyFsrs 와 동일)
 *   S.refresh().then(function (list) { ... });     // 서버 오답노트 → due 계산 → 급한 순 정렬
 *   S.annotate(items);                             // 이미 받아둔 배열에 붙이기(서버 호출 없음)
 *   S.sort(items);                                 // 급한 순 정렬본
 *   S.grade(id, "good");                           // 복습 결과 기록 → 다음 due 갱신
 *   S.grade(id, true) / S.grade(id, false);        // 맞음 = good, 틀림 = again
 *   S.dueLabel(item);                              // "3일 지남" / "오늘 복습" / "5일 뒤"
 *   S.summary(items);                              // {total, due, overdue, next}
 *   S.selfTest();                                  // 계산 자체 점검(저장소는 건드리지 않음)
 *
 * 화면 쪽에서 복습 결과를 알려주고 싶으면 이벤트 한 줄이면 됩니다:
 *   document.dispatchEvent(new CustomEvent("study:wrong-answered",
 *     { detail: { id: "문제id", correct: true } }));
 *
 * 저장: 브라우저 localStorage "study.fsrs.v1" (카드 상태 + 최근 복습 기록 20건)
 *       서버 저장이 필요해지면 이 파일의 readStore/writeStore 두 함수만 바꾸면 됩니다.
 *
 * 작성: pickle_2 · 2026-12-11 · 티켓 AP014
 */
(function (root, factory) {
  "use strict";
  var api = factory(root);
  if (typeof module === "object" && module.exports) { module.exports = api; }
  if (root) { root.initStudyFsrs = api.initStudyFsrs; root.StudyFsrs = api; }
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this), function (root) {
  "use strict";

  var DAY = 86400000;

  var DEFAULTS = {
    // 서버 오답노트 주소 (study.html 이 이미 쓰는 주소)
    api: "/api/study/wrong-notes",
    // 브라우저 저장 키. 서버 저장으로 옮길 때만 바꿉니다.
    storageKey: "study.fsrs.v1",
    // FSRS 파라미터
    retention: 0.9,          // 90% 기억을 목표로 다음 날짜를 잡습니다
    maxInterval: 365,        // 최대 365일
    fuzz: false,             // 날짜 흔들기 끔 → 같은 문제는 같은 추천일(믿고 보기 좋게)
    shortTerm: false,        // 분 단위 학습 단계 대신 날 단위로 바로 (오답노트용)
    // 라이브러리 위치 (티켓에 적힌 경로가 버전 없는 주소라 실제 경로를 먼저 둡니다)
    vendor: [
      "/study-app/static/vendor/ts-fsrs/6.0.1/index.umd.js",
      "/study-app/static/vendor/ts-fsrs/index.umd.js"
    ],
    // 틀린 시각을 첫 복습(again)으로 쳐서 카드를 만듭니다
    seedFromTimestamp: true,
    reviewLogLimit: 20,
    listen: true
  };

  var cfg = {};
  for (var k in DEFAULTS) { if (Object.prototype.hasOwnProperty.call(DEFAULTS, k)) cfg[k] = DEFAULTS[k]; }

  var _sched = null;
  var _vendorLoading = null;
  var _init = false;
  var _mem = null;          // localStorage 를 못 쓸 때(사생활 보호 모드 등) 대신 쓰는 자리
  var _items = [];          // 마지막 refresh 결과

  /* ---------------------------------------------------------------- 작은 도구 */

  function has(o, p) { return Object.prototype.hasOwnProperty.call(o, p); }

  function num(v) { var n = Number(v); return isFinite(n) ? n : 0; }

  function iso(d) {
    var t = d instanceof Date ? d : new Date(d);
    return isNaN(t.getTime()) ? null : t.toISOString();
  }

  function startOfDay(d) {
    var t = d instanceof Date ? d : new Date(d);
    if (isNaN(t.getTime())) return null;
    return new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime();
  }

  function nowDate(at) {
    var t = at ? new Date(at) : new Date();
    return isNaN(t.getTime()) ? new Date() : t;
  }

  /* ---------------------------------------------------------------- 저장소 */

  function store() {
    if (!_mem) { _mem = { v: 1, updated_at: null, cards: {} }; }
    return _mem;
  }

  function ls() {
    try {
      return root && root.localStorage ? root.localStorage : null;
    } catch (e) { return null; }
  }

  function readStore() {
    var s = ls();
    if (!s) { return store(); }
    try {
      var raw = s.getItem(cfg.storageKey);
      if (!raw) { return store(); }
      var d = JSON.parse(raw);
      if (!d || typeof d !== "object" || !d.cards || typeof d.cards !== "object") { return store(); }
      d.v = 1;
      _mem = d;
      return d;
    } catch (e) {
      return store();
    }
  }

  function writeStore(d) {
    d.v = 1;
    d.updated_at = iso(new Date());
    _mem = d;
    var s = ls();
    if (!s) { return; }
    try { s.setItem(cfg.storageKey, JSON.stringify(d)); } catch (e) { /* 용량 초과·차단 → 메모리 유지 */ }
  }

  /* ---------------------------------------------------------------- FSRS 연결 */

  function lib() {
    var L = root && root.FSRS;
    return L && typeof L.fsrs === "function" ? L : null;
  }

  function scheduler() {
    if (_sched) { return _sched; }
    var L = lib();
    if (!L) { throw new Error("FSRS 라이브러리가 아직 없습니다. ensureVendor() 뒤에 부르세요."); }
    var params = {
      enable_short_term: !!cfg.shortTerm,
      enable_fuzz: !!cfg.fuzz,
      request_retention: num(cfg.retention) || 0.9,
      maximum_interval: num(cfg.maxInterval) || 365
    };
    _sched = L.generatorParameters ? L.fsrs(L.generatorParameters(params)) : L.fsrs(params);
    return _sched;
  }

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      if (!root || !root.document) { reject(new Error("브라우저가 아닙니다")); return; }
      var el = root.document.createElement("script");
      el.src = src;
      el.async = true;
      el.onload = function () { resolve(src); };
      el.onerror = function () { reject(new Error("불러오기 실패: " + src)); };
      (root.document.head || root.document.documentElement).appendChild(el);
    });
  }

  // 라이브러리가 없으면 후보 주소를 차례로 시도합니다.
  function ensureVendor() {
    if (lib()) { return Promise.resolve(true); }
    if (_vendorLoading) { return _vendorLoading; }
    var list = (cfg.vendor || []).slice();
    _vendorLoading = new Promise(function (resolve, reject) {
      (function next(i) {
        if (i >= list.length) { _vendorLoading = null; reject(new Error("ts-fsrs 를 불러오지 못했습니다")); return; }
        loadScript(list[i]).then(function () {
          if (lib()) { resolve(true); } else { next(i + 1); }
        }).catch(function () { next(i + 1); });
      })(0);
    });
    return _vendorLoading;
  }

  /* ---------------------------------------------------------------- 카드 */

  function emptyCard(at) {
    var L = lib();
    var c;
    if (L && typeof L.createEmptyCard === "function") {
      c = L.createEmptyCard(at);
    } else {
      c = { due: at, stability: 0, difficulty: 0, scheduled_days: 0, reps: 0, lapses: 0, learning_steps: 0, state: 0 };
    }
    return pick(c);
  }

  function pick(c) {
    c = c || {};
    return {
      due: iso(c.due) || iso(new Date()),
      stability: num(c.stability),
      difficulty: num(c.difficulty),
      scheduled_days: num(c.scheduled_days),
      reps: num(c.reps),
      lapses: num(c.lapses),
      learning_steps: num(c.learning_steps),
      state: num(c.state),
      last_review: iso(c.last_review) || null
    };
  }

  // 틀린 시각(ts)을 첫 복습으로 쳐서 카드를 만듭니다. 못 읽으면 지금으로 칩니다.
  function seedCard(item) {
    var at = cfg.seedFromTimestamp ? (item && (item.ts || item.created || item.first_wrong_at)) : null;
    var d = at ? new Date(at) : new Date();
    if (isNaN(d.getTime())) { d = new Date(); }
    var L = lib();
    var card = emptyCard(d);
    if (!L) { return card; }
    var R = L.Rating || { Again: 1 };
    var out;
    try {
      out = scheduler().next(card, d, R.Again);
    } catch (e) {
      return card;
    }
    var p = pick(out && out.card ? out.card : card);
    p.seeded_at = iso(d);
    return p;
  }

  function ratingOf(r) {
    var L = lib();
    var R = (L && L.Rating) || { Again: 1, Hard: 2, Good: 3, Easy: 4 };
    if (r === true) { return { n: R.Good, name: "good" }; }
    if (r === false) { return { n: R.Again, name: "again" }; }
    if (typeof r === "number") {
      var names = { 1: "again", 2: "hard", 3: "good", 4: "easy" };
      if (names[r]) { return { n: r, name: names[r] }; }
    }
    var s = String(r == null ? "" : r).toLowerCase();
    if (s === "again" || s === "틀림" || s === "wrong") { return { n: R.Again, name: "again" }; }
    if (s === "hard") { return { n: R.Hard, name: "hard" }; }
    if (s === "easy") { return { n: R.Easy, name: "easy" }; }
    return { n: R.Good, name: "good" };
  }

  /* ---------------------------------------------------------------- 꾸미기 */

  function dueInDays(dueISO, at) {
    var a = startOfDay(nowDate(at));
    var b = startOfDay(new Date(dueISO));
    if (a === null || b === null) { return 0; }
    return Math.round((b - a) / DAY);   // 0=오늘, +n=n일 뒤, -n=n일 지남
  }

  function retrievability(card, at) {
    var L = lib();
    if (!L || !card || num(card.state) === 0) { return 1; }
    try {
      var v = scheduler().retrievability(card, nowDate(at));
      var n = Number(v);
      return isFinite(n) ? n : 1;
    } catch (e) { return 1; }
  }

  function label(days) {
    if (days === 0) { return "오늘 복습"; }
    if (days > 0) { return days === 1 ? "내일" : days + "일 뒤"; }
    var d = -days;
    return d === 1 ? "1일 지남" : d + "일 지남";
  }

  function decorate(item, rec, at) {
    var out = {};
    for (var key in item) { if (has(item, key)) { out[key] = item[key]; } }
    var days = dueInDays(rec.due, at);
    var r = retrievability(rec, at);
    out.fsrs = {
      due: rec.due,
      due_ts: new Date(rec.due).getTime(),
      dueInDays: days,
      overdueDays: days < 0 ? -days : 0,
      label: label(days),
      retrievability: Math.round(r * 100) / 100,
      stability: rec.stability,
      difficulty: rec.difficulty,
      reps: rec.reps,
      lapses: rec.lapses,
      state: rec.state,
      last_review: rec.last_review
    };
    // 정렬용 한 덩이 숫자: 급할수록 작음 (지난 날 ↑, 기억 확률 ↓)
    out.fsrs.priority = (out.fsrs.due_ts / DAY) - (1 - r);
    return out;
  }

  function byUrgency(a, b) {
    var A = a.fsrs || {}, B = b.fsrs || {};
    if (num(A.due_ts) !== num(B.due_ts)) { return num(A.due_ts) - num(B.due_ts); }
    var wa = num(a.wrong_count), wb = num(b.wrong_count);
    if (wa !== wb) { return wb - wa; }
    return num(B.difficulty) - num(A.difficulty);
  }

  /* ---------------------------------------------------------------- 공개 동작 */

  function annotate(items, at) {
    var src = items && items.length ? items : [];
    var s = readStore();
    var changed = false;
    var out = [];
    for (var i = 0; i < src.length; i++) {
      var item = src[i] || {};
      var id = String(item.id == null ? "" : item.id).trim();
      if (!id) { continue; }
      var rec = s.cards[id];
      if (!rec || !rec.due) {
        rec = seedCard(item);
        s.cards[id] = rec;
        changed = true;
      }
      out.push(decorate(item, rec, at));
    }
    if (changed) { writeStore(s); }
    out.sort(byUrgency);
    return out;
  }

  function sortItems(items, at) {
    return annotate(items, at);
  }

  function grade(id, rating, at, item) {
    var qid = String(id == null ? "" : id).trim();
    if (!qid) { throw new Error("문제 id 가 필요합니다"); }
    var s = readStore();
    var rec = s.cards[qid];
    var when = nowDate(at);
    if (!rec || !rec.due) {
      rec = item ? seedCard(item) : seedCard({ ts: when.toISOString() });
    }
    var r = ratingOf(rating);
    var out;
    try {
      out = scheduler().next(rec, when, r.n);
    } catch (e) {
      return null;
    }
    var before = rec.due;
    var next = pick(out && out.card ? out.card : rec);
    next.reviews = (rec.reviews || []).slice(-(num(cfg.reviewLogLimit) || 20));
    next.reviews.push({ at: when.toISOString(), rating: r.name, due_before: before, due_after: next.due });
    next.updated_at = when.toISOString();
    s.cards[qid] = next;
    writeStore(s);
    return {
      id: qid,
      rating: r.name,
      due: next.due,
      interval_days: dueInDays(next.due, when),
      label: label(dueInDays(next.due, when)),
      reps: next.reps,
      lapses: next.lapses,
      stability: next.stability
    };
  }

  function cardOf(id) {
    var s = readStore();
    var rec = s.cards[String(id == null ? "" : id).trim()];
    return rec ? decorate({ id: String(id) }, rec, null).fsrs : null;
  }

  function dueLabel(itemOrId, at) {
    var days;
    if (itemOrId && typeof itemOrId === "object") {
      var d = itemOrId.fsrs ? itemOrId.fsrs.dueInDays : (itemOrId.due ? dueInDays(itemOrId.due, at) : null);
      if (d === null) { return ""; }
      days = d;
    } else {
      var c = cardOf(itemOrId);
      if (!c) { return ""; }
      days = dueInDays(c.due, at);
    }
    return label(days);
  }

  function summary(items, at) {
    var list = items && items.length ? annotate(items, at) : [];
    var due = 0, overdue = 0, next = null;
    for (var i = 0; i < list.length; i++) {
      var f = list[i].fsrs;
      if (f.dueInDays <= 0) { due++; }
      if (f.dueInDays < 0) { overdue++; }
      if (!next || f.due_ts < new Date(next).getTime()) { next = f.due; }
    }
    return { total: list.length, due: due, overdue: overdue, next: next };
  }

  function fetchJson(url) {
    /* AA027: 공부앱 공용 캐시(getJSONFast)가 있으면 그걸 씁니다. 없으면 기존 fetch. */
    if (root && typeof root.getJSONFast === "function") { return root.getJSONFast(url, 45000); }
    var f = root && root.fetch;
    if (typeof f !== "function") { return Promise.reject(new Error("fetch 를 쓸 수 없습니다")); }
    return f(url, { credentials: "same-origin" }).then(function (res) {
      if (!res || !res.ok) { throw new Error("오답노트 응답 " + (res ? res.status : "없음")); }
      return res.json();
    });
  }

  function refresh(at) {
    return ensureVendor().then(function () {
      return fetchJson(cfg.api);
    }).then(function (d) {
      _items = annotate((d && d.items) || [], at);
      return _items;
    });
  }

  function reset(id) {
    var s = readStore();
    var qid = String(id == null ? "" : id).trim();
    if (qid && s.cards[qid]) { delete s.cards[qid]; writeStore(s); return true; }
    return false;
  }

  function clear() {
    var s = readStore();
    s.cards = {};
    writeStore(s);
    return true;
  }

  function listen(target) {
    var t = target || (root && root.document);
    if (!t || !t.addEventListener) { return false; }
    t.addEventListener("study:wrong-answered", function (e) {
      var d = (e && e.detail) || {};
      if (!d.id) { return; }
      try { grade(d.id, d.correct ? "good" : "again", d.at, d.item); } catch (err) { /* 조용히 무시 */ }
    });
    return true;
  }

  // 계산 자체 점검 — 점검용 카드는 "_selftest" 라는 임시 id 로 만들고 끝나면 지웁니다.
  function selfTest() {
    var checks = [];
    var okAll = true;
    function check(name, cond, detail) {
      checks.push({ name: name, ok: !!cond, detail: detail == null ? "" : detail });
      if (!cond) { okAll = false; }
    }
    var L = lib();
    check("FSRS 라이브러리 연결", !!L, L ? "" : "window.FSRS 없음");
    if (!L) { return { ok: false, checks: checks }; }
    try {
      var t0 = new Date("2026-12-11T20:00:00+09:00");
      var seeded = seedCard({ id: "_selftest", ts: t0.toISOString() });
      var d0 = dueInDays(seeded.due, t0);
      check("틀린 그날 다음 날로 잡힘", d0 === 1, "due+" + d0 + "일");
      var g = grade("_selftest", "good", seeded.due);
      check("맞히면 다음 날짜가 뒤로 밀림", g && new Date(g.due).getTime() > new Date(seeded.due).getTime(), g ? "due+" + g.interval_days + "일" : "");
      var after = cardOf("_selftest");
      check("맞힘 뒤 결과가 저장됨", !!after && after.reps >= 2, after ? "reps " + after.reps : "카드 없음");
      var a = decorate({ id: "a", wrong_count: 1 }, seedCard({ id: "a", ts: t0.toISOString() }), t0);
      var b = decorate({ id: "b", wrong_count: 1 }, seedCard({ id: "b", ts: new Date(t0.getTime() + 2 * DAY).toISOString() }), t0);
      var sorted = [b, a].sort(byUrgency);
      check("먼저 틀린 문제가 앞으로 정렬됨", sorted[0].id === "a", sorted.map(function (x) { return x.id + ":" + x.fsrs.label; }).join(", "));
      check("날짜 이름표", label(0) === "오늘 복습" && label(-3) === "3일 지남" && label(2) === "2일 뒤", label(0) + "/" + label(-3) + "/" + label(2));
    } catch (e) {
      check("점검 중 오류 없음", false, String(e && e.message ? e.message : e));
    }
    try { reset("_selftest"); } catch (e2) { /* 무시 */ }
    return { ok: okAll, checks: checks };
  }

  function initStudyFsrs(options) {
    if (options && typeof options === "object") {
      for (var key in options) {
        if (has(options, key) && has(DEFAULTS, key)) { cfg[key] = options[key]; }
      }
      _sched = null;
    }
    var api = {
      version: "1.0.0",
      config: cfg,
      init: initStudyFsrs,
      ensureVendor: ensureVendor,
      annotate: annotate,
      sort: sortItems,
      grade: grade,
      card: cardOf,
      dueLabel: dueLabel,
      dueInDays: function (item, at) { return item && item.fsrs ? item.fsrs.dueInDays : dueInDays(item.due, at); },
      summary: summary,
      refresh: refresh,
      items: function () { return _items; },
      reset: reset,
      clear: clear,
      listen: listen,
      selfTest: selfTest,
      ready: function () { return !!lib(); }
    };
    _init = true;
    if (cfg.listen && root && root.document && root.document.addEventListener) { listen(); }
    // 라이브러리가 없으면 미리 받아 둡니다(실패해도 조용히).
    if (!lib()) { ensureVendor().catch(function () { /* 무시 */ }); }
    // initStudyFsrs() 를 부른 뒤에는 window.StudyFsrs 로 바로 쓸 수 있게 합니다.
    if (root) { root.StudyFsrs = api; }
    return api;
  }

  // initStudyFsrs 는 부를 때마다 같은 설정을 쓰는 새 핸들을 돌려줍니다.
  // (설정을 바꾸려면 initStudyFsrs({...}) 를 다시 부르면 됩니다.)
  return {
    version: "1.0.0",
    initStudyFsrs: initStudyFsrs,
    initialized: function () { return _init; },
    selfTest: selfTest
  };
});
