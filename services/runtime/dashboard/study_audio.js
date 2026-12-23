/* 공부방 집중 사운드 — study.html 안 플래너 탭에 스스로 붙는 사운드 카드.
 *
 *  · 실제 <audio> 하나 + Media Session(잠금화면·이어폰 제어)
 *  · 기본 4종(빗소리·클래식 피아노·로파이·모닥불) 그대로
 *  · 멜론 일간 차트(1~100위)와 유튜브 검색으로 듣고 싶은 곡 바로 재생
 *  · 검색은 끊기면 한 번 더, 그래도 안 되면 화면에서 다시 누를 수 있게
 *  · 큐·셔플·한 곡/전체 반복, 다른 탭으로 옮기면 하단 미니 플레이어
 *  · 플로팅 버튼 없음: 플래너 탭 카드에서 조작
 */
(function () {
  "use strict";
  if (window.StudyAudio) return;

  var API = (location.pathname.indexOf("/study-app") === 0) ? "/study-app/api" : "/api";
  var CHART_API = "/music-app/api/chart";
  var LS = "sapp_audio_v2";
  var CHART_CACHE = "sa_chart_v1_";
  var RECENT = "sa_yt_recent_v1";

  var state = {
    builtin: [], youtube: [], cur: null,
    queue: [], qi: -1, mode: "list", loaded: false,
    vol: 0.55, autoplay: true, shuffle: false, repeat: "all",
    tab: "builtin", open: false,
    ytQuery: "", ytResults: [], ytRecent: [], ytBusy: false, ytErr: "",
    chartDay: "", chartItems: [], chartLoading: false, chartErr: "", chartIdx: -1,
    chartResolved: {}, busy: null
  };
  var audio, card, mini, els = {}, busyTimer = null;
  var SILENT = "data:audio/wav;base64,UklGRiQFAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAFAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA==";
  var unlocked = false, pendingRetry = null;

  function $(s, r) { return (r || document).querySelector(s); }
  function el(t, c, x) { var n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function fmt(sec) {
    sec = Math.max(0, Math.round(sec || 0));
    var m = Math.floor(sec / 60), s = sec % 60;
    if (m >= 60) return Math.floor(m / 60) + ":" + pad(m % 60) + ":" + pad(s);
    return m + ":" + pad(s);
  }
  function streamUrl(t) { return API + "/study/audio/stream?id=" + encodeURIComponent(t.id); }
  function decodeEntities(s) {
    s = String(s || "");
    if (s.indexOf("&") < 0) return s;
    var t = document.createElement("textarea");
    t.innerHTML = s;
    return (t.value || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
  }
  function cleanTitle(s) {
    s = String(s || "").replace(/[\[\(](?:official|mv|m\/v|lyrics?|가사|audio|teaser|live|remix|remaster)[^\]\)]*[\]\)]/gi, " ");
    s = s.replace(/\s*[|\/]\s*(?:official|mv|m\/v|lyrics?|가사|audio|teaser|live)\b.*$/i, "");
    s = s.replace(/\s+-\s+(?:lyrics?|가사|official|mv|audio)\b.*$/i, "");
    s = s.replace(/\s{2,}/g, " ").replace(/^\s+|\s+$/g, "");
    return s;
  }

  /* ------------------------------------------------------------------ icons */
  var IC = {
    play: "<svg viewBox='0 0 24 24' fill='currentColor' aria-hidden='true'><path d='M8 5.5v13c0 .8.9 1.3 1.6.9l10.2-6.5c.6-.4.6-1.4 0-1.8L9.6 4.6c-.7-.4-1.6.1-1.6.9z'/></svg>",
    pause: "<svg viewBox='0 0 24 24' fill='currentColor' aria-hidden='true'><rect x='6' y='5' width='4' height='14' rx='1.4'/><rect x='14' y='5' width='4' height='14' rx='1.4'/></svg>",
    prev: "<svg viewBox='0 0 24 24' fill='currentColor' aria-hidden='true'><rect x='5' y='5' width='2.3' height='14' rx='1'/><path d='M19.2 6.2v11.6c0 .8-.9 1.3-1.6.9L8.4 12.9c-.6-.4-.6-1.4 0-1.8l9.2-5.8c.7-.4 1.6.1 1.6.9z'/></svg>",
    next: "<svg viewBox='0 0 24 24' fill='currentColor' aria-hidden='true'><rect x='16.7' y='5' width='2.3' height='14' rx='1'/><path d='M4.8 6.2v11.6c0 .8.9 1.3 1.6.9l9.2-5.8c.6-.4.6-1.4 0-1.8L6.4 5.3c-.7-.4-1.6.1-1.6.9z'/></svg>",
    shuffle: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M16 3h5v5'/><path d='M4 20L21 3'/><path d='M21 16v5h-5'/><path d='M15 15l6 6'/><path d='M4 4l5 5'/></svg>",
    repeat: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M17 2l4 4-4 4'/><path d='M3 11V9a4 4 0 0 1 4-4h14'/><path d='M7 22l-4-4 4-4'/><path d='M21 13v2a4 4 0 0 1-4 4H3'/></svg>",
    repeatOne: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M17 2l4 4-4 4'/><path d='M3 11V9a4 4 0 0 1 4-4h14'/><path d='M7 22l-4-4 4-4'/><path d='M21 13v2a4 4 0 0 1-4 4H3'/><path d='M11 10.5l1.6-1v5'/></svg>",
    search: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' stroke-linecap='round' aria-hidden='true'><circle cx='11' cy='11' r='7'/><path d='M16.5 16.5L21 21'/></svg>",
    close: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' stroke-linecap='round' aria-hidden='true'><path d='M6 6l12 12M18 6L6 18'/></svg>",
    note: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M9 18V5l12-2v13'/><circle cx='6' cy='18' r='3'/><circle cx='18' cy='16' r='3'/></svg>",
    clock: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' aria-hidden='true'><circle cx='12' cy='12' r='9'/><path d='M12 7.5V12l3 2'/></svg>",
    vol: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M4 10v4h3l4 3.5V6.5L7 10z'/><path d='M15 9.5a3.6 3.6 0 0 1 0 5'/><path d='M17.6 7a7 7 0 0 1 0 10'/></svg>",
    drop: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M12 3.5c3.2 4 5.5 6.7 5.5 9.4a5.5 5.5 0 0 1-11 0c0-2.7 2.3-5.4 5.5-9.4z'/></svg>",
    flame: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M8.6 14.4A2.5 2.5 0 0 0 11 11.9c0-1.4-.5-2-1-3-1.1-2.1-.2-4 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.2.4-2.3 1-3a2.5 2.5 0 0 0 2.6 1.5z'/></svg>",
    head: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M4 15v-3a8 8 0 0 1 16 0v3'/><path d='M4 15h2.5a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z'/><path d='M20 15h-2.5a1 1 0 0 0-1 1v3a1 1 0 0 0 1 1H19a1 1 0 0 0 1-1z'/></svg>",
    left: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M14.5 5.5L8 12l6.5 6.5'/></svg>",
    right: "<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'><path d='M9.5 5.5L16 12l-6.5 6.5'/></svg>"
  };

  /* ------------------------------------------------------------------ CSS */
  var CSS = [
    "#sa-card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:13px 14px 12px;margin:2px 0 14px;box-shadow:0 1px 3px rgba(24,24,27,.045)}",
    "#sa-card .sa-hd{display:flex;align-items:flex-start;gap:8px}",
    "#sa-card .sa-cap{display:block;font-size:.58rem;font-weight:800;letter-spacing:.16em;color:var(--muted);line-height:1.4}",
    "#sa-card .sa-now{display:block;font-size:.9rem;font-weight:800;letter-spacing:-.03em;color:var(--ink);line-height:1.35;max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    "#sa-card .sa-sub{display:block;font-size:.7rem;color:var(--muted);line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    "#sa-card .sa-hdt{flex:1;min-width:0}",
    "#sa-card .sa-tb{flex:none;border:1px solid var(--line);background:var(--soft);color:var(--muted);font-size:.68rem;font-weight:700;border-radius:9px;padding:5px 8px;height:28px;display:inline-flex;align-items:center;gap:4px}",
    "#sa-card .sa-tb svg{width:13px;height:13px}",
    "#sa-card .sa-ctrl{display:flex;align-items:center;justify-content:center;gap:6px;margin-top:11px}",
    "#sa-card .sa-ic{border:0;background:transparent;color:var(--ink);width:34px;height:34px;border-radius:50%;display:flex;align-items:center;justify-content:center;padding:0}",
    "#sa-card .sa-ic svg{width:19px;height:19px}",
    "#sa-card .sa-ic.sm{color:var(--muted);width:30px;height:30px}",
    "#sa-card .sa-ic.sm svg{width:16px;height:16px}",
    "#sa-card .sa-ic.on{color:var(--accent-ink);background:var(--accent-soft)}",
    "#sa-card .sa-ic.main{width:48px;height:48px;background:var(--accent-btn);color:var(--on-accent);box-shadow:0 6px 14px rgba(217,119,87,.26)}",
    "#sa-card .sa-ic.main svg{width:22px;height:22px}",
    "#sa-card .sa-seekwrap{display:flex;align-items:center;gap:7px;margin-top:10px}",
    "#sa-card .sa-seekwrap span{font-size:.62rem;color:var(--muted);font-variant-numeric:tabular-nums;flex:none;min-width:26px;text-align:center}",
    "#sa-card .sa-seekwrap input{flex:1;min-width:0;-webkit-appearance:none;appearance:none;height:3px;border-radius:3px;background:var(--line);outline:none}",
    "#sa-card .sa-seekwrap input::-webkit-slider-thumb{-webkit-appearance:none;width:11px;height:11px;border-radius:50%;background:var(--accent-btn)}",
    "#sa-card .sa-seg{display:flex;gap:3px;margin-top:11px;background:var(--soft);border-radius:11px;padding:3px}",
    "#sa-card .sa-tab{flex:1;border:0;background:transparent;color:var(--muted);font-size:.74rem;font-weight:700;border-radius:8px;padding:7px 0;letter-spacing:-.02em}",
    "#sa-card .sa-tab.on{background:var(--card);color:var(--ink);box-shadow:0 1px 3px rgba(24,24,27,.1)}",
    "#sa-card .sa-body{display:none;margin-top:4px}",
    "#sa-card.open .sa-body{display:block}",
    "#sa-card .sa-list{margin-top:2px;max-height:318px;overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain}",
    ".sa-row{display:flex;align-items:center;gap:9px;padding:7px 1px;border-bottom:1px solid var(--soft)}",
    ".sa-row:last-child{border-bottom:0}",
    ".sa-row .rk{width:16px;flex:none;text-align:center;font-size:.7rem;font-weight:800;color:var(--muted);font-variant-numeric:tabular-nums}",
    ".sa-row .ic{width:34px;height:34px;border-radius:9px;background:var(--soft);display:flex;align-items:center;justify-content:center;flex:none;overflow:hidden;color:var(--muted)}",
    ".sa-row .ic svg{width:16px;height:16px}",
    ".sa-row .ic img{width:100%;height:100%;object-fit:cover;display:block}",
    ".sa-row .mt{flex:1;min-width:0}",
    ".sa-row .mt .n{font-size:.8rem;font-weight:700;letter-spacing:-.02em;color:var(--ink);line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".sa-row .mt .s{font-size:.66rem;color:var(--muted);line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".sa-row.on{background:var(--accent-soft);border-radius:10px;border-bottom-color:transparent}",
    ".sa-row.on .n{color:var(--accent-ink)}",
    ".sa-empty{padding:16px 2px;color:var(--muted);font-size:.76rem;line-height:1.7;text-align:center}",
    ".sa-empty b{display:block;color:var(--ink);font-size:.8rem;margin-bottom:3px}",
    ".sa-empty button{margin-top:10px;border:0;background:var(--accent-soft);color:var(--accent-ink);border-radius:9px;padding:8px 13px;font-size:.74rem;font-weight:700}",
    ".sa-ytbar{display:flex;gap:6px;align-items:center;margin:2px 0 6px}",
    ".sa-ytbar input{flex:1;min-width:0;padding:9px 11px;border-radius:10px;border:1px solid var(--line);background:var(--soft);font-size:.8rem;color:var(--ink)}",
    ".sa-ytbar button{border:0;background:var(--ink);color:var(--bg);border-radius:10px;padding:9px 11px;font-size:.74rem;font-weight:700;display:flex;align-items:center;gap:5px;flex:none}",
    ".sa-ytbar button svg{width:15px;height:15px}",
    ".sa-chips{display:flex;gap:5px;flex-wrap:wrap;margin:0 0 6px}",
    ".sa-chips button{border:0;background:var(--soft);color:var(--muted);border-radius:999px;padding:5px 10px;font-size:.68rem;font-weight:700}",
    ".sa-yt{display:flex;gap:9px;align-items:center;padding:7px 1px;border-bottom:1px solid var(--soft)}",
    ".sa-yt:last-child{border-bottom:0}",
    ".sa-yt .th{width:58px;height:36px;border-radius:8px;background:var(--soft);flex:none;overflow:hidden}",
    ".sa-yt .th img{width:100%;height:100%;object-fit:cover;display:block}",
    ".sa-yt .mt{flex:1;min-width:0}",
    ".sa-yt .n{font-size:.76rem;font-weight:700;letter-spacing:-.02em;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;color:var(--ink)}",
    ".sa-yt .s{font-size:.64rem;color:var(--muted);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".sa-yt .go{border:0;background:var(--accent-soft);color:var(--accent-ink);border-radius:9px;padding:7px 10px;font-size:.7rem;font-weight:700;flex:none}",
    ".sa-charthead{display:flex;align-items:center;gap:6px;margin:2px 0 4px}",
    ".sa-charthead .d{flex:1;min-width:0;font-size:.68rem;font-weight:700;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    ".sa-charthead button{border:0;background:transparent;color:var(--muted);width:26px;height:26px;border-radius:8px;display:flex;align-items:center;justify-content:center;padding:0;flex:none}",
    ".sa-charthead button svg{width:15px;height:15px}",
    ".sa-charthead button:disabled{opacity:.28}",
    ".sa-charthead .today{border:1px solid var(--line);background:var(--soft);color:var(--muted);font-size:.64rem;font-weight:700;height:24px;padding:0 8px;width:auto;border-radius:8px}",
    ".sa-prog{height:3px;border-radius:3px;background:var(--line);overflow:hidden;margin:4px 0 2px}",
    ".sa-prog i{display:block;height:100%;width:0;background:var(--accent-btn)}",
    ".sa-note{font-size:.64rem;color:var(--muted);line-height:1.6;margin:7px 1px 0}",
    "#sa-card .sa-foot{display:flex;align-items:center;gap:8px;margin-top:9px;padding-top:9px;border-top:1px solid var(--soft);font-size:.68rem;color:var(--muted)}",
    "#sa-card .sa-foot .v{display:flex;align-items:center;gap:5px;flex:1;min-width:0}",
    "#sa-card .sa-foot .v svg{width:14px;height:14px;color:var(--muted);flex:none}",
    "#sa-card .sa-foot input[type=range]{flex:1;min-width:44px;-webkit-appearance:none;appearance:none;height:3px;border-radius:3px;background:var(--line);outline:none}",
    "#sa-card .sa-foot input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:10px;height:10px;border-radius:50%;background:var(--accent-btn)}",
    "#sa-card .sa-auto{display:flex;align-items:center;gap:4px;white-space:nowrap;flex:none}",
    "#sa-card .sa-auto input{accent-color:var(--accent-btn);margin:0}",
    "#sa-card .sa-more{display:block;margin-top:9px;padding:8px;border-radius:10px;background:var(--soft);border:1px solid var(--line);color:var(--accent-ink);font-size:.7rem;font-weight:700;text-align:center;text-decoration:none}",
    "#sa-mini{position:fixed;left:10px;right:10px;bottom:calc(var(--sab,0px) + 64px);z-index:60;display:none;align-items:center;gap:9px;",
    "background:rgba(28,27,24,.92);color:#fff;border-radius:14px;padding:9px 8px;box-shadow:0 8px 22px rgba(0,0,0,.24);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);overflow:hidden}",
    "#sa-mini.on{display:flex}",
    "#sa-mini .mp{position:absolute;left:0;right:0;top:0;height:2px;background:rgba(255,255,255,.16)}",
    "#sa-mini .mp i{display:block;height:100%;width:0;background:#E9977B}",
    "#sa-mini .mth{width:34px;height:34px;border-radius:8px;background:rgba(255,255,255,.12);display:flex;align-items:center;justify-content:center;flex:none;overflow:hidden}",
    "#sa-mini .mth svg{width:17px;height:17px;color:var(--muted)}",
    "#sa-mini .mth img{width:100%;height:100%;object-fit:cover}",
    "#sa-mini .mm{flex:1;min-width:0}",
    "#sa-mini .mm b{display:block;font-size:.74rem;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
    "#sa-mini .mm span{display:block;font-size:.62rem;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}",
    "#sa-mini button{border:0;background:transparent;color:#fff;width:32px;height:32px;border-radius:50%;display:flex;align-items:center;justify-content:center;padding:0;flex:none}",
    "#sa-mini button svg{width:17px;height:17px}",
    "#sa-mini button.play{background:rgba(255,255,255,.16)}",
    "#sa-mini button.x{width:26px;color:var(--muted)}",
    ".sa-toast{position:fixed;left:50%;bottom:calc(var(--sab,0px) + 136px);transform:translateX(-50%);z-index:95;",
    "background:rgba(30,29,26,.93);color:#fff;font-size:.76rem;padding:9px 15px;border-radius:999px;opacity:0;transition:opacity .2s;pointer-events:none;max-width:86vw;text-align:center;line-height:1.4}",
    ".sa-toast.on{opacity:1}"
  ].join("");

  /* ------------------------------------------------------------------ save */
  function save() {
    try {
      localStorage.setItem(LS, JSON.stringify({
        cur: state.cur ? (state.cur.id || state.cur.video_id) : "",
        vol: state.vol, autoplay: state.autoplay, shuffle: state.shuffle,
        repeat: state.repeat, tab: state.tab, open: state.open
      }));
    } catch (e) {}
  }
  function restore() {
    try {
      var d = JSON.parse(localStorage.getItem(LS) || "{}");
      if (typeof d.vol === "number") state.vol = Math.min(1, Math.max(0, d.vol));
      if (typeof d.autoplay === "boolean") state.autoplay = d.autoplay;
      if (typeof d.shuffle === "boolean") state.shuffle = d.shuffle;
      if (d.repeat) state.repeat = d.repeat;
      if (d.tab === "builtin" || d.tab === "chart" || d.tab === "yt") state.tab = d.tab;
      if (typeof d.open === "boolean") state.open = d.open;
      state.savedId = d.cur || "";
    } catch (e) { state.savedId = ""; }
    try {
      var r = JSON.parse(localStorage.getItem(RECENT) || "[]");
      if (Array.isArray(r)) state.ytRecent = r.slice(0, 4);
    } catch (e) {}
  }

  /* ------------------------------------------------------------------ card */
  function buildCard() {
    var c = el("section", "sa-card-wrap");
    c.id = "sa-card";
    if (state.open) c.classList.add("open");
    c.innerHTML =
      "<div class='sa-hd'><div class='sa-hdt'>" +
      "  <span class='sa-cap'>FOCUS SOUND</span>" +
      "  <b class='sa-now' id='sa-now'>빗소리부터 골라 보세요</b>" +
      "  <span class='sa-sub' id='sa-sub'>집중할 때 틀어 두는 사운드</span></div>" +
      "  <button class='sa-tb' id='sa-timer' aria-label='순공 타이머 열기'>" + IC.clock + "타이머</button></div>" +
      "<div class='sa-ctrl'>" +
      "  <button class='sa-ic sm' id='sa-shuffle' aria-label='셔플'>" + IC.shuffle + "</button>" +
      "  <button class='sa-ic' id='sa-prev' aria-label='이전 곡'>" + IC.prev + "</button>" +
      "  <button class='sa-ic main' id='sa-play' aria-label='재생'>" + IC.play + "</button>" +
      "  <button class='sa-ic' id='sa-next' aria-label='다음 곡'>" + IC.next + "</button>" +
      "  <button class='sa-ic sm' id='sa-repeat' aria-label='반복'>" + IC.repeat + "</button></div>" +
      "<div class='sa-seekwrap'><span id='sa-cur'>0:00</span>" +
      "  <input type='range' id='sa-seek' min='0' max='1000' value='0' aria-label='재생 위치'><span id='sa-dur'>--:--</span></div>" +
      "<div class='sa-seg' id='sa-tabs'></div>" +
      "<div class='sa-body'><div class='sa-list' id='sa-list'></div>" +
      "  <div class='sa-foot'><span class='v'>" + IC.vol + "<input type='range' id='sa-vol' min='0' max='100' aria-label='볼륨'></span>" +
      "  <label class='sa-auto'><input type='checkbox' id='sa-auto'> 타이머 연동</label></div>" +
      "  <a class='sa-more' href='/music-app'>내 음악·플레이리스트는 음악 앱에서</a></div>";
    return c;
  }

  function plannerView() {
    return document.getElementById("view-planner") || document.getElementById("tab-planner") ||
      document.querySelector("section[data-view='planner']") || document.querySelector("#view-planner, .view-planner");
  }

  function ensureCard() {
    var v = plannerView();
    if (!v) return;
    if (!card) {
      card = buildCard();
      bindCard();
    }
    var host = document.getElementById("pl-sound") || v;
    if (!host.contains(card)) {
      if (host === v) v.insertBefore(card, v.firstChild);
      else host.appendChild(card);
      renderCard();
    }
  }

  function setTab(tab, toggle) {
    if (state.tab === tab && toggle) {
      state.open = !state.open;
    } else {
      state.tab = tab;
      state.open = true;
    }
    save();
    card.classList.toggle("open", state.open);
    renderTabs();
    if (state.open) {
      if (state.tab === "chart" && !state.chartItems.length && !state.chartLoading) loadChart();
      renderList();
    }
  }

  function bindCard() {
    $("#sa-play", card).addEventListener("click", toggle);
    $("#sa-prev", card).addEventListener("click", prevTrack);
    $("#sa-next", card).addEventListener("click", function () { next(false); });
    $("#sa-shuffle", card).addEventListener("click", function () {
      state.shuffle = !state.shuffle; save(); renderCard();
    });
    $("#sa-repeat", card).addEventListener("click", function () {
      state.repeat = state.repeat === "all" ? "one" : (state.repeat === "one" ? "off" : "all");
      save(); renderCard();
    });
    $("#sa-timer", card).addEventListener("click", function () {
      var nav = document.querySelector("nav button[data-view='planner']");
      if (nav) nav.click();
      if (window.StudyPlannerTabs) window.StudyPlannerTabs.show("timer");
    });
    var vol = $("#sa-vol", card);
    if (vol) {
      vol.value = String(Math.round(state.vol * 100));
      vol.addEventListener("input", function () {
        state.vol = vol.value / 100; audio.volume = state.vol; save();
      });
    }
    var auto = $("#sa-auto", card);
    if (auto) {
      auto.checked = state.autoplay;
      auto.addEventListener("change", function () { state.autoplay = auto.checked; save(); });
    }
    var sk = $("#sa-seek", card);
    sk.addEventListener("input", function () {
      if (audio && isFinite(audio.duration)) audio.currentTime = audio.duration * (sk.value / 1000);
    });
  }

  function toast(msg) {
    var w = $(".sa-toast");
    if (!w) { w = el("div", "sa-toast"); document.body.appendChild(w); }
    w.textContent = msg; w.classList.add("on");
    clearTimeout(w._t); w._t = setTimeout(function () { w.classList.remove("on"); }, 2300);
  }

  /* ---------------------------------------------------------------- render */
  function tabsDef() {
    return [["builtin", "기본"], ["chart", "멜론 차트"], ["yt", "유튜브"]];
  }

  function currentList() {
    if (state.tab === "builtin") return state.builtin;
    if (state.tab === "chart") return state.chartItems;
    return [];
  }

  /* AA027: 카드가 화면에 실제로 보일 때만 목록을 한 번 받는다. */
  function cardVisible() {
    if (!card) return false;
    var sec = card.closest ? card.closest("section.view") : null;
    if (sec) return !sec.hidden;
    return !!card.offsetParent;
  }
  function ensureList() {
    if (state.loaded || state.listLoading) return;
    state.listLoading = true;
    loadList().then(function () { state.listLoading = false; },
                    function () { state.listLoading = false; });
  }

  function renderCard() {
    if (!card) return;
    var now = $("#sa-now", card), sub = $("#sa-sub", card);
    if (now) now.textContent = state.cur ? (state.cur.title || "재생 중") : "빗소리부터 골라 보세요";
    if (sub) {
      if (state.cur) {
        var bits = [];
        if (state.cur.artist) bits.push(state.cur.artist);
        if (state.cur.pending) bits.push("찾는 중…");
        else if (state.cur.origin) bits.push(state.cur.origin);
        sub.textContent = bits.join(" · ") || "집중할 때 틀어 두는 사운드";
      } else sub.textContent = "집중할 때 틀어 두는 사운드";
    }
    var pb = $("#sa-play", card);
    if (pb) pb.innerHTML = (audio && !audio.paused) ? IC.pause : IC.play;
    var sh = $("#sa-shuffle", card); if (sh) sh.classList.toggle("on", state.shuffle);
    var rp = $("#sa-repeat", card);
    if (rp) {
      rp.classList.toggle("on", state.repeat !== "off");
      rp.innerHTML = state.repeat === "one" ? IC.repeatOne : IC.repeat;
      rp.setAttribute("aria-label", state.repeat === "all" ? "전체 반복" : (state.repeat === "one" ? "한 곡 반복" : "반복 안 함"));
    }
    renderTabs();
    if (state.open) renderList();
    if (cardVisible()) ensureList();
    updateTime();
    updateMini();
  }

  function renderTabs() {
    var box = $("#sa-tabs", card);
    if (!box) return;
    box.innerHTML = "";
    tabsDef().forEach(function (t) {
      var b = el("button", "sa-tab" + (state.tab === t[0] ? " on" : ""), t[1]);
      b.addEventListener("click", function () { setTab(t[0], true); });
      box.appendChild(b);
    });
  }

  function renderList() {
    var box = $("#sa-list", card);
    if (!box) return;
    var scroll = box.scrollTop;
    box.innerHTML = "";
    if (state.tab === "yt") { renderYt(box); box.scrollTop = scroll; return; }
    if (state.tab === "chart") { renderChart(box); box.scrollTop = scroll; return; }

    if (!state.loaded) {
      box.appendChild(el("div", "sa-empty", "사운드를 불러오는 중…"));
      return;
    }
    var list = state.builtin;
    if (!list.length) { box.appendChild(el("div", "sa-empty", "아직 곡이 없어요.")); return; }
    list.forEach(function (t, i) { box.appendChild(trackRow(t, list, i)); });
    box.appendChild(el("div", "sa-note", "빗소리·클래식은 30분씩 이어져요. 다른 음악은 멜론 차트·유튜브 탭에서 골라요."));
    box.scrollTop = scroll;
  }

  function builtinIcon(t) {
    var k = String((t.kind || "") + " " + (t.title || "") + " " + (t.artist || ""));
    if (/rain|빗|소나기/.test(k)) return IC.drop;
    if (/fire|모닥|장작/.test(k)) return IC.flame;
    if (/lofi|로파이|beat/i.test(k)) return IC.head;
    return IC.note;
  }

  function trackRow(t, list, i) {
    var on = state.cur && ((state.cur.id && state.cur.id === t.id) || (state.cur.video_id && state.cur.video_id === t.video_id));
    var row = el("div", "sa-row" + (on ? " on" : ""));
    row.appendChild(el("div", "ic")).innerHTML = builtinIcon(t);
    var mt = el("div", "mt");
    mt.appendChild(el("div", "n", t.title || "제목 없음"));
    var sub = [];
    if (t.artist) sub.push(t.artist);
    if (t.duration) sub.push(fmt(t.duration));
    mt.appendChild(el("div", "s", sub.join(" · ")));
    row.appendChild(mt);
    row.addEventListener("click", function () { playFrom(list, i); });
    return row;
  }

  function renderChart(box) {
    var head = el("div", "sa-charthead");
    var d = el("div", "d", state.chartDay ? dayLabel(state.chartDay) + " · 멜론 일간" : "멜론 일간 차트");
    var left = el("button", "", ""); left.innerHTML = IC.left; left.setAttribute("aria-label", "어제 차트");
    var right = el("button", "", ""); right.innerHTML = IC.right; right.setAttribute("aria-label", "다음 날 차트");
    var today = el("button", "today", "오늘");
    left.addEventListener("click", function () { shiftChart(-1); });
    right.addEventListener("click", function () { shiftChart(1); });
    today.addEventListener("click", function () { if (state.chartDay !== todayStr()) loadChart(null, true); });
    right.disabled = state.chartDay >= todayStr();
    head.appendChild(d); head.appendChild(left); head.appendChild(right); head.appendChild(today);
    box.appendChild(head);

    if (state.chartLoading) { box.appendChild(el("div", "sa-empty", "차트를 불러오는 중…")); return; }
    if (state.chartErr) {
      var e = el("div", "sa-empty");
      e.innerHTML = "<b>차트를 못 가져왔어요</b>" + state.chartErr;
      var again = el("button", "", "다시 가져오기");
      again.addEventListener("click", function () { loadChart(null, true); });
      e.appendChild(again);
      box.appendChild(e);
      return;
    }
    if (!state.chartItems.length) { box.appendChild(el("div", "sa-empty", "순위를 불러오면 여기에서 골라 들을 수 있어요.")); return; }

    state.chartItems.forEach(function (it, i) {
      var playing = state.chartIdx === i && state.mode === "chart";
      var row = el("div", "sa-row" + (playing ? " on" : ""));
      row.appendChild(el("div", "rk", it.rank));
      var ic = el("div", "ic");
      if (it.img) {
        var img = document.createElement("img");
        img.src = it.img; img.alt = ""; img.loading = "lazy";
        ic.appendChild(img);
      } else ic.innerHTML = IC.note;
      row.appendChild(ic);
      var mt = el("div", "mt");
      mt.appendChild(el("div", "n", it.title));
      mt.appendChild(el("div", "s", it.artist || ""));
      row.appendChild(mt);
      row.addEventListener("click", function () { playChartAt(i); });
      box.appendChild(row);
    });
    box.appendChild(el("div", "sa-note", "누르면 유튜브에서 찾아 광고 없이 틀어요."));
  }

  function renderYt(box) {
    var bar = el("div", "sa-ytbar");
    var inp = document.createElement("input");
    inp.type = "search"; inp.placeholder = "노래·가수 검색"; inp.value = state.ytQuery || "";
    inp.setAttribute("aria-label", "유튜브 검색");
    var go = el("button", "", "");
    go.innerHTML = IC.search + "검색";
    go.addEventListener("click", function () { ytSearch(inp.value); });
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); ytSearch(inp.value); } });
    bar.appendChild(inp); bar.appendChild(go);
    box.appendChild(bar);

    if (state.ytRecent.length && !state.ytResults.length && !state.ytBusy) {
      var chips = el("div", "sa-chips");
      state.ytRecent.forEach(function (q) {
        var c = el("button", "", q);
        c.addEventListener("click", function () { ytSearch(q); });
        chips.appendChild(c);
      });
      box.appendChild(chips);
    }

    if (state.busy) {
      var b = el("div", "sa-yt");
      var th0 = el("div", "th");
      b.appendChild(th0);
      var m0 = el("div", "mt");
      m0.appendChild(el("div", "n", state.busy.title || "받는 중"));
      var pg = el("div", "sa-prog"); var pi = document.createElement("i");
      pi.style.width = (state.busy.pct || 0) + "%"; pg.appendChild(pi); m0.appendChild(pg);
      m0.appendChild(el("div", "s", "받는 중 " + (state.busy.pct || 0) + "%"));
      b.appendChild(m0);
      box.appendChild(b);
    }

    if (state.ytBusy) { box.appendChild(el("div", "sa-empty", "유튜브에서 찾는 중… 처음 찾는 말은 조금 걸려요.")); return; }
    if (state.ytErr) {
      var e = el("div", "sa-empty");
      e.innerHTML = "<b>검색이 안 됐어요</b>" + state.ytErr;
      var again = el("button", "", "다시 검색");
      again.addEventListener("click", function () { ytSearch(state.ytQuery); });
      e.appendChild(again);
      box.appendChild(e);
      return;
    }
    if (!state.ytResults.length) {
      box.appendChild(el("div", "sa-empty", "듣고 싶은 노래나 가수를 검색해 보세요."));
      return;
    }
    state.ytResults.forEach(function (r) {
      var row = el("div", "sa-yt");
      var th = el("div", "th");
      if (r.thumbnail) {
        var img = document.createElement("img");
        img.src = r.thumbnail; img.alt = ""; img.loading = "lazy";
        th.appendChild(img);
      }
      row.appendChild(th);
      var mt = el("div", "mt");
      mt.appendChild(el("div", "n", r.title || ""));
      var bits = [];
      if (r.channel) bits.push(r.channel);
      if (r.duration) bits.push(fmt(r.duration));
      mt.appendChild(el("div", "s", bits.join(" · ")));
      row.appendChild(mt);
      var p = el("button", "go", "듣기");
      p.addEventListener("click", function (e) { e.stopPropagation(); state.mode = "list"; ytPlayNow(r); });
      row.appendChild(p);
      box.appendChild(row);
    });
    box.appendChild(el("div", "sa-note", "긴 영상은 앞 15분만 받아 반복해요."));
  }

  /* ------------------------------------------------------------- playback */
  function playFrom(list, i) {
    state.mode = "list";
    state.queue = list.slice();
    state.qi = i;
    playItem(list[i]);
  }

  function playItem(t) {
    if (!t) return;
    if (!t.id && t.video_id) { ytPlayNow({ id: t.video_id, title: t.title, channel: t.artist }, t.title); return; }
    state.cur = t; save();
    audio.src = streamUrl(t);
    audio.loop = false;
    audio.volume = state.vol;
    var p = audio.play();
    if (p && p.catch) p.catch(function (err) { onPlayError(err, t); });
    setMediaSession(t);
    renderCard();
  }

  function onPlayError(err, t) {
    var name = (err && err.name) || "Error";
    // 곡을 바꾸거나 멈출 때 브라우저가 이전 play() 를 AbortError 로 끊는다 — 고장이 아니므로 조용히 넘긴다.
    if (name === "AbortError") return;
    // 이미 다른 곡으로 넘어갔으면 지난 곡의 오류는 화면에 올리지 않는다.
    if (t && state.cur && (t.id || t.video_id) && (state.cur.id || state.cur.video_id) !== (t.id || t.video_id)) return;
    if (name === "NotAllowedError") {
      toast("한 번만 더 눌러 주세요 (재생 준비됨)");
      pendingRetry = t;
      var once = function () {
        document.removeEventListener("pointerdown", once, true);
        if (pendingRetry) { var x = pendingRetry; pendingRetry = null; playItem(x); }
      };
      document.addEventListener("pointerdown", once, true);
      return;
    }
    toast("이 곡은 지금 재생이 안 돼요. 다른 곡을 골라 주세요.");
  }

  function unlockAudio() {
    if (unlocked) return;
    unlocked = true;
    try {
      if (audio.paused && !state.cur) {
        audio.src = SILENT;
        audio.volume = 0.01;
        var p = audio.play();
        if (p && p.then) p.then(function () {
          setTimeout(function () {
            if (audio.src.indexOf("data:audio") === 0) { audio.pause(); audio.volume = state.vol; }
          }, 150);
        }).catch(function () {});
      }
    } catch (e) {}
    unbindUnlock();
  }

  function firstGesture(e) {
    var t = e && e.target;
    if (t && t.closest && t.closest("#sa-card,#spp,#sa-mini")) return;
    unlockAudio();
  }

  var unlockHandlers = [];
  function bindUnlock() {
    ["pointerdown", "touchstart", "click"].forEach(function (ev) {
      document.addEventListener(ev, firstGesture, true);
      unlockHandlers.push(ev);
    });
  }
  function unbindUnlock() {
    unlockHandlers.forEach(function (ev) { document.removeEventListener(ev, firstGesture, true); });
    unlockHandlers = [];
  }

  function holdForGesture() {
    try {
      audio.src = SILENT;
      audio.volume = 0.01;
      var p = audio.play();
      if (p && p.catch) p.catch(function () {});
    } catch (e) {}
  }

  function playCurrent() {
    if (state.cur && state.cur.id) {
      if (!audio.src) audio.src = streamUrl(state.cur);
      var p = audio.play(); if (p && p.catch) p.catch(function (err) { onPlayError(err, state.cur); });
      return;
    }
    if (state.mode === "chart" && state.chartIdx >= 0) { playChartAt(state.chartIdx); return; }
    if (state.builtin.length) { playFrom(state.builtin, 0); return; }
  }
  function toggle() { if (audio.paused) playCurrent(); else audio.pause(); }

  function next(auto) {
    if (state.mode === "chart") { chartStep(1, auto); return; }
    if (state.shuffle && state.queue.length > 1) {
      var n;
      do { n = Math.floor(Math.random() * state.queue.length); } while (n === state.qi);
      state.qi = n; playItem(state.queue[n]); return;
    }
    if (state.qi >= 0 && state.qi < state.queue.length - 1) {
      state.qi += 1; playItem(state.queue[state.qi]); return;
    }
    if (state.repeat === "all" || !auto) {
      if (state.queue.length) { state.qi = 0; playItem(state.queue[0]); return; }
    }
    if (auto) { audio.pause(); setPlayIcon(false); }
  }
  function prevTrack() {
    if (state.mode === "chart") { chartStep(-1, false); return; }
    if (state.qi > 0) { state.qi -= 1; playItem(state.queue[state.qi]); return; }
    if (state.queue.length) { state.qi = state.queue.length - 1; playItem(state.queue[state.qi]); }
  }

  function onEnded() {
    if (state.repeat === "one") { audio.currentTime = 0; audio.play(); return; }
    next(true);
  }

  function setPlayIcon(playing) {
    var b = card && $("#sa-play", card);
    if (b) b.innerHTML = playing ? IC.pause : IC.play;
    var m = mini && $("#sa-mini-play");
    if (m) m.innerHTML = playing ? IC.pause : IC.play;
    updateMini();
  }

  function updateTime() {
    if (!card) return;
    var c = $("#sa-cur", card), d = $("#sa-dur", card), sk = $("#sa-seek", card);
    if (!c) return;
    var cur = audio.currentTime || 0, dur = audio.duration || (state.cur && state.cur.duration) || 0;
    var known = dur >= 1;
    c.textContent = known ? fmt(cur) : "0:00";
    d.textContent = known ? fmt(dur) : "--:--";
    if (sk && known && document.activeElement !== sk) sk.value = String(Math.round(Math.min(cur, dur) / dur * 1000));
    if (mini) {
      var bar = $("#sa-mini .mp i");
      if (bar && dur) bar.style.width = Math.min(100, cur / dur * 100) + "%";
      var t = $("#sa-mini .mm span");
      if (t && state.cur && !state.cur.pending) t.textContent = (state.cur.artist ? state.cur.artist + " · " : "") + fmt(cur);
    }
    if ("mediaSession" in navigator && navigator.mediaSession.setPositionState && dur) {
      try { navigator.mediaSession.setPositionState({ duration: dur, position: Math.min(cur, dur), playbackRate: 1 }); } catch (e) {}
    }
  }

  function setMediaSession(t) {
    if (!("mediaSession" in navigator) || !window.MediaMetadata) return;
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: t.title || "집중 사운드",
        artist: t.artist || "공부방",
        album: "공부방 집중 사운드",
        artwork: [{ src: new URL("study-app-192.png", location.href).href, sizes: "192x192", type: "image/png" }]
      });
      var set = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession);
      set("play", function () { playCurrent(); });
      set("pause", function () { audio.pause(); });
      set("previoustrack", prevTrack);
      set("nexttrack", function () { next(true); });
      set("stop", function () { audio.pause(); });
      set("seekbackward", function () { audio.currentTime = Math.max(0, audio.currentTime - 15); });
      set("seekforward", function () { audio.currentTime = Math.min(audio.duration || 1e9, audio.currentTime + 15); });
    } catch (e) {}
  }

  /* ------------------------------------------------------------------ mini */
  function plannerVisible() {
    var v = document.getElementById("view-planner");
    if (!(v && !v.hidden && v.offsetParent !== null)) return false;
    return !!(card && card.offsetParent !== null);
  }
  function updateMini() {
    if (!mini) return;
    var playing = audio && !audio.paused && !!state.cur;
    var show = playing && !plannerVisible();
    mini.classList.toggle("on", show);
    if (show) {
      var t = $("#sa-mini .mm b");
      if (t) t.textContent = state.cur.title || "재생 중";
      var th = $("#sa-mini .mth");
      if (th) {
        var url = state.cur.thumbnail || "";
        if (url) {
          if (th.dataset.u !== url) { th.innerHTML = ""; var im = document.createElement("img"); im.src = url; im.alt = ""; th.appendChild(im); th.dataset.u = url; }
        } else if (th.dataset.u !== "icon") { th.innerHTML = IC.note; th.dataset.u = "icon"; }
      }
    }
  }
  function buildMini() {
    mini = el("div", "");
    mini.id = "sa-mini";
    mini.innerHTML = "<div class='mp'><i></i></div>" +
      "<div class='mth'>" + IC.note + "</div>" +
      "<div class='mm'><b>재생 중</b><span>공부방 집중 사운드</span></div>" +
      "<button id='sa-mini-prev' aria-label='이전 곡'>" + IC.prev + "</button>" +
      "<button class='play' id='sa-mini-play' aria-label='재생/일시정지'>" + IC.pause + "</button>" +
      "<button id='sa-mini-next' aria-label='다음 곡'>" + IC.next + "</button>" +
      "<button class='x' id='sa-mini-x' aria-label='음악 끄기'>" + IC.close + "</button>";
    document.body.appendChild(mini);
    $("#sa-mini-play").addEventListener("click", toggle);
    $("#sa-mini-prev").addEventListener("click", prevTrack);
    $("#sa-mini-next").addEventListener("click", function () { next(false); });
    $("#sa-mini-x").addEventListener("click", function () { audio.pause(); });
  }

  /* ---------------------------------------------------------------- loads */
  function loadList() {
    return fetch(API + "/study/audio/list", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || !d.ok) throw new Error("list");
        state.builtin = d.builtin || [];
        state.youtube = d.youtube || [];
        state.loaded = true;
        if (!state.cur && state.savedId) {
          var all = state.builtin.concat(state.youtube);
          var hit = all.filter(function (t) { return t.id === state.savedId; })[0];
          if (hit) { state.cur = hit; setMediaSession(hit); }
        }
        renderCard();
        return d;
      })
      .catch(function () {
        if (!state.loaded) {
          state.loaded = true;
          renderCard();
        }
      });
  }

  /* ----------------------------------------------------------------- chart */
  function todayStr() {
    var d = new Date();
    return "" + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate());
  }
  var DAYS = ["일", "월", "화", "수", "목", "금", "토"];
  function dayLabel(yyyymmdd) {
    var s = String(yyyymmdd || "");
    if (s.length !== 8) return "오늘";
    var y = +s.slice(0, 4), m = +s.slice(4, 6), d = +s.slice(6, 8);
    var dow = new Date(y, m - 1, d).getDay();
    if (s === todayStr()) return "오늘 " + m + "월 " + d + "일 (" + DAYS[dow] + ")";
    return m + "월 " + d + "일 (" + DAYS[dow] + ")";
  }
  function shiftChart(delta) {
    var base = state.chartDay || todayStr();
    var y = +base.slice(0, 4), m = +base.slice(4, 6), d = +base.slice(6, 8);
    var nd = new Date(y, m - 1, d + delta);
    var s = "" + nd.getFullYear() + pad(nd.getMonth() + 1) + pad(nd.getDate());
    if (s > todayStr()) return;
    state.chartResolved = {};
    loadChart(s, true);
  }
  function loadChart(day, force) {
    day = day || state.chartDay || todayStr();
    if (!force && state.chartItems.length && state.chartDay === day) return;
    state.chartDay = day;
    state.chartLoading = true;
    state.chartErr = "";
    state.chartIdx = -1;
    if (state.tab === "chart" && state.open) renderList();
    var ck = CHART_CACHE + day;
    fetch(CHART_API + "?date=" + day, { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("chart_" + r.status); return r.json(); })
      .then(function (d) {
        if (!d || !d.ok || !d.items || !d.items.length) throw new Error("chart_empty");
        state.chartItems = d.items.map(function (it) {
          return { rank: it.rank, title: decodeEntities(it.title), artist: decodeEntities(it.artist), img: it.img || "" };
        });
        state.chartDay = d.date || day;
        state.chartLoading = false;
        state.chartErr = "";
        try { localStorage.setItem(ck, JSON.stringify(state.chartItems)); } catch (e) {}
        renderCard();
      })
      .catch(function () {
        state.chartLoading = false;
        var cached = null;
        try { cached = JSON.parse(localStorage.getItem(ck) || "null"); } catch (e) {}
        if (cached && cached.length) {
          state.chartItems = cached;
          toast("새 차트를 못 받아 저장해 둔 차트를 보여줘요.");
        } else {
          state.chartItems = [];
          state.chartErr = "잠시 뒤 다시 눌러 주세요.";
        }
        renderCard();
      });
  }

  function pickBestYt(results, wantArtist) {
    var list = results || [];
    var bad = /1시간|반복|모음|1 hour|메들리|playlist|loop/i;
    var mr = /(?:^|[^A-Za-z0-9])MR(?![A-Za-z0-9])|반주|노래방|karaoke|instrumental|inst\.?(?![A-Za-z0-9])/i;
    var best = null, bestScore = -1e9;
    list.forEach(function (r) {
      var score = 0;
      if (r.cached) score += 50;
      var ch = String(r.channel || ""), ti = String(r.title || "");
      if (wantArtist && ch.toLowerCase().indexOf(String(wantArtist).toLowerCase()) >= 0) score += 30;
      if (/official\s*(audio|mv|video)/i.test(ti)) score += 20;
      if (/\[MV\]/i.test(ti)) score += 15;
      if (/lyrics|가사/i.test(ti)) score -= 8;
      if (mr.test(ti)) score -= 40;
      if (bad.test(ti)) score -= 30;
      var dur = +r.duration || 0;
      if (dur > 600) score -= 20;
      if (dur <= 0) score -= 5;
      if (score > bestScore) { bestScore = score; best = r; }
    });
    return best || list[0] || null;
  }

  function apiYtSearch(q) {
    var ctrl = null, timer = null, opts = { credentials: "same-origin" };
    try { ctrl = new AbortController(); } catch (e) {}
    if (ctrl) {
      opts.signal = ctrl.signal;
      timer = setTimeout(function () { try { ctrl.abort(); } catch (e) {} }, 45000);
    }
    return fetch(API + "/study/audio/yt-search?q=" + encodeURIComponent(q), opts)
      .then(function (r) {
        if (timer) clearTimeout(timer);
        if (!r.ok) throw new Error("search_" + r.status);
        return r.json();
      })
      .then(function (d) {
        if (!d || d.ok === false || !Array.isArray(d.results)) throw new Error("search_empty");
        return d.results;
      })
      .catch(function (e) { if (timer) clearTimeout(timer); throw e; });
  }

  function resolveChart(it, cb) {
    var q = cleanTitle(it.title) + " " + (it.artist || "");
    apiYtSearch(q).then(function (res) {
      var best = pickBestYt(res, it.artist);
      if (!best) { cb(null); return; }
      var vid = best.videoId || best.video_id || best.id || "";
      if (!vid) { cb(null); return; }
      cb({ id: "", video_id: vid, title: it.title, artist: it.artist,
           thumbnail: it.img || best.thumbnail || "", duration: best.duration });
    }).catch(function () { cb(null); });
  }

  function playChartAt(i) {
    var it = state.chartItems[i];
    if (!it) return;
    state.mode = "chart";
    state.chartIdx = i;
    state.queue = [];
    state.qi = 0;
    var key = state.chartDay + ":" + it.rank;
    var hit = state.chartResolved[key];
    if (hit) { state.cur = hit; playItem(hit); renderCard(); return; }
    state.cur = { title: it.title, artist: it.artist, thumbnail: it.img, pending: true };
    renderCard();
    toast("유튜브에서 찾아 틀어요…");
    resolveChart(it, function (t) {
      if (!t) {
        if (state.chartIdx === i) { state.cur = null; renderCard(); toast("이 곡은 유튜브에서 찾지 못했어요."); }
        return;
      }
      state.chartResolved[key] = t;
      if (state.chartIdx !== i || state.mode !== "chart") return;
      state.cur = t;
      playItem(t);
    });
  }

  function chartStep(delta, auto) {
    var n = state.chartItems.length;
    if (!n) return false;
    var i;
    if (state.shuffle && n > 1) {
      do { i = Math.floor(Math.random() * n); } while (i === state.chartIdx);
    } else {
      i = state.chartIdx + delta;
      if (i >= n) {
        if (state.repeat === "all" && auto) i = 0;
        else if (!auto) i = 0;
        else { audio.pause(); setPlayIcon(false); return false; }
      }
      if (i < 0) i = 0;
    }
    playChartAt(i);
    return true;
  }

  /* --------------------------------------------------------------- youtube */
  function pushRecent(q) {
    state.ytRecent = [q].concat(state.ytRecent.filter(function (x) { return x !== q; })).slice(0, 4);
    try { localStorage.setItem(RECENT, JSON.stringify(state.ytRecent)); } catch (e) {}
  }

  function ytSearch(q, attempt) {
    attempt = attempt || 0;
    q = (q || "").trim();
    if (!q) return;
    state.ytQuery = q;
    state.ytBusy = true;
    state.ytErr = "";
    if (!attempt) state.ytResults = [];
    if (state.tab === "yt" && state.open) renderList();
    apiYtSearch(q).then(function (res) {
      state.ytBusy = false;
      state.ytResults = (res || []).slice(0, 12);
      state.ytErr = "";
      pushRecent(q);
      renderCard();
      if (!state.ytResults.length) toast("결과가 없어요. 다른 말로 찾아보세요.");
    }).catch(function (err) {
      if (attempt < 1) {
        toast("검색이 느려서 다시 찾는 중…");
        setTimeout(function () { ytSearch(q, attempt + 1); }, 1200);
        return;
      }
      state.ytBusy = false;
      state.ytResults = [];
      state.ytErr = (err && err.name === "AbortError")
        ? "45초 안에 답이 없었어요. 연결을 확인해 주세요."
        : "연결을 확인하고 다시 눌러 주세요.";
      state.ytQuery = q;
      renderCard();
    });
  }

  function busyStart(vid, title) {
    state.busy = { id: vid, title: title, pct: 0 };
    if (state.open && state.tab === "yt") renderList();
    clearInterval(busyTimer);
    busyTimer = setInterval(function () { pollBusy(vid); }, 1200);
  }
  function pollBusy(vid) {
    fetch(API + "/study/audio/yt-status?id=" + encodeURIComponent(vid), { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || !d.ok) return;
        if (d.state === "done" && d.track) {
          var keep = state.busy && state.busy.title ? state.busy.title : "";
          clearInterval(busyTimer);
          state.busy = null;
          if (keep) d.track.title = keep;
          state.cur = d.track;
          state.queue = [d.track];
          state.qi = 0;
          playItem(d.track);
          setTimeout(function () { loadList(); }, 400);
          renderCard();
          return;
        }
        if (d.state === "error") {
          clearInterval(busyTimer); state.busy = null;
          if (audio.src.indexOf("data:audio") === 0) { audio.pause(); audio.volume = state.vol; }
          if (state.tab === "yt" && state.open) renderList();
          renderCard();
          toast("받지 못했어요. 다른 곡을 골라 주세요.");
          return;
        }
        if (state.busy) {
          state.busy.pct = d.pct || 0;
          var bar = card && $("#sa-list .sa-prog i");
          if (bar) bar.style.width = state.busy.pct + "%";
          var lbl = card && $("#sa-list .sa-prog") && $("#sa-list .sa-prog").parentNode.querySelector(".s");
          if (lbl && lbl.textContent.indexOf("받는 중") === 0) lbl.textContent = "받는 중 " + state.busy.pct + "%";
        }
      })
      .catch(function () {});
  }

  function ytPlayNow(r, displayTitle) {
    var vid = r.id || r.video_id || "";
    if (!vid) return;
    var cached = state.youtube.filter(function (t) { return t.video_id === vid; })[0];
    if (cached) {
      if (displayTitle) cached = { id: cached.id, title: displayTitle,
                                   artist: (r.artist || r.channel || cached.artist), origin: cached.origin,
                                   icon: cached.icon, thumbnail: cached.thumbnail || "", duration: cached.duration };
      if (state.mode === "chart") {
        state.queue = [cached]; state.qi = 0;
      } else {
        state.queue = state.youtube.slice();
        state.qi = Math.max(0, state.youtube.indexOf(cached));
      }
      playItem(cached);
      return;
    }
    state.cur = { title: r.title || "받는 중", artist: r.channel || "YouTube", thumbnail: r.thumbnail || "", pending: true };
    renderCard();
    holdForGesture();
    busyStart(vid, displayTitle || r.title);
    fetch(API + "/study/audio/yt-save?id=" + encodeURIComponent(vid), { credentials: "same-origin" })
      .then(function (res) { return res.json(); }).catch(function () {});
  }

  /* ------------------------------------------------------------------ init */
  function build() {
    ["sa-fab", "spp-fab"].forEach(function (id) {
      var n = document.getElementById(id);
      if (n && n.parentNode) n.parentNode.removeChild(n);
    });
    var st = document.createElement("style");
    st.id = "sa-style"; st.textContent = CSS;
    document.head.appendChild(st);

    audio = document.createElement("audio");
    audio.id = "sa-audio";
    audio.loop = false;
    audio.preload = "metadata";
    audio.setAttribute("playsinline", "");
    audio.setAttribute("webkit-playsinline", "");
    audio.setAttribute("x-webkit-airplay", "allow");
    audio.style.cssText = "position:fixed;left:-10px;top:-10px;width:1px;height:1px;opacity:0.01;pointer-events:none";
    document.body.appendChild(audio);
    audio.volume = state.vol;

    bindUnlock();

    audio.addEventListener("timeupdate", updateTime);
    audio.addEventListener("play", function () { setPlayIcon(true); updateMini(); });
    audio.addEventListener("pause", function () { setPlayIcon(false); updateMini(); });
    audio.addEventListener("ended", onEnded);
    audio.addEventListener("error", function () {
      if (state.cur && state.cur.id) toast("이 곡을 재생하지 못했어요. 곡을 다시 골라 주세요.");
    });

    buildMini();
    ensureCard();
    var pending = false;
    new MutationObserver(function () {
      if (pending) return;
      pending = true;
      setTimeout(function () { pending = false; ensureCard(); updateMini(); }, 250);
    }).observe(document.body, { childList: true, subtree: true });

    document.addEventListener("click", function (e) {
      var b = e.target && e.target.closest ? e.target.closest("#pt-start,#spp-start,[data-sa-autoplay]") : null;
      if (b && state.autoplay) playCurrent();
    }, true);
    window.addEventListener("study:timer-start", function () { if (state.autoplay) playCurrent(); });

    setInterval(updateMini, 1200);
    setInterval(function () { if (document.visibilityState === "visible" && state.loaded) loadList(); }, 240000);
  }

  restore();
  build();
  /* AA027: 부팅 때 428KB 목록을 받지 않는다. 카드가 실제로 보일 때 한 번만 받는다. */
  if (cardVisible()) ensureList();

  window.StudyAudio = {
    play: playCurrent,
    pause: function () { audio.pause(); },
    toggle: toggle,
    next: function () { next(false); },
    prev: prevTrack,
    open: function (tab) {
      var nav = document.querySelector("nav button[data-view='planner']");
      if (nav) nav.click();
      if (tab) state.tab = tab;
      state.open = true; save();
      if (card) card.classList.add("open");
      ensureList();
      if (state.tab === "chart" && !state.chartItems.length) loadChart();
      renderCard();
      return renderCard();
    },
    chart: loadChart,
    search: ytSearch,
    state: state,
    reload: loadList,
    el: function () { return audio; }
  };
})();
