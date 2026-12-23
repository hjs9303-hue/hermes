/* ===== MuseWave · 02-lyrics.js — 가사 화면·첫소리 자동싱크·전주 건너뛰기·AP080 가사묶음 =====
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 5783-5915행: // ---------- 가사: 앨범 사진을 누르면 큰 가사 화면이 나와요 ----------  --- */
  function lyrFetchTimeout(url, ms){
    /* 261220-MD2158C: 헤더만 오고 본문이 멈추면 예전엔 타이머를 먼저 꺼서
       '가사를 가져오는 중…' 이 영원히 굳었어요. 본문(json)까지 받은 뒤에 타이머를 꺼요. */
    var ac = (typeof AbortController !== "undefined") ? new AbortController() : null;
    var to = setTimeout(function(){ try { if (ac) ac.abort(); } catch(e){} }, ms || 20000);
    var opt = ac ? { signal: ac.signal } : undefined;
    var _lp=null; /* 261221-MD0025A 동기 오류여도 실패 안내 길로 가고 타이머를 꺼요 */
    try{ _lp=fetch(url, opt); }catch(e){ _lp=Promise.reject(e); }
    return Promise.resolve(_lp).then(function(r){ return r.json(); }) /* 261221-MD0025A */
      .then(function(j){ clearTimeout(to); return j; },
            function(e){ clearTimeout(to); throw e; });
  }
  function enableVideoMode(){
    if (!S.cur){ toast("먼저 곡을 틀어 주세요"); return; }
    var vid = curVideoId(S.cur);
    if (!vid){ toast("영상 모드가 안 돼요 · 이 곡은 영상이 없어요"); return; }
    S.videoMode = true;
    var pos = 0;
    try {
      var _el = aud;
      try { if (fadeTimer && _fadeFrom) _el = otherAud(); } catch(e2){}
      if (_el && (_el.currentTime || 0) > 0) pos = _el.currentTime;
    } catch(e){}
    /* 소리를 멈추면 영상 위치가 처음부터 시작하고 백그라운드 재생도 끊겨요.
       음소거로 계속 틀어 두면 위치가 그대로 이어지고, 화면을 내려도 소리만 바로 나와요. */
    S._vidAudWasPlaying = !!(aud && !aud.paused);
    try { if (aud) aud.volume = 0; } catch(e){}
    try { if (typeof audB !== "undefined" && audB && audB !== aud) audB.pause(); } catch(e){}
    try { abortFade(); } catch(e){}
    showVideoUI();
    startVidWatchdog(pos);
    if (!S._vidHintShown){ S._vidHintShown = true; toast("영상 모드예요 · 이퀄라이저 안 돼요 · 앱 닫으면 소리만 틀어요"); }
    videoLoadTrack(S.cur, pos);
    try { mwWarmTrack(S.cur); } catch(e){}
    syncUI();
  }
  function disableVideoMode(toAudio){
    stopVideoTick();
    stopVidWatchdog();
    hideVidLoad();
    var t = -1;
    try { if (ytReady()) t = S.yt.player.getCurrentTime(); } catch(e){}
    try { if (ytReady()) S.yt.player.stopVideo(); } catch(e){}
    S.videoMode = false;
    hideVideoUI();
    if (!toAudio || !S.cur){ syncUI(); return; }
    try { if (aud) aud.volume = S.vol; } catch(e){}
    if (aud.src && (S._audTrackId === S.cur.id || S._vidAudWasPlaying)){
      try { if (t >= 0 && aud.duration && t < aud.duration && Math.abs(aud.currentTime - t) > 2) aud.currentTime = t; } catch(e){}
      if (S._vidAudWasPlaying || aud.paused){
        try { var p = aud.play(); if (p && p.catch) p.catch(function(){}); } catch(e){}
      }
      S._vidAudWasPlaying = false;
      syncUI(); return;
    }
    S._vidAudWasPlaying = false;
    resumeSeekTo = (t > 0 ? t : 0);
    playTrack(S.cur);
  }
  function toggleVideoMode(){ if (S.videoMode) disableVideoMode(true); else enableVideoMode(); }
  function vidOnlyOn(){ var fu = $("full"); return !!(fu && fu.classList.contains("vid-only")); }
  function vidOnlySet(on){
    var fu = $("full"); if (fu) fu.classList.toggle("vid-only", !!on);
    var b = $("fVideoBtn"); if (b) b.setAttribute("aria-pressed", on ? "true" : "false");
  }
  function markFullView(v){
    var m = {album:"fAlbumBtn", lyrics:"fLyricsBtn", video:"fVideoBtn"};
    Object.keys(m).forEach(function(k){ var b = $(m[k]); if (b) b.classList.toggle("on", k === v); });
  }
  function setFullView(v){
    /* kr2 view guard: 곡이 없으면 버튼이 조용히 아무것도 안 하던 문제 — 안내를 띄운다 */
    if (!S.cur && v !== "album"){
      try{ toast("먼저 곡을 골라 주세요"); }catch(e){}
      return;
    }
    if (v === "album"){
      vidOnlySet(false);
      if (S.videoMode) disableVideoMode(true);
      if (lyrOpen) closeLyrics();
      var a = $("fArt"); if (a) a.style.display = "";
      var w = $("vidWrap"); if (w) w.style.display = "none";
      markFullView("album");
    } else if (v === "lyrics"){
      vidOnlySet(false);
      if (S.videoMode){ if (!lyrOpen) openLyrics(true); markFullView("video"); }
      else { if (!lyrOpen) openLyrics(); markFullView(lyrOpen ? "lyrics" : "album"); }
    } else if (v === "video"){
      /* 261213-1022 영상만 보기: 누르면 가사창이 사라지고 영상이 가운데 크게,
         다시 누르면 가사창이 돌아와요. 재생은 끊기지 않아요. */
      if (S.videoMode && vidOnlyOn()){
        vidOnlySet(false);
        if (lyrOn && !lyrOpen) openLyrics(true);
        markFullView("video");
        return;
      }
      if (!S.videoMode) enableVideoMode();
      if (S.videoMode){
        if (lyrOpen) closeLyrics();
        vidOnlySet(true);
      }
      markFullView(S.videoMode ? "video" : "album");
    }
  }
  function pipVideo(){
    /* 유튜브 영상은 다른 사이트(iframe)라서 페이지에서 직접 작은 화면으로 못 띄워요.
       안드로이드 크롬은 영상이 틀어지고 있을 때 홈 버튼을 누르면 자동으로 작은 화면이 돼요. */
    if (!S.videoMode){ toast("먼저 영상만 보기를 눌러 주세요"); return; }
    ytPlay();
    toast("홈 버튼을 누르면 작은 화면으로 계속 볼 수 있어요");
  }
  function fullVideo(){
    var w = $("vidWrap"); if (!w) return;
    try {
      if (document.fullscreenElement){
        document.exitFullscreen();
        try { if (screen.orientation && screen.orientation.unlock) screen.orientation.unlock(); } catch(e){}
      }
      else if (w.requestFullscreen){
        var p = w.requestFullscreen();
        var lockLand = function(){ try { if (screen.orientation && screen.orientation.lock){ var r = screen.orientation.lock("landscape"); if (r && r.catch) r.catch(function(){}); } } catch(e){} };
        if (p && p.then) p.then(lockLand, function(){});
        else lockLand();
      }
      else if (w.webkitRequestFullscreen){ w.webkitRequestFullscreen(); }
    } catch(e){}
  }
  document.addEventListener("fullscreenchange", function(){
    if (!document.fullscreenElement){ try { if (screen.orientation && screen.orientation.unlock) screen.orientation.unlock(); } catch(e){} }
  });
  $("fVideoBtn").onclick = function(){ setFullView("video"); };
  $("vidOff").onclick = function(){ disableVideoMode(true); };
  $("vidFull").onclick = function(){ fullVideo(); };
  $("vidPip").onclick = function(){ pipVideo(); };
  $("vidMore").onclick = function(e){ if (e) e.stopPropagation(); var m = $("vidMenu"); if (!m) return; m.style.display = (m.style.display === "none") ? "flex" : "none"; };
  ["vidOff","vidFull","vidPip"].forEach(function(id){ var b = $(id); if (b) b.addEventListener("click", function(){ var m = $("vidMenu"); if (m) m.style.display = "none"; }); });
  document.addEventListener("click", function(e){ var m = $("vidMenu"); if (!m || m.style.display === "none") return; var t = e.target; if (t && t.closest && (t.closest("#vidMenu") || t.closest("#vidMore"))) return; m.style.display = "none"; });
  /* 영상 모드: 앱을 닫거나 화면을 끄면 영상을 끄고 소리만 틀어요 (유튜브뮤직이랑 똑같이요) */
  document.addEventListener("visibilitychange", function(){
    if (document.hidden && S.videoMode && S.cur){ disableVideoMode(true); toast("영상을 끄고 소리만 틀어요"); }
  });

  /* ---------- 261220-1093B: 화면 복귀 가사 재정렬 + 비차단 네트워크 복구 배너 ---------- */
  var mwNetBanner = null;
  function mwNetBannerShow(){
    try {
      if (mwNetBanner && mwNetBanner.parentNode) return;
      var b = document.createElement("div");
      b.id = "mw-net-retry-banner";
      b.setAttribute("role", "status");
      b.style.cssText = "position:fixed;left:0;right:0;top:0;z-index:99999;background:#ffd400;color:#111;" +
        "padding:calc(7px + env(safe-area-inset-top, 0px)) 12px 7px;font-size:13px;font-weight:700;" +
        "text-align:center;pointer-events:none;box-shadow:0 1px 4px rgba(0,0,0,.25);";
      b.textContent = "네트워크가 끊겼어요 · 다시 연결되면 이어서 재생할게요";
      (document.body || document.documentElement).appendChild(b);
      mwNetBanner = b;
    } catch(e){}
  }
  function mwNetBannerHide(){
    try { if (mwNetBanner && mwNetBanner.parentNode) mwNetBanner.parentNode.removeChild(mwNetBanner); } catch(e){}
    mwNetBanner = null;
  }
  function mwLyrResyncNow(){
    try {
      if (!lyrOpen || !lyrSynced || !lyrSynced.length) return;
      lyrTick(true);
    } catch(e){}
  }
  document.addEventListener("visibilitychange", function(){
    if (document.hidden) return;
    mwLyrResyncNow();
    try { if (navigator && navigator.onLine === false) mwNetBannerShow(); else mwNetBannerHide(); } catch(e){}
  });
  window.addEventListener("offline", mwNetBannerShow);
  window.addEventListener("online", mwNetBannerHide);
  try { if (navigator && navigator.onLine === false) mwNetBannerShow(); } catch(e){}

  /* ---------- 가사: 앨범 사진을 누르면 큰 가사 화면이 나와요 ---------- */
  /* 261213-1040: 한 번 받은 가사는 휴대전화에 저장해 두고 다시 안 받아요(최근 40곡·30일).
     같은 곡을 두 번 동시에 받지 않고, 다음 곡 가사는 지금 곡을 트는 동안 미리 받아 둬요. */
  var lyrCache = (function(){
    try {
      var raw = JSON.parse(localStorage.getItem("mw_lyr_cache_v1") || "{}");
      if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
      var now = Date.now(), out = {};
      Object.keys(raw).forEach(function(k){
        var v = raw[k];
        if (v && typeof v === "object" && typeof v.lyrics === "string" && v.lyrics && (typeof v.ts !== "number" || !isFinite(v.ts) || v.ts <= 0 || (v.ts <= now && now - v.ts < 30 * 24 * 3600 * 1000))) /* 261220-MD2346B 글자 아닌 가사·미래 시각 저장값은 버려요 */
/* @@MW-SLICE-END@@ */
/* --- 원문 5916-5995행: // ---------- 가사: 정리·그리기 ----------  --- */
          out[k] = { lyrics: v.lyrics, synced: Array.isArray(v.synced) ? v.synced : null, ts: (typeof v.ts === "number" && isFinite(v.ts) && v.ts > 0 && v.ts <= now) ? v.ts : now }; /* 261220-MD2346B */
      });
      return out;
    } catch(e){ return {}; }
  })();
  function lyrCacheSave(){
    try {
      var keys = Object.keys(lyrCache).filter(function(k){ return lyrCache[k] && lyrCache[k].lyrics; });
      keys.sort(function(a, b){ return (lyrCache[b].ts || 0) - (lyrCache[a].ts || 0); });
      var pack = function(n){ var o = {}; keys.slice(0, n).forEach(function(k){ o[k] = lyrCache[k]; }); return o; };
      try { localStorage.setItem("mw_lyr_cache_v1", JSON.stringify(pack(40))); }
      catch(e2){ localStorage.setItem("mw_lyr_cache_v1", JSON.stringify(pack(15))); }
    } catch(e){}
  }
  function lyrCachePut(k, v){
    if (!k || !v) return v;
    /* 261221-1305: 저장에도 글자 아닌 가사·싱크는 들이지 않아요(다음에 [object Object] 로 되살아나요) */
    if (v.lyrics != null && typeof v.lyrics !== "string") v.lyrics = lyrNormLineTxt(v.lyrics);
    if (v.synced != null && !Array.isArray(v.synced)) v.synced = null;
    var old = lyrCache[k];
    if (old && old.lyrics && !v.lyrics) return old;
    if (v.lyrics && !v.ts) v.ts = Date.now();
    lyrCache[k] = v;
    if (v.lyrics) lyrCacheSave();
    return v;
  }
  var lyrInflight = {};
  function lyrRequest(t, dur){
    var k = lyrKey(t);
    if (lyrCache[k] && lyrCache[k].lyrics)
      return Promise.resolve({ ok: true, lyrics: lyrCache[k].lyrics, synced: lyrCache[k].synced, cached: true });
    if (lyrInflight[k]) return lyrInflight[k];
    var artist = "", title = "";
    try { artist = decodeEntities(t.artist || ""); } catch(e){ artist = t.artist || ""; }
    try { title = cleanTitle(t.title || t.name || ""); } catch(e){ title = t.title || ""; }
    /* 261219-GATE1: 가사도 곡과 같은 입구를 거쳐요 */
    try { if (typeof mwGate === "function"){ var _g = mwGate(t); if (_g.title) title = _g.title; if (_g.artist) artist = _g.artist; } } catch(e){}
    /* 261217-SG06: 영상 트랙은 화면에 보이는 곡·가수로 가사를 찾는다 (채널명 KBS Kpop 을 가수로 보내면 못 찾음) */
    try {
      if ((t.isYt || t.raw_title) && typeof videoDisplay === "function"){
        var _vd = videoDisplay(t);
        if (_vd && _vd.song) title = _vd.song;
        if (_vd && _vd.artistKo && _vd.artistKo !== "가수 미상") artist = _vd.artistKo;
        else if (artist && artist === String(t.channel || "").trim()) artist = "";
      }
    } catch(e){}
    var d = Math.round(dur || t.duration || 0) || 0;
    var p = lyrFetchTimeout(API + "/lyrics?artist=" + encodeURIComponent(artist) + "&title=" + encodeURIComponent(title) + (d ? "&duration=" + d : ""))
      .then(function(res){
        delete lyrInflight[k];
        if (res && res.ok && res.lyrics) lyrCachePut(k, { lyrics: res.lyrics, synced: res.synced || null });
        else if (res && res.error === "hangul_not_found") lyrCachePut(k, { lyrics: "", synced: null, hangulMiss: true });
        else lyrCachePut(k, { lyrics: "", synced: null });
        return res;
      }, function(err){ delete lyrInflight[k]; throw err; });
    lyrInflight[k] = p;
    return p;
  }
  function lyrPrefetchNext(){
    try {
      if (!lyrOn || !S.queue || S.queue.length < 2 || S.shuffle) return;
      if (localStorage.getItem("mw_prefetch_on") === "0") return;
      var i = (typeof S.qidx === "number" ? S.qidx : 0) + 1;
      if (i >= S.queue.length){ if (S.repeat === "off") return; i = 0; }
      var t = S.queue[i];
      if (!t || (S.cur && lyrKey(t) === lyrKey(S.cur))) return;
      if (lyrCache[lyrKey(t)]) return;
      lyrRequest(t, t.duration).catch(function(){});
    } catch(e){}
  }
  var lyrOpen = false;
  var lyrSynced = null;
  var lyrCurIdx = -1;
  var lyrUserScrollAt = 0;
  var lyrFocus = false;   /* 261212-54: 가사만 보기 모드 */
  var lyrProgScrollAt = 0;
  var lyrClassAt = 0;
  function lyrKey(t){ return String((t && t.id) || "") + "|" + String((t && t.title) || ""); }
  var lyrFollowPending = false;
  /* AP059: 가사 판 위에 지금 곡의 작은 앨범 사진과 제목을 둡니다. 사진을 누르면 앨범아트로 돌아가요. */
  /* kr2 lyr tint: 가사 판 배경을 지금 곡 커버 색에 맞춘다 */
  function lyrTint(){
    var L = $("fLyr"); if (!L) return;
    var h = 0;
    /* 261217-9926: 커버에서 뽑은 대표 색조가 있으면 그걸 쓰고, 없으면 곡·가수 기반 색조 */
    try { h = (typeof lyrCoverHue === "number") ? lyrCoverHue : (hueOf(S.cur || {}) || 0); } catch(e){ return; }
    /* muse2: 색조만 변수로 넘기고 바탕은 화면 규칙이 불투명하게 그려요 (가독성) */
    L.style.setProperty("--lyr-h", h);
    L.style.background = "";
  }
  function lyrTopPaint(){
    lyrTint();
    var blind = !!(S.exBlind && S.exBlind.active && !S.exBlind.revealed);
    var a = $("fLyrArt");
    if (a){
      var th = (S.cur && !blind) ? thumbFor(S.cur) : "";
      a.innerHTML = th ? '<img src="' + esc(thumbSm(S.cur)) + '" alt="">' : IC.note;
    }
    var tt = $("fLyrTitle"), ss = $("fLyrSub");
    if (tt) tt.textContent = blind ? "블라인드 듣기" : (S.cur ? (cleanTitle(S.cur.title || S.cur.name || "") || S.cur.title || S.cur.name || "-") : "-");
    if (ss) ss.textContent = blind ? "제목을 숨겼어요" : (S.cur ? (S.cur.artist || "가수 미상") : "-");
  }
  /* AP059: 가사 판이 열린 채 곡이 바뀌면 닫지 않고 새 곡 가사를 이어서 불러와요. */
  function lyrFollowTrack(){
/* @@MW-SLICE-END@@ */
/* --- 원문 6033-6064행: // ---------- 가사: 재생 위치 따라가기 ----------  --- */
    t = t.replace(/[\u266a\u266b\u266c\u2669]+/g, " ");
    t = t.replace(/\s+/g, " ").trim();
    return t;
  }
  function lyrChunk(txt, t, out, maxLen){
    /* 긴 줄은 말이 끊기는 자리에서 나눠요 */
    txt = String(txt || "").trim();
    while (txt.length > maxLen){
      var cut = txt.lastIndexOf(" ", maxLen + 2);
      if (cut <= maxLen * 0.4) cut = txt.indexOf(" ", maxLen);
      if (cut <= 0) break;
      var head = txt.slice(0, cut).trim();
      if (head) out.push([t, head]);
      txt = txt.slice(cut).trim();
    }
    if (txt) out.push([t, txt]);
    return out;
  }
  function lyrDeRoll(lines){
    if (!lines || !lines.length) return lines;
    var pairs = 0, over = 0, i, a, b, k, m, j;
    for (i = 1; i < lines.length; i++){
      a = String(lines[i-1][1] || ""); b = String(lines[i][1] || "");
      if (!a || !b) continue;
      pairs++;
      if (b.indexOf(a) === 0 || (b.length < a.length && a.slice(a.length - b.length) === b)){ over++; continue; }
      k = 0; m = Math.min(a.length, b.length);
      for (j = m; j >= 4; j--){ if (a.slice(a.length - j) === b.slice(0, j)){ k = j; break; } }
      if (k >= 4) over++;
    }
    /* 겹친 줄이 거의 없으면 진짜 가사예요 — 손대지 않아요 */
    if (!pairs || over / pairs < 0.3) return lines;
/* @@MW-SLICE-END@@ */
/* --- 원문 6065-6150행: // ---------- 가사: 첫 소리 자동 싱크 ----------  --- */
    var out = [], cur = null, lastT = null, MAXL = 32;
    for (i = 0; i < lines.length; i++){
      var t = Number(lines[i][0]), tx = String(lines[i][1] || "");
      if (!isFinite(t) || !tx) continue;
      var gap = (lastT === null) ? 999 : (t - lastT);
      lastT = t;
      if (!cur){ cur = [t, tx]; continue; }
      var delta = null;
      if (tx === cur[1]){ continue; }
      if (tx.indexOf(cur[1]) === 0){ delta = tx.slice(cur[1].length); }
      else if (cur[1].slice(cur[1].length - tx.length) === tx){ continue; }
      else {
        k = 0; m = Math.min(cur[1].length, tx.length);
        for (j = m; j >= 2; j--){ if (cur[1].slice(cur[1].length - j) === tx.slice(0, j)){ k = j; break; } }
        if (k >= 2) delta = tx.slice(k);
      }
      if (delta === null || (gap > 6 && tx.indexOf(cur[1]) !== 0)){
        lyrChunk(cur[1], cur[0], out, MAXL); cur = [t, tx]; continue;
      }
      cur[1] = cur[1] + delta;
      while (cur[1].length > MAXL){
        k = cur[1].lastIndexOf(" ", MAXL + 2);
        if (k <= MAXL * 0.4) k = cur[1].indexOf(" ", MAXL);
        if (k <= 0) break;
        var head = cur[1].slice(0, k).trim();
        if (head) out.push([cur[0], head]);
        cur[1] = cur[1].slice(k).trim();
        cur[0] = t;
      }
    }
    if (cur) lyrChunk(cur[1], cur[0], out, MAXL);
    return out;
  }
  /* 261221-1305: 가사 본문·싱크 줄이 글자/목록 모양이 아니면 [object Object] 로 보이거나
     그리다가 멈췄어요. 그리기 전에 모양을 한 번 다듬어요.
     - 본문: 글자만 인정. 목록이면 줄 단위로 이어 붙이고, 그 밖의 모양은 버려요.
     - 싱크 줄: [초, 글자] 짜리만 남겨요. {t, text} 꼴은 받아 주고, 초가 숫자가 아니거나
       글자가 비면 그 줄만 건너뛰어요(전체를 버리지 않아요). */
  function lyrAsText(v){
    if (typeof v === "string") return v;
    if (typeof v === "number" || typeof v === "boolean") return String(v);
    if (v && typeof v === "object" && typeof v.text === "string") return v.text;
    if (v && typeof v === "object" && typeof v.lyrics === "string") return v.lyrics;
    return "";
  }
  function lyrNormLineTxt(s){
    var t = lyrAsText(s);
    if (!t) return "";
    if (t.indexOf("[object Object]") >= 0) return "";
    return t;
  }
  function lyrNormalizeData(data){
    var out = { lyrics: "", synced: null };
    if (!data || typeof data !== "object") return out;
    try {
      if (Array.isArray(data.lyrics)){
        out.lyrics = data.lyrics.map(lyrNormLineTxt).filter(function(s){ return s; }).join("\n");
      } else {
        out.lyrics = lyrNormLineTxt(data.lyrics);
      }
    } catch(e){ out.lyrics = ""; }
    try {
      var syn = data.synced;
      if (Array.isArray(syn) && syn.length){
        var keep = [];
        for (var i = 0; i < syn.length; i++){
          var ln = syn[i], t = NaN, tx = "";
          var _raw = null;
          if (Array.isArray(ln)){
            _raw = ln[0]; tx = lyrNormLineTxt(ln[1]);
          } else if (ln && typeof ln === "object"){
            _raw = (ln.t != null) ? ln.t : ((ln.time != null) ? ln.time : ((ln.start != null) ? ln.start : ln[0]));
            var _x = (ln.text != null) ? ln.text : ((ln.line != null) ? ln.line : ln[1]);
            tx = lyrNormLineTxt(_x);
          }
          /* 261221-1305: Number(null) 은 0 이라 빈 초가 0초로 통과해요 — 빈 값은 먼저 걸러요 */
          if (_raw === null || _raw === undefined || _raw === "" || typeof _raw === "boolean") continue;
          t = Number(_raw);
          if (!isFinite(t) || t < 0 || !tx) continue;
          keep.push([t, tx]);
        }
        if (keep.length) out.synced = keep;
      }
    } catch(e){ out.synced = null; }
    if (data.hangulMiss) out.hangulMiss = true;
    return out;
  }
  function renderLyr(data){
    var body = $("fLyrBody"); if (!body) return;
    data = lyrNormalizeData(data);   /* 261221-1305 */
    body.innerHTML = "";
    lyrSynced = null; lyrCurIdx = -1;
    if (!data || !data.lyrics){ if (data && data.hangulMiss){ body.innerHTML = '<div class="lyr-empty">한글 가사를 못 찾았어요<br>이 곡은 한글 가사를 찾을 수 없어요<br><button class="lyr-report-btn" type="button">가사가 이상해요</button></div>'; } else { body.innerHTML = '<div class="lyr-empty">가사가 없어요<br>이 곡은 가사를 찾을 수 없어요<br><button class="lyr-report-btn" type="button">가사가 이상해요</button></div>'; } lyrSetHint(false); return; }
    var syn = (data.synced && data.synced.length) ? data.synced : null;
    if (syn){
      syn = lyrDeRoll(syn.map(function(ln){ return [ln[0], lyrCleanText(ln[1])]; })
                          .filter(function(ln){ return ln[1]; }));
      if (!syn.length) syn = null;
    }
    if (syn){
      lyrSynced = syn;
      try {
        var _lk = S.cur ? lyrKey(S.cur) : "";
        var _lf = (syn[0] && typeof syn[0][0] === "number") ? syn[0][0] : null;
        if (_lk && _lf !== null) {
          var _fm = {};
          try { _fm = JSON.parse(localStorage.getItem("mw_lyr_first_v1") || "{}") || {}; if (!_fm || typeof _fm !== "object" || Array.isArray(_fm)) _fm = {}; } catch(e){ _fm = {}; } /* 261220-MD2366A 깨진 저장 모양이어도 첫줄 시각을 다시 기억해요 */
          var _of = _fm[_lk];
          if (typeof _of === "number" && isFinite(_of) && Math.abs(_of - _lf) > 0.5) { /* 261220-MD2366A */
            try { delete lyrOffMap[_lk]; localStorage.setItem("mw_lyr_off_v1", JSON.stringify(lyrOffMap)); } catch(e){}
            try { delete lyrAutoMap[_lk]; localStorage.setItem("mw_lyr_auto_v1", JSON.stringify(lyrAutoMap)); } catch(e){}
          }
          _fm[_lk] = _lf;
          try { localStorage.setItem("mw_lyr_first_v1", JSON.stringify(_fm)); } catch(e){}
        }
      } catch(e){}
      syn.forEach(function(ln, i){
        var div = document.createElement("div");
        div.className = "lyr-line"; div.textContent = ln[1] || "";
        div.dataset.t = ln[0]; div.dataset.i = i;
        body.appendChild(div);
      });
      lyrSetHint(true);
      lyrAutoSync();
      introBtnUpdate();
    } else {
      var plainLines = String(data.lyrics).split("\n").map(lyrCleanText)
                        .filter(function(s){ return s; });
      if (!plainLines.length){
        body.innerHTML = '<div class="lyr-empty">가사가 비어 있어요<br>이 곡은 가사를 찾지 못했어요<br>'
          + '<button class="lyr-retry-btn" type="button">다시 불러오기</button></div>';
        lyrSetHint(false); return;
      }
      plainLines.forEach(function(ln){
        var div = document.createElement("div");
        div.className = "lyr-line plain"; div.textContent = ln;
        body.appendChild(div);
      });
      lyrSetHint(false);
    }
    lyrProgScrollAt = Date.now(); body.scrollTop = 0; lyrUserScrollAt = 0;
/* @@MW-SLICE-END@@ */
/* --- 원문 6249-6261행: // ---------- 가사: 다음 곡 미리 받기 ----------  --- */
      try { dur = aud.duration || (S.cur && S.cur.duration) || 0; } catch(e){}
      if (dur > 900) return;
      var L = lyrSynced[0] && lyrSynced[0][0];
      if (typeof L !== "number" || isNaN(L)) return;
      var src = "";
      try { src = aud.currentSrc || aud.src || ""; } catch(e){ src = ""; }
      var idEnc = "";
      try { idEnc = encodeURIComponent(S.cur.id); } catch(e){ idEnc = String(S.cur.id || ""); }
      var okUrl = false;
      if (src && src.indexOf("data:") !== 0){
        if (src.indexOf("blob:") === 0) okUrl = true;
        else if (idEnc && (src.indexOf(idEnc) >= 0 || src.indexOf(String(S.cur.id || "")) >= 0)) okUrl = true;
      }
/* @@MW-SLICE-END@@ */
/* --- 원문 6262-6421행: // ---------- 가사: 열기·다시 받기·집중 보기 ----------  --- */
      if (!okUrl){
        try { src = (idEnc ? (API + "/stream?id=" + idEnc) : ""); } catch(e){ src = ""; }
      }
      if (!src) return;
      if (localStorage.getItem("mw_autosync") === "0") return;
      lyrAutoMeasure(src).then(function(firstSoundSec){
        try {
          if (firstSoundSec == null) return;
          if (!lyrOpen || !S.cur || lyrKey(S.cur) !== k) return;
          if (!lyrSynced || !lyrSynced.length) return;
          if (lyrAutoMap[k]) return;
          if (lyrOff()) return;
          var L2 = lyrSynced[0] && lyrSynced[0][0];
          if (typeof L2 !== "number" || isNaN(L2)) return;
          var D = firstSoundSec - L2;
          if (D <= 0.5) return;
          var cur = lyrOff();
          var next = Math.max(-10, Math.min(10, Math.round((cur - D) * 2) / 2));
          if (next === cur) return;
          lyrOffMap[k] = next;
          try { localStorage.setItem("mw_lyr_off_v1", JSON.stringify(lyrOffMap)); } catch(e){}
          lyrAutoMap[k] = next;
          try { localStorage.setItem("mw_lyr_auto_v1", JSON.stringify(lyrAutoMap)); } catch(e){}
          var ov = $("lyrOffVal");
          if (ov) ov.textContent = (next > 0 ? "+" : "") + next.toFixed(1) + "초";
          try { toast("싱크를 자동으로 맞췄어요"); } catch(e){}
          lyrTick(true);
        } catch(e){}
      });
    } catch(e){}
  }

  /* ---------- 전주 건너뛰기: 첫 가사가 늦게 나오면 앞부분을 건너뛰어요 ---------- */
  // 유튜브 음원은 간주(전주)가 30초쯤 되는 곡이 있어요. 가사 첫 줄 시간을
  // 재서, 전주가 길면 첫 가사 1초 전으로 건너뛰어요. 가사는 틀 때 뒤에서
  // 조용히 가져와요 (가사 화면을 열 때 쓰는 주소 그대로, 화면은 안 바꿔요).
  var introFirstMap = {};
  var introServerMap = {};
  var introSkippedKey = "";
  try {
    fetch("/music-app/api/intro-map").then(function(r){ return r.json(); }).then(function(d){
      if (d && d.intros){
        introServerMap = d.intros;
        window._mwIntroMap = introServerMap;
        if (S.cur && aud && aud.duration && (aud.currentTime || 0) < 3) introSkipMaybe();
      }
    }).catch(function(){});
  } catch(e){}
  function introSkipOn(){
    try { return localStorage.getItem("mw_intro_skip") !== "0"; } catch(e){ return true; }
  }
  function introFirstRealT(syn){
    if (!syn || !syn.length) return null;
    for (var i = 0; i < syn.length; i++){
      var t = syn[i][0], tx = String(syn[i][1] || "").replace(/[\s\u266a\u266b\u2669\u266c\u00b7\u2026]+/g, "");
      if (typeof t === "number" && !isNaN(t) && tx) return t;
    }
    return null;
  }
  function introTarget(){
    if (!S.cur) return null;
    var k = lyrKey(S.cur);
    var tgt = null;
    var srv = introServerMap[S.cur.id];
    if (typeof srv === "number" && !isNaN(srv) && srv > 8){
      tgt = srv;
    } else {
      var ft = introFirstMap[k];
      if (typeof ft === "number" && !isNaN(ft) && (ft - 2) > 8){
        tgt = Math.round((ft - 2) * 100) / 100;
      }
    }
    if (tgt == null || tgt <= 8) return null;
    if (introSkippedKey === k) return null;
    var dur = 0; try { dur = aud.duration || S.cur.duration || 0; } catch(e){}
    if (dur && tgt > dur - 15) return null;
    var now = 0; try { now = aud.currentTime || 0; } catch(e){}
    if (now >= tgt) return null;
    if (now > 60) return null;
    return tgt;
  }
  function introBtnUpdate(){
    var b = $("lyrIntroBtn");
    if (!b) return;
    var show = false;
    try {
      if (lyrOpen && S.cur){
        var tgt = introTarget();
        if (tgt != null) show = true;
      }
    } catch(e){}
    b.style.display = show ? "" : "none";
  }
  function introSkipNow(auto){
    var tgt = introTarget();
    if (tgt == null) return false;
    try { aud.currentTime = tgt; } catch(e){ return false; }
    try { introSkippedKey = lyrKey(S.cur); } catch(e){}
    introBtnUpdate();
    try { lyrTick(true); } catch(e){}
    try {
      var msg = "긴 전주 " + Math.round(tgt) + "초 건너뜀";
      if (typeof toastAction === "function"){
        toastAction(msg, "처음부터", function(){
          try { aud.currentTime = 0; } catch(e){}
          try { lyrTick(true); } catch(e){}
          introBtnUpdate();
        });
      } else {
        toast(msg);
      }
    } catch(e){}
    return true;
  }
  function introSkipMaybe(){
    if (!introSkipOn()) return;
    introSkipNow(true);
  }
  function prefetchLyr(noAuto){
    try {
      if (!S.cur || !lyrOn) return;
      var k = lyrKey(S.cur);
      if (!k) return;
      var done = function(){
        var c = lyrCache[k];
        if (c && c.synced && c.synced.length){
          var ft = introFirstRealT(c.synced);
          if (ft != null) introFirstMap[k] = ft;
          if (S.cur && lyrKey(S.cur) === k){ if (!noAuto) introSkipMaybe(); else introBtnUpdate(); }
        }
        lyrPrefetchNext();
      };
      if (lyrCache[k]){ done(); return; }
      var dur = 0; try { dur = Math.round(aud.duration) || 0; } catch(e){} if (!dur && S.cur && S.cur.duration) dur = Math.round(S.cur.duration) || 0;
      if (!dur){ lyrPrefetchNext(); return; }
      lyrRequest(S.cur, dur).then(done, function(){ lyrPrefetchNext(); });
    } catch(e){}
  }
  function openLyrics(keepVideo){
    /* kr2 view guard: 곡이 없으면 가사가 열리지 않던 문제 — 안내 */
    if (!S.cur){ try{ toast("먼저 곡을 골라 주세요"); }catch(e){} return; }
    if (!S.cur){ toast("먼저 곡을 틀어 주세요"); return; }
    if (!lyrOn){ toast("가사 보기가 꺼져 있어요. 설정에서 켜 주세요"); return; }
    if (S.videoMode && !keepVideo) disableVideoMode(true);
    lyrOpen = true;
    var a = $("fArt"); if (a) a.style.display = "none";
    var vw = $("vidWrap"); if (vw) vw.style.display = (keepVideo ? "" : "none");
    var p = $("fLyr"); if (p) p.classList.add("open");
    var fu = $("full"); if (fu) fu.classList.add("lyr-on");
    lyrTopPaint();
    markFullView(keepVideo ? "video" : "lyrics");
    var body = $("fLyrBody"); if (!body) return;
    var k = lyrKey(S.cur);
    /* 261221-1305: 저장본 모양이 깨져 그리다 예외가 나면 화면이 '가져오는 중' 에서 멈춰요 */
    if (lyrCache[k]){
      try { renderLyr(lyrCache[k]); }
      catch(e){
        try { delete lyrCache[k]; lyrCacheSave(); } catch(e2){}
        body.innerHTML = '<div class="lyr-empty">가사를 보여 주지 못했어요<br>'
          + '<button class="lyr-retry-btn" type="button">다시 불러오기</button></div>';
      }
      return;
    }
    if (lyrLoadTimer) clearTimeout(lyrLoadTimer);
    lyrLoadTimer = setTimeout(function(){
      if (lyrOpen && S.cur && lyrKey(S.cur) === k) body.innerHTML = '<div class="lyr-empty">가사를 가져오는 중…</div>';
    }, 400);
    var lyrDur = 0; try { lyrDur = Math.round(aud.duration) || 0; } catch(e){} if (!lyrDur && S.cur && S.cur.duration) lyrDur = Math.round(S.cur.duration) || 0;
    lyrRequest(S.cur, lyrDur).then(function(d){
      if (lyrLoadTimer){ clearTimeout(lyrLoadTimer); lyrLoadTimer = null; }
      if (!lyrOpen || !S.cur || lyrKey(S.cur) !== k) return;
      renderLyr(lyrCache[k] || { lyrics: "", synced: null });
      lyrPrefetchNext();
    }).catch(function(){
      if (lyrLoadTimer){ clearTimeout(lyrLoadTimer); lyrLoadTimer = null; }
      if (!lyrOpen || !S.cur || lyrKey(S.cur) !== k) return;
      body.innerHTML = '<div class="lyr-empty">가사를 가져오지 못했어요<br>'
        + '<button class="lyr-retry-btn" type="button">다시 불러오기</button>'
        + '<button class="lyr-report-btn" type="button">가사가 이상해요</button></div>';
    });
  }
  function retryLyrics(){
    if (!S.cur) return;
    try { delete lyrCache[lyrKey(S.cur)]; lyrCacheSave(); } catch(e){}
    var body = $("fLyrBody");
    if (body) body.innerHTML = '<div class="lyr-empty">가사를 다시 불러오는 중…</div>';
    openLyrics();
  }
  function toggleLyrics(){ if (lyrOpen) closeLyrics(); else openLyrics(); }
  $("fArt").onclick = function(){ toggleLyrics(); };
  $("fLyricsBtn").onclick = function(){ setFullView("lyrics"); };
  $("fLyrArt").onclick = function(){ closeLyrics(); };
  $("fAlbumBtn").onclick = function(){ setFullView("album"); };
  /* 261212-54: 가사만 보기 — 버튼을 전부 숨기고 가사를 화면 가득 띄웁니다.
     화면을 한 번 누르면 버튼이 다시 나오고, '가사만 보기'를 다시 누르면 또 숨깁니다.
     모드는 곡이 바뀌어도 끄기 전까지 유지됩니다. */
  function lyrFocusLayout(){
/* @@MW-SLICE-END@@ */
/* --- 원문 6422-6444행: // ---------- 가사: 동기화 판 버튼 ----------  --- */
    var body = $("fLyrBody"); if (!body) return;
    if (!lyrFocus){ body.style.paddingTop = ""; return; }
    body.style.paddingTop = "0px";
    var boxH = body.clientHeight || 0;
    var contentH = 0;
    for (var i = 0; i < body.children.length; i++){
      var ch = body.children[i];
      var st = window.getComputedStyle ? window.getComputedStyle(ch) : null;
      contentH += ch.offsetHeight + (st ? (parseFloat(st.marginTop) || 0) + (parseFloat(st.marginBottom) || 0) : 0);
    }
    var free = boxH - contentH;
    var pad = 8;
    if (free > 80) pad = Math.min(Math.round((free - 24) / 2), Math.round(boxH * 0.42));
    body.style.paddingTop = pad + "px";
  }
  function lyrFocusSet(on){
    lyrFocus = !!on && lyrOpen;
    var fu = $("full"); if (fu) fu.classList.toggle("lyr-focus", lyrFocus);
    var b = $("fLyrFocusBtn"); if (b) b.setAttribute("aria-pressed", lyrFocus ? "true" : "false");
    if (lyrFocus){ lyrFocusLayout(); lyrTick(true); }
    else { var body = $("fLyrBody"); if (body) body.style.paddingTop = ""; }
  }
  var ffbEl = $("fLyrFocusBtn");
