/* ===== MuseWave · 06-video.js — 영상 모드(뮤직비디오 보면서 듣기) =====
   2026-12-14 뮤즈2: 02-lyrics.js 안에 섞여 있던 실제 영상 조각(원문 5479-5767행)을 떼어냈습니다.
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 5493-5782행: // ---------- 영상 모드: 유튜브뮤직처럼 뮤직비디오를 보면서 들어요 ----------  --- */
      lyrTopPaint();
      if (lyrFollowPending && S.cur){ lyrFollowPending = false; try { openLyrics(S.videoMode ? true : undefined); } catch(e){} }
    }
  }

  function nextTrack(){
    /* 261212-308: 곡을 찾는 중에 또 누르면 곡을 건너뛰어 버려요. 1.5초 안에 두 번 눌린 건 무시해요. */
    if (S._resolving && S.cur && (Date.now() - (S._resolveAt || 0) < 1500)){ toast("지금 곡을 찾고 있어요"); return; }
    if (!Array.isArray(S.queue)) S.queue = []; // 261220-MD1931A
    S.qidx = (typeof S.qidx === "number" && isFinite(S.qidx)) ? Math.floor(S.qidx) : -1; // 261220-MD1931A
    if (S.repeat === "one" && S.queue.length){ if (S.videoMode && ytReady()){ ytSeek(0); ytPlay(); return; } aud.currentTime = 0; aud.play(); return; }
    var lastIdx = S.queue.length - 1;
    var needReco = !S.queue.length || (S.shuffle && S.queue.length < 2) || (S.repeat === "off" && S.qidx >= lastIdx);
    if (needReco){
      if (typeof buildRecoRadioPool === "function"){
        var ex = {};
        if (S.cur && S.cur.id != null) ex[String(S.cur.id)] = 1;
        (S.queue || []).forEach(function(x){ if (x && x.id != null) ex[String(x.id)] = 1; });
        var _pool = buildRecoRadioPool(ex); var add = shuffled(Array.isArray(_pool) ? _pool.filter(function(x){ return x && typeof x === "object" && x.id != null; }) : []).slice(0, 15); // 261220-MD1931A
        if (add.length){
          S.queue = (S.queue || []).concat(add);
          saveQueue();
          var nextPos = S.qidx >= 0 ? S.qidx + 1 : 0;
          if (nextPos >= S.queue.length) nextPos = 0;
          if (!S.queue[nextPos] || typeof S.queue[nextPos] !== "object") return; // 261220-MD1931A
          playTrack(S.queue[nextPos], S.queue);
          return;
        }
      }
      return;
    }
    var nextIdx = S.shuffle ? Math.floor(Math.random() * S.queue.length) : (S.qidx + 1) % S.queue.length;
    if (!S.queue[nextIdx] || typeof S.queue[nextIdx] !== "object") return; // 261220-MD1931A
    playTrack(S.queue[nextIdx], S.queue);
  }
  function prevTrack(){
    if (!Array.isArray(S.queue) || !S.queue.length) return; // 261220-MD1931A
    var _qi = (typeof S.qidx === "number" && isFinite(S.qidx)) ? Math.floor(S.qidx) : 0; // 261220-MD1931A
    var prevIdx = ((_qi - 1) % S.queue.length + S.queue.length) % S.queue.length; // 261220-MD1931A
    if (!S.queue[prevIdx] || typeof S.queue[prevIdx] !== "object") return; // 261220-MD1931A
    playTrack(S.queue[prevIdx], S.queue);
  }
  /* 이전곡·다음곡 창: 풀플레이어 맨 아래에 앞뒤 곡을 보여줘요 */
  /* 261221-MD0045A: 제목·가수가 덩어리(객체)·참값(불리언)·목록이면 "[object Object]"·"true" 글자가
     그대로 보였어요. 글자(또는 유한한 숫자)일 때만 보여 주고 나머지는 빈 값으로 둡니다. */
  function pnText(v){
    if (typeof v === "string") return v;
    if (typeof v === "number" && isFinite(v)) return String(v);
    return "";
  }
  function renderPrevNext(){
    var panel = $("pnPanel"); if (!panel) return;
    var pb = $("pnPrev"), nb = $("pnNext");
    if (!S.cur || !Array.isArray(S.queue) || S.queue.length < 2){ panel.style.display = "none"; return; } // 261220-MD1931A
    var _qi2 = (typeof S.qidx === "number" && isFinite(S.qidx)) ? Math.floor(S.qidx) : -1; // 261220-MD1931A
    var prev = _qi2 > 0 ? S.queue[_qi2 - 1] : null;
    var next = _qi2 < S.queue.length - 1 ? S.queue[_qi2 + 1] : null;
    if (prev && typeof prev !== "object") prev = null; if (next && typeof next !== "object") next = null; // 261220-MD1931A
    if (!prev && !next){ panel.style.display = "none"; return; }
    panel.style.display = "flex";
    if (pb){
      if (prev){
        pb.style.display = "";
        $("pnPrevTitle").textContent = cleanTitle(pnText(prev.title) || pnText(prev.name)) || pnText(prev.title) || pnText(prev.name) || ""; /* 261221-MD0045A */
        $("pnPrevArtist").textContent = pnText(prev.artist) || pnText(prev.channel) || "가수 미상"; /* 261221-MD0045A */
      } else pb.style.display = "none";
    }
    if (nb){
      if (next){
        nb.style.display = "";
        $("pnNextTitle").textContent = cleanTitle(pnText(next.title) || pnText(next.name)) || pnText(next.title) || pnText(next.name) || ""; /* 261221-MD0045A */
        $("pnNextArtist").textContent = pnText(next.artist) || pnText(next.channel) || "가수 미상"; /* 261221-MD0045A */
      } else nb.style.display = "none";
    }
  }

  function onEnded(e){
    if (e.target !== aud) return;
    if (S.cur) mwAutoSavePlayed(S.cur);
    if (S.sleep && S.sleep.mode === "end"){ clearSleep(); try { aud.pause(); } catch(err){} toast("지금 곡까지만 듣고 쉬어요"); return; } // 261220-MD1931A
    var atEnd = !Array.isArray(S.queue) || !S.queue.length || !(typeof S.qidx === "number" && isFinite(S.qidx)) || Math.floor(S.qidx) >= S.queue.length - 1; // 261220-MD1931A
    if (atEnd && S.cur && !S.shuffle){
      if (!autoplayOn() && S.repeat !== "one"){
        try { aud.pause(); } catch(err){}
        queueSimilar(S.cur);
        return;
      }
      if (S.autoSimilar){ autoSimilarNext(); return; }
    }
    if (!autoplayOn() && S.repeat !== "one"){ try { aud.pause(); } catch(err){} toast("자동 재생이 꺼져 있어요. 다음 곡은 직접 눌러 주세요"); return; }
    nextTrack();
  }
  function mwPreloadNextRange(pct){
    try {
      if (pct < 50 || S.videoMode || !S.cur || !S.queue || !S.queue.length) return;
      if (localStorage.getItem("mw_prefetch_on") === "0") return;
      if (S.repeat === "one" || S.shuffle) return;
      var lastIdx = S.queue.length - 1;
      if (S.repeat === "off" && S.qidx >= lastIdx) return;
      var nextIdx = (S.qidx + 1) % S.queue.length;
      var nt = S.queue[nextIdx];
      if (!nt || nt.id == null) return;
      var nid = String(nt.id);
      if (/^[hc]\d+$/i.test(nid) || nt.isYt || nid.indexOf("yt:") === 0) return;
      if (typeof offHas === "function" && offHas(nt.id)) return;
      var key = String(S.cur.id) + "->" + nid;
      if (S._preloadedRangeKey === key) return;
      S._preloadedRangeKey = key;
      var nextUrl = API + "/stream?id=" + encodeURIComponent(nid) + mwQS();
      fetch(nextUrl, { headers: { "Range": "bytes=0-1048575" }, credentials: "same-origin" }).catch(function(){});
    } catch(e){}
  }
  [audEl, audB].forEach(function(el){
    el.addEventListener("ended", onEnded);
    el.addEventListener("play", function(){ if (this === aud) syncUI(); });
    el.addEventListener("pause", function(){ if (this === aud) syncUI(); });
    el.addEventListener("error", function(){
      if (this !== aud || !S.cur) return;
      handlePlayFail(S.cur, "");
    });
    el.addEventListener("waiting", function(){ if (this === aud && S.cur && !aud.duration) showStatus("곡을 준비하고 있어요", "load"); });
    el.addEventListener("playing", function(){ if (this === aud || fadeTimer) showStatus(""); });
    el.addEventListener("loadedmetadata", function(){ if (this === aud){ showStatus(""); syncUI(); var hadResume = false; if (resumeSeekTo != null){ try { if (resumeSeekTo > 0 && aud.duration && resumeSeekTo < aud.duration){ aud.currentTime = resumeSeekTo; if (resumeSeekTo > 2) hadResume = true; } } catch(e){} resumeSeekTo = null; } if (!hadResume) introSkipMaybe(); prefetchLyr(hadResume); } });
    el.addEventListener("timeupdate", function(){
      if (this !== aud || S.videoMode) return;
      var dd = dispDur() || aud.duration || 0;
      if (!dd) return;
      var pct = (aud.currentTime / dd) * 100;
      pct = isFinite(pct) ? Math.max(0, Math.min(100, pct)) : 0;
      $("mProg").style.width = pct + "%";
      var _sk = $("fSeek"), _cur = _sk ? (+_sk.value || 0) : 0;
      if (_sk && document.activeElement !== _sk && !(pct < _cur && _cur - pct < 2)) _sk.value = pct;
      setSeekFill(_sk ? (+_sk.value || 0) : pct);
      $("fCur").textContent = fmt(aud.currentTime);
      $("fDur").textContent = fmt(dd);
      saveResume();
      lyrTick();
      if (dd - aud.currentTime <= 15) mwPreloadNextRange(100); /* 261223-MUSIC-015 끝나기 15초 전 미리 받기 */
      mwPreloadNextRange(pct);
    });
  });

  if ("mediaSession" in navigator){
    try {
      navigator.mediaSession.setActionHandler("play", function(){ if (S.videoMode && ytReady()){ ytPlay(); return; } aud.play(); });
      navigator.mediaSession.setActionHandler("pause", function(){ if (S.videoMode && ytReady()){ ytPause(); return; } aud.pause(); });
      navigator.mediaSession.setActionHandler("previoustrack", prevTrack);
      navigator.mediaSession.setActionHandler("nexttrack", nextTrack);
      navigator.mediaSession.setActionHandler("seekto", function(d){
        if (d && typeof d.seekTime === "number" && isFinite(d.seekTime)){ var _st = Math.max(0, d.seekTime); if (S.videoMode && ytReady()){ ytSeek(_st); return; } if (aud.duration && isFinite(aud.duration)) aud.currentTime = Math.min(aud.duration, _st); } // 261220-MD2329B 깨진 탐색 시간 차단
      });
      navigator.mediaSession.setActionHandler("seekforward", function(d){ var s=(d&&typeof d.seekOffset==="number"&&isFinite(d.seekOffset)&&d.seekOffset>0)?d.seekOffset:15; if (S.videoMode && ytReady()){ ytSeek(Math.min(ytDur()||0, ytTime()+s)); return; } if(aud.duration&&isFinite(aud.duration)) aud.currentTime=Math.min(aud.duration,aud.currentTime+s); /* 261220-MD2329B */ });
      navigator.mediaSession.setActionHandler("seekbackward", function(d){ var s=(d&&typeof d.seekOffset==="number"&&isFinite(d.seekOffset)&&d.seekOffset>0)?d.seekOffset:15; if (S.videoMode && ytReady()){ ytSeek(Math.max(0, ytTime()-s)); return; } aud.currentTime=Math.max(0,(isFinite(aud.currentTime)?aud.currentTime:0)-s); /* 261220-MD2329B */ });
      navigator.mediaSession.setActionHandler("stop", function(){ if (S.videoMode && ytReady()){ ytPause(); return; } aud.pause(); });
    } catch(e){}
  }


  /* ---------- 영상 모드: 유튜브뮤직처럼 뮤직비디오를 보면서 들어요 ---------- */
  /* 영상 자체가 소리라서 싱크는 저절로 맞아요. 앱을 닫거나 화면을 끄면 소리만 틀어요. */
  S.videoMode = false; S.yt = null; S._ytVid = ""; S._ytTick = null; S._audTrackId = null;
  function curVideoId(t){
    if (!t || typeof t !== "object") return "";
    var _cand = [t.videoId, t.video_id, t.youtube_id, t.youtubeId];
    var v = "";
    for (var _i = 0; _i < _cand.length; _i++){ if (typeof _cand[_i] === "string" && _cand[_i].trim()){ v = _cand[_i].trim(); break; } } /* 261221-MD0060A 영상 아이디는 글자일 때만 써요 */
    if (!v && typeof t.id === "string" && t.id.indexOf("yt:") === 0) v = t.id.slice(3);
    if (!v && typeof t.id === "string" && /^[a-zA-Z0-9_-]{11}$/.test(t.id)) v = t.id;
    return v || ""; /* 261221-MD0060A */
  }
  function ytReady(){ return !!(S.yt && S.yt.player && S.yt.player.getCurrentTime); }
  function ytIsPlaying(){
    if (!ytReady()) return false;
    try { return S.yt.player.getPlayerState() === 1; } catch(e){ return false; }
  }
  function ytTime(){ if (!ytReady()) return 0; try { var _v = S.yt.player.getCurrentTime(); return (typeof _v === "number" && isFinite(_v) && _v > 0) ? _v : 0; } catch(e){ return 0; } } // 261220-MD2329B
  function ytDur(){ if (!ytReady()) return 0; try { var _v = S.yt.player.getDuration(); return (typeof _v === "number" && isFinite(_v) && _v > 0) ? _v : 0; } catch(e){ return 0; } } // 261220-MD2329B
  function ytPlay(){ try { if (ytReady()) S.yt.player.playVideo(); } catch(e){} }
  function ytPause(){ try { if (ytReady()) S.yt.player.pauseVideo(); } catch(e){} }
  function ytSeek(s){ try { if (ytReady() && typeof s === "number" && isFinite(s)) S.yt.player.seekTo(Math.max(0, s), true); } catch(e){} } // 261220-MD2329B
  function ytToggle(){ if (ytIsPlaying()) ytPause(); else ytPlay(); syncUI(); }
  function curTime(){ if (S.videoMode && ytReady()) return ytTime(); return (typeof aud !== "undefined" && aud) ? (aud.currentTime || 0) : 0; }
  function hideVideoUI(){
    hideVidLoad();
    var fu = $("full"); if (fu){ fu.classList.remove("vid-on"); fu.classList.remove("vid-only"); }   /* 261212-272 */
    traySet(trayOpen);
    var w = $("vidWrap"); if (w) w.style.display = "none";
    var a = $("fArt"); if (a && !lyrOpen) a.style.display = "";
    var b = $("fVideoBtn"); if (b){ b.style.display = ""; b.textContent = "영상만 보기"; b.setAttribute("aria-pressed","false"); }
    if (!lyrOpen) markFullView("album");
  }
  /* 261212-272: 영상 모드 버튼 접기 — 접으면 재생·이전·다음만, 펴면 나머지 버튼이 나와요 */
  var trayOpen = false;
  try { trayOpen = (localStorage.getItem("mw_tray_open") === "1"); } catch(e){}
  /* 261213: 접기/펼치기 새로 만들기 — 버튼만 접고 펴요. 화면 정리 모드랑은 따로 움직여요. */
  function traySet(open){
    trayOpen = !!open;
    var fu = $("full");
    if (fu) fu.classList.toggle("tray-open", trayOpen);
    var b = $("fTray");
    if (b){
      b.textContent = trayOpen ? "▴ 접기" : "▾ 버튼 더 보기";
      b.setAttribute("aria-expanded", trayOpen ? "true" : "false");
    }
    try { localStorage.setItem("mw_tray_open", trayOpen ? "1" : ""); } catch(e){}
    /* 펴면 아래 버튼이 화면에 보이게 끌어올려요 (밑에 짤리지 않게) */
    if (trayOpen){
      var box = $("fTrayBox");
      if (box && fu){ try { setTimeout(function(){ box.scrollIntoView({ block: "nearest" }); }, 60); } catch(e){} }
    }
  }
  function showVideoUI(){
    var w = $("vidWrap"); if (w) w.style.display = "";
    var a = $("fArt"); if (a) a.style.display = "none";
    var b = $("fVideoBtn"); if (b) b.style.display = "";   /* 261213-1022: 영상만 보기 버튼은 숨기지 않아요. 다시 눌러 가사를 되돌릴 수 있어야 하고 버튼 차례도 그대로예요 */
    showVidLoad();
    var fu = $("full");
    if (fu){ fu.classList.add("vid-on"); if (typeof ctlCleanSet === "function") ctlCleanSet(false);
      /* 261216-62: PC(hover) 영상 모드에선 아래 탭 판을 접은 채로 시작 — 마우스를 영상에 올리면 떠오른다 */
      var _pcHover = false; try { _pcHover = !!(window.matchMedia && window.matchMedia("(min-width:900px) and (hover:hover)").matches); } catch(e){}
      traySet(_pcHover ? false : trayOpen); }   /* 261212-272 */
    markFullView("video");
  }
  function loadYTAPI(cb){
    if (window.YT && window.YT.Player){ cb(); return; }
    S._ytCbs = S._ytCbs || [];
    S._ytCbs.push(cb);
    if (S._ytLoading) return;
    S._ytLoading = true;
    window.onYouTubeIframeAPIReady = function(){
      S._ytLoading = false;
      var cbs = S._ytCbs || []; S._ytCbs = [];
      cbs.forEach(function(f){ try { f(); } catch(e){} });
    };
    try { /* 261221-MD0022D 붙이기가 동기 오류여도 불러오는 중으로 굳지 않고 실패 길로 가요 */
      var tag = document.createElement("script");
      tag.src = "https://www.youtube.com/iframe_api";
      tag.onerror = function(){ S._ytLoading = false; S._ytCbs = []; toast("영상을 불러오지 못했어요"); videoFail(); };
      document.head.appendChild(tag);
    } catch(e){ S._ytLoading = false; S._ytCbs = []; toast("영상을 불러오지 못했어요"); videoFail(); } /* 261221-MD0022D */
  }
  function videoFail(why){
    if (!S.videoMode) return;
    /* 261216-12: 유튜브가 임베드를 막은 영상(101·150)은 여기로 와요.
       예전엔 소리를 처음(0초)부터 다시 틀어서, 듣던 중에 영상을 눌렀다 실패하면 곡이 처음으로 돌아갔어요.
       이제는 보던 자리에서 이어서 틀어요. 이미 받아 둔 소리는 다시 받지 않아요. */
    var pos = Math.floor(Math.max(S._ytResumeAt || 0, ytTime() || 0));
    S.videoMode = false;
    hideVideoUI();
    stopVidWatchdog();
    stopVideoTick();
    try { if (ytReady()) S.yt.player.stopVideo(); } catch(e){}
    toast(why || "영상 모드가 안 돼요 · 소리로 들을게요");
    if (!S.cur){ syncUI(); return; }
    /* 이미 받아 둔 소리(방금 일시정지된 그 곡)가 있으면 서버에 다시 묻지 않고 바로 이어 틀어요.
       곡 id는 영상 id(yt:…)와 받은 소리 id(y:…)가 달라서 id로 견주지 않고, 실제로 재생 가능한지로 봐요. */
    if (pos > 0 && aud && aud.src && aud.readyState >= 2 && !aud.error){
      try { if (pos > 0 && (!aud.duration || pos < aud.duration)) aud.currentTime = pos; } catch(e){}
      try { var p = aud.play(); if (p && p.catch) p.catch(function(){}); } catch(e){}
      syncUI();
      return;
    }
    resumeSeekTo = pos > 0 ? pos : 0;
    playTrack(S.cur);
  }
  function videoLoadTrack(t, startSec){
    S._ytStartAt = (typeof startSec === "number" && isFinite(startSec) && startSec > 0) ? Math.floor(startSec) : 0; /* 261221-MD0038B 시작 위치는 0 이상 유한한 초예요 261221-MD0038B */
    S._ytResumeAt = S._ytStartAt;   /* 261216-12: 영상이 안 될 때 소리를 되돌릴 자리 */
    var vid = curVideoId(t);
    if (!vid){ S.videoMode = false; hideVideoUI(); return false; }
    if (ytReady() && S._ytVid === vid){
      try { S.yt.player.seekTo(S._ytStartAt, true) /* 261221-MD0038B */; S.yt.player.playVideo(); } catch(e){}
      startVideoTick(); syncUI(); return true;
    }
    showVideoUI();
    if (ytReady()){
      try { S.yt.player.loadVideoById({ videoId: vid, startSeconds: S._ytStartAt /* 261221-MD0038B */ }); S._ytVid = vid; } catch(e){ videoFail(); return false; }
      try { S.yt.player.setPlaybackRate(S.rate || 1); } catch(e){}
      startVideoTick(); syncUI(); return true;
    }
    loadYTAPI(function(){
      if (!S.videoMode) return;
      try {
        S.yt = { player: new YT.Player("ytBox", {
          videoId: vid,
          playerVars: { autoplay: 1, start: Math.floor(startSec || 0), controls: 1, rel: 0, playsinline: 1, fs: 1, enablejsapi: 1, origin: location.origin },
          events: { onReady: onYTReady, onStateChange: onYTState, onError: onYTError }
        })};
        S._ytVid = vid;
      } catch(e){ videoFail(); }
    });
    return true;
  }
  /* 261215-176: YT.Player 가 만든 iframe 에 iOS 인라인·자동재생 허용 속성을 직접 넣어요.
     allow 가 비면 폰(iOS 사파리)에서 영상이 검게만 남고 재생이 안 돼요. */
  function ytIframeAttrs(e){
    try {
      var fr = (e && e.target && e.target.getIframe) ? e.target.getIframe() : null;
      if (!fr) return;
      fr.setAttribute("allow", "autoplay; encrypted-media; picture-in-picture; fullscreen");
      fr.setAttribute("playsinline", "1");
      fr.setAttribute("webkit-playsinline", "1");
      fr.setAttribute("allowfullscreen", "");
    } catch(err){}
  }
  function onYTReady(e){
    stopVidWatchdog(); hideVidLoad(); S._vidRetry = 0;
    ytIframeAttrs(e);
    try {
      var _st = (typeof S._ytStartAt === "number" && S._ytStartAt > 0) ? S._ytStartAt : 0;
      S._ytStartAt = 0;
      if (_st > 0){ try { e.target.seekTo(_st, true); } catch(err2){} }
    } catch(err){}
    try { e.target.setPlaybackRate(S.rate || 1); } catch(err){}
    /* 261213 영상 모드 음소거: 새로 만든 영상도 지금 소리 상태(음소거·볼륨)로 시작해요. */
    try { if (S.vol === 0){ e.target.mute(); } else { e.target.unMute(); e.target.setVolume(Math.round(S.vol * 100)); } } catch(err){}
    try { e.target.playVideo(); } catch(err){}
    startVideoTick(); syncUI();
  }
  function onYTState(e){
    if (!S.videoMode) return;
    try {
      var st = e.data;
      if (st === 1){ stopVidWatchdog(); hideVidLoad();
        var _want = S._ytResumeAt || 0;
        if (_want > 3 && ytTime() < _want - 3){ try { S.yt.player.seekTo(_want, true); } catch(err2){} }
        else if (_want > 0) S._ytResumeAt = 0;
        startVideoTick(); syncUI(); }
      else if (st === 2){ stopVideoTick(); syncUI(); }
      else if (st === 0){ videoEnded(); }
    } catch(err){}
  }
  function onYTError(e){
    if (!S.videoMode) return;
    /* 261215-176: 왜 영상이 안 되는지 사용자에게 보이게 해요. */
    var code = (e && e.data) || 0;
    var why = "영상을 불러오지 못했어요 · 소리로 들을게요";
    if (code === 100) why = "이 곡은 영상이 없어요 · 소리로 들을게요";
    else if (code === 101 || code === 150) why = "이 영상은 유튜브가 앱 재생을 막았어요 · 대체 영상을 찾아볼게요";
    else if (code === 2) why = "영상 주소가 맞지 않아요 · 소리로 들을게요";
    else if (code === 5) why = "영상 재생기가 막혔어요 · 소리로 들을게요";
    /* 261216-63: 없는 영상(100)·잘못된 주소(2)만 깨진 영상으로 기록해 목록에서 7일 동안 빼요.
       재생 금지(101·150)는 사이트 문제일 수 있어 기록하지 않아요. */
    try { if (code === 100 || code === 2 || code === 101 || code === 150){ mwBrokenMark(curVideoId(S.cur)); } } catch(err0){}
    if ((code === 100 || code === 2 || code === 101 || code === 150) && S.cur && !(aud && aud.src && aud.readyState >= 2 && !aud.error) && typeof tryAltTrack === "function"){
      stopVidWatchdog();
      stopVideoTick();
      tryAltTrack(S.cur, "yt-vid-" + code);
      return;
    }
    videoFail(why);
  }
  function videoEnded(){
    if (S.sleep && S.sleep.mode === "end"){ clearSleep(); try { ytPause(); } catch(err){} toast("지금 곡까지만 듣고 쉬어요"); return; }
    var atEnd = !S.queue.length || S.qidx >= S.queue.length - 1;
    if (atEnd && S.cur && !S.shuffle){
      if (!autoplayOn() && S.repeat !== "one"){
        try { ytPause(); } catch(err){}
        queueSimilar(S.cur);
        return;
      }
      if (S.autoSimilar){ autoSimilarNext(); return; }
    }
    if (!autoplayOn() && S.repeat !== "one"){ try { ytPause(); } catch(err){} toast("자동 재생이 꺼져 있어요. 다음 곡은 직접 눌러 주세요"); return; }
    nextTrack();
  }
  function startVideoTick(){
    stopVideoTick();
    S._ytTick = setInterval(function(){
      if (!S.videoMode || !ytReady()){ stopVideoTick(); return; }
      var dd = ytDur() || dispDur() || 0;
      var ct = ytTime();
      if (dd > 0){
        var pct = (ct / dd) * 100;
        try { $("mProg").style.width = pct + "%"; } catch(e){}
        try { var _sk2 = $("fSeek"), _cur2 = _sk2 ? (+_sk2.value || 0) : 0; if (_sk2 && document.activeElement !== _sk2 && !(pct < _cur2 && _cur2 - pct < 2)) _sk2.value = pct; setSeekFill(_sk2 ? (+_sk2.value || 0) : pct); } catch(e){}
        try { $("fCur").textContent = fmt(ct); $("fDur").textContent = fmt(dd); } catch(e){}
      }
      try { saveResume(); } catch(e){}
      try { lyrTick(); } catch(e){}
    }, 500);
  }
  function stopVideoTick(){ if (S._ytTick){ clearInterval(S._ytTick); S._ytTick = null; } }
  /* 261212-137: 영상이 안 뜨면 검은 화면에 갇히지 않게 감시하고, 소리로 되돌려요. */
  function startVidWatchdog(startPos){
    stopVidWatchdog();
    S._vidWatch = setTimeout(function(){
      S._vidWatch = null;
      if (!S.videoMode) return;
      try { if (ytIsPlaying()) { hideVidLoad(); return; } } catch(e){}
      try { if (ytReady() && ytTime() > 0.5) { hideVidLoad(); return; } } catch(e){}
      /* kr2 video soft: 자동재생이 막혀도 영상 화면은 그대로 두고 한 번 더 시도한다.
         예전엔 12초에 스스로 꺼져서 '영상 연동이 안 된다'로 보였다. */
      try {
        if (ytReady()){
          try { S.yt.player.mute(); } catch(e){}
          try { S.yt.player.playVideo(); } catch(e){}
          S._vidRetry = (S._vidRetry || 0) + 1;
          if (S._vidRetry <= 2){ startVidWatchdog(startPos); return; }
        }
      } catch(e){}
      hideVidLoad();
      toast("영상 재생을 눌러 주세요 · 화면은 그대로 둘게요");
    }, 25000);
  }
  function stopVidWatchdog(){ if (S._vidWatch){ clearTimeout(S._vidWatch); S._vidWatch = null; } }
  function showVidLoad(){ var el = $("vidLoad"); if (el) el.style.display = "flex"; }
  function hideVidLoad(){ var el = $("vidLoad"); if (el) el.style.display = "none"; }
  /* 261212-137+261213-1028: 가사 요청이 끝나지 않으면 '가져오는 중'에서 멈추지 않게 20초 상한을 둬요.
     서버가 여러 곳을 차례로 확인할 때 10초를 넘기는 곡이 있어, 먼저 끊어 버리면 가사가 와도 못 보여요. */
/* @@MW-SLICE-END@@ */
/* 261220-MD1931A */
