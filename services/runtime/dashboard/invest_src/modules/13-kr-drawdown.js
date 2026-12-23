/* ============================================================
   261217-AX14 · 코스피·코스닥·삼성전자 3종 낙폭 카드 + 국내 비중 자리
   - #tab-charts 안의 #invest-kr-drawdown-root 에 직접 그린다.
   - 데이터: /api/investment/kr-drawdown (Yahoo Finance, 실패 시 캐시 날짜 배지)
   - 정보 표시 전용(사라·팔라·목표가 판단 없음).
   ============================================================ */
(function () {
  'use strict';
  if (window.__investKrDrawdownLoaded) return;
  window.__investKrDrawdownLoaded = true;

  var API = '/api/investment/kr-drawdown';
  var ROOT_ID = 'invest-kr-drawdown-root';
  var STYLE_ID = 'invest-kr-drawdown-style';
  var WEIGHT_KEY = 'hermes_kr_asset_weight_pct';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) {
    return typeof v === 'number' && isFinite(v);
  }
  function fmtVal(v, digits, unit) {
    if (!isNum(v)) return '미확인';
    var dg = Math.max(0, Math.min(10, Math.floor(Number(digits) || 0))); /* 261220-2036A */
    var s; try { s = Number(v).toLocaleString('ko-KR', { minimumFractionDigits: dg, maximumFractionDigits: dg }); } catch (e) { s = String(v); }
    return unit === '원' ? (s + '원') : s;
  }
  function chgHtml(delta) {
    if (!isNum(delta)) return '<span class="kd-flat">미확인</span>';
    var cls = delta > 0 ? 'up' : (delta < 0 ? 'down' : 'flat');
    var arrow = delta > 0 ? '▲' : (delta < 0 ? '▼' : '–');
    return '<span class="kd-chg ' + cls + '">' + arrow + ' ' + Math.abs(delta).toFixed(2) + '%</span>';
  }
  function sparkSvg(series) {
    var pts = Array.isArray(series) ? series.filter(function (p) { return p && isNum(p.value); }) : []; /* 261220-2036A */
    if (pts.length < 2) return '<div class="kd-nochart">추이 자료 미확인</div>';
    var W = 180, H = 44, pad = 4;
    var vals = pts.map(function (p) { return p.value; });
    var mn = Math.min.apply(null, vals);
    var mx = Math.max.apply(null, vals);
    if (mn === mx) { mn -= 1; mx += 1; }
    var coords = pts.map(function (p, i) {
      var x = pad + (i / (pts.length - 1)) * (W - pad * 2);
      var y = pad + (1 - (p.value - mn) / (mx - mn)) * (H - pad * 2);
      return x.toFixed(1) + ',' + y.toFixed(1);
    });
    var last = pts[pts.length - 1].value;
    var first = pts[0].value;
    var color = last >= first ? '#16a34a' : '#e11d48';
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" aria-hidden="true">'
      + '<polyline fill="none" stroke="' + color + '" stroke-width="1.8" points="' + coords.join(' ') + '"/>'
      + '</svg>';
  }

  function loadWeight() {
    try {
      var raw = localStorage.getItem(WEIGHT_KEY);
      if (typeof raw !== 'string' || !/^-?\d+(\.\d+)?$/.test(raw.trim())) return 20; /* 261221-1503A 16진·지수·공백 비중이 엉뚱한 값으로 보임 방지, 가격 수집·판단 아님 */
      var n = Number(raw.trim());
      if (!isFinite(n)) return 20;
      return Math.max(0, Math.min(100, Math.round(n * 10) / 10));
    } catch (e) {
      return 20;
    }
  }
  function saveWeight(v) {
    try {
      localStorage.setItem(WEIGHT_KEY, String(v));
    } catch (e) {}
  }

  function renderTile(item) {
    if (!item || !item.ok) {
      var title = (item && item.name) ? item.name : '국내 지표';
      var sym = (item && item.symbol) ? item.symbol : '';
      return '<div class="kd-tile">'
        + '<div class="kd-th"><span>' + esc(title) + ' <small>' + esc(sym) + '</small></span>'
        + '<span class="kd-badge kd-bad">수집 실패 · 미확인</span></div>'
        + '<div class="kd-val">미확인</div>'
        + '<div class="kd-sub">1년 고점 대비 낙폭: 미확인</div>'
        + '<div class="kd-meta">기준일: 미확인 · 출처: 미확인</div>'
        + '</div>';
    }
    var dd = isNum(item.drawdown_pct) ? (item.drawdown_pct.toFixed(2) + '%') : '미확인';
    var ddTone = isNum(item.drawdown_pct) && item.drawdown_pct <= -20 ? 'kd-dd-deep'
      : (isNum(item.drawdown_pct) && item.drawdown_pct <= -10 ? 'kd-dd-mid' : 'kd-dd-ok');
    var dateBadge = item.stale
      ? '<span class="kd-badge kd-warn">수집 실패 · 기준일 ' + esc(item.date || '미확인') + ' 캐시</span>'
      : '<span class="kd-badge kd-ok">기준일 ' + esc(item.date || '미확인') + '</span>';
    return '<div class="kd-tile">'
      + '<div class="kd-th"><span>' + esc(item.name) + ' <small>' + esc(item.symbol) + '</small></span>' + dateBadge + '</div>'
      + '<div class="kd-row"><span class="kd-val">' + esc(fmtVal(item.value, item.digits, item.unit)) + '</span>' + chgHtml(item.change_pct) + '</div>'
      + '<div class="kd-dd ' + ddTone + '">1년 고점 대비 낙폭 <b>' + esc(dd) + '</b></div>'
      + '<div class="kd-sub">1년 최고 ' + esc(fmtVal(item.peak_52w, item.digits, item.unit))
      + (item.peak_date ? (' (' + esc(item.peak_date) + ')') : '') + '</div>'
      + '<div class="kd-spark">' + sparkSvg(item.series) + '</div>'
      + '<div class="kd-meta">출처: ' + esc(item.source || 'Yahoo Finance') + '</div>'
      + '</div>';
  }

  function render(root, data) {
    var items = (data && data.items) || {};
    var order = ['kospi', 'kosdaq', 'samsung'];
    var tiles = order.map(function (k) { return renderTile(items[k]); }).join('');
    var w = loadWeight();
    var rest = Math.round((100 - w) * 10) / 10;
    var staleTop = (data && data.stale)
      ? '<span class="kd-badge kd-warn">일부 국내 수집 실패 · 캐시 날짜 표시</span>'
      : '<span class="kd-badge kd-ok">국내 3종 정상</span>';

    try { root.innerHTML = ''
      + '<section class="kd-card" id="kd-card" aria-labelledby="kd-title">'
      + '  <div class="kd-head">'
      + '    <div class="kd-head-l"><span class="kd-dot" aria-hidden="true"></span>'
      + '      <span class="kd-title" id="kd-title">국내 3종 낙폭 · 비중 자리</span>' + staleTop
      + '    </div>'
      + '    <button type="button" class="kd-reload" id="kd-reload-btn">새로고침</button>'
      + '  </div>'
      + '  <div class="kd-grid">' + tiles + '</div>'
      + '  <div class="kd-baro">'
      + '    <div class="kd-baro-t">삼성전자 코스피 비중 20%+ 바로미터</div>'
      + '    <div class="kd-baro-p">삼성전자는 코스피 전체 시가총액에서 약 20% 안팎을 차지하는 대표 종목이라, 삼성전자 흐름이 코스피 지수 방향에 큰 영향을 주는 바로미터 역할을 합니다. (실시간 시총 비중 정확값은 미확인 · 참고용 구조 설명이며 매매 판단이 아닙니다.)</div>'
      + '  </div>'
      + '  <div class="kd-alloc">'
      + '    <div class="kd-alloc-top">'
      + '      <label for="kd-weight-input" class="kd-alloc-l">내 국내 자산 비중 입력 (%)</label>'
      + '      <div class="kd-alloc-ctrl">'
      + '        <input id="kd-weight-input" type="number" min="0" max="100" step="1" value="' + w + '">'
      + '        <button type="button" class="kd-preset" data-w="0">0%</button>'
      + '        <button type="button" class="kd-preset" data-w="20">20%</button>'
      + '        <button type="button" class="kd-preset" data-w="50">50%</button>'
      + '        <button type="button" class="kd-preset" data-w="100">100%</button>'
      + '      </div>'
      + '    </div>'
      + '    <div class="kd-bar"><div class="kd-bar-kr" id="kd-bar-kr" style="width:' + w + '%"></div></div>'
      + '    <div class="kd-alloc-sum" id="kd-alloc-sum">국내 ' + w + '% · 해외/기타 ' + rest + '% (이 기기 브라우저에 저장)</div>'
      + '  </div>'
      + '</section>'; } catch (e) { return; } /* 261220-2036A */

    var inp = document.getElementById('kd-weight-input');
    var bar = document.getElementById('kd-bar-kr');
    var sum = document.getElementById('kd-alloc-sum');
    function updateW(val) {
      var _s = (typeof val === 'string') ? val.trim() : val; if ((typeof _s !== 'string' && typeof _s !== 'number') || (typeof _s === 'string' && !/^-?\d+(\.\d+)?$/.test(_s))) return; var _n = Number(_s); if (!isFinite(_n)) return; var n = Math.max(0, Math.min(100, _n)); /* 261221-1750A 빈값·지수·16진 입력은 저장값 유지, 주문·투자판단 아님 */
      n = Math.round(n * 10) / 10;
      try { if (inp) inp.value = n; } catch (e) {}
      saveWeight(n);
      var r = Math.round((100 - n) * 10) / 10;
      try { if (bar) bar.style.width = n + '%'; } catch (e) {}
      try { if (sum) sum.textContent = '국내 ' + n + '% · 해외/기타 ' + r + '% (이 기기 브라우저에 저장)'; } catch (e) {}
    }
    try { if (inp) inp.addEventListener('input', function () { try { updateW(inp.value); } catch (e) {} }); } catch (e) {} /* 261220-2036A */
    try { root.querySelectorAll('.kd-preset').forEach(function (b) { try { b.addEventListener('click', function () { try { updateW(b.getAttribute('data-w')); } catch (e) {} }); } catch (e) {} }); } catch (e) {}
    var rbtn = null; try { rbtn = document.getElementById('kd-reload-btn'); } catch (e) {}
    try { if (rbtn) rbtn.addEventListener('click', function () { load(root, true); }); } catch (e) {}
    try { root.setAttribute('data-kd-state', 'ready'); } catch (e) {}
  }

  function load(root, force) {
    var url = API + (force ? '?force=1&_=' : '?_=' ) + Date.now();
    var _p; try { _p = fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' }); } catch (e) { try { render(root, { ok: false, stale: true, items: {} }); } catch (e2) {} return; } /* 261220-2036A */
    Promise.resolve(_p)
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (data) { render(root, data); })
      .catch(function () {
        var _st = null; try { _st = root.getAttribute('data-kd-state'); } catch (e) {}
        if (_st !== 'ready') {
          render(root, { ok: false, stale: true, items: {} });
        }
      });
  }

  function injectStyle() {
    try { if (document.getElementById(STYLE_ID)) return; } catch (e) { return; } /* 261220-2036A */
    var s = document.createElement('style');
    s.id = STYLE_ID;
    s.textContent = ''
      + '#invest-kr-drawdown-root{margin:12px 0 14px}'
      + '.kd-card{background:#fffdf7;border:1px solid #e7ddc8;border-radius:14px;padding:14px;color:#292524;font-size:13px}'
      + '.kd-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:10px}'
      + '.kd-head-l{display:flex;align-items:center;gap:8px;flex-wrap:wrap}'
      + '.kd-dot{width:8px;height:8px;border-radius:999px;background:#38bdf8}'
      + '.kd-title{font-weight:800;font-size:15px;color:#292524}'
      + '.kd-reload{background:#fff;border:1px solid #ddd6c3;color:#44403c;border-radius:8px;padding:4px 10px;font-size:12px;cursor:pointer}'
      + '.kd-badge{font-size:11px;padding:2px 8px;border-radius:999px;font-weight:700}'
      + '.kd-ok{background:rgba(16,185,129,.14);color:#15803d;border:1px solid rgba(16,185,129,.3)}'
      + '.kd-warn{background:rgba(245,158,11,.16);color:#b45309;border:1px solid rgba(245,158,11,.35)}'
      + '.kd-bad{background:rgba(244,63,94,.16);color:#be123c;border:1px solid rgba(244,63,94,.35)}'
      + '.kd-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;margin-bottom:10px}'
      + '.kd-tile{background:#ffffff;border:1px solid #e7ddc8;border-radius:12px;padding:11px;overflow:hidden}'
      + '.kd-th{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:6px;font-weight:700;color:#292524}'
      + '.kd-th small{color:#78716c;font-weight:500}'
      + '.kd-row{display:flex;align-items:baseline;gap:8px;margin-bottom:4px}'
      + '.kd-val{font-size:19px;font-weight:800;color:#1c1917}'
      + '.kd-chg{font-size:12px;font-weight:700}.kd-chg.up{color:#15803d}.kd-chg.down{color:#be123c}.kd-chg.flat,.kd-flat{color:#78716c}'
      + '.kd-dd{font-size:12.5px;margin-bottom:3px}.kd-dd-ok{color:#0369a1}.kd-dd-mid{color:#b45309}.kd-dd-deep{color:#be123c}'
      + '.kd-sub,.kd-meta{font-size:11.5px;color:#78716c;line-height:1.4}'
      + '.kd-spark{height:44px;margin:6px 0 4px;overflow:hidden}.kd-spark svg{width:100%!important;height:44px!important;max-height:44px!important;display:block}'
      + '.kd-nochart{font-size:11px;color:#64748b;padding:10px 0}'
      + '.kd-baro{background:#f0f9ff;border:1px solid #bae6fd;border-radius:10px;padding:10px 12px;margin-bottom:10px}'
      + '.kd-baro-t{font-weight:700;color:#0369a1;margin-bottom:4px;font-size:12.5px}'
      + '.kd-baro-p{font-size:12px;color:#44403c;line-height:1.5;word-break:keep-all}'
      + '.kd-alloc{background:#ffffff;border:1px solid #e7ddc8;border-radius:10px;padding:10px 12px}'
      + '.kd-alloc-top{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px}'
      + '.kd-alloc-l{font-weight:700;color:#292524;font-size:12.5px}'
      + '.kd-alloc-ctrl{display:flex;align-items:center;gap:6px;flex-wrap:wrap}'
      + '#kd-weight-input{width:68px;padding:4px 8px;border-radius:8px;border:1px solid rgba(148,163,184,.3);background:#fff;color:#292524;font-weight:700}'
      + '.kd-preset{background:#fff;border:1px solid #ddd6c3;color:#44403c;border-radius:7px;padding:3px 8px;font-size:11.5px;cursor:pointer}'
      + '.kd-bar{height:8px;border-radius:999px;background:#e7e5e4;overflow:hidden;margin-bottom:6px}'
      + '.kd-bar-kr{height:100%;background:linear-gradient(90deg,#38bdf8,#34d399)}'
      + '.kd-alloc-sum{font-size:11.5px;color:#78716c}';
    try { document.head.appendChild(s); } catch (e) {}
  }

  function ensureRoot() {
    var r = null; try { r = document.getElementById(ROOT_ID); } catch (e) { return null; } /* 261220-2036A */
    if (r) return r;
    var macro = null; try { macro = document.getElementById('invest-macro-card-root'); } catch (e) { return null; }
    if (macro && macro.parentNode) {
      r = document.createElement('div');
      r.id = ROOT_ID;
      try { macro.parentNode.insertBefore(r, macro.nextSibling); } catch (e) { return null; }
      return r;
    }
    return null;
  }

  function init() {
    injectStyle();
    var root = ensureRoot();
    if (!root) return;
    load(root, false);
  }

  try { if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', function () { try { init(); } catch (e) {} }); } else { init(); } } catch (e) {} /* 261220-2036A */
  window.InvestKrDrawdown = { reload: function (force) { var r = ensureRoot(); if (r) load(r, !!force); } };
})();
