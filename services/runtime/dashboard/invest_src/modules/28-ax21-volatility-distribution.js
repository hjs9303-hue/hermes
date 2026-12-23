/* ===== 28-ax21-volatility-distribution.js — 변동성 구간별 TQQQ 과거 분포 (261217-AX21) =====
   VIX 주봉 종가 구간마다 그 뒤 TQQQ 1주·4주 움직임의 표본 수와 중앙값을 보여준다.
   과거 분포만 표시하며 매매 판단이나 VR 규칙 변경 근거로 쓰지 않는다. */
(function () {
  'use strict';
  if (window.__ax21VolatilityLoaded) return;
  window.__ax21VolatilityLoaded = true;
  var ROOT_ID = 'invest-ax21-root';
  var STYLE_ID = 'invest-ax21-style';
  var BUCKETS = [
    { label: '15 미만', lo: 0, hi: 15 },
    { label: '15–20', lo: 15, hi: 20 },
    { label: '20–25', lo: 20, hi: 25 },
    { label: '25–30', lo: 25, hi: 30 },
    { label: '30–40', lo: 30, hi: 40 },
    { label: '40 이상', lo: 40, hi: Infinity }
  ];
  var cache = null, inFlight = false;

  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function pctile(sorted, p) {
    if (!sorted.length) return null;
    var i = (sorted.length - 1) * p, lo = Math.floor(i), hi = Math.min(lo + 1, sorted.length - 1);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (i - lo);
  }
  function stats(values) {
    if (!values.length) return { n: 0, median: null, p25: null, p75: null, upRate: null };
    var a = values.slice().sort(function (x, y) { return x - y; });
    var up = a.filter(function (x) { return x > 0; }).length;
    return { n: a.length, median: pctile(a, 0.5), p25: pctile(a, 0.25), p75: pctile(a, 0.75), upRate: up / a.length * 100 };
  }
  function compute(tqqqBars, vixBars) { /* 261221-1638A 참값·배열·16진 날짜·종가가 표본에 섞임 방지, 가격수집·투자판단 아님 */
    var _barMap = function (bars) { var m = {}; (Array.isArray(bars) ? bars : []).forEach(function (b) { try { if (!b || typeof b !== 'object' || Array.isArray(b) || typeof b.date !== 'string') return; var _d = b.date.trim(), _dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(_d); if (!_dm) return; var _dt = new Date(Date.UTC(+_dm[1], +_dm[2] - 1, +_dm[3])); if (_dt.getUTCFullYear() !== +_dm[1] || _dt.getUTCMonth() !== +_dm[2] - 1 || _dt.getUTCDate() !== +_dm[3]) return; var _c = (typeof b.close === 'number' && isFinite(b.close)) ? b.close : ((typeof b.close === 'string' && /^\d+(\.\d+)?$/.test(b.close.trim())) ? Number(b.close.trim()) : NaN); if (isNum(_c) && _c > 0) m[_d] = _c; } catch (e) {} }); return m; };
    var t = _barMap(tqqqBars), v = _barMap(vixBars);
    var dates = Object.keys(t).filter(function (d) { return d in v; }).sort();
    var rows = BUCKETS.map(function (bucket) {
      var r1 = [], r4 = [];
      dates.forEach(function (d, i) {
        if (v[d] < bucket.lo || v[d] >= bucket.hi) return;
        if (i + 1 < dates.length) r1.push((t[dates[i + 1]] / t[d] - 1) * 100);
        if (i + 4 < dates.length) r4.push((t[dates[i + 4]] / t[d] - 1) * 100);
      });
      return { label: bucket.label, lo: bucket.lo, hi: bucket.hi, week1: stats(r1), week4: stats(r4) };
    });
    var lastDate = dates.length ? dates[dates.length - 1] : null;
    return {
      rows: rows,
      from: dates.length ? dates[0] : null,
      to: lastDate,
      total: dates.length,
      latestVix: lastDate ? v[lastDate] : null
    };
  }
  function fmt(v) {
    if (!isNum(v)) return '미확인';
    return (v > 0 ? '+' : '') + v.toFixed(2) + '%';
  }
  function cell(s) {
    if (!s || !s.n) return '<div class="ax21-num">미확인</div><div class="ax21-sub">표본 0</div>';
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    var rateTxt = (trustOn && s.n < 5) ? '표본 부족 (5주 미만)' : (s.upRate.toFixed(1) + '%');
    return '<div class="ax21-num">' + fmt(s.median) + '</div>'
      + '<div class="ax21-sub">가운데 절반 ' + fmt(s.p25) + ' ~ ' + fmt(s.p75) + '<br>오른 비율 ' + rateTxt + '</div>';
  }
  function renderHtml(data) {
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    var rows = data.rows.map(function (r) {
      var current = isNum(data.latestVix) && data.latestVix >= r.lo && data.latestVix < r.hi;
      return '<div class="ax21-row' + (current ? ' ax21-current' : '') + '">'
        + '<div><div class="ax21-bucket">VIX ' + esc(r.label) + (current ? ' <span class="ax21-now">지금</span>' : '') + '</div>'
        + '<div class="ax21-sub">표본 ' + r.week1.n + '주</div></div>'
        + '<div>' + cell(r.week1) + '</div>'
        + '<div>' + cell(r.week4) + '</div></div>';
    }).join('');
    var body = '<div class="ax21-head"><div>VIX 구간</div><div>뒤 1주</div><div>뒤 4주</div></div>'
      + rows
      + '<div class="note">기간 ' + esc(data.from || '미확인') + ' ~ ' + esc(data.to || '미확인')
      + ' · 겹치는 주 ' + data.total + '개 · 최근 VIX ' + (isNum(data.latestVix) ? data.latestVix.toFixed(2) : '미확인')
      + ' · 출처 기존 일봉 API의 TQQQ·^VIX 주봉 종가(수정주가 표시). '
      + '4주 표본은 서로 겹쳐 독립 표본이 아니고, 표본이 적은 구간은 흔들림이 커요. '
      + '과거 분포일 뿐 매매 판단이나 VR 규칙을 바꾸는 근거가 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax21-reload" type="button">새로고침</button></div>';
    if (trustOn) {
      return '<div class="card ax21-card"><details class="trust-fold"><summary>변동성 구간별 TQQQ 과거 움직임 <span class="hint">VIX 구간 뒤 1주·4주</span></summary>' + body + '</details></div>';
    }
    return '<div class="card ax21-card"><h2>변동성 구간별 TQQQ 과거 움직임 '
      + '<span class="hint">VIX 구간 뒤 1주·4주 중앙값</span></h2>' + body + '</div>';
  }
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax21-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax21-head,#' + ROOT_ID + ' .ax21-row{display:grid;grid-template-columns:1.05fr 1fr 1fr;gap:8px;align-items:start}',
      '#' + ROOT_ID + ' .ax21-head{font-size:12px;font-weight:800;color:#5C574B;padding:6px 8px;border-bottom:1px solid #DDD3BE}',
      '#' + ROOT_ID + ' .ax21-row{padding:9px 8px;border-bottom:1px solid #EEE6D6}',
      '#' + ROOT_ID + ' .ax21-current{background:#FFF7E6;border-radius:10px;outline:1px solid #E8C87A}',
      '#' + ROOT_ID + ' .ax21-bucket{font-weight:800;font-size:14px}',
      '#' + ROOT_ID + ' .ax21-now{font-size:11px;background:#B3261E;color:#fff;border-radius:999px;padding:1px 7px;vertical-align:1px}',
      '#' + ROOT_ID + ' .ax21-num{font-weight:800;font-size:16px}',
      '#' + ROOT_ID + ' .ax21-sub{font-size:11.5px;line-height:1.45;color:#5C574B;margin-top:2px}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
  }
  function fetchSeries(ticker) {
    return fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1w',
      { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
  }
  function load(root, force) {
    if (inFlight) return;
    if (!force && cache) { paint(root, cache); return; }
    inFlight = true;
    root.innerHTML = '<div class="card"><h2>변동성 구간별 TQQQ 과거 움직임</h2><div class="empty">주봉 자료를 불러오는 중이에요…</div></div>';
    Promise.all([fetchSeries('TQQQ'), fetchSeries('^VIX')]).then(function (all) {
      inFlight = false;
      cache = compute(all[0].bars, all[1].bars);
      paint(root, cache);
    }).catch(function () {
      inFlight = false;
      root.innerHTML = '<div class="card"><h2>변동성 구간별 TQQQ 과거 움직임</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>';
    });
  }
  function paint(root, data) {
    root.innerHTML = renderHtml(data);
    var btn = document.getElementById('ax21-reload');
    if (btn) btn.onclick = function () { load(root, true); };
  }
  function ensure() {
    injectStyle();
    var view = document.getElementById('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = document.getElementById(ROOT_ID);
    if (root && view.contains(root)) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
  else ensure();
  setInterval(ensure, 700);
  try { window.addEventListener('invest:chart-reload', function () { var r = document.getElementById(ROOT_ID); if (r) load(r, true); }); } catch (e) {}
  window.AX21VolatilityDistribution = { compute: compute, renderHtml: renderHtml, stats: stats };
})();
