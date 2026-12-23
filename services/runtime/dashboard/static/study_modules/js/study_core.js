/* study_core.js — 공통 바닥: BASE·api·$·esc·store·toast·getJSON·SWR·mdRender·날짜유틸
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var BASE = "/study-app"; /* 261221 공개 경로: 루트(/)·/study 로 열려도 API·자산은 /study-app 아래로 */
function txtOf(s) { return typeof s === "string" ? s : (typeof s === "number" && isFinite(s) ? String(s) : ""); } /* 261221-1306 참값·배열·덩어리 값이 표시·메모 글자로 둔갑 방지 */
function api(p) { p = typeof p === "string" ? p : ""; return ((p.indexOf("/api/")===0 || p.indexOf("/static/")===0) ? BASE : "") + p; } /* 261220-S2112A */
function $(id) { return document.getElementById(id); }
function esc(s) {
  return txtOf(s).replace(/[&<>"']/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
  });
}
function wide() { try { return !!(window.matchMedia && window.matchMedia("(min-width:820px)").matches); } catch (e) { return false; } } /* 261220-S2112A */
function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } }
function storeJSON(k, v) {
  try {
    if (v === undefined) return JSON.parse(localStorage.getItem(k) || "null");
    localStorage.setItem(k, JSON.stringify(v));
  } catch (e) { return null; }
}
function toast(msg) {
  /* 261220-S2112A: 안내 상자가 없거나 던져도 부른 쪽 화면이 죽지 않게 한다 */
  var t = null; try { t = $("toast"); } catch (e) {}
  if (!t) return;
  try { t.textContent = txtOf(msg); } catch (e) {}
  try { if (t.classList) t.classList.add("on"); } catch (e) {}
  try { clearTimeout(toast._t); } catch (e) {}
  try { toast._t = setTimeout(function () { try { if (t.classList) t.classList.remove("on"); } catch (e) {} }, 1700); } catch (e) {}
}
/* AA027: 같은 주소를 부팅 때 여러 모듈이 동시에 부르면 요청을 하나로 합칩니다.
   (오답노트·통계·진행률이 2~3번씩 중복 요청되던 것을 1번으로) */
var _jsonInflight = {};
function getJSON(url, opts) {
  var _key = String(url);
  if (_jsonInflight[_key]) return _jsonInflight[_key];
  var _p = _getJSON(url, opts);
  _jsonInflight[_key] = _p;
  var _done = function () { if (_jsonInflight[_key] === _p) delete _jsonInflight[_key]; };
  _p.then(_done, _done);
  return _p;
}
function _getJSON(url, opts) {
  opts = opts || {};
  var fetchOpts = { cache: "no-store", credentials: "same-origin" };
  var timer = null;
  if (opts.timeout && window.AbortController) {
    var ctrl = new AbortController();
    fetchOpts.signal = ctrl.signal;
    timer = setTimeout(function () { try { ctrl.abort(); } catch (e) {} }, opts.timeout);
  }
  return fetch(url, fetchOpts)
    .then(function (r) {
      if (timer) clearTimeout(timer);
      if (r.status === 401) { location.href = BASE + "/"; throw new Error("PIN 필요"); }
      return r.text().then(function (t) {
        var d;
        try { d = JSON.parse(t); } catch (e) { throw new Error("응답 오류 " + r.status); }
        if (d && d.ok === false && d.error) throw new Error(d.error);
        return d;
      });
    })
    .catch(function (e) {
      if (timer) clearTimeout(timer);
      throw e;
    });
}
/* AP044: stale-while-revalidate — 저장해 둔 답을 먼저 바로 보여 주고, 뒤에서 새로 받아 갱신해요 */
var SWR_TTL = 10 * 60 * 1000;
function swrKey(url) { return "swr_study:" + url; }
function swrRead(url, maxAge) {
  try {
    var raw = localStorage.getItem(swrKey(url));
    if (!raw) return null;
    var o = JSON.parse(raw);
    if (!o || typeof o.t !== "number" || !isFinite(o.t) || o.t > Date.now() || !o.d) return null; /* 261221-1824A 저장 답 시각이 미래면 낡은 답을 계속 보여주는 것 방지 */
    if (maxAge && (Date.now() - o.t) > maxAge) return null;
    return o.d;
  } catch (e) { return null; }
}
function swrWrite(url, data) {
  try { localStorage.setItem(swrKey(url), JSON.stringify({ t: Date.now(), d: data })); } catch (e) {}
}
function getJSONSWR(url, opts, onCached) {
  var cached = swrRead(url, (opts && opts.maxAge) || SWR_TTL);
  if (cached) {
    _jsonFast[String(url)] = { t: Date.now(), d: cached };
    if (typeof onCached === "function") { try { onCached(cached); } catch (e) {} }
  }
  return getJSON(url, opts).then(function (d) { swrWrite(url, d); _jsonFast[String(url)] = { t: Date.now(), d: d }; return d; });
}
/* AA027: 45초 메모리 캐시 — 홈 재진입·탭 전환 때 같은 GET 주소를 다시 받지 않습니다.
   응답이 ok:false가 아닐 때만 저장하고, 문제를 풀면 logAttempt가 관련 주소를 비웁니다. */
