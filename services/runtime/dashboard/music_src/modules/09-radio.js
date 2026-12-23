/* --- 원문 12269-12269행: 261218-9959 세계 라디오 · 시대별·장르별 탐색 --- */
  /* ================= 261218-9959: 세계 라디오 · 시대별·장르별 탐색 =================
     무료 공개 라디오 목록(radio-browser.info)을 앱 안에서 직접 불러와
     음악앱 안에서 바로 재생·정지·채널 전환한다. 외부 바로가기 없음.
     나라별 / 장르별 / 시대별 카드를 한 카드 안에서 고르고,
     고른 카드는 같은 이름의 노래를 앱 검색으로도 이어 준다. */
  var MWR_HOSTS = ["https://de1.api.radio-browser.info", "https://de2.api.radio-browser.info", "https://all.api.radio-browser.info"];
  var MWR_TTL = 6 * 60 * 60 * 1000;
  var MWR_KR_TTL = 5 * 60 * 1000;
  var MWR_MAX = 12;
  var MWR_COUNTRIES = [{ key: "KR", name: "한국" }];
  var MWR_GENRES = [
    { key: "kpop", name: "K-Pop", sub: "케이팝", q: "K-Pop" },
    { key: "lofi", name: "Lo-fi", sub: "로파이", q: "Lo-fi" },
    { key: "jazz", name: "Jazz", sub: "재즈", q: "Jazz" },
    { key: "classical", name: "Classical", sub: "클래식", q: "클래식" },
    { key: "pop", name: "Pop", sub: "팝", q: "Pop" },
    { key: "rock", name: "Rock", sub: "록", q: "Rock" },
    { key: "hip hop", name: "Hip-Hop", sub: "힙합", q: "Hip-Hop" },
    { key: "rnb", name: "R&B", sub: "알앤비", q: "R&B" },
    { key: "electronic", name: "Electronic", sub: "일렉트로닉", q: "Electronic" },
    { key: "city pop", name: "City Pop", sub: "시티팝", q: "City Pop" },
    { key: "indie", name: "Indie", sub: "인디", q: "Indie" },
    { key: "ballad", name: "Ballad", sub: "발라드", q: "발라드" }
  ];
  var MWR_ERAS = [
    { key: "70s", name: "1970s", sub: "70년대", tone: "e70", q: "70년대 명곡" },
    { key: "80s", name: "1980s", sub: "80년대", tone: "e80", q: "80년대 명곡" },
    { key: "90s", name: "1990s", sub: "90년대", tone: "e90", q: "90년대 명곡" },
    { key: "2000s", name: "2000s", sub: "2000년대", tone: "e00", q: "2000년대 명곡" },
    { key: "2010s", name: "2010s", sub: "2010년대", tone: "e10", q: "2010년대 명곡" },
    { key: "2020s", name: "2020s", sub: "2020년대", tone: "e20", q: "2020년대 명곡" }
  ];
  var MWR_CC_NAME = { KR: "한국", JP: "일본", US: "미국", GB: "영국", FR: "프랑스", DE: "독일", IT: "이탈리아", ES: "스페인", BR: "브라질", CA: "캐나다", AU: "호주", IN: "인도", TW: "대만" };
  var MWR = {
    mode: "country",
    sel: { country: "KR", genre: "kpop", era: "80s" },
    mem: {},
    list: [],
    loading: false,
    loadingKey: "",
    error: "",
    showAll: false,
    seq: 0,
    hostIdx: 0,
    audio: null,
    audioReady: false,
    hlsInst: null,
    playing: null,
    status: "",
    playSeq: 0,
    failStep: 0,
    failTimer: null,
    playMsg: "",
    booted: false
  };

  function mwrFind(arr, key){
    for (var i = 0; i < arr.length; i++){ if (arr[i].key === key) return arr[i]; }
    return null;
  }
  function mwrSelKey(){ return MWR.sel[MWR.mode] || (MWR.mode === "country" ? "KR" : (MWR.mode === "genre" ? "kpop" : "80s")); }
  function mwrSelObj(){
    if (MWR.mode === "genre") return mwrFind(MWR_GENRES, mwrSelKey()) || MWR_GENRES[0];
    if (MWR.mode === "era") return mwrFind(MWR_ERAS, mwrSelKey()) || MWR_ERAS[1];
    return mwrFind(MWR_COUNTRIES, mwrSelKey()) || MWR_COUNTRIES[0];
  }
  function mwrLabel(){
    var o = mwrSelObj();
    if (MWR.mode === "country") return o.name + " 라디오";
    if (MWR.mode === "genre") return o.name + " 라디오";
    return o.name + " 라디오";
  }
  function mwrSearchQ(){
    var o = mwrSelObj();
    if (MWR.mode === "country") return o.name + " 인기곡";
    if (MWR.mode === "genre") return o.q || o.name;
    return o.q || (o.name + " 음악");
  }
  function mwrCountryName(code, fallback){
    var c = (typeof code === "string" ? code : "").toUpperCase(); /* 261221-MD0044A 나라는 글자일 때만 */
    if (c && MWR_CC_NAME[c]) return MWR_CC_NAME[c];
    var fb = (typeof fallback === "string" ? fallback : "").trim(); /* 261221-MD0044A */
    if (fb && fb.length <= 14) return fb;
    return c || "";
  }
  function mwrCacheKey(mode, key){ return "mw_radio_v1:" + mode + ":" + key; }
  function mwrCacheGet(mode, key){ /* 261221-MD0062A */
    var ck = mode + ":" + key;
    var ttl = (mode === "country" && key === "KR") ? MWR_KR_TTL : MWR_TTL;
    var _mem = MWR.mem[ck]; // 261220-MD1941A 메모리 캐시도 만료 검사
    if (_mem){ if (typeof _mem.ts === "number" && isFinite(_mem.ts) && _mem.ts <= Date.now() && (Date.now() - _mem.ts) <= ttl && Array.isArray(_mem.list) && _mem.list.length) return _mem; delete MWR.mem[ck]; } // 261220-MD1941A
    try {
      var raw = localStorage.getItem(mwrCacheKey(mode, key));
      if (!raw) return null;
      var d = JSON.parse(raw);
      if (!d || !Array.isArray(d.list) || typeof d.ts !== "number" || !isFinite(d.ts) || d.ts > Date.now() || (Date.now() - d.ts) > ttl) return null; // 261220-MD1941A 미래 시각 캐시 버림
      var _cs = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0044A 옛 캐시의 덩어리·참값 방어 */
      var _cn = function(v){ return (typeof v === "number" && isFinite(v) && v > 0) ? Math.round(v) : 0; }; /* 261221-MD0044A */
      var _clean = d.list.filter(function(s){ if (!s || typeof s !== "object" || Array.isArray(s)) return false; var _n = typeof s.name === "string" ? s.name.replace(/\s+/g, " ").trim() : ""; var _u = typeof s.url === "string" ? s.url.trim() : ""; if (!_n || !/^https:\/\//i.test(_u)) return false; if (!s.hls && /\.(m3u8|m3u|pls)(\?|$)/i.test(_u)) return false; if (/adult|sex|xxx|erotic|에로|성인/i.test(_n)) return false; return true; }).map(function(s){ /* 261220-MD1902C · 261221-MD0044A · 261221-MD0062A 옛 캐시도 새 목록과 같은 검사를 거쳐요 */
        var o = {};
        for (var k in s){ if (Object.prototype.hasOwnProperty.call(s, k)) o[k] = s[k]; }
        o.name = s.name.replace(/\s+/g, " ").trim(); o.url = s.url.trim();
        o.id = (typeof s.id === "string" && s.id.trim()) ? s.id.trim() : ((typeof s.id === "number" && isFinite(s.id)) ? String(s.id) : o.url);
        o.codec = _cs(s.codec); o.country = _cs(s.country); o.cc = _cs(s.cc);
        o.bitrate = _cn(s.bitrate); o.votes = _cn(s.votes);
        o.tags = Array.isArray(s.tags) ? s.tags.filter(function(x){ return typeof x === "string" && x; }) : [];
        return o;
      });
      if (!_clean.length) return null;
      MWR.mem[ck] = { ts: d.ts, list: _clean };
      return MWR.mem[ck];
    } catch(e){ return null; }
  }
  function mwrCacheSet(mode, key, list){
    var ck = mode + ":" + key;
    var rec = { ts: Date.now(), list: list };
    MWR.mem[ck] = rec;
    try { localStorage.setItem(mwrCacheKey(mode, key), JSON.stringify(rec)); } catch(e){}
  }
  function mwrFilter(data){
    var out = [], seen = {};
    var _rs = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0041B 방송국 값은 글자만 써요 */
    var _rn = function(v){ return (typeof v === "number" && isFinite(v) && v >= 0) ? Math.round(v) : ((typeof v === "string" && /^\d+(\.\d+)?$/.test(v.trim())) ? Math.round(Number(v)) : 0); }; /* 261221-MD0041B */
    if (!Array.isArray(data)) return out;
    for (var i = 0; i < data.length && out.length < MWR_MAX; i++){
      var s = (data[i] && typeof data[i] === "object") ? data[i] : {}; /* 261221-MD0041B */
      var u = _rs(s.url_resolved).trim();
      if (!/^https:\/\//i.test(u)) u = _rs(s.url).trim();
      if (!/^https:\/\//i.test(u)) continue;
      if (s.hls || /\.m3u8(\?|$)|\.m3u(\?|$)|\.pls(\?|$)/i.test(u)) continue;
      var codec = _rs(s.codec).toUpperCase(); /* 261221-MD0041B */
      if (codec && !/^(MP3|AAC|AAC\+|OGG|OPUS|UNKNOWN)/.test(codec)) continue;
      var name = _rs(s.name).replace(/\s+/g, " ").trim(); /* 261221-MD0041B */
      if (!name) continue;
      if (/adult|sex|xxx|erotic|에로|성인/i.test(name)) continue;
      var dk = name.toLowerCase() + "|" + u;
      if (seen[dk]) continue;
      seen[dk] = 1;
      var tags = _rs(s.tags).split(",").map(function(x){ return x.trim(); }).filter(Boolean).slice(0, 2); /* 261221-MD0041B */
      out.push({
        id: (typeof s.stationuuid === "string" && s.stationuuid) ? s.stationuuid : ((typeof s.stationuuid === "number" && isFinite(s.stationuuid)) ? String(s.stationuuid) : ("r" + i)), /* 261221-MD0041B */
        name: name,
        url: u,
        cc: _rs(s.countrycode).toUpperCase(),
        country: _rs(s.country),
        tags: tags,
        codec: codec === "UNKNOWN" ? "" : codec,
        bitrate: _rn(s.bitrate), /* 261221-MD0041B */
        votes: _rn(s.votes)
      });
    }
    return out;
  }
  function mwrStationSub(s){
    if (!s) return "";
    var parts = [];
    var cn = mwrCountryName(s.cc, s.country);
    if (cn) parts.push(cn);
    if (Array.isArray(s.tags) && s.tags.length) parts.push(s.tags.filter(function(x){ return typeof x === "string" && x; }).join(" · ")); // 261220-MD1902C
    var ab = [];
    if (typeof s.codec === "string" && s.codec) ab.push(s.codec); /* 261221-MD0044A 코덱은 글자일 때만 */
    if (typeof s.bitrate === "number" && isFinite(s.bitrate) && s.bitrate > 0) ab.push(s.bitrate + "k"); /* 261221-MD0044A 비트레이트는 숫자일 때만 */
    if (ab.length) parts.push(ab.join(" "));
    return parts.join(" · ");
  }

  function mwrFetchCat(mode, key, hostIdx){
    var params = { hidebroken: "true", order: "votes", reverse: "true", limit: "100" };
    if (mode === "country") params.countrycode = key;
    else params.tag = key;
    var qs = Object.keys(params).map(function(k){ return encodeURIComponent(k) + "=" + encodeURIComponent(params[k]); }).join("&");
    var host = MWR_HOSTS[(hostIdx || 0) % MWR_HOSTS.length];
    var ctrl = null, timer = null;
    var opts = { method: "GET", cache: "no-store" };
    try { ctrl = new AbortController(); opts.signal = ctrl.signal; } catch(e){}
    if (ctrl) timer = setTimeout(function(){ try { ctrl.abort(); } catch(e){} }, 12000);
    var _fp = null; /* 261221-MD0012C 동기 오류여도 다음 서버·실패 안내 길로 가요 */
    try { _fp = fetch(host + "/json/stations/search?" + qs, opts); } catch(e){ _fp = Promise.reject(e); }
    return Promise.resolve(_fp).then(function(r){ /* 261221-MD0012C */
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function(d){ /* 261220-MD2146C 본문 다 읽은 뒤에야 타이머 해제 */
      if (timer) clearTimeout(timer);
      return d;
    }, function(err){
      if (timer) clearTimeout(timer);
      throw err;
    });
  }
  function mwrLoadKr(){
    return fetch("/music-app/api/radio/kr", { method: "GET", cache: "no-store" })
      .then(function(r){ if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function(d){
        var arr = (d && Array.isArray(d.stations)) ? d.stations : [];
        return arr.filter(function(s){ return s && s.name && /^https:\/\//i.test(String(s.url || "")); });
      });
  }
  function mwrLoad(mode, key, force){
    var ck = mode + ":" + key;
    if (!force){
      var hit = mwrCacheGet(mode, key);
      if (hit){
        MWR.list = hit.list.slice();
        MWR.loading = false; MWR.loadingKey = ""; MWR.error = "";
        mwrPaint();
        return;
      }
    }
    var seq = ++MWR.seq;
    MWR.loading = true; MWR.loadingKey = ck; MWR.error = ""; MWR.list = [];
    mwrPaint();
    if (mode === "country" && key === "KR"){
      mwrLoadKr().then(function(list){
        if (seq !== MWR.seq) return;
        MWR.loading = false; MWR.loadingKey = "";
        MWR.list = list;
        if (list.length) mwrCacheSet(mode, key, list);
        else MWR.error = "지금 연결할 수 있는 한국 라디오가 없어요.";
        mwrPaint();
      }).catch(function(){
        if (seq !== MWR.seq) return;
        MWR.loading = false; MWR.loadingKey = "";
        MWR.error = "한국 라디오 목록을 불러오지 못했어요. 다시 시도해 주세요.";
        mwrPaint();
      });
      return;
    }
    var startHost = MWR.hostIdx % MWR_HOSTS.length;
    function attempt(hi, tried){ // 261220-MD1941A 마지막 서버에서 시작해도 한 바퀴
      return mwrFetchCat(mode, key, hi).catch(function(err){
        if ((tried || 0) + 1 < MWR_HOSTS.length) return attempt((hi + 1) % MWR_HOSTS.length, (tried || 0) + 1); // 261220-MD1941A
        throw err;
      });
    }
    attempt(startHost).then(function(data){
      if (seq !== MWR.seq) return;
      var list = mwrFilter(data);
      MWR.loading = false; MWR.loadingKey = "";
      MWR.list = list;
      if (list.length) mwrCacheSet(mode, key, list);
      else MWR.error = "지금 연결할 수 있는 채널이 없어요. 다른 장르를 골라 보세요.";
      mwrPaint();
    }).catch(function(){
      if (seq !== MWR.seq) return;
      MWR.loading = false; MWR.loadingKey = "";
      MWR.error = "라디오 목록을 불러오지 못했어요. 인터넷 연결을 확인하고 다시 시도해 주세요.";
      MWR.hostIdx = (MWR.hostIdx + 1) % MWR_HOSTS.length;
      mwrPaint();
    });
  }
  function mwrEnsureLoaded(){
    var mode = MWR.mode, key = mwrSelKey();
    var ck = mode + ":" + key;
    if (MWR.loading && MWR.loadingKey === ck) return;
    var hit = mwrCacheGet(mode, key);
    if (hit){
      if (MWR.loadingKey !== ck || !MWR.list.length){
        MWR.list = hit.list.slice(); MWR.error = "";
      }
      return;
    }
    if (!MWR.loading && (MWR.loadingKey !== ck || !MWR.list.length)) mwrLoad(mode, key, false);
  }

  /* ---------- 재생 ---------- */
  function mwrInit(){
    if (MWR.booted) return;
    MWR.booted = true;
    var a = document.getElementById("mwRadioAudio");
    if (!a){
      a = document.createElement("audio");
      a.id = "mwRadioAudio";
      a.setAttribute("playsinline", "");
      a.preload = "none";
      a.style.display = "none";
      document.body.appendChild(a);
    }
    MWR.audio = a;
    MWR.audioReady = true;
    a.addEventListener("playing", function(){
      if (!MWR.playing) return;
      if (MWR.failTimer){ clearTimeout(MWR.failTimer); MWR.failTimer = null; }
      MWR.status = "playing";
      MWR.failStep = 0;
      MWR.playMsg = "";
      mwrPaint();
      try {
        if (navigator.mediaSession && window.MediaMetadata){
          navigator.mediaSession.metadata = new MediaMetadata({ title: MWR.playing.name, artist: "MuseWave 한국 인기 라디오", album: mwrStationSub(MWR.playing) });
        }
      } catch(e){}
    });
    a.addEventListener("pause", function(){
      if (!MWR.playing) return;
      if (MWR.status === "playing"){
        MWR.status = "paused";
        mwrPaint();
      }
    });
    a.addEventListener("error", function(){
      if (!MWR.playing || MWR.status === "error" || MWR.status === "") return;
      mwrFail("이 채널에 연결하지 못했어요.");
    });
    var pauseForMain = function(){
      if (MWR.playing && (MWR.status === "playing" || MWR.status === "loading")){
        try { a.pause(); } catch(e){}
        MWR.status = "paused";
        mwrPaint();
      }
    };
    try { if (aud && aud.addEventListener) aud.addEventListener("play", pauseForMain); } catch(e){}
    try { if (audB && audB.addEventListener) audB.addEventListener("play", pauseForMain); } catch(e){}
  }
  function mwrPlayingIndex(){
    if (!MWR.playing) return -1;
    for (var i = 0; i < MWR.list.length; i++){
      if (MWR.list[i] && MWR.list[i].url === MWR.playing.url) return i; // 261220-MD1902C
    }
    return -1;
  }
  function mwrDestroyHls(){
    if (MWR.hlsInst){
      try { MWR.hlsInst.destroy(); } catch(e){}
      MWR.hlsInst = null;
    }
  }
  function mwrLoadHlsLib(cb){
    if (window.Hls){ cb(window.Hls); return; }
    var s = document.getElementById("mwHlsScript");
    if (s){
      s.addEventListener("load", function(){ cb(window.Hls || null); });
      return;
    }
    s = document.createElement("script");
    s.id = "mwHlsScript";
    s.src = "/music-app/hls.min.js";
    s.onload = function(){ cb(window.Hls || null); };
    s.onerror = function(){ cb(null); };
    document.head.appendChild(s);
  }
  function mwrStart(st){
    mwrInit();
    if (!st || !st.url) return;
    var a = MWR.audio;
    if (MWR.failTimer){ clearTimeout(MWR.failTimer); MWR.failTimer = null; }
    mwrDestroyHls();
    try { if (aud && !aud.paused) aud.pause(); } catch(e){}
    try { if (audB && !audB.paused) audB.pause(); } catch(e){}
    var mySeq = ++MWR.playSeq;
    MWR.playing = st;
    MWR.status = "loading";
    MWR.playMsg = "";
    try { a.pause(); } catch(e){}
    mwrPaint();

    function tryPlay(){
      var p = null;
      try { p = a.play(); } catch(e){ p = null; }
      if (p && p.catch){
        p.catch(function(err){
          if (mySeq !== MWR.playSeq) return;
          if (MWR.status === "playing") return;
          if (err && err.name === "NotAllowedError"){ MWR.status = "paused"; mwrPaint(); }
          else if (MWR.status !== "paused") { mwrFail("이 채널에 연결하지 못했어요."); }
        });
      }
    }

    var isHls = !!(st.hls || /\.m3u8(\?|$)/i.test(st.url));
    if (isHls && !(a.canPlayType && a.canPlayType("application/vnd.apple.mpegurl"))){
      mwrLoadHlsLib(function(HlsCls){
        if (mySeq !== MWR.playSeq) return;
        if (!HlsCls || !HlsCls.isSupported()){
          try { a.src = st.url; a.load(); } catch(e){}
          tryPlay();
          return;
        }
        var hls = new HlsCls({ enableWorker: true, lowLatencyMode: true });
        MWR.hlsInst = hls;
        hls.on(HlsCls.Events.ERROR, function(ev, data){
          if (mySeq !== MWR.playSeq) return;
          if (data && data.fatal) mwrFail("이 채널에 연결하지 못했어요.");
        });
        hls.on(HlsCls.Events.MANIFEST_PARSED, function(){
          if (mySeq !== MWR.playSeq) return;
          tryPlay();
        });
        hls.loadSource(st.url);
        hls.attachMedia(a);
      });
    } else {
      try { a.src = st.url; a.load(); } catch(e){}
      tryPlay();
    }
    MWR.failTimer = setTimeout(function(){
      if (mySeq !== MWR.playSeq) return;
      if (MWR.status === "loading") mwrFail("응답이 없어요.");
    }, 9000);
  }
  function mwrFail(msg){
    if (!MWR.playing) return;
    if (MWR.failTimer){ clearTimeout(MWR.failTimer); MWR.failTimer = null; }
    try { if (MWR.audio) MWR.audio.pause(); } catch(e){}
    var idx = mwrPlayingIndex();
    MWR.failStep = (MWR.failStep || 0) + 1;
    if (MWR.failStep <= 2 && MWR.list.length > 1){
      var nextIdx = (idx >= 0 ? (idx + 1) % MWR.list.length : 0);
      MWR.playMsg = msg + " 다음 채널을 시도해요.";
      MWR.status = "loading";
      var mySeq = MWR.playSeq;
      setTimeout(function(){
        if (MWR.playSeq !== mySeq || !MWR.playing) return;
        if (nextIdx >= 0 && MWR.list[nextIdx]) mwrStart(MWR.list[nextIdx]);
      }, 450);
      mwrPaint();
      return;
    }
    MWR.status = "error";
    MWR.playMsg = msg + " 다른 채널을 골라 보세요.";
    mwrPaint();
  }
  function mwrPlay(idx){
    var s = MWR.list[idx];
    if (!s) return;
    mwrInit();
    MWR.failStep = 0;
    if (MWR.playing && MWR.playing.url === s.url){
      if (MWR.status === "playing"){ try { MWR.audio.pause(); } catch(e){} return; }
      if (MWR.status === "loading"){ mwrStop(); return; }
      mwrStart(s);
      return;
    }
    mwrStart(s);
  }
  function mwrNext(){
    if (!MWR.list.length) return;
    var idx = mwrPlayingIndex();
    var n = (idx >= 0 ? (idx + 1) % MWR.list.length : 0);
    MWR.failStep = 0;
    mwrStart(MWR.list[n]);
  }
  function mwrToggle(){
    if (!MWR.playing) return;
    if (MWR.status === "playing"){ try { MWR.audio.pause(); } catch(e){} return; }
    if (MWR.status === "loading"){ mwrStop(); return; }
    MWR.failStep = 0;
    mwrStart(MWR.playing);
  }
  function mwrStop(){
    if (MWR.failTimer){ clearTimeout(MWR.failTimer); MWR.failTimer = null; }
    MWR.playSeq++;
    mwrDestroyHls();
    var a = MWR.audio;
    if (a){
      try { a.pause(); } catch(e){}
      try { a.removeAttribute("src"); a.load(); } catch(e){}
    }
    MWR.playing = null;
    MWR.status = "";
    MWR.playMsg = "";
    MWR.failStep = 0;
    mwrPaint();
  }

  /* ---------- 그리기 ---------- */
  function mwrModeBtn(mode, label){
    return '<button type="button" role="tab" aria-selected="' + (MWR.mode === mode ? "true" : "false") + '" class="' + (MWR.mode === mode ? "on" : "") + '" data-act="mwr-mode" data-mode="' + mode + '">' + label + '</button>';
  }
  function mwrPickerHtml(){
    var h = "", k = mwrSelKey(), i;
    if (MWR.mode === "country"){
      h += '<div class="mwr-chips">';
      for (i = 0; i < MWR_COUNTRIES.length; i++){
        var c = MWR_COUNTRIES[i];
        h += '<button type="button" class="mwr-chip' + (k === c.key ? " on" : "") + '" data-act="mwr-pick" data-mode="country" data-key="' + c.key + '" aria-pressed="' + (k === c.key ? "true" : "false") + '">' + esc(c.name) + '</button>';
      }
      h += '</div>';
    } else if (MWR.mode === "genre"){
      h += '<div class="mwr-grid mwr-grid-genre">';
      for (i = 0; i < MWR_GENRES.length; i++){
        var g = MWR_GENRES[i];
        h += '<button type="button" class="mwr-cardbtn mwr-gen' + (k === g.key ? " on" : "") + '" data-act="mwr-pick" data-mode="genre" data-key="' + esc(g.key) + '" aria-pressed="' + (k === g.key ? "true" : "false") + '">' +
          '<span class="g-name">' + esc(g.name) + '</span><span class="g-sub">' + esc(g.sub) + '</span></button>';
      }
      h += '</div>';
    } else {
      h += '<div class="mwr-grid mwr-grid-era">';
      for (i = 0; i < MWR_ERAS.length; i++){
        var e = MWR_ERAS[i];
        h += '<button type="button" class="mwr-cardbtn mwr-era ' + e.tone + (k === e.key ? " on" : "") + '" data-act="mwr-pick" data-mode="era" data-key="' + esc(e.key) + '" aria-pressed="' + (k === e.key ? "true" : "false") + '">' +
          '<span class="g-name">' + esc(e.name) + '</span><span class="g-sub">' + esc(e.sub) + '</span></button>';
      }
      h += '</div>';
    }
    return h;
  }
  function mwrNowHtml(){
    var st = MWR.playing;
    if (!st) return "";
    var isP = MWR.status === "playing", isL = MWR.status === "loading";
    var sub = isL ? "연결 중…" : (MWR.status === "paused" ? "멈춤" : (isP ? "지금 듣는 중" : (MWR.status === "error" ? "연결 실패" : "")));
    var epgNow = st.now_label ? (st.now_label + (st.next_label ? " · " + st.next_label : "")) : mwrStationSub(st);
    return '<div class="mw-radio-now' + (isP ? " playing" : "") + '" id="mwRadioNow">' +
      '<span class="mwr-eq' + (isP ? "" : " off") + '" aria-hidden="true"><i></i><i></i><i></i><i></i></span>' +
      '<span class="mw-radio-now-meta"><b class="mw-radio-now-name">' + esc(st.name) + '</b>' +
      '<span class="mw-radio-now-sub">' + esc(sub + (sub ? " · " : "") + epgNow) + '</span></span>' +
      '<button type="button" class="mwr-ctl" data-act="mwr-toggle" title="' + (isP ? "멈춤" : "재생") + '" aria-label="' + (isP ? "라디오 멈춤" : "라디오 재생") + '">' + (isP ? IC.pause : IC.play) + '</button>' +
      (MWR.list.length > 1 ? '<button type="button" class="mwr-ctl" data-act="mwr-next" title="다음 채널" aria-label="다음 채널">' + IC.next + '</button>' : '') +
      '<button type="button" class="mwr-ctl" data-act="mwr-stop" title="정지" aria-label="라디오 정지">' + IC.close + '</button>' +
      '</div>';
  }
  function mwrListHtml(){
    if (MWR.loading){
      return '<div class="mwr-msg"><span class="spin"></span> 라디오 채널을 찾고 있어요…</div>';
    }
    if (MWR.error){
      return '<div class="mwr-msg err"><span>' + esc(MWR.error) + '</span><button type="button" class="mwr-retry" data-act="mwr-retry">다시 시도</button></div>';
    }
    if (!MWR.list.length){
      return '<div class="mwr-msg">지금 연결할 수 있는 채널이 없어요. 다른 장르를 골라 보세요.</div>';
    }
    var h = '<div class="mwr-list">';
    var limit = (MWR.mode === "country") ? 6 : 4;
    var show = MWR.showAll ? MWR.list : MWR.list.slice(0, limit);
    for (var i = 0; i < show.length; i++){
      var s = show[i];
      var on = !!(MWR.playing && MWR.playing.url === s.url);
      var playing = on && MWR.status === "playing";
      var loading = on && MWR.status === "loading";
      var ic = loading ? '<span class="spin"></span>' : (playing ? IC.pause : IC.play);
      var epgHtml = s.now_label ? '<span class="mwr-st-epg" style="display:block;font-size:12px;opacity:.88;margin-top:2px">' + esc(s.now_label) + (s.next_label ? ' <span style="opacity:.7"> / ' + esc(s.next_label) + '</span>' : '') + '</span>' : '';
      h += '<button type="button" class="mwr-st' + (on ? " on" : "") + '" data-act="mwr-play" data-idx="' + i + '" aria-label="' + esc(s.name) + (playing ? ' 멈춤' : ' 재생') + '">' +
        '<span class="mwr-st-ic">' + ic + '</span>' +
        '<span class="mwr-st-info"><span class="mwr-st-name">' + esc(s.name) + '</span>' +
        '<span class="mwr-st-sub">' + esc(mwrStationSub(s)) + '</span>' + epgHtml + '</span>' +
        '<span class="mwr-st-live">' + (playing ? 'ON AIR' : 'LIVE') + '</span></button>';
    }
    h += '</div>';
    if (MWR.list.length > limit){
      h += '<button type="button" class="mwr-more" data-act="mwr-more">' + (MWR.showAll ? '접기' : '채널 더 보기 (' + MWR.list.length + ')') + '</button>';
    }
    if (MWR.playMsg) h += '<div class="mwr-note' + (MWR.status === "error" ? " err" : "") + '">' + esc(MWR.playMsg) + '</div>';
    return h;
  }
  function mwRadioCardInner(){
    var h = mwrNowHtml();
    h += '<div class="mwr-seg" role="tablist" aria-label="한국 인기 라디오 고르기">' +
      mwrModeBtn("country", "한국 인기") + mwrModeBtn("genre", "장르별") + mwrModeBtn("era", "시대별") + '</div>';
    h += mwrPickerHtml();
    var cnt = MWR.loading ? "찾는 중" : (MWR.list.length ? "실시간 " + MWR.list.length + "채널" : "");
    h += '<div class="mwr-res-hd"><span class="mwr-res-t">' + esc(mwrLabel()) + (cnt ? '<i>' + esc(cnt) + '</i>' : '') + '</span>' +
      '<button type="button" class="mwr-search-btn" data-act="mwr-search" data-q="' + esc(mwrSearchQ()) + '">앱에서 노래 찾기 ›</button></div>';
    h += mwrListHtml();
    return h;
  }
  function mwrPaint(){
    var card = document.getElementById("mwRadioCard");
    if (!card) return;
    card.innerHTML = mwRadioCardInner();
  }
  function mwRadioHtml(where){
    /* 스크립트 맨 끝에서 상태를 만들기 전에 첫 render 가 불릴 수 있어요: 잠깐 건너뛰고 다시 그려요 */
    if (!MWR){
      setTimeout(function(){ try { if (typeof render === "function") render(); } catch(e){} }, 0);
      return "";
    }
    if (!MWR.booted) mwrInit();
    var key = mwrSelKey();
    var hit = mwrCacheGet(MWR.mode, key);
    if (hit && !MWR.list.length && !MWR.loading){ MWR.list = hit.list.slice(); MWR.error = ""; }
    if (!MWR.list.length && !MWR.loading && !MWR.error && !hit){
      setTimeout(function(){ mwrEnsureLoaded(); }, 30);
    }
    return '<div class="mw-radio-sec" id="mwRadioSec" data-where="' + (where || "home") + '">' +
      '<div class="sec-t mw-radio-hd"><span class="sec-ttl">한국 인기 라디오</span><span class="sec-sub">한국 채널 위주로 골랐어요</span></div>' +
      '<div class="mw-radio-card" id="mwRadioCard">' + mwRadioCardInner() + '</div></div>';
  }

  /* ---------- 누름 처리 ---------- */
  function mwrHandleAct(act, b){
    if (act === "mwr-mode"){
      var mode = b.getAttribute("data-mode") || "";
      if (!mode || mode === MWR.mode) return true;
      MWR.mode = mode;
      MWR.showAll = false; MWR.error = ""; MWR.list = [];
      var ck = mode + ":" + mwrSelKey();
      var hit = mwrCacheGet(mode, mwrSelKey());
      if (hit && hit.list.length){ MWR.list = hit.list.slice(); MWR.loading = false; mwrPaint(); }
      else { mwrPaint(); mwrLoad(mode, mwrSelKey(), false); }
      return true;
    }
    if (act === "mwr-pick"){
      var m = b.getAttribute("data-mode") || MWR.mode;
      var k = b.getAttribute("data-key") || "";
      if (!k) return true;
      var same = (MWR.mode === m && MWR.sel[m] === k && !MWR.error && MWR.list.length);
      MWR.mode = m; MWR.sel[m] = k;
      if (same){ return true; }
      MWR.showAll = false; MWR.error = "";
      var pk = m + ":" + k;
      var ph = mwrCacheGet(m, k);
      if (ph && ph.list.length){ MWR.list = ph.list.slice(); MWR.loading = false; mwrPaint(); }
      else { MWR.list = []; mwrPaint(); mwrLoad(m, k, false); }
      return true;
    }
    if (act === "mwr-play"){ var _mw=(b.getAttribute("data-idx")||"").trim(); if(!/^\d+$/.test(_mw)) return true; mwrPlay(Number(_mw)); return true; } /* 261221-MD0070A 깨진 방송 순번이 앞자리 숫자로 읽혀 엉뚱한 방송이 재생되던 것 방지 */
    if (act === "mwr-toggle"){ mwrToggle(); return true; }
    if (act === "mwr-next"){ mwrNext(); return true; }
    if (act === "mwr-stop"){ mwrStop(); return true; }
    if (act === "mwr-more"){ MWR.showAll = !MWR.showAll; mwrPaint(); return true; }
    if (act === "mwr-retry"){ mwrLoad(MWR.mode, mwrSelKey(), true); return true; }
    if (act === "mwr-search"){
      var q = b.getAttribute("data-q") || mwrSearchQ();
      var inp = document.getElementById("qInput"); if (inp) inp.value = q;
      if (typeof switchTab === "function") switchTab("search");
      if (typeof doSearch === "function") doSearch(q, 0);
      return true;
    }
    return false;
  }
  document.addEventListener("click", function(e){
    var b = e.target && e.target.closest ? e.target.closest('button[data-act^="mwr-"]') : null;
    if (!b) return;
    var act = b.getAttribute("data-act");
    if (mwrHandleAct(act, b)){
      try { e.preventDefault(); } catch(err){}
    }
  });
})();

/* @@MW-SLICE-END@@ */
/* 261220-MD1941A */
