(function(){
  if (window._mwConsumerInit) return;
  window._mwConsumerInit = true;

  // 1. 기기별 고유 ID (mw_uid) 보장
  var uid = "";
  try {
    uid = localStorage.getItem("mw_uid") || "";
    if (!/^u_[A-Za-z0-9_-]{4,60}$/.test(uid)) uid = ""; // 261220-MD2253B 공백·null 같은 깨진 기기번호는 새로 발급
    if (!uid) {
      uid = "u_" + Math.random().toString(36).slice(2, 10) + "_" + Date.now().toString(36);
      localStorage.setItem("mw_uid", uid);
    }
  } catch(e) { uid = "anon"; }
  window.MW_UID = uid;

  // 2. 긴 전주 건너뛰기는 02-lyrics.js(introServerMap + introFirstMap)에서 일체화 처리
  var _preloadedId = "";
  var _audTries = 0; // 261220-MD2024D 늦은 재생 요소 재시도
  function bindAud() {
    var audEl = document.getElementById("aud");
    if (!audEl) { if (_audTries++ < 20) setTimeout(bindAud, 500); return; } _audTries = 0; // 261220-MD2136F 갈린 요소도 다시 붙을 수 있게
    if (audEl.dataset && audEl.dataset.mwConsumerBound) return;
    if (audEl.dataset) audEl.dataset.mwConsumerBound = '1'; // 261220-MD2024D 중복 방지
    // 3. 다음 곡 50% 재생 시 자동 앞부분 프리로드 (버퍼링 제거)
    audEl.addEventListener("timeupdate", function(){
      try {
        if (!audEl.duration || audEl.currentTime / audEl.duration < 0.5) return;
        var S = window.S;
        if (!S || !Array.isArray(S.queue) || !S.queue.length) return; // 261220-MD1920B
        var idx = (typeof S.qidx === "number" && isFinite(S.qidx)) ? Math.floor(S.qidx) : -1; // 261220-MD1920B
        if (idx < 0 || idx >= S.queue.length) return; // 261220-MD2253B 재생 위치가 없으면 첫 곡을 미리받지 않아요
        var nxt = S.queue[idx + 1];
        if (!nxt || typeof nxt !== "object" || Array.isArray(nxt)) return; // 261220-MD2313A
        var _nid = (typeof nxt.id === "string" && nxt.id.trim()) ? nxt.id.trim() : ((typeof nxt.id === "number" && isFinite(nxt.id)) ? String(nxt.id) : ""); // 261220-MD2313A 참거짓·덩어리 번호는 곡 번호가 아니에요
        if (!_nid || _preloadedId === _nid) return; // 261220-MD2313A
        _preloadedId = _nid;
        var url = "/music-app/api/audio/stream?id=" + encodeURIComponent(_nid);
        var _ctl = (window.AbortController ? new AbortController() : null); var _tm = _ctl ? setTimeout(function(){ try { _ctl.abort(); } catch(e){} }, 8000) : null; // 261220-MD2024D 미리받기 시간 제한
        fetch(url, { headers: { Range: "bytes=0-1048575" }, signal: _ctl ? _ctl.signal : undefined }).then(function(r){ if (_tm) clearTimeout(_tm); try{ if(r&&r.body&&typeof r.body.cancel==="function"){ var _cp=r.body.cancel(); if(_cp&&typeof _cp.catch==="function")_cp.catch(function(){}); } }catch(e){} if(!r||!r.ok){ if(_preloadedId===_nid)_preloadedId=""; } /* 261220-MD2313A */ }, /* 261220-MD2119C 실패 응답은 성공으로 굳히지 않아요 */ function(){ if (_tm) clearTimeout(_tm); if (_preloadedId === _nid) _preloadedId = ""; } /* 261220-MD2313A */); // 261220-MD2024D 실패하면 다음 기회에 다시
      } catch(e){}
    });
  }
  bindAud(); // 261220-MD2024D

  // 4. 더보기 -> 이상 신고 원탭 시트 -> 자동 적재
  var _mwLastTrackId = "";
  document.addEventListener("click", function(e){
    var mb = e.target && e.target.closest && e.target.closest('[data-act="menu"]');
    if (mb && mb.dataset && mb.dataset.id) _mwLastTrackId = mb.dataset.id;
  }, true);

  function _mwTxt(v){ return (typeof v === "string" || (typeof v === "number" && isFinite(v))) ? String(v) : ""; } // 261220-MD2313A 무한·NaN은 글자로 찍지 않아요
  function _mwShowToast(msg){
    msg = _mwTxt(msg); // 261220-MD1941D
    if (typeof window.toast === "function") { window.toast(msg); return; }
    var el = document.getElementById("toast");
    if (el) {
      el.textContent = msg;
      el.style.display = "block";
      clearTimeout(_mwShowToast._t);
      _mwShowToast._t = setTimeout(function(){ el.style.display = "none"; }, 2600);
      return;
    }
    var d = document.getElementById("mwToastFallback"); // 261220-MD1941D 토스트 하나만
    if (!d && !document.body){ setTimeout(function(){ _mwShowToast(msg); }, 500); return; } // 261220-MD2048F body 늦으면 다시
    if (!d){ d = document.createElement("div"); d.id = "mwToastFallback"; d.style.cssText = "position:fixed;left:50%;bottom:110px;transform:translateX(-50%);background:rgba(20,20,24,0.92);color:#fff;padding:10px 16px;border-radius:999px;font-size:13.5px;z-index:99999;max-width:88vw;text-align:center;"; document.body.appendChild(d); } // 261220-MD1941D
    d.textContent = msg; // 261220-MD1941D
    clearTimeout(_mwShowToast._ft); _mwShowToast._ft = setTimeout(function(){ d.remove(); }, 2600); // 261220-MD1941D
  }

  var _tmenuTries = 0; // 261220-MD2024D 늦은 메뉴 재시도
  function bindTmenu() {
    var tmenuEl = document.getElementById("tmenu");
    if (!tmenuEl) { if (_tmenuTries++ < 20) setTimeout(bindTmenu, 500); return; } _tmenuTries = 0; // 261220-MD2136F
    if (tmenuEl.dataset && tmenuEl.dataset.mwConsumerBound) return;
    if (tmenuEl.dataset) tmenuEl.dataset.mwConsumerBound = '1'; // 261220-MD2024D 중복 방지
    tmenuEl.addEventListener("click", function(e){
      var rb = e.target && e.target.closest && e.target.closest('[data-mact="report"]');
      if (!rb) return;
      var mt = (document.getElementById("tmenuTitle") && document.getElementById("tmenuTitle").textContent) || "";
      var parts = mt.split(" · ");
      var tid = String(_mwLastTrackId || "unknown"); // 261220-MD1920B
      var ytId = tid.indexOf("yt:") === 0 ? tid.slice(3) : "";
      window._mwReportTrack({
        id: tid,
        title: (parts[0] || "").trim() || tid,
        artist: (parts.slice(1).join(" · ") || "").trim(),
        youtube_id: ytId
      });
    }, true);
  }
  bindTmenu(); // 261220-MD2024D

  try { var _rebT = null; new MutationObserver(function(){ clearTimeout(_rebT); _rebT = setTimeout(function(){ bindAud(); bindTmenu(); }, 500); }).observe(document.documentElement, {childList:true, subtree:true}); } catch(e) {} // 261220-MD2136F 요소가 갈리면 새 요소에 다시 붙어요
  window._mwReportTrack = function(t){
    if (!t || typeof t !== "object" || Array.isArray(t)) return; // 261220-MD1920B
    if (!document.body){ t._mwBodyTries=(t._mwBodyTries||0)+1; if (t._mwBodyTries<20) setTimeout(function(){ window._mwReportTrack(t); }, 500); return; } // 261220-MD2048F body 늦어도 신고 창 붙어요
    var _oldSheet = document.getElementById("mwReportSheet"); if (_oldSheet) { try { document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape"})); } catch(e) {} if (_oldSheet.parentNode) _oldSheet.remove(); if (document.body) document.body.style.overflow = ""; } // 261220-MD2000B 옛 시트 정리
    var reasons = ["음원 이상/다른 곡", "가사·싱크 어긋남", "전주 너무 김", "제목·표지 틀림"];
    var ov = document.createElement("div");
    ov.id = "mwReportSheet";
    var _mwSending = false; /* 261220-MD2000B 중복 전송 잠금 */
    var _mwPrevOverflow = document.body ? document.body.style.overflow : "";
    function _mwCloseSheet(){ /* 261220-MD2000B Esc·스크롤 복원 */
      document.removeEventListener("keydown", _mwSheetKey, true);
      if (document.body) document.body.style.overflow = _mwPrevOverflow;
      ov.remove();
    }
    function _mwSheetKey(e){ if (e.key === "Escape" || e.key === "Esc") { e.preventDefault(); _mwCloseSheet(); } }
    document.addEventListener("keydown", _mwSheetKey, true);
    if (document.body) document.body.style.overflow = "hidden";
    ov.style.cssText = "position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,0.62);display:flex;align-items:flex-end;justify-content:center;padding:16px;";
    var box = document.createElement("div");
    box.style.cssText = "width:100%;max-width:420px;background:#1c1c20;color:#fff;border-radius:18px;padding:18px;border:1px solid rgba(255,255,255,0.12);";
    var h = document.createElement("div");
    h.style.cssText = "font-weight:700;font-size:16px;margin-bottom:6px;";
    h.textContent = "어떤 점이 이상한가요?";
    var sub = document.createElement("div");
    sub.style.cssText = "font-size:13px;opacity:0.7;margin-bottom:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;";
    sub.textContent = _mwTxt(t.title) + (_mwTxt(t.artist) ? " · " + _mwTxt(t.artist) : ""); // 261220-MD1941D
    var memoIn = document.createElement("input");
    memoIn.type = "text";
    memoIn.id = "mwReportMemo";
    memoIn.maxLength = 120;
    memoIn.placeholder = "짧은 메모 (선택, 예: 30초부터 끊겨요)";
    memoIn.style.cssText = "width:100%;box-sizing:border-box;padding:10px 12px;margin-bottom:12px;border-radius:10px;border:1px solid rgba(255,255,255,0.16);background:rgba(255,255,255,0.06);color:#fff;font-size:13px;outline:none;";
    box.appendChild(h);
    box.appendChild(sub);
    box.appendChild(memoIn);
    reasons.forEach(function(rsn){
      var b = document.createElement("button");
      b.type = "button";
      b.textContent = rsn;
      b.style.cssText = "display:block;width:100%;text-align:left;padding:12px 14px;margin-bottom:8px;border-radius:12px;border:none;background:rgba(255,255,255,0.08);color:#fff;font-size:14px;cursor:pointer;";
      b.onclick = function(){
        if (_mwSending) return; _mwSending = true; /* 261220-MD2000B */
        var note = (memoIn.value || "").trim();
        var yt = _mwTxt(t.youtube_id) || _mwTxt(t.videoId) || _mwTxt(t.video_id); // 261220-MD1941D
        var _rctl = (window.AbortController ? new AbortController() : null); var _rtm = _rctl ? setTimeout(function(){ try { _rctl.abort(); } catch(e){} }, 8000) : null; // 261220-MD2024D 신고 전송 시간 제한
        fetch("/music-app/api/report", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: _rctl ? _rctl.signal : undefined,
          body: JSON.stringify({ track_id: _mwTxt(t.id), title: _mwTxt(t.title), artist: _mwTxt(t.artist), youtube_id: yt, reason: rsn, note: note, uid: uid }) // 261220-MD1941D
        }).then(function(r){
          if (_rtm) clearTimeout(_rtm); // 261220-MD2024D
          if (!r.ok) throw new Error("http_" + r.status);
          try { if (typeof window.mwOnReported === "function") window.mwOnReported(t); } catch(e2){}
          _mwShowToast("알려주셔서 감사해요! 확인 후 바로 다듬어 둘게요.");
        }).catch(function(){
          if (_rtm) clearTimeout(_rtm); // 261220-MD2024D
          _mwShowToast("신고 전송에 실패했어요");
        });
        _mwCloseSheet(); /* 261220-MD2000B */
      };
      box.appendChild(b);
    });
    var cl = document.createElement("button");
    cl.type = "button";
    cl.textContent = "닫기";
    cl.style.cssText = "display:block;width:100%;padding:11px;border-radius:12px;border:none;background:transparent;color:rgba(255,255,255,0.6);font-size:14px;cursor:pointer;";
    cl.onclick = function(){ _mwCloseSheet(); }; /* 261220-MD2000B */
    box.appendChild(cl);
    ov.onclick = function(e){ if (e.target === ov) _mwCloseSheet(); }; /* 261220-MD2000B */
    ov.appendChild(box);
    document.body.appendChild(ov);
  };
})();
/* 261220-MD1920B */
/* 261220-MD1941D */