var JSON_FAST_TTL = 45000;
var _jsonFast = {};
function getJSONFast(url, ttl, opts) {
  var k = String(url);
  ttl = ttl || JSON_FAST_TTL;
  var c = _jsonFast[k];
  if (c && (Date.now() - c.t) < ttl) return Promise.resolve(c.d);
  return getJSON(url, opts).then(function (d) {
    if (d && d.ok !== false) _jsonFast[k] = { t: Date.now(), d: d };
    return d;
  });
}
function invalidateJSONFast(needles) {
  var hit = false;
  if (needles && needles.length) {
    for (var k in _jsonFast) {
      for (var i = 0; i < needles.length; i++) {
        if (k.indexOf(needles[i]) >= 0) { delete _jsonFast[k]; hit = true; break; }
      }
    }
  } else { _jsonFast = {}; hit = true; }
  if (hit && typeof S !== "undefined" && S) S._homeRenderedAt = 0;
}
function cutEnd(s, n) {
  var t = txtOf(s);
  if (t.length <= n) return t;
  var cut = t.slice(0, n);
  var idx = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("\n"));
  if (idx > n * 0.4) return cut.slice(0, idx + 1).trim();
  return cut.trim() + "…";
}
function logRecent(kind, ref, title, meta) {
  fetch(api("/api/study/recent"), { method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind: kind, ref: ref, title: title || "", meta: meta || "" }) }).catch(function () {});
}
var OFFLINE_Q_KEY = "study.offline_queue_v1";
function offlineQueuePush(url, payload) {
  try {
    var q = JSON.parse(localStorage.getItem(OFFLINE_Q_KEY) || "[]") || [];
    if (!Array.isArray(q)) q = []; /* 261220-S2112A: 깨진 모양이면 새로 쌓는다 */
    q.push({ url: url, body: payload, t: Date.now() });
    if (q.length > 200) q = q.slice(-200);
    localStorage.setItem(OFFLINE_Q_KEY, JSON.stringify(q));
  } catch (e) {}
}
function offlineQueueFlush() {
  if (typeof navigator !== "undefined" && navigator.onLine === false) return;
  var q;
  try { q = JSON.parse(localStorage.getItem(OFFLINE_Q_KEY) || "[]") || []; } catch (e) { q = []; }
  if (!Array.isArray(q)) q = []; /* 261220-S2112A */
  q = q.filter(function (item) { return item && typeof item === "object" && typeof item.url === "string" && item.url; });
  if (!q.length) return;
  var rest = [];
  var chain = Promise.resolve();
  q.forEach(function (item) {
    chain = chain.then(function () {
      return fetch(item.url, {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(item.body)
      }).then(function (r) { if (!r.ok) rest.push(item); }).catch(function () { rest.push(item); });
    });
  });
  chain.then(function () {
    try {
      if (rest.length) localStorage.setItem(OFFLINE_Q_KEY, JSON.stringify(rest));
      else localStorage.removeItem(OFFLINE_Q_KEY);
    } catch (e) {}
  });
}
if (typeof window !== "undefined") {
  window.addEventListener("online", function () { offlineQueueFlush(); });
  setTimeout(offlineQueueFlush, 1200);
}
function renderStoryCardHtml(c) {
  var story = txtOf(c && c.story).trim();
  if (story && !/[다요]\.?$/.test(story)) story += "이다.";
  return '<div class="ucard" style="display:block;text-align:left;cursor:default">' +
    '<div class="u1">' + esc(txtOf(c && c.subject) || "핵심") + (c && c.no ? " · #" + esc(c.no) : "") + '</div>' +
    '<div class="u2">' + esc((c && c.title) || "") + '</div>' +
    (c && c.question ? '<div class="u3" style="margin-top:6px"><b>문항</b> · ' + esc(c.question) + '</div>' : "") +
    (story ? '<div class="u3" style="margin-top:6px"><b>비유</b> · ' + esc(story) + '</div>' : "") +
    (c && c.trap ? '<div class="u3" style="margin-top:4px;color:var(--warn,#fbbf24)"><b>함정</b> · ' + esc(c.trap) + '</div>' : "") +
    (c && c.formula ? '<div class="u4" style="margin-top:6px"><b>공식</b> · ' + esc(c.formula) + '</div>' : "") +
    '</div>';
}
function logAttempt(q, ok) {
  var _r = (typeof R !== "undefined" && R && typeof R === "object") ? R : {}; /* 261220-S2112A */
  var payload = { subject: (q && q.subject) || _r.subject || "", unitId: _r.unitId || "", section: (q && q.section) || "", ok: !!ok, qid: (q && q.id) || "" };
  var url = api("/api/study/attempt");
  fetch(url, { method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload) }).catch(function () { offlineQueuePush(url, payload); });
  /* AA027: 답을 내면 홈 숫자·오답이 바뀌므로 홈 캐시를 비워 다음 홈 진입 때 새로 받게 합니다. */
  invalidateJSONFast(["/api/study/stats", "/api/study/wrong-notes", "/api/study/progress",
    "/api/study/weakness", "/api/study/today-review", "/api/study/recent"]);
}
function memoBoxHtml(key) {
  return '<div class="sect" style="margin-top:22px"><span class="t" style="font-size:.94rem">내 메모</span><span class="n">서버에 저장 · 아이폰·아이패드에서 보여요</span></div>' +
    '<textarea id="memoBox" data-memo-key="' + esc(key) + '" rows="3" class="field" placeholder="여기에만 적어 두는 메모예요. (예: 헷갈리는 숫자, 내 말로 정리)"></textarea>' +
    '<div style="display:flex;gap:8px;margin-top:8px"><button class="btn sm primary" data-act="memo-save">메모 저장</button><span class="sm" id="memoState" style="align-self:center"></span></div>';
}
function loadMemoInto(key) {
  var ta = $("memoBox");
  if (!ta) return;
  if (typeof key !== "string" || !key) return;
  getJSON(api("/api/study/memos?key=" + encodeURIComponent(key))).then(function (d) {
    if (ta && d && typeof d.text === "string") ta.value = d.text;
  }).catch(function () {});
}
function fmtMin(sec) {
  sec = (typeof sec === "number") ? sec : (typeof sec === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(sec.trim()) ? Number(sec.trim()) : NaN); /* 261221-S1194A: 참값·배열·16진수 문자열은 초로 보지 않는다 */
  sec = Math.max(0, sec || 0);
  if (!isFinite(sec)) sec = 0; /* 261220-S2112A */
  var h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
  if (m === 60) { h += 1; m = 0; }
  return h ? (h + "시간" + (m ? " " + m + "분" : "")) : (m + "분");
}
function todayStr() {
  var d = new Date();
  return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2);
}
function dday(dateStr) {
  if (!dateStr) return "";
  var t = new Date(dateStr + "T00:00:00+09:00").getTime();
  var n = new Date(todayStr() + "T00:00:00+09:00").getTime();
  var diff = Math.round((t - n) / 86400000);
  if (!isFinite(diff)) return ""; /* 261220-S2112A: 깨진 날짜는 D+NaN으로 보이지 않게 */
  return diff === 0 ? "D-day" : (diff > 0 ? "D-" + diff : "D+" + (-diff));
}

