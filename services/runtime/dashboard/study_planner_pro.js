/* 순공 타이머 프로 — study.html 을 건드리지 않고 스스로 붙는 플래너 확장.
 *
 *  · 과목 태그(NCS·기계·법령·면접·모의고사)별 순공 누적 → 가로 비율 막대 + 달력 기록
 *  · 스톱워치 / 뽀모도로(25+5, 50+10) / 자유 모드, 완료 시 부드러운 차임
 *  · 일시정지·이어하기, 새로고침해도 이어지는 상태, 집중 전체화면(큰 시계)
 *  · 배경음(study_audio.js)과 원클릭 연동
 *  · 달력에는 실제 기록과 직접 적은 메모만 표시한다(계획 자동 주입 없음).
 *
 *  서버: GET/POST /api/study-planner (기존 공부앱 플래너와 같은 저장소를 쓴다)
 */
(function () {
  "use strict";
  if (window.StudyPlannerPro) return;

  var API = (location.pathname.indexOf("/study-app") === 0) ? "/study-app/api" : "/api";
  var LS = "sapp_timer_v1";
  var SUBJECTS = ["NCS", "기계", "법령", "면접", "모의고사"];
  var MAP = { "기계일반": "기계", "관계법령": "법령", "법령": "법령", "NCS": "NCS", "면접": "면접", "모의고사": "모의고사", "복습/오답": "기계", "복습": "기계" };
  var MODES = {
    free: { label: "자유 스톱워치", focus: 0, brk: 0 },
    p25: { label: "25분 + 5분", focus: 25 * 60, brk: 5 * 60 },
    p50: { label: "50분 + 10분", focus: 50 * 60, brk: 10 * 60 }
  };

  var S = {
    mode: "free", phase: "focus", running: false, startedAt: 0,
    acc: 0,                // 이번 세션에서 이미 쌓인 초(일시정지 포함)
    sessionSec: 0,         // 저장 대기 중인 누적(모드 무관)
    subject: "기계",
    autoAudio: true,
    bigClock: false,
    sessions: [],
    dayFilter: ""
  };
  var tick = null, audioCtx = null, els = {};

  function $(s, r) { return (r || document).querySelector(s); }
  function el(t, c, x) { var n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; }
  function pad(n) { return String(n).padStart(2, "0"); }
  function fmtClock(sec) {
    sec = Math.max(0, Math.floor(sec));
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? h + ":" + pad(m) : pad(m)) + ":" + pad(s);
  }
  function fmtMin(sec) {
    var m = Math.round((sec || 0) / 60);
    if (m < 60) return m + "분";
    return Math.floor(m / 60) + "시간 " + (m % 60) + "분";
  }
  function todayKey(d) {
    d = d || new Date();
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  }
  function saveState() {
    try {
      localStorage.setItem(LS, JSON.stringify({
        mode: S.mode, phase: S.phase, running: S.running, startedAt: S.startedAt,
        acc: S.acc, sessionSec: S.sessionSec, subject: S.subject,
        autoAudio: S.autoAudio, bigClock: false
      }));
    } catch (e) {}
  }
  function restoreState() {
    try {
      var d = JSON.parse(localStorage.getItem(LS) || "{}");
      if (MODES[d.mode]) S.mode = d.mode;
      if (d.phase === "break") S.phase = "break";
      S.subject = SUBJECTS.indexOf(d.subject) >= 0 ? d.subject : "기계";
      if (typeof d.autoAudio === "boolean") S.autoAudio = d.autoAudio;
      S.acc = Math.max(0, +d.acc || 0);
      S.sessionSec = Math.max(0, +d.sessionSec || 0);
      if (d.running && d.startedAt) {
        S.running = true; S.startedAt = +d.startedAt;
      }
    } catch (e) {}
  }

  function elapsed() {
    var e = S.acc + (S.running ? (Date.now() - S.startedAt) / 1000 : 0);
    return e;
  }
  function phaseTarget() {
    var m = MODES[S.mode];
    if (!m.focus) return 0;
    return S.phase === "break" ? m.brk : m.focus;
  }

  /* ------------------------------------------------------------------ CSS */
  var CSS = [
    "#spp{position:fixed;inset:0;z-index:85;display:none;background:#FAF9F5}",
    "#spp.on{display:flex;flex-direction:column}",
    "#spp .sp-head{display:flex;align-items:center;gap:10px;padding:calc(12px + var(--sat,0px)) 18px 8px;border-bottom:1px solid #F0EADD;background:rgba(250,249,245,.96)}",
    "#spp .sp-head b{font-size:1.05rem;font-weight:800;letter-spacing:-.03em}",
    "#spp .sp-head .sp-sub{font-size:.72rem;color:#8C887C}",
    "#spp .sp-x{margin-left:auto;width:34px;height:34px;border-radius:50%;border:0;background:#F1ECE1;color:#6F6B62;font-size:15px}",
    "#spp .sp-body{flex:1;overflow-y:auto;-webkit-overflow-scrolling:touch;padding:16px 18px calc(28px + var(--sab,0px));max-width:720px;margin:0 auto;width:100%}",
    ".sp-card{background:#fff;border:1px solid #EFE9DC;border-radius:18px;padding:16px 16px 14px;box-shadow:0 2px 10px rgba(24,24,27,.04)}",
    ".sp-clock{font-variant-numeric:tabular-nums;font-weight:800;letter-spacing:-.03em;font-size:3.05rem;line-height:1.05;text-align:center;margin:6px 0 2px}",
    ".sp-phase{text-align:center;font-size:.8rem;color:#8C887C;margin-bottom:10px}",
    ".sp-chips{display:flex;gap:6px;flex-wrap:wrap;justify-content:center;margin:6px 0 2px}",
    ".sp-chip{padding:7px 12px;border-radius:999px;border:1px solid #E7E1D2;background:#FBFAF6;color:#7B7769;font-size:.78rem;font-weight:700}",
    ".sp-chip.on{background:#D97757;border-color:#D97757;color:#fff}",
    ".sp-modes{display:flex;gap:6px;justify-content:center;margin:10px 0 4px;flex-wrap:wrap}",
    ".sp-mode{padding:7px 13px;border-radius:999px;border:1px solid #E7E1D2;background:#fff;font-size:.78rem;font-weight:700;color:#7B7769}",
    ".sp-mode.on{background:#2F2C26;border-color:#2F2C26;color:#fff}",
    ".sp-ctrl{display:flex;gap:8px;justify-content:center;margin-top:14px;flex-wrap:wrap}",
    ".sp-btn{padding:12px 22px;border-radius:13px;border:0;font-size:.92rem;font-weight:800;background:#F3EEE3;color:#4A463D}",
    ".sp-btn.main{background:#D97757;color:#fff;box-shadow:0 8px 18px rgba(217,119,87,.28)}",
    ".sp-btn.dark{background:#2F2C26;color:#fff}",
    ".sp-btn:disabled{opacity:.45}",
    ".sp-row{display:flex;align-items:center;gap:9px;font-size:.82rem;color:#5B574D;padding:7px 0}",
    ".sp-row input[type=checkbox]{width:18px;height:18px;accent-color:#D97757}",
    ".sp-sect{display:flex;align-items:baseline;gap:8px;margin:20px 2px 8px}",
    ".sp-sect .t{font-size:.98rem;font-weight:800}",
    ".sp-sect .n{font-size:.76rem;color:#8C887C}",
    ".sp-bar{display:flex;align-items:center;gap:10px;margin:7px 0}",
    ".sp-bar .k{width:56px;font-size:.78rem;font-weight:700;color:#5B574D;flex:none}",
    ".sp-bar .track{flex:1;height:9px;border-radius:9px;background:#F1ECE1;overflow:hidden}",
    ".sp-bar .track i{display:block;height:100%;border-radius:9px;background:linear-gradient(90deg,#E08A63,#C9633F)}",
    ".sp-bar .v{width:58px;text-align:right;font-size:.74rem;color:#8C887C;font-variant-numeric:tabular-nums;flex:none}",
    ".sp-week{display:flex;align-items:flex-end;gap:7px;height:82px;margin:8px 2px 0}",
    ".sp-week .d{flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;font-size:.62rem;color:#9C9889}",
    ".sp-week .d .b{width:100%;border-radius:6px 6px 3px 3px;background:#E8DFD0;min-height:2px}",
    ".sp-week .d.today .b{background:#D97757}",
    ".sp-cal{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;margin-top:8px}",
    ".sp-cal .h{text-align:center;font-size:.66rem;color:#A9A498;padding:2px 0}",
    ".sp-cal .c{aspect-ratio:1/1;border-radius:10px;background:#FBFAF6;border:1px solid #F1ECE1;display:flex;flex-direction:column;",
    "align-items:center;justify-content:center;font-size:.72rem;color:#6F6B62;position:relative;padding:0}",
    ".sp-cal .c.out{opacity:.32}",
    ".sp-cal .c.has{background:#FBEFE9;border-color:#F3D9CE;color:#B95F3F;font-weight:800}",
    ".sp-cal .c.has .m{font-size:.56rem;font-weight:600;color:#C0765A}",
    ".sp-cal .c.sel{outline:2px solid #D97757;outline-offset:1px}",
    ".sp-cal .c.plan{border-style:dashed;border-color:#C9C1AE}",
    ".sp-daylist{margin-top:10px;font-size:.8rem;color:#5B574D;line-height:1.7}",
    ".sp-daylist .it{display:flex;justify-content:space-between;gap:10px;padding:7px 2px;border-bottom:1px solid #F3EEE3}",
    ".sp-daylist .it:last-child{border-bottom:0}",
    ".sp-empty{font-size:.8rem;color:#9C9889;line-height:1.7;padding:8px 2px}",
    ".sp-note{font-size:.7rem;color:#9C9889;line-height:1.6;margin:6px 2px 0}",
    "#spp.big .sp-body{padding:0}",
    "#spp.big .sp-head,#spp.big .sp-stats{display:none}",
    "#spp.big .sp-card{margin:0;height:100dvh;border:0;border-radius:0;display:flex;flex-direction:column;justify-content:center;align-items:center;background:#FAF9F5;box-shadow:none}",
    "#spp.big .sp-clock{font-size:min(22vw,160px);letter-spacing:-.04em}",
    "#spp.big .sp-phase{font-size:.95rem;margin-bottom:22px}",
    "#spp.big .sp-chips,#spp.big .sp-modes{display:none}",
    "#spp.big .sp-ctrl{margin-top:26px}",
    ".sp-toast{position:fixed;left:50%;bottom:calc(var(--sab,0px) + 24px);transform:translateX(-50%);z-index:95;background:rgba(30,29,26,.92);",
    "color:#fff;font-size:.8rem;padding:9px 15px;border-radius:999px;opacity:0;transition:opacity .2s;pointer-events:none;max-width:86vw;text-align:center}",
    ".sp-toast.on{opacity:1}"
  ].join("");

  /* ------------------------------------------------------------------ DOM */
  function build() {
    ["sa-fab", "spp-fab"].forEach(function (id) {
      var n = document.getElementById(id);
      if (n && n.parentNode) n.parentNode.removeChild(n);
    });
    var st = document.createElement("style");
    st.textContent = CSS;
    document.head.appendChild(st);

    var wrap = el("section", "");
    wrap.id = "spp";
    wrap.innerHTML =
      "<div class='sp-head'><div><b>순공 타이머</b><div class='sp-sub' id='spp-sub'>과목별로 기록이 쌓입니다</div></div>" +
      "<button class='sp-x' id='spp-close' aria-label='닫기'>✕</button></div>" +
      "<div class='sp-body'><div class='sp-card' id='spp-card'></div>" +
      "<div class='sp-stats' id='spp-stats'></div></div>";
    document.body.appendChild(wrap);
    els.wrap = wrap;
    els.card = $("#spp-card", wrap);
    els.stats = $("#spp-stats", wrap);
    $("#spp-close", wrap).addEventListener("click", close);
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      if (wrap.classList.contains("big")) { S.bigClock = false; renderTimer(); }
      else if (wrap.classList.contains("on")) close();
    });
  }

  function toast(msg) {
    var w = $(".sp-toast");
    if (!w) { w = el("div", "sp-toast"); document.body.appendChild(w); }
    w.textContent = msg; w.classList.add("on");
    clearTimeout(w._t); w._t = setTimeout(function () { w.classList.remove("on"); }, 2400);
  }

  /* ---------------------------------------------------------------- timer */
  function renderTimer() {
    var c = els.card;
    var m = MODES[S.mode];
    var tgt = phaseTarget();
    var e = elapsed();
    var show = tgt ? Math.max(0, tgt - e) : e;
    if (S.phase === "break") show = Math.max(0, tgt - e);

    c.innerHTML = "";
    var big = S.bigClock;
    els.wrap.classList.toggle("big", big);

    var clock = el("div", "sp-clock", fmtClock(show));
    clock.id = "spp-clock";
    c.appendChild(clock);
    var ph = S.phase === "break" ? "휴식" : (m.focus ? "집중" : "자유 측정");
    c.appendChild(el("div", "sp-phase", ph + " · " + S.subject + (m.focus ? " · " + m.label : "")));

    if (!big) {
      var chips = el("div", "sp-chips");
      SUBJECTS.forEach(function (s) {
        var b = el("button", "sp-chip" + (S.subject === s ? " on" : ""), s);
        b.addEventListener("click", function () { S.subject = s; saveState(); renderTimer(); });
        chips.appendChild(b);
      });
      c.appendChild(chips);

      var modes = el("div", "sp-modes");
      Object.keys(MODES).forEach(function (k) {
        var b = el("button", "sp-mode" + (S.mode === k ? " on" : ""), MODES[k].label);
        b.addEventListener("click", function () {
          if (S.sessionSec > 30) { if (!confirm("측정 중인 시간이 있어요. 모드를 바꾸면 이번 측정은 저장하지 않고 초기화됩니다. 계속할까요?")) return; }
          S.mode = k; S.phase = "focus"; S.acc = 0; S.sessionSec = 0; S.running = false; S.startedAt = 0;
          saveState(); renderTimer();
        });
        modes.appendChild(b);
      });
      c.appendChild(modes);
    }

    var ctrl = el("div", "sp-ctrl");
    var main = el("button", "sp-btn main", S.running ? "일시정지" : (S.acc > 0 ? "이어서" : "시작"));
    main.id = "spp-start";
    main.addEventListener("click", function () { S.running ? pause() : start(); });
    ctrl.appendChild(main);
    var saveB = el("button", "sp-btn", "저장");
    saveB.id = "spp-save";
    saveB.disabled = S.sessionSec < 10 && !(S.acc > 0);
    saveB.addEventListener("click", function () { commit(true); });
    ctrl.appendChild(saveB);
    var resetB = el("button", "sp-btn", "초기화");
    resetB.id = "spp-reset";
    resetB.addEventListener("click", function () {
      if (S.sessionSec > 30 && !confirm("측정한 시간을 버릴까요?")) return;
      S.acc = 0; S.sessionSec = 0; S.running = false; S.startedAt = 0; S.phase = "focus";
      saveState(); renderTimer();
    });
    ctrl.appendChild(resetB);
    if (!big) {
      var bigB = el("button", "sp-btn dark", "큰 시계");
      bigB.id = "spp-big";
      bigB.addEventListener("click", function () { S.bigClock = true; renderTimer(); });
      ctrl.appendChild(bigB);
    } else {
      var exitB = el("button", "sp-btn", "작게 보기");
      exitB.addEventListener("click", function () { S.bigClock = false; renderTimer(); });
      ctrl.appendChild(exitB);
    }
    c.appendChild(ctrl);

    if (!big) {
      var ar = el("label", "sp-row");
      var cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = S.autoAudio;
      cb.addEventListener("change", function () { S.autoAudio = cb.checked; saveState(); });
      ar.appendChild(cb);
      ar.appendChild(el("span", "", "시작할 때 배경음(집중 사운드)도 함께 재생"));
      c.appendChild(ar);
      if (S.sessionSec > 0 || S.acc > 0) {
        c.appendChild(el("div", "sp-note", "이번 측정 " + fmtMin(Math.floor(elapsed())) + " · 저장하면 오늘 " + S.subject + " 기록에 더해집니다."));
      }
    }
  }

  function start() {
    if (S.running) return;
    S.running = true;
    S.startedAt = Date.now();
    saveState();
    renderTimer();
    if (S.autoAudio) {
      window.dispatchEvent(new CustomEvent("study:timer-start"));
      try { if (window.StudyAudio) window.StudyAudio.play(); } catch (e) {}
    }
    startTick();
  }
  function pause() {
    if (!S.running) return;
    S.acc = elapsed();
    S.sessionSec = Math.max(S.sessionSec, S.acc);
    S.running = false; S.startedAt = 0;
    saveState(); renderTimer();
    stopTick();
  }
  function startTick() {
    stopTick();
    tick = setInterval(function () {
      var e = elapsed();
      S.sessionSec = Math.max(S.sessionSec, e);
      var tgt = phaseTarget();
      if (tgt && e >= tgt) {
        if (S.phase === "focus") {
          S.acc = 0; S.running = false; S.startedAt = 0;
          commitPomodoro();
          chime();
          S.phase = "break"; saveState(); renderTimer();
          toast("집중 " + Math.round(tgt / 60) + "분 완료! 잠깐 쉬어요.");
          start();
          return;
        }
        chime();
        S.running = false; S.acc = 0; S.startedAt = 0;
        S.phase = "focus"; S.sessionSec = 0;
        saveState(); renderTimer(); stopTick();
        toast("휴식 끝. 다시 시작해 볼까요?");
        return;
      }
      var cl = $("#spp-clock");
      if (cl) cl.textContent = fmtClock(tgt ? Math.max(0, tgt - e) : e);
      var sb = $("#spp-save");
      if (sb) sb.disabled = (S.sessionSec < 10 && !(S.acc > 0));
    }, 500);
    // 즉시 한 번 반영
    var cl0 = $("#spp-clock");
    if (cl0) cl0.textContent = fmtClock(phaseTarget() ? Math.max(0, phaseTarget() - elapsed()) : elapsed());
  }
  function stopTick() { if (tick) { clearInterval(tick); tick = null; } }

  function commitPomodoro() {
    var m = MODES[S.mode];
    var sec = m.focus;
    postSession(sec, S.subject, "뽀모도로 " + Math.round(sec / 60) + "분");
    S.sessionSec = 0;
  }

  function commit(manual) {
    pause();
    var sec = Math.floor(S.sessionSec || S.acc || 0);
    if (sec < 10) { toast("10초 이상 측정해야 저장돼요."); return; }
    postSession(sec, S.subject, "");
    S.acc = 0; S.sessionSec = 0; S.phase = "focus";
    saveState(); renderTimer();
    if (manual) toast(fmtMin(sec) + " " + S.subject + " 기록을 저장했어요.");
  }

  function postSession(sec, subject, note) {
    return fetch(API + "/study-planner", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "add_session", sec: sec, subject: subject, note: note || "" })
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.ok) { loadStats(); }
      return d;
    }).catch(function () { toast("저장하지 못했어요. 연결을 확인해 주세요."); });
  }

  function chime() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      audioCtx = audioCtx || new AC();
      if (audioCtx.state === "suspended") audioCtx.resume();
      var now = audioCtx.currentTime;
      [880, 1108.7, 1318.5].forEach(function (f, i) {
        var o = audioCtx.createOscillator(), g = audioCtx.createGain();
        o.type = "sine"; o.frequency.value = f;
        var t0 = now + i * 0.22;
        g.gain.setValueAtTime(0.0001, t0);
        g.gain.exponentialRampToValueAtTime(0.22, t0 + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + 2.1);
        o.connect(g); g.connect(audioCtx.destination);
        o.start(t0); o.stop(t0 + 2.2);
      });
    } catch (e) {}
  }

  /* ---------------------------------------------------------------- stats */
  function loadStats() {
    return fetch(API + "/study-planner", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (d && d.ok !== false) { S.sessions = d.sessions || []; S.plan = d.plan || {}; renderStats(); } })
      .catch(function () {});
  }

  function normSubject(s) { return MAP[s] || s || "기타"; }

  function dayTotals(key) {
    var out = {};
    S.sessions.forEach(function (s) {
      if (String(s.date || "").slice(0, 10) !== key) return;
      var k = normSubject(s.subject);
      out[k] = (out[k] || 0) + Math.max(0, +s.sec || 0);
    });
    return out;
  }

  function renderStats() {
    var w = els.stats;
    w.innerHTML = "";
    var today = todayKey();
    var tot = dayTotals(today);
    var totalSec = Object.keys(tot).reduce(function (a, k) { return a + tot[k]; }, 0);
    var maxS = Math.max.apply(null, SUBJECTS.map(function (s) { return tot[s] || 0; }).concat([1]));

    var h1 = el("div", "sp-sect");
    h1.appendChild(el("span", "t", "오늘 과목별 순공"));
    h1.appendChild(el("span", "n", totalSec ? fmtMin(totalSec) + " 합계" : "아직 기록 없음"));
    w.appendChild(h1);

    SUBJECTS.forEach(function (s) {
      var v = tot[s] || 0;
      var row = el("div", "sp-bar");
      row.appendChild(el("div", "k", s));
      var tr = el("div", "track");
      var i = document.createElement("i");
      i.style.width = Math.round(v / maxS * 100) + "%";
      tr.appendChild(i); row.appendChild(tr);
      row.appendChild(el("div", "v", v ? fmtMin(v) : "0분"));
      row.dataset.subject = s; row.dataset.sec = String(v);
      w.appendChild(row);
    });
    if (totalSec) {
      w.appendChild(el("div", "sp-note",
        "오늘 가장 많이 한 과목: " + SUBJECTS.reduce(function (a, b) { return (tot[b] || 0) > (tot[a] || 0) ? b : a; }, SUBJECTS[0]) +
        " · 비율은 오늘 기록 기준입니다."));
    }

    // 최근 7일
    var h2 = el("div", "sp-sect");
    h2.appendChild(el("span", "t", "최근 7일"));
    w.appendChild(h2);
    var week = el("div", "sp-week");
    var days = [];
    for (var i = 6; i >= 0; i--) {
      var d = new Date(); d.setDate(d.getDate() - i);
      var key = todayKey(d);
      var t = dayTotals(key);
      var sec = Object.keys(t).reduce(function (a, k) { return a + t[k]; }, 0);
      days.push({ key: key, sec: sec, label: ["일", "월", "화", "수", "목", "금", "토"][d.getDay()] });
    }
    var mx = Math.max.apply(null, days.map(function (x) { return x.sec; }).concat([1]));
    days.forEach(function (x) {
      var col = el("div", "d" + (x.key === today ? " today" : ""));
      var bar = el("div", "b");
      bar.style.height = Math.max(2, Math.round(x.sec / mx * 58)) + "px";
      bar.title = x.key + " " + fmtMin(x.sec);
      col.appendChild(bar);
      col.appendChild(el("div", "", x.label));
      col.title = x.key + " · " + fmtMin(x.sec);
      week.appendChild(col);
    });
    w.appendChild(week);

    // 이번 달 달력 — 실제 기록/직접 적은 메모만
    var h3 = el("div", "sp-sect");
    h3.appendChild(el("span", "t", "이번 달 기록"));
    h3.appendChild(el("span", "n", "기록한 날만 표시"));
    w.appendChild(h3);
    w.appendChild(renderCalendar());

    if (S.dayFilter) w.appendChild(renderDayList(S.dayFilter));
    w.appendChild(el("div", "sp-note", "달력은 실제로 잰 순공 기록과 직접 적은 메모만 보여 줍니다."));
  }

  function renderCalendar() {
    var now = new Date();
    var y = now.getFullYear(), m = now.getMonth();
    var first = new Date(y, m, 1);
    var startDow = first.getDay();
    var daysInMonth = new Date(y, m + 1, 0).getDate();
    var grid = el("div", "sp-cal");
    ["일", "월", "화", "수", "목", "금", "토"].forEach(function (d) { grid.appendChild(el("div", "h", d)); });
    for (var i = 0; i < startDow; i++) grid.appendChild(el("div", ""));
    for (var d = 1; d <= daysInMonth; d++) {
      var key = y + "-" + pad(m + 1) + "-" + pad(d);
      var t = dayTotals(key);
      var sec = Object.keys(t).reduce(function (a, k) { return a + t[k]; }, 0);
      var hasPlan = !!(S.plan && S.plan[key]);
      var cell = el("div", "c" + (sec ? " has" : "") + (hasPlan ? " plan" : "") + (S.dayFilter === key ? " sel" : ""));
      cell.appendChild(el("div", "", String(d)));
      if (sec) cell.appendChild(el("div", "m", Math.round(sec / 60) + "분"));
      cell.title = key + (sec ? " · " + fmtMin(sec) : "") + (hasPlan ? " · 메모 있음" : "");
      (function (k) {
        cell.addEventListener("click", function () {
          S.dayFilter = (S.dayFilter === k) ? "" : k;
          renderStats();
        });
      })(key);
      grid.appendChild(cell);
    }
    return grid;
  }

  function renderDayList(key) {
    var box = el("div", "sp-daylist");
    var list = S.sessions.filter(function (s) { return String(s.date || "").slice(0, 10) === key; });
    var head = el("div", "sp-sect" + "");
    head.appendChild(el("span", "t", key));
    box.appendChild(el("div", "sp-note", "이 날 기록 " + list.length + "건"));
    if (!list.length) {
      box.appendChild(el("div", "sp-empty", "이 날은 잰 기록이 없어요."));
    }
    list.slice().reverse().forEach(function (s) {
      var it = el("div", "it");
      it.appendChild(el("span", "", normSubject(s.subject) + (s.note ? " · " + s.note : "")));
      it.appendChild(el("span", "", fmtMin(s.sec)));
      box.appendChild(it);
    });
    if (S.plan && S.plan[key]) {
      box.appendChild(el("div", "sp-note", "직접 적은 메모: " + S.plan[key]));
    }
    return box;
  }

  /* ------------------------------------------------------------------ open */
  function open() {
    els.wrap.classList.add("on");
    document.body.style.overflow = "hidden";
    renderTimer();
    if (S.running) startTick();
    loadStats();
  }
  function close() {
    S.bigClock = false;
    els.wrap.classList.remove("on", "big");
    document.body.style.overflow = "";
  }

  /* ------------------------------------------------------------------ init */
  restoreState();
  build();
  if (S.running) {
    // 새로고침 전에 돌던 타이머 이어가기
    setTimeout(function () { startTick(); }, 300);
  }
  window.StudyPlannerPro = {
    open: open, close: close,
    start: start, pause: pause, save: function () { commit(true); },
    state: S, reload: loadStats
  };
})();