/* @@MW-SLICE-END@@ */
/* --- 원문 8116-8129행: // ================= AP080: 가사 묶음 (가사로 찾기·번역·표현 설명·가사 저장) =================  --- */
    if (n.save) parts.push("데이터 절약 켜짐");
    return parts.join(" · ");
  }
  function wifiBlocked(){
    if (!wifiOnly()) return false;
    var n = netInfo();
    /* 와이파이인 걸 확실히 알 때만 통과. 모르면 막지 않아요(사용자가 못 받는 일이 없게) */
    if (n.known && !n.onWifi && n.type === "cellular") return true;
    return false;
  }
  function setFadeMs(ms){
    if ([1000, 3000, 5000].indexOf(ms) < 0) ms = 2000;
    FADE_MS = ms;
    try { localStorage.setItem("mw_xfade_ms", String(ms)); } catch(e){}
/* @@MW-SLICE-END@@ */
/* --- 원문 8910-9159행: // ================= 가사 묶음 =================  --- */
        }
        mixSetShown(_mk, !_cur[_mk]);
        render();
      }
    } else if (act === "play-mix"){
      var mixes = buildMixes();
      var mix = mixes[b.dataset.mix] || [];
      if (mix.length < 1){ toast("이 분위기에 곡이 아직 없어요. 곡을 담으면 모아요"); return; }
      var shm = shuffled(mix);
      playTrack(shm[0], shm);
      toast("믹스를 셔플로 듣기 시작했어요");
    } else if (act === "play-custom-mix" || act === "shuffle-custom-mix"){
      var cm = buildCustomMixTracks();
      if (!cm.length){ toast("맞춤 곡을 불러오는 중이에요"); return; }
      var list = (act === "shuffle-custom-mix") ? shuffled(cm) : cm;
      playTrack(list[0], list);
      toast(act === "shuffle-custom-mix" ? "오늘의 맞춤 믹스를 셔플로 틀었어요" : "오늘의 맞춤 믹스를 틀었어요");
    } else if (act === "reopen-onboard"){
      openOnboardModal(true);
    } else if (act === "chart-prev"){
      
      var pv = shiftDate(S.chartDate, -1);
      if (pv < srcMin()){ toast(srcLabel() + "는 " + fullDateLabel(srcMin()) + "부터 볼 수 있어요"); return; }
      var _sv2 = keepScrollView(); loadChart(pv); restoreScrollView(_sv2);
    } else if (act === "chart-next"){
      var nx = shiftDate(S.chartDate, 1);
      if (nx > todayStr()){ toast("아직 안 나온 날짜예요"); return; }
      var _sv3 = keepScrollView(); loadChart(nx); restoreScrollView(_sv3);
    } else if (act === "chart-today" || act === "chart-lastyear" || act === "chart-lastmonth" || act === "chart-lastweek" || act === "chart-memory"){
      jumpChart(act);
    } else if (act === "past-no1"){
      var p = S.pastNo1 && S.pastNo1[b.dataset.k];
      if (p && p.no1){
        /* 261212-133: 누르자마자 반응이 보이게 해요 */
        showStatus("찾는 중이에요…", "load");
        toast("찾는 중이에요…");
        /* 261212-278: 아래 차트를 그 곡의 날짜로 옮기고 그 자리로 스크롤해요 */
        var _moved = false;
        try { _moved = pastNo1GoChart(b.dataset.k); } catch(e){ _moved = false; }
        if (!_moved) toast("그날 차트로는 못 갔어요. 곡만 틀어요");
        playTrack(p.no1, p.items);
      }
    } else if (act === "chart-src"){
      var ns = b.dataset.src || "melon";
      if (!CHART_SRC[ns]) return;
      if (ns === curSrc()){ render(); return; }
      var _sv1 = keepScrollView();
      S.chartSrc = ns;
      try { localStorage.setItem("mw_chart_src", ns); } catch(e){}
      syncDateUrl(S.chartDate);
      loadChart(S.chartDate);
      restoreScrollView(_sv1);
    } else if (act === "chart-retry"){
      var _sv4 = keepScrollView(); loadChart(S.chartDate); restoreScrollView(_sv4);
    } else if (act === "search-retry"){
      if (lastQ) doSearch(lastQ, 0);
    } else if (act === "search-cancel"){
      cancelSearch();
    } else if (act === "search-scope"){
      S.searchScope = b.dataset.scope || "all";
      if (lastQ) doSearch(lastQ, 0); else render();
    } else if (act === "search-recent"){
      var q = b.dataset.q || "";
      $("qInput").value = q;
      lastQ = q; S.tab = "search";
      doSearch(q, 0);
      scrollTop0();
    } else if (act === "offline-toggle"){
      S.offlineOnly = !S.offlineOnly;
      render();
    } else if (act === "cache-clear"){ clearChartCache(); } else if (act === "share-list"){
      /* AP064: 이 기기 안에서만 통하는 주소(127.0.0.1 등)는 밖으로 복사하지 않아요 */
      var host = location.hostname || "";
      var privateHost = !host || /^(localhost|127\.|0\.0\.0\.0$|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host);
      if (privateHost){ toast("이 기기 안에서만 통하는 주소라 링크는 복사하지 않았어요"); return; }
      var url = location.origin + location.pathname + "#mymusic";
      /* 261221-MD0035C: clipboard.writeText 동기 오류도 기존 링크 안내로 보낸다 */
      try {
        if (navigator.clipboard && navigator.clipboard.writeText){
          var clipP = navigator.clipboard.writeText(url);
          if (clipP && typeof clipP.then === "function"){
            clipP.then(function(){ toast("목록 링크를 복사했어요"); }).catch(function(){ toast("링크: " + url); });
          } else toast("링크: " + url);
        } else toast("링크: " + url);
      } catch(e){ toast("링크: " + url); }
    }
  };

  /* 서비스 워커: 앱 껍데기와 그림을 저장해두었다가 빨리 보여줘요 */
  if ("serviceWorker" in navigator){
    window.addEventListener("load", function(){
      try { navigator.serviceWorker.register("/music-app/sw.js", { scope: "/music-app/" }).catch(function(){}); } catch(e){}
    });
  }

  /* 초기 속도·딥링크 */
  applyRate();
  $("fRate").textContent = (S.rate === 1 ? "1.0" : String(S.rate)) + "x";
  /* 261212-253: 플리 탭은 없어졌어요 — 옛 링크(#playlist)는 내 음악으로 열어요 */
  if ((location.hash || "").indexOf("#playlist") === 0){
    S.tab = "mymusic";
    document.querySelectorAll("#tabbar button").forEach(function(x){ x.classList.toggle("on", x.dataset.tab === "mymusic"); });
  }

  window.addEventListener("popstate", function(){
    var ns = srcFromUrl();
    if (ns && ns !== curSrc()){
      S.chartSrc = ns;
      try { localStorage.setItem("mw_chart_src", ns); } catch(e){}
    }
    var u = dateFromUrl();
    if (u && u !== S.chartDate) loadChart(u);
    else if (!u && S.chartDate !== todayStr()) loadChart(todayStr());
    else if (ns) render();
  });

  /* AP079: 지난번 AI DJ 목록·대화·취향 분석을 그대로 이어 써요 */
  try {
    var _lastDj = JSON.parse(localStorage.getItem("mw_ai_dj_last") || "null");
    if (_lastDj && typeof _lastDj === "object" && Array.isArray(_lastDj.tracks) && _lastDj.tracks.length && !_lastDj.loading) S.aiDj = _lastDj; // 261220-MD1854C
  } catch(e){}
  (Array.isArray(S.aiChat) ? S.aiChat : []).forEach(function(m){ if (m && typeof m === "object" && Array.isArray(m.tracks)) rememberAiTracks(m.tracks); }); // 261220-MD1854C
  if (S.aiDj && Array.isArray(S.aiDj.tracks)) rememberAiTracks(S.aiDj.tracks); // 261220-MD1854C
  if (S.aiTaste && typeof S.aiTaste === "object" && Array.isArray(S.aiTaste.picks)) rememberAiTracks(S.aiTaste.picks); // 261220-MD1854C


  /* ================= AP080: 가사 묶음 (가사로 찾기·번역·표현 설명·가사 저장) ================= */
  var LYR_TR_KEY = "mw_lyr_tr_v1", LYR_SAVED_KEY = "mw_lyr_saved_v1";
  var lyrTrMap = {};
  try { lyrTrMap = JSON.parse(localStorage.getItem(LYR_TR_KEY) || "{}") || {}; } catch(e){ lyrTrMap = {}; }
  if (!lyrTrMap || typeof lyrTrMap !== "object" || Array.isArray(lyrTrMap)) lyrTrMap = {}; // 261220-MD1910B
  var lyrSaved = [];
  try { lyrSaved = JSON.parse(localStorage.getItem(LYR_SAVED_KEY) || "[]") || []; } catch(e){ lyrSaved = []; }
  if (!Array.isArray(lyrSaved)) lyrSaved = [];
  lyrSaved = lyrSaved.filter(function(x){ return x && typeof x === "object"; }); // 261220-MD1910B
  var lyrTrOn = false, lyrExplainOn = false, lyrFindResults = [];

  function lyrSaveTrStore(){ try { localStorage.setItem(LYR_TR_KEY, JSON.stringify(lyrTrMap)); } catch(e){} }
  function lyrSaveSavedStore(){ try { localStorage.setItem(LYR_SAVED_KEY, JSON.stringify(lyrSaved)); } catch(e){} }
  function lyrLabKey(){ return S.cur ? lyrKey(S.cur) : ""; }
  function lyrLineText(el){ return String((el && (el.dataset.txt || el.textContent)) || "").replace(/\s+/g, " ").replace(/^[☆★]\s*|\s*[☆★]$/g, "").trim(); }

  /* ---- 1) 가사로 노래 찾기 ---- */
  function lyrFindOpen(){
    var sh = $("lyrFindSheet"); if (!sh) return;
    sh.classList.add("open");
    var inp = $("lyrFindInput"); if (inp) setTimeout(function(){ try { inp.focus(); } catch(e){} }, 80);
  }
  function lyrFindClose(){ var sh = $("lyrFindSheet"); if (sh) sh.classList.remove("open"); }
  function lyrInfoClose(){ var sh = $("lyrInfoSheet"); if (sh) sh.classList.remove("open"); }
  function lyrYtSearch(q){
    var _yp=null; /* 261221-MD0025A 동기 오류여도 빈 결과 길로 가요 */
    try{ _yp=fetch(API + "/yt-search?q=" + encodeURIComponent(q)); }catch(e){ _yp=Promise.reject(e); }
    return Promise.resolve(_yp) /* 261221-MD0025A */
      .then(function(r){ return r.json(); })
      .then(function(d){ return (d && d.ok !== false && Array.isArray(d.results)) ? d.results.filter(function(r){ return r && typeof r === "object"; }) : []; }) // 261220-MD1910B
      .catch(function(){ return []; });
  }
  function lyrFindGo(){
    var inp = $("lyrFindInput"); var q = inp ? String(inp.value || "").trim() : "";
    var resEl = $("lyrFindRes");
    if (!q){ if (resEl) resEl.innerHTML = '<div class="empty">가사 한 줄을 적어 주세요.</div>'; return; }
    if (resEl) resEl.innerHTML = '<div class="empty"><span class="spin"></span> 어떤 노래인지 찾는 중이에요…</div>';
    var prompt = "다음은 어느 노래의 가사 한 줄이야. 그 노래의 제목과 가수를 찾아줘. 설명 없이 JSON만 답해. "
      + '모르면 title을 빈칸으로. 형식: {"title":"...","artist":"..."}\n\n가사: ' + q;
    aiPost(prompt, "auto", 200).then(function(txt){
      var d = aiJson(txt) || {};
      var title = String(d.title || "").trim(), artist = String(d.artist || "").trim();
      var query = title ? (title + (artist ? " " + artist : "")) : q;
      return lyrYtSearch(query).then(function(list){
        return { guess: (title ? (title + (artist ? " · " + artist : "")) : ""), list: list, query: query,
          gtitle: title, gartist: artist };
      });
    }).catch(function(){
      return lyrYtSearch(q).then(function(list){ return { guess: "", list: list, query: q }; });
    }).then(function(o){
      if (!o.list.length && o.query !== q){
        return lyrYtSearch(q).then(function(list){ o.list = list; return o; });
      }
      return o;
    }).then(function(o){ lyrFindRender(o); }).catch(function(){
      if (resEl) resEl.innerHTML = '<div class="err"><b>찾지 못했어요</b><br>잠시 뒤 다시 해 보세요.</div>';
    });
  }
  /* 가사로 찾은 결과를 노래 순서로 줄 세우고, 노래가 아닌 영상(뷰티·리뷰·예능 등)은 뒤로 보낸다 */
  var LYR_NOISE_RE = /리뷰|언박싱|unboxing|겟잇뷰티|뷰티|화장품|화장|립스틱|립\s*컬러|메이크업|코스메틱|어워드|브이로그|vlog|예능|웃긴|패러디|parody|댄스\s*커버|dance\s*cover|안무|choreography|직캠|fancam|티저|teaser|인터뷰|interview|뉴스|news|광고|CF|홍보/i;
  function lyrFindScore(r, gt, ga){
    gt = String(gt || "").toLowerCase(); ga = String(ga || "").toLowerCase();
    var t = String((r && r.title) || ""), ch = String((r && r.channel) || "").toLowerCase();
    var s = 0;
    if (r && r.official) s += 100;
    if (/official\s*(audio|mv|video)|\[MV\]|\(official/i.test(t)) s += 60;
    if (/lyrics?|가사/i.test(t)) s += 20;
    if (ch.indexOf("official") >= 0) s += 30;
    var tl = t.toLowerCase();
    if (gt && tl.indexOf(gt) >= 0) s += 120;
    if (ga && (tl.indexOf(ga) >= 0 || ch.indexOf(ga) >= 0)) s += 80;
    if (LYR_NOISE_RE.test(t)) s -= 150;
    var d = +((r && r.duration) || 0);
    if (d > 900) s -= 60;
    if (d && d < 60) s -= 20;
    return s;
  }
  function lyrFindRender(o){
    var resEl = $("lyrFindRes"); if (!resEl) return;
    lyrFindResults = [];
    if (!o || typeof o !== "object") o = { list: [] }; // 261220-MD1910B
    o.list = Array.isArray(o.list) ? o.list.filter(function(r){ return r && typeof r === "object"; }) : []; // 261220-MD1910B
    if (o.list.length){
      o.list = o.list.slice().sort(function(a, b){ return lyrFindScore(b, o.gtitle, o.gartist) - lyrFindScore(a, o.gtitle, o.gartist); });
    }
    var html = "";
    if (o.guess) html += '<div class="lyrlab-guess">이 노래 같아요 · ' + esc(o.guess) + '</div>';
    if (!o.list.length){
      html += '<div class="empty">가사로 곡을 찾지 못했어요.<br>다른 가사 줄로 해 보거나, 검색 탭에서 곡 이름으로 찾아보세요.</div>';
      resEl.innerHTML = html; return;
    }
    html += '<div class="sec-t"><span class="sec-ttl">찾은 곡</span><span class="sec-sub">' + o.list.length + '곡</span></div><div class="list">';
    o.list.slice(0, 12).forEach(function(r){
      var vid = r.videoId || r.video_id || r.id || "";
      var id = vid ? ("yt:" + vid) : (r.id || "");
      var pd = parseTrack(decodeEntities(r.title || ""), decodeEntities(r.channel || ""));
      var tr = { id: id, videoId: vid, title: pd.title || r.title || "", artist: pd.artist || r.channel || "",
        duration: r.duration || 0, thumb: r.thumbnail || r.thumb || "", isYt: !!vid, official: !!r.official };
      lyrFindResults.push(tr);
      html += trackRow(tr, {});
    });
    html += '</div>';
    resEl.innerHTML = html;
  }
  function lyrFindPlayRow(id){
    var t = null;
    for (var i = 0; i < lyrFindResults.length; i++){ if (String(lyrFindResults[i].id) === String(id)){ t = lyrFindResults[i]; break; } }
    if (!t) return;
    playTrack(t, lyrFindResults.slice());
    lyrFindClose();
    var f = $("full"); if (f) f.classList.add("open");
  }

  /* ---- 2) 가사 번역 ---- */
  function lyrTrSyncBtn(){
    var b = $("fTrBtn");
    if (b){ b.classList.toggle("on", !!lyrTrOn); b.textContent = lyrTrOn ? "번역 끄기" : "번역"; }
  }
  function lyrTrApply(){
    var body = $("fLyrBody"); if (!body) return;
    var olds = body.querySelectorAll(".lyr-tr");
    for (var i = 0; i < olds.length; i++){ if (olds[i].parentNode) olds[i].parentNode.removeChild(olds[i]); }
    if (!lyrTrOn) return;
    var arr = lyrTrMap[lyrLabKey()];
    if (!Array.isArray(arr) || !arr.length) return; // 261220-MD1910B
    var lines = body.querySelectorAll(".lyr-line");
    for (var j = 0; j < lines.length; j++){
      var tr = arr[j]; if (!tr) continue;
      var d = document.createElement("div");
      d.className = "lyr-tr"; d.textContent = String(tr);
      if (lines[j].parentNode) lines[j].parentNode.insertBefore(d, lines[j].nextSibling);
    }
  }
  function lyrTrToggle(){
    if (!lyrOpen){ openLyrics(); }
    lyrTrOn = !lyrTrOn;
    lyrTrSyncBtn();
    if (!lyrTrOn){ lyrTrApply(); return; }
    var k = lyrLabKey();
    if (Array.isArray(lyrTrMap[k]) && lyrTrMap[k].length){ lyrTrApply(); return; } // 261220-MD1910B
    var body = $("fLyrBody"); if (!body) return;
    var lines = body.querySelectorAll(".lyr-line");
    if (!lines.length){ lyrTrOn = false; lyrTrSyncBtn(); toast("먼저 가사를 불러와 주세요"); return; }
    var arr = [];
/* @@MW-SLICE-END@@ */