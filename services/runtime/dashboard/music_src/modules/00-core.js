/* ===== MuseWave · 00-core.js — 곡 상태(S·aud·큐)와 공통 도구 =====
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 1-350행:  --- */

(function(){
  var API = "/music-app/api/audio";

  /* 261212-227: 고른 음질·음량 정규화를 주소에 붙여요. 기본은 원본 그대로(예전과 똑같이). */
  function mwQ(){ try { var q = localStorage.getItem("mw_quality"); return (q === "normal" || q === "low") ? q : "high"; } catch(e){ return "high"; } }
  function homeHeroMode(){ try { var m = localStorage.getItem("mw_home_hero"); return (m === "reco" || m === "playlist") ? m : "chart"; } catch(e){ return "chart"; } }
  function top30Mode(){ try { var m = localStorage.getItem("mw_top30_mode"); return (m === "reco" || m === "playlist" || m === "liked" || m === "frequent") ? m : "chart"; } catch(e){ return "chart"; } }
  function top30Items(hItems){
    var m = top30Mode();
    if (m === "playlist") return (S.playlist || []).slice(0, 30);
    if (m === "liked") return (S.liked || []).slice(0, 30);
    if (m === "frequent") return topPlayed(30);
    if (m === "reco") return myRecoPool().slice(0, 30);
    return (hItems || []).slice(0, 30);
  }
  function top30Label(){ var m = top30Mode(); return m === "playlist" ? "내 재생목록" : (m === "liked" ? "좋아요 많은 곡" : (m === "frequent" ? "자주 들은 곡" : (m === "reco" ? "추천 믹스" : "오늘의 차트"))); }
  var _recoOff = 0;
  var MW_NON_MUSIC_HARD_RE = /빗소리|rain\s*sound|백색소음|white\s*noise|\basmr\b|수면\s*음악|수면용|자장가|lullaby|물소리|파도\s*소리|장작\s*소리|모닥불|자연의\s*소리|nature\s*sound|명상\s*음악|meditation|study\s*with\s*me|스터디\s*윗미|팟캐스트|podcast|오디오북|audiobook|설교|강연|속보|특보|시사|기자회견|뉴스|news|ytn|연합뉴스|knn|jtbc\s*뉴스|kbs\s*뉴스|sbs\s*뉴스|mbc\s*뉴스/i;
  function isNonMusicItem(t){
    if (!t) return false;
    var hay = [t.title, t.raw_title, t.artist, t.channel, t.name, t.album].filter(Boolean).join(" ");
    if (!hay) return false;
    return MW_NON_MUSIC_HARD_RE.test(hay);
  }
  function recoTimeBand(){
    var h = new Date().getHours();
    if (h < 6) return "새벽";
    if (h < 12) return "아침";
    if (h < 18) return "오후";
    return "저녁";
  }
  var RECO_TIME_WORDS = {
    "새벽": ["새벽","밤","발라드","잔잔","어쿠스틱","피아노","로파이","lofi","재즈","jazz","위로","이별","감성","자장가","acoustic","ballad"],
    "아침": ["아침","모닝","상쾌","산뜻","어쿠스틱","인디","indie","팝","pop","청량","기분","햇살","출근","카페","cafe"],
    "오후": ["오후","집중","드라이브","신나","댄스","dance","팝","pop","청량","리듬","시티팝","city","산책","에너지","upbeat"],
    "저녁": ["저녁","밤","퇴근","감성","발라드","ballad","r&b","알앤비","소울","soul","재즈","jazz","차분","위로","로파이","lofi"]
  };
  /* 261218: 최근 들은 곡·좋아요·재생 횟수·시간대 기반 알고리즘 맞춤 추천 풀 */
  function buildRecoRadioPool(excludeIds){
    var seen = {}, candidates = [], ex = (excludeIds && typeof excludeIds === "object") ? excludeIds : {}; // 261220-MD1902B
    var _arr = function(v){ return Array.isArray(v) ? v : []; }; // 261220-MD1902B
    var _lists = function(v){ return _arr(v).filter(function(L){ return L && typeof L === "object"; }); }; // 261220-MD1902B
    function normA(a){ return String(a || "").toLowerCase().trim(); }
    var likedIds = {}, favArtists = {}, plIds = {}, recentRank = {};
    _arr(S.liked).forEach(function(t){ // 261220-MD1902B
      if (!t || typeof t !== "object" || t.id == null) return;
      likedIds[String(t.id)] = 1;
      var a = normA(t.artist);
      if (a && a !== "가수 미상") favArtists[a] = (favArtists[a] || 0) + 4;
    });
    _arr(S.recentTracks).slice(0, 20).forEach(function(t, idx){ // 261220-MD1902B
      if (!t || typeof t !== "object" || t.id == null) return;
      var k = String(t.id);
      if (recentRank[k] == null) recentRank[k] = idx;
      var a = normA(t.artist);
      if (a && a !== "가수 미상") favArtists[a] = (favArtists[a] || 0) + Math.max(1.5, 4 - idx * 0.15);
    });
    if (S.cur){
      var ca = normA(S.cur.artist);
      if (ca && ca !== "가수 미상") favArtists[ca] = (favArtists[ca] || 0) + 3;
    }
    var pc = (S.playCounts && typeof S.playCounts === "object" && !Array.isArray(S.playCounts)) ? S.playCounts : {}; // 261220-MD1902B
    Object.keys(pc).forEach(function(id){
      var cnt = pc[id] || 0;
      if (cnt <= 0 || typeof findTrack !== "function") return;
      var ft = findTrack(id);
      if (ft){
        var a = normA(ft.artist);
        if (a && a !== "가수 미상") favArtists[a] = (favArtists[a] || 0) + Math.min(3, Math.log2(1 + cnt));
      }
    });
    _arr(S.playlist).forEach(function(t){ // 261220-MD1902B
      if (!t || typeof t !== "object" || t.id == null) return;
      plIds[String(t.id)] = 1;
      var a = normA(t.artist);
      if (a && a !== "가수 미상") favArtists[a] = (favArtists[a] || 0) + 2;
    });
    _lists(S.mylists).forEach(function(L){ // 261220-MD1902B
      _arr(L.tracks).forEach(function(t){
        if (!t || typeof t !== "object" || t.id == null) return;
        plIds[String(t.id)] = 1;
        var a = normA(t.artist);
        if (a && a !== "가수 미상") favArtists[a] = (favArtists[a] || 0) + 1.5;
      });
    });
    var obArtists = [], obMoodWords = [];
    try {
      var ob = JSON.parse(localStorage.getItem("mw_onboard_v1") || "null");
      if (ob && typeof ob === "object"){
        obArtists = _arr(ob.artists).map(function(s){ return String(s || "").toLowerCase(); }); // 261220-MD1902B
        obMoodWords = _arr(ob.moods).map(function(s){ return String(s || "").toLowerCase(); }); // 261220-MD1902B
      }
    } catch(e){}
    var band = recoTimeBand();
    var timeWords = RECO_TIME_WORDS[band] || [];

    function pushCand(t){
      if (!t || t.id == null) return;
      if (isNonMusicItem(t)) return;
      if (typeof isCompilation === "function" && isCompilation(t)) return;
      var k = String(t.id);
      if (!k || seen[k] || ex[k]) return;
      if (typeof isNasTrack === "function" && typeof adminMode === "function" && !adminMode() && isNasTrack(t)) return;
      seen[k] = 1;
      candidates.push(t);
    }

    _arr(S.liked).forEach(pushCand); // 261220-MD1902B
    if (typeof topPlayed === "function") _arr(topPlayed(30)).forEach(pushCand);
    _arr(S.recentTracks).slice(0, 20).forEach(pushCand);
    _arr(S.playlist).forEach(pushCand);
    _lists(S.mylists).forEach(function(L){ _arr(L.tracks).forEach(pushCand); });
    var chartPool = _arr(S.homeItems).length ? _arr(S.homeItems) : _arr(S.chartItems);
    chartPool.forEach(pushCand);
    if (S.data && typeof S.data === "object"){
      _arr(S.data.youtube).forEach(pushCand);
      _arr(S.data.upload).forEach(pushCand);
      if (typeof adminMode === "function" && adminMode()) _arr(S.data.nas).forEach(pushCand);
    }

    var scored = candidates.map(function(t, idx){
      var k = String(t.id);
      var a = normA(t.artist);
      var tagStr = Array.isArray(t.tags) ? t.tags.join(" ") : (t.tags || "");
      var hay = ((t.title || "") + " " + (t.artist || "") + " " + (t.album || "") + " " + tagStr).toLowerCase();
      var sc = 0;
      if (likedIds[k]) sc += 8;
      if (plIds[k]) sc += 3;
      if (a && favArtists[a]) sc += Math.min(10, favArtists[a]);
      var rIdx = recentRank[k];
      if (rIdx != null){
        sc += (rIdx < 2) ? -6 : Math.max(1.5, 5 - rIdx * 0.2);
      }
      var cnt = pc[k] || 0;
      if (cnt > 0) sc += Math.min(6, Math.log2(1 + cnt) * 2);
      obArtists.forEach(function(oa){ if (oa && hay.indexOf(oa) >= 0) sc += 5; });
      obMoodWords.forEach(function(om){ if (om && hay.indexOf(om) >= 0) sc += 2; });
      var tHit = 0;
      for (var i = 0; i < timeWords.length; i++){
        if (hay.indexOf(timeWords[i]) >= 0){ tHit += 2.5; if (tHit >= 6) break; }
      }
      sc += tHit;
      if (t.official) sc += 0.5;
      return { t: t, sc: sc, idx: idx, a: a };
    });

    scored.sort(function(x, y){ return (y.sc - x.sc) || (x.idx - y.idx); });

    /* 상위 15곡 안에서 같은 가수가 2곡 넘게 몰리지 않도록 분산 */
    var out = [], deferred = [], artCnt = {};
    for (var j = 0; j < scored.length; j++){
      var item = scored[j];
      var ar = item.a || ("_" + j);
      if (out.length < 15 && (artCnt[ar] || 0) >= 2){
        deferred.push(item.t);
      } else {
        artCnt[ar] = (artCnt[ar] || 0) + 1;
        out.push(item.t);
      }
    }
    return out.concat(deferred);
  }
  function myRecoPool(){
    return buildRecoRadioPool();
  }
  function recoHeroPick(items){
    var pool = myRecoPool();
    var band = recoTimeBand();
    var d = new Date(); var seed = d.getFullYear() * 366 + Math.floor((d - new Date(d.getFullYear(), 0, 0)) / 86400000);
    if (pool.length){
      var topSlice = pool.slice(0, Math.min(15, pool.length));
      return { track: topSlice[(seed + _recoOff) % topSlice.length], fromMy: true, band: band };
    }
    var top = items && items[0];
    var cands = (items || []).filter(function(it){ return top && String(it.artist || "") !== String(top.artist || "") && it.title; });
    if (!cands.length) cands = (items || []).slice(1);
    if (!cands.length) return null;
    return { track: cands[(seed + _recoOff) % cands.length], fromMy: false, band: band };
  }
  function moodGuide(q){
    var h = String(q || "").toLowerCase();
    function has(){ for (var i = 0; i < arguments.length; i++) if (h.indexOf(arguments[i]) >= 0) return true; return false; }
    if (has("안 좋", "안좋", "우울", "슬퍼", "슬픈", "힘들", "지쳤", "지쳐", "위로", "속상", "눈물", "외로", "쓸쓸", "마음이 무거", "기운이 없")) return "지금 사용자는 기분이 안 좋아서 위로를 원해. 가사가 따뜻하고 희망을 주는 노래, 잔잔하고 마음을 편하게 하는 노래를 골라 줘. 신나거나 시끄러운 노래는 피하고, 이별 노래처럼 더 슬프게 하는 노래도 피하세요. 사용자가 이미 좋아하는 가수나 자주 듣는 노래가 있으면 그쪽을 먼저 골라 줘.";
    if (has("신나", "신나는", "텐션", "기분 좋아", "기분좋아", "신나게", "흥겨")) return "지금 사용자는 신나는 기분을 원해. 템포가 빠르고 신나게 따라 부를 수 있는 노래를 골라 줘. 잔잔하거나 우울한 노래는 피하세요.";
    if (has("집중", "공부", "잔잔", "조용", "차분")) return "지금 사용자는 집중하거나 잔잔하게 듣고 싶어해. 잔잔하고 차분한 노래를 골라 줘. 시끄럽거나 템포가 빠른 노래는 피하세요.";
    if (has("설레", "사랑", "좋아하는 사람", "썸", "고백")) return "지금 사용자는 설레거나 사랑하는 기분이야. 설레고 달콤한 사랑 노래를 골라 줘.";
    if (has("잠", "잘래", "자장가", "졸려", "불면")) return "지금 사용자는 잠들고 싶어해. 조용하고 느린 자장가 같은 노래를 골라 줘. 템포가 빠른 노래는 피하세요.";
    return "";
  }
  function aiArtistFor(t){
    try {
      var m = JSON.parse(localStorage.getItem("mw_video_artist_v1") || "{}");
      if (!m || typeof m !== "object" || Array.isArray(m)) m = {}; /* 261220-MD2346A 깨진 저장 모양은 빈 기억으로 */
      var k = String((t && (t.videoId || t.video_id)) || (t && t.id) || "");
      return (k && typeof m[k] === "string") ? m[k] : ""; /* 261220-MD2346A */
    } catch(e){ return ""; }
  }
  function saveAiArtist(t, artist){
    try {
      var m = JSON.parse(localStorage.getItem("mw_video_artist_v1") || "{}");
      if (!m || typeof m !== "object" || Array.isArray(m)) m = {}; /* 261220-MD2346A 깨진 저장 모양이어도 새로 기억해요 */
      var k = String((t && (t.videoId || t.video_id)) || (t && t.id) || "");
      if (!k || !artist) return;
      m[k] = artist;
      localStorage.setItem("mw_video_artist_v1", JSON.stringify(m));
    } catch(e){}
  }
  function aiFindArtist(t){
    if (!t) return;
    var title = String(t.raw_title || t.title || t.name || "");
    var channel = String(t.channel || "");
    toast("AI 검수로 가수를 찾는 중이에요…");
    var prompt = "이 영상 제목과 채널에서 노래를 부른 가수 이름을 찾아줘.\n제목: " + title + "\n채널: " + channel + "\n답은 가수 이름만 한 줄로 적어. 여러 명이면 쉼표로 이어서 적어. 정말 모르면 '모름'이라고만 적어. 다른 말은 쓰지 마.";
    aiPost(prompt, "fast", 200).then(function(text){
      var name = String(text || "").replace(/["'“”‘’]/g, "").replace(/^(가수\s*(이름)?\s*[:：]\s*)/, "").split("\n")[0].trim();
      if (!name || /모름/.test(name) || name.length > 40){ toast("가수를 찾지 못했어요"); return; }
      t.artist = name;
      saveAiArtist(t, name);
      toast("가수를 찾았어요: " + name);
      render();
    }).catch(function(){ toast("가수를 찾지 못했어요. 다시 눌러 주세요"); });
  }
  /* 261213 새 앨범 알림: 내 음악 가수 목록 + 서버가 매일 확인해 둔 새 앨범 */
  function myArtists(){
    var set = {}, out = [];
    function add(a){
      a = String(a || "").trim();
      if (!a || a === "가수 미상") return;
      var k = a.toLowerCase();
      if (!set[k]){ set[k] = 1; out.push(a); }
    }
    (S.playlist || []).forEach(function(t){ add(t.artist); });
    (S.liked || []).forEach(function(t){ add(t.artist); });
    (S.mylists || []).forEach(function(m){ (m.tracks || []).forEach(function(t){ add(t.artist); }); });
    return out.slice(0, 200);
  }
  function newAlbumKey(a){ return (a.artist || "") + " | " + (a.album || "") + " | " + (a.release_date || ""); }
  function newAlbumSeen(){
    try { var _s = JSON.parse(localStorage.getItem("mw_new_album_seen_v1") || "{}"); return (_s && typeof _s === "object" && !Array.isArray(_s)) ? _s : {}; } catch(e){ return {}; } /* 261220-MD2346A 본 표시 저장 모양이 깨져도 다시 먹어요 */
  }
  function newAlbumDismiss(key){
    try {
      var s = newAlbumSeen(); s[key] = 1;
      localStorage.setItem("mw_new_album_seen_v1", JSON.stringify(s));
    } catch(e){}
    render();
  }
  function newAlbumVisible(){
    var list = S.newAlbums || [];
    if (!list.length) return [];
    var mine = {};
    myArtists().forEach(function(a){ mine[a.toLowerCase()] = 1; });
    var seen = newAlbumSeen();
    return list.filter(function(a){
      if (!mine[String(a.artist || "").toLowerCase()]) return false;
      if (seen[newAlbumKey(a)]) return false;
      return true;
    }).slice(0, 5);
  }
  function newAlbumCardHtml(){
    var list = newAlbumVisible();
    if (!list.length) return "";
    return '<div class="sec-t"><span class="sec-ttl">새 앨범 나왔어요</span><span class="sec-sub">내 음악 가수의 새 앨범이에요</span></div>' +
      list.map(function(a){
        var key = newAlbumKey(a);
        var date = (typeof a.release_date === "string" ? a.release_date : "").slice(0, 10); /* 261221-MD0040A 날짜 글자만 보여요 */
        return '<div class="newalb"><button class="newalb-main" data-act="new-album-search" data-artist="' + esc(a.artist) + '" data-album="' + esc(a.album) + '">' +
          (a.artwork ? '<img src="' + esc(a.artwork) + '" alt="">' : '<span class="newalb-ic">' + IC.note + '</span>') +
          '<span class="newalb-info"><span class="newalb-t">' + esc(a.album) + '</span>' +
          '<span class="newalb-a">' + esc(a.artist) + (date ? ' · ' + esc(date) : '') /* 261221-MD0040A */ + '</span></span></button>' +
          '<button class="newalb-x" data-act="new-album-hide" data-key="' + esc(key) + '" aria-label="닫기">닫기</button></div>';
      }).join("");
  }
  function loadNewAlbums(){
    if (S._newAlbLoading) return;
    S._newAlbLoading = true;
    try {
      var today = todayStr();
      if (localStorage.getItem("mw_my_artists_sent") !== today){
        var arts = myArtists();
        if (arts.length){
          fetch(API + "/my-artists", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ artists: arts }) })
            .then(function(){ try { localStorage.setItem("mw_my_artists_sent", today); } catch(e){} })
            .catch(function(){});
        }
      }
    } catch(e){}
    var _nap = null; /* 261221-MD0021A 동기 오류여도 불러오는 중 표시가 풀려요 */
    try { _nap = fetch(API + "/new-albums", { cache: "no-store" }); } catch(e){ _nap = Promise.reject(e); }
    Promise.resolve(_nap).then(function(r){ return r.json(); }).then(function(j){ /* 261221-MD0021A */
      S._newAlbLoading = false;
      if (j && j.ok && Array.isArray(j.albums)){ S.newAlbums = j.albums; if (newAlbumVisible().length) render(); }
    }).catch(function(){ S._newAlbLoading = false; });
  }
  function mwNorm(){ try { return localStorage.getItem("mw_norm") === "1" ? "1" : "0"; } catch(e){ return "0"; } }
  function mwDlQ(){
    try { var q = localStorage.getItem("mw_dl_quality"); if (q === "src" || !q) return mwQ(); return (q === "high" || q === "normal" || q === "low") ? q : mwQ(); } catch(e){ return mwQ(); }
  }
  function mwQS(){ var s = "&q=" + mwQ(); if (mwNorm() === "1") s += "&norm=1"; return s; }
  function mwDlQS(){ var s = "&q=" + mwDlQ(); if (mwNorm() === "1") s += "&norm=1"; return s; }
  /* 다음 곡은 미리 만들어 둬요 (음질을 낮춰도 첫 소리가 늦지 않게) */
  function mwWarmTrack(t){
    try {
      if (!t || t.id == null) return;
      var _wid = String(t.id);
      if (/^[hc]\d+$/i.test(_wid)) return; /* 261217-52: 차트/홈 자리표시자 id(h1~h100, c1~c100)는 미리 받기 건너뜀 */
      fetch(API + "/stream?id=" + encodeURIComponent(_wid) + mwQS() + "&warm=1", { cache: "no-store" }).catch(function(){});
    } catch(e){}
  }
  function mwWarmNext(){
    try {
      if (!S || !S.queue || !S.queue.length) return;
      var base = (typeof S.qidx === "number" ? S.qidx : 0);
      if (base - 1 >= 0){ mwWarmTrack(S.queue[base - 1]); mwWarmMeta(S.queue[base - 1]); }
      for (var k = 1; k <= 5; k++){
        var i = base + k;
        if (i >= S.queue.length) break;
        mwWarmTrack(S.queue[i]);
        mwWarmMeta(S.queue[i]);
      }
    } catch(e){}
  }
  /* 261213: 넘길 때 바로 나오게 — 앞뒤 곡의 유튜브 받기를 미리 시작해요 (집 서버에서 받아 둬요) */
  function mwWarmNeighbors(){
    try {
      if (localStorage.getItem("mw_prefetch_on") === "0") return;
      if (!S || !S.queue || !S.queue.length) return;
      var base = (typeof S.qidx === "number" ? S.qidx : 0);
      [base - 1, base + 1, base + 2, base + 3].forEach(function(i){
        if (i < 0 || i >= S.queue.length) return;
        var t = S.queue[i];
        if (!t) return;
        if (t.chart){ resolveChart(t, function(resolved){ if (resolved && resolved.videoId) fetch(API + "/yt-save?id=" + encodeURIComponent(resolved.videoId)).catch(function(){}); }); }
        else if (t.videoId || t.video_id){ fetch(API + "/yt-save?id=" + encodeURIComponent(t.videoId || t.video_id)).catch(function(){}); }
        else if (t.isYt){ var vid = String(t.id || "").replace(/^yt:/, ""); if (vid) fetch(API + "/yt-save?id=" + encodeURIComponent(vid)).catch(function(){}); }
      });
    } catch(e){}
  }
  /* 261213: 다음 곡 사진도 미리 받아 둬요 (누르면 바로 나와요) */
  function mwWarmMeta(t){
    try {
      if (!t || !t.thumb) return;
      var im = new Image(); im.src = t.thumb;
    } catch(e){}
  }
  var CHART_API = "/music-app/api/chart";
  var COVER_API = "/music-app/api/cover";
  var aud = document.getElementById("aud");
  var audEl = aud;
  var audB = document.getElementById("audB");
  var FADE_MS = (function(){ var v = 0; try { v = +localStorage.getItem("mw_xfade_ms"); } catch(e){} return (v === 1000 || v === 3000 || v === 5000) ? v : 2000; })(), fadeTimer = null;
  /* 화면·소리 엇갈림 고치기: 이어듣기(크로스페이드)가 끊기면 옛날 곡이 계속 틀어져요.
     새 곡을 틀기 전에 끊긴 이어듣기를 끝내고 옛날 소리를 멈춰요. */
  var _fadeId = 0, _fadeFrom = null;
  function abortFade(){
    _fadeId++;
    try { clearInterval(fadeTimer); } catch(e){}
    fadeTimer = null;
    if (_fadeFrom){
      try { _fadeFrom.pause(); } catch(e){}
      try { _fadeFrom.volume = S.vol; } catch(e){}
      _fadeFrom = null;
    }
  }
  function otherAud(){ return aud === audEl ? audB : audEl; }
  function applyRate(){ try { audEl.playbackRate = S.rate; audB.playbackRate = S.rate; } catch(e){} try { if (S.yt && S.yt.player && S.yt.player.setPlaybackRate) S.yt.player.setPlaybackRate(S.rate); } catch(e){} }
  /* AP048: 이모지 대신 쓰는 1.5px 모노크롬 SVG 아이콘 */
  var IC = {
    spark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M18.5 15.3l.7 1.9 1.9.7-1.9.7-.7 1.9-.7-1.9-1.9-.7 1.9-.7z"/></svg>',
    chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 15a3 3 0 0 1-3 3H9l-4 3V6a3 3 0 0 1 3-3h9a3 3 0 0 1 3 3z"/></svg>',
    heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20s-7-4.4-7-9a4 4 0 0 1 7-2.6A4 4 0 0 1 19 11c0 4.6-7 9-7 9z"/></svg>',
    heartOff: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.75"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>',
    heartOn: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" fill="currentColor" stroke="currentColor" stroke-width="0.7"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>',
    plistOff: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.75"><path d="M4 6.5h8"/><path d="M4 11.5h6.5"/><path d="M4 16.5h8"/><path d="M17.5 5.2v6"/><path d="M14.5 8.2h6"/></svg>',
    plistOn: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><g fill="currentColor" stroke="none"><rect x="3.4" y="5" width="9.6" height="2.5" rx="1.25"/><rect x="3.4" y="10.75" width="7.2" height="2.5" rx="1.25"/><rect x="3.4" y="16.5" width="9.6" height="2.5" rx="1.25"/></g><path d="M14.4 12.4l2.4 2.4 4.4-4.9" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
    play: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13c0 .8.9 1.3 1.6.9l10.2-6.5c.6-.4.6-1.4 0-1.8L9.6 4.6c-.7-.4-1.6.1-1.6.9z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6.5" y="5" width="3.6" height="14" rx="1.2"/><rect x="13.9" y="5" width="3.6" height="14" rx="1.2"/></svg>',
    prev: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="5.5" y="5" width="2.4" height="14" rx="1"/><path d="M19.5 6.1v11.8c0 .8-.9 1.3-1.6.9L8.6 12.9c-.6-.4-.6-1.4 0-1.8l9.3-5.9c.7-.4 1.6.1 1.6.9z"/></svg>',
    next: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="16.1" y="5" width="2.4" height="14" rx="1"/><path d="M4.5 6.1v11.8c0 .8.9 1.3 1.6.9l9.3-5.9c.6-.4.6-1.4 0-1.8l-9.3-5.9c-.7-.4-1.6.1-1.6.9z"/></svg>',
    shuffle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 3h5v5"/><path d="M4 20L21 3"/><path d="M21 16v5h-5"/><path d="M15 15l6 6"/><path d="M4 4l5 5"/></svg>',
    repeat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17 1l4 4-4 4"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><path d="M7 23l-4-4 4-4"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>',
    repeat1: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17 1l4 4-4 4"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><path d="M7 23l-4-4 4-4"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/><text x="12" y="16.5" font-size="9" font-weight="700" text-anchor="middle" fill="currentColor" stroke="none">1</text></svg>',
    timer: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="13" r="8"/><path d="M12 9.5V13l2.5 1.5"/><path d="M9.5 2.5h5"/></svg>',
    share: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4"/><path d="M15.4 6.5l-6.8 4"/></svg>',
    queue: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1" fill="currentColor" stroke="none"/><circle cx="4.5" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="4.5" cy="18" r="1" fill="currentColor" stroke="none"/></svg>',
    note: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>',
    sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12.5A8.5 8.5 0 1 1 11.5 4a7 7 0 0 0 8.5 8.5z"/></svg>',
    auto: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor" stroke="none"/></svg>',
    link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/></svg>',
    up: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 15l6-6 6 6"/></svg>',
    down: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    dots: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>',
    download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"/><path d="M7.5 10.5L12 15l4.5-4.5"/><path d="M4 19h16"/></svg>',
    phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/></svg>',
    dl: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.75"><path d="M12 3.8v10.4"/><path d="M7.4 9.8 12 14.4l4.6-4.6"/><path d="M4.8 19.2h14.4"/></svg>',
    dlDone: '<svg viewBox="0 0 24 24" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4"><circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.6 2.6L16 9.5"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16"/><path d="M9 7V5.5h6V7"/><path d="M6 7l1 12h10l1-12"/><path d="M10 11v5M14 11v5"/></svg>'
  };


  function todayStr(d){
    d = d || new Date();
    var m = d.getMonth() + 1, day = d.getDate();
    return d.getFullYear() + "" + (m < 10 ? "0" : "") + m + (day < 10 ? "0" : "") + day;
  }
  function dateLabel(ds){
    var y = +ds.slice(0,4), m = +ds.slice(4,6), d = +ds.slice(6,8);
    var dt = new Date(y, m - 1, d);
    var wd = ["일","월","화","수","목","금","토"][dt.getDay()];
    return m + "월 " + d + "일 " + wd + "요일";
  }
  function shortLabel(ds){
    var y = +ds.slice(0,4), m = +ds.slice(4,6), d = +ds.slice(6,8);
    var dt = new Date(y, m - 1, d);
    var wd = ["일","월","화","수","목","금","토"][dt.getDay()];
    return m + "월 " + d + "일 (" + wd + ")";
  }
  /* 261212-281: 차트 날짜에 연도를 같이 보여 줘요 (예: 2023년 3월 16일 (목)) */
  function wdOf(ds){
    return ["일","월","화","수","목","금","토"][new Date(+ds.slice(0,4), +ds.slice(4,6) - 1, +ds.slice(6,8)).getDay()];
  }
  function yearShort(ds){
    return (+ds.slice(0,4)) + "년 " + (+ds.slice(4,6)) + "월 " + (+ds.slice(6,8)) + "일 (" + wdOf(ds) + ")";
  }
  function yearFull(ds){
    return (+ds.slice(0,4)) + "년 " + (+ds.slice(4,6)) + "월 " + (+ds.slice(6,8)) + "일 " + wdOf(ds) + "요일";
  }
  function shiftDate(ds, n){
    var dt = new Date(+ds.slice(0,4), +ds.slice(4,6) - 1, +ds.slice(6,8) + n);
    return todayStr(dt);
  }

  /* AP053: 고른 날짜를 URL·저장소에 함께 남겨 새로고침·공유·뒤로가기에도 그 날짜가 유지돼요 */
  function calendarDateStr(ds){
    if (!ds || !/^\d{8}$/.test(ds)) return false;
    var y=+ds.slice(0,4), m=+ds.slice(4,6), d=+ds.slice(6,8), dt=new Date(y,m-1,d);
    return dt.getFullYear()===y && dt.getMonth()===m-1 && dt.getDate()===d;
  }
  function validDateStr(ds){
    return calendarDateStr(ds) && ds >= srcMin() && ds <= todayStr();
  }
  function dateFromUrl(){
    try {
      var q = (new URLSearchParams(location.search)).get("date") || "";
      q = q.replace(/[^0-9]/g, "");
      if (validDateStr(q)) return q;
      var m = (location.hash || "").match(/(?:^#|&)date=(\d{8})/);
      if (m && validDateStr(m[1])) return m[1];
    } catch(e){}
    return "";
  }
  function dateFromStore(){
    try {
      var d = localStorage.getItem("mw_chart_date");
      if (validDateStr(d)) return d;
    } catch(e){}
    return "";
  }
  function syncDateUrl(ds){
    try {
      var u = new URL(location.href);
      if (ds && ds !== todayStr()) u.searchParams.set("date", ds);
      else u.searchParams.delete("date");
      if (curSrc() !== "melon") u.searchParams.set("src", curSrc());
      else u.searchParams.delete("src");
      var h = (location.hash || "").replace(/(?:^#|&)date=\d{8}/, "");
      if (h === "#") h = "";
      var next = u.pathname + (u.search || "") + h;
      if (next !== location.pathname + location.search + location.hash) history.replaceState(null, "", next);
    } catch(e){}
  }

  /* 빌보드·벅스·멜론: 차트마다 볼 수 있는 날짜가 달라요 (멜론 오늘만, 벅스 2006-10-01부터, 빌보드 1958-08-04부터) */
  var CHART_SRC = { melon: { label: "멜론" }, bugs: { label: "벅스" }, billboard: { label: "빌보드" } };
  var BILLBOARD_API = "/music-app/api/chart/billboard";
  function srcFromUrl(){
    try {
      var q = (new URLSearchParams(location.search)).get("src") || "";
      if (CHART_SRC[q]) return q;
      var m = (location.hash || "").match(/(?:^#|&)src=(melon|bugs|billboard)/);
      if (m) return m[1];
    } catch(e){}
    return "";
  }
  function srcFromStore(){
    var u = srcFromUrl(); if (u) return u;
    try { var v = localStorage.getItem("mw_chart_src"); if (CHART_SRC[v]) return v; } catch(e){}
    return "melon";
  }
  function curSrc(){ return (typeof S !== "undefined" && S && S.chartSrc) ? S.chartSrc : srcFromStore(); }
  function srcMin(src){ src = src || curSrc(); if (src === "melon") return "20181201"; if (src === "bugs") return "20061001"; return "19580804"; }
  function srcLabel(src){ return CHART_SRC[src || curSrc()].label; }
  function isoDate(ds){ return ds.slice(0,4) + "-" + ds.slice(4,6) + "-" + ds.slice(6,8); }
  function chartYearOptions(){
    var cy = +todayStr().slice(0,4), y = +String(S.chartDate).slice(0,4), o = "";
    for (var yy = 1958; yy <= cy; yy++) o += '<option value="' + yy + '"' + (yy === y ? ' selected' : '') + '>' + yy + '년</option>';
/* @@MW-SLICE-END@@ */
/* --- 원문 3588-3622행: // ---------- 공통: 화면 그리기 마무리 ----------  --- */
      }
      html += searchBlockHtml();
    } else if (S.tab === "chart"){
      loadPastNo1();
      /* AP064: 날짜 칸이 눌려서 '12/1(' 처럼 잘리던 문제 → 날짜는 혼자 한 줄에서 넓게, 빠른 이동 버튼은 아래 줄로 모아요 */
      html += '<div class="chips">' +
        ['melon','bugs','billboard'].map(function(k){
          return '<button class="chip' + (curSrc() === k ? ' on' : '') + '" data-act="chart-src" data-src="' + k + '">' + (k === 'billboard' ? '빌보드 Hot 100' : CHART_SRC[k].label) + '</button>';
        }).join("") + '</div>';
      /* 261212-309: 멜론은 오늘 차트만 볼 수 있어요 — 어제/내일 버튼을 눌리지 않게 하고 이유를 버튼에 써요 */
      var _melonOnly = (curSrc() === "melon");
      html += '<div class="date-nav"><button data-act="chart-prev"' + (_melonOnly ? ' disabled title="멜론은 오늘 차트만 볼 수 있어요"' : '') + '>' + ('‹ 어제') + '</button>' +
        '<select id="chartYear" aria-label="연도">' + chartYearOptions() + '</select>' +
        '<input type="date" id="chartDate" value="' + isoDate(S.chartDate) + '" min="' + isoDate(srcMin()) + '" max="' + isoDate(todayStr()) + '">' +
        '<button data-act="chart-next"' + (_melonOnly ? ' disabled title="멜론은 오늘 차트만 볼 수 있어요"' : '') + '>내일 ›</button></div>' +
      (_melonOnly ? '<div class="melon-date-hint" style="font-size:12px;opacity:.75;margin:4px 0 6px;text-align:center;">멜론은 오늘 차트만 제공해요 · 과거 차트는 벅스·빌보드에서 볼 수 있어요</div>' : '') +
      /* 261223-MUSIC-013: 멜론은 오늘 차트만 볼 수 있으니 과거 바로가기(저번주·저번달·작년)를 잠근다 */
      '<div class="jump-row"><button data-act="chart-today">오늘</button>' +
      '<button data-act="chart-lastweek"' + (_melonOnly ? ' disabled title="멜론은 오늘 차트만 볼 수 있어요"' : '') + '>저번주</button>' +
      '<button data-act="chart-lastmonth"' + (_melonOnly ? ' disabled title="멜론은 오늘 차트만 볼 수 있어요"' : '') + '>저번달</button>' +
      '<button data-act="chart-lastyear"' + (_melonOnly ? ' disabled title="멜론은 오늘 차트만 볼 수 있어요"' : '') + '>작년</button>' +
      '<button data-act="chart-memory">추억의 차트</button></div>' +
      '<div class="warmline" id="warmLine"></div>';
      html += pastNo1Html();
      if (S.chartLoading){
        html += '<div class="empty"><span class="spin"></span> ' + esc(dateLabel(S.chartDate)) + ' 차트를 가져오는 중이에요…' + (S.chartSlow ? '<span style="display:block;margin-top:6px;font-size:13px;opacity:.75">조금 오래 걸리고 있어요. 금방 가져올게요.</span>' : '') + '</div>';
      } else if (S.chartItems.length){
        html += '<div class="sec-t chart-head"><div class="hd-row"><span class="hd-t">' + (S.chartSource === 'billboard' ? '주간 차트 TOP ' : '일간 차트 TOP ') + S.chartItems.length + '</span>' +
          '<span class="sec-act"><button class="mini-btn" data-act="shuffle-chart">' + IC.shuffle + ' 셔플</button>' +
          '<button class="mini-btn hot" data-act="play-chart-all">전체 듣기</button></span></div>' +
          '<div class="hd-sub">' + esc(chartHeadLabel()) + (S.rankPrev ? ' · 어제 대비 ▲▼' : '') + (S.chartStale ? ' · 최신 자료를 불러올 수 없어 마지막 저장 데이터를 보여드려요' : '') + (S.chartOld ? ' · 차트가 오래됐어요 (' + (Math.max(S.chartOld.unchanged_days || 0, S.chartOld.days_old || 0) || 2) + '일째 그대로예요)' : '') + '</div></div><div class="list">' +
          S.chartItems.map(function(it){
            return trackRow({ id: "c" + it.rank, chart: true, rank: it.rank, title: it.title, artist: it.artist, thumb: it.img, official: it.official, tags: it.tags }, { rank: it.rank, delta: rankDeltaHtml(it) });
          }).join("") + '</div>';
      } else if (S.chartNoData){
        html += '<div class="empty"><b>자료 없음</b><br>' + esc(srcLabel() + "는 " + fullDateLabel(srcMin()) + "부터 볼 수 있어요.") + '</div>';
      } else {
/* @@MW-SLICE-END@@ */
/* --- 원문 8548-8870행: // ---------- 공통: 클릭 처리 이어짐 ----------  --- */
    if (act === "dl"){ dlTrack(t); return; }
    if (act === "trk-del"){ deleteServerTrack(t.id); return; }
    if (act === "play") playTrack(t);
    else if (act === "qnext") queueNext(t);
    else if (act === "qend") queueAdd(t);
    else if (act === "pl"){
      if (S.playlist.some(function(x){ return String(x.id) === String(t.id); })){
        S.playlist = S.playlist.filter(function(x){ return String(x.id) !== String(t.id); });
        savePl(); render(); toast("목록에서 뺐어요");
      } else { S.playlist.unshift(t); savePl(); toast("내 플리에 담았어요"); render(); }
    } else if (act === "mypl"){ myListAddTo(t); }
    else if (act === "ai-artist"){ aiFindArtist(t); }
  };

  $("tabbar").onclick = function(e){
    var b = e.target.closest("button[data-tab]"); if (!b) return;
    /* 261219-META5: 탭바 직접 눌러도 열린 창 닫기 (switchTab 안 거치는 길) */
    try { if (typeof closeArtist === "function") closeArtist(); } catch(err){}
    try { if (typeof closeBracket === "function") closeBracket(); } catch(err){}
    try { if (typeof closeVidFilter === "function") closeVidFilter(); } catch(err){}
    try { var _bp = document.getElementById("mwBingePop"); if (_bp) _bp.remove(); var _pt = document.getElementById("pthemePop"); if (_pt) _pt.classList.remove("open"); } catch(err){}
    document.querySelectorAll("#tabbar button").forEach(function(x){ x.classList.toggle("on", x === b); });
    S.tab = b.dataset.tab;
    if (S.tab === "chart" && !S.chartItems.length && !S.chartLoading) loadChart(S.chartDate);
    render();
    scrollTop0();
  };

  /* AP081: 탐색 가수 칸에서 엔터로 찾기 */
  $("view").addEventListener("keydown", function(e){
    if (e.target && e.target.id === "exArtistInput" && e.key === "Enter"){ e.preventDefault(); exArtistSearch(); }
  });

  /* AP079: AI 입력칸에 쓰던 말은 다시 그려도 남아 있게 */
  $("view").addEventListener("input", function(e){
    var t = e.target;
    if (!t || !t.id) return;
    if (t.id === "djInput") S.aiDjQ = t.value;
    else if (t.id === "chatInput") S.aiChatQ = t.value;
    else if (t.id === "exArtistInput") S.exArtistQ = t.value;
  });

  var lastQ = "";
  $("searchForm").onsubmit = function(e){
    e.preventDefault();
    var q = $("qInput").value.trim(); if (!q) return;
    lastQ = q;
    S.tab = "search";
    doSearch(q, 0);
    scrollTop0();
  };

  function listById(id){
    if (id === "recent") return S.recentTracks;
    if (id === "top5") return topPlayed(5);
    if (id === "playlist") return S.playlist;
    if (id === "liked") return S.liked;
    if (id === "youtube") return (typeof adminMode === "function" && adminMode()) ? S.data.youtube : buildRecoRadioPool();
    if (id === "upload") return S.data.upload;
    if (id === "nas") return adminMode() ? S.data.nas : [];
    if (id === "chartpool") return S.data.chart;
    if (id === "search") return S.searchRes.map(function(t){
      var vid = (t.videoId || t.video_id || "");
      if (vid) return { id: "yt:" + vid, videoId: vid,
        title: t.title, artist: t.channel, duration: t.duration, thumb: t.thumb, isYt: true };
      return { id: t.id, title: t.title, artist: t.artist || t.channel, duration: t.duration, thumb: t.thumb };
    });
    return [];
  }

  /* 빨리 가기 버튼: 누르면 바로 알려주고, 이미 그 날짜면 알려줘요 */
  function jumpChart(act){
    var target = null;
    if (act === "chart-today") target = todayStr();
    else if (act === "chart-lastweek") target = shiftDate(S.chartDate, -7);
    else if (act === "chart-lastmonth") target = shiftMonth(S.chartDate, -1);
    else if (act === "chart-lastyear") target = shiftYear(S.chartDate, -1);
    else if (act === "chart-memory"){
      if (curSrc() === "melon"){ target = todayStr(); }
      else {
        var _mn = srcMin();
        var start = new Date(+_mn.slice(0,4), +_mn.slice(4,6) - 1, +_mn.slice(6,8)).getTime();
        var end = new Date().getTime() - 86400000;
        var rnd = new Date(start + Math.floor(Math.random() * (end - start)));
        target = todayStr(rnd);
      }
    }
    if (!target) return;
    /* 261212-309: 멜론은 오늘 차트만 볼 수 있어요 */
    /* 261223-MUSIC-013: 잠긴 과거 바로가기를 코드로 눌러도 가지 않게 안내하고 멈춘다 */
    if (curSrc() === "melon" && act !== "chart-today" && act !== "chart-memory"){
      toast("멜론은 오늘 차트만 볼 수 있어요 · 과거 차트는 벅스·빌보드에서 볼 수 있어요");
      return;
    }
    
    /* 기간보다 이전이면 지금 차트의 제일 처음 날짜로 가요 */
    if (target < srcMin()) target = srcMin();
    if (target === S.chartDate){ toast("이미 " + dateLabel(target) + " 차트예요"); return; }
    toast(dateLabel(target) + " 차트로 가요");
    loadChart(target);
  }

  $("view").onclick = function(e){
    var b = e.target.closest("button[data-act]");
    if (!b){
      var meta = e.target.closest(".row .meta");
      if (meta){
        var rowEl = meta.closest(".row");
        var rid = rowEl && rowEl.dataset.id;
        var rt = rid && findTrack(rid);
        if (rt){
          if (S.cur && String(S.cur.id) === String(rt.id)){ $("full").classList.add("open"); fullPushHist(); }
          else playTrack(rt);
        }
      }
      return;
    }
    var act = b.dataset.act, id = b.dataset.id;
    if (act === "rail-prev" || act === "rail-next"){
      var _w = b.closest(".rail-wrap"), _r = _w && _w.querySelector(".rail");
      if (_r){ var _s = Math.max(200, _r.clientWidth * 0.8); _r.scrollBy({left: (act === "rail-next" ? _s : -_s), behavior: "smooth"}); }
      return;
    }
    if (act === "ver-pick"){ if (typeof pickSearchVersion === "function") pickSearchVersion(b.dataset.rep || "", b.dataset.vid || ""); return; }
    if (act === "trk-del"){ deleteServerTrack(id); return; }
    if (act === "dl"){ dlTrack(findTrack(id)); return; }
    if (act === "artist-open"){ openArtist(id, b.dataset.q || ""); return; }
    if (act === "play-time-mix"){
      var band = b.dataset.band || "day";
      var tm = (typeof buildTimeMixes === "function") ? (buildTimeMixes()[band] || []) : [];
      if (!tm.length){ toast("이 시간대에 들을 곡을 불러오는 중이에요"); return; }
      var stm = shuffled(tm);
      playTrack(stm[0], stm);
      toast((band === "morning" ? "아침" : band === "night" ? "밤" : "낮") + " 믹스를 시작했어요");
      return;
    }
    if (act === "ex-play-trending"){
      var trList = (typeof exploreTrendingTracks === "function") ? exploreTrendingTracks() : [];
      if (!trList.length){ toast("급상승 곡을 불러오는 중이에요"); return; }
      playTrack(trList[0], trList);
      toast("실시간 급상승 곡을 재생해요");
      return;
    }
    if (act === "ex-play-latest"){
      var ltList = (typeof exploreLatestTracks === "function") ? exploreLatestTracks().filter(function(x){ return !x._isAlbum; }) : [];
      if (!ltList.length){ toast("최신 곡을 불러오는 중이에요"); return; }
      playTrack(ltList[0], ltList);
      toast("최신곡 묶음을 재생해요");
      return;
    }
    if (act === "search-nl-chip"){
      var nq = b.dataset.q || "";
      if (nq === "__LYR_FIND__"){ if (typeof lyrFindOpen === "function") lyrFindOpen(); return; }
      var qIn = $("qInput"); if (qIn) qIn.value = nq;
      if (typeof doSearch === "function") doSearch(nq);
      return;
    }
    if (act === "player-artist-go" || act === "player-album-go"){
      handlePlayerJump(act);
      return;
    }
    if (act === "ex-artist-go"){ exArtistSearch(); return; }
    if (act === "ex-roulette"){ exRoulette(); return; }
    if (act === "ex-blind-mode"){ S.exBlindMode = b.getAttribute("data-mode") || "normal"; render(); return; }
    if (act === "ex-blind-cat"){ S.exBlindCat = b.getAttribute("data-cat") || "random"; if (S.exBlindCat === "random") S.exBlindCatVal = ""; render(); return; }
    if (act === "ex-blind-catval"){ S.exBlindCatVal = b.getAttribute("data-val") || ""; render(); return; }
    if (act === "ex-blind-level"){ var _blv = String(b.getAttribute("data-level") || "").trim(); _blindSetLevel(/^[1-9]\d*$/.test(_blv) ? Number(_blv) : 3); render(); return; } /* 261221-MD0068B */
    if (act === "ex-blind-ai"){ blindAiReview(); return; }
    if (act === "ex-blind-theme"){ S.exBlindTheme = b.getAttribute("data-theme") || "all"; render(); return; }
    if (act === "ex-blind-artist-go"){ exBlindStartArtist(); return; }
    if (act === "ex-blind-start"){ exBlindStart(); return; }
    if (act === "ex-blind-pick"){ var _bix = String(b.getAttribute("data-idx") || "").trim(); if (/^\d+$/.test(_bix)) exBlindPick(Number(_bix)); return; } /* 261221-MD0068B */
    if (act === "ex-blind-submit"){ exBlindSubmitInput(); return; }
    if (act === "ex-blind-hint-ch"){ exBlindHint("ch"); return; }
    if (act === "ex-blind-hint-ar"){ exBlindHint("ar"); return; }
    if (act === "ex-blind-hint-5s"){ exBlindHint("5s"); return; }
    if (act === "ex-blind-reveal"){ exBlindReveal(); return; }
    if (act === "ex-blind-stop"){ exBlindStop(); return; }
    if (act === "ex-blind-next"){ exBlindNext(); return; }
    if (act === "ex-wc-theme"){ S.exWcTheme = b.getAttribute("data-theme") || "all"; render(); return; }
    if (act === "ex-wc-size"){ var _wcs = String(b.getAttribute("data-size") || "").trim(); S.exWcSize = /^[1-9]\d*$/.test(_wcs) ? Number(_wcs) : 16; render(); return; } /* 261221-MD0068B */
    if (act === "ex-wc-level"){ var _wlv = String(b.getAttribute("data-level") || "").trim(); _wcSetLevel(/^[1-9]\d*$/.test(_wlv) ? Number(_wlv) : 3); render(); return; } /* 261221-MD0068B */
    if (act === "ex-wc-ai"){ wcAiReview(); return; }
    if (act === "ex-wc-start"){ exWcStart(); return; }
    if (act === "ex-wc-preview"){ var _wpx = String(b.getAttribute("data-idx") || "").trim(); if (/^\d+$/.test(_wpx)) exWcPreview(Number(_wpx)); return; } /* 261221-MD0068B */
    if (act === "ex-wc-pick"){ var _wkx = String(b.getAttribute("data-idx") || "").trim(); if (/^\d+$/.test(_wkx)) exWcPick(Number(_wkx)); return; } /* 261221-MD0068B */
    if (act === "ex-wc-stop"){ exWcStop(); return; }
    if (act === "ex-wc-share"){ exWcShare(); return; }
    if (act === "ex-wc-play-win"){ if (S.exWc && S.exWc.winner) playTrack(S.exWc.winner); return; }
    if (act === "lyr-find-open"){ lyrFindOpen(); return; }
    if (act === "lyr-find-close"){ lyrFindClose(); return; }
    if (act === "lyr-info-close"){ lyrInfoClose(); return; }
    if (act === "lyr-saved-play" || act === "lyr-saved-del"){ var _ls = (typeof b.dataset.idx === "string") ? b.dataset.idx.trim() : ""; if (/^\d+$/.test(_ls)){ if (act === "lyr-saved-play") lyrSavedPlay(Number(_ls)); else lyrSavedDel(Number(_ls)); } return; } /* 261221-MD0065A 빈 버튼값이 0번으로 둔갑해 첫 저장 가사가 재생·삭제되던 것 방지 */
    if (act === "mypl-new"){ openMyplSheet("new", ""); return; }
    if (act === "mypl-rename"){ openMyplSheet("rename", b.dataset.list || ""); return; }
    if (act === "mypl-listup" || act === "mypl-listdown"){
      var _li = -1;
      (S.mylists||[]).forEach(function(x,ix){ if (String(x.id)===String(b.dataset.list)) _li = ix; });
      var _lj = (act === "mypl-listup") ? _li-1 : _li+1;
      if (_li >= 0 && _lj >= 0 && _lj < S.mylists.length){
        var _tmp = S.mylists[_li]; S.mylists[_li] = S.mylists[_lj]; S.mylists[_lj] = _tmp;
        saveMyLists(); render(); toast("순서를 바꿔어요");
      }
      return;
    }
    if (act === "mypl-playall"){ var LL = myListById(b.dataset.list); if (LL && LL.tracks.length) playTrack(LL.tracks[0], LL.tracks.slice()); return; }
    if (act === "mypl-dellist"){ S.mylists = S.mylists.filter(function(x){ return String(x.id)!==String(b.dataset.list); }); saveMyLists(); render(); toast("목록을 지웠어요"); return; }
    if (act === "mypl-play"){ var L2 = myListById(b.dataset.list); var _s2 = (typeof b.dataset.i === "string") ? b.dataset.i.trim() : ""; var i2 = /^\d+$/.test(_s2) ? Number(_s2) : -1; if (L2 && i2 >= 0 && i2 < L2.tracks.length && L2.tracks[i2]) playTrack(L2.tracks[i2], L2.tracks.slice()); return; } /* 261221-MD0063A 버튼 순번은 온전한 숫자만 */
    if (act === "mypl-rm"){ var L3 = myListById(b.dataset.list); var _s3 = (typeof b.dataset.i === "string") ? b.dataset.i.trim() : ""; var i3 = /^\d+$/.test(_s3) ? Number(_s3) : -1; if (L3 && i3 >= 0 && i3 < L3.tracks.length){ L3.tracks.splice(i3,1); saveMyLists(); render(); } return; } /* 261221-MD0063A 빈값·음수면 첫 곡·마지막 곡이 지워지던 것 방지 */
    if (act === "mypl-up" || act === "mypl-down"){ var L4 = myListById(b.dataset.list); var _s4 = (typeof b.dataset.i === "string") ? b.dataset.i.trim() : ""; var i4 = /^\d+$/.test(_s4) ? Number(_s4) : -1; if (L4 && i4 >= 0 && i4 < L4.tracks.length){ /* 261221-MD0063A */ var j4 = act==="mypl-up" ? i4-1 : i4+1; if (j4>=0 && j4<L4.tracks.length){ var tmp=L4.tracks[i4]; L4.tracks[i4]=L4.tracks[j4]; L4.tracks[j4]=tmp; saveMyLists(); render(); } } return; }
    if (act === "tab-ai"){ switchTab("ai"); return; }
        if (act === "video-section"){
      var _sec = b.dataset.sec || "";
      S.videoShow = 60; S.videoArtistFilter = ""; S.videoSeason = ""; S.videoSong = ""; S.videoHome = false;
      if (_sec === "views10m"){ S.videoSpecial = "views10m"; }
      else if (_sec === "concert"){ S.videoSpecial = "concert"; }
      else if (_sec === "smtm-top"){ try { localStorage.setItem("mw_video_kindtab", "smtm"); } catch(e){} S.videoSpecial = ""; }
      else if (_sec === "killing-top"){ try { localStorage.setItem("mw_video_kindtab", "killing"); } catch(e){} S.videoSpecial = ""; }
      else if (_sec === "fancam-top"){ try { localStorage.setItem("mw_video_kindtab", "fancam"); } catch(e){} S.videoSpecial = ""; }
      else if (_sec === "prog"){ try { localStorage.setItem("mw_video_prog", b.dataset.val || "all"); } catch(e){} S.videoSpecial = ""; }
      else if (_sec === "agency"){ S.videoAgencyFilter = b.dataset.val || ""; S.videoSpecial = ""; }
      else { S.videoSpecial = ""; }
      render(); return;
    }
    if (act === "video-home"){
      S.videoHome = true; S.videoSpecial = ""; S.videoAgencyFilter = ""; S.videoArtistFilter = ""; S.videoStageType = ""; S.videoSeason = ""; S.videoSong = "";
      try { localStorage.setItem("mw_video_prog", "all"); } catch(e){}
      render(); return;
    }
    if (act === "video-stagetype"){
      S.videoStageType = b.dataset.type || ""; S.videoShow = 60; S.videoHome = false; render(); return;
    }
    if (act === "voice-search"){
      voiceSearch(b.dataset.target || "qInput", b); return;
    }

    if (act === "video-kind"){ S.videoSpecial = ""; S.videoHome = true;  S.videoShow = 60; try { localStorage.setItem("mw_video_kind", b.dataset.kind === "stage" ? "stage" : "mv"); } catch(e){} render(); return; }
    if (act === "video-prog"){ S.videoHome = false;  S.videoShow = 60; try { localStorage.setItem("mw_video_prog", b.dataset.prog || "all"); } catch(e){} render(); return; }
    if (act === "video-sort"){ S.videoShow = 60; try { localStorage.setItem("mw_video_sort", b.dataset.sort || "views"); } catch(e){} render(); return; }
    if (act === "video-artist"){ S.videoHome = false;  S.videoShow = 60; S.videoArtistFilter = b.dataset.artist || ""; render(); return; }
    if (act === "video-agency"){ S.videoHome = false;  S.videoShow = 60; S.videoAgencyFilter = b.dataset.agency || ""; S.videoArtistFilter = ""; render(); return; }
    if (act === "video-program"){ S.videoHome = false; S.videoShow = 60; S.videoProgramFilter = b.dataset.prog || ""; S.videoArtistFilter = ""; render(); return; }
    if (act === "video-compare"){ S.videoCompareKey = (S.videoCompareKey === b.dataset.key) ? "" : (b.dataset.key || ""); render(); return; }
    if (act === "video-pick"){
      /* 261216-63: 1클릭 영상 교체 — 고른 영상을 이 곡의 대표로 기억해요 */
      var _pk = b.dataset.key || "", _pid = b.dataset.id || "";
      var _pv = _pid.indexOf("yt:") === 0 ? _pid.slice(3) : _pid;
      vidPickSet(_pk, _pv);
      var _found = null;
      try { _found = findTrack(_pid); } catch(e){}
      if (_found){ var _vd = videoDisplay(_found); toast((_vd.song || "이 곡") + " · 이 영상으로 바꿨어요"); }
      else toast("이 영상으로 바꿨어요");
      render(); return;
    }
    if (act === "video-bracket"){ openBracket(b.dataset.prog || "", b.dataset.season || ""); return; }
    if (act === "video-bracket-close"){ closeBracket(); return; }
    if (act === "video-more"){ S.videoShow = Math.max(60, +(S.videoShow || 60) || 60) + 60; render(); return; }
  if (act === "video-kindtab"){ S.videoShow = 60; S.videoSeason = ""; S.videoSong = ""; S.videoSpecial = ""; var _kd = b.dataset.kind === "stage" ? "stage" : "mv"; try { localStorage.setItem("mw_video_kindtab", _kd); } catch(e){} render(); return; }
    if (act === "video-binge"){ openBinge(b.dataset.prog || "쇼미더머니", b.dataset.season || ""); return; }
    if (act === "video-season"){ S.videoSeason = b.dataset.season || ""; S.videoShow = 60; S.videoHome = false; try { localStorage.setItem("mw_video_kindtab", "smtm"); } catch(e){} render(); return; }
    if (act === "video-song"){ S.videoSong = b.dataset.song || ""; S.videoShow = 60; S.videoHome = false; try { localStorage.setItem("mw_video_kindtab", "fancam"); } catch(e){} render(); return; }
  if (act === "video-filter-open"){ openVidFilter(); return; }
    if (act === "tab-explore"){ switchTab("explore"); return; }
    if (act === "ai-dj-ex"){ S.aiDjQ = b.dataset.q || ""; runAiDj(S.aiDjQ); return; }
    if (act === "ai-dj-liked"){ runAiDjLiked(); return; }
    if (act === "ai-dj-play"){
      var djs = (S.aiDj && S.aiDj.tracks) || [];
      if (!djs.length){ toast("먼저 목록을 만들어 주세요"); return; }
      playTrack(djs[0], djs.slice());
      return;
    }
    if (act === "ai-dj-save"){
      var djl = (S.aiDj && S.aiDj.tracks) || [];
      if (!djl.length){ toast("먼저 목록을 만들어 주세요"); return; }
      var added = 0;
      djl.forEach(function(t){
        if (S.playlist.some(function(x){ return String(x.id) === String(t.id); })) return;
        S.playlist.push(t); added++;
      });
      savePl();
      toast(added ? added + "곡을 내 플리에 담았어요" : "이미 다 담겨 있어요");
      render();
      return;
    }
    if (act === "ai-chat-ex"){ var cq = b.dataset.q || ""; S.aiChatQ = cq; askAboutTrack(cq); return; }
    if (act === "ai-chat-clear"){ S.aiChat = []; try { localStorage.removeItem("mw_ai_chat"); } catch(e){} render(); return; }
    if (act === "ai-taste"){ analyzeTaste(); return; }
    if (act === "ai-autosimilar"){
      S.autoSimilar = !S.autoSimilar;
      try { localStorage.setItem("mw_auto_similar", S.autoSimilar ? "1" : "0"); } catch(e){}
      render();
      toast(S.autoSimilar ? "비슷한 곡 자동 재생 켜짐 · 목록이 끝나면 비슷한 곡을 이어서 틀어요" : "비슷한 곡 자동 재생을 껐어요");
      return;
    }
    if (act === "like"){
      var tl = findTrack(id);
      if (!tl && id && id.indexOf("yt:") === 0){
        var fl = S.searchRes.find(function(x){ return "yt:" + (x.videoId || x.video_id || x.id) === id; });
        if (fl) tl = { id: id, videoId: fl.videoId, title: fl.title, artist: fl.channel, duration: fl.duration, thumb: fl.thumb, isYt: true };
      }
      if (tl) likeTrack(tl);
      return;
    }
    if (act === "play"){
      var t = findTrack(id);
      if (!t && id && id.indexOf("yt:") === 0){
        /* 261213: 검색 결과뿐 아니라 영상 탭 목록 전체에서 찾아요 */
        var found = (videoPool() || []).find(function(x){ return "yt:" + (x.videoId || x.video_id || x.id) === id; });
        if (found) t = { id: id, videoId: found.videoId, title: found.title, artist: found.channel, duration: found.duration, thumb: found.thumb, isYt: true };
      }
      if (!t){ toast("이 영상을 찾지 못했어요. 목록을 새로 고쳐 볼게요"); try { S.videoCatalogLoaded = false; S.stageCatalogLoaded = false; loadVideoCatalog(); loadStageCatalog(); } catch(e){} return; }
      if (S.cur && S.cur.id === id){ aud.paused ? aud.play() : aud.pause(); }
      else playTrack(t);
    } else if (act === "menu"){
      openTrackMenu(id);
    } else if (act === "qnext"){
      var t2 = findTrack(id);
      if (!t2 && id && id.indexOf("yt:") === 0){
        var f2 = S.searchRes.find(function(x){ return "yt:" + (x.videoId || x.video_id || x.id) === id; });
        if (f2) t2 = { id: id, videoId: f2.videoId, title: f2.title, artist: f2.channel, duration: f2.duration, thumb: f2.thumb, isYt: true };
      }
      if (t2) queueNext(t2);
    } else if (act === "pl-add"){
      var t3 = findTrack(id);
      if (!t3 && id && id.indexOf("yt:") === 0){
        var f3 = S.searchRes.find(function(x){ return "yt:" + (x.videoId || x.video_id || x.id) === id; });
        if (f3) t3 = { id: id, videoId: f3.videoId, title: f3.title, artist: f3.channel, duration: f3.duration, thumb: f3.thumb, isYt: true };
      }
      if (t3 && !S.playlist.some(function(x){ return x.id === t3.id; })){
        S.playlist.unshift(t3); savePl(); toast("내 플리에 담았어요"); render();
      } else toast("이미 담겨 있어요");
    } else if (act === "pl-del"){
      S.playlist = S.playlist.filter(function(x){ return String(x.id) !== String(id); });
      savePl(); render(); toast("목록에서 뺐어요");
    } else if (act === "play-list"){
      var L = listById(b.dataset.list);
      if (L.length) playTrack(L[0], L); else toast("들을 곡이 없어요");
    } else if (act === "shuffle-list"){
      var L2 = listById(b.dataset.list);
      if (L2.length < 2){
        var _ex = {}; L2.forEach(function(x){ if (x && x.id != null) _ex[String(x.id)] = 1; });
        var _rp2 = shuffled(buildRecoRadioPool(_ex));
        L2 = L2.concat(_rp2.slice(0, 20));
      }
      if (L2.length < 2){ toast("셔플할 곡이 부족해요"); return; }
      var sh = shuffled(L2);
      playTrack(sh[0], sh);
      toast("추천 라디오 셔플로 듣기 시작했어요");
    } else if (act === "quick-shuffle"){
      var qp = buildRecoRadioPool();
      if (!qp.length){ toast("추천할 곡을 불러오는 중이에요"); return; }
      var qs = shuffled(qp).slice(0, 30); playTrack(qs[0], qs); toast("내 취향 · 오늘의 차트 셔플로 듣기 시작했어요");
    } else if (act === "home-list-retry"){
      S.listTries = 0; S.listErr = ""; render(); loadList();
    } else if (act === "tab-chart"){
      S.pastNo1 = null; S.pastNo1Loading = false;
      S.tab = "chart";
      document.querySelectorAll("#tabbar button").forEach(function(x){ x.classList.toggle("on", x.dataset.tab === "chart"); });
      if (!S.chartItems.length && !S.chartLoading) loadChart(S.chartDate);
      render();
      scrollTop0();
    } else if (act === "play-chart"){
      var _rs = (typeof b.dataset.rank === "string") ? b.dataset.rank.trim() : ""; var rank = /^\d+$/.test(_rs) ? Number(_rs) : 0; /* 261221-MD0065B 글자 섞인 순위값이 앞숫자로 둔갑하던 것 방지 */
      var item = S.chartItems[rank - 1];
      if (item) playTrack(item, S.chartItems);
    } else if (act === "play-home"){
      var _hs = (typeof b.dataset.rank === "string") ? b.dataset.rank.trim() : ""; var hrank = /^\d+$/.test(_hs) ? Number(_hs) : 0; /* 261221-MD0065B */
      var hlist = (S.homeItems && S.homeItems.length) ? S.homeItems : S.chartItems;
      var hitem = hlist[hrank - 1];
      if (hitem) playTrack(hitem, hlist);
    } else if (act === "play-top30"){
      var tlist = top30Items((S.homeItems && S.homeItems.length) ? S.homeItems : S.chartItems);
      var _ts = (typeof b.dataset.idx === "string") ? b.dataset.idx.trim() : ""; var titem = /^\d+$/.test(_ts) ? tlist[Number(_ts)] : null; /* 261221-MD0065B */
      if (titem) playTrack(titem, tlist);
    } else if (act === "shuffle-home"){
      var hlist2 = (S.homeItems && S.homeItems.length) ? S.homeItems : S.chartItems;
      if (hlist2.length < 2){ toast("셔플할 곡이 부족해요"); return; }
      var hsh = shuffled(hlist2);
      playTrack(hsh[0], hsh);
      toast("차트를 섞어서 듣기 시작했어요");
    } else if (act === "play-hero-plist"){
      if (S.playlist.length) playTrack(S.playlist[0], S.playlist);
    } else if (act === "shuffle-hero-plist"){
      if (S.playlist.length < 2){ toast("셔플할 곡이 부족해요"); return; }
      var psh = shuffled(S.playlist);
      playTrack(psh[0], psh);
      toast("내 재생목록을 섞어서 듣기 시작했어요");
    } else if (act === "play-hero-reco"){
      var _rp = recoHeroPick((S.homeItems && S.homeItems.length) ? S.homeItems : S.chartItems);
      if (_rp && _rp.track) playTrack(_rp.track, _rp.fromMy ? myRecoPool() : ((S.homeItems && S.homeItems.length) ? S.homeItems : S.chartItems));
    } else if (act === "reco-next"){
      _recoOff++;
/* @@MW-SLICE-END@@ */
/* --- 원문 8871-8909행: // ---------- 공통: 초기 설정·서비스 워커 ----------  --- */
      render();
    } else if (act === "new-album-search"){
      var _na = ((b.dataset.artist || "") + " " + (b.dataset.album || "")).trim();
      S.tab = "search"; doSearch(_na, 0); scrollTop0();
    } else if (act === "new-album-hide"){
      newAlbumDismiss(b.dataset.key || "");
    } else if (act === "play-chart-all"){
      if (S.chartItems.length) playTrack(S.chartItems[0], S.chartItems);
    } else if (act === "shuffle-chart"){
      if (S.chartItems.length < 2){ toast("셔플할 곡이 부족해요"); return; }
      var sh2 = shuffled(S.chartItems);
      playTrack(sh2[0], sh2);
      toast("차트를 섞어서 듣기 시작했어요");
    } else if (act === "resume-play"){
      var _raw = null;
      try { _raw = (typeof mwResumeRead === "function") ? mwResumeRead() : JSON.parse(localStorage.getItem("mw_resume_v1") || "null"); } catch(e){}
      if (!_raw || !_raw.track || !_raw.track.id){ toast("이어들을 곡이 없어요"); return; }
      var _rt = _raw.track;
      if (_raw.queue && _raw.queue.length){
        for (var _qi = 0; _qi < _raw.queue.length; _qi++){
          if (String(_raw.queue[_qi].id) === String(_rt.id)){ _rt = _raw.queue[_qi]; break; }
        }
      }
      resumeSeekTo = Math.max(0, +_raw.time || 0);
      playTrack(_rt);
    } else if (act === "dl-del"){
      var _did = b.dataset.id;
      if (_did != null) dlDeleteTrack(_did);
    } else if (act === "mix-pick"){
      S.mixPick = !S.mixPick;
      render();
    } else if (act === "mix-toggle"){
      var _mk = b.dataset.mix;
      if (_mk){
        var _cur = mixShown();
        if (_cur[_mk]){
          var _onCount = 0;
          MIX_KEYS.forEach(function(k){ if (_cur[k]) _onCount++; });
          if (_onCount <= 1){ toast("믹스는 하나는 켜 두어야 해요"); return; }
/* @@MW-SLICE-END@@ */
/* --- 원문 10093-10302행: // ---------- 공통: 마무리 ----------  --- */
      roundSize: n,
      bracket: picked,
      winners: [],
      matchIdx: 0,
      winner: null
    };
    render();
    toast((themeLabel ? themeLabel + " · " : "") + n + "강 음악 월드컵 시작!");
  }
  function exWcStart(){
    var tKey = S.exWcTheme || "all";
    var wantSize = S.exWcSize || 16;
    var th = null;
    for (var i = 0; i < BLIND_THEMES.length; i++){ if (BLIND_THEMES[i].key === tKey){ th = BLIND_THEMES[i]; break; } }
    if (!th || th.key === "all"){
      var pool = exPool();
      if (pool.length < 4){ toast("곡이 부족해요. 먼저 노래를 담아 주세요"); return; }
      _wcLaunch(pool, "전체", wantSize);
      return;
    }
    var localHits = exPool().filter(function(t){ return _blindMatchTheme(t, th); });
    S.exThemeCache = S.exThemeCache || {};
    if (localHits.length >= wantSize){ _wcLaunch(localHits, th.label, wantSize); return; }
    if (S.exThemeCache[th.key] && (localHits.length + S.exThemeCache[th.key].length) >= wantSize){
      _wcLaunch(localHits.concat(S.exThemeCache[th.key]), th.label, wantSize);
      return;
    }
    S.exWcBusy = true; render();
    var _wcp = null; /* 261221-MD0034A / 261221-MD0022A 동기 오류여도 바쁜 표시가 풀려요 */
    try { _wcp = fetch(API + "/yt-search?q=" + encodeURIComponent(th.q || th.key)); } catch(e){ _wcp = Promise.reject(e); }
    Promise.resolve(_wcp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0034A */
      S.exWcBusy = false;
      var remote = _blindMapYt((d && d.results) || [], "");
      S.exThemeCache[th.key] = remote;
      _wcLaunch(localHits.concat(remote), th.label, wantSize);
    }).catch(function(){
      S.exWcBusy = false;
      if (localHits.length >= 4) _wcLaunch(localHits, th.label, wantSize);
      else { render(); toast("테마 곡을 불러오지 못했어요"); }
    });
  }
  /* 261213-1021: 월드컵 '짧게 듣기'는 처음부터가 아니라 하이라이트(후렴)부터 15초만 틀어요. */
  var WC_HL_SEC = 15;
  function _wcHighlightStart(t, dur){
    if (!dur || !isFinite(dur) || dur <= 0) return 0;
    var maxStart = Math.max(0, dur - WC_HL_SEC - 1);
    var guess = -1;
    try {
      var k = (typeof lyrKey === "function") ? lyrKey(t) : "";
      var c = (k && typeof lyrCache !== "undefined" && lyrCache) ? lyrCache[k] : null;
      var syn = c && c.synced;
      if (syn && syn.length >= 8){
        /* 같은 가사 줄이 다시 나오는 첫 지점 = 후렴이 돌아오는 곳. 그 줄의 '두 번째' 시각을 써요. */
        var seen = {}, repeatAt = -1;
        for (var i = 0; i < syn.length; i++){
          var tt = syn[i][0], tx = String(syn[i][1] || "").replace(/[\s\u266a\u266b\u2669\u266c\u00b7\u2026!?.,]/g, "");
          if (typeof tt !== "number" || isNaN(tt) || tx.length < 2) continue;
          if (seen[tx] != null){
            if (repeatAt < 0 || tt < repeatAt) repeatAt = tt;
            seen[tx] += 1;
          } else seen[tx] = 1;
        }
        if (repeatAt > 0) guess = repeatAt;
      }
    } catch(e){ guess = -1; }
    if (guess < 0) guess = dur * 0.33;
    if (guess > maxStart) guess = maxStart;
    return Math.max(0, Math.round(guess));
  }
  function exWcPreview(sideIdx){
    var w = S.exWc;
    if (!w || !w.active || w.winner) return;
    var t = w.bracket[w.matchIdx * 2 + sideIdx];
    if (!t) return;
    _wcClearTimer();
    playTrack(t);
    w._prevCount = (w._prevCount || 0) + 1;
    /* 가사(후렴 단서)가 붙기를 최대 1.5초 기다린 뒤 위치를 잡아요. 그 뒤엔 곡 길이 기준으로. */
    var seeked = false, tries = 0;
    var seekTick = function(){
      if (seeked) return;
      var a = (typeof aud !== "undefined") ? aud : null;
      if (a && a.duration && isFinite(a.duration) && a.duration > 0){
        var hasLyr = false;
        try {
          var k = (typeof lyrKey === "function") ? lyrKey(t) : "";
          var c = (k && typeof lyrCache !== "undefined" && lyrCache) ? lyrCache[k] : null;
          hasLyr = !!(c && c.synced && c.synced.length >= 8);
        } catch(e){ hasLyr = false; }
        if (hasLyr || tries >= 10){
          seeked = true;
          var st = _wcHighlightStart(t, a.duration);
          try { if (st > 0) a.currentTime = st; } catch(e){}
          return;
        }
      }
      if (++tries < 60) setTimeout(seekTick, 150);
    };
    seekTick();
    _wcTimer = setTimeout(function(){
      try { if (typeof audEl !== "undefined" && audEl && !audEl.paused) audEl.pause(); } catch(e){}
    }, WC_HL_SEC * 1000);
    toast("하이라이트 " + WC_HL_SEC + "초 미리듣기 재생 중");
  }
  function exWcPick(sideIdx){
    var w = S.exWc;
    if (!w || !w.active || w.winner) return;
    _wcClearTimer();
    var chosen = w.bracket[w.matchIdx * 2 + sideIdx];
    if (!chosen) return;
    /* 261213: 난이도 자동 조절 — 미리듣기를 거의 안 듣고 고르면 위로, 여러 번 들으면 아래로 */
    var _pc = w._prevCount || 0;
    var _wlv = _wcLevel();
    var _wnlv = _wlv;
    if (_pc <= 1) _wnlv = Math.min(5, _wlv + 1);
    else if (_pc >= 3) _wnlv = Math.max(1, _wlv - 1);
    if (_wnlv !== _wlv) _wcSetLevel(_wnlv);
    w._prevCount = 0;
    try {
      var _wlog = JSON.parse(localStorage.getItem("mw_wc_log_v1") || "[]");
      if (!Array.isArray(_wlog)) _wlog = [];
      _wlog.push({ d: _blindTodayKey(), level: _wlv, prev: _pc });
      localStorage.setItem("mw_wc_log_v1", JSON.stringify(_wlog.slice(-50)));
    } catch(e){}
    w.winners.push(chosen);
    w.matchIdx += 1;
    var totalMatches = Math.floor(w.bracket.length / 2);
    if (w.matchIdx >= totalMatches){
      if (w.winners.length === 1){
        w.winner = w.winners[0];
        _wcSaveHist(w.winner, w.themeLabel, w.startSize);
        toast("🏆 우승곡이 정해졌어요!");
      } else {
        w.bracket = w.winners.slice();
        w.winners = [];
        w.matchIdx = 0;
        w.roundSize = w.bracket.length;
      }
    }
    render();
  }
  function exWcStop(){
    _wcClearTimer();
    S.exWc = null;
    render();
  }
  function exWcShare(){
    var w = S.exWc;
    if (!w || !w.winner) return;
    var title = cleanTitle(w.winner.title) || w.winner.title;
    var msg = "🏆 음악 월드컵 우승 (" + w.themeLabel + " · " + w.startSize + "강)\n" + title + (w.winner.artist ? " - " + w.winner.artist : "");
    if (navigator.share){
      try { navigator.share({ title: "음악 월드컵 결과", text: msg }).catch(function(){}); return; } catch(e){} /* 261221-MD0035A 동기 오류면 복사 안내로 가요 */
    }
    if (navigator.clipboard && navigator.clipboard.writeText){
      var _wshp = null; /* 261221-MD0035A */
      try { _wshp = navigator.clipboard.writeText(msg); } catch(e){ _wshp = Promise.reject(e); }
      Promise.resolve(_wshp).then(function(){ toast("우승 결과를 복사했어요!"); }).catch(function(){ toast(msg); });
      return;
    }
    toast(msg);
  }

  /* ================= AP081 끝 ================= */
  /* ================= AP080 끝 ================= */
  function mwNasValueHash(value){
    var s = String(value == null ? "" : value);
    var h1 = 2166136261, h2 = 5381;
    for (var i = 0; i < s.length; i++){
      var c = s.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 16777619);
      h2 = (Math.imul(h2, 33) ^ c) >>> 0;
    }
    return (h1 >>> 0).toString(16) + ":" + (h2 >>> 0).toString(16);
  }
  loadList();
  loadChart(S.chartDate);
  loadHomeChart();
  offInit();
  schedBoot();
  restoreResume();
  function handlePlayerJump(act){
    if (!S.cur){ toast("지금 재생 중인 곡이 없어요"); return; }
    var parsedCur = (typeof parseTrack === "function") ? parseTrack(S.cur.title || "", S.cur.artist || S.cur.channel || "") : { title: S.cur.title || "", artist: S.cur.artist || "" };
    var _qs = function(v){ return typeof v === "string" ? v.trim() : ""; }; /* 261221-MD0040A 글자 아닌 값이어도 이동이 멈추지 않아요 */
    var artistQ = _qs(parsedCur.artist) || _qs(S.cur.artist) || _qs(S.cur.channel);
    var albumQ = _qs(S.cur.album); /* 261221-MD0040A */
    var fullEl = $("full"); if (fullEl) fullEl.classList.remove("open");
    if (act === "player-album-go" && albumQ){
      var aq = (artistQ ? artistQ + " " : "") + albumQ;
      var qBox = $("qInput"); if (qBox) qBox.value = aq;
      if (typeof switchTab === "function") switchTab("search");
      if (typeof doSearch === "function") doSearch(aq, 0);
      return;
    }
    if (!artistQ){
      if (act === "player-album-go" && typeof S.cur.title === "string" && S.cur.title.trim()){ /* 261221-MD0040A 제목 글자만 검색해요 */
        var tq = S.cur.title.trim() + " 앨범";
        var qBox2 = $("qInput"); if (qBox2) qBox2.value = tq;
        if (typeof switchTab === "function") switchTab("search");
        if (typeof doSearch === "function") doSearch(tq, 0);
        return;
      }
      toast("가수 정보를 찾지 못했어요"); return;
    }
    if (act === "player-album-go") S.artistScrollToAlbumGrid = true;
    if (typeof openArtist === "function") openArtist("", artistQ);
  }
  /* 261213: #view 밖에 있는 버튼(맨 위 검색창 마이크·영상 필터 판·전체 플레이어 이동 버튼)도 받아요. #view 안은 기존 처리기가 해요. */
  document.addEventListener("click", function(e){
    var b = e.target && e.target.closest ? e.target.closest("[data-act]") : null;
    if (!b) return;
    if (b.closest("#view")) return;
    var act = b.getAttribute("data-act");
    if (act === "player-artist-go" || act === "player-album-go"){ handlePlayerJump(act); return; }
    if (act === "voice-search"){ try { voiceSearch(b.dataset.target || "qInput", b); } catch(err){} return; }
    if (act === "video-filter-close"){ closeVidFilter(); return; }
    if (act === "video-filter-reset"){ S.videoAgencyFilter = ""; S.videoArtistFilter = ""; S.videoArtistCho = ""; S.videoArtistQuery = ""; S.videoAgencyQuery = ""; S.videoAgencyMore = false; try { localStorage.setItem("mw_video_sort", "views"); } catch(err){} renderVidFilterPanel(); render(); return; }
    if (act === "video-agency-more"){ S.videoAgencyMore = !S.videoAgencyMore; renderVidFilterPanel(); return; }
    if (act === "video-artist-cho"){ S.videoArtistCho = b.dataset.cho || ""; renderVidFilterPanel(); return; }
    if (act === "video-agency"){ S.videoAgencyFilter = b.dataset.agency || ""; S.videoArtistFilter = ""; S.videoShow = 60; _vidPanelClearSearchTimer(); _vidPanelMarkOn(b); render(); return; }
    if (act === "video-artist"){ S.videoArtistFilter = b.dataset.artist || ""; S.videoShow = 60; _vidPanelClearSearchTimer(); _vidPanelMarkOn(b); render(); return; }
    if (act === "video-sort"){ S.videoShow = 60; try { localStorage.setItem("mw_video_sort", b.dataset.sort || "views"); } catch(err){} _vidPanelMarkOn(b); render(); return; }
  });
  document.addEventListener("input", function(e){
    var t = e.target;
    if (!t || !t.id) return;
    if (t.id === "vidArtistQ") _vidPanelSearchChanged("artist");
    else if (t.id === "vidAgencyQ") _vidPanelSearchChanged("agency");
  });
  document.addEventListener("keydown", function(e){
    if (e.key !== "Enter") return;
    var t = e.target;
    if (!t || !t.id) return;
    if (t.id === "vidArtistQ" || t.id === "vidAgencyQ"){
      e.preventDefault();
      _vidPanelSearchEnter(t.id === "vidArtistQ" ? "artist" : "agency");
    }
  });

/* @@MW-SLICE-END@@ */
