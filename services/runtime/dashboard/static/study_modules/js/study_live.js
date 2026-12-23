/* study_live.js — 261217-9929 홈 실시간 정보: 부교공 채용공고·법령 개정·취약단원 갱신 */
"use strict";
(function () {
  // 261217-9929: /api/study/live 는 파일이 낡았으면 서버가 알아서 한 번 새로 긁는다.
  // 그 경로가 아직 없으면(재시작 전) 정적 파일로 그대로 떨어진다.
  // 공부방은 /study-app 아래에서 열린다 — 같은 출처의 api() 접두어를 그대로 따른다.
  var LIVE_BASE = (typeof BASE === "string") ? BASE : (location.pathname.indexOf("/study-app") === 0 ? "/study-app" : "");
  var LIVE_API = LIVE_BASE + "/api/study/live";
  var LIVE_URL = LIVE_BASE + "/static/study_modules/data/study_live.json";
  var timer = null;

  function esc2(s) { /* 261221-S1209A: 참값·배열·덩어리는 실시간 정보 글자로 보지 않는다 */
    return String(typeof s === "string" ? s : (typeof s === "number" && isFinite(s) ? s : "")).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var arrItems = function (v) { return (Array.isArray(v) ? v : []).filter(function (x) { return x && typeof x === "object"; }); };
  function _liveDays(x) { /* 261221-S1192A: 참값·배열·16진수 문자열은 남은날로 보지 않는다 */ return (typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN); }
  function hasLiveItems(d) {
    /* 261220-2088: 한쪽 동기화가 실패해도 지켜 둔 옛 자료가 있으면 카드를 보여 준다 */
    return !!(d && typeof d === "object" &&
      (arrItems(d.notices && d.notices.items).length || arrItems(d.law && d.law.items).length));
  }
  function renderLive(d) {
    var host = null; try { host = document.getElementById("homeLive"); } catch (e) {}
    if (!host) return;
    if (!hasLiveItems(d)) { try { host.innerHTML = ""; } catch (e) {} return; }
    var n = arrItems(d.notices && d.notices.items);
    var lw = arrItems(d.law && d.law.items);
    var soon = lw.filter(function (x) { var v = _liveDays(x.days_to_enforce); return x.days_to_enforce != null && isFinite(v) && v >= -30 && v <= 120; });
    var html = '<div class="card" style="padding:12px 14px;border:1px solid var(--line);border-radius:14px;margin-top:14px">' +
      '<div style="display:flex;align-items:center;gap:8px;margin-bottom:8px"><b style="font-size:.95rem">📡 실시간 정보</b>' +
      '<span style="margin-left:auto;font-size:.72rem;color:var(--muted)">' +
      esc2((typeof d.generated_at === "string" ? d.generated_at : "").slice(5, 16).replace("T", " ")) + ' 기준</span></div>';

    if (lw.length) {
      html += '<div style="font-weight:700;font-size:.86rem;margin:6px 0 4px">⚖️ 법령 개정 ' + (soon.length ? '· 최근 60일 안에 바뀐 것 ' + soon.length + '건' : '') + '</div>';
      (soon.length ? soon : lw).slice(0, 3).forEach(function (x) {
        html += '<div style="padding:4px 0;border-top:1px solid var(--line);font-size:.82rem;line-height:1.45">' +
          '<b>' + esc2(x.law) + ' ' + esc2(x.article) + '</b> ' +
          '<span style="color:var(--muted)">' + esc2(x.kind || "") + ' · 시행 ' + esc2(x.enforced || "") +
          (x.days_to_enforce != null && isFinite(_liveDays(x.days_to_enforce)) ? (_liveDays(x.days_to_enforce) > 0 ? (' (D-' + Math.round(_liveDays(x.days_to_enforce)) + ')') : (_liveDays(x.days_to_enforce) >= -30 ? ' (새로 시행)' : '')) : '') +
          '</span><br>' + esc2(x.title || '') + '</div>';
      });
    }

    if (n.length) {
      html += '<div style="font-weight:700;font-size:.86rem;margin:10px 0 4px">📢 부산교통공사 채용·공고</div>';
      n.slice(0, 4).forEach(function (it) {
        html += '<div style="padding:4px 0;border-top:1px solid var(--line);font-size:.82rem">' +
          '<a href="' + esc2(typeof it.url === "string" && /^https?:\/\//i.test(it.url.trim()) ? it.url.trim() : "#") + '" /* 261221-S0006A: 주소 앞뒤 공백은 떼고 본다 */ target="_blank" rel="noopener" style="color:inherit;text-decoration:none">' +
          esc2(it.title) + '</a> <span style="color:var(--muted);font-size:.72rem">' + esc2(it.date || "") + '</span></div>';
      });
    }
    html += '</div>';
    try { host.innerHTML = html; } catch (e) {}
  }

  function loadLive() {
    /* 261220-2088: ok=false여도 옛 자료가 있으면 그대로 보여 주고, 없을 때만 정적 복사본으로 떨어진다 */
    var tryStatic = function (d) {
      return fetch(LIVE_URL + "?v=" + Date.now(), { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d2) { renderLive(hasLiveItems(d2) ? d2 : d); })
        .catch(function () { renderLive(d); });
    };
    try {
      fetch(LIVE_API + "?v=" + Date.now(), { cache: "no-store", credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (hasLiveItems(d)) { renderLive(d); return; }
          return tryStatic(d);
        })
        .catch(function () { tryStatic(null); });
    } catch (e) { try { tryStatic(null); } catch (e2) {} }
  }

  function boot() {
    loadLive();
    // 취약 단원 TOP3 는 풀고 나면 바로 갱신 — 2분마다 다시 읽는다(홈에 보일 때만).
    // AA027: 30초마다 같은 요청을 되풀이하지 않게 늘렸습니다. 답 제출 뒤 갱신은 아래 hook이 맡습니다.
    if (timer) clearInterval(timer);
    timer = setInterval(function () {
      try {
        if (S && S.view === "home" && !document.hidden) {
          if (typeof paintHomeWeakTop3 === "function") paintHomeWeakTop3();
          loadLive();
        }
      } catch (e) {}
    }, 120000);
    // 답 제출 뒤에도 바로 반영
    if (typeof window.logAttempt === "function" && !window.__liveHook) {
      window.__liveHook = true;
      var old = window.logAttempt;
      window.logAttempt = function (q, ok) {
        try { return old.apply(this, arguments); } finally {
          setTimeout(function () { try { if (typeof paintHomeWeakTop3 === "function") paintHomeWeakTop3(); } catch (e) {} }, 400);
        }
      };
    }
  }
  /* AA027: 실시간 정보 카드는 첫 화면이 그려진 뒤에 받습니다. */
  function scheduleBoot() {
    var _run = function () {
      if (window.requestIdleCallback) requestIdleCallback(boot, { timeout: 2500 });
      else boot();
    };
    setTimeout(_run, 600);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scheduleBoot);
  else scheduleBoot();
})();
