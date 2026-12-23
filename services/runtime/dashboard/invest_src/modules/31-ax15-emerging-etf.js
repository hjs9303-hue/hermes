/* ===== 31-ax15-emerging-etf.js — 신흥국 ETF 상대강도 (261217-AX15) =====
   EWZ(브라질)·INDA(인도)·VNM(베트남)·EWJ(일본)와 코스피(^KS11)의
   같은 기간(공통 거래일 최근 90일) 변화와 고점 대비 낙폭을 한 표로 보여준다.
   숫자만 표시하며 매매 판단은 넣지 않는다. 자료가 없으면 미확인으로 적는다. */
(function () {
  'use strict';
  try { if (window.__ax15EmergingLoaded) return; window.__ax15EmergingLoaded = true; } catch (e) {} /* 261220-2102A */
  function _el(id) { try { return document.getElementById(id); } catch (e) { return null; } }
  function _setHtml(el, html) { try { if (el) el.innerHTML = html; } catch (e) {} }
  var ROOT_ID = 'invest-ax15-root';
  var STYLE_ID = 'invest-ax15-style';
  var WINDOW = 90;
  var ASSETS = [
    { ticker: 'EWZ', name: '브라질 (EWZ)' },
    { ticker: 'INDA', name: '인도 (INDA)' },
    { ticker: 'VNM', name: '베트남 (VNM)' },
    { ticker: 'EWJ', name: '일본 (EWJ)' },
    { ticker: '^KS11', name: '코스피 (^KS11)' }
  ];
  var cache = null, inFlight = false;
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function seriesMap(bars) {
    var m = {};
    (Array.isArray(bars) ? bars : []).forEach(function (b) {
      try { var _d=b&&b.date,_c=b&&b.close; if (typeof _d==='string' && /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(_d) && (typeof _c==='number'||(typeof _c==='string'&&_c.trim()!=='')) && isNum(Number(_c)) && Number(_c) > 0) m[_d] = Number(_c); } catch (e) {} /* 261220-2259A 깨진 날짜·참거짓 가격 제외 */
    });
    return m;
  }
  function compute(allBars) {
    var maps = ASSETS.map(function (_, i) { try { return seriesMap(Array.isArray(allBars) ? allBars[i] : null); } catch (e) { return {}; } });
    var dates = Object.keys(maps[0]).filter(function (d) {
      return maps.every(function (m) { return d in m; });
    }).sort();
    var used = dates.slice(-WINDOW);
    var rows = ASSETS.map(function (a, i) {
      if (used.length < 2) return { name: a.name, change: null, drawdown: null, last: null };
      var vals = used.map(function (d) { return maps[i][d]; });
      var peak = Math.max.apply(null, vals);
      var last = vals[vals.length - 1];
      return {
        name: a.name,
        change: (last / vals[0] - 1) * 100,
        drawdown: peak > 0 ? (last / peak - 1) * 100 : null,
        last: last
      };
    });
    return { rows: rows, from: used.length ? used[0] : null, to: used.length ? used[used.length - 1] : null, n: used.length };
  }
  function fmtPct(v) { return isNum(v) ? (v > 0 ? '+' : '') + v.toFixed(1) + '%' : '미확인'; }
  function renderHtml(d) {
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    var rows = (d && Array.isArray(d.rows) ? d.rows : []).map(function (r) { r = r || {};
      return '<div class="ax15-row"><div class="ax15-name">' + esc(r.name) + '</div>'
        + '<div>' + fmtPct(r.change) + '</div><div>' + fmtPct(r.drawdown) + '</div></div>';
    }).join('');
    var body = '<div class="ax15-head"><div>자산</div><div>기간 변화</div><div>기간 고점 대비</div></div>'
      + rows
      + '<div class="note">기간 ' + esc(d.from || '미확인') + ' ~ ' + esc(d.to || '미확인')
      + ' · 다섯 자산이 모두 있는 거래일 ' + d.n + '개 · 출처 기존 일봉 API(EWZ·INDA·VNM·EWJ·^KS11 종가). '
      + '달러 약세 때 신흥국 자산이 상대적으로 강해지는 경향과 나란히 보는 분산 공부 재료예요. '
      + '과거 움직임일 뿐 앞으로도 같다는 뜻이나 매매 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax15-reload" type="button">새로고침</button></div>';
    if (trustOn) {
      return '<div class="card ax15-card"><details class="trust-fold"><summary>신흥국 ETF와 코스피, 같은 기간 얼마나 움직였나 <span class="hint">최근 90거래일</span></summary>' + body + '</details></div>';
    }
    return '<div class="card ax15-card"><h2>신흥국 ETF와 코스피, 같은 기간 얼마나 움직였나 '
      + '<span class="hint">최근 90거래일</span></h2>' + body + '</div>';
  }
  function injectStyle() {
    try {
    if (_el(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax15-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax15-head,#' + ROOT_ID + ' .ax15-row{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:8px;align-items:center}',
      '#' + ROOT_ID + ' .ax15-head{font-size:12px;font-weight:800;color:#5C574B;padding:6px 8px;border-bottom:1px solid #DDD3BE}',
      '#' + ROOT_ID + ' .ax15-row{padding:9px 8px;border-bottom:1px solid #EEE6D6;font-weight:700}',
      '#' + ROOT_ID + ' .ax15-name{font-weight:800}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
    } catch (e) {}
  }
  function fetchSeries(ticker) {
    try {
      return Promise.resolve(fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1d',
        { headers: { Accept: 'application/json' }, cache: 'no-store' }))
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
    } catch (e) { return Promise.reject(e); }
  }
  function load(root, force) {
    if (inFlight) return;
    if (!force && cache) { paint(root, cache); return; }
    inFlight = true;
    _setHtml(root, '<div class="card"><h2>신흥국 ETF와 코스피</h2><div class="empty">일봉 자료를 불러오는 중이에요…</div></div>');
    Promise.all(ASSETS.map(function (a) { return fetchSeries(a.ticker); })).then(function (all) {
      inFlight = false;
      cache = compute((Array.isArray(all) ? all : []).map(function (x) { try { return x && x.bars; } catch (e) { return null; } }));
      paint(root, cache);
    }).catch(function () {
      inFlight = false;
      _setHtml(root, '<div class="card"><h2>신흥국 ETF와 코스피</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>');
    });
  }
  function paint(root, data) {
    var html;
    try { html = renderHtml(data); } catch (e) { html = '<div class="card"><h2>신흥국 ETF와 코스피</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'; }
    _setHtml(root, html);
    var btn = _el('ax15-reload');
    try { if (btn) btn.onclick = function () { try { load(root, true); } catch (e) {} }; } catch (e) {}
  }
  function ensure() {
    try {
    injectStyle();
    var view = _el('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = _el(ROOT_ID);
    var contained = false;
    try { contained = !!(root && view.contains(root)); } catch (e) {}
    if (contained) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
    } catch (e) {}
  }
  try {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
    else ensure();
  } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  try { window.addEventListener('invest:chart-reload', function () { var r = _el(ROOT_ID); if (r) load(r, true); }); } catch (e) {}
  try { window.AX15Emerging = { compute: compute, renderHtml: renderHtml }; } catch (e) {}
})();
