/* ===== 32-ax20-correlation-heatmap.js — 자산 상관관계 히트맵 (261217-AX20) =====
   S&P500(SPY)·미국채(TLT)·금(GLD)·달러(UUP)·원유(USO)·BTC(BTC-USD)·TQQQ·SOXL
   일봉 종가의 일간수익률 상관을 최근 30·90·180거래일(기본 90)로 보여준다.
   숫자만 표시하며 매매 판단은 넣지 않는다. 자료가 없으면 미확인으로 적는다. */
(function () {
  'use strict';
  try { if (typeof window === 'undefined' || !window || window.__ax20CorrLoaded) return; window.__ax20CorrLoaded = true; } catch (e) { return; } /* 261220-2129A */
  var ROOT_ID = 'invest-ax20-root';
  var STYLE_ID = 'invest-ax20-style';
  var ASSETS = [
    { ticker: 'SPY', name: 'S&P500' },
    { ticker: 'TLT', name: '미국채' },
    { ticker: 'GLD', name: '금' },
    { ticker: 'UUP', name: '달러' },
    { ticker: 'USO', name: '원유' },
    { ticker: 'BTC-USD', name: 'BTC' },
    { ticker: 'TQQQ', name: 'TQQQ' },
    { ticker: 'SOXL', name: 'SOXL' }
  ];
  var WINDOWS = [30, 90, 180];
  var win = 90;
  var cache = null, inFlight = false;

  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    try { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    }); } catch (e) { return ''; }
  }
  function _ax20El(id) { try { return (typeof document !== 'undefined' && document && typeof document.getElementById === 'function') ? document.getElementById(id) : null; } catch (e) { return null; } }
  function _ax20SetHtml(el, html) { if (!el) return false; try { el.innerHTML = html; return true; } catch (e) { return false; } }
  function seriesMap(bars) {
    var m = {};
    (Array.isArray(bars) ? bars : []).forEach(function (b) {
      try { if (!b || typeof b !== 'object' || Array.isArray(b) || typeof b.date !== 'string') return; var _d = b.date.trim(), _dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(_d); if (!_dm) return; var _dt = new Date(Date.UTC(+_dm[1], +_dm[2] - 1, +_dm[3])); if (_dt.getUTCFullYear() !== +_dm[1] || _dt.getUTCMonth() !== +_dm[2] - 1 || _dt.getUTCDate() !== +_dm[3]) return; var _c = (typeof b.close === 'number' && isFinite(b.close)) ? b.close : ((typeof b.close === 'string' && /^\d+(\.\d+)?$/.test(b.close.trim())) ? Number(b.close.trim()) : NaN); if (isNum(_c) && _c > 0) m[_d] = _c; } catch (e) {} /* 261221-1710A 참값·배열·없는 날짜·16진 종가가 상관 표본에 섞임 방지, 가격수집·투자판단 아님 */
    });
    return m;
  }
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
  function compute(allBars, w) {
    var maps = (Array.isArray(allBars) ? allBars : []).map(seriesMap);
    while (maps.length < ASSETS.length) maps.push({});
    var dates = Object.keys(maps[0]).filter(function (d) {
      return maps.every(function (m) { return d in m; });
    }).sort();
    var used = dates.slice(-(w + 1));
    var rets = maps.map(function (m) {
      var out = [];
      for (var i = 1; i < used.length; i++) out.push(Math.log(m[used[i]] / m[used[i - 1]]));
      return out;
    });
    var matrix = ASSETS.map(function (_, i) {
      return ASSETS.map(function (_, j) { return i === j ? 1 : corr(rets[i], rets[j]); });
    });
    return {
      matrix: matrix, win: w,
      from: used.length ? used[0] : null,
      to: used.length ? used[used.length - 1] : null,
      n: Math.max(0, used.length - 1)
    };
  }
  function cellStyle(v) {
    if (!isNum(v)) return '';
    var a = Math.min(1, Math.abs(v)).toFixed(2);
    return v >= 0
      ? 'background:rgba(194,65,12,' + a + ');color:' + (v > 0.55 ? '#FFFFFF' : '#1B1913')
      : 'background:rgba(29,78,216,' + a + ');color:' + (v < -0.55 ? '#FFFFFF' : '#1B1913');
  }
  function renderHtml(d) {
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    if (!d || typeof d !== 'object' || !Array.isArray(d.matrix)) d = { matrix: ASSETS.map(function () { return ASSETS.map(function () { return null; }); }), win: win, from: null, to: null, n: 0 };
    var head = '<tr><th></th>' + ASSETS.map(function (a) {
      return '<th>' + esc(a.name) + '</th>';
    }).join('') + '</tr>';
    var rows = ASSETS.map(function (a, i) {
      var cells = (Array.isArray(d.matrix[i]) ? d.matrix[i] : []).map(function (v) {
        return '<td style="' + cellStyle(v) + '">' + (isNum(v) ? v.toFixed(2) : '미확인') + '</td>';
      }).join('');
      return '<tr><th class="ax20-name">' + esc(a.name) + '</th>' + cells + '</tr>';
    }).join('');
    var btns = WINDOWS.map(function (w) {
      return '<button class="btn sm ' + (w === d.win ? '' : 'ghost') + '" data-ax20-win="' + w
        + '" type="button">' + w + '일</button>';
    }).join(' ');
    var body = '<div class="row" style="margin:4px 0 8px">' + btns + '</div>'
      + '<div class="ax20-wrap"><table class="ax20-table"><thead>' + head + '</thead>'
      + '<tbody>' + rows + '</tbody></table></div>'
      + '<div class="note">붉을수록 같은 방향, 푸를수록 반대 방향으로 움직였다는 뜻이에요. '
      + '1에 가까우면 분산 효과가 작고, 0 근처나 음수면 따로 움직인 편이에요. '
      + '기간 ' + esc(d.from || '미확인') + ' ~ ' + esc(d.to || '미확인')
      + ' · 여덟 자산이 모두 있는 거래일 일간수익률 ' + d.n + '개 · '
      + '출처 기존 일봉 API(SPY·TLT·GLD·UUP·USO·BTC-USD·TQQQ·SOXL 종가). '
      + '과거 움직임일 뿐 앞으로도 같다는 뜻이나 매매 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax20-reload" type="button">새로고침</button></div>';
    if (trustOn) {
      return '<div class="card ax20-card"><details class="trust-fold"><summary>자산 상관관계 히트맵 (8×8) <span class="hint">최근 ' + d.win + '거래일</span></summary>' + body + '</details></div>';
    }
    return '<div class="card ax20-card"><h2>자산 상관관계 히트맵 '
      + '<span class="hint">최근 ' + d.win + '거래일</span></h2>' + body + '</div>';
  }
  function injectStyle() {
    try {
    if (typeof document === 'undefined' || !document || typeof document.createElement !== 'function' || !document.head) return;
    if (_ax20El(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax20-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax20-wrap{overflow-x:auto}',
      '#' + ROOT_ID + ' .ax20-table{border-collapse:collapse;font-size:11px;min-width:520px;width:100%}',
      '#' + ROOT_ID + ' .ax20-table th,#' + ROOT_ID + ' .ax20-table td{padding:6px 4px;text-align:center;border:1px solid #EEE6D6;font-weight:700}',
      '#' + ROOT_ID + ' .ax20-table thead th{background:#F7F2E7;color:#5C574B}',
      '#' + ROOT_ID + ' .ax20-name{background:#F7F2E7;text-align:left;white-space:nowrap}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
    } catch (e) {}
  }
  function fetchSeries(ticker) {
    var _f; try { _f = fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1d',
      { headers: { Accept: 'application/json' }, cache: 'no-store' }); } catch (e) { return Promise.reject(e); }
    return Promise.resolve(_f).then(function (r) { if (!r || !r.ok) throw new Error('HTTP ' + (r && r.status)); return r.json(); });
  }
  function load(root, force) {
    if (inFlight || !root) return;
    if (!force && cache) { try { paint(root, compute(cache, win)); } catch (e) { _ax20SetHtml(root, '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'); } return; }
    inFlight = true;
    _ax20SetHtml(root, '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">일봉 자료를 불러오는 중이에요…</div></div>');
    Promise.all(ASSETS.map(function (a) { return fetchSeries(a.ticker); })).then(function (all) {
      inFlight = false;
      cache = (Array.isArray(all) ? all : []).map(function (x) { try { return x && x.bars; } catch (e) { return null; } });
      paint(root, compute(cache, win));
    }).catch(function () {
      inFlight = false;
      _ax20SetHtml(root, '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>');
    });
  }
  function paint(root, data) {
    if (!root) return;
    var html; try { html = renderHtml(data); } catch (e) { html = '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'; }
    _ax20SetHtml(root, html);
    var btn = _ax20El('ax20-reload');
    try { if (btn) btn.onclick = function () { load(root, true); }; } catch (e) {}
    var wins = []; try { wins = (typeof root.querySelectorAll === 'function' && root.querySelectorAll('[data-ax20-win]')) || []; } catch (e) { wins = []; }
    for (var i = 0; i < wins.length; i++) {
      try { wins[i].onclick = function () {
        try { var _wRaw = this.getAttribute('data-ax20-win'); win = (_wRaw === '30' || _wRaw === '90' || _wRaw === '180') ? Number(_wRaw) : 90; } catch (e) { win = 90; } /* 261221-1742A 기간값 허용목록 밖이면 기본 90, 주문·투자판단 아님 */
        try { if (cache) paint(root, compute(cache, win)); else load(root, false); } catch (e) {}
      }; } catch (e) {}
    }
  }
  function ensure() {
    try {
    injectStyle();
    var view = _ax20El('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = _ax20El(ROOT_ID);
    if (root && typeof view.contains === 'function' && view.contains(root)) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
    } catch (e) {}
  }
  try { if (typeof document !== 'undefined' && document && document.readyState === 'loading' && typeof document.addEventListener === 'function') document.addEventListener('DOMContentLoaded', ensure); else ensure(); } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  try { window.addEventListener('invest:chart-reload', function () { var r = _ax20El(ROOT_ID); if (r) load(r, true); }); } catch (e) {}
  try { window.AX20Corr = { compute: compute, renderHtml: renderHtml }; } catch (e) {}
})();
