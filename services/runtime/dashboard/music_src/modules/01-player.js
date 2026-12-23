/* ===== MuseWave · 01-player.js — 큐·재생·이어듣기·취침타이머·미니플레이어 =====
   music.html 인라인 script를 기능 구역 주석으로 자른 조각입니다. 조각은 원문 그대로이고,
   build.py 가 원래 순서로 이어 붙이면 원문과 바이트 단위로 같아집니다(기능 손실 0).
   곡 상태(S·aud·큐)는 00-core 한 곳에만 있습니다. 이 파일에서 상태를 새로 만들지 마세요.
   고칠 때는 이 파일만 고치고 build.py 를 다시 돌리면 됩니다. */
/* --- 원문 4092-4150행: // ---------- 큐 ----------  --- */
    h += '<div class="a-btns"><button class="mini-btn hot" data-act="artist-play-all">' + IC.play + ' 전체 듣기</button>' +
      '<button class="mini-btn" data-act="artist-shuffle">' + IC.shuffle + ' 셔플</button>' +
      '<button class="mini-btn" data-act="artist-sort">정렬: ' + artistSortLabel() + '</button></div>';
    var songs = artistSongsSorted();
    /* 261219-ARTAB1: 가수 탭 대표곡·무대영상·앨범·타임라인 */
    if (S._artistTabFor !== (p.name || "")){ S._artistTabFor = p.name || ""; S.artistTab = "songs"; }
    ensureArtistStages();
    var atab = S.artistTab || "songs";
    var stageGroups = artistStageGroups(p, songs);
    var stageTotal = stageGroups.reduce(function(n,g){ return n + g.stages.length; }, 0);
    var tabs = [["songs","대표곡 " + songs.length],["stages","무대영상 " + stageTotal],["albums","앨범 " + (Array.isArray(p.albums) ? p.albums.filter(function(al){ return al && typeof al === "object"; }).length : 0) /* 261221-MD0043B 앨범은 목록일 때만 세요 */],["timeline","타임라인"]];
    h += '<div role="tablist" aria-label="가수 탭" style="display:flex;gap:6px;flex-wrap:wrap;margin:10px 0 4px">' +
      tabs.map(function(t){ return '<button role="tab" aria-selected="' + (atab===t[0]) + '" class="chip' + (atab===t[0] ? " on" : "") + '" data-act="artist-tab" data-tab="' + t[0] + '" style="flex:1 1 auto;min-width:0;white-space:nowrap">' + t[1] + '</button>'; }).join("") + '</div>';
    if (atab === "timeline"){
      var tl = artistTimelineHtml(p, songs);
      h += tl || '<div class="a-sec"><div class="empty">연도 정보가 아직 없어 타임라인을 못 만들었어요.</div></div>';
    } else if (atab === "stages"){
      h += artistStagesTabHtml(p, stageGroups);
    } else if (atab === "songs"){
      h += '<div class="a-sec">' + sectionHead("대표곡", songs.length + "곡 · " + artistSortLabel(), "") +
        (songs.length ? '<div class="list">' + songs.map(function(sg, i){ return artistSongRow(sg) + artistSongStagesHtml(stageGroups[i]); }).join("") + '</div>' : '<div class="empty">대표곡을 못 가져왔어요.</div>') + '</div>';
    }
    var albs = Array.isArray(p.albums) ? p.albums.filter(function(al){ return al && typeof al === "object"; }) : []; /* 261221-MD0043B */
    if (atab === "albums"){
    h += '<div class="a-sec">' + sectionHead("앨범", albs.length ? albs.length + "장 · 1집부터" : "", "");
    if (!albs.length){
      h += '<div class="empty">앨범 정보가 없어요.<div style="margin-top:10px"><button class="mini-btn hot" data-act="artist-album-search">앨범 검색으로 찾기 ›</button></div></div>';
    } else {
      var _as = function(v){ return typeof v === "string" ? v : ((typeof v === "number" && isFinite(v)) ? String(v) : ""); }; /* 261221-MD0043B 앨범 표시는 글자·숫자만 보여줘요 */
      h += '<div class="album-grid">' + albs.map(function(al){
        var _athumb = (typeof al.thumb === "string") ? al.thumb : ""; /* 261221-MD0043B */
        var _ayear = (typeof al.year === "string" && al.year) ? al.year : ((typeof al.year === "number" && isFinite(al.year) && al.year > 0) ? String(al.year) : ""); /* 261221-MD0043B */
        return '<button class="album-card" data-act="artist-album" data-id="' + esc(_as(al.id)) + '">' + /* 261221-MD0043B */
          (_athumb ? '<img loading="lazy" src="' + esc(_athumb) + '" alt="">' : '<div style="aspect-ratio:1;background:var(--line);border-radius:10px"></div>') +
          '<span class="al-t">' + esc(_as(al.title)) + '</span>' + /* 261221-MD0043B */
          '<span class="al-y">' + esc(_as(al.type) || "앨범") + (_ayear ? " · " + esc(_ayear) : "") + '</span></button>'; /* 261221-MD0043B */
      }).join("") + '</div>';
      if (S.artistAlbumOpen){
        var ab = S.artistAlbum[S.artistAlbumOpen];
        h += '<div id="artistAlbumBox" style="margin-top:12px">';
        if (S.artistAlbumLoading === S.artistAlbumOpen){
          h += '<div style="margin-bottom:8px"><button class="mini-btn" data-act="artist-album-back">‹ 뒤로</button></div><div class="empty"><span class="spin"></span> 앨범 곡 가져오는 중…</div>';
        } else if (ab && typeof ab === "object"){ /* 261221-MD0043B */
          h += '<div style="display:flex;align-items:center;gap:10px;margin:2px 0 10px"><button class="mini-btn" data-act="artist-album-back">‹ 뒤로</button>' + ((typeof ab.thumb === "string" && ab.thumb) ? '<img src="' + esc(ab.thumb) + /* 261221-MD0043B */ '" alt="" style="width:64px;height:64px;border-radius:10px;object-fit:cover;flex:0 0 64px">' : '') + '<span style="min-width:0;flex:1"><b style="display:block;font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + esc(ab.title) + '</b><span style="font-size:13px;color:var(--muted)">' + esc(ab.type || "앨범") + (ab.year ? " · " + esc(ab.year) : "") + ' · ' + (ab.tracks || []).length + '곡' + ((ab.trackCount && ab.trackCount > (ab.tracks || []).length) ? ' · 전체 ' + ab.trackCount + '곡' : '') + '</span></span></div>' +
            '<div style="display:flex;gap:8px;margin:6px 0 10px"><button class="mini-btn hot" data-act="artist-album-play" data-id="' + esc((typeof ab.id === "string" || (typeof ab.id === "number" && isFinite(ab.id))) ? ab.id : "") + '">전체 듣기</button>' + /* 261221-MD0043B */
            '<button class="mini-btn" data-act="artist-album-add" data-id="' + esc((typeof ab.id === "string" || (typeof ab.id === "number" && isFinite(ab.id))) ? ab.id : "") + '">전체 담기</button></div>' + /* 261221-MD0043B */
            '<div class="list">' + (Array.isArray(ab.tracks) ? ab.tracks : []) /* 261221-MD0043B 곡은 목록일 때만 그려요 */.map(function(tr, i){ return artistAlbumTrackRow(ab, tr, i); }).join("") + '</div>';
        }
        h += '</div>';
      }
    }
    h += '</div>';
    }
    return h;
  }
  function artistAlbumTrackRow(ab, tr, i){
    var _trs = function(v){ return typeof v === "string" ? v : ((typeof v === "number" && isFinite(v)) ? String(v) : ""); }; /* 261221-MD0043B 앨범곡은 글자·숫자만 보여줘요 */
    tr = (tr && typeof tr === "object") ? tr : {}; ab = (ab && typeof ab === "object") ? ab : {}; /* 261221-MD0043B */
    var artists = (Array.isArray(tr.artists) ? tr.artists.map(_trs).filter(Boolean).join(", ") : _trs(tr.artists)) || _trs(S.artistPage && S.artistPage.name) || ""; /* 261221-MD0043B */
    return '<div class="a-track"><span class="a-no">' + (i + 1) + '</span>' +
      '<span class="a-tt"><b>' + esc(_trs(tr.title)) + '</b><span>' + esc(artists) + (_trs(tr.duration) ? " · " + esc(_trs(tr.duration)) : "") + '</span></span>' + /* 261221-MD0043B */
      '<button class="pbtn play" data-act="artist-track-play" data-al="' + esc(_trs(ab.id)) + '" data-ti="' + esc(_trs(tr.title)) + '" title="듣기">' + IC.play + '</button>' + /* 261221-MD0043B */
      '<button class="pbtn" data-act="artist-track-add" data-al="' + esc(_trs(ab.id)) + '" data-ti="' + esc(_trs(tr.title)) + '" title="플리에 담기">+</button></div>'; /* 261221-MD0043B */
  }
  function resolveArtistTrack(title, artistName, cb, _n){
    var key = (artistName || "") + "|" + (title || "");
    if (S.artistTrackCache[key]){ cb(S.artistTrackCache[key]); return; }
    var _t = (typeof _n === "number") ? _n : 0;
    var q = title + " " + artistName;
    var _ratp=null; /* 261221-MD0028A 동기 오류여도 다시 시도·실패 알림 길로 가요 */
    try{ _ratp=fetch(API + "/yt-search?q=" + encodeURIComponent(q)); }catch(e){ _ratp=Promise.reject(e); }
    Promise.resolve(_ratp).then(function(r){ /* 261221-MD0028A */
      if (!r.ok) throw new Error("검색 응답 " + r.status);
      return r.json();
    }).then(function(d){
      var f = pickBestYt(d.results || [], artistName, title);
      if (!f){
        if (_t < 5){ setTimeout(function(){ resolveArtistTrack(title, artistName, cb, _t + 1); }, 1000); return; }
        cb(null); return;
      }
      var vid = (f.videoId || f.video_id || f.id);
      var t = { id: "yt:" + vid, videoId: vid,
        title: cleanTitle(title) || title, artist: artistName,
        duration: f.duration, thumb: f.thumbnail || f.thumb || "", isYt: true };
/* @@MW-SLICE-END@@ */
/* --- 원문 5002-5275행: // ---------- 재생: 곡 틀기·스트림 ----------  --- */
      var score = 0;
      if (r.cached) score += 50;
      var ch = String(r.channel || "");
      var off = ["smtown","hybe labels","jyp entertainment","jyp","official yg","yg entertainment","starship","stone music","1thek","illit","aespa","newjeans","ador","belift lab","pledis","source music","brave entertainment","brave girls"];
      if (off.some(function(o){ return ch.toLowerCase().indexOf(o) >= 0; })) score += 40;
      var ti = String(r.title || "");
      var til = ti.toLowerCase().replace(/[^a-z0-9가-힣]+/g, " ").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
      if (wt){
        if (til.indexOf(wt) >= 0 || wt.indexOf(til) >= 0) score += 50;
        else score -= 30;
      }
      if (wantArtist && ch === wantArtist) score += 30;
      if (/official\s*(audio|mv|video)/i.test(ti)) score += 20;
      if (/\[MV\]/i.test(ti)) score += 15;
      if (/lyrics|가사/i.test(ti)) score -= 8;
      if (bad.test(ti)) score -= 25;
      if (notStudio.test(ti)) score -= 25;
      var d = +r.duration || 0;
      if (d > 600) score -= 20;
      if (d <= 0) score -= 5;
      if (score > bestScore){ bestScore = score; best = r; }
    });
    return best || pool[0] || null;
  }
  function showStatus(msg, kind){
    var el = $("pStatus"); if (el){ el.className = "pstatus"; el.textContent = ""; }
    var pop = document.getElementById("mwWaitPop");
    if (!msg){ if (pop) pop.style.display = "none"; return; }
    if (!pop){
      pop = document.createElement("div"); pop.id = "mwWaitPop";
      pop.setAttribute("role", "status"); pop.setAttribute("aria-live", "polite");
      pop.style.cssText = "position:fixed;left:50%;transform:translateX(-50%);bottom:calc(var(--tab-h,64px) + env(safe-area-inset-bottom,0px) + 96px);z-index:9999;max-width:min(92vw,420px);display:flex;align-items:center;gap:10px;padding:12px 14px;border-radius:16px;background:rgba(20,20,24,.92);color:#fff;font-size:14px;font-weight:600;line-height:1.45;box-shadow:0 10px 30px rgba(0,0,0,.28)";
      pop.innerHTML = '<span class="spin" aria-hidden="true"></span><span id="mwWaitTxt" style="flex:1"></span><button type="button" id="mwWaitClose" aria-label="안내 닫기" style="border:0;background:rgba(255,255,255,.16);color:#fff;border-radius:999px;padding:4px 10px;font-size:12px;font-weight:700;cursor:pointer">닫기</button>';
      document.body.appendChild(pop);
      pop.querySelector("#mwWaitClose").onclick = function(){ pop.style.display = "none"; };
    }
    pop.querySelector("#mwWaitTxt").textContent = msg;
    pop.style.display = "flex";
    clearTimeout(showStatus._t);
    showStatus._t = setTimeout(function(){ pop.style.display = "none"; }, 3500); /* 안내가 화면을 계속 가리지 않게 종류 상관없이 몇 초 뒤 자동으로 사라져요 */
  }
  /* 오늘 1위 곡을 미리 받아둬요 (처음 누를 때 바로 나오게) */
  function prefetchTop1(){
    try {
      if (localStorage.getItem("mw_prefetch_on") === "0") return;
      if (S.chartDate !== todayStr()) return;
      if (localStorage.getItem("mw_prefetch_" + S.chartDate)) return;
      var top = S.chartItems && S.chartItems[0];
      if (!top) return;
      localStorage.setItem("mw_prefetch_" + S.chartDate, "1");
      resolveChart(top, function(resolved){
        if (resolved && resolved.videoId) fetch(API + "/yt-save?id=" + encodeURIComponent(resolved.videoId)).catch(function(){});
      });
    } catch(e){}
  }

  /* 가수 이름에 남은 &nbsp; 같은 글자 깨짐 풀기 */
  function decodeEntities(s){
    s = String(s || "");
    if (s.indexOf("&") < 0) return s;
    var t = document.createElement("textarea");
    t.innerHTML = s;
    return (t.value || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
  }
  /* 뒤에서 받는 상황 보여주기 (차트 탭에서만, 10초마다) */
  function refreshWarm(){
    if (document.hidden) return; /* 261223-MUSIC-015 숨김 중 UI 타이머 절전 */
    if (S.tab !== "chart") return;
    var el = $("warmLine"); if (!el) return;
    var _rwp = null; /* 261221-MD0033B 동기 오류여도 차트 불러오기로 번지지 않아요 */
    try { _rwp = fetch(API + "/warmup-status?date=" + S.chartDate); } catch(e){ _rwp = Promise.reject(e); }
    Promise.resolve(_rwp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0033B */
      if (!d || !d.ok) return;
      if (d.resolved){ S.warmupMap = S.warmupMap || {}; var _dk = S.chartDate; Object.keys(d.resolved).forEach(function(rk){ S.warmupMap[_dk + ":" + rk] = d.resolved[rk]; }); }
      var el2 = $("warmLine"); if (!el2) return;
      var txt = "";
      var _wn = function(v){ return (typeof v === "number" && isFinite(v) && v >= 0) ? Math.round(v) : 0; }; /* 261221-MD0040C 곡수는 숫자만 세어요 */
      var _wd = _wn(d.done), _wt = _wn(d.total), _wf = _wn(d.failed), _wq = _wn(d.queued); /* 261221-MD0040C */
      if (d.running || _wq > 0) txt = "뒤에서 받는 중이에요 " + _wd + "/" + _wt + "곡" + (_wf ? " · 실패 " + _wf + "곡" : "");
      else if (_wt > 0) txt = "미리 받아두기 끝났어요 " + _wd + "/" + _wt + "곡" + (_wf ? " · 실패 " + _wf + "곡" : ""); /* 261221-MD0040C */
      el2.textContent = txt;
    }).catch(function(){});
  }
  setInterval(function(){ try { refreshWarm(); } catch(e){} }, 10000);

  /* ---------- 재생 ---------- */
  function resolveChart(item, cb, _retry){
    var key = (item.date || S.chartDate) + ":" + item.rank;
    if (S.chartCache[key]){ cb(S.chartCache[key]); return; }
    var wm = null; /* 미리 만든 연결이 다른 곡을 집어 사용 중단 */
    if (wm){
      var t0 = { id: "yt:" + wm, videoId: wm,
        title: cleanTitle(item.title) || item.title, artist: item.artist, official: item.official, tags: item.tags,
        thumb: item.thumb || item.img || "", isYt: true };
      S.chartCache[key] = t0;
      cb(t0);
      return;
    }
    var _n = (typeof _retry === "number") ? _retry : (_retry ? 1 : 0);
    var q = cleanTitle(item.title) + " " + item.artist;
    /* 261212-133: 검색 요청이 끝없이 매달리지 않게 12초 상한을 둬요 */
    var _rcCtrl = null; try { _rcCtrl = new AbortController(); } catch(e){}
    var _rcTo = setTimeout(function(){ try { if (_rcCtrl) _rcCtrl.abort(); } catch(e){} }, 12000);
    var _rcOpts = {}; if (_rcCtrl) _rcOpts.signal = _rcCtrl.signal;
    var _rcp=null; /* 261221-MD0028A 동기 오류여도 타이머 해제·다시 시도 길로 가요 */
    try{ _rcp=fetch(API + "/yt-search?q=" + encodeURIComponent(q), _rcOpts); }catch(e){ _rcp=Promise.reject(e); }
    Promise.resolve(_rcp).then(function(r){ /* 261221-MD0028A */
      /* 261220-MD2158A 본문 다 읽을 때까지 타이머 유지 */
      if (!r.ok) throw new Error("검색 응답 " + r.status);
      return r.json();
    }).then(function(d){
      clearTimeout(_rcTo);
      var f = pickBestYt(d.results || [], item.artist, item.title);
      if (!f){
        if (_n < 2){ setTimeout(function(){ resolveChart(item, cb, _n + 1); }, 600); return; }
        cb(null); return;
      }
      var vid = (f.videoId || f.video_id || f.id);
      var t = { id: "yt:" + vid, videoId: vid,
        title: cleanTitle(item.title) || item.title, artist: item.artist, official: item.official, tags: item.tags,
        ytTitle: cleanTitle(f.title), duration: f.duration,
        thumb: item.thumb || item.img || f.thumbnail || f.thumb || "", isYt: true };
      S.chartCache[key] = t;
      cb(t);
    }).catch(function(){
      clearTimeout(_rcTo); /* 261220-MD2158A 실패 때도 타이머 해제 */
      if (_n < 2){ setTimeout(function(){ resolveChart(item, cb, _n + 1); }, 600); return; }
      cb(null);
    });
  }

  function playTrack(t, queueList){
    if (!t) return;
    /* 261213: 서버 곡은 관리자 모드에서만 틀어요 */
    if (!adminMode() && isNasTrack(t)){ toast("이 곡은 지금 들을 수 없어요"); return; }
    if (S.exBlind && S.exBlind.active && S.exBlind.track && String(S.exBlind.track.id) !== String(t.id)){
      S.exBlind = { active: false, revealed: false, track: null };
    }
    S._playGen = (S._playGen || 0) + 1;
    var _gen = S._playGen;
    /* 곡이 바뀌면 전에 듣던 소리부터 멈춰요 (새 곡을 받는 동안 옛 곡이 계속 나오지 않게) */
    if (!S.cur || String(S.cur.id) !== String(t.id)){
      try { if (typeof audEl !== "undefined" && audEl && !audEl.paused) audEl.pause(); } catch(e){}
      try { var _ab = document.getElementById("audB"); if (_ab && !_ab.paused) _ab.pause(); } catch(e){}
    }
    /* 화면·소리 엇갈림 고치기: 곡이 바뀌는 순간 옛날 가사를 지워요. 가사 판이 열려 있으면 새 곡 가사로 이어서 갈아 끼워요. */
    lyrFollowTrack();
    t._streamTries = 0; t._netRetryDone = false; t._directStarted = false; t._directFailed = false;
    unlock();
    if (t.chart && !queueList && S.chartItems && S.chartItems.length){
      queueList = S.chartItems.map(function(it){ return { id: "c" + it.rank, chart: true, rank: it.rank, date: it.date || S.chartDate, title: it.title, artist: it.artist, thumb: it.img, official: it.official, tags: it.tags }; });
    }
    if (queueList && queueList.length) S.queue = queueList.slice();
    else if (!S.queue.length) S.queue = S.playlist.length ? S.playlist.slice() : myLibrary();
    var idx = -1;
    for (var i = 0; i < S.queue.length; i++){ if (String(S.queue[i].id) === String(t.id)){ idx = i; break; } }
    if (idx < 0){ S.queue.push(t); idx = S.queue.length - 1; }
    S.qidx = idx; saveQueue();
    if (t.chart){
      /* 261212-308: 누르면 화면부터 바로 그 곡으로 바꾸고, 어떤 곡의 소리를 찾는 중인지 보여줘요 */
      var _chName = cleanTitle(t.title || t.name) || t.title || t.name || "";
      S.cur = t; S._resolving = true; S._resolveAt = Date.now();
      showStatus(_chName ? ("‘" + _chName + "’ 소리를 찾는 중이에요…") : "찾는 중이에요…", "load");
      try { syncUI(); } catch(e){}
      var _chSlowT = setTimeout(function(){ if (_gen === S._playGen) showStatus("소리를 찾는 데 시간이 걸리고 있어요. 조금만 더요", "load"); }, 7000);
      var _chCapT = setTimeout(function(){ if (_gen === S._playGen){ S._resolving = false; showStatus("시간이 너무 걸려요 · 다시 눌러 주세요", "err"); } }, 45000);
      var _chClear = function(){ clearTimeout(_chSlowT); clearTimeout(_chCapT); S._resolving = false; };
      resolveChart(t, function(resolved){
        if (!resolved){
          if (_gen !== S._playGen) return;
          _chClear();
          tryAltTrack(t, "chart-resolve");
          return;
        }
        if (_gen !== S._playGen) return;
        _chClear();
        var ri = -1;
        for (var i = 0; i < S.queue.length; i++){ if (String(S.queue[i].id) === String(t.id)){ ri = i; break; } }
        if (ri < 0) return;
        S.queue[ri] = resolved;
        saveQueue();
        if (S.qidx === ri) playTrack(resolved);
      });
      return;
    }
    if (t.isYt || String(t.id).indexOf("yt:") === 0){
      var vid = (t.videoId || t.video_id || t.id) || String(t.id).replace(/^yt:/, "");
      S.cur = t; showStatus("곡을 준비하고 있어요", "load"); syncUI();
      fetch(API + "/yt-save?id=" + encodeURIComponent(vid)).then(function(r){ return r.json(); }).then(function(res){
        if (_gen !== S._playGen || S.cur !== t) return;
        var realId = res.id || ("yt_" + vid);
        if (res.direct && !t._directStarted){ t._directStarted = true; playDirectUrl(t, res.direct, _gen); }
        var lastPct = -1, stall = 0;
        var poll = function(tries){
          fetch(API + "/yt-status?id=" + encodeURIComponent(realId)).then(function(r){ return r.json(); }).then(function(st){
            if (_gen !== S._playGen || S.cur !== t) return;
            if (st.state === "done" && st.track){
              t.id = st.track.id; t.isYt = false; t._failed = false;
              if (t._directStarted && !t._directFailed){ showStatus(""); return; }
              showStatus("");
              startStream(t);
            } else if (st.state === "error"){
              if (t._directStarted && !t._directFailed) return;
              tryAltTrack(t, "yt-status-error");
            } else if (tries < 240){
              var p = st.pct || 0;
              if (p > lastPct){ lastPct = p; stall = 0; } else { stall++; }
              if (stall >= 60){
                if (t._directStarted && !t._directFailed) return;
                t._failed = true;
                showStatus("시간이 너무 걸려요. 다시 눌러 주세요.", "err");
                return;
              }
              if (st.direct && !t._directStarted && !t._directFailed){ t._directStarted = true; playDirectUrl(t, st.direct, _gen); }
              if (!t._directStarted || t._directFailed) showStatus("곡을 준비하고 있어요" + (p > 0 ? " (" + p + "%)" : ""), "load");
              setTimeout(function(){ poll(tries + 1); }, 500);
            } else {
              if (t._directStarted && !t._directFailed) return;
              t._failed = true;
              showStatus("시간이 너무 걸려요. 다시 눌러 주세요.", "err");
            }
          }).catch(function(){
            if (_gen !== S._playGen || S.cur !== t) return;
            if (tries < 240) setTimeout(function(){ poll(tries + 1); }, 500);
            else { if (t._directStarted && !t._directFailed) return; t._failed = true; showStatus("시간이 너무 걸려요. 다시 눌러 주세요.", "err"); }
          });
        };
        if (res.track){ t.id = res.track.id; t.isYt = false; t._failed = false; showStatus(""); startStream(t); }
        else poll(0);
      }).catch(function(){ if (_gen !== S._playGen || S.cur !== t) return; tryAltTrack(t, "yt-save-err"); });
      return;
    }
    startStream(t);
  }

  /* 직접 틀기: 받는 게 끝나기 전에 유튜브 주소로 바로 틀어요. 안 되면 받는 걸 기다려요. */
  function playDirectUrl(t, url, gen){
    if (!t || !url) return;
    /* 이퀄라이저가 켜져 있으면 유튜브 직접 주소는 소리가 안 나요 (다른 사이트 주소라서 그래프를 못 타요).
       받는 게 끝날 때까지 기다렸다가 같은 곳 주소로 틀어요. */
    if (eqState().on){ t._directFailed = true; return; }
    if (S.videoMode && curVideoId(t)){ videoLoadTrack(t, 0); return; }
    S.cur = t; t._failed = false;
    lyrFollowTrack();
    saveResume(true, (typeof resumeSeekTo === "number" && resumeSeekTo > 0) ? resumeSeekTo : 0);
    saveRecentTrack(t); bumpCount(t); savePlayedToPlaylist(t);
    showStatus("");
    abortFade();
    try { otherAud().pause(); } catch(e){}
    aud.playbackRate = S.rate; aud.volume = S.vol;
    aud.src = url; S._audTrackId = t.id;
    var _onErr = function(){
      try { aud.removeEventListener("error", _onErr); } catch(e){}
      if (gen !== S._playGen || S.cur !== t) return;
      t._directStarted = false; t._directFailed = true;
      showStatus("곡을 준비하고 있어요", "load");
      fetch(API + "/yt-status?id=" + encodeURIComponent((t.videoId || t.video_id || "").toString())).then(function(r){ return r.json(); }).then(function(st){
        if (gen !== S._playGen || S.cur !== t) return;
        if (st.state === "done" && st.track){ t.id = st.track.id; t.isYt = false; t._failed = false; showStatus(""); startStream(t); }
      }).catch(function(){});
    };
    try { aud.addEventListener("error", _onErr); } catch(e){}
    aud.play().then(function(){ showStatus(""); setMediaMeta(t); syncUI(); }).catch(function(err){
      if (err && err.name === "AbortError") return;
      if (err && err.name === "NotAllowedError"){ showStatus("재생 버튼을 한 번 더 눌러 주세요", "load"); syncUI(); return; }
      if (gen !== S._playGen || S.cur !== t) return;
      t._directStarted = false; t._directFailed = true;
      showStatus("곡을 준비하고 있어요", "load");
    });
    render();
  }

  function setMediaMeta(t){
    if (!("mediaSession" in navigator)) return;
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: t.title || t.name || "제목 없음",
        artist: t.artist || "가수 미상",
        album: "MuseWave",
        artwork: thumbFor(t) ? [{ src: thumbFor(t), sizes: "512x512", type: "image/jpeg" }] : []
      });
      navigator.mediaSession.playbackState = "playing";
    } catch(e){}
    try { mwSyncMediaSession(); } catch(e){}
  }
  /* 261218-9941: 잠금 화면·미디어 카드(MediaSession)의 재생 상태와 진행 막대를 지금 소리와 맞춰요. */
  function mwSyncMediaSession(){
    if (!("mediaSession" in navigator)) return;
    try {
      var _vp = S.videoMode ? !ytIsPlaying() : aud.paused;
      navigator.mediaSession.playbackState = _vp ? "paused" : "playing";
      if (navigator.mediaSession.setPositionState && S.cur){
        var _du = dispDur() || 0, _po = curTime() || 0;
        if (_du > 0 && isFinite(_du)){
          navigator.mediaSession.setPositionState({ duration: _du, playbackRate: S.rate || 1, position: Math.max(0, Math.min(_du, _po)) });
        }
      }
    } catch(e){}
  }
  var _msPosAt = 0;
  [audEl, audB].forEach(function(el){
    el.addEventListener("timeupdate", function(){
      if (this !== aud) return;
      var _t = Date.now(); if (_t - _msPosAt < 1000) return; _msPosAt = _t;
      mwSyncMediaSession();
    });
  });
  /* 261223-MUSIC-015: 백그라운드 무중단 — 화면꺼짐 잠금 유지·멈춤 감지 자동 재연결·숨김 중 UI 타이머 절전 */
  var _mwWakeLock = null;
  function mwWakeAcquire(){
    try {
      if (!navigator.wakeLock || !navigator.wakeLock.request || _mwWakeLock) return;
      navigator.wakeLock.request("screen").then(function(l){ _mwWakeLock = l; try { l.addEventListener("release", function(){ _mwWakeLock = null; }); } catch(e){} }).catch(function(){});
    } catch(e){}
  }
  function mwWakeRelease(){ try { if (_mwWakeLock && _mwWakeLock.release) _mwWakeLock.release(); } catch(e){} _mwWakeLock = null; }
  var _mwStallTimer = null;
  function mwStallWatch(on){
    try {
      if (!on){ if (_mwStallTimer){ clearTimeout(_mwStallTimer); _mwStallTimer = null; } return; }
      if (_mwStallTimer) return;
      _mwStallTimer = setTimeout(function(){
        _mwStallTimer = null;
        var t = S.cur; if (!t || aud.paused) return;
        t._stallTries = (t._stallTries || 0) + 1;
        if (t._stallTries > 3){ try { handlePlayFail(t, "stalled-3"); } catch(e){} return; }
        showStatus("연결이 흔들려요 · 이어서 다시 받을게요", "load");
        try {
          var _pos = aud.currentTime || 0;
          try { aud.load(); } catch(e){}
          try { aud.currentTime = _pos; } catch(e){}
          var _p = aud.play(); if (_p && _p.catch) _p.catch(function(){});
        } catch(e){ try { handlePlayFail(t, "stalled"); } catch(e2){} }
      }, 4000);
    } catch(e){}
  }
  [audEl, audB].forEach(function(el){
    el.addEventListener("play", function(){ if (this === aud){ try { mwSyncMediaSession(); } catch(e){} mwWakeAcquire(); } });
    el.addEventListener("pause", function(){ if (this === aud){ try { mwSyncMediaSession(); } catch(e){} mwWakeRelease(); } });
    el.addEventListener("stalled", function(){ if (this === aud) mwStallWatch(true); });
    el.addEventListener("waiting", function(){ if (this === aud) mwStallWatch(true); });
    el.addEventListener("playing", function(){ if (this === aud) mwStallWatch(false); });
    el.addEventListener("timeupdate", function(){ if (this === aud && !aud.paused) mwStallWatch(false); });
  });
  document.addEventListener("visibilitychange", function(){ if (!document.hidden && S.cur && aud && !aud.paused) mwWakeAcquire(); });
  /* 틀기 전에 파일이 있는지 미리 확인해요 (없거나 길이가 0이면 실패 처리) */
  var _failTimer = null;
  function checkStream(t, cb){
    var url = API + "/stream?id=" + encodeURIComponent(t.id);
    var done = false, ctrl = null, timer = null;
    try { ctrl = new AbortController(); } catch(e){}
    function finish(ok, missing){
      if (done) return; done = true;
      if (timer) clearTimeout(timer);
      try { if (ctrl) ctrl.abort(); } catch(e){}
      cb(ok, missing);
/* @@MW-SLICE-END@@ */
/* --- 원문 5276-5492행: // ---------- 재생: 화면 동기화·다음 곡·미디어 세션 ----------  --- */
    }
    timer = setTimeout(function(){ finish(true, false); }, 3000);
    var opts = { headers: { Range: "bytes=0-0" } };
    if (ctrl) opts.signal = ctrl.signal;
    fetch(url, opts).then(function(r){
      if (done) return;
      clearTimeout(timer);
      try { if (r.body && r.body.cancel) r.body.cancel(); } catch(e){}
      if (r.status === 404 || r.status === 416){ finish(false, true); return; }
      if (!r.ok){ finish(true, false); return; }
      var total = 0, cr = "", m = null;
      try { cr = r.headers.get("Content-Range") || ""; } catch(e){}
      m = cr.match(/\/(\d+)\s*$/);
      if (m) total = parseInt(m[1], 10);
      else { try { total = parseInt(r.headers.get("Content-Length") || "1", 10); } catch(e){ total = 1; } }
      if (!total) finish(false, true); else finish(true, false);
    }).catch(function(){ if (!done){ clearTimeout(timer); finish(true, false); } });
  }
  /* [음악UX-1] 재생 오류 시 멈추지 않고 대체 공식 음원/라이브로 1초 내 자동 전환 */
  function mwRankAltYt(results, wantArtist, wantTitle, triedMap){
    var pool = (results || []).filter(function(r){
      var vid = (r && (r.videoId || r.video_id || r.id)) || "";
      if (!vid || (triedMap && triedMap[vid])) return false;
      if (typeof mwBrokenHas === "function" && mwBrokenHas(vid)) return false;
      if (typeof isMR === "function" && isMR(r.title)) return false;
      if (typeof isNonMusicItem === "function" && isNonMusicItem(r.title, r.channel)) return false;
      return true;
    });
    var bad = /1시간|반복|모음|1 hour|loop|mr제거|inst\.?/i;
    var wt = String(wantTitle || "").toLowerCase().replace(/[^a-z0-9가-힣]+/g, " ").replace(/\s+/g, " ").trim();
    var off = ["smtown","hybe labels","jyp entertainment","jyp","official yg","yg entertainment","starship","stone music","1thek","illit","aespa","newjeans","ador","belift lab","pledis","source music","official","topic"];
    var scored = pool.map(function(r){
      var sc = 0, ti = String(r.title || ""), ch = String(r.channel || "");
      if (r.cached) sc += 50;
      if (off.some(function(o){ return ch.toLowerCase().indexOf(o) >= 0; })) sc += 40;
      var til = ti.toLowerCase().replace(/[^a-z0-9가-힣]+/g, " ").replace(/\s+/g, " ").trim();
      if (wt){ if (til.indexOf(wt) >= 0 || wt.indexOf(til) >= 0) sc += 50; else sc -= 25; }
      if (wantArtist && ch.toLowerCase().indexOf(String(wantArtist).toLowerCase()) >= 0) sc += 30;
      if (/official\s*(audio|mv|video)|공식\s*음원/i.test(ti)) sc += 30;
      if (/live|라이브|무대|콘서트/i.test(ti)) sc += 18;
      if (/cover|커버|reaction|리액션|직캠|fancam/i.test(ti)) sc -= 20;
      if (bad.test(ti)) sc -= 35;
      var d = +r.duration || 0;
      if (d > 600) sc -= 20;
      return { r: r, sc: sc };
    });
    scored.sort(function(a, b){ return b.sc - a.sc; });
    return scored.map(function(x){ return x.r; });
  }
  function mwApplyAltCandidate(t, cand, altGen){
    if (!cand || altGen !== S._playGen || S.cur !== t) return false;
    var vid = String(cand.videoId || cand.video_id || cand.id || "");
    if (!vid) return false;
    t._triedVids = t._triedVids || {};
    t._triedVids[vid] = true;
    var alt = {
      id: "yt:" + vid, videoId: vid,
      title: cleanTitle(t.title || t.name) || t.title || t.name || cleanTitle(cand.title),
      artist: t.artist || cand.channel || "",
      thumb: t.thumb || cand.thumbnail || cand.thumb || "",
      official: t.official, tags: t.tags,
      ytTitle: cleanTitle(cand.title), duration: cand.duration || t.duration,
      isYt: true, _isAlt: true,
      _triedVids: t._triedVids, _altTries: t._altTries || 0, _altCandidates: t._altCandidates || []
    };
    if (S.qidx >= 0 && S.qidx < S.queue.length && S.queue[S.qidx] === t){
      S.queue[S.qidx] = alt; saveQueue();
    }
    toast("재생 오류가 나서 다른 공식 음원/라이브로 바로 이어 틀게요");
    playTrack(alt);
    return true;
  }
  function tryAltTrack(t, reason){
    if (!t || S.cur !== t) return;
    if (t._altBusy) return;
    var curVid = (typeof curVideoId === "function" ? curVideoId(t) : "") || String(t.videoId || t.video_id || "").trim() || String(t.id || "").replace(/^yt[_:]/, "");
    t._triedVids = t._triedVids || {};
    if (curVid && /^[A-Za-z0-9_-]{11}$/.test(curVid)){
      t._triedVids[curVid] = true;
      try { if (typeof mwBrokenMark === "function") mwBrokenMark(curVid); } catch(e){}
    }
    var altGen = S._playGen;
    if (t._altCandidates && t._altCandidates.length){
      while (t._altCandidates.length){
        var nextCand = t._altCandidates.shift();
        var nvid = String((nextCand && (nextCand.videoId || nextCand.video_id || nextCand.id)) || "");
        if (nvid && !t._triedVids[nvid]){
          if (mwApplyAltCandidate(t, nextCand, altGen)) return;
        }
      }
    }
    t._altTries = (t._altTries || 0) + 1;
    var qTitle = cleanTitle(t.title || t.name) || t.title || t.name || "";
    var qArtist = (t.artist && t.artist !== "가수 미상") ? t.artist : "";
    var q = (qTitle + " " + qArtist).trim();
    if (!q || t._altTries > 2){
      S._resolving = false;
      t._failed = true;
      if (S.queue && S.queue.length > 1){
        toast("대체 음원을 못 찾아 다음 곡으로 바로 넘어갈게요");
        setTimeout(function(){ if (altGen === S._playGen) nextTrack(); }, 150);
      } else {
        showStatus("이 곡은 틀 수 없어요 · 다른 곡을 눌러 주세요", "err");
        toast("이 곡은 틀 수 없어요");
      }
      syncUI();
      return;
    }
    t._altBusy = true;
    showStatus("다른 공식 음원/라이브 찾는 중…", "load");
    var ctrl = null; try { ctrl = new AbortController(); } catch(e){}
    var to = setTimeout(function(){ try { if (ctrl) ctrl.abort(); } catch(e){} }, 3500);
    var opts = ctrl ? { signal: ctrl.signal } : {};
    var sq = t._altTries === 1 ? q : (q + " official audio live");
    var _atp=null; /* 261221-MD0028B 동기 오류여도 실패 안내·다시 시도 길로 가요 */
    try { _atp = fetch(API + "/yt-search?q=" + encodeURIComponent(sq), opts); } catch(e){ _atp = Promise.reject(e); }
    Promise.resolve(_atp).then(function(r){
      /* 261220-MD2158A 본문 다 읽을 때까지 타이머 유지, 멈추면 대체곡 재시도로 넘어가요 */
      if (!r.ok) throw new Error("http-" + r.status);
      return r.json();
    }).then(function(d){
      clearTimeout(to);
      t._altBusy = false;
      if (altGen !== S._playGen || S.cur !== t) return;
      var ranked = mwRankAltYt(d.results || [], qArtist, qTitle, t._triedVids);
      if (ranked.length){
        var pick = ranked.shift();
        t._altCandidates = ranked;
        mwApplyAltCandidate(t, pick, altGen);
        return;
      }
      tryAltTrack(t, "empty-alt");
    }).catch(function(){
      clearTimeout(to);
      t._altBusy = false;
      if (altGen !== S._playGen || S.cur !== t) return;
      tryAltTrack(t, "alt-fetch-err");
    });
  }
  /* 재생 실패 처리: 오류 시 1초 내 대체 공식 음원/라이브로 자동 전환 */
  function handlePlayFail(t, errName){
    if (!t || S.cur !== t) return;
    if (errName === "AbortError") return;
    var now = Date.now();
    if (t._failAt && now - t._failAt < 500) return;
    t._failAt = now;
    if (errName === "NotAllowedError"){ showStatus("재생 버튼을 한 번 더 눌러 주세요", "load"); syncUI(); return; }
    t._streamTries = (t._streamTries || 0) + 1;
    /* 261222-MUSIC-005: 네트워크가 잠깐 끊긴 곡은 같은 곡을 1회만 다시 이어 틀어요.
       그래도 실패하면 아래 대체 음원/다음 곡 자동 스킵으로 넘어가요(무한 멈춤 방지). */
    if (!t._netRetryDone){
      t._netRetryDone = true;
      t._failed = false;
      showStatus("연결이 잠깐 끊겼어요 · 다시 이어 볼게요", "load");
      var _rtEl = (typeof aud !== "undefined" && aud && String(S._audTrackId) === String(t.id)) ? aud : null;
      setTimeout(function(){
        if (S.cur !== t) return;
        try {
          if (_rtEl){
            var _rtPos = _rtEl.currentTime || 0;
            _rtEl.load();
            try { if (_rtPos > 0 && isFinite(_rtPos)) _rtEl.currentTime = _rtPos; } catch(e){}
            var _rtP = _rtEl.play();
            if (_rtP && _rtP.catch) _rtP.catch(function(err){
              if (err && err.name === "AbortError") return;
              handlePlayFail(t, err && err.name);
            });
          } else {
            startStream(t);
          }
        } catch(e){ tryAltTrack(t, "net-retry-err"); }
      }, 1000);
      syncUI();
      return;
    }
    t._failed = true;
    try { clearTimeout(_failTimer); } catch(e){}
    tryAltTrack(t, errName || "stream-err");
    syncUI();
  }
  function startStream(t){
    S.cur = t; t._failed = false; t._netRetryDone = false; introSkippedKey = ""; S._resolving = false;
    try { eqAutoPick(t); } catch(e){}
    lyrFollowTrack();
    saveResume(true, (typeof resumeSeekTo === "number" && resumeSeekTo > 0) ? resumeSeekTo : 0);
    saveRecentTrack(t); bumpCount(t); savePlayedToPlaylist(t);
    showStatus("곡을 준비하고 있어요", "load");
    if (offHas(t.id)){
      offPlayUrl(t, function(u){
        if (S.cur !== t) return;
        if (u){ startStreamChecked(t); return; }
        offFallbackStream(t);
      });
      return;
    }
    offFallbackStream(t);
  }
  function offFallbackStream(t){
    if (window.navigator && navigator.onLine === false){
      showStatus("데이터가 없어서 저장한 곡만 들을 수 있어요", "err");
      syncUI();
      return;
    }
    /* 261219-SPEED1: 재생 전 확인 요청을 빼고 바로 틀어요. 실패하면 오류 처리에서 다음 곡으로 건너뛰어요. */
    startStreamChecked(t);
  }
  /* 261219-903: 곡이 바뀔 때 1초 부드러운 페이드인 (설정 mw_fadein=0 이면 끔) */
  function mwFadeInOn(){ try { return localStorage.getItem("mw_fadein") !== "0"; } catch(e){ return true; } }
  function mwFadeIn1s(a){
    try {
      if (!a) return;
      var tgt = S.vol;
      if (tgt <= 0 || S.xfade || !mwFadeInOn()){ try { a.volume = tgt; } catch(e){} return; }
      var steps = 20, k = 0;
      var id = setInterval(function(){
        k++;
        try {
          if (a.paused){ clearInterval(id); a.volume = tgt; return; }
          a.volume = Math.min(tgt, tgt * k / steps);
        } catch(e){ clearInterval(id); return; }
        if (k >= steps){ clearInterval(id); try { a.volume = tgt; } catch(e){} }
      }, 50);
    } catch(e){}
  }
  /* 261219-903: 지하철 터널 대비 다음 2곡 미리 받기 */
  var mwPrecached = {};
  function mwPrecacheNext2(){
    try {
      if (localStorage.getItem("mw_precache2") === "0") return;
      var nc = navigator.connection || navigator.mozConnection || null;
      if (nc && nc.type === "cellular") return;
      if (!S.queue || !S.queue.length) return;
      var base = (typeof S.qidx === "number" ? S.qidx : 0);
      for (var k = 1; k <= 5; k++){
        var t = S.queue[base + k]; if (!t || t.id == null) continue;
        if (t.chart || t.isYt || String(t.id).indexOf("yt:") === 0) continue;
        var key = String(t.id);
        if (mwPrecached[key]) continue;
        mwPrecached[key] = 1;
        var u = API + "/stream?id=" + encodeURIComponent(key) + mwQS();
        try { fetch(u, { credentials: "same-origin" }).then(function(r){ return r.arrayBuffer(); }).catch(function(){}); } catch(e){}
      }
    } catch(e){}
  }
  function startStreamChecked(t){
    var url = offUrlOf(t.id) || (API + "/stream?id=" + encodeURIComponent(t.id) + mwQS());
    mwWarmNext();
    mwWarmNeighbors();
    mwPrecacheNext2();
    abortFade();
    if (S.videoMode){ var _vid = curVideoId(t); if (_vid){ var _st = (typeof resumeSeekTo === "number" && resumeSeekTo > 0) ? resumeSeekTo : 0; resumeSeekTo = null; videoLoadTrack(t, _st); return; } S.videoMode = false; hideVideoUI(); }
    /* 261218-9941: 화면이 내려간(백그라운드) 동안에는 타이머가 느려져 크로스페이드가 길게 끌거나 곡을 건너뛸 수 있어요. 그때는 바로 다음 곡으로 넘겨요. */
    var fading = S.xfade && !document.hidden && !aud.paused && aud.src && aud.currentTime > 0;
    if (fading){
      var from = aud, to = otherAud();
      _fadeFrom = from;
      var _fid = _fadeId;
      try { to.pause(); } catch(e){}
      to.playbackRate = S.rate; to.volume = 0; to.src = url; S._audTrackId = t.id;
      var step = 0, steps = Math.max(1, Math.round(FADE_MS / 50));
      to.play().then(function(){
        if (_fid !== _fadeId) return;
        showStatus(""); setMediaMeta(t); syncUI();
        fadeTimer = setInterval(function(){
          if (_fid !== _fadeId){ try { clearInterval(fadeTimer); } catch(e){} fadeTimer = null; return; }
          step++;
          var k = document.hidden ? 1 : Math.min(1, step / steps);
          try { to.volume = S.vol * k; from.volume = S.vol * (1 - k); } catch(e){}
          if (k >= 1){
            clearInterval(fadeTimer); fadeTimer = null;
            _fadeFrom = null;
            try { from.pause(); from.removeAttribute("src"); from.load(); } catch(e){}
            try { from.volume = S.vol; } catch(e){}
            aud = to; showStatus(""); syncUI();
          }
        }, 50);
      }).catch(function(err){
        if (err && err.name === "AbortError") return;
        if (_fid !== _fadeId) return;
        try { to.volume = S.vol; } catch(e){}
        handlePlayFail(t, err && err.name);
      });
    } else {
      try { otherAud().pause(); } catch(e){}
      aud.playbackRate = S.rate; aud.volume = S.vol;
      aud.src = url; S._audTrackId = t.id;
      if (mwFadeInOn() && S.vol > 0 && !S.xfade) aud.volume = 0;
      aud.play().then(function(){ mwFadeIn1s(aud); showStatus(""); setMediaMeta(t); syncUI(); }).catch(function(err){
        if (err && err.name === "AbortError") return;
        handlePlayFail(t, err && err.name);
      });
    }
    render();
  }

  /* AP049: 어두운 앨범 색은 밝기를 올려 물듦이 느껴지게 (밝기 최소 .30, 채도 최소 .22) */
  function liftTint(r, g, b){
    var R = r/255, G = g/255, B = b/255;
    var mx = Math.max(R, G, B), mn = Math.min(R, G, B), l = (mx + mn)/2, s = 0, h = 0, d = mx - mn;
    if (d > 0){
      s = l > .5 ? d/(2 - mx - mn) : d/(mx + mn);
      if (mx === R) h = ((G - B)/d + (G < B ? 6 : 0))/6;
      else if (mx === G) h = ((B - R)/d + 2)/6;
      else h = ((R - G)/d + 4)/6;
    }
    if (l < .30) l = .30;
    if (d > 12/255 && s < .22) s = .22;
    var q = l < .5 ? l*(1 + s) : l + s - l*s, p = 2*l - q;
    function hc(t){ if (t < 0) t += 1; if (t > 1) t -= 1;
      if (t < 1/6) return p + (q - p)*6*t;
      if (t < 1/2) return q;
      if (t < 2/3) return p + (q - p)*(2/3 - t)*6;
      return p; }
    return [Math.round(hc(h + 1/3)*255), Math.round(hc(h)*255), Math.round(hc(h - 1/3)*255)];
  }

  /* AP064: 남의 사이트 앨범 그림은 CORS 때문에 색을 못 뽑아요(다크 글래스 물듦이 안 됨).
     우리 서버가 대신 받아 와서 넘겨주면 색을 뽑을 수 있어요. */
  function coverProxy(u){
    if (!u) return "";
    if (u.indexOf(COVER_API) === 0) return u;
    if (/^https?:\/\//i.test(u)) return COVER_API + "?u=" + encodeURIComponent(u);
    return u;
  }

  /* 261215-75 (keyring1-3): 앨범아트 앰비언트 배경 크로스페이드 */
  function crossfadeBg(thumb){
    var bg = $("fBg"); if (!bg) return;
    var src = thumb ? coverProxy(thumb) : "";
    if (!src){ bg.innerHTML = ""; return; }
    var cur = bg.querySelector("img.on");
    if (cur && cur.getAttribute("data-src") === src) return;
    var img = document.createElement("img");
    img.className = "xbg";
    img.setAttribute("data-src", src);
    img.setAttribute("alt", "");
    img.setAttribute("data-nozoom", "");
    img.src = src;
    bg.appendChild(img);
    var go = function(){
      img.classList.add("on");
      if (cur){ cur.classList.remove("on"); setTimeout(function(){ try{ cur.remove(); }catch(e){} }, 1700); }
    };
    if (img.complete && img.naturalWidth) requestAnimationFrame(go);
    else { img.onload = function(){ requestAnimationFrame(go); }; img.onerror = function(){ try{ img.remove(); }catch(e){} }; }
  }

  /* 261217-9926: 앨범 커버에서 뽑은 대표 색조를 오로라 펄스 배경 세 톤으로 넘긴다.
     커버에서 색을 못 뽑으면(CORS·실패) 곡·가수 글자로 만든 색조로, 그것도 없으면 기본 테마 색으로. */
  var lyrCoverHue = null;
  var auroraSeq = 0;
  function _cl01(v){ v = (typeof v === "number" && isFinite(v)) ? v : 0; return v < 0 ? 0 : (v > 1 ? 1 : v); } /* 261221-MD0038A 깨진 색 값은 0으로 봐요 261221-MD0038A */
  function _hsl01(h, s, l){
    h = (typeof h === "number" && isFinite(h)) ? ((Math.round(h) % 360) + 360) % 360 : 0; /* 261221-MD0038A */
    return "hsl(" + h + "," + Math.round(_cl01(s) * 100) + "%," + Math.round(_cl01(l) * 100) + "%)";
  }
  function auroraApply(h, s, l){
    var full = $("full"); if (!full) return;
    h = (typeof h === "number" && isFinite(h)) ? ((Math.round(h) % 360) + 360) % 360 : 0; /* 261221-MD0038A */
    s = _cl01(s == null ? .55 : s); l = _cl01(l == null ? .55 : l);
    lyrCoverHue = h;
    /* 다크: 색빛이 도는 중간 밝기, 라이트: 흰빛을 섞은 옅은 파스텔 */
    var d1 = _hsl01(h, Math.max(.42, Math.min(.82, s * 1.05)), Math.max(.42, Math.min(.58, l + .06)));
    var d2 = _hsl01(h + 42, Math.max(.40, Math.min(.80, s * .95)), Math.max(.40, Math.min(.56, l + .02)));
    var d3 = _hsl01(h - 46, Math.max(.38, Math.min(.78, s * .90)), Math.max(.38, Math.min(.54, l + .04)));
    var l1 = _hsl01(h, Math.min(.72, s * .80), .86);
    var l2 = _hsl01(h + 42, Math.min(.70, s * .75), .88);
    var l3 = _hsl01(h - 46, Math.min(.70, s * .75), .87);
    try {
      full.style.setProperty("--au1", d1); full.style.setProperty("--au2", d2); full.style.setProperty("--au3", d3);
      full.style.setProperty("--au1l", l1); full.style.setProperty("--au2l", l2); full.style.setProperty("--au3l", l3);
    } catch(e){}
    try { lyrTint(); } catch(e){}
  }
  function auroraFromCur(){
    var h = 0;
    try { h = hueOf(S.cur || {}) || 0; } catch(e){ h = 0; }
    auroraApply(h, .52, .52);
  }
  function rgbToHsl01(r, g, b){
    r /= 255; g /= 255; b /= 255;
    var mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, s = 0, h = 0, d = mx - mn;
    if (d > 0){
      s = l > .5 ? d / (2 - mx - mn) : d / (mx + mn);
      if (mx === r) h = ((g - b) / d + (g < b ? 6 : 0)) / 6;
      else if (mx === g) h = ((b - r) / d + 2) / 6;
      else h = ((r - g) / d + 4) / 6;
    }
    return { h: Math.round(h * 360), s: s, l: l };
  }
  function tintBg(thumb){
    var full = $("full"); if (!full) return;
    var seq = ++auroraSeq;
    try { full.style.removeProperty("--ft1"); full.style.removeProperty("--ft2"); } catch(e){}
    if (!thumb){ hueTint(full, S.cur); auroraFromCur(); return; }
    try {
      var img = new Image(); img.crossOrigin = "anonymous";
      img.onload = function(){
        if (seq !== auroraSeq) return;
        try {
          var cv = document.createElement("canvas"); cv.width = 24; cv.height = 24;
          var cx = cv.getContext("2d"); cx.drawImage(img, 0, 0, 24, 24);
          var d = cx.getImageData(0, 0, 24, 24).data, r = 0, g = 0, b = 0, n = 0, i;
          var vr = 0, vg = 0, vb = 0, vs = -1;
          for (i = 0; i < d.length; i += 16){
            var pr = d[i], pg = d[i+1], pb = d[i+2], pa = d[i+3];
            if (pa < 16) continue;
            r += pr; g += pg; b += pb; n++;
            var mx = Math.max(pr, pg, pb), mn = Math.min(pr, pg, pb);
            var st = mx ? (mx - mn) / mx : 0;
            if (mx > 40 && mn < 235 && st > vs){ vs = st; vr = pr; vg = pg; vb = pb; }
          }
          if (!n){ auroraFromCur(); return; }
          r = Math.round(r/n); g = Math.round(g/n); b = Math.round(b/n);
          var lc = liftTint(r, g, b); r = lc[0]; g = lc[1]; b = lc[2];
          // AP052: 표지가 거의 검정이면 색이 안 보여요 — 최소 밝기를 한 번 더 끌어올려요
          if (r + g + b < 210){ var k = 210 / Math.max(1, r + g + b); r = Math.min(255, Math.round(r * k)); g = Math.min(255, Math.round(g * k)); b = Math.min(255, Math.round(b * k)); }
          full.style.setProperty("--ft1", "rgba(" + r + "," + g + "," + b + ",.62)");
          full.style.setProperty("--ft2", "rgba(" + Math.round(r*.7) + "," + Math.round(g*.7) + "," + Math.round(b*.7) + ",.85)");
          /* 대표 평균 색조 + 커버에서 가장 진한 색점(있으면)으로 오로라 세 톤을 만든다 */
          var hsl = rgbToHsl01(r, g, b);
          var hs = hsl.h, ss = hsl.s, ll = hsl.l;
          if (vs > .22){ var vh = rgbToHsl01(vr, vg, vb); hs = vh.h; ss = Math.max(ss, vh.s); ll = Math.max(ll, vh.l); }
          auroraApply(hs, Math.max(.45, Math.min(.85, ss * 1.05)), Math.max(.46, Math.min(.60, ll)));
        } catch(e){ auroraFromCur(); }
      };
      img.onerror = function(){ if (seq === auroraSeq) auroraFromCur(); };
      img.src = coverProxy(thumb);
    } catch(e){ auroraFromCur(); }
  }

  function dispDur(){ if (S.videoMode && ytReady()){ var _d = 0; try { _d = S.yt.player.getDuration() || 0; } catch(e){} if (_d > 0) return _d; } return (S.cur && S.cur.duration > 0) ? S.cur.duration : (aud.duration || 0); }
  function syncUI(){
    if (!S.cur) return;
    var _blindHide = !!(S.exBlind && S.exBlind.active && !S.exBlind.revealed);
    $("mini").style.display = "flex";
    /* 261221-MD0045B: 제목·이름·가수는 문자열(string)일 때만 노출 */
    var _rawTitle = (typeof S.cur.title === "string" && S.cur.title) ? S.cur.title : ((typeof S.cur.name === "string" && S.cur.name) ? S.cur.name : "");
    var _rawArtist = (typeof S.cur.artist === "string") ? S.cur.artist : "";
    var _dispTitle = (typeof songOnly === "function" ? songOnly(_rawTitle, _rawArtist) : "") || _rawTitle;
    if (typeof _dispTitle !== "string") _dispTitle = "";
    var _dispArtist = _rawArtist || "가수 미상";
    $("mTitle").textContent = _dispTitle;
    $("mSub").textContent = _dispArtist;
    var curTh = thumbFor(S.cur);
    var mt = $("mThumb");
    if (mt){ mt.innerHTML = curTh ? '<img src="' + esc(thumbSm(S.cur)) + '">' : IC.note;
      mt.style.background = curTh ? "" : artBg(S.cur); }
    var fa = $("fArt");
    if (fa){ fa.style.background = curTh ? "" : artBg(S.cur); }
    $("fTitle").innerHTML = esc(_dispTitle) + (S.cur.official ? '<span class="offc">공식</span>' : "");
    var fl = $("fLike"); if (fl){ var _lk = isLiked(S.cur.id); fl.innerHTML = _lk ? IC.heartOn : IC.heartOff; fl.classList.toggle("on", _lk); }
    var fad = $("fAdd"); if (fad){ fad.classList.toggle("on", (S.playlist||[]).some(function(x){ return String(x.id)===String(S.cur.id); })); fad.innerHTML = fad.classList.contains("on") ? IC.plistOn : IC.plistOff; fad.title = fad.classList.contains("on") ? "내 플리에 담겨 있어요" : "내 플리에 담기"; }
    offSyncSaveBtn();
    $("fSub").textContent = _dispArtist;
    var ft = $("fTags"); if (ft) ft.innerHTML = tagsHtml(S.cur);
    $("fArt").innerHTML = curTh ? '<img src="' + esc(curTh) + '" alt="" data-nozoom>' : IC.note;
    var bg = $("fBg");
    if (bg) crossfadeBg(curTh);
    tintBg(curTh);
    var _au0 = $("fAurora"); if (_au0) _au0.style.display = "";
    var _vPaused = S.videoMode ? !ytIsPlaying() : aud.paused;
    var icon = _vPaused ? IC.play : IC.pause;
    $("mPlay").innerHTML = icon;
    $("fPlay").innerHTML = icon;
    if ("mediaSession" in navigator){
      try { navigator.mediaSession.playbackState = _vPaused ? "paused" : "playing"; } catch(e){}
      try { mwSyncMediaSession(); } catch(e){}
    }
    /* AP081: 블라인드 — 정답 보기 전에는 플레이어에서도 제목·가수·앨범아트를 가려요 */
    if (_blindHide){
      $("mTitle").textContent = "블라인드 듣기";
      $("mSub").textContent = "제목을 숨겼어요";
      $("fTitle").textContent = "블라인드 듣기";
      $("fSub").textContent = "무슨 노래일까요?";
      var _ft = $("fTags"); if (_ft) _ft.innerHTML = "";
      var _fa = $("fArt"); if (_fa){ _fa.innerHTML = IC.note; _fa.style.background = "rgba(128,128,128,.14)"; }
      var _mt = $("mThumb"); if (_mt){ _mt.innerHTML = IC.note; _mt.style.background = "rgba(128,128,128,.14)"; }
      var _fb = $("fBg"); if (_fb) _fb.innerHTML = "";
      var _au1 = $("fAurora"); if (_au1) _au1.style.display = "none";
      var _pn = $("pnPanel"); if (_pn) _pn.style.display = "none";
    }
    renderQueue();
    renderPrevNext();
    if (lyrOpen){
/* @@MW-SLICE-END@@ */
/* --- 원문 5996-6032행: // ---------- 취침 타이머 ----------  --- */
    if (!lyrOpen) return;
    lyrFollowPending = true;
    lyrSynced = null; lyrCurIdx = -1;
    var body = $("fLyrBody"); if (body) body.innerHTML = '<div class="lyr-empty">가사를 가져오는 중…</div>';
    var sy = $("lyrSync"); if (sy) sy.style.display = "none";
    lyrTopPaint();
  }
  function closeLyrics(){
    if (!lyrOpen) return;
    lyrOpen = false; lyrSynced = null; lyrCurIdx = -1; lyrFollowPending = false;
    var p = $("fLyr"); if (p) p.classList.remove("open");
    var fu = $("full"); if (fu){ fu.classList.remove("lyr-on"); fu.classList.remove("lyr-focus"); }
    lyrFocus = false;
    var fb0 = $("fLyrBody"); if (fb0) fb0.style.paddingTop = "";
    var fb1 = $("fLyrFocusBtn"); if (fb1) fb1.setAttribute("aria-pressed", "false");
    var a = $("fArt"); if (a && !S.videoMode) a.style.display = "";
    if (S.videoMode){ var vw = $("vidWrap"); if (vw) vw.style.display = ""; }
    markFullView(S.videoMode ? "video" : "album");
    var sy = $("lyrSync"); if (sy) sy.style.display = "none";
    lyrSyncPanel(false);
  }
  function lyrSetHint(synced){
    var sy = $("lyrSync");
    if (sy) sy.style.display = synced ? "flex" : "none";
    lyrSyncPanel(false);
    var ov = $("lyrOffVal");
    if (ov){ var o = lyrOff(); ov.textContent = (o > 0 ? "+" : "") + o.toFixed(1) + "초"; }
  }
  /* 261212-307: 자동 자막 가사 정리.
     자동 자막은 같은 줄을 여러 번 겹쳐 보내고 ">>"·&gt; 같은 잡표시를 섞어요.
     화면에 내보내기 전에 한 번 펴서 겹친 줄과 잡표시를 없앱니다. */
  function lyrCleanText(s){
    var t = String(s == null ? "" : s);
    t = t.replace(/<[^>]*>/g, " ");
    t = t.replace(/&gt;/gi, " ").replace(/&lt;/gi, " ").replace(/&nbsp;/gi, " ")
         .replace(/&quot;/gi, '"').replace(/&#39;/g, "'").replace(/&amp;/gi, "&");
    t = t.replace(/>>+/g, " ").replace(/\u226b/g, " ");
/* @@MW-SLICE-END@@ */
/* --- 원문 6151-6248행: // ---------- 재생: 전주 건너뛰기 ----------  --- */
    if (lyrFocus) lyrFocusLayout();
    lyrTick(true);
  }
  /* 261217-9926: 가사 부드러운 스크롤 — 가사 컨테이너만 rAF 로 움직여 scrollIntoView 부작용(바깥 스크롤·포커스 이동)을 피한다.
     활성 줄이 바뀌면 컨테이너 가운데 부근으로 ease-in-out 스크롤, 사용자가 손으로 스크롤한 뒤 4초는 양보,
     prefers-reduced-motion: reduce 에서는 애니메이션 없이 바로 맞춘다. */
  var LYR_USER_GRACE_MS = 4000;
  var lyrScrollRaf = 0;
  function lyrReducedMotion(){
    try { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch(e){ return false; }
  }
  function lyrScrollStop(){
    if (lyrScrollRaf){ try { cancelAnimationFrame(lyrScrollRaf); } catch(e){} lyrScrollRaf = 0; }
  }
  function lyrScrollToLine(line){
    var body = $("fLyrBody"); if (!body || !line) return;
    var br = body.getBoundingClientRect(), lr = line.getBoundingClientRect();
    var max = Math.max(0, body.scrollHeight - body.clientHeight);
    var target = body.scrollTop + (lr.top + lr.height / 2) - (br.top + br.height / 2);
    target = Math.max(0, Math.min(max, target));
    var from = body.scrollTop, delta = target - from;
    if (Math.abs(delta) < 3) return;
    lyrScrollStop();
    lyrProgScrollAt = Date.now();
    if (lyrReducedMotion()){
      try { body.scrollTop = target; } catch(e){}
      lyrProgScrollAt = Date.now();
      return;
    }
    var dur = Math.max(240, Math.min(560, 220 + Math.abs(delta) * 0.85));
    var t0 = 0;
    function step(ts){
      if (!t0) t0 = ts;
      var k = Math.min(1, (ts - t0) / dur);
      var e = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      try { body.scrollTop = from + delta * e; } catch(err){}
      lyrProgScrollAt = Date.now();
      if (k < 1){ lyrScrollRaf = requestAnimationFrame(step); }
      else { lyrScrollRaf = 0; lyrProgScrollAt = Date.now(); }
    }
    try { lyrScrollRaf = requestAnimationFrame(step); }
    catch(e){ try { body.scrollTop = target; } catch(e2){} }
  }
  function lyrUserTouched(){
    lyrScrollStop();
    lyrUserScrollAt = Date.now();
  }
  function lyrTick(force){
    if (!lyrOpen || !lyrSynced || !lyrSynced.length) return;
    var now = curTime();
    var idx = -1;
    /* 261212-189: 전곡 기본 가사 싱크 0.5초 앞당김 ("가사가 다들 느리다"는 말에) — 개별 조절 lyrOff()는 그대로 더해짐 */
    for (var i = 0; i < lyrSynced.length; i++){ if (lyrSynced[i][0] <= now - 0.35 + lyrOff()) idx = i; else break; }
    if (idx === lyrCurIdx && !force) return;
    lyrCurIdx = idx; lyrClassAt = Date.now();
    introBtnUpdate();
    var body = $("fLyrBody"); if (!body) return;
    var lines = body.querySelectorAll(".lyr-line");
    lines.forEach(function(el, i){
      el.classList.toggle("on", i === idx);
      el.classList.toggle("past", i < idx);
    });
    if (idx >= 0 && lines[idx]){
      var sinceUser = Date.now() - lyrUserScrollAt;
      if (sinceUser > LYR_USER_GRACE_MS){
        lyrScrollToLine(lines[idx]);
      }
    }
  }
  var lyrLoadTimer = null;
  var lyrOn = true;
  try { lyrOn = localStorage.getItem("mw_lyr_on") !== "0"; } catch(e){}
  var lyrOffMap = {};
  try { lyrOffMap = JSON.parse(localStorage.getItem("mw_lyr_off_v1") || "{}") || {}; if (!lyrOffMap || typeof lyrOffMap !== "object" || Array.isArray(lyrOffMap)) lyrOffMap = {}; } catch(e){ lyrOffMap = {}; } /* 261220-MD2359A 깨진 저장 모양이어도 싱크 조절이 다시 먹어요 */
  function lyrOff(){ var _v = S.cur ? lyrOffMap[lyrKey(S.cur)] : 0; return (typeof _v === "number" && isFinite(_v)) ? Math.max(-10, Math.min(10, _v)) : 0; } /* 261220-MD2359A */

  /* ---------- 가사 첫 소리 자동 싱크 ---------- */
  // 노래가 시작할 때 소리가 커지는 지점(첫 소리)을 재서, 가사 첫 줄 시간과
  // 비교해요. 첫 소리가 첫 가사보다 0.5초 넘게 늦으면, 가사가 너무 빠르다고
  // 보고 싱크를 알아서 늦춰요. 확실할 때만 바꾸고, 틀던 노래에는 손대지 않아요.
  // 소리 분석은 파일을 따로 받아서 뒤에서 해요. 틀고 있는 오디오를 건드리지
  // 않아서 재생·백그라운드·잠금 화면에 영향이 없어요.
  var lyrAutoMap = {};
  try { lyrAutoMap = JSON.parse(localStorage.getItem("mw_lyr_auto_v1") || "{}") || {}; if (!lyrAutoMap || typeof lyrAutoMap !== "object" || Array.isArray(lyrAutoMap)) lyrAutoMap = {}; } catch(e){ lyrAutoMap = {}; } /* 261220-MD2359A 자동싱크 기억도 빈 기억으로 되돌려요 */
  var lyrAutoCtx = null;
  function lyrAutoMeasure(url){
    return new Promise(function(resolve){
      var done = false;
      function fin(v){ if (!done){ done = true; resolve(v); } }
      var ac = null;
      try { ac = new AbortController(); } catch(e){ ac = null; }
      var to = setTimeout(function(){ try { if (ac) ac.abort(); } catch(e){} fin(null); }, 8000);
      var opts = {};
      if (ac) opts.signal = ac.signal;
      fetch(url, opts).then(function(r){
        if (!r.ok){ clearTimeout(to); fin(null); return null; }
        return r.arrayBuffer();
      }).then(function(buf){
        if (!buf){ clearTimeout(to); fin(null); return; }
        if (!lyrAutoCtx){
          try { lyrAutoCtx = new (window.AudioContext || window.webkitAudioContext)(); } catch(e){ lyrAutoCtx = null; }
        }
        if (!lyrAutoCtx){ clearTimeout(to); fin(null); return; }
        try {
          lyrAutoCtx.decodeAudioData(buf, function(ab){
            clearTimeout(to);
            try {
              var ch = ab.getChannelData(0);
              var sr = ab.sampleRate || 44100;
              var win = Math.max(1, Math.floor(sr * 0.01));
              var thr = 0.02;
              var need = 5;
              var run = 0, first = -1;
              var maxT = Math.min(ch.length, Math.floor(sr * 30));
              for (var i = 0; i + win <= maxT; i += win){
                var m = 0;
                for (var j = i; j < i + win; j++){ var v = ch[j]; if (v < 0) v = -v; if (v > m) m = v; }
                if (m > thr){ if (first < 0) first = i; run++; if (run >= need){ fin(first / sr); return; } }
                else { first = -1; run = 0; }
              }
              fin(null);
            } catch(e){ fin(null); }
          }, function(){ clearTimeout(to); fin(null); });
        } catch(e){ clearTimeout(to); fin(null); }
      }).catch(function(){ clearTimeout(to); fin(null); });
    });
  }
  function lyrAutoSync(){
    try {
      if (!lyrOpen || !lyrSynced || !lyrSynced.length) return;
      if (!S.cur) return;
      var k = lyrKey(S.cur);
      if (!k) return;
      if (lyrAutoMap[k]) return;
      if (lyrOff()) return;
      var dur = 0;
/* @@MW-SLICE-END@@ */
/* --- 원문 6445-6507행: // ---------- 이어서 듣기 ----------  --- */
  if (ffbEl) ffbEl.onclick = function(e){ if (e){ e.stopPropagation(); } lyrFocusSet(!lyrFocus); };
  var fLyrEl = $("fLyr");
  if (fLyrEl) fLyrEl.addEventListener("click", function(e){
    if (!lyrFocus) return;
    if (e.target && e.target.closest && e.target.closest("#fLyrFocusBtn")) return;
    e.stopPropagation(); e.preventDefault();
    lyrFocusSet(false);
  }, true);
  window.addEventListener("resize", function(){ if (lyrFocus) lyrFocusLayout(); });
  window.addEventListener("orientationchange", function(){ setTimeout(function(){ if (lyrFocus) lyrFocusLayout(); }, 260); });
  /* 261217-9926: 사용자가 직접 스크롤하면 진행 중 자동 스크롤을 멈추고 4초간 양보한다 */
  $("fLyrBody").addEventListener("scroll", function(){ if (Date.now() - lyrProgScrollAt < 1200) return; if (Date.now() - lyrClassAt < 800) return; lyrUserScrollAt = Date.now(); }, {passive:true});
  $("fLyrBody").addEventListener("touchstart", lyrUserTouched, {passive:true});
  $("fLyrBody").addEventListener("pointerdown", lyrUserTouched, {passive:true});
  $("fLyrBody").addEventListener("wheel", lyrUserTouched, {passive:true});
  $("fLyrBody").addEventListener("click", function(e){
    var rb = e.target.closest(".lyr-retry-btn");
    if (rb){ e.stopPropagation(); retryLyrics(); return; }
    var ln = e.target.closest(".lyr-line");
    if (ln){
      if (ln.dataset.t){
        var t = parseFloat(ln.dataset.t);
        if (!isNaN(t)){ try { aud.currentTime = t; } catch(err){} lyrTick(true); return; }
      }
      /* 시각이 없는 가사 줄을 누르면 앨범아트로 돌아가요 */
      closeLyrics();
    }
    closeLyrics();
  });
  /* 261219-903: 이상 신고가 3번 쌓인 곡은 목록에서 숨기고, 듣는 중이면 다른 음원으로 넘겨요 */
  window.mwOnReported = function(t){
    try {
      if (!t || !t.id) return 0;
      var key = String(t.id);
      var m = {}; try { m = JSON.parse(localStorage.getItem("mw_report_cnt_v1") || "{}") || {}; if (!m || typeof m !== "object" || Array.isArray(m)) m = {}; } catch(e){ m = {}; } /* 261220-MD2359A 신고 횟수도 다시 쌓여요 */
      m[key] = ((typeof m[key] === "number" && isFinite(m[key]) && m[key] > 0) ? Math.floor(m[key]) : 0) + 1; /* 261220-MD2359A */
      try { localStorage.setItem("mw_report_cnt_v1", JSON.stringify(m)); } catch(e){}
      if (m[key] >= 3){
        try { if (typeof mwHiddenAdd === "function") mwHiddenAdd(key); } catch(e){}
        try { toast("신고가 3번 쌓여 이 곡은 목록에서 숨길게요"); } catch(e){}
        try { if (S.cur && String(S.cur.id) === key && typeof tryAltTrack === "function") tryAltTrack(S.cur, "report3"); } catch(e){}
      }
      try { render(); } catch(e){}
      return m[key];
    } catch(e){ return 0; }
  };
  function reportLyrics(){
    if (!S.cur){ toast("먼저 곡을 틀어 주세요"); return; }
    var artist = "", title = "";
    try { artist = decodeEntities(S.cur.artist || ""); } catch(e){ artist = S.cur.artist || ""; }
    try { title = cleanTitle(S.cur.title || S.cur.name || ""); } catch(e){ title = S.cur.title || ""; }
    if (!title){ toast("신고할 곡이 없어요"); return; }
    var dur = 0; try { dur = Math.round(aud.duration) || 0; } catch(e){} if (!dur && S.cur.duration) dur = Math.round(S.cur.duration) || 0;
    var pos = 0; try { pos = Math.round(aud.currentTime) || 0; } catch(e){}
    var hasLyr = false;
    try { hasLyr = !!(lyrCache[lyrKey(S.cur)] && lyrCache[lyrKey(S.cur)].lyrics); } catch(e){}
    try { if (lyrOpen && lyrSynced && lyrSynced.length) hasLyr = true; } catch(e){}
    var btns = document.querySelectorAll(".lyr-report-btn");
    for (var i = 0; i < btns.length; i++){ btns[i].disabled = true; }
    var _lrp = null; /* 261221-MD0039A 동기 오류여도 버튼이 풀리고 실패 안내로 가요 */
    try { _lrp = fetch(API + "/lyrics-report", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ artist: artist, title: title, duration: dur, pos: pos, offset: lyrOff(), has_lyrics: hasLyr }) }); } catch(e){ _lrp = Promise.reject(e); }
    Promise.resolve(_lrp).then(function(r){ return r.json(); }).then(function(d){ /* 261221-MD0039A */
      for (var j = 0; j < btns.length; j++){ btns[j].disabled = false; }
      if (d && d.ok){ toast("신고했어요. 다음에 틀 때 고쳐서 나올게요"); } else { toast("신고를 못 보냈어요. 다시 눌러 주세요"); }
    }).catch(function(){
      for (var k = 0; k < btns.length; k++){ btns[k].disabled = false; }
      toast("신고를 못 보냈어요. 다시 눌러 주세요");
    });
  }
  document.addEventListener("click", function(e){
    var b = e.target && e.target.closest ? e.target.closest(".lyr-report-btn") : null;
    if (b){ reportLyrics(); }
  });
  /* 261212-279: 싱크 맞추기 버튼은 늘 보이고, 누르면 바로 아래에 조절 판이 열립니다 */
  function lyrSyncPanel(open){
    var bd = $("lyrSyncBody"); var tg = $("lyrSyncToggle");
    if (bd) bd.style.display = open ? "flex" : "none";
    if (tg){
      tg.style.display = "";
      tg.setAttribute("aria-expanded", open ? "true" : "false");
      if (open !== (tg.textContent.indexOf("▴") > -1)) tg.textContent = open ? "싱크 맞추기 ▴" : "싱크 맞추기 ▾";
    }
  }
/* @@MW-SLICE-END@@ */
/* --- 원문 6508-6546행: // ---------- 취침 타이머 ----------  --- */
  $("lyrSyncToggle").onclick = function(){ var bd = $("lyrSyncBody"); lyrSyncPanel(!(bd && bd.style.display === "flex")); };
  $("lyrSyncClose").onclick = function(){ lyrSyncPanel(false); };
  $("lyrIntroBtn").onclick = function(e){ if (e) e.stopPropagation(); introSkipNow(false); };
  document.addEventListener("click", function(e){
    var bd = $("lyrSyncBody");
    if (!bd || bd.style.display !== "flex") return;
    if (e.target && e.target.closest && e.target.closest("#lyrSync")) return;
    lyrSyncPanel(false);
  });
  $("lyrSync").onclick = function(e){
    var ib = e.target.closest("#lyrIntroBtn"); if (ib){ introSkipNow(false); return; }
    /* 261219-903: 가사 화면 앞뒤 2초 미세 조절 */
    var jb = e.target.closest("#lyrJumpBack");
    if (jb){ try { aud.currentTime = Math.max(0, (aud.currentTime || 0) - 2); } catch(e2){} try { lyrTick(true); } catch(e2){} return; }
    var jf = e.target.closest("#lyrJumpFwd");
    if (jf){ try { var _dmax = (aud.duration || (S.cur && S.cur.duration) || 1e9); aud.currentTime = Math.min(_dmax, (aud.currentTime || 0) + 2); } catch(e2){} try { lyrTick(true); } catch(e2){} return; }
    var b = e.target.closest("button[data-off]"); if (!b) return;
    var cur = lyrOff();
    var next = Math.max(-10, Math.min(10, Math.round((cur + parseFloat(b.dataset.off)) * 2) / 2));
    try {
      var k = S.cur ? lyrKey(S.cur) : "";
      if (k){ lyrOffMap[k] = next; localStorage.setItem("mw_lyr_off_v1", JSON.stringify(lyrOffMap)); }
    } catch(err){}
    var ov = $("lyrOffVal");
    if (ov) ov.textContent = (next > 0 ? "+" : "") + next.toFixed(1) + "초";
    lyrTick(true);
  };

  /* ---------- 이어서 듣기(재생 위치 기억): 나갔다 들어와도 틀던 자리에서 ---------- */
  var RESUME_KEY = "mw_resume_v1";
  /* 261219-903: 이어듣기 기록을 기기별로 따로 둬요(같은 계정으로 폰·PC 를 번갈아 써도 서로 안 섞이게) */
  function mwDevId(){
    try {
      var d = localStorage.getItem("mw_dev_id_v1");
      if (!d){ d = "d_" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36); localStorage.setItem("mw_dev_id_v1", d); }
      return d;
    } catch(e){ return ""; }
  }
  function mwResumeKey(){ var d = mwDevId(); return d ? ("mw_resume_v1:" + d) : "mw_resume_v1"; }
  function mwResumeRead(){
    try {
      var raw = localStorage.getItem(mwResumeKey());
      if (raw) return JSON.parse(raw);
    } catch(e){}
    try { return JSON.parse(localStorage.getItem("mw_resume_v1") || "null"); } catch(e){ return null; }
  }
  var resumeSeekTo = null;
  var resumeLastSave = 0;
  function saveResume(now, forceTime){
    if (!S.cur || !S.cur.id) return;
    var t = Date.now();
    if (!now && t - resumeLastSave < 5000) return;
    resumeLastSave = t;
    try {
      var q = (S.queue || []).slice(0, 200).map(function(x){
        return { id: x.id, videoId: x.videoId, title: x.title, artist: x.artist, thumb: x.thumb, duration: x.duration, isYt: !!x.isYt, chart: !!x.chart, rank: x.rank, date: x.date };
      });
      var _rk = mwResumeKey();
      localStorage.setItem(_rk, JSON.stringify({
        track: { id: S.cur.id, videoId: S.cur.videoId, title: S.cur.title, artist: S.cur.artist, thumb: S.cur.thumb, duration: S.cur.duration },
        time: (forceTime != null ? forceTime : curTime()),
/* @@MW-SLICE-END@@ */
/* --- 원문 6579-6654행: // ---------- 미니·풀플레이어 스와이프 ----------  --- */
      syncUI(); setMediaMeta(S.cur);
      if (raw.wasPlaying) toast("틀던 곡에서 이어들을 수 있어요. 재생 버튼을 눌러 주세요");
    } catch(e){}
  }
  /* 261218-9941: 화면이 백그라운드로 내려가도 소리가 이어지게 한 곳에서 챙겨요.
     · 영상 모드면 유튜브 iframe 이 멈추므로 소리(<audio>)로 이어 틀고
     · 소리가 나던 상태였는지 기억해 두었다가 돌아왔을 때 멈춰 있으면 다시 틀고
     · 잠금 화면·미디어 카드(MediaSession) 상태도 함께 맞춰요. */
  document.addEventListener("visibilitychange", function(){
    if (document.hidden){
      var _wasVid = !!(S.videoMode && S.cur);
      var _wasPlaying = _wasVid ? true : !aud.paused;
      if (_wasVid){ try { disableVideoMode(true); } catch(e){} try { toast("영상을 끄고 소리만 틀어요"); } catch(e){} }
      resumeWasPlaying = _wasPlaying || !aud.paused;
      saveResume(true);
      try { mwSyncMediaSession(); } catch(e){}
    } else {
      if (resumeWasPlaying && aud.paused && S.cur){
        try { var p = aud.play(); if (p && p.catch) p.catch(function(){}); } catch(e){}
      }
      try { mwSyncMediaSession(); } catch(e){}
    }
  });
  window.addEventListener("pagehide", function(){ saveResume(true); });

  /* ---------- 취침 타이머 ---------- */
  function sleepLabel(){
    var el = $("sleepLabel"); if (!el) return;
    if (S.sleep.mode === "end"){ el.textContent = "지금 곡이 끝나면 멈춰요"; return; }
    if (S.sleep.mode && S.sleep.until){
      var left = Math.max(0, Math.round((S.sleep.until - Date.now()) / 60000));
      el.textContent = "취침 타이머: 약 " + left + "분 뒤에 멈춰요";
      return;
    }
    el.textContent = "";
  }
  function clearSleep(){
    if (S.sleep.timer){ clearTimeout(S.sleep.timer); S.sleep.timer = null; }
    S.sleep.mode = null; S.sleep.until = 0;
    document.querySelectorAll("#sleepRow .sleep-btn").forEach(function(b){ b.classList.remove("on"); });
    sleepLabel();
    updateSleepBtn();
  }
  function setSleep(mode){
    clearSleep();
    if (!mode || mode === "off"){ toast("취침 타이머를 껐어요"); return; }
    S.sleep.mode = mode;
    if (mode === "end"){ sleepLabel(); toast("지금 곡이 끝나면 멈춰요"); }
    else {
      var mins = parseInt(mode, 10); /* 261221-MD0037A 분 값이 깨지면 바로 멈추지 않아요 */
      if (!isFinite(mins) || mins <= 0 || mins > 1440){ S.sleep.mode = null; S.sleep.until = 0; sleepLabel(); updateSleepBtn(); return; } /* 261221-MD0037A */
      S.sleep.until = Date.now() + mins * 60000;
      S.sleep.timer = setTimeout(function(){
        clearSleep();
        try { aud.pause(); } catch(e){}
        toast("취침 타이머가 끝나서 멈췄어요");
      }, mins * 60000);
      sleepLabel();
      toast(mins + "분 뒤에 멈춰요");
    }
    document.querySelectorAll("#sleepRow .sleep-btn").forEach(function(b){ b.classList.toggle("on", b.dataset.sleep === mode); });
    updateSleepBtn();
  }
  setInterval(function(){ if (document.hidden) return; /* 261223-MUSIC-015 */ if (S.sleep.mode && S.sleep.mode !== "end") sleepLabel(); }, 30000);

  /* ---------- 공유 ---------- */
  /* AP064: 밖으로 나가는 공유에는 집 서버 주소를 싣지 않아요.
     유명 유튜브 영상만 공개 링크로 나가고, 내가 올린 파일은 곡 이름과 가수만 나갑니다. */
  function publicLink(t){
    var vid = (t && (t.videoId || t.video_id)) || "";
    if (!vid){
      var m = String((t && t.id) || "").match(/^yt[:_]([A-Za-z0-9_-]{11})$/);
      if (m) vid = m[1];
    }
    return vid ? "https://www.youtube.com/watch?v=" + encodeURIComponent(vid) : "";
  }
  function shareCurrent(){
    if (!S.cur){ toast("공유할 곡이 없어요"); return; }
    var text = (S.cur.title || S.cur.name || "") + " - " + (S.cur.artist || "가수 미상");
    var url = publicLink(S.cur);
    function copyFallback(){
      var val = text + (url ? "\n" + url : "");
      var ta = document.createElement("textarea");
      ta.value = val; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); toast("곡 정보를 복사했어요"); }
      catch(e){ toast(val); }
      document.body.removeChild(ta);
/* @@MW-SLICE-END@@ */
/* --- 원문 6655-6664행: // ---------- 스와이프 이어짐 ----------  --- */
    }
    if (navigator.share){
      var payload = { title: "제목 없음", text: text };
      if (url) payload.url = url;
      navigator.share(payload).catch(function(){});
    } else if (navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(text + (url ? "\n" + url : "")).then(function(){ toast("곡 정보를 복사했어요"); }).catch(copyFallback);
    } else copyFallback();
  }

/* @@MW-SLICE-END@@ */
/* --- 원문 6756-6813행: // ---------- 재생 화면 버튼·뒤로가기 ----------  --- */
    if (!m) return;
    var id = ""; try { id = decodeURIComponent(m[1]); } catch(e){ return; } /* 261221-MD0033D 깨진 링크여도 목록 불러오기로 번지지 않아요 261221-MD0033D */
    var t = findTrack(id);
    if (!t && id.indexOf("c") === 0){
      var rank = parseInt(id.slice(1), 10);
      if (S.chartItems[rank - 1]) t = S.chartItems[rank - 1];
    }
    if (!t) return;
    deepLinked = true;
    playTrack(t);
  }

  $("fSeek").oninput = function(){ if (S.videoMode && ytReady()){ var dd = ytDur() || dispDur(); if (dd) ytSeek((this.value / 100) * dd); setSeekFill(+this.value); return; } var dd = dispDur() || aud.duration; if (dd) aud.currentTime = (this.value / 100) * dd; setSeekFill(+this.value); };
  $("mPlay").onclick = $("fPlay").onclick = function(){
    if (!S.cur) return;
    if (S.cur._failed){ S.cur._failed = false; playTrack(S.cur); return; }
    if (S.videoMode && ytReady()){ ytToggle(); return; }
    if (!aud.src || String(aud.src).indexOf("data:") === 0){ playTrack(S.cur); return; }
    if (aud.paused){ showStatus(""); aud.play().catch(function(){ showStatus("재생 버튼을 한 번 더 눌러 주세요", "load"); }); }
    else aud.pause();
  };
  $("mNext").onclick = $("fNext").onclick = nextTrack;
  $("mPrev").onclick = $("fPrev").onclick = prevTrack;
  $("pnPrev").onclick = function(){ if (S.queue.length > 1 && S.qidx > 0 && S.queue[S.qidx - 1]) playTrack(S.queue[S.qidx - 1], S.queue); };
  $("pnNext").onclick = function(){ if (S.queue.length > 1 && S.qidx < S.queue.length - 1 && S.queue[S.qidx + 1]) playTrack(S.queue[S.qidx + 1], S.queue); };
  try { var _rp = localStorage.getItem("mw_repeat"); if (_rp === "off" || _rp === "one" || _rp === "all") S.repeat = _rp; } catch(e){}
  $("fShuf").onclick = function(){
    S.shuffle = !S.shuffle;
    this.classList.toggle("on", S.shuffle);
    if (S.shuffle && (!S.queue || S.queue.length < 2) && typeof buildRecoRadioPool === "function"){
      var ex = {};
      if (S.cur && S.cur.id != null) ex[String(S.cur.id)] = 1;
      (S.queue || []).forEach(function(x){ if (x && x.id != null) ex[String(x.id)] = 1; });
      var add = shuffled(buildRecoRadioPool(ex)).slice(0, 20);
      if (add.length){
        if (S.cur){
          S.queue = [S.cur].concat(add);
          S.qidx = 0;
          saveQueue();
          if (typeof renderQueue === "function") renderQueue();
          toast("셔플 켜짐 · 추천 라디오를 이어서 담았어요");
          return;
        } else {
          S.queue = add;
          saveQueue();
          playTrack(add[0], add);
          toast("셔플 켜짐 · 추천 라디오로 듣기 시작했어요");
          return;
        }
      }
    }
    toast(S.shuffle ? "셔플 켜짐" : "셔플 꺼짐");
  };
  function renderRep(){ var b = $("fRep"); if (!b) return; var m = S.repeat || "off"; b.innerHTML = m === "one" ? IC.repeat1 : IC.repeat; b.classList.toggle("on", m !== "off"); b.setAttribute("data-repmode", m === "one" ? "한 곡" : (m === "all" ? "전체" : "끄기")); b.title = "반복: " + (m === "one" ? "한 곡" : (m === "all" ? "전체" : "끄기")); }
  $("fRep").onclick = function(){ S.repeat = S.repeat === "off" ? "one" : (S.repeat === "one" ? "all" : "off"); try { localStorage.setItem("mw_repeat", S.repeat); } catch(e){} renderRep(); toast(S.repeat === "one" ? "한 곡 반복" : (S.repeat === "all" ? "전체 반복" : "반복 꺼짐")); };
  renderRep();
  $("fRate").onclick = function(){
    var order = [0.8, 1, 1.25];
    var i = order.indexOf(S.rate);
    S.rate = order[(i + 1) % order.length];
    try { localStorage.setItem("mw_rate", String(S.rate)); } catch(e){}
    applyRate();
    this.textContent = (S.rate === 1 ? "1.0" : String(S.rate)) + "x";
    toast("재생 속도 " + this.textContent);
  };
  $("fBack15").onclick = function(){ if (S.videoMode && ytReady()){ ytSeek(Math.max(0, ytTime() - 15)); return; } if (aud.duration) aud.currentTime = Math.max(0, aud.currentTime - 15); };
  $("fFwd15").onclick = function(){ if (S.videoMode && ytReady()){ ytSeek(Math.min(ytDur() || 0, ytTime() + 15)); return; } if (aud.duration) aud.currentTime = Math.min(aud.duration, aud.currentTime + 15); };
  function renderXfade(){ var b = $("fXfade"); if (b) b.textContent = S.xfade ? "크로스페이드 켜짐" : "크로스페이드 꺼짐"; }
  $("fXfade").onclick = function(){
    S.xfade = !S.xfade;
    try { localStorage.setItem("mw_xfade", S.xfade ? "1" : "0"); } catch(e){}
    renderXfade();
    toast(S.xfade ? ("크로스페이드 켜짐 · 곡이 바뀔 때 " + (FADE_MS / 1000) + "초간 겹쳐서 들어요") : "크로스페이드 꺼짐 · 곡이 바로 바뀌어요");
  };
  renderXfade();
  /* 수면 타이머 (플레이어에서 바로 고르기): 누를 때마다 끄기 → 10분 → 20분 → 30분 → 60분 */
  var SLEEP_CYCLE = ["off", "10", "20", "30", "60"];
  function updateSleepBtn(){
    var b = $("fSleep");
    if (!b) return;
    var m = S.sleep.mode;
    b.textContent = (!m || m === "off") ? "수면" : (m === "end" ? "수면 · 곡 끝" : "수면 " + m + "분");
    b.classList.toggle("on", !!(m && m !== "off"));
  }

/* kr2 swipe v8 — 커버 좌우 스와이프로 이전/다음 곡 (2026-12-15)
   커버 <img> 의 네이티브 드래그가 pointer 이벤트를 끊어서 dragstart 를 막는다. */
(function(){
  var art = document.getElementById("fArt");
  if (!art || art.__kr2swipe8) return;
  art.__kr2swipe8 = true;

  var TH = 44;         /* 이만큼 밀면 곡 넘김(px) */
  var VEL = 0.30;      /* 짧게 튕겨도 넘어가는 속도(px/ms) */
  var sx = 0, sy = 0, st = 0, dx = 0;
  var active = false, horiz = false;

  /* 네이티브 이미지 드래그 차단 — 이게 pointer 이벤트를 끊던 주범 */
  art.addEventListener("dragstart", function(e){ e.preventDefault(); return false; });
  art.addEventListener("selectstart", function(e){ e.preventDefault(); return false; });
  function killDrag(){
    var im = art.querySelector("img");
    if (im){ im.setAttribute("draggable","false"); im.style.webkitUserDrag = "none"; }
  }
  killDrag();
  new MutationObserver(killDrag).observe(art, {childList:true});

  function callNext(){ var b=document.getElementById("fNext"); if (b) b.click(); }
  function callPrev(){ var b=document.getElementById("fPrev"); if (b) b.click(); }

  function paint(d){
    var lim = art.offsetWidth * 0.34;
    var c = Math.max(-lim, Math.min(lim, d));
    art.style.transform = "translateX(" + (c * 0.6) + "px) scale(.982)";
    art.style.opacity = String(1 - Math.min(.26, Math.abs(c) / (lim * 4)));
  }
  function reset(anim){
    art.style.transition = anim ? "transform .26s cubic-bezier(.22,1,.36,1), opacity .26s ease" : "none";
    art.style.transform = ""; art.style.opacity = "";
    if (anim) setTimeout(function(){ art.style.transition = ""; }, 330);
  }

  function start(x, y){
    active = true; horiz = false;
    sx = x; sy = y; st = Date.now(); dx = 0;
    art.style.transition = "none";
  }
  function moveTo(x, y){
    if (!active) return;
    var mx = x - sx, my = y - sy;
    if (!horiz && Math.abs(mx) > Math.abs(my) + 4) horiz = true;
    if (!horiz && Math.abs(my) > 12){ active = false; reset(false); return; }  /* 세로 = 스크롤 */
    dx = mx;
    if (horiz) paint(dx);
  }
  function finish(x, y){
    if (!active) return;
    active = false;
    if (typeof x === "number") dx = x - sx;
    var dt = Math.max(1, Date.now() - st);
    var v = Math.abs(dx) / dt;
    var wasHoriz = horiz;
    reset(true);
    if (!wasHoriz) return;
    if (dx <= -TH || (dx < -20 && v > VEL)) callNext();
    else if (dx >= TH || (dx > 20 && v > VEL)) callPrev();
  }

  /* Pointer */
  art.addEventListener("pointerdown", function(e){
    if (e.pointerType === "mouse" && e.button !== 0) return;
    start(e.clientX, e.clientY);
  });
  document.addEventListener("pointermove", function(e){
    if (active) moveTo(e.clientX, e.clientY);
  }, {passive:true});
  document.addEventListener("pointerup", function(e){ finish(e.clientX, e.clientY); });
  document.addEventListener("pointercancel", function(){ if(active){ active=false; reset(true);} });

  /* Touch 폴백 */
  art.addEventListener("touchstart", function(e){
    if (e.touches.length !== 1) return;
    start(e.touches[0].clientX, e.touches[0].clientY);
  }, {passive:true});
  document.addEventListener("touchmove", function(e){
    if (!active || e.touches.length !== 1) return;
    moveTo(e.touches[0].clientX, e.touches[0].clientY);
    if (horiz && e.cancelable) e.preventDefault();
  }, {passive:false});
  document.addEventListener("touchend", function(e){
    if (!active) return;
    var t = e.changedTouches && e.changedTouches[0];
    finish(t ? t.clientX : undefined, t ? t.clientY : undefined);
  }, {passive:true});
  document.addEventListener("touchcancel", function(){ if(active){ active=false; reset(true);} }, {passive:true});

  /* 처음 열 때 한 번 스와이프 안내 */
  var hinted = false;
  function hint(){
    if (hinted) return; hinted = true;
    art.classList.add("kr2-swipe-hint");
    setTimeout(function(){ art.classList.remove("kr2-swipe-hint"); }, 5400);
  }
  var full = document.getElementById("full");
  if (full){
    new MutationObserver(function(){
      if (full.classList.contains("open")) setTimeout(hint, 900);
    }).observe(full, {attributes:true, attributeFilter:["class"]});
    if (full.classList.contains("open")) setTimeout(hint, 900);
  }
})();


/* kr2 cover fallback: 멜론/외부 커버가 404 면 유튜브 썸네일 → 이니셜 타일로 넘어간다 */
(function(){
  if (window.__kr2CoverFb) return; window.__kr2CoverFb = 1;
  document.addEventListener("error", function(e){
    var img = e.target;
    if (!img || img.tagName !== "IMG") return;
    var step = img.getAttribute("data-kr2fb") || "0";
    if (step === "2") return;
    var src = img.currentSrc || img.src || "";
    var m = src.match(/\/vi\/([A-Za-z0-9_-]{11})\//);
    if (step === "0"){
      img.setAttribute("data-kr2fb", "1");
      if (m){ img.src = "https://i.ytimg.com/vi/" + m[1] + "/mqdefault.jpg"; return; }
      try {
        var rowEl = img.closest && img.closest(".row");
        var rid = rowEl && rowEl.getAttribute("data-id");
        var trk = (rid && typeof findTrack === "function") ? findTrack(rid) : null;
        var fb = trk && typeof _resolveLocalCover === "function" ? _resolveLocalCover(trk) : "";
        if (fb && fb !== src){ img.src = fb; return; }
      } catch(err){}
    }
    /* 마지막: 곡 제목 첫 글자 타일 */
    img.setAttribute("data-kr2fb", "2");
    var host = img.parentElement;
    if (!host) return;
    var t = (window.S && S.cur && (S.cur.title || S.cur.name)) || "";
    var ch = String(t).replace(/^[\[\s\u266a\u266b]+/, "").charAt(0) || "\u266a";
    var hue = 0;
    try { hue = hueOf(S.cur || {}) || 0; } catch(err){}
    host.style.background = "linear-gradient(140deg,hsl(" + hue + ",42%,47%),hsl(" + ((hue+16)%360) + ",36%,29%))";
    img.remove();
    if (!host.querySelector(".kr2-fb-ch")){
      var d = document.createElement("span");
      d.className = "kr2-fb-ch";
      d.textContent = ch.toUpperCase();
      d.style.cssText = "display:grid;place-items:center;width:100%;height:100%;color:#fff;font-weight:800;font-size:38%;text-shadow:0 1px 3px rgba(0,0,0,.4)";
      host.appendChild(d);
    }
  }, true);
})();



  /* 261219-ARTAB1: 대표곡별 공식·방송 무대 연동 */
  function artNorm(v){ return String(v||"").toLowerCase().replace(/[^a-z0-9가-힣]+/g,""); }
  function artStageOk(t){
    if(!t || !t.official) return false;
    var hay=String(t.video_type||"")+" "+String(t.kind||"")+" "+String(t.raw_title||t.title||"");
    if(/직캠|팬캠|fancam|개인|재업로드/i.test(hay)) return false;
    return true;
  }
  function artArtistStages(p){
    var pool=(S.stageCatalog&&S.stageCatalog.length)?S.stageCatalog:((typeof videoPool==="function")?videoPool():[]);
    var names=[p.name,p.koreanName,p.query].filter(Boolean).map(artNorm).filter(function(x){return x.length>1;});
    var seen={}, out=[];
    pool.forEach(function(t){
      if(!artStageOk(t)) return;
      var vid=String(t.videoId||t.video_id||t.id||""); if(!vid||seen[vid]) return;
      var hay=artNorm((t.artist||"")+" "+((t.artist_tags||[]).join(" "))+" "+(t.raw_title||""));
      if(!names.some(function(n){return hay.indexOf(n)>=0;})) return;
      seen[vid]=1; out.push(t);
    });
    out.sort(function(a,b){return (+b.views||0)-(+a.views||0);});
    return out;
  }
  function artistStageGroups(p, songs){
    var stages=artArtistStages(p);
    return (songs||[]).map(function(sg){
      var key=artNorm(cleanTitle(sg.title)||sg.title);
      var list=key?stages.filter(function(t){
        var sk=artNorm(t.song||cleanTitle(t.title)||t.title);
        return sk && (sk===key || (key.length>=3 && sk.length>=3 && (sk.indexOf(key)>=0 || key.indexOf(sk)>=0)));
      }):[];
      return {song:sg, stages:list.slice(0,6), total:list.length};
    });
  }
  function artStageRow(t){
    var d=(typeof videoDisplay==="function")?videoDisplay(t):{song:t.song||t.title,artistKo:t.artist||""};
    var sub=[(t.program_tags||[]).join("·")||t.video_type||"공식 무대", t.channel||"", t.views?"조회수 "+fmtViews(t.views):""].filter(Boolean).join(" · ");
    var th=t.thumb||t.thumbnail||"";
    return '<div class="row" data-act="artist-stage-play" data-id="'+esc(String(t.id||("yt:"+(t.videoId||t.video_id||""))))+'" role="button" tabindex="0" style="cursor:pointer">' +
      '<div class="thumb">'+(th?'<img loading="lazy" src="'+esc(th)+'" alt="">':IC.note)+'</div>' +
      '<div class="meta"><div class="title">'+esc(d.song||t.title)+'<span class="offc">공식</span></div><div class="sub">'+esc(sub)+'</div></div>' +
      '<div class="acts"><button class="pbtn play" data-act="artist-stage-play" data-id="'+esc(String(t.id||("yt:"+(t.videoId||t.video_id||""))))+'" title="무대 재생">'+IC.play+'</button></div></div>';
  }
  function artistSongStagesHtml(g){
    if(!g||!g.stages.length) return "";
    return '<div style="margin:2px 0 10px 52px;border-left:3px solid var(--line);padding-left:10px">' +
      '<div style="font-size:12px;font-weight:800;color:var(--muted);margin:4px 0">이 곡 무대 '+g.total+'개 · 조회수순</div>' +
      g.stages.slice(0,4).map(artStageRow).join("") + '</div>';
  }
  function artistStagesTabHtml(p, groups){
    var withStages=groups.filter(function(g){return g.stages.length;});
    if(!(S.stageCatalog&&S.stageCatalog.length) && !withStages.length){
      return '<div class="a-sec"><div class="empty"><span class="spin"></span> 무대 영상을 가져오고 있어요.</div></div>';
    }
    if(!withStages.length) return '<div class="a-sec"><div class="empty">대표곡과 이어지는 공식 무대가 아직 없어요.</div></div>';
    return withStages.map(function(g){
      return '<div class="a-sec">'+sectionHead(cleanTitle(g.song.title)||g.song.title, "무대 "+g.total+"개 · 조회수순", "") +
        '<div class="list">'+g.stages.map(artStageRow).join("")+'</div></div>';
    }).join("");
  }
  function ensureArtistStages(){
    if(S.stageCatalogLoaded||S._artistStageLoading) return;
    S._artistStageLoading=true;
    var _asp=null; /* 261221-MD0022B 동기 오류여도 불러오는 중 표시가 풀려요 */
    try{ _asp=fetch(API+"/stage-videos",{cache:"no-store"}); }catch(e){ _asp=Promise.reject(e); }
    Promise.resolve(_asp).then(function(r){return r.json();}).then(function(d){ /* 261221-MD0022B */
      var arr=(d&&Array.isArray(d.videos))?d.videos:[];
      S.stageCatalog=arr.map(function(v){var c=Object.assign({},v);c.videoId=v.video_id||v.videoId||"";if(!c.title)c.title=cleanTitle(c.raw_title)||c.raw_title||"";if(!c.id)c.id=c.videoId?"yt:"+c.videoId:"";return c;});
      S.stageCatalogLoaded=true;S._artistStageLoading=false;
      if(S.artistPage) renderArtistSheet();
    }).catch(function(){S._artistStageLoading=false;});
  }

  /* 261219-TLRC1: 가수 연도별 타임라인 + 같이 보면 좋은 무대 */
  function tlYearOf(v){ var m=String(v||"").match(/(19|20)\d{2}/); return m?+m[0]:0; }
  function tlStageYear(t){ return tlYearOf(t.date||t.release_date||t.year||t.raw_title||t.title); }
  function tlArtistStages(name){
    if(typeof videoPool!=="function"||!name) return [];
    var n=String(name).toLowerCase();
    return videoPool().filter(function(t){
      if(typeof videoPasses==="function" && !videoPasses(t)) return false;
      if(typeof videoKindOf==="function" && videoKindOf(t)!=="stage") return false;
      var hay=((t.artist||"")+" "+(t.raw_title||t.title||"")+" "+((t.artist_tags||[]).join(" "))).toLowerCase();
      return hay.indexOf(n)>=0;
    });
  }
  function artistTimelineHtml(p, songs){
    var years={};
    (p.albums||[]).forEach(function(al){ var y=tlYearOf(al.year); if(y){ years[y]=years[y]||{albums:[],songs:[],stages:[]}; years[y].albums.push(al);} });
    (songs||[]).forEach(function(sg){ var y=tlYearOf(sg.date||sg.release_date); if(y){ years[y]=years[y]||{albums:[],songs:[],stages:[]}; years[y].songs.push(sg);} });
    tlArtistStages(p.name).forEach(function(t){ var y=tlStageYear(t); if(y){ years[y]=years[y]||{albums:[],songs:[],stages:[]}; years[y].stages.push(t);} });
    var ys=Object.keys(years).map(Number).sort(function(a,b){return a-b;});
    if(ys.length<2) return "";
    var sel=S.artistTlYear && years[S.artistTlYear] ? S.artistTlYear : ys[ys.length-1];
    var h='<div class="a-sec" id="artistTimeline">'+sectionHead("연도별 타임라인", ys[0]+"–"+ys[ys.length-1]+" · "+ys.length+"개 연도","")+
      '<div style="display:flex;gap:6px;overflow-x:auto;padding:4px 2px 10px;-webkit-overflow-scrolling:touch">'+
      ys.map(function(y){ var c=years[y]; var cnt=c.albums.length+c.songs.length+c.stages.length;
        return '<button class="chip'+(y===sel?" on":"")+'" data-act="tl-year" data-year="'+y+'" style="flex:0 0 auto">'+y+'<small style="opacity:.7"> '+cnt+'</small></button>'; }).join("")+'</div>';
    var c=years[sel];
    h+='<div style="font-weight:800;margin:2px 0 8px">'+sel+'년</div>';
    if(c.albums.length) h+='<div class="album-grid">'+c.albums.map(function(al){
      return '<button class="album-card" data-act="artist-album" data-id="'+esc(al.id)+'">'+
        (al.thumb?'<img loading="lazy" src="'+esc(al.thumb)+'" alt="">':'<div style="aspect-ratio:1;background:var(--line);border-radius:10px"></div>')+
        '<span class="al-t">'+esc(al.title)+'</span><span class="al-y">'+esc(al.type||"앨범")+' · '+sel+'</span></button>'; }).join("")+'</div>';
    if(c.songs.length) h+='<div class="list">'+c.songs.map(artistSongRow).join("")+'</div>';
    if(c.stages.length) h+='<div style="font-weight:700;margin:10px 0 6px">무대 영상 '+c.stages.length+'개</div><div class="list">'+
      c.stages.slice(0,10).map(function(t){ var d=(typeof videoDisplay==="function")?videoDisplay(t):{song:t.title,artistKo:t.artist||""};
        return '<div class="row"><div class="meta"><div class="title">'+esc(d.song)+'</div><div class="sub">'+esc(d.artistKo||"")+'</div></div>'+
        '<div class="acts"><button class="pbtn play" data-act="tl-stage-play" data-id="'+esc(String(t.id||""))+'" title="재생">'+IC.play+'</button></div></div>'; }).join("")+'</div>';
    return h+'</div>';
  }
  function recoNorm(s){ return String(s||"").toLowerCase().replace(/[^0-9a-z가-힣]+/g,"");}
function recoBadSong(s,t){
var x=String(s||"").trim();
if(!x) return true;
if(/^\[?\s*(단독샷캠|최애직캠|입덕직캠|안방1열\s*직캠|직캠|풀캠|페이스캠|교차편집|공식\s*뮤직비디오|방송\s*공연|공연\s*영상|공식\s*무대)\s*(4k|8k)?\s*\]?$/i.test(x)) return true;
if(/^(MBC|KBS|SBS|Mnet|JTBC|tvN)\s*\d{6}\s*(방송)?$/i.test(x)) return true;
var a=recoNorm(t&&t.artist);
if(a && recoNorm(x)===a) return true;
return false;
}
function recoCleanCandidate(s,t,artist){
var x=String(s||"").trim();
x=x.replace(/^(\s*\[[^\]]*\])+\s*/,"").replace(/^(\s*]*】)+\s*/,"");
x=x.split("|")[0].trim();
x=x.replace(/\s*,\s*(MBC|KBS|SBS|Mnet|JTBC|tvN).*$/i,"");
x=x.replace(/\s+(EP\.?\s*\d+|#\S+).*$/i,"").trim();
var parts=x.split(/\s+[-–—]\s+/);
if(parts.length>1){
var first=recoNorm(parts[0]), last=recoNorm(parts[parts.length-1]);
var an=recoNorm(artist||(t&&t.artist));
if(an && (first.indexOf(an)>=0 || /nmixx|엔믹스/.test(parts[0].toLowerCase()))) x=parts.slice(1).join(" - ");
else if(an && last.indexOf(an)>=0) x=parts.slice(0,-1).join(" - ");
}
x=x.replace(/\s*\((?:NMIXX|엔믹스)\s*-\s*[^)]*\)\s*$/i,"").trim();
x=x.replace(/^[\[\(\s]+/,"").replace(/[\]\)\s]+$/,"").trim();
return x;
}
function recoSongOf(t,d){
var raw=String((t&&(t.raw_title||t.title))||"");
var q=raw.match(/['‘’“”]([^'‘’“”]{1,80})['‘’“”]/);
var artist=(d&&d.artistKo)||(t&&t.artist)||"";
var cands=[d&&d.song, q&&q[1], t&&t.song, t&&t.title];
for(var i=0;i<cands.length;i++){
var x=recoCleanCandidate(cands[i],t,artist);
if(x && x.length<=70 &&!recoBadSong(x,t)) return x;
}
return "제목 확인 필요";
}
function recoFormatOf(t){
var hay=String((t&&(t.raw_title||t.title))||"")+" "+String((t&&t.video_type)||"");
var pats=[[/단독샷캠|ONE\s*TAKE\s*STAGE/i,"단독샷캠"],[/#?최애직캠/i,"최애직캠"],[/입덕직캠/i,"입덕직캠"],[/안방1열\s*직캠/i,"안방1열 직캠"],[/페이스캠|FaceCam/i,"페이스캠"],[/풀캠|FullCam|Full\s*Stage\s*Cam/i,"풀캠"],[/교차편집/i,"교차편집"],[/공식\s*뮤직비디오|official\s*(music\s*)?video|official\s*mv/i,"공식 뮤직비디오"],[/직캠|FanCam|Fancam/i,"직캠"],[/방송\s*공연/i,"방송 공연"],[/공식\s*무대/i,"공식 무대"],[/공연\s*영상|무대/i,"공연 영상"]];
for(var i=0;i<pats.length;i++) if(pats[i][0].test(hay)) return pats[i][1];
return String((t&&t.video_type)||"공연 영상");
}
function recoDateOf(t){
var raw=String((t&&(t.raw_title||t.title))||"");
var m=raw.match(/(20\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})/);
if(m) return m[1]+"."+("0"+m[2]).slice(-2)+"."+("0"+m[3]).slice(-2);
m=raw.match(/(?:MBC|KBS|SBS|Mnet|JTBC|tvN)?\s*(\d{2})(\d{2})(\d{2})(?:\s*방송|\b)/i);
if(m && +m[2]>=1 && +m[2]<=12 && +m[3]>=1 && +m[3]<=31) return "20"+m[1]+"."+m[2]+"."+m[3];
return "";
}
function recoSourceTags(t,d){
var tags=[];
function add(x){ x=String(x||"").trim(); if(x && tags.indexOf(x)<0) tags.push(x);}
var prog=(typeof videoProgramOf==="function")?videoProgramOf(t):"";
if(!prog && t && Array.isArray(t.program_tags) && t.program_tags.length) prog=t.program_tags[0];
add(prog);
add((d&&d.channelKo)||(t&&t.channel));
add(recoFormatOf(t));
add(recoDateOf(t));
if(!tags.length) add((t&&t.video_type)||"공연 영상");
return tags.slice(0,4);
}
function recoStages(){
var cur=S.cur; if(!cur||typeof videoPool!=="function") return [];
var prog=(typeof videoProgramOf==="function")?videoProgramOf(cur):"";
var season=(typeof videoSeasonOf==="function")?videoSeasonOf(cur):"";
var artist=String(cur.artist||"").toLowerCase();
var curVid=String(cur.videoId||cur.video_id||"");
var out=[];
videoPool().forEach(function(t){
if(typeof videoPasses==="function" &&!videoPasses(t)) return;
if(typeof videoKindOf==="function" && videoKindOf(t)!=="stage") return;
if(curVid && String(t.videoId||t.video_id||"")===curVid) return;
if(String(t.id||"")===String(cur.id||"")) return;
var score=0, why=[];
var tp=(typeof videoProgramOf==="function")?videoProgramOf(t):"";
var ts=(typeof videoSeasonOf==="function")?videoSeasonOf(t):"";
if(prog && tp===prog && season && ts===season){ score+=3; why.push("같은 시즌");}
else if(prog && tp===prog){ score+=1; why.push("같은 프로그램");}
var hay=((t.artist||"")+" "+(t.raw_title||t.title||"")).toLowerCase();
if(artist && artist.length>1 && hay.indexOf(artist)>=0){ score+=2; why.push("같은 가수");}
if(prog && tp===prog && /결승/.test(String(t.raw_title||t.title||""))){ score+=2; why.push("결승 무대");}
if(score>0) out.push({t:t,score:score,why:why.join(" · ")});
});
out.sort(function(a,b){ return b.score-a.score || ((typeof videoViews==="function"?videoViews(b.t):0)-(typeof videoViews==="function"?videoViews(a.t):0));});
return out.slice(0,36);
}
function recoGroups(list){
var groups=[], byKey={};
(list||[]).forEach(function(x){
var d=(typeof videoDisplay==="function")?videoDisplay(x.t):{song:x.t.title,artistKo:x.t.artist||"",channelKo:x.t.channel||""};
var song=recoSongOf(x.t,d);
var artist=d.artistKo||x.t.artist||"";
var key=recoNorm(artist)+"|"+recoNorm(song);
if(!byKey[key]){ byKey[key]={song:song,artist:artist,why:[],items:[]}; groups.push(byKey[key]);}
var g=byKey[key];
String(x.why||"").split(" · ").forEach(function(w){ if(w && g.why.indexOf(w)<0) g.why.push(w);});
if(g.items.length<6) g.items.push({x:x,d:d,tags:recoSourceTags(x.t,d)});
});
return groups.slice(0,12);
}
function openRecoSheet(){
if(!S.stageCatalogLoaded && typeof ensureArtistStages==="function"){
ensureArtistStages();
if(!S._recoWait){ S._recoWait=setInterval(function(){ if(S.stageCatalogLoaded){ clearInterval(S._recoWait); S._recoWait=null; var e=document.getElementById("recoSheet"); if(e&&e.classList.contains("open")) openRecoSheet(); } },300); setTimeout(function(){ if(S._recoWait){clearInterval(S._recoWait);S._recoWait=null;} },6000); }
}
var groups=recoGroups(recoStages());
var flat=[]; groups.forEach(function(g){ g.items.forEach(function(it){ it.idx=flat.length; flat.push(it.x.t);});});
S._recoList=flat;
var h='<div class="vid-sheet-head"><b>같이 보면 좋은 무대</b><button class="mini-btn" data-act="reco-close">닫기</button></div>';
if(!groups.length) h+='<div class="empty">이어서 볼 무대를 아직 찾지 못했어요.</div>';
groups.forEach(function(g){
h+='<div style="padding:12px 0 4px;border-top:1px solid var(--line)"><b style="display:block;font-size:16px;line-height:1.3">'+esc(g.song)+'</b>'+
'<span style="display:block;margin-top:2px;font-size:13px;color:var(--muted)">'+esc([g.artist,g.why.join(" · "),"영상 "+g.items.length+"개"].filter(Boolean).join(" · "))+'</span>';
g.items.forEach(function(it){
var meta=[];
if(typeof videoViews==="function" && videoViews(it.x.t)) meta.push("조회수 "+fmtViews(videoViews(it.x.t)));
if(it.x.t.duration) meta.push(fmt(it.x.t.duration));
h+='<div class="vid-compare-row"><span class="vid-compare-main"><span style="display:flex;flex-wrap:wrap;gap:4px;margin:2px 0">'+
it.tags.map(function(tag){ return '<span style="display:inline-block;padding:2px 7px;border:1px solid var(--line);border-radius:999px;background:transparent;color:inherit;font-size:12px;line-height:1.4">'+esc(tag)+'</span>';}).join("")+'</span>'+
(meta.length?'<span>'+esc(meta.join(" · "))+'</span>':'')+'</span>'+
'<button class="mini-btn hot" data-act="reco-play" data-idx="'+it.idx+'">재생</button></div>';
});
h+='</div>';
});
var el=document.getElementById("recoSheet");
if(!el){ el=document.createElement("div"); el.id="recoSheet"; el.className="vid-sheet"; document.body.appendChild(el);}
el.innerHTML='<div class="vid-sheet-back" data-act="reco-close"></div><div class="vid-sheet-panel" role="dialog" aria-label="같이 보면 좋은 무대">'+h+'</div>';
el.classList.add("open");
}
 document.addEventListener("click", function(e){
    var b=e.target && e.target.closest ? e.target.closest("[data-act]") : null; if(!b) return;
    var act=b.getAttribute("data-act");
    if(act==="artist-tab"){ e.stopPropagation(); S.artistTab=b.getAttribute("data-tab")||"songs"; if(S.artistTab==="stages"||S.artistTab==="songs") ensureArtistStages(); renderArtistSheet(); }
    else if(act==="artist-stage-play"){ e.stopPropagation(); var sid=b.getAttribute("data-id");
      var pool=(S.stageCatalog&&S.stageCatalog.length)?S.stageCatalog:((typeof videoPool==="function")?videoPool():[]);
      var st=pool.filter(function(x){return String(x.id||"")===String(sid);})[0];
      if(st){ playTrack(st, pool.filter(artStageOk)); artistOpenFull(); } }
    else if(act==="tl-year"){ S.artistTlYear=+b.getAttribute("data-year"); renderArtistSheet();
      setTimeout(function(){ var el=document.getElementById("artistTimeline"); if(el) el.scrollIntoView({behavior:"smooth",block:"start"}); },60); }
    else if(act==="tl-stage-play"){ var id=b.getAttribute("data-id");
      var t=(typeof videoPool==="function"?videoPool():[]).filter(function(x){return String(x.id||"")===String(id);})[0];
      if(t){ playTrack(t); artistOpenFull(); } }
    else if(act==="player-reco-go"){ openRecoSheet(); }
    else if(act==="reco-close"){ var el2=document.getElementById("recoSheet"); if(el2) el2.classList.remove("open"); }
    else if(act==="reco-play"){ var _rx=String(b.getAttribute("data-idx")||"").trim(); var _ri2=/^\d+$/.test(_rx)?Number(_rx):-1; var t2=(_ri2>=0)?(S._recoList||[])[_ri2]:null; /* 261221-MD0066A 순번값이 비면 첫 추천이 골라지던 것 — 온전한 숫자 글자일 때만 재생 */
      if(t2){ var el3=document.getElementById("recoSheet"); if(el3) el3.classList.remove("open"); playTrack(t2, S._recoList); } }
  }, true);

/* @@MW-SLICE-END@@ */
