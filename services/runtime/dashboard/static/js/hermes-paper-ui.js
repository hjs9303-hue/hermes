/* hermes-paper-ui.js — 261221-UI-COMMON1
   웜아이보리 공통 디자인 모듈 스위치 + 스파크라인/게이지/접기 도우미.
   끄기(즉시 OFF): 이 스크립트보다 먼저 window.PAPER_UI_V1=0 을 두거나
   localStorage에 PAPER_UI_V1=0 을 저장하면 html[data-paper-ui]를 붙이지 않는다.
   켜기: HermesPaperUI.enable() / 끄기: HermesPaperUI.disable() */
(function () {
  'use strict';
  var root = (typeof document !== 'undefined' && document.documentElement) || null;

  function storedOff() {
    try {
      return typeof localStorage !== 'undefined' &&
        String(localStorage.getItem('PAPER_UI_V1')) === '0';
    } catch (e) { return false; }
  }
  function killSwitchOff() {
    if (typeof window !== 'undefined' &&
        (window.PAPER_UI_V1 === 0 || window.PAPER_UI_V1 === '0')) return true;
    return storedOff();
  }
  function enabled() {
    return !!(root && root.getAttribute('data-paper-ui') === '1');
  }
  function uiV1Off() {
    if (typeof window !== 'undefined' &&
        (window.UI_REDESIGN_V1 === 0 || window.UI_REDESIGN_V1 === '0')) return true;
    try {
      return typeof localStorage !== 'undefined' &&
        String(localStorage.getItem('UI_REDESIGN_V1')) === '0';
    } catch (e) { return false; }
  }
  function enable() {
    if (root) {
      root.setAttribute('data-paper-ui', '1');
      if (!uiV1Off()) root.setAttribute('data-ui-v1', '1');
      else root.setAttribute('data-ui-v1', '0');
    }
    return enabled();
  }
  function disable() {
    if (root) {
      root.removeAttribute('data-paper-ui');
      root.setAttribute('data-ui-v1', '0');
    }
    return enabled();
  }

  function nums(values) {
    if (!Array.isArray(values)) return [];
    return values.filter(function (v) { return typeof v === 'number' && isFinite(v); });
  }
  /* 숫자 배열 -> 인라인 SVG 스파크라인 문자열. 깨진 값은 버리고, 2개 미만이면 빈 문자열. */
  function sparkline(values, opts) {
    var pts = nums(values);
    if (pts.length < 2) return '';
    opts = opts || {};
    var w = 100, h = 32, pad = 2;
    var min = Math.min.apply(null, pts), max = Math.max.apply(null, pts);
    var span = (max - min) || 1;
    var xy = pts.map(function (v, i) {
      var x = pad + (w - pad * 2) * i / (pts.length - 1);
      var y = h - pad - (h - pad * 2) * (v - min) / span;
      return [Math.round(x * 10) / 10, Math.round(y * 10) / 10];
    });
    var line = xy.map(function (p) { return p[0] + ',' + p[1]; }).join(' ');
    var area = 'M' + xy[0][0] + ',' + h + ' L' +
      xy.map(function (p) { return p[0] + ',' + p[1]; }).join(' L') +
      ' L' + xy[xy.length - 1][0] + ',' + h + ' Z';
    var cls = opts.alt ? 'hp-spark-line hp-alt' : 'hp-spark-line';
    return '<svg class="hp-spark" viewBox="0 0 ' + w + ' ' + h +
      '" preserveAspectRatio="none" aria-hidden="true" focusable="false">' +
      '<path class="hp-spark-area" d="' + area + '"/>' +
      '<polyline class="' + cls + '" points="' + line + '"/></svg>';
  }
  function mountSpark(el, values, opts) {
    if (!el) return false;
    el.innerHTML = sparkline(values, opts);
    return !!el.innerHTML;
  }
  /* 0~100 점수 -> 온도 게이지 HTML. 범위 밖·숫자 아닌 값은 0으로 눌러 둔다. */
  function gauge(score, labels) {
    var s = (typeof score === 'number' && isFinite(score)) ? score : 0;
    s = Math.max(0, Math.min(100, s));
    var lab = Array.isArray(labels) && labels.length === 4
      ? labels : ['0 냉각', '30 안정', '50 과열', '70 극단과열'];
    var esc = function (t) {
      return String(t == null ? '' : t).replace(/[&<>"]/g, function (c) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
      });
    };
    return '<div class="hp-gauge"><div class="hp-gauge-bar">' +
      '<i class="hp-gauge-z1"></i><i class="hp-gauge-z2"></i>' +
      '<i class="hp-gauge-z3"></i><i class="hp-gauge-z4"></i>' +
      '<b class="hp-gauge-mark" style="left:' + s + '%"></b></div>' +
      '<div class="hp-gauge-lab">' +
      lab.map(function (t) { return '<span>' + esc(t) + '</span>'; }).join('') +
      '</div></div>';
  }
  /* .hp-collapse-btn 클릭 -> aria-controls 대상(없으면 다음 .hp-collapse-body) 접기/펼치기 */
  function initCollapse(scope) {
    var host = scope || (typeof document !== 'undefined' ? document : null);
    if (!host || host.__hpCollapseBound) return false;
    host.__hpCollapseBound = true;
    host.addEventListener('click', function (ev) {
      var btn = ev.target && ev.target.closest
        ? ev.target.closest('.hp-collapse-btn') : null;
      if (!btn) return;
      var id = btn.getAttribute('aria-controls');
      var body = id ? document.getElementById(id) : null;
      if (!body && btn.nextElementSibling &&
          btn.nextElementSibling.classList.contains('hp-collapse-body')) {
        body = btn.nextElementSibling;
      }
      if (!body) return;
      var open = btn.getAttribute('aria-expanded') === 'true';
      btn.setAttribute('aria-expanded', open ? 'false' : 'true');
      if (open) body.setAttribute('hidden', ''); else body.removeAttribute('hidden');
    });
    return true;
  }

  var api = {
    version: '261221-UI-COMMON1',
    enabled: enabled, enable: enable, disable: disable,
    sparkline: sparkline, mountSpark: mountSpark,
    gauge: gauge, initCollapse: initCollapse
  };
  if (typeof window !== 'undefined') window.HermesPaperUI = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;

  if (!killSwitchOff()) {
    enable();
    if (typeof document !== 'undefined') {
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { initCollapse(); });
      } else {
        initCollapse();
      }
    }
  }
})();

