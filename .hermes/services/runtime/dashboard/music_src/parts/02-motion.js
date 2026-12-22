/* music_src/parts/02-motion.js — MUSIC-003
   4대 프리셋 선택 카드 + 5대 결함 수정(중복 제목·언더바 정리 / 커버 매칭 / 접기 겹침 / 배지 정리 / 하단 여백).
   ■ 롤백: window.MUSIC_PRO_UI_V1 = 0 이면 아무것도 하지 않는다(속성도 안 붙임). */
(function(){
  "use strict";
  if (window.MUSIC_PRO_UI_V1 === 0) return;
  var KEY = "mw_music_preset";
  var DEF = "studio-dark";
  var PRESETS = [
    { id:"apple-glass", name:"애플 글래스", desc:"앰비언트 유리 블러 · 둥근 카드", sw:"linear-gradient(160deg,#1b2430,#0f1115 60%,#ff4f6e)" },
    { id:"warm-ivory", name:"웜 아이보리", desc:"종이 질감 에디토리얼 · 차분한 페이드", sw:"linear-gradient(160deg,#fbfaf7,#e9e2d2 70%,#a04a22)" },
    { id:"studio-dark", name:"스튜디오 다크", desc:"고대비 다크 · 네온 포인트 · 날렵한 스냅", sw:"linear-gradient(160deg,#0c0d10,#14161b 60%,#22c55e)" },
    { id:"retro-vinyl", name:"레트로 바이닐", desc:"크림·월넛 · 회전 LP · 묵직한 관성", sw:"linear-gradient(160deg,#1c1815,#28221d 60%,#d98b3c)" }
  ];
  function cur(){ try{ var v=localStorage.getItem(KEY); if(v && PRESETS.some(function(p){return p.id===v;})) return v; }catch(e){} return DEF; }
  function apply(id){
    try{ document.documentElement.setAttribute("data-music-theme", id); }catch(e){}
    try{ localStorage.setItem(KEY, id); }catch(e){}
  }
  apply(cur());

  /* ── 앰비언트 글로우 레이어 ───────────────────────────── */
  function ambient(){
    if (document.querySelector(".mw-ambient-bg")) return;
    var d = document.createElement("div");
    d.className = "mw-ambient-bg"; d.setAttribute("aria-hidden","true");
    document.body.insertBefore(d, document.body.firstChild);
  }

  /* ── 미니플레이어 이퀄라이저 막대 ─────────────────────── */
  function eqBars(){
    var mini = document.querySelector(".mini");
    if (!mini || mini.querySelector(".mw-eq")) return;
    var w = document.createElement("span");
    w.className = "mw-eq"; w.setAttribute("aria-hidden","true");
    w.innerHTML = "<span></span><span></span><span></span>";
    mini.insertBefore(w, mini.firstChild);
    var aud = document.querySelector("audio");
    if (aud && !aud.__mwEqBound){
      aud.__mwEqBound = true;
      var sync = function(){ mini.classList.toggle("mw-paused", aud.paused); };
      aud.addEventListener("play", sync); aud.addEventListener("pause", sync);
      sync();
    }
  }

  /* ── 결함1: 목록 안 같은 곡 중복 제거 + 언더바 날것 파일명 정리 ── */
  function normKey(s){
    return String(s||"").toLowerCase().replace(/[^a-z0-9가-힣]+/g," ").replace(/\s+/g," ").replace(/^\s+|\s+$/g,"");
  }
  function cleanUnderscore(el){
    var t = el.textContent || "";
    if (t.indexOf("_") < 0 || t.length > 90) return;
    if (/^[A-Za-z0-9_-]{11}\.m4a$/.test(t)) return; /* 파일 이름 자체는 건드리지 않음 */
    var parts = t.split("_").map(function(x){ return x.trim(); }).filter(Boolean);
    if (parts.length < 2 || parts.length > 3) return;
    var out = parts.length === 2 ? (parts[0] + " - " + parts[1]) : (parts[0] + " - " + parts.slice(1).join(" "));
    el.textContent = out;
  }
  function dedupeLists(){
    var lists = document.querySelectorAll("#view .list");
    for (var i=0;i<lists.length;i++){
      var rows = lists[i].querySelectorAll(":scope > .row");
      var seen = {};
      for (var j=0;j<rows.length;j++){
        var row = rows[j];
        var ti = row.querySelector(".title"), su = row.querySelector(".sub");
        if (ti) cleanUnderscore(ti);
        var k = normKey(ti ? ti.textContent : "") + "|" + normKey(su ? su.textContent.split("·")[0] : "");
        if (!ti || !k || k === "|") continue;
        if (seen[k]){ row.parentNode.removeChild(row); continue; }
        seen[k] = 1;
      }
    }
  }

  /* ── 결함2: 차트·추천 1위 커버 매칭(회색 음표 폴백 제거) ──
     화면에 이미 있는 같은 곡의 앨범 사진을 모아 두고, 사진이 없는 행에 채운다. */
  function coverMap(){
    var map = {};
    var rows = document.querySelectorAll("#view .row");
    for (var i=0;i<rows.length;i++){
      var img = rows[i].querySelector(".thumb img");
      if (!img || !img.getAttribute("src")) continue;
      var ti = rows[i].querySelector(".title"), su = rows[i].querySelector(".sub");
      var k = normKey(ti ? ti.textContent : "");
      if (k && !map[k]) map[k] = img.getAttribute("src");
    }
    return map;
  }
  function fillCovers(){
    var map = coverMap();
    var rows = document.querySelectorAll("#view .row");
    for (var i=0;i<rows.length;i++){
      var th = rows[i].querySelector(".thumb");
      if (!th || th.querySelector("img")) continue;
      var ti = rows[i].querySelector(".title");
      var k = normKey(ti ? ti.textContent : "");
      if (!k || !map[k]) continue;
      var im = document.createElement("img");
      im.loading = "lazy"; im.alt = ""; im.src = map[k];
      th.innerHTML = ""; th.appendChild(im);
    }
  }

  /* ── 결함4/5: 행마다 등장 순번(--i) 부여 → Staggered ──────── */
  function stagger(){
    var rows = document.querySelectorAll("#view .list > .row");
    for (var i=0;i<rows.length && i<18;i++){
      if (rows[i].classList.contains("mw-stagger")) continue;
      rows[i].style.setProperty("--i", String(i % 10));
      rows[i].classList.add("mw-stagger");
    }
  }

  /* ── 프리셋 선택 카드(설정 화면) ─────────────────────────── */
  function presetSection(){
    var page = document.querySelector(".set-page");
    if (!page || page.querySelector(".mw-preset-grid")) return;
    var sec = document.createElement("div");
    sec.className = "set-sec"; sec.textContent = "디자인";
    var card = document.createElement("div");
    card.className = "set-card";
    var head = document.createElement("div");
    head.className = "set-prow";
    head.innerHTML = '<span>음악 앱 디자인<span class="sub">질감·곡률·모션까지 프리셋마다 달라져요</span></span>';
    var grid = document.createElement("div");
    grid.className = "mw-preset-grid";
    var now = cur();
    PRESETS.forEach(function(p){
      var b = document.createElement("button");
      b.type = "button"; b.className = "mw-preset-card" + (p.id===now ? " on" : "");
      b.setAttribute("data-mw-preset", p.id);
      b.innerHTML = '<span class="mw-preset-sw" style="background:' + p.sw + '"></span><b>' + p.name + '</b><span>' + p.desc + '</span>';
      b.addEventListener("click", function(ev){
        ev.preventDefault(); ev.stopPropagation();
        apply(p.id);
        grid.querySelectorAll(".mw-preset-card").forEach(function(x){ x.classList.remove("on"); });
        b.classList.add("on");
        try { if (typeof toast === "function") toast("디자인: " + p.name); } catch(e){}
      });
      grid.appendChild(b);
    });
    card.appendChild(head); card.appendChild(grid);
    var anchor = page.querySelector(".set-sec");
    if (anchor) page.insertBefore(card, anchor), page.insertBefore(sec, card);
    else { page.appendChild(sec); page.appendChild(card); }
  }


  /* ── MUSIC-002: 커버 색 앰비언트 동기화 + 가사 포커스 + 스프링 시트 ── */
  function motionStyle(){
    if (document.getElementById("mw-motion002")) return;
    var st = document.createElement("style"); st.id = "mw-motion002";
    st.textContent =
      ".f-lyr-body .lyr-line{transition:opacity .3s ease,transform .38s cubic-bezier(.22,1,.36,1);transform-origin:left center;}" +
      "html body #full .f-lyr-body .lyr-line.on{transform:scale(1.06)!important;}" +
      "@keyframes mwSheetIn{from{opacity:.4;transform:translate3d(0,26px,0) scale(.985);}to{opacity:1;transform:translate3d(0,0,0) scale(1);}}" +
      "#full.mw-sheet-in{animation:mwSheetIn .42s cubic-bezier(.34,1.3,.64,1) both;}" +
      "@media (prefers-reduced-motion: reduce){.f-lyr-body .lyr-line{transition:none;}#full.mw-sheet-in{animation:none;}}";
    document.head.appendChild(st);
  }
  var lastAmbient = "";
  function coverAmbient(){
    /* 01-player 오로라가 뽑은 커버 색(--ft1)을 앰비언트 글로우에 동기화.
       없으면 인라인 값을 지워 프리셋 색으로 폴백한다(CORS 실패 포함). */
    var full = document.getElementById("full");
    var c = full ? (full.style.getPropertyValue("--ft1") || "").trim() : "";
    if (c === lastAmbient) return;
    lastAmbient = c;
    if (c) document.documentElement.style.setProperty("--m-ambient", c);
    else document.documentElement.style.removeProperty("--m-ambient");
  }
  function sheetSpring(){
    var full = document.getElementById("full");
    if (!full || full.__mwSheetObs) return;
    full.__mwSheetObs = true;
    var wasOpen = false;
    new MutationObserver(function(){
      var open = full.style.display !== "none" && full.offsetParent !== null;
      if (open && !wasOpen){
        full.classList.remove("mw-sheet-in");
        void full.offsetWidth;
        full.classList.add("mw-sheet-in");
      }
      wasOpen = open;
    }).observe(full, { attributes:true, attributeFilter:["style","class"] });
  }

  var t = null;
  function pass(){
    ambient(); motionStyle(); coverAmbient(); sheetSpring(); eqBars(); dedupeLists(); fillCovers(); stagger(); presetSection();
  }
  function queue(){ clearTimeout(t); t = setTimeout(pass, 150); }
  function boot(){
    pass();
    var view = document.getElementById("view");
    if (view && !view.__mwMotionObs){
      view.__mwMotionObs = true;
      new MutationObserver(queue).observe(view, { childList:true, subtree:true });
    }
    document.addEventListener("click", function(){ setTimeout(queue, 60); }, true);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
