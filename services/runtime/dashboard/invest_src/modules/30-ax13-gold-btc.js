/* ===== 30-ax13-gold-btc.js — 금과 비트코인 위험선호 비교와 TQQQ 상관 (261217-AX13) =====
   GLD(금)·BTC-USD·TQQQ 일봉 종가의 최근 90거래일 일간수익률 상관을 보여준다.
   숫자만 표시하며 매매 판단은 넣지 않는다. 자료가 없으면 미확인으로 적는다. */
(function () {
  'use strict';
  if (window.__ax13GoldBtcLoaded) return;
  window.__ax13GoldBtcLoaded = true;
  var ROOT_ID = 'invest-ax13-root';
  var STYLE_ID = 'invest-ax13-style';
  var WINDOW = 90;
  var cache = null, inFlight = false;

  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function seriesMap(bars) { /* 261221-1641A 참값·배열·없는 날짜·16진 종가가 표본에 섞임 방지, 가격수집·투자판단 아님 */
    var m = {};
    (Array.isArray(bars) ? bars : []).forEach(function (b) {
      try { if (!b || typeof b !== 'object' || Array.isArray(b) || typeof b.date !== 'string') return; var _d = b.date.trim(), _dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(_d); if (!_dm) return; var _dt = new Date(Date.UTC(+_dm[1], +_dm[2] - 1, +_dm[3])); if (_dt.getUTCFullYear() !== +_dm[1] || _dt.getUTCMonth() !== +_dm[2] - 1 || _dt.getUTCDate() !== +_dm[3]) return; var _c = (typeof b.close === 'number' && isFinite(b.close)) ? b.close : ((typeof b.close === 'string' && /^\d+(\.\d+)?$/.test(b.close.trim())) ? Number(b.close.trim()) : NaN); if (isNum(_c) && _c > 0) m[_d] = _c; } catch (e) {}
    });
    return m;
  }
  function _setHtml(root, html) { try { if (root) root.innerHTML = html; } catch (e) {} }
  function corr(xs, ys) {
    var n = Math.min(xs.length, ys.length);
    if (n < 10) return null;
    var mx = 0, my = 0, i;
    for (i = 0; i < n; i++) { mx += xs[i]; my += ys[i]; }
    mx /= n; my /= n;
    var sxy = 0, sxx = 0, syy = 0;
    for (i = 0; i < n; i++) {
      var dx = xs[i] - mx, dy = ys[i] - my;
      sxy += dx * dy; sxx += dx * dx; syy += dy * dy;
    }
    if (!sxx || !syy) return null;
    return sxy / Math.sqrt(sxx * syy);
  }
  function compute(goldBars, btcBars, tqqqBars) {
    var g = seriesMap(goldBars), b = seriesMap(btcBars), t = seriesMap(tqqqBars);
    var dates = Object.keys(t).filter(function (d) { return d in g && d in b; }).sort();
    var used = dates.slice(-(WINDOW + 1));
    function returns(m) {
      var out = [];
      for (var i = 1; i < used.length; i++) out.push(Math.log(m[used[i]] / m[used[i - 1]]));
      return out;
    }
    function change(m) {
      if (used.length < 2) return null;
      return (m[used[used.length - 1]] / m[used[0]] - 1) * 100;
    }
    var rg = returns(g), rb = returns(b), rt = returns(t);
    return {
      from: used.length ? used[0] : null,
      to: used.length ? used[used.length - 1] : null,
      n: Math.max(0, used.length - 1),
      goldChange: change(g), btcChange: change(b), tqqqChange: change(t),
      goldTqqq: corr(rg, rt), btcTqqq: corr(rb, rt), goldBtc: corr(rg, rb)
    };
  }
  function fmtPct(v) { return isNum(v) ? (v > 0 ? '+' : '') + v.toFixed(1) + '%' : '미확인'; }
  function fmtCorr(v) { return isNum(v) ? v.toFixed(2) : '미확인'; }
  function renderHtml(d) {
    function row(name, change, c) {
      return '<div class="ax13-row"><div class="ax13-name">' + esc(name) + '</div>'
        + '<div>' + fmtPct(change) + '</div><div>' + fmtCorr(c) + '</div></div>';
    }
    return '<div class="card ax13-card"><h2>금과 비트코인, TQQQ와 얼마나 같이 움직였나 '
      + '<span class="hint">최근 90거래일</span></h2>'
      + '<div class="ax13-head"><div>자산</div><div>기간 변화</div><div>TQQQ와 상관</div></div>'
      + row('금 (GLD)', d.goldChange, d.goldTqqq)
      + row('비트코인 (BTC-USD)', d.btcChange, d.btcTqqq)
      + row('TQQQ', d.tqqqChange, 1)
      + '<div class="note">금과 비트코인끼리 상관은 ' + fmtCorr(d.goldBtc) + '예요. '
      + '상관은 -1~1 사이로, 1에 가까울수록 같은 방향, 0 근처면 따로, 음수면 반대 방향으로 움직였다는 뜻이에요. '
      + '기간 ' + esc(d.from || '미확인') + ' ~ ' + esc(d.to || '미확인') + ' · 일간수익률 ' + d.n + '개 · '
      + '출처 기존 일봉 API(GLD·BTC-USD·TQQQ 종가). 세 자산이 모두 있는 거래일만 썼고, '
      + '과거 움직임일 뿐 앞으로도 같다는 뜻이나 매매 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax13-reload" type="button">새로고침</button></div></div>';
  }
  function injectStyle() {
    try {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax13-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax13-head,#' + ROOT_ID + ' .ax13-row{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:8px;align-items:center}',
      '#' + ROOT_ID + ' .ax13-head{font-size:12px;font-weight:800;color:#5C574B;padding:6px 8px;border-bottom:1px solid #DDD3BE}',
      '#' + ROOT_ID + ' .ax13-row{padding:9px 8px;border-bottom:1px solid #EEE6D6;font-weight:700}',
      '#' + ROOT_ID + ' .ax13-name{font-weight:800}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
    } catch (e) {}
  }
  function fetchSeries(ticker) {
    try {
      return Promise.resolve(fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1d',
        { headers: { Accept: 'application/json' }, cache: 'no-store' }))
        .then(function (r) { if (!r || !r.ok) throw new Error('HTTP ' + (r && r.status)); return r.json(); });
    } catch (e) { return Promise.reject(e); }
  }
  function load(root, force) {
    if (inFlight) return;
    if (!force && cache) { paint(root, cache); return; }
    inFlight = true;
    _setHtml(root, '<div class="card"><h2>금과 비트코인, TQQQ와 얼마나 같이 움직였나</h2><div class="empty">일봉 자료를 불러오는 중이에요…</div></div>');
    var req;
    try { req = Promise.all([fetchSeries('GLD'), fetchSeries('BTC-USD'), fetchSeries('TQQQ')]); }
    catch (e) { req = Promise.reject(e); }
    req.then(function (all) {
      inFlight = false;
      try { cache = compute(all && all[0] && all[0].bars, all && all[1] && all[1].bars, all && all[2] && all[2].bars); }
      catch (e) { cache = compute([], [], []); }
      paint(root, cache);
    }).catch(function () {
      inFlight = false;
      _setHtml(root, '<div class="card"><h2>금과 비트코인, TQQQ와 얼마나 같이 움직였나</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>');
    });
  }
  function paint(root, data) {
    var html;
    try { html = renderHtml(data || {}); } catch (e) { html = '<div class="card"><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'; }
    _setHtml(root, html);
    var btn = null;
    try { btn = document.getElementById('ax13-reload'); } catch (e) {}
    try { if (btn) btn.onclick = function () { load(root, true); }; } catch (e) {}
  }
  function ensure() {
    try { injectStyle(); } catch (e) {}
    var view = null;
    try { view = document.getElementById('view'); } catch (e) { return; }
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = null;
    try { root = document.getElementById(ROOT_ID); } catch (e) {}
    try { if (root && view.contains(root)) return; } catch (e) {}
    if (!root) { try { root = document.createElement('div'); root.id = ROOT_ID; } catch (e) { return; } }
    try { view.appendChild(root); } catch (e) { return; }
    try { load(root, false); } catch (e) { inFlight = false; }
  }
  try {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
    else ensure();
  } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  window.AX13GoldBtc = { compute: compute, renderHtml: renderHtml, corr: corr };
})();
