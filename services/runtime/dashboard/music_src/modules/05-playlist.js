/* ===== MuseWave · 05-playlist.js — 내 음악 모으기·AP079 AI 뮤직 =====
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 954-990행: // ---------- 내 음악만 모으기 (기본 추천은 쓰지 않아요) ----------  --- */
  }
  function hourTasteHtml(){
    var tot={}; for(var dk in S.hist){ var h=S.hist[dk].hours||{}; for(var b in h) tot[b]=(tot[b]||0)+h[b]; }
    var bands=["새벽","아침","오후","저녁"]; var mx=0; bands.forEach(function(b){ if((tot[b]||0)>mx) mx=tot[b]||0; });
    if(!mx) return '<div class="empty">아직 시간대 기록이 없어요. 곡을 들으면 쌓여요.</div>';
    return '<div class="list">' + bands.map(function(b){ var pct=Math.round(100*(tot[b]||0)/mx); return '<div class="row"><div class="meta"><div class="title">'+b+'</div><div class="sub">'+(tot[b]||0)+'번 들었어요</div><div style="height:6px;background:#eee;border-radius:3px;margin-top:4px"><div style="height:6px;width:'+pct+'%;background:#ff4b6e;border-radius:3px"></div></div></div></div>'; }).join("") + '</div>';
  }
  function saveChartDates(){ try{ localStorage.setItem("mw_chartdates_v1", JSON.stringify(S.chartDates)); }catch(e){} }

  function saveLiked(){ try { localStorage.setItem("mw_liked_v1", JSON.stringify(S.liked)); } catch(e){} }
  function isLiked(id){ return S.liked.some(function(x){ return String(x.id) === String(id); }); }
  function likeTrack(t){
    if (!t || !t.id) return;
    if (isLiked(t.id)){
      S.liked = S.liked.filter(function(x){ return String(x.id) !== String(t.id); });
      saveLiked(); render(); toast("좋아요에서 뺐어요");
    } else {
      S.liked.unshift({ id: t.id, title: t.title || t.name || "", artist: t.artist || t.channel || "",
        thumb: thumbFor(t) || "", videoId: t.videoId || t.video_id || "", duration: t.duration || 0, official: !!t.official });
      saveLiked(); render();
      toast("좋아요에 담았어요" + (S.playlist.some(function(x){ return String(x.id)===String(t.id); }) ? " (내 플리에도 있어요)" : ""));
    }
  }
  function saveQueue(){
    localStorage.setItem("mw_queue_v1", JSON.stringify(S.queue));
    localStorage.setItem("mw_qidx_v1", String(S.qidx));
  }
  function saveRecentQ(q){
    q = String(q || "").trim(); if (!q) return;
    S.recentQ = [q].concat(S.recentQ.filter(function(x){ return x !== q; })).slice(0, 8);
    try { localStorage.setItem("mw_recent_q", JSON.stringify(S.recentQ)); } catch(e){}
  }
  function saveRecentTrack(t){
    if (!t || !t.id) return;
    try { logPlay(t); } catch(e){}
    var key = String(t.id);
    S.recentTracks = [t].concat(S.recentTracks.filter(function(x){ return String(x.id) !== key; })).slice(0, 20);
/* @@MW-SLICE-END@@ */
/* --- 원문 991-3394행: // ---------- AP079: AI 뮤직 (무료 AI) ----------  --- */
    try { localStorage.setItem("mw_recent_tracks", JSON.stringify(S.recentTracks)); } catch(e){}
  }
  function bumpCount(t){
    if (!t || !t.id) return;
    var key = String(t.id);
    S.playCounts[key] = (S.playCounts[key] || 0) + 1;
    try { localStorage.setItem("mw_play_counts", JSON.stringify(S.playCounts)); } catch(e){}
  }
  function topPlayed(n){
    var arr = Object.keys(S.playCounts).map(function(k){ return { id: k, n: S.playCounts[k] }; });
    arr.sort(function(a, b){ return b.n - a.n; });
    var out = [];
    arr.slice(0, n).forEach(function(e){
      var t = findTrack(e.id);
      if (t){ var c = {}; for (var k in t) c[k] = t[k]; c._plays = e.n; out.push(c); }
    });
    return out;
  }
  function shuffled(arr){
    var a = arr.slice();
    for (var i = a.length - 1; i > 0; i--){
      var j = Math.floor(Math.random() * (i + 1));
      var t = a[i]; a[i] = a[j]; a[j] = t;
    }
    return a;
  }
  /* 261213-1042: 보관된 유튜브 곡은 목록을 열 때마다 순서를 섞어 보여줘요.
     곡 자체와 원래 순서는 그대로 두고, 보여주는 순서만 바꿔요.
     화면을 다시 그릴 때마다 섞으면 보고 있는 중에 순서가 바뀌니,
     홈·내 음악 탭을 열 때 한 번만 새로 섞고 그 순서를 유지해요. */
  var _ytShuffled = null;
  var _ytShuffleKey = "";
  function youtubeShuffled(){
    var list = (S.data && S.data.youtube) || [];
    var key = list.length + "|" + (list[0] ? (list[0].id || list[0].title || "") : "") + "|" + (list[list.length - 1] ? (list[list.length - 1].id || list[list.length - 1].title || "") : "");
    if (!_ytShuffled || _ytShuffleKey !== key){
      _ytShuffled = shuffled(list);
      _ytShuffleKey = key;
    }
    return _ytShuffled;
  }
  function youtubeReshuffle(){ _ytShuffled = null; _ytShuffleKey = ""; }
  function unlock(){
    if (S.unlocked) return;
    S.unlocked = true;
    try {
      aud.src = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";
      aud.play().then(function(){ aud.pause(); }).catch(function(){});
    } catch(e){}
  }
  document.addEventListener("touchstart", unlock, { once: true, passive: true });
  document.addEventListener("click", unlock, { once: true });

  $("themeBtn").onclick = function(){
    themeMode = themeMode === "auto" ? "light" : (themeMode === "light" ? "dark" : "auto");
    try { localStorage.setItem("mw_theme", themeMode); } catch(e){}
    applyTheme();
    toast(themeMode === "auto" ? "밝기를 핸드폰 설정에 맞출게요" : (themeMode === "light" ? "밝은 화면으로 바꿨어요" : "어두운 화면으로 바꿨어요"));
  };
  $("todayPill").textContent = shortLabel(todayStr());

  /* ---------- 내 음악만 모으기 (기본 추천은 쓰지 않아요) ---------- */
  function myLibrary(){
    var seen = {}, out = [];
    /* 261213: 관리자 모드가 아니면 서버 곡은 빼요 */
    var _pools = [S.data.upload, S.data.youtube, S.data.chart, S.playlist];
    if (adminMode()) _pools.splice(1, 0, S.data.nas);
    _pools.forEach(function(pool){
      (pool || []).forEach(function(t){
        var k = String(t.id || t.videoId || t.title);
        if (!seen[k]){ seen[k] = 1; out.push(t); }
      });
    });
    return out;
  }
  var MOODS = [
    { key: "exciting", name: "신나는", cls: "m1",
      words: ["신나","댄스","dance","party","파티","edm","힙합","hiphop","hip-hop","락","rock","에너지","upbeat","신나는","신남"] },
    { key: "calm", name: "차분한", cls: "m2",
      words: ["차분","잔잔","발라드","ballad","acoustic","어쿠스틱","piano","피아노","lofi","로파이","재즈","jazz","새벽","밤","rain","빗소리","asmr","힐링","healing","명상","자장가","lullaby","편안"] },
    { key: "focus", name: "집중", cls: "m3",
      words: ["집중","focus","공부","study","클래식","classic","ambient","앰비언트","모차르트","mozart","바흐","쇼팽","베토벤","집중력","reading","lofi","로파이","피아노","piano","연주","instrumental","오르골","재즈","jazz","카페","cafe","명상","meditation","빗소리","asmr","백색소음","공부할","집중이"] },
    { key: "workout", name: "운동", cls: "m4",
      words: ["운동","workout","gym","헬스","달리기","running","러닝","트레이닝","training","유산소","run","노동요","파이팅","불태","한세트","스쿼트","데드리프트","벤치","줄넘기","복싱","boxing","크로스핏","crossfit","붐뱁","boom"] },
    { key: "running", name: "러닝 노동요", cls: "m4",
      words: ["러닝","달리기","running","노동요","golden","soda pop","armageddon","thunderous","소리꾼","run bts","pink venom","spicy","rock with you","달라달라","fancy","롤린","huntr","saja boys"] },
    { key: "weight", name: "웨이트 노동요", cls: "m1",
      words: ["웨이트","쇠질","헬스","노동요","fact check","whiplash","chk chk boom","drip","rockstar","눈누난나","제시","블락비","ring my bell","아주 nice","파이팅 해야지","mic drop"] }
  ];
  function buildMixes(){
    var lib = myLibrary();
    var chartPool = (S.homeItems && S.homeItems.length) ? S.homeItems : (S.chartItems || []);
    var fallbackPool = [];
    var seenPool = {};
    lib.concat(chartPool).forEach(function(t){
      if (!t || !t.id) return;
      if (typeof isNonMusicItem === "function" && isNonMusicItem(t)) return;
      if (typeof isCompilation === "function" && isCompilation(t)) return;
      var k = String(t.id);
      if (seenPool[k]) return;
      seenPool[k] = 1;
      fallbackPool.push(t);
    });
    var mixes = { all: fallbackPool.slice() };
    MOODS.forEach(function(m){ mixes[m.key] = []; });
    var _ms = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0042A 분위기 믹스는 글자만 섞어요 */
    fallbackPool.forEach(function(t){
      var hay = (_ms(t && t.title) + " " + _ms(t && t.artist)).toLowerCase(); /* 261221-MD0042A */
      MOODS.forEach(function(m){
        for (var i = 0; i < m.words.length; i++){
          if (hay.indexOf(m.words[i].toLowerCase()) >= 0){ mixes[m.key].push(t); break; }
        }
      });
    });
    /* 261218-9937: 신규 방문자도 모든 분위기 라디오를 바로 들을 수 있게 채워요 */
    if (fallbackPool.length){
      MOODS.forEach(function(m, mi){
        if (!mixes[m.key].length){
          var start = (mi * 5) % fallbackPool.length;
          mixes[m.key] = fallbackPool.slice(start, start + 12);
          if (mixes[m.key].length < 8) mixes[m.key] = mixes[m.key].concat(fallbackPool.slice(0, 12 - mixes[m.key].length));
        }
      });
    }
    return mixes;
  }

  /* [음악UX-3] 아침·낮·밤 시간대별 맞춤 믹스 3종 */
  var TIME_MIXES = [
    { key: "morning", label: "아침", title: "아침 믹스", sub: "상쾌하게 하루를 여는 선곡", cls: "tm-morning",
      words: ["아침","모닝","상쾌","산뜻","어쿠스틱","인디","indie","팝","pop","청량","햇살","출근","카페","cafe","acoustic"] },
    { key: "day", label: "낮", title: "낮 믹스", sub: "집중과 활력을 채우는 선곡", cls: "tm-day",
      words: ["집중","focus","활력","팝","pop","드라이브","신나","댄스","dance","오후","리듬","rhythm","청량","upbeat","edm"] },
    { key: "night", label: "밤", title: "밤 믹스", sub: "하루를 잔잔하게 감싸는 선곡", cls: "tm-night",
      words: ["밤","새벽","저녁","발라드","ballad","잔잔","어쿠스틱","피아노","로파이","lofi","재즈","jazz","위로","감성","자장가","r&b","소울"] }
  ];
  function currentTimeMixBand(h){
    if (h === undefined || h === null) h = new Date().getHours();
    if (h >= 5 && h < 12) return "morning";
    if (h >= 12 && h < 18) return "day";
    return "night";
  }
  function buildTimeMixes(){
    var lib = myLibrary();
    var chartPool = (S.homeItems && S.homeItems.length) ? S.homeItems : (S.chartItems || []);
    var pool = [], seen = {};
    lib.concat(chartPool).forEach(function(t){
      if (!t || !t.id) return;
      if (typeof isNonMusicItem === "function" && isNonMusicItem(t)) return;
      if (typeof isCompilation === "function" && isCompilation(t)) return;
      var k = String(t.id);
      if (seen[k]) return;
      seen[k] = 1;
      pool.push(t);
    });
    var likedSet = {};
    (S.liked || []).forEach(function(t){ if (t && t.id) likedSet[String(t.id)] = 1; });
    var out = {};
    TIME_MIXES.forEach(function(tm, idx){
      var scored = [];
      var _ts = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0042A 시간대 믹스도 글자만 섞어요 */
      pool.forEach(function(t){
        var _tags = Array.isArray(t && t.tags) ? t.tags.map(_ts).filter(Boolean).join(" ") : _ts(t && t.tags); /* 261221-MD0042A 태그가 목록이 아니어도 멈추지 않아요 */
        var hay = (_ts(t && t.title) + " " + _ts(t && t.artist) + " " + _ts(t && t.album) + " " + _tags).toLowerCase(); /* 261221-MD0042A */
        var sc = likedSet[String(t.id)] ? 2 : 0;
        for (var i = 0; i < tm.words.length; i++){
          if (hay.indexOf(tm.words[i].toLowerCase()) >= 0){ sc += 3; break; }
        }
        if (sc > 0) scored.push({ t: t, sc: sc });
      });
      scored.sort(function(a, b){ return b.sc - a.sc; });
      var list = scored.map(function(x){ return x.t; }).slice(0, 15);
      if (list.length < 8 && pool.length){
        var have = {};
        list.forEach(function(t){ have[String(t.id)] = 1; });
        var start = (idx * 6) % pool.length;
        for (var j = 0; j < pool.length && list.length < 12; j++){
          var cand = pool[(start + j) % pool.length];
          if (!have[String(cand.id)]){ have[String(cand.id)] = 1; list.push(cand); }
        }
      }
      out[tm.key] = list;
    });
    return out;
  }

  /* 믹스 고르기: 홈에 보일 믹스를 고르는 설정 (이 폰에 저장해요) */
  var MIX_KEYS = ["exciting", "calm", "focus", "workout", "running", "weight", "all"];
  function mixShown(){
    try {
      var v = JSON.parse(localStorage.getItem("mw_mix_show_v1") || "null");
      if (v && typeof v === "object" && !Array.isArray(v)){ var _o={}; MIX_KEYS.forEach(function(k){ _o[k]=(v[k]===undefined)?(k==="running"||k==="weight"):v[k]===true; }); return _o; } /* 261220-MD2359D 목록·글자 저장값이어도 토글이 다시 먹어요 */
    } catch(e){}
    return { exciting: true, calm: true, focus: true, workout: true, running: true, weight: true, all: true };
  }
  function mixSetShown(k, on){
    var v = mixShown();
    v[k] = !!on;
    try { localStorage.setItem("mw_mix_show_v1", JSON.stringify(v)); } catch(e){}
  }
  function mixPickChip(k, label){
    var on = !!mixShown()[k];
    return '<button class="chip' + (on ? ' on' : '') + '" data-act="mix-toggle" data-mix="' + k + '">' + label + (on ? ' ✓' : '') + '</button>';
  }


  /* ---------- AP079: AI 뮤직 (무료 AI) ---------- */
  var AI_API = "/music-app/api/ai";
  var DJ_EXAMPLES = [
    "러닝할 때 발걸음 박자 맞추는 노동요",
    "웨이트 마지막 한 세트까지 밀어붙이는 노동요",
    "노동요 위주로 신나는 운동 노래",
    "퇴근길에 듣기 좋은 신나는 노래",
    "비 오는 날 혼자 듣기 좋은 음악",
    "90년대 감성 발라드",
    "집중해서 공부할 때 틀 곡",
    "새벽에 잔잔하게 듣는 노래",
    "기분이 좋아지는 노래"
  ];
  function switchTab(name){
    /* 261219-META5: 탭을 바꾸면 열린 창을 닫아요. 가수 창이 열린 채 남아
       다른 탭 버튼을 덮어 안 눌리던 문제(정주행 칩·테마 버튼·재생) */
    try { if (typeof closeArtist === "function") closeArtist(); } catch(e){}
    try { if (typeof closeBracket === "function") closeBracket(); } catch(e){}
    try { if (typeof closeVidFilter === "function") closeVidFilter(); } catch(e){}
    try { var _bp = document.getElementById("mwBingePop"); if (_bp) _bp.remove(); var _pt = document.getElementById("pthemePop"); if (_pt) _pt.classList.remove("open"); } catch(e){}
    if (name === "settings" && S.tab && S.tab !== "settings") S.prevTab = S.tab;
    if (S.tab === "settings" && name !== "settings" && typeof _setFromPlayer !== "undefined" && _setFromPlayer){
      _setFromPlayer = false;
      setTimeout(function(){ try { var f = $("full"); if (f) f.classList.add("open"); try { ctlCleanSet(true); } catch(e){} } catch(e){} }, 0);
    }
    if (name === "chart"){ S.pastNo1 = null; S.pastNo1Loading = false; }
    if (name === "home" || name === "mymusic"){ youtubeReshuffle(); } /* 보관 곡 목록을 열 때마다 새로 섞어요 */
    S.tab = name;
    try { document.body.setAttribute("data-tab", name); } catch(e){}
    document.querySelectorAll("#tabbar button").forEach(function(x){ x.classList.toggle("on", x.dataset.tab === name); });
    render();
    scrollTop0();
  }
  /* 261212-68: 스크롤 상자가 #view 라서 window.scrollTo 만으로는 안 돌아가요 */
  function scrollTop0(){
    var v = $("view");
    if (v) { try { v.scrollTop = 0; } catch(e){} }
    try { window.scrollTo(0, 0); } catch(e){}
  }
  /* 261212-140: 차트 소스·날짜를 바꿀 때 스크롤 위치와 검색 상태를 지켜요 */
  function keepScrollView(){
    var v = $("view");
    var y = v ? v.scrollTop : 0;
    var w = 0; try { w = window.scrollY || window.pageYOffset || 0; } catch(e){}
    var q = ""; var qi = $("qInput"); if (qi) q = qi.value;
    var scope = S.searchScope;
    var tab = S.tab;
    return { y: y, w: w, q: q, scope: scope, tab: tab };
  }
  function restoreScrollView(st){
    if (!st) return;
    var v = $("view");
    if (v && typeof st.y === "number"){ try { v.scrollTop = st.y; } catch(e){} }
    if (typeof st.w === "number" && st.w > 0){ try { window.scrollTo(0, st.w); } catch(e){} }
  }
  function stripEmoji(txt){
    var out = String(txt == null ? "" : txt);
    try { out = out.replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}\u{2B00}-\u{2BFF}\uFFFD\u200B-\u200F\uFEFF]/gu, ""); } catch(e){}
    return out.replace(/[ \t]{2,}/g, " ").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  }
  function whenAgo(ts){
    if (!ts) return "";
    var d = Date.now() - (+ts || 0);
    if (d < 60000) return "방금";
    var m = Math.floor(d / 60000);
    if (m < 60) return m + "분 전";
    var h = Math.floor(m / 60);
    if (h < 24) return h + "시간 전";
    return Math.floor(h / 24) + "일 전";
  }
  function aiPost(prompt, mode, maxTokens){
    var opts = { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: prompt, mode: mode || "auto", max_tokens: maxTokens || 800 }) };
    var ctrl = null, timer = null;
    try { ctrl = new AbortController(); opts.signal = ctrl.signal; } catch(e){}
    if (ctrl) timer = setTimeout(function(){ try { ctrl.abort(); } catch(e){} }, 100000);
    var _aip=null; /* 261221-MD0021C 동기 오류여도 실패 안내 길로 가요 */
    try { _aip = fetch(AI_API, opts); } catch(e){ _aip = Promise.reject(e); }
    return Promise.resolve(_aip).then(function(r){
      return r.text().then(function(txt){
        if (timer) clearTimeout(timer); /* 261220-MD2146G 본문 다 읽은 뒤에야 타이머 해제 */
        var d = null;
        try { d = JSON.parse(txt); } catch(e){}
        if (!d) throw new Error("AI 응답을 읽지 못했어요");
        if (d.ok === false || !d.text) throw new Error(d.error || "AI가 답을 주지 않았어요");
        return String(d.text);
      });
    }).catch(function(err){
      if (timer) clearTimeout(timer);
      if (err && err.name === "AbortError") throw new Error("AI가 너무 오래 걸려서 그만뒀어요");
      throw err;
    });
  }
  /* AI가 설명을 섞어 보내도 마지막 JSON 덩어리를 찾아 읽어요 */
  function aiJson(text){
    var t = String(text || "").replace(/```json/gi, "```").replace(/```/g, "");
    var starts = [], idx = -1;
    while ((idx = t.indexOf("{", idx + 1)) >= 0) starts.push(idx);
    var first = null;
    for (var k = starts.length - 1; k >= 0; k--){
      var start = starts[k], depth = 0, inStr = false, esc2 = false, end = -1;
      for (var i = start; i < t.length; i++){
        var c = t.charAt(i);
        if (inStr){
          if (esc2) esc2 = false;
          else if (c === "\\") esc2 = true;
          else if (c === '"') inStr = false;
          continue;
        }
        if (c === '"'){ inStr = true; continue; }
        if (c === "{") depth++;
        else if (c === "}"){ depth--; if (depth === 0){ end = i; break; } }
      }
      if (end < 0) continue;
      var body = t.slice(start, end + 1).replace(/,\s*([}\]])/g, "$1");
      var obj = null;
      try { obj = JSON.parse(body); } catch(e){}
      if (!obj){ try { obj = JSON.parse(body.replace(/'/g, '"')); } catch(e){} }
      if (!obj) continue;
      if (obj.songs || obj.text || obj.picks || obj.say) return obj;
      if (!first) first = obj;
    }
    return first;
  }
  /* JSON으로 답해 달라고 했는데 AI가 설명만 늘어놓으면 다른 모델로 한 번 더 물어봐요 */
  function aiJsonAsk(prompt, modes, maxTokens, needKey){
    var list = (modes && modes.length) ? modes : ["fast", "ko"];
    var i = 0;
    function attempt(){
      var mode = list[Math.min(i, list.length - 1)];
      i++;
      return aiPost(prompt, mode, maxTokens).then(function(text){
        var d = aiJson(text);
        if (d && (!needKey || (d[needKey] && d[needKey].length !== 0))) return { obj: d, raw: text };
        if (i < list.length) return attempt();
        return { obj: d || null, raw: text };
      }).catch(function(err){
        if (i < list.length) return attempt();
        throw err;
      });
    }
    return attempt();
  }
  /* 작은 AI가 JSON을 자주 틀려서, '곡제목 - 가수' 줄 글로도 받아 읽어요 */
  function parseSongLines(text){
    var out = [], say = "";
    String(text || "").split(/\n+/).forEach(function(raw){
      var line = raw.replace(/^[\s>*•\-]+/, "").replace(/^\d+[.)]\s*/, "").trim();
      if (!line) return;
      if (/[{}[\]]/.test(line)) return;
      var m = line.match(/^(.{1,60}?)\s*(?:\s[-\u2013\u2014|]\s|\s\/\s)\s*(.{1,40})$/);
      if (m){
        var t = m[1].replace(/^["'\u300c\u300e]|["'\u300d\u300f]$/g, "").trim();
        var a = m[2].replace(/^["'\u300c\u300e]|["'\u300d\u300f]$/g, "").trim();
        if (t && a && !/^(곡|노래|제목|가수)$/.test(t)) out.push({ title: t, artist: a });
        return;
      }
      if (!say && line.length <= 90 && !/^(곡|노래)\s*(제목)?\s*[:\uff1a]/.test(line)) say = line;
    });
    return { songs: out, say: say };
  }
  function aiSongPick(prompt, modes, maxTokens){
    var list = (modes && modes.length) ? modes : ["fast", "ko"];
    var i = 0;
    function attempt(){
      var mode = list[Math.min(i, list.length - 1)];
      i++;
      return aiPost(prompt, mode, maxTokens).then(function(text){
        var d = aiJson(text);
        var songs = (d && Array.isArray(d.songs)) ? d.songs : [];
        var say = (d && d.say) ? String(d.say) : "";
        if (!songs.length){
          var p2 = parseSongLines(text);
          songs = p2.songs;
          if (!say) say = p2.say;
        }
        if (songs.length) return { songs: songs, say: say, raw: text };
        if (i < list.length) return attempt();
        return { songs: [], say: say, raw: text };
      }).catch(function(err){
        if (i < list.length) return attempt();
        throw err;
      });
    }
    return attempt();
  }
  function rememberAiTracks(list){
    (list || []).forEach(function(t){
      if (!t || !t.id) return;
      for (var i = 0; i < S.aiPool.length; i++) if (String(S.aiPool[i].id) === String(t.id)) return;
      S.aiPool.push(t);
    });
    if (S.aiPool.length > 200) S.aiPool = S.aiPool.slice(-200);
  }
  function libForAi(limit){
    var pools = [myLibrary(), S.playlist, S.recentTracks, S.liked];
    var seen = {}, out = [];
    pools.forEach(function(pool){
      (pool || []).forEach(function(t){
        var id = String((t && t.id) || "");
        if (!id || seen[id]) return;
        var title = cleanTitle(t.title || t.name) || t.title || t.name || "";
        if (!title || !String(title).trim()) return;
        seen[id] = 1;
        out.push({ id: id, title: String(title).trim(), artist: String(t.artist || t.channel || "").trim(), t: t });
      });
    });
    return out.slice(0, limit || 90);
  }
  function normKey(v){
    return String(v || "").toLowerCase().replace(/\([^)]*\)|\[[^\]]*\]/g, " ").replace(/[^0-9a-z가-힣]+/g, "");
  }
  function matchLib(want, lib){
    if (!want || !want.title) return null;
    var kt = normKey(want.title), ka = normKey(want.artist);
    if (!kt) return null;
    var best = null, bestScore = 0;
    for (var i = 0; i < lib.length; i++){
      var x = lib[i], xt = normKey(x.title), xa = normKey(x.artist);
      if (!xt) continue;
      var score = (xt === kt) ? 6 : ((xt.indexOf(kt) >= 0 || kt.indexOf(xt) >= 0) ? 3 : 0);
      if (ka && xa){ if (xa === ka) score += 3; else if (xa.indexOf(ka) >= 0 || ka.indexOf(xa) >= 0) score += 1; }
      if (score > bestScore){ bestScore = score; best = x; }
    }
    return bestScore >= 3 ? best : null;
  }
  function ytResolve(want){
    var q = [want && want.title, want && want.artist].filter(Boolean).join(" ").trim();
    if (!q) return Promise.resolve(null);
    var _yrp=null; /* 261221-MD0032C 동기 오류여도 이 곡만 건너뛰어요 */
    try{ _yrp=fetch(API + "/yt-search?q=" + encodeURIComponent(q)); }catch(e){ _yrp=Promise.reject(e); }
    return Promise.resolve(_yrp).then(function(r){ return r.text(); }).then(function(txt){ /* 261221-MD0032C */
      var d = null;
      try { d = JSON.parse(txt); } catch(e){}
      var list = (d && Array.isArray(d.results)) ? d.results : [];
      for (var i = 0; i < list.length && i < 3; i++){
        var top = list[i] || {};
        var vid = top.videoId || top.video_id || top.id || "";
        if (!vid) continue;
        var pd = parseTrack(decodeEntities(top.title || ""), decodeEntities(top.artist || top.channel || ""));
        return { id: "yt:" + vid, videoId: vid, isYt: true,
          title: pd.title || want.title, artist: pd.artist || want.artist || "",
          thumb: top.thumbnail || top.thumb || "" };
      }
      return null;
    }).catch(function(){ return null; });
  }
  function buildFromWants(wants, lib, maxYt){
    var picks = (wants || []).filter(function(w){ return w && (w.title || w.name); }).slice(0, 15);
    var tracks = [], used = {}, ytLeft = (maxYt == null ? 4 : maxYt);
    picks.forEach(function(w){
      var want = { title: String(w.title || w.name || "").trim(), artist: String(w.artist || w.singer || "").trim() };
      if (!want.title) return;
      var hit = matchLib(want, lib);
      if (hit){
        if (used[hit.id]) return;
        used[hit.id] = 1;
        tracks.push({ id: hit.id, title: hit.title, artist: hit.artist,
          thumb: thumbFor(hit.t), videoId: hit.t.videoId || hit.t.video_id || "" });
        return;
      }
      var key = normKey(want.title) + "|" + normKey(want.artist);
      if (used[key]) return;
      used[key] = 1;
      tracks.push({ _want: want });
    });
    var chain = Promise.resolve();
    tracks.forEach(function(tr){
      if (!tr._want) return;
      chain = chain.then(function(){
        if (ytLeft <= 0){ tr._skip = true; return; }
        ytLeft--;
        var want = tr._want;
        return ytResolve(want).then(function(got){
          delete tr._want;
          if (!got){ tr._skip = true; return; }
          tr.id = got.id; tr.videoId = got.videoId; tr.isYt = true;
          tr.title = got.title || want.title; tr.artist = got.artist || want.artist || ""; tr.thumb = got.thumb || "";
        });
      });
    });
    return chain.then(function(){
      var out = tracks.filter(function(t){ return !t._skip && t.id; });
      rememberAiTracks(out);
      return out;
    });
  }
  function localFallback(q, lib){
    var hay = String(q || "").toLowerCase(), words = [];
    MOODS.forEach(function(m){ m.words.forEach(function(w){ if (hay.indexOf(String(w).toLowerCase()) >= 0) words.push(String(w).toLowerCase()); }); });
    var hit = [];
    if (words.length){
      hit = lib.filter(function(x){
        var hay2 = (x.title + " " + x.artist).toLowerCase();
        for (var i = 0; i < words.length; i++) if (hay2.indexOf(words[i]) >= 0) return true;
        return false;
      });
    }
    if (!hit.length){
      var _liked = (S.liked || []).map(function(x){ return { id: String(x.id), title: cleanTitle(x.title || x.name) || x.title || x.name || "", artist: String(x.artist || ""), t: x }; }).filter(function(x){ return x.id && x.title; });
      hit = _liked.length ? _liked : lib.slice(0, 12);
    }
    return shuffled(hit).slice(0, 10).map(function(x){
      return { id: x.id, title: x.title, artist: x.artist, thumb: thumbFor(x.t), videoId: x.t.videoId || x.t.video_id || "" };
    });
  }
  function aiDjPrompt(q, lib){
    var lines = lib.map(function(x){ return "- " + x.title + (x.artist ? " / " + x.artist : ""); }).join("\n");
    var nonce = Math.floor(Math.random() * 1000000);
    var mg = moodGuide(q);
    return "너는 음악 앱 'MuseWave'의 AI DJ야. 아래는 사용자가 저장해 둔 곡 목록이야.\n" +
      (lines || "- (아직 저장한 곡이 없음)") + "\n\n" +
      "사용자가 이렇게 말했어: \"" + q + "\"\n\n" + (mg ? "기분 안내: " + mg + "\n\n" : "") +
      "이번 추천 번호: " + nonce + ". 매번 다른 조합으로 골라 줘. 지난번에 골랐던 곡과 겹치지 않게 해 줘.\n" +
      "이 분위기·상황에 어울리는 곡 8~10개를 골라 줘.\n" +
      "규칙: 1) 위 목록에 있는 곡으로만 골라. 목록에 맞는 곡이 정말 없으면 실제로 있는 유명한 곡으로 최대 2곡까지만 채워도 돼.\n" +
      "2) 같은 가수는 최대 2곡. 3) 사용자 이름은 부르지 말고 다정하게 한두 문장만. 4) 이모지·이모티콘은 쓰지 마.\n" +
      "5) 설명은 첫 줄 한 문장만 쓰고, 그다음 줄부터 '곡제목 - 가수' 형식으로만 8~10줄 적어. 다른 말은 쓰지 마.\n" +
      "예시)\n오늘 기분에 맞춰 골라 봤어요.\n밤편지 - 아이유\n사건의 지평선 - 윤하";
  }
  function runAiDjLiked(){
    if (!S.liked.length){ toast("좋아요 곡이 아직 없어요. 곡 옆 하트를 눌러 저장해 주세요"); return; }
    var prevIds = {};
    (S.aiDj && S.aiDj.tracks || []).forEach(function(t){ if (t && t.id) prevIds[String(t.id)] = 1; });
    S.aiDjQ = "좋아요 곡 취향";
    S.aiDj = { q: "좋아요 곡 취향", loading: true, say: "", tracks: [], at: 0 };
    render();
    var lib = shuffled(libForAi(10000)).slice(0, 40);
    var likedLines = S.liked.slice(0, 30).map(function(x){ return "- " + (cleanTitle(x.title || x.name) || x.title || x.name) + (x.artist ? " / " + x.artist : ""); }).join("\n");
    var candLines = lib.map(function(x){ return "- " + x.title + (x.artist ? " / " + x.artist : ""); }).join("\n");
    var nonce = Math.floor(Math.random() * 1000000);
    var prompt = "너는 음악 앱 'MuseWave'의 AI DJ야.\n" +
      "사용자가 좋아요를 누른 곡이야. 이 곡들이 사용자의 취향이야.\n" + likedLines + "\n\n" +
      "아래는 골라 줄 수 있는 곡 목록이야.\n" + candLines + "\n\n" +
      "이번 추천 번호: " + nonce + ". 매번 다른 조합으로 골라 줘. 지난번에 골랐던 곡과 겹치지 않게 해 줘.\n" +
      "좋아요 곡과 비슷한 분위기의 곡을 위 '골라 줄 수 있는 곡 목록'에서 8~10개 골라 줘. 좋아요 곡 자체를 다시 골라도 돼.\n" +
      "규칙: 1) '골라 줄 수 있는 곡 목록'에 있는 곡으로만 골라. 목록에 맞는 곡이 정말 없으면 실제로 있는 유명한 곡으로 최대 2곡까지만 채워도 돼.\n" +
      "2) 같은 가수는 최대 2곡. 3) 사용자 이름은 부르지 말고 다정하게 한두 문장만. 4) 이모지·이모티콘은 쓰지 마.\n" +
      "5) 설명은 첫 줄 한 문장만 쓰고, 그다음 줄부터 '곡제목 - 가수' 형식으로만 8~10줄 적어. 다른 말은 쓰지 마.";
    aiSongPick(prompt, ["fast", "ko"], 900).then(function(res){
      var wants = res.songs || [];
      var say = res.say ? String(res.say) : "";
      if (!wants.length) throw new Error("고른 곡 목록을 읽지 못했어요");
      return buildFromWants(wants, lib, 5).then(function(tracks){
        if (!tracks.length) throw new Error("틀 수 있는 곡을 찾지 못했어요");
        var cur = S.cur ? String(S.cur.id) : "";
        tracks = tracks.filter(function(t){ return String(t.id) !== cur && !prevIds[String(t.id)]; });
        if (tracks.length < 5){
          var used = {};
          tracks.forEach(function(t){ used[String(t.id)] = 1; });
          shuffled(lib).forEach(function(x){
            if (tracks.length >= 8) return;
            if (!x || !x.id || prevIds[String(x.id)] || used[String(x.id)]) return;
            used[String(x.id)] = 1;
            tracks.push({ id: x.id, title: x.title, artist: x.artist,
              thumb: thumbFor(x.t), videoId: (x.t && (x.t.videoId || x.t.video_id)) || "" });
          });
        }
        if (!tracks.length) throw new Error("틀 수 있는 곡을 찾지 못했어요");
        S.aiDj = { q: "좋아요 곡 취향", loading: false, say: stripEmoji(say) || "좋아요 곡 취향으로 골라 봤어요.", tracks: tracks, at: Date.now() };
        try { localStorage.setItem("mw_ai_dj_last", JSON.stringify(S.aiDj)); } catch(e){}
        render();
      });
    }).catch(function(err){
      var fb = shuffled(S.liked).slice(0, 8).map(function(x){
        return { id: x.id, title: x.title, artist: x.artist, thumb: x.thumb || "", videoId: x.videoId || "" };
      });
      S.aiDj = { q: "좋아요 곡 취향", loading: false, soft: true,
        say: fb.length ? "AI가 잠시 쉬는 중이라, 좋아요 곡에서 골랐어요." : "",
        tracks: fb, at: Date.now(), why: (err && err.message) || "" };
      if (fb.length) rememberAiTracks(fb);
      render();
      if (!fb.length) toast((err && err.message) || "AI가 답하지 못했어요");
    });
  }
  function runAiDj(q){
    q = String(q || "").trim();
    if (!q){ toast("듣고 싶은 분위기를 적어 주세요"); return; }
    var prevIds = {};
    (S.aiDj && S.aiDj.tracks || []).forEach(function(t){ if (t && t.id) prevIds[String(t.id)] = 1; });
    S.aiDjQ = q;
    S.aiDj = { q: q, loading: true, say: "", tracks: [], at: 0 };
    render();
    var lib = shuffled(libForAi(10000)).slice(0, 40);
    aiSongPick(aiDjPrompt(q, lib), ["fast", "ko"], 900).then(function(res){
      var wants = res.songs || [];
      var say = res.say ? String(res.say) : "";
      if (!wants.length) throw new Error("고른 곡 목록을 읽지 못했어요");
      return buildFromWants(wants, lib, 5).then(function(tracks){
        if (!tracks.length) throw new Error("틀 수 있는 곡을 찾지 못했어요");
        var cur = S.cur ? String(S.cur.id) : "";
        tracks = tracks.filter(function(t){ return String(t.id) !== cur && !prevIds[String(t.id)]; });
        if (tracks.length < 5){
          var used = {};
          tracks.forEach(function(t){ used[String(t.id)] = 1; });
          shuffled(lib).forEach(function(x){
            if (tracks.length >= 8) return;
            if (!x || !x.id || prevIds[String(x.id)] || used[String(x.id)]) return;
            used[String(x.id)] = 1;
            tracks.push({ id: x.id, title: x.title, artist: x.artist,
              thumb: thumbFor(x.t), videoId: (x.t && (x.t.videoId || x.t.video_id)) || "" });
          });
        }
        if (!tracks.length) throw new Error("틀 수 있는 곡을 찾지 못했어요");
        S.aiDj = { q: q, loading: false, say: stripEmoji(say) || (q + "에 어울리는 곡을 골랐어요."), tracks: tracks, at: Date.now() };
        try { localStorage.setItem("mw_ai_dj_last", JSON.stringify(S.aiDj)); } catch(e){}
        render();
      });
    }).catch(function(err){
      var fb = localFallback(q, lib);
      S.aiDj = { q: q, loading: false, soft: true,
        say: fb.length ? "AI가 잠시 쉬는 중이라, 저장해 둔 곡에서 비슷한 분위기로 골랐어요." : "",
        tracks: fb, at: Date.now(), why: (err && err.message) || "" };
      if (fb.length) rememberAiTracks(fb);
      render();
      if (!fb.length) toast((err && err.message) || "AI가 답하지 못했어요");
    });
  }
  function aiChatPush(role, text, tracks){
    S.aiChat.push({ role: role, text: stripEmoji(text), tracks: tracks || null, at: Date.now() });
    if (S.aiChat.length > 12) S.aiChat = S.aiChat.slice(-12);
    try { localStorage.setItem("mw_ai_chat", JSON.stringify(S.aiChat)); } catch(e){}
  }
  function askAboutTrack(q){
    var _vq = aiVideoQuery(q);
    if (_vq){ ytSearchTracks([_vq]).then(function(vt){ if (vt && vt.length) aiChatPush("ai", "영상 찾아봤어요 · " + _vq, vt); }); }
    q = String(q || "").trim();
    if (!q) return;
    if (S.aiChatBusy){ toast("앞의 답을 쓰고 있어요"); return; }
    S.aiChatBusy = true;
    S.aiChatQ = "";
    aiChatPush("me", q);
    render();
    var cur = S.cur || null;
    var lib = libForAi(50);
    var curLine = cur ? ("지금 듣는 곡: " + (songOnly(cur.title || cur.name, cur.artist) || cur.title || cur.name || "") + (cur.artist ? " / " + cur.artist : "")) : "지금 듣는 곡은 없음";
    var _tabName = { home: "홈", explore: "탐색", video: "영상", mymusic: "내 음악", chart: "차트", search: "검색", settings: "설정" }[S.tab] || String(S.tab || "");
    if (_tabName) curLine += " 지금 보고 있는 탭: " + _tabName + ".";
    if (S.lastQ) curLine += " 방금 검색한 말: " + S.lastQ + ".";
    var lines = lib.slice(0, 40).map(function(x){ return "- " + x.title + (x.artist ? " / " + x.artist : ""); }).join("\n");
    var wantSimilar = /비슷|닮은|같은 분위기|추천|비슷한 곡/.test(q);
    var prompt = "너는 음악 앱 'MuseWave'의 AI 음악 친구야. " + curLine + "\n" +
      (lines ? "사용자가 저장한 곡(일부):\n" + lines + "\n" : "") +
      "사용자 질문: \"" + q + "\"\n\n" +
      (wantSimilar
        ? "질문에 어울리는 '비슷한 곡' 10개를 골라 줘. 저장한 곡을 우선하고, 부족하면 실제로 있는 곡으로 채워. 지금 곡은 빼고 같은 가수는 1곡까지. 이모지는 쓰지 마.\n" +
          "첫 줄은 짧은 설명 한 문장, 그다음 줄부터 '곡제목 - 가수' 형식으로 10줄만 적어. 예시)\n비슷한 곡을 골라 봤어요.\n밤편지 - 아이유\n사건의 지평선 - 윤하"
        : "쉬운 한국어로 3~5문장, 줄바꿈으로 나눠서 다정하게 답해 줘. 사용자 이름은 부르지 마. 모르면 모른다고 해. 목록 기호(#, **, -)는 쓰지 마.");
    (wantSimilar ? aiSongPick(prompt, ["fast", "ko"], 800) : aiPost(prompt, "fast", 600).then(function(text){ return { songs: [], say: "", raw: text }; })).then(function(res){
      var text = res.raw;
      if (wantSimilar){
        var wants = res.songs || [];
        var say = res.say ? String(res.say) : "비슷한 곡을 골라 봤어요.";
        return buildFromWants(wants, lib, 10).then(function(tracks){
          var curId = S.cur ? String(S.cur.id) : "";
          var kept = tracks.filter(function(t){ return String(t.id) !== curId; });
          if (kept.length){ aiChatPush("ai", say, kept); return; }
          return localSimilar(S.cur).then(function(local){
            var localKept = (local || []).filter(function(t){ return String(t.id) !== curId; });
            aiChatPush("ai", localKept.length ? "AI가 고른 곡을 찾지 못해서, 저장한 곡에서 비슷한 분위기로 골라 봤어요." : say, localKept);
          });
        });
      }
      aiChatPush("ai", text);
    }).catch(function(err){
      aiChatPush("ai", "지금은 AI에게 물어보지 못했어요. 잠시 뒤에 다시 물어봐 주세요.");
    }).then(function(){
      S.aiChatBusy = false;
      S.aiScroll = true;
      render();
    });
  }
  function tasteStats(){
    var lib = libForAi(200);
    var counts = S.playCounts || {};
    var played = [];
    Object.keys(counts).forEach(function(k){
      var t = findTrack(k);
      if (!t || !counts[k]) return;
      played.push({ title: cleanTitle(t.title || t.name) || t.title || t.name, artist: t.artist || t.channel || "", n: counts[k] });
    });
    played.sort(function(a, b){ return b.n - a.n; });
    var moods = MOODS.map(function(m){
      var n = 0;
      lib.forEach(function(x){
        var hay = (x.title + " " + x.artist).toLowerCase();
        for (var i = 0; i < m.words.length; i++){ if (hay.indexOf(String(m.words[i]).toLowerCase()) >= 0){ n++; return; } }
      });
      return { name: m.name, n: n };
    });
    var unplayed = lib.filter(function(x){ return !counts[x.id]; });
    return {
      lib: lib, played: played.slice(0, 12), totalPlays: played.reduce(function(a, b){ return a + b.n; }, 0),
      moods: moods, unplayed: unplayed, recent: (S.recentTracks || []).slice(0, 10)
    };
  }
  function analyzeTaste(){
    if (S.aiTasteBusy){ toast("지금 분석하고 있어요"); return; }
    var st = tasteStats();
    if (!st.lib.length && !st.played.length){
      toast("아직 들은 기록이 없어요. 곡을 몇 곡 들어 보면 분석할 수 있어요");
      return;
    }
    S.aiTasteBusy = true;
    render();
    var lines = st.played.map(function(x){ return "- " + x.title + (x.artist ? " / " + x.artist : "") + " · " + x.n + "회"; }).join("\n");
    var recentLines = st.recent.map(function(t){ return "- " + (cleanTitle(t.title || t.name) || t.title || "") + (t.artist ? " / " + t.artist : ""); }).join("\n");
    var moodLine = st.moods.filter(function(m){ return m.n; }).map(function(m){ return m.name + " " + m.n + "곡"; }).join(", ") || "아직 없음";
    var hidden = st.unplayed.slice(0, 25).map(function(x){ return "- " + x.title + (x.artist ? " / " + x.artist : ""); }).join("\n");
    var prompt = "너는 음악 앱 'MuseWave'의 AI 음악 취향 분석가야. 아래는 사용자의 실제 기록이야.\n" +
      "저장한 곡 " + st.lib.length + "곡, 총 재생 " + st.totalPlays + "회\n" +
      "많이 들은 곡:\n" + (lines || "- 없음") + "\n" +
      "최근 들은 곡:\n" + (recentLines || "- 없음") + "\n" +
      "곡 이름으로 본 분위기: " + moodLine + "\n" +
      "아직 안 들어본 곡:\n" + (hidden || "- 없음") + "\n\n" +
      "1) 취향을 3~4문장으로 다정하게 분석해 줘. 곡 이름을 근거로 들어. 사용자 이름은 부르지 마.\n" +
      "2) 아직 안 들어본 곡 중 취향에 맞을 곡을 골라 줘. 없으면 picks는 빈 배열로 둬.\n" +
      "이모지는 쓰지 마. 설명 없이 아래 JSON 하나만 출력해.\n" +
      "{\"text\":\"분석 문장\",\"picks\":[{\"title\":\"곡\",\"artist\":\"가수\"}]}";
    aiJsonAsk(prompt, ["fast", "ko"], 900, "text").then(function(res){
      var d = res.obj;
      var body = (d && d.text) ? String(d.text) : "";
      var wants = (d && Array.isArray(d.picks)) ? d.picks : [];
      return buildFromWants(wants, st.lib, 0).then(function(tracks){
        S.aiTaste = { text: stripEmoji(body), picks: tracks, at: Date.now(), n: st.lib.length, plays: st.totalPlays };
        try { localStorage.setItem("mw_ai_taste", JSON.stringify(S.aiTaste)); } catch(e){}
      });
    }).catch(function(err){
      var msg = (err && err.message) || "AI에 연결하지 못했어요";
      S.aiTaste = { text: (S.aiTaste && S.aiTaste.text) || "", picks: (S.aiTaste && S.aiTaste.picks) || [],
        at: (S.aiTaste && S.aiTaste.at) || 0, err: "취향을 분석하지 못했어요. " + msg };
    }).then(function(){
      S.aiTasteBusy = false;
      render();
    });
  }
  function similarPrompt(t){
    var title = cleanTitle(t.title || t.name) || t.title || t.name || "";
    return "지금 듣는 곡: " + title + (t.artist ? " / " + t.artist : "") + "\n\n" +
      "위 곡과 분위기가 비슷한 '다른' 곡 6개를 골라 줘.\n" +
      "지킬 것: 지금 곡은 빼고, 같은 가수는 1곡까지, 6곡 모두 서로 다른 곡. 실제로 있는 곡만. 이모지는 쓰지 마.\n" +
      "설명 없이 '곡제목 - 가수' 형식으로 6줄만 적어.\n" +
      "예시)\n밤편지 - 아이유\n사건의 지평선 - 윤하";
  }
  function fetchSimilar(t){
    var key = String((t && t.id) || "") + "|" + String((t && (t.title || t.name)) || "");
    if (S.simCache[key]) return Promise.resolve(S.simCache[key]);
    return aiSongPick(similarPrompt(t), ["fast", "ko"], 600).then(function(res){
      var wants = res.songs || [];
      return buildFromWants(wants, libForAi(90), 3).then(function(tracks){
        var curId = String((t && t.id) || "");
        var out = (tracks || []).filter(function(x){ return x && String(x.id) !== curId; });
        if (!out.length) return localSimilar(t);
        S.simCache[key] = out;
        return out;
      });
    }).catch(function(){ return localSimilar(t); });
  }
  function localSimilar(t){
    var _ls = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0041A 가수·제목은 글자만 비교해요 */
    var _lt = _ls(t && t.title) || _ls(t && t.name); /* 261221-MD0041A */
    var key = String((t && t.id) || "") + "|" + _lt;
    if (S.simCache[key]) return Promise.resolve(S.simCache[key]);
    var lib = libForAi(200);
    var artist = _ls(t && t.artist).toLowerCase(); /* 261221-MD0041A */
    var words = _lt.toLowerCase().split(/\s+/).filter(function(w){ return w.length > 1; });
    var score = [];
    lib.forEach(function(x){
      if (String(x.id) === String(t && t.id)) return;
      var s = 0;
      var _xa = _ls(x && x.artist).toLowerCase(); /* 261221-MD0041A 목록 가수가 글자가 아니어도 멈추지 않아요 */
      if (artist && _xa === artist) s += 2;
      var hay = ((_ls(x && x.title) || _ls(x && x.name)) + " " + _ls(x && x.artist)).toLowerCase(); /* 261221-MD0041A */
      words.forEach(function(w){ if (hay.indexOf(w) >= 0) s += 2; });
      score.push({ x: x, s: s });
    });
    score.sort(function(a, b){ return b.s - a.s; });
    var scored = score.filter(function(e){ return e.s > 0; });
    var pool = scored.length ? scored : score;
    var out = pool.slice(0, 8).map(function(e){
      return { id: e.x.id, title: e.x.title, artist: e.x.artist, thumb: thumbFor(e.x.t), videoId: e.x.t.videoId || e.x.t.video_id || "" };
    });
    if (!out.length && typeof buildRecoRadioPool === "function"){
      var ex = {}; if (t && t.id != null) ex[String(t.id)] = 1;
      out = buildRecoRadioPool(ex).slice(0, 8);
    }
    if (!out.length){
      var curId = String((t && t.id) || "");
      var rawPool = (S.chartItems || []).concat(S.homeItems || [], (S.data && S.data.youtube) || []);
      var seen = {};
      out = rawPool.filter(function(x){
        if (!x || x.id == null) return false;
        var id = String(x.id);
        if (id === curId || seen[id]) return false;
        seen[id] = 1;
        return true;
      }).slice(0, 8);
    }
    rememberAiTracks(out);
    if (out.length) S.simCache[key] = out;
    return Promise.resolve(out);
  }
  function _continueSimilarRadio(cur){
    var ex = {};
    if (cur && cur.id != null) ex[String(cur.id)] = 1;
    (S.queue || []).forEach(function(x){ if (x && x.id != null) ex[String(x.id)] = 1; });
    var add = (typeof buildRecoRadioPool === "function") ? shuffled(buildRecoRadioPool(ex)).slice(0, 15) : [];
    if (!add.length && typeof buildRecoRadioPool === "function"){
      var exCur = {};
      if (cur && cur.id != null) exCur[String(cur.id)] = 1;
      add = shuffled(buildRecoRadioPool(exCur)).slice(0, 15);
    }
    if (!add.length){
      var curId = String((cur && cur.id) || "");
      var rawPool = (S.chartItems || []).concat(S.homeItems || [], (S.data && S.data.youtube) || [], S.recentTracks || []);
      var seen = {};
      add = shuffled(rawPool.filter(function(x){
        if (!x || x.id == null) return false;
        var id = String(x.id);
        if (id === curId || seen[id]) return false;
        seen[id] = 1;
        return true;
      })).slice(0, 15);
    }
    if (add.length){
      var startAt = (S.queue && S.queue.length && S.qidx >= 0) ? (S.qidx + 1) : (S.queue ? S.queue.length : 0);
      S.queue = (S.queue || []).concat(add);
      saveQueue();
      var pick = S.queue[startAt] || add[0];
      playTrack(pick, S.queue);
      toast("비슷한 분위기의 곡을 이어서 틀어요");
      return true;
    }
    if (S.queue && S.queue.length){ nextTrack(); return true; }
    return false;
  }
  function queueSimilar(cur){
    if (!cur) return;
    fetchSimilar(cur).then(function(list){
      var add = (list || []).filter(function(t){
        if (String(t.id) === String(cur.id)) return false;
        for (var i = 0; i < S.queue.length; i++) if (String(S.queue[i].id) === String(t.id)) return false;
        return true;
      });
      if (!add.length){ toast("비슷한 곡을 찾지 못했어요"); return; }
      S.queue = S.queue.concat(add); saveQueue();
      toast("비슷한 곡 " + add.length + "곡을 다음 목록에 담았어요");
    }).catch(function(){ toast("비슷한 곡을 찾지 못했어요"); });
  }
  function autoSimilarNext(){
    var cur = S.cur;
    if (S.repeat === "one" && cur){
      if (S.videoMode && typeof ytReady === "function" && ytReady()){ ytSeek(0); ytPlay(); return; }
      try { aud.currentTime = 0; aud.play(); } catch(e){}
      return;
    }
    if (!cur){ _continueSimilarRadio(null); return; }
    showStatus("비슷한 곡을 찾는 중이에요…", "load");
    var settled = false;
    var guard = setTimeout(function(){
      if (settled) return;
      settled = true;
      showStatus("");
      _continueSimilarRadio(cur);
    }, 15000);
    fetchSimilar(cur).then(function(list){
      if (settled) return;
      settled = true;
      clearTimeout(guard);
      var add = (list || []).filter(function(t){
        if (String(t.id) === String(cur.id)) return false;
        for (var i = 0; i < (S.queue || []).length; i++) if (String(S.queue[i].id) === String(t.id)) return false;
        return true;
      });
      showStatus("");
      if (!add.length){ _continueSimilarRadio(cur); return; }
      var nextPos = (S.queue && S.queue.length && S.qidx >= 0) ? (S.qidx + 1) : (S.queue ? S.queue.length : 0);
      S.queue = (S.queue || []).concat(add);
      saveQueue();
      playTrack(S.queue[nextPos] || add[0], S.queue);
      toast("비슷한 곡을 이어서 틀어요");
    }).catch(function(){
      if (settled) return;
      settled = true;
      clearTimeout(guard);
      showStatus("");
      _continueSimilarRadio(cur);
    });
  }
  function aiTabHtml(){
    var h = "";
    h += '<div class="ai-lead">무료 AI가 저장해 둔 곡을 살펴보고 골라 줘요. 광고도 없고 돈도 들지 않아요.</div>';
    h += '<div class="ai-card"><div class="ai-h">' + IC.spark + '<span>AI 음악 DJ</span></div>' +
      '<div class="ai-p">듣고 싶은 기분이나 상황을 말해 보세요. 그 분위기에 맞춰 목록을 만들고 바로 틀어 드려요.</div>' +
      '<form class="ai-form" id="djForm">' +
      '<input id="djInput" type="text" autocomplete="off" placeholder="예) 퇴근길 신나는 노래" value="' + esc(S.aiDjQ || "") + '"' + (S.aiDj.loading ? ' disabled' : '') + '>' +
      '<button type="submit"' + (S.aiDj.loading ? ' disabled' : '') + '>' + IC.spark + (S.aiDj.loading ? '고르는 중' : '목록 만들기') + '</button></form>';
    h += '<div class="ai-chips"><button class="chip" data-act="ai-dj-liked"' + (S.aiDj.loading ? ' disabled' : '') + '>' + IC.heart + ' 좋아요 곡으로 만들기' + (S.liked.length ? ' (' + S.liked.length + '곡)' : '') + '</button></div>';
    if (S.aiDj.loading){
      h += '<div class="ai-think"><span class="spin"></span>어울리는 곡을 고르는 중이에요…</div>';
    } else if (S.aiDj.at){
      if (S.aiDj.say) h += '<div class="ai-say">' + esc(S.aiDj.say) + '</div>';
      if (S.aiDj.tracks && S.aiDj.tracks.length){
        h += '<div class="sec-t" style="margin:8px 2px 6px"><span class="sec-ttl">' + S.aiDj.tracks.length + '곡</span><span class="sec-act">' +
          '<button class="mini-btn" data-act="ai-dj-save">플리에 담기</button>' +
          '<button class="mini-btn hot" data-act="ai-dj-play">' + IC.play + ' 전체 듣기</button></span></div>' +
          '<div class="list">' + S.aiDj.tracks.map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
        h += '<div class="ai-time">' + (S.aiDj.soft ? 'AI가 잠시 쉬는 중이라 저장한 곡에서 비슷한 분위기로 골랐어요.' : '마음에 안 들면 다른 말로 다시 부탁해 보세요.') + (S.aiDj.why ? ' (' + esc(S.aiDj.why) + ')' : '') + '</div>';
      } else {
        h += '<div class="ai-time">이 말에 맞는 곡을 찾지 못했어요. 다른 말로 다시 말해 주세요.</div>';
      }
    }
    h += '<div class="ai-chips">' + DJ_EXAMPLES.map(function(x){
      return '<button class="chip" data-act="ai-dj-ex" data-q="' + esc(x) + '">' + esc(x) + '</button>';
    }).join("") + '</div></div>';

    h += '<div class="ai-card"><div class="ai-h">' + IC.chat + '<span>음악과 대화하기</span></div>' +
      '<div class="ai-p">' + (S.cur
        ? ('지금 듣는 곡 · ' + esc(songOnly(S.cur.title || S.cur.name, S.cur.artist) || '') + (S.cur.artist ? ' · ' + esc(S.cur.artist) : ''))
        : '듣고 있는 곡이 없어도 괜찮아요. 궁금한 걸 물어보세요.') + '</div>';
    if (S.aiChat.length){
      h += '<div id="aiChatLog">' + S.aiChat.map(function(m){
        return '<div class="ai-msg' + (m.role === "me" ? " me" : "") + '"><div class="who">' + (m.role === "me" ? "나" : "AI") + '</div>' +
          '<div class="bubble">' + esc(m.text) + '</div>' +
          ((m.tracks && m.tracks.length) ? '<div class="list">' + m.tracks.map(function(t){ return trackRow(t, {}); }).join("") + '</div>' : '') + '</div>';
      }).join("") + '</div>';
    }
    if (S.aiChatBusy) h += '<div class="ai-think"><span class="spin"></span>답을 쓰고 있어요…</div>';
    h += '<form class="ai-form" id="chatForm"><input id="chatInput" type="text" autocomplete="off" placeholder="예) 이 노래 무슨 의미야?" value="' + esc(S.aiChatQ || "") + '">' +
      '<button type="submit"' + (S.aiChatBusy ? ' disabled' : '') + '>물어보기</button></form>' +
      '<div class="ai-chips">' + ["이 노래 무슨 의미야?", "비슷한 곡 10개", "이 가수에 대해 알려줘", "이 곡 분위기를 말로 표현하면?"].map(function(x){
        return '<button class="chip" data-act="ai-chat-ex" data-q="' + esc(x) + '">' + esc(x) + '</button>';
      }).join("") + '</div>';
    if (S.aiChat.length) h += '<div class="ai-chips"><button class="chip" data-act="ai-chat-clear">대화 지우기</button></div>';
    h += '<div class="ai-sub">AI 답은 참고용이에요. 가사나 곡 설명은 틀릴 수 있어요.</div></div>';

    h += '<div class="ai-card"><div class="ai-h">' + IC.heart + '<span>음악 취향 분석</span></div>' +
      '<div class="ai-p">이 기기에서 들은 기록으로 취향을 짚어 주고, 아직 안 들어본 곡도 찾아 드려요.</div>';
    if (S.aiTaste && S.aiTaste.text){
      h += '<div class="ai-say">' + esc(S.aiTaste.text) + '</div>';
      if (S.aiTaste.picks && S.aiTaste.picks.length){
        h += '<div class="sec-t" style="margin:8px 2px 4px"><span class="sec-ttl">아직 안 들어본 곡</span><span class="sec-sub">취향에 맞을 것 같아요</span></div>' +
          '<div class="list">' + S.aiTaste.picks.map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
      }
      if (S.aiTaste.at) h += '<div class="ai-time">' + (whenAgo(S.aiTaste.at) ? whenAgo(S.aiTaste.at) + ' 본 분석이에요.' : '저장된 분석이에요.') + '</div>';
    }
    if (S.aiTaste && S.aiTaste.err) h += '<div class="ai-time">' + esc(S.aiTaste.err) + '</div>';
    if (S.aiTasteBusy) h += '<div class="ai-think"><span class="spin"></span>기록을 살펴보는 중이에요…</div>';
    h += '<div class="ai-chips"><button class="chip" data-act="ai-taste"' + (S.aiTasteBusy ? ' disabled' : '') + '>' +
      ((S.aiTaste && S.aiTaste.text) ? '다시 분석하기' : '취향 분석하기') + '</button></div></div>';

    h += '<div class="ai-card"><div class="ai-switch"><div class="lb">비슷한 곡 자동 재생<span>목록이 끝나면 비슷한 곡을 찾아 이어서 틀어요</span></div>' +
      '<button class="sw' + (S.autoSimilar ? " on" : "") + '" data-act="ai-autosimilar" aria-label="비슷한 곡 자동 재생"><i></i></button></div></div>';
    /* 261223-MUSIC-013: 대기 상태에도 늘 보이던 안내 문구는 실제로 답을 기다리는 동안에만 */
    if (S.aiChatBusy || S.aiTasteBusy) h += '<div class="ai-sub" style="margin:8px 2px 0">인공지능이 답을 준비하고 있어요. 느릴 때는 조금만요.</div>';
    return h;
  }

  /* AP044: stale-while-revalidate — 저장해 둔 목록을 먼저 바로 그리고, 뒤에서 새로 받아 갱신해요 */
  var SWR_TTL = 10 * 60 * 1000;
  function swrKey(url){ return "mw_swr:" + url; }
  function swrRead(url, maxAge){
    try {
      var raw = localStorage.getItem(swrKey(url));
      if (!raw) return null;
      var o = JSON.parse(raw);
      var now = Date.now();
      if (!o || typeof o.t !== "number" || !isFinite(o.t) || o.t <= 0 || o.t > now || !o.d) return null; /* 261221-MD0058A 유한하고 지금보다 과거인 저장 시각만 캐시로 받아요 */
      if (maxAge && (now - o.t) > maxAge) return null;
      return o.d;
    } catch(e){ return null; }
  }
  function swrWrite(url, data){
    try { localStorage.setItem(swrKey(url), JSON.stringify({ t: Date.now(), d: data })); } catch(e){}
  }
  function fetchJSONSWR(url, opts, onCached){
    var cached = swrRead(url, (opts && opts.maxAge) || SWR_TTL);
    if (cached && typeof onCached === "function"){ try { onCached(cached); } catch(e){} }
    var _fp=null; /* 261221-MD0021C 동기 오류여도 실패 안내·재시도 길로 가요 */
    try { _fp = fetch(url, opts && opts.fetchOpts); } catch(e){ _fp = Promise.reject(e); }
    return Promise.resolve(_fp).then(function(r){
      if (!r.ok) throw new Error("응답 " + r.status);
      return r.json();
    }).then(function(d){ swrWrite(url, d); return d; });
  }

  function loadList(){
    try { syncAdminFromServer(); } catch(e){}
    var _lp=null; /* 261221-MD0021C 동기 오류여도 실패 안내·재시도 길로 가요 */
    try { _lp = fetchJSONSWR(API + "/list", {}, function(d){
      var _pool = function(v){ return Array.isArray(v) ? v.filter(function(t){ return t && typeof t === "object"; }) : []; }; // 261220-MD1902A
      S.data = {
        upload: _pool(d && d.upload), nas: _pool(d && d.nas),
        chart: _pool(d && d.chart), youtube: _pool(d && d.youtube)
      };
      if (!S.listLoaded && (S.data.upload.length + S.data.youtube.length + S.data.chart.length) > 0) S.listLoaded = true;
      render();
    }); } catch(e){ _lp = Promise.reject(e); }
    Promise.resolve(_lp).then(function(d){
      var _pool = function(v){ return Array.isArray(v) ? v.filter(function(t){ return t && typeof t === "object"; }) : []; }; // 261220-MD1902A
      S.data = {
        upload: _pool(d && d.upload), nas: _pool(d && d.nas),
        chart: _pool(d && d.chart), youtube: _pool(d && d.youtube)
      };
      S.listLoaded = true; S.listErr = "";
      render();
      tryDeepLink();
      refillCovers(false);
    }).catch(function(){
      toast("목록을 불러오지 못했어요");
      S.listErr = "목록을 불러오지 못했어요";
      try { render(); } catch(e){}
      /* 목록을 못 받으면 홈 카드가 '곡이 없어요'로 굳어 버려요. 몇 번 다시 시도해요. */
      S.listTries = (S.listTries || 0) + 1;
      if (S.listTries <= 3) setTimeout(loadList, 1500 * S.listTries);
    });
  }

  /* AP052: 표지가 없는 내 음악·서버 곡은 서버가 유튜브에서 찾아 채워요.
     채워지면 목록을 조용히 다시 받아 표지를 보여 줍니다. */
  function missingCoverCount(){
    var n = 0;
    [S.data.upload, S.data.nas].forEach(function(pool){
      (pool || []).forEach(function(t){ if (!thumbFor(t)) n++; });
    });
    return n;
  }
  function refillCovers(force){
    if (!missingCoverCount()) return;
    var key = "mw_cover_kick", now = Date.now(), last = 0;
    try { var _raw = localStorage.getItem(key); last = (typeof _raw === "string" && /^\d+$/.test(_raw.trim())) ? Number(_raw.trim()) : 0; if (!(last > 0 && last <= now)) last = 0; } catch(e){} /* 261221-MD0054A 미래·16진·지수 시각이면 표지 채우기가 계속 막히던 것 방지 */
    if (!force && now - last < 20 * 60 * 1000) return;
    try { localStorage.setItem(key, String(now)); } catch(e){}
    var round = 0;
    function startRound(){
      round++;
      var q = (force && round === 1) ? "?force=1" : "";
      var _cbp=null; /* 261221-MD0031B 동기 오류여도 다음 차례로 넘어가요 */
      try{ _cbp=fetch(API + "/cover-backfill" + q); }catch(e){ _cbp=Promise.reject(e); }
      Promise.resolve(_cbp).then(function(){
        setTimeout(function(){ poll(1); }, 3500);
      }).catch(function(){ next(); }); /* 261221-MD0031B */
    }
    function refreshList(then){
      var _rlp=null, _rldone=false; /* 261221-MD0032A 실패해도 다음 차례로 넘어가요 */
      function _rlfin(){ if (_rldone) return; _rldone=true; if (then) then(); }
      try{ _rlp=fetch(API + "/list"); }catch(e){ _rlp=Promise.reject(e); }
      Promise.resolve(_rlp).then(function(r){ return r.json(); }).then(function(j){ /* 261221-MD0032A */
        var _pool2 = function(v){ return Array.isArray(v) ? v.filter(function(t){ return t && typeof t === "object"; }) : []; }; // 261220-MD1902A
        S.data = { upload: _pool2(j && j.upload), nas: _pool2(j && j.nas), chart: _pool2(j && j.chart), youtube: _pool2(j && j.youtube) };
        if (!adminMode()) S.data.nas = [];
        if (S.tab === "mymusic" || S.tab === "home"){
          var vv = $("view"), y = vv ? vv.scrollTop : 0;
          render();
          if (vv) { try { vv.scrollTop = y; } catch(e){} }
        }
        _rlfin();
      }).catch(function(){ try{ _rlfin(); }catch(e){} }); /* 261221-MD0032A */
    }
    function poll(n){
      var _csp=null; /* 261221-MD0031B 동기 오류여도 다음 차례로 넘어가요 */
      try{ _csp=fetch(API + "/cover-backfill?status=1"); }catch(e){ _csp=Promise.reject(e); }
      Promise.resolve(_csp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0031B */
        if (!d) return;
        if (d.running && n < 20){ setTimeout(function(){ poll(n + 1); }, 4000); return; }
        if (d.filled) refreshList(next); else next();
      }).catch(function(){ next(); }); /* 261221-MD0031B */
    }
    function next(){
      if (!missingCoverCount() || round >= 3) return;
      setTimeout(startRound, 1500);
    }
    startRound();
  }

  /* AP034: 저장된 유튜브 곡도 앨범아트(유튜브 썸네일)로 보여주기 */
  /* AP052: hqdefault는 위아래 검은 띠가 있어요 → 16:9 maxresdefault를 먼저 쓰고,
     없으면 mqdefault → default 순서로 내려가요(검은 띠 없는 규격만 씀) */
  function ytThumb(vid){ return vid ? "https://i.ytimg.com/vi/" + encodeURIComponent(vid) + "/maxresdefault.jpg" : ""; }
  function nextThumb(u){
    /* 261217-SG06: mqdefault 가 없는 영상이 있어(예: Lccy1BzBTTs) hqdefault 를 마지막 안전판으로 둬요.
       (AP052: 검은 띠 없는 maxres → mqdefault 를 먼저 쓰고, 둘 다 없을 때만 hqdefault) */
    if (/maxresdefault\.jpg/i.test(u)) return u.replace(/maxresdefault\.jpg/i, "mqdefault.jpg");
    if (/hq720\.jpg/i.test(u)) return u.replace(/hq720\.jpg/i, "mqdefault.jpg");
    if (/mqdefault\.jpg/i.test(u)) return u.replace(/mqdefault\.jpg/i, "hqdefault.jpg");
    if (/hqdefault\.jpg/i.test(u)) return u.replace(/hqdefault\.jpg/i, "default.jpg");
    return "";
  }
  /* 261213-73: 마지막까지 실패하면 빈칸으로 두지 않고 곡에서 뽑은 색 표지를 그려요 */
  function artPlaceholder(img){
    try {
      var p = img.parentNode;
      var txt = String(img.getAttribute("alt") || "") + "|" + String(img.getAttribute("src") || "");
      var h = 0, i;
      for (i = 0; i < txt.length; i++){ h = (h * 31 + txt.charCodeAt(i)) % 360; }
      if (p){
        p.style.background = "linear-gradient(140deg,hsl(" + h + ",42%,47%) 0%,hsl(" + ((h + 16) % 360) + ",36%,29%) 100%)";
        try { p.classList.add("art-ph"); } catch(e){}
      }
      img.style.visibility = "hidden";
    } catch(e){}
  }
  function artFallback(img){
    if (!img) return;
    var s = img.getAttribute("src") || "", next = "";
    /* 261222 앨범깨짐: 공개 경로 커버 프록시가 유튜브 썸네일을 403으로 막는데
       폴백이 프록시 안에서만 돌아 전부 실패→초록 플레이스홀더가 됐어요.
       프록시 실패 시 원본 직접 주소로 넘어가고, 그 다음에야 규격을 낮춥니다. */
    var tries = parseInt(img.getAttribute("data-art-fb") || "0", 10) || 0;
    if (tries >= 4){ artPlaceholder(img); return; }
    if (s.indexOf(COVER_API) === 0){
      var m = s.match(/[?&]u=([^&]+)/);
      if (m){ var _u = m[1]; try { _u = decodeURIComponent(m[1]); } catch(_e){ _u = m[1]; } if (/^https?:\/\//i.test(_u)) next = _u; }
    } else {
      next = nextThumb(s);
    }
    if (next && next !== s){ img.setAttribute("data-art-fb", String(tries + 1)); img.setAttribute("src", next); return; }
    artPlaceholder(img);
  }
  document.addEventListener("error", function(e){
    var t = e.target;
    if (t && t.tagName === "IMG") artFallback(t);
  }, true);
  /* 261222 재생화면플레이스홀더: maxres 없는 옛 영상은 유튜브가 404와 함께
     회색 점 세 개 플레이스홀더(120x90)를 줘서 error가 안 뜨고 그대로 보여요.
     load에서 실제 크기를 보고 규격을 낮춥니다(default 120x90은 정상이라 제외). */
  document.addEventListener("load", function(e){
    var t = e.target;
    if (!t || t.tagName !== "IMG") return;
    if (t.naturalWidth > 120 || t.naturalHeight > 90) return;
    var s = t.getAttribute("src") || "";
    try { s = decodeURIComponent(s); } catch(_e){}
    if (/i\.ytimg\.com\/vi\/[^\/]+\/(maxresdefault|hq720|sddefault|mqdefault|hqdefault)\.jpg/i.test(s)) artFallback(t);
  }, true);
  /* AP052: 표지가 없는 곡은 곡 이름에서 뽑은 색으로 그라데이션 표지를 그려요 */
  function hueOf(t){
    var s = String((t && (t.title || t.name)) || "") + "|" + String((t && (t.artist || t.channel)) || "");
    var h = 0, i;
    for (i = 0; i < s.length; i++){ h = (h * 31 + s.charCodeAt(i)) % 360; }
    return h;
  }
  function artBg(t){
    var h = hueOf(t);
    return "linear-gradient(140deg,hsl(" + h + ",42%,47%) 0%,hsl(" + ((h + 16) % 360) + ",36%,29%) 100%)";
  }
  function hueTint(el, t){
    if (!el) return;
    var h = hueOf(t || {});
    el.style.setProperty("--ft1", "hsla(" + h + ",45%,44%,.62)");
    el.style.setProperty("--ft2", "hsla(" + ((h + 34) % 360) + ",42%,20%,.88)");
  }
  function _isDeadCoverUrl(u){
    return !u || /cdn\.guyso\.me/i.test(String(u));
  }
  var _coverIdxCache = { sig: "", map: null, titleMap: null };
  function _coverPoolBuild(){
    var pools = [
      (S.chartItems || []),
      (S.homeItems || []),
      (S.data && S.data.chart) || [],
      (S.data && S.data.youtube) || [],
      (S.data && S.data.upload) || [],
      (S.data && S.data.nas) || []
    ];
    var sig = pools.map(function(a){ return a.length; }).join(",");
    if (_coverIdxCache.sig === sig && _coverIdxCache.map) return _coverIdxCache;
    var map = {}, titleMap = {};
    for (var pi = 0; pi < pools.length; pi++){
      var arr = pools[pi];
      for (var i = 0; i < arr.length; i++){
        var x = arr[i];
        if (!x || typeof x !== "object") continue;
        var u = x.thumb || x.img || x.thumbnail || "";
        if (_isDeadCoverUrl(u)){
          var xv = x.videoId || x.video_id || "";
          if (!xv && x.name && /^[A-Za-z0-9_-]{11}\.m4a$/.test(String(x.name))) xv = String(x.name).slice(0, 11);
          if (xv) u = ytThumb(xv);
        }
        if (!u || _isDeadCoverUrl(u)) continue;
        var nt = (typeof _normChartTitle === "function") ? _normChartTitle(x.title || x.name) : String(x.title || x.name || "").trim().toLowerCase();
        var na = (typeof _normChartArtist === "function") ? _normChartArtist(x.artist) : String(x.artist || "").trim().toLowerCase();
        if (nt){
          var k = nt + "|" + na;
          if (!map[k]) map[k] = u;
          if (!titleMap[nt]) titleMap[nt] = u;
        }
      }
    }
    _coverIdxCache = { sig: sig, map: map, titleMap: titleMap };
    return _coverIdxCache;
  }
  function _resolveLocalCover(t){
    if (!t || typeof t !== "object") return "";
    if (t._resolvedThumb) return t._resolvedThumb;
    var idx = _coverPoolBuild();
    var nt = (typeof _normChartTitle === "function") ? _normChartTitle(t.title || t.name) : String(t.title || t.name || "").trim().toLowerCase();
    var na = (typeof _normChartArtist === "function") ? _normChartArtist(t.artist) : String(t.artist || "").trim().toLowerCase();
    var found = (nt && idx.map[nt + "|" + na]) || (nt && !na && idx.titleMap[nt]) || "";
    if (found) t._resolvedThumb = found;
    return found;
  }
  function thumbFor(t){
    if (!t) return "";
    var th = t.thumb || t.img || t.thumbnail || ""; /* AA069: 차트 img만 있는 곡도 앨범사진 표시 */
    if (_isDeadCoverUrl(th)) th = "";
    if (/i\.ytimg\.com\/vi\/[^\/]+\/(hq|sd)default\.jpg/i.test(th)) th = th.replace(/\/(hq|sd)default\.jpg/i, "/maxresdefault.jpg");
    if (th) return th;
    var v = t.videoId || t.video_id || "";
    if (!v && t.name && /^[A-Za-z0-9_-]{11}\.m4a$/.test(String(t.name))) v = String(t.name).slice(0, 11);
    if (v) return ytThumb(v);
    return _resolveLocalCover(t);
  }
  /* AP052: 목록용 작은 표지 — 큰 그림(maxres)은 데이터가 커서 목록엔 mq를 써요 */
  function thumbSm(t){
    var u = thumbFor(t);
    if (/i\.ytimg\.com\/vi\//i.test(u)) u = u.replace(/maxresdefault\.jpg/i, "mqdefault.jpg");
    return u;
  }
  /* 261219-GATE1: 곡·가사가 화면에 나가기 전 한곳에서 거르는 입구.
     제목 장식·채널명·괄호 광고를 떼고 곡 이름과 가수 이름 중심으로,
     태그는 검증된 것만 깔끔하게(중복·소속사·가수 이름 반복·내부 표시 제거).
     공식 음원·뮤직비디오·무대 구분은 그대로 유지해요. */
  var MW_GATE_DROP_TAG = { "공식":1, "가수확인필요":1, "확인필요":1, "미확인":1, "아이돌 직캠":1,
    "하이브":1, "에스엠":1, "와이지":1, "제이와이피":1, "스타쉽":1, "큐브":1, "플레디스":1, "쏘스뮤직":1 };
  function mwGate(t){
    t = t || {};
    var artist = "";
    try { artist = aiArtistFor(t) || t.artist || t.channel || t.group_label || ""; } catch(e){ artist = t.artist || ""; }
    artist = String(artist || "").replace(/\s*-\s*Topic\s*$/i, "").replace(/\s*(?:공식|official)\s*(?:channel|video|music|mv)?\s*$/i, "").trim();
    var title = "";
    try { title = cleanTitle(t.title || t.name || "") || ""; } catch(e){ title = String(t.title || t.name || ""); }
    title = String(title).replace(/^\s*\[[^\]]*\]\s*/, "").replace(/^[\u2018\u2019"\u201c\u201d\s]+|[\u2018\u2019"\u201c\u201d\s]+$/g, "").trim();
    if (artist){
      var escRe = artist.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      title = title.replace(new RegExp("^" + escRe + "\\s*[-\u2013\u2014:]\\s*", "i"), "").trim();
    }
    title = title.replace(/^[A-Za-z0-9 .&\-]{2,30}\s+-\s+(?=[가-힣\u2018\u2019"\u201c\u201d])/, "").trim();
    var seen = {}, tags = [];
    (Array.isArray(t.tags) ? t.tags : []).forEach(function(x){
      var v = String(x == null ? "" : x).trim();
      if (!v || MW_GATE_DROP_TAG[v] || seen[v]) return;
      if (artist && v === artist) return;
      if (/확인|미상|unknown/i.test(v)) return;
      seen[v] = 1; tags.push(v);
    });
    return { title: title || String(t.title || t.name || ""), artist: artist, tags: tags.slice(0, 3) };
  }
  function tagsOf(t){ return mwGate(t).tags; }
  function tagsHtml(t){
    var a = tagsOf(t);
    if (!a.length) return "";
    return '<div class="tags">' + a.map(function(x){ return '<span class="tag">' + esc(x) + '</span>'; }).join("") + '</div>';
  }
  function trackRow(t, opts){
    opts = opts || {};
    if (opts && opts.showHidden !== true && typeof mwHiddenHas === "function" && mwHiddenHas(t && t.id)) return "";
    var playing = S.cur && S.cur.id === t.id;
    var offc = ""; /* 261219-297: 목록 행 공식 배지 남발 숨김 */
    var tagTxt = (t.tag && String(t.artist || "").indexOf(t.tag) < 0) ? t.tag : "";
    var _gate = mwGate(t);
    var _art0 = _gate.artist || "가수 미상";
    var sub = [_art0, tagTxt, t.duration ? fmt(t.duration) : "", t._plays ? t._plays + "번 들음" : ""].filter(Boolean).join(" · ");
    var th = thumbFor(t);
    var art = th ? '<img loading="lazy" src="' + esc(thumbSm(t)) + '" alt="">' : IC.note;
    var rankHtml = opts.rank ? '<div class="rank' + (opts.rank <= 3 ? " top3" : "") + '">' + opts.rank + (opts.delta || "") + '</div>' : "";
    var btns = '<button class="pbtn play" data-act="play" data-id="' + esc(t.id) + '" title="듣기">' + (playing && !aud.paused ? IC.pause : IC.play) + '</button>' +
      '<button class="pbtn like' + (isLiked(t.id) ? ' on' : '') + '" data-act="like" data-id="' + esc(t.id) + '" title="좋아요">' + IC.heart + '</button>' +
      '<button class="pbtn" data-act="menu" data-id="' + esc(t.id) + '" title="더 보기">' + IC.dots + '</button>';
    var _hb = (mwHeardBefore(t) ? '<span class="tag hb">들은 곡</span>' : '') + (mwLikedSame(t) ? '<span class="tag lb">좋아요</span>' : '');
    var _badge = _hb ? '<div class="tags">' + _hb + '</div>' : '';
    var tTitle = esc(_gate.title);
    var titleHtml = (playing && String(t.title || t.name || "").length > 24)
      ? '<div class="title marq"><span class="marq-in"><span>' + tTitle + offc + '</span><span aria-hidden="true">' + tTitle + '</span></span></div>'
      : '<div class="title">' + tTitle + offc + '</div>';
    return '<div class="row' + (playing ? " playing" : "") + '" data-id="' + esc(t.id) + '">' + rankHtml +
      '<div class="thumb"' + (th ? '' : ' style="background:' + artBg(t) + '"') + '>' + art + '</div>' +
      '<div class="meta">' + titleHtml + '<div class="sub">' + esc(sub) + '</div>' + tagsHtml(t) + _badge + '</div>' +
      '<div class="acts">' + btns + '</div></div>';
  }

  function findTrack(id){
    /* 261213: 영상 탭(공연·직캠·쇼미·킬링보이스)은 stageCatalog 에 있어요. 이게 빠져 있어서
       영상 탭 재생 버튼이 곡을 못 찾고 조용히 아무것도 안 했어요. */
    var pools = [S.videoCatalog || [], S.stageCatalog || [], S.data.upload, S.data.nas, S.data.chart, S.data.youtube, S.searchRes, (S.videoExtra || []), S.playlist, S.chartItems, S.homeItems, S.queue, S.recentTracks, S.aiPool, S.liked]; /* 261219-297: 홈 TOP100 곡도 더보기 메뉴가 찾도록 S.homeItems 추가 */
    for (var i = 0; i < pools.length; i++){
      for (var j = 0; j < (pools[i] || []).length; j++){
        var t = pools[i][j];
        if (!t) continue;
        if (String(t.id) === String(id) || String(t.videoId) === String(id)) return t;
        var vers = t._versions || t._others;
        if (Array.isArray(vers)){
          for (var v = 0; v < vers.length; v++){
            var vt = vers[v];
            if (vt && (String(vt.id) === String(id) || String(vt.videoId) === String(id))) return vt;
          }
        }
      }
    }
    return null;
  }

  /* 261212-253: 플리 탭을 내 음악 안으로 합쳤어요 — 내가 만든 목록·좋아요·담은 곡을 한자리에서 */
  function myMusicPlaylistHtml(){
    var h = "";
    h += sectionHead("내 플리", S.playlist.length + "곡", S.playlist.length ? "playlist" : "");
    if (!S.playlist.length){
      h += '<div class="empty">아직 담은 곡이 없어요.<br>곡 옆의 [+ 내 플리]나 곡 메뉴에서 담아 보세요!</div>';
    } else {
      h += '<div class="chips"><button class="chip" data-act="share-list">' + IC.link + ' 목록 링크 복사</button></div><div class="list">' +
        S.playlist.map(function(t){ return trackRow(t, { inPl: true, del: true }); }).join("") + '</div>';
    }
    h += sectionHead("❤️ 좋아요한 곡", S.liked.length + "곡", S.liked.length ? "liked" : "");
    if (S.liked.length){
      h += '<div class="list">' + S.liked.map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
    } else {
      h += '<div class="empty">아직 좋아요한 곡이 없어요.<br>곡 옆 하트(♡)를 누르면 여기에 모여요.</div>';
    }
    /* 261212-129: 플리 탭에 내 목록 관리(만들기·이름 바꾸기·순서) 추가 */
    h += '<div class="sec-t">내 목록 <span class="sec-sub">내 플리 곡을 용도별로 나눈 묶음</span></div>' +
      '<div class="chips"><button class="chip" data-act="mypl-new">+ 새 목록 만들기</button></div>';
    if ((S.mylists||[]).length){
      S.mylists.forEach(function(L){
        h += '<div class="chips">' +
          '<button class="chip" data-act="mypl-playall" data-list="'+esc(L.id)+'">▶ '+esc(L.name)+' ('+L.tracks.length+'곡)</button>' +
          '<button class="chip" data-act="mypl-rename" data-list="'+esc(L.id)+'">이름 바꾸기</button>' +
          '<button class="chip" data-act="mypl-listup" data-list="'+esc(L.id)+'">▲ 위로</button>' +
          '<button class="chip" data-act="mypl-listdown" data-list="'+esc(L.id)+'">▼ 아래로</button>' +
          '<button class="chip" data-act="mypl-dellist" data-list="'+esc(L.id)+'">지우기</button></div>';
        if (L.tracks.length){ h += '<div class="list">' + L.tracks.map(function(t,i){ return myplRow2(t,L,i); }).join("") + '</div>'; }
        else { h += '<div class="empty">빈 목록이에요. 곡 메뉴에서 내 목록에 담아 보세요.</div>'; }
      });
    } else {
      h += (S.playlist.length ? '<div class="empty">내 플리에 담은 곡은 위에 있어요. 나눠 담으려면 + 새 목록을 만들어 보세요.</div>' : '<div class="empty">아직 담은 곡이 없어요. 곡 메뉴에서 내 플리에 담아 보세요.</div>');
    }
    h += savedLyricsHtml();
    return h;
  }

  function sectionHead(title, sub, listId){
    var sh = "";
    if (listId){
      sh = '<span class="sec-act"><button class="mini-btn" data-act="shuffle-list" data-list="' + listId + '">' + IC.shuffle + ' 셔플</button>' +
        '<button class="mini-btn hot" data-act="play-list" data-list="' + listId + '">전체 듣기</button></span>';
    }
    return '<div class="sec-t"><span class="sec-ttl">' + title + '</span> <span class="sec-sub">' + (sub || "") + '</span>' + sh + '</div>';
  }

  function refreshCacheBox(){
    var el = $("cacheBox"); if (!el) return;
    var lsBytes = 0;
    try {
      for (var i = 0; i < localStorage.length; i++){
        var k = localStorage.key(i);
        if (k && (k.indexOf("mw_chart_") === 0 || k.indexOf("mw_prefetch_") === 0)) lsBytes += (localStorage.getItem(k) || "").length;
      }
    } catch(e){}
    function done(usage, quota){
      var box = $("cacheBox"); var pg = $("pgCacheBox");
      var txt = "저장 공간: ";
      if (usage != null) txt += "브라우저에 약 " + fmtBytes(usage) + " 저장됨";
      else txt += "브라우저 저장량은 확인할 수 없어요";
      if (quota) txt += " (전체 " + fmtBytes(quota) + " 중)";
      txt += " · 차트 임시저장 약 " + fmtBytes(lsBytes) + " · [저장 정리하기]를 누르면 차트 임시저장을 비워요.";
      if (box) box.textContent = txt; if (pg) pg.textContent = txt;
    }
    if (navigator.storage && navigator.storage.estimate){
      navigator.storage.estimate().then(function(es){ done(es.usage, es.quota); }).catch(function(){ done(null, null); });
    } else done(null, null);
  }

  function clearChartCache(){
    var freed = 0;
    try {
      var keys = [];
      for (var i = 0; i < localStorage.length; i++){ var k = localStorage.key(i); if (k && (k.indexOf("mw_chart_") === 0 || k.indexOf("mw_prefetch_") === 0)) keys.push(k); }
      keys.forEach(function(k){ freed += (localStorage.getItem(k) || "").length; localStorage.removeItem(k); });
    } catch(e){}
    toast("임시저장 " + fmtBytes(freed) + "를 비웠어요");
    refreshCacheBox();
    render();
  }

  /* 앨범 레일: 버튼·끌기·위치 기억 (직접 연결이라 눌러도 바로 넘어가요) */
  var railDrag = {el:null, x:0, sl:0, on:false};
  function railDragMove(e){
    if (!railDrag.el) return;
    var dx = e.clientX - railDrag.x;
    if (Math.abs(dx) > 8) railDrag.on = true;
    if (railDrag.on) railDrag.el.scrollLeft = railDrag.sl - dx;
  }
  function railDragEnd(){
    if (railDrag.el && railDrag.on) setTimeout(function(){ railDrag.on = false; }, 120);
    railDrag.el = null;
  }
  window.addEventListener("pointermove", railDragMove);
  window.addEventListener("pointerup", railDragEnd);
  window.addEventListener("pointercancel", railDragEnd);
  function bindRail(){
    var v = $("view"); if (!v) return;
    var w = v.querySelector(".rail-wrap");
    if (!w) return;
    var rail = w.querySelector(".rail");
    if (!rail) return;
    var prev = w.querySelector(".rail-nav.prev"), next = w.querySelector(".rail-nav.next");
    if (S.railScrollDate === S.homeDate && typeof S.railScroll === "number"){
      try { rail.scrollLeft = S.railScroll; } catch(e){}
    }
    function syncNav(){
      var max = rail.scrollWidth - rail.clientWidth;
      if (prev) prev.classList.toggle("off", rail.scrollLeft <= 2);
      if (next) next.classList.toggle("off", rail.scrollLeft >= max - 2);
    }
    function smoothTo(target){
      try {
        target = Math.max(0, Math.min(rail.scrollWidth - rail.clientWidth, target));
        var start = rail.scrollLeft, t0 = Date.now(), dur = 320;
        if (Math.abs(target - start) < 2){ rail.scrollLeft = target; syncNav(); return; }
        (function anim(){
          var p = Math.min(1, (Date.now() - t0) / dur);
          var e2 = 1 - Math.pow(1 - p, 3);
          rail.scrollLeft = start + (target - start) * e2;
          if (p < 1) requestAnimationFrame(anim); else syncNav();
        })();
      } catch(err){ try { rail.scrollLeft = target; } catch(e2){} syncNav(); }
    }
    function go(dir){
      smoothTo(rail.scrollLeft + dir * Math.max(200, rail.clientWidth * 0.8));
    }
    rail.addEventListener("scroll", function(){
      S.railScroll = rail.scrollLeft; S.railScrollDate = S.homeDate; syncNav();
    }, {passive:true});
    syncNav();
    if (prev) prev.addEventListener("click", function(e){ e.stopPropagation(); go(-1); });
    if (next) next.addEventListener("click", function(e){ e.stopPropagation(); go(1); });
    rail.addEventListener("pointerdown", function(e){
      if (e.button !== undefined && e.button !== 0) return;
      railDrag = {el: rail, x: e.clientX, sl: rail.scrollLeft, on:false};
    });
    rail.addEventListener("click", function(e){
      if (railDrag.on){ e.preventDefault(); e.stopPropagation(); railDrag.on = false; }
    }, true);
  }

  /* 261212-140: 같은 탭 안에서 다시 그릴 때는 스크롤 위치를 지켜요 (차트 소스·날짜 변경 등) */
  var _lastRenderTab = null;

  /* ---------- 영상 탭: 공식 뮤직비디오 / 공연 영상 ----------
     처음 들어갈 때 서버 영상 목록을 한 번 불러와 기존 곡 자료와 합쳐 보여 줘요.
     아직 못 가져왔어요하면 기존 목록만으로 보여 줘요. 종류는 서버 분류를 먼저 보고,
     없을 때만 제목·채널·태그로 판정해요. */
  var VIDEO_PROGRAMS = [
    ["all", "전체"], ["스케치북", "스케치북"], ["비긴어게인", "비긴어게인"],
    ["열린음악회", "열린음악회"], ["복면가왕", "복면가왕"], ["인기가요", "인기가요"],
    ["뮤직뱅크", "뮤직뱅크"], ["쇼음악중심", "쇼음악중심"], ["엠카운트다운", "엠카운트다운"],
    ["가요대전", "가요대전"], ["불후의명곡", "불후의명곡"], ["더시즌즈", "더시즌즈"],
    ["슈퍼스타K", "슈퍼스타K"], ["쇼미더머니", "쇼미더머니"], ["마마", "마마"], ["K팝스타", "K팝스타"],
    ["나는가수다", "나는가수다"], ["싱어게인", "싱어게인"], ["히든싱어", "히든싱어"],
    ["쇼챔피언", "쇼챔피언"], ["더쇼", "더쇼"], ["라디오", "라디오"], ["콘서트", "콘서트"], ["킬링보이스", "킬링보이스"], ["축제 공연", "축제 공연"]
  ];
  /* 소속사 태그: 와이지를 고르면 블랙핑크·빅뱅처럼 소속 가수 영상이 다 나와요 */
  var VIDEO_AGENCIES = ["와이지", "하이브", "에스엠", "제이와이피", "스타쉽", "큐브", "웨이크원", "더블유엠", "비투비컴퍼니", "이담", "케이큐", "초이크리에이티브랩", "모어비전", "피네이션", "알비더블유", "어비스", "물고기뮤직", "에스케이재원", "테디"]; /* 261213-1011: 자료에 실제로 붙은 소속사 태그를 모두 화면 목록에 올려요 */
  var VIDEO_AGENCY_LABEL = {"와이지":"YG", "에스엠":"SM", "제이와이피":"JYP"};
  function videoAgencyOf(t){
    if (t && Array.isArray(t.agency_tags) && t.agency_tags.length){
      /* 261213: 더블랙레이블은 "테디"로 묶어요 */
      return t.agency_tags.map(function(a){ var s2 = String(a || ""); return /더블랙레이블|the\s*black\s*label/i.test(s2) ? "테디" : s2; });
    }
    var hay = videoHay(t);
    var found = VIDEO_AGENCIES.filter(function(a){ return hay.indexOf(a) >= 0; });
    if (found.indexOf("테디") < 0 && /더블랙레이블|the\s*black\s*label|블랙레이블/i.test(hay)) found.push("테디");
    return found;
  }
  var VIDEO_PROGRAM_ALIAS = {
    "킬링보이스": /킬링보이스|killing\s*voice/i,
    "스케치북": /스케치북|sketchbook/i,
    "비긴어게인": /비긴\s*어게인|begin\s*again/i,
    "열린음악회": /열린\s*음악회|open\s*concert/i,
    "복면가왕": /복면가왕|king\s*of\s*masked\s*singer/i,
    "인기가요": /인기가요|inkigayo/i,
    "뮤직뱅크": /뮤직뱅크|music\s*bank/i,
    "쇼음악중심": /쇼\s*음악중심|음악중심|music\s*core/i,
    "엠카운트다운": /엠카운트다운|m\s*countdown/i,
    "가요대전": /가요대제전|가요대전|가요대축제/i,
    "불후의명곡": /불후의\s*명곡|immortal\s*songs/i,
    "더시즌즈": /더\s*시즌즈|the\s*seasons/i,
    "슈퍼스타K": /슈퍼스타\s*k|superstar\s*k/i,
    "쇼미더머니": /쇼미더머니|show\s*me\s*the\s*money/i,
    "마마": /\bMAMA\b|마마\s*(무대|시상|어워즈)/i,
    "K팝스타": /k팝\s*스타|k-?pop\s*star/i,
    "나는가수다": /나는\s*가수다|i\s*am\s*a\s*singer/i,
    "싱어게인": /싱어게인|sing\s*again/i,
    "히든싱어": /히든싱어|hidden\s*singer/i,
    "쇼챔피언": /쇼챔피언|show\s*champion/i,
    "더쇼": /더\s*쇼(?![가-힣a-z])|the\s*show(?![a-z])/i,
    "라디오": /라디오(?!헤드)|\bradio\b/i,
    "콘서트": /콘서트|concert/i,
    "축제 공연": /축제\s*공연|festival/i
  };
  function videoPref(k, dflt){
    try { return localStorage.getItem(k) || dflt; } catch(e){ return dflt; }
  }
  function videoHay(t){
    var tags = Array.isArray(t.tags) ? t.tags.join(" ") : String(t.tags || "");
    var ptags = Array.isArray(t.program_tags) ? t.program_tags.join(" ") : String(t.program_tags || "");
    var atags = (Array.isArray(t.agency_tags) ? t.agency_tags.join(" ") : "") + " " +
      (Array.isArray(t.artist_tags) ? t.artist_tags.join(" ") : "");
    /* raw_title과 태그는 분류·프로그램·소속사 찾기에만 쓰고 화면 제목에는 쓰지 않아요 */
    return [t.title || "", t.raw_title || "", t.artist || "", t.channel || "", t.video_type || "", tags, ptags, atags].join(" ");
  }
  function videoSourceTag(t){
    var m = String((t && (t.raw_title || t.title)) || "").match(/\b(MBC|KBS2?|SBS|Mnet|JTBC|tvN|EBS)\s?(\d{6})\b/i);
    return m ? (m[1].toUpperCase() + " " + m[2]) : "";
  }
  function videoProgramOf(t){
    if (t && Array.isArray(t.program_tags)){
      for (var j = 0; j < t.program_tags.length; j++){
        var pv = String(t.program_tags[j] || "");
        for (var i2 = 1; i2 < VIDEO_PROGRAMS.length; i2++){
          var kk = VIDEO_PROGRAMS[i2][0];
          if (pv === kk || (VIDEO_PROGRAM_ALIAS[kk] && VIDEO_PROGRAM_ALIAS[kk].test(pv))) return kk;
        }
      }
    }
    var hay = videoHay(t);
    for (var i = 1; i < VIDEO_PROGRAMS.length; i++){
      var k = VIDEO_PROGRAMS[i][0];
      if (VIDEO_PROGRAM_ALIAS[k] && VIDEO_PROGRAM_ALIAS[k].test(hay)) return k;
    }
    return "";
  }
  function videoKindOf(t){
    var vt = String((t && t.video_type) || "").trim();
    if (vt){
      if (/뮤직비디오|music\s*video|official\s*(mv|video)|\bmv\b|공식\s*영상/i.test(vt)) return "mv";
      if (/공연|라이브|live|무대|방송|콘서트|concert|직캠|fancam|퍼포먼스|performance|스테이지|stage/i.test(vt)) return "stage";
      return "";
    }
    var hay = videoHay(t);
    var prog = videoProgramOf(t);
    if (prog) return "stage";
    var cat = "";
    try { cat = classifyYt(t); } catch(e){}
    if (cat === "live" || cat === "broadcast") return "stage";
    if (/live|라이브|공연|콘서트|concert|무대|직캠|fancam|팬캠|앵콜|encore/i.test(hay)) return "stage";
    if (/cover|커버|reaction|리액션|가사|lyrics|반주|karaoke|노래방/i.test(hay)) return "";
    if (/official\s*(music\s*)?video|official\s*mv|뮤직비디오|music\s*video|\bm\/v\b/i.test(hay)) return "mv";
    if (t.official && /공식\s*영상|official\s*video/i.test(hay)) return "mv";
    return "";
  }
  function videoPool(){
    /* 서버 영상 목록을 먼저 넣어 깔끔한 제목·조회수·공식 점수가 중복보다 우선해요 */
    var pools = [S.videoCatalog || [], S.stageCatalog || [], S.searchRes, (S.videoExtra || []), (S.data && S.data.youtube) || [], S.playlist, S.liked, S.recentTracks, S.queue];
    var seen = {}, out = [];
    function add(t){
      if (!t || !(t.title || t.raw_title)) return;
      var vid = t.videoId || t.video_id || "";
      var k = vid ? "v:" + vid : "i:" + String(t.id || "") + "|" + String(t.title || t.raw_title).toLowerCase();
      if (seen[k]){
        var ex = seen[k];
        ["duration", "thumb", "artist", "channel", "views", "official_score", "video_type"].forEach(function(f){
          if ((ex[f] == null || ex[f] === "" || ex[f] === 0) && t[f]) ex[f] = t[f];
        });
        if (!ex.program_tags && t.program_tags) ex.program_tags = t.program_tags;
        if (!ex.agency_tags && t.agency_tags) ex.agency_tags = t.agency_tags;
        if (!ex.artist_tags && t.artist_tags) ex.artist_tags = t.artist_tags;
        if (ex.trust_score == null && t.trust_score != null) ex.trust_score = t.trust_score;
        if (ex.quality_pass == null && t.quality_pass != null) ex.quality_pass = t.quality_pass;
        (t._others || []).forEach(add);
        return;
      }
      var c = Object.assign({}, t);
      if (!c.title) c.title = cleanTitle(c.raw_title) || c.raw_title;
      c.videoId = vid;
      if (!c.id) c.id = vid ? "yt:" + vid : k;
      seen[k] = c;
      out.push(c);
      (t._others || []).forEach(add);
    }
    pools.forEach(function(p){ (p || []).forEach(add); });
    return out;
  }
    /* 음악 아닌 영상(예능·토크·썰·몰아보기 등)은 영상 목록에서 빼요. 음악 표시(무대·직캠·MV 등)가 있으면 살려요. */
  function videoIsNonMusic(t){
    if (!t || !(t.videoId || t.video_id)) return false;
    if (typeof isNonMusicItem === "function" && isNonMusicItem(t)) return true;
    var hay = videoHay(t);
    if (/직캠|fancam|팬캠|무대|공연|라이브|live|콘서트|concert|뮤직비디오|music\s*video|\bmv\b|쇼미더머니|킬링보이스|killing\s*voice|음악|노래|song|가수|아이돌|무대영상|스케치북|불후의명곡|복면가왕|인기가요|뮤직뱅크|음악중심|엠카운트다운|쇼챔피언|더쇼|가요대전|싱어게인|히든싱어|나는가수다|K팝스타|슈퍼스타K|비긴어게인|열린음악회|더시즌즈/i.test(hay)) return false;
    return /예능|토크|썰|몰아보기|라디오|뉴스|다큐|먹방|게임|스포츠|정치|경제|드라마|영화|애니|만화|웹툰|요리|레시피|여행|브이로그|vlog|챌린지|쇼츠|shorts|인터뷰|비하인드|메이킹|예고|티저|트레일러|리액션|리뷰|언박싱|광고|협찬|빗소리|백색소음|asmr|수면|명상|팟캐스트|오디오북|강연|설교/i.test(hay);
  }

  /* 261215-88: 제목 불일치 필터 — 영상 원제목에 곡 이름도 가수 이름도 없으면 다른 곡일 수 있어요.
     확실할 때만 거릅니다: 제목이나 가수 정보가 없으면 막지 않아요. */
  function normHay(s){
    return String(s || "").toLowerCase()
      .replace(/\[[^\]]*\]|\([^)]*\)|【[^】]*】/g, " ")
      .replace(/official|뮤직비디오|music\s*video|\bmv\b|lyrics?|가사|performance|perf\.?|ver\.?|video/gi, " ")
      .replace(/[^0-9a-z가-힣]+/g, " ")
      .replace(/\s+/g, " ").trim();
  }
  function videoTitleMismatch(t){
    if (!t || !(t.videoId || t.video_id)) return false;
    var raw = normHay(t.raw_title);
    if (!raw) return false;
    var title = normHay(t.title);
    var artist = normHay(t.artist);
    if (!title && !artist) return false;
    var rawSquash = raw.replace(/ /g, "");
    if (artist && rawSquash.indexOf(artist.replace(/ /g, "")) >= 0) return false;
    var words = title.split(" ").filter(function(w){ return w.length >= 2; });
    if (!words.length) return false;
    for (var i = 0; i < words.length; i++){
      if (rawSquash.indexOf(words[i]) >= 0) return false;
    }
    return true;
  }
  /* 261216-63: 3중 필터 — ①제목 불일치(기존) ②길이 ③채널.
     모르는 값은 막지 않아요(자료가 비어 있다고 영상을 지우면 안 됨). */
  var VD_BAD_CHANNEL = /뉴스|news|예능|토크|썰|몰아보기|먹방|브이로그|vlog|게임|스포츠|정치|경제|드라마|영화|애니|웹툰|요리|레시피|여행|리뷰|언박싱|광고|협찬|쇼츠|shorts|인터뷰|비하인드|메이킹|예고|티저|빗소리|asmr|백색소음|white\s*noise|수면|명상|meditation|팟캐스트|podcast|오디오북|속보|특보|시사|연예|가십|이슈|ytn|연합뉴스|knn|jtbc\s*뉴스|kbs\s*뉴스|sbs\s*뉴스|mbc\s*뉴스/i;
  var VD_MUSIC_CHANNEL = /official|music|뮤직|kpop|k-pop|records|entertain|엔터|1thek|원더케이|스톤|hybe|하이브|\bsm\b|jyp|\byg\b|starship|스타쉽|genie|지니|mnet|sbs|kbs|mbc|jtbc|tvn|live|concert|콘서트|stage|무대|아이돌|idol|studio|스튜디오/i;
  function videoDurationOk(t){
    var d = +((t && (t.duration || t.length)) || 0) || 0;
    if (!d) return true;          /* 길이 모르면 통과 */
    if (d < 45) return false;     /* 45초 미만: 티저·쇼츠 조각 */
    if (d > 3600) return false;   /* 1시간 초과: 몰아보기·풀공연 모음 */
    return true;
  }
  function videoChannelOk(t){
    var ch = String((t && (t.channel || t.artist)) || "");
    if (!ch) return true;
    if (VD_BAD_CHANNEL.test(ch)) return false;
    if (VD_MUSIC_CHANNEL.test(ch)) return true;
    return true;
  }
  /* 261216-63: 깨진 영상 캐시 — 유튜브가 '없는 영상/잘못된 주소'라고 답한 것만 7일 동안 목록에서 빼요.
     재생 금지(101·150)는 사이트 문제일 수 있어 기록하지 않아요. */
  var MW_BROKEN_KEY = "mw_broken_yt_v1", MW_BROKEN_TTL = 7 * 86400000;
  function mwBrokenMap(){ try { var _m = JSON.parse(localStorage.getItem(MW_BROKEN_KEY) || "{}") || {}; if (!_m || typeof _m !== "object" || Array.isArray(_m)) return {}; var _o = {}; Object.keys(_m).forEach(function(k){ if (typeof _m[k] === "number" && isFinite(_m[k]) && _m[k] > 0) _o[k] = _m[k]; }); return _o; } catch(e){ return {}; } } /* 261220-MD2366B 깨진 저장 모양·시각 아닌 값은 버려 다시 기록돼요 */
  function mwBrokenSave(m){ try { localStorage.setItem(MW_BROKEN_KEY, JSON.stringify(m)); } catch(e){} }
  function mwBrokenPrune(){
    var m = mwBrokenMap(), now = Date.now(), ch = false;
    Object.keys(m).forEach(function(k){ if (!m[k] || now - m[k] > MW_BROKEN_TTL){ delete m[k]; ch = true; } });
    if (ch) mwBrokenSave(m);
    return m;
  }
  function mwBrokenMark(vid){ if (!vid) return; var m = mwBrokenPrune(); m[vid] = Date.now(); mwBrokenSave(m); }
  /* 261219-903: 신고 3회 누적 곡 숨김 목록 */
  var MW_HIDDEN_KEY = "mw_hidden_tracks_v1";
  function mwHiddenMap(){ try { var _m = JSON.parse(localStorage.getItem(MW_HIDDEN_KEY) || "{}") || {}; return (_m && typeof _m === "object" && !Array.isArray(_m)) ? _m : {}; } catch(e){ return {}; } } /* 261220-MD2366B 숨김곡 기억도 다시 쌓여요 */
  function mwHiddenAdd(id){ if (!id) return; var m = mwHiddenMap(); m[String(id)] = Date.now(); try { localStorage.setItem(MW_HIDDEN_KEY, JSON.stringify(m)); } catch(e){} }
  function mwHiddenHas(id){ if (!id) return false; return !!mwHiddenMap()[String(id)]; }
  function mwHeardBefore(t){
    try {
      if (!t) return false;
      if (S.playCounts && S.playCounts[String(t.id)]) return true;
      var tt = String(cleanTitle(t.title || t.name) || "").trim();
      if (!tt) return false;
      var ar = String(t.artist || "").trim();
      return (S.recentTracks || []).some(function(x){
        return String(cleanTitle(x.title || x.name) || "").trim() === tt && String(x.artist || "").trim() === ar;
      });
    } catch(e){ return false; }
  }
  function mwLikedSame(t){
    try {
      if (!t) return false;
      if (isLiked(t.id)) return true;
      var tt = String(cleanTitle(t.title || t.name) || "").trim();
      if (!tt) return false;
      var ar = String(t.artist || "").trim();
      return (S.liked || []).some(function(x){
        return String(cleanTitle(x.title || x.name) || "").trim() === tt && String(x.artist || "").trim() === ar;
      });
    } catch(e){ return false; }
  }
  function mwBrokenHas(vid){ if (!vid) return false; return !!mwBrokenPrune()[vid]; }
  /* 261216-63: 1클릭 영상 교체 — 곡마다 '이 영상으로' 고른 것을 기억해요 */
  var MW_PICK_KEY = "mw_vid_pick_v1";
  function vidPickMap(){ try { var _m = JSON.parse(localStorage.getItem(MW_PICK_KEY) || "{}") || {}; if (!_m || typeof _m !== "object" || Array.isArray(_m)) return {}; var _o = {}; Object.keys(_m).forEach(function(k){ if (typeof _m[k] === "string" && _m[k]) _o[k] = _m[k]; }); return _o; } catch(e){ return {}; } } /* 261220-MD2366B 영상 고르기 기억도 글자 값만 인정해요 */
  function vidPickSet(key, vid){
    if (!key || !vid) return;
    var m = vidPickMap(); m[key] = vid;
    try { localStorage.setItem(MW_PICK_KEY, JSON.stringify(m)); } catch(e){}
  }
  function vidPickOf(key){ return key ? (vidPickMap()[key] || "") : ""; }
  function applyVidPicks(list){
    var picks = vidPickMap(), out = [], groups = {}, order = [];
    (list || []).forEach(function(t){
      var k = videoSongKey(t);
      if (!groups[k]){ groups[k] = []; order.push(k); }
      groups[k].push(t);
    });
    order.forEach(function(k){
      var g = groups[k], pv = picks[k], idx = -1;
      if (pv){ for (var i = 0; i < g.length; i++){ if (String(g[i].videoId || g[i].video_id || "") === pv){ idx = i; break; } } }
      if (idx > 0) g.unshift(g.splice(idx, 1)[0]);
      for (var j = 0; j < g.length; j++) out.push(g[j]);
    });
    return out;
  }
  function videoIsVertical(t){
    var h = videoHay(t);
    return /세로직캠|세로\s*영상|vertical|shorts|쇼츠|9:16/i.test(h);
  }
  function videoPasses(t){
    if (!t) return false;
    if (t.quality_pass === false) return false;
    if (mwBrokenHas(t.videoId || t.video_id)) return false;
    if (videoIsNonMusic(t)) return false;
    if (videoTitleMismatch(t)) return false;
    if (!videoDurationOk(t)) return false;
    if (!videoChannelOk(t)) return false;
    return true;
  }
function videoViews(t){ return +(t.views || t.viewCount || t.view_count || 0) || 0; }
  /* 261213: 좋아요 수 — 서버 자료에 없으면 받아와요. 없으면 0으로 뒤로 가요 (지어내지 않아요) */
  function videoLikes(t){
    var vid = (t && (t.videoId || t.video_id)) || "";
    if (vid && S.videoLikesMap && S.videoLikesMap[vid]) return S.videoLikesMap[vid];
    return +((t && (t.likes || t.likeCount || t.like_count)) || 0) || 0;
  }
  function videoFetchLikes(items){
    if (S.videoLikesFailed) return;
    var ids = [];
    (items || []).forEach(function(t){
      var vid = t.videoId || t.video_id || "";
      if (vid && !(S.videoLikesMap && S.videoLikesMap[vid]) && ids.indexOf(vid) < 0) ids.push(vid);
    });
    if (!ids.length || S.videoLikesLoading) return;
    S.videoLikesLoading = true;
    var _vlp=null; /* 261221-MD0030A 동기 오류여도 좋아요 불러오는 중 표시가 풀려요 */
    try{ _vlp=fetch(API + "/video-stats?ids=" + encodeURIComponent(ids.slice(0, 20).join(","))); }catch(e){ _vlp=Promise.reject(e); }
    Promise.resolve(_vlp).then(function(r){ /* 261221-MD0030A */
      if (!r.ok) throw new Error("stats " + r.status);
      return r.json();
    }).then(function(d){
      S.videoLikesLoading = false;
      var stats = (d && d.stats) || {};
      S.videoLikesMap = S.videoLikesMap || {};
      Object.keys(stats).forEach(function(k){ if (stats[k] && stats[k].likes) S.videoLikesMap[k] = stats[k].likes; });
      if (S.tab === "video") render();
    }).catch(function(){ S.videoLikesLoading = false; S.videoLikesFailed = true; });
  }
  function videoScore(t){
    var sc = +(t && t.official_score);
    if (isFinite(sc) && sc > 0) return sc;
    return (t && t.official) ? 60 : 0;
  }
  /* 영상 탭에 처음 들어갈 때 서버 영상 목록을 한 번 불러와요.
     실패하면 기존 목록을 그대로 보여 주고, 30초 뒤 다시 들어오면 다시 시도해요. */
  function loadVideoCatalog(){
    if (S.videoCatalogLoaded || S.videoCatalogLoading) return;
    if (Date.now() - (S.videoCatalogTryAt || 0) < 30000) return;
    S.videoCatalogLoading = true;
    S.videoCatalogTryAt = Date.now();
    var _vcp=null; /* 261221-MD0030A 동기 오류여도 영상 목록 불러오는 중 표시가 풀려 재시도돼요 */
    try{ _vcp=fetch(API + "/videos", { cache: "no-store" }); }catch(e){ _vcp=Promise.reject(e); }
    Promise.resolve(_vcp).then(function(r){ /* 261221-MD0030A */
      if (!r.ok) throw new Error("videos " + r.status);
      return r.json();
    }).then(function(d){
      var arr = (d && Array.isArray(d.videos)) ? d.videos : (Array.isArray(d) ? d : []);
      S.videoCatalog = arr.filter(function(v){ return v && (v.title || v.raw_title); }).map(function(v){
        var vid = v.video_id || v.videoId || "";
        var c = Object.assign({}, v);
        c.videoId = vid;
        if (!c.title) c.title = cleanTitle(c.raw_title) || c.raw_title || "";
        if (!c.id) c.id = vid ? "yt:" + vid : "v:" + String(c.title).toLowerCase();
        return c;
      });
      S.videoCatalogLoaded = true;
      S.videoCatalogLoading = false;
      if (S.tab === "video") render();
    }).catch(function(){
      S.videoCatalogLoading = false;
      /* 아직 못 가져왔어요: 기존 목록 그대로예요. 화면을 다시 그리지 않아요. */
    });
  }
  /* 무대영상 목록(쇼미더머니·직캠·공식무대·킬링보이스)을 받아와요. 조회수 전부 실제 값이에요. */
  function loadStageCatalog(){
    if (S.stageCatalogLoaded || S.stageCatalogLoading) return;
    if (Date.now() - (S.stageCatalogTryAt || 0) < 30000) return;
    S.stageCatalogLoading = true;
    S.stageCatalogTryAt = Date.now();
    var _scp=null; /* 261221-MD0030A 동기 오류여도 무대영상 불러오는 중 표시가 풀려 재시도돼요 */
    try{ _scp=fetch(API + "/stage-videos", { cache: "no-store" }); }catch(e){ _scp=Promise.reject(e); }
    Promise.resolve(_scp).then(function(r){ /* 261221-MD0030A */
      if (!r.ok) throw new Error("stage-videos " + r.status);
      return r.json();
    }).then(function(d){
      var arr = (d && Array.isArray(d.videos)) ? d.videos : (Array.isArray(d) ? d : []);
      S.stageCatalog = arr.filter(function(v){ return v && (v.title || v.raw_title); }).map(function(v){
        var vid = v.video_id || v.videoId || "";
        var c = Object.assign({}, v);
        c.videoId = vid;
        if (!c.title) c.title = cleanTitle(c.raw_title) || c.raw_title || "";
        if (!c.id) c.id = vid ? "yt:" + vid : "v:" + String(c.title).toLowerCase();
        return c;
      });
      S.stageCatalogLoaded = true;
      S.stageCatalogLoading = false;
      if (S.tab === "video") render();
    }).catch(function(){
      S.stageCatalogLoading = false;
    });
  }

  /* 가수순 구조: 한글 가수 이름으로 묶고, 곡 이름만 보여 줘요.
     원본 제목은 자료에 그대로 두고 화면 표시만 정리해요. */
  var VIDEO_ARTIST_KO = {"10cm":"십센치","jyp":"제이와이피","yg":"와이지","kbs":"케이비에스","shin yong jae":"신용재","mc mong":"엠씨몽","heize":"헤이즈","akmu":"악뮤","akdong musician":"악뮤","(g)i-dle": "(여자)아이들", "1thek": "원더케이", "2ne1": "투애니원", "aespa": "에스파", "agust d": "슈가", "akmu": "악뮤", "an yu-jin": "안유진", "apink": "에이핑크", "astro": "아스트로", "ateez": "에이티즈", "babymonster": "베이비몬스터", "bada": "바다", "baek yerin": "백예린", "bestie": "베스티", "bigbang": "빅뱅", "blackpink": "블랙핑크", "boynextdoor": "보이넥스트도어", "btob": "비투비", "bts": "방탄소년단", "chaewon": "김채원", "cho yong pil": "조용필", "cho yong-pil": "조용필", "cho yongpil": "조용필", "choi sung-hee": "바다", "chung ha": "청하", "danielle": "다니엘", "day6": "데이식스", "enhypen": "엔하이픈", "eunchae": "홍은채", "exo": "엑소", "g-dragon": "지드래곤", "gaeul": "가을", "gain": "가인", "geeks": "긱스", "gidle": "아이들", "girls' generation": "소녀시대", "giselle": "지젤", "got7": "갓세븐", "gummy": "거미", "haerin": "해린", "hanni": "하니", "heize": "헤이즈", "hong eunchae": "홍은채", "huh yunjin": "허윤진", "hwasa": "화사", "hybe labels": "하이브 레이블즈", "hyein": "혜인", "hyungwoo": "형우", "i-dle": "아이들", "ikon": "아이콘", "illit": "아일릿", "im young woong": "임영웅", "itzy": "있지", "iu": "아이유", "ive": "아이브", "j-hope": "제이홉", "jang won-young": "장원영", "jang wonyoung": "장원영", "jannabi": "잔나비", "jay park": "박재범", "jennie": "제니", "jimin": "지민", "jin": "진", "jisoo": "지수", "jung kook": "정국", "jungkook": "정국", "jyp entertainment": "제이와이피", "kang hae-rin": "해린", "kang haerin": "해린", "karina": "카리나", "kazuha": "카즈하", "kim chaewon": "김채원", "kim ga-eul": "가을", "kim gaeul": "가을", "kim min-ji": "민지", "kim minji": "민지", "kim tae-yeon": "태연", "kim taehyung": "뷔", "le sserafim": "르세라핌", "leeseo": "이서", "lim young woong": "임영웅", "lim young-woong": "임영웅", "lisa": "리사", "liz": "리즈", "mamamoo": "마마무", "minji": "민지", "miyawaki sakura": "사쿠라", "monsta x": "몬스타엑스", "na hoon a": "나훈아", "na hoon-a": "나훈아", "nct": "엔시티", "newjeans": "뉴진스", "ningning": "닝닝", "nmixx": "엔믹스", "oh my girl": "오마이걸", "park hyo shin": "박효신", "park hyo-shin": "박효신", "psy": "싸이", "red velvet": "레드벨벳", "rei": "레이", "riize": "라이즈", "rm": "알엠", "rose": "로제", "rosé": "로제", "s.e.s.": "에스이에스", "sakura": "사쿠라", "ses": "에스이에스", "seventeen": "세븐틴", "shinee": "샤이니", "sistar": "씨스타", "smtown": "에스엠타운", "snsd": "소녀시대", "so you": "소유", "soyou": "소유", "starship": "스타쉽", "stray kids": "스트레이키즈", "suga": "슈가", "sung si kyung": "성시경", "sung si-kyung": "성시경", "sunmi": "선미", "super junior": "슈퍼주니어", "taeyang": "태양", "taeyeon": "태연", "taeyeon official": "태연", "tomorrow x together": "투모로우바이투게더", "treasure": "트레저", "tvxq": "동방신기", "twice": "트와이스", "tws": "투어스", "txt": "투모로우바이투게더", "v": "뷔", "winner": "위너", "winter": "윈터", "wonyoung": "장원영", "yerin baek": "백예린", "yg entertainment": "와이지", "yoon mi-rae": "윤미래", "yoonmirae": "윤미래", "younha": "윤하", "yujin": "안유진", "yunjin": "허윤진", "zb1": "제로베이스원", "zerobaseone": "제로베이스원", "zico": "지코", "가을": "가을", "갓세븐": "갓세븐", "거미": "거미", "김채원": "김채원", "나훈아": "나훈아", "나훈아 na hoon-a": "나훈아", "뉴진스": "뉴진스", "닝닝": "닝닝", "다니엘": "다니엘", "데이식스": "데이식스", "동방신기": "동방신기", "라이즈": "라이즈", "레드벨벳": "레드벨벳", "레이": "레이", "로제": "로제", "르세라핌": "르세라핌", "리사": "리사", "리즈": "리즈", "마마무": "마마무", "몬스타엑스": "몬스타엑스", "미야와키 사쿠라": "사쿠라", "민지": "민지", "바다": "바다", "바다 bada": "바다", "박재범": "박재범", "박효신": "박효신", "박효신 park hyo shin": "박효신", "방탄소년단": "방탄소년단", "백예린": "백예린", "백예린 yerin baek": "백예린", "베이비몬스터": "베이비몬스터", "보이넥스트도어": "보이넥스트도어", "뷔": "뷔", "블랙핑크": "블랙핑크", "비투비": "비투비", "빅뱅": "빅뱅", "사쿠라": "사쿠라", "샤이니": "샤이니", "선미": "선미", "성시경": "성시경", "성시경 sung si kyung": "성시경", "세븐틴": "세븐틴", "소녀시대": "소녀시대", "슈가": "슈가", "슈퍼주니어": "슈퍼주니어", "스트레이키즈": "스트레이키즈", "싸이": "싸이", "아스트로": "아스트로", "아이들": "아이들", "아이브": "아이브", "아이유": "아이유", "아이콘": "아이콘", "아일릿": "아일릿", "악뮤": "악뮤", "안유진": "안유진", "알엠": "알엠", "에스이에스": "에스이에스", "에스파": "에스파", "에이티즈": "에이티즈", "에이핑크": "에이핑크", "엑소": "엑소", "엔믹스": "엔믹스", "엔시티": "엔시티", "엔하이픈": "엔하이픈", "여자아이들": "아이들", "오마이걸": "오마이걸", "위너": "위너", "윈터": "윈터", "윤미래": "윤미래", "윤하": "윤하", "이서": "이서", "이지금": "아이유", "임영웅": "임영웅", "임영웅 lim young woong": "임영웅", "있지": "있지", "잔나비": "잔나비", "장원영": "장원영", "정국": "정국", "제니": "제니", "제로베이스원": "제로베이스원", "제이홉": "제이홉", "조용필": "조용필", "조용필 cho yong pil": "조용필", "지드래곤": "지드래곤", "지민": "지민", "지수": "지수", "지젤": "지젤", "지코": "지코", "진": "진", "청하": "청하", "카리나": "카리나", "카즈하": "카즈하", "태양": "태양", "태연": "태연", "투모로우바이투게더": "투모로우바이투게더", "투애니원": "투애니원", "투어스": "투어스", "트레저": "트레저", "트와이스": "트와이스", "하니": "하니", "해린": "해린", "허윤진": "허윤진", "헤이즈": "헤이즈", "혜인": "혜인", "홍은채": "홍은채", "화사": "화사"};
  function videoKoName(name){
    var s = String(name || "").trim().replace(/^\[[^\]]*\]\s*/,"");
    if (!s) return "";
    var km = s.match(/\(([^()]*[가-힣][^()]*)\)/);
    if (km && /[A-Za-z]/.test(s.slice(0, km.index))) return km[1].trim();
    if (/[가-힣]/.test(s)){
      return s.replace(/\s*\([A-Za-z0-9][^()]*\)\s*$/,"").trim();
    }
    var key = s.toLowerCase().replace(/\s+/g," ").trim();
    if (VIDEO_ARTIST_KO[key]) return VIDEO_ARTIST_KO[key];
    var clean = cleanChannelName(s);
    var ck = clean.toLowerCase().replace(/\s+/g," ").trim();
    if (VIDEO_ARTIST_KO[ck]) return VIDEO_ARTIST_KO[ck];
    return clean || s;
  }
  /* ==== 영상 제목·가수 정리 v5 ==== */
  var VD_AGENCY = /에스엠|SM엔터|스타쉽|제이와이피|JYP|와이지|YG|하이브|HYBE|큐브|CUBE|피네이션|P ?NATION|카카오|KAKAO|스톤뮤직|워너|유니버설|소니|빅히트|빌리프랩|어도어|쏘스뮤직|플레디스|울림|FNC|RBW|위에화|KQ|IST|미스틱|안테나|드림어스|지니|멜론|스포티파이|딩고|원더케이|1thek|Mnet|KBS|MBC|SBS|JTBC|tvN|EBS|TVING|티빙|빅플래닛|모드하우스|IOK|브레이브|토이|젤리피쉬|그루블린|플레이엠|하이라인|AOMG|H1GHR|앰비션|저스트뮤직|VMC|그랜드라인|데이토나|SMTOWN|에스엠타운|스톤|KONNECT|커넥트|어비스|ABYSS|그랜드|YGPLUS|더블랙|THEBLACKLABEL|하이어|H1GHR/i;
  var VD_NOT_ARTIST = /SMTM|쇼미더머니|Show\s*Me\s*The\s*Money|Mnet|KBS|MBC|SBS|TVING|티빙|음악중심|인기가요|뮤직뱅크|엠카운트다운|쇼챔피언|더쇼|가요대|예능연구소|최애직캠|풀버전|본선|세미파이널|직캠|팬캠|fancam|방송|채널|레전드|모음|플레이리스트|노래방|동요|콘서트|축제|시상식|어워즈|가수 미상/i;
  function vdEmoji(s){ return String(s||"").replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE00}-\u{FE0F}\u{1F000}-\u{1F2FF}]/gu," "); }
  function vdOdd(x){ return ((String(x).match(/["‘’“”]/g)||[]).length)%2===1; }
  function vdPipeCut(s){
    var parts=String(s||"").split(/\s*[|｜ㅣ]\s*/);
    if(parts.length<2) return String(s||"");
    var out=parts[0], i=1;
    while(i<parts.length && vdOdd(out)){ out+=" | "+parts[i]; i++; }
    return out;
  }
  function vdTail(s){
    s=vdEmoji(vdPipeCut(s));
    s=s.replace(/^\s*(?:\d{1,4}\s*[KkPp]\s+)?(?:\d{6}|\d{8}|\d{4}[-.]\d{1,2}[-.]\d{1,2})\s+/,"");
    s=s.replace(/^\s*\d{6}[\s-]+/,"");
    s=s.replace(/\s*@[^\s@].*$/,"");
    s=s.replace(/\s*\bEP\.?\s*\d+.*$/i,"");
    s=s.replace(/\s*#\S+/g," ");
    s=s.replace(/\s*(?:MBC|KBS2?|SBS|Mnet|JTBC|tvN|EBS|TVING|티빙)\s*\d{6}\s*(?:방송)?\s*$/i,"");
    s=s.replace(/\s*\d{6}\s*방송\s*$/,"");
    s=s.replace(/\s*\d{4}[-./]\d{1,2}[-./]\d{1,2}.*$/,"");
    s=s.replace(/\s*\d{6,8}\s*$/,"");
    s=s.replace(/\s*(?<![\[\w])(?:4K|8K|60P|FHD|UHD|2160p|1080p)\b.*$/i,"");
    s=s.replace(/\s*\bby\s+[A-Za-z가-힣]{2,14}\s*$/i,"");
    s=s.replace(/\s*\b(?:Vertical|Horizontal|Facecam|Full\s*Cam|Full\s*ver\.?|풀버전)\b.*$/i,"");
    s=s.replace(/\s*(?:세로직캠|가로직캠|직캠|팬캠|FANCAM|FanCam|FOCUS\s*CAM)\s*(?:\([^()]*\))?\s*$/i,"");
    s=s.replace(/\s*\((?:[^()]*(?:콘서트|축제|공연|팬미팅|어워즈|시상식|KMF|KWDA|대학교|오프닝|축하|음악중심|인기가요|뮤직뱅크|엠카운트다운|쇼챔피언|더쇼|스케치북)[^()]*)\)\s*$/i,"");
    s=s.replace(/\s*\[[^\]]*\]\s*$/,"");
    s=s.replace(/(?:세로직캠|가로직캠|직캠|팬캠|FANCAM|FanCam)\s*/gi," ");
    s=s.replace(/\s*[\(\[]\s*(?:Official\s*)?(?:MV|M\/V|Music\s*Video|Video|Audio|Teaser)\s*[\)\]]\s*$/gi," ");
    s=s.replace(/\s*\b(?:Official\s+)?(?:MV|M\/V|Music\s*Video|Official\s+Video|Official\s+Audio|Lyric\s*Video)\s*$/gi," ");
    s=s.replace(/\s*\bOfficial\s*$/gi," ");
    s=s.replace(/\s*\[[^\]]*\]\s*/g," ");
    return s.replace(/\s{2,}/g," ").trim();
  }
  function vdBrackets(s){
    s=String(s||"");
    var whole=s.match(/^\s*\[([^\]]{4,})\]\s*$/);
    if(whole) return whole[1].trim();
    var prev="";
    while(prev!==s){ prev=s; s=s.replace(/^\s*(\[[^\]]*\]|\([^()]*\))\s*/,""); }
    s=s.replace(/\s*\[[^\]]*\]/g," ");
    s=s.replace(/\s*\((?:[^()]*(?:직캠|팬캠|FANCAM|공식|Official|MV|M\/V|Full\s*ver|풀버전)[^()]*)\)\s*/gi," ");
    return s.replace(/\s{2,}/g," ").trim();
  }
  function vdQuoted(s){
    var m=s.match(/^(.{1,60}?)\s+['\u2018\u201c"](.{1,70})['\u2019\u201d"]\s*(.*)$/);
    if(m && /[A-Za-z]$/.test(m[1]) && /^[A-Za-z]/.test(m[2]) && /['\u2019]/.test(s.slice(0, m.index ? 0 : 0)||"")){}

    if(!m) return null;
    var head=m[1].trim(), song=m[2].trim(), rest=m[3].trim();
    if(!song || !head) return null;
    if(/[\u2018\u201c"]/.test(song)) return null;
    return {artist:head, song:song + (/^\s*(?:with|feat)\b/i.test(rest) ? " " + rest : "")};
  }
  function vdDash(s){
    s=String(s||"").replace(/\s+_\s+/g," - ");
    var m=s.match(/^(.+?)\s+[-–—]\s+(.+)$/);
    if(!m) return null;
    var L=m[1].trim(), R=m[2].trim();
    var hint=/(?:♬|['‘“][^'’”"]{1,50}['’”"]|\(\s*(?:feat|prod)\.?\s)/i;
    if(hint.test(L)) return {artist:R, song:L};
    if(/^\(?\s*(?:feat|prod|with)\b/i.test(R)) return {artist:"", song:L+" - "+R};
    /* 261217-SG06: "CAKE - ITZY (있지)" 처럼 곡-가수 차례가 뒤집힌 제목은 되돌려요 */
    var _rHead = String(R.split(/[\s(\[]/)[0] || "").toLowerCase();
    var _lHead = String(L.split(/[\s(\[]/)[0] || "").toLowerCase();
    if (_rHead && VIDEO_ARTIST_KO[_rHead] && !VIDEO_ARTIST_KO[_lHead]) return {artist:R, song:L};
    return {artist:L, song:R};
  }
  function vdCleanSong(sg){
    sg=String(sg||"");
    for(var k=0;k<5;k++){
      var b=sg;
      sg=sg.replace(/\s*[\(\[]\s*(?:Official\s*)?(?:MV|M\/V|Music\s*Video|Video|Audio|Teaser|Lyrics?|가사|Live\s*Clip)\s*[\)\]]\s*$/gi,"");
      sg=sg.replace(/\s*\b(?:Official\s+)?(?:MV|M\/V|Music\s*Video|Official\s+Video|Official\s+Audio|Lyric\s*Video)\s*$/gi,"");
      sg=sg.replace(/\s*\bOfficial\s*$/gi,"");
      sg=sg.replace(/\s*[\(\[]\s*(?:뮤직뱅크|Music\s*Bank|인기가요|음악중심|엠카운트다운|M\s*COUNTDOWN|쇼챔피언|Simply\s*K-?Pop|더쇼|The\s*Show)[^()\[\]]*[\)\]]\s*$/gi,"");
      sg=sg.replace(/\s*[\(\[]\s*(?:Prod\.?|produced)[^()\[\]]*[\)\]]\s*$/gi,"");
      sg=sg.replace(/\s*[\(\[]\s*(?:feat\.?|featuring)[^()\[\]]*[\)\]]\s*$/gi,"");
      sg=sg.replace(/^[\s'"‘’“”′″\-–—:]+|[\s'"‘’“”′″\-–—:]+$/g,"");
      if(sg===b) break;
    }
    /* 261223-MUSIC-013: 겹친 괄호(Official Video (Short Version))·짝 안 맞는 괄호를 정리 */
    for(var k9=0;k9<3;k9++){
      var b9=sg;
      sg=sg.replace(/\s*\([^()]*\([^()]*\)[^()]*\)/g,function(m9){ return /official|video|뮤직비디오|공식|version|ver\.?/i.test(m9) ? " " : m9; });
      if(sg===b9) break;
    }
    /* 261223-MUSIC-013 수정: 짝이 안 맞는 괄호는 반복문 없이 한 번에 벗긴다
       (while 로 하면 "(()" 꼴 제목에서 무한 루프 → 영상 탭 렌더가 멈춘다) */
    if((sg.match(/\(/g)||[]).length !== (sg.match(/\)/g)||[]).length){
      var sgO = sg.replace(/\s*\)\s*/g," ").replace(/\(\s*/g," ").replace(/\s{2,}/g," ").trim();
      if(sgO) sg = sgO;
    }
    sg=sg.replace(/\s{2,}/g," ").trim();
    if(/[|｜ㅣ]/.test(sg) && !vdOdd(sg)) sg=sg.split(/\s*[|｜ㅣ]\s*/)[0].trim();
    if(sg.length>56) sg=sg.slice(0,55).trim()+"…";
    return sg;
  }
  function vdCleanArtist(a){
    a=String(a||"");
    a=a.replace(/\s*-\s*Topic\s*$/i,"");
    a=a.replace(/^\s*(?:MV|M\/V|Official|공식)\s*/i,"");
    a=a.replace(/\s*[\(\[]\s*(?:Official|공식)?\s*(?:Channel|채널)?\s*[\)\]]\s*$/gi,"");
    /* 괄호 짝이 맞을 때만 감싼 괄호를 벗긴다 */
    for(var k=0;k<3;k++){
      var b=a;
      if(/^\([^()]*\)$/.test(a.trim())) a=a.trim().slice(1,-1).trim();
      if(/^\[[^\[\]]*\]$/.test(a.trim())) a=a.trim().slice(1,-1).trim();
      if(a===b) break;
    }
    a=a.replace(/[\s'"‘’“”′″\-–—:]+$/g,"").replace(/^[\s'"‘’“”′″\-–—:]+/g,"");
    a=a.replace(/\s{2,}/g," ").trim();
    return a;
  }
  function vdArtistLabel(a){
    a=vdCleanArtist(a);
    if(!a) return "";
    var names=a.split(/\s*,\s*|\s*&\s*|\s+X\s+|\s+x\s+/).map(function(x){return x.trim();}).filter(Boolean);
    if(names.length>1){
      var head=names[0];
      if(head.length>16) head=head.slice(0,15)+"…";
      return head+" 외 "+(names.length-1)+"명";
    }
    if(a.length>24) return a.slice(0,23)+"…";
    return a;
  }
  function vdOkArtist(a){
    if(!a) return false;
    if(VD_NOT_ARTIST.test(a)) return false;
    if(VD_AGENCY.test(a) && a.length<12) return false;
    if(/^\d+$/.test(a)) return false;
    if(a.length<1) return false;
    return true;
  }
  /* 261213: 가수 이름 앞뒤에 붙은 대괄호·꼬리표를 떼요 ("[ BIGBANG (빅뱅)" -> "BIGBANG (빅뱅)") */
  function _cleanArtistName(a){
    var x = String(a || "").trim();
    for (var _i = 0; _i < 3; _i++){
      var _b = x;
      x = x.replace(/^[\s\[\]\(\){}<>\-\u2013\u2014:|,\/\u00b7*#@]+/, "");
      x = x.replace(/[\s\[\]\(\){}<>\-\u2013\u2014:|,\/\u00b7*#@]+$/, "");
      if (x === _b) break;
    }
    /* 짝이 안 맞는 괄호 끝단은 떼어내요 ("BIGBANG (빅뱅" -> "BIGBANG") */
    for (var _k = 0; _k < 3; _k++){
      var _o = (x.match(/\(/g) || []).length, _c2 = (x.match(/\)/g) || []).length;
      if (_o === _c2) break;
      if (_o > _c2) x = x.replace(/\s*\([^()]*$/, "").trim();
      else x = x.replace(/^[^()]*\)/, "").trim();
    }
    /* 영문 이름이 한글 별칭으로 있으면 한글로 ("BIGBANG" -> "빅뱅") */
    var _lead = x.split(/[\s(]/)[0].toLowerCase();
    if (_lead && VIDEO_ARTIST_KO[_lead]) x = VIDEO_ARTIST_KO[_lead];
    return x || String(a || "").trim();
  }
  function videoDisplay(t){
    var raw=String((t&&(t.raw_title||t.title))||"");
    var base=vdBrackets(vdTail(raw));
    var song="", artist="";
    var q=vdQuoted(base);
    var d=vdDash(base);
    if(q && vdOkArtist(vdArtistLabel(q.artist))){ artist=q.artist; song=q.song; }
    else if(d && vdOkArtist(vdArtistLabel(d.artist))){ artist=d.artist; song=d.song; }
    else if(d){ song=d.song; artist=d.artist; }
    else if(q){ song=q.song; artist=q.artist; }
    else song=base;
    song=vdCleanSong(song);
    artist=vdArtistLabel(artist);
    if(!vdOkArtist(artist)){
      /* 영상 데이터가 준 가수 이름을 먼저 쓴다 */
      var ta=vdArtistLabel(t && t.artist);
      if(vdOkArtist(ta)) artist=ta;
    }
    if(!vdOkArtist(artist)){
      var ch=String((t&&t.channel)||"");
      var ko=videoKoName(ch)||"";
      if(vdOkArtist(ko)) artist=vdArtistLabel(ko);
    }
    if(!song) song=vdCleanSong(cleanTitle(raw)||raw);
    if(!song) song=vdCleanSong(raw);
    var _chKo = videoKoName(String((t&&t.channel)||""));
        /* 가수명과 같거나 포함관계면 채널명을 따로 보여 주지 않아요 (PSY · officialpsy) */
        if (_chKo && artist){
          var _a=String(artist).toLowerCase().replace(/[^0-9a-z가-힣]/g,"");
          var _c=String(_chKo).toLowerCase().replace(/[^0-9a-z가-힣]/g,"");
          if (_a && _c && (_c.indexOf(_a)>=0 || _a.indexOf(_c)>=0)) _chKo="";
        }
        /* --- 남은 특수 형식 보정: 파이프·대괄호가 남았으면 조각 선별로 걸러낸다 --- */
    if (/[|\uff5c\u3163]/.test(song)) {
      var segs = song.split(/[|\uff5c\u3163]/).map(function(x){return x.trim();}).filter(Boolean);
      var keep = segs.filter(function(x){
        if (vdOkArtist(x) === false) return false;              /* 방송·프로그램·소속사명 제외 */
        if (/^(MBC|KBS|SBS|Mnet|JTBC|tvN|MBC\s*every1|MBC\s*M|SBS\s*MTV|KBS\s*K|Arirang)$/i.test(x)) return false;
        if (/\uc74c악\uc911\uc2ec|\uc778\uae30\uac00\uc694|\uc1fc!|\ud55c\ubc24\uc758|\ucd5c\uc560\uc9c1\ucea0|\uc9c1\ucea0|\ud32c\ucea0|\ubdf0\ud2f0\ud50c|Uncut|Exclusive|M\/V|MV$/i.test(x)) return false;
        return true;
      });
      if (keep.length) song = keep[0];
      else if (segs.length) song = segs[0];
    }
    /* 앞머리 대괄호 묶음은 통째로 제거 ([SMTM5][Uncut/Exclusive] ...) */
    song = song.replace(/^(\s*\[[^\]]*\])+\s*/, "").replace(/^(\s*\u3010[^\u3011]*\u3011)+\s*/, "").trim();
    /* 쓴데없는 후미 괄호·특수문자 정리 */
    song = song.replace(/[\u3000]+/g, " ").replace(/^[\-\u2013\u2014\u00b7\u318d\s]+/, "").replace(/[\s]+$/,"").trim();
    if (!song) song = String((t && (t.song || t.title)) || "").trim() || "\uc81c목 없음";
    return {artistKo:(vdOkArtist(artist)?_cleanArtistName(artist):""), song:song, channelKo:_chKo};
  }

  function videoSongKey(t){
    var d = videoDisplay(t);
    return (d.artistKo+"|"+d.song).toLowerCase().replace(/[^0-9a-z가-힣]+/g,"");
  }

  /* 261213: 공식 영상 먼저인지 봐요 */
  function videoIsOfficial(t){
    if (!t) return false;
    if (t.official === true) return true;
    if (+(t.official_score || 0) >= 50) return true;
    if (/공식/.test(String(t.video_type || ""))) return true;
    return false;
  }
  /* 261213: 쇼미더머니 시즌을 제목에서 뽑아요 ("시즌 12" / "시즌 미상") */
  function videoSeasonOf(t){
    if (t && t.season) return String(t.season);
    var s = String((t && (t.raw_title || t.title)) || "") + " " + String((t && t.video_type) || "") + " " + (Array.isArray(t && t.program_tags) ? t.program_tags.join(" ") : "");
    if (/Money777/i.test(s)) return "시즌 7";
    if (/인터미션|intermission/i.test(s)) return "시즌 5"; /* AA072: 비긴어게인 시즌5=인터미션 */
    var m = s.match(/Show\s*Me\s*The\s*Money\s*(\d{1,2})/i) || s.match(/쇼미더머니\s*(\d{1,2})/i) || s.match(/SMTM\s*(\d{1,2})/i) || s.match(/Money\s*(\d{1,2})\b/i);
    if (!m) m = s.match(/시즌\s*(\d{1,2})/) || s.match(/season\s*(\d{1,2})/i) || s.match(/비긴어게인\s*(\d{1,2})/) || s.match(/begin\s*again\s*(\d{1,2})/i); /* AA072: 비긴어게인 등 시즌 표기 */
    if (m){ var n = +m[1]; if (n >= 1 && n <= 20) return "시즌 " + n; }
    return "시즌 미상";
  }
  function videoSeasonRank(t){
    var s = videoSeasonOf(t), m = s.match(/(\d+)/);
    return m ? +m[1] : 0;
  }
  /* 261219-SMTM1: 쇼미더머니는 엠넷 무대 영상만, 시즌·화수·날짜순 */
  function videoIsMnetSmtm(t){
    if (videoProgramOf(t) !== "쇼미더머니") return false;
    var ch = String((t && (t.channel || t.artist)) || "");
    if (!/mnet|엠넷/i.test(ch)) return false;
    var raw = String((t && (t.raw_title || t.title)) || "");
    if (/official\s*audio|음원|audio\s*only/i.test(raw)) return false;
    return true;
  }
  function videoEpOf(t){
    var s = String((t && (t.raw_title || t.title)) || "");
    var m = s.match(/\[(\d{1,2})회\]/) || s.match(/\/(\d{1,2})회\]/) || s.match(/EP\.?\s*(\d{1,2})/i) || s.match(/Episode\s*(\d{1,2})/i) || s.match(/(?:^|[^0-9])(\d{1,2})회(?:[^0-9]|$)/);
    var n = m ? +m[1] : 99;
    return (n >= 1 && n <= 30) ? n : 99;
  }
  function videoDateOf(t){
    var s = String((t && (t.raw_title || t.title)) || "");
    var m = s.match(/\b(\d{6})\b/);
    return m ? +m[1] : 999999;
  }
  function videoSmtmSort(a, b){
    var sa = videoSeasonRank(a) || 99, sb = videoSeasonRank(b) || 99;
    if (sa !== sb) return sa - sb;
    var ea = videoEpOf(a), eb = videoEpOf(b);
    if (ea !== eb) return ea - eb;
    var da = videoDateOf(a), db = videoDateOf(b);
    if (da !== db) return da - db;
    return videoViews(b) - videoViews(a);
  }
  /* 261219-SMTM2: 대진 정보 — 제목에서 확인되는 것만, 모르는 승자는 지어내지 않아요 */
  function videoBracketProg(t){ var p=videoProgramOf(t); return ["쇼미더머니","K팝스타","슈퍼스타K"].indexOf(p)>=0 ? p : ""; }
  function videoRoundOf(t){
    var s=String((t&&(t.raw_title||t.title))||"");
    var at=s.match(/@([^#|]+)/);
    if(at){ var r=at[1].replace(/\s*\d{6}.*$/,"").replace(/\s*EP\.?\s*\d+.*$/i,"").trim(); if(r && r.length<=20) return r.replace(/세미\s*파이널/,"세미파이널").replace(/^파이널$/,"결승"); }
    var rounds=["결승","세미파이널","준결승","본선","디스전","디스배틀","팀 배틀","음원 미션","팀결정전","래퍼평가전","래퍼 평가전","배틀","예선"];
    for(var i=0;i<rounds.length;i++) if(s.indexOf(rounds[i])>=0) return rounds[i];
    var ep=videoEpOf(t); return ep<99 ? ep+"회" : "";
  }
  /* 261219-BRACKET1: 방송사·나무위키 구조 기준. 대진 있는 프로그램과 정주행만인 프로그램을 나눠요 */
  var PROGRAM_STRUCTURE = {
    "쇼미더머니":{station:"엠넷",kind:"대진",seasons:12,rounds:["예선","래퍼평가전","팀결정전","음원 미션","디스전","본선","세미파이널","결승"],
      finals:{1:["로꼬","일통"],2:["소울다이브","지조"],3:["바비","아이언"],4:["베이식","송민호"],5:["비와이","씨잼"],6:["행주","넉살"],7:["나플라","루피"],8:["펀치넬로","영비"],9:["릴보이","머쉬베놈"],10:["조광일","신스"],11:["이영지","허성현"],12:["김하온","나우아임영"]}},
    "K팝스타":{station:"SBS",kind:"대진",seasons:6,rounds:["예선","랭킹 오디션","배틀 오디션","캐스팅 오디션","본선","결승"],
      finals:{1:["박지민","이하이"],2:["악동뮤지션","방예담"],3:["버나드박","샘김"],4:["케이티김","정승환"],5:["이수정","안예은"],6:["보이프렌드","퀸즈"]}},
    "슈퍼스타K":{station:"엠넷",kind:"대진",seasons:8,rounds:["지역 예선","슈퍼위크","생방송 본선","결승"],
      finals:{1:["서인국","조문근"],2:["허각","존박"],3:["울랄라세션","버스커버스커"],4:["로이킴","딕펑스"],5:["박재정","박시환"],6:["곽진언","김필"],7:["케빈오","천단비"],8:["김영근","이지은"]}},
    "나는가수다":{station:"MBC",kind:"경연",seasons:3,rounds:["1차 경연","2차 경연","명예졸업"],finals:{}},
    "비긴어게인":{station:"JTBC",kind:"버스킹 정주행",seasons:5,rounds:[],finals:{}},
    "마마":{station:"엠넷",kind:"연도별 시상식 무대",seasons:0,rounds:[],finals:{}}
  };
  var BRACKET_NONSTAGE = /몰아듣기|몰아보기|베스트\s*무대|예고|티저|라인업|THE LEGEND|새로운 역사|우승자는|직접 랩 해드립니다|요즘 것들 그 래퍼|ALL PASS|풀버전|다시보기|하이라이트|인터뷰|비하인드|프로듀서\s*싸이퍼|official\s*audio|음원\s*공개/i;
  function bracketClean(t){
    var raw=String((t&&(t.raw_title||t.title))||"");
    if(BRACKET_NONSTAGE.test(raw)) return null;
    var d=videoDisplay(t);
    var song=String(d.song||"")
      .replace(/show\s*me\s*the\s*money\s*\d*/gi," ").replace(/쇼미더머니\s*\d*/g," ")
      .replace(/\[[^\]]*\]/g," ").replace(/#[^\s]+/g," ").replace(/@.*$/," ")
      .replace(/\s+/g," ").replace(/^[\s\-·:：|]+|[\s\-·:：|]+$/g,"").trim();
    var artist=String(d.artistKo||"").trim();
    if(!artist){
      var m=raw.replace(/\[[^\]]*\]/g," ").match(/[-–—]\s*([가-힣A-Za-z0-9 .&_]{1,24}?)\s*(?:@|#|$)/);
      if(m && vdOkArtist(m[1].trim())) artist=_cleanArtistName(m[1].trim());
    }
    if(!artist || artist==="가수 미상") return null;
    if(!song || song.length>42 || /쇼미더머니|show me the money|가수 미상/i.test(song)) return null;
    if(song===artist) return null;
    return {song:song, artist:artist};
  }
  function videoMatchOf(t){
    var s=String((t&&(t.raw_title||t.title))||"").replace(/\[[^\]]*\]/g," ");
    var m=s.match(/([가-힣A-Za-z0-9_ .&'-]{1,30}?)\s*(?:vs\.?|VS|대결)\s*([가-힣A-Za-z0-9_ .&'-]{1,30})/);
    if(!m) return null;
    var a=m[1].split(/[|·:：]/).pop().trim(), b=m[2].split(/[|·:：(]/)[0].trim();
    a=a.replace(/^(쇼미더머니|K팝스타|슈퍼스타K)\s*\d*\s*/,"").trim(); b=b.replace(/\s*(무대|공연|라이브|영상)$/,"").trim();
    if(!a||!b||a.length>24||b.length>24) return null;
    var win="";
    [a,b].forEach(function(n){ if(s.indexOf(n+" 승리")>=0||s.indexOf(n+" 우승")>=0||s.indexOf("승자 "+n)>=0||s.indexOf("승자: "+n)>=0) win=n; });
    return {a:a,b:b,win:win,round:videoRoundOf(t)};
  }
  function videoMatchLine(t){
    if(!videoBracketProg(t)) return "";
    var m=videoMatchOf(t); if(!m) return "";
    var win=m.win ? ' · <b>승자 '+esc(m.win)+'</b>' : "";
    return '<div class="vid-compare-bar"><span class="mini-btn" style="cursor:default">대진 '+esc(m.a)+' vs '+esc(m.b)+' · '+esc(m.round)+win+'</span></div>';
  }
  function bracketDate(t){ var d=videoDateOf(t); if(d>=999999) return ""; var x=String(d); return "20"+x.slice(0,2)+"-"+x.slice(2,4)+"-"+x.slice(4,6); }
  function bracketEpInfo(t,c){
    var m=videoMatchOf(t), rd=videoRoundOf(t), ep=videoEpOf(t);
    var fin=(PROGRAM_STRUCTURE[videoProgramOf(t)]||{}).finals||{};
    var f=fin[videoSeasonRank(t)];
    var win=(m&&m.win)||((/결승/.test(rd)&&f)?f[0]:"");
    var match=m?(m.a+" vs "+m.b):((/결승/.test(rd)&&f)?(f[0]+" vs "+f[1]):"");
    return {date:bracketDate(t), ep:ep<99?ep+"회":"", round:rd, match:match, win:win,
      content:[rd?rd+" 무대":"무대", match?("대진 "+match):"", c?("곡 "+c.song):""].filter(Boolean).join(" · ")};
  }
  function seasonTabsHtml(prog,season,attr){
    var st=PROGRAM_STRUCTURE[prog]||{}; if(!st.seasons) return "";
    var h='<div style="display:flex;gap:6px;overflow-x:auto;overflow-y:hidden;padding:8px 0;scrollbar-width:none;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain">';
    for(var i=1;i<=st.seasons;i++){ var sn="시즌 "+i;
      h+='<button class="chip" '+attr+'="'+sn+'" style="flex:none'+(sn===season?';font-weight:900;text-decoration:underline':'')+'">'+sn+'</button>'; }
    return h+'</div>';
  }
  function openBracket(prog,season,limit){
    limit=limit||30;
    var pool=videoPool().filter(videoPasses).filter(function(t){ return videoProgramOf(t)===prog && (!season||videoSeasonOf(t)===season); });
    if(prog==="쇼미더머니") pool=pool.filter(videoIsMnetSmtm);
    var rows=[];
    pool.forEach(function(t){ var c=bracketClean(t); if(c) rows.push({t:t,c:c}); });
    rows.sort(function(a,b){ return videoSmtmSort(a.t,b.t); }); var totalRows=rows.length; rows=rows.slice(0,limit);
    var st=PROGRAM_STRUCTURE[prog]||{};
    var groups={},order=[];
    rows.forEach(function(r){
      var se=videoSeasonOf(r.t); if(se==="시즌 미상") se="";
      var rd=videoRoundOf(r.t);
      var key=[se,rd].filter(Boolean).join(" · ") || "무대";
      if(!groups[key]){groups[key]=[];order.push(key);} groups[key].push(r);
    });
    var h='<div class="vid-sheet-head"><b>'+esc(bingeLabel(prog)+(season?" "+season:"")+" 대진표")+'</b><button class="mini-btn" data-act="video-bracket-close">닫기</button></div>';
    if(st.station) h+='<div class="vid-sheet-lab">'+esc(st.station+" · "+(st.kind||"")+(st.rounds&&st.rounds.length?" · "+st.rounds.join(" → "):""))+'</div>';
    h+=seasonTabsHtml(prog,season,"data-bracket-season");
    var fin=season ? (st.finals||{})[+(season.match(/\d+/)||[0])[0]] : null;
    if(fin) h+='<div class="vid-sheet-sec"><div class="vid-sheet-lab">결승 대진</div><div class="vid-compare-row"><span class="vid-compare-main"><b>'+esc(fin[0])+' vs '+esc(fin[1])+'</b><span>승자 '+esc(fin[0])+'</span></span></div></div>';
    if(!rows.length && !fin) h+='<div class="empty">아직 보여 줄 대진이 없어요.</div>';
    order.forEach(function(r){
      h+='<div class="vid-sheet-sec"><div class="vid-sheet-lab">'+esc(r)+'</div>';
      groups[r].forEach(function(row){
        var t=row.t, info=bracketEpInfo(t,row.c);
        var label=info.match || row.c.song;
        var sub=[info.date, info.ep, info.round, row.c.artist, info.match?("곡 "+row.c.song):"", info.win?("승자 "+info.win):"", info.content].filter(Boolean).join(" · ");
        h+='<div class="vid-compare-row"><span class="vid-compare-main"><b>'+esc(label)+'</b><span>'+esc(sub)+'</span></span><button class="mini-btn hot" data-act="play" data-id="'+esc(String(t.id||""))+'">재생</button></div>';
      });
      h+='</div>';
    });
    if(totalRows>rows.length) h+='<button class="mini-btn hot" data-bracket-more="1" style="width:100%;padding:12px;margin:10px 0">더보기 ('+rows.length+'/'+totalRows+')</button>';
    var el=document.getElementById("vidBracketSheet");
    if(!el){ el=document.createElement("div"); el.id="vidBracketSheet"; el.className="vid-sheet"; document.body.appendChild(el); }
    el.innerHTML='<div class="vid-sheet-back" data-act="video-bracket-close"></div><div class="vid-sheet-panel" role="dialog" aria-label="대진표">'+h+'</div>';
    el.classList.add("open");
    el.onclick=function(e){
      var sb=e.target.closest?e.target.closest("[data-bracket-season]"):null;
      if(sb){ openBracket(prog,sb.getAttribute("data-bracket-season")); return; }
      var mb=e.target.closest?e.target.closest("[data-bracket-more]"):null;
      if(mb){ openBracket(prog,season,limit+30); }
    };
  }
  function closeBracket(){ var el=document.getElementById("vidBracketSheet"); if(el) el.classList.remove("open"); }

  /* 261219-SMTM2: 프로그램 정주행·대진표 (쇼미·케이팝스타·슈퍼스타K·나는가수다·비긴어게인) */
  var BINGE_PROGRAMS = ["쇼미더머니","K팝스타","슈퍼스타K","나는가수다","비긴어게인"];
  var BINGE_LABEL = {"K팝스타":"케이팝스타"};
  var BINGE_CHANNEL = {"쇼미더머니":/mnet|엠넷/i,"슈퍼스타K":/mnet|엠넷/i,"K팝스타":/sbs|스브스/i,"나는가수다":/mbc|엠비씨/i,"비긴어게인":/jtbc|제이티비씨|beginagain|비긴어게인/i};
  /* 알려진 결승 결과만 적어요. 모르는 건 비워 둬요. */
  var BINGE_FINALS = {
    "쇼미더머니":{1:["로꼬","일통"],2:["소울다이브","지조"],3:["바비","아이언"],4:["베이식","송민호"],5:["비와이","씨잼"],6:["행주","넉살"],7:["나플라","루피"],8:["펀치넬로","영비"],9:["릴보이","머쉬베놈"],10:["조광일","신스"],11:["이영지","허성현"],12:["김하온","나우아임영"]},
    "K팝스타":{1:["박지민","이하이"],2:["악동뮤지션","방예담"],3:["버나드박","샘김"],4:["케이티김","정승환"],5:["이수정","안예은"],6:["보이프렌드","퀸즈"]},
    "슈퍼스타K":{1:["서인국","조문근"],2:["허각","존박"],3:["울랄라세션","버스커버스커"],4:["로이킴","딕펑스"],5:["박재정","박시환"],6:["곽진언","김필"],7:["케빈오","천단비"],8:["김영근","이지은"]}
  };
  function bingeLabel(prog){ return BINGE_LABEL[prog] || prog; }
  function bingeIsOfficial(t, prog){
    var ch = String((t && (t.channel || "")) || "");
    var raw = String((t && (t.raw_title || t.title)) || "");
    if (/official\s*audio|음원|audio\s*only/i.test(raw)) return false;
    if (BINGE_CHANNEL[prog] && BINGE_CHANNEL[prog].test(ch)) return true;
    return videoIsOfficial(t);
  }
  function bingeRoundOf(t){
    var s = String((t && (t.raw_title || t.title)) || "");
    var m = s.match(/@([^#|]+)/);
    var r = m ? m[1].replace(/\s*\d{6}.*$/,"").replace(/\s*EP\.?\s*\d+.*$/i,"").trim() : "";
    if (!r){
      if (/세미\s*파이널|세미파이널/.test(s)) r = "세미파이널";
      else if (/파이널|결승/.test(s)) r = "결승";
      else if (/본선/.test(s)) r = "본선";
      else if (/예선/.test(s)) r = "예선";
    }
    return r.replace(/파이널(?!\s*\d)/,"결승").slice(0, 24);
  }
  function bingeCleanName(x){
    return String(x || "").replace(/['‘’“”]/g,"").replace(/\s+/g," ").trim().slice(0, 20);
  }
  function bingeVsOf(t){
    var s = String((t && (t.raw_title || t.title)) || "");
    var m = s.match(/([가-힣A-Za-z0-9 ._-]{1,24}?)\s+vs\.?\s+([가-힣A-Za-z0-9 ._-]{1,24}?)(?=\s*@|\s*#|\s*\||$)/i);
    if (!m) return "";
    var a = bingeCleanName(m[1].split(/[!′'’]\s*/).pop());
    var b = bingeCleanName(m[2]);
    if (!a || !b) return "";
    return a + " vs " + b;
  }
  function bingeWinnerOf(t, prog){
    var round = bingeRoundOf(t);
    if (!/결승/.test(round)) return "";
    var fin = (BINGE_FINALS[prog] || {})[videoSeasonRank(t)];
    return fin ? fin[0] : "";
  }
  function bingeLine(t){
    var prog = videoProgramOf(t);
    if (BINGE_PROGRAMS.indexOf(prog) < 0) return "";
    var parts = [];
    var round = bingeRoundOf(t);
    if (round) parts.push(round);
    var vs = bingeVsOf(t);
    var fin = (BINGE_FINALS[prog] || {})[videoSeasonRank(t)];
    if (!vs && fin && /결승/.test(round)) vs = fin[0] + " vs " + fin[1];
    if (vs) parts.push(vs);
    var win = bingeWinnerOf(t, prog);
    if (win) parts.push("승자 " + win);
    return parts.join(" · ");
  }
  function bingeList(prog){
    var pool = videoPool().filter(videoPasses).filter(function(t){
      return videoProgramOf(t) === prog && bingeIsOfficial(t, prog);
    });
    var seen = {}, seenTitle = {}, out = [];
    pool.sort(videoSmtmSort).forEach(function(t){
      var k = String(t.videoId || t.video_id || t.id || "");
      if (k && seen[k]) return;
      /* 261220 muse_4: 같은 무대 중복 제목 제거 (full ver. 등 꼬리표 차이 무시, 긴 영상 우선) */
      var tk = String(t.title || t.name || "").toLowerCase()
        .replace(/full\s*ver\.?|풀버전|full\s*version/g, "")
        .replace(/[^0-9a-z가-힣]/g, "");
      if (tk && seenTitle[tk] != null){
        var prev = out[seenTitle[tk]];
        if ((+t.duration || 0) > (+prev.duration || 0)) out[seenTitle[tk]] = t;
        if (k) seen[k] = 1;
        return;
      }
      if (k) seen[k] = 1;
      if (tk) seenTitle[tk] = out.length;
      out.push(t);
    });
    return out;
  }
  function bingeProgressKey(prog){ return "mw_binge_" + prog; }
  function bingeSavedId(prog){
    try { return localStorage.getItem(bingeProgressKey(prog)) || ""; } catch(e){ return ""; }
  }
  function bingePlay(prog, list, idx){
    if (!list.length) { toast("아직 보여 줄 무대가 없어요"); return; }
    idx = Math.max(0, Math.min(idx, list.length - 1));
    try { localStorage.setItem(bingeProgressKey(prog), String(list[idx].id || "")); } catch(e){}
    playTrack(list[idx], list.slice(idx));
  }
  function openBinge(prog, season, limit){
    limit=limit||40;
    S._bingeOpen = { prog: prog, season: season || "", limit: limit };
    videoFetchMore(prog);
    var list = bingeList(prog);
    if (season) list = list.filter(function(t){ return videoSeasonOf(t) === season; });
    var saved = bingeSavedId(prog);
    var savedIdx = -1;
    list.forEach(function(t, i){ if (String(t.id) === saved) savedIdx = i; });
    var old = document.getElementById("mwBingePop");
    if (old) old.remove();
    var pop = document.createElement("div");
    pop.id = "mwBingePop";
    pop.setAttribute("style", "position:fixed;inset:0;z-index:9999;background:rgba(0,0,0,.55);display:flex;align-items:flex-end;justify-content:center");
    var rows = "", lastKey = ""; var totalList=list.length; list=list.slice(0,limit);
    list.forEach(function(t, i){
      var d = videoDisplay(t);
      var _se2 = videoSeasonOf(t); var key = ((_se2==="시즌 미상"?"":_se2) + " " + (videoEpOf(t) < 99 ? videoEpOf(t) + "회" : "")).trim();
      if (key !== lastKey){ lastKey = key; rows += '<div style="font-weight:800;margin:14px 0 6px">' + esc(key) + '</div>'; }
      var line = bingeLine(t);
      var _bc = bracketClean(t); var _info = bracketEpInfo(t,_bc);
      var _parts = [_info.round,_info.match,_info.win?("승자 "+_info.win):""].filter(Boolean);
      line = _parts.length ? _parts.join(" · ") : line;
      rows += '<button data-binge-idx="' + i + '" style="display:block;width:100%;text-align:left;padding:10px 12px;margin:4px 0;border:1px solid rgba(128,128,128,.35);border-radius:12px;background:transparent;color:inherit">' +
        '<b>' + esc(shortSong(d.song, d.artistKo, 34)) + '</b>' +
        '<span style="display:block;opacity:.75;font-size:.88em;margin-top:2px">' +
        esc([(d.artistKo==="가수 미상"?"":d.artistKo), line].filter(Boolean).join(" · ")) + '</span></button>';
    });
    if (!list.length) rows = '<div style="padding:16px 0;opacity:.8">' + (season ? esc(season) + ' 공식 무대가 아직 모이지 않았어요. 위 시즌 버튼에서 다른 시즌을 골라 보세요.' : '공식 무대 자료를 모으는 중이에요. 잠시 뒤 다시 열어 주세요.') + '</div>';
    pop.innerHTML = '<div style="background:var(--bg,#fff);color:var(--tx,#111);width:min(560px,100%);max-height:88vh;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;touch-action:pan-y;border-radius:18px 18px 0 0;padding:16px;box-sizing:border-box">' +
      '<div style="display:flex;align-items:center;gap:8px"><b style="font-size:1.1em;flex:1">' + esc(bingeLabel(prog)) + (season ? " " + esc(season) : "") + ' 정주행·대진표</b>' +
      '<button id="mwBingeClose" style="padding:8px 12px;border-radius:10px">닫기</button></div>' +
      '<div style="display:flex;gap:8px;margin:10px 0">' +
      '<button id="mwBingeStart" style="flex:1;padding:12px;border-radius:12px;font-weight:800">처음부터 정주행</button>' +
      (savedIdx >= 0 ? '<button id="mwBingeResume" style="flex:1;padding:12px;border-radius:12px;font-weight:800">이어보기 (' + (savedIdx + 1) + '/' + list.length + ')</button>' : '') +
      '</div>' + seasonTabsHtml(prog,season,"data-binge-season") + rows +
      (totalList>list.length ? '<button id="mwBingeMore" style="width:100%;padding:12px;border-radius:12px;font-weight:800;margin:10px 0">더보기 ('+list.length+'/'+totalList+')</button>' : '') + '</div>';
    document.body.appendChild(pop);
    pop.addEventListener("click", function(e){
      if (e.target === pop || e.target.id === "mwBingeClose"){ pop.remove(); return; }
      if (e.target.id === "mwBingeStart"){ pop.remove(); bingePlay(prog, list, 0); return; }
      if (e.target.id === "mwBingeResume"){ pop.remove(); bingePlay(prog, list, savedIdx); return; }
      var sb2 = e.target.closest ? e.target.closest("[data-binge-season]") : null;
      if (sb2){ openBinge(prog, sb2.getAttribute("data-binge-season")); return; }
      if (e.target.id === "mwBingeMore"){ openBinge(prog, season, limit+40); return; }
      var btn = e.target.closest ? e.target.closest("[data-binge-idx]") : null;
      if (btn){ var _bg=(btn.getAttribute("data-binge-idx")||"").trim(); if(!/^\d+$/.test(_bg)) return; pop.remove(); bingePlay(prog, list, Number(_bg)); } /* 261221-MD0069A 빈 회차 순번이 0번으로 둔갑해 첫 회차가 재생되던 것 방지 */
    });
  }
  /* 261213: 가수·프로그램 영상을 더 가져올 때 쓸 검색어들 */
  function videoMoreQueries(key){
    if (!key) return [];
    var isProg = VIDEO_PROGRAMS.some(function(p){ return p[0] === key; });
    if (isProg){
      if (/쇼미더머니/i.test(key)) return ["쇼미더머니", "Show Me The Money", "쇼미더머니 공식", "쇼미더머니 라이브"];
      if (key === "K팝스타") return ["K팝스타 무대 SBS", "케이팝스타 결승", "Kpop Star stage SBS"];
      if (key === "슈퍼스타K") return ["슈퍼스타K 무대 Mnet", "슈퍼스타K 결승", "Superstar K stage Mnet"];
      if (key === "나는가수다") return ["나는가수다 무대 MBC", "나는 가수다 경연 MBC"];
      if (key === "비긴어게인") return ["비긴어게인 무대 JTBC", "Begin Again JTBC stage", "비긴어게인 인터미션 무대", "비긴어게인 시즌5 무대"];
      if (key === "마마") return ["MAMA AWARDS stage Mnet K-POP", "마마 무대 Mnet", "2024 MAMA stage", "2023 MAMA stage"];
      return [key, key + " 공식", key + " 라이브", key + " 무대"];
    }
    return [key, key + " MV", key + " 라이브", key + " 콘서트"];
  }
  /* 261213: 가수·프로그램을 누르면 유튜브 검색으로 영상을 더 가져와요 (있는 것만, 지어내지 않아요) */
  function videoFetchMore(key){
    if (!key || S.videoExtraFor === key) return;
    S.videoExtraFor = key;
    S.videoExtra = S.videoExtra || [];
    var queries = videoMoreQueries(key);
    var done = 0;
    queries.forEach(function(q){
      var ctrl = null;
      try { ctrl = new AbortController(); setTimeout(function(){ try { ctrl.abort(); } catch(e){} }, 12000); } catch(e){}
      var _vmp=null; /* 261221-MD0030B 동기 오류여도 완료 셈이 차서 다시 그려져요 */
      try{ _vmp=fetch(API + "/yt-search?q=" + encodeURIComponent(q), ctrl ? { signal: ctrl.signal } : {}); }catch(e){ _vmp=Promise.reject(e); }
      Promise.resolve(_vmp) /* 261221-MD0030B */
        .then(function(r){ return r.json(); })
        .then(function(d){
          ((d && d.results) || []).forEach(function(r){
            var vid = r.videoId || r.video_id || r.id || "";
            if (!vid) return;
            if (S.videoExtra.some(function(x){ return (x.videoId || x.video_id || "") === vid; })) return;
            var pd = parseTrack(decodeEntities(r.title), decodeEntities(r.artist || r.channel || ""));
            r.videoId = vid; r.id = "yt:" + vid; r.isYt = true;
            /* AA072-2: 공식 비긴어게인 채널 + 인터미션/시즌5 검색으로 온 무대는 시즌5로 표시 (제목에 시즌 표기 없어 시즌5 화면이 비던 문제) */
            if (key === "비긴어게인" && /인터미션|시즌\s*5/.test(q) && /beginagain|비긴어게인|jtbc/i.test(String(r.channel || ""))) r.season = "시즌 5";
            r.raw_title = decodeEntities(r.title);
            r.title = pd.title; r.artist = pd.artist;
            r.thumb = r.thumbnail || r.thumb || "";
            S.videoExtra.push(r);
          });
          if (S.videoExtra.length > 500) S.videoExtra = S.videoExtra.slice(-500);
        })
        .catch(function(){})
        .then(function(){
          done++;
          if (done === queries.length && S.tab === "video") render();
          /* AA072-2: 정주행 창이 열려 있으면 자료 도착 뒤 같은 시즌으로 다시 그려 빈 화면 방지 */
          if (done === queries.length && S._bingeOpen && document.getElementById("mwBingePop")){
            var _bo = S._bingeOpen; openBinge(_bo.prog, _bo.season, _bo.limit);
          }
        });
    });
  }
  /* 261213: 영상 섹션 카드 한 장 */
  function videoCard(t){
    var d = videoDisplay(t);
    var th = thumbFor(t);
    var art = th ? '<img loading="lazy" src="' + esc(thumbSm(t)) + '" alt="">' : IC.note;
    var _cprog = videoProgramOf(t);
    var _vcls = videoIsVertical(t) ? " v" : "";   /* 261216-63: 세로 영상은 세로 카드로 */
    var sub = [d.artistKo, _cprog].filter(Boolean).join(' · ') + '' + (videoViews(t) ? ' · 조회수 ' + fmtViews(videoViews(t)) : '');
    return '<button class="vid-card" data-act="play" data-id="' + esc(String(t.id || "")) + '"><span class="thumb"' + (th ? '' : ' style="background:' + artBg(t) + '"') + '>' + art + '</span><span class="t">' + esc(shortSong(d.song, d.artistKo)) + (videoIsOfficial(t) ? '<span class="offc">공식</span>' : '') + '</span><span class="s">' + esc(sub) + '</span></button>';
  }
  function videoSectionHtml(title, items, sec, total){
    var h = '<div class="vid-sec"><div class="vid-sec-h"><span class="vid-sec-t">' + esc(title) + (total ? ' ' + total + '개' : '') + '</span><button class="mini-btn" data-act="video-section" data-sec="' + esc(sec) + '">전체 보기</button></div>';
    if (!items.length){ h += '<div class="vid-sec-empty">아직 보여 줄 영상이 없어요. 검색하면 여기에 모여요.</div></div>'; return h; }
    h += '<div class="vid-hscroll">' + items.map(function(t){ return videoCard(t); }).join("") + '</div></div>';
    return h;
  }
  /* 261213: 영상 탭 홈 — 섹션으로 보여요 */
  function videoHomeHtml(){
    var h = '';
    var pool = videoPool().filter(videoPasses);
    var big = pool.filter(function(t){ return videoViews(t) >= 10000000; });
    big.sort(function(a, b){ return videoViews(b) - videoViews(a); });
    h += videoSectionHtml('조회수 1000만 넘는 공연 영상', big.slice(0, 20), 'views10m', big.length);
    var conc = pool.filter(function(t){ return videoProgramOf(t) === '콘서트'; });
    conc.sort(function(a, b){ return videoViews(b) - videoViews(a); });
    h += videoSectionHtml('콘서트', conc.slice(0, 20), 'concert', conc.length);
    h += '<div class="vid-sec"><div class="vid-sec-h"><span class="vid-sec-t">프로그램별</span><button class="mini-btn" data-act="video-section" data-sec="all">전체 보기</button></div><div class="vid-hscroll">' +
      VIDEO_PROGRAMS.slice(1).map(function(p){ return '<button class="chip" data-act="video-section" data-sec="prog" data-val="' + esc(p[0]) + '">' + esc(p[1]) + '</button>'; }).join("") + '</div></div>';
    h += '<div class="vid-sec"><div class="vid-sec-h"><span class="vid-sec-t">소속사별</span><button class="mini-btn" data-act="video-section" data-sec="all">전체 보기</button></div><div class="vid-hscroll">' +
      VIDEO_AGENCIES.map(function(a){ return '<button class="chip" data-act="video-section" data-sec="agency" data-val="' + esc(a) + '">' + esc(VIDEO_AGENCY_LABEL[a] || a) + '</button>'; }).join("") +
      '<button class="chip" data-act="video-section" data-sec="agency" data-val="없음">없음</button></div></div>';
    var _byViews = function(a,b){ return videoViews(b) - videoViews(a); };
    var _smtmAll = pool.filter(videoIsMnetSmtm).sort(videoSmtmSort);
    if (_smtmAll.length){
      h += videoSectionHtml('쇼미더머니 엠넷 무대 시즌순', _smtmAll.slice(0, 20), 'smtm-top', _smtmAll.length);
      var _seasons2 = []; for (var _si2=1; _si2<=12; _si2++) _seasons2.push("시즌 "+_si2);
      h += '<div class="vid-sec"><div class="vid-sec-h"><span class="vid-sec-t">쇼미더머니 시즌별</span></div><div class="vid-hscroll">' + _seasons2.map(function(sn){ return '<button class="chip" data-act="video-season" data-season="' + esc(sn) + '">' + esc(sn) + '</button>'; }).join("") + '</div></div>';
      h += '<div class="vid-sec"><div class="vid-sec-h"><span class="vid-sec-t">프로그램 정주행·대진표</span></div><div class="vid-hscroll">' + BINGE_PROGRAMS.map(function(pg){ return '<button class="chip" data-act="video-binge" data-prog="' + esc(pg) + '">' + esc(bingeLabel(pg)) + ' 정주행</button>'; }).join("") + '</div></div>';
    }
    var _killAll = pool.filter(function(t){ return videoProgramOf(t) === "킬링보이스"; }).sort(_byViews);
    if (_killAll.length) h += videoSectionHtml('킬링보이스 TOP 100', _killAll.slice(0, 20), 'killing-top', _killAll.length);
    var _fanAll = pool.filter(function(t){ return /직캠|fancam|팬캠/i.test(videoHay(t)); }).sort(_byViews);
    if (_fanAll.length) h += videoSectionHtml('아이돌 직캠 조회수 TOP', _fanAll.slice(0, 20), 'fancam-top', _fanAll.length);
    var _songMap2 = {};
    _fanAll.forEach(function(t){ var _k2 = videoSongKey(t); var _d2 = videoDisplay(t); var _v2 = videoViews(t); if (!_songMap2[_k2]) _songMap2[_k2] = {key:_k2, song:_d2.song, artist:_d2.artistKo, best:0, count:0}; if (_v2 > _songMap2[_k2].best) _songMap2[_k2].best = _v2; _songMap2[_k2].count++; });
    var _topSongs2 = Object.keys(_songMap2).map(function(k){ return _songMap2[k]; }).sort(function(a,b){ return b.best - a.best; }).slice(0, 12);
    if (_topSongs2.length){
      h += '<div class="vid-sec"><div class="vid-sec-h"><span class="vid-sec-t">곡별 직캠·무대 TOP</span></div><div class="vid-hscroll">' + _topSongs2.map(function(sg){ return '<button class="chip" data-act="video-song" data-song="' + esc(sg.key) + '">' + esc(songChipLabel(sg)) + '</button>'; }).join("") + '</div></div>';
    }
    return h;
  }
  /* 261213: "가수 - 곡"에서 곡만 뽑아요 ("아이유(IU) - 밤편지" -> "밤편지") */
  function songOnly(title, artist){
    var t = cleanTitle(title || "") || String(title || "");
    var a = String(artist || "").trim();
    if (a){
      var escA = a.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      t = t.replace(new RegExp("^" + escA + "(\\s*\\([^()]*\\))?\\s*[-–—:_]\\s*", "i"), "");
    }
    return t.trim() || String(title || "");
  }
  /* 261213: 긴 곡 제목은 태그·카드에서 짧게 보여요 ("KOOK FOCUS FANCAM 방탄소년단 정국 직캠" -> "방탄소년단 정국") */
  function shortSong(s, artistKo, max){
    var t = String(s || "").trim();
    var m = (max == null ? 18 : max);
    for (var _i = 0; _i < 3; _i++){
      var _b = t;
      t = t.replace(/^(?:\s*\[[^\]]*\])+\s*/, "");
      t = t.replace(/^\s*(?:[A-Za-z0-9]+\s+)?(?:FOCUS\s+)?FANCAM\b\s*/i, "");
      t = t.replace(/^\s*(?:FOCUS\s*CAM|팬캠|직캠|MPD|M2)\b\s*/i, "");
      if (t === _b) break;
    }
    t = t.replace(/\s*\((?:직캠|팬캠|FANCAM|FOCUS\s*CAM)\)\s*$/i, "");
    t = t.replace(/\s*(?:[-–—:|]\s*)?(?:직캠|팬캠|FANCAM|FOCUS\s*CAM)\s*$/i, "");
    t = t.replace(/^(?:\s*\[[^\]]*\])+\s*/, "").trim();
    if (!t) t = String(s || "").trim();
    if (t.length > m) t = t.slice(0, m - 1).trim() + "…";
    return t;
  }
  /* 261213: 곡 칩은 짧게 ("밤편지 · 아이유 3개", 가수가 제목에 있으면 한 번만) */
  function songChipLabel(sg){
    var sl = shortSong(sg.song, sg.artist);
    var lbl = (sg.artist && sl.indexOf(sg.artist) >= 0) ? sl : (sl + (sg.artist ? " · " + sg.artist : ""));
    return lbl + " " + sg.count + "개";
  }
  /* 261213: AI 대화에서 영상 물으면 찾을 검색어 ("money" -> 쇼미더머니) */
  function aiVideoQuery(q){
    var s = String(q || "");
    if (/money/i.test(s)) return "쇼미더머니";
    if (/쇼미더머니/i.test(s)) return "쇼미더머니";
    if (/콘서트|concert/i.test(s)) return "콘서트";
    if (/직캠|fancam|팬캠/i.test(s)) return "직캠";
    if (/뮤직비디오|영상|무대|공연/i.test(s)) return (S.lastQ || (S.cur ? (S.cur.title || "") : "") || "쇼미더머니");
    return "";
  }
  /* 261213: 유튜브에서 바로 찾아 카드로 붙여요 (저장 목록에만 있지 않아요) */
  function ytSearchTracks(queries){
    var out = [];
    var chain = Promise.resolve();
    (queries || []).forEach(function(q){
      chain = chain.then(function(){
        var _ysp=null; /* 261221-MD0030C 동기 오류여도 검색 결과가 반환돼요 */
        try{ _ysp=fetch(API + "/yt-search?q=" + encodeURIComponent(q)); }catch(e){ _ysp=Promise.reject(e); }
        return Promise.resolve(_ysp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0030C */
          ((d && d.results) || []).forEach(function(r){
            var vid = r.videoId || r.video_id || r.id || "";
            if (!vid) return;
            if (out.some(function(x){ return (x.videoId || "") === vid; })) return;
            var pd = parseTrack(decodeEntities(r.title), decodeEntities(r.artist || r.channel || ""));
            out.push({ id: "yt:" + vid, videoId: vid, isYt: true, title: pd.title, artist: pd.artist, thumb: r.thumbnail || r.thumb || "", tags: r.tags || [] });
          });
        }).catch(function(){});
      });
    });
    return chain.then(function(){ rememberAiTracks(out); return out.slice(0, 8); });
  }
  /* 261213: 검색어 추천 — 가수·곡 이름에서 앞부분만 쳐도 밑에 나와요 */
  var _suggIdx = null, _suggIdxAt = 0;
  function buildSuggestIndex(){
    var now = Date.now();
    if (_suggIdx && now - _suggIdxAt < 60000) return _suggIdx;
    var seen = {}, out = [];
    function add(text, kind){
      var t = String(text || "").trim();
      if (!t || t.length < 2) return;
      var k = kind + "|" + t.toLowerCase();
      if (seen[k]) return; seen[k] = 1;
      out.push({ text: t, kind: kind });
    }
    function addTrack(t){
      if (!t) return;
      add(t.artist || t.channel || "", "가수");
      /* 261213: 한글 가수 이름도 같이 넣어요 ("BIGBANG" → "빅뱅", "ㅂ"/"비"/"빅"으로 찾아요) */
      try { var _ako = videoDisplay(t).artistKo; if (_ako && _ako !== (t.artist || t.channel || "") && /[가-힣]/.test(_ako)) add(_ako, "가수"); } catch(e){}
      add(t.title || t.name || "", "곡");
    }
    var pools = [];
    try {
      pools = pools.concat(S.data.upload || [], S.data.chart || [], S.data.youtube || []);
      if (adminMode()) pools = pools.concat(S.data.nas || []);
      pools = pools.concat(S.videoCatalog || [], S.playlist || [], S.liked || [], S.recentTracks || [], S.searchRes || []);
    } catch(e){}
    pools.forEach(addTrack);
    _suggIdx = out; _suggIdxAt = now;
    return out;
  }
  /* 261213: 초성 검색 — "ㅂ"만 쳐도 빅뱅이 나와요 */
  var _CHO = ["ㄱ","ㄲ","ㄴ","ㄷ","ㄸ","ㄹ","ㅁ","ㅂ","ㅃ","ㅅ","ㅆ","ㅇ","ㅈ","ㅉ","ㅊ","ㅋ","ㅌ","ㅍ","ㅎ"];
  function mwChoseong(s){
    var out = "";
    s = String(s || "");
    for (var i = 0; i < s.length; i++){
      var c = s.charCodeAt(i);
      if (c >= 0xAC00 && c <= 0xD7A3) out += _CHO[Math.floor((c - 0xAC00) / 588)];
      else out += s[i];
    }
    return out;
  }
  /* 261213: 받침 없는 마지막 글자는 초성+중성이 같은 글자와도 맞아요 ("비" → "빅") */
  function mwSyllParts(ch){
    var c = String(ch || "").charCodeAt(0);
    if (c < 0xAC00 || c > 0xD7A3) return null;
    var n = c - 0xAC00;
    return { cho: Math.floor(n / 588), jung: Math.floor((n % 588) / 28), jong: n % 28 };
  }
  function mwChoseongHas(low, q){
    for (var st = 0; st < low.length; st++){
      var qi = 0, ok = true;
      for (var i = st; i < low.length && qi < q.length; i++){
        var qc = q[qi];
        if (qc >= "ㄱ" && qc <= "ㅎ"){
          if (mwChoseong(low[i]) !== qc){ ok = false; break; }
          qi++;
        } else if (low[i] === qc){
          qi++;
        } else if (qi === q.length - 1){
          var qp = mwSyllParts(qc), lp = mwSyllParts(low[i]);
          if (qp && lp && qp.jong === 0 && qp.cho === lp.cho && qp.jung === lp.jung){ qi++; }
          else { ok = false; break; }
        } else { ok = false; break; }
      }
      if (ok && qi === q.length) return st;
    }
    return -1;
  }
  function searchSuggFor(q){
    q = String(q || "").trim().toLowerCase();
    if (q.length < 1) return [];
    if (q.length < 2 && !/^[ㄱ-ㅎ]$/.test(q) && !/^[가-힣]$/.test(q)) return [];
    var hasCho = /[ㄱ-ㅎ]/.test(q);
    var idx = buildSuggestIndex(), scored = [];
    idx.forEach(function(it){
      var low = it.text.toLowerCase(), score = -1;
      if (low.indexOf(q) === 0) score = 0;
      else {
        var words = low.split(/[\s\-·&\/()]+/);
        for (var i = 0; i < words.length; i++){ if (words[i].indexOf(q) === 0){ score = 1; break; } }
        if (score < 0 && low.indexOf(q) >= 0) score = 2;
        if (score < 0 && hasCho){ var _cp = mwChoseongHas(low, q); if (_cp === 0) score = 0; else if (_cp > 0) score = 2; }
      }
      if (score >= 0) scored.push({ it: it, score: score });
    });
    scored.sort(function(a, b){ return a.score - b.score || (a.it.kind === "가수" ? 0 : 1) - (b.it.kind === "가수" ? 0 : 1) || a.it.text.length - b.it.text.length || a.it.text.localeCompare(b.it.text); });
    return scored.slice(0, 8).map(function(s){ return s.it; });
  }
  function renderSearchSugg(inputEl, boxId, onPick){
    var box = document.getElementById(boxId);
    if (!box || !inputEl) return;
    var list = searchSuggFor(inputEl.value);
    if (!list.length){ box.hidden = true; box.innerHTML = ""; return; }
    box.innerHTML = list.map(function(it, i){
      return '<button type="button" data-sugg="' + i + '"><span class="k">' + esc(it.text) + '</span><span class="t">' + esc(it.kind) + '</span></button>';
    }).join("");
    box.hidden = false;
    box._suggList = list;
    box._suggPick = onPick;
  }
  /* 261213: 앱 켤 때 차트 상위 5곡 미리 받아 둬요 (가사·사진·소리 준비) */
  function prefetchTop5(){
    try {
      if (localStorage.getItem("mw_prefetch_on") === "0") return;
      if (S.chartDate !== todayStr()) return;
      if (localStorage.getItem("mw_prefetch5_" + S.chartDate)) return;
      var tops = (S.chartItems || []).slice(0, 5);
      if (!tops.length) return;
      localStorage.setItem("mw_prefetch5_" + S.chartDate, "1");
      tops.forEach(function(top){
        if (top.thumb){ try { var im = new Image(); im.src = top.thumb; } catch(e){} }
        resolveChart(top, function(resolved){
          if (resolved && resolved.videoId) fetch(API + "/yt-save?id=" + encodeURIComponent(resolved.videoId)).catch(function(){});
        });
      });
    } catch(e){}
  }
  /* 261213: 끝까지 들은 곡은 폰에 조용히 저장해요 (다음엔 바로 틀어요) */
  function mwAutoSavePlayed(t){
    try {
      if (!t || t.id == null || offHas(t.id)) return;
      if (!adminMode()) return;
      if (typeof wifiBlocked === "function" && wifiBlocked()) return;
      if (offBytes() > 500 * 1048576) return;
      offSaveTrack(t, { quiet: true });
    } catch(e){}
  }
  /* 261213: 영상 필터 판 — 소속사·가수·정렬을 한 번에 골라요 (아래에서 올라오는 판) */
  var VIDEO_AGENCY_BIG = ["와이지", "하이브", "에스엠", "제이와이피"];
  function videoAgencyLabel(a){ return (VIDEO_AGENCY_LABEL && VIDEO_AGENCY_LABEL[a]) || a; }
  function filterSummaryText(kindTab, agencyFilter, artistFilter, sort){
    var parts = [];
    if (kindTab && kindTab !== "all"){
      parts.push({all:"전체",mv:"뮤직비디오",stage:"공연",fancam:"직캠",killing:"킬링보이스",smtm:"쇼미더머니"}[kindTab] || "");
    }
    if (agencyFilter) parts.push(agencyFilter === "없음" ? "소속사 없음" : videoAgencyLabel(agencyFilter));
    if (artistFilter) parts.push(artistFilter);
    if (sort && sort !== "views") parts.push({likes:"좋아요순",recommend:"추천순",artist:"가수순"}[sort] || sort);
    return parts.join(" · ") || "필터를 고르면 목록이 바뀌어요";
  }
  function videoArtistCounts(){
    var counts = {};
    videoPool().forEach(function(t){
      if (t.quality_pass === false) return;
      var ak = videoDisplay(t).artistKo;
      if (!ak || ak === "가수 미상") return;
      counts[ak] = (counts[ak] || 0) + 1;
    });
    return counts;
  }
  function videoArtistChoOf(name){
    var c = String(name || "").charCodeAt(0);
    if (c < 0xAC00 || c > 0xD7A3) return "";
    return _CHO[Math.floor((c - 0xAC00) / 588)];
  }
  var _vidPanelSearchTimer = null;
  function _vidPanelClearSearchTimer(){ if (_vidPanelSearchTimer){ clearTimeout(_vidPanelSearchTimer); _vidPanelSearchTimer = null; } }
  function _vidPanelMarkOn(btn){
    var scope = btn.closest(".chips");
    if (!scope) return;
    var chips = scope.querySelectorAll(".chip");
    for (var i = 0; i < chips.length; i++) chips[i].classList.remove("on");
    btn.classList.add("on");
  }
  function _vidPanelSearchChanged(which){
    var inputId = which === "artist" ? "vidArtistQ" : "vidAgencyQ";
    var el = document.getElementById(inputId);
    if (!el) return;
    var q = el.value.trim().toLowerCase();
    if (which === "artist") S.videoArtistQuery = el.value;
    else S.videoAgencyQuery = el.value;
    var scopeSel = which === "artist" ? ".vid-artists" : ".vid-agencies";
    var scope = document.querySelector(scopeSel);
    if (scope){
      var chips = scope.querySelectorAll(".chip");
      for (var i = 0; i < chips.length; i++){
        var c = chips[i];
        if ((c.dataset.artist === "" || c.dataset.agency === "") && c.textContent.trim() === "전체"){ c.style.display = ""; continue; }
        var label = (c.textContent || "").toLowerCase();
        var show = !q || label.indexOf(q) >= 0 || mwChoseongHas(label, q) >= 0;
        c.style.display = show ? "" : "none";
      }
    }
    _vidPanelClearSearchTimer();
    _vidPanelSearchTimer = setTimeout(function(){
      renderVidFilterPanel();
      var el2 = document.getElementById(inputId);
      if (el2){ el2.focus(); var v = el2.value; try { el2.setSelectionRange(v.length, v.length); } catch(err){} }
    }, 400);
  }
  function _vidPanelSearchEnter(which){
    var scopeSel = which === "artist" ? ".vid-artists" : ".vid-agencies";
    var scope = document.querySelector(scopeSel);
    if (!scope) return;
    var chips = scope.querySelectorAll(".chip");
    for (var i = 0; i < chips.length; i++){
      var c = chips[i];
      if (c.style.display === "none") continue;
      if (which === "artist" && c.dataset.artist){ S.videoArtistFilter = c.dataset.artist; S.videoShow = 60; render(); closeVidFilter(); return; }
      if (which === "agency" && c.dataset.agency){ S.videoAgencyFilter = c.dataset.agency; S.videoArtistFilter = ""; S.videoShow = 60; render(); closeVidFilter(); return; }
    }
  }
  function renderVidFilterPanel(){
    var sheet = document.getElementById("vidFilterSheet");
    if (!sheet) return;
    var panel = document.getElementById("vidFilterPanel");
    if (!panel) return;
    var agencyFilter = S.videoAgencyFilter || "";
    var artistFilter = S.videoArtistFilter || "";
    var sort = videoPref("mw_video_sort", "views");
    if (["views", "likes", "recommend", "artist"].indexOf(sort) < 0) sort = "views";
    var counts = videoArtistCounts();
    var names = Object.keys(counts).sort(function(a,b){ return counts[b] - counts[a] || a.localeCompare(b, "ko"); });
    var top10 = names.slice(0, 10);
    var cho = S.videoArtistCho || "";
    var aq = (S.videoArtistQuery || "").trim().toLowerCase();
    var shownArtists = names;
    if (cho) shownArtists = names.filter(function(n){ return videoArtistChoOf(n) === cho; });
    if (aq) shownArtists = shownArtists.filter(function(n){ var l = n.toLowerCase(); return l.indexOf(aq) >= 0 || mwChoseongHas(l, aq) >= 0; });
    var artistList = (cho || aq) ? shownArtists.slice(0, 30) : top10;
    var chos = _CHO;
    var agencyQ = (S.videoAgencyQuery || "").trim().toLowerCase();
    var restAgencies = VIDEO_AGENCIES.filter(function(a){ return VIDEO_AGENCY_BIG.indexOf(a) < 0; });
    var showRest = !!S.videoAgencyMore || !!agencyQ;
    var agencyList = VIDEO_AGENCY_BIG.concat(showRest ? restAgencies : []);
    if (agencyQ) agencyList = VIDEO_AGENCIES.filter(function(a){ return videoAgencyLabel(a).toLowerCase().indexOf(agencyQ) >= 0 || a.indexOf(agencyQ) >= 0; });
    var h = '<div class="vid-sheet-head"><b>필터</b><button class="mini-btn" data-act="video-filter-close">닫기</button></div>';
    h += '<div class="vid-sheet-sec"><div class="vid-sheet-lab">소속사</div>' +
      '<div class="vid-sheet-search"><input id="vidAgencyQ" type="search" enterkeyhint="search" placeholder="소속사 검색 (예: YG, 하이브)" autocomplete="off" value="' + esc(S.videoAgencyQuery || "") + '"></div>' +
      '<div class="chips vid-agencies">' +
      '<button class="chip' + (!agencyFilter ? " on" : "") + '" data-act="video-agency" data-agency="">전체</button>' +
      '<button class="chip' + (agencyFilter === "없음" ? " on" : "") + '" data-act="video-agency" data-agency="없음">소속사 없음</button>' +
      agencyList.map(function(a){
        return '<button class="chip' + (agencyFilter === a ? " on" : "") + '" data-act="video-agency" data-agency="' + esc(a) + '">' + esc(videoAgencyLabel(a)) + '</button>';
      }).join("") +
      (showRest ? '<button class="chip" data-act="video-agency-more">접기 ▴</button>' : '<button class="chip" data-act="video-agency-more">더 보기 ▾</button>') +
      '</div></div>';
    h += '<div class="vid-sheet-sec"><div class="vid-sheet-lab">가수</div>' +
      '<div class="vid-sheet-search"><input id="vidArtistQ" type="search" enterkeyhint="search" placeholder="가수 검색 (예: 방탄소년단, ㅂ)" autocomplete="off" value="' + esc(S.videoArtistQuery || "") + '"></div>' +
      '<div class="chips vid-chos">' +
      '<button class="chip' + (!cho ? " on" : "") + '" data-act="video-artist-cho" data-cho="">전체</button>' +
      chos.map(function(c){ return '<button class="chip' + (cho === c ? " on" : "") + '" data-act="video-artist-cho" data-cho="' + c + '">' + c + '</button>'; }).join("") +
      '</div>' +
      '<div class="chips vid-artists">' +
      '<button class="chip' + (!artistFilter ? " on" : "") + '" data-act="video-artist" data-artist="">전체</button>' +
      artistList.map(function(n){
        return '<button class="chip' + (artistFilter === n ? " on" : "") + '" data-act="video-artist" data-artist="' + esc(n) + '">' + esc(n) + ' ' + counts[n] + '</button>';
      }).join("") +
      '</div>' +
      '<div class="vid-sheet-note">' + (cho || aq ? '가수 ' + artistList.length + '명' : '인기 가수 10명 · 초성을 누르면 그 초성 가수만 나와요') + '</div></div>';
    var sortOpts = [["views","조회수순"],["likes","좋아요순"],["recommend","추천순"]];
    h += '<div class="vid-sheet-sec"><div class="vid-sheet-lab">정렬</div><div class="chips">' +
      sortOpts.map(function(o){
        return '<button class="chip' + (sort === o[0] ? " on" : "") + '" data-act="video-sort" data-sort="' + o[0] + '">' + o[1] + '</button>';
      }).join("") + '</div>' +
      '<div class="vid-sheet-note">좋아요순은 좋아요 수가 있는 영상부터 나와요. 없는 영상은 뒤로 가요.</div></div>';
    h += '<div class="vid-sheet-foot"><button class="chip" data-act="video-filter-reset">초기화</button><button class="chip on" data-act="video-filter-close">적용하고 닫기</button></div>';
    panel.innerHTML = h;
  }
  function ensureVidFilterSheet(){
    var sheet = document.getElementById("vidFilterSheet");
    if (sheet) return sheet;
    var d = document.createElement("div");
    d.className = "vid-sheet";
    d.id = "vidFilterSheet";
    d.innerHTML = '<div class="vid-sheet-back" data-act="video-filter-close"></div><div class="vid-sheet-panel" id="vidFilterPanel" role="dialog" aria-label="영상 필터"></div>';
    document.body.appendChild(d);
    return d;
  }
  function openVidFilter(){
    var sheet = ensureVidFilterSheet();
    renderVidFilterPanel();
    sheet.classList.add("open");
  }
  function closeVidFilter(){
    var sheet = document.getElementById("vidFilterSheet");
    if (sheet) sheet.classList.remove("open");
  }

  function videoTabHtml(){
    loadVideoCatalog(); loadStageCatalog();
    /* 261213: 가수 칩은 한글 이름으로 보여 줘요 (BIGBANG -> 빅뱅) */
    function _artKo(name){
      var n = String(name || "").trim();
      if (!n) return n;
      var k = VIDEO_ARTIST_KO[n.toLowerCase()];
      if (!k){ var _b = n.replace(/\s*\([^()]*\)\s*$/, "").trim().toLowerCase(); k = VIDEO_ARTIST_KO[_b]; }
      if (!k){ var _t = n.split(/\s+/)[0].toLowerCase(); k = VIDEO_ARTIST_KO[_t]; }
      if (!k && /[가-힣]/.test(n)){ var _h = n.replace(/[^가-힣\s]/g, "").trim(); if (_h) k = _h; }
      return k || n;
    }
    /* 261213: 영상 종류 탭 — 전체/뮤직비디오/공연/직캠/킬링보이스/쇼미더머니 */
    var kindTab = videoPref("mw_video_kindtab", "mv");
    /* 261213: 영상 탭은 "공식 뮤직비디오 / 공연 영상" 두 갈래로 나눠요 */
    if (kindTab === "fancam" || kindTab === "killing" || kindTab === "smtm" || kindTab === "all") kindTab = "stage";
    if (["mv", "stage"].indexOf(kindTab) < 0) kindTab = "mv";
    var sort = videoPref("mw_video_sort", "views");
    if (["views", "likes", "recommend", "artist"].indexOf(sort) < 0) sort = "views";
    /* 261214-18: 프로그램 골랐을 때는 가수순을 빼고 가수별 버튼으로 봐요 */
    if (S.videoProgramFilter && sort === "artist") sort = "views";
    var prog = kindTab === "smtm" ? "쇼미더머니" : (kindTab === "killing" ? "킬링보이스" : "all");
    /* 품질 관문에서 떨어진 영상(quality_pass가 거짓)은 목록에 올리지 않아요 */
    var pool = videoPool().filter(videoPasses);
    var list = pool.slice();
    /* 공식 뮤직비디오 / 공연 영상 두 갈래예요. 공연 쪽에는 직캠·킬링보이스·쇼미더머니가 다 들어가요. */
    if (kindTab === "mv") list = list.filter(function(t){ return videoKindOf(t) === "mv"; });
    else list = list.filter(function(t){ return videoKindOf(t) !== "mv"; });
    var _topSongs = [];
    if (kindTab === "fancam" || kindTab === "stage"){
      var _songMap = {};
      list.forEach(function(t){ var _k = videoSongKey(t); var _d = videoDisplay(t); var _v = videoViews(t); if (!_songMap[_k]) _songMap[_k] = {key:_k, song:_d.song, artist:_d.artistKo, best:0, count:0}; if (_v > _songMap[_k].best) _songMap[_k].best = _v; _songMap[_k].count++; });
      _topSongs = Object.keys(_songMap).map(function(k){ return _songMap[k]; }).sort(function(a,b){ return b.best - a.best; }).slice(0, 12);
    }
    if (kindTab === "smtm" && S.videoSeason){ list = list.filter(function(t){ return videoSeasonOf(t) === S.videoSeason; }); }
    if ((kindTab === "fancam" || kindTab === "stage") && S.videoSong){ list = list.filter(function(t){ return videoSongKey(t) === S.videoSong; }); }
    var agencyFilter = S.videoAgencyFilter || "";
    /* 261214-18: 프로그램 고르면 그 프로그램에 실제로 있는 소속사만 남기고,
       그 프로그램에 없는 소속사를 골라 둔 상태면 풀어서 빈 목록에 갇히지 않게 해요 */
    var _progSel = S.videoProgramFilter || "";
    var _progBase = list.slice();
    var _progAgencies = [], _progNoAgency = 0;
    if (_progSel){
      var _agCount = {};
      _progBase.forEach(function(t){
        if (videoProgramOf(t) !== _progSel) return;
        var _ags = videoAgencyOf(t).filter(function(a){ return a && a !== "테디"; });
        if (!_ags.length) _progNoAgency++;
        _ags.forEach(function(a){ _agCount[a] = (_agCount[a] || 0) + 1; });
      });
      _progAgencies = Object.keys(_agCount)
        .sort(function(a, b){ return _agCount[b] - _agCount[a] || a.localeCompare(b, "ko"); })
        .map(function(a){ return [a, _agCount[a]]; });
      if (agencyFilter === "없음" && !_progNoAgency){ agencyFilter = ""; S.videoAgencyFilter = ""; }
      else if (agencyFilter && agencyFilter !== "없음" && !_agCount[agencyFilter]){ agencyFilter = ""; S.videoAgencyFilter = ""; }
    }
    if (agencyFilter === "없음") list = list.filter(function(t){ return videoAgencyOf(t).length === 0; });
    else if (agencyFilter) list = list.filter(function(t){ return videoAgencyOf(t).indexOf(agencyFilter) >= 0; });
    if (S.videoSpecial === "views10m"){
      list = pool.filter(function(t){ return videoViews(t) >= 10000000; });
      if (agencyFilter === "없음") list = list.filter(function(t){ return videoAgencyOf(t).length === 0; });
      else if (agencyFilter) list = list.filter(function(t){ return videoAgencyOf(t).indexOf(agencyFilter) >= 0; });
    } else if (S.videoSpecial === "concert"){
      list = pool.filter(function(t){ return videoProgramOf(t) === "콘서트"; });
      if (agencyFilter === "없음") list = list.filter(function(t){ return videoAgencyOf(t).length === 0; });
      else if (agencyFilter) list = list.filter(function(t){ return videoAgencyOf(t).indexOf(agencyFilter) >= 0; });
    }
    /* 261213: 프로그램 필터 */
    if (S.videoProgramFilter) list = list.filter(function(t){ return videoProgramOf(t) === S.videoProgramFilter; });
    if (S.videoProgramFilter === "쇼미더머니") list = list.filter(videoIsMnetSmtm);
    /* 261213: 영상 검색어 — 영상 탭 검색창에서 친 말을 영상 목록에서 찾아요 */
    var _vq = (S.videoQuery || "").trim().toLowerCase();
    if (_vq) list = list.filter(function(t){ var _h = videoHay(t).toLowerCase(); return _h.indexOf(_vq) >= 0 || (/[ㄱ-ㅎ]/.test(_vq) && mwChoseongHas(_h, _vq) >= 0); });
    list.sort(function(a, b){
      /* 261213: 공식 영상을 위로, 공식이 아닌 건 밑으로 */
      var _oa = videoIsOfficial(a), _ob = videoIsOfficial(b);
      if (_oa !== _ob) return _oa ? -1 : 1;
      if (sort === "artist"){
        var r = videoDisplay(a).artistKo.localeCompare(videoDisplay(b).artistKo, "ko");
        if (r) return r;
        var dv2 = videoViews(b) - videoViews(a);
        if (dv2) return dv2;
        return videoDisplay(a).song.localeCompare(videoDisplay(b).song, "ko");
      }
      if (sort === "likes"){
        var dl = videoLikes(b) - videoLikes(a);
        if (dl) return dl;
        return videoViews(b) - videoViews(a);
      }
      if (sort === "recommend"){
        /* 추천순: 공식 점수와 조회수를 함께 봐요 (조회수는 로그로 눌러 한쪽이 다 차지 않게 해요) */
        var sa = videoScore(a) + Math.log10(videoViews(a) + 1) * 8 + Math.min(20, (S.playCounts && S.playCounts[a.id]) || 0);
        var sb = videoScore(b) + Math.log10(videoViews(b) + 1) * 8 + Math.min(20, (S.playCounts && S.playCounts[b.id]) || 0);
        if (sb !== sa) return sb - sa;
        return videoViews(b) - videoViews(a);
      }
      /* 조회수순: 조회수 큰 순, 같으면 공식 점수 큰 순이에요 */
      var dv = videoViews(b) - videoViews(a);
      if (dv) return dv;
      return videoScore(b) - videoScore(a);
    });
    /* 좋아요순이면 좋아요 수를 받아와요 (없으면 뒤로 가요) */
    if (sort === "likes") videoFetchLikes(list.slice(0, 60));
    /* 261216-63: '이 영상으로' 고른 영상이 같은 곡 안에서 맨 위로 와요 */
    list = applyVidPicks(list);
    /* 가수별 수 세기 (가수순 묶음에 써요) */
    var artistCounts = {}, artistViews = {};
    list.forEach(function(t){
      var ak = videoDisplay(t).artistKo;
      artistCounts[ak] = (artistCounts[ak] || 0) + 1;
      artistViews[ak] = (artistViews[ak] || 0) + videoViews(t);
    });
    var artistFilter = S.videoArtistFilter || "";
    if (artistFilter === "가수 미상" || (artistFilter && !artistCounts[artistFilter])) artistFilter = "";
    videoFetchMore(artistFilter || (kindTab === "smtm" ? "쇼미더머니" : (kindTab === "killing" ? "킬링보이스" : (S.videoProgramFilter === "마마" ? "마마" : ""))));
    var viewList = artistFilter ? list.filter(function(t){ return videoDisplay(t).artistKo === artistFilter; }) : list;
    /* 같은 곡 비교: 같은 가수·같은 곡이 몇 개인지 미리 세요 */
    var songCounts = {};
    list.forEach(function(t){ var k = videoSongKey(t); songCounts[k] = (songCounts[k] || 0) + 1; });
    /* 쇼미더머니는 엠넷 무대만 시즌 오름차순, 1화부터 날짜순 */
    if ((kindTab === "smtm" || S.videoProgramFilter === "쇼미더머니") && !S.videoSpecial){
      viewList = viewList.filter(videoIsMnetSmtm).slice().sort(videoSmtmSort);
    }
    if (["K팝스타","슈퍼스타K"].indexOf(S.videoProgramFilter) >= 0 && !S.videoSpecial){
      viewList = viewList.slice().sort(videoSmtmSort);
    }
    /* 261219-MAMA1: 마마는 엠넷 공식 채널만, 연도별 묶음 최근 연도부터 그해 무대 조회수순 정주행.
       서버 자료에 year 칸이 없어 제목의 연도(예: 2024 MAMA)를 뽑아요. 모르는 연도는 지어내지 않고 뒤로 보내요. */
    var videoMamaYear = function(t){
      var y = +(t.year || 0); if (y >= 1990 && y <= 2100) return y;
      var raw = String(t.raw_title || t.title || "");
      var m = raw.match(/(20\d\d)\s*MAMA/i) || raw.match(/MAMA[^0-9]{0,12}(20\d\d)/i);
      return m ? +m[1] : 0;
    };
    if (S.videoProgramFilter === "마마" && !S.videoSpecial){
      viewList = viewList.filter(function(t){ return /mnet|엠넷|^M2$/i.test(String(t.channel || t.artist || "").trim()); })
        .slice().sort(function(a,b){ var ya=videoMamaYear(a), yb=videoMamaYear(b); if (ya!==yb) return yb-ya; return videoViews(b)-videoViews(a); });
    }
    var showN = S.videoSpecial ? viewList.length : Math.max(60, +(S.videoShow || 60) || 60);
    var shown = Math.min(showN, viewList.length);
    /* 머리말 + 종류 탭 + 검색 + 필터 버튼 — 필터 줄은 없어서 목록이 화면을 가득 채워요 */
    var activeFilters = 0;
    if (kindTab !== "all") activeFilters++;
    if (agencyFilter) activeFilters++;
    if (artistFilter) activeFilters++;
    if (sort !== "views") activeFilters++;
    var kindLabel = {all:"영상",mv:"공식 뮤직비디오",stage:"공연 영상",fancam:"직캠",killing:"킬링보이스",smtm:"쇼미더머니"}[kindTab] || "영상";
    var h = '<div class="sec-t"><span class="sec-ttl">영상</span><span class="sec-sub">공식 뮤직비디오와 공연 영상을 나눠 봐요</span></div>';
    /* 두 갈래 개수 */
    var _segBase = pool.filter(function(t){
      var _q = (S.videoQuery || "").trim().toLowerCase();
      if (!_q) return true;
      var _h2 = videoHay(t).toLowerCase();
      return _h2.indexOf(_q) >= 0 || (/[ㄱ-ㅎ]/.test(_q) && mwChoseongHas(_h2, _q) >= 0);
    });
    var _mvN = _segBase.filter(function(t){ return videoKindOf(t) === "mv"; }).length;
    var _stN = _segBase.filter(function(t){ return videoKindOf(t) !== "mv"; }).length;
    var h = '<div class="sec-t"><span class="sec-ttl">영상</span><span class="sec-sub">공식 뮤직비디오와 공연 영상을 나눠 봐요</span></div>';
    h += '<div class="vid-seg" role="tablist" aria-label="영상 갈래">' +
      '<button role="tab" data-act="video-kindtab" data-kind="mv" class="' + (kindTab === "mv" ? "on" : "") + '">공식 뮤직비디오</button>' +
      '<button role="tab" data-act="video-kindtab" data-kind="stage" class="' + (kindTab === "stage" ? "on" : "") + '">공연 영상</button>' +
      '</div>';
    h += '<div class="vid-chip-lab">프로그램 정주행·대진표</div><div class="vid-chips">' + BINGE_PROGRAMS.map(function(pg){ return '<button class="chip" data-act="video-binge" data-prog="' + esc(pg) + '">' + esc(bingeLabel(pg)) + ' 정주행</button>'; }).join("") + '</div>';
    h += '<form class="search-box vid-search" onsubmit="return vidSearchGo(event)"><input id="vidQ" type="search" enterkeyhint="search" placeholder="영상 목록에서 곡·가수 찾기" autocomplete="off" value="' + esc(S.videoQuery || "") + '"><button type="button" class="mic-btn" data-act="voice-search" data-target="vidQ" aria-label="음성 검색"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0"/><line x1="12" y1="17" x2="12" y2="22"/><line x1="8" y1="22" x2="16" y2="22"/></svg></button><button type="submit">검색</button></form><div class="search-sugg" id="vidSugg" hidden></div>';
    /* 261213: 공연 영상에서는 프로그램별로도 골라봐요 (나는가수다·킬링보이스·쇼미더머니 등) */
    if (kindTab === "stage"){
      /* 261213: 프로그램 버튼은 영상이 많은 주요 것만 (최대 8개) */
      var _progCount = {};
      /* 261214-18: 이미 고른 프로그램으로 좁혀진 목록이 아니라 전체 공연 목록으로 세요.
         그래야 콘서트를 고른 뒤에도 다른 프로그램으로 바로 바꿀 수 있어요 */
      _progBase.forEach(function(t){ var _p = videoProgramOf(t); if (_p) _progCount[_p] = (_progCount[_p] || 0) + 1; });
      var _progList = VIDEO_PROGRAMS.slice(1).filter(function(p){ return (_progCount[p[0]] || 0) >= 5; })
        .sort(function(a, b){ return (_progCount[b[0]] || 0) - (_progCount[a[0]] || 0); })
        .slice(0, 8);
      if (_progSel && !_progList.some(function(p){ return p[0] === _progSel; })){
        var _selP = VIDEO_PROGRAMS.filter(function(p){ return p[0] === _progSel; })[0];
        if (_selP) _progList.push(_selP);
      }
      if (_progList.length){
        h += '<div class="vid-chip-lab">프로그램</div><div class="vid-chips" role="tablist" aria-label="프로그램">' +
          '<button role="tab" data-act="video-program" data-prog="" class="' + (S.videoProgramFilter ? "" : "on") + '">전체</button>' +
          _progList.map(function(p){
            return '<button role="tab" data-act="video-program" data-prog="' + esc(p[0]) + '" class="' + (S.videoProgramFilter === p[0] ? "on" : "") + '">' + esc(p[1]) + '</button>';
          }).join("") + '</div>';
      }
    }
    /* 소속사 — 프로그램 고르면 그 프로그램에 있는 소속사만, 고를 게 없으면 줄째로 숨겨요 */
    if (!_progSel){
      h += '<div class="vid-chip-lab">소속사</div><div class="vid-chips" role="tablist" aria-label="소속사">' +
        '<button role="tab" data-act="video-agency" data-agency="" class="' + (agencyFilter ? "" : "on") + '">전체</button>' +
        '<button role="tab" data-act="video-agency" data-agency="없음" class="' + (agencyFilter === "없음" ? "on" : "") + '">소속사 없음</button>' +
        (function(){ var _big = VIDEO_AGENCIES.filter(function(a){ return a !== "테디"; }).slice(0, 4);
          if (agencyFilter && agencyFilter !== "없음" && _big.indexOf(agencyFilter) < 0) _big.push(agencyFilter);
          return _big.map(function(a){
            return '<button role="tab" data-act="video-agency" data-agency="' + esc(a) + '" class="' + (agencyFilter === a ? "on" : "") + '">' + esc(VIDEO_AGENCY_LABEL[a] || a) + '</button>';
          }).join("") + '<button data-act="video-filter-open">더 보기</button>'; })() + '</div>';
    } else if (_progAgencies.length + (_progNoAgency ? 1 : 0) >= 2){
      h += '<div class="vid-chip-lab">소속사</div><div class="vid-chips" role="tablist" aria-label="소속사">' +
        '<button role="tab" data-act="video-agency" data-agency="" class="' + (agencyFilter ? "" : "on") + '">전체</button>' +
        (_progNoAgency ? '<button role="tab" data-act="video-agency" data-agency="없음" class="' + (agencyFilter === "없음" ? "on" : "") + '">소속사 없음 ' + _progNoAgency + '</button>' : "") +
        (function(){ var _top = _progAgencies.slice(0, 4);
          if (agencyFilter && agencyFilter !== "없음" && !_top.some(function(p){ return p[0] === agencyFilter; })){
            var _sel = _progAgencies.filter(function(p){ return p[0] === agencyFilter; })[0]; if (_sel) _top.push(_sel);
          }
          return _top.map(function(p){
            return '<button role="tab" data-act="video-agency" data-agency="' + esc(p[0]) + '" class="' + (agencyFilter === p[0] ? "on" : "") + '">' + esc(VIDEO_AGENCY_LABEL[p[0]] || p[0]) + ' ' + p[1] + '</button>';
          }).join("") + (_progAgencies.length > _top.length ? '<button data-act="video-filter-open">더 보기</button>' : ""); })() + '</div>';
    }
    /* 정렬 — 프로그램 고르면 가수순은 빼요 (아래 가수별 버튼이 대신해요) */
    var _sorts = _progSel
      ? [["views", "조회수순"], ["recommend", "추천순"]]
      : [["views", "조회수순"], ["recommend", "추천순"], ["artist", "가수순"]];
    if (list.length >= 2){
      h += '<div class="vid-chip-lab">정렬</div><div class="vid-chips" role="tablist" aria-label="정렬">' +
        _sorts.map(function(sp){ return '<button role="tab" data-act="video-sort" data-sort="' + sp[0] + '" class="' + (sort === sp[0] ? "on" : "") + '">' + sp[1] + '</button>'; }).join("") + '</div>';
    }
    /* 가수별 — 프로그램 고르면 그 프로그램 가수만 조금만 보여요 */
    var _artKeys = Object.keys(artistCounts).filter(function(k){ return k && k !== "가수 미상"; })
      .sort(function(a, b){ return artistCounts[b] - artistCounts[a]; }).slice(0, 8);
    /* 261213: 이름이 기호·대괄호만 남는 가수는 칩에서 빼요 */
    _artKeys = _artKeys.filter(function(k){
      var _nm = _artKo(k);
      return _nm && _nm.replace(/[^0-9A-Za-z\uac00-\ud7a3]/g, "").length >= 2;
    });
    if (_artKeys.length && (!_progSel || _artKeys.length >= 2)){
      var _artLab = _progSel ? esc(_progSel) + " 가수별" : "가수별";
      h += '<div class="vid-chip-lab">' + _artLab + '</div><div class="vid-chips" role="tablist" aria-label="' + _artLab + '">' +
        '<button role="tab" data-act="video-artist" data-artist="" class="' + (artistFilter ? "" : "on") + '">전체 ' + list.length + '개</button>' +
        _artKeys.map(function(a){ return '<button role="tab" data-act="video-artist" data-artist="' + esc(a) + '" class="' + (artistFilter === a ? "on" : "") + '">' + esc(_artKo(a)) + ' ' + artistCounts[a] + '</button>'; }).join("") +
        '<button data-act="video-filter-open">검색·더 보기</button></div>';
    }
    if (sort === "likes" && S.videoLikesLoading) h += '<div class="empty"><span class="spin"></span> 좋아요 수 받아오는 중…</div>';
    h += sectionHead((artistFilter ? artistFilter + " · " : "") + kindLabel,
      shown < viewList.length ? "전체 " + viewList.length + "개 중 " + shown + "개" : viewList.length + "개", "");
    if (!viewList.length){
      h += '<div class="empty">영상이 없어요. 필터를 바꾸거나 검색어를 지워 보세요.</div>';
      return h;
    }
    var lastArtist = "";
    var lastSeason = "";
    h += '<div class="list vid-list">' + viewList.slice(0, showN).map(function(t){
      var d = videoDisplay(t);
      var out = "";
      if (sort === "artist" && d.artistKo !== lastArtist){
        lastArtist = d.artistKo;
        out += '<div class="vid-group"><span class="vid-group-name">' + esc(d.artistKo) + '</span>' +
          '<span class="vid-group-sub">' + artistCounts[d.artistKo] + '개' +
          (artistViews[d.artistKo] ? ' · 조회수 합계 ' + fmtViews(artistViews[d.artistKo]) : '') + '</span>' +
          '<button class="mini-btn" data-act="video-artist" data-artist="' + esc(d.artistKo) + '">이 가수만</button></div>';
      }
      /* 태그: 공식 배지는 제목 옆에, 프로그램 태그는 칩으로. 둘 다 보여요. */
      var _prog = videoProgramOf(t);
      var _off = videoIsOfficial(t);
      var _tags = [];
      if (kindTab === "mv"){ _tags.push(_off ? "공식 뮤직비디오" : "뮤직비디오"); if (_prog) _tags.push(_prog); }
      else { if (_prog) _tags.push(_prog); else _tags.push("공연 영상"); }
      var _srcTag = videoSourceTag(t); if (_srcTag && _tags.indexOf(_srcTag) < 0) _tags.push(_srcTag);
      var subParts = [d.artistKo];
      if (d.channelKo && d.channelKo !== d.artistKo) subParts.push(d.channelKo);
      if (S.videoProgramFilter === "마마" && videoMamaYear(t)) subParts.push(videoMamaYear(t) + "년");
      if (videoViews(t)) subParts.push("조회수 " + fmtViews(videoViews(t)));
      var _bl = bingeLine(t); if (_bl) subParts.push(_bl);
      /* 261223-MUSIC-013: trackRow 가 sub 끝에 곡 길이를 또 붙여 '4:24 · 4:24' 로 두 번 보이던 것 제거 */
      if (videoLikes(t)) subParts.push("좋아요 " + fmtViews(videoLikes(t)));
      /* 261223-MUSIC-013: 32자에서 잘리던 영상 제목을 늘려 두 줄 말줄임(CSS)에 맡긴다 */
      var rowTrack = Object.assign({}, t, { title: shortSong(d.song, d.artistKo, 56), artist: subParts.join(" · "), tags: _tags, tag: "", official: _off });
      var _bprog = videoBracketProg(t);
      if (_bprog && (S.videoProgramFilter === _bprog || kindTab === "smtm") && !S.videoSpecial){
        var _se = videoSeasonOf(t);
        if (_se !== lastSeason){ lastSeason = _se; out += '<div class="vid-group"><span class="vid-group-name">' + esc(_prog + " " + _se) + '</span><button class="mini-btn" data-act="video-bracket" data-prog="' + esc(_bprog) + '" data-season="' + esc(_se) + '">대진표</button></div>'; }
      }
      var _my = (S.videoProgramFilter === "마마" && !S.videoSpecial) ? videoMamaYear(t) : 0;
      if (S.videoProgramFilter === "마마" && !S.videoSpecial && String(_my || "연도미상") !== lastSeason){
        lastSeason = String(_my || "연도미상");
        var _myN = viewList.filter(function(x){ return videoMamaYear(x) === _my; }).length;
        out += '<div class="vid-group"><span class="vid-group-name">' + (_my ? "마마 " + _my + "년" : "마마 연도 미상") + '</span><span class="vid-group-sub">' + _myN + '개</span></div>';
      }
      out += trackRow(rowTrack, {});
      out += videoMatchLine(t);
      var key = videoSongKey(t);
      if (songCounts[key] > 1){
        out += '<div class="vid-compare-bar"><button class="mini-btn" data-act="video-compare" data-key="' + esc(key) + '">' +
          (S.videoCompareKey === key ? "같은 곡 비교 접기" : "같은 곡 " + songCounts[key] + "개 비교") + '</button></div>';
        if (S.videoCompareKey === key){
          var same = list.filter(function(x){ return videoSongKey(x) === key; })
            .slice().sort(function(a,b){ return videoViews(b) - videoViews(a); });
          out += '<div class="vid-compare">' + same.map(function(x){
            var xd = videoDisplay(x);
            var xtag = videoKindOf(x) === "mv" ? "공식 뮤직비디오" : (videoProgramOf(x) || "공연 영상");
            return '<div class="vid-compare-row"><span class="vid-compare-main"><b>' + esc(xd.song) + '</b>' +
              '<span>' + esc(xd.artistKo) + ' · ' + esc(xtag) +
              (videoViews(x) ? ' · 조회수 ' + fmtViews(videoViews(x)) : '') +
              (x.duration ? ' · ' + fmt(x.duration) : '') + '</span></span>' +
              '<button class="mini-btn" data-act="video-pick" data-key="' + esc(key) + '" data-id="' + esc(x.id) + '">이 영상으로</button>' +
              '<button class="mini-btn hot" data-act="play" data-id="' + esc(x.id) + '">듣기</button></div>';
          }).join("") + '</div>';
        }
      }
      return out;
    }).join("") + '</div>';
    if (shown < viewList.length){
      h += '<button class="big-btn hot vid-load-more" data-act="video-more">더보기 · ' +
        Math.min(60, viewList.length - shown) + '개 더 (전체 ' + viewList.length + '개 중 ' + shown + '개 보는 중)</button>';
    }
    return h;
  }

  function vidSearchGo(e){
    if (e) e.preventDefault();
    var inp = document.getElementById("vidQ");
    var q = inp ? inp.value.trim() : "";
    /* 261213: 영상 탭 검색은 영상 목록에서 찾아요. 홈(메인 검색)으로 가지 않아요. */
    S.videoQuery = q;
    S.tab = "video";
    S.videoHome = false;
    S.videoShow = 60;
    render();
    scrollTop0();
    return false;
  }
  /* 261213: 영상 검색창은 인라인 onsubmit이라서 전역으로 노출해야 해요. 안 그러면 폼이 그냥 제출돼서 홈으로 가요. */
  window.vidSearchGo = vidSearchGo;
  /* 261213: 음성 검색 — 말하면 글로 바꿔서 찾아요 */
  function voiceSearch(targetId, btn){
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    var inp = document.getElementById(targetId);
    mwVoiceHelp._target = targetId; mwVoiceHelp._btn = btn || null;
    if (!SR){ mwVoiceHelp("이 기기에서는 음성 검색이 안 돼요. 크롬 브라우저에서 마이크를 켜고 다시 시도해 주세요."); return; }
    if (!inp) return;
    try {
      var rec = new SR();
      rec.lang = "ko-KR";
      rec.interimResults = true;
      rec.maxAlternatives = 1;
      if (btn) btn.classList.add("on");
      rec.onresult = function(e){
        var txt = "";
        for (var i = e.resultIndex; i < e.results.length; i++){ txt += e.results[i][0].transcript; }
        inp.value = txt;
        if (e.results[e.results.length - 1].isFinal){
          try { rec.stop(); } catch(err){}
          if (targetId === "vidQ") vidSearchGo(null);
          else { S.tab = "search"; doSearch(txt.trim(), 0); scrollTop0(); }
        }
      };
      rec.onerror = function(e){
        if (btn) btn.classList.remove("on");
        if (e.error === "not-allowed" || e.error === "service-not-allowed") mwVoiceHelp("마이크가 꺼져 있어요. 브라우저 설정에서 이 사이트의 마이크를 켜고 다시 시도해 주세요.");
        else if (e.error === "no-speech") mwVoiceHelp("아무 소리도 안 들렸어요. 마이크에 대고 또렷하게 말한 뒤 다시 시도해 주세요.");
        else if (e.error !== "aborted") mwVoiceHelp("음성 검색이 안 됐어요. 마이크를 켰는지 확인하고 다시 시도해 주세요.");
      };
      rec.onend = function(){ if (btn) btn.classList.remove("on"); };
      rec.start();
      toast("말씀해 주세요…");
    } catch(err){ if (btn) btn.classList.remove("on"); mwVoiceHelp("음성 검색을 시작하지 못했어요. 마이크를 켰는지 확인하고 다시 시도해 주세요."); }
  }
  /* 261213: 음성 검색이 안 되면 마이크 켜는 법 창을 바로 띄워요 */
  function mwVoiceHelp(msg){
    var d = document.getElementById("voiceHelp");
    if (!d) return;
    var m = document.getElementById("voiceHelpMsg");
    if (m) m.textContent = msg || "마이크를 켜야 음성 검색이 돼요.";
    if (!d._bound){
      d._bound = true;
      var r = document.getElementById("voiceRetryBtn");
      if (r) r.addEventListener("click", function(){ mwVoiceHelpHide(); voiceSearch(mwVoiceHelp._target || "qInput", mwVoiceHelp._btn || null); });
      var c = document.getElementById("voiceHelpCloseBtn");
      if (c) c.addEventListener("click", mwVoiceHelpHide);
      d.addEventListener("click", function(e){ if (e.target === d) mwVoiceHelpHide(); });
    }
    d.hidden = false;
  }
  function mwVoiceHelpHide(){ var d = document.getElementById("voiceHelp"); if (d) d.hidden = true; }
  /* 261213: 검색어 추천 묶기 (메인 검색창 + 영상 검색창) */
  (function(){
    var _suggTimer = null;
    function pickMain(word){
      var inp = document.getElementById("qInput");
/* @@MW-SLICE-END@@ */
