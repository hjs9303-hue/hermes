/* ===== MuseWave · 04-search.js — 검색·가수 페이지·제목정리·AP081 탐색 =====
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 3834-4091행: // ---------- 검색·가수 ----------  --- */
      } else {
        S.chartItems = [];
        S.chartErr = (err && err.message) ? err.message : "차트를 가져오지 못했어요.";
      }
      render();
    });
  }

  /* 261212-309: 홈 1위·TOP30 은 차트 탭과 따로(오늘 멜론) 불러와요. 차트 날짜를 바꿔도 홈은 그대로예요. */
  function loadHomeChart(){
    S.homeLoading = !(S.homeItems && S.homeItems.length);
    var ds = todayStr();
    var _hcp=null; /* 261221-MD0029B 동기 오류여도 홈 불러오는 중 표시가 풀려요 */
    try{ _hcp=fetch(CHART_API + "?date=" + ds); }catch(e){ _hcp=Promise.reject(e); }
    Promise.resolve(_hcp).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){ /* 261221-MD0029B */
      var _homeItems = (d && d.ok && Array.isArray(d.items)) ? d.items.filter(function(it){ return it && typeof it === "object"; }) : []; // 261220-MD1854A
      if (_homeItems.length){
        S.homeDate = String(d.date || ds); S.homeSource = d.source || "melon"; S.homeWeekOf = d.week_of || "";
        S.homeItems = _homeItems.map(function(it){
          return { id: "h" + it.rank, chart: true, rank: it.rank, date: d.date, title: decodeEntities(it.title), artist: fmtArtist(it), thumb: it.img, img: it.img, official: it.official, tags: it.tags };
        });
      }
      S.homeLoading = false;
      if (S.tab === "home") render();
    }).catch(function(){ S.homeLoading = false; if (S.tab === "home") render(); });
  }

  /* ---------- AP034: 멜론식 순위 등락 (어제 차트와 비교) ---------- */
  function rankKey(title, artist){
    return String(title || "").replace(/\s+/g, " ").trim().toLowerCase() + "|" +
      String(artist || "").replace(/\s+/g, " ").trim().toLowerCase();
  }
  function rankDeltaHtml(it){
    if (!it || !S.rankPrev || typeof S.rankPrev !== "object") return "";
    var _full = (S.rankPrev.full && typeof S.rankPrev.full === "object" && !Array.isArray(S.rankPrev.full)) ? S.rankPrev.full : {}; /* 261221-MD0021B 깨진 어제 순위 모양이어도 등락 표시가 멈추지 않아요 */
    var _title = (S.rankPrev.title && typeof S.rankPrev.title === "object" && !Array.isArray(S.rankPrev.title)) ? S.rankPrev.title : {}; /* 261221-MD0021B */
    var k = rankKey(it.title, it.artist);
    var before = _full[k];
    if (before == null) before = _title[rankKey(it.title, "")];
    if (typeof before !== "number" || !isFinite(before) || before <= 0) return '<span class="dl new">NEW</span>'; /* 261221-MD0021B 숫자 아닌 순위는 새 곡으로 봐요 */
    var _rk = (typeof it.rank === "number" && isFinite(it.rank)) ? it.rank : 0;
    var diff = Math.round(before) - _rk; /* 261221-MD0021B */
    if (diff > 0) return '<span class="dl up">▲' + diff + '</span>';
    if (diff < 0) return '<span class="dl dn">▼' + (-diff) + '</span>';
    return '<span class="dl same">–</span>';
  }
  function pruneRankPrev(keep){
    try {
      var keys = [];
      for (var i = 0; i < localStorage.length; i++){
        var k = localStorage.key(i);
        if (k && k.indexOf("mw_rankprev_v2_") === 0) keys.push(k);
      }
      keys.sort().reverse().slice(keep).forEach(function(k){ localStorage.removeItem(k); });
    } catch(e){}
  }
  function attachRankPrev(dateStr){
    S.rankPrev = null;
    if (curSrc() === "billboard") return;
    var ck = "mw_rankprev_v2_" + curSrc() + "_" + dateStr;
    try {
      var c = JSON.parse(localStorage.getItem(ck) || "null");
      if (c && typeof c === "object" && !Array.isArray(c) && c.full && typeof c.full === "object" && !Array.isArray(c.full) && c.title && typeof c.title === "object" && !Array.isArray(c.title)){ S.rankPrev = c; return; } /* 261221-MD0021B 모양 깨진 저장본은 다시 받아요 */
    } catch(e){}
    var fk = "mw_rankprev_fail_" + curSrc() + "_" + dateStr;
    try { var _fr = localStorage.getItem(fk); var f = (typeof _fr === "string" && /^\d+$/.test(_fr.trim())) ? Number(_fr.trim()) : 0; if (f > 0 && f <= Date.now() && Date.now() - f < 6 * 3600 * 1000) return; } catch(e){} /* 261221-MD0057A 미래·16진·지수 실패 시각은 쉬는 기록이 아니에요 */
    if (S.rankPrevBusy === dateStr) return;
    S.rankPrevBusy = dateStr;
    var _rp = null; /* 261221-MD0021B 동기 오류여도 바쁜 표시가 풀리고 실패 기록으로 가요 */
    try { _rp = fetch(CHART_API + "?date=" + shiftDate(dateStr, -1) + (curSrc() === "bugs" ? "&src=bugs" : "")); } catch(e){ _rp = Promise.reject(e); }
    Promise.resolve(_rp).then(function(r){ /* 261221-MD0021B */
      return r.ok ? r.json() : null;
    }).then(function(d){
      S.rankPrevBusy = "";
      var _rankItems = (d && d.ok && Array.isArray(d.items)) ? d.items.filter(function(x){ return x && typeof x === "object"; }) : []; // 261220-MD1854A
      if (!_rankItems.length){
        try { localStorage.setItem(fk, String(Date.now())); } catch(e){}
        return;
      }
      var map = { full: {}, title: {} };
      _rankItems.forEach(function(x){ // 261220-MD1854A
        var ti = "", ar = "";
        try { ti = decodeEntities(x.title); ar = decodeEntities(x.artist); } catch(e){ ti = x.title || ""; ar = x.artist || ""; }
        if (typeof x.rank !== "number" || !isFinite(x.rank) || x.rank <= 0) return; /* 261221-MD0021B 숫자 아닌 순위는 저장하지 않아요 */
        map.full[rankKey(ti, ar)] = Math.round(x.rank);
        var tk = rankKey(ti, "");
        if (map.title[tk] == null || Math.round(x.rank) < map.title[tk]) map.title[tk] = Math.round(x.rank); /* 261221-MD0021B */
      });
      try { localStorage.setItem(ck, JSON.stringify(map)); pruneRankPrev(12); } catch(e){}
      if (S.chartDate === dateStr){ S.rankPrev = map; render(); }
    }).catch(function(){
      S.rankPrevBusy = "";
      try { localStorage.setItem(fk, String(Date.now())); } catch(e){}
    });
  }

  /* ---------- 검색 (끊기면 한 번 더, 그래도 안 되면 화면에 알려주기) ---------- */
  var searchTick = null;
  /* 261212-128: 검색 취소 + 같은 검색어 재검색 방지(캐시) */
  var searchAbort = null;
  var searchCache = {};
  function cancelSearch(){
    try { if (searchAbort) searchAbort.abort(); } catch(e){}
    searchAbort = null;
    try { clearInterval(searchTick); } catch(e){}
    S.searching = false;
    S.searchSecs = 0;
    render();
    toast("검색을 멈췄어요");
  }
  function searchBlockHtml(){
    var html = "";
    if (S.searching){
      html += '<div class="empty"><span class="spin"></span> 찾는 중이에요…<span id="searchTick"></span><br>처음 찾는 말은 조금 걸릴 수 있어요. <button class="big-btn" data-act="search-cancel">취소</button></div>';
    } else if (S.searchErr){
      html += '<div class="err"><b>검색이 안 됐어요</b><br>' + esc(S.searchErr) +
        '<br><br><button class="big-btn hot" data-act="search-retry">다시 검색</button></div>';
    } else if (!S.searchRes.length){
      html += '<div class="empty">위 검색창에서 듣고 싶은 가수나 곡을 검색해 보세요!</div>';
    } else {
      if (S.artistHit) html += artistCardHtml(S.artistHit);
      html += sectionHead("검색 결과", S.searchRes.length + "곡" + (S.searchScope === "mine" ? " · 내 저장곡" : ""), "search");
      if (S.searchScope === "mine"){
        html += '<div class="list">' + S.searchRes.map(searchRowHtml).join("") + '</div>';
      } else {
        html += searchGroupedHtml(S.searchRes);
      }
    }
    return html;
  }

  /* ---------- 가수 (검색 위 카드 + 가수 페이지) ---------- */
  function artistSheetEl(){
    var el = $("artistSheet");
    if (!el){
      el = document.createElement("div");
      el.id = "artistSheet";
      el.className = "artist-sheet";
      el.setAttribute("role", "dialog");
      el.setAttribute("aria-modal", "true");
      el.setAttribute("aria-label", "가수 상세");
      document.body.appendChild(el);
      el.addEventListener("click", onArtistSheetClick);
      var bk = document.getElementById("artistSheetBack");
      if (!bk){
        bk = document.createElement("div");
        bk.id = "artistSheetBack";
        bk.className = "artist-back";
        document.body.appendChild(bk);
        bk.addEventListener("click", function(){ closeArtist(); });
      }
    }
    return el;
  }
  function artistBackEl(on){
    var bk = document.getElementById("artistSheetBack");
    if (bk) bk.classList.toggle("open", !!on);
  }
  function fetchArtistHit(q){
    if (S.searchScope === "mine") return;
    S.artistHitQuery = q;
    var _eap=null; /* 261221-MD0023A 동기 오류여도 바쁜 표시가 풀려요 */
    try{ _eap=fetch(API + "/artist-search?q=" + encodeURIComponent(q)); }catch(e){ _eap=Promise.reject(e); }
    Promise.resolve(_eap).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0023A */
      if (S.artistHitQuery !== q) return;
      var _ahs = function(v){ return typeof v === "string" ? v : ((typeof v === "number" && isFinite(v)) ? String(v) : ""); }; /* 261221-MD0044B 가수 카드는 글자·숫자만 담아요 */
      if (d && d.ok && d.artist && typeof d.artist === "object" && _ahs(d.artist.browseId)){ /* 261221-MD0044B */
        S.artistHit = { browseId: _ahs(d.artist.browseId), name: _ahs(d.artist.name), thumb: (typeof d.artist.thumb === "string" ? d.artist.thumb : ""), query: q }; /* 261221-MD0044B */
      } else {
        S.artistHit = null;
      }
      if (S.tab === "search") render();
    }).catch(function(){ if (S.artistHitQuery === q) S.artistHit = null; });
  }
  function artistCardHtml(a){
    a = (a && typeof a === "object") ? a : {}; /* 261221-MD0044B */
    var _acs = function(v){ return typeof v === "string" ? v : ((typeof v === "number" && isFinite(v)) ? String(v) : ""); }; /* 261221-MD0044B 가수 카드는 글자·숫자만 보여줘요 */
    var _aq = _acs(a.query) || _acs(a.name); /* 261221-MD0044B */
    var main = esc(_aq); /* 261221-MD0044B */
    var sub = (_acs(a.name) && _acs(a.name) !== _acs(a.query)) ? esc(_acs(a.name)) + " · 가수" : "가수"; /* 261221-MD0044B */
    var img = (typeof a.thumb === "string" && a.thumb) ? '<img src="' + esc(a.thumb) + '" alt="">' : IC.note; /* 261221-MD0044B */
    return '<button class="artist-card" data-act="artist-open" data-id="' + esc(_acs(a.browseId)) + '" data-q="' + esc(_aq) + '">' + /* 261221-MD0044B */
      '<span class="artist-thumb">' + img + '</span>' +
      '<span class="artist-tt"><span class="a-name">' + main + '</span><span class="a-sub">' + sub + '</span></span>' +
      '<span class="a-go">›</span></button>';
  }
  function _artistFallbackAlbumSearch(qName, msg){
    S.artistScrollToAlbumGrid = false;
    closeArtist();
    var _qn = (typeof qName === "string" ? qName : "").trim(); /* 261221-MD0044B 앨범 검색어는 글자만 써요 */
    var aq = (_qn ? _qn + " 앨범" : "인기 앨범"); /* 261221-MD0044B */
    var qi = $("qInput"); if (qi) qi.value = aq;
    if (typeof switchTab === "function") switchTab("search");
    if (typeof doSearch === "function") doSearch(aq, 0);
    if (msg) toast(msg);
  }
  function openArtist(browseId, query){
    S.artistPage = { browseId: browseId, query: query || "", loading: true, err: "" };
    S.artistAlbumOpen = ""; S.artistAlbum = {}; S.artistAlbumLoading = "";
    var el = artistSheetEl();
    el.innerHTML = artistSheetHtml();
    el.classList.add("open");
    artistBackEl(true);
    var _fetchArtist = function(bid){
      var _arp=null; /* 261221-MD0029B 동기 오류여도 가수 페이지 실패 길로 가요 */
      try{ _arp=fetch(API + "/artist?id=" + encodeURIComponent(bid || "") + "&q=" + encodeURIComponent(query || "")); }catch(e){ _arp=Promise.reject(e); }
      Promise.resolve(_arp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0029B */
        if (d && d.ok && d.artist){
          if (S.artistScrollToAlbumGrid && !(d.artist.albums && d.artist.albums.length)){
            _artistFallbackAlbumSearch(d.artist.koreanName || d.artist.name || query, "앨범 정보가 비어 있어 앨범 검색으로 이동해요");
            return;
          }
          S.artistPage = d.artist;
          S.artistPage.loading = false;
          renderArtistSheet();
        } else {
          if (S.artistScrollToAlbumGrid){
            _artistFallbackAlbumSearch(query, "가수 앨범 목록이 없어 앨범 검색으로 이동해요");
            return;
          }
          S.artistPage.loading = false;
          S.artistPage.err = "가수 정보를 못 가져왔어요. 다시 눌러 주세요.";
          renderArtistSheet();
        }
      }).catch(function(){
        if (!S.artistPage) return;
        if (S.artistScrollToAlbumGrid){
          _artistFallbackAlbumSearch(query, "가수 앨범 목록을 못 가져와 앨범 검색으로 이동해요");
          return;
        }
        S.artistPage.loading = false;
        S.artistPage.err = "가수 정보를 못 가져왔어요. 연결을 확인하고 다시 눌러 주세요.";
        renderArtistSheet();
      });
    };
    if (!browseId && query){
      var _asp=null; /* 261221-MD0029B 동기 오류여도 가수 찾기 실패 길로 가요 */
      try{ _asp=fetch(API + "/artist-search?q=" + encodeURIComponent(query)); }catch(e){ _asp=Promise.reject(e); }
      Promise.resolve(_asp).then(function(r){ return r.json(); }).then(function(sd){ /* 261221-MD0029B */
        var bid = (sd && sd.ok && sd.artist && sd.artist.browseId) ? sd.artist.browseId : "";
        if (!bid && S.artistScrollToAlbumGrid){
          _artistFallbackAlbumSearch(query, "가수 앨범 목록이 없어 앨범 검색으로 이동해요");
          return;
        }
        _fetchArtist(bid);
      }).catch(function(){ _fetchArtist(""); });
    } else {
      _fetchArtist(browseId);
    }
  }
  function closeArtist(){
    var el = $("artistSheet");
    if (el) el.classList.remove("open");
    artistBackEl(false);
    S.artistPage = null;
  }
  function renderArtistSheet(){
    var el = artistSheetEl();
    if (!S.artistPage){ el.classList.remove("open"); return; }
    el.innerHTML = artistSheetHtml();
    /* 261218-10108: 가수 플레이리스트(유튜버 모음) 구역 — 대표곡/앨범 아래, 조회수순 */
    if (S.artistPage && !S.artistPage.loading && !S.artistPage.err){
      el.insertAdjacentHTML("beforeend", artistCompHtml());
      loadArtistComp();
    }
    el.classList.add("open");
    artistBackEl(true);
    if (!S.artistPage.loading && S.artistScrollToAlbum){
      S.artistScrollToAlbum = false;
      var box = el.querySelector("#artistAlbumBox");
      if (box) requestAnimationFrame(function(){ box.scrollIntoView({ block: "start" }); });
    }
    if (!S.artistPage.loading && S.artistScrollToAlbumGrid){
      S.artistScrollToAlbumGrid = false;
      var gr = el.querySelector(".album-grid");
      var sec = gr ? (gr.closest(".a-sec") || gr) : null;
      if (sec) requestAnimationFrame(function(){ sec.scrollIntoView({ block: "start" }); });
    }
  }
  function fmtViews(n){
    n = (typeof n === "number" && isFinite(n) && n > 0) ? n : ((typeof n === "string" && /^\d+(\.\d+)?$/.test(n.trim())) ? Number(n) : 0); /* 261221-MD0044B 조회수는 숫자만 세요 */
    if (n >= 100000000) return (n / 100000000).toFixed(1).replace(/\.0$/, "") + "억";
    if (n >= 10000) return Math.round(n / 10000) + "만";
    if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "천";
    return String(n);
  }
  function artistCompKey(){
    var p = S.artistPage || {};
    var _cks = function(v){ return typeof v === "string" ? v : ((typeof v === "number" && isFinite(v)) ? String(v) : ""); }; /* 261221-MD0044B 모음 키는 글자·숫자만 써요 */
    return _cks(p.browseId) || _cks(p.koreanName) || _cks(p.name) || _cks(p.query); /* 261221-MD0044B */
  }
  function artistCompHtml(){
    var c = S.artistComp || {};
    var _compList = Array.isArray(c.list) ? c.list.filter(function(v){ return v && typeof v === "object"; }) : []; // 261220-MD1910A
    var body;
    if (c.key !== artistCompKey() || c.loading){
      body = '<div class="empty"><span class="spin"></span> 모음 영상 찾는 중…</div>';
    } else if (!_compList.length){ // 261220-MD1910A
      body = '<div class="empty">이 가수 모음 영상을 아직 못 찾았어요.</div>';
    } else {
      var _cvs = function(v){ return typeof v === "string" ? v : ((typeof v === "number" && isFinite(v)) ? String(v) : ""); }; /* 261221-MD0044B 모음 영상은 글자·숫자만 보여줘요 */
      body = '<div class="list">' + _compList.map(function(v){ // 261220-MD1910A
        var _vid = _cvs(v.videoId); /* 261221-MD0044B */
        var sub = [_cvs(v.channel), (fmtViews(v.views) !== "0" ? "조회수 " + fmtViews(v.views) : ""), ((typeof v.duration === "number" && isFinite(v.duration) && v.duration > 0) ? fmt(v.duration) : "")].filter(Boolean).join(" · "); /* 261221-MD0044B */
        var art = (typeof v.thumb === "string" && v.thumb) ? '<img loading="lazy" src="' + esc(v.thumb) + '" alt="">' : IC.note; /* 261221-MD0044B */
        return '<div class="row" data-id="comp:' + esc(_vid) + '">' + /* 261221-MD0044B */
          '<div class="thumb">' + art + '</div>' +
          '<div class="meta"><div class="title">' + esc(_cvs(v.title)) + '</div><div class="sub">' + esc(sub) + '</div></div>' + /* 261221-MD0044B */
          '<div class="acts"><button class="pbtn play" data-act="artist-comp-play" data-id="' + esc(_vid) + '" title="듣기">' + IC.play + '</button></div></div>'; /* 261221-MD0044B */
      }).join("") + '</div>';
    }
    var n = (c.key === artistCompKey()) ? _compList.length : 0; // 261220-MD1910A
    return '<div class="a-sec" id="artistCompBox">' + sectionHead("플레이리스트", n ? n + "개 · 조회수순" : "유튜버 모음 · 조회수순", "") + body + '</div>';
  }
  function loadArtistComp(){
    var p = S.artistPage || {};
    var key = artistCompKey();
    if (!key) return;
    if (S.artistComp && S.artistComp.key === key && (S.artistComp.loading || S.artistComp.list)) return;
    S.artistComp = { key: key, loading: true, list: null };
    var _lns = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0044B 모음 검색 이름은 글자만 써요 */
    var name = _lns(p.koreanName) || _lns(p.name) || _lns(p.query); /* 261221-MD0044B */
    var names = [p.koreanName, p.name, p.query].map(_lns).filter(Boolean).map(function(x){ return x.toLowerCase(); }); /* 261221-MD0044B */
    var _acp=null; /* 261221-MD0029B 동기 오류여도 모음 불러오는 중 표시가 풀려요 */
    try{ _acp=fetch(API + "/yt-search?q=" + encodeURIComponent(name + " 플레이리스트 모음")); }catch(e){ _acp=Promise.reject(e); }
    Promise.resolve(_acp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0029B */
      if (!S.artistComp || S.artistComp.key !== key) return;
      var seen = {}, list = [];
      ((d && Array.isArray(d.results)) ? d.results : []).forEach(function(r){ // 261220-MD1910A
        if (!r || typeof r !== "object") return; // 261220-MD1910A
        var _rvs = function(v){ return typeof v === "string" ? v : ((typeof v === "number" && isFinite(v)) ? String(v) : ""); }; /* 261221-MD0044B 모음 결과는 글자·숫자만 담아요 */
        var vid = _rvs(r.videoId) || _rvs(r.video_id) || _rvs(r.id); /* 261221-MD0044B */
        var title = (typeof r.title === "string" ? r.title : ""); /* 261221-MD0044B */
        if (!vid || !title || seen[vid]) return;
        var low = title.toLowerCase();
        var hasName = names.some(function(n){ return n && low.indexOf(n) >= 0; });
        var isComp = (typeof isCompilation === "function" && isCompilation(r)) || /모음|플레이리스트|playlist|메들리|full\s*album/i.test(title);
        if (!isComp) return;
        if (!hasName && /공부|카페|재즈|수면|집중|노동요|매장|study|cafe|jazz|sleep|focus/i.test(title)) return;
        if (!hasName && !(+r.duration >= 1200)) return;
        seen[vid] = 1;
        var _rvn = function(v){ return (typeof v === "number" && isFinite(v) && v > 0) ? v : ((typeof v === "string" && /^\d+(\.\d+)?$/.test(v.trim())) ? Number(v) : 0); }; /* 261221-MD0044B */
        list.push({ videoId: vid, title: title, channel: _rvs(r.channel) || _rvs(r.artist), /* 261221-MD0044B */
          views: _rvn(r.views) || _rvn(r.view_count) || _rvn(r.viewCount), /* 261221-MD0044B */
          duration: _rvn(r.duration), thumb: (typeof r.thumbnail === "string" && r.thumbnail) ? r.thumbnail : ((typeof r.thumb === "string") ? r.thumb : "") }); /* 261221-MD0044B */
      });
      list.sort(function(a, b){ return b.views - a.views; });
      S.artistComp = { key: key, loading: false, list: list.slice(0, 12) };
      var box = document.getElementById("artistCompBox");
      if (box && S.artistPage && artistCompKey() === key) box.outerHTML = artistCompHtml();
      /* 261218-10108: 검색 응답에 조회수가 없어 video-stats로 받아 조회수순으로 다시 정렬 */
      var ids = S.artistComp.list.map(function(v){ return v.videoId; });
      if (ids.length && !S.artistComp.list.some(function(v){ return v.views; })){
        var _vsp=null; /* 261221-MD0031A 동기 오류여도 모음 목록이 비지 않아요 */
        try{ _vsp=fetch(API + "/video-stats?ids=" + encodeURIComponent(ids.slice(0, 20).join(","))); }catch(e){ _vsp=Promise.reject(e); }
        Promise.resolve(_vsp).then(function(r){ return r.json(); }).then(function(sd){ /* 261221-MD0031A */
          if (!S.artistComp || S.artistComp.key !== key) return;
          var stats = (sd && sd.stats && typeof sd.stats === "object" && !Array.isArray(sd.stats)) ? sd.stats : {}; // 261220-MD1910A
          S.artistComp.list.forEach(function(v){ var _st = stats[v.videoId]; if (_st && typeof _st === "object") v.views = +_st.views || 0; }); // 261220-MD1910A
          S.artistComp.list.sort(function(a, b){ return b.views - a.views; });
          var b2 = document.getElementById("artistCompBox");
          if (b2 && S.artistPage && artistCompKey() === key) b2.outerHTML = artistCompHtml();
        }).catch(function(){});
      }
    }).catch(function(){
      if (!S.artistComp || S.artistComp.key !== key) return;
      S.artistComp = { key: key, loading: false, list: [] };
      var box = document.getElementById("artistCompBox");
      if (box) box.outerHTML = artistCompHtml();
    });
  }
  function artistSortMode(){
    if (!S._artistSortLoaded){
      S._artistSortLoaded = true;
      try { S.artistSort = localStorage.getItem("mw_artist_sort") || "latest"; } catch(e){ S.artistSort = "latest"; }
    }
    return S.artistSort;
  }
  function artistSortLabel(){
    var m = artistSortMode();
    if (m === "latest") return "최신순";
    if (m === "album") return "앨범순";
    return "인기순";
  }
  function artistSongsSorted(){
    var all = ((S.artistPage && S.artistPage.songs) || []).filter(function(s){
      return !(typeof isNonMusicItem === "function" && isNonMusicItem(s));
    });
    var official = all.filter(function(s){ return s.official; });
    var list = official.length ? official : all;
    var m = artistSortMode();
    if (m === "latest"){
      list.sort(function(a, b){
        var da = String(a.date || a.release_date || ""), db = String(b.date || b.release_date || "");
        if (!da && db) return 1; if (da && !db) return -1;
        return db < da ? -1 : (db > da ? 1 : (+b.views || 0) - (+a.views || 0));
      });
    } else if (m === "album"){
      list.sort(function(a, b){
        var aa = String(a.album || ""), ab = String(b.album || "");
        if (!aa && ab) return 1; if (aa && !ab) return -1;
        var c = aa.localeCompare(ab); if (c) return c;
        return (+a.track_no || +a.trackNo || 999) - (+b.track_no || +b.trackNo || 999);
      });
    } else {
      list.sort(function(a, b){
        var va = +a.views || 0, vb = +b.views || 0;
        if (!va && vb) return 1; if (va && !vb) return -1;
        return vb - va;
      });
    }
    return list;
  }
  function artistSongRow(s){
    var vid = s.videoId || s.id || "";
    var offc = s.official ? '<span class="offc">공식</span>' : "";
    var sub = [s.artist || "", s.duration ? fmt(s.duration) : "", s.views ? "조회수 " + fmtViews(s.views) : "", s.date || ""].filter(Boolean).join(" · ");
    var th = s.thumbnail || s.thumb || "";
    var art = th ? '<img loading="lazy" src="' + esc(th) + '" alt="">' : IC.note;
    return '<div class="row" data-id="yt:' + esc(vid) + '">' +
      '<div class="thumb">' + art + '</div>' +
      '<div class="meta"><div class="title">' + esc(cleanTitle(s.title) || s.title) + offc + '</div><div class="sub">' + esc(sub) + '</div></div>' +
      '<div class="acts"><button class="pbtn play" data-act="artist-song-play" data-id="' + esc(vid) + '" title="듣기">' + IC.play + '</button>' +
      '<button class="pbtn" data-act="artist-song-add" data-id="' + esc(vid) + '" title="플리에 담기">+</button>' +
      '<button class="pbtn dl" data-act="artist-song-dl" data-id="' + esc(vid) + '" title="파일로 저장">' + IC.download + '</button></div></div>';
  }
  function artistSheetHtml(){
    var p = S.artistPage;
    if (!p) return "";
    var head = '<div class="a-grab"><i></i></div>' +
      '<div class="a-top"><button class="pbtn" data-act="artist-back" title="닫기">‹</button>' +
      '<span style="flex:1"></span><button class="pbtn" data-act="artist-back" title="닫기">' + IC.close + '</button></div>';
    if (p.loading){
      return head + '<div class="empty" style="padding:40px 16px"><span class="spin"></span> 가수 정보 가져오는 중…<br>처음에는 조금 걸릴 수 있어요.</div>';
    }
    if (p.err){
      return head + '<div class="err" style="margin:16px"><b>' + esc(p.err) + '</b><br><br><button class="big-btn hot" data-act="artist-retry">다시 가져오기</button></div>';
    }
    var info = [];
    if (p.subscribers) info.push("구독자 " + esc(p.subscribers));
    if (p.monthlyListeners) info.push("월간 청취자 " + esc(p.monthlyListeners));
    var img = p.thumb ? '<img src="' + esc(p.thumb) + '" alt="">' : IC.note;
    var h = head + '<div class="a-head">' + img + '<h2>' + esc(p.name) + '</h2>' +
      (info.length ? '<div class="a-info">' + info.join(" · ") + '</div>' : "") +
      (p.description ? '<div class="a-info" style="margin-top:6px">' + esc(p.description) + '</div>' : "") + '</div>';
/* @@MW-SLICE-END@@ */
/* --- 원문 4151-4486행: // ---------- 제목 정리 (Lyrics·가사·MV 같은 잡다한 말 빼기) ----------  --- */
      S.artistTrackCache[key] = t;
      cb(t);
    }).catch(function(){
      if (_t < 5){ setTimeout(function(){ resolveArtistTrack(title, artistName, cb, _t + 1); }, 1000); return; }
      cb(null);
    });
  }
  function artistAlbumTracks(ab){
    return (ab.tracks || []).map(function(tr){
      return { title: tr.title, artist: ((tr.artists || [])[0] || (S.artistPage && S.artistPage.name) || ""), album: ab.title, duration: tr.duration_seconds || 0 };
    });
  }
  function artistResolveAll(ab, onOne, onDone){
    var list = artistAlbumTracks(ab);
    var i = 0, done = 0;
    function next(){
      if (i >= list.length){ onDone(done); return; }
      var batch = list.slice(i, i + 3); i += 3;
      var pend = batch.length;
      batch.forEach(function(tr){
        resolveArtistTrack(tr.title, tr.artist, function(t){
          if (t){ done++; onOne(t, tr); }
          if (--pend === 0) next();
        });
      });
    }
    next();
  }
  function artistAddToPlaylist(t){
    if (S.playlist.some(function(x){ return String(x.id) === String(t.id); })) return false;
    S.playlist.unshift(t); savePl(); return true;
  }
  function artistSongObj(s){
    return { id: "yt:" + (s.videoId || s.id), videoId: s.videoId || s.id, title: s.title,
      artist: s.artist || (S.artistPage && S.artistPage.name) || "", duration: s.duration,
      thumb: s.thumbnail || s.thumb || "", isYt: true, official: s.official };
  }
  function artistOpenFull(){
    var f = $("full");
    if (f) f.classList.add("open");
    try { ctlCleanSet(true); } catch(e){}
    if (S.cur){ try { tintBg(thumbFor(S.cur)); } catch(e){} }
  }
  document.addEventListener("keydown", function(e){
    if (e.key === "Escape" && S.artistPage){ closeArtist(); }
  });
  function playArtistComp(vid){
    var v = ((S.artistComp && S.artistComp.list) || []).filter(function(x){ return String(x.videoId) === String(vid); })[0];
    if (!v) return;
    var t = { id: "yt:" + v.videoId, videoId: v.videoId, title: v.title,
      artist: v.channel || (S.artistPage && S.artistPage.name) || "", duration: v.duration, thumb: v.thumb, isYt: true };
    playTrack(t, [t]);
    artistOpenFull();
  }
  function onArtistSheetClick(e){
    var b = e.target.closest("button[data-act]");
    if (!b){
      var row = e.target.closest(".row[data-id]");
      if (row){
        var rawId = String(row.dataset.id || "");
        if (rawId.indexOf("comp:") === 0){ playArtistComp(rawId.slice(5)); return; }
        var vid = rawId.replace(/^yt:/, "");
        var sng0 = ((S.artistPage && S.artistPage.songs) || []).filter(function(x){ return String(x.videoId || x.id) === vid; })[0];
        if (sng0){
          var songs0 = artistSongsSorted();
          playTrack(artistSongObj(sng0), songs0.map(artistSongObj));
          artistOpenFull();
        }
      }
      return;
    }
    var act = b.dataset.act, id = b.dataset.id;
    if (act === "artist-back"){ closeArtist(); return; }
    if (act === "artist-album-search"){
      var p0 = S.artistPage || {};
      _artistFallbackAlbumSearch(p0.koreanName || p0.name || p0.query || "", "");
      return;
    }
    if (act === "artist-retry"){
      var p = S.artistPage;
      if (p) openArtist(p.browseId, p.query || "");
      return;
    }
    if (act === "artist-play-all"){
      var songs = artistSongsSorted();
      if (!songs.length){ toast("들을 곡이 없어요"); return; }
      playTrack(artistSongObj(songs[0]), songs.map(artistSongObj));
      artistOpenFull();
      return;
    }
    if (act === "artist-shuffle"){
      var ss = artistSongsSorted();
      if (!ss.length){ toast("들을 곡이 없어요"); return; }
      var sh = ss.slice();
      for (var i = sh.length - 1; i > 0; i--){ var j = Math.floor(Math.random() * (i + 1)); var tmp = sh[i]; sh[i] = sh[j]; sh[j] = tmp; }
      playTrack(artistSongObj(sh[0]), sh.map(artistSongObj));
      artistOpenFull();
      return;
    }
    if (act === "artist-sort"){
      var _modes = ["latest", "views", "album"];
      S.artistSort = _modes[(_modes.indexOf(artistSortMode()) + 1) % _modes.length];
      try { localStorage.setItem("mw_artist_sort", S.artistSort); } catch(e){}
      renderArtistSheet();
      return;
    }
    if (act === "artist-album-back"){
      S.artistAlbumOpen = ""; S.artistScrollToAlbumGrid = true; renderArtistSheet(); return;
    }
    if (act === "artist-album"){
      if (S.artistAlbumOpen === id){
        S.artistAlbumOpen = ""; renderArtistSheet(); return;
      }
      S.artistAlbumOpen = id; S.artistScrollToAlbum = true;
      if (S.artistAlbum[id]){ renderArtistSheet(); return; }
      S.artistAlbumLoading = id; renderArtistSheet();
      var _aap=null; /* 261221-MD0022C 동기 오류여도 불러오는 중 표시가 풀려요 */
      try{ _aap=fetch(API + "/album?id=" + encodeURIComponent(id)); }catch(e){ _aap=Promise.reject(e); }
      Promise.resolve(_aap).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0022C */
        if (d && d.ok && d.album){
          S.artistAlbum[id] = d.album;
        } else {
          S.artistAlbum[id] = { id: id, title: "", tracks: [] };
        }
        S.artistAlbumLoading = "";
        renderArtistSheet();
      }).catch(function(){ S.artistAlbumLoading = ""; renderArtistSheet(); });
      return;
    }
    if (act === "artist-album-play"){
      var ab = S.artistAlbum[id];
      if (!ab){ toast("앨범을 먼저 열어 주세요"); return; }
      toast("앨범 곡 찾는 중…");
      var first = true;
      artistResolveAll(ab, function(t){
        if (first){ first = false; playTrack(t, [t]); artistOpenFull(); }
        else { S.queue.push(t); saveQueue(); }
      }, function(n){
        toast(n ? n + "곡을 줄 세웠어요" : "앨범 곡을 못 찾았어요");
      });
      return;
    }
    if (act === "artist-album-add"){
      var ab2 = S.artistAlbum[id];
      if (!ab2){ toast("앨범을 먼저 열어 주세요"); return; }
      toast("앨범 곡 담는 중…");
      artistResolveAll(ab2, function(t){
        artistAddToPlaylist(t);
      }, function(n){
        toast(n ? n + "곡을 내 플리에 담았어요" : "담을 곡을 못 찾았어요");
      });
      return;
    }
    if (act === "artist-track-play"){
      var an = (S.artistPage && S.artistPage.name) || "";
      resolveArtistTrack(b.dataset.ti || "", an, function(t){ if (t){ playTrack(t); artistOpenFull(); } });
      return;
    }
    if (act === "artist-track-add"){
      var an2 = (S.artistPage && S.artistPage.name) || "";
      resolveArtistTrack(b.dataset.ti || "", an2, function(t){
        if (!t) return;
        toast(artistAddToPlaylist(t) ? "내 플리에 담았어요" : "이미 플리에 있어요");
      });
      return;
    }
    if (act === "artist-comp-play"){ playArtistComp(id); return; }
    if (act === "artist-song-play"){
      var sng = ((S.artistPage && S.artistPage.songs) || []).filter(function(x){ return String(x.videoId || x.id) === String(id); })[0];
      if (sng){
        var songs2 = artistSongsSorted();
        playTrack(artistSongObj(sng), songs2.map(artistSongObj));
        artistOpenFull();
      }
      return;
    }
    if (act === "artist-song-dl"){
      var sngd = ((S.artistPage && S.artistPage.songs) || []).filter(function(x){ return String(x.videoId || x.id) === String(id); })[0];
      if (sngd) dlTrack(artistSongObj(sngd));
      else dlTrack({ id: "yt:" + id, videoId: id, isYt: true });
      return;
    }
    if (act === "artist-song-add"){
      var s2 = ((S.artistPage && S.artistPage.songs) || []).filter(function(x){ return String(x.videoId || x.id) === String(id); })[0];
      if (s2){
        toast(artistAddToPlaylist(artistSongObj(s2)) ? "내 플리에 담았어요" : "이미 플리에 있어요");
      }
      return;
    }
  }

  var NL_MOOD_CHIPS = [
    { label: "비 오는 날 감성", q: "비 오는 날 잔잔한 노래" },
    { label: "출근길 상쾌한 곡", q: "출근길 기분 좋아지는 팝" },
    { label: "새벽 잔잔한 발라드", q: "새벽에 듣기 좋은 발라드" },
    { label: "운동할 때 신나는 곡", q: "운동할 때 신나는 노래" },
    { label: "가사로 곡 찾기", q: "__LYR_FIND__" }
  ];
  function nlSearchChipsHtml(){
    return '<div class="nl-chips">' + NL_MOOD_CHIPS.map(function(c){
      return '<button class="chip nl-chip" data-act="search-nl-chip" data-q="' + esc(c.q) + '">' + esc(c.label) + '</button>';
    }).join("") + '</div>';
  }
  function nlMoodKeywords(q){
    var s = String(q || "").toLowerCase();
    var map = [
      { re: /비|장마|우울|슬픔/, words: ["비","rain","발라드","잔잔","어쿠스틱","이별"] },
      { re: /출근|아침|상쾌|모닝/, words: ["아침","모닝","상쾌","산뜻","팝","인디","청량"] },
      { re: /새벽|밤|잠|자장가|위로/, words: ["새벽","밤","발라드","잔잔","피아노","로파이","위로"] },
      { re: /운동|헬스|러닝|신나|드라이브/, words: ["운동","러닝","신나","댄스","힙합","드라이브","에너지"] },
      { re: /집중|공부|작업|독서/, words: ["집중","공부","피아노","클래식","로파이","재즈","연주"] }
    ];
    var out = [];
    map.forEach(function(m){ if (m.re.test(s)) out = out.concat(m.words); });
    return out;
  }
  function doSearch(q, attempt){
    q = String(q || "").trim();
    if (!q) return;
    if (q.indexOf("가사:") === 0 || q.indexOf("가사로 ") === 0){
      var lyrQ = q.replace(/^가사[:\s]+|^가사로\s+/, "").trim();
      if (!lyrQ && typeof lyrFindOpen === "function"){ lyrFindOpen(); return; }
      q = lyrQ ? (lyrQ + " 가사") : q;
    }
    saveRecentQ(q);
    S.lastQ = q;
    S.artistHit = null;
    if (S.searchScope === "mine"){
      S.searching = false; S.searchErr = "";
      var needle = q.toLowerCase();
      var moodWords = nlMoodKeywords(q);
      S.searchRes = groupSameSong(myLibrary().filter(function(t){
        var hay = ((t.title || t.name || "") + " " + (t.artist || t.channel || "") + " " + (t.album || "") + " " + ((t.tags || []).join(" "))).toLowerCase();
        if (hay.indexOf(needle) >= 0) return true;
        for (var i = 0; i < moodWords.length; i++){
          if (hay.indexOf(moodWords[i].toLowerCase()) >= 0) return true;
        }
        return false;
      }).map(function(t){
        return { id: t.id, videoId: t.videoId || "", title: t.title || t.name, artist: t.artist || t.channel || "", channel: t.artist || t.channel || "", duration: t.duration, thumb: t.thumb || "", thumbnail: t.thumb || "", official: t.official, tags: t.tags };
      }));
      render();
      return;
    }
    /* 261212-128: 같은 검색어는 캐시로 바로 보여줘요(필터 전환 시 재검색 방지) */
    if (!attempt && searchCache[q]){
      S.searching = false; S.searchErr = ""; S.searchSecs = 0;
      S.searchRes = searchCache[q].slice();
      render();
      return;
    }
    if (searchAbort){ try { searchAbort.abort(); } catch(e){} searchAbort = null; }
    S.searching = true; S.searchErr = ""; S.searchSecs = 0; render();
    fetchArtistHit(q);
    /* AP064: 첫 검색이 30초 넘게 걸리기도 해서, 몇 초째 찾고 있는지 보여줘요 */
    try { clearInterval(searchTick); } catch(e){}
    searchTick = setInterval(function(){
      if (!S.searching){ clearInterval(searchTick); return; }
      S.searchSecs = (S.searchSecs || 0) + 1;
      var el = $("searchTick");
      if (el) el.textContent = " " + S.searchSecs + "초";
    }, 1000);
    var ctrl = null, timer = null;
    try { ctrl = new AbortController(); } catch(e){}
    var url = API + "/yt-search?q=" + encodeURIComponent(q);
    var opts = {};
    /* 261212-128: 45초 + 자동 재시도로 최대 90초까지 기다리던 것을 첫 20초/재시도 12초로 줄여요 */
    var waitMs = (attempt ? 12000 : 20000);
    if (ctrl){
      opts.signal = ctrl.signal;
      searchAbort = ctrl;
      timer = setTimeout(function(){ try { ctrl.abort(); } catch(e){} }, waitMs);
    }
    /* 261221-MD0032B: fetch가 동기로 던져도 실패·재시도 길로 가게 Promise.reject로 바꿔요 */
    var _sp;
    try { _sp = fetch(url, opts); } catch(e){ _sp = Promise.reject(e); }
    _sp.then(function(r){
      if (!r.ok) throw new Error("검색 결과를 불러오지 못했어요 (" + r.status + ")");
      return r.text();
    }).then(function(txt){
      if (timer) clearTimeout(timer); /* 261220-MD2146B 본문 다 읽은 뒤에야 타이머 해제, 멈추면 재시도로 넘어가요 */
      var d;
      try { d = JSON.parse(txt); } catch(e){ throw new Error("검색 결과를 읽지 못했어요"); }
      if (!d || d.ok === false || !Array.isArray(d.results)) throw new Error("검색 결과가 비었어요");
      return d.results;
    }).then(function(res){
      S.searching = false;
      S.searchRes = res.filter(function(r){ return r && typeof r === "object"; }).map(function(r){ // 261220-MD1910A
        var vid = r.videoId || r.video_id || r.id || "";
        r.raw_title = decodeEntities(r.title);
        var pd = parseTrack(decodeEntities(r.title), decodeEntities(r.artist || r.channel || ""));
        r.videoId = vid;
        r.id = vid ? "yt:" + vid : (r.id || "");
        r.isYt = !!vid;
        r.title = pd.title;
        r.artist = pd.artist;
        r.thumb = r.thumbnail || r.thumb || "";
        return r;
      });
      /* 261212-135: 제목이 비어 있는 행은 결과에서 빼요 */
      S.searchRes = S.searchRes.filter(function(r){ return !!(r.title && String(r.title).trim()); });
      S.searchRes = dedupeYt(S.searchRes);
      S.searchRes.forEach(function(r){ r._cat = classifyYt(r); });
      S.searchRes = dedupeYtSame(S.searchRes);
      /* 261212-134: 플레이리스트·모음·영화 장면 클립은 곡 결과에서 빼요 (직접 검색한 경우는 유지) */
      S.searchRes = filterJunkYt(S.searchRes, q);
      /* 261212-134: 같은 곡(제목+가수)은 대표 1개만 남기고 나머지는 '다른 영상'으로 접어요 */
      S.searchRes = groupSameSong(S.searchRes);
      var _wantComp = queryWantsCompilation(q);
      S.searchRes.sort(function(a, b){
        if (!_wantComp){
          var ia = isCompilation(a), ib = isCompilation(b);
          if (ia !== ib) return ia - ib;
        }
        var ca = SEARCH_CAT_ORDER[a._cat] || 6, cb = SEARCH_CAT_ORDER[b._cat] || 6;
        if (ca !== cb) return ca - cb;
        return isCompilation(a) - isCompilation(b);
      });
      try {
        var topIds = S.searchRes.slice(0, 3).map(function(r){ return r.videoId || r.video_id || r.id; }).filter(Boolean);
        if (topIds.length) fetch(API + "/warmup-search?ids=" + encodeURIComponent(topIds.join(","))).catch(function(){});
      } catch(e){}
      if (!res.length) S.searchErr = "";
      try { searchCache[q] = S.searchRes.slice(); } catch(e){}
      searchAbort = null;
      render();
    }).catch(function(err){
      if (timer) clearTimeout(timer);
      if (attempt < 1){
        toast("검색이 느려서 다시 찾는 중…");
        setTimeout(function(){ doSearch(q, attempt + 1); }, 1200);
        return;
      }
      S.searching = false;
      searchAbort = null;
      S.searchRes = [];
      var msg = (err && err.name === "AbortError") ? "검색이 45초 안에 끝나지 않았어요. 연결을 확인하고 다시 눌러 주세요."
        : "검색이 안 됐어요" + ((err && err.message) ? " (" + err.message + ")" : ". 연결을 확인하고 다시 눌러 주세요.");
      S.searchErr = msg;
      render();
    });
  }

  /* ---------- 큐 ---------- */
  function renderQueue(){
    var list = $("qList");
    if (!list) return;
    var _n = S.queue.length;
    $("qCount").textContent = _n ? _n + "곡" : "";
    if (!_n){
      list.innerHTML = '<div class="q-empty">아직 담은 곡이 없어요.<br>곡 옆 <b>다음</b>을 누르면 여기에 차곡차곡 쌓여요.</div>';
      renderPrevNext();
      return;
    }
    list.innerHTML = S.queue.map(function(t, i){
      var now = (i === S.qidx);
      var art = thumbSm(t);
      return '<div class="q-row' + (now ? " now" : "") + '" data-qact="play" data-i="' + i + '" role="button" tabindex="0">' +
        '<button class="q-art" data-qact="play" data-i="' + i + '" aria-label="틀기">' +
          (art ? '<img src="' + art + '" alt="" loading="lazy" decoding="async">' : IC.note) +
        '</button>' +
        '<span class="q-idx">' + (i + 1) + '</span>' +
        '<div class="meta"><div class="title">' + esc(cleanTitle(t.title || t.name) || t.title || t.name) + (t.official ? '<span class="offc">공식</span>' : "") + '</div>' +
        '<div class="sub">' + esc(t.artist || "가수 미상") + (now ? ' · 지금 듣는 곡' : '') + '</div></div>' +
        '<div class="q-btns">' +
        '<button class="q-ib" data-qact="up" data-i="' + i + '" title="위로" aria-label="위로"' + (i === 0 ? ' disabled' : '') + '>' + IC.up + '</button>' +
        '<button class="q-ib" data-qact="down" data-i="' + i + '" title="아래로" aria-label="아래로"' + (i === _n - 1 ? ' disabled' : '') + '>' + IC.down + '</button>' +
        '<button class="q-ib del" data-qact="del" data-i="' + i + '" title="빼기" aria-label="빼기">' + IC.close + '</button>' +
        '</div></div>';
    }).join("");
    renderPrevNext();
  }
  /* 261214-19 (keyring_5): 재생 버튼 옆 '지금 재생 목록'.
     전체화면 목록을 위에 띄우되 아래 플레이어는 그대로 둔다(닫으면 원래 화면으로 돌아옴). */
  function mwOpenPlaylist(){
    var sh = $("qsheet");
    if (!sh) return;
    var tt = $("qTitle");
    if (tt) tt.textContent = "지금 재생 목록";
    renderQueue();
    var _full = $("full");
    if (_full && _full.classList.contains("open")) sh.classList.add("over-full");
    else sh.classList.remove("over-full");
    sh.classList.add("open");
    var cur = sh.querySelector(".q-row.now");
    if (cur && cur.scrollIntoView){
      setTimeout(function(){ try { cur.scrollIntoView({ block: "center" }); } catch(e){ try { cur.scrollIntoView(); } catch(e2){} } }, 30);
    }
  }
  window.mwOpenPlaylist = mwOpenPlaylist;
  function queueNext(t){
    /* 261212-139: '다음에 듣기'가 같은 곡을 두 번 담던 문제.
       - 지금 듣고 있는 곡은 담지 않아요(자기 다음에 자기가 또 들어가던 원인).
       - 큐에 이미 있는 곡은 또 담지 않고 자리만 다음으로 옮겨요. */
    if (!t || !t.id) return;
    var tid = String(t.id);
    var curId = (S.cur && S.cur.id != null) ? String(S.cur.id) : ((S.qidx >= 0 && S.queue[S.qidx]) ? String(S.queue[S.qidx].id) : "");
    if (curId && tid === curId){ toast("지금 듣고 있는 곡이에요"); return; }
    var at = -1;
    for (var i = 0; i < S.queue.length; i++){ if (String(S.queue[i].id) === tid){ at = i; break; } }
    if (at >= 0){
      if (S.qidx >= 0 && at === S.qidx + 1){ toast("이미 다음 곡이에요"); return; }
      if (at === S.qidx){ toast("지금 듣고 있는 곡이에요"); return; }
      var item = S.queue.splice(at, 1)[0];
      if (S.qidx >= 0 && at < S.qidx) S.qidx--;
      var ins = (S.qidx >= 0 && S.qidx < S.queue.length) ? S.qidx + 1 : S.queue.length;
      S.queue.splice(ins, 0, item);
      saveQueue(); renderQueue();
      toast("다음 곡으로 옮겼어요");
      return;
    }
    if (S.queue.length && S.qidx >= 0 && S.qidx < S.queue.length){
      S.queue.splice(S.qidx + 1, 0, t);
    } else {
      S.queue.push(t);
    }
    saveQueue(); renderQueue();
    toast("다음에 듣도록 담았어요");
  }
  function queueAdd(t){
    if (!t) return;
    S.queue.push(t);
    saveQueue(); renderQueue();
    toast("큐 끝에 담았어요");
  }

  /* ---------- 제목 정리 (Lyrics·가사·MV 같은 잡다한 말 빼기) ---------- */
  /* 261219: '설명 | 가수_곡 | 수트댄스' 꼴 영상 제목에서 가수·곡만 뽑아요 */
  function pipeArtistTitle(s){
    var segs = String(s || "").split(/\s*\|\s*/).map(function(x){ return x.trim(); }).filter(Boolean);
    if (segs.length < 2) return null;
    for (var i = 0; i < segs.length; i++){
      var m = segs[i].match(/^([A-Za-z][A-Za-z0-9.'-]*(?:\s+[A-Za-z][A-Za-z0-9.'-]*)*)_([A-Za-z0-9][^_]*)$/);
      if (m) return { artist: m[1].trim(), title: m[2].trim(), first: segs[0] };
    }
    return null;
  }
  function displayArtist(t){
    var a = String((t && t.artist) || "").trim();
    var p = pipeArtistTitle(t && (t.raw_title || t.title || t.name));
    if (p && (!a || a === p.first || a.length > p.artist.length + 6)){
      var alias = { "triples": "트리플에스" };
      return alias[p.artist.toLowerCase()] || p.artist;
    }
    return a;
  }
  /* 261219-1109: 검수 오류 패턴 — 영상 꼬리말 조각과 뉴스성 제목 키워드 */
  var TITLE_JUNK_SEG = /^(수트댄스|suit\s*dance|performance|퍼포먼스|무대영상|방송\s*공연|직캠|fancam|dance\s*practice|안무\s*영상|연습\s*영상|official.*|mv|m\/v|lyrics?|가사.*|audio|teaser|live|remix|remaster|인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|엠카운트다운|m\s*countdown|쇼미더머니.*|smtm.*)$/i;
  var NEWS_TITLE = /(예매\s*관심|관심\s*속|관심도|트렌드|뉴스|속보|화제|근황|실시간\s*검색|검색어\s*순위|케이팝\s*트렌드|kpop\s*trend|하이라이트|한도초과|모아보기|몰아보기|됐다며|비주얼\s*쇼크)/i;
  function isNonMusicTrack(t){
    if (!t) return true;
    var s = [t.title, t.name, t.raw_title].join(" ");
    var who = String(t.artist || t.channel || "");
    return /(수트댄스|suit\s*dance)/i.test(cleanTitle(s) || s) || NEWS_TITLE.test(s) || /(케이팝\s*트렌드|kpop\s*trend|뉴스|news)/i.test(who);
  }
  function cleanTitle(s){
/* @@MW-SLICE-END@@ */
/* --- 원문 4487-5001행: // ---------- 검색: 유튜브 분류·중복 정리·결과 줄 ----------  --- */
    var _pipe = pipeArtistTitle(s);
    if (_pipe) return _pipe.title;
    /* '곡명 | 수트댄스 | Suit Dance | Performance' 꼴은 곡명만 남겨요 */
    var _segs = String(s || "").split(/\s*\|\s*/).map(function(x){ return x.trim(); }).filter(Boolean);
    if (_segs.length > 1 && _segs.slice(1).some(function(x){ return TITLE_JUNK_SEG.test(x); })) s = _segs[0];
    s = String(s || "").replace(/\s*[-|\/]?\s*(?:수트댄스|suit\s*dance|performance|퍼포먼스)\s*$/i, "");
    s = String(s || "").replace(/[\[\(](?:official|mv|m\/v|lyrics?|가사|audio|teaser|live|remix|remaster)[^\]\)]*[\]\)]/gi, " ");
    s = s.replace(/\s*[|\/]\s*(?:official|mv|m\/v|lyrics?|가사|audio|teaser|live)\b.*$/i, "");
    s = s.replace(/\s+-\s+(?:lyrics?|가사|official|mv|audio)\b.*$/i, "");
    s = s.replace(/\s*\([^()]*\b(?:ver\.?|version|performance|live|remix|remaster|official)\b[^()]*\)/gi, " ");
    s = s.replace(/\s*\bOfficial\s+(MV|Audio|Video)\b/gi, " ");
    /* 261212-135: 제목 끝에 붙은 '공식'/'official' 꼬리말을 떼요 */
    s = s.replace(/\s*(?:공식|official)\s*$/i, " ");
    /* 261213: 방송 이름·날짜 꼬리말을 떼요 ('@인기가요 inkigayo 20230115', '뮤직뱅크 2023-01-15') */
    s = s.replace(/\s*@\S+.*$/, "");
    s = s.replace(/\s*\d{4}[-./]\d{1,2}[-./]\d{1,2}\s*$/, "");
    s = s.replace(/\s*\d{8}\s*$/, "");
    s = s.replace(/\s*\((?:인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|엠카운트다운|m\s*countdown|가요대제전|가요대전)\)\s*$/i, "");
    s = s.replace(/\s*(?:인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|엠카운트다운|m\s*countdown|가요대제전|가요대전)\s*$/i, "");
    /* 261213: 방송 정보 꼬리말을 떼요 ('#엠카운트다운 EP.823 | Mnet 231116 방송') */
    s = s.replace(/#[^\s#]+/g, " ");
    s = s.replace(/\s*\bEP\.?\s*\d+\b.*$/i, "");
    s = s.replace(/\s*\|\s*(?:Mnet|KBS2?|SBS|MBC|JTBC|tvN|EBS)\b.*$/i, "");
    s = s.replace(/\s*\b\d{6}\b\s*(?:방송)?\s*$/i, "");
    /* 출처 코드(MBC231216 꼴)는 제목에서 빼고 태그로 분리해요 */
    s = s.replace(/\s*[\[\(]?\b(?:MBC|KBS2?|SBS|Mnet|JTBC|tvN|EBS)\s?\d{6}\b[\]\)]?/gi, " ");
    s = s.replace(/\s*(?:방송|방송분|방송영상)\s*$/i, "");
    s = s.replace(/[\s|\/\\-]+\s*$/, "");
    /* 261219-297: 끝에 남는 따옴표·엔티티 잔재 정리 (예: 체포하겠어 ’) */
    s = s.replace(/[\u2019\u2018\u201c\u201d]+\s*$/g, "").replace(/&(?:#39|#x27|apos|quot|amp);?$/gi, "").trim();
    s = s.replace(/\s{2,}/g, " ").replace(/^\s+|\s+$/g, "");
    return collapseRepeat(s);
  }
  /* 261212-135: 제목이 두 번 반복되면 한 번으로 줄여요 ('Pop Off Pop Off' -> 'Pop Off') */
  /* 261213: 월드컵 제목을 "곡 - 가수"만 깔끔하게 보여요 ("[OST] 가수 - 곡 (영어번역)" -> 곡 "곡", 가수 "가수") */
  function wcDisplay(item){
    var raw = String((item && item.title) || "");
    var t = cleanTitle(raw) || raw;
    t = t.replace(/^(\s*\[[^\]]*\])+\s*/, "");
    var artist = String((item && item.artist) || "");
    var m = t.match(/^(.+?)\s+-\s+(.+)$/);
    if (m && m[1] && m[2]){
      var left = m[1].replace(/\s*\([^)]*\)\s*/g, " ").replace(/\s{2,}/g, " ").trim();
      var right = m[2].replace(/\s*\([A-Za-z0-9][^)]*\)\s*$/, "").trim();
      if (left && right) return { title: right, artist: left };
    }
    t = t.replace(/\s*\([A-Za-z0-9][^)]*\)\s*$/, "").trim();
    return { title: t || raw, artist: artist || "가수 미상" };
  }
  function wcThumbErr(el){ try{ el.outerHTML = '<div class="wc-thumb wc-thumb-empty">♪</div>'; }catch(e){} }
  function collapseRepeat(str){
    var s = String(str || "").trim();
    var m = s.match(/^(.{2,}?)\s*[\-–|]?\s*\1$/i);
    if (m && m[1].trim()) return m[1].trim();
    return s;
  }
  /* 261212-135: 채널명을 가수로 쓸 때 붙는 꼬리말을 떼요 ('TAEYEON Official' -> 'TAEYEON', 'X - Topic' -> 'X') */
  function cleanChannelName(ch){
    var s = String(ch || "");
    s = s.replace(/\s*-\s*Topic\s*$/i, " ");
    s = s.replace(/\s*(?:공식|official)\s*(?:channel|video|music|mv)?\s*$/i, " ");
    s = s.replace(/\s{2,}/g, " ").replace(/^\s+|\s+$/g, "");
    return s;
  }
  /* 제목·가수를 깨끗하게 뽑아요 ("NewJeans (뉴진스) 'Hype Boy' Official MV" → 제목 Hype Boy, 가수 뉴진스) */
  /* 261213: 제목 앞 방송 표시를 떼요 ('[ENG] SMTM9 [10회]', '[SMTM12/8회] ♬') */
  function stripBroadcastPrefix(s){
    s = String(s || "");
    var prev = "";
    while (prev !== s){
      prev = s;
      s = s.replace(/^\s*(\[[^\]]*\]\s*)+/, "").trim();
      s = s.replace(/^(ENG|ENG sub|Show\s*Me\s*The\s*Money\s*\d*|쇼미더머니\s*\d*|SMTM\s*\d*)\s*/i, "").trim();
      s = s.replace(/^♬\s*/, "").trim();
    }
    return s;
  }
  function parseTrack(rawTitle, channel){
    var s = String(rawTitle || "").replace(/\s+_\s+/g, " - ");
    var artist = "", title = "";
    function koPref(str){
      var m = String(str || "").match(/[가-힣][가-힣\s]*/);
      return m ? m[0].trim() : "";
    }
    var q = s.match(/['"]([^'"]{2,})['"]/);
    if (q){
      title = q[1].trim();
      var before = s.slice(0, q.index).trim();
      var km = before.match(/\(([^()]*[가-힣]+[^()]*)\)\s*$/);
      if (km) artist = km[1].trim();
      else artist = koPref(before) || before.replace(/\([^()]*\)/g, "").trim();
    }
    if (!title){
      var dash = s.split(/\s+-\s+/);
      if (dash.length >= 2){
        var a0 = dash[0].trim();
        var a1 = dash.slice(1).join(" - ").trim();
        var r0 = stripBroadcastPrefix(a0);
        var ch = cleanChannelName(channel || "");
        var songFirst = false, artistFirst = false;
        if (ch && a1 && (a1.toLowerCase().indexOf(ch.toLowerCase()) >= 0 || ch.toLowerCase().indexOf(a1.toLowerCase()) >= 0)) songFirst = true;
        else if (ch && r0 && (r0.toLowerCase().indexOf(ch.toLowerCase()) >= 0 || ch.toLowerCase().indexOf(r0.toLowerCase()) >= 0)) artistFirst = true;
        else if (/♬/.test(a0) || /\(Feat\.|\(Prod\./i.test(r0) || /,\s*[가-힣]/.test(a1)) songFirst = true;
        else if (/^[가-힣][가-힣\s·&]{0,10}$/.test(r0) && r0.split(/\s+/).length <= 2) artistFirst = true;
        else if (/[A-Za-z]/.test(r0) && !/[A-Za-z]/.test(a1)) songFirst = true;
        /* 261218-SG06: "CAKE - ITZY (있지) [Music Bank]" 처럼 곡-가수 차례가 뒤집힌 제목은 되돌려요 */
        if (!songFirst && !artistFirst && typeof VIDEO_ARTIST_KO !== "undefined"){
          var _rh = String((stripBroadcastPrefix(a1) || a1).split(/[\s(\[]/)[0] || "").toLowerCase();
          var _lh = String(r0.split(/[\s(\[]/)[0] || "").toLowerCase();
          if (_rh && VIDEO_ARTIST_KO[_rh] && !VIDEO_ARTIST_KO[_lh]) songFirst = true;
        }
        if (songFirst){
          title = r0 || a0;
          artist = (typeof vdTail === "function") ? (vdTail(a1) || a1) : a1;
        }
        else if (artistFirst){ artist = r0; title = a1; }
        else {
          var km2 = a0.match(/\(([^()]*[가-힣]+[^()]*)\)\s*$/);
          artist = km2 ? km2[1].trim() : (koPref(a0) || a0.replace(/\([^()]*\)/g, "").trim());
          title = a1;
        }
      }
    }
    if (!title) title = cleanTitle(s);
    else title = cleanTitle(title);
    var kp = title.match(/\(([^()]*[가-힣]+[^()]*)\)\s*$/);
    if (kp && !/^\s*(feat\.?|featuring|prod\.?|produced|remix)/i.test(kp[1])){
      var beforeK = title.slice(0, kp.index).trim();
      if (/[A-Za-z]/.test(beforeK) || beforeK.indexOf("_") >= 0) title = kp[1].trim();
    }
    if (!artist){
      var pre2 = s.match(/^([A-Za-z0-9 .()'\-]+?)_/);
      if (pre2){
        var a2 = pre2[1];
        var km3 = a2.match(/\(([^()]*[가-힣]+[^()]*)\)/);
        artist = km3 ? km3[1].trim() : (koPref(a2) || a2.replace(/\([^()]*\)/g, "").trim());
      }
    }
    /* 261212-135: 제목 반복 축소 + 채널명 꼬리말(Official/- Topic) 제거 */
    title = collapseRepeat(title);
    artist = cleanChannelName(cleanTitle(collapseRepeat(artist)));
    if (!artist) artist = cleanChannelName(channel) || "";
    return { title: title, artist: artist };
  }
  /* 반주(MR) 영상은 골라내요 — ASMR은 반주가 아니에요 */
  function isMR(ti){
    var s = String(ti || "");
    return /(?:^|[^A-Za-z0-9])MR(?![A-Za-z0-9])|반주|노래방|karaoke|instrumental|인스트루멘탈|off\s*vocal|(?:^|[^A-Za-z0-9])inst\.?(?![A-Za-z0-9])/i.test(s);
  }
  /* 긴 모음·플레이리스트·분위기 BGM은 검색 결과/추천 뒤로 보내거나 빼요 (한 곡이 아니에요) */
  function _normCompStr(s){
    var x = String(s || "");
    try { if (x.normalize) x = x.normalize("NFKC"); } catch(e){}
    return x;
  }
  var MW_COMPILATION_RE = /모음|명곡|플레이리스트|playlist|메들리|\bmix\b|full\s*album|플리|작업용\s*bgm|휴식용\s*bgm|중간\s*광고\s*없음|no\s*mid-?roll\s*ads|\d+\s*시간|\d+\s*hours?|(?:공부할\s*때|공부|스터디|study|듣기\s*좋은|카페|cafe|수면|잠잘\s*때|집중|focus|명상|릴랙스|relax|힐링|작업용|노동요|매장\s*음악|라운지).{0,24}(?:재즈|피아노|음악|노래|곡|bgm|jazz|piano|music|lofi|로파이|플리)|(?:재즈|피아노|jazz|piano).{0,16}(?:공부|스터디|카페|수면|집중|명상|작업용|휴식용|매장|라운지|모음|bgm|relax|sleep|study|focus)/i;
  var MW_QUERY_COMP_RE = /모음|명곡|플레이리스트|playlist|메들리|\bmix\b|플리|\d+\s*시간|\d+\s*hours?|공부|스터디|study|듣기\s*좋은|카페|cafe|수면|잠잘|집중|focus|명상|릴랙스|relax|힐링|작업용|노동요|bgm|로파이|lofi/i;
  function queryWantsCompilation(q){
    return MW_QUERY_COMP_RE.test(_normCompStr(q));
  }
  function isCompilation(r){
    var ti = _normCompStr(r && r.title);
    var d = +((r && r.duration) || 0);
    if (MW_COMPILATION_RE.test(ti)) return 1;
    if (d >= 1200) return 1;
    return 0;
  }
  /* 검색 결과 나누기 (가수 검색): 공식 / 라이브 / 방송 / 뉴스·인터뷰 / 커버 / 기타.
     조회수만으로는 공식을 정하지 않아요. 서버가 붙인 official 표시, 공식 채널, 제목의 공식 표시로 봐요. */
  var SEARCH_CATS = [
    { key: "official", label: "공식" },
    { key: "live", label: "라이브" },
    { key: "broadcast", label: "방송" },
    { key: "news", label: "뉴스·인터뷰" },
    { key: "cover", label: "커버" },
    { key: "other", label: "기타" }
  ];
  var SEARCH_CAT_ORDER = { official: 1, live: 2, broadcast: 3, news: 4, cover: 5, other: 6 };
  function classifyYt(r){
    var ti = String((r && r.title) || "");
    var ch = String((r && (r.channel || "")) || "").toLowerCase();
    if (/cover|커버|remix|리믹스|reaction|리액션|acoustic|어쿠스틱|노래방|반주|karaoke|instrumental|인스트루멘탈|mr제거|\binst\.?/i.test(ti)) return "cover";
    if (/music bank|뮤직뱅크|music core|음악중심|show! music core|쇼! 음악중심|inkigayo|인기가요|m countdown|엠카운트다운|show champion|쇼챔피언|simply k-pop|simply kpop|더쇼|music show|음악방송|열린 음악회|open concert|불후의명곡|immortal songs|music camp|뮤직캠프|방송/i.test(ti) || /^(kbs|sbs|mbc|mnet|tvn|jtbc|arirang|the k-pop)/i.test(ch)) return "broadcast";
    if (/뉴스|news|인터뷰|interview|기자회견|press|쇼케이스|showcase|비하인드|behind/i.test(ti)) return "news";
    if (/live|라이브|직캠|fancam|콘서트|concert|공연|무대|앵콜|encore/i.test(ti)) return "live";
    if (r && r.official) return "official";
    var art = String((r && r.artist) || "").toLowerCase();
    if (ch && art && (ch === art || ch.indexOf(art) === 0)) return "official";
    if (ch.indexOf("official") >= 0) return "official";
    if (/ - topic$/.test(ch)) return "official";
    if (/official\s*(mv|audio|video|music video)|공식/i.test(ti)) return "official";
    var off = ["smtown","hybe labels","jyp entertainment","jyp","official yg","yg entertainment","starship","stone music","1thek","aespa","newjeans","ador","belift lab","pledis","source music","brave entertainment","brave girls"];
    if (off.some(function(o){ return ch.indexOf(o) >= 0; })) return "official";
    return "other";
  }
  function dedupeYt(list){
    var seen = {}, out = [];
    (list || []).forEach(function(r){
      var vid = r.videoId || r.video_id || r.id || "";
      var key = vid ? "v:" + vid : "t:" + String(r.title || "").toLowerCase().replace(/[^a-z0-9가-힣]+/g, " ") + "|" + String(r.artist || r.channel || "").toLowerCase();
      if (seen[key]) return;
      seen[key] = 1;
      out.push(r);
    });
    return out;
  }
  /* 같은 곡이 다른 영상으로 여러 개면 같은 분류 안에서 하나만 남겨요 (라이브·공식은 따로 둬요) */
  function dedupeYtSame(list){
    var seen = {}, out = [];
    (list || []).forEach(function(r){
      var k = String(r.title || "").toLowerCase().replace(/[^a-z0-9가-힣]+/g, " ").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "") + "|" +
        String(r.artist || r.channel || "").toLowerCase() + "|" +
        Math.round((+r.duration || 0) / 5) + "|" + (r._cat || "");
      if (seen[k]) return;
      seen[k] = 1;
      out.push(r);
    });
    return out;
  }
  /* 261212-134: 곡이 아닌 영상(플레이리스트·모음·영화 장면) 걸러내기 — 단 직접 검색한 경우는 숨기지 않아요 */
  function filterJunkYt(list, query){
    var wantComp = queryWantsCompilation(query != null ? query : S.lastQ);
    return (list || []).filter(function(r){
      var ti = _normCompStr(r.title);
      var ch = _normCompStr(r.channel);
      var d = +r.duration || 0;
      if (!wantComp){
        if (typeof isNonMusicItem === "function" && isNonMusicItem(r)) return false;
        if (d >= 3600) return false;
        if (d >= 1200 && MW_COMPILATION_RE.test(ti)) return false;
        if (MW_COMPILATION_RE.test(ti)) return false;
      }
      if (/장면|명장면|movie\s*clip|film\s*clip|trailer|예고편|full\s*movie|영화\s*전체/i.test(ti)) return false;
      if (/movie|film|영화/i.test(ch)) return false;
      return true;
    });
  }
  /* 261212-134: 같은 곡 묶기 — 제목+가수가 같으면 대표 1개 + 나머지는 _others */
  /* 261213-142: 가수 이름 표기 차이(뉴진스/NewJeans, 방탄소년단/BTS, 잔나비/잔나비 JANNABI)를
     같은 가수로 묶어요. 표는 data/music_artist_aliases.json(2026-12-13 16:53)에서 이름을
     공백·기호 없이 붙인 열쇠로 뽑아 두었어요. 목록이 늘면 이 표만 다시 뽑으면 됩니다. */
  var ARTIST_ALIAS = {
      "tomorrowxtogether":"투모로우바이투게더",
      "임영웅limyoungwoong":"임영웅",
      "girlsgeneration":"소녀시대",
      "taeyeonofficial":"태연",
      "miyawakisakura":"사쿠라",
      "박효신parkhyoshin":"박효신",
      "성시경sungsikyung":"성시경",
      "limyoungwoong":"임영웅",
      "조용필choyongpil":"조용필",
      "imyoungwoong":"임영웅",
      "jangwonyoung":"장원영",
      "백예린yerinbaek":"백예린",
      "babymonster":"베이비몬스터",
      "boynextdoor":"보이넥스트도어",
      "choisunghee":"바다",
      "hongeunchae":"홍은채",
      "kimtaehyung":"뷔",
      "parkhyoshin":"박효신",
      "sungsikyung":"성시경",
      "superjunior":"슈퍼주니어",
      "zerobaseone":"제로베이스원",
      "choyongpil":"조용필",
      "kanghaerin":"해린",
      "kimchaewon":"김채원",
      "kimtaeyeon":"태연",
      "lesserafim":"르세라핌",
      "나훈아nahoona":"나훈아",
      "baekyerin":"백예린",
      "blackpink":"블랙핑크",
      "huhyunjin":"허윤진",
      "redvelvet":"레드벨벳",
      "seventeen":"세븐틴",
      "straykids":"스트레이키즈",
      "yerinbaek":"백예린",
      "yoonmirae":"윤미래",
      "투모로우바이투게더":"투모로우바이투게더",
      "danielle":"다니엘",
      "jungkook":"정국",
      "kimgaeul":"가을",
      "kimminji":"민지",
      "newjeans":"뉴진스",
      "ningning":"닝닝",
      "ohmygirl":"오마이걸",
      "treasure":"트레저",
      "wonyoung":"장원영",
      "anyujin":"안유진",
      "bigbang":"빅뱅",
      "chaewon":"김채원",
      "chungha":"청하",
      "enhypen":"엔하이픈",
      "eunchae":"홍은채",
      "gdragon":"지드래곤",
      "giselle":"지젤",
      "jannabi":"잔나비",
      "jaypark":"박재범",
      "mamamoo":"마마무",
      "monstax":"몬스타엑스",
      "nahoona":"나훈아",
      "taeyang":"태양",
      "taeyeon":"태연",
      "미야와키사쿠라":"사쿠라",
      "보이넥스트도어":"보이넥스트도어",
      "agustd":"슈가",
      "haerin":"해린",
      "jennie":"제니",
      "karina":"카리나",
      "kazuha":"카즈하",
      "leeseo":"이서",
      "sakura":"사쿠라",
      "shinee":"샤이니",
      "winner":"위너",
      "winter":"윈터",
      "younha":"윤하",
      "yunjin":"허윤진",
      "바다bada":"바다",
      "베이비몬스터":"베이비몬스터",
      "스트레이키즈":"스트레이키즈",
      "제로베이스원":"제로베이스원",
      "aespa":"에스파",
      "apink":"에이핑크",
      "astro":"아스트로",
      "ateez":"에이티즈",
      "gaeul":"가을",
      "gidle":"아이들",
      "gummy":"거미",
      "hanni":"하니",
      "heize":"헤이즈",
      "hwasa":"화사",
      "hyein":"혜인",
      "illit":"아일릿",
      "jhope":"제이홉",
      "jimin":"지민",
      "jisoo":"지수",
      "minji":"민지",
      "nmixx":"엔믹스",
      "riize":"라이즈",
      "sunmi":"선미",
      "twice":"트와이스",
      "yujin":"안유진",
      "몬스타엑스":"몬스타엑스",
      "방탄소년단":"방탄소년단",
      "슈퍼주니어":"슈퍼주니어",
      "에스이에스":"에스이에스",
      "여자아이들":"아이들",
      "2ne1":"투애니원",
      "akmu":"악뮤",
      "bada":"바다",
      "btob":"비투비",
      "day6":"데이식스",
      "got7":"갓세븐",
      "idle":"아이들",
      "ikon":"아이콘",
      "itzy":"있지",
      "lisa":"리사",
      "rose":"로제",
      "snsd":"소녀시대",
      "suga":"슈가",
      "tvxq":"동방신기",
      "zico":"지코",
      "데이식스":"데이식스",
      "동방신기":"동방신기",
      "레드벨벳":"레드벨벳",
      "르세라핌":"르세라핌",
      "블랙핑크":"블랙핑크",
      "소녀시대":"소녀시대",
      "아스트로":"아스트로",
      "에이티즈":"에이티즈",
      "에이핑크":"에이핑크",
      "엔하이픈":"엔하이픈",
      "오마이걸":"오마이걸",
      "지드래곤":"지드래곤",
      "투애니원":"투애니원",
      "트와이스":"트와이스",
      "bts":"방탄소년단",
      "exo":"엑소",
      "ive":"아이브",
      "jin":"진",
      "liz":"리즈",
      "nct":"엔시티",
      "psy":"싸이",
      "rei":"레이",
      "ros":"로제",
      "ses":"에스이에스",
      "tws":"투어스",
      "txt":"투모로우바이투게더",
      "zb1":"제로베이스원",
      "갓세븐":"갓세븐",
      "김채원":"김채원",
      "나훈아":"나훈아",
      "뉴진스":"뉴진스",
      "다니엘":"다니엘",
      "라이즈":"라이즈",
      "마마무":"마마무",
      "박재범":"박재범",
      "박효신":"박효신",
      "백예린":"백예린",
      "비투비":"비투비",
      "사쿠라":"사쿠라",
      "샤이니":"샤이니",
      "성시경":"성시경",
      "세븐틴":"세븐틴",
      "아이들":"아이들",
      "아이브":"아이브",
      "아이유":"아이유",
      "아이콘":"아이콘",
      "아일릿":"아일릿",
      "안유진":"안유진",
      "에스파":"에스파",
      "엔믹스":"엔믹스",
      "엔시티":"엔시티",
      "윤미래":"윤미래",
      "이지금":"아이유",
      "임영웅":"임영웅",
      "잔나비":"잔나비",
      "장원영":"장원영",
      "제이홉":"제이홉",
      "조용필":"조용필",
      "카리나":"카리나",
      "카즈하":"카즈하",
      "투어스":"투어스",
      "트레저":"트레저",
      "허윤진":"허윤진",
      "헤이즈":"헤이즈",
      "홍은채":"홍은채",
      "iu":"아이유",
      "rm":"알엠",
      "가을":"가을",
      "거미":"거미",
      "닝닝":"닝닝",
      "레이":"레이",
      "로제":"로제",
      "리사":"리사",
      "리즈":"리즈",
      "민지":"민지",
      "바다":"바다",
      "빅뱅":"빅뱅",
      "선미":"선미",
      "슈가":"슈가",
      "싸이":"싸이",
      "악뮤":"악뮤",
      "알엠":"알엠",
      "엑소":"엑소",
      "위너":"위너",
      "윈터":"윈터",
      "윤하":"윤하",
      "이서":"이서",
      "있지":"있지",
      "정국":"정국",
      "제니":"제니",
      "지민":"지민",
      "지수":"지수",
      "지젤":"지젤",
      "지코":"지코",
      "청하":"청하",
      "태양":"태양",
      "태연":"태연",
      "하니":"하니",
      "해린":"해린",
      "혜인":"혜인",
      "화사":"화사",
      "v":"뷔",
      "뷔":"뷔",
      "진":"진"
    };
  /* 공식 채널 이름이 곧 가수인 경우 (별칭 목록에는 없어요) */
  var ARTIST_CHANNEL = { "bangtantv": "방탄소년단", "ibighit": "방탄소년단" };
  var _aliasKeys = null;
  function _artistKey(r){
    var a = String(r.artist || r.channel || "").toLowerCase().replace(/[^a-z0-9가-힣]+/g, "");
    if (!a) return "";
    if (ARTIST_ALIAS[a]) return ARTIST_ALIAS[a];
    if (ARTIST_CHANNEL[a]) return ARTIST_CHANNEL[a];
    if (_aliasKeys === null){
      _aliasKeys = Object.keys(ARTIST_ALIAS).filter(function(k){ return k.length >= 3; })
        .sort(function(x, y){ return y.length - x.length; });
    }
    for (var i = 0; i < _aliasKeys.length; i++){
      var k = _aliasKeys[i];
      if (a.indexOf(k) === 0 && (a.length - k.length) <= 12) return ARTIST_ALIAS[k];
    }
    return a;
  }
  function _songVersionLabel(r){
    var ti = String((r && (r.raw_title || r.title || r.name)) || "");
    var cat = (r && r._cat) || "";
    if (/가사|lyrics?|lyric\s*video|자막|발음/i.test(ti)) return "가사";
    if (cat === "live" || cat === "broadcast" || /live|라이브|직캠|fancam|콘서트|concert|무대|앵콜|encore|뮤직뱅크|인기가요|음악중심|엠카운트다운|쇼챔피언|더쇼|스케치북|더시즌즈|킬링보이스|불후의명곡|비긴어게인/i.test(ti)) return "라이브";
    if (cat === "cover" || /cover|커버|어쿠스틱|acoustic|remix|리믹스|inst\.?|mr제거|노래방|karaoke/i.test(ti)) return "커버";
    return "일반";
  }
  function _songCoreTitle(r){
    var raw = String((r && (r.raw_title || r.title || r.name)) || "");
    var t = cleanTitle(raw) || raw;
    t = t.replace(/\([^)]*\)|\[[^\]]*\]/g, " ");
    var a = _artistKey(r);
    var m = t.match(/^(.+?)\s*[-–|]\s*(.+)$/);
    if (m && m[1] && m[2]){
      var leftNorm = m[1].toLowerCase().replace(/[^a-z0-9가-힣]+/g, "");
      if (a && (leftNorm === a || leftNorm.indexOf(a) >= 0 || a.indexOf(leftNorm) >= 0)){
        t = m[2];
      }
    }
    t = t.toLowerCase()
      .replace(/\b(feat\.?|ft\.?|with)\b.*$/i, " ")
      .replace(/\b(official|mv|m\/v|lyrics?|lyric\s*video|audio|live|ver\.?|version|remaster(?:ed)?|teaser|fancam|full\s*ver\.?|hd|4k)\b/gi, " ")
      .replace(/(가사\s*포함|가사|자막|라이브|직캠|풀버전|일반|음원|공식|무대|콘서트)/g, " ")
      .replace(/[^a-z0-9가-힣]+/g, " ").replace(/\s+/g, " ").trim();
    return t;
  }
  function _songKey(r){
    var t = _songCoreTitle(r);
    if (!t) return "";
    var a = _artistKey(r);
    return t + "|" + (a || "?");
  }
  function _isWeakArtist(r){
    var a = String((r && (r.artist || r.channel)) || "").toLowerCase();
    if (!a || a === "가수 미상") return true;
    return /kbs|sbs|mbc|mnet|jtbc|tvn|1thek|stone|genie|가사|lyrics|플레이리스트|playlist|뮤직|music|tv|채널|channel/i.test(a);
  }
  function groupSameSong(list){
    var order = [], map = {}, byTitle = {};
    var verOrder = { "일반": 0, "가사": 1, "라이브": 2, "커버": 3 };
    function rank(x){
      var vl = _songVersionLabel(x);
      var vo = (verOrder[vl] != null ? verOrder[vl] : 4) * 100;
      var co = (SEARCH_CAT_ORDER[x._cat] || 6) * 10;
      var offBonus = x.official ? -5 : 0;
      return vo + co + offBonus + (typeof isCompilation === "function" ? isCompilation(x) * 5 : 0) + (String(x.title || "").length > 60 ? 1 : 0);
    }
    (list || []).forEach(function(r){
      var core = _songCoreTitle(r);
      var k = _songKey(r);
      if (!k){ order.push(r); return; }
      var rep = map[k];
      if (!rep && core.length >= 2 && byTitle[core]){
        var cand = byTitle[core];
        var candArt = _artistKey(cand);
        var rRaw = String(r.raw_title || r.title || "").toLowerCase().replace(/[^a-z0-9가-힣]+/g, "");
        if (_isWeakArtist(r) || _isWeakArtist(cand) || (candArt && rRaw.indexOf(candArt) >= 0) || _songVersionLabel(r) !== "일반"){
          rep = cand;
        }
      }
      if (!rep){
        r._others = [];
        map[k] = r;
        if (core.length >= 2 && !byTitle[core]) byTitle[core] = r;
        order.push(r);
        return;
      }
      if (rank(r) < rank(rep)){
        r._others = (rep._others || []).concat([rep]);
        map[k] = r;
        if (core.length >= 2) byTitle[core] = r;
        var i = order.indexOf(rep);
        if (i >= 0) order[i] = r;
      } else {
        rep._others = (rep._others || []).concat([r]);
      }
    });
    order.forEach(function(rep){
      var all = [rep].concat(rep._others || []);
      if (all.length <= 1){ rep._versions = all; return; }
      all.sort(function(a, b){ return rank(a) - rank(b); });
      var counts = {}, vers = [];
      all.forEach(function(item){
        var lbl = _songVersionLabel(item);
        counts[lbl] = (counts[lbl] || 0) + 1;
        item._verLabel = counts[lbl] > 1 ? (lbl + " " + counts[lbl]) : lbl;
        vers.push(item);
      });
      var top = vers[0];
      if (top !== rep){
        var idx = order.indexOf(rep);
        if (idx >= 0) order[idx] = top;
      }
      top._versions = vers;
      top._others = vers.slice(1);
    });
    return order;
  }
  function searchVerRowHtml(t){
    var vers = t && t._versions;
    if (!vers || vers.length < 2) return "";
    var repId = String(t.id || (t.videoId ? "yt:" + t.videoId : ""));
    var btns = vers.slice(0, 5).map(function(v){
      var vid = String(v.id || (v.videoId ? "yt:" + v.videoId : ""));
      var active = (vid === repId) || (S.cur && String(S.cur.id) === vid);
      var lbl = esc(v._verLabel || _songVersionLabel(v));
      var dur = v.duration ? " · " + fmt(v.duration) : "";
      return '<button type="button" class="ver-chip' + (active ? " on" : "") + '" data-act="ver-pick" data-rep="' + esc(repId) + '" data-vid="' + esc(vid) + '">' + lbl + dur + '</button>';
    }).join("");
    return '<div class="ver-row"><span class="ver-lbl">버전</span>' + btns + '</div>';
  }
  function pickSearchVersion(repId, verId){
    var list = S.searchRes || [];
    for (var i = 0; i < list.length; i++){
      var g = list[i];
      var gId = String(g.id || (g.videoId ? "yt:" + g.videoId : ""));
      if (gId !== String(repId)) continue;
      var vers = g._versions || [g];
      var picked = null;
      for (var j = 0; j < vers.length; j++){
        var vid = String(vers[j].id || (vers[j].videoId ? "yt:" + vers[j].videoId : ""));
        if (vid === String(verId)){ picked = vers[j]; break; }
      }
      if (!picked) return;
      picked._versions = vers;
      picked._others = vers.filter(function(x){ return x !== picked; });
      list[i] = picked;
      var tr = picked.videoId ? { id: "yt:" + picked.videoId, videoId: picked.videoId, title: picked.title, artist: picked.artist || cleanChannelName(picked.channel) || "", duration: picked.duration, thumb: picked.thumb, isYt: true, tags: picked.tags } : picked;
      playTrack(tr, S.queue && S.queue.length ? S.queue : [tr]);
      render();
      return;
    }
  }
  function searchRowHtml(t){
    var vid = (t.videoId || t.video_id || "");
    /* 261212-135: 검색 행은 구역 머리글(공식/라이브...)이 이미 분류를 보여주므로 '공식' 배지를 붙이지 않아요 */
    var _ar = t.artist || cleanChannelName(t.channel) || "";
    if (_ar && typeof _cleanArtistName === "function") _ar = _cleanArtistName(_ar) || _ar;
    var row = "";
    if (vid) row = trackRow({ id: "yt:" + vid, videoId: vid,
      title: t.title, artist: _ar, duration: t.duration, thumb: t.thumb, isYt: true, official: false, tags: t.tags }, {});
    else row = trackRow({ id: t.id, title: t.title, artist: _ar, duration: t.duration, thumb: t.thumb, official: false, tags: t.tags }, {});
    return row + searchVerRowHtml(t);
  }
  function searchGroupedHtml(list){
    var groups = {};
    (list || []).forEach(function(t){
      var c = t._cat || classifyYt(t);
      (groups[c] = groups[c] || []).push(t);
    });
    var h = "";
    SEARCH_CATS.forEach(function(cat){
      var g = groups[cat.key];
      if (!g || !g.length) return;
      h += sectionHead(cat.label, g.length + "곡") + '<div class="list">' + g.map(searchRowHtml).join("") + '</div>';
    });
    return h;
  }
  function pickBestYt(results, wantArtist, wantTitle){
    var pool = (results || []).filter(function(r){ return !isMR(r.title); });
    if (!pool.length) pool = results || [];
    var bad = /1시간|반복|모음|1 hour|loop/i;
    var notStudio = /cover|커버|live|라이브|remix|리믹스|reaction|리액션|직캠|fancam|acoustic|어쿠스틱|mr제거|inst\.?/i;
    var best = null, bestScore = -1e9;
    var wt = String(wantTitle || "").toLowerCase().replace(/[^a-z0-9가-힣]+/g, " ").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
    pool.forEach(function(r){
/* @@MW-SLICE-END@@ */
/* --- 원문 8387-8546행: // ================= AP081: 탐색 — 가수 페이지·음악 룰렛·음악 블라인드 =================  --- */
      return dlDirSet(handle).then(function(){
        dlDirRefreshUi();
        toast("다운로드 폴더를 「" + handle.name + "」로 정했어요");
      });
    }).catch(function(e){
      if (e && e.name === "AbortError") return;
      if (e && e.name === "SecurityError"){
        toast("시스템 기본 폴더는 보안상 고를 수 없어요. Music 같은 하위 폴더를 골라 주세요");
        return;
      }
      toast("폴더를 고르지 못했어요. 기본 다운로드 폴더로 받을게요");
    });
  }
  function dlExtFromResp(resp){
    try {
      var cd = resp.headers.get("Content-Disposition") || "";
      var m = cd.match(/filename\*=UTF-8''([^;\n]+)/i) || cd.match(/filename="?([^";\n]+)"?/i);
      if (m && m[1]){
        var fn = decodeURIComponent(m[1].trim());
        var dot = fn.lastIndexOf(".");
        if (dot > 0){
          var ext = fn.slice(dot).toLowerCase().replace(/[^a-z0-9.]/g, "");
          if (ext.length >= 2 && ext.length <= 6) return ext;
        }
      }
      var ct = (resp.headers.get("Content-Type") || "").toLowerCase();
      if (ct.indexOf("mp4") >= 0 || ct.indexOf("m4a") >= 0 || ct.indexOf("aac") >= 0) return ".m4a";
      if (ct.indexOf("webm") >= 0) return ".webm";
      if (ct.indexOf("ogg") >= 0 || ct.indexOf("opus") >= 0) return ".ogg";
      if (ct.indexOf("flac") >= 0) return ".flac";
      if (ct.indexOf("wav") >= 0) return ".wav";
    } catch(e){}
    return ".mp3";
  }
  function dlTriggerBlob(blob, fileName){
    var u = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = u;
    a.download = fileName;
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    setTimeout(function(){ try { a.remove(); } catch(e){} try { URL.revokeObjectURL(u); } catch(e){} }, 10000);
    toast("\"" + fileName + "\"로 저장했어요 · 다운로드 폴더를 봐 주세요");
  }
  function dlStart(realId, t){
    var url = API + "/download?id=" + encodeURIComponent(realId);
    var baseName = dlFileName(t);
    toast("파일을 준비하고 있어요…");
    var _dlp=null; /* 261221-MD0029A 동기 오류여도 직접 저장 실패 길로 가요 */
    try{ _dlp=fetch(url); }catch(e){ _dlp=Promise.reject(e); }
    Promise.resolve(_dlp).then(function(resp){ /* 261221-MD0029A */
      if (!resp.ok) throw new Error("http-" + resp.status);
      var fileName = baseName + dlExtFromResp(resp);
      return resp.blob().then(function(blob){ return { blob: blob, fileName: fileName }; });
    }).then(function(res){
      return dlDirGet().then(function(handle){
        if (!handle || !dlDirSupported()){
          dlTriggerBlob(res.blob, res.fileName);
          return;
        }
        var ensurePerm = function(){
          if (typeof handle.queryPermission !== "function") return Promise.resolve("granted");
          return handle.queryPermission({ mode: "readwrite" }).then(function(st){
            if (st === "granted") return "granted";
            return handle.requestPermission({ mode: "readwrite" });
          });
        };
        return ensurePerm().then(function(perm){
          if (perm !== "granted"){
            dlTriggerBlob(res.blob, res.fileName);
            return;
          }
          return handle.getFileHandle(res.fileName, { create: true }).then(function(fh){
            return fh.createWritable();
          }).then(function(w){
            return w.write(res.blob).then(function(){ return w.close(); });
          }).then(function(){
            toast("「" + handle.name + "」 폴더에 \"" + res.fileName + "\"로 저장했어요");
          });
        }).catch(function(){
          dlTriggerBlob(res.blob, res.fileName);
        });
      });
    }).catch(function(){
      var a = document.createElement("a");
      a.href = url;
      a.download = baseName;
      a.rel = "noopener";
      document.body.appendChild(a);
      a.click();
      setTimeout(function(){ try { a.remove(); } catch(e){} }, 1500);
      toast("파일로 저장했어요 · 다운로드 폴더를 봐 주세요");
    });
  }
  function dlTrack(t){
    if (!t){ toast("저장할 곡을 찾지 못했어요"); return; }
    /* 261213: 다운로드는 관리자 모드에서만 돼요 */
    if (!adminMode()){ toast("지금은 저장할 수 없어요"); return; }
    /* 261212-172: 와이파이에서만 받기 */
    if (wifiBlocked()){ toast("와이파이에서만 받기로 켜져 있어요. 와이파이에 연결하거나 설정에서 꺼 주세요"); return; }
    var id = String(t.id || "");
    var ytLike = !!(t.chart || t.isYt) || id.indexOf("yt:") === 0;
    if (!ytLike){
      if (id.indexOf("c") === 0 && !t.videoId && t.rank){ dlStart(id, t); return; }
      dlStart(id, t);
      return;
    }
    /* 261212-78: 차트 곡은 영상 ID가 아직 없어요. "c3" 같은 순위 번호를 그대로 보내면 유튜브가 거절해요. 먼저 영상 ID를 찾아요. */
    if (t.chart && !t.videoId && !t.video_id){
      toast("영상을 찾고 있어요. 금방 틀어 드릴게요");
      resolveChart(t, function(resolved){
        if (!resolved || !resolved.videoId){ toast("저장할 곡을 찾지 못했어요"); return; }
        dlTrack(resolved);
      });
      return;
    }
    var vid = t.videoId || t.video_id || id.replace(/^yt:/, "");
    if (!vid){ toast("저장할 곡을 찾지 못했어요"); return; }
    toast("소리를 먼저 받아 둘게요. 조금만요");
    var _ysp=null; /* 261221-MD0029A 동기 오류여도 받지 못했다는 알림 길로 가요 */
    try{ _ysp=fetch(API + "/yt-save?id=" + encodeURIComponent(vid)); }catch(e){ _ysp=Promise.reject(e); }
    Promise.resolve(_ysp).then(function(r){ return r.json(); }).then(function(){ /* 261221-MD0029A */
      var tries = 0;
      var poll = function(){
        var _ytp=null; /* 261221-MD0029A 동기 오류여도 받지 못했다는 알림 길로 가요 */
        try{ _ytp=fetch(API + "/yt-status?id=" + encodeURIComponent(vid)); }catch(e){ _ytp=Promise.reject(e); }
        Promise.resolve(_ytp).then(function(r){ return r.json(); }).then(function(st){ /* 261221-MD0029A */
          if (st.state === "done" && st.track && st.track.id){
            t.id = st.track.id; t.isYt = false;
            if (st.track.artist && !t.artist) t.artist = st.track.artist;
            if (st.track.title) t.title = st.track.title;
            dlStart(st.track.id, t);
            return;
          }
          if (st.state === "error"){ toast("지금은 받지 못했어요. 잠시 뒤 다시 눌러 주세요"); return; }
          tries++;
          if (tries > 150){ toast("시간이 너무 걸려요. 다시 눌러 주세요"); return; }
          setTimeout(poll, 1200);
        }).catch(function(){ toast("받지 못했어요. 다시 눌러 주세요"); });
      };
      poll();
    }).catch(function(){ toast("받지 못했어요. 다시 눌러 주세요"); });
  }
  function openTrackMenu(id){
    var t = findTrack(id); if (!t) return;
    menuTrack = t;
    $("tmenuTitle").textContent = (t.title || t.name || "") + " · " + (t.artist || t.channel || "가수 미상");
    var inPl = S.playlist.some(function(x){ return String(x.id) === String(t.id); });
    $("tmenuPl").textContent = inPl ? "플리에서 빼기" : "플리에 담기";
    $("tmenuLike").textContent = isLiked(t.id) ? "좋아요 취소" : "좋아요";
    var _mp = $("tmenuMypl"); if (_mp) _mp.style.display = ((S.mylists||[]).length ? "" : "none");
    var _td = $("tmenuDel"); if (_td) _td.style.display = (canDeleteTrack(t) ? "" : "none");
    var _aa = $("tmenuAiArtist"); if (_aa) _aa.style.display = (!t.artist || t.artist === "가수 미상") ? "" : "none";
    $("tmenuBack").classList.add("open"); $("tmenu").classList.add("open");
  }
  function closeTrackMenu(){ $("tmenuBack").classList.remove("open"); $("tmenu").classList.remove("open"); menuTrack = null; }
  $("tmenuBack").onclick = closeTrackMenu;
  $("tmenu").onclick = function(e){
    var b = e.target.closest("button[data-mact]"); if (!b || !menuTrack) return;
    var act = b.dataset.mact, t = menuTrack;
    closeTrackMenu();
        if (act === "hist-yearago"){ var ya2 = yearAgoTodayTracks(); if (ya2.length) playTrack(ya2[0], ya2.slice()); else toast("1년 전 오늘 기록이 없어요"); return; }
    if (act === "chartdate-add"){ askText({ title: "차트 날짜 저장", placeholder: "날짜 이름 (예: 생일)", hint: "오늘 차트를 이 이름으로 저장해 둘게요", value: "기념일", cb: function(lab){ S.chartDates.unshift({date:todayKey(),label:String(lab).slice(0,30)}); saveChartDates(); render(); toast("날짜를 저장했어요"); } }); return; }
    if (act === "chartdate-go"){ switchTab("chart"); if (typeof loadChart === "function") loadChart(b.dataset.date); return; }
    if (act === "chartdate-del"){ S.chartDates = S.chartDates.filter(function(x){ return x.date !== b.dataset.date; }); saveChartDates(); render(); return; }
/* @@MW-SLICE-END@@ */
/* --- 원문 8547-8547행: // ================= AP081 끝 =================  --- */
    if (act === "like"){ likeTrack(t); return; }
/* @@MW-SLICE-END@@ */
/* --- 원문 9160-10092행: // ================= 탐색 =================  --- */
    for (var i = 0; i < lines.length; i++){ arr.push(lyrLineText(lines[i])); }
    var joined = arr.map(function(x, i){ return (i + 1) + ". " + x; }).join("\n");
    toast("가사를 번역하는 중이에요");
    aiPost("다음 노래 가사를 한국어로 자연스럽게 번역해줘. 줄 수를 원문과 똑같이 유지해. "
      + '설명 없이 JSON만: {"lines":["번역1","번역2", ...]}\n\n' + joined, "auto", 1600)
      .then(function(txt){
        var d = aiJson(txt) || {};
        var out = (d.lines || []).map(function(x){ return String(x); });
        if (!out.length) throw new Error("번역을 받지 못했어요");
        lyrTrMap[k] = out; lyrSaveTrStore(); lyrTrApply();
      })
      .catch(function(err){
        lyrTrOn = false; lyrTrSyncBtn();
        toast((err && err.message) || "번역을 못 했어요");
      });
  }

  /* ---- 3) 모르는 표현 설명 ---- */
  function lyrExplainSyncBtn(){
    var b = $("fExplainBtn");
    if (b){ b.classList.toggle("on", !!lyrExplainOn); b.textContent = lyrExplainOn ? "뜻 보기 끔" : "뜻 보기"; }
  }
  function lyrExplainToggle(){
    lyrExplainOn = !lyrExplainOn;
    lyrExplainSyncBtn();
    toast(lyrExplainOn ? "가사 줄을 누르면 뜻을 풀어 드려요" : "뜻 보기를 껐어요");
  }
  function lyrExplainLine(el){
    var txt = lyrLineText(el);
    if (!txt){ return; }
    var sh = $("lyrInfoSheet"), bodyEl = $("lyrInfoBody");
    if (!sh || !bodyEl) return;
    bodyEl.innerHTML = '<b>' + esc(txt) + '</b><span class="spin"></span> 뜻을 풀어 보는 중이에요…';
    sh.classList.add("open");
    aiPost("다음 가사 표현의 뜻을 한국어로 아주 쉽게 풀어줘. 어려운 말은 쓰지 말고 두세 문장으로. "
      + "가사: " + txt, "auto", 400)
      .then(function(t){ bodyEl.innerHTML = '<b>' + esc(txt) + '</b>' + esc(String(t || "").trim()); })
      .catch(function(){ bodyEl.innerHTML = '<b>' + esc(txt) + '</b>뜻을 찾지 못했어요. 잠시 뒤 다시 해 보세요.'; });
  }

  function savedLyricsHtml(){
    if (!lyrSaved || !lyrSaved.length) return "";
    var h = '<div class="sec-t"><span class="sec-ttl">저장한 가사</span><span class="sec-sub">' + lyrSaved.length + '줄</span></div><div class="list">';
    lyrSaved.forEach(function(it, i){
      var sub = (it.title || "") + (it.artist ? " · " + it.artist : "");
      h += '<div class="row lyr-saved-row"><div class="meta"><div class="title">' + esc(it.line) + '</div>' +
        '<div class="sub">' + esc(sub) + '</div></div><div class="acts">' +
        '<button class="pbtn play" data-act="lyr-saved-play" data-idx="' + i + '" title="그 부분부터 듣기">' + IC.play + '</button>' +
        '<button class="pbtn del" data-act="lyr-saved-del" data-idx="' + i + '" title="지우기">' + IC.close + '</button>' +
        '</div></div>';
    });
    return h + '</div>';
  }
  function lyrSavedPlay(i){
    var it = lyrSaved[i]; if (!it) return;
    var t = findTrack(it.id) || { id: it.id, title: it.title, artist: it.artist, thumb: it.thumb, duration: it.duration };
    playTrack(t);
    var f = $("full"); if (f) f.classList.add("open");
    var want = (it.t != null && !isNaN(it.t)) ? +it.t : null;
    if (want == null) return;
    var tries = 0;
    (function seekTry(){
      tries++;
      try {
        if (aud && aud.duration && isFinite(aud.duration)){ aud.currentTime = want; return; }
      } catch(e){}
      if (tries < 12) setTimeout(seekTry, 400);
    })();
  }
  function lyrSavedDel(i){
    if (!lyrSaved[i]) return;
    lyrSaved.splice(i, 1);
    lyrSaveSavedStore(); render(); toast("지웠어요");
  }

  /* ---- 화면 그릴 때마다 번역 다시 붙이기 ---- */
  var _renderLyrOrig = renderLyr;
  renderLyr = function(data){
    _renderLyrOrig(data);
    try { lyrTrApply(); } catch(e){}
  };

  /* ---- 가사판 클릭: 뜻 보기를 먼저 받아요 (기존 '줄 누르면 그 부분으로'는 그대로) ---- */
  (function lyrLabBind(){
    var body = $("fLyrBody");
    if (body){
      body.addEventListener("click", function(e){
        if (lyrExplainOn){
          var ln = e.target.closest(".lyr-line");
          if (ln){ e.preventDefault(); e.stopPropagation(); lyrExplainLine(ln); }
        }
      }, true);
    }
    var tb = $("fTrBtn"); if (tb) tb.onclick = function(e){ e.stopPropagation(); lyrTrToggle(); };
    var eb = $("fExplainBtn"); if (eb) eb.onclick = function(e){ e.stopPropagation(); lyrExplainToggle(); };
    var go = $("lyrFindGo"); if (go) go.onclick = function(e){ e.preventDefault(); lyrFindGo(); };
    var fi = $("lyrFindInput");
    if (fi) fi.addEventListener("keydown", function(e){ if (e.key === "Enter"){ e.preventDefault(); lyrFindGo(); } });
    var fs = $("lyrFindSheet");
    if (fs) fs.addEventListener("click", function(e){
      var cb = e.target.closest("[data-act=lyr-find-close]");
      if (cb){ e.preventDefault(); lyrFindClose(); return; }
      var row = e.target.closest(".row[data-id]");
      if (row && !e.target.closest("button[data-act]")){ lyrFindPlayRow(row.dataset.id); }
    });
    var is = $("lyrInfoSheet");
    if (is) is.addEventListener("click", function(e){
      var cb = e.target.closest("[data-act=lyr-info-close]");
      if (cb){ e.preventDefault(); lyrInfoClose(); }
    });
    lyrTrSyncBtn(); lyrExplainSyncBtn();
  })();
  /* ================= AP081: 탐색 — 가수 페이지·음악 룰렛·음악 블라인드 ================= */
  function exPool(){
    var out = [], seen = {};
    function add(t){ if (!t) return; var k = String(t.id || t.videoId || t.title); if (seen[k]) return; seen[k] = 1; out.push(t); }
    myLibrary().forEach(add);
    (S.chartItems || []).forEach(function(it){
      add({ id: "c" + it.rank, chart: true, rank: it.rank, date: it.date || S.chartDate, title: it.title, artist: it.artist, thumb: it.img, official: it.official, tags: it.tags });
    });
    (S.searchRes || []).forEach(function(t){
      var vid = t.videoId || t.video_id || "";
      add(vid ? { id: "y:" + vid, videoId: vid, title: t.title, artist: t.artist || t.channel, duration: t.duration, thumb: t.thumb, isYt: true } : t);
    });
    return out;
  }
  function exRoulette(){
    if (S.exRoul.spinning) return;
    var pool = (S.exBlindPool && S.exBlindPool.length >= 2) ? S.exBlindPool : exPool();
    if (!pool.length){ toast("룰렛에 넣을 곡이 없어요. 먼저 노래를 찾아 담아 주세요"); return; }
    S.exRoul.spinning = true;
    render();
    var picked = pool[Math.floor(Math.random() * pool.length)];
    var ticks = 0;
    var iv = setInterval(function(){
      ticks++;
      var p = pool[Math.floor(Math.random() * pool.length)];
      var box = $("exRoulBox");
      if (box){
        var th = thumbFor(p);
        box.innerHTML = '<span class="art">' + (th ? '<img src="' + esc(thumbSm(p)) + '" alt="">' : IC.note) + '</span>' +
          '<span class="tt"><b>' + esc(cleanTitle(p.title) || p.title || "") + '</b><span>' + esc(p.artist || "") + '</span></span>';
      }
      if (ticks >= 12){
        clearInterval(iv);
        S.exRoul.spinning = false;
        S.exRoul.track = picked;
        render();
        playTrack(picked);
        toast("룰렛이 골랐어요: " + (cleanTitle(picked.title) || picked.title || ""));
      }
    }, 90);
  }
  var _blindTimer = null;
  function _blindTodayKey(){
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth()+1).padStart(2,"0") + "-" + String(d.getDate()).padStart(2,"0");
  }
  function _blindLoadStats(){
    try {
      var raw = JSON.parse(localStorage.getItem("mw_blind_stats_v1") || "{}") || {};
      if (!raw || typeof raw !== "object" || Array.isArray(raw)) raw = {}; /* 261220-MD2359B 깨진 기록은 빈 기록으로 */
      var _nn = function(v){ return (typeof v === "number" && isFinite(v) && v > 0) ? Math.floor(v) : 0; }; /* 261220-MD2359B 숫자가 아니면 최고기록이 NaN으로 굳지 않아요 */
      return {
        bestScore: _nn(raw.bestScore),
        bestStreak: _nn(raw.bestStreak),
        attendDays: _nn(raw.attendDays),
        lastPlayDate: (typeof raw.lastPlayDate === "string") ? raw.lastPlayDate : "",
        titles: Array.isArray(raw.titles) ? raw.titles.filter(function(x){ return typeof x === "string" && x; }) : []
      };
    } catch(e){
      return { bestScore: 0, bestStreak: 0, attendDays: 0, lastPlayDate: "", titles: [] };
    }
  }
  function _blindSaveStats(score, streak, isDailyDone){
    var st = _blindLoadStats();
    var today = _blindTodayKey();
    if (st.lastPlayDate !== today){
      var y = new Date(Date.now() - 86400000);
      var yk = y.getFullYear() + "-" + String(y.getMonth()+1).padStart(2,"0") + "-" + String(y.getDate()).padStart(2,"0");
      st.attendDays = (st.lastPlayDate === yk) ? (st.attendDays + 1) : 1;
      st.lastPlayDate = today;
    }
    if (score > st.bestScore) st.bestScore = score;
    if (streak > st.bestStreak) st.bestStreak = streak;
    var addTitle = function(t){ if (st.titles.indexOf(t) < 0) st.titles.push(t); };
    if (score > 0) addTitle("음악 입문자");
    if (st.bestStreak >= 10) addTitle("귀신");
    if (st.bestScore >= 1000) addTitle("음악 박사");
    if (isDailyDone) addTitle("일일 도전자");
    try { localStorage.setItem("mw_blind_stats_v1", JSON.stringify(st)); } catch(e){}
    return st;
  }
  function _blindNormTitle(s){
    return String(s || "").toLowerCase().replace(/\([^)]*\)|\[[^\]]*\]/g, "").replace(/[\s\-_,.!?'"·]/g, "");
  }
  function _blindClearTimer(){
    if (_blindTimer){ clearInterval(_blindTimer); _blindTimer = null; }
  }
  /* 261213: 블라인드 난이도 5단계 — 1단계가 제일 길게(15초), 5단계가 제일 짧게(3초·직접입력) 들어요. */
  var BLIND_LEVELS = [
    { level: 1, sec: 15, choices: 4 }, { level: 2, sec: 13, choices: 4 },
    { level: 3, sec: 11, choices: 4 }, { level: 4, sec: 10, choices: 4 },
    { level: 5, sec: 9, choices: 4 }, { level: 6, sec: 8, choices: 4 },
    { level: 7, sec: 7, choices: 4 }, { level: 8, sec: 6, choices: 4 },
    { level: 9, sec: 5, choices: 4 }, { level: 10, sec: 3, choices: 4 }
  ];
  function _blindLevel(){
    var lv = 3;
    try { var _raw = localStorage.getItem("mw_blind_level_v1"); lv = (typeof _raw === "string" && /^\d+$/.test(_raw.trim())) ? Number(_raw.trim()) : 3; if (!lv) lv = 3; } catch(e){} /* 261221-MD0052A 16진·지수·소수 저장값이 엉뚱한 단계로 시작함 방지 */
    if (lv < 1) lv = 1; if (lv > 10) lv = 10;
    return lv;
  }
  function _blindSetLevel(lv){
    lv = Math.max(1, Math.min(10, Math.floor((typeof lv === "number" && isFinite(lv)) ? lv : ((typeof lv === "string" && /^\d+$/.test(lv.trim())) ? Number(lv.trim()) : 1)) || 1)); /* 261221-MD0052A */
    try { localStorage.setItem("mw_blind_level_v1", String(lv)); } catch(e){}
    S.exBlindLevel = lv;
    return lv;
  }
  function _blindLevelCfg(lv){ return BLIND_LEVELS[Math.max(1, Math.min(10, Math.floor((typeof lv === "number" && isFinite(lv)) ? lv : ((typeof lv === "string" && /^\d+$/.test(lv.trim())) ? Number(lv.trim()) : 1)) || 1)) - 1]; } /* 261221-MD0052A 소수 단계에서 구성이 비지 않게 */
  /* 261213: 태그로 문제 만들기 — 가수·장르·시대·프로그램 태그를 써요. 품질 검사 통과한 것만 써요. */
  var BLIND_GENRES = ["발라드", "댄스", "힙합", "트로트", "OST", "R&B", "록", "팝", "인디", "재즈"];
  function _blindItemTags(t){
    var artist = String(t.artist || t.channel || "");
    var hay = (String(t.title || "") + " " + artist + " " + ((t.tags || []).join(" ")) + " " + ((t.artist_tags || []).join(" ")) + " " + ((t.program_tags || []).join(" "))).toLowerCase();
    var genres = [];
    BLIND_GENRES.forEach(function(g){ if (hay.indexOf(g.toLowerCase()) >= 0) genres.push(g); });
    var era = "";
    var m = String(t.date || "").match(/^(\d{4})/);
    if (m){ var dec = Math.floor(Number(m[1]) / 10) * 10; era = dec + "년대"; }
    var programs = [];
    (t.program_tags || []).forEach(function(p){ if (p && programs.indexOf(p) < 0) programs.push(p); });
    return { artist: artist, genres: genres, era: era, programs: programs };
  }
  function blindTagPool(){
    try { loadVideoCatalog(); } catch(e){}
    var out = [], seen = {};
    function add(t){
      if (!t || !t.title) return;
      if (t.quality_pass === false) return;
      var k = _blindNormTitle(cleanTitle(t.title) || t.title);
      if (!k || seen[k]) return;
      seen[k] = 1;
      var c = {};
      for (var key in t) c[key] = t[key];
      c._tags = _blindItemTags(t);
      out.push(c);
    }
    exPool().forEach(add);
    (S.videoCatalog || []).forEach(function(v){
      add({ id: "v:" + (v.video_id || v.videoId || ""), videoId: v.video_id || v.videoId || "", title: v.title, artist: v.artist, channel: v.channel, thumb: v.thumb, duration: v.duration, official: v.official, quality_pass: v.quality_pass, tags: v.tags, artist_tags: v.artist_tags, program_tags: v.program_tags, date: v.date || "" });
    });
    return out;
  }
  function blindCatValues(cat){
    var pool = blindTagPool();
    var map = {}, order = [];
    pool.forEach(function(t){
      var tg = t._tags || _blindItemTags(t);
      var vals = [];
      if (cat === "artist") vals = [tg.artist];
      else if (cat === "era") vals = tg.era ? [tg.era] : [];
      else if (cat === "genre") vals = tg.genres;
      vals.forEach(function(v){
        if (!v) return;
        if (!map[v]){ map[v] = 0; order.push(v); }
        map[v]++;
      });
    });
    var list = order.map(function(v){ return { value: v, count: map[v] }; });
    list.sort(function(a, b){ return b.count - a.count; });
    return list.slice(0, 12);
  }
  function blindCatPool(cat, val){
    var pool = blindTagPool();
    if (!cat || cat === "random" || !val) return pool;
    return pool.filter(function(t){
      var tg = t._tags || _blindItemTags(t);
      if (cat === "artist") return tg.artist === val;
      if (cat === "era") return tg.era === val;
      if (cat === "genre") return tg.genres.indexOf(val) >= 0;
      return true;
    });
  }
  function blindAiReview(){
    if (S.exAiBusy){ toast("AI 검수 중이에요"); return; }
    var log = [];
    try { log = JSON.parse(localStorage.getItem("mw_blind_log_v1") || "[]") || []; } catch(e){}
    if (!Array.isArray(log)) log = []; /* 261220-MD2359B 목록 아닌 저장값이어도 AI 검수가 멈추지 않아요 */
    var lv = _blindLevel();
    var recent = log.slice(-20).filter(function(r){ return r && typeof r === "object" && !Array.isArray(r); }); /* 261220-MD2359B */
    var ok = 0; recent.forEach(function(r){ if (r.ok) ok++; });
    var acc = recent.length ? Math.round(ok / recent.length * 100) : -1;
    var prompt = "너는 음악 블라인드 게임 난이도 조절 도우미야. 지금 난이도는 " + lv + "단계(1=15초·쉬움, 5=3초·직접입력·어려움)야. "
      + (acc >= 0 ? ("최근 " + recent.length + "문제 중 " + ok + "개 맞혔어 (정답률 " + acc + "%). ") : "아직 푼 문제가 없어. ")
      + "이 사람에게 맞는 난이도 단계를 숫자 하나만 추천해 줘. 정답률이 높으면 올리고, 낮으면 내려. 답은 '3'처럼 숫자 하나만 적어.";
    S.exAiBusy = true; render();
    aiPost(prompt, "fast", 200).then(function(text){
      S.exAiBusy = false;
      var m = String(text || "").match(/[1-5]/);
      if (!m){ toast("AI가 단계를 정하지 못했어요. 그대로 둘게요"); render(); return; }
      var nlv = _blindSetLevel(Number(m[0]));
      toast("AI 검수: 난이도를 " + nlv + "단계로 바꿨어요");
      render();
    }).catch(function(){
      S.exAiBusy = false;
      toast("AI 검수를 못 받았어요. 그대로 둘게요");
      render();
    });
  }
  function _blindModeCfg(mode){
    var lv = _blindLevelCfg(_blindLevel());
    if (mode === "daily") return { key: "daily", label: "일일 도전", sec: lv.sec, choices: lv.choices, totalQ: 10 };
    return { key: "normal", label: "보통", sec: lv.sec, choices: lv.choices };
  }
  function _blindBuildRound(pool, mode, dailyIdx){
    var cfg = _blindModeCfg(mode);
    var src = pool.slice();
    if (mode === "easy" && src.length > 16){
      src = src.slice(0, Math.max(12, Math.floor(src.length * 0.5)));
    }
    var picked = null;
    if (false){
      var seedStr = _blindTodayKey();
      var h = 0;
      for (var i = 0; i < seedStr.length; i++) h = (h * 31 + seedStr.charCodeAt(i)) % 999983;
      var idx = (h + (dailyIdx || 0) * 17) % src.length;
      picked = src[idx];
    } else {
      var cur = S.exBlind && S.exBlind.track;
      var curId = cur ? String(cur.id || cur.videoId || cur.title) : "";
      var cand = src.filter(function(x){ return String(x.id || x.videoId || x.title) !== curId; });
      if (!cand.length) cand = src;
      picked = cand[Math.floor(Math.random() * cand.length)];
    }
    var opts = [];
    if (cfg.choices > 0){
      opts.push(picked);
      var others = pool.filter(function(x){ return _blindNormTitle(cleanTitle(x.title) || x.title) !== _blindNormTitle(cleanTitle(picked.title) || picked.title); });
      while (opts.length < cfg.choices && others.length){
        var ridx = Math.floor(Math.random() * others.length);
        opts.push(others.splice(ridx, 1)[0]);
      }
      for (var j = opts.length - 1; j > 0; j--){
        var k = Math.floor(Math.random() * (j + 1));
        var tmp = opts[j]; opts[j] = opts[k]; opts[k] = tmp;
      }
    }
    return { track: picked, options: opts, sec: cfg.sec };
  }
  function _blindStartClipTimer(sec){
    _blindClearTimer();
    if (!S.exBlind) return;
    S.exBlind.timeLeft = sec;
    _blindTimer = setInterval(function(){
      if (!S.exBlind || !S.exBlind.active || S.exBlind.revealed || S.exBlind.gameOver){
        _blindClearTimer();
        return;
      }
      S.exBlind.timeLeft = Math.max(0, (S.exBlind.timeLeft || 0) - 1);
      var el = document.getElementById("blindTimerTxt");
      if (el) el.textContent = S.exBlind.timeLeft + "초";
      if (S.exBlind.timeLeft <= 0){
        _blindClearTimer();
        try { if (typeof audEl !== "undefined" && audEl && !audEl.paused) audEl.pause(); } catch(e){}
      }
    }, 1000);
  }
  var BLIND_THEMES = [
    { key: "all", label: "전체", q: "" },
    { key: "아이돌", label: "아이돌", q: "케이팝 아이돌 인기곡", kw: ["뉴진스","에스파","아이브","르세라핌","방탄","블랙핑크","세븐틴","트와이스","스트레이키즈","라이즈","NCT"] },
    { key: "발라드", label: "발라드", q: "한국 발라드 명곡 모음", kw: ["발라드","임영웅","성시경","폴킴","멜로망스","박효신","이무진","백예린","태연"] },
    { key: "댄스", label: "댄스", q: "신나는 댄스 팝 히트곡", kw: ["댄스","dance","에스파","아이브","싸이","트와이스","뉴진스"] },
    { key: "힙합", label: "힙합", q: "한국 힙합 랩 인기곡", kw: ["힙합","랩","지코","박재범","비오","창모","쇼미더머니","다이나믹듀오"] },
    { key: "트로트", label: "트로트", q: "인기 트로트 대표곡", kw: ["트로트","임영웅","영탁","이찬원","장윤정","송가인","김호중"] },
    { key: "OST", label: "OST", q: "드라마 영화 OST 명곡", kw: ["ost","도깨비","선재","눈물의여왕","슬기로운","이태원"] },
    { key: "출근길", label: "출근길", q: "출근길 듣기 좋은 상쾌한 노래", kw: ["데이식스","잔나비","아이유","폴킴","악뮤"] },
    { key: "운동", label: "운동", q: "운동할 때 듣는 신나는 노래", kw: ["workout","방탄","블랙핑크","세븐틴","에스파","싸이"] },
    { key: "비 오는 날", label: "비 오는 날", q: "비 오는 날 듣기 좋은 감성 노래", kw: ["비","rain","헤이즈","폴킴","장범준","에픽하이","아이유"] },
    { key: "아이유", label: "가수·아이유", q: "아이유 대표곡", kw: ["아이유","iu"] },
    { key: "뉴진스", label: "가수·뉴진스", q: "뉴진스 대표곡", kw: ["뉴진스","newjeans"] },
    { key: "방탄소년단", label: "가수·방탄소년단", q: "방탄소년단 대표곡", kw: ["방탄소년단","bts","정국"] }
  ];
  function _blindMatchTheme(t, th){
    if (!th || th.key === "all") return true;
    var hay = (String(t.title || "") + " " + String(t.artist || "") + " " + String(t.tag || "")).toLowerCase();
    var kws = th.kw || [th.key];
    for (var i = 0; i < kws.length; i++){
      if (hay.indexOf(String(kws[i]).toLowerCase()) >= 0) return true;
    }
    return false;
  }
  function _blindDedupTracks(list){
    var seen = {}, out = [];
    (list || []).forEach(function(t){
      if (!t || !t.title) return;
      var k = _blindNormTitle(cleanTitle(t.title) || t.title);
      if (!k || seen[k]) return;
      seen[k] = true;
      out.push(t);
    });
    return out;
  }
  function _blindMapYt(items, fallbackArtist){
    return (items || []).filter(function(x){ return x && x.id && x.title; }).map(function(x){
      return {
        id: "y:" + x.id, videoId: x.id, title: x.title,
        artist: x.channel || fallbackArtist || "",
        thumb: x.thumbnail || "", duration: x.duration || 0,
        official: !!x.official, src: "yt"
      };
    });
  }
  function _blindLaunchWithPool(pool, label){
    var cleanPool = _blindDedupTracks(pool);
    if (cleanPool.length < 2){ toast("곡을 충분히 찾지 못했어요. 다른 테마나 가수를 골라 주세요"); return; }
    var mode = S.exBlindMode || "normal";
    var cfg = _blindModeCfg(mode);
    var round = _blindBuildRound(cleanPool, mode, 0);
    playTrack(round.track);
    S.exBlindPool = cleanPool;
    S.exBlindThemeLabel = label || "전체";
    S.exBlind = {
      active: true, revealed: false, gameOver: false,
      mode: mode, themeLabel: label || "전체",
      track: round.track, options: round.options,
      score: (S.exBlind && S.exBlind.keepScore) || 0, streak: 0, lives: 3, qNum: 1, totalQ: 10, stage: _blindLevel(),
      timeLeft: round.sec, hintPenalty: 0, hints: {}, pickedIdx: -1, lastResult: ""
    };
    _blindStartClipTimer(round.sec);
    _blindSaveStats(0, 0, false);
    try { syncUI(); } catch(e){}
    render();
    toast((label ? label + " · " : "") + cfg.label + " 모드로 시작해요!");
  }
  function exBlindStartArtist(){
    var inp = document.getElementById("blindArtistInput");
    var q = String((inp ? inp.value : S.exBlindArtistQ) || "").trim();
    if (!q){ toast("가수 이름을 적어 주세요"); return; }
    S.exBlindArtistQ = q;
    S.exBlindBusy = true; render();
    var ql = q.toLowerCase();
    var localHits = exPool().filter(function(t){
      return String(t.artist || "").toLowerCase().indexOf(ql) >= 0 || String(t.title || "").toLowerCase().indexOf(ql) >= 0;
    });
    var _bbp=null; /* 261221-MD0023B 동기 오류여도 블라인드 바쁜 표시가 풀려요 */
    try{ _bbp=fetch(API + "/yt-search?q=" + encodeURIComponent(q + " 대표곡")); }catch(e){ _bbp=Promise.reject(e); }
    Promise.resolve(_bbp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0023B */
      S.exBlindBusy = false;
      var remote = _blindMapYt((d && d.results) || [], q);
      var merged = _blindDedupTracks(localHits.concat(remote));
      if (merged.length < 2){
        return fetch(API + "/yt-search?q=" + encodeURIComponent(q)).then(function(r2){ return r2.json(); }).then(function(d2){
          var r2list = _blindMapYt((d2 && d2.results) || [], q);
          _blindLaunchWithPool(merged.concat(r2list), "가수 · " + q);
        });
      }
      _blindLaunchWithPool(merged, "가수 · " + q);
    }).catch(function(){
      S.exBlindBusy = false;
      if (localHits.length >= 2) _blindLaunchWithPool(localHits, "가수 · " + q);
      else { render(); toast("가수 곡을 불러오지 못했어요. 다시 시도해 주세요"); }
    });
  }
  function exBlindStart(){
    var cat = S.exBlindCat || "random";
    var val = S.exBlindCatVal || "";
    if (cat === "artist" && val){
      S.exBlindArtistQ = val;
      exBlindStartArtist();
      return;
    }
    var pool = blindCatPool(cat, val);
    var label = "전체";
    if (cat === "era" && val) label = val;
    else if (cat === "genre" && val) label = "장르 · " + val;
    if (pool.length >= 2){ _blindLaunchWithPool(pool, label); return; }
    var full = blindTagPool();
    if (full.length >= 2){ _blindLaunchWithPool(full, label + " (전체에서)"); return; }
    toast("블라인드로 들을 곡이 없어요. 먼저 노래를 담아 주세요");
  }
  function _blindJudgeAnswer(correct, pickedIdx){
    var b = S.exBlind;
    if (!b || !b.active || b.revealed || b.gameOver) return;
    _blindClearTimer();
    b.revealed = true;
    b.pickedIdx = (typeof pickedIdx === "number") ? pickedIdx : -1;
    if (correct){
      b.streak = (b.streak || 0) + 1;
      var mult = b.streak >= 3 ? 3 : (b.streak === 2 ? 2 : 1);
      var base = 100 + Math.max(0, Number(b.timeLeft || 0)) * 10 - Number(b.hintPenalty || 0);
      var gained = Math.max(10, base) * mult;
      b.score = (b.score || 0) + gained;
      b.lastResult = "정답! +" + gained + "점" + (mult > 1 ? " (" + b.streak + "연속 " + mult + "배)" : "");
      toast(b.lastResult);
    } else {
      b.streak = 0;
      b.lives = Math.max(0, (b.lives || 0) - 1);
      b.lastResult = "아쉬워요! 목숨 1개 감소";
      if (b.lives <= 0) b.gameOver = true;
      toast(b.lastResult);
    }
    /* 261213: 난이도 자동 조절 — 맞히면 한 단계 위로(짧게), 틀리면 한 단계 아래로(길게) */
    var _lv = b.stage || _blindLevel();
    try {
      var _log = JSON.parse(localStorage.getItem("mw_blind_log_v1") || "[]");
      if (!Array.isArray(_log)) _log = [];
      _log.push({ d: _blindTodayKey(), cat: S.exBlindCat || "random", val: S.exBlindCatVal || "", level: _lv, ok: correct ? 1 : 0 });
      localStorage.setItem("mw_blind_log_v1", JSON.stringify(_log.slice(-50)));
    } catch(e){}
    var isDailyDone = (b.qNum >= 10); if (isDailyDone && b.lives > 0) b.stageDone = true;
    if (isDailyDone) b.gameOver = true;
    _blindSaveStats(b.score, b.streak, isDailyDone && b.lives > 0);
    try { syncUI(); } catch(e){}
    render();
  }
  function exBlindPick(idx){
    var b = S.exBlind;
    if (!b || !b.active || b.revealed || b.gameOver) return;
    var opt = (b.options || [])[idx];
    if (!opt) return;
    var ok = _blindNormTitle(cleanTitle(opt.title) || opt.title) === _blindNormTitle(cleanTitle(b.track.title) || b.track.title);
    _blindJudgeAnswer(ok, idx);
  }
  function exBlindSubmitInput(){
    var b = S.exBlind;
    if (!b || !b.active || b.revealed || b.gameOver) return;
    var inp = document.getElementById("blindAnsInput");
    var val = inp ? inp.value.trim() : "";
    if (!val){ toast("노래 제목을 입력해 주세요"); return; }
    var ans = _blindNormTitle(cleanTitle(b.track.title) || b.track.title);
    var usr = _blindNormTitle(val);
    var ok = !!(usr && (ans === usr || (usr.length >= 2 && ans.indexOf(usr) >= 0)));
    _blindJudgeAnswer(ok, -1);
  }
  function exBlindHint(kind){
    var b = S.exBlind;
    if (!b || !b.active || b.revealed || b.gameOver) return;
    b.hints = b.hints || {};
    if (kind === "ch" && !b.hints.ch){
      var t = cleanTitle(b.track.title) || b.track.title || "";
      b.hints.ch = t.slice(0, 1) + (t.length > 1 ? "…" : "");
      b.hintPenalty = (b.hintPenalty || 0) + 20;
    } else if (kind === "ar" && !b.hints.ar){
      b.hints.ar = b.track.artist || "정보 없음";
      b.hintPenalty = (b.hintPenalty || 0) + 20;
    } else if (kind === "5s" && !b.hints.more5){
      b.hints.more5 = true;
      b.hintPenalty = (b.hintPenalty || 0) + 15;
      try { if (typeof audEl !== "undefined" && audEl && audEl.paused) audEl.play(); } catch(e){}
      _blindStartClipTimer((b.timeLeft || 0) + 5);
    }
    render();
  }
  function exBlindReveal(){
    if (!S.exBlind || !S.exBlind.active) return;
    _blindJudgeAnswer(false, -1);
  }
  function exBlindStop(){
    _blindClearTimer();
    S.exBlind = { active: false, revealed: false, track: null };
    try { syncUI(); } catch(e){}
    render();
  }
  function exBlindNext(){
    var b = S.exBlind;
    if (!b){ exBlindStart(); return; }
    if (b.stageDone){
      var nextStage = Math.min(10, (b.stage || _blindLevel()) + 1);
      _blindSetLevel(nextStage);
      b.stage = nextStage; b.qNum = 0; b.lives = 3; b.stageDone = false; b.gameOver = false;
      toast(nextStage + "단계 시작! 점수는 그대로 이어져요");
    } else if (b.gameOver){ exBlindStart(); return; }
    var pool = (S.exBlindPool && S.exBlindPool.length >= 2) ? S.exBlindPool : exPool();
    if (!pool.length){ toast("블라인드로 들을 곡이 없어요. 먼저 노래를 담아 주세요"); return; }
    var round = _blindBuildRound(pool, b.mode || "normal", b.qNum || 1);
    playTrack(round.track);
    b.revealed = false;
    b.track = round.track;
    b.options = round.options;
    b.qNum = (b.qNum || 1) + 1;
    b.timeLeft = round.sec;
    b.hintPenalty = 0;
    b.hints = {};
    b.pickedIdx = -1;
    b.lastResult = "";
    _blindStartClipTimer(round.sec);
    try { syncUI(); } catch(e){}
    render();
    toast("다음 문제예요!");
  }
  function exSaveArtist(a){
    if (!a || !a.browseId) return;
    var list = (S.exRecentArtists || []).filter(function(x){ return String(x.browseId) !== String(a.browseId); });
    list.unshift({ browseId: a.browseId, name: a.name || "", thumb: a.thumb || "", query: a.query || a.name || "" });
    S.exRecentArtists = list.slice(0, 8);
    try { localStorage.setItem("mw_ex_artists", JSON.stringify(S.exRecentArtists)); } catch(e){}
  }
  function exArtistSearch(){
    var inp = $("exArtistInput");
    var q = String((inp ? inp.value : S.exArtistQ) || "").trim();
    if (!q){ toast("가수 이름을 적어 주세요"); return; }
    S.exArtistQ = q;
    S.exArtistBusy = true; S.exArtistErr = ""; render();
    var _exp=null; /* 261221-MD0023B 동기 오류여도 가수검색 바쁜 표시가 풀려요 */
    try{ _exp=fetch(API + "/artist-search?q=" + encodeURIComponent(q)); }catch(e){ _exp=Promise.reject(e); }
    Promise.resolve(_exp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0023B */
      S.exArtistBusy = false;
      if (d && d.ok && d.artist && d.artist.browseId){
        var a = d.artist;
        exSaveArtist({ browseId: a.browseId, name: a.name, thumb: a.thumb, query: q });
        S.exArtistErr = "";
        render();
        openArtist(a.browseId, q);
      } else {
        S.exArtistErr = "이 이름으로는 가수를 못 찾았어요. 이름을 조금 다르게 적어 보세요.";
        render();
      }
    }).catch(function(){
      S.exArtistBusy = false;
      S.exArtistErr = "가수를 찾지 못했어요. 연결을 확인하고 다시 눌러 주세요.";
      render();
    });
  }
  function exploreTrendingTracks(){
    /* 261219-TREND1: 외부 차트(멜론·벅스) 상승폭만 쓴다. 개인 청취 곡으로 채우지 않는다. */
    if (!S.trendLoaded && !S.trendLoading){
      S.trendLoading = true;
      var _trp=null; /* 261221-MD0023A 동기 오류여도 급상승 불러오기가 풀려요 */
      try{ _trp=fetch("/music-app/api/chart/trending"); }catch(e){ _trp=Promise.reject(e); }
      Promise.resolve(_trp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0023A */
        S.trendItems = (d && Array.isArray(d.items)) ? d.items.filter(function(x){ return x && typeof x === "object" && !Array.isArray(x); }).slice(0, 5) : []; /* 261221-MD0059A 급상승은 곡 목록일 때만 받아요 */
        S.trendLoaded = true; S.trendLoading = false; render();
      }).catch(function(){ S.trendItems = []; S.trendLoaded = true; S.trendLoading = false; render(); });
    }
    return (S.trendItems || []).slice(0, 5);
  }
  function exploreLatestTracks(){
    var pool = (S.homeItems && S.homeItems.length) ? S.homeItems.slice() : ((S.data && S.data.chart) ? S.data.chart.slice() : []);
    var albums = (S.newAlbums || []).slice(0, 5);
    var out = [];
    if (albums.length){
      albums.forEach(function(a){
        out.push({ _isAlbum: true, artist: a.artist || "", album: a.album || "", date: (a.release_date || "").slice(0, 10), img: a.artwork || "" });
      });
      return out;
    }
    var seen = {};
    pool.slice(-12).reverse().forEach(function(t){
      if (!t || !t.id || seen[String(t.id)]) return;
      seen[String(t.id)] = 1;
      if (out.length < 5) out.push(t);
    });
    return out;
  }
  function exploreHtml(){
    var h = '';
    var trendList = exploreTrendingTracks();
    var latestList = exploreLatestTracks();
    h += '<div class="ex-card"><div class="ex-hd-row"><div class="ex-h">' + IC.spark + '실시간 급상승</div>' +
      (trendList.length ? '<button class="mini-btn hot" data-act="ex-play-trending">전체 듣기</button>' : '') + '</div>' +
      '<div class="ex-p">멜론·벅스 차트에서 어제보다 순위가 오른 곡을 모았어요.</div>';
    if (trendList.length){
      h += '<div class="list ex-bundle-list">' + trendList.map(function(t, i){ var _b = (t.isNew ? '신규' : '▲' + (t.delta || 0)) + (t.source ? ' · ' + t.source : ''); return trackRow(t, { rank: i + 1, delta: '<span class="trend-badge">' + esc(_b) + '</span>' }); }).join("") + '</div>';
    } else {
      h += '<div class="empty">' + (S.trendLoaded ? '오늘은 외부 차트에서 크게 오른 곡이 없어요.' : '외부 차트에서 급상승 곡을 불러오는 중이에요.') + '</div>';
    }
    h += '</div>';

    h += '<div class="ex-card"><div class="ex-hd-row"><div class="ex-h">' + IC.note + '최신곡 묶음</div>' +
      (latestList.length && !latestList[0]._isAlbum ? '<button class="mini-btn hot" data-act="ex-play-latest">전체 듣기</button>' : '') + '</div>' +
      '<div class="ex-p">따끈한 새 앨범과 최신 추천 곡을 바로 들어 보세요.</div>';
    if (latestList.length){
      if (latestList[0]._isAlbum){
        h += '<div class="ex-latest-albs">' + latestList.map(function(a){
          return '<button class="newalb-main ex-alb-btn" data-act="new-album-search" data-artist="' + esc(a.artist) + '" data-album="' + esc(a.album) + '">' +
            (a.img ? '<img src="' + esc(a.img) + '" alt="">' : '<span class="newalb-ic">' + IC.note + '</span>') +
            '<span class="newalb-info"><span class="newalb-t">' + esc(a.album) + '</span>' +
            '<span class="newalb-a">' + esc(a.artist) + (a.date ? ' · ' + esc(a.date) : '') + '</span></span></button>';
        }).join("") + '</div>';
      } else {
        h += '<div class="list ex-bundle-list">' + latestList.map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
      }
    } else {
      h += '<div class="empty">최신 곡 정보를 불러오는 중이에요.</div>';
    }
    h += '</div>';

    h += '<div class="ex-card"><div class="ex-h">' + IC.note + '가수 페이지</div>' +
      '<div class="ex-p">가수 이름을 적으면 그 가수의 노래와 앨범을 한 번에 모아 보여 드려요.</div>' +
      '<div class="ex-artist-in"><input id="exArtistInput" type="search" enterkeyhint="search" placeholder="가수 이름 (예: 아이유)" autocomplete="off" value="' + esc(S.exArtistQ || "") + '">' +
      '<button type="button" data-act="ex-artist-go">찾기</button></div>';
    if (S.exArtistBusy) h += '<div class="empty"><span class="spin"></span> 가수를 찾는 중…</div>';
    if (S.exArtistErr) h += '<div class="err">' + esc(S.exArtistErr) + '</div>';
    if ((S.exRecentArtists || []).length){
      h += '<div class="sec-t" style="margin-top:6px">최근 본 가수</div><div class="chips">' + S.exRecentArtists.map(function(a){
        return '<button class="chip" data-act="artist-open" data-id="' + esc(a.browseId) + '" data-q="' + esc(a.query || a.name) + '">' + esc(a.name || a.query) + '</button>';
      }).join("") + '</div>';
    }
    h += '</div>';

    var r = S.exRoul || {};
    var rt = r.track;
    var rth = rt ? thumbFor(rt) : "";
    h += '<div class="ex-card"><div class="ex-h">' + IC.shuffle + '음악 룰렛</div>' +
      '<div class="ex-p">버튼을 누르면 내 곡과 차트에서 하나를 골라 바로 틀어 드려요. 뭘 들을지 고민될 때 딱이에요.</div>' +
      '<div class="ex-roul' + (r.spinning ? " spin" : "") + '" id="exRoulBox">' +
      (rt ? '<span class="art">' + (rth ? '<img src="' + esc(thumbSm(rt)) + '" alt="">' : IC.note) + '</span>' +
              '<span class="tt"><b>' + esc(cleanTitle(rt.title) || rt.title || "") + '</b><span>' + esc(rt.artist || "") + '</span></span>'
          : '<span class="art">' + IC.shuffle + '</span><span class="tt"><b>아직 고른 곡이 없어요</b><span>룰렛을 돌려 보세요</span></span>') +
      '</div><button class="ex-btn" data-act="ex-roulette">' + (r.spinning ? "돌리는 중…" : "룰렛 돌리기") + '</button></div>';

    var b = S.exBlind || {};
    var bMode = S.exBlindMode || "normal";
    var bTheme = S.exBlindTheme || "all";
    var bStats = _blindLoadStats();
    h += '<div class="ex-card"><div class="ex-h">' + IC.play + '음악 블라인드 게임</div>' +
      '<div class="ex-p">짧게 듣고 제목을 맞히는 게임이에요. 연속 정답은 2배·3배 점수!</div>';
    if (b.active && b.track){
      var bth = thumbFor(b.track);
      var hearts = "";
      for (var hi = 0; hi < 3; hi++) hearts += (hi < (b.lives || 0) ? "❤️" : "🤍");
      h += '<div class="blind-hud">' +
        '<span>' + (b.stage || 1) + '단계 · 점수 ' + (b.score || 0) + '점</span>' +
        '<span>' + (b.streak || 0) + '연속</span>' +
        '<span>' + hearts + '</span>' +
        '<span>' + (b.totalQ ? (b.qNum + '/' + b.totalQ + '문제 ') : (b.qNum + '번 ')) + '<b id="blindTimerTxt">' + (b.timeLeft || 0) + '초</b></span>' +
      '</div>';
      h += '<div class="blind-wrap"><div class="blind-art' + (b.revealed ? " revealed" : "") + '">' +
        (bth ? '<img src="' + esc(thumbSm(b.track)) + '" alt="">' : IC.note) + '</div>';
      if (b.gameOver){
        h += '<div class="blind-q">게임 종료! 최종 ' + (b.score || 0) + '점</div>' +
          '<div class="blind-sub">' + esc(b.lastResult || "수고했어요!") + ' · 최고 기록 ' + bStats.bestScore + '점</div>' +
          '<div class="chips" style="justify-content:center">' +
          '<button class="chip on" data-act="ex-blind-start">다시 도전</button>' +
          '<button class="chip" data-act="ex-blind-stop">나가기</button></div>';
      } else if (b.revealed){
        var _rans = parseTrack(b.track.title || "", b.track.artist || "");
        h += '<div class="blind-q">' + esc(_rans.title || cleanTitle(b.track.title) || b.track.title || "") + '</div>' +
          '<div class="blind-sub">' + esc(_rans.artist || b.track.artist || "") + ' · ' + esc(b.lastResult || "") + '</div>' +
          '<div class="chips" style="justify-content:center">' +
          '<button class="chip on" data-act="ex-blind-next">' + (b.stageDone ? '다음 단계' : '다음 문제') + '</button>' +
          '<button class="chip" data-act="ex-blind-stop">그만 두기</button></div>';
      } else {
        h += '<div class="blind-q">무슨 노래일까요?</div>';
        var hTexts = [];
        if (b.hints && b.hints.ch) hTexts.push("첫 글자: " + b.hints.ch);
        if (b.hints && b.hints.ar) hTexts.push("가수: " + b.hints.ar);
        if (hTexts.length) h += '<div class="blind-sub">' + esc(hTexts.join(" · ")) + '</div>';
        if (b.options && b.options.length){
          h += '<div class="blind-choices">';
          for (var oi = 0; oi < b.options.length; oi++){
            var ot = b.options[oi];
            var _bopt = parseTrack(ot.title || "", ot.artist || ot.channel || "");
            var _blabel = (_bopt.title || cleanTitle(ot.title) || ot.title || "") + (_bopt.artist ? " - " + _bopt.artist : "");
            h += '<button class="blind-opt" data-act="ex-blind-pick" data-idx="' + oi + '">' + (oi + 1) + '. ' + esc(_blabel) + '</button>';
          }
          h += '</div>';
        } else {
          h += '<div class="blind-input-row">' +
            '<input id="blindAnsInput" type="text" placeholder="노래 제목을 입력하세요">' +
            '<button class="chip on" data-act="ex-blind-submit">제출</button></div>';
        }
        h += '<div class="chips" style="justify-content:center;margin-top:6px">' +
          '<button class="chip" data-act="ex-blind-hint-ch">첫 글자(-20)</button>' +
          '<button class="chip" data-act="ex-blind-hint-ar">가수(-20)</button>' +
          '<button class="chip" data-act="ex-blind-hint-5s">5초 더(-15)</button>' +
          '<button class="chip" data-act="ex-blind-reveal">포기</button>' +
          '<button class="chip" data-act="ex-blind-stop">그만</button></div>';
      }
      h += '</div>';
    } else {
      var bCat = S.exBlindCat || "random";
      var bCatVal = S.exBlindCatVal || "";
      var bLv = _blindLevel();
      h += '<div class="sec-t" style="margin:6px 0 4px;font-size:13.5px">문제 종류</div>' +
        '<div class="chips" style="margin:0 0 8px">' +
        '<button class="chip' + (bCat === "random" ? " on" : "") + '" data-act="ex-blind-cat" data-cat="random">랜덤</button>' +
        '<button class="chip' + (bCat === "artist" ? " on" : "") + '" data-act="ex-blind-cat" data-cat="artist">가수별</button>' +
        '<button class="chip' + (bCat === "era" ? " on" : "") + '" data-act="ex-blind-cat" data-cat="era">시대별</button>' +
        '<button class="chip' + (bCat === "genre" ? " on" : "") + '" data-act="ex-blind-cat" data-cat="genre">장르별</button>' +
      '</div>';
      if (bCat !== "random"){
        var _catVals = blindCatValues(bCat);
        h += '<div class="sec-t" style="margin:0 0 4px;font-size:13.5px">' + (bCat === "artist" ? "가수 고르기" : bCat === "era" ? "시대 고르기" : "장르 고르기") + '</div>' +
          '<div class="chips" style="margin:0 0 8px">' +
          _catVals.map(function(cv){
            return '<button class="chip' + (bCatVal === cv.value ? " on" : "") + '" data-act="ex-blind-catval" data-val="' + esc(cv.value) + '">' + esc(cv.value) + ' (' + cv.count + ')</button>';
          }).join("") +
          '</div>';
      }
      h += '<div class="sec-t" style="margin:8px 0 4px;font-size:13.5px">난이도 (맞히면 올라가고 틀리면 내려가요)</div>' +
        '<div class="chips" style="margin:0 0 8px">' +
        BLIND_LEVELS.map(function(L){
          return '<button class="chip' + (bLv === L.level ? " on" : "") + '" data-act="ex-blind-level" data-level="' + L.level + '">' + L.level + '단계(' + L.sec + '초' + (L.choices ? '·4보기' : '·직접입력') + ')</button>';
        }).join("") +
        '</div>' +
        '<div class="chips" style="margin:0 0 8px">' +
        '<button class="chip' + (bMode === "normal" ? " on" : "") + '" data-act="ex-blind-mode" data-mode="normal">보통</button>' +
        '<button class="chip' + (bMode === "daily" ? " on" : "") + '" data-act="ex-blind-mode" data-mode="daily">일일 도전(10문제)</button>' +
      '</div>' +
        /* 261223-MUSIC-013: 난이도 칩 줄에 섞여 있던 AI 검수를 한 줄 따로 떼어 정돈 */
        '<div class="chips" style="margin:0 0 8px">' +
        '<button class="chip" data-act="ex-blind-ai">' + (S.exAiBusy ? 'AI 검수 중…' : 'AI 검수') + '</button>' +
      '</div>';
        '<div class="ex-artist-in" style="margin:6px 0 8px">' +
          '<input id="blindArtistInput" type="search" enterkeyhint="search" placeholder="가수 검색으로 게임 (예: 아이유, 데이식스)" autocomplete="off" value="' + esc(S.exBlindArtistQ || "") + '">' +
          '<button type="button" data-act="ex-blind-artist-go">이 가수로 시작</button>' +
        '</div>';
      if (S.exBlindBusy) h += '<div class="empty"><span class="spin"></span> 노래 모으는 중…</div>';
      h += '<div class="blind-stats">' +
        '<span>최고 점수 <b>' + bStats.bestScore + '</b></span>' +
        '<span>최고 연속 <b>' + bStats.bestStreak + '</b></span>' +
        '<span>연속 출석 <b>' + bStats.attendDays + '일</b></span>' +
      '</div>';
      if (bStats.titles.length){
        h += '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px">' +
          bStats.titles.map(function(t){ return '<span class="blind-badge">🏅 ' + esc(t) + '</span>'; }).join("") +
        '</div>';
      }
      h += '<button class="ex-btn" data-act="ex-blind-start">' + IC.play + ' 블라인드 게임 시작</button>';
    }
    h += '</div>';

    var wcTheme = S.exWcTheme || "all";
    var wcSize = S.exWcSize || 16;
    var wc = S.exWc;
    h += '<div class="ex-card"><div class="ex-h">🏆 음악 월드컵</div>';
    if (wc && wc.active && wc.winner){
      var wt = wc.winner;
      h += '<div class="wc-win">' +
        '<div style="font-size:13px;opacity:.75;margin-bottom:4px">' + esc(wc.themeLabel) + ' · ' + wc.startSize + '강 최종 우승</div>' +
        (function(){var _th=thumbFor(wt);return _th?'<img src="'+esc(_th)+'" alt="" onerror="wcThumbErr(this)">':'';})() +
        '<div style="font-size:16px;font-weight:800;margin-top:6px">' + esc(wcDisplay(wt).title) + '</div>' +
        '<div style="font-size:13px;opacity:.75;margin:3px 0 10px">' + esc(wcDisplay(wt).artist) + '</div>' +
        '<div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap">' +
          '<button class="chip on" data-act="ex-wc-play-win">' + IC.play + ' 우승곡 듣기</button>' +
          '<button class="chip" data-act="ex-wc-share">결과 공유</button>' +
          '<button class="chip" data-act="ex-wc-stop">다시 하기</button>' +
        '</div>' +
      '</div>';
    } else if (wc && wc.active){
      var totalM = Math.floor(wc.bracket.length / 2);
      var a = wc.bracket[wc.matchIdx * 2];
      var b2 = wc.bracket[wc.matchIdx * 2 + 1];
      h += '<div class="wc-hud">' +
        '<span class="wc-stage">' + esc(_wcStageName(wc.roundSize)) + '</span>' +
        '<span>' + esc(wc.themeLabel) + ' · ' + (wc.matchIdx + 1) + '/' + totalM + ' 경기</span>' +
        '<button class="chip" style="min-height:30px;padding:2px 8px" data-act="ex-wc-stop">그만하기</button>' +
      '</div>';
      h += '<div class="wc-pair">';
      [a, b2].forEach(function(item, sIdx){
        if (!item) return;
        h += '<div class="wc-card">' +
          (function(){var _th=thumbFor(item);return _th?'<img class="wc-thumb" src="'+esc(_th)+'" alt="" onerror="wcThumbErr(this)">':'<div class="wc-thumb wc-thumb-empty">♪</div>';})() +
          '<div class="wc-title">' + esc(wcDisplay(item).title) + '</div>' +
          '<div class="wc-artist">' + esc(wcDisplay(item).artist) + '</div>' +
          '<div class="wc-actions">' +
            '<button class="wc-preview" data-act="ex-wc-preview" data-idx="' + sIdx + '">▶ 짧게 듣기</button>' +
            '<button class="wc-pick" data-act="ex-wc-pick" data-idx="' + sIdx + '">이 곡 선택</button>' +
          '</div>' +
        '</div>';
      });
      h += '</div>';
    } else {
      h += '<div class="ex-p">테마와 곡 수를 고르고 1:1 토너먼트로 내 최애곡을 뽑아 보세요.</div>' +
        '<div class="chips" style="margin-bottom:8px">' +
          '<button class="chip' + (wcSize === 16 ? ' on' : '') + '" data-act="ex-wc-size" data-size="16">16강 (16곡)</button>' +
          '<button class="chip' + (wcSize === 32 ? ' on' : '') + '" data-act="ex-wc-size" data-size="32">32강 (32곡)</button>' +
        '</div>' +
        '<div class="blind-themes">' +
          BLIND_THEMES.map(function(th){
            return '<button class="chip' + (wcTheme === th.key ? ' on' : '') + '" data-act="ex-wc-theme" data-theme="' + esc(th.key) + '">' + esc(th.label) + '</button>';
          }).join("") +
        '</div>' +
        '<div class="sec-t" style="margin:8px 0 4px;font-size:13.5px">난이도 (미리듣기 길이)</div>' +
        '<div class="chips" style="margin:0 0 8px">' +
        [1,2,3,4,5].map(function(L){
          return '<button class="chip' + (_wcLevel() === L ? " on" : "") + '" data-act="ex-wc-level" data-level="' + L + '">' + L + '단계(' + WC_LEVELS[L-1] + '초)</button>';
        }).join("") +
        '</div>' +
        /* 261223-MUSIC-013: 난이도 칩 줄에 섞여 있던 AI 검수를 한 줄 따로 떼어 정돈 */
        '<div class="chips" style="margin:0 0 8px">' +
        '<button class="chip" data-act="ex-wc-ai">' + (S.exWcAiBusy ? 'AI 검수 중…' : 'AI 검수') + '</button>' +
        '</div>';
      if (S.exWcBusy) h += '<div class="empty"><span class="spin"></span> 월드컵 대진표 준비 중…</div>';
      var wcHist = _wcLoadHist();
      if (wcHist.length){
        h += '<div class="wc-hist"><b>최근 우승 기록</b>' +
          wcHist.slice(0, 3).map(function(r){ return '<span>🏆 ' + esc(r.title) + (r.artist ? ' - ' + esc(r.artist) : '') + ' (' + esc(r.theme) + '·' + r.size + '강)</span>'; }).join("") +
        '</div>';
      }
      h += '<button class="ex-btn" style="margin-top:10px" data-act="ex-wc-start">' + IC.play + ' 음악 월드컵 시작</button>';
    }
    h += '</div>';
    return h;
  }
  var WC_HIST_KEY = "mw_worldcup_history_v1";
  var _wcTimer = null;
  function _wcClearTimer(){ if (_wcTimer){ clearTimeout(_wcTimer); _wcTimer = null; } }
  function _wcLoadHist(){
    try { var a = JSON.parse(localStorage.getItem(WC_HIST_KEY) || "[]"); return Array.isArray(a) ? a : []; } catch(e){ return []; }
  }
  function _wcSaveHist(winner, themeLabel, size){
    if (!winner) return;
    var h = _wcLoadHist();
    var d = new Date();
    var ds = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    h.unshift({ date: ds, theme: themeLabel || "전체", size: size || 16, title: cleanTitle(winner.title) || winner.title, artist: winner.artist || "" });
    try { localStorage.setItem(WC_HIST_KEY, JSON.stringify(h.slice(0, 10))); } catch(e){}
  }
  function _wcShuffle(arr){
    var a = arr.slice();
    for (var i = a.length - 1; i > 0; i--){
      var j = Math.floor(Math.random() * (i + 1));
      var tmp = a[i]; a[i] = a[j]; a[j] = tmp;
    }
    return a;
  }
  function _wcStageName(n){
    if (n <= 2) return "결승";
    return n + "강";
  }
  /* 261213: 월드컵은 유명한 곡만 — 차트 50위 안, 또는 대표곡 가수 */
  var WC_FAMOUS_KW = null;
  function _wcIsFamous(t){
    if (!t) return false;
    if (t.chart && t.rank && Number(t.rank) <= 50) return true;
    if (!WC_FAMOUS_KW){
      var _skip = { "발라드":1, "댄스":1, "dance":1, "힙합":1, "랩":1, "트로트":1, "ost":1, "비":1, "rain":1, "workout":1, "출근길":1, "운동":1, "비 오는 날":1, "all":1 };
      WC_FAMOUS_KW = [];
      var _seen = {};
      (BLIND_THEMES || []).forEach(function(th){
        (th.kw || []).forEach(function(k){
          var kk = String(k || "").toLowerCase();
          if (kk && kk.length >= 2 && !_seen[kk] && !_skip[kk]){ _seen[kk] = 1; WC_FAMOUS_KW.push(kk); }
        });
      });
    }
    var hay = (String(t.title || "") + " " + String(t.artist || "")).toLowerCase();
    for (var i = 0; i < WC_FAMOUS_KW.length; i++){
      if (hay.indexOf(WC_FAMOUS_KW[i]) >= 0) return true;
    }
    return false;
  }
  /* 261213: 월드컵 난이도 5단계 — 미리듣기 길이가 달라져요. */
  var WC_LEVELS = [20, 15, 10, 7, 5];
  function _wcLevel(){
    var lv = 3;
    try { var _raw = localStorage.getItem("mw_wc_level_v1"); lv = (typeof _raw === "string" && /^\d+$/.test(_raw.trim())) ? Number(_raw.trim()) : 3; } catch(e){} /* 261221-MD0053A 6단계 이상·16진·소수 저장값이면 미리듣기 길이가 비던 것 방지 */
    if (lv < 1 || lv > 5) lv = 3; /* 261221-MD0053A 월드컵 난이도는 1~5단계 */
    return lv;
  }
  function _wcSetLevel(lv){
    lv = Math.max(1, Math.min(5, Math.floor((typeof lv === "number" && isFinite(lv)) ? lv : ((typeof lv === "string" && /^\d+$/.test(lv.trim())) ? Number(lv.trim()) : 1)) || 1)); /* 261221-MD0053A */
    try { localStorage.setItem("mw_wc_level_v1", String(lv)); } catch(e){}
    S.exWcLevel = lv;
    return lv;
  }
  function _wcPreviewSec(){ return WC_LEVELS[_wcLevel() - 1] || WC_LEVELS[2]; } /* 261221-MD0053A 미리듣기 길이가 비지 않게 */
  function wcAiReview(){
    if (S.exWcAiBusy){ toast("AI 검수 중이에요"); return; }
    var log = [];
    try { log = JSON.parse(localStorage.getItem("mw_wc_log_v1") || "[]") || []; } catch(e){}
    if (!Array.isArray(log)) log = []; /* 261221-MD0012B 깨진 월드컵 기록 모양이어도 AI 검수가 멈추지 않아요 */
    log = log.filter(function(r){ return r && typeof r === "object" && !Array.isArray(r); }); /* 261221-MD0012B 빈 기록 칸은 빼고 세요 */
    var lv = _wcLevel();
    var recent = log.slice(-20);
    var tot = 0; recent.forEach(function(r){ var _pv = Number(r.prev); tot += isFinite(_pv) && _pv > 0 ? _pv : 0; }); /* 261221-MD0012B */
    var avg = recent.length ? (tot / recent.length).toFixed(1) : "-";
    var prompt = "너는 음악 월드컵 난이도 조절 도우미야. 지금 난이도는 " + lv + "단계(1=쉬움, 5=어려움)야. 미리듣기는 어떤 단계든 하이라이트 15초야. "
      + (recent.length ? ("최근 " + recent.length + "경기에서 한 경기당 미리듣기를 평균 " + avg + "번 눌렀어. ") : "아직 한 경기가 없어. ")
      + "이 사람에게 맞는 난이도 단계를 숫자 하나만 추천해 줘. 미리듣기를 적게 누르면 올리고, 많이 누르면 내려. 답은 '3'처럼 숫자 하나만 적어.";
    S.exWcAiBusy = true; render();
    aiPost(prompt, "fast", 200).then(function(text){
      S.exWcAiBusy = false;
      var m = String(text || "").match(/[1-5]/);
      if (!m){ toast("AI가 단계를 정하지 못했어요. 그대로 둘게요"); render(); return; }
      var nlv = _wcSetLevel(Number(m[0]));
      toast("AI 검수: 월드컵 난이도를 " + nlv + "단계로 바꿨어요");
      render();
    }).catch(function(){
      S.exWcAiBusy = false;
      toast("AI 검수를 못 받았어요. 그대로 둘게요");
      render();
    });
  }
  function _wcLaunch(pool, themeLabel, wantSize){
    var clean = _blindDedupTracks((pool || []).filter(function(t){ return _wcIsFamous(t) && thumbFor(t) && classifyYt(t) === "official"; }));
    if (clean.length < 4){
      var _ch = [];
      (S.chartItems || []).forEach(function(it){
        if (it && Number(it.rank) <= 50 && it.img) _ch.push({ id: "c" + it.rank, chart: true, rank: it.rank, date: it.date || S.chartDate, title: it.title, artist: it.artist, thumb: it.img, official: it.official, tags: it.tags });
      });
      clean = _blindDedupTracks(clean.concat(_ch));
    }
    if (clean.length < 4){ toast("유명한 곡이 부족해요. 차트 탭을 열어 차트를 불러온 뒤 다시 해 주세요"); return; }
    var target = wantSize >= 32 ? 32 : 16;
    if (clean.length < target){
      clean = _blindDedupTracks(clean.concat(exPool().filter(function(t){ return _wcIsFamous(t) && thumbFor(t) && classifyYt(t) === "official"; })));
    }
    var n = 16;
    if (target >= 32 && clean.length >= 32) n = 32;
    else if (clean.length >= 16) n = 16;
    else if (clean.length >= 8) n = 8;
    else n = 4;
    var picked = _wcShuffle(clean).slice(0, n);
    S.exWc = {
      active: true,
      themeLabel: themeLabel || "전체",
      startSize: n,
/* @@MW-SLICE-END@@ */
/* 261220-MD1910A */
