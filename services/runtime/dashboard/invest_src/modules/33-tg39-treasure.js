/* ============================================================
   261221-TG39CARD · 📚 NAS 보물창고 · 0토큰 실전 카드 (독립 모듈 33-tg39-treasure.js)
   - 홈 탭(#homeOut) 아래에 카드 4종을 가로 알약 탭으로 하나씩만 그린다(261221_tabs).
       🔥 신고가 TOP20(AWAKE 52주 신고가 TOP 20) · 📊 성적표(바른투자 13개월 매매성적표) ·
       📗 교과서 대조(신규 글 vs 교과서 합의/충돌) · ⚠️ 반대의견(키워드 반대의견 샘플)
     선택한 탭은 메모리(state.tab) + sessionStorage('invest_tg39_tab_v1')에 기억한다.
   - 데이터: /api/investment/tg39-treasure (로컬 NVMe 리포트 markdown만 읽음 · 0토큰)
     빠른 조회(버튼을 누를 때만): /api/investment/tg39-lookup?q=...
   - INVEST_TG39_CARD=0 이면 서버가 disabled 를 돌려주고 이 섹션은 숨는다.
   - 정보 표시 전용(매매 판단·주문 기능 없음).
   ============================================================ */
(function () {
  'use strict';
  if (typeof window === 'undefined' || !window || window.__investTg39Loaded) return;
  window.__investTg39Loaded = true;

  var API = '/api/investment/tg39-treasure';
  var LOOKUP = '/api/investment/tg39-lookup';
  var ROOT_ID = 'invest-tg39-root';
  var STYLE_ID = 'invest-tg39-style';

  var state = { data: null, ts: 0, busy: false, disabled: false, err: '', lastTry: 0, obs: null, obsFor: null, tab: '' };
  var lookupState = { q: '', res: null, busy: false, err: '' };

  /* 261221-TABS: 카드 4종을 가로 알약 탭으로 하나씩만 보여 준다. 선택 탭은 메모리 + sessionStorage에 기억. */
  var TAB_KEY = 'invest_tg39_tab_v1';
  var TABS = [
    { key: 'awake', label: '🔥 신고가 TOP20' },
    { key: 'bareun', label: '📊 성적표' },
    { key: 'social', label: '📗 교과서 대조' },
    { key: 'opposing', label: '⚠️ 반대의견' }
  ];
  function tabValid(k) {
    for (var i = 0; i < TABS.length; i++) if (TABS[i].key === k) return true;
    return false;
  }
  function readTab() {
    var k = '';
    try { k = window.sessionStorage.getItem(TAB_KEY) || ''; } catch (e) { k = ''; }
    if (!tabValid(k)) k = tabValid(state.tab) ? state.tab : 'awake';
    return k;
  }
  function saveTab(k) {
    state.tab = k;
    try { window.sessionStorage.setItem(TAB_KEY, k); } catch (e) {}
  }
  state.tab = readTab();

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function fmtNum(v, d) {
    if (!isNum(v)) return '—';
    var f = Math.max(0, Math.min(6, d == null ? 0 : d));
    try { return Number(v).toLocaleString('ko-KR', { minimumFractionDigits: f, maximumFractionDigits: f }); }
    catch (e) { return String(v); }
  }
  function fmtUsd(v, signed) {
    if (!isNum(v)) return '—';
    var body = '$' + fmtNum(Math.abs(v), 2);
    if (!signed) return (v < 0 ? '-' : '') + body;
    return (v > 0 ? '+' : (v < 0 ? '-' : '')) + body;
  }
  function fmtPct(v) {
    if (!isNum(v)) return '—';
    return (v > 0 ? '+' : '') + v.toFixed(2) + '%';
  }
  function toneCls(v) { return isNum(v) ? (v > 0 ? 'tg39-up' : (v < 0 ? 'tg39-down' : 'tg39-flat')) : 'tg39-flat'; }

  /* ---------------------------------------------------------------- 스타일 */
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#invest-tg39-root{margin:0 0 11px}',
      '#invest-tg39-root .tg39-shell{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 12px 10px;color:var(--tx)}',
      '#invest-tg39-root .tg39-head{display:flex;align-items:center;justify-content:space-between;gap:6px 8px;flex-wrap:wrap;margin-bottom:8px}',
      '#invest-tg39-root .tg39-head-l{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-tg39-root .tg39-title{font-size:14.5px;font-weight:800;letter-spacing:-.01em;white-space:nowrap}',
      '#invest-tg39-root .tg39-badge{font-size:10.5px;font-weight:700;padding:2px 8px;border-radius:999px;background:var(--ghost-bg);color:var(--dim);border:1px solid var(--line);white-space:nowrap}',
      '#invest-tg39-root .tg39-head-r{display:flex;align-items:center;gap:6px;flex-wrap:wrap}',
      '#invest-tg39-root .tg39-upd{font-size:10.5px;color:var(--dim);white-space:nowrap}',
      '#invest-tg39-root .tg39-btn{border:1px solid var(--line);background:var(--ghost-bg);color:var(--tx);border-radius:8px;padding:6px 10px;font-size:11.5px;font-weight:700;font-family:inherit;cursor:pointer;white-space:nowrap}',
      '#invest-tg39-root .tg39-btn:disabled{opacity:.6}',
      '#invest-tg39-root .tg39-look{display:flex;gap:6px;margin-bottom:8px}',
      '#invest-tg39-root .tg39-look input{flex:1 1 auto;min-width:0;background:var(--inp-bg);border:1px solid var(--line);color:var(--tx);border-radius:9px;padding:8px 10px;font-size:13px;font-family:inherit}',
      '#invest-tg39-root .tg39-look input:focus{outline:0;border-color:var(--acc)}',
      '#invest-tg39-root .tg39-lookout{margin:0 0 8px}',
      '#invest-tg39-root .tg39-lookout:empty{display:none}',
      '#invest-tg39-root .tg39-lookbox{background:var(--inp-bg);border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:12px;line-height:1.5}',
      '#invest-tg39-root .tg39-lookbox .tg39-msg{font-weight:700;margin-bottom:3px}',
      '#invest-tg39-root .tg39-tabs{display:flex;gap:6px;max-width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch;scrollbar-width:none;padding:1px 0 8px;margin:0}',
      '#invest-tg39-root .tg39-tabs::-webkit-scrollbar{display:none}',
      '#invest-tg39-root .tg39-tab{flex:0 0 auto;display:inline-flex;align-items:center;justify-content:center;min-height:30px;border:1px solid var(--line);background:var(--ghost-bg);color:var(--dim);border-radius:999px;padding:4px 12px;font-size:11.5px;font-weight:800;font-family:inherit;line-height:1.25;white-space:nowrap;cursor:pointer}',
      '#invest-tg39-root .tg39-tab.on{background:var(--acc);border-color:var(--acc);color:var(--bg);box-shadow:0 1px 4px rgba(0,0,0,.18)}',
      '#invest-tg39-root .tg39-panel{min-width:0}',
      '#invest-tg39-root .tg39-sub{background:var(--inp-bg);border:1px solid var(--line);border-radius:12px;padding:10px 10px 8px;min-width:0;overflow:hidden}',
      '#invest-tg39-root .tg39-h{display:flex;align-items:center;justify-content:space-between;gap:4px 6px;flex-wrap:wrap;font-size:13px;font-weight:800;margin:0 0 5px}',
      '#invest-tg39-root .tg39-hint{font-size:10.5px;font-weight:600;color:var(--dim);white-space:nowrap}',
      '#invest-tg39-root .tg39-meta{font-size:10.5px;color:var(--dim);line-height:1.45;margin-bottom:6px;word-break:keep-all}',
      '#invest-tg39-root .tg39-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}',
      '#invest-tg39-root table.tg39-t{width:100%;border-collapse:collapse;font-size:11.5px;font-variant-numeric:tabular-nums}',
      '#invest-tg39-root table.tg39-t th,#invest-tg39-root table.tg39-t td{padding:4px 5px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}',
      '#invest-tg39-root table.tg39-t th:first-child,#invest-tg39-root table.tg39-t td:first-child{text-align:left}',
      '#invest-tg39-root table.tg39-t th{color:var(--dim);font-size:10.5px;font-weight:700}',
      '#invest-tg39-root table.tg39-t td.name{white-space:normal;min-width:84px;line-height:1.25}',
      '#invest-tg39-root .tg39-sub2{font-size:10px;color:var(--dim);font-weight:600;margin-left:3px}',
      '#invest-tg39-root .tg39-kpi{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:6px}',
      '#invest-tg39-root .tg39-kpi>div{background:var(--card);border:1px solid var(--line);border-radius:9px;padding:6px 8px;min-width:0}',
      '#invest-tg39-root .tg39-kpi small{display:block;font-size:10px;color:var(--dim);font-weight:600}',
      '#invest-tg39-root .tg39-kpi b{display:block;font-size:14px;font-weight:800;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}',
      '#invest-tg39-root .tg39-up{color:var(--buy)}',
      '#invest-tg39-root .tg39-down{color:var(--sell)}',
      '#invest-tg39-root .tg39-flat{color:var(--dim)}',
      '#invest-tg39-root .tg39-kw{padding:5px 0;border-top:1px dashed var(--line)}',
      '#invest-tg39-root .tg39-kw:first-of-type{border-top:0}',
      '#invest-tg39-root .tg39-kwtop{display:flex;align-items:center;gap:4px 5px;flex-wrap:wrap}',
      '#invest-tg39-root .tg39-kwname{font-weight:800;font-size:12.5px}',
      '#invest-tg39-root .tg39-chip{font-size:10px;font-weight:700;padding:1px 7px;border-radius:999px;background:var(--ghost-bg);color:var(--dim);white-space:nowrap}',
      '#invest-tg39-root .tg39-chip.warn{color:var(--warn);border:1px solid rgba(245,158,11,.45)}',
      '#invest-tg39-root .tg39-quote{font-size:11.5px;line-height:1.45;color:var(--tx);margin-top:2px;word-break:keep-all;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}',
      '#invest-tg39-root .tg39-ul{margin:4px 0 0;padding-left:16px;font-size:11.5px;line-height:1.5}',
      '#invest-tg39-root details.tg39-det{border-top:1px dashed var(--line);margin-top:5px;padding-top:5px}',
      '#invest-tg39-root details.tg39-det>summary{cursor:pointer;font-size:11.5px;color:var(--acc);font-weight:700}',
      '#invest-tg39-root .tg39-opp{padding:5px 0;border-top:1px dashed var(--line)}',
      '#invest-tg39-root .tg39-opp:first-of-type{border-top:0}',
      '#invest-tg39-root .tg39-opp>summary{cursor:pointer;font-size:12px;font-weight:800;color:var(--tx)}',
      '#invest-tg39-root .tg39-opp>summary span{font-weight:600;color:var(--dim);font-size:10.5px;margin-left:4px}',
      '#invest-tg39-root .tg39-sample{margin:5px 0 0;padding:6px 8px;background:var(--card);border:1px solid var(--line);border-radius:8px;font-size:11.5px;line-height:1.45;word-break:keep-all;overflow-wrap:anywhere}',
      '#invest-tg39-root .tg39-src{display:block;font-size:10px;color:var(--dim);margin-top:3px;white-space:normal}',
      '#invest-tg39-root .tg39-risk{display:inline-block;font-size:10px;font-weight:700;color:var(--warn);margin-right:4px}',
      '#invest-tg39-root .tg39-foot{font-size:10.5px;color:var(--dim);margin-top:8px;line-height:1.45}',
      '#invest-tg39-root .tg39-miss{font-size:12px;color:var(--dim);padding:6px 0}',
      '#invest-tg39-root .tg39-miss.err{color:var(--sell)}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  /* ---------------------------------------------------------------- 카드 4종 */
  function renderAwake(c) {
    var h = '<div class="tg39-sub" data-card="awake">'
      + '<div class="tg39-h"><span>🔥 AWAKE 52주 신고가 TOP 20</span><span class="tg39-hint">반복 신고가 주도주</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    var meta = [];
    if (c.generated) meta.push('생성 ' + esc(c.generated));
    if (c.date_range) meta.push(esc(c.date_range));
    if (isNum(c.total_alerts)) meta.push('알림 ' + fmtNum(c.total_alerts) + '건');
    if (isNum(c.unique_tickers)) meta.push('고유 ' + fmtNum(c.unique_tickers) + '종목');
    h += '<div class="tg39-meta">' + meta.join(' · ') + '</div>';
    function head() {
      return '<tr><th>순위</th><th>종목</th><th>알림</th><th>일수</th><th>마지막</th></tr>';
    }
    function rowHtml(r) {
      return '<tr><td>' + esc(r.rank) + '</td>'
        + '<td class="name">' + esc(r.name) + '<span class="tg39-sub2">' + esc(r.ticker) + '</span></td>'
        + '<td>' + fmtNum(r.alerts) + '</td><td>' + fmtNum(r.days) + '</td><td>' + esc(r.last || '—') + '</td></tr>';
    }
    var rows = Array.isArray(c.rows) ? c.rows : [];
    var top = rows.slice(0, 10), rest = rows.slice(10);
    h += '<div class="tg39-scroll"><table class="tg39-t">' + head() + top.map(rowHtml).join('') + '</table></div>';
    if (rest.length) {
      h += '<details class="tg39-det"><summary>11~' + rows.length + '위 더 보기 (' + rest.length + '개)</summary>'
        + '<div class="tg39-scroll"><table class="tg39-t">' + head() + rest.map(rowHtml).join('') + '</table></div></details>';
    }
    return h + '</div>';
  }

  function renderBareun(c) {
    var h = '<div class="tg39-sub" data-card="bareun">'
      + '<div class="tg39-h"><span>📊 바른투자 매매성적표</span><span class="tg39-hint">13개월 요약</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    var t = c.total || {};
    var meta = [];
    if (c.generated) meta.push('생성 ' + esc(c.generated));
    if (isNum(c.months_count)) meta.push(c.months_count + '개월');
    if (isNum(c.file_count)) meta.push('xlsx ' + c.file_count + '개 → 고유본 ' + (isNum(c.unique_files) ? c.unique_files : '—') + '개');
    h += '<div class="tg39-meta">' + meta.join(' · ') + '</div>';
    var months = Array.isArray(c.months) ? c.months : [];
    var rated = months.filter(function (m) { return m && isNum(m.return_pct); }).length;
    h += '<div class="tg39-kpi">'
      + '<div><small>13개월 순손익</small><b class="' + toneCls(t.net) + '">' + fmtUsd(t.net, true) + '</b></div>'
      + '<div><small>익절 합계</small><b class="tg39-up">' + fmtUsd(t.gain_sum, true) + '</b></div>'
      + '<div><small>손절 합계</small><b class="tg39-down">' + fmtUsd(t.loss_sum, true) + '</b></div>'
      + '<div><small>플러스 달</small><b>' + (isNum(c.positive_months) ? c.positive_months : '—') + ' / ' + (rated || '—') + '</b></div>'
      + '</div>';
    if (c.best || c.worst) {
      var parts = [];
      if (c.best) parts.push('최고 ' + esc(c.best.month) + ' <span class="' + toneCls(c.best.return_pct) + '">' + fmtPct(c.best.return_pct) + '</span>');
      if (c.worst) parts.push('최저 ' + esc(c.worst.month) + ' <span class="' + toneCls(c.worst.return_pct) + '">' + fmtPct(c.worst.return_pct) + '</span>');
      h += '<div class="tg39-meta">' + parts.join(' · ') + '</div>';
    }
    var rows = months.map(function (m) {
      return '<tr><td>' + esc(m.month) + '</td><td>' + fmtNum(m.entries) + '</td>'
        + '<td class="' + toneCls(m.net) + '">' + fmtUsd(m.net, true) + '</td>'
        + '<td class="' + toneCls(m.return_pct) + '">' + fmtPct(m.return_pct) + '</td></tr>';
    }).join('');
    h += '<details class="tg39-det"><summary>월별 ' + months.length + '개월 표 보기</summary>'
      + '<div class="tg39-scroll"><table class="tg39-t"><tr><th>월</th><th>진입</th><th>순손익</th><th>수익률</th></tr>' + rows + '</table></div></details>';
    h += '<div class="tg39-meta" style="margin-top:5px;margin-bottom:0">원본 xlsx 누적 행 값 그대로라 월별 합과 다를 수 있어요.</div>';
    return h + '</div>';
  }

  function renderSocial(c) {
    var h = '<div class="tg39-sub" data-card="social">'
      + '<div class="tg39-h"><span>📗 신규 글 vs 교과서 합의·충돌</span><span class="tg39-hint">1장 요약</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    var meta = [];
    if (c.generated) meta.push('생성 ' + esc(c.generated));
    if (isNum(c.textbook_total)) meta.push('교과서 ' + fmtNum(c.textbook_total) + '개 파일 훑음');
    h += '<div class="tg39-meta">' + meta.join(' · ') + '</div>';
    (c.info || []).forEach(function (it) {
      if (!it || !it.v) return;
      if (/^비교에 쓴 키워드/.test(it.k || '')) h += '<div class="tg39-meta"><b>비교 키워드</b> ' + esc(it.v) + '</div>';
      else if (/^참고/.test(it.k || '')) h += '<div class="tg39-meta">' + esc(it.v) + '</div>';
    });
    (c.rows || []).forEach(function (r) {
      var q = r.quote || '';
      h += '<div class="tg39-kw"><div class="tg39-kwtop"><span class="tg39-kwname">' + esc(r.keyword) + '</span>'
        + '<span class="tg39-chip">' + esc(r.tone || '—') + '</span>'
        + '<span class="tg39-chip' + (/확인 필요/.test(r.verdict || '') ? ' warn' : '') + '">' + esc(r.verdict || '—') + '</span>'
        + (isNum(r.textbook_files) ? '<span class="tg39-chip">교과서 ' + fmtNum(r.textbook_files) + '개</span>' : '')
        + '</div><div class="tg39-quote" title="' + esc(q) + '">' + esc(q || '—') + '</div></div>';
    });
    if ((c.principles || []).length) {
      h += '<details class="tg39-det"><summary>교과서 공통 리스크 원칙 ' + c.principles.length + '줄</summary><ul class="tg39-ul">'
        + c.principles.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join('') + '</ul></details>';
    }
    if ((c.conclusion || []).length) {
      h += '<div class="tg39-meta" style="margin-top:5px;margin-bottom:0"><b>한 줄 결론</b> ' + esc(c.conclusion[0]) + '</div>';
    }
    return h + '</div>';
  }

  function renderOpposing(c) {
    var h = '<div class="tg39-sub" data-card="opposing">'
      + '<div class="tg39-h"><span>⚠️ 키워드 반대의견 샘플</span><span class="tg39-hint">위험·경고 문장</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    if (c.generated) h += '<div class="tg39-meta">생성 ' + esc(c.generated) + '</div>';
    function sampleHtml(it) {
      var risk = (it.risk_words || []).map(function (w) { return '<span class="tg39-risk">' + esc(w) + '</span>'; }).join('');
      return '<div class="tg39-sample">' + risk + esc(it.text || '') + '<span class="tg39-src">' + esc(it.source || '') + '</span></div>';
    }
    (c.keywords || []).forEach(function (kw, idx) {
      var opp = Array.isArray(kw.opposing) ? kw.opposing : [];
      h += '<details class="tg39-opp"' + (idx === 0 ? ' open' : '') + '><summary>' + esc(kw.keyword)
        + '<span>원문 ' + fmtNum(kw.total_hits) + '건 · 반대·경고 ' + fmtNum(kw.opposing_hits) + '건</span></summary>';
      if (!opp.length) h += '<div class="tg39-meta" style="margin:4px 0 0">반대·경고 문장이 없어요.</div>';
      opp.slice(0, 2).forEach(function (it) { h += sampleHtml(it); });
      if (opp.length > 2) {
        h += '<details class="tg39-det"><summary>샘플 더 보기 (' + (opp.length - 2) + '건)</summary>'
          + opp.slice(2).map(sampleHtml).join('') + '</details>';
      }
      h += '</details>';
    });
    return h + '</div>';
  }

  function renderCard(cards, key) {
    if (key === 'bareun') return renderBareun(cards.bareun);
    if (key === 'social') return renderSocial(cards.social);
    if (key === 'opposing') return renderOpposing(cards.opposing);
    return renderAwake(cards.awake);
  }

  function tabsHtml(active) {
    var h = '<div class="tg39-tabs" id="tg39-tabs" role="tablist" aria-label="보물창고 카드">';
    TABS.forEach(function (t) {
      var on = t.key === active;
      h += '<button type="button" class="tg39-tab' + (on ? ' on' : '') + '" role="tab" data-tg39-tab="' + t.key + '"'
        + ' aria-selected="' + (on ? 'true' : 'false') + '" aria-controls="tg39-panel">' + esc(t.label) + '</button>';
    });
    return h + '</div>';
  }

  function panelHtml(cards, active) {
    return '<div class="tg39-panel" id="tg39-panel" role="tabpanel">' + renderCard(cards, active) + '</div>';
  }

  function buildHtml(data) {
    var cards = (data && data.cards) || {};
    var active = tabValid(state.tab) ? state.tab : 'awake';
    var upd = [];
    if (data && data.ts) upd.push('기준 ' + data.ts);
    if (data && isNum(data.read_ms)) upd.push('읽기 ' + Number(data.read_ms).toFixed(1) + 'ms');
    return '<div class="tg39-shell" data-ready="1">'
      + '<div class="tg39-head"><div class="tg39-head-l">'
      + '<span class="tg39-title">📚 NAS 보물창고 · 0토큰 실전 카드</span>'
      + '<span class="tg39-badge">NVMe 로컬 · 0토큰</span></div>'
      + '<div class="tg39-head-r"><span class="tg39-upd">' + esc(upd.join(' · ')) + '</span>'
      + '<button type="button" class="tg39-btn" id="tg39-reload">새로고침</button></div></div>'
      + '<div class="tg39-look"><input id="tg39-q" type="text" maxlength="40" placeholder="빠른 조회: 티커·키워드 (예: SOXL, NVDA)" autocomplete="off">'
      + '<button type="button" class="tg39-btn" id="tg39-go">조회</button></div>'
      + '<div id="tg39-look-out" class="tg39-lookout"></div>'
      + tabsHtml(active)
      + panelHtml(cards, active)
      + '<div class="tg39-foot">0토큰 로컬 리포트(텔레그램 39채널 · NAS 03_실전_지식팩)에서 읽은 참고 자료예요. 매매 판단·주문 기능이 아니에요.</div>'
      + '</div>';
  }

  /* ---------------------------------------------------------------- 빠른 조회 결과 */
  function paintLookup(root) {
    if (!root) return;
    var out = null;
    try { out = root.querySelector('#tg39-look-out'); } catch (e) { out = null; }
    if (!out) return;
    var s = lookupState;
    if (s.busy) { out.innerHTML = '<div class="tg39-lookbox"><div class="tg39-msg">조회 중…</div></div>'; return; }
    if (s.err) { out.innerHTML = '<div class="tg39-lookbox"><span class="tg39-down">' + esc(s.err) + '</span></div>'; return; }
    var r = s.res;
    if (!r) { out.innerHTML = ''; return; }
    var h = '<div class="tg39-lookbox">';
    if (r.message) h += '<div class="tg39-msg">' + esc(r.message) + '</div>';
    if (r.ptp_checked) {
      h += '<div><b>PTP(미국 파트너십) 조회 ' + esc(r.ticker) + ':</b> '
        + (r.ptp ? '<span class="tg39-down">목록에 있음</span>' : '<span class="tg39-up">목록에 없음</span>')
        + (isNum(r.ptp_count) ? ' <span class="tg39-sub2">목록 ' + fmtNum(r.ptp_count) + '개 ' + esc(r.ptp_source || '') + '</span>' : '')
        + '</div>';
    } else if (r.ptp_error) {
      h += '<div class="tg39-meta">PTP 조회 실패: ' + esc(r.ptp_error) + '</div>';
    }
    if (r.social) {
      h += '<div class="tg39-meta" style="margin-top:2px">교과서 톤: <b>' + esc(r.social.tone || '—') + '</b> · 판정: ' + esc(r.social.verdict || '—') + '</div>';
    }
    var samples = Array.isArray(r.opposing) ? r.opposing : [];
    if (samples.length) {
      h += '<div style="margin-top:4px">' + samples.map(function (it) {
        var risk = (it.risk_words || []).map(function (w) { return '<span class="tg39-risk">' + esc(w) + '</span>'; }).join('');
        return '<div class="tg39-sample">' + risk + esc(it.text || '') + '<span class="tg39-src">' + esc(it.source || '') + '</span></div>';
      }).join('') + '</div>';
    }
    h += '</div>';
    out.innerHTML = h;
  }

  function runLookup(root) {
    var qEl = null;
    try { qEl = root.querySelector('#tg39-q'); } catch (e) { qEl = null; }
    var q = qEl ? String(qEl.value || '').trim() : '';
    if (!q) {
      lookupState.q = ''; lookupState.res = null; lookupState.busy = false;
      lookupState.err = '티커나 키워드를 넣어 주세요';
      paintLookup(root);
      return;
    }
    lookupState.q = q; lookupState.res = null; lookupState.err = ''; lookupState.busy = true;
    paintLookup(root);
    fetch(LOOKUP + '?q=' + encodeURIComponent(q), { headers: { 'Accept': 'application/json' }, cache: 'no-store' })
      .then(function (r) { return r.json().catch(function () { return null; }).then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        lookupState.busy = false;
        if (!res.ok || !res.body || !res.body.ok) {
          lookupState.err = (res.body && res.body.error) || '조회에 실패했어요';
        } else {
          lookupState.res = res.body;
        }
        var rt = document.getElementById(ROOT_ID);
        if (rt) paintLookup(rt);
      })
      .catch(function (e) {
        lookupState.busy = false;
        lookupState.err = String((e && e.message) || e).slice(0, 100);
        var rt = document.getElementById(ROOT_ID);
        if (rt) paintLookup(rt);
      });
  }

  /* ---------------------------------------------------------------- 그리기 */
  function switchTab(root, key) {
    if (!root || !tabValid(key)) return;
    saveTab(key);
    try {
      var btns = root.querySelectorAll('.tg39-tab');
      for (var i = 0; i < btns.length; i++) {
        var on = btns[i].getAttribute('data-tg39-tab') === key;
        if (on) btns[i].classList.add('on'); else btns[i].classList.remove('on');
        btns[i].setAttribute('aria-selected', on ? 'true' : 'false');
      }
      var panel = root.querySelector('#tg39-panel');
      if (panel && state.data) {
        panel.innerHTML = renderCard((state.data && state.data.cards) || {}, key);
      }
    } catch (e) {}
  }

  function bind(root) {
    var rb = null, go = null, q = null;
    try {
      var tbs = root.querySelectorAll('.tg39-tab');
      for (var ti = 0; ti < tbs.length; ti++) {
        (function (b) {
          b.onclick = function () { switchTab(root, b.getAttribute('data-tg39-tab')); };
        })(tbs[ti]);
      }
    } catch (e) {}
    try { rb = root.querySelector('#tg39-reload'); } catch (e) { rb = null; }
    if (rb) rb.onclick = function () { fetchData(true); };
    try { go = root.querySelector('#tg39-go'); } catch (e) { go = null; }
    if (go) go.onclick = function () { runLookup(root); };
    try { q = root.querySelector('#tg39-q'); } catch (e) { q = null; }
    if (q) {
      if (lookupState.q) q.value = lookupState.q;
      q.onkeydown = function (ev) {
        if (ev && (ev.key === 'Enter' || ev.keyCode === 13)) {
          if (ev.preventDefault) ev.preventDefault();
          runLookup(root);
        }
      };
    }
    paintLookup(root);
  }

  function paint(root) {
    if (!root || !state.data) return;
    try { root.innerHTML = buildHtml(state.data); root.setAttribute('data-ready', '1'); } catch (e) { return; }
    bind(root);
  }

  function paintLoading(root) {
    if (!root) return;
    root.innerHTML = '<div class="tg39-shell"><div class="tg39-head"><div class="tg39-head-l">'
      + '<span class="tg39-title">📚 NAS 보물창고 · 0토큰 실전 카드</span>'
      + '<span class="tg39-badge">NVMe 로컬 · 0토큰</span></div></div>'
      + '<div class="tg39-miss">자료를 불러오는 중이에요…</div></div>';
  }

  function paintError(root, msg) {
    if (!root) return;
    root.innerHTML = '<div class="tg39-shell"><div class="tg39-head"><div class="tg39-head-l">'
      + '<span class="tg39-title">📚 NAS 보물창고 · 0토큰 실전 카드</span></div>'
      + '<div class="tg39-head-r"><button type="button" class="tg39-btn" id="tg39-reload">다시 시도</button></div></div>'
      + '<div class="tg39-miss err">보물창고 카드를 불러오지 못했어요: ' + esc(msg || '알 수 없는 오류') + '</div></div>';
    var rb = null;
    try { rb = root.querySelector('#tg39-reload'); } catch (e) { rb = null; }
    if (rb) rb.onclick = function () { paintLoading(root); fetchData(true); };
  }

  function fetchData(force) {
    if (state.busy) return;
    state.busy = true;
    state.lastTry = Date.now();
    var url = API + (force ? ('?t=' + Date.now()) : '');
    fetch(url, { headers: { 'Accept': 'application/json' }, cache: 'no-store' })
      .then(function (r) { return r.json().catch(function () { return null; }).then(function (j) { return { ok: r.ok, status: r.status, body: j }; }); })
      .then(function (res) {
        state.busy = false;
        var body = res && res.body;
        if (body && body.disabled) {
          state.disabled = true; state.data = null;
          var r1 = document.getElementById(ROOT_ID);
          if (r1 && r1.parentNode) { try { r1.parentNode.removeChild(r1); } catch (e) {} }
          return;
        }
        if (!res.ok || !body || !body.ok) {
          state.err = (body && body.error) || ('HTTP ' + ((res && res.status) || '오류'));
          var r2 = document.getElementById(ROOT_ID);
          if (r2) paintError(r2, state.err);
          return;
        }
        state.data = body; state.err = ''; state.ts = Date.now();
        var r3 = document.getElementById(ROOT_ID);
        if (r3) paint(r3); else ensure();
      })
      .catch(function (e) {
        state.busy = false;
        state.err = String((e && e.message) || e).slice(0, 120);
        var r4 = document.getElementById(ROOT_ID);
        if (r4) paintError(r4, state.err);
      });
  }

  /* ---------------------------------------------------------------- 붙이기 */
  function observeHome(home) {
    if (typeof MutationObserver === 'undefined') return;
    if (state.obsFor === home) return;
    try { if (state.obs) state.obs.disconnect(); } catch (e) {}
    try {
      state.obs = new MutationObserver(function () {
        try {
          if (state.disabled) return;
          var h = document.getElementById('homeOut');
          if (!h) return;
          var r = document.getElementById(ROOT_ID);
          if (r && r.parentNode === h) return;
          ensure();
        } catch (e) {}
      });
      state.obs.observe(home, { childList: true });
      state.obsFor = home;
    } catch (e) {}
  }

  function ensure() {
    try {
      injectStyle();
      if (state.disabled) return;
      var tab = '';
      try { tab = (typeof INV !== 'undefined' && INV && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
      var slim = (typeof document !== 'undefined' && document.documentElement.getAttribute('data-ui-slim') === '1');
      if (slim) {
        var stratAnchor = document.getElementById('stratTreasureAnchor');
        if (!stratAnchor) return;
        var r0 = document.getElementById(ROOT_ID);
        if (r0 && r0.parentNode === stratAnchor) return;
        r0 = document.createElement('div');
        r0.id = ROOT_ID;
        stratAnchor.appendChild(r0);
        if (state.data) paint(r0);
        else { paintLoading(r0); fetchData(false); }
        return;
      }
      if (tab !== 'home') return;
      var home = document.getElementById('homeOut');
      if (!home) return;
      observeHome(home);
      var root = document.getElementById(ROOT_ID);
      if (root && root.parentNode === home) return;
      root = document.createElement('div');
      root.id = ROOT_ID;
      home.appendChild(root);
      if (state.data) {
        paint(root);
        if (!state.busy && Date.now() - state.ts > 120000) fetchData(false);
      } else if (state.err && Date.now() - state.lastTry < 30000) {
        paintError(root, state.err);
      } else {
        paintLoading(root);
        fetchData(false);
      }
    } catch (e) {}
  }

  try {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () { try { ensure(); } catch (e) {} });
    } else {
      ensure();
    }
  } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  window.InvestTg39 = {
    ensure: ensure,
    reload: function () { fetchData(true); },
    getTab: function () { return state.tab; },
    setTab: function (k) {
      if (!tabValid(k)) return false;
      var root = document.getElementById(ROOT_ID);
      if (root) switchTab(root, k); else saveTab(k);
      return true;
    }
  };
})();
