/* ===== MuseWave · 07-settings.js — 영상모드·공유·설정판·이퀄라이저·AP082 오프라인 =====
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 6547-6578행: // ---------- 공유 ----------  --- */
        dur: (S.videoMode ? (ytDur() || S.cur.duration || 0) : (aud.duration || S.cur.duration || 0)),
        wasPlaying: S.videoMode ? ytIsPlaying() : !aud.paused, qidx: S.qidx, queue: q, at: t
      }));
    } catch(e){}
  }
  var resumeWasPlaying = false;
  function restoreResume(){
    var raw = null;
    try { raw = (typeof mwResumeRead === "function") ? mwResumeRead() : JSON.parse(localStorage.getItem(RESUME_KEY) || "null"); } catch(e){}
    if (!raw || typeof raw !== "object" || Array.isArray(raw) || !raw.track || typeof raw.track !== "object" || raw.track.id == null || raw.track.id === "") return; // 261220-MD1931B
    var tr = raw.track;
    var _rq = Array.isArray(raw.queue) ? raw.queue.filter(function(x){ return x && typeof x === "object" && x.id != null && x.id !== ""; }) : []; // 261220-MD1931B
    S.queue = _rq.length ? _rq : [tr]; // 261220-MD1931B
    S.qidx = (typeof raw.qidx === "number" && isFinite(raw.qidx) && Math.floor(raw.qidx) >= 0 && Math.floor(raw.qidx) < S.queue.length) ? Math.floor(raw.qidx) : 0; // 261220-MD1931B
    S.cur = S.queue[S.qidx] || tr;
    if (String(S.cur.id) !== String(tr.id)) S.cur = tr;
    if (S.cur.chart || String(S.cur.id).indexOf("yt:") === 0 || S.cur.isYt){
      resumeSeekTo = Math.max(0, Math.min(+raw.time || 0, (+raw.dur || 0) - 5));
      syncUI(); setMediaMeta(S.cur);
      if (raw.wasPlaying) toast("틀던 곡에서 이어들을 수 있어요. 재생 버튼을 눌러 주세요");
      return;
    }
    try {
      aud.src = API + "/stream?id=" + encodeURIComponent(S.cur.id) + mwQS();
      aud.playbackRate = S.rate;
      var want = Math.max(0, Math.min(+raw.time || 0, (+raw.dur || 0) - 5));
      var onMeta = function(){
        try { if (want > 0 && aud.duration && want < aud.duration) aud.currentTime = want; } catch(e){}
        try { aud.removeEventListener("loadedmetadata", onMeta); } catch(e){}
        syncUI(); setMediaMeta(S.cur);
      };
      aud.addEventListener("loadedmetadata", onMeta);
      aud.load();
/* @@MW-SLICE-END@@ */
/* --- 원문 6665-6755행: // ---------- 공유 링크로 들어왔을 때 ----------  --- */
  /* ---------- 미니플레이어·풀플레이어 스와이프 ---------- */
  function addSwipe(el, onLeft, onRight, onDown, allowScroll){
    if (!el) return;
    var sx = 0, sy = 0, lx = 0, ly = 0, tracking = false, st = 0, lastY = 0, scrolled = 0;
    function decide(dx, dy, dt){
      if (Math.abs(dx) > Math.abs(dy) && Math.abs(dx) > 60){ if (dx < 0 && onLeft) onLeft(); else if (dx > 0 && onRight) onRight(); }
      else if (dy > Math.abs(dx) && onDown){
        var need = Math.max(180, window.innerHeight * 0.25);
        var fast = dt > 0 && dy / dt > 0.9;
        if (dy > need || (dy > 120 && fast)) onDown();
      }
    }
    el.addEventListener("touchstart", function(e){
      if (!e.touches.length) return;
      sx = e.touches[0].clientX; sy = e.touches[0].clientY; lx = 0; ly = 0; tracking = true; st = Date.now();
      lastY = sy; scrolled = 0;
      /* 261212-138: 미는 동안 글자가 선택되지 않게 */
      try { var sel = window.getSelection && window.getSelection(); if (sel && sel.removeAllRanges && !sel.isCollapsed) sel.removeAllRanges(); } catch(err){}
    }, { passive: true });
    el.addEventListener("touchmove", function(e){
      if (!tracking || !e.touches.length) return;
      var dx = e.touches[0].clientX - sx, dy = e.touches[0].clientY - sy;
      lx = dx; ly = dy;
      if (Math.abs(dx) > Math.abs(dy) && Math.abs(dx) > 24){ try { e.preventDefault(); } catch(err){} }
      else if (allowScroll && Math.abs(dy) > 6){
        /* 261212-68: 미니플레이어는 touch-action:none 이라, 여기서 시작한 세로 스와이프는 직접 굴려요 */
        try { e.preventDefault(); } catch(err){}
        var v = $("view"), d = lastY - e.touches[0].clientY;
        if (v && d){ v.scrollTop += d; scrolled += Math.abs(d); }
        lastY = e.touches[0].clientY;
      }
    }, { passive: false });
    el.addEventListener("touchend", function(e){
      if (!tracking) return;
      tracking = false;
      if (allowScroll && scrolled > 12) return;
      decide(e.changedTouches[0].clientX - sx, e.changedTouches[0].clientY - sy, Date.now() - st);
    }, { passive: true });
    el.addEventListener("touchcancel", function(){
      if (!tracking) return;
      tracking = false;
      decide(lx, ly, Date.now() - st);
    }, { passive: true });
  }
  /* 261212-138: 미니플레이어를 밀면 곡이 바뀌게.
     큐에 한 곡만 있어도 지금 보고 있는 목록(플레이리스트·최근 들은 곡·차트·내 음악)으로 큐를 채워요.
     끝에 닿으면 처음으로 감아 돌아요. */
  function swipeQueueFill(){
    if (S.queue.length >= 2) return true;
    var pools = [S.playlist, S.recentTracks];
    if (S.chartItems && S.chartItems.length){
      pools.push(S.chartItems.map(function(it){ return { id: "c" + it.rank, chart: true, rank: it.rank, date: it.date || S.chartDate, title: it.title, artist: it.artist, thumb: it.img, official: it.official, tags: it.tags }; }));
    }
    pools.push(myLibrary());
    for (var i = 0; i < pools.length; i++){
      var pool = (pools[i] || []).filter(function(t){ return t && t.id; });
      if (pool.length < 2) continue;
      var cur = S.cur || S.queue[S.qidx] || null;
      var merged = pool.slice();
      if (cur){
        var hit = false;
        for (var j = 0; j < merged.length; j++){ if (String(merged[j].id) === String(cur.id)){ hit = true; break; } }
        if (!hit) merged.unshift(cur);
      }
      S.queue = merged;
      var idx = 0;
      if (cur){ for (var k = 0; k < S.queue.length; k++){ if (String(S.queue[k].id) === String(cur.id)){ idx = k; break; } } }
      S.qidx = idx;
      saveQueue();
      return true;
    }
    return false;
  }
  function swipeStep(step){
    if (!swipeQueueFill()){ toast("넘길 곡이 없어요. 곡을 담아 보세요"); return; }
    if (!S.queue.length) return;
    if (S.shuffle && step > 0){ nextTrack(); return; }
    var n = S.qidx < 0 ? 0 : (S.qidx + step + S.queue.length) % S.queue.length;
    if (n === S.qidx && S.queue.length < 2) return;
    playTrack(S.queue[n], S.queue);
  }
  function swipeNext(){ swipeStep(1); }
  function swipePrev(){ swipeStep(-1); }
  addSwipe($("mini"), swipeNext, swipePrev, function(){ $("mini").style.display = "none"; toast("미니플레이어를 닫았어요. 곡을 틀면 다시 보여요"); }, true);
  addSwipe($("full"), swipeNext, swipePrev, function(){ if (lyrFocus) lyrFocusSet(false); fullPopHist(); $("full").classList.remove("open"); });

  /* ---------- 공유 링크로 들어왔을 때 ---------- */
  var deepLinked = false;
  function tryDeepLink(){
    if (deepLinked) return;
    var m = (location.hash || "").match(/#track=([^&]+)/);
/* @@MW-SLICE-END@@ */
/* --- 원문 6814-8115행: // ---------- 설정판·이퀄라이저·오프라인 저장 ----------  --- */
  (function(){
    var b = $("fSleep");
    if (!b) return;
    b.onclick = function(){
      var cur = S.sleep.mode ? String(S.sleep.mode) : "off";
      var i = SLEEP_CYCLE.indexOf(cur);
      var next = SLEEP_CYCLE[(i + 1) % SLEEP_CYCLE.length];
      setSleep(next === "off" ? null : next);
      updateSleepBtn();
    };
  })();
  updateSleepBtn();
  /* 261212-171: 노래 들을 때 밑에 창·버튼 정리 */
  function ctlCleanSet(on){
    /* 261216-62: 재생 플레이어 3단 고정 — 화면 정리(ctl-clean)로 버튼·태그를 숨기지 않는다 */
    try { localStorage.setItem("mw_ctl_clean", on ? "1" : "0"); } catch(e){}
  }
  function ctlCleanOn(){ var fu=$("full"); return !!(fu && fu.classList.contains("ctl-clean")); }
  (function(){
    var fu = $("full"); if (!fu) return;
    fu.addEventListener("click", function(){ }, false);
    try {
      if (!localStorage.getItem("mw_ctl_hint")){
        setTimeout(function(){
          if (fu.classList.contains("open") && ctlCleanOn()){
            toast("화면을 누르면 아래 버튼이 나와요");
            try { localStorage.setItem("mw_ctl_hint","1"); } catch(e){}
          }
        }, 900);
      }
    } catch(e){}
  })();
  $("fShare").onclick = shareCurrent;
  var _fTrayBtn = $("fTray");
  if (_fTrayBtn) _fTrayBtn.onclick = function(){ traySet(!trayOpen); };
  $("mOpen").onclick = function(){ $("full").classList.add("open"); fullPushHist(); ctlCleanSet(true); if (S.cur) tintBg(thumbFor(S.cur)); };
  /* 261212-171: 재생 화면을 누르면 아래 버튼들이 나왔다 사라집니다 */
  (function(){
    var fu = $("full"); if (!fu) return;
    fu.addEventListener("click", function(e){
      if (lyrFocus) return;                       /* 가사만 보기는 자체 처리 */
      var _vfu = $("full");
      if (_vfu && _vfu.classList.contains("vid-on")) return;   /* 261212-272: 영상 모드는 ▾ 버튼으로 접고 펴요 */
      var tg = e.target;
      if (!tg || !tg.closest || !fu.contains(tg)) return;
      if (tg.closest("button,input,textarea,select,a,.lyr-line,.lyrlab-sheet,.tmenu,.vid-wrap,.lyr-sync,.pn-panel,.f-lyr-body,.f-art,.f-bg,#fArt")) return;
      ctlCleanSet(!ctlCleanOn());
    }, false);
  })();
  $("fClose").onclick = function(){
    if (lyrFocus) lyrFocusSet(false);
    fullPopHist();
    $("full").classList.remove("open");
    S.tab = "home";
    document.querySelectorAll("#tabbar button").forEach(function(x){ x.classList.toggle("on", x.dataset.tab === "home"); });
    render();
    scrollTop0();
  };
  /* 261213: 플레이어 뒤로가기 — 전에 보던 화면으로 돌아가요. 폰 뒤로가기 버튼도 플레이어를 닫아요 */
  var fullPushed = false;
  function fullPushHist(){
    if (fullPushed) return;
    try { history.pushState({ mwFull: 1 }, ""); fullPushed = true; } catch(e){}
  }
  function fullPopHist(){
    if (!fullPushed) return;
    fullPushed = false;
    try { history.back(); } catch(e){}
  }
  $("fBack").onclick = function(){
    if (lyrFocus) lyrFocusSet(false);
    fullPopHist();
    $("full").classList.remove("open");
    render();
  };
  window.addEventListener("popstate", function(){
    var f = $("full");
    if (f && f.classList.contains("open")){
      fullPushed = false;
      if (lyrFocus){ try { lyrFocusSet(false); } catch(e){} }
      f.classList.remove("open");
      try { render(); } catch(e){}
    }
  });

  /* ---------- 설정판 · PC 볼륨 ---------- */
  function openSettings(){ switchTab("settings"); }
  function closeSettings(){
    var sh = $("setSheet"); if (sh) sh.classList.remove("open");
    if (S.tab === "settings") switchTab((S.prevTab && S.prevTab !== "settings") ? S.prevTab : "home");
  }
  $("setBtn").onclick = function(){ if (S.tab === "settings") closeSettings(); else switchTab("settings"); };
  $("setClose").onclick = closeSettings;
  $("setLyrToggle").onclick = function(){
    lyrOn = !lyrOn;
    try { localStorage.setItem("mw_lyr_on", lyrOn ? "1" : "0"); } catch(e){}
    this.classList.toggle("on", lyrOn);
    if (!lyrOn) closeLyrics();
    toast(lyrOn ? "가사 보기를 켰어요" : "가사 보기를 껐어요");
  };
  $("setClearCache").onclick = function(){ clearChartCache(); };
  $("setIntroToggle").onclick = function(){
    var on = !introSkipOn();
    try { localStorage.setItem("mw_intro_skip", on ? "1" : "0"); } catch(e){}
    this.classList.toggle("on", on);
    toast(on ? "전주 자동 건너뛰기를 켰어요" : "전주 자동 건너뛰기를 껐어요");
  };

  /* ---------- 설정 탭 · 이퀄라이저 ---------- */
  // 저음(60)·중저음(230)·중음(1k)·중고음(4k)·고음(12k), -12~+12dB
  var EQ_BANDS = [
    { f: 60, type: "lowshelf", name: "저음", sub: "60Hz · 묵직함" },
    { f: 230, type: "peaking", name: "중저음", sub: "230Hz · 따뜻함" },
    { f: 1000, type: "peaking", name: "중음", sub: "1kHz · 목소리" },
    { f: 4000, type: "peaking", name: "중고음", sub: "4kHz · 선명함" },
    { f: 12000, type: "highshelf", name: "고음", sub: "12kHz · 반짝임" }
  ];
  var EQ_PRESETS = {
    "일반": [0, 0, 0, 0, 0],
    "팝": [-1, 2, 3, 3, 2],
    "록": [4, 2, -1, 2, 4],
    "클래식": [2, 1, 0, 2, 3],
    "재즈": [2, 1, 1, 2, 2],
    "보컬": [-2, 0, 4, 3, 1],
    "저음 강화": [6, 4, 0, -1, -2],
    "고음 강화": [-2, -1, 1, 3, 6]
  };
  function eqState(){
    var st = { on: false, auto: true, preset: "", gains: [0, 0, 0, 0, 0] };
    try {
      st.on = localStorage.getItem("mw_eq_on") === "1";
      st.auto = localStorage.getItem("mw_eq_auto") !== "0";
      st.preset = localStorage.getItem("mw_eq_preset") || "";
      var g = JSON.parse(localStorage.getItem("mw_eq_gains") || "null");
      if (Array.isArray(g) && g.length === 5) st.gains = g.map(function(x){ return (typeof x === "number" && isFinite(x)) ? Math.max(-12, Math.min(12, x)) : 0; }); /* 261221-MD0056A 16진·지수·참값·목록 저장값은 소리 크기가 아니에요 */ // 261220-MD1931B
    } catch(e){}
    if (st.preset && !EQ_PRESETS[st.preset]) st.preset = "";
    return st;
  }
  var eqCtx = null, eqFilters = null, eqBuilt = false, eqSrcDone = false;
  /* 261218-9941: 이퀄라이저를 사용자가 직접 켰을 때만 소리 그래프(AudioContext)를 만들어요.
     꺼져 있으면 <audio> 가 OS 오디오로 바로 나가서, 다른 앱으로 전환해도 소리가 이어져요. */
  function eqEnsure(){
    if (eqBuilt) return true;
    if (!eqState().on) return false;
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return false;
      /* 지금 틀고 있는 게 다른 사이트 주소(유튜브 직접 주소)면 그래프를 만들지 않아요. 만들면 소리가 안 나요. */
      var _src = "";
      try { _src = (aud && aud.src) || ""; } catch(e){}
      if (_src && _src.indexOf("http") === 0 && _src.indexOf(location.origin) !== 0) return false;
      eqCtx = new AC();
      eqFilters = EQ_BANDS.map(function(b){
        var f = eqCtx.createBiquadFilter();
        f.type = b.type; f.frequency.value = b.f; f.Q.value = 1; f.gain.value = 0;
        return f;
      });
      for (var i = 0; i < eqFilters.length - 1; i++) eqFilters[i].connect(eqFilters[i + 1]);
      eqFilters[eqFilters.length - 1].connect(eqCtx.destination);
      [audEl, audB].forEach(function(el){
        try { eqCtx.createMediaElementSource(el).connect(eqFilters[0]); } catch(e){}
      });
      eqSrcDone = true;
      eqBuilt = true;
      if (eqCtx.state === "suspended"){ try { eqCtx.resume(); } catch(e){} }
      return true;
    } catch(e){ return false; }
  }

  /* 이퀄라이저 켜기 (켜기 버튼·프리셋·슬라이더에서 써요).
     처음 켜는데 소리값이 전부 0이면 "팝"을 넣어줘요. 안 그러면 켜도 소리가 안 바뀌어요.
     지금 곡이 유튜브 직접 주소면 그래프를 만들지 않고 "deferred"를 돌려줘요.
     (받는 게 끝나면 틀 때 자동으로 적용돼요.) */
  function eqTurnOn(withDefault){
    var st = eqState();
    if (withDefault && !st.preset && st.gains.every(function(g){ return g === 0; })){
      try { localStorage.setItem("mw_eq_preset", "팝"); localStorage.setItem("mw_eq_gains", JSON.stringify(EQ_PRESETS["팝"])); } catch(e){}
    }
    try { localStorage.setItem("mw_eq_on", "1"); } catch(e){}
    var tg = document.getElementById("pgEqToggle"); if (tg) tg.classList.add("on");
    if (!eqEnsure()){
      var src = "";
      try { src = (aud && aud.src) || ""; } catch(e){}
      if (src && src.indexOf("http") === 0 && src.indexOf(location.origin) !== 0) return "deferred";
      return "unsupported";
    }
    eqApplyGains();
    syncEqSliders();
    return "ok";
  }

  function eqApplyGains(){
    var st = eqState();
    if (!st.on) return;
    if (!eqEnsure()) return;
    try {
      for (var i = 0; i < 5; i++) eqFilters[i].gain.value = st.gains[i];
      if (eqCtx.state === "suspended") eqCtx.resume();
    } catch(e){}
  }
  function eqFlatten(){
    if (!eqBuilt) return;
    try { for (var i = 0; i < 5; i++) eqFilters[i].gain.value = 0; } catch(e){}
  }
  /* 261218-9941: 이퀄라이저를 켠 채 다른 앱으로 가면 Web Audio 가 멈추면서 소리가 0이 될 수 있어요.
     화면이 내려갈 때 eqCtx.resume() 를 다시 시도하고, 돌아왔을 때 소리가 멈췄다면 안내해요. */
  var _eqBgWarn = false, _eqBgSilent = false;
  function eqBgResume(){
    if (!eqCtx) return;
    try {
      if (eqCtx.state !== "running"){
        _eqBgWarn = true;
        var _pr = eqCtx.resume();
        if (_pr && _pr.catch) _pr.catch(function(){});
      }
    } catch(e){}
  }
  document.addEventListener("visibilitychange", function(){
    if (!eqCtx) return;
    if (document.hidden){
      if (eqCtx.state !== "running"){
        eqBgResume();
        if (eqCtx.state !== "running") _eqBgSilent = true;
      }
      return;
    }
    try {
      if (eqCtx.state !== "running"){
        var _prv = eqCtx.resume();
        if (_prv && _prv.catch) _prv.catch(function(){});
      }
    } catch(e){}
    if (eqCtx.state !== "running") _eqBgSilent = true;
    if (_eqBgSilent){
      _eqBgSilent = false; _eqBgWarn = false;
      try { toast("이퀄라이저를 켜 두면 다른 앱으로 갈 때 소리가 멈출 수 있어요. 소리만 계속 들으려면 이퀄라이저를 끄고 새로고침해 주세요"); } catch(e){}
    } else if (_eqBgWarn){
      _eqBgWarn = false;
      try { toast("이퀄라이저를 켠 동안에는 화면을 내리면 소리가 끊길 수 있어요"); } catch(e){}
    }
  });
  function eqSetPreset(name, fromUser){
    var g = EQ_PRESETS[name]; if (!g) return;
    try {
      localStorage.setItem("mw_eq_preset", name);
      localStorage.setItem("mw_eq_gains", JSON.stringify(g));
    } catch(e){}
    if (fromUser && !eqState().on){ eqTurnOn(false); return; }
    eqApplyGains();
  }
  function eqAutoPick(t){
    var st = eqState();
    if (!st.auto || !t) return;
    /* 261221-MD0043A: 태그·제목·가수가 글자가 아니면(오브젝트·숫자) 글자만 골라 씁니다. 오브젝트가 글자로 섞이지 않아요. */
    var _tags = t.tags, _tagStr = "";
    if (typeof _tags === "string") _tagStr = _tags;
    else if (Object.prototype.toString.call(_tags) === "[object Array]"){
      _tagStr = _tags.filter(function(x){ return typeof x === "string" && x !== ""; }).join(" ");
    }
    var hay = (_tagStr + " " + (typeof t.title === "string" ? t.title : "") + " " + (typeof t.artist === "string" ? t.artist : "")).toLowerCase();
    var name = "일반";
    if (/발라드|보컬|트롯|어쿠스틱/.test(hay)) name = "보컬";
    else if (/댄스|팝|아이돌|edm|일렉/.test(hay)) name = "팝";
    else if (/록|락|메탈|펑크/.test(hay)) name = "록";
    else if (/클래식|피아노|오케스트라/.test(hay)) name = "클래식";
    else if (/재즈|스윙|블루스/.test(hay)) name = "재즈";
    else if (/힙합|랩|알앤비|r&b/.test(hay)) name = "저음 강화";
    if (name === "일반") return; /* 장르가 안 맞으면 지금 소리를 그대로 둬요 (평평하게 만들지 않아요) */
    if (name !== st.preset) eqSetPreset(name);
  }
  function autoplayOn(){ try { return localStorage.getItem("mw_autoplay") !== "0"; } catch(e){ return true; } }
  function lyrSizeApply(){
    var s = "m"; try { s = localStorage.getItem("mw_lyr_size") || "m"; } catch(e){}
    document.body.classList.toggle("lyr-s", s === "s");
    document.body.classList.toggle("lyr-l", s === "l");
  }
  var APP_FONT_OPTIONS = [
    { id: "noto-sans-kr", name: "Noto Sans KR", stack: "'Noto Sans KR', sans-serif" },
    { id: "gowun-dodum", name: "고운돋움", stack: "'Gowun Dodum', sans-serif" },
    { id: "gowun-batang", name: "고운바탕", stack: "'Gowun Batang', serif" },
    { id: "noto-serif-kr", name: "Noto Serif KR", stack: "'Noto Serif KR', serif" },
    /* 261216-62: 읽기 좋은 한글 글꼴 선택지 확대 */
    { id: "nanum-gothic", name: "나눔고딕", stack: "'Nanum Gothic', sans-serif" },
    { id: "nanum-myeongjo", name: "나눔명조", stack: "'Nanum Myeongjo', serif" },
    { id: "ibm-plex-sans-kr", name: "IBM Plex Sans KR", stack: "'IBM Plex Sans KR', sans-serif" },
    { id: "song-myung", name: "송명", stack: "'Song Myung', serif" },
    { id: "hahmlet", name: "함렛", stack: "'Hahmlet', serif" }
  ];
  function appFontCurrent(){
    var id = "noto-sans-kr";
    try { id = localStorage.getItem("mw_app_font") || id; } catch(e){}
    for (var i = 0; i < APP_FONT_OPTIONS.length; i++) if (APP_FONT_OPTIONS[i].id === id) return id;
    return "noto-sans-kr";
  }
  function appFontApply(id){
    id = id || appFontCurrent();
    var font = APP_FONT_OPTIONS[0];
    for (var i = 0; i < APP_FONT_OPTIONS.length; i++) if (APP_FONT_OPTIONS[i].id === id) { font = APP_FONT_OPTIONS[i]; break; }
    document.documentElement.style.setProperty("--mw-app-font", font.stack);
    return font.id;
  }
  // 틀 때마다 소리 연결이 끊기지 않게 다시 깨워요
  [audEl, audB].forEach(function(el){
    el.addEventListener("play", function(){
      if (eqCtx){ try { eqCtx.resume(); } catch(e){} }
      if (eqState().on) eqApplyGains();
    });
  });
  document.addEventListener("pointerdown", function(){
    if (eqCtx && eqCtx.state === "suspended"){ try { eqCtx.resume(); } catch(e){} }
  });
  var APP_FONT_SCALES = { s: 0.88, m: 1, l: 1.14 };
  function appFontSizeCurrent(){
    var sz = "m";
    try { sz = localStorage.getItem("mw_app_fsize") || "m"; } catch(e){}
    return (sz === "s" || sz === "m" || sz === "l") ? sz : "m";
  }
  function appFontSizeApply(sz){
    sz = sz || appFontSizeCurrent();
    if (sz !== "s" && sz !== "m" && sz !== "l") sz = "m";
    var sc = APP_FONT_SCALES[sz] || 1;
    document.documentElement.style.setProperty("--app-font-scale", String(sc));
    document.documentElement.setAttribute("data-app-fsize", sz);
    return sz;
  }
  var DEV_MODES = ["pc", "mobile"];
  function devModeCurrent(){
    var m = "";
    try { m = localStorage.getItem("mw_dev_mode") || ""; } catch(e){}
    if (m !== "pc" && m !== "mobile") m = (window.matchMedia && window.matchMedia("(max-width:900px)").matches) ? "mobile" : "pc";
    return m;
  }
  function devModeSet(m){
    if (m !== "pc" && m !== "mobile") m = devModeCurrent();
    try { localStorage.setItem("mw_dev_mode", m); } catch(e){}
    document.documentElement.setAttribute("data-dev-mode", m);
    return m;
  }
  function devZoomKey(m){ return "mw_app_zoom_" + (m === "pc" || m === "mobile" ? m : devModeCurrent()); }
  function appZoomClamp(v){ /* 261221-MD0051A 16진·지수·뒤글자 배율은 기본값으로 */
    var n = (typeof v === "number" && isFinite(v)) ? Math.round(v) : (typeof v === "string" && /^[+-]?\d+(\.\d+)?$/.test(v.trim()) ? Math.round(parseFloat(v.trim())) : NaN);
    if (isNaN(n)) return 90;
    return Math.max(80, Math.min(120, n));
  }
  /* 261216-62: 화면 배율 자동 맞춤 — 기기 화면(390x844 기준)에 꼭 맞는 배율을 스스로 고른다 */
  function appZoomAutoCalc(){
    var w = window.innerWidth || 390, h = window.innerHeight || 844;
    var z = Math.min(w / 390, h / 844);
    z = Math.max(0.80, Math.min(1.20, z));
    return Math.round(z * 100);
  }
  function appZoomIsAuto(){
    var v = "";
    try { v = localStorage.getItem(devZoomKey(devModeCurrent())) || ""; } catch(e){}
    return v === "auto";
  }
  function appZoomCurrent(){
    // 261213-1039: PC·모바일 배율을 따로 저장해요. 한쪽에서 고른 값이 다른 쪽에 번지지 않아요.
    // 261216-62: 저장값이 없거나 자동이면 기기 화면에 맞는 배율을 스스로 고른다.
    var m = devModeCurrent(), z = "auto";
    try {
      if (!localStorage.getItem("mw_zoom_auto_v1")) {
        localStorage.setItem("mw_zoom_auto_v1", "1");
        localStorage.setItem(devZoomKey(m), "auto");
      }
      var saved = localStorage.getItem(devZoomKey(m));
      if (saved == null || saved === "") saved = "auto";
      z = saved;
    } catch(e){}
    if (z === "auto") return "auto";
    return appZoomClamp(z);
  }
  function appZoomApply(z){
    z = (z == null) ? appZoomCurrent() : z;
    var auto = (z === "auto");
    var n = auto ? appZoomAutoCalc() : appZoomClamp(z);
    var f = (n / 100).toFixed(2);
    document.documentElement.style.zoom = f;
    try { document.documentElement.style.setProperty("--app-zoom", f); } catch(e){}
    document.documentElement.setAttribute("data-app-zoom", String(n));
    document.documentElement.setAttribute("data-app-zoom-auto", auto ? "1" : "0");
    devModeSet(devModeCurrent());
    return n;
  }
  lyrSizeApply();
  appFontApply();
  appFontSizeApply();
  appZoomApply();
  window.addEventListener("resize", function(){ if (appZoomIsAuto()) appZoomApply("auto"); });
  window.addEventListener("orientationchange", function(){ setTimeout(function(){ if (appZoomIsAuto()) appZoomApply("auto"); }, 200); });

  /* ================= AP082: 핸드폰 저장(오프라인)·시간대 자동 재생 ================= */
  var OFF = { db: null, ready: null, idx: {}, urls: {}, busy: {} };
  function offDbOpen(){
    if (OFF.ready) return OFF.ready;
    OFF.ready = new Promise(function(resolve, reject){
      try {
        if (!window.indexedDB){ reject(new Error("no-idb")); return; }
        var rq = indexedDB.open("mw_offline_v1", 1);
        rq.onupgradeneeded = function(){ var db = rq.result; if (!db.objectStoreNames.contains("tracks")) db.createObjectStore("tracks", { keyPath: "id" }); };
        rq.onsuccess = function(){ OFF.db = rq.result; resolve(OFF.db); };
        rq.onerror = function(){ reject(rq.error || new Error("idb-open")); };
      } catch(e){ reject(e); }
    });
    return OFF.ready;
  }
  function offTx(mode){ return offDbOpen().then(function(db){ return db.transaction("tracks", mode).objectStore("tracks"); }); }
  function offReq(rq){ return new Promise(function(res, rej){ rq.onsuccess = function(){ res(rq.result); }; rq.onerror = function(){ rej(rq.error); }; }); }
  function offPutRec(rec){ return offTx("readwrite").then(function(st){ return offReq(st.put(rec)); }); }
  function offGetRec(id){ return offTx("readonly").then(function(st){ return offReq(st.get(String(id))); }); }
  function offDelRec(id){ return offTx("readwrite").then(function(st){ return offReq(st.delete(String(id))); }); }
  function offAllRecs(){ return offTx("readonly").then(function(st){ return offReq(st.getAll()); }); }
  function offHas(id){ return !!(id != null && OFF.idx[String(id)]); }
  function offCount(){ return Object.keys(OFF.idx).length; }
  function offBytes(){ var n = 0; for (var k in OFF.idx){ n += (+OFF.idx[k].size || 0); } return n; }
  function offMB(n){ n = +n || 0; return n >= 1073741824 ? (n / 1073741824).toFixed(1) + "GB" : (n / 1048576).toFixed(1) + "MB"; }
  function offUrlOf(id){ return OFF.urls[String(id)] || ""; }
  function offMakeUrl(rec){
    try { if (!rec || !rec.blob) return ""; var u = URL.createObjectURL(rec.blob); OFF.urls[String(rec.id)] = u; return u; } catch(e){ return ""; }
  }
  function offPlayUrl(t, cb){
    if (!t || !offHas(t.id)){ cb(""); return; }
    var u = offUrlOf(t.id);
    if (u){ cb(u); return; }
    offGetRec(t.id).then(function(rec){ cb(offMakeUrl(rec)); }).catch(function(){ cb(""); });
  }
  function offSaveTrack(t, opts){
    opts = opts || {};
    /* 261213: 핸드폰에 저장은 관리자 모드에서만 돼요 */
    if (!adminMode()){ if (!opts.quiet) toast("지금은 저장할 수 없어요"); return Promise.resolve(false); }
    /* 261212-172: 와이파이에서만 받기 */
    if (wifiBlocked()){ toast("와이파이에서만 받기로 켜져 있어요. 와이파이에 연결하거나 설정에서 꺼 주세요"); return Promise.resolve(false); }
    if (!t || t.id == null){ toast("저장할 곡을 찾지 못했어요"); return Promise.resolve(false); }
    var id = String(t.id);
    var ytLike = !!(t.chart || t.isYt) || id.indexOf("yt:") === 0;
    if (ytLike && !OFF.idx[id]){
      toast("유튜브에서 가져오는 곡은 한 번 튼 뒤에 저장할 수 있어요");
      return Promise.resolve(false);
    }
    if (OFF.idx[id]){ if (!opts.quiet) toast("이미 핸드폰에 저장된 곡이에요"); return Promise.resolve(true); }
    if (OFF.busy[id]) return OFF.busy[id];
    if (!opts.quiet) toast("핸드폰에 저장하는 중…");
    var dlUrl = API + "/stream?id=" + encodeURIComponent(id) + mwDlQS() + "&dl=1";
    var grabOff = function(opts){
      opts = opts || {};
      var _gp = null; /* 261221-MD0012D 동기 오류여도 저장 실패 안내 길로 가요 */
      try { _gp = fetch(dlUrl, opts); } catch(e){ _gp = Promise.reject(e); }
      return Promise.resolve(_gp).then(function(r){ /* 261221-MD0012D */
        if (!r.ok && r.status !== 206) throw new Error("HTTP " + r.status);
        var total = 0; try { total = parseInt(r.headers.get("Content-Length") || "0", 10) || 0; } catch(e){}
        if (!r.body || !r.body.getReader || !total) return r.blob();
        var reader = r.body.getReader(), chunks = [], got = 0, shown = -10;
        var ctype = "audio/mpeg"; try { ctype = r.headers.get("Content-Type") || ctype; } catch(e){}
        var pump = function(){
          return reader.read().then(function(part){
            if (part.done) return new Blob(chunks, { type: ctype });
            if (part.value) chunks.push(part.value);
            got += part.value ? part.value.length : 0;
            var pct = Math.min(99, Math.round(got * 100 / total));
            if (!opts.quiet && pct >= shown + 10){ shown = pct; toast("핸드폰에 저장하는 중… " + pct + "%"); }
            return pump();
          });
        };
        return pump();
      });
    };
    OFF.busy[id] = grabOff({ headers: { Range: "bytes=0-" } }).catch(function(){ return grabOff({}); }).then(function(blob){
      if (!blob || !blob.size) throw new Error("empty");
      var rec = { id: id, title: t.title || t.name || "", artist: t.artist || t.channel || "",
        thumb: t.thumb || t.thumbnail || "", size: blob.size, mime: blob.type || "audio/mpeg",
        savedAt: Date.now(), blob: blob };
      return offPutRec(rec).then(function(){
        OFF.idx[id] = { id: id, title: rec.title, artist: rec.artist, size: rec.size, savedAt: rec.savedAt, mime: rec.mime };
        return true;
      });
    }).catch(function(){
      if (!opts.quiet) toast("저장하지 못했어요. 잠시 뒤 다시 해 주세요");
      return false;
    }).then(function(ok){
      delete OFF.busy[id];
      if (ok){
        if (!opts.quiet) toast("핸드폰에 저장했어요 · 데이터 없이 들을 수 있어요");
        offRefreshUI();
      }
      return ok;
    });
    return OFF.busy[id];
  }
  function offRemoveTrack(id){
    id = String(id);
    return offDelRec(id).then(function(){
      try { if (OFF.urls[id] && (!S.cur || String(S.cur.id) !== id)){ URL.revokeObjectURL(OFF.urls[id]); delete OFF.urls[id]; } } catch(e){}
      delete OFF.idx[id];
      offRefreshUI();
      toast("핸드폰에서 지웠어요");
    }).catch(function(){ toast("지우지 못했어요"); });
  }
  function offToggleCur(){
    if (!S.cur || S.cur.id == null){ toast("먼저 곡을 골라 주세요"); return; }
    if (offHas(S.cur.id)) offRemoveTrack(S.cur.id);
    else offSaveTrack(S.cur);
  }
  var _fDlHtml = null;
  function offSyncSaveBtn(){
    var on = !!(S.cur && offHas(S.cur.id));
    /* 261213: 관리자 모드가 아니면 다운로드 버튼을 안 보여요 */
    var _adm = adminMode();
    var _dlb = $("fDownload");
    if (_dlb) _dlb.style.display = _adm ? "" : "none";
    var b = $("fSave");
    if (b) b.style.display = _adm ? "" : "none";
    if (b){
      /* 261212-188: 다운로드 버튼 — 받기 전엔 내려받기 화살표, 받으면 체크 원 */
      b.innerHTML = on ? IC.dlDone : IC.dl;
      b.classList.toggle("on", on);
      b.title = on ? "다운로드됨 · 누르면 지워요" : "다운로드";
      b.setAttribute("aria-label", on ? "다운로드 취소" : "다운로드");
    }
    /* 261213: 아래 '저장' 버튼도 받으면 체크(✓)로 바꿔요 */
    var d = $("fDownload");
    if (d){
      if (_fDlHtml === null) _fDlHtml = d.innerHTML;
      if (on){ d.innerHTML = IC.dlDone + "받았어요"; d.classList.add("on"); }
      else { d.innerHTML = _fDlHtml; d.classList.remove("on"); }
    }
  }
  function offTrackObj(id){
    var m = OFF.idx[String(id)];
    if (!m) return null;
    return { id: m.id, title: m.title || "제목 없음", artist: m.artist || "", thumb: m.thumb || "" };
  }
  function offPlaySaved(id){
    var t = offTrackObj(id);
    if (!t){ toast("저장한 곡을 찾지 못했어요"); return; }
    var list = Object.keys(OFF.idx).map(function(k){ return offTrackObj(k); }).filter(Boolean);
    offCloseSheet();
    playTrack(t, list.length ? list : [t]);
    toast("핸드폰에 저장한 곡을 틀어요 · 데이터 없이 들을 수 있어요");
  }
  function offSheetHtml(){
    var ids = Object.keys(OFF.idx).sort(function(a, b){ return (+OFF.idx[b].savedAt || 0) - (+OFF.idx[a].savedAt || 0); });
    var h = '<div class="off-head"><b>핸드폰에 저장한 곡</b><span class="off-size">' + ids.length + "곡 · " + offMB(offBytes()) + '</span><button class="chip" data-off="close">닫기</button></div>';
    if (!ids.length){
      h += '<div class="empty" style="padding:16px 14px;line-height:1.6">아직 저장한 곡이 없어요.<br>곡을 튼 뒤 플레이어 위 저장 버튼을 누르면 지하철에서도 들을 수 있어요.</div>';
    }
    ids.forEach(function(id){
      var m = OFF.idx[id];
      h += '<div class="off-row"><div class="meta"><div class="tt">' + esc(m.title || "제목 없음") + '</div><div class="ss">' + esc(m.artist || "가수 미상") + " · " + offMB(+m.size || 0) + '</div></div><button class="chip" data-off="play" data-id="' + esc(id) + '">재생</button><button class="chip rm" data-off="rm" data-id="' + esc(id) + '">지우기</button></div>';
    });
    return h;
  }
  function offBindSheet(root){
    root.querySelectorAll("[data-off]").forEach(function(b){
      b.onclick = function(e){
        if (e && e.stopPropagation) e.stopPropagation();
        var a = b.dataset.off;
        if (a === "close"){ offCloseSheet(); return; }
        if (a === "play"){ offPlaySaved(b.dataset.id); return; }
        if (a === "rm") offRemoveTrack(b.dataset.id);
      };
    });
    root.onclick = function(e){ if (e.target === root) offCloseSheet(); };
  }
  function offRenderSheet(){
    var el = $("offSheet"); if (!el) return;
    el.innerHTML = '<div class="off-panel">' + offSheetHtml() + '</div>';
    offBindSheet(el);
  }
  function offOpenSheet(){
    if (!adminMode()){ toast("저장한 곡을 열 수 없어요"); return; }
    var el = $("offSheet");
    if (!el){ el = document.createElement("div"); el.id = "offSheet"; el.className = "off-sheet"; document.body.appendChild(el); }
    offRenderSheet();
    el.classList.add("open");
  }
  function offCloseSheet(){ var el = $("offSheet"); if (el) el.classList.remove("open"); }
  function offRefreshUI(){
    offSyncSaveBtn();
    var el = $("offSheet"); if (el && el.classList.contains("open")) offRenderSheet();
    var info = $("pgOffInfo"); if (info) info.textContent = offCount() + "곡 · " + offMB(offBytes());
  }

  /* 받은 곡 관리: 핸드폰에 받은 곡 목록을 보고, 안 듣는 곡은 지워요 */
  function refreshDlList(){
    var box = $("pgDlList");
    if (!box) return;
    offAllRecs().then(function(recs){
      var box2 = $("pgDlList");
      if (!box2) return;
      recs = (recs || []).slice().sort(function(a, b){ return (b.savedAt || 0) - (a.savedAt || 0); });
      if (!recs.length){
        box2.innerHTML = '<div class="empty" style="padding:8px 0">아직 받은 곡이 없어요. 곡을 틀 때 저장 버튼을 눌러 받으세요.</div>';
        return;
      }
      var total = 0;
      recs.forEach(function(r){ total += (+r.size || 0); });
      box2.innerHTML = '<div style="font-size:13.5px;color:var(--muted);margin-bottom:6px">받은 곡 ' + recs.length + '곡 · 총 ' + offMB(total) + '</div>' +
        recs.map(function(r){
          return '<div class="dl-row" style="display:flex;align-items:center;gap:8px;padding:7px 0;border-top:1px solid rgba(128,128,128,.14)">' +
            '<span style="flex:1;min-width:0"><span style="display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600">' + esc(cleanTitle(r.title || "노래") || r.title || "노래") + '</span>' +
            '<span style="display:block;font-size:13px;color:var(--muted)">' + esc(r.artist || "") + (r.size ? ' · ' + offMB(r.size) : '') + '</span></span>' +
            '<button class="mini-btn" data-act="dl-del" data-id="' + esc(String(r.id)) + '">지우기</button></div>';
        }).join("");
    }).catch(function(){
      var box3 = $("pgDlList");
      if (box3) box3.innerHTML = '<div class="empty" style="padding:8px 0">받은 곡을 불러오지 못했어요.</div>';
    });
  }
  function dlDeleteTrack(id){
    if (id == null) return;
    offDelRec(id).then(function(){
      delete OFF.idx[String(id)];
      try { var u = OFF.urls[String(id)]; if (u) URL.revokeObjectURL(u); } catch(e){}
      delete OFF.urls[String(id)];
      offRefreshUI();
      refreshDlList();
      toast("받은 곡을 지웠어요");
    }).catch(function(){ toast("지우지 못했어요. 다시 눌러 주세요"); });
  }
  function offSaveMany(list, label){
    /* 261213: 목록 저장은 관리자 모드에서만 돼요 */
    if (!adminMode()){ toast("지금은 목록을 저장할 수 없어요"); return; }
    list = (list || []).filter(function(t){ return t && t.id != null && !offHas(t.id) && !t.chart && !t.isYt && !t.videoId; });
    if (!list.length){ toast("저장할 새 곡이 없어요"); return; }
    var done = 0, fail = 0;
    var step = function(i){
      if (i >= list.length){
        toast((label || "목록") + " " + done + "곡을 저장했어요" + (fail ? " (" + fail + "곡은 실패)" : ""));
        return;
      }
      /* 261221-MD0035B: 한 곡이 동기로 던지거나 약속이 거부돼도 실패로 세고 다음 곡으로 넘어가요 */
      var _p; try { _p = offSaveTrack(list[i], { quiet: true }); } catch(e){ _p = Promise.resolve(false); }
      Promise.resolve(_p).then(function(ok){ if (ok) done++; else fail++; step(i + 1); }, function(){ fail++; step(i + 1); });
    };
    toast(list.length + "곡 저장을 시작했어요. 화면을 켜 둬 주세요");
    step(0);
  }
  function offInit(){
    offAllRecs().then(function(recs){
      (recs || []).forEach(function(r){
        if (r && r.id != null){
          OFF.idx[String(r.id)] = { id: String(r.id), title: r.title, artist: r.artist, size: r.size, savedAt: r.savedAt, mime: r.mime };
        }
      });
      offRefreshUI();
      try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(function(){}); } catch(e){}
    }).catch(function(){});
  }

  /* ---------- 시간대 자동 재생 ---------- */
  var SCHED_KEYS = [
    { k: "calm", n: "잔잔한 곡" }, { k: "exciting", n: "신나는 곡" },
    { k: "focus", n: "집중" }, { k: "workout", n: "운동" },
    { k: "liked", n: "좋아요한 곡" }, { k: "lib", n: "내 음악 전곡" }
  ];
  function schedAll(){ /* 261221-MD0061A */
    try {
      var v = JSON.parse(localStorage.getItem("mw_sched_v1") || "[]");
      return Array.isArray(v) ? v.filter(function(r){ if (!r || typeof r !== "object" || Array.isArray(r)) return false; if (!((typeof r.id === "string" && r.id.trim()) || (typeof r.id === "number" && isFinite(r.id)))) return false; if (typeof r.at !== "string" || !/^([01]\d|2[0-3]):[0-5]\d$/.test(r.at)) r.at = "07:00"; return true; }) : []; // 261220-MD1931B /* 261221-MD0061A 없는 시각은 기본 시각으로 되돌려요 */
    } catch(e){ return []; }
  }
  function schedSave(l){ try { localStorage.setItem("mw_sched_v1", JSON.stringify(l)); return true; } catch(e){ return false; } }
  function schedGet(id){
    var l = schedAll();
    for (var i = 0; i < l.length; i++){ if (String(l[i].id) === String(id)) return l[i]; }
    return null;
  }
  function schedPatch(id, patch){
    var l = schedAll();
    l.forEach(function(r){ if (String(r.id) === String(id)){ for (var k in patch){ if (Object.prototype.hasOwnProperty.call(patch, k)) r[k] = patch[k]; } } });
    schedSave(l);
  }
  function schedDel(id){ schedSave(schedAll().filter(function(r){ return String(r.id) !== String(id); })); }
  function schedAdd(){
    var l = schedAll();
    var rule = { id: "sc" + Date.now(), on: true, at: "07:00", src: "calm" };
    l.push(rule);
    if (schedSave(l) && schedGet(rule.id)) return rule;
    /* 261212-132: 저장 공간이 모자라 조용히 실패하던 문제 — 차트 임시저장을 비우고 한 번 더 시도해요 */
    try {
      var ks = [];
      for (var i = 0; i < localStorage.length; i++){ var k = localStorage.key(i); if (k && (k.indexOf("mw_chart_") === 0 || k.indexOf("mw_prefetch_") === 0)) ks.push(k); }
      ks.forEach(function(k){ localStorage.removeItem(k); });
    } catch(e){}
    if (schedSave(l) && schedGet(rule.id)) return rule;
    return null;
  }
  function schedSrcName(rule){
    var src = String((rule && rule.src) || "lib"); // 261220-MD1931B
    if (src.indexOf("list:") === 0){ var L = myListById(src.slice(5)); return (L && L.name != null) ? String(L.name) : "내 목록"; } // 261220-MD1931B
    for (var i = 0; i < SCHED_KEYS.length; i++){ if (SCHED_KEYS[i].k === src) return SCHED_KEYS[i].n; }
    return "내 음악";
  }
  function schedTracks(rule){
    var src = String((rule && rule.src) || "lib"); // 261220-MD1931B
    if (src.indexOf("list:") === 0){ var L = myListById(src.slice(5)); return (L && Array.isArray(L.tracks)) ? L.tracks.slice() : []; } // 261220-MD1931B
    if (src === "liked") return Array.isArray(S.liked) ? S.liked.slice() : []; // 261220-MD1931B
    if (src === "lib"){ var _lib = myLibrary(); return Array.isArray(_lib) ? _lib : []; } // 261220-MD1931B
    var mixes = buildMixes();
    return (mixes && Array.isArray(mixes[src])) ? mixes[src].slice() : []; // 261220-MD1931B
  }
  var _schedDone = {}; /* 261221-MD0055A 울린 규칙은 날짜·규칙별로 각각 기억해요 */
  function schedFire(rule){
    var list = shuffled(schedTracks(rule));
    if (!list.length){ toast("시간대 자동 재생: " + schedSrcName(rule) + "에 곡이 아직 없어요"); return; }
    playTrack(list[0], list);
    toast(rule.at + " " + schedSrcName(rule) + "을(를) 틀어요");
    setTimeout(function(){
      try { if (S.cur && !S.videoMode && aud.paused) toast("시간대 곡이 준비됐어요. 재생 버튼을 한 번 눌러 주세요"); } catch(e){}
    }, 6000);
  }
  function schedTick(){
    var now = new Date();
    var hm = (now.getHours() < 10 ? "0" : "") + now.getHours() + ":" + (now.getMinutes() < 10 ? "0" : "") + now.getMinutes();
    var day = todayStr(now);
    Object.keys(_schedDone).forEach(function(k){ if (k.indexOf(day + "|") !== 0) delete _schedDone[k]; }); /* 261221-MD0055A 지난 날짜 기억은 비워요 */
    schedAll().forEach(function(r){
      if (!r.on || r.at !== hm) return;
      var key = day + "|" + r.id;
      if (_schedDone[key]) return; /* 261221-MD0055A 같은 시각 규칙이 여럿이어도 각각 한 번만 울려요 */
      _schedDone[key] = 1;
      schedFire(r);
    });
  }
  function schedRowsHtml(){
    var l = schedAll();
    var h = "";
    l.forEach(function(r){
      var opts = SCHED_KEYS.map(function(o){ return '<option value="' + o.k + '"' + (r.src === o.k ? " selected" : "") + '>' + o.n + '</option>'; }).join("");
      (S.mylists || []).forEach(function(L){
        opts += '<option value="list:' + esc(L.id) + '"' + (r.src === ("list:" + L.id) ? " selected" : "") + '>' + esc(L.name) + '</option>';
      });
      h += '<div class="sched-row" data-sched="' + esc(r.id) + '">'
        + '<input type="time" value="' + esc(r.at || "07:00") + '" data-sched-at aria-label="시작 시간">'
        + '<select data-sched-src aria-label="틀 곡">' + opts + '</select>'
        + '<button class="set-toggle' + (r.on ? " on" : "") + '" data-sched-on aria-label="이 시간대 켜기/끄기"></button>'
        + '<button class="chip del" data-sched-del>삭제</button></div>';
    });
    h += '<div class="sched-row" style="justify-content:space-between"><span style="font-size:13px;font-weight:700">'
      + (l.length ? l.length + "개 시간대" : "아직 정한 시간대가 없어요") + '</span>'
      + '<button class="chip" id="pgSchedAdd">+ 시간대 추가</button></div>';
    h += '<div class="sched-note">정한 시간이 되면 그 분위기의 곡을 셔플로 틀어요. 핸드폰이 화면을 잠그거나 브라우저가 소리를 막으면, 화면에 뜨는 재생 버튼을 한 번 눌러 주세요.</div>';
    return h;
  }
  function schedBoot(){
    setTimeout(schedTick, 4000);
    setInterval(schedTick, 20000);
    document.addEventListener("visibilitychange", function(){ if (!document.hidden) schedTick(); });
  }
  /* ================= AP082 끝 ================= */

  function settingsPageHtml(){
    var st = eqState();
    var ap = autoplayOn();
    var pf = true; try { pf = localStorage.getItem("mw_prefetch_on") !== "0"; } catch(e){}
    /* 261212-172 */
    var asy = true; try { asy = localStorage.getItem("mw_autosync") !== "0"; } catch(e){}
    var lsz = "m"; try { lsz = localStorage.getItem("mw_lyr_size") || "m"; } catch(e){}
    if (["s", "m", "l"].indexOf(lsz) < 0) lsz = "m";
    var fontId = appFontCurrent();
    var adm = adminMode(); /* 261213-1045: 다운로드 화면은 관리자 모드에서만 보여요 */
    var libN = 0, plN = 0;
    try { var _d = (S.data && typeof S.data === "object") ? S.data : {}; libN = ["upload","nas","youtube","chart"].reduce(function(a,k){ return a + (Array.isArray(_d[k]) ? _d[k].length : 0); }, 0); } catch(e){} // 261220-MD1931B
    try { plN = Array.isArray(S.playlist) ? S.playlist.length : 0; } catch(e){} // 261220-MD1931B
    var h = '<div class="set-page"><div class="set-head" style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;"><h2 style="margin:0;">설정</h2><button type="button" class="mini-btn" id="pgSetClose" aria-label="설정 닫기">‹ 닫기</button></div>';
    h += '<div class="set-sec">소리</div><div class="set-card">';
    h += '<div class="set-prow"><span>이퀄라이저<span class="sub">저음·고음을 조절해요. 켜면 지금 틀고 있는 곡부터 바로 적용돼요</span></span><button class="set-toggle' + (st.on ? " on" : "") + '" id="pgEqToggle" aria-label="이퀄라이저 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>자동으로 맞추기<span class="sub">곡 장르에 맞게 프리셋을 알아서 골라요</span></span><button class="set-toggle' + (st.auto ? " on" : "") + '" id="pgEqAutoToggle" aria-label="자동으로 맞추기 켜기/끄기"></button></div>';
    h += '<div class="eq-presets">' + Object.keys(EQ_PRESETS).map(function(n){ return '<button class="chip' + (st.preset === n ? " on" : "") + '" data-eq-preset="' + n + '">' + n + '</button>'; }).join("") + '</div>';
    h += EQ_BANDS.map(function(b, i){
      return '<div class="eq-band"><label>' + b.name + '<span>' + b.sub + '</span></label>' +
        '<input type="range" min="-12" max="12" step="1" value="' + st.gains[i] + '" data-eq-band="' + i + '" aria-label="' + b.name + '">' +
        '<b data-eq-val="' + i + '">' + (st.gains[i] > 0 ? "+" : "") + st.gains[i] + 'dB</b></div>';
    }).join("");
    h += '<div class="eq-note">이퀄라이저는 이 기기에서만 적용돼요. (이어폰·스피커마다 다르게 들릴 수 있어요.) 켜면 다른 앱으로 전환할 때 소리가 멈출 수 있어요.</div>';
    h += '<div class="set-prow"><span>기본 볼륨<span class="sub">앱을 켤 때 볼륨이에요</span></span><span class="ctl"><input type="range" id="pgVol" min="0" max="100" value="' + Math.round(S.vol * 100) + '" style="width:130px;accent-color:var(--play-bg)" aria-label="기본 볼륨"><b id="pgVolVal" style="font-size:13.5px;color:var(--muted);min-width:34px;text-align:right">' + Math.round(S.vol * 100) + '%</b></span></div>';
    h += '<div class="set-prow"><span>재생 속도<span class="sub">곡을 틀 때 기본 속도예요</span></span><span class="ctl seg" id="pgRate">' + [0.8, 1, 1.25].map(function(r){ return '<button data-rate="' + r + '" class="' + (S.rate === r ? "on" : "") + '">' + (r === 1 ? "1.0" : String(r)) + 'x</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>크로스페이드(이어듣기)<span class="sub">곡이 바뀔 때 정한 시간만큼 겹쳐서 이어 들어요</span></span><button class="set-toggle' + (S.xfade ? " on" : "") + '" id="pgXfadeToggle" aria-label="크로스페이드 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>크로스페이드 시간<span class="sub">곡이 바뀔 때 겹치는 길이예요</span></span><span class="ctl seg" id="pgFadeMs">' + [[1000, "1초"], [3000, "3초"], [5000, "5초"]].map(function(p){ return '<button data-fade="' + p[0] + '" class="' + (FADE_MS === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>음질<span class="sub">데이터를 아끼고 싶으면 낮춰요. 바꾸면 다음 곡부터 그 음질로 들어요</span></span><span class="ctl seg" id="pgQuality">' + [["high", "높음"], ["normal", "보통"], ["low", "낮음"]].map(function(p){ return '<button data-q="' + p[0] + '" class="' + (mwQ() === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>음량 정규화<span class="sub">곡마다 다른 소리 크기를 비슷하게 맞춰요</span></span><button class="set-toggle' + (mwNorm() === "1" ? " on" : "") + '" id="pgNormToggle" aria-label="음량 정규화 켜기/끄기"></button></div>';
    if (adm) h += '<div class="set-prow"><span>저장할 때 음질<span class="sub">핸드폰에 저장(오프라인)할 때 쓰는 음질이에요</span></span><span class="ctl seg" id="pgDlQuality">' + [["src", "그대로"], ["high", "높음"], ["normal", "보통"], ["low", "낮음"]].map(function(p){
      var cur = "src"; try { cur = localStorage.getItem("mw_dl_quality") || "src"; } catch(e){}
      return '<button data-dlq="' + p[0] + '" class="' + (cur === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '</div>';
    h += '<div class="set-sec">재생</div><div class="set-card">';
    h += '<div class="set-prow"><span>자동 재생<span class="sub">곡이 끝나면 다음 곡을 자동으로 틀어요</span></span><button class="set-toggle' + (ap ? " on" : "") + '" id="pgAutoplayToggle" aria-label="자동 재생 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>비슷한 곡 자동 재생<span class="sub">목록이 끝나면 AI가 비슷한 곡을 찾아 이어서 틀어요</span></span><button class="set-toggle' + (S.autoSimilar ? " on" : "") + '" id="pgSimilarToggle" aria-label="비슷한 곡 자동 재생 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>전주 자동 건너뛰기<span class="sub">전주가 긴 곡은 첫 가사 1초 전부터 틀어요</span></span><button class="set-toggle' + (introSkipOn() ? " on" : "") + '" id="pgIntroToggle" aria-label="전주 자동 건너뛰기 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>처음 소리 자동 싱크<span class="sub">가사가 노래보다 빠르면 싱크를 알아서 맞춰요</span></span><button class="set-toggle' + (asy ? " on" : "") + '" id="pgAutosyncToggle" aria-label="처음 소리 자동 싱크 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>수면 타이머<span class="sub">정한 시간이 지나면 멈춰요</span></span><span class="ctl seg" id="pgSleep">' + [["off", "끄기"], ["10", "10분"], ["20", "20분"], ["30", "30분"], ["60", "1시간"]].map(function(p){ var cur = (S.sleep.mode ? String(S.sleep.mode) : "off"); return '<button data-sleep="' + p[0] + '" class="' + (cur === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>반복<span class="sub">한 곡만 반복하거나 목록 전체를 반복해요</span></span><span class="ctl seg" id="pgRepeat">' + [["off", "끄기"], ["one", "한 곡"], ["all", "전체"]].map(function(p){ return '<button data-rep="' + p[0] + '" class="' + ((S.repeat || "off") === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>셔플<span class="sub">담은 곡을 무작위 순서로 틀어요</span></span><button class="set-toggle' + (S.shuffle ? " on" : "") + '" id="pgShuffleToggle" aria-label="셔플 켜기/끄기"></button></div>';
    h += '</div>';
    h += '<div class="set-sec">가사 · 화면</div><div class="set-card">';
    h += '<div class="set-prow"><span>가사 보기<span class="sub">켜져 있으면 앨범을 눌렀을 때 가사가 나와요</span></span><button class="set-toggle' + (lyrOn ? " on" : "") + '" id="pgLyrToggle" aria-label="가사 보기 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>가사 글자 크기</span><span class="ctl seg" id="pgLyrSize">' + [["s", "작게"], ["m", "보통"], ["l", "크게"]].map(function(p){ return '<button data-size="' + p[0] + '" class="' + (lsz === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    var afsz = appFontSizeCurrent();
    var azm = appZoomCurrent();
    var azAuto = (azm === "auto");
    var azN = azAuto ? appZoomAutoCalc() : azm;
    var devm = devModeCurrent();
    h += '<div class="set-prow"><span>기기<span class="sub">PC와 모바일의 플레이어 크기·배율을 따로 저장해요</span></span><span class="ctl seg" id="pgDevMode">' + [["pc", "PC"], ["mobile", "모바일"]].map(function(p){ return '<button data-dev-mode="' + p[0] + '" class="' + (devm === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>전체앱 글씨 크기<span class="sub">앱 전체 글씨 크기를 조절해요</span></span><span class="ctl seg" id="pgAppFontSize">' + [["s", "작게"], ["m", "보통"], ["l", "크게"]].map(function(p){ return '<button data-app-fsize="' + p[0] + '" class="' + (afsz === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow" style="display:block"><div style="display:flex;align-items:center;justify-content:space-between;gap:8px"><span>화면 배율<span class="sub">화면 전체 비율을 80%~120%로 맞춰요. 자동 맞춤은 기기 화면에 꼭 맞춰요</span></span><span class="ctl" style="display:flex;align-items:center;gap:6px"><b id="pgAppZoomVal" style="font-size:calc(13px * var(--app-font-scale, 1));min-width:44px;text-align:right">' + (azAuto ? "자동 " : "") + azN + '%</b><button type="button" class="chip' + (azAuto ? " on" : "") + '" id="pgAppZoomAuto" aria-pressed="' + (azAuto ? "true" : "false") + '" style="font-size:calc(12.5px * var(--app-font-scale,1));min-height:32px;height:32px;padding:0 10px">자동 맞춤</button></span></div><div style="display:flex;align-items:center;gap:10px;margin-top:8px"><span style="font-size:calc(13.5px * var(--app-font-scale, 1));color:var(--muted)">80%</span><input type="range" id="pgAppZoom" min="80" max="120" step="1" value="' + azN + '" aria-label="화면 배율" style="flex:1;accent-color:var(--accent,#16a34a);height:28px;cursor:pointer"><span style="font-size:calc(13.5px * var(--app-font-scale, 1));color:var(--muted)">120%</span></div></div>';
    h += '<div class="set-prow" style="display:block"><span>한글 글꼴<span class="sub wrap">미리보기를 눌러 선택해요. 선택 즉시 앱 전체에 적용되고 이 브라우저에 저장돼요.</span></span>';
    h += '<div class="font-options" role="group" aria-label="한글 글꼴 선택">';
    h += APP_FONT_OPTIONS.map(function(f){
      var selected = fontId === f.id;
      return '<button type="button" class="font-option' + (selected ? " on" : "") + '" data-app-font="' + f.id + '" aria-pressed="' + (selected ? "true" : "false") + '" aria-label="' + f.name + ' 글꼴 선택">' +
        '<span class="font-option-sample" style="font-family:' + f.stack + '">가나다라마바사<br>음악앱 미리보기</span>' +
        '<span class="font-option-label">' + f.name + '</span></button>';
    }).join("");
    h += '</div></div>';
    var _dsg = "claude"; try { _dsg = localStorage.getItem("mw_design") || "claude"; } catch(e){}
    h += '<div class="set-prow"><span>디자인 종류<span class="sub">화면 분위기를 골라요. 고르면 바로 바뀌고 이 기기에 저장돼요</span></span><span class="ctl seg" id="pgDesign">' + [["claude","클로드형"],["light","밝은형"],["dark","어두운형"],["glass","유리형"],["minimal","최소형"]].map(function(p){ return '<button data-design="' + p[0] + '" class="' + (_dsg === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>플레이어 테마<span class="sub">애플뮤직·수노·멜론풍 미리보기를 보고 골라요</span></span><button class="chip" id="pgPlayerTheme">테마 고르기</button></div>';
    h += '<div class="set-prow"><span>밝기<span class="sub">자동은 핸드폰 설정을 따라가요</span></span><span class="ctl seg" id="pgTheme">' + [["auto", "자동"], ["light", "밝게"], ["dark", "어둡게"]].map(function(p){ return '<button data-theme="' + p[0] + '" class="' + (themeMode === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>가사만 보기<span class="sub">가사를 크게 보고 아래 버튼을 숨겨요</span></span><button class="chip" id="pgLyrFocusRow">가사만 보기 열기</button></div>';
    var _sw = true; try { _sw = localStorage.getItem("app_swipe") !== "0"; } catch(e){}
    h += '<div class="set-prow"><span>손가락으로 넘기기<span class="sub">좌우로 밀어 이전·다음 곡이나 화면을 넘겨요</span></span><button class="set-toggle' + (_sw ? " on" : "") + '" id="pgSwipeToggle" aria-label="손가락으로 넘기기 켜기/끄기"></button></div>';
    h += '</div>';
    h += '<div class="set-sec">홈 화면</div><div class="set-card">';
    h += '<div class="set-prow"><span>홈 카드<span class="sub">홈 맨 위에 뭘 보여줄지 골라요. 바꾸면 바로 적용돼요</span></span><span class="ctl seg" id="pgHomeHero">' + [["chart", "오늘 1위"], ["reco", "추천 1위"], ["playlist", "내 재생목록"]].map(function(p){ return '<button data-home-hero="' + p[0] + '" class="' + (homeHeroMode() === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '<div class="set-prow"><span>TOP 30 구성<span class="sub">홈 TOP 30을 어떤 곡으로 채울지 골라요</span></span><span class="ctl seg" id="pgTop30">' + [["chart", "오늘 차트"], ["reco", "추천"], ["playlist", "내 재생목록"], ["liked", "좋아요"], ["frequent", "자주 들은 곡"]].map(function(p){ return '<button data-top30="' + p[0] + '" class="' + (top30Mode() === p[0] ? "on" : "") + '">' + p[1] + '</button>'; }).join("") + '</span></div>';
    h += '</div>';
    h += '<div class="set-sec">데이터 · 저장</div><div class="set-card">';
    if (adm) h += '<div class="set-prow" style="display:block"><span>다운로드 폴더<span class="sub wrap" id="pgDlDirSub">곡을 내려받을 때 저장할 폴더를 골라요. 파일 이름은 자동으로 "가수 - 제목"으로 맞춰져요</span></span><div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:8px;flex-wrap:wrap"><b id="pgDlDirName" style="font-size:13px;color:var(--text)">기본 다운로드 폴더</b><div class="chips" style="margin:0"><button class="chip" id="pgDlDirPick">폴더 고르기</button><button class="chip" id="pgDlDirClear" style="display:none">기본으로</button></div></div></div>';
    h += '<div class="set-prow"><span>차트 미리 받기<span class="sub">오늘 1위 곡을 미리 받아둬서 누르면 바로 틀어요</span></span><button class="set-toggle' + (pf ? " on" : "") + '" id="pgPrefetchToggle" aria-label="차트 미리 받기 켜기/끄기"></button></div>';
    if (adm) h += '<div class="set-prow"><span>와이파이에서만 받기<span class="sub">모바일 데이터를 아끼려고 와이파이일 때만 곡을 저장해요</span></span><button class="set-toggle' + (wifiOnly() ? " on" : "") + '" id="pgWifiOnlyToggle" aria-label="와이파이에서만 받기 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>데이터 절약<span class="sub">켜면 영상 모드를 끄고 음원만 틀어요. 데이터를 아낄 때 좋아요</span></span><button class="set-toggle' + (dataSaveOn() ? " on" : "") + '" id="pgDataSaveToggle" aria-label="데이터 절약 켜기/끄기"></button></div>';
    h += '<div class="set-prow"><span>데이터 사용량<span class="sub">브라우저가 알려주는 연결 정보예요</span></span><span class="ctl"><b class="off-size" id="pgDataInfo">' + dataUsageText() + '</b></span></div>';
    if (adm) h += '<div class="set-prow"><span>핸드폰에 저장<span class="sub">데이터가 안 될 때 들을 수 있게 곡을 핸드폰에 받아둬요. 지금 튼 곡은 플레이어 위 저장 버튼으로 담아요</span></span><span class="ctl"><b class="off-size" id="pgOffInfo">' + offCount() + '곡 · ' + offMB(offBytes()) + '</b></span></div>';
    if (adm) h += '<div class="set-prow" style="display:block"><span>받은 곡 관리<span class="sub">핸드폰에 받은 곡을 보고, 안 듣는 곡은 지울 수 있어요</span></span><div id="pgDlList" style="margin-top:8px"><div class="empty" style="padding:8px 0">받은 곡을 불러오는 중이에요…</div></div></div>';
    if (adm) h += '<div class="set-prow" style="display:block"><div class="chips" style="margin:0"><button class="chip" id="pgOffSheet">저장한 곡 보기</button><button class="chip" id="pgOffQueue">지금 목록 저장</button></div></div>';
    if (adm) h += '<div class="set-prow" style="display:block"><span>저장 공간</span><div class="cache-box" id="pgCacheBox" style="margin:8px 0 0">저장 공간을 확인하는 중이에요…</div><div style="margin-top:8px;text-align:right"><button class="chip" id="pgClearCache">저장 정리하기</button></div></div>';
    h += '</div>';
    if (adm) h += '<div class="set-sec">시간대 자동 재생</div><div class="set-card" id="pgSchedCard">' + schedRowsHtml() + '</div>';
    if (adm || (typeof hasAdminParam === "function" && hasAdminParam())){
      h += '<div class="set-sec">공유 안전 · 내 데이터</div><div class="set-card">';
      h += '<div class="set-prow"><span>관리자 모드<span class="sub wrap">켜야 다운로드·고급 관리 기능을 쓸 수 있어요</span></span><button class="set-toggle' + (adminMode() ? " on" : "") + '" id="pgAdminToggle" aria-label="관리자 모드 켜기/끄기"></button></div>';
      if (adm) h += '<div class="set-prow" style="display:block"><span>내 음악 데이터 백업<span class="sub wrap">좋아요·목록·기록을 파일 하나로 저장해요 · ' + lastBackupText() + '</span></span><div class="chips" style="margin:8px 0 0;display:flex;flex-direction:column;align-items:stretch;gap:6px"><button class="chip" id="pgBackupSave" style="justify-content:center">내 음악 데이터 백업 (JSON 저장)</button><button class="chip" id="pgBackupLoad" style="justify-content:center">백업 파일로 복원</button></div><input type="file" id="pgBackupFile" accept="application/json,.json" style="display:none"></div>';
      h += '</div>';
    }
    h += '<div class="set-sec">앱 정보</div><div class="set-card">';
    if (adm) h += '<div class="set-prow"><span>내 라이브러리<span class="sub">보관 곡 · 재생목록</span></span><span style="font-size:13px;color:var(--muted)">' + libN + '곡 · 플리 ' + plN + '곡</span></div>';
    if (adm) h += '<div class="set-prow"><span>설정 초기화<span class="sub">모든 설정을 처음 상태로 돌려요. (곡·플리는 그대로예요)</span></span><button class="chip" id="pgReset">초기화</button></div>';
    h += '<div class="set-prow" style="display:block"><span>업데이트 내역<span class="sub wrap">음악앱이 언제 어떻게 바뀌었는지 날짜별로 볼 수 있어요</span></span><div class="chips" style="margin:8px 0 0"><button class="chip" id="pgChangelog">업데이트 내역 보기</button></div></div>';
    h += '</div>';
    if (adm) { h += '<div class="set-sec">만들어주세요</div><div class="set-card">';
    h += '<div class="set-prow" style="display:block"><span>무엇을 만들어 드릴까요?<span class="sub wrap">원하는 기능·노래·고칠 점을 적어 주세요. 팀이 검토하고 만들어요</span></span>'
      + '<div class="chips" style="margin:8px 0" id="pgReqCats">'
      + '<button class="chip on" data-req-cat="기능">기능 만들기</button>'
      + '<button class="chip" data-req-cat="노래">노래 넣어주기</button>'
      + '<button class="chip" data-req-cat="고치기">고쳐주기</button>'
      + '<button class="chip" data-req-cat="기타">기타</button></div>'
      + '<textarea id="pgReqText" rows="3" placeholder="예) 이런 기능을 만들어줘, 이 노래를 넣어줘, 이걸 고쳐줘" style="width:100%;box-sizing:border-box;border:1px solid var(--line);border-radius:12px;background:var(--bg);color:var(--ink);padding:10px 12px;font-size:14px;font-family:inherit;resize:vertical"></textarea>'
      + '<div style="display:flex;gap:8px;margin-top:8px"><button class="chip on" id="pgReqSend" style="flex:1;justify-content:center">요청 보내기</button></div>'
      + '<div id="pgReqList" style="margin-top:10px"></div></div>';
    h += '</div>'; }
    h += '</div>';
    /* 261217-52: 설정 화면이 길어 맨 위까지 되돌려야 닫혔어요. 맨 아래에도 닫기 동선을 둡니다. */
    h += '<div class="set-foot" style="display:flex;justify-content:center;padding:14px 0 6px;"><button type="button" class="mini-btn" id="pgSetCloseBottom" aria-label="설정 닫기">\u2039 설정 닫고 돌아가기</button></div>';
    return h;
  }
  function syncEqSliders(){
    var st = eqState();
    document.querySelectorAll("[data-eq-band]").forEach(function(sl){
      var _eb = (typeof sl.dataset.eqBand === "string") ? sl.dataset.eqBand.trim() : ""; if (!/^\d+$/.test(_eb)) return; var i = Number(_eb); /* 261221-MD0066B 빈 이퀄라이저 순번이 0번 칸으로 둔갑하던 것 방지 */
      sl.value = st.gains[i];
      var b = document.querySelector('[data-eq-val="' + i + '"]');
      if (b) b.textContent = (st.gains[i] > 0 ? "+" : "") + st.gains[i] + "dB";
    });
    document.querySelectorAll("[data-eq-preset]").forEach(function(c){ c.classList.toggle("on", c.dataset.eqPreset === st.preset); });
  }
  var MW_CHANGELOG = [
  { date: "2026-12-19", items: [
    "세계 라디오를 넣었어요: 나라·장르·시대를 골라 앱을 나가지 않고 바로 듣고 채널을 바꿀 수 있어요",
    "1970s~2020s 시대별·장르별 탐색 카드로 그 시절 라디오와 노래를 이어서 들어 보세요",
    "실시간 TOP 100·추천 믹스 같은 구역 제목과 버튼 줄을 두 줄로 나눠 폰에서도 제목이 잘리지 않게 고쳤어요 (검색창 아래 여백도 넉넉하게)",
    "미니 플레이어 왼쪽 빨간 재생 표시가 아래 테두리에 잘리던 것을 곡 제목 옆으로 옮기고 아래 여백을 넉넉하게 했어요",
    "기본 화면을 애플뮤직처럼 어두운 유리 질감으로 되돌리고, 밝게 볼 때 버튼·칩 글자와 테두리를 또렷하게 했어요",
    "홈 실시간 TOP 100 곡마다 듣기 버튼 옆에 ⋮ 더보기를 바로 띄워 이상 신고·다음에 듣기를 한 번에 할 수 있어요"
  ]},
  { date: "2026-12-18", items: [
    "최근 들은 곡·좋아요·재생 횟수·지금 시간대(새벽·아침·오후·저녁)를 함께 반영해 '나를 위한 추천 믹스'와 '바로 듣기' 맞춤 추천을 더 똑똑하게 다듬었어요",
    "다른 앱을 쓰다 돌아와도 노래가 끊기지 않아요: 이퀄라이저를 켜지 않았을 때는 기본 소리 그대로 틀어 백그라운드에서도 이어지고, 잠금 화면 재생 정보와 진행 막대도 계속 맞춰져요",
    "가사 줄이 넘어갈 때 지금 줄이 화면 가운데로 부드럽게 따라와요. 가사를 손으로 넘겨 보는 동안에는 잠시 양보해요",
    "재생 화면 배경이 앨범 커버 색에 맞춰 숨 쉬는 듯 천천히 빛나요 (동작 줄이기를 켜면 가만히 있어요)",
    "재생 화면을 세 칸으로 고정했어요: 위(뒤로·설정), 가운데(앨범·가사·영상), 아래(곡 정보·재생 버튼). 가사나 영상으로 바꿔도 곡 이름과 버튼이 사라지거나 밀리지 않아요",
    "화면 배율에 '자동 맞춤'을 넣었어요. 폰과 PC 화면 크기에 맞춰 알아서 꼭 맞게 보여줘요 (설정 > 가사·화면)",
    "PC에서 영상만 보기 중 영상 아래 탭은 마우스를 영상에 올리면 오른쪽에 떠올라요. 재생 버튼을 가리지 않아요",
    "화면을 옆으로 밀어도 가로로 넘치지 않게 고쳤어요 (사파리·모바일 포함)"
  ]},
  { date: "2026-12-17", items: [
    "글자 가독성을 고쳤어요: 디자인 종류와 밝기 설정이 어긋나면 아래 탭 글자가 안 보이던 것, 연하던 곡 태그와 검색 안내 글자를 또렷하게 했어요",
  ]},
  { date: "2026-12-16", items: [
    "하단 재생바에서 곡명과 가수가 한 줄씩 나뉘어 잘리지 않게 정리했어요. 긴 곡명·가수는 말줄임으로 줄이고, 재생 버튼 자리는 곡명 길이와 상관없이 움직이지 않아요",
    "한글 글꼴 선택지를 4개에서 9개로 늘렸어요 (나눔고딕·나눔명조·IBM Plex Sans KR·송명·함렛 추가). 글꼴을 바꾸면 재생바와 하단 탭 글자에도 그대로 적용돼요",
    "영상 3중 거르기: 제목에 곡·가수 이름이 없거나, 45초보다 짧거나 1시간보다 길거나, 예능·뉴스 채널 영상은 목록에서 빼요",
    "깨진 영상 자동 정리: 유튜브가 '없는 영상'이라고 답한 영상은 7일 동안 목록에 안 나와요",
    "영상 1클릭 교체: '같은 곡 N개 비교'에서 '이 영상으로'를 누르면 그 영상이 이 곡의 대표로 올라와요",
    "세로 영상은 세로 카드로 보여요 (세로직캠·Shorts)",
  ]},
  { date: "2026-12-15", items: [
    "글자와 버튼 비율을 맞췄어요. 제목과 본문, 버튼 글자를 줄이고 카드 여백을 좁혀 한 화면에 더 많이 들어와요",
    "화면 배율 기본값을 90%로 바꿨어요. 글자와 버튼이 조금 작게 보여 한 화면에 더 많이 들어와요. 설정에서 다시 바꿀 수 있어요",
  ]},
  { date: "2026-12-14", items: [
    ["영상만 보기", "영상만 보기를 누르면 가사창이 사라지고 영상이 가운데 크게 나와요. 다시 누르면 가사가 돌아와요"],
    ["가사 빨리 보기", "다음 곡 가사를 미리 받아 두고, 한 번 받은 가사는 저장해 뒀다가 바로 보여줘요"],
    ["보관 곡 섞기", "보관된 유튜브 곡 목록을 열 때마다 순서가 바뀌어 보여요"],
    ["소속사 더 보기", "영상 소속사 목록에 웨이크원·이담 등 자료에 붙은 소속사를 모두 올려요"]
  ]},
  { date: "2026-12-13", items: [
    ["새 앨범 알림", "좋아하는 가수의 새 앨범이 나오면 홈에 알려줘요. 매일 확인해요"],
    ["홈 카드 고르기", "설정에서 홈 맨 위 카드를 오늘 1위·추천 1위·내 재생목록 중 골라요. 추천 1위는 매일 다른 곡을 보여줘요"],
    ["들은 곡 자동 저장", "들은 곡이 내 재생목록에 자동으로 남아요"],
    ["영상에서도 가사", "영상 모드에서 영상 아래에 가사가 같이 나와요"],
    ["버튼 접기 고침", "화면 정리 모드에서도 '버튼 더 보기'를 누르면 추가 버튼이 나와요"],
    ["백업은 파일로만", "백업은 기기에 JSON 파일로 저장하고, 복원도 파일에서 해요"],
    "검색 결과에서 같은 곡인데 가수 이름 표기가 달라 따로 보이던 것을 하나로 묶었어요 (뉴진스·NewJeans, 방탄소년단·BTS·BANGTANTV, 에스파·aespa, 잔나비·JANNABI)",
    ["음질 고르기", "높음·보통·낮음 중 골라요. 낮추면 데이터를 아끼고 다음 곡부터 적용돼요"],
    ["음량 정규화", "곡마다 다른 소리 크기를 비슷하게 맞춰 줘요"],
    ["오프라인 음질", "핸드폰에 저장할 때 쓰는 음질도 따로 고를 수 있어요"],
    ["싱크 맞추기 이동", "가사 화면에서 '가사만 보기' 옆으로 옮겼어요. 누르면 조절 판이 바로 아래에 열려요"],
    ["플리 탭 합치기", "내가 만든 목록·좋아요·담은 곡을 내 음악에서 한 번에 봐요"],
    ["영상 모드 여백", "위 여백을 줄이고 영상을 크게 키웠어요"],
    ["버튼 접기", "영상 모드에서 버튼을 접으면 재생·이전·다음만 남아요"]
  ]},
  { date: "2026-12-12", items: [
    ["초기화 확인", "설정 '초기화'를 누르면 무엇이 지워지는지 먼저 물어봐요"],
    ["검색 바로 표시", "'찾는 중이에요'가 바로 뜨고 결과가 그 자리에서 보여요. 취소 버튼도 있어요"],
    ["새 목록 만들기", "홈에서 누르면 이름을 묻고 목록이 바로 생겨요"],
    ["반복 버튼 3단계", "꺼짐·한 곡·전체로 돌려 끌 수 있어요"],
    ["차트 오래 걸릴 때", "안내가 뜨고, 30초가 넘으면 끊고 '다시 불러오기' 버튼을 보여줘요"],
    ["시간대 추가", "설정 '시간대 추가'가 실제로 추가돼요. 안 되면 실패했다고 알려줘요"],
    ["'그때 1위' 반응", "누르면 바로 반응하고, 오래 걸리면 안내해요"],
    ["검색 중복 정리", "같은 곡은 하나로 묶고, 영화 클립과 긴 플레이리스트 영상은 뺐어요"],
    ["검색 제목 정리", "'공식' 꼬리말과 두 번 반복되는 제목을 정리했어요"],
    ["처음부터 재생", "노래를 틀면 처음(0:00)부터 나와요. 전주 건너뛰기는 설정에서 켜요"],
    ["영상 모드 실패 시", "검은 화면 대신 소리로 계속 들려줘요"],
    ["차트 자리 유지", "차트 소스·날짜를 바꿔도 새로고침되지 않고 보던 자리를 지켜요"],
    ["좋아요·플리 정리", "좋아요·내 플리·내 목록의 역할을 나누고 겹치는 버튼을 정리했어요"],
    ["'이어듣기' 이름", "기능마다 다르게 붙여 헷갈리지 않게 했어요"],
    ["'블라인드 시작' 버튼", "한 줄로 나오고, 정답 본 뒤 '다음 문제'로 넘어가요"],
    ["업데이트 내역 추가", "설정에 '업데이트 내역'을 넣었어요"]
  ]},
  { date: "2026-12-11", items: [
    ["파일로 저장", "노래를 휴대폰·PC에 파일로 저장할 수 있어요 (가수-제목 이름으로 저장)"],
    ["차트 곡 다운로드", "차트 곡 다운로드가 안 되던 문제를 고쳤어요"],
    ["다운로드 버튼 통일", "오프라인 저장과 파일 저장이 헷갈리지 않게 하나로 통일했어요"],
    ["차트 날짜 버튼", "한 줄로 정리했어요"],
    ["가사 싱크 조절", "±0.5초까지 곡마다 맞출 수 있어요"],
    ["가사만 크게 보기", "가사만 크게 보는 모드를 넣었어요"],
    ["가수 앨범 넘기기", "가수 검색에서 앨범을 옆으로 넘겨 볼 수 있어요"],
    ["안전잠금·백업", "지인과 함께 써도 실수로 지워지지 않게 안전잠금과 백업·복원을 넣었어요"],
    ["모듈 나누기", "음악앱을 기능별 모듈로 나눠 여러 사람이 동시에 고칠 수 있게 했어요"],
    ["TOP 30 앨범 넘기기", "홈 TOP 30 앨범 넘기기 버튼을 깔끔하게 다듬었어요"]
  ]}
];
function mwChangelogData(){
    try { if (typeof MW_CHANGELOG !== "undefined" && MW_CHANGELOG && MW_CHANGELOG.length) return MW_CHANGELOG; } catch(e){}
    return [];
  }
  function changelogHtml(){
    var list = mwChangelogData();
    if (!list.length) return '<div class="empty">아직 기록이 없어요.</div>';
    var h = "";
    var _isAdm = (typeof adminMode === "function" && adminMode());
    var _hideRe = /서버|NAS|yt-dlp|캐시|백업|관리자|보관된 유튜브|보관 곡|오프라인|다운로드/;
    for (var i = 0; i < list.length; i++){
      var v = list[i];
      var rows = [];
      for (var k = 0; k < v.items.length; k++){
        var it = v.items[k];
        var _ct = Array.isArray(it) ? it[0] : it;
        var _cd = Array.isArray(it) ? (it[1] || "") : "";
        if (!_isAdm && (_hideRe.test(String(_ct)) || _hideRe.test(String(_cd)))) continue;
        rows.push('<div class="cl-item"><div class="cl-title">' + esc(_ct) + '</div>' + (_cd ? '<div class="cl-desc">' + esc(_cd) + '</div>' : '') + '</div>');
      }
      if (!rows.length) continue;
      h += '<div class="cl-date">' + esc(v.date) + (i === 0 ? ' <span class="cl-new">최신</span>' : '') + '</div>';
      h += '<div class="cl-card">' + rows.join("") + '</div>';
    }
    return h;
  }
  function openChangelog(){
    var sh = $("changelogSheet"), bd = $("changelogBody");
    if (!sh || !bd) return;
    bd.innerHTML = changelogHtml();
    sh.classList.add("open");
    try { bd.scrollTop = 0; } catch(e){}
  }
  function closeChangelog(){
    var sh = $("changelogSheet");
    if (sh) sh.classList.remove("open");
  }
  function bindSettingsPage(){
    if (S.tab !== "settings") return;
    var v = $("view"); if (!v) return;
    refreshDlList();
    function tog(id, fn){ var el = $(id); if (el) el.onclick = fn; }
    tog("pgSetClose", closeSettings);
    tog("pgSetCloseBottom", closeSettings);
    (function(){ var si = $("setIntroToggle"); if (si) si.classList.toggle("on", introSkipOn()); })();
    tog("pgEqToggle", function(){
      var on = !eqState().on;
      if (!on){
        try { localStorage.setItem("mw_eq_on", "0"); } catch(e){}
        this.classList.toggle("on", false);
        eqFlatten(); toast(eqBuilt ? "이퀄라이저를 껐어요 · 원음대로 완전히 되돌리려면 새로고침해 주세요" : "이퀄라이저를 껐어요");
        return;
      }
      var r = eqTurnOn(true);
      if (r === "ok"){ toast("이퀄라이저를 켰어요"); }
      else if (r === "deferred"){ toast("받는 게 끝나면 이퀄라이저가 적용돼요"); }
      else {
        try { localStorage.setItem("mw_eq_on", "0"); } catch(e){}
        this.classList.toggle("on", false);
        toast("이 기기에서는 이퀄라이저가 안 돼요");
      }
    });
    tog("pgEqAutoToggle", function(){
      var on = !eqState().auto;
      try { localStorage.setItem("mw_eq_auto", on ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", on);
      if (on && S.cur){ try { eqAutoPick(S.cur); } catch(e){} syncEqSliders(); }
      toast(on ? "곡에 맞게 자동으로 맞출게요" : "자동 맞추기를 껐어요");
    });
    v.querySelectorAll("[data-eq-preset]").forEach(function(c){
      c.onclick = function(){ eqSetPreset(c.dataset.eqPreset, true); syncEqSliders(); toast("이퀄라이저: " + c.dataset.eqPreset); };
    });
    v.querySelectorAll("[data-eq-band]").forEach(function(sl){
      sl.addEventListener("input", function(){
        var _eb2 = (typeof sl.dataset.eqBand === "string") ? sl.dataset.eqBand.trim() : ""; if (!/^\d+$/.test(_eb2)) return; var i = Number(_eb2); /* 261221-MD0066B */
        var _gv = (typeof sl.value === "string") ? sl.value.trim() : ""; if (!/^-?\d+$/.test(_gv) || Number(_gv) < -12 || Number(_gv) > 12) return; var st = eqState(); st.gains[i] = Number(_gv); /* 261221-MD0067A 빈 이퀄라이저 값이 0으로 저장되던 것 방지 */
        try { localStorage.setItem("mw_eq_gains", JSON.stringify(st.gains)); localStorage.setItem("mw_eq_preset", ""); } catch(e){}
        var b = document.querySelector('[data-eq-val="' + i + '"]');
        if (b) b.textContent = (Number(_gv) > 0 ? "+" : "") + Number(_gv) + "dB"; /* 261221-MD0067A */
        v.querySelectorAll("[data-eq-preset]").forEach(function(x){ x.classList.remove("on"); });
        if (st.on) eqApplyGains(); else eqTurnOn(false);
      });
    });
    var pv = $("pgVol");
    if (pv) pv.addEventListener("input", function(){
      var _pv = (typeof this.value === "string") ? this.value.trim() : ""; if (!/^\d+$/.test(_pv) || Number(_pv) > 100) return; S.vol = Number(_pv) / 100; /* 261221-MD0067A 빈 볼륨값이 0으로 저장되던 것 방지 */
      try { localStorage.setItem("mw_vol_v1", String(S.vol)); } catch(e){}
      applyVol();
      var vv = $("pgVolVal"); if (vv) vv.textContent = Number(_pv) + "%";
    });
    v.querySelectorAll("#pgRate button").forEach(function(b){
      b.onclick = function(){
        var _rt = (typeof b.dataset.rate === "string") ? b.dataset.rate.trim() : ""; if (["0.8","1","1.25"].indexOf(_rt) < 0) return; S.rate = Number(_rt); /* 261221-MD0066B 빈 속도값이 0으로 저장되던 것 방지 */
        try { localStorage.setItem("mw_rate", String(S.rate)); } catch(e){}
        applyRate();
        v.querySelectorAll("#pgRate button").forEach(function(x){ x.classList.toggle("on", x === b); });
        var fr = $("fRate"); if (fr) fr.textContent = (S.rate === 1 ? "1.0" : String(S.rate)) + "x";
        toast("재생 속도 " + (S.rate === 1 ? "1.0" : String(S.rate)) + "x");
      };
    });
    tog("pgXfadeToggle", function(){
      S.xfade = !S.xfade;
      try { localStorage.setItem("mw_xfade", S.xfade ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", S.xfade);
      renderXfade();
      toast(S.xfade ? ("크로스페이드 켜짐 · 곡이 바뀔 때 " + (FADE_MS / 1000) + "초간 겹쳐서 들어요") : "크로스페이드 꺼짐 · 곡이 바로 바뀌어요");
    });
    tog("pgAutoplayToggle", function(){
      var on = !autoplayOn();
      try { localStorage.setItem("mw_autoplay", on ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", on);
      toast(on ? "곡이 끝나면 다음 곡을 자동으로 틀어요" : "곡이 끝나면 멈춰요. 다음 곡은 직접 눌러 주세요");
    });
    tog("pgSimilarToggle", function(){
      S.autoSimilar = !S.autoSimilar;
      try { localStorage.setItem("mw_auto_similar", S.autoSimilar ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", S.autoSimilar);
      toast(S.autoSimilar ? "목록이 끝나면 비슷한 곡을 이어서 틀어요" : "비슷한 곡 자동 재생을 껐어요");
    });
    tog("pgIntroToggle", function(){
      var on = !introSkipOn();
      try { localStorage.setItem("mw_intro_skip", on ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", on);
      toast(on ? "전주 자동 건너뛰기를 켰어요" : "전주 자동 건너뛰기를 껐어요");
    });
    tog("pgAutosyncToggle", function(){
      var on = true; try { on = localStorage.getItem("mw_autosync") === "0"; } catch(e){}
      try { localStorage.setItem("mw_autosync", on ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", on);
      toast(on ? "처음 소리 자동 싱크를 켰어요" : "처음 소리 자동 싱크를 껐어요");
    });
    tog("pgLyrToggle", function(){
      lyrOn = !lyrOn;
      try { localStorage.setItem("mw_lyr_on", lyrOn ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", lyrOn);
      if (!lyrOn) closeLyrics();
      toast(lyrOn ? "가사 보기를 켰어요" : "가사 보기를 껐어요");
    });
    v.querySelectorAll("#pgLyrSize button").forEach(function(b){
      b.onclick = function(){
        try { localStorage.setItem("mw_lyr_size", b.dataset.size); } catch(e){}
        lyrSizeApply();
        v.querySelectorAll("#pgLyrSize button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast("가사 글자 크기를 바꿨어요");
      };
    });
    v.querySelectorAll("#pgAppFontSize button").forEach(function(b){
      b.onclick = function(){
        var sz = b.getAttribute("data-app-fsize");
        try { localStorage.setItem("mw_app_fsize", sz); } catch(e){}
        appFontSizeApply(sz);
        v.querySelectorAll("#pgAppFontSize button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast("전체 글씨 크기를 " + b.textContent + "로 바꿨어요");
      };
    });
    var zRng = v.querySelector("#pgAppZoom"), zVal = v.querySelector("#pgAppZoomVal"), zAutoBtn = v.querySelector("#pgAppZoomAuto");
    function zAutoBtnSet(on){ if (zAutoBtn){ zAutoBtn.classList.toggle("on", !!on); zAutoBtn.setAttribute("aria-pressed", on ? "true" : "false"); } }
    if (zRng){
      zRng.oninput = function(){
        var z = appZoomApply(zRng.value);
        if (zVal) zVal.textContent = z + "%";
        zAutoBtnSet(false);
        try { localStorage.setItem(devZoomKey(), String(z)); } catch(e){}
      };
      zRng.onchange = function(){
        var z = appZoomApply(zRng.value);
        if (zVal) zVal.textContent = z + "%";
        zAutoBtnSet(false);
        try { localStorage.setItem(devZoomKey(), String(z)); } catch(e){}
        toast("화면 배율을 " + z + "%로 바꿨어요");
      };
    }
    if (zAutoBtn){
      zAutoBtn.onclick = function(){
        try { localStorage.setItem(devZoomKey(), "auto"); } catch(e){}
        var z = appZoomApply("auto");
        if (zRng) zRng.value = z;
        if (zVal) zVal.textContent = "자동 " + z + "%";
        zAutoBtnSet(true);
        toast("화면 크기에 맞게 자동으로 맞췄어요 (" + z + "%)");
      };
    }
    v.querySelectorAll("#pgDevMode button").forEach(function(b){
      b.onclick = function(){
        var m = devModeSet(b.getAttribute("data-dev-mode"));
        var zc = appZoomCurrent();
        var z = appZoomApply(zc);
        var zr = v.querySelector("#pgAppZoom"), zv = v.querySelector("#pgAppZoomVal");
        if (zr) zr.value = z;
        if (zv) zv.textContent = (zc === "auto" ? "자동 " : "") + z + "%";
        zAutoBtnSet(zc === "auto");
        v.querySelectorAll("#pgDevMode button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast(m === "pc" ? "PC 화면으로 맞췄어요. PC용 플레이어·배율을 써요" : "모바일 화면으로 맞췄어요. 모바일용 플레이어·배율을 써요");
      };
    });
    v.querySelectorAll("#pgQuality button").forEach(function(b){
      b.onclick = function(){
        var q = b.getAttribute("data-q");
        try { localStorage.setItem("mw_quality", q); } catch(e){}
        v.querySelectorAll("#pgQuality button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast(q === "high" ? "음질을 높음(원본)으로 바꿨어요" : (q === "normal" ? "음질을 보통으로 바꿨어요. 다음 곡부터 적용돼요" : "음질을 낮음으로 바꿨어요. 데이터를 아껴요"));
        mwWarmNext();
      };
    });
    v.querySelectorAll("#pgHomeHero button").forEach(function(b){
      b.onclick = function(){
        var m = b.getAttribute("data-home-hero");
        try { localStorage.setItem("mw_home_hero", m); } catch(e){}
        v.querySelectorAll("#pgHomeHero button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast(m === "playlist" ? "홈 카드를 내 재생목록으로 바꿨어요" : (m === "reco" ? "홈 카드를 추천 1위로 바꿨어요. 매일 다른 곡을 보여줘요" : "홈 카드를 오늘 1위로 바꿨어요"));
        render();
      };
    });
    v.querySelectorAll("#pgTop30 button").forEach(function(b){
      b.onclick = function(){
        var m = b.getAttribute("data-top30");
        try { localStorage.setItem("mw_top30_mode", m); } catch(e){}
        v.querySelectorAll("#pgTop30 button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast("TOP 30 구성을 " + top30Label() + "으로 바꿨어요");
        render();
      };
    });
    var mwNormBtn = v.querySelector("#pgNormToggle");
    if (mwNormBtn){
      mwNormBtn.onclick = function(){
        var on = (mwNorm() !== "1");
        try { localStorage.setItem("mw_norm", on ? "1" : "0"); } catch(e){}
        mwNormBtn.classList.toggle("on", on);
        toast(on ? "음량 정규화를 켰어요. 곡마다 소리 크기를 비슷하게 맞춰요" : "음량 정규화를 껐어요");
      };
    }
    v.querySelectorAll("#pgDlQuality button").forEach(function(b){
      b.onclick = function(){
        try { localStorage.setItem("mw_dl_quality", b.getAttribute("data-dlq")); } catch(e){}
        v.querySelectorAll("#pgDlQuality button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast("저장할 때 음질을 바꿨어요");
      };
    });
    v.querySelectorAll("[data-app-font]").forEach(function(b){
      b.onclick = function(){
        var id = b.getAttribute("data-app-font");
        var valid = APP_FONT_OPTIONS.some(function(f){ return f.id === id; });
        if (!valid) return;
        var saved = false;
        try { localStorage.setItem("mw_app_font", id); saved = localStorage.getItem("mw_app_font") === id; } catch(e){}
        appFontApply(id);
        v.querySelectorAll("[data-app-font]").forEach(function(x){
          var active = x.getAttribute("data-app-font") === id;
          x.classList.toggle("on", active);
          x.setAttribute("aria-pressed", active ? "true" : "false");
        });
        toast(saved ? "글꼴을 저장하고 앱 전체에 적용했어요" : "글꼴은 적용했지만 기기에 저장하지 못했어요");
      };
    });
    v.querySelectorAll("#pgDesign button").forEach(function(b){
      b.onclick = function(){
        try { localStorage.setItem("mw_design", b.dataset.design); } catch(e){}
        applyTheme();
        v.querySelectorAll("#pgDesign button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast("디자인을 " + b.textContent + "으로 바꿨어요");
      };
    });
    v.querySelectorAll("#pgTheme button").forEach(function(b){
      b.onclick = function(){
        themeMode = b.dataset.theme;
        try { localStorage.setItem("mw_theme", themeMode); } catch(e){}
        applyTheme();
        v.querySelectorAll("#pgTheme button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast(themeMode === "auto" ? "밝기를 핸드폰 설정에 맞출게요" : (themeMode === "light" ? "밝은 화면으로 바꿨어요" : "어두운 화면으로 바꿨어요"));
      };
    });
    (function(){
      var sw = document.getElementById("pgSwipeToggle");
      if (!sw) return;
      sw.onclick = function(){
        var off = sw.classList.contains("on");
        if (window.AppShared && AppShared.settings && AppShared.settings.applySwipe) AppShared.settings.applySwipe(!off);
        else { try { localStorage.setItem("app_swipe", off ? "0" : "1"); } catch(e){} }
        sw.classList.toggle("on", !off);
        if (typeof toast === "function") toast(!off ? "손가락으로 넘기기를 켰어요" : "손가락으로 넘기기를 껐어요");
      };
    })();
    tog("pgPrefetchToggle", function(){
      var on = true; try { on = localStorage.getItem("mw_prefetch_on") === "0"; } catch(e){}
      try { localStorage.setItem("mw_prefetch_on", on ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", on);
      toast(on ? "차트 미리 받기를 켰어요" : "차트 미리 받기를 껐어요");
    });
    v.querySelectorAll("[data-sched]").forEach(function(row){
      var sid = row.dataset.sched;
      var atEl = row.querySelector("[data-sched-at]");
      var srcEl = row.querySelector("[data-sched-src]");
      var onEl = row.querySelector("[data-sched-on]");
      var delEl = row.querySelector("[data-sched-del]");
      if (atEl) atEl.addEventListener("change", function(){
        var v2 = atEl.value || "07:00";
        schedPatch(sid, { at: v2 });
        toast(v2 + "에 " + schedSrcName(schedGet(sid)) + "을(를) 틀어요");
        schedTick();
      });
      if (srcEl) srcEl.addEventListener("change", function(){
        schedPatch(sid, { src: srcEl.value });
        toast(schedSrcName(schedGet(sid)) + "(으)로 정했어요");
      });
      if (onEl) onEl.addEventListener("click", function(){
        var r = schedGet(sid) || {};
        var next = !r.on;
        schedPatch(sid, { on: next });
        onEl.classList.toggle("on", next);
        toast(next ? "이 시간대를 켰어요" : "이 시간대를 껐어요");
      });
      if (delEl) delEl.addEventListener("click", function(){
        schedDel(sid);
        render();
        toast("시간대를 지웠어요");
      });
    });
    var schedAddB = $("pgSchedAdd");
    if (schedAddB) schedAddB.onclick = function(){
      /* 261212-132: 실제로 저장됐는지 확인한 뒤 사실대로 알려요 */
      var added = schedAdd();
      render();
      if (added){
        toast("시간대를 추가했어요 (" + schedAll().length + "개). 시간과 곡을 정해 주세요");
      } else {
        toast("시간대를 추가하지 못했어요. 저장 공간이 부족해요. [저장 정리하기]를 눌러 주세요");
      }
    };
    dlDirRefreshUi();
    var dlPickB = $("pgDlDirPick");
    if (dlPickB) dlPickB.onclick = function(){ dlDirPick(); };
    var dlClrB = $("pgDlDirClear");
    if (dlClrB) dlClrB.onclick = function(){ dlDirClear().then(function(){ dlDirRefreshUi(); toast("기본 다운로드 폴더로 되돌렸어요"); }); };
    var offSheetB = $("pgOffSheet");
    if (offSheetB) offSheetB.onclick = function(){ offOpenSheet(); };
    var offQueueB = $("pgOffQueue");
    if (offQueueB) offQueueB.onclick = function(){
      var q = (Array.isArray(S.queue) && S.queue.length) ? S.queue : (Array.isArray(S.playlist) && S.playlist.length ? S.playlist : myLibrary()); // 261220-MD1931B
      offSaveMany(q, "지금 목록");
    };
    tog("pgAdminToggle", function(){
      if (adminMode()){
        setAdminMode(false);
        if (S.data) S.data.nas = [];
        adminLogoutServer();
        toast("관리자 모드를 껐어요.");
        render();
        try { offSyncSaveBtn(); } catch(e){}
        return;
      }
      askAdminPw(function(ok){
        if (!ok){ toast("비밀번호가 틀렸어요"); return; }
        setAdminMode(true);
        toast("관리자 모드를 켰어요.");
        var _alp=null; /* 261221-MD0027A 동기 오류여도 실패 길(render)로 가고 저장버튼 동기화도 이어져요 */
        try{ _alp=fetch(API + "/list"); }catch(e){ _alp=Promise.reject(e); }
        Promise.resolve(_alp).then(function(r){ return r.json(); }) /* 261221-MD0027A */.then(function(j){ if (!j || typeof j !== "object" || Array.isArray(j)) j = {}; S.data = { upload: Array.isArray(j.upload) ? j.upload : [], nas: Array.isArray(j.nas) ? j.nas : [], chart: Array.isArray(j.chart) ? j.chart : [], youtube: Array.isArray(j.youtube) ? j.youtube : [] }; render(); }).catch(function(){ render(); }); // 261220-MD1931B
        try { offSyncSaveBtn(); } catch(e){}
      });
    });
    tog("pgBackupSave", function(){ backupMyData(); });
    tog("pgBackupLoad", function(){ var fi = $("pgBackupFile"); if (fi) fi.click(); });
    var bkf = $("pgBackupFile");
    if (bkf) bkf.onchange = function(){ var f = this.files && this.files[0]; if (f) restoreMyData(f); this.value = ""; };
    tog("pgClearCache", function(){ clearChartCache(); });
    tog("pgChangelog", function(){ openChangelog(); });
    /* 261213: 만들어주세요 — 요청을 저장하고 목록으로 보여요  */
    var MW_REQ_KEY = "mw_requests_v1";
    var _reqCat = "기능";
    function reqLoad(){
      try { var a = JSON.parse(localStorage.getItem(MW_REQ_KEY) || "[]"); return Array.isArray(a) ? a : []; } catch(e){ return []; }
    }
    function reqSave(list){
      try { localStorage.setItem(MW_REQ_KEY, JSON.stringify(list.slice(0, 50))); } catch(e){}
    }
    function reqRenderList(){
      var el = $("pgReqList"); if (!el) return;
      var list = reqLoad();
      if (!list.length){ el.innerHTML = '<div style="font-size:13.5px;opacity:.65;line-height:1.6">아직 보낸 요청이 없어요.</div>'; return; }
      el.innerHTML = list.slice(0, 10).map(function(r){
        return '<div style="padding:8px 0;border-top:1px solid var(--line)"><b style="font-size:13px">' + esc(r.cat || "요청") + '</b> <span style="font-size:13px;opacity:.6">' + esc(r.date || "") + ' · ' + esc(r.status || "검토 전") + '</span><div style="font-size:13.5px;line-height:1.5;margin-top:2px">' + esc(r.text || "") + '</div></div>';
      }).join("");
    }
    function reqSend(){
      var ta = $("pgReqText");
      var v = ta ? String(ta.value || "").trim() : "";
      if (!v){ toast("요청 내용을 적어 주세요"); return; }
      var list = reqLoad();
      var d = new Date();
      var ds = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
      list.unshift({ cat: _reqCat, text: v.slice(0, 500), date: ds, status: "검토 전" });
      reqSave(list);
      if (ta) ta.value = "";
      reqRenderList();
      toast("요청을 보냈어요. 팀이 검토하고 만들게요");
    }
    (function(){
      var cats = $("pgReqCats");
      if (cats) cats.addEventListener("click", function(e){
        var b = e.target.closest ? e.target.closest("[data-req-cat]") : null;
        if (!b) return;
        _reqCat = b.getAttribute("data-req-cat") || "기능";
        cats.querySelectorAll("[data-req-cat]").forEach(function(x){ x.classList.toggle("on", x === b); });
      });
      tog("pgReqSend", function(){ reqSend(); });
      reqRenderList();
    })();
    (function(){ var clSh = $("changelogSheet");
      if (clSh && !clSh._clogBound){ clSh._clogBound = true;
        clSh.addEventListener("click", function(e){
          var t = e.target && e.target.closest ? e.target.closest("[data-clog]") : null;
          if (t){ e.stopPropagation(); closeChangelog(); }
        });
      }
    })();
    tog("pgReset", function(){
      /* 261212-127: 확인창 없이 바로 지워지고, 새로고침 뒤 홈이 빈 화면이 되던 문제 수정 */
      mwConfirm("설정을 초기화할까요?\n\n지워지는 것: 재생·가사·이퀄라이저·테마·볼륨 같은 설정값\n그대로 남는 것: 저장한 곡, 재생목록, 좋아요, 재생 기록", "초기화", function(){
      ["mw_lyr_on", "mw_intro_skip", "mw_rate", "mw_xfade", "mw_auto_similar", "mw_theme", "mw_design", "mw_vol_v1",
       "mw_eq_on", "mw_eq_auto", "mw_eq_preset", "mw_eq_gains", "mw_autoplay", "mw_prefetch_on",
       "mw_lyr_size", "mw_app_font", "mw_autosync", "mw_xfade_ms", "mw_shuffle", "mw_wifi_only", "mw_quality", "mw_norm", "mw_dl_quality"].forEach(function(k){ try { localStorage.removeItem(k); } catch(e){} });
      try { appFontApply(); } catch(e){}
      try { dlDirClear(); } catch(e){}
      toast("설정을 초기화했어요");
      /* 새로고침하면 홈 탭이 빈 화면으로 떨어져서, 설정 화면에 그대로 머물며 다시 그려요 */
      try { eqFlatten(); } catch(e){}
      try { applyVol(); } catch(e){}
      try { render(); } catch(e){}
      try { bindSettingsPage(); } catch(e){}
      });
    });
    /* ---- 261212-172: 설정창 기능 추가분 ---- */
    v.querySelectorAll("#pgFadeMs button").forEach(function(b){
      b.onclick = function(){
        var _fd = (typeof b.dataset.fade === "string") ? b.dataset.fade.trim() : ""; if (["1000","3000","5000"].indexOf(_fd) < 0) return; setFadeMs(Number(_fd)); /* 261221-MD0066B */
        v.querySelectorAll("#pgFadeMs button").forEach(function(x){ x.classList.toggle("on", x === b); });
      };
    });
    v.querySelectorAll("#pgSleep button").forEach(function(b){
      b.onclick = function(){
        var m = b.dataset.sleep;
        setSleep(m === "off" ? null : m);
        v.querySelectorAll("#pgSleep button").forEach(function(x){ x.classList.toggle("on", x === b); });
      };
    });
    v.querySelectorAll("#pgRepeat button").forEach(function(b){
      b.onclick = function(){
        S.repeat = b.dataset.rep;
        try { localStorage.setItem("mw_repeat", S.repeat); } catch(e){}
        renderRep();
        v.querySelectorAll("#pgRepeat button").forEach(function(x){ x.classList.toggle("on", x === b); });
        toast(S.repeat === "one" ? "한 곡 반복" : (S.repeat === "all" ? "전체 반복" : "반복 꺼짐"));
      };
    });
    tog("pgShuffleToggle", function(){
      S.shuffle = !S.shuffle;
      try { localStorage.setItem("mw_shuffle", S.shuffle ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", S.shuffle);
      var fb = $("fShuf"); if (fb) fb.classList.toggle("on", S.shuffle);
      toast(S.shuffle ? "셔플 켜짐" : "셔플 꺼짐");
    });
    tog("pgLyrFocusRow", function(){
      if (!S.cur){ toast("먼저 노래를 틀어 주세요"); return; }
      var f = $("full"); if (f) f.classList.add("open");
      try { ctlCleanSet(true); } catch(e){}
      try { if (typeof openLyrics === "function") openLyrics(); } catch(e){}
      try { if (typeof lyrFocusSet === "function") lyrFocusSet(true); } catch(e){}
    });
    tog("pgWifiOnlyToggle", function(){
      var on = !wifiOnly();
      try { localStorage.setItem("mw_wifi_only", on ? "1" : "0"); } catch(e){}
      this.classList.toggle("on", on);
      toast(on ? "와이파이일 때만 받아요" : "모바일 데이터로도 받아요");
    });
    tog("pgDataSaveToggle", function(){
      var on = !dataSaveOn();
      dataSaveSet(on);
      this.classList.toggle("on", on);
      toast(on ? "데이터 절약을 켰어요 · 음원만 틀어요" : "데이터 절약을 껐어요");
    });
  }

  /* ---- 261212-172: 새 설정 동작 ---- */
  function wifiOnly(){ try { return localStorage.getItem("mw_wifi_only") === "1"; } catch(e){ return false; } }
  /* 261215-88: 데이터 절약 — 켜면 영상 모드를 끄고 음원만 틀어요 */
  function dataSaveOn(){ try { return localStorage.getItem("mw_data_save") === "1"; } catch(e){ return false; } }
  function dataSaveSet(on){
    try { localStorage.setItem("mw_data_save", on ? "1" : "0"); } catch(e){}
    if (on && typeof S !== "undefined" && S.videoMode){
      try { if (typeof disableVideoMode === "function") disableVideoMode(true); } catch(e){}
    }
    var fu = document.getElementById("full");
    if (fu) fu.classList.toggle("data-save", !!on);
  }
  function netInfo(){
    var c = null; try { c = navigator.connection || navigator.mozConnection || navigator.webkitConnection || null; } catch(e){}
    var type = c && c.type ? c.type : "";
    var eff = c && c.effectiveType ? c.effectiveType : "";
    var down = c && (c.downlink != null) ? c.downlink : null;
    var save = c && c.saveData ? true : false;
    /* type이 비어 있는 브라우저가 많아요: 4g/3g 등으로만 알 수 있으면 "모름"으로 둡니다 */
    var onWifi = (type === "wifi" || type === "ethernet");
    var known = !!(type || eff);
    return { type: type, eff: eff, down: down, save: save, onWifi: onWifi, known: known, supported: !!c };
  }
  function dataUsageText(){
    var n = netInfo();
    if (!n.supported) return "이 브라우저는 알려주지 않아요";
    var parts = [];
    parts.push(n.type ? (n.type === "wifi" ? "와이파이" : (n.type === "cellular" ? "모바일 데이터" : n.type)) : (n.eff ? "연결 " + n.eff.toUpperCase() : "연결 종류 모름"));
    if (n.down != null) parts.push("약 " + n.down + "Mbps");
/* @@MW-SLICE-END@@ */
/* --- 원문 8130-8243행: // ---------- 다운로드: 파일 이름·폴더 ----------  --- */
    toast("크로스페이드 " + (ms / 1000) + "초로 맞췄어요");
  }
  function copyInquiryInfo(){
    var vv = "";
    try { vv = (MW_CHANGELOG && MW_CHANGELOG[0] && MW_CHANGELOG[0].date) ? MW_CHANGELOG[0].date : ""; } catch(e){}
    var lines = [
      "[음악앱 문의]",
      "앱 버전(날짜): " + (vv || "모름"),
      "화면: " + (window.innerWidth || 0) + "x" + (window.innerHeight || 0),
      "기기: " + (navigator.userAgent || ""),
      "지금 탭: " + (S.tab || ""),
      "재생 중: " + (S.cur ? ((S.cur.title || "") + " - " + (S.cur.artist || "")) : "없음")
    ];
    var txt = lines.join("\n");
    function done(){ toast("문의 내용을 복사했어요. 키링에게 붙여넣어 주세요"); }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText){
        navigator.clipboard.writeText(txt).then(done).catch(function(){ fallback(); });
        return;
      }
    } catch(e){}
    fallback();
    function fallback(){
      try {
        var ta = document.createElement("textarea");
        ta.value = txt; ta.style.position = "fixed"; ta.style.opacity = "0";
        document.body.appendChild(ta); ta.select();
        document.execCommand("copy"); document.body.removeChild(ta);
        done();
      } catch(e){ toast("복사하지 못했어요. 화면을 길게 눌러 복사해 주세요"); }
    }
  }
  /* 저장된 셔플 상태 복원 + 플레이어 설정 버튼 */
  try { if (localStorage.getItem("mw_shuffle") === "1") S.shuffle = true; } catch(e){}
  try { var _fs = $("fShuf"); if (_fs) _fs.classList.toggle("on", !!S.shuffle); } catch(e){}
  var _setFromPlayer = false;
  (function(){
    var gb = $("fSettings");
    if (gb) gb.onclick = function(){
      _setFromPlayer = true;
      try { $("full").classList.remove("open"); } catch(e){}
      try { if (typeof lyrFocus !== "undefined" && lyrFocus) lyrFocusSet(false); } catch(e){}
      switchTab("settings");
    };
  })();

  var volLast = S.vol > 0 ? S.vol : 0.9;
  function applyVol(){
    try { localStorage.setItem("mw_mute_v1", S.vol === 0 ? "1" : "0"); } catch(e){}
    try { aud.volume = S.vol; audB.volume = S.vol; } catch(e){}
    /* 261213 영상 모드 음소거: 유튜브 영상 소리도 같이 꺼요. 안 그러면 음소거 버튼을 눌러도 영상 소리가 그대로 나요. */
    try { if (S.yt && S.yt.player && S.yt.player.setVolume){ if (S.vol === 0){ S.yt.player.mute(); } else { S.yt.player.unMute(); S.yt.player.setVolume(Math.round(S.vol * 100)); } } } catch(e){}
    var sl = $("volSlider"); if (sl) sl.value = Math.round(S.vol * 100);
    var msl = $("mVolSlider"); if (msl) msl.value = Math.round(S.vol * 100);
    var vf = $("volVertFill"); if (vf) vf.style.height = (S.vol * 100) + "%";
    var vt = $("volVertThumb"); if (vt) vt.style.bottom = (S.vol * 100) + "%";
    var mu = (S.vol === 0);
    ["volMute","volVertMute","fMuteBtn"].forEach(function(id){ var b = $(id); if (b){ b.classList.toggle("muted", mu); b.title = mu ? "음소거 해제" : "음소거"; } });
  }
  var volSl = $("volSlider");
  if (volSl){
    volSl.value = Math.round(S.vol * 100);
    volSl.addEventListener("input", function(){
      S.vol = (+this.value || 0) / 100;
      if (S.vol > 0) volLast = S.vol;
      try { localStorage.setItem("mw_vol_v1", String(S.vol)); } catch(e){}
      applyVol();
    });
  }
  var volMu = $("volMute");
  if (volMu) volMu.onclick = function(){
    if (S.vol > 0){ volLast = S.vol; S.vol = 0; }
    else S.vol = volLast;
    try { localStorage.setItem("mw_vol_v1", String(S.vol)); } catch(e){}
    applyVol();
    toast(S.vol === 0 ? "음소거했어요" : "소리를 켰어요");
  };
  var mVolSl = $("mVolSlider");
  if (mVolSl){
    mVolSl.value = Math.round(S.vol * 100);
    mVolSl.addEventListener("input", function(){
      S.vol = (+this.value || 0) / 100;
      if (S.vol > 0) volLast = S.vol;
      try { localStorage.setItem("mw_vol_v1", String(S.vol)); } catch(e){}
      applyVol();
    });
  }
  var volVt = $("volVertTrack");
  if (volVt){
    var volDrag = false;
    var setVolFromY = function(clientY){
      var r = volVt.getBoundingClientRect();
      if (!r || r.height <= 0) return;
      var v = 1 - (clientY - r.top) / r.height;
      if (v < 0) v = 0; if (v > 1) v = 1;
      S.vol = v;
      if (S.vol > 0) volLast = S.vol;
      try { localStorage.setItem("mw_vol_v1", String(S.vol)); } catch(e){}
      applyVol();
    };
    volVt.addEventListener("pointerdown", function(e){
      volDrag = true;
      try { volVt.setPointerCapture(e.pointerId); } catch(err){}
      setVolFromY(e.clientY);
      e.preventDefault();
    });
    volVt.addEventListener("pointermove", function(e){ if (volDrag) setVolFromY(e.clientY); });
    volVt.addEventListener("pointerup", function(){ volDrag = false; });
    volVt.addEventListener("pointercancel", function(){ volDrag = false; });
  }
  var volVm = $("volVertMute");
  if (volVm) volVm.onclick = function(){ var m = $("volMute"); if (m) m.click(); };
  var fMu = $("fMuteBtn");
  if (fMu) fMu.onclick = function(){ var m = $("volMute"); if (m) m.click(); };
/* @@MW-SLICE-END@@ */
/* --- 원문 8244-8291행: // ---------- 다운로드: 폴더 고르기 ----------  --- */
  applyVol();
  $("fLike").onclick = function(e){ if (e && e.stopPropagation) e.stopPropagation(); if (S.cur){ likeTrack(S.cur); try { syncUI(); } catch(err){} } };
  var fSv = $("fSave");
  if (fSv) fSv.onclick = function(){ offToggleCur(); };
  $("fAdd").onclick = function(){
    if (!S.cur) return;
    var _in = S.playlist.some(function(x){ return String(x.id) === String(S.cur.id); });
    if (!_in){ S.playlist.unshift(S.cur); savePl(); toast("내 플리에 담았어요"); render(); }
    else { S.playlist = S.playlist.filter(function(x){ return String(x.id) !== String(S.cur.id); }); savePl(); toast("내 플리에서 뺐어요"); render(); }
    try { syncUI(); } catch(e){}
  };
  $("fNext2").onclick = function(){ if (S.cur) queueNext(S.cur); };
  var fDl = $("fDownload");
  if (fDl) fDl.onclick = function(){ if (S.cur) dlTrack(S.cur); else toast("먼저 곡을 골라 주세요"); };
  /* 261214-19 (keyring_5): 재생 버튼 옆 버튼이 '지금 재생 목록'을 전체화면으로 연다.
     아래 플레이어는 그대로 두므로 닫으면 원래 화면으로 돌아온다. */
  $("fQueue2").onclick = function(){ mwOpenPlaylist(); };
  $("mQueue").onclick = function(){ mwOpenPlaylist(); };
  var _fPl = $("fPl");
  if (_fPl) _fPl.onclick = function(){ mwOpenPlaylist(); };
  $("qClose").onclick = function(){
    var sh = $("qsheet");
    if (sh){ sh.classList.remove("open"); sh.classList.remove("over-full"); }
    var tt = $("qTitle");
    if (tt) tt.textContent = "다음에 들을 곡";
  };
  $("qClear").onclick = function(){ S.queue = []; S.qidx = -1; saveQueue(); renderQueue(); toast("큐를 비웠어요"); };
  $("qShuffle").onclick = function(){
    if (S.queue.length < 2){
      if (typeof buildRecoRadioPool === "function"){
        var ex = {};
        if (S.cur && S.cur.id != null) ex[String(S.cur.id)] = 1;
        (S.queue || []).forEach(function(x){ if (x && x.id != null) ex[String(x.id)] = 1; });
        var add = shuffled(buildRecoRadioPool(ex)).slice(0, 20);
        if (add.length){
          var base = S.cur || S.queue[0] || null;
          S.queue = base ? [base].concat(add) : add;
          S.qidx = base ? 0 : -1;
          saveQueue(); renderQueue();
          if (!S.cur) playTrack(S.queue[0], S.queue);
          toast("추천 라디오로 셔플을 채웠어요");
          return;
        }
      }
      toast("셔플할 곡이 부족해요"); return;
    }
    var cur = S.queue[S.qidx];
    var rest = shuffled(S.queue.filter(function(_, i){ return i !== S.qidx; }));
    S.queue = cur ? [cur].concat(rest) : rest;
    S.qidx = cur ? 0 : -1;
    saveQueue(); renderQueue(); toast("큐를 섞었어요");
  };
  $("qList").onclick = function(e){
    var b = e.target.closest("[data-qact]"); if (!b) return;
    var _qs = (typeof b.dataset.i === "string") ? b.dataset.i.trim() : ""; var i = /^\d+$/.test(_qs) ? Number(_qs) : -1, act = b.dataset.qact; /* 261221-MD0064A 빈값·음수면 엉뚱한 곡이 빠지던 것 방지 */
    if (act === "play"){
      if (S.queue[i]) playTrack(S.queue[i], S.queue);
    } else if (act === "del" && i >= 0 && i < S.queue.length){ /* 261221-MD0064A */
      S.queue.splice(i, 1);
      if (i < S.qidx) S.qidx--;
      else if (i === S.qidx) S.qidx = -1;
      saveQueue(); renderQueue(); toast("큐에서 뺐어요");
    } else if (act === "up" && i > 0 && i < S.queue.length){ /* 261221-MD0064A */
      var t = S.queue[i]; S.queue[i] = S.queue[i-1]; S.queue[i-1] = t;
      if (S.qidx === i) S.qidx = i - 1; else if (S.qidx === i - 1) S.qidx = i;
      saveQueue(); renderQueue();
    } else if (act === "down" && i >= 0 && i < S.queue.length - 1){ /* 261221-MD0064A */
      var t2 = S.queue[i]; S.queue[i] = S.queue[i+1]; S.queue[i+1] = t2;
      if (S.qidx === i) S.qidx = i + 1; else if (S.qidx === i + 1) S.qidx = i;
      saveQueue(); renderQueue();
/* @@MW-SLICE-END@@ */
/* --- 원문 8292-8349행: // ---------- 다운로드: 받기 시작 ----------  --- */
    }
  };

  /* AP048: 곡 줄의 ··· 메뉴 (지금 듣기·다음에 듣기·큐 끝에 담기·플리에 담기) */
  var menuTrack = null;
  /* 261212-67: 노래를 파일(가수 - 제목.원래형식)로 내려받아요. */
  function dlFileName(t){
    var clean = function(s){ return String(s || "").replace(/[\\/:*?"<>|]/g, "").replace(/\s+/g, " ").trim(); };
    var title = clean(t && (t.title || t.name)) || "노래";
    var artist = clean(t && (t.artist || t.channel));
    return (artist ? artist + " - " : "") + title;
  }
  /* 261212-77: 다운로드 폴더 선택(File System Access API + IndexedDB 저장) 및 "가수 - 제목" 파일명 유지 */
  var DL_DIR_DB = "mw_dl_dir_v1";
  var DL_DIR_STORE = "handles";
  var DL_DIR_KEY = "dir";
  function dlDirOpenDb(){
    return new Promise(function(resolve, reject){
      try {
        if (!window.indexedDB){ reject(new Error("no-idb")); return; }
        var rq = indexedDB.open(DL_DIR_DB, 1);
        rq.onupgradeneeded = function(){
          var db = rq.result;
          if (!db.objectStoreNames.contains(DL_DIR_STORE)) db.createObjectStore(DL_DIR_STORE);
        };
        rq.onsuccess = function(){ resolve(rq.result); };
        rq.onerror = function(){ reject(rq.error || new Error("idb-open")); };
      } catch(e){ reject(e); }
    });
  }
  function dlDirGet(){
    return dlDirOpenDb().then(function(db){
      return new Promise(function(res){
        try {
          var tx = db.transaction(DL_DIR_STORE, "readonly");
          var rq = tx.objectStore(DL_DIR_STORE).get(DL_DIR_KEY);
          rq.onsuccess = function(){ res(rq.result || null); };
          rq.onerror = function(){ res(null); };
        } catch(e){ res(null); }
      });
    }).catch(function(){ return null; });
  }
  function dlDirSet(handle){
    return dlDirOpenDb().then(function(db){
      return new Promise(function(res, rej){
        var tx = db.transaction(DL_DIR_STORE, "readwrite");
        var rq = tx.objectStore(DL_DIR_STORE).put(handle, DL_DIR_KEY);
        rq.onsuccess = function(){ res(true); };
        rq.onerror = function(){ rej(rq.error); };
      });
    });
  }
  function dlDirClear(){
    return dlDirOpenDb().then(function(db){
      return new Promise(function(res){
        try {
          var tx = db.transaction(DL_DIR_STORE, "readwrite");
          var rq = tx.objectStore(DL_DIR_STORE).delete(DL_DIR_KEY);
/* @@MW-SLICE-END@@ */
/* --- 원문 8350-8356행: // ---------- 다운로드: 곡 받기 ----------  --- */
          rq.onsuccess = function(){ res(true); };
          rq.onerror = function(){ res(false); };
        } catch(e){ res(false); }
      });
    }).catch(function(){ return false; });
  }
  function dlDirSupported(){
/* @@MW-SLICE-END@@ */
/* --- 원문 8357-8386행: // ---------- 다운로드: 이어짐 ----------  --- */
    return typeof window.showDirectoryPicker === "function";
  }
  function dlDirRefreshUi(){
    var nm = $("pgDlDirName"), sub = $("pgDlDirSub"), pick = $("pgDlDirPick"), clr = $("pgDlDirClear");
    if (!nm) return;
    if (!dlDirSupported()){
      nm.textContent = "기본 다운로드 폴더";
      if (sub) sub.textContent = "이 기기·브라우저는 폴더 선택을 지원하지 않아 기본 다운로드 폴더에 \"가수 - 제목\" 이름으로 저장돼요";
      if (pick) pick.style.display = "none";
      if (clr) clr.style.display = "none";
      return;
    }
    if (pick) pick.style.display = "";
    dlDirGet().then(function(h){
      if (!$("pgDlDirName")) return;
      if (h && h.name){
        $("pgDlDirName").textContent = "선택됨: " + h.name;
        if (clr) clr.style.display = "";
      } else {
        $("pgDlDirName").textContent = "기본 다운로드 폴더";
        if (clr) clr.style.display = "none";
      }
    });
  }
  function dlDirPick(){
    if (!dlDirSupported()){
      toast("이 브라우저는 폴더 선택을 지원하지 않아 기본 다운로드 폴더로 받아요");
      return;
    }
    window.showDirectoryPicker({ mode: "readwrite" }).then(function(handle){


/* @@MW-SLICE-END@@ */
/* 261220-MD1931B */
