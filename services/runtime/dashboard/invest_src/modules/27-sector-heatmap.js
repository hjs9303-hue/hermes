/* ============================================================
   261217-AX18 · 섹터 히트맵 (11개 섹터 ETF + 반도체 강조)
   - 차트 탭(#view, INV.S.tab==='chart')에 카드로 직접 붙는다.
     기존 거시/국내 카드처럼 붙을 자리가 없어 사라지는 일을 막기 위해
     모듈이 스스로 자리를 만들고, 탭을 오가도 다시 붙는다.
   - 데이터: 기존 /api/investment/latest-price?ticker=XX 재사용(새 API 없음).
     전일 대비 등락률(change_pct)·기준일(data_as_of)·출처(source)를 그대로 쓴다.
   - 정보 표시 전용(사라·팔라·목표가 판단 없음). 못 받은 값은 미확인으로 둔다.
   ============================================================ */
(function () {
  'use strict';
  if (window.__investSectorHeatmapLoaded) return;
  window.__investSectorHeatmapLoaded = true;

  var ROOT_ID = 'invest-sector-heatmap-root';
  var STYLE_ID = 'invest-sector-heatmap-style';
  var CACHE_MS = 5 * 60 * 1000;

  /* S&P 500 11개 섹터 대표 ETF (Select Sector SPDR) */
  var SECTORS = [
    ['XLK', '기술'], ['XLF', '금융'], ['XLE', '에너지'], ['XLV', '헬스케어'],
    ['XLY', '임의소비재'], ['XLP', '필수소비재'], ['XLI', '산업재'],
    ['XLB', '소재'], ['XLRE', '부동산'], ['XLU', '유틸리티'], ['XLC', '커뮤니케이션']
  ];
  /* 반도체 따로 한 줄: SMH(반도체 ETF)·SOXL(반도체 3배, 레버리지 주의 표시) */
  var SEMI = [['SMH', '반도체'], ['SOXL', '반도체 3배']];

  var cache = { ts: 0, data: null };
  var inFlight = false;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }

  /* 등락률 → 배경색. ±3%에서 가장 진하게, 0% 근처는 옅게 (한국식: 상승 빨강·하락 파랑) */
  function colorFor(pct) {
    if (!isNum(pct)) return 'rgba(120,120,120,.14)';
    var a = Math.min(Math.abs(pct) / 3, 1);
    var alpha = (0.10 + a * 0.62).toFixed(2);
    if (pct > 0) return 'rgba(220,38,38,' + alpha + ')';
    if (pct < 0) return 'rgba(37,99,235,' + alpha + ')';
    return 'rgba(120,120,120,.14)';
  }
  function textFor(pct) {
    if (!isNum(pct)) return '미확인';
    var arrow = pct > 0 ? '▲' : (pct < 0 ? '▼' : '–');
    return arrow + ' ' + (pct > 0 ? '+' : '') + pct.toFixed(2) + '%';
  }
  /* 등락 큰 순 정렬, 미확인은 맨 뒤 */
  function sortItems(items) {
    return items.slice().sort(function (a, b) {
      var av = isNum(a.change_pct) ? a.change_pct : null; /* 261220-2256A 미확인끼리 NaN 정렬 방지 */
      var bv = isNum(b.change_pct) ? b.change_pct : null;
      if (av === null && bv === null) return 0;
      if (av === null) return 1;
      if (bv === null) return -1;
      return bv - av;
    });
  }

  function tileHtml(it, highlight) {
    var pct = isNum(it.change_pct) ? it.change_pct : null;
    var strong = pct !== null && Math.abs(pct) >= 1.8;
    return '<div class="sh-tile' + (highlight ? ' sh-hl' : '') + '" style="background:' + colorFor(pct) + '">'
      + '<div class="sh-name">' + esc(it.name) + (highlight ? ' <span class="sh-star">★</span>' : '') + '</div>'
      + '<div class="sh-sym">' + esc(it.symbol) + (isNum(it.price) && it.price > 0 ? ' · $' + it.price.toFixed(2) : '') /* 261220-2256A 음수·0 가격 표시 방지 */ + '</div>'
      + '<div class="sh-pct' + (strong ? ' sh-strong' : '') + '">' + textFor(pct) + '</div>'
      + '</div>';
  }

  function renderHtml(data) {
    var sectors = sortItems(data.sectors || []);
    var okCount = sectors.filter(function (s) { return isNum(s.change_pct); }).length;
    var xlk = (data.sectors || []).filter(function (s) { return s.symbol === 'XLK'; })[0] || {};
    var smh = (data.semi || []).filter(function (s) { return s.symbol === 'SMH'; })[0] || {};
    var soxl = (data.semi || []).filter(function (s) { return s.symbol === 'SOXL'; })[0] || {};

    var semiLine = '반도체 따로 보기: SMH ' + textFor(isNum(smh.change_pct) ? smh.change_pct : null)
      + ' · SOXL(3배) ' + textFor(isNum(soxl.change_pct) ? soxl.change_pct : null)
      + ' · 기술 섹터 XLK ' + textFor(isNum(xlk.change_pct) ? xlk.change_pct : null);
    if (isNum(smh.change_pct) && isNum(xlk.change_pct)) {
      var diff = smh.change_pct - xlk.change_pct;
      semiLine += ' — 반도체가 기술 섹터보다 ' + Math.abs(diff).toFixed(2) + '%p '
        + (diff > 0 ? '강해요' : (diff < 0 ? '약해요' : '같아요')) + ' (숫자 비교일 뿐 매매 판단은 아니에요)';
    }

    var srcLabel = (typeof trustSourceLabel === 'function') ? trustSourceLabel(data.source) : (data.source || '미확인');
    return '<div class="card sh-card">'
      + '<h2>섹터 히트맵 <span class="hint">11개 섹터 ETF 전일 등락 · ★기술(XLK) 강조</span></h2>'
      + '<div class="sh-grid">' + sectors.map(function (s) { return tileHtml(s, s.symbol === 'XLK'); }).join('') + '</div>'
      + '<div class="sh-semi">' + esc(semiLine) + '</div>'
      + '<div class="note">기준일 ' + esc(data.as_of || '미확인') + ' · 출처 ' + esc(srcLabel)
      + ' · ' + okCount + '/11개 확인 · 빨강 상승·파랑 하락, 진할수록 등락이 커요(±3% 기준).'
      + ' SOXL은 하루 등락의 3배를 노리는 레버리지 상품이라 섹터 ETF와 직접 비교하면 안 돼요.'
      + ' 참고 지표이며 사라·팔라 같은 투자 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="sh-reload" type="button">새로고침</button></div>'
      + '</div>';
  }

  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0}',
      '#' + ROOT_ID + ' .sh-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:6px;margin:8px 0}',
      '#' + ROOT_ID + ' .sh-tile{border-radius:10px;padding:8px 9px;min-height:64px;border:1px solid rgba(127,127,127,.25)}',
      '#' + ROOT_ID + ' .sh-hl{outline:2px solid #f59e0b;outline-offset:-2px}',
      '#' + ROOT_ID + ' .sh-name{font-weight:800;font-size:13px}',
      '#' + ROOT_ID + ' .sh-star{color:#f59e0b}',
      '#' + ROOT_ID + ' .sh-sym{font-size:11px;opacity:.75}',
      '#' + ROOT_ID + ' .sh-pct{font-size:15px;font-weight:700;margin-top:2px}',
      '#' + ROOT_ID + ' .sh-strong{color:#fff;text-shadow:0 1px 2px rgba(0,0,0,.45)}',
      '#' + ROOT_ID + ' .sh-semi{font-size:13px;font-weight:700;padding:8px 10px;border:1px dashed rgba(245,158,11,.7);border-radius:10px;margin:4px 0}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  function fetchOne(sym, name) {
    return fetch('/api/investment/latest-price?ticker=' + encodeURIComponent(sym),
      { headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.json().catch(function () { return null; }); })
      .then(function (d) {
        if (!d || !d.ok) return { symbol: sym, name: name, ok: false };
        return {
          symbol: sym, name: name, ok: true,
          price: isNum(d.price) ? d.price : null,
          change_pct: isNum(d.change_pct) ? d.change_pct : null,
          as_of: d.data_as_of || null, source: d.source || null
        };
      })
      .catch(function () { return { symbol: sym, name: name, ok: false }; });
  }

  function load(root, force) {
    if (inFlight) return;
    if (!force && cache.data && (Date.now() - cache.ts) < CACHE_MS) { paint(root, cache.data); return; }
    inFlight = true;
    root.innerHTML = '<div class="card"><h2>섹터 히트맵</h2><div class="empty">11개 섹터 등락을 불러오는 중이에요…</div></div>';
    var jobs = SECTORS.concat(SEMI).map(function (p) { return fetchOne(p[0], p[1]); });
    Promise.all(jobs).then(function (all) {
      inFlight = false;
      var sectors = all.slice(0, SECTORS.length);
      var semi = all.slice(SECTORS.length);
      var dated = all.filter(function (x) { return x.as_of; });
      var data = {
        sectors: sectors, semi: semi,
        as_of: dated.length ? dated.map(function (x) { return x.as_of; }).sort().pop() : null,
        source: (all.filter(function (x) { return x.source; })[0] || {}).source || null
      };
      cache = { ts: Date.now(), data: data };
      paint(root, data);
    }).catch(function () {
      inFlight = false;
      root.innerHTML = '<div class="card"><h2>섹터 히트맵</h2><div class="empty">섹터 등락을 못 불러왔어요 (미확인)</div></div>';
    });
  }

  function paint(root, data) {
    root.innerHTML = renderHtml(data);
    var btn = document.getElementById('sh-reload');
    if (btn) btn.onclick = function () { load(root, true); };
  }

  /* 차트 탭일 때만 #view 끝에 붙인다. 탭 전환으로 화면이 갈리면 다시 붙는다. */
  function ensure() {
    injectStyle();
    var view = document.getElementById('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    var root = document.getElementById(ROOT_ID);
    if (tab !== 'chart') return;
    if (root && view.contains(root)) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
  else ensure();
  setInterval(ensure, 700);
  try { window.addEventListener('invest:chart-reload', function () { var r = document.getElementById(ROOT_ID); if (r) load(r, true); }); } catch (e) {}

  window.InvestSectorHeatmap = {
    colorFor: colorFor, textFor: textFor, sortItems: sortItems, renderHtml: renderHtml,
    reload: function () { var r = document.getElementById(ROOT_ID); if (r) load(r, true); }
  };
})();
