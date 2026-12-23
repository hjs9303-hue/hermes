/* ============================================================
   261218-9961 · 투자앱 세계은행·거시경제 지표 카드 (독립 모듈 12-macro.js)
   - #tab-charts 안의 #invest-macro-card-root 에 직접 그린다.
   - 데이터: /api/investment/macro
       세계은행(World Bank) Open Data API — 실질이자율·소비자물가·공식환율·GDP 성장률(한국·미국, 연간)
       Frankfurter(ECB) USD/KRW 최근 30일 · Yahoo Finance(VIX·미 10년물·S&P500·금·WTI) · Alternative.me 공포탐욕
   - 외부 바로가기 링크 없음. 숫자·추세 차트(SVG)·요약을 앱 안에 그대로 보여 준다.
   - 정보 표시 전용(매매 판단 아님).
   ============================================================ */
(function () {
  'use strict';
  if (window.__investMacroLoaded) return;
  window.__investMacroLoaded = true;

  var API = '/api/investment/macro';
  var ROOT_ID = 'invest-macro-card-root';
  var STYLE_ID = 'invest-macro-style';
  var refreshTimer = null;
  var inFlight = false;

  /* ---------------------------------------------------------------- 공통 */
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) {
    return typeof v === 'number' && isFinite(v);
  }
  function fx(v, d) {
    return isNum(v) ? v.toFixed(d == null ? 2 : d) : '—';
  }
  function fint(v) {
    return isNum(v) ? Math.round(v).toLocaleString('ko-KR') : '—';
  }
  function frate(v) {
    if (!isNum(v)) return '—';
    try {
      return v.toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    } catch (e) {
      return v.toFixed(2);
    }
  }
  function chgHtml(delta, digits, suffix) {
    if (!isNum(delta)) return '';
    var cls = delta > 0 ? 'up' : (delta < 0 ? 'down' : 'flat');
    var arrow = delta > 0 ? '▲' : (delta < 0 ? '▼' : '–');
    return '<span class="im-chg ' + cls + '">' + arrow + ' ' +
      Math.abs(delta).toFixed(digits == null ? 2 : digits) + (suffix || '') + '</span>';
  }
  function kstShort(iso) {
    // "2026-12-18T14:05:00+09:00" -> "12-18 14:05"
    var s = String(iso || '');
    var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(s);
    if (!m) return s.slice(0, 16);
    return m[2] + '-' + m[3] + ' ' + m[4] + ':' + m[5];
  }
  function shortDate(d) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(d || ''));
    return m ? (m[2] + '-' + m[3]) : String(d || '');
  }

  /* ---------------------------------------------------------------- SVG 차트 */
  function lineChart(seriesList, opts) {
    opts = opts || {};
    var W = 200, H = 60, padX = 6, padT = 8, padB = 8;
    var allYears = [], allVals = [];
    seriesList.forEach(function (s) {
      (s.points || []).forEach(function (p) {
        if (p.year != null && allYears.indexOf(p.year) < 0) allYears.push(p.year);
        if (isNum(p.value)) allVals.push(p.value);
      });
    });
    if (allVals.length < 2) {
      return '<div class="im-nochart">추이 자료가 아직 없어요</div>';
    }
    allYears.sort(function (a, b) { return a - b; });
    var mn = Math.min.apply(null, allVals);
    var mx = Math.max.apply(null, allVals);
    if (mn === mx) { mn -= 1; mx += 1; }
    var span = mx - mn;
    var lo = mn - span * 0.14;
    var hi = mx + span * 0.14;
    function X(year) {
      if (allYears.length < 2) return W / 2;
      var i = allYears.indexOf(year);
      return padX + (W - padX * 2) * (i / (allYears.length - 1));
    }
    function Y(v) {
      return padT + (H - padT - padB) * (1 - (v - lo) / (hi - lo));
    }
    var out = '<svg class="im-svg" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true" focusable="false">';
    if (lo < 0 && hi > 0) {
      var y0 = Y(0).toFixed(1);
      out += '<line class="im-zero" x1="' + padX + '" x2="' + (W - padX) + '" y1="' + y0 + '" y2="' + y0 + '"/>';
    }
    seriesList.forEach(function (s) {
      var pts = (s.points || []).filter(function (p) { return isNum(p.value); });
      if (!pts.length) return;
      var coords = pts.map(function (p) { return X(p.year).toFixed(1) + ',' + Y(p.value).toFixed(1); });
      if (opts.area && pts.length > 1) {
        var base = (H - padB).toFixed(1);
        out += '<polygon class="im-area" points="' + X(pts[0].year).toFixed(1) + ',' + base + ' '
          + coords.join(' ') + ' ' + X(pts[pts.length - 1].year).toFixed(1) + ',' + base + '"/>';
      }
      out += '<polyline class="im-line ' + (s.cls || '') + '" fill="none" points="' + coords.join(' ')
        + '" vector-effect="non-scaling-stroke"/>';
      var last = pts[pts.length - 1];
      out += '<circle class="im-dot ' + (s.cls || '') + '" cx="' + X(last.year).toFixed(1)
        + '" cy="' + Y(last.value).toFixed(1) + '" r="2.4"/>';
    });
    out += '</svg>';
    if (opts.xlab && allYears.length > 1) {
      out += '<div class="im-xlab"><span>' + esc(String(allYears[0]).slice(2)) + '년</span><span>'
        + esc(String(allYears[allYears.length - 1]).slice(2)) + '년</span></div>';
    }
    return out;
  }

  function wbPoints(c) {
    if (!c || !c.series) return [];
    return c.series.map(function (p) { return { year: p.year, value: p.value }; });
  }

  function legRow(c, cls) {
    if (!c || !c.latest) return '';
    return '<div class="im-leg-row"><i class="im-sw ' + cls + '"></i>'
      + '<span class="im-leg-name">' + esc(c.name || c.code) + '</span>'
      + '<span class="im-leg-val">' + fx(c.latest.value, 2) + '%</span>'
      + chgHtml(c.change, 2, '')
      + '<span class="im-leg-yr">' + esc(String((c.latest || {}).year || '').slice(2)) + '년</span></div>';
  }

  function wbYearNote(a, b) {
    // 두 나라의 최신 가용 연도가 다르면 작은 글씨로 알려 준다(세계은행은 나라별로 최신 연도가 다르다).
    if (a && b && a.latest && b.latest && a.latest.year !== b.latest.year) {
      return '<div class="im-tnote">' + esc(b.name || b.code) + ' ' + esc(b.latest.year) + '년 · '
        + esc(a.name || a.code) + ' ' + esc(a.latest.year) + '년 기준</div>';
    }
    return '';
  }

  function tileHead(label, sub) {
    return '<div class="im-th"><span class="im-tk">' + esc(label) + '</span>'
      + '<span class="im-ts">' + esc(sub || '') + '</span></div>';
  }

  function tileEmpty(label, sub) {
    return '<div class="im-tile"><div class="im-th"><span class="im-tk">' + esc(label) + '</span>'
      + '<span class="im-ts">' + esc(sub || '') + '</span></div>'
      + '<div class="im-tv">—</div><div class="im-tc">자료를 받지 못했어요</div></div>';
  }

  /* ---------------------------------------------------------------- 타일 4종 */
  function tileInterest(d) {
    if (!d || !d.ok) return tileEmpty('금리', '실질이자율');
    var c = d.countries || {};
    var kor = c.KOR, usa = c.USA;
    var us10y = d.us10y;
    var main, cap;
    if (us10y && isNum(us10y.value)) {
      main = fx(us10y.value, 2) + '<small>%</small>';
      cap = '미 10년물 수익률 · ' + esc(us10y.date || '');
    } else if (kor && kor.latest) {
      main = fx(kor.latest.value, 2) + '<small>%</small>';
      cap = '한국 실질이자율 · ' + esc(kor.latest.year) + '년';
    } else {
      main = '—'; cap = '금리 자료 없음';
    }
    var chart = lineChart([
      { cls: 'im-a', points: wbPoints(kor) },
      { cls: 'im-b', points: wbPoints(usa) }
    ], { xlab: true });
    return '<div class="im-tile">' + tileHead('금리', '실질이자율·미 10년물')
      + '<div class="im-tv">' + main + '</div>'
      + '<div class="im-tc">' + cap + (us10y && isNum(us10y.change_pct) ? ' ' + chgHtml(us10y.change_pct, 2, '%') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + legRow(kor, 'im-a') + legRow(usa, 'im-b') + '</div>'
      + wbYearNote(kor, usa) + '</div>';
  }

  function tileInflation(d) {
    if (!d || !d.ok) return tileEmpty('물가', '소비자물가');
    var c = d.countries || {};
    var kor = c.KOR, usa = c.USA;
    var headVal = '—', cap = '물가 자료 없음';
    if (kor && kor.latest) {
      headVal = fx(kor.latest.value, 2) + '<small>%</small>';
      cap = '한국 소비자물가 · ' + esc(kor.latest.year) + '년';
    }
    var chart = lineChart([
      { cls: 'im-a', points: wbPoints(kor) },
      { cls: 'im-b', points: wbPoints(usa) }
    ], { xlab: true });
    return '<div class="im-tile">' + tileHead('물가', '소비자물가 상승률')
      + '<div class="im-tv">' + headVal + '</div>'
      + '<div class="im-tc">' + cap + (kor && isNum(kor.change) ? ' ' + chgHtml(kor.change, 2, '%p') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + legRow(kor, 'im-a') + legRow(usa, 'im-b') + '</div>'
      + wbYearNote(kor, usa) + '</div>';
  }

  function tileGdp(d) {
    if (!d || !d.ok) return tileEmpty('GDP', '성장률');
    var c = d.countries || {};
    var kor = c.KOR, usa = c.USA;
    var headVal = '—', cap = 'GDP 자료 없음';
    if (kor && kor.latest) {
      headVal = fx(kor.latest.value, 2) + '<small>%</small>';
      cap = '한국 GDP 성장률 · ' + esc(kor.latest.year) + '년';
    }
    var chart = lineChart([
      { cls: 'im-a', points: wbPoints(kor) },
      { cls: 'im-b', points: wbPoints(usa) }
    ], { xlab: true });
    return '<div class="im-tile">' + tileHead('GDP', '실질 성장률')
      + '<div class="im-tv">' + headVal + '</div>'
      + '<div class="im-tc">' + cap + (kor && isNum(kor.change) ? ' ' + chgHtml(kor.change, 2, '%p') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + legRow(kor, 'im-a') + legRow(usa, 'im-b') + '</div>'
      + wbYearNote(kor, usa) + '</div>';
  }

  function tileFx(d) {
    if (!d || !d.ok) return tileEmpty('환율', 'USD/KRW');
    var live = d.live;
    var wb = d.worldbank || {};
    var kor = (wb.countries || {}).KOR;
    var main = '—', cap = '환율 자료 없음';
    if (live && isNum(live.rate)) {
      main = frate(live.rate) + '<small>원</small>';
      cap = 'USD/KRW · ' + esc(live.date || '');
    }
    var chart = '';
    if (live && live.series && live.series.length > 1) {
      chart = lineChart([{
        cls: 'im-a',
        points: live.series.map(function (p) { return { year: p.date, value: p.value }; })
      }], { area: true });
      // 날짜 x축(시작~끝)
      chart += '<div class="im-xlab"><span>' + esc(shortDate(live.series[0].date)) + '</span><span>'
        + esc(shortDate(live.series[live.series.length - 1].date)) + '</span></div>';
    } else {
      chart = '<div class="im-nochart">추이 자료가 아직 없어요</div>';
    }
    var leg = '';
    if (live && isNum(live.change)) {
      leg += '<div class="im-leg-row"><span class="im-leg-name">전일 대비</span>'
        + '<span class="im-leg-val">' + (live.change > 0 ? '+' : '') + fx(live.change, 2) + '원</span>'
        + chgHtml(live.change_pct, 2, '%') + '</div>';
    }
    if (kor && kor.latest) {
      leg += '<div class="im-leg-row"><i class="im-sw im-b"></i>'
        + '<span class="im-leg-name">연평균</span>'
        + '<span class="im-leg-val">' + fint(kor.latest.value) + '원</span>'
        + '<span class="im-leg-yr">' + esc(String(kor.latest.year).slice(2)) + '년</span></div>';
    }
    return '<div class="im-tile">' + tileHead('환율', 'USD/KRW')
      + '<div class="im-tv">' + main + '</div>'
      + '<div class="im-tc">' + cap + (live && isNum(live.change_pct) ? ' ' + chgHtml(live.change_pct, 2, '%') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + leg + '</div></div>';
  }

  /* ---------------------------------------------------------------- 리스크 */
  function riskCell(label, value, subHtml) {
    return '<div class="im-rm"><span class="im-rm-k">' + esc(label) + '</span>'
      + '<span class="im-rm-v">' + value + '</span>'
      + '<span class="im-rm-c">' + (subHtml || '&nbsp;') + '</span></div>';
  }


  /* 시장 온도 지수 (261217-IB09): VIX 40 · 공포탐욕 40 · Forward P/E 20 가중.
     Forward P/E 는 무료 수집 경로(Yahoo quoteSummary)가 인증을 요구해 현재 미수집이며,
     값이 없을 때는 남은 두 지표 가중치를 비율 그대로 재배분하고 화면에 그 사실을 적는다.
     VIX 점수는 기존 시장온도 수집기와 같은 12~35 구간을 100~0 으로 뒤집어 쓴다. */
  function clamp100(v) { return Math.max(0, Math.min(100, v)); }
  function tempCalc(vixVal, fngVal, fpeVal) {
    var parts = [];
    if (isNum(vixVal)) parts.push({ k: 'VIX', w: 40, score: clamp100((35 - vixVal) / 23 * 100) });
    if (isNum(fngVal)) parts.push({ k: '공포탐욕', w: 40, score: clamp100(fngVal) });
    if (isNum(fpeVal)) parts.push({ k: 'Forward P/E', w: 20, score: clamp100((fpeVal - 10) / 20 * 100) });
    if (!parts.length) return null;
    var wsum = parts.reduce(function (a, x) { return a + x.w; }, 0);
    var score = parts.reduce(function (a, x) { return a + x.score * x.w; }, 0) / wsum;
    var zone = score < 30 ? '냉각' : (score < 50 ? '안정' : (score < 70 ? '과열' : '극단과열'));
    return { score: Math.round(score * 10) / 10, zone: zone, parts: parts, weightSum: wsum };
  }
  function tempBlock(vix, fng) {
    var vixVal = (vix && isNum(vix.value)) ? vix.value : null;
    var fngVal = (fng && isNum(fng.value)) ? fng.value : null;
    var t = tempCalc(vixVal, fngVal, null);
    if (!t) return '';
    var date = (vix && vix.date) || (fng && fng.date) || '';
    var comp = t.parts.map(function (x) {
      return x.k + ' 점수 ' + Math.round(x.score) + ' (가중 ' + Math.round(x.w / t.weightSum * 100) + '%)';
    }).join(' · ');
    return '<div class="im-temp" role="img" aria-label="시장 온도 ' + t.score + '도 ' + esc(t.zone) + '">'
      + '<div class="im-temp-top"><span class="im-temp-k">시장 온도</span>'
      + '<span class="im-temp-v">' + t.score.toFixed(1) + '도 · ' + esc(t.zone) + '</span>'
      + (date ? '<span class="im-temp-date">기준 ' + esc(date) + '</span>' : '') + '</div>'
      + '<div class="im-temp-bar"><i class="im-temp-z1"></i><i class="im-temp-z2"></i>'
      + '<i class="im-temp-z3"></i><i class="im-temp-z4"></i>'
      + '<b class="im-temp-mark" style="left:' + t.score + '%"></b></div>'
      + '<div class="im-temp-lab"><span>0 냉각</span><span>30 안정</span><span>50 과열</span><span>70 극단과열</span></div>'
      + '<div class="im-temp-note">' + esc(comp) + ' · Forward P/E 미수집(무료 수집 경로 인증 필요)으로 가중치 재배분</div>'
      + '</div>';
  }

  /* 심리 비교 (261217-AX09): 공포탐욕·VIX 현재값을 1주·1달·1년 전과 나란히.
     과거 값은 목표 날짜 이전 가장 가까운 날을 쓰고, 없으면 미확인으로 적는다. */
  function agoPoint(series, days) { /* 261221-1627A 없는 날짜·배열 날짜가 다음달 값으로 비교됨 방지, 가격수집·투자판단 아님 */
    if (!Array.isArray(series) || !series.length) return null;
    var _dp = function (v) { if (typeof v !== 'string') return NaN; var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v.trim()); if (!m) return NaN; var d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])); return (d.getUTCFullYear() === +m[1] && d.getUTCMonth() === +m[2] - 1 && d.getUTCDate() === +m[3]) ? d.getTime() : NaN; };
    var last = series[series.length - 1];
    var base = _dp(last && last.date);
    if (!isFinite(base)) return null;
    var target = base - days * 86400000;
    var found = null;
    for (var i = 0; i < series.length; i++) {
      var ts = _dp(series[i] && series[i].date);
      if (isFinite(ts) && ts <= target && isNum(series[i].value)) found = series[i];
    }
    return found;
  }
  function sentRow(label, item, digits) {
    if (!item || !isNum(item.value)) {
      return '<div class="im-sent-row"><span class="im-sent-k">' + esc(label) + '</span>'
        + '<span class="im-sent-v">미확인</span></div>';
    }
    var spans = [[7, '1주 전'], [30, '1달 전'], [365, '1년 전']].map(function (sp) {
      var p = agoPoint(item.series, sp[0]);
      if (!p) return '<span class="im-sent-c"><small>' + sp[1] + '</small>미확인</span>';
      var diff = item.value - p.value;
      var sign = diff > 0 ? '+' : '';
      return '<span class="im-sent-c"><small>' + sp[1] + ' ' + esc(shortDate(p.date)) + '</small>'
        + fx(p.value, digits) + ' <em>(' + sign + fx(diff, digits) + ')</em></span>';
    }).join('');
    return '<div class="im-sent-row"><span class="im-sent-k">' + esc(label) + '</span>'
      + '<span class="im-sent-now"><small>현재</small>' + fx(item.value, digits) + '</span>'
      + spans + '</div>';
  }
  function sentimentBlock(vix, fng) {
    return '<div class="im-sent"><div class="im-sent-top"><span class="im-sent-title">심리 비교</span>'
      + '<span class="im-sent-hint">괄호는 현재와의 차이 · 참고 지표, 매매 판단 아님</span></div>'
      + sentRow('공포탐욕', fng, 0)
      + sentRow('VIX', vix, 2)
      + '</div>';
  }

  function riskBlock(r) {
    if (!r || !r.ok) {
      return '<div class="im-risk"><div class="im-risk-top"><span class="im-risk-k">글로벌 리스크</span>'
        + '<span class="im-pill im-tone-neutral">미확인</span></div>'
        + '<div class="im-risk-sum">글로벌 리스크 자료를 받지 못했어요.</div></div>';
    }
    var it = r.items || {};
    var vix = it.vix, fng = it.fear_greed, us10y = it.us10y, sp = it.sp500, gold = it.gold, oil = it.oil;
    var cells = '';
    if (vix && isNum(vix.value)) {
      cells += riskCell('VIX', fx(vix.value, 2), chgHtml(vix.change_pct, 1, '%'));
    } else {
      cells += riskCell('VIX', '—', '');
    }
    if (fng && isNum(fng.value)) {
      cells += riskCell('공포탐욕', String(fng.value), esc(fng.label_ko || fng.label || ''));
    } else {
      cells += riskCell('공포탐욕', '—', '');
    }
    if (us10y && isNum(us10y.value)) {
      cells += riskCell('미 10년물', fx(us10y.value, 2) + '%', chgHtml(us10y.change, 3, '%p'));
    } else {
      cells += riskCell('미 10년물', '—', '');
    }
    if (sp && isNum(sp.value)) {
      cells += riskCell('S&P 500', fint(sp.value), chgHtml(sp.change_pct, 2, '%'));
    } else {
      cells += riskCell('S&P 500', '—', '');
    }
    if (gold && isNum(gold.value)) {
      cells += riskCell('금(온스)', '$' + fint(gold.value), chgHtml(gold.change_pct, 1, '%'));
    } else {
      cells += riskCell('금(온스)', '—', '');
    }
    if (oil && isNum(oil.value)) {
      cells += riskCell('WTI', '$' + fx(oil.value, 1), chgHtml(oil.change_pct, 1, '%'));
    } else {
      cells += riskCell('WTI', '—', '');
    }
    var tone = r.tone || 'neutral';
    var vixNote = '';
    if (vix && vix.series && vix.series.length > 1) {
      vixNote = '<div class="im-vixchart">' + lineChart([{
        cls: 'im-b',
        points: vix.series.slice(-24).map(function (p) { return { year: p.date, value: p.value }; })
      }], { area: true }).replace(/<div class="im-xlab">[\s\S]*?<\/div>/, '')
        + '<span class="im-vixcap">VIX 1개월</span></div>';
    }
    return '<div class="im-risk">'
      + '<div class="im-risk-top"><span class="im-risk-k">글로벌 리스크</span>'
      + '<span class="im-pill im-tone-' + esc(tone) + '">' + esc(r.level_ko || '보통') + '</span>'
      + '<span class="im-risk-hint">VIX·공포탐욕 기준</span></div>'
      + '<div class="im-risk-sum">' + esc(r.summary || '') + '</div>'
      + tempBlock(vix, fng)
      + sentimentBlock(vix, fng)
      + '<div class="im-risk-grid">' + cells + '</div>'
      + vixNote
      + '</div>';
  }

  /* ---------------------------------------------------------------- 렌더 */
  function render(root, data) {
    var updated = data.fetched_at ? kstShort(data.fetched_at) : '';
    var staleNote = (String(data.cache || '').trim().toLowerCase() === 'stale') ? ' · 새 값 받는 중…' : ''; // 261221-0534A
    var html = '<section class="im-card" id="im-card" aria-labelledby="im-title">'
      + '<div class="im-head"><div class="im-head-l">'
      + '<span class="im-dot" aria-hidden="true"></span>'
      + '<span class="im-title" id="im-title">세계은행 거시지표</span>'
      + '<span class="im-badge">세계은행 Open Data</span></div>'
      + '<div class="im-updated">' + (updated ? ('갱신 ' + esc(updated) + ' · 6시간 캐시') : '') + esc(staleNote) + '</div></div>'
      + riskBlock(data.risk)
      + '<div class="im-grid">'
      + tileInterest(data.interest)
      + tileInflation(data.inflation)
      + tileFx(data.fx)
      + tileGdp(data.gdp)
      + '</div>'
      + '<div class="im-foot">출처: 세계은행 Open Data(연간, 최신 가용 연도) · Frankfurter(ECB) 환율'
      + ' · Yahoo Finance(VIX·미 10년물·지수·원자재) · Alternative.me(공포탐욕). 투자 판단이 아닌 참고용 지표입니다.</div>'
      + '</section>';
    root.innerHTML = html;
    root.setAttribute('data-im-state', 'ready');
  }

  function renderLoading(root) {
    root.innerHTML = '<section class="im-card im-placeholder"><div class="im-head"><div class="im-head-l">'
      + '<span class="im-dot" aria-hidden="true"></span><span class="im-title">세계은행 거시지표</span>'
      + '<span class="im-badge">세계은행 Open Data</span></div></div>'
      + '<div class="im-loadmsg">세계은행·거시지표를 불러오는 중…</div></section>';
    root.setAttribute('data-im-state', 'loading');
  }

  function renderError(root, detail) {
    if (root.getAttribute('data-im-state') === 'ready') return; // 이미 좋은 값이 있으면 그대로 둔다
    root.innerHTML = '<section class="im-card im-placeholder"><div class="im-head"><div class="im-head-l">'
      + '<span class="im-dot" aria-hidden="true"></span><span class="im-title">세계은행 거시지표</span>'
      + '<span class="im-badge">세계은행 Open Data</span></div></div>'
      + '<div class="im-loadmsg">거시지표를 불러오지 못했어요. 잠시 뒤 다시 시도합니다.'
      + (detail ? '<small>' + esc(String(detail).slice(0, 80)) + '</small>' : '') + '</div></section>';
    root.setAttribute('data-im-state', 'error');
  }

  function scheduleRetry(root, ms) {
    if (refreshTimer) clearTimeout(refreshTimer);
    refreshTimer = setTimeout(function () {
      refreshTimer = null;
      load(root);
    }, ms);
  }

  function load(root) {
    if (inFlight) return;
    inFlight = true;
    var url = API + '?_=' + Date.now();
    fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        inFlight = false;
        if (!data || !data.ok) {
          renderError(root, (data && data.error) || 'no data');
          scheduleRetry(root, 15000);
          return;
        }
        render(root, data);
        if (String(data.cache || '').trim().toLowerCase() === 'stale' || data.refreshing) scheduleRetry(root, 20000);
      })
      .catch(function (err) {
        inFlight = false;
        renderError(root, (err && err.message) || 'network');
        scheduleRetry(root, 20000);
      });
  }

  /* ---------------------------------------------------------------- 스타일 */
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#invest-macro-card-root{',
      '--im-card:#FFFFFF;--im-soft:#FBF8F1;--im-ink:#1B1913;--im-muted:#5C574B;--im-line:#DDD3BE;',
      '--im-a:#2F5D8C;--im-b:#A04A22;--im-area:rgba(47,93,140,.13);',
      '--im-up:#B3261E;--im-down:#1B64DA;',
      '--im-danger:#B3261E;--im-danger-bg:#FBEDEC;--im-warn:#8A5A00;--im-warn-bg:#FBF3DF;',
      '--im-calm:#2F5D3A;--im-calm-bg:#EDF4EE;--im-neutral:#2F5D8C;--im-neutral-bg:#EDF2F8;',
      'width:100%;max-width:100%;min-width:0;box-sizing:border-box;margin:0;color:var(--im-ink);',
      'font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard",sans-serif;',
      'line-height:1.4;letter-spacing:-.01em;-webkit-text-size-adjust:100%}',
      'html[data-theme="dark"] #invest-macro-card-root,html[data-ds-theme="dark"] #invest-macro-card-root{',
      '--im-card:#211E1A;--im-soft:#2B2721;--im-ink:#F2EDE3;--im-muted:#C9C2B2;--im-line:#453E33;',
      '--im-a:#9CC0E8;--im-b:#F0A37E;--im-area:rgba(156,192,232,.16);',
      '--im-up:#FCA5A5;--im-down:#9CC0E8;',
      '--im-danger:#FCA5A5;--im-danger-bg:#38211E;--im-warn:#F0C36D;--im-warn-bg:#38301C;',
      '--im-calm:#8FC49A;--im-calm-bg:#22301F;--im-neutral:#9CC0E8;--im-neutral-bg:#1F2A38}',
      'html[data-dt="toss"] #invest-macro-card-root{',
      '--im-card:var(--dt-card);--im-soft:var(--dt-card2);--im-ink:var(--dt-ink);--im-muted:var(--dt-ink2);',
      '--im-line:var(--dt-line);--im-a:var(--dt-accent);--im-b:var(--dt-up);--im-area:rgba(27,100,218,.12);',
      '--im-up:var(--dt-up);--im-down:var(--dt-down);',
      '--im-danger:var(--dt-up);--im-danger-bg:rgba(216,35,42,.10);--im-warn:var(--dt-warn);--im-warn-bg:rgba(255,196,107,.14);',
      '--im-calm:var(--dt-down);--im-calm-bg:rgba(27,100,218,.10);--im-neutral:var(--dt-accent);--im-neutral-bg:var(--dt-accent-soft)}',
      'html[data-dt="toss"][data-dt-mode="dark"] #invest-macro-card-root{--im-area:rgba(111,168,255,.16)}',
      '#invest-macro-card-root *{box-sizing:border-box}',
      '#invest-macro-card-root .im-card{background:var(--im-card);color:var(--im-ink);border:1px solid var(--im-line);',
      'border-top:3px solid var(--im-a);border-radius:16px;padding:14px;box-shadow:0 2px 10px rgba(90,70,40,.07);',
      'width:100%;max-width:100%;min-width:0;overflow:hidden}',
      'html[data-dt="toss"] #invest-macro-card-root .im-card{border-radius:var(--dt-radius);border-color:var(--dt-line);',
      'border-top-color:var(--dt-accent);box-shadow:var(--dt-shadow)}',
      '#invest-macro-card-root .im-head{display:flex;align-items:center;justify-content:space-between;gap:6px 8px;',
      'flex-wrap:wrap;margin:0 0 10px;padding:0 0 8px;border-bottom:1.5px dashed var(--im-line)}',
      '#invest-macro-card-root .im-head-l{display:flex;align-items:center;gap:7px;min-width:0;flex-wrap:wrap}',
      '#invest-macro-card-root .im-dot{width:9px;height:9px;border-radius:50%;border:2px solid var(--im-a);',
      'background:var(--im-card);flex:0 0 auto}',
      '#invest-macro-card-root .im-title{font-size:16px;font-weight:800;letter-spacing:-.02em;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-badge{font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;',
      'background:var(--im-neutral-bg);color:var(--im-neutral);border:1px solid var(--im-line);white-space:nowrap}',
      '#invest-macro-card-root .im-updated{font-size:11.5px;color:var(--im-muted);white-space:nowrap}',
      /* 글로벌 리스크 */
      '#invest-macro-card-root .im-risk{background:var(--im-soft);border:1px solid var(--im-line);border-radius:12px;',
      'padding:10px 11px;margin:0 0 9px;min-width:0}',
      '#invest-macro-card-root .im-risk-top{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-macro-card-root .im-risk-k{font-size:13px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-risk-hint{font-size:10.5px;color:var(--im-muted);white-space:nowrap}',
      '#invest-macro-card-root .im-pill{font-size:11px;font-weight:800;padding:2px 8px;border-radius:999px;',
      'white-space:nowrap;border:1px solid transparent}',
      '#invest-macro-card-root .im-tone-danger{background:var(--im-danger-bg);color:var(--im-danger);border-color:var(--im-danger)}',
      '#invest-macro-card-root .im-tone-warn{background:var(--im-warn-bg);color:var(--im-warn);border-color:var(--im-warn)}',
      '#invest-macro-card-root .im-tone-calm{background:var(--im-calm-bg);color:var(--im-calm);border-color:var(--im-calm)}',
      '#invest-macro-card-root .im-tone-neutral{background:var(--im-neutral-bg);color:var(--im-neutral);border-color:var(--im-neutral)}',
      '#invest-macro-card-root .im-risk-sum{font-size:12px;line-height:1.5;color:var(--im-muted);margin:5px 0 0;',
      'word-break:keep-all;overflow-wrap:anywhere}',
      '#invest-macro-card-root .im-risk-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;margin-top:8px}',
      '#invest-macro-card-root .im-rm{background:var(--im-card);border:1px solid var(--im-line);border-radius:9px;',
      'padding:6px 7px;min-width:0;display:flex;flex-direction:column;gap:1px}',
      '#invest-macro-card-root .im-rm-k{font-size:10px;font-weight:700;color:var(--im-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-rm-v{font-size:13px;font-weight:800;color:var(--im-ink);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-rm-c{font-size:10px;font-weight:700;color:var(--im-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-rm-c .im-chg{font-size:10px;margin-left:0}',
      '#invest-macro-card-root .im-vixchart{display:flex;align-items:center;gap:8px;margin-top:7px;min-width:0}',
      '#invest-macro-card-root .im-vixchart .im-svg{flex:1 1 auto;height:30px;min-width:0}',
      '#invest-macro-card-root .im-vixcap{font-size:10px;font-weight:700;color:var(--im-muted);white-space:nowrap;flex:0 0 auto}',
      '#invest-macro-card-root .im-temp{margin-top:8px;background:var(--im-card);border:1px solid var(--im-line);border-radius:9px;padding:7px 8px;min-width:0}',
      '#invest-macro-card-root .im-temp-top{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-macro-card-root .im-temp-k{font-size:12px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-temp-v{font-size:13px;font-weight:800;color:var(--im-ink);font-variant-numeric:tabular-nums;white-space:nowrap}',
      '#invest-macro-card-root .im-temp-date{font-size:10px;font-weight:600;color:var(--im-muted);white-space:nowrap;margin-left:auto}',
      '#invest-macro-card-root .im-temp-bar{position:relative;display:flex;height:8px;border-radius:99px;overflow:visible;margin-top:6px}',
      '#invest-macro-card-root .im-temp-bar i{display:block;height:100%}',
      '#invest-macro-card-root .im-temp-z1{width:30%;background:var(--im-calm-bg);border-radius:99px 0 0 99px}',
      '#invest-macro-card-root .im-temp-z2{width:20%;background:var(--im-neutral-bg)}',
      '#invest-macro-card-root .im-temp-z3{width:20%;background:var(--im-warn-bg)}',
      '#invest-macro-card-root .im-temp-z4{width:30%;background:var(--im-danger-bg);border-radius:0 99px 99px 0}',
      '#invest-macro-card-root .im-temp-mark{position:absolute;top:-3px;width:3px;height:14px;border-radius:2px;background:var(--im-ink);transform:translateX(-50%)}',
      '#invest-macro-card-root .im-temp-lab{display:flex;justify-content:space-between;gap:4px;font-size:9.5px;font-weight:600;color:var(--im-muted);margin-top:3px;white-space:nowrap;overflow:hidden}',
      '#invest-macro-card-root .im-sent{margin-top:8px;background:var(--im-soft);border:1px solid var(--im-line);border-radius:9px;padding:7px 8px;min-width:0}',
      '#invest-macro-card-root .im-sent-top{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-macro-card-root .im-sent-title{font-size:12px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-hint{font-size:9.5px;font-weight:600;color:var(--im-muted);word-break:keep-all}',
      '#invest-macro-card-root .im-sent-row{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;margin-top:5px;min-width:0;font-variant-numeric:tabular-nums}',
      '#invest-macro-card-root .im-sent-k{font-size:11px;font-weight:800;color:var(--im-ink);min-width:44px;white-space:nowrap}',
      '#invest-macro-card-root .im-sent-now{font-size:13px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-c{font-size:11px;font-weight:700;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-row small{display:block;font-size:9px;font-weight:600;color:var(--im-muted);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-c em{font-style:normal;color:var(--im-muted);font-weight:600}',
      '#invest-macro-card-root .im-temp-note{font-size:10px;line-height:1.45;color:var(--im-muted);margin-top:3px;word-break:keep-all;overflow-wrap:anywhere}',
      /* 지표 타일 4종 */
      '#invest-macro-card-root .im-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;min-width:0}',
      '@media (min-width:640px){#invest-macro-card-root .im-grid{grid-template-columns:repeat(4,minmax(0,1fr))}',
      '#invest-macro-card-root .im-risk-grid{grid-template-columns:repeat(6,minmax(0,1fr))}}',
      '#invest-macro-card-root .im-tile{background:var(--im-soft);border:1px solid var(--im-line);border-radius:12px;',
      'padding:9px 9px 8px;min-width:0;display:flex;flex-direction:column;gap:2px}',
      '#invest-macro-card-root .im-th{display:flex;align-items:baseline;justify-content:space-between;gap:4px;min-width:0}',
      '#invest-macro-card-root .im-tk{font-size:12.5px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-ts{font-size:10px;font-weight:600;color:var(--im-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}',
      '#invest-macro-card-root .im-tv{font-size:23px;font-weight:800;letter-spacing:-.03em;color:var(--im-ink);',
      'line-height:1.15;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-tv small{font-size:13px;font-weight:700;color:var(--im-muted);margin-left:1px;letter-spacing:0}',
      '#invest-macro-card-root .im-tc{font-size:10.5px;font-weight:600;color:var(--im-muted);line-height:1.35;',
      'word-break:keep-all;overflow-wrap:anywhere;min-height:14px}',
      '#invest-macro-card-root .im-tc .im-chg{font-size:10.5px}',
      '#invest-macro-card-root .im-tchart{margin-top:4px;min-width:0}',
      '#invest-macro-card-root .im-svg{display:block;width:100%;height:auto;overflow:visible}',
      '#invest-macro-card-root .im-line{stroke-width:2;stroke-linecap:round;stroke-linejoin:round}',
      '#invest-macro-card-root .im-line.im-a{stroke:var(--im-a)}',
      '#invest-macro-card-root .im-line.im-b{stroke:var(--im-b)}',
      '#invest-macro-card-root .im-dot.im-a{fill:var(--im-a)}',
      '#invest-macro-card-root .im-dot.im-b{fill:var(--im-b)}',
      '#invest-macro-card-root .im-area{fill:var(--im-area);stroke:none}',
      '#invest-macro-card-root .im-zero{stroke:var(--im-line);stroke-width:1;stroke-dasharray:3 3}',
      '#invest-macro-card-root .im-nochart{font-size:10.5px;color:var(--im-muted);padding:12px 0;text-align:center}',
      '#invest-macro-card-root .im-xlab{display:flex;justify-content:space-between;font-size:9.5px;color:var(--im-muted);',
      'margin-top:1px;font-variant-numeric:tabular-nums;line-height:1.2}',
      '#invest-macro-card-root .im-tleg{display:flex;flex-direction:column;gap:1px;margin-top:3px;min-width:0}',
      '#invest-macro-card-root .im-tnote{font-size:9.5px;font-weight:600;color:var(--im-muted);line-height:1.35;margin-top:2px;word-break:keep-all}',
      '#invest-macro-card-root .im-leg-row{display:flex;align-items:center;gap:4px;min-width:0;font-size:10.5px;line-height:1.4}',
      '#invest-macro-card-root .im-sw{width:7px;height:7px;border-radius:2px;flex:0 0 auto}',
      '#invest-macro-card-root .im-sw.im-a{background:var(--im-a)}',
      '#invest-macro-card-root .im-sw.im-b{background:var(--im-b)}',
      '#invest-macro-card-root .im-leg-name{font-weight:700;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-leg-val{margin-left:auto;font-weight:800;color:var(--im-ink);',
      'font-variant-numeric:tabular-nums;white-space:nowrap}',
      '#invest-macro-card-root .im-leg-yr{font-size:9px;color:var(--im-muted);white-space:nowrap;flex:0 0 auto}',
      '#invest-macro-card-root .im-chg{font-size:10.5px;font-weight:800;white-space:nowrap;font-variant-numeric:tabular-nums}',
      '#invest-macro-card-root .im-chg.up{color:var(--im-up)}',
      '#invest-macro-card-root .im-chg.down{color:var(--im-down)}',
      '#invest-macro-card-root .im-chg.flat{color:var(--im-muted)}',
      '#invest-macro-card-root .im-foot{font-size:10.5px;color:var(--im-muted);line-height:1.5;margin-top:9px;',
      'padding-top:7px;border-top:1px dashed var(--im-line);word-break:keep-all;overflow-wrap:anywhere}',
      '#invest-macro-card-root .im-loadmsg{font-size:13px;color:var(--im-muted);padding:14px 0 10px;line-height:1.5}',
      '#invest-macro-card-root .im-loadmsg small{display:block;font-size:11px;margin-top:4px;opacity:.8}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  /* ---------------------------------------------------------------- 시작 */
  function init() {
    injectStyle();
    var root = document.getElementById(ROOT_ID);
    if (!root) return;
    renderLoading(root);
    load(root);
  }

  window.InvestMacro = { tempCalc: tempCalc, reload: function () { var r = document.getElementById(ROOT_ID); if (r) load(r); } };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
