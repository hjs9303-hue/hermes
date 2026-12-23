
/* ── 출근길 5문제 (백로그 261217-9914, keyring_3)
   아내분 공부앱 홈의 '오늘 분량' 아래에 붙는 아침용 5문항 카드.
   고르는 범위를 오답노트(기한 지난 복습)와 610제 취약 개념으로만 좁힙니다.
   서버를 고치지 않고 기존 API(today-review·weakness·question-bank)만 씁니다.
   같은 날 다시 열면 같은 5문항, 날짜가 바뀌면 새 5문항. 새 타이머를 만들지 않습니다. */
(function () {
  var HOST_ID = "homeCommute";
  var N = 5;
  var st = { key: "", items: [], loading: false, err: "", built: false };

  function pad(n) { return ("0" + n).slice(-2); }
  function _cmArr(x) { return Array.isArray(x) ? x : []; }
  function _cmNum(x) { /* 261221-S1183A: 참값·배열·16진수 문자열은 개수로 보지 않는다 */ var n = (typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN); return isFinite(n) && n > 0 ? Math.floor(n) : 0; }
  function _cmDateOk(s) { var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || "")); if (!m) return false; var d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])); return d.getFullYear() === Number(m[1]) && d.getMonth() === Number(m[2]) - 1 && d.getDate() === Number(m[3]); }
  function kstToday() {
    var now = new Date();
    var utc = now.getTime() + now.getTimezoneOffset() * 60000;
    var k = new Date(utc + 9 * 3600000);
    return k.getFullYear() + "-" + pad(k.getMonth() + 1) + "-" + pad(k.getDate());
  }
  function todayKey() {
    var m = String(location.search || "").match(/[?&]today=(\d{4}-\d{2}-\d{2})/);
    return (m && _cmDateOk(m[1])) ? m[1] : kstToday();
  }
  function hash32(s) {
    var h = 2166136261 >>> 0, i;
    for (i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    return h >>> 0;
  }
  function escH(s) { /* 261221-S1213A: 참값·배열·덩어리는 카드 글자로 보지 않는다 */
    s = (typeof s === "string") ? s : (typeof s === "number" && isFinite(s) ? String(s) : "");
    return s.replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c];
    });
  }
  function jget(url) {
    /* AA027: 홈과 같은 주소(취약 단원 등)는 공용 45초 캐시에서 나눠 씁니다. */
    if (typeof getJSONFast === "function") return getJSONFast(url, 45000);
    if (typeof getJSON === "function") return getJSON(url);
    return fetch(url, { credentials: "same-origin" }).then(function (r) { return r.json(); });
  }
  function label(key) {
    if (!_cmDateOk(key)) return "";
    var p = String(key).split("-");
    var d = new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
    var wd = ["일", "월", "화", "수", "목", "금", "토"][d.getDay()] || "";
    return Number(p[1]) + "월 " + Number(p[2]) + "일 (" + wd + ")";
  }
  function lsGet(k, dflt) {
    try { var v = localStorage.getItem(k); return v == null ? dflt : JSON.parse(v); } catch (e) { return dflt; }
  }
  function lsSet(k, v) {
    try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {}
  }

  /* 최근에 낸 문항은 다시 내지 않는다(같은 문제 반복 방지) */
  function seenSet() {
    var a = lsGet("study.commute.seen", []);
    var s = {};
    if (Object.prototype.toString.call(a) === "[object Array]") a.forEach(function (x) { s[String(x)] = 1; });
    return s;
  }
  function markSeen(ids) {
    var a = lsGet("study.commute.seen", []);
    if (Object.prototype.toString.call(a) !== "[object Array]") a = [];
    _cmArr(ids).forEach(function (x) { a.push(String(x)); });
    if (a.length > 400) a = a.slice(a.length - 400);
    lsSet("study.commute.seen", a);
  }

  function hasQ(x) { return !!(x && typeof x === "object" && typeof x.q === "string" && x.q.trim()); }
  function is610(x) {
    return String(x && x.id || "").indexOf("q610") === 0 || String(x && x.source_kind || "") === "610제";
  }
  /* 610제 문항을 startRun 이 아는 모양으로 (answer→a, explain→why, unit→section) */
  function asItem(x) {
    return { id: x.id, q: x.q, a: x.a || x.answer || "", choices: _cmArr(x.choices).filter(function (c) { return typeof c === "string" || typeof c === "number"; }).map(String),
             explain: x.explain || x.why || "", section: x.section || x.unit || "",
             subject: "machine", source: x.source || "", from610: is610(x) };
  }

  /* 날짜 씨앗으로 오늘 몫을 정한다 → 같은 날은 같은 5문항 */
  function pickFrom(pool, want, key, used) {
    var out = [], seen = seenSet(), i;
    var cand = [];
    for (i = 0; i < (pool || []).length; i++) {
      var x = pool[i];
      if (!hasQ(x)) continue;
      var id = String(x.id || "");
      if (!id || used[id]) continue;
      cand.push(x);
    }
    cand.sort(function (a, b) {
      var ha = hash32(key + ":" + String(a.id || "")), hb = hash32(key + ":" + String(b.id || ""));
      return ha - hb;
    });
    var fresh = cand.filter(function (x) { return !seen[String(x.id)]; });
    var order = fresh.concat(cand.filter(function (x) { return seen[String(x.id)]; }));
    for (i = 0; i < order.length && out.length < want; i++) {
      var it = order[i];
      if (used[String(it.id)]) continue;
      used[String(it.id)] = 1;
      out.push(it);
    }
    return out;
  }

  function build(key) {
    var used = {}, items = [], nReview = 0, nWeak = 0, nFill = 0;
    return jget(api("/api/study/today-review?limit=20")).then(function (d) {
      /* ① 오답노트: 기한 지난 것부터 최대 3문항 */
      var rev = _cmArr(d && d.items).filter(hasQ).map(asItem);
      pickFrom(rev, 3, "rev:" + key, used).forEach(function (x) {
        x.review = true; items.push(x); nReview++;
      });
      return jget(api("/api/study/weakness")).catch(function () { return null; });
    }).then(function (w) {
      /* ② 610제 취약 개념: 오답이 남은 단원에서 1문항씩 */
      var secs = [];
      _cmArr(w && w.sections).forEach(function (s) {
        var nm = String(s && s.section || "").trim();
        if (nm && secs.indexOf(nm) < 0) secs.push(nm);
      });
      secs = secs.slice(0, 4);
      if (!secs.length) return null;
      var jobs = secs.map(function (sec) {
        return jget(api("/api/study/question-bank?source_kind=" + encodeURIComponent("610제") +
                        "&q=" + encodeURIComponent(sec) + "&limit=60"))
          .then(function (p) { return { sec: sec, items: _cmArr(p && p.items) }; })
          .catch(function () { return { sec: sec, items: [] }; });
      });
      return Promise.all(jobs).then(function (list) {
        list.forEach(function (g) {
          if (items.length >= N) return;
          var got = pickFrom(g.items, 1, "weak:" + key + ":" + g.sec, used);
          got.forEach(function (x) { var it = asItem(x); it.weak_section = g.sec; items.push(it); nWeak++; });
        });
        return null;
      });
    }).then(function () {
      if (items.length >= N) return null;
      /* ③ 모자라면 610제 전체에서 (아직 안 낸 문항 우선) 채운다 */
      return jget(api("/api/study/question-bank?source_kind=" + encodeURIComponent("610제") + "&limit=100")).then(function (p) {
        var got = pickFrom(_cmArr(p && p.items), N - items.length, "fill:" + key, used);
        got.forEach(function (x) { items.push(asItem(x)); nFill++; });
        return null;
      }).catch(function () { return null; });
    }).then(function () {
      if (items.length < N) {
        /* 마지막 보루: 복습 문항을 더 (풀이 가능한 보기 있는 것만) */
        return jget(api("/api/study/today-review?limit=20")).then(function (d) {
          var more = _cmArr(d && d.items).filter(hasQ).map(asItem);
          pickFrom(more, N - items.length, "rev2:" + key, used).forEach(function (x) {
            x.review = true; items.push(x); nReview++;
          });
          return null;
        }).catch(function () { return null; });
      }
      return null;
    }).then(function () {
      items = items.slice(0, N);
      return { items: items, review: nReview, weak: nWeak, fill: nFill };
    });
  }

  /* ── 그리기 ── */
  function host() {
    var el = document.getElementById(HOST_ID);
    if (el) return el;
    var today = document.getElementById("homeToday");
    if (!today || !today.parentNode) return null;
    el = document.createElement("div");
    el.id = HOST_ID;
    today.parentNode.insertBefore(el, today.nextSibling);
    return el;
  }

  /* 그날 고른 5문항은 브라우저에 남긴다 — 같은 날 다시 열면 같은 문제 */
  function savedPicks(key) {
    var v = lsGet("study.commute.picks." + key, null);
    if (!v || Object.prototype.toString.call(v) !== "[object Array]" || !v.length) return null;
    var ok = v.every(function (x) { return hasQ(x) && Array.isArray(x.choices) && x.choices.length >= 2; });
    return ok ? v : null;
  }
  function savePicks(key, items, mix) {
    lsSet("study.commute.picks." + key, items);
    lsSet("study.commute.mix." + key, mix || {});
    pruneOld(key);
  }
  /* 지난 날짜의 저장분은 최근 사흘만 남긴다(브라우저 저장소가 계속 크지 않게) */
  function pruneOld(key) {
    try {
      var keep = [key], d, i;
      var base = new Date(Number(key.split("-")[0]), Number(key.split("-")[1]) - 1, Number(key.split("-")[2]));
      for (i = 1; i <= 2; i++) {
        d = new Date(base.getTime() - i * 86400000);
        keep.push(d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()));
      }
      var drop = [];
      for (i = 0; i < localStorage.length; i++) {
        var k = localStorage.key(i);
        if (!k || k.indexOf("study.commute.") !== 0) continue;
        var mm = k.match(/(\d{4}-\d{2}-\d{2})$/);
        if (mm && keep.indexOf(mm[1]) < 0) drop.push(k);
      }
      drop.forEach(function (k) { try { localStorage.removeItem(k); } catch (e) {} });
    } catch (e) {}
  }

  function paint() {
    var el = host();
    if (!el) return;
    var key = todayKey();
    if (st.key !== key) { st.key = key; st.items = []; st.err = ""; st.built = false; }
    if (st.built) { paintCard(); return; }
    if (st.loading) return;
    var reuse = savedPicks(key);
    if (reuse) {
      st.items = reuse;
      st.mix = lsGet("study.commute.mix." + key, {});
      st.built = true;
      paintCard();
      return;
    }
    st.loading = true;
    el.innerHTML = '<div class="ht-card"><div class="ht-kick">출근길 5문제</div>' +
      '<div class="ht-title">' + escH(label(key)) + '</div>' +
      '<div class="ht-sub">오답과 610제 취약 개념에서 고르는 중…</div></div>';
    build(key).then(function (r) {
      st.loading = false;
      st.items = r.items || [];
      st.mix = { review: r.review || 0, weak: r.weak || 0, fill: r.fill || 0 };
      if (!st.items.length) st.err = "지금은 문제를 불러오지 못했어요.";
      else {
        markSeen(st.items.map(function (x) { return x.id; }));
        savePicks(key, st.items, st.mix);
      }
      st.built = true;
      paintCard();
    }).catch(function () {
      st.loading = false;
      st.err = "지금은 문제를 불러오지 못했어요.";
      st.built = true;
      paintCard();
    });
  }

  function paintCard() {
    var el = host();
    if (!el) return;
    var key = st.key || todayKey();
    if (!Array.isArray(st.items)) st.items = [];
    var n = st.items.length;
    var mins = Math.max(2, Math.round(n * 1.1));
    var started = false;
    try { started = String(localStorage.getItem("study.commute.started." + key) || "").trim() === "1"; } catch (e) {} /* 261221-S0128A */
    var done = Math.min(n, _cmNum(lsGet("study.commute.done." + key, 0)));
    var btn = !n ? "다시 불러오기" : (done >= n) ? "한 번 더 풀기" : started ? "이어서 풀기" : "출근길 5문제 시작";
    var chips = [];
    if (st.mix && _cmNum(st.mix.review)) chips.push("오답 복습 " + _cmNum(st.mix.review));
    if (st.mix && _cmNum(st.mix.weak)) chips.push("610제 취약 " + _cmNum(st.mix.weak));
    if (st.mix && _cmNum(st.mix.fill)) chips.push("610제 " + _cmNum(st.mix.fill));
    var html = '<div class="ht-card" style="border-color:var(--accent,#B4543A)">' +
      '<div class="ht-kick">출근길 5문제 · ' + escH(label(key)) + '</div>' +
      '<div class="ht-title">' + (n ? (n + "문항 · 약 " + mins + "분") : "준비 중") + '</div>' +
      '<div class="ht-sub">' + (st.err ? escH(st.err)
        : "틀렸던 문제와 610제에서 약한 단원만 골랐어요. 아침에 이 5문항만 풀면 됩니다.") + '</div>' +
      (chips.length ? '<div class="ht-chips">' + chips.map(function (t) {
        return '<span class="ht-chip">' + escH(t) + '</span>';
      }).join("") + '</div>' : '') +
      '<div class="ht-prog">' + (done && n ? '<div class="ht-bar"><i style="width:' +
        Math.min(100, Math.round(done / n * 100)) + '%"></i></div>' +
        '<div class="ht-bar-t">오늘 아침 ' + done + '문항 풀었어요</div>' : '') + '</div>' +
      '<button class="btn primary ht-start" data-act="' + (n ? "commute-start" : "commute-reload") + '">' + escH(btn) + '</button>' +
      '<div class="ht-note">같은 날 다시 열면 같은 5문항이에요. 날짜가 바뀌면 새로 골라 둡니다.</div>' +
      '</div>';
    el.innerHTML = html;
  }

  function start() {
    if (!Array.isArray(st.items)) st.items = [];
    if (!st.items.length) { paint(); return; }
    var key = st.key || todayKey();
    try { localStorage.setItem("study.commute.started." + key, "1"); } catch (e) {}
    if (typeof startRun !== "function") return;
    var items = st.items.map(function (x) {
      x = (x && typeof x === "object") ? x : {};
      return { id: x.id, q: x.q, a: x.a, choices: _cmArr(x.choices), explain: x.explain,
               section: x.section, subject: "machine", source: x.source };
    });
    var n = items.length;
    var subj = "machine";
    startRun(items, { label: "출근길 5문제 · " + label(key), subject: subj });
    /* 다 풀면 진행 막대가 차도록, 런 화면이 닫힐 때 한 번 확인한다 */
    var t = setInterval(function () {
      var run = document.getElementById("run");
      if (run && run.classList.contains("on")) return;
      clearInterval(t);
      if (typeof R !== "undefined" && R && typeof R.i === "number" && R.i >= n - 1) {
        var prev = _cmNum(lsGet("study.commute.done." + key, 0));
        lsSet("study.commute.done." + key, Math.max(prev, n));
      }
      paintCard();
    }, 2000);
  }

  window.STUDY_COMMUTE = { paint: paint, start: start, state: st };
  /* AA027: 출근길 5문제 카드는 첫 화면 뒤에 고릅니다. (첫 열람에만 최대 6요청) */
  function schedulePaint() {
    var _run = function () {
      if (window.requestIdleCallback) requestIdleCallback(paint, { timeout: 3000 });
      else paint();
    };
    setTimeout(_run, 800);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", schedulePaint);
  } else { schedulePaint(); }
  window.addEventListener("resize", function () {});
})();
