/* ===== MuseWave · 03-chart.js — 빨리가기·그때 1위·차트·AP034 순위 등락 =====
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 351-953행: // ---------- 빨리 가기: 작년/저번달/저번주 + 그때 1위 ----------  --- */
    return o;
  }
  /* 261214-18: 오늘 1위 카드·영상 버튼 모양. 라이브 파일을 직접 고치지 않고 모듈에서 한 번만 넣어요.
     글꼴은 앱에서 고른 글꼴을 그대로 쓰고, 굵기·자간·줄간격만 다듬어 앱 전체와 어긋나지 않게 해요. */
  (function mwHeroVideoStyle(){
    if (document.getElementById("mw-hero-video-style")) return;
    var st = document.createElement("style");
    st.id = "mw-hero-video-style";
    st.textContent = [
      ".hero{padding:14px;gap:14px;border-radius:18px;align-items:center;animation:mwFadeUp .28s ease both}",
      ".hero-art{width:min(28vw,112px);height:min(28vw,112px);border-radius:14px}",
      ".hero-info{display:flex;flex-direction:column;justify-content:center;min-width:0}",
      ".hero-tag{align-self:flex-start;display:inline-flex;align-items:baseline;gap:5px;background:rgba(128,128,128,.15);color:var(--ink);border-radius:999px;padding:4px 10px;margin:0 0 8px;font-size:calc(13px * var(--app-font-scale,1));font-weight:700;letter-spacing:-.01em;white-space:nowrap;max-width:100%}",
      ".hero-tag .ht-d{opacity:.62;font-weight:600;font-variant-numeric:tabular-nums}",
      ".hero-title{font-size:calc(19px * var(--app-font-scale,1));font-weight:800;letter-spacing:-.035em;line-height:1.28;word-break:keep-all;overflow-wrap:break-word;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}",
      ".hero-title .offc{font-size:11px;line-height:16px;padding:0 5px;margin-left:6px;vertical-align:2px;letter-spacing:0}",
      ".hero-sub{font-size:calc(13.5px * var(--app-font-scale,1));font-weight:500;color:var(--muted);margin-top:5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
      ".hero .tags{margin-top:7px}",
      ".hero .tag{font-size:11.5px;line-height:17px;padding:0 7px}",
      ".hero-btns{display:flex;flex-wrap:nowrap;gap:8px;margin-top:13px}",
      ".hero-btns .big-btn{flex:1 1 0;min-width:0;justify-content:center;white-space:nowrap;padding:8px 8px;min-height:40px;height:40px;line-height:1;border-radius:12px;font-size:calc(14px * var(--app-font-scale,1));font-weight:700;letter-spacing:-.02em;transition:transform .16s ease,background-color .16s ease,opacity .16s ease}",
      ".hero-btns .big-btn.hot,body.light .hero-btns .big-btn.hot{background:var(--play-bg);color:var(--play-ink);border:1px solid transparent;backdrop-filter:none;-webkit-backdrop-filter:none}",
      ".hero-btns .big-btn.ghost{background:rgba(128,128,128,.12);color:var(--ink);border:1px solid var(--line)}",
      ".hero-btns .big-btn:active,.vid-chips button:active,.vid-seg button:active{transform:scale(.97)}",
      ".vid-chips button,.vid-seg button,.tabbar button{transition:transform .16s ease,background-color .16s ease,color .16s ease}",
      ".vid-chip-lab,.vid-chips{animation:mwFadeUp .22s ease both}",
      ".tabbar button svg{transition:transform .18s ease}",
      ".tabbar button.on svg{transform:translateY(-1px)}",
      "@keyframes mwFadeUp{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}",
      "@media (max-width:380px){.hero{padding:12px;gap:12px}.hero-art{width:min(26vw,100px);height:min(26vw,100px)}.hero-title{font-size:calc(17.5px * var(--app-font-scale,1))}.hero-btns .big-btn{font-size:calc(13.5px * var(--app-font-scale,1));padding:0 4px}}",
      "/* 261214 mobile button slim: lower height, keep touch size, player main array untouched */",
      "@media (max-width:560px){.big-btn{min-height:38px!important;height:38px!important;padding:0 14px;line-height:1}.hero-btns{gap:7px;margin-top:11px}.hero-btns .big-btn{min-height:38px!important;height:38px!important;padding:0 6px}.chip{min-height:34px!important;height:34px!important;padding:0 12px;line-height:1}.chips .chip,.vid-chips .chip,.vid-chips button{min-height:34px!important;height:34px!important;padding:0 12px;line-height:1}.vid-seg{margin:2px 0 10px;border-radius:11px}.vid-seg button{min-height:38px!important;height:38px!important;padding:0 6px;font-size:14px;line-height:1}.vid-kind button,.vid-kindtabs button{min-height:34px!important;height:34px!important;padding:0 12px;line-height:1}.seg button{min-height:34px!important;height:34px!important;padding:0 11px;line-height:1}.search-box button,.date-nav button,.jump-row button{min-height:36px!important;height:36px!important;padding-top:0;padding-bottom:0;line-height:1}.ai-form button{min-height:38px!important;height:38px!important;padding:0 14px;line-height:1}.ai-chips .chip{min-height:36px!important;height:auto;padding:8px 12px}.set-prow .chip,.eq-presets button{min-height:34px!important;height:34px!important;line-height:1}.ctrls2 .cbtn.sm,.ctrls2 .cbtn.rate{min-height:38px!important;height:38px!important}.tabbar button{padding:5px 1px 4px;gap:2px;line-height:1.1}.tool,.icon-btn,.mini-btn,.txt-btn{min-height:36px!important;height:36px!important;padding-top:0!important;padding-bottom:0!important;line-height:1}.hdr .icon-btn{min-height:38px!important;height:38px!important}.tmenu button{min-height:40px!important;padding:9px 12px!important}.vid-load-more{min-height:40px!important}.voice-help .vh-btns button{padding:9px!important;min-height:40px!important}.ex-artist-in button,.lyrlab-in button{min-height:38px!important;height:38px!important;padding-top:0!important;padding-bottom:0!important}#mwConfirmBtns button{min-height:42px!important}.tabbar button{min-height:0!important;padding:4px 1px 3px!important;gap:2px!important;font-size:12px!important}.tabbar button svg{width:21px!important;height:21px!important}.ai-chips .chip{min-height:34px!important;height:34px!important;padding-top:0!important;padding-bottom:0!important}}",
      "@media (max-width:380px){.hero-btns .big-btn{font-size:calc(13px * var(--app-font-scale,1));padding:0 4px}.vid-seg button{font-size:13.5px}}",
      "@media (prefers-reduced-motion:reduce){.hero,.vid-chip-lab,.vid-chips{animation:none}.hero-btns .big-btn,.vid-chips button,.vid-seg button,.tabbar button,.tabbar button svg{transition:none}}"
    ].join("\n");
    document.head.appendChild(st);
  })();
  function goChartDate(ds){
    if (!calendarDateStr(ds)) return false;
    /* 261212-309: 멜론은 오늘 차트만 볼 수 있어요 */
    
    if (ds > todayStr()){ toast("아직 안 나온 날짜예요"); return false; }
    /* 기간보다 이전 날짜면 다른 차트로 바꾸지 않고, 지금 차트의 제일 처음 날짜로 가요 */
    var min = srcMin();
    if (ds < min){
      
      toast(srcLabel() + "는 " + fullDateLabel(min) + "부터예요. " + fullDateLabel(min) + " 차트로 볼게요");
      ds = min;
    }
    syncDateUrl(ds);
    var _sv5 = keepScrollView();
    loadChart(ds);
    restoreScrollView(_sv5);
    return true;
  }
  function fullDateLabel(ds){ return +ds.slice(0,4) + "년 " + (+ds.slice(4,6)) + "월 " + (+ds.slice(6,8)) + "일"; }
  function fmtFeat(f){
    f = String(f || "").trim(); if (!f) return "";
    return f.split(",").map(function(x){ return x.replace(/\s*&\s*/g, " & ").trim(); }).filter(function(x){ return x; }).join(", ");
  }
  /* 261220-1018: 가수명은 한글 먼저, 영어는 괄호 (DAY6 (데이식스) -> 데이식스 (DAY6)) */
  function koFirstArtist(a){
    var m = String(a || "").trim().match(/^([A-Za-z][A-Za-z0-9 .&\u0027\/-]*?)\s*\(([가-힣][^)]*)\)$/);
    return m ? m[2].trim() + " (" + m[1].trim() + ")" : a;
  }
  function fmtArtist(it){
    var a = koFirstArtist(decodeEntities(it.artist || ""));
    var f = fmtFeat(decodeEntities(it.feat || ""));
    return f ? a + " (feat. " + f + ")" : a;
  }
  function chartWeekLabel(){
    var w = S.chartWeekOf || S.chartDate;
    return shortLabel(w) + " 주";
  }
  /* 261212-309: 차트 머리말은 서버가 준 source 가 아니라 화면에서 고른 차트를 기준으로 써요.
     고른 차트와 서버 자료가 다르면(서버가 아직 src 를 못 받아요) 숨기지 않고 같이 알려요. */
  function chartHeadLabel(){
    var src = curSrc();
    var dateTxt = (S.chartDate === todayStr() ? shortLabel(S.chartDate) : yearShort(S.chartDate));
    if (src === "billboard") return "빌보드 Hot 100 · " + chartWeekLabel();
    var nm = (src === "bugs") ? "벅스" : "멜론";
    var txt = nm + " 일간 · " + dateTxt;
    if (src === "bugs" && S.chartSource && S.chartSource !== "bugs"){
      txt += " · " + (S.chartSource === "melon" ? "멜론 차트" : S.chartSource) + " 기준";
    }
    return txt;
  }

  /* ---------- 빨리 가기: 작년/저번달/저번주 + 그때 1위 ---------- */
  function shiftYear(ds, n){
    var y = +ds.slice(0,4) + n, m = +ds.slice(4,6) - 1, day = +ds.slice(6,8);
    var last = new Date(y, m + 1, 0).getDate();
    return todayStr(new Date(y, m, Math.min(day, last)));
  }
  function shiftMonth(ds, n){
    var y = +ds.slice(0,4), m = +ds.slice(4,6) - 1 + n, day = +ds.slice(6,8);
    var base = new Date(y, m, 1);
    var last = new Date(base.getFullYear(), base.getMonth() + 1, 0).getDate();
    return todayStr(new Date(base.getFullYear(), base.getMonth(), Math.min(day, last)));
  }
  function randomPastDateStr(){
    var min = new Date(2018, 11, 1).getTime();
    var max = new Date(+todayStr().slice(0,4), +todayStr().slice(4,6) - 1, +todayStr().slice(6,8)).getTime() - 365 * 86400000;
    return todayStr(new Date(min + Math.floor(Math.random() * (max - min + 1))));
  }
  function yearsAgoLabel(ds){
    var y = Math.floor((new Date(+todayStr().slice(0,4), +todayStr().slice(4,6) - 1, +todayStr().slice(6,8)).getTime() - new Date(+ds.slice(0,4), +ds.slice(4,6) - 1, +ds.slice(6,8)).getTime()) / 31557600000);
    return ds.slice(0,4) + "년 · " + (y < 1 ? "작년" : y + "년 전");
  }
  function loadPastNo1(){
    if (S.pastNo1Loading || S.pastNo1) return;
    S.pastNo1Loading = true; S.pastNo1 = {}; S.pastNo1Err = [];
    var d1 = randomPastDateStr(), d2 = randomPastDateStr();
    if (d2 === d1) d2 = randomPastDateStr();
    var jobs = [
      { key: "rand1", date: d1, label: yearsAgoLabel(d1) },
      { key: "rand2", date: d2, label: yearsAgoLabel(d2) }
    ];
    jobs.forEach(function(j){
      var cached = null;
      try { cached = JSON.parse(localStorage.getItem("mw_chart_" + j.date) || "null"); } catch(e){}
      if (Array.isArray(cached) && cached.length){ donePastNo1(j, cached); return; } // 261220-MD1854B
      var _pp=null; /* 261221-MD0026A 동기 오류여도 실패 기록 길로 가고 다음 날짜도 이어져요 */
      try{ _pp=fetch(CHART_API + "?date=" + j.date); }catch(e){ _pp=Promise.reject(e); }
      Promise.resolve(_pp).then(function(r){ return r.json().then(function(d){ if(!r.ok || !d || !d.ok || !Array.isArray(d.items) || !d.items.length) throw new Error("지난 1위 조회 실패"); return d; }); }).then(function(d){ // 261220-MD1854B /* 261221-MD0026A */
        donePastNo1(j, d.items);
      }).catch(function(){
        S.pastNo1Err = (S.pastNo1Err || []).concat([j.label + " " + shortLabel(j.date)]);
        if (S.tab === "chart") render();
      });
    });
  }
  function donePastNo1(j, items){
    var _items = Array.isArray(items) ? items.filter(function(it){ return it && typeof it === "object"; }) : []; // 261220-MD1854B
    var list = _items.map(function(it){ return { id: "c" + it.rank, chart: true, rank: it.rank, date: j.date, title: decodeEntities(it.title), artist: fmtArtist(it), thumb: it.img, img: it.img }; });
    if (!list.length) return;
    S.pastNo1[j.key] = { date: j.date, label: j.label, items: list, no1: list[0] };
    if (S.tab === "chart") render();
  }
  function pastNo1Html(){
    if (!S.pastNo1) return "";
    var cards = [];
    var _ps = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0042B 그때 1위는 글자만 보여줘요 */
    ["rand1", "rand2"].forEach(function(k){
      var p = S.pastNo1[k];
      if (!p || typeof p !== "object" || !p.no1 || typeof p.no1 !== "object") return; /* 261221-MD0042B */
      cards.push('<button class="past1-card" data-act="past-no1" data-k="' + k + '" title="누르면 그날 차트에서 이 곡 자리로 가요">' +
        '<span class="past1-tag">' + esc(_ps(p.label).split(' · ')[0]) + ' 1위 · ' + esc(shortLabel(_ps(p.date) || (typeof p.date === "number" && isFinite(p.date) ? String(p.date) : ""))) + '</span>' + /* 261221-MD0042B */
        '<span class="past1-title">' + esc(_ps(p.no1.title)) + '</span>' + /* 261221-MD0042B */
        '<span class="past1-artist">' + esc(_ps(p.no1.artist)) + '</span></button>');
    });
    var err = (S.pastNo1Err && S.pastNo1Err.length)
      ? '<div class="notice">지난 1위 일부를 못 가져왔어요 · ' + esc(S.pastNo1Err.join(", ")) + '</div>' : "";
    if (!cards.length) return err;
    return '<div class="sec-t">그때 1위</div>' + err + '<div class="past1-row">' + cards.join("") + '</div>';
  }

  /* 261212-278: 그때 1위를 누르면 아래 차트도 그 곡의 날짜로 가고, 그 곡 자리로 스크롤해요.
     좋은 기능(그 곡 바로 듣기)은 그대로 두고 차트 이동만 더해요. */
  function pastNo1GoChart(k){
    var p = S.pastNo1 && S.pastNo1[k];
    if (!p || typeof p !== "object" || !p.no1 || typeof p.no1 !== "object") return false; /* 261221-MD0042B */
    var _gs = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0042B */
    var ds = (_gs(p.date) || (typeof p.date === "number" && isFinite(p.date) ? String(p.date) : "")).replace(/[^0-9]/g, ""); /* 261221-MD0042B */
    if (!/^\d{8}$/.test(ds)) return false;
    /* 261212-278: 그때 1위는 지난 날짜라서, 멜론(오늘만)·빌보드(주간)로는 그날 일간 차트를 못 봐요.
       벅스 기록(2006-10-01~)으로 바꾼 뒤 그 기록의 범위로 날짜를 맞춰요. */
    if (curSrc() !== "bugs"){
      S.chartSrc = "bugs";
      try { localStorage.setItem("mw_chart_src", "bugs"); } catch(e){}
      toast("그날 차트는 벅스 기록으로 보여드려요");
    }
    /* 날짜가 차트 범위 밖이면 가장 가까운 날짜로 가요 */
    if (ds > todayStr()) ds = todayStr();
    if (ds < srcMin()) ds = srcMin();
    var _rk = (typeof p.no1.rank === "number" && isFinite(p.no1.rank) && p.no1.rank > 0) ? Math.round(p.no1.rank) : ((typeof p.no1.rank === "string" && /^\d+$/.test(p.no1.rank.trim())) ? Number(p.no1.rank) : 1); /* 261221-MD0042B 순위는 숫자만 써요 */
    S.pendingRank = { date: ds, title: _gs(p.no1.title), artist: _gs(p.no1.artist), rank: _rk }; /* 261221-MD0042B */
    if (S.tab !== "chart") switchTab("chart");
    if (S.chartDate === ds && !S.chartLoading && S.chartItems.length){ render(); }
    else { loadChart(ds); }
    return true;
  }
  function scrollToPendingRank(){
    var pr = S.pendingRank;
    if (!pr || S.tab !== "chart") return;
    if (S.chartLoading || !S.chartItems || !S.chartItems.length) return;
    if (String(S.chartDate) !== String(pr.date)) return;
    var v = $("view"); if (!v) return;
    var want = null, i;
    var _ss = function(v){ return typeof v === "string" ? v : ""; }; /* 261221-MD0042B 자리 찾기도 글자만 비교해요 */
    var _pt = _ss(pr.title), _pa = _ss(pr.artist); /* 261221-MD0042B */
    for (i = 0; i < S.chartItems.length; i++){
      var it = S.chartItems[i];
      if (_pt && _ss(it && it.title) === _pt){ want = it; break; } /* 261221-MD0042B */
    }
    if (!want && _pa){
      for (i = 0; i < S.chartItems.length; i++){
        var it2 = S.chartItems[i];
        if (_pt && _ss(it2 && it2.title) === _pt && _ss(it2 && it2.artist).indexOf(_pa.slice(0, 4)) >= 0){ want = it2; break; } /* 261221-MD0042B */
      }
    }
    if (!want){
      for (i = 0; i < S.chartItems.length; i++){
        if (Number(S.chartItems[i].rank) === Number(pr.rank || 1)){ want = S.chartItems[i]; break; }
      }
    }
    if (!want) want = S.chartItems[0];
    S.pendingRank = null;
    var rowEl = want ? v.querySelector('.row[data-id="c' + want.rank + '"]') : null;
    if (!rowEl) return;
    try {
      var vr = v.getBoundingClientRect(), rr = rowEl.getBoundingClientRect();
      var top = v.scrollTop + (rr.top - vr.top) - 70;
      v.scrollTop = (top < 0 ? 0 : top);
    } catch(e){}
    try {
      rowEl.style.transition = "box-shadow .25s";
      rowEl.style.boxShadow = "0 0 0 2px rgba(80,220,140,.85)";
      rowEl.style.borderRadius = "12px";
      setTimeout(function(){ try { rowEl.style.boxShadow = ""; } catch(e){} }, 2400);
    } catch(e){}
  }

  function readStoredJSON(key, fallback){
    try { var raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; }
    catch(e){ return fallback; }
  }

  var S = {
    tab: "home",
    data: { upload: [], nas: [], chart: [], youtube: [] },
    searchRes: [], searching: false, searchErr: "",
    playlist: readStoredJSON("mw_playlist_v1", []),
    liked: readStoredJSON("mw_liked_v1", []),
    mylists: readStoredJSON("mw_mylists_v1", []),
    hist: readStoredJSON("mw_hist_v1", {}),
    chartDates: readStoredJSON("mw_chartdates_v1", []),
    queue: readStoredJSON("mw_queue_v1", []),
    qidx: (function(){ try { var _q = String(localStorage.getItem("mw_qidx_v1") || "").trim(); var _n = /^\d+$/.test(_q) ? Number(_q) : -1; return Number.isSafeInteger(_n) ? _n : -1; } catch(e){ return -1; } })(), /* 261221-MD0050A 순번 저장값은 온전한 숫자 글자만 쓰고 16진·지수·뒤글자는 기본값(-1)으로 */
    cur: null, shuffle: false, repeat: "off", unlocked: false,
    chartDate: (function(){ var u = dateFromUrl(); if (u) return u; return todayStr(); })(), chartItems: [], chartLoading: false, chartSlow: false, chartTimeout: false, chartErr: "", chartStale: false, chartOld: null, chartSource: 'melon', chartSrc: srcFromStore(), chartWeekOf: "", chartNoData: false, pastNo1: null, pastNo1Loading: false,
    chartCache: {},
    /* 261212-309: 홈 1위는 차트 탭 날짜와 따로 관리해요 */
    homeDate: todayStr(), homeItems: [], homeSource: "melon", homeWeekOf: "", homeLoading: false,
    /* 261212-310: 소리 크기가 0으로 저장돼 있으면 음소거 상태로 시작해 "지금 듣기"가 소리 없이 틀렸어요.
       사용자가 직접 음소거한 기록(mw_mute_v1=1)이 있을 때만 0으로 두고, 아니면 기본 90%로 켜요. */
    vol: (function(){ try { var _vs = String(localStorage.getItem("mw_vol_v1") || "").trim(); if (!/^[+-]?(\d+(\.\d*)?|\.\d+)$/.test(_vs)) return 0.9; var v = parseFloat(_vs); if (isNaN(v)) return 0.9; /* 261221-MD0050A 소리 크기 저장값은 온전한 숫자 글자만, 16진·지수·뒤글자는 기본값(0.9) */ v = Math.max(0, Math.min(1, v)); if (v === 0 && localStorage.getItem("mw_mute_v1") !== "1") return 0.9; return v; } catch(e){ return 0.9; } })(),
    rate: (function(){ try { var _rs = String(localStorage.getItem("mw_rate") || "").trim(); return (_rs === "0.8" || _rs === "1" || _rs === "1.25") ? Number(_rs) : 1; } catch(e){ return 1; } })(), /* 261221-MD0063B 고를 수 있는 속도만 저장값으로 받아요 */
    xfade: localStorage.getItem("mw_xfade") !== "0",
    sleep: { mode: null, until: 0, timer: null },
    searchScope: "all", offlineOnly: false,
    recentQ: readStoredJSON("mw_recent_q", []),
    recentTracks: readStoredJSON("mw_recent_tracks", []),
    playCounts: readStoredJSON("mw_play_counts", {}),
    aiDj: { q: "", loading: false, say: "", tracks: [], at: 0 },
    aiDjQ: "",
    aiChatQ: "",
    aiChatBusy: false,
    aiTasteBusy: false,
    aiScroll: false,
    aiPool: [],
    aiChat: (function(){ try { var v = JSON.parse(localStorage.getItem("mw_ai_chat") || "[]"); return Array.isArray(v) ? v : []; } catch(e){ return []; } })(),
    aiTaste: (function(){ try { return JSON.parse(localStorage.getItem("mw_ai_taste") || "null"); } catch(e){ return null; } })(),
    autoSimilar: localStorage.getItem("mw_auto_similar") !== "0",
    simCache: {},
    artistHit: null, artistHitQuery: "", artistPage: null,
    artistSort: "views", artistAlbumOpen: "", artistAlbum: {}, artistAlbumLoading: "",
    artistScrollToAlbum: false, artistTrackCache: {},
    exArtistQ: "", exArtistBusy: false, exArtistErr: "",
    exRoul: { spinning: false, track: null },
    exBlind: { active: false, revealed: false, track: null },
    exRecentArtists: (function(){ try { var v = JSON.parse(localStorage.getItem("mw_ex_artists") || "[]"); return Array.isArray(v) ? v : []; } catch(e){ return []; } })(),
    /* 영상 탭: 서버 영상 목록은 처음 들어갈 때 한 번만 불러와요 */
    videoCatalog: [], videoCatalogLoaded: false, videoCatalogLoading: false, videoCatalogTryAt: 0, videoShow: 60
  };
  if (isNaN(S.qidx)) S.qidx = -1;
  /* 261212-278: 그때 1위를 누르면 차트가 그 날짜로 가서 그 곡 자리로 스크롤해요 */
  S.pendingRank = null;
  /* 261212-139: 저장된 큐에 같은 곡이 두 번 들어 있으면 한 번만 남겨요(현재 곡 위치는 그대로). */
  (function dedupeQueue(){
    if (!Array.isArray(S.queue) || S.queue.length < 2) return;
    var seen = Object.create(null), out = [], newIdx = -1;
    for (var i = 0; i < S.queue.length; i++){
      var it = S.queue[i];
      var k = (it && it.id != null) ? String(it.id) : "";
      if (k && Object.prototype.hasOwnProperty.call(seen, k)){
        if (i === S.qidx) newIdx = seen[k];
        continue;
      }
      if (k) seen[k] = out.length;
      if (i === S.qidx) newIdx = out.length;
      out.push(it);
    }
    if (out.length === S.queue.length) return;
    S.queue = out;
    S.qidx = newIdx;
    try { saveQueue(); } catch(e){}
  })();
  if ([0.8, 1, 1.25].indexOf(S.rate) < 0) S.rate = 1;
  var _dsThemeInit = document.documentElement.getAttribute("data-theme");
  var themeMode = localStorage.getItem("mw_theme") || (_dsThemeInit === "light" || _dsThemeInit === "dark" ? _dsThemeInit : "dark"); /* 261219-297 + 261219-934 공통설정 연동 */
  if (themeMode !== "light" && themeMode !== "dark") themeMode = "auto";
  function applyDesign(){
    var d = document.documentElement.getAttribute("data-ds-design") || "claude";
    try { d = localStorage.getItem("mw_design") || d; } catch(e){}
    if (["claude","light","dark","glass","minimal"].indexOf(d) < 0) d = "claude";
    /* 클로드형은 이 앱의 기본 종이빛 화면 그대로 — 밝기(자동/밝게/어둡게) 설정을 따라요.
       나머지 네 종류만 색을 고정해요(대시보드 설정과 같은 규칙). */
    if (d === "claude") document.body.removeAttribute("data-design");
    else document.body.setAttribute("data-design", d);
    return d;
  }
  function applyTheme(){
    var light = themeMode === "light" || (themeMode === "auto" && window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches);
    var design = applyDesign();
    /* 261217-135 가독성: 디자인이 색을 고정하면 밝은/어두운 표시도 그 디자인에 맞춘다.
       안 맞추면 밝은형+다크에서 검은 탭바에 검은 글자(대비 1.03), 어두운형+라이트에서
       흰 탭바에 흰 글자(대비 1.09)가 된다. */
    if (design === "light" || design === "glass" || design === "minimal") light = true;
    else if (design === "dark") light = false;
    document.body.classList.toggle("light", !!light);
    try { var _tc = document.querySelector('meta[name="theme-color"]'); if (_tc) _tc.setAttribute("content", light ? "#f7f6f3" : "#0e0e12"); } catch(e){}
    $("themeBtn").innerHTML = themeMode === "auto" ? IC.auto + "자동" : (themeMode === "light" ? IC.sun + "라이트" : IC.moon + "다크");
  }
  applyTheme();
  try {
    if (window.matchMedia) window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", function(){
      if (themeMode === "auto") applyTheme();
    });
    window.addEventListener("storage", function(ev){
      if (ev && ev.key === "hermes-display-settings") {
        if (window.DS && typeof window.DS.apply === "function") window.DS.apply();
        if (!localStorage.getItem("mw_theme")) {
          var nt = document.documentElement.getAttribute("data-theme");
          if (nt === "light" || nt === "dark") themeMode = nt;
        }
        applyTheme();
      }
    });
  } catch(e){}

  function $(id){ return document.getElementById(id); }
  function esc(s){ return String(s||"").replace(/[&<>"']/g,function(c){return({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c];}); }
  /* AP057: 공유 안전잠금 + 내 데이터 백업
     - 서버 공용 곡 지우기 버튼은 관리자 모드(설정 토글)에서만 보여요.
     - 좋아요·내 목록·재생 기록·취향·이퀄라이저 설정을 파일 하나로 내보내고 되살려요. */
  var ADMIN_KEY = "mw_admin_v1";
  function hasAdminParam(){
    try {
      var q = (new URLSearchParams(location.search)).get("admin");
      if (q === "0"){ sessionStorage.removeItem("mw_admin_gate"); return false; }
      if (q && q !== "0"){ sessionStorage.setItem("mw_admin_gate", "1"); return true; }
      return sessionStorage.getItem("mw_admin_gate") === "1";
    } catch(e){ return false; }
  }
  function adminMode(){
    try {
      var q = (new URLSearchParams(location.search)).get("admin");
      if (q === "0"){ localStorage.removeItem(ADMIN_KEY); return false; }
      return localStorage.getItem(ADMIN_KEY) === "1";
    } catch(e){ return false; }
  }
  function setAdminMode(on){
    try { if (on) localStorage.setItem(ADMIN_KEY, "1"); else localStorage.removeItem(ADMIN_KEY); } catch(e){}
  }
  /* 261218-9937: 첫 접속 5초 취향 온보딩 + 맞춤 홈 */
  var ONBOARD_KEY = "mw_onboard_v1";
  function getOnboardPrefs(){
    try {
      var v = JSON.parse(localStorage.getItem(ONBOARD_KEY) || "null");
      if (!v || typeof v !== "object" || Array.isArray(v)) return null; /* 261220-MD2366D 깨진 저장 모양이면 취향을 다시 고를 수 있어요 */
      var _sa = function(a){ return Array.isArray(a) ? a.filter(function(s){ return typeof s === "string" && s; }) : []; }; /* 261220-MD2366D 목록 아닌 취향값이어도 맞춤 믹스가 멈추지 않아요 */
      return { artists: _sa(v.artists), moods: _sa(v.moods), skipped: v.skipped === true, at: (typeof v.at === "number" && isFinite(v.at)) ? v.at : 0 }; /* 261220-MD2366D */
    } catch(e){ return null; }
  }
  function isFreshVisitor(){
    try {
      if (getOnboardPrefs()) return false;
      var liked = S.liked || [];
      var myl = S.mylists || [];
      var hist = S.hist || {};
      if (liked.length > 0 || myl.length > 0) return false;
      if (Object.keys(hist).length > 0) return false;
      return true;
    } catch(e){ return false; }
  }
  function buildCustomMixTracks(){
    var prefs = getOnboardPrefs() || { artists: [], moods: [] };
    var artists = (prefs.artists || []).map(function(s){ return String(s || "").toLowerCase(); });
    var moods = (prefs.moods || []).map(function(s){ return String(s || "").toLowerCase(); });
    var moodWords = [];
    try {
      if (typeof MOODS !== "undefined" && Array.isArray(MOODS)){
        MOODS.forEach(function(m){
          var nm = String(m.name || "").toLowerCase();
          if (moods.indexOf(nm) >= 0 || moods.indexOf(String(m.key || "").toLowerCase()) >= 0){
            moodWords = moodWords.concat(m.words || []);
          }
        });
      }
    } catch(e){}
    if (moods.indexOf("새벽 감성") >= 0) moodWords = moodWords.concat(["새벽","밤","발라드","잔잔","어쿠스틱","피아노","이별","위로"]);
    if (moods.indexOf("드라이브") >= 0) moodWords = moodWords.concat(["드라이브","신나","댄스","팝","pop","여름","밤","시원"]);
    var likedIds = {}, favArtists = {};
    (S.liked || []).forEach(function(t){
      if (t && t.id != null) likedIds[String(t.id)] = 1;
      var a = String((t && t.artist) || "").toLowerCase().trim();
      if (a && a !== "가수 미상") favArtists[a] = (favArtists[a] || 0) + 4;
    });
    (S.recentTracks || []).slice(0, 15).forEach(function(t, i){
      var a = String((t && t.artist) || "").toLowerCase().trim();
      if (a && a !== "가수 미상") favArtists[a] = (favArtists[a] || 0) + Math.max(1, 3 - i * 0.2);
    });
    var band = (typeof recoTimeBand === "function") ? recoTimeBand() : hourBand(new Date().getHours());
    var timeWords = (typeof RECO_TIME_WORDS !== "undefined" && RECO_TIME_WORDS[band]) ? RECO_TIME_WORDS[band] : [];
    var pc = S.playCounts || {};
    var pools = []
      .concat((S.homeItems && S.homeItems.length) ? S.homeItems : (S.chartItems || []))
      .concat((S.data && S.data.youtube) ? S.data.youtube : [])
      .concat((S.data && S.data.upload) ? S.data.upload : [])
      .concat(S.liked || []);
    var seen = {}, scored = [];
    pools.forEach(function(t, idx){
      if (!t || !t.id) return;
      if (typeof isNasTrack === "function" && !adminMode() && isNasTrack(t)) return;
      var k = String(t.id);
      if (seen[k]) return;
      seen[k] = 1;
      var ar = String(t.artist || "").toLowerCase().trim();
      var hay = ((t.title || "") + " " + (t.artist || "")).toLowerCase();
      var sc = 0;
      artists.forEach(function(a){ if (a && hay.indexOf(a) >= 0) sc += 5; });
      moodWords.forEach(function(w){ if (w && hay.indexOf(String(w).toLowerCase()) >= 0) sc += 2; });
      if (likedIds[k]) sc += 5;
      if (ar && favArtists[ar]) sc += Math.min(8, favArtists[ar]);
      if (pc[k]) sc += Math.min(4, Math.log2(1 + pc[k]) * 1.5);
      for (var ti = 0; ti < timeWords.length; ti++){
        if (hay.indexOf(timeWords[ti]) >= 0){ sc += 2; break; }
      }
      scored.push({ t: t, sc: sc, idx: idx });
    });
    scored.sort(function(a, b){ return (b.sc - a.sc) || (a.idx - b.idx); });
    return scored.slice(0, 20).map(function(x){ return x.t; });
  }
  function openOnboardModal(force){
    if ($("mwOnboardModal")) return;
    if (!force && !isFreshVisitor()) return;
    var moodOpts = ["신나는", "차분한", "집중", "운동", "새벽 감성", "드라이브"];
    var artistOpts = ["아이유", "뉴진스", "에스파", "데이식스", "임영웅", "방탄소년단", "잔나비", "Charlie Puth"];
    try {
      var cands = (S.homeItems && S.homeItems.length) ? S.homeItems : (S.chartItems || []);
      var extra = [];
      for (var i = 0; i < cands.length && extra.length < 4; i++){
        var ar = String((cands[i] && cands[i].artist) || "").split(/[,&·(]/)[0].trim();
        if (ar && ar.length <= 14 && artistOpts.indexOf(ar) < 0 && extra.indexOf(ar) < 0) extra.push(ar);
      }
      if (extra.length) artistOpts = extra.concat(artistOpts).slice(0, 8);
    } catch(e){}
    var curPrefs = getOnboardPrefs() || { artists: [], moods: [] };
    var selMoods = (curPrefs.moods || []).slice();
    var selArtists = (curPrefs.artists || []).slice();
    var ov = document.createElement("div");
    ov.id = "mwOnboardModal";
    ov.className = "mw-ob-ov";
    ov.setAttribute("role", "dialog");
    ov.setAttribute("aria-modal", "true");
    ov.setAttribute("aria-label", "5초 취향 고르기");
    function totalCount(){ return selMoods.length + selArtists.length; }
    function syncUi(){
      var n = totalCount();
      var cnt = $("mwObCount");
      var go = $("mwObGo");
      if (cnt) cnt.textContent = n + " / 3 선택됨";
      if (go){
        go.disabled = n < 3;
        go.textContent = n >= 3 ? "맞춤 홈 만들기 (" + n + "개)" : "3개 고르면 시작해요";
      }
    }
    ov.innerHTML = '<div class="mw-ob-box">' +
      '<div class="mw-ob-badge">5초 취향 고르기</div>' +
      '<div class="mw-ob-title">좋아하는 분위기나 아티스트<br>3가지를 골라 주세요</div>' +
      '<div class="mw-ob-desc">고르면 바로 오늘의 맞춤 믹스와 라디오를 만들어 드려요</div>' +
      '<div class="mw-ob-lbl">분위기</div>' +
      '<div class="mw-ob-chips" id="mwObMoods">' +
      moodOpts.map(function(m){ return '<button type="button" class="mw-ob-chip' + (selMoods.indexOf(m) >= 0 ? ' on' : '') + '" data-ob-type="mood" data-ob-val="' + esc(m) + '">' + esc(m) + '</button>'; }).join("") +
      '</div>' +
      '<div class="mw-ob-lbl">아티스트</div>' +
      '<div class="mw-ob-chips" id="mwObArtists">' +
      artistOpts.map(function(a){ return '<button type="button" class="mw-ob-chip' + (selArtists.indexOf(a) >= 0 ? ' on' : '') + '" data-ob-type="artist" data-ob-val="' + esc(a) + '">' + esc(a) + '</button>'; }).join("") +
      '</div>' +
      '<div class="mw-ob-foot">' +
      '<span class="mw-ob-count" id="mwObCount">0 / 3 선택됨</span>' +
      '<div class="mw-ob-acts">' +
      '<button type="button" class="mw-ob-skip" id="mwObSkip">건너뛰기</button>' +
      '<button type="button" class="mw-ob-go" id="mwObGo" disabled>3개 고르면 시작해요</button>' +
      '</div></div></div>';
    document.body.appendChild(ov);
    ov.addEventListener("click", function(e){
      var ch = e.target && e.target.closest ? e.target.closest(".mw-ob-chip") : null;
      if (ch){
        var tp = ch.getAttribute("data-ob-type");
        var val = ch.getAttribute("data-ob-val");
        var arr = (tp === "mood") ? selMoods : selArtists;
        var idx = arr.indexOf(val);
        if (idx >= 0){ arr.splice(idx, 1); ch.classList.remove("on"); }
        else { arr.push(val); ch.classList.add("on"); }
        syncUi();
        return;
      }
      if (e.target && e.target.id === "mwObSkip"){
        try { localStorage.setItem(ONBOARD_KEY, JSON.stringify({ artists: [], moods: [], skipped: true, at: Date.now() })); } catch(err){}
        ov.remove();
        return;
      }
      if (e.target && e.target.id === "mwObGo"){
        if (totalCount() < 3) return;
        try { localStorage.setItem(ONBOARD_KEY, JSON.stringify({ artists: selArtists, moods: selMoods, at: Date.now() })); } catch(err){}
        ov.remove();
        render();
        toast("맞춤 홈을 만들었어요!");
      }
    });
    syncUi();
  }
  /* 261213: 관리자 모드 켜기는 비밀번호 확인 — 서버에서 확인해요. 비밀번호는 이 파일에 없어요 */
  function askAdminPw(cb){
    var inp = $("txtAskInput");
    if (inp){ try { inp.type = "password"; inp.removeAttribute("inputmode"); inp.setAttribute("autocomplete", "current-password"); } catch(e){} }
    askText({ title: "관리자 비밀번호", placeholder: "비밀번호", hint: "관리자 모드를 켜려면 비밀번호를 적어 주세요", cb: function(v){
      try { if (inp) inp.type = "text"; } catch(e){}
      fetch("/music-app/api/admin/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pw: String(v || "") }) })
        .then(function(r){ return r.json(); })
        .then(function(d){ if (cb) cb(!!(d && d.ok)); })
        .catch(function(){ if (cb) cb(false); });
    }});
  }
  function adminLogoutServer(){
    fetch("/music-app/api/admin/logout", { method: "POST" }).catch(function(){});
  }
  function syncAdminFromServer(){
    fetch("/music-app/api/admin/status").then(function(r){ return r.json(); }).then(function(d){
      var on = !!(d && d.admin);
      if (on !== adminMode()){ setAdminMode(on); try { render(); } catch(e){} }
    }).catch(function(){});
  }
  /* 261213: 배포용 관리자 잠금 — 다운로드·서버 곡은 관리자 모드에서만 써요 */
  function isNasTrack(t){
    if (!t) return false;
    var id = String(t.id || "");
    if (!id) return false;
    var pool = (S.data && S.data.nas) ? S.data.nas : [];
    for (var i = 0; i < pool.length; i++){ if (String(pool[i].id) === id) return true; }
    return false;
  }
  function trackScope(t){
    var id = String((t && t.id) || ""); var i = id.indexOf(":");
    return i > 0 ? id.slice(0, i) : "";
  }
  function canDeleteTrack(t){
    if (!t || !adminMode()) return false;
    if (["y", "c", "u", "n", "g"].indexOf(trackScope(t)) < 0) return false;
    if (t.deletable === false) return false;
    return true;
  }
  function deleteServerTrack(id){
    var t = findTrack(id); if (!t) return;
    if (!canDeleteTrack(t)){ toast("이 곡은 지울 수 없어요"); return; }
    var nm = (t.title || t.name || "이 곡");
    mwConfirm("\"" + nm + "\"을(를) 라이브러리에서 지울까요? 휴지통으로 옮겨요.", "지우기", function(){
    fetch(API + "/delete", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: String(t.id) }) })
      .then(function(r){ return r.json(); })
      .then(function(d){
        if (d && d.error === "admin_required"){ setAdminMode(false); toast("권한이 필요해요"); try { render(); } catch(e){} return; }
        if (!d || !d.ok){ toast("지우지 못했어요: " + ((d && d.error) || "알 수 없는 이유")); return; }
        ["upload", "nas", "youtube", "chart"].forEach(function(k){
          if (S.data && S.data[k]) S.data[k] = S.data[k].filter(function(x){ return String(x.id) !== String(t.id); });
        });
        S.chartItems = (S.chartItems || []).filter(function(x){ return String(x.id) !== String(t.id); });
        render();
        toast("라이브러리에서 지웠어요 (휴지통으로 옮겼어요)");
      })
      .catch(function(e){ toast("지우지 못했어요: " + (e.message || e)); });
    });
  }
  var BACKUP_SKIP_PREFIX = ["mw_chart_", "mw_prefetch_", "mw_rankprev_", "mw_cover_kick", "mw_admin_v1"];
  var BACKUP_STAMP_KEY = "mw_lastbackup_v1";
  /* 261214: 마지막 백업이 언제였는지 보여 줘요. 기록이 없으면 "아직 없어요" */
  function lastBackupText(){
    var d = null;
    try { d = JSON.parse(localStorage.getItem(BACKUP_STAMP_KEY) || "null"); } catch(e){ d = null; }
    if (!d || !d.at) return "아직 백업한 적이 없어요";
    var dt = new Date(d.at);
    if (isNaN(dt.getTime())) return "아직 백업한 적이 없어요";
    var p = function(n){ return String(n).padStart(2, "0"); };
    var s = (dt.getMonth() + 1) + "월 " + dt.getDate() + "일 " + p(dt.getHours()) + ":" + p(dt.getMinutes());
    return "마지막 백업 " + s + " · " + ((typeof d.n === "number" && isFinite(d.n) && d.n > 0) ? Math.floor(d.n) : 0) + "개 항목"; /* 261220-MD2366D 개수 아닌 백업 기록은 0으로 보여요 */
  }
  function backupMyData(){
    var keys = {};
    try {
      for (var i = 0; i < localStorage.length; i++){
        var k = localStorage.key(i);
        if (!k || k.indexOf("mw_") !== 0) continue;
        var skip = false;
        for (var j = 0; j < BACKUP_SKIP_PREFIX.length; j++){ if (k.indexOf(BACKUP_SKIP_PREFIX[j]) === 0) skip = true; }
        if (skip) continue;
        keys[k] = localStorage.getItem(k);
      }
    } catch(e){}
    var n = Object.keys(keys).length;
    if (!n){ toast("저장할 내 데이터가 아직 없어요"); return; }
    var payload = { app: "musewave", version: 1, savedAt: new Date().toISOString(), keys: keys };
    try {
      var blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      var u = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = u; a.download = "musewave-backup-" + todayKey().replace(/-/g, "") + ".json";
      document.body.appendChild(a); a.click();
      setTimeout(function(){ try { document.body.removeChild(a); URL.revokeObjectURL(u); } catch(e){} }, 1500);
      try { localStorage.setItem(BACKUP_STAMP_KEY, JSON.stringify({ at: new Date().toISOString(), n: n })); } catch(e){}
      toast(n + "개 항목을 파일로 저장했어요");
    } catch(e){ toast("백업 파일을 만들지 못했어요"); }
  }
  function restoreMyData(file){
    var fr = new FileReader();
    fr.onload = function(){
      var d = null;
      try { d = JSON.parse(String(fr.result || "")); } catch(e){ d = null; }
      if (!d || typeof d !== "object" || Array.isArray(d) || d.app !== "musewave" || !d.keys || typeof d.keys !== "object" || Array.isArray(d.keys)){ toast("뮤즈웨이브 백업 파일이 아니에요"); return; } // 261220-MD1920A2
      var n = Object.keys(d.keys).length;
      mwConfirm("백업한 항목 " + n + "개로 이 기기의 내 데이터를 덮어쓸까요? 지금 값은 사라져요.", "덮어쓰기", function(){
      var ok = 0;
      try {
        Object.keys(d.keys).forEach(function(k){
          if (k.indexOf("mw_") !== 0 || k === ADMIN_KEY) return;
          var _bv = d.keys[k]; if (typeof _bv !== "string" && typeof _bv !== "number" && typeof _bv !== "boolean") return; // 261220-MD1920A2
          localStorage.setItem(k, String(_bv)); ok++;
        });
      } catch(e){}
      try { localStorage.setItem(BACKUP_STAMP_KEY, JSON.stringify({ at: new Date().toISOString(), n: ok })); } catch(e){}
      toast(ok + "개 항목을 복원했어요. 화면을 다시 열게요");
      setTimeout(function(){ try { location.reload(); } catch(e){} }, 800);
      });
    };
    fr.readAsText(file);
  }
  function fmt(sec){
    sec = +sec;
    if (!isFinite(sec)) sec = 0;
    sec = Math.max(0, Math.floor(sec));
    var m = Math.floor(sec / 60), r = sec % 60;
    return m + ":" + (r < 10 ? "0" : "") + r;
  }
  function setSeekFill(pct){
    var sk = $("fSeek"); if (!sk) return;
    pct = Math.max(0, Math.min(100, pct || 0));
    /* kr2 seekcolor 20261216: .full 안에서는 --ink 가 검정(#18181b)이라 다크 배경에 묻힌다.
     테마별 고정색을 쓴다. 두께는 CSS background-size(8px) 가 잡는다. */
    var _fill = document.body.classList.contains("light") ? "#1d1d1f" : "#f5f5f7";
    sk.style.background = "linear-gradient(90deg," + _fill + " " + pct + "%,rgba(128,128,128,.35) " + pct + "%) no-repeat center/100% 3px";
  }
  function fmtBytes(n){
    n = +n;
    if (!isFinite(n) || n < 0) n = 0;
    if (n < 1024) return n + "B";
    var units = ["KB", "MB", "GB", "TB"], i = 0;
    n = n / 1024;
    while (n >= 1024 && i < units.length - 1){ n = n / 1024; i++; }
    return n.toFixed(1) + units[i];
  }
  function toast(msg){
    var el = $("toast"); el.textContent = msg; el.style.display = "block";
    clearTimeout(toast._t); toast._t = setTimeout(function(){ el.style.display = "none"; }, 2400);
  }
  function toastAction(msg, btnLabel, onClick){
    var el = $("toast"); if (!el) return;
    el.textContent = "";
    var sp = document.createElement("span");
    sp.textContent = msg + " ";
    el.appendChild(sp);
    if (btnLabel && typeof onClick === "function"){
      var b = document.createElement("button");
      b.type = "button";
      b.textContent = btnLabel;
      b.style.cssText = "margin-left:6px;padding:3px 9px;border-radius:999px;border:1px solid rgba(255,255,255,0.35);background:rgba(255,255,255,0.16);color:#fff;font-size:12px;font-weight:800;cursor:pointer;vertical-align:middle;";
      b.onclick = function(e){
        if (e) e.stopPropagation();
        el.style.display = "none";
        clearTimeout(toast._t);
        try { onClick(); } catch(err){}
      };
      el.appendChild(b);
    }
    el.style.display = "block";
    clearTimeout(toast._t);
    toast._t = setTimeout(function(){ el.style.display = "none"; }, 4500);
  }
  function savePl(){ localStorage.setItem("mw_playlist_v1", JSON.stringify(S.playlist)); }
  function savePlayedToPlaylist(t){
    try {
      if (!t || t.id == null || t.chart) return;
      var id = String(t.id);
      for (var i = 0; i < S.playlist.length; i++) if (String(S.playlist[i].id) === id) return;
      S.playlist.unshift({ id: t.id, title: t.title || t.name || "", artist: t.artist || "", thumb: t.thumb || t.img || "", img: t.img || t.thumb || "", videoId: t.videoId || t.video_id || "", duration: t.duration || 0 });
      if (S.playlist.length > 500) S.playlist.length = 500;
      savePl();
    } catch(e){}
  }
  /* 내 목록 (여러 개) */
  function saveMyLists(){ try{ localStorage.setItem("mw_mylists_v1", JSON.stringify(S.mylists)); }catch(e){} }
  function myListById(id){ return (S.mylists||[]).filter(function(x){ return String(x.id)===String(id); })[0] || null; }
  /* 261212-129: 설치형 앱(PWA)에서 window.prompt가 막혀 무반응이던 문제 → 앱 내 입력창으로 교체 */
  var _myplEdit = { mode: "new", id: "" };
  function openMyplSheet(mode, id){
    _myplEdit.mode = mode || "new"; _myplEdit.id = id || "";
    var sh = $("myplNameSheet"); if (!sh){ toast("목록 창을 열 수 없어요"); return; }
    var ttl = $("myplSheetTitle"), inp = $("myplNameInput");
    if (mode === "rename"){
      var L = myListById(id);
      if (!L){ toast("목록을 찾지 못했어요"); return; }
      if (ttl) ttl.textContent = "목록 이름 바꾸기";
      if (inp) inp.value = L.name;
    } else {
      if (ttl) ttl.textContent = "새 목록 만들기";
      if (inp) inp.value = "내 목록 " + ((S.mylists||[]).length + 1);
    }
    sh.classList.add("open");
    if (inp) setTimeout(function(){ try { inp.focus(); inp.select(); } catch(e){} }, 80);
  }
  function closeMyplSheet(){ var sh = $("myplNameSheet"); if (sh) sh.classList.remove("open"); }
  /* 261212-132: 홈 화면 앱 모드에서 window.prompt가 막혀 조용히 실패하던 자리를 앱 안 입력창으로 바꿔요 */
  var _txtAsk = { cb: null };
  function askText(opts){
    opts = opts || {};
    var sh = $("txtAskSheet"); if (!sh) return false;
    _txtAsk.cb = typeof opts.cb === "function" ? opts.cb : null;
    var ttl = $("txtAskTitle"), inp = $("txtAskInput"), hint = $("txtAskHint");
    if (ttl) ttl.textContent = opts.title || "이름";
    if (hint) hint.textContent = opts.hint || "";
    if (inp){ inp.placeholder = opts.placeholder || ""; inp.value = opts.value || ""; }
    sh.classList.add("open");
    if (inp) setTimeout(function(){ try { inp.focus(); inp.select(); } catch(e){} }, 80);
    return true;
  }
  function closeAskText(){ var sh = $("txtAskSheet"); if (sh) sh.classList.remove("open"); _txtAsk.cb = null; try { var _pi = $("txtAskInput"); if (_pi) _pi.type = "text"; } catch(e){} }
  (function(){
    var sh = $("txtAskSheet"); if (!sh) return;
    sh.addEventListener("click", function(e){
      var b = e.target.closest ? e.target.closest("[data-txtask]") : null;
      if (!b) return;
      var a = b.getAttribute("data-txtask");
      if (a === "close"){ closeAskText(); return; }
      if (a === "ok"){
        var inp = $("txtAskInput");
        var v = inp ? String(inp.value || "").trim().slice(0, 30) : "";
        if (!v){ var h = $("txtAskHint"); if (h) h.textContent = "내용을 적어 주세요"; return; }
        var cb = _txtAsk.cb;
        closeAskText();
        if (cb) cb(v);
      }
    });
    var inp2 = $("txtAskInput");
    if (inp2) inp2.addEventListener("keydown", function(e){
      if (e.key === "Enter"){ e.preventDefault(); var okB = sh.querySelector('[data-txtask="ok"]'); if (okB) okB.click(); }
    });
  })();
  function confirmMyplSheet(){
    var inp = $("myplNameInput");
    var nm = inp ? String(inp.value || "").trim().slice(0,30) : "";
    if (!nm){ toast("목록 이름을 적어 주세요"); return; }
    if (_myplEdit.mode === "rename"){
      var L = myListById(_myplEdit.id);
      if (!L){ toast("목록을 찾지 못했어요"); closeMyplSheet(); return; }
      L.name = nm; saveMyLists(); render(); closeMyplSheet(); toast("이름을 바꿔어요: " + nm);
      return;
    }
    S.mylists.push({ id: "ml"+Date.now(), name: nm, tracks: [] });
    saveMyLists(); render(); closeMyplSheet(); toast("새 목록을 만들었어요: " + nm);
  }
  (function(){
    var sh = $("myplNameSheet"); if (!sh) return;
    sh.addEventListener("click", function(e){
      var b = e.target.closest ? e.target.closest("[data-sheetact]") : null;
      if (!b) return;
      if (b.getAttribute("data-sheetact") === "ok") confirmMyplSheet();
      else closeMyplSheet();
    });
    var inp = $("myplNameInput");
    if (inp) inp.addEventListener("keydown", function(e){ if (e.key === "Enter"){ e.preventDefault(); confirmMyplSheet(); } });
  })();
  function myListAddTo(t, listId){
    if(!t) return;
    var L = listId ? myListById(listId) : (S.mylists[0] || null);
    if(!L){ toast("먼저 + 새 목록으로 목록을 만들어 주세요"); return; }
    if(L.tracks.some(function(x){ return String(x.id)===String(t.id); })){ toast("이미 목록에 있어요"); return; }
    L.tracks.push(t); saveMyLists();
    var _inPl = S.playlist.some(function(x){ return String(x.id)===String(t.id); });
    toast("'" + L.name + "'에 담았어요" + (_inPl ? " (내 플리에도 있는 곡이에요)" : "")); render();
  }
  function mwCoverUrl(u, title, artist){
    var s = String(u || "").trim();
    var t = String(title || "").trim();
    var a = String(artist || "").trim();
    if (s.indexOf("/music-app/api/cover") === 0) return s;
    if (!s && !t) return "";
    if (/^data:/i.test(s)) return s;
    var qs = [];
    if (/^https?:\/\//i.test(s)) qs.push("u=" + encodeURIComponent(s));
    if (t) qs.push("title=" + encodeURIComponent(t));
    if (a) qs.push("artist=" + encodeURIComponent(a));
    if (!qs.length) return s;
    return "/music-app/api/cover?" + qs.join("&");
  }
  window.mwCoverUrl = mwCoverUrl;
  window.mwCoverErr = function(img){
    if (!img || img.dataset.fbDone) return;
    img.dataset.fbDone = "1";
    var t = img.getAttribute("data-t") || "";
    var a = img.getAttribute("data-a") || "";
    if (t && img.src.indexOf("/music-app/api/cover") === -1){
      img.src = "/music-app/api/cover?title=" + encodeURIComponent(t) + (a ? "&artist=" + encodeURIComponent(a) : "");
      return;
    }
    var p = img.parentElement;
    if (p && typeof IC !== "undefined" && IC.note) p.innerHTML = IC.note;
  };
  function myplRow2(t, L, i){
    var playing = S.cur && String(S.cur.id)===String(t.id);
    var _cUrl = mwCoverUrl(thumbSm(t), t.title || t.name, t.artist || t.channel);
    return '<div class="row'+(playing?" playing":"")+'" data-id="'+esc(t.id)+'">'+
      '<div class="thumb">'+(_cUrl?'<img loading="lazy" src="'+esc(_cUrl)+'" data-t="'+esc(t.title||t.name||"")+'" data-a="'+esc(t.artist||t.channel||"")+'" onerror="mwCoverErr(this)" alt="">':IC.note)+'</div>'+
      '<div class="meta"><div class="title">'+esc(cleanTitle(t.title||t.name)||t.title||t.name)+'</div><div class="sub">'+esc(t.artist||t.channel||"가수 미상")+'</div></div>'+
      '<div class="acts">'+
      '<button class="pbtn play" data-act="mypl-play" data-list="'+esc(L.id)+'" data-i="'+i+'" title="틀기">'+IC.play+'</button>'+
      '<button class="pbtn" data-act="mypl-up" data-list="'+esc(L.id)+'" data-i="'+i+'" title="위로">'+IC.up+'</button>'+
      '<button class="pbtn" data-act="mypl-down" data-list="'+esc(L.id)+'" data-i="'+i+'" title="아래로">'+IC.down+'</button>'+
      '<button class="pbtn del" data-act="mypl-rm" data-list="'+esc(L.id)+'" data-i="'+i+'" title="빼기">'+IC.close+'</button>'+
      '</div></div>';
  }

  /* AP078 기록·차트 */
  function todayKey(d){ d=d||new Date(); var p=function(n){return String(n).padStart(2,"0");}; return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate()); }
  function hourBand(h){ if(h<6) return "새벽"; if(h<12) return "아침"; if(h<18) return "오후"; return "저녁"; }
  /* 261217-GB16: 올해의 기록 — 이 기기 재생 기록(mw_hist_v1)을 한 해 요약 카드로 */
  function yearWrapHtml(){
    var y = new Date().getFullYear(), pre = y + "-";
    var days = 0, plays = 0, tracks = {}, bands = { "새벽": 0, "아침": 0, "오후": 0, "저녁": 0 }, mons = {};
    var hist = (S.hist || {});
    for (var k in hist){
      if (k.indexOf(pre) !== 0) continue;
      var day = hist[k]; if (!day || !day.tracks) continue;
      var dn = 0;
      /* 261221-MD0058C: 글자 참값("3")이면 dn += n 이 이어붙기가 되던 것 — Number+isFinite 로 숫자만 더한다 */
      for (var id in day.tracks){ var n = Number(day.tracks[id]); if (isFinite(n) && n > 0){ dn += n; tracks[id] = (Number(tracks[id]) || 0) + n; } }
      if (!dn) continue;
      days++; plays += dn;
      var mo = String(Number(k.slice(5, 7)));
      mons[mo] = (mons[mo] || 0) + dn;
      for (var hb in (day.hours || {})){ if (bands[hb] !== undefined){ var hn = Number(day.hours[hb]); if (isFinite(hn) && hn > 0) bands[hb] += hn; } }
    }
    var head = '<div class="ywrap" id="yearWrap"><div class="ywrap-hd"><span class="ywrap-yr">' + y + ' 올해의 기록</span><span class="ywrap-sub">이 기기에서 들은 것</span></div>';
    if (!days || !plays){
      return head + '<div class="ywrap-empty">아직 올해 들은 기록이 없어요.<br>곡을 한 번 틀면 여기에 한 해 요약이 쌓여요.</div></div>';
    }
    var byArtist = {}, top = [];
    for (var tid in tracks){
      var tr = findTrack(tid);
      var ar = tr ? (tr.artist || tr.channel || "가수 미상") : "가수 미상";
      byArtist[ar] = (byArtist[ar] || 0) + tracks[tid];
      if (tr) top.push({ t: tr, n: tracks[tid] });
    }
    top.sort(function(a, b){ return b.n - a.n; });
    var arList = Object.keys(byArtist).sort(function(a, b){ return byArtist[b] - byArtist[a]; });
    var bestBand = "오후", bestBandN = 0;
    for (var b in bands){ if (bands[b] > bestBandN){ bestBandN = bands[b]; bestBand = b; } }
    var bestMo = "", bestMoN = 0;
    for (var m in mons){ if (mons[m] > bestMoN){ bestMoN = mons[m]; bestMo = m; } }
    var h = head;
    h += '<div class="ywrap-top"><span class="ywrap-num">' + plays + '</span><span class="ywrap-unit">번 · ' + days + '일 · ' + Object.keys(tracks).length + '곡</span></div>';
    if (top.length){
      h += '<ul class="ywrap-list">';
      top.slice(0, 3).forEach(function(e, i){
        var nm = cleanTitle(e.t.title || e.t.name || "") || (e.t.name || "제목 없음");
        h += '<li><em>' + (i + 1) + '</em><span class="yw-t">' + esc(nm) + '</span><span class="yw-n">' + e.n + '번</span></li>';
      });
      h += '</ul>';
    }
    h += '<div class="ywrap-grid">';
    h += '<div class="ywrap-cell"><b>가장 많이 들은 가수</b><span>' + esc(arList[0] || "가수 미상") + ' <i>' + (byArtist[arList[0]] || 0) + '번</i></span></div>';
    h += '<div class="ywrap-cell"><b>많이 들은 시간대</b><span>' + esc(bestBand) + ' <i>'
       + (plays ? Math.round(bestBandN / plays * 100) : 0) + '%</i></span></div>';
    h += '<div class="ywrap-cell"><b>가장 많이 들은 달</b><span>' + (bestMo ? esc(bestMo) + '월 <i>' + bestMoN + '번</i>' : '기록 없음') + '</span></div>';
    h += '<div class="ywrap-cell"><b>들은 곡</b><span>' + Object.keys(tracks).length + '곡 <i>이 기기 기준</i></span></div>';
    h += '</div></div>';
    return h;
  }
  /* [음악UX-3] 월간 취향 리포트 카드 */
  function monthReportHtml(){
    var now = new Date();
    var y = now.getFullYear(), m = now.getMonth() + 1;
    var pre = y + "-" + String(m).padStart(2, "0") + "-";
    var days = 0, plays = 0, tracks = {}, bands = { "새벽": 0, "아침": 0, "오후": 0, "저녁": 0 };
    var hist = (S.hist || {});
    for (var k in hist){
      if (k.indexOf(pre) !== 0) continue;
      var day = hist[k]; if (!day || !day.tracks) continue;
      var dn = 0;
      /* 261221-MD0058C: 재생 횟수가 글자("3")면 이어붙지 않게 Number+isFinite 로 숫자만 더한다 */
      for (var id in day.tracks){ var n = Number(day.tracks[id]); if (isFinite(n) && n > 0){ dn += n; tracks[id] = (Number(tracks[id]) || 0) + n; } }
      if (!dn) continue;
      days++; plays += dn;
      /* 261221-MD0058C: 시간대 횟수도 숫자만 더한다(글자면 이어붙음) */
      for (var hb in (day.hours || {})){ if (bands[hb] !== undefined){ var hn = Number(day.hours[hb]); if (isFinite(hn) && hn > 0) bands[hb] += hn; } }
    }
    var head = '<div class="mwrap" id="monthReport"><div class="mwrap-hd"><span class="mwrap-yr">' + m + '월 취향 리포트</span><span class="mwrap-sub">이번 달 내 음악 요약</span></div>';
    if (!days || !plays){
      return head + '<div class="mwrap-empty">이번 달 들은 기록이 아직 없어요.<br>곡을 들으면 월간 취향 리포트가 자동으로 채워져요.</div></div>';
    }
    var byArtist = {}, top = [];
    for (var tid in tracks){
      var tr = findTrack(tid);
      var ar = tr ? (tr.artist || tr.channel || "가수 미상") : "가수 미상";
      byArtist[ar] = (byArtist[ar] || 0) + tracks[tid];
      if (tr) top.push({ t: tr, n: tracks[tid] });
    }
    top.sort(function(a, b){ return b.n - a.n; });
    var arList = Object.keys(byArtist).sort(function(a, b){ return byArtist[b] - byArtist[a]; });
    var bestBand = "오후", bestBandN = 0;
    for (var b in bands){ if (bands[b] > bestBandN){ bestBandN = bands[b]; bestBand = b; } }
    var topAr = arList[0] || "가수 미상";
    var topTrName = top.length ? (cleanTitle(top[0].t.title || top[0].t.name || "") || top[0].t.name || "제목 없음") : "";
    var pct = plays ? Math.round(bestBandN / plays * 100) : 0;
    var h = head;
    h += '<div class="mwrap-summary">이번 달은 <b>' + esc(bestBand) + '</b>(' + pct + '%) 시간대에 <b>' + esc(topAr) + '</b> 음악을 가장 많이 들었어요.</div>';
    h += '<div class="mwrap-stats">' +
      '<div><b>' + plays + '회</b><span>총 재생</span></div>' +
      '<div><b>' + Object.keys(tracks).length + '곡</b><span>들은 곡</span></div>' +
      '<div><b>' + days + '일</b><span>음악과 함께한 날</span></div>' +
      '</div>';
    if (topTrName){
      h += '<div class="mwrap-top-song">이번 달 최애곡: <b>' + esc(topTrName) + '</b> (' + top[0].n + '번)</div>';
    }
    h += '</div>';
    return h;
  }
  function logPlay(t){
    if(!t||!t.id) return;
    var now=new Date(), dk=todayKey(now), key=String(t.id);
    if(!S.hist[dk]) S.hist[dk]={tracks:{},hours:{}};
    S.hist[dk].tracks[key]=(S.hist[dk].tracks[key]||0)+1;
    var hb=hourBand(now.getHours()); S.hist[dk].hours[hb]=(S.hist[dk].hours[hb]||0)+1;
    try{ localStorage.setItem("mw_hist_v1", JSON.stringify(S.hist)); }catch(e){}
  }
  function histRange(days){
    var out={};
    for(var i=0;i<days;i++){ var d=new Date(); d.setDate(d.getDate()-i); var k=todayKey(d); var day=S.hist[k]; if(day&&day.tracks){ for(var id in day.tracks){ out[id]=(out[id]||0)+day.tracks[id]; } } }
    return out;
  }
  function myChart(days){ var m=histRange(days); var arr=Object.keys(m).map(function(id){return {id:id,n:m[id]};}); arr.sort(function(a,b){return b.n-a.n;}); var out=[]; arr.slice(0,20).forEach(function(e){ var t=findTrack(e.id); if(t){ var c={}; for(var k in t)c[k]=t[k]; c._plays=e.n; out.push(c);} }); return out; }
  function todayTopTrack(){ var dk=todayKey(); var day=S.hist[dk]; if(!day||!day.tracks) return null; var best=null,bn=0; for(var id in day.tracks){ if(day.tracks[id]>bn){bn=day.tracks[id]; best=id;} } return best?findTrack(best):null; }
  function yearAgoTodayTracks(){
    var d=new Date(), y=d.getFullYear()-1, m=d.getMonth(), dom=d.getDate();
    d.setFullYear(y, m, Math.min(dom, new Date(y, m+1, 0).getDate()));
    var histDay=S.hist[todayKey(d)]; if(!histDay||!histDay.tracks) return [];
    var out=[]; for(var id in histDay.tracks){ var t=findTrack(id); if(t) out.push(t); } return out;
/* @@MW-SLICE-END@@ */
/* --- 원문 3395-3509행: // ---------- 차트 ----------  --- */
      if (inp) inp.value = word;
      S.tab = "search"; doSearch(word, 0); scrollTop0();
    }
    function pickVid(word){
      var inp = document.getElementById("vidQ");
      if (inp) inp.value = word;
      vidSearchGo(null);
    }
    var qInp = document.getElementById("qInput");
    if (qInp && !qInp._suggBound){
      qInp._suggBound = true;
      qInp.addEventListener("input", function(){
        clearTimeout(_suggTimer);
        _suggTimer = setTimeout(function(){ renderSearchSugg(qInp, "qSugg", pickMain); }, 180);
      });
      qInp.addEventListener("blur", function(){ setTimeout(function(){ var box = document.getElementById("qSugg"); if (box) box.hidden = true; }, 200); });
    }
    var viewEl = document.getElementById("view");
    if (viewEl && !viewEl._suggBound){
      viewEl._suggBound = true;
      viewEl.addEventListener("input", function(e){
        if (!e.target || e.target.id !== "vidQ") return;
        var inp = e.target;
        S.videoQuery = inp.value;
        clearTimeout(_suggTimer);
        _suggTimer = setTimeout(function(){ renderSearchSugg(inp, "vidSugg", pickVid); }, 180);
      });
    }
    if (!document._suggClickBound){
      document._suggClickBound = true;
      document.addEventListener("click", function(e){
        var b = e.target && e.target.closest ? e.target.closest("[data-sugg]") : null;
        if (!b) return;
        var box = b.closest(".search-sugg");
        if (!box || !box._suggList) return;
        var it = box._suggList[+b.dataset.sugg];
        if (!it) return;
        if (box._suggPick) box._suggPick(it.text);
        box.hidden = true;
      });
    }
  })();
  function render(){
    try { document.body.setAttribute("data-tab", S.tab || "home"); } catch(e){}
    var _pillDate = (S.tab === "home") ? (S.homeDate || todayStr()) : S.chartDate;
    var tp = $("todayPill"); if (tp) tp.textContent = (_pillDate === todayStr() ? shortLabel(_pillDate) : yearShort(_pillDate));  /* 261212-281: 지난 날짜는 연도까지 */
    var v = $("view"), html = "";
    var _keepY = 0, _keepWin = 0;
    try { _keepY = v ? v.scrollTop : 0; } catch(e){}
    try { _keepWin = window.scrollY || window.pageYOffset || 0; } catch(e){}
    if (S.tab === "home"){
      /* 261212-309: 홈 1위는 홈 날짜(오늘) 기준. 차트 탭에서 날짜를 바꿔도 홈은 그대로예요. */
      var hDate = S.homeDate || todayStr();
      var hSource = S.homeSource || "melon";
      var hWeek = S.homeWeekOf || hDate;
      var hItems = (S.homeItems && S.homeItems.length) ? S.homeItems : (S.chartDate === hDate ? S.chartItems : []);
      var hLoading = !hItems.length && (S.homeLoading || S.chartLoading);
      var top1 = hItems[0];
      /* 이어듣기: 나갔다 들어와도 틀던 곡을 홈에서 바로 이어서 들어요 */
      var _res = null;
      try { _res = (typeof mwResumeRead === "function") ? mwResumeRead() : JSON.parse(localStorage.getItem("mw_resume_v1") || "null"); } catch(e){}
      if (_res && _res.track && _res.track.id && (+_res.time || 0) > 2 && !(S.cur && String(S.cur.id) === String(_res.track.id) && aud && !aud.paused)){
        var _rmin = Math.floor(_res.time / 60), _rsec = Math.floor(_res.time % 60);
        html += '<div class="resume-card"><div class="resume-info"><span class="resume-tag">이어듣기</span>' +
          '<div class="resume-title">' + esc(cleanTitle(_res.track.title) || _res.track.title || "노래") + '</div>' +
          '<div class="resume-sub">' + esc(_res.track.artist || "") + ' · ' + _rmin + ':' + (_rsec < 10 ? '0' : '') + _rsec + '부터</div></div>' +
          '<button class="big-btn hot" data-act="resume-play">이어서 듣기</button></div>';
      }
      /* 261218-9937: 첫 접속 5초 취향 온보딩 기반 오늘의 맞춤 믹스 */
      var _ob = getOnboardPrefs();
      if (_ob && ((_ob.artists && _ob.artists.length) || (_ob.moods && _ob.moods.length))){
        var _cmTracks = buildCustomMixTracks();
        var _obTags = (_ob.moods || []).concat(_ob.artists || []).slice(0, 5);
        html += '<div class="mw-cmix-card">' +
          '<div class="mw-cmix-head"><div><div class="mw-cmix-tag">오늘의 맞춤 믹스</div>' +
          '<div class="mw-cmix-sub">' + esc(_obTags.join(" · ")) + '</div></div>' +
          '<button class="mini-btn" data-act="reopen-onboard">취향 바꾸기</button></div>' +
          '<div class="hero-btns" style="margin-top:8px">' +
          '<button class="big-btn hot" data-act="play-custom-mix">' + IC.play + ' 맞춤 믹스 듣기</button>' +
          '<button class="big-btn ghost" data-act="shuffle-custom-mix">' + IC.shuffle + ' 셔플</button></div>' +
          (_cmTracks.length ? '<div class="list" style="margin-top:10px">' + _cmTracks.slice(0, 4).map(function(t){ return trackRow(t, {}); }).join("") + '</div>' : '') +
          '</div>';
      }
      /* 261217-9940: 첫 화면 맨 위에 바로 재생 가능한 곡을 먼저 (최근 들은 곡 + 추천 믹스) */
      var _quick = [];
      (S.recentTracks || []).slice(0, 6).forEach(function(t){ if (_quick.length < 2 && t && t.id && !(typeof isNonMusicTrack === "function" && isNonMusicTrack(t)) && !_quick.some(function(x){ return String(x.id) === String(t.id); })) _quick.push(t); });
      if (_quick.length < 4 && typeof buildRecoRadioPool === "function"){
        var _qEx = {};
        _quick.forEach(function(x){ _qEx[String(x.id)] = 1; });
        buildRecoRadioPool(_qEx).forEach(function(t){ if (_quick.length < 4 && t && t.id && !(typeof isNonMusicTrack === "function" && isNonMusicTrack(t))) _quick.push(t); });
      }
      if (_quick.length < 4){
        myLibrary().forEach(function(t){ if (_quick.length >= 4 || !t || !t.id || (typeof isNonMusicTrack === "function" && isNonMusicTrack(t))) return; if (_quick.some(function(x){ return String(x.id) === String(t.id); })) return; _quick.push(t); });
      }
      if (_quick.length){
        html += '<div class="sec-t"><span class="sec-ttl">바로 듣기</span><span class="sec-sub">최근 들은 곡 · 추천 믹스</span>' +
          '<span class="sec-act"><button class="mini-btn hot" data-act="quick-shuffle">' + IC.shuffle + ' 섞어 듣기</button></span></div>' +
          '<div class="list quick-list">' + _quick.slice(0, 4).map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
      }
      var heroMode = homeHeroMode();
      var _reco = (heroMode === 'reco' && top1) ? recoHeroPick(hItems) : null;
      if (hLoading && heroMode !== 'playlist'){
        html += '<div class="empty"><span class="spin"></span> ' + (hDate === todayStr() ? '오늘' : esc(dateLabel(hDate))) + ' 차트를 가져오는 중이에요…' + (S.chartSlow ? '<span style="display:block;margin-top:6px;font-size:13px;opacity:.75">조금 오래 걸리고 있어요. 금방 가져올게요.</span>' : '') + '</div>';
      } else if (heroMode === 'playlist'){
        if (S.playlist.length){
          var _pl0 = S.playlist[0];
          var _plImg = mwCoverUrl(_pl0.img || _pl0.thumb || "", _pl0.title || _pl0.name, _pl0.artist);
          var _plSub = esc(_pl0.artist || '') + ' · ' + esc(cleanTitle(_pl0.title) || _pl0.title || '');
          if (S.playlist.length > 1) _plSub += ' 외 ' + (S.playlist.length - 1) + '곡';
          html += '<div class="hero"><div class="hero-art">' + (_plImg ? '<img src="' + esc(_plImg) + '" data-t="' + esc(_pl0.title || _pl0.name || "") + '" data-a="' + esc(_pl0.artist || "") + '" onerror="mwCoverErr(this)" alt="">' : IC.note) + '</div>' +
          '<div class="hero-info"><span class="hero-tag"><span class="ht-k">내 재생목록 · </span><span class="ht-d">' + S.playlist.length + '곡</span></span>' +
          '<div class="hero-title">내 재생목록</div>' +
          '<div class="hero-sub">' + _plSub + '</div>' +
          '<div class="hero-btns"><button class="big-btn hot" data-act="play-hero-plist">' + IC.play + ' 지금 듣기</button>' +
          '<button class="big-btn ghost" data-act="shuffle-hero-plist">' + IC.shuffle + ' 셔플로 듣기</button></div></div></div>';
        } else {
          html += '<div class="hero"><div class="hero-art">' + IC.note + '</div>' +
          '<div class="hero-info"><span class="hero-tag"><span class="ht-k">내 재생목록</span></span>' +
          '<div class="hero-title">아직 담은 곡이 없어요</div>' +
          '<div class="hero-sub">차트에서 좋아하는 곡을 담아 보세요</div>' +
          '<div class="hero-btns"><button class="big-btn hot" data-act="tab-chart">차트에서 곡 담기</button></div></div></div>';
        }
      } else if (_reco){
        var _rt = _reco.track;
        var _rtImg = mwCoverUrl(_rt.img || _rt.thumb || "", _rt.title || _rt.name, _rt.artist);
        var _rtArtist = (typeof displayArtist === "function") ? displayArtist(_rt) : _rt.artist;
        var _rtGenre = ["발라드","댄스","힙합","트로트","OST","R&B","록","팝","인디","재즈","케이팝","K-POP","신나는","잔잔한","차분한","밝은","몽환적인","청량한","시원한"];
        var _rtTags = ((typeof tagsOf === "function") ? tagsOf(_rt) : []).filter(function(x){ return _rtGenre.indexOf(x) >= 0; });
        var _rtTagsHtml = _rtTags.length ? '<div class="tags">' + _rtTags.map(function(x){ return '<span class="tag">' + esc(x) + '</span>'; }).join("") + '</div>' : "";
        html += '<div class="hero"><div class="hero-art">' + (_rtImg ? '<img src="' + esc(_rtImg) + '" data-t="' + esc(_rt.title || _rt.name || "") + '" data-a="' + esc(_rt.artist || "") + '" onerror="mwCoverErr(this)" alt="">' : IC.note) + '</div>' +
        '<div class="hero-info"><span class="hero-tag"><span class="ht-k">추천 1위 · </span><span class="ht-d">' + esc(shortLabel(hDate)) + '</span></span>' +
        '<div class="hero-title" title="' + esc(cleanTitle(_rt.title) || _rt.title) + '">' + esc(cleanTitle(_rt.title) || _rt.title) + (_rt.official ? '<span class="offc">공식</span>' : "") + '</div>' +
        '<div class="hero-sub">' + esc(_rtArtist) + (_reco.fromMy ? (' · ' + (_reco.band ? _reco.band + ' 맞춤 추천' : '내 취향에서 골랐어요')) : '') + '</div>' + _rtTagsHtml +
        '<div class="hero-btns"><button class="big-btn hot" data-act="play-hero-reco">' + IC.play + ' 지금 듣기</button>' +
        '<button class="big-btn ghost" data-act="reco-next">' + IC.shuffle + ' 다른 추천 보기</button></div></div></div>';
      } else if (top1){
        var _topImg = mwCoverUrl(top1.img || top1.thumb || "", top1.title, top1.artist);
        html += '<div class="hero"><div class="hero-art">' + (_topImg ? '<img src="' + esc(_topImg) + '" data-t="' + esc(top1.title || "") + '" data-a="' + esc(top1.artist || "") + '" onerror="mwCoverErr(this)" alt="">' : IC.note) + '</div>' +
          '<div class="hero-info"><span class="hero-tag"><span class="ht-k">' + (hDate === todayStr() ? '오늘 1위 · ' : '차트 1위 · ') + '</span><span class="ht-d">' + esc(hSource === 'billboard' ? (shortLabel(hWeek) + ' 주') : (hDate === todayStr() ? shortLabel(hDate) : yearShort(hDate))) + '</span></span>' +
          '<div class="hero-title" title="' + esc(cleanTitle(top1.title) || top1.title) + '">' + esc(cleanTitle(top1.title) || top1.title) + (top1.official ? '<span class="offc">공식</span>' : "") + '</div>' +
          '<div class="hero-sub" title="' + esc(top1.artist) + '">' + esc(top1.artist) + '</div>' + tagsHtml(top1) +
          '<div class="hero-btns"><button class="big-btn hot" data-act="play-home" data-rank="1">' + IC.play + ' 지금 듣기</button>' +
          '<button class="big-btn ghost" data-act="shuffle-home">' + IC.shuffle + ' 차트 셔플</button></div></div></div>';
      } else {
        html += '<div class="notice">차트를 아직 못 가져왔어요. 차트 탭에서 다시 눌러 보세요.</div>';
      }
      if (!S._newAlbLoaded){ S._newAlbLoaded = true; setTimeout(loadNewAlbums, 300); }
      html += newAlbumCardHtml();
      /* AP034: 애플뮤직·멜론 홈처럼 앨범아트를 옆으로 넘겨 고르는 TOP 10 레일 */
      /* 261217-9940: 차트는 앨범 레일 대신 순위 목록 형태 */
      if (hItems.length > 2){
        var railItems = top30Items(hItems);
        html += '<div class="sec-t"><span class="sec-ttl">실시간 TOP 100</span><span class="sec-sub">' + esc(top30Label()) + '</span>' +
/* @@MW-SLICE-END@@ */
/* --- 원문 3510-3587행: // ---------- AP034: 멜론식 순위 등락 (어제 차트와 비교) ----------  --- */
          '<span class="sec-act"><button class="mini-btn hot" data-act="tab-chart">차트 전체</button></span></div>' +
          '<div class="rank-list">' + railItems.slice(0, 10).map(function(it, _ri){
            var playing = S.cur && String(S.cur.id) === String(it.id);
            var _rkImg = mwCoverUrl(it.img || it.thumb || "", it.title, it.artist);
            return '<div class="rk-row' + (playing ? " playing" : "") + '">' +
              '<button class="rk-main" type="button" data-act="play-top30" data-idx="' + _ri + '" title="' + esc(cleanTitle(it.title) || it.title) + ' 듣기">' +
              '<span class="rk-num' + (_ri < 3 ? " top3" : "") + '">' + (_ri + 1) + '</span>' +
              '<span class="rk-art">' + (_rkImg ? '<img draggable="false" loading="lazy" src="' + esc(_rkImg) + '" data-t="' + esc(it.title || "") + '" data-a="' + esc(it.artist || "") + '" onerror="mwCoverErr(this)" alt="">' : IC.note) + '</span>' +
              '<span class="rk-meta"><span class="rk-t">' + esc(cleanTitle(it.title) || it.title) + '</span>' +
              '<span class="rk-a">' + esc(it.artist) + '</span></span>' +
              '<span class="rk-play">' + IC.play + '</span></button>' +
              '<button class="pbtn rk-more" type="button" data-act="menu" data-id="' + esc(it.id) + '" title="더 보기" aria-label="더 보기">' + IC.dots + '</button></div>';
          }).join("") + '</div>';
      }

      var mixes = buildMixes();
      var _mixShow = mixShown();
      /* [음악UX-3] 아침·낮·밤 시간대별 맞춤 믹스 카드 3종 */
      if (typeof TIME_MIXES !== "undefined" && typeof buildTimeMixes === "function"){
        var _tMixes = buildTimeMixes();
        var _curBand = (typeof currentTimeMixBand === "function") ? currentTimeMixBand() : "day";
        html += '<div class="sec-t"><span class="sec-ttl">시간대별 맞춤 믹스</span><span class="sec-sub">아침·낮·밤 분위기에 맞춰 골랐어요</span></div>';
        html += '<div class="time-mix-grid">';
        TIME_MIXES.forEach(function(tm){
          var tList = _tMixes[tm.key] || [];
          var isNow = (tm.key === _curBand);
          html += '<button class="time-mix-card ' + tm.cls + (isNow ? ' now' : '') + '" data-act="play-time-mix" data-band="' + tm.key + '">' +
            '<span class="tm-top"><span class="tm-lbl">' + tm.label + '</span>' + (isNow ? '<span class="tm-now">지금</span>' : '') + '</span>' +
            '<span class="tm-ttl">' + tm.title + '</span>' +
            '<span class="tm-sub">' + tm.sub + '</span>' +
            '<span class="tm-go">' + (tList.length ? (IC.play + ' ' + tList.length + '곡 듣기') : '곡 준비 중') + '</span>' +
            '</button>';
        });
        html += '</div>';
      }
      html += '<div class="sec-t"><span class="sec-ttl">분위기 라디오</span><span class="sec-sub">내 취향과 오늘의 차트에서 골랐어요</span><span class="sec-act"><button class="mini-btn" data-act="mix-pick">고르기</button></span></div>';
      if (S.mixPick){
        html += '<div class="chips" style="margin-bottom:8px">' +
          mixPickChip("exciting", "신나는") + mixPickChip("calm", "차분한") + mixPickChip("focus", "집중") + mixPickChip("workout", "운동") + mixPickChip("running", "러닝 노동요") + mixPickChip("weight", "웨이트 노동요") + mixPickChip("all", adminMode() ? "전곡 믹스" : "추천 라디오") +
          '</div>';
      }
      if (S.listErr && !mixes.all.length){
        html += '<div class="mix-fail"><span>' + esc(S.listErr) + '</span>' +
          '<button class="mini-btn hot" data-act="home-list-retry">다시 시도</button></div>';
      }
      html += '<div class="mix-rail">';
      MOODS.forEach(function(m){
        if (!_mixShow[m.key]) return;
        var n = mixes[m.key].length;
        html += '<button class="mix ' + m.cls + (n ? "" : " empty") + '" data-act="play-mix" data-mix="' + m.key + '">' +
          '<span class="m-name">' + m.name + '</span>' +
          '<span class="m-count">' + (n ? (adminMode() ? n + "곡" : "분위기 맞춤 선곡") : (S.listErr ? "아직 못 가져왔어요" : (S.listLoaded ? "아직 곡이 없어요" : "불러오는 중…"))) + '</span>' +
          '<span class="m-go">' + (n ? IC.shuffle + " 셔플로 듣기" : (S.listLoaded ? "곡을 담으면 모아요" : "잠시만요")) + '</span></button>';
      });
      if (_mixShow.all){
        html += '<button class="mix m5" data-act="play-mix" data-mix="all">' +
          '<span class="m-name">' + (adminMode() ? '전곡 믹스' : '추천 라디오') + '</span><span class="m-count">' + (adminMode() ? mixes.all.length + '곡' : '내 취향 · 오늘의 차트') + '</span>' +
          '<span class="m-go">' + IC.shuffle + ' 셔플로 듣기</span></button>';
      }
      html += '</div>';
      /* 261217-9940: AI 음악 DJ는 한 줄 입력으로 접어 둔다 */
      html += '<div class="sec-t"><span class="sec-ttl">AI 음악 DJ</span><span class="sec-sub">말하면 골라서 틀어 드려요</span>' +
        '<span class="sec-act"><button class="mini-btn" data-act="tab-ai">열기</button></span></div>' +
        '<form class="ai-line" id="djFormHome"><input id="djInputHome" type="text" autocomplete="off" placeholder="예) 퇴근길 신나는 노래" value="' + esc(S.aiDjQ || "") + '">' +
        '<button type="submit" aria-label="AI 음악 DJ로 듣기">' + IC.spark + '</button></form>';
      if (S.playlist.length){
        html += sectionHead("내 플리", S.playlist.length + "곡", "playlist") + '<div class="list">' +
          S.playlist.slice(0, 4).map(function(t){ return trackRow(t, { inPl: true }); }).join("") + '</div>';
      }
      /* 내 목록 (운동할 때·출근길 등 여러 개) */
      html += '<div class="sec-t">내 목록 <span class="sec-sub">운동할 때·출근길처럼 나눠서</span></div><div class="chips"><button class="chip" data-act="mypl-new">+ 새 목록 만들기</button></div>';
      var _mylists = Array.isArray(S.mylists) ? S.mylists.filter(function(L){ return L && typeof L === "object"; }) : []; // 261220-MD1854B
      if (_mylists.length){
        _mylists.forEach(function(L){
          var _tracks = Array.isArray(L.tracks) ? L.tracks.filter(function(t){ return t && typeof t === "object"; }) : []; // 261220-MD1854B
          html += sectionHead(esc(L.name), _tracks.length + "곡") + '<div class="chips"><button class="chip" data-act="mypl-playall" data-list="'+esc(L.id)+'">전체 듣기</button><button class="chip" data-act="mypl-dellist" data-list="'+esc(L.id)+'">목록 지우기</button></div>';
          if (_tracks.length){ html += '<div class="list">' + _tracks.map(function(t,i){ return myplRow2(t,L,i); }).join("") + '</div>'; } // 261220-MD1854B
          else { html += '<div class="empty">빈 목록이에요. 곡 메뉴에서 내 목록에 담아 보세요.</div>'; }
        });
      } else {
        html += (S.playlist.length ? '<div class="empty">내 플리에 담은 곡은 위에 있어요. 나눠 담으려면 + 새 목록을 만들어 보세요.</div>' : '<div class="empty">아직 담은 곡이 없어요. 곡 메뉴에서 내 플리에 담아 보세요.</div>');
      }
      if (S.liked.length){
        html += sectionHead("좋아요", "마음에 든 곡 · " + S.liked.length + "곡", "liked") + '<div class="list">' +
          S.liked.slice(0, 4).map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
      }
      /* 261219-TREND1: 해당 구역 화면에서 제거(자료는 그대로) */
      if (!S.playlist.length && !S.data.youtube.length && !S.data.upload.length && !S.data.nas.length && !hItems.length){
        html += '<div class="empty">아직 담은 곡이 없어요.<br>검색해서 곡을 찾고 [+ 담기]를 눌러 보세요!</div>';
      }
      if (typeof mwRadioHtml === "function") html += mwRadioHtml("home");
      if (typeof mwGeminiHtml === "function") html += mwGeminiHtml("home");
    } else if (S.tab === "explore"){
      html += '<div class="chips"><button class="chip' + (S.searchScope === "all" ? " on" : "") + '" data-act="search-scope" data-scope="all">전체</button>' +
        '<button class="chip' + (S.searchScope === "mine" ? " on" : "") + '" data-act="search-scope" data-scope="mine">내 저장곡</button>' +
        '<button class="chip" data-act="lyr-find-open">가사로 찾기</button></div>';
      if (typeof nlSearchChipsHtml === "function") html += nlSearchChipsHtml();
      if (S.recentQ.length){
        html += '<div class="chips">' + S.recentQ.map(function(q){ return '<button class="chip" data-act="search-recent" data-q="' + esc(q) + '">' + esc(q) + '</button>'; }).join("") + '</div>';
      }
      html += searchBlockHtml();
      html += exploreHtml();
      /* 261223-MUSIC-013: 홈과 똑같이 겹치던 '한국 인기 라디오'·'상황별 라디오 30'은 홈에만 둔다 */
    } else if (S.tab === "search"){
      /* 261212-128: 'search' 탭 분기가 없어 화면이 비던 문제 -> 검색 결과를 그 자리에서 보여줘요 */
      html += '<div class="chips"><button class="chip' + (S.searchScope === "all" ? " on" : "") + '" data-act="search-scope" data-scope="all">전체</button>' +
        '<button class="chip' + (S.searchScope === "mine" ? " on" : "") + '" data-act="search-scope" data-scope="mine">내 저장곡</button></div>';
      if (typeof nlSearchChipsHtml === "function") html += nlSearchChipsHtml();
      if (S.recentQ.length){
        html += '<div class="chips">' + S.recentQ.map(function(q){ return '<button class="chip" data-act="search-recent" data-q="' + esc(q) + '">' + esc(q) + '</button>'; }).join("") + '</div>';
/* @@MW-SLICE-END@@ */
/* --- 원문 3623-3644행: // ---------- 차트: 날짜 고르기 ----------  --- */
        html += '<div class="err"><b>차트를 못 가져왔어요</b><br>' + esc(S.chartErr || "멜론 차트에 지금 연결이 안 돼요.") +
          '<br><br><button class="big-btn hot" data-act="chart-retry">다시 불러오기</button></div>';
        if (S.data.chart.length){
          html += '<div class="notice">대신 오늘의 차트 곡을 보여줘요.</div>' +
            sectionHead("오늘의 차트", adminMode() ? (S.data.chart.length + "곡") : "인기곡", "chartpool") + '<div class="list">' +
            S.data.chart.map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
        }
      }
    } else if (S.tab === "mymusic"){
      html += myMusicPlaylistHtml();
      html += monthReportHtml();
      html += yearWrapHtml();
      if (S.recentTracks.length){
        html += sectionHead("최근 들은 곡", "최근 " + S.recentTracks.length + "곡", "recent") + '<div class="list">' +
          S.recentTracks.map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
      }
      /* AP078 기록·차트 */
      html += '<div class="sec-t">오늘의 음악 일기 <span class="sec-sub">오늘 대표곡</span></div>';
      var tt = todayTopTrack();
      if (tt){ html += '<div class="list">' + trackRow(tt, {}) + '</div>'; }
      else { html += '<div class="empty">오늘 아직 들은 곡이 없어요.</div>'; }
      var ya = yearAgoTodayTracks();
      if (ya.length){ html += '<div class="sec-t">1년 전 오늘 들었던 곡</div><div class="chips"><button class="chip" data-act="hist-yearago">1년 전 오늘 틀기</button></div><div class="list">' + ya.map(function(t){ return trackRow(t, {}); }).join("") + '</div>'; }
      var mc7 = myChart(7), mc30 = myChart(30);
/* @@MW-SLICE-END@@ */
/* --- 원문 3645-3833행: // ---------- 차트: 불러오기·순위 등락 ----------  --- */
      if (mc7.length){ html += sectionHead("내 차트 · 이번 주", "최근 7일 많이 들은 곡") + '<div class="list">' + mc7.slice(0,10).map(function(t,i){ return trackRow(t,{rank:i+1}); }).join("") + '</div>'; }
      if (mc30.length){ html += sectionHead("내 차트 · 이번 달", "최근 30일 많이 들은 곡") + '<div class="list">' + mc30.slice(0,10).map(function(t,i){ return trackRow(t,{rank:i+1}); }).join("") + '</div>'; }
      html += '<div class="sec-t">시간대별 음악 취향 <span class="sec-sub">아침·저녁에 뭘 듣나</span></div>' + hourTasteHtml();
      html += '<div class="sec-t">차트 날짜 저장 <span class="sec-sub">생일·기념일 차트로 바로 가기</span></div><div class="chips"><button class="chip" data-act="chartdate-add">+ 오늘 날짜 저장</button></div>';
      if (S.chartDates && S.chartDates.length){ html += '<div class="list">' + S.chartDates.map(function(cd){ return '<div class="row"><div class="meta"><div class="title">'+esc(cd.label||cd.date)+'</div><div class="sub">'+esc(cd.date)+'</div></div><div class="acts"><button class="pbtn play" data-act="chartdate-go" data-date="'+esc(cd.date)+'" title="그날 차트로">'+IC.play+'</button><button class="pbtn del" data-act="chartdate-del" data-date="'+esc(cd.date)+'" title="지우기">'+IC.close+'</button></div></div>'; }).join("") + '</div>'; }
      var top5 = topPlayed(5);
      if (top5.length){
        html += sectionHead("많이 들은 곡 TOP 5", "이 기기에서 센 횟수", "top5") + '<div class="list">' +
          top5.map(function(t, i){ return trackRow(t, { rank: i + 1 }); }).join("") + '</div>';
      }
      html += '<div class="sec-t">내 라이브러리 <span class="sec-sub">' + (adminMode() ? '올린 곡 · 취향 맞춤 추천' : '내가 담은 곡 · 추천 선곡') + '</span></div>';
      var _isAdmLib = adminMode();
      var _libRecoList = _isAdmLib ? youtubeShuffled() : (typeof buildRecoRadioPool === "function" ? buildRecoRadioPool() : youtubeShuffled());
      var _libRecoSub = _isAdmLib ? "받아둔 곡" : ((typeof recoTimeBand === "function" ? recoTimeBand() + " · " : "") + "취향 맞춤 추천");
      var groups = [
        { name: _isAdmLib ? "내 라이브러리" : "추천 컬렉션", sub: _isAdmLib ? "올린 곡" : "인기 추천 곡", list: S.data.upload, id: "upload" },
        { name: "오늘의 차트", sub: "인기곡", list: S.data.chart, id: "chartpool" }
      ];
      var any = false;
      groups.forEach(function(g){
        if (S.offlineOnly && g.id !== "youtube") return;
        if (g.list.length){
          any = true;
          html += sectionHead(g.name, (adminMode() ? g.list.length + "곡 · " : "") + g.sub, g.id) + '<div class="list">' +
            g.list.map(function(t){ return trackRow(t, {}); }).join("") + '</div>';
        }
      });
      if (!any && !S.recentTracks.length) html += '<div class="empty">아직 담은 곡이 없어요.<br>검색해서 곡을 찾고 [+ 담기]를 눌러 보세요!</div>';
    } else if (S.tab === "video"){
      html += videoTabHtml();
    } else if (S.tab === "ai"){
      html += aiTabHtml();
    } else if (S.tab === "settings"){
      html += settingsPageHtml();
    }
    v.innerHTML = html;
    if (S.tab === _lastRenderTab){
      try { if (_keepY) v.scrollTop = _keepY; } catch(e){}
      try { if (_keepWin) window.scrollTo(0, _keepWin); } catch(e){}
    }
    _lastRenderTab = S.tab;
    scrollToPendingRank();
    bindRail();
    var jr = v.querySelector(".jump-row");
    if (jr){
      jr.querySelectorAll("button[data-act]").forEach(function(btn){
        btn.addEventListener("click", function(e){
          e.stopPropagation();
          jumpChart(btn.dataset.act);
        });
      });
    }
    refreshCacheBox();
    bindSettingsPage();
    var djh = $("djFormHome");
    if (djh) djh.onsubmit = function(e){ e.preventDefault(); var el = $("djInputHome"); var q = el ? el.value : ""; if (!String(q || "").trim()){ toast("듣고 싶은 분위기를 적어 주세요"); return; } runAiDj(q); switchTab("ai"); };
    var djf = $("djForm");
    if (djf) djf.onsubmit = function(e){ e.preventDefault(); var el = $("djInput"); runAiDj(el ? el.value : ""); };
    var chf = $("chatForm");
    if (chf) chf.onsubmit = function(e){ e.preventDefault(); var el = $("chatInput"); askAboutTrack(el ? el.value : ""); };
    if (S.tab === "ai" && S.aiScroll){
      S.aiScroll = false;
      var lg = $("aiChatLog");
      if (lg && lg.scrollIntoView){ try { lg.scrollIntoView({ block: "end" }); } catch(e){} }
    }
    var cd = $("chartDate");
    if (cd) cd.onchange = function(){
      var val = cd.value.replace(/-/g, "");
      if (!/^\d{8}$/.test(val)){ cd.value = isoDate(S.chartDate); return; }
      if (val === S.chartDate) return;
      if (!goChartDate(val)){ cd.value = isoDate(S.chartDate); }
    };
    var cy = $("chartYear");
    if (cy) cy.onchange = function(){
      var y = +cy.value;
      var dt = new Date(y, +S.chartDate.slice(4,6) - 1, +S.chartDate.slice(6,8));
      var ds = todayStr(dt);
      if (ds > todayStr()) ds = todayStr();
      if (ds < "19580804") ds = "19580804";
      if (!goChartDate(ds)){ cy.value = String(S.chartDate).slice(0,4); }
    };
    renderQueue();
    if (!window._mwOnboardChecked){
      window._mwOnboardChecked = true;
      if (isFreshVisitor() && !adminMode() && !hasAdminParam()){
        setTimeout(function(){ openOnboardModal(false); }, 250);
      }
    }
  }

  /* ---------- 차트 ---------- */
  var chartSeq = 0;
  /* AA069 + 261223-MUSIC-006: 같은 곡(한영 아티스트 병기·표기 차이 포함)이 차트에 두 번 나오면 앞 순위만 남겨요 */
  var _CHART_ARTIST_KO = {
    "illit": "아일릿", "newjeans": "뉴진스", "ive": "아이브", "aespa": "에스파",
    "le sserafim": "르세라핌", "lesserafim": "르세라핌", "nmixx": "엔믹스",
    "rescene": "리센느", "kiiikiii": "키키", "hearts2hearts": "하츠투하츠",
    "day6": "데이식스", "bts": "방탄소년단", "iu": "아이유", "blackpink": "블랙핑크",
    "twice": "트와이스", "stray kids": "스트레이키즈", "riize": "라이즈", "tws": "투어스",
    "boynextdoor": "보이넥스트도어", "txt": "투모로우바이투게더", "tomorrow x together": "투모로우바이투게더",
    "g-dragon": "지드래곤", "jennie": "제니", "rose": "로제", "rosé": "로제",
    "taeyeon": "태연", "akmu": "악뮤", "woodz": "우즈", "10cm": "십센치",
    "babymonster": "베이비몬스터", "exo": "엑소", "bigbang": "빅뱅", "seventeen": "세븐틴",
    "red velvet": "레드벨벳", "itzy": "있지", "mamamoo": "마마무", "bibi": "비비",
    "crush": "크러쉬", "zico": "지코", "hwasa": "화사", "stayc": "스테이씨",
    "oh my girl": "오마이걸", "plave": "플레이브", "kiss of life": "키스오브라이프",
    "allday project": "올데이프로젝트", "bestie": "베스티"
  };
  function _normChartTitle(s){
    var t = String(s || "").replace(/[\u2018\u2019\u2032`]/g, "'").replace(/[\u201c\u201d]/g, '"');
    t = t.replace(/\s*\((?:feat|ft|with|prod)\.?\s+[^)]*\)/gi, "");
    return t.replace(/\s+/g, " ").trim().toLowerCase();
  }
  function _normChartArtist(s){
    var a = String(s || "").replace(/\s*\([^)]*\)/g, "").split(/,|&|\bfeat\.?\b|\bft\.?\b/i)[0].replace(/\s+/g, " ").trim().toLowerCase();
    if (typeof VIDEO_ARTIST_KO === "object" && VIDEO_ARTIST_KO[a]) return VIDEO_ARTIST_KO[a];
    if (_CHART_ARTIST_KO[a]) return _CHART_ARTIST_KO[a];
    return a.replace(/\s+/g, "");
  }
  function dedupChartItems(items){
    var seen = {}, out = [];
    (items || []).forEach(function(it){
      if (!it || typeof it !== "object") return;
      var nt = _normChartTitle(it.title);
      var na = _normChartArtist(it.artist);
      var k = nt + "|" + na;
      if (k !== "|" && seen[k]) return;
      seen[k] = 1; out.push(it);
    });
    return out;
  }
function loadChart(dateStr, attempt, seq){
    attempt = attempt || 0;
    if (curSrc() === "melon") dateStr = todayStr();
    if (!seq) seq = ++chartSeq;
    if (dateStr > todayStr()) dateStr = todayStr();
    /* 기간보다 이전 날짜면 지금 차트의 제일 처음 날짜로 가요 (다른 차트로 안 바꿔요) */
    if (dateStr < srcMin()) dateStr = srcMin();
    var fresh = (S.chartDate !== dateStr);
    if (fresh){ S.chartItems = []; S.rankPrev = null; }
    S.chartDate = dateStr;
    /* AP044: 저장해 둔 그 날짜 차트가 있으면 기다리지 않고 먼저 그려요 (뒤에서 새 차트로 갱신) */
    var swrCached = null;
    try { swrCached = JSON.parse(localStorage.getItem("mw_chart_" + curSrc() + "_" + dateStr) || "null"); } catch(e){}
    if (Array.isArray(swrCached)) swrCached = swrCached.filter(function(it){ return it && typeof it === "object"; }); else swrCached = null; // 261220-MD1920A2
    if (fresh && swrCached && swrCached.length){
      S.chartItems = dedupChartItems(swrCached);
      S.chartLoading = false;
    } else {
      S.chartLoading = true;
    }
    S.chartErr = ""; S.chartStale = false; S.chartOld = null; S.rankPrev = null; S.chartNoData = false; S.chartWeekOf = "";
    try { localStorage.setItem("mw_chart_date", dateStr); } catch(e){}
    syncDateUrl(dateStr);
    if (S.tab === "chart" || S.tab === "home") render();
    /* 261212-131: 기다리는 시간에 상한을 둬요. 10초 넘으면 안내, 30초 넘으면 끊고 다시 불러오기 */
    var _chCtrl = null, _chSlowT = null, _chToT = null, _chDone = false;
    try { _chCtrl = new AbortController(); } catch(e){}
    var _chOpts = {};
    if (_chCtrl) _chOpts.signal = _chCtrl.signal;
    function _chStop(){ _chDone = true; if (_chSlowT){ clearTimeout(_chSlowT); _chSlowT = null; } if (_chToT){ clearTimeout(_chToT); _chToT = null; } }
    S.chartSlow = false; S.chartTimeout = false;
    _chSlowT = setTimeout(function(){
      if (_chDone || seq !== chartSeq) return;
      S.chartSlow = true;
      if (S.tab === "chart" || S.tab === "home") render();
    }, 10000);
    _chToT = setTimeout(function(){
      if (_chDone || seq !== chartSeq) return;
      try { if (_chCtrl) _chCtrl.abort(); } catch(e){}
      _chStop();
      S.chartLoading = false; S.chartSlow = false; S.chartStale = false; S.chartTimeout = true;
      S.chartErr = "차트가 30초 안에 안 와서 기다리기를 멈췄어요. 다시 불러와 볼까요?";
      render();
    }, 30000);
    var _chp=null; /* 261221-MD0026A 동기 오류여도 재시도·실패 안내 길로 가요 */
    try{ _chp=fetch((curSrc() === "billboard" ? BILLBOARD_API : CHART_API) + "?date=" + dateStr + (curSrc() === "bugs" ? "&src=bugs" : ""), _chOpts); }catch(e){ _chp=Promise.reject(e); }
    Promise.resolve(_chp).then(function(r){ /* 261221-MD0026A */
      /* 261220-MD2158B 본문 다 읽을 때까지 느림·시간제한 타이머 유지 */
      if (!r.ok) throw new Error("차트를 불러오지 못했어요 (" + r.status + ")");
      return r.json();
    }).then(function(d){
      _chStop(); /* 261220-MD2158B 본문까지 읽은 뒤에야 타이머 해제 */
      if (seq !== chartSeq) return;   /* 그 사이 다른 날짜를 골랐으면 이 응답은 버려요 */
      S.chartSlow = false; S.chartTimeout = false;
      /* AP053: 서버가 다른 날짜 차트를 돌려주면 그 날짜 이름으로 보여주지 않아요 (순위 뒤바뀜 방지) */
      if (d && d.ok && Array.isArray(d.items) && d.items.length && d.date && String(d.date) !== String(dateStr)){ // 261220-MD1920A2
        throw new Error("다른 날짜 차트가 와서 다시 받아볼게요");
      }
      if (d && d.ok === false && (d.code === "no_data" || d.error === "자료 없음")){
        S.chartLoading = false; S.chartItems = []; S.chartErr = ""; S.chartStale = false; S.chartNoData = true; S.chartWeekOf = ""; S.rankPrev = null;
        render();
        return;
      }
      S.chartLoading = false;
      if (d && d.ok && Array.isArray(d.items) && d.items.some(function(it){ return it && typeof it === "object"; })){ // 261220-MD1920A2
        S.chartItems = dedupChartItems(d.items.filter(function(it){ return it && typeof it === "object"; }).map(function(it){ // 261220-MD1920A2
          return { id: "c" + it.rank, chart: true, rank: it.rank, date: d.date, title: decodeEntities(it.title), artist: fmtArtist(it), thumb: it.img, img: it.img, official: it.official, tags: it.tags };
        }));
        S.chartDate = d.date; S.chartErr = ""; S.chartStale = !!d.stale; S.chartOld = null; try { fetch("/music-app/api/chart/freshness").then(function(r){ return r.json(); }).then(function(fr){ var s = fr && fr.sources && fr.sources[curSrc()]; if (s && s.old_warning) { S.chartOld = s; render(); } }).catch(function(){}); } catch(e){} S.chartSource = d.source || 'melon'; S.chartNoData = false; S.chartWeekOf = d.week_of || "";
        try { localStorage.setItem("mw_chart_date", d.date); } catch(e){}
        syncDateUrl(d.date);
        attachRankPrev(d.date);
        try { localStorage.setItem("mw_chart_" + curSrc() + "_" + d.date, JSON.stringify(S.chartItems)); } catch(e){}
        prefetchTop1(); prefetchTop5();
        try { if (curSrc() !== "billboard") fetch(API + "/warmup-chart?date=" + d.date).catch(function(){}); } catch(e){} /* 261221-MD0033C 미리받기 동기 오류는 차트 실패가 아니에요 261221-MD0033C */
        refreshWarm();
      } else {
        throw new Error((d && d.error) || "차트 내용이 비었어요");
      }
      render();
      tryDeepLink();
    }).catch(function(err){
      if (_chDone) return;
      _chStop();
      if (seq !== chartSeq) return;
      if (attempt < 2){ setTimeout(function(){ loadChart(dateStr, attempt + 1, seq); }, 1000); return; }
      S.chartLoading = false; S.chartStale = false;
      var cached = null;
      try { cached = JSON.parse(localStorage.getItem("mw_chart_" + curSrc() + "_" + dateStr) || "null"); } catch(e){}
      /* AP053: 과거 날짜인데 저장본이 오늘 차트와 똑같으면 잘못 저장된 것이라 쓰지 않아요 */
      if (Array.isArray(cached)) cached = cached.filter(function(it){ return it && typeof it === "object"; }); else cached = null; // 261220-MD1920A2
      if (cached && cached.length && dateStr !== todayStr()){
        var todayCached = null;
        try { todayCached = JSON.parse(localStorage.getItem("mw_chart_" + curSrc() + "_" + todayStr()) || "null"); } catch(e){}
        if (Array.isArray(todayCached)) todayCached = todayCached.filter(function(it){ return it && typeof it === "object"; }); else todayCached = null; // 261220-MD1920A2
        if (todayCached && todayCached.length === cached.length){
          var same = true;
          for (var _i = 0; _i < cached.length; _i++){
            if (String(cached[_i].title) !== String(todayCached[_i].title) || String(cached[_i].artist) !== String(todayCached[_i].artist)){ same = false; break; }
          }
          if (same) cached = null;
        }
      }
      if (cached && cached.length){
        S.chartItems = cached.map(function(it){ it.title = decodeEntities(it.title); it.artist = decodeEntities(it.artist); if (!it.date) it.date = dateStr; return it; }); S.chartDate = dateStr; S.chartStale = true; S.chartSource = curSrc(); S.chartNoData = false; try { localStorage.setItem("mw_chart_date", dateStr); } catch(e){}
        syncDateUrl(dateStr);
        S.chartErr = "지금은 새 차트를 못 가져와서 저장해 둔 차트를 보여줘요.";
/* @@MW-SLICE-END@@ */
/* 261220-MD1920A2 */