/* INVEST_CHART_QA_V1 (shared module) */
(function(){
  if (window.localStorage && localStorage.getItem('INVEST_CHART_QA_V1') === '0') return;
  const MAP = [
    [/LOW_COVERAGE/g, '데이터 수집 중'],
    [/closed_cached/g, '장 마감 저장값'],
    [/daily-series/g, '일봉 기준'],
    [/STALE_WATCH/g, '갱신 대기']
  ];
  function cleanText(root){
    if (!root) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      const p = n.parentElement;
      if (!p || p.tagName === 'SCRIPT' || p.tagName === 'STYLE') continue;
      let v = n.nodeValue;
      let changed = false;
      for (const [re, rep] of MAP) {
        if (re.test(v)) { v = v.replace(re, rep); changed = true; }
      }
      // 32탄: 미집계 엔진 0/20·0/15·0/10이 실제 0점과 헷갈리지 않게 표기
      if (/\b0\/(20|15|10)\b/.test(v) && /TG4|차분|코봉|EMA/.test(v)) {
        v = v.replace(/\b0\/(20|15|10)\b/g, '미집계(–)');
        changed = true;
      }
      if (changed) n.nodeValue = v;
    }
  }
  function run(){
    cleanText(document.body);
    // 중복 [접기] 버튼 숨김 (한 카드 헤더당 첫 1개만 유지)
    document.querySelectorAll('.card, section, article').forEach(card => {
      const folds = [...card.querySelectorAll('button')].filter(b => (b.innerText||'').trim() === '접기');
      folds.slice(1).forEach(b => b.classList.add('slim-dup-hidden'));
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run);
  else run();
  setTimeout(run, 800);
  setTimeout(run, 2000);
})();