/* 마크다운 */
function inline(s) {
  return esc(s)
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<i>$2</i>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}
function mdRender(src) {
  var lines = txtOf(src).split("\n"), html = "", list = null, code = false, buf = "";
  function closeList() { if (list) { html += "</" + list + ">"; list = null; } }
  for (var i = 0; i < lines.length; i++) {
    var ln = lines[i], tr = ln.trim();
    if (/^```/.test(tr)) {
      if (!code) { closeList(); code = true; buf = ""; }
      else { html += "<pre><code>" + esc(buf) + "</code></pre>"; code = false; }
      continue;
    }
    if (code) { buf += ln + "\n"; continue; }
    var isSep = function (l) { return /^[\s|:-]+$/.test(l) && l.indexOf("-") >= 0 && l.indexOf("|") >= 0; };
    if (tr.indexOf("|") >= 0 && i + 1 < lines.length && isSep(lines[i + 1].trim())) {
      closeList();
      var cells = function (r) {
        var x = r.trim();
        if (x.charAt(0) === "|") x = x.slice(1);
        if (x.charAt(x.length - 1) === "|") x = x.slice(0, -1);
        return x.split("|").map(function (c) { return c.trim(); });
      };
      var head = cells(tr); i += 2;
      var rowCells = [];
      while (i < lines.length && lines[i].trim() && lines[i].indexOf("|") >= 0 && !isSep(lines[i].trim())) { rowCells.push(cells(lines[i])); i++; }
      i--;
      if (head.length >= 3) {
        html += '<div class="tbl-cards">' + rowCells.map(function (r) {
          return '<div class="tbl-card"><div class="tc-t">' + inline(r[0] || "") + "</div>" + r.slice(1).map(function (c, ci) { return '<div class="tc-r"><b>' + inline(head[ci + 1] || "") + "</b> \u00b7 " + inline(c) + "</div>"; }).join("") + "</div>";
        }).join("") + "</div>";
      } else {
        html += "<table><thead><tr>" + head.map(function (c) { return "<th>" + inline(c) + "</th>"; }).join("") + "</tr></thead><tbody>" + rowCells.map(function (r) { return "<tr>" + r.map(function (c) { return "<td>" + inline(c) + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table>";
      }
      continue;
    }
    var m;
    if ((m = tr.match(/^####\s+(.*)/))) { closeList(); html += "<h4>" + inline(m[1]) + "</h4>"; }
    else if ((m = tr.match(/^###\s+(.*)/))) { closeList(); html += "<h3>" + inline(m[1]) + "</h3>"; }
    else if ((m = tr.match(/^##\s+(.*)/))) { closeList(); html += "<h2>" + inline(m[1]) + "</h2>"; }
    else if ((m = tr.match(/^#\s+(.*)/))) { closeList(); html += "<h2>" + inline(m[1]) + "</h2>"; }
    else if ((m = tr.match(/^>\s?(.*)/))) { closeList(); html += "<blockquote>" + inline(m[1]) + "</blockquote>"; }
    else if ((m = tr.match(/^[-*]\s+(.*)/))) { if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; } html += "<li>" + inline(m[1]) + "</li>"; }
    else if ((m = tr.match(/^\d+[.)]\s+(.*)/))) { if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; } html += "<li>" + inline(m[1]) + "</li>"; }
    else if (/^---+$/.test(tr)) { closeList(); html += "<hr>"; }
    else if (tr) { closeList(); html += "<p>" + inline(tr) + "</p>"; }
    else closeList();
  }
  if (code) html += "<pre><code>" + esc(buf) + "</code></pre>";
  closeList();
  return html;
}

/* 261219-1070 긴 글 카드화: 제목·핵심·예시로 나누고 내부 파일명/코레일 표기를 화면에서 없앤다 */
function busanText(s) {
  s = txtOf(s).replace(/<!--[\s\S]*?-->/g, "");
  return s
    .replace(/한국철도공사/g, "부산교통공사").replace(/코레일/g, "부산교통공사")
    .replace(/KORAIL/gi, "부산교통공사")
    .replace(/\b[\w.-]+\.(json|md|js|html|svg|png|jpg|py)\b/g, "")
    .replace(/\/mnt\/[^\s)]+/g, "").replace(/~\/\.hermes\/[^\s)]+/g, "");
}
function prettyMd(src) {
  var html = mdRender(busanText(src));
  var parts = html.split(/(?=<h[23]>)/).filter(function (x) { return x.trim(); });
  function labelBody(body) {
    var first = true;
    body = body.replace(/<blockquote>([\s\S]*?)<\/blockquote>/g,
      '<div class="sc-ex"><span class="sc-lab">예시</span>$1</div>');
    body = body.replace(/<p>([\s\S]*?)<\/p>/g, function (m, inner) {
      var plain = inner.replace(/<[^>]+>/g, "").trim();
      if (/^(예시|사례|예를 들면|예:)/.test(plain))
        return '<div class="sc-ex"><span class="sc-lab">예시</span><p>' + inner + "</p></div>";
      if (/^(왜|이유)/.test(plain)) return '<div class="sc-core"><span class="sc-lab">왜 그런지</span><p>' + inner + "</p></div>";
      if (/^(시험|출제)/.test(plain)) return '<div class="sc-warn"><span class="sc-lab">시험에서는</span><p>' + inner + "</p></div>";
      if (/^(주의|함정|실수)/.test(plain))
        return '<div class="sc-warn"><span class="sc-lab">주의</span><p>' + inner + "</p></div>";
      if (first && plain.length > 12) { first = false;
        return '<div class="sc-core"><span class="sc-lab">핵심</span><p>' + inner + "</p></div>"; }
      return m;
    });
    return body;
  }
  if (parts.length <= 1) return '<div class="study-card-flat">' + labelBody(html) + "</div>";
  return parts.map(function (p, i) {
    var m = p.match(/^<h[23]>([\s\S]*?)<\/h[23]>([\s\S]*)$/);
    if (!m) return '<div class="study-card-flat">' + labelBody(p) + "</div>";
    return '<details class="study-card"' + (i === 0 ? " open" : "") +
      '><summary><span class="sc-title">' + m[1] + '</span><span class="sc-chev">▾</span></summary>' +
      '<div class="sc-body">' + labelBody(m[2]) + "</div></details>";
  }).join("");
}

/* 즐겨찾기 */
