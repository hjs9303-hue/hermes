/* ===== dashboard-features.js — 대시보드 기능 6개 + 오늘 흐름 살아있는 숫자
   홈 꾸미기 / 조용한 시간(표시는 display-settings.js) / 검색 / 브리핑 듣기(이미 있음, 확인만)
   / 차트 크게 보기 / 당겨서 새로고침 / 오늘 흐름 숫자.
   슈퍼앱(index.html)과 협업관제(collab.html) 둘 다에서 돌아가요. 페이지에 있는 것만 켜져요. ===== */
(function () {
  'use strict';

  function $(s, r) { return (r || document).querySelector(s); }
  function $all(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function lsGet(k, fb) { try { var v = localStorage.getItem(k); return v === null ? fb : JSON.parse(v); } catch (_) { return fb; } }
  function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) {} }

  /* ---------- 검색: 티켓·문서·뉴스 한 번에 ---------- */
  function initSearch() {
    var btn = document.getElementById('ds-search-btn');
    var overlay = document.getElementById('ds-search-overlay');
    if (!btn || !overlay) return;
    var input = $('#ds-search-input', overlay);
    var results = $('#ds-search-results', overlay);
    var closeBtn = $('#ds-search-close', overlay);
    var timer = null;
    function open() {
      overlay.hidden = false;
      document.body.style.overflow = 'hidden';
      setTimeout(function () { input.focus(); }, 50);
    }
    function close() {
      overlay.hidden = true;
      document.body.style.overflow = '';
      input.value = '';
      results.innerHTML = '';
    }
    btn.addEventListener('click', open);
    if (closeBtn) closeBtn.addEventListener('click', close);
    overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !overlay.hidden) close(); });
    input.addEventListener('input', function () {
      clearTimeout(timer);
      var q = input.value.trim();
      if (q.length < 2) { results.innerHTML = '<div class="ds-search-hint">두 글자 이상 적어주세요.</div>'; return; }
      results.innerHTML = '<div class="ds-search-hint">찾는 중…</div>';
      timer = setTimeout(function () { runSearch(q, results); }, 350);
    });
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  async function runSearch(q, box) {
    var out = { tickets: [], docs: [], news: [] };
    try {
      var r1 = await fetch('/api/search?q=' + encodeURIComponent(q));
      var d1 = await r1.json();
      out.tickets = d1.tickets || [];
      out.docs = d1.docs || [];
    } catch (_) {}
    try {
      var r2 = await fetch('/api/news/feed?scope=key&sort=importance');
      var d2 = await r2.json();
      var items = d2.items || [];
      var ql = q.toLowerCase();
      out.news = items.filter(function (it) {
        var t = ((it.title || '') + ' ' + (it.summary || '')).toLowerCase();
        return t.indexOf(ql) > -1;
      }).slice(0, 5);
    } catch (_) {}
    // 이 화면 카드 제목에서도 찾기
    var pageHits = [];
    $all('.card-title, .ms-title, h1, h2').forEach(function (el) {
      if (el.textContent && el.textContent.indexOf(q) > -1 && pageHits.length < 5) {
        pageHits.push(el.textContent.trim().slice(0, 40));
      }
    });
    var html = '';
    if (out.tickets.length) {
      html += '<div class="ds-search-group">티켓</div>' + out.tickets.map(function (t) {
        return '<button type="button" class="ds-search-item" data-go="collab"><b>' + esc(t.title || t.id || '') + '</b><span>' + esc(t.state || '') + ' · ' + esc(t.folder || '') + '</span></button>';
      }).join('');
    }
    if (out.docs.length) {
      html += '<div class="ds-search-group">문서</div>' + out.docs.map(function (d) {
        return '<div class="ds-search-item"><b>' + esc(d.title || d.path || '') + '</b><span>' + esc(d.path || '') + '</span></div>';
      }).join('');
    }
    if (out.news.length) {
      html += '<div class="ds-search-group">뉴스</div>' + out.news.map(function (n) {
        return '<button type="button" class="ds-search-item" data-go="news"><b>' + esc(n.title || '') + '</b><span>' + esc(n.source || '') + '</span></button>';
      }).join('');
    }
    if (pageHits.length) {
      html += '<div class="ds-search-group">이 화면</div>' + pageHits.map(function (t) {
        return '<div class="ds-search-item"><b>' + esc(t) + '</b></div>';
      }).join('');
    }
    if (!html) html = '<div class="ds-search-hint">찾은 게 없어요. 다른 말을 넣어보세요.</div>';
    box.innerHTML = html;
    $all('[data-go="collab"]', box).forEach(function (b) {
      b.addEventListener('click', function () { location.href = '/collab.html'; });
    });
    $all('[data-go="news"]', box).forEach(function (b) {
      b.addEventListener('click', function () {
        var ov = document.getElementById('ds-search-overlay');
        if (ov) ov.hidden = true;
        document.body.style.overflow = '';
        if (typeof window.switchTab === 'function') window.switchTab('tab-briefing');
      });
    });
  }

  /* ---------- 차트 크게 보기 ---------- */
  function initChartZoom() {
    var modal = document.getElementById('ds-chart-modal');
    if (!modal) return;
    var img = $('#ds-chart-img', modal);
    var title = $('#ds-chart-title', modal);
    var closeBtn = $('#ds-chart-close', modal);
    function open(canvas) {
      try {
        img.src = canvas.toDataURL('image/png');
      } catch (_) { return; }
      title.textContent = (canvas.getAttribute('aria-label') || canvas.id || '차트').replace(/-/g, ' ');
      modal.hidden = false;
      document.body.style.overflow = 'hidden';
    }
    function close() {
      modal.hidden = true;
      document.body.style.overflow = '';
    }
    if (closeBtn) closeBtn.addEventListener('click', close);
    modal.addEventListener('click', function (e) { if (e.target === modal) close(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !modal.hidden) close(); });
    $all('#tab-charts canvas, #tab-investment canvas, #tab-vision canvas').forEach(function (cv) {
      cv.style.cursor = 'zoom-in';
      cv.addEventListener('click', function () { open(cv); });
    });
  }

  /* ---------- 당겨서 새로고침 ---------- */
  function initPullRefresh() {
    var startY = 0, pulling = false, dist = 0;
    var ind = document.getElementById('ds-pull-ind');
    if (!ind) return;
    document.addEventListener('touchstart', function (e) {
      if (window.scrollY <= 0 && e.touches.length === 1) {
        startY = e.touches[0].clientY; pulling = true; dist = 0;
      }
    }, { passive: true });
    document.addEventListener('touchmove', function (e) {
      if (!pulling) return;
      dist = e.touches[0].clientY - startY;
      if (dist > 0 && window.scrollY <= 0) {
        if (dist > 30) {
          ind.hidden = false;
          ind.textContent = dist > 80 ? '놓으면 새로고침해요' : '아래로 당기면 새로고침해요';
          ind.style.opacity = String(Math.min(1, dist / 90));
        }
      } else { ind.hidden = true; }
    }, { passive: true });
    document.addEventListener('touchend', function () {
      if (!pulling) return;
      pulling = false;
      ind.hidden = true;
      if (dist > 80) doRefresh();
      dist = 0;
    }, { passive: true });
  }
  function doRefresh() {
    var done = false;
    try {
      if (typeof window.refreshOverview === 'function') { window.refreshOverview(); done = true; }
    } catch (_) {}
    try { if (typeof window.__flowRefreshNow === 'function') window.__flowRefreshNow(); } catch (_) {}
    try { if (typeof window.loadBriefing === 'function') window.loadBriefing(); } catch (_) {}
    if (window.DS && window.DS.apply) window.DS.apply();
    toast('최신 정보로 바꿨어요.');
    if (!done) setTimeout(function () { location.reload(); }, 600);
  }
  function toast(msg) {
    if (window.DS && window.DS.isQuiet && window.DS.isQuiet()) return;
    if (typeof window.showToast === 'function') { window.showToast(msg); return; }
    if (window.AppShared && typeof window.AppShared.toast === 'function') { window.AppShared.toast(msg); return; }
    var el = document.getElementById('ds-toast');
    if (el) {
      el.textContent = msg;
      el.hidden = false;
      clearTimeout(el._t);
      el._t = setTimeout(function () { el.hidden = true; }, 2200);
    }
  }

  /* ---------- 홈 꾸미기: 순서 바꾸기 + 숨기기 ---------- */
  var HOME_KEY = 'hermes-home-layout';
  var HOME_BLOCKS = [
    { key: 'hero', label: '오늘 한눈에', sel: '#tab-home .home-hero' },
    { key: 'shortcuts', label: '바로가기', sel: '#tab-home .home-shortcuts' },
    { key: 'learned', label: '오늘 배운 것', sel: '#today-learned-card' }
  ];
  function applyHomeLayout() {
    var home = document.getElementById('tab-home');
    if (!home) return;
    var layout = lsGet(HOME_KEY, null) || { order: ['hero', 'shortcuts', 'learned'], hidden: [] };
    var nodes = {};
    HOME_BLOCKS.forEach(function (b) {
      var el = $(b.sel);
      if (el) nodes[b.key] = el;
    });
    layout.order.forEach(function (key) {
      var el = nodes[key];
      if (!el) return;
      home.appendChild(el);
      el.style.display = layout.hidden.indexOf(key) > -1 ? 'none' : '';
    });
  }
  function initHomeEdit() {
    var home = document.getElementById('tab-home');
    var btn = document.getElementById('ds-home-edit-btn');
    var panel = document.getElementById('ds-home-edit-panel');
    if (!home || !btn || !panel) return;
    function layout() {
      return lsGet(HOME_KEY, null) || { order: ['hero', 'shortcuts', 'learned'], hidden: [] };
    }
    function render() {
      var L = layout();
      panel.innerHTML = '<div class="ds-note" style="margin-bottom:8px;">순서를 바꾸고, 안 보는 건 숨길 수 있어요. 저장은 바로 돼요.</div>';
      L.order.forEach(function (key, idx) {
        var b = null;
        HOME_BLOCKS.forEach(function (x) { if (x.key === key) b = x; });
        if (!b) return;
        var row = document.createElement('div');
        row.className = 'ds-home-row';
        var name = document.createElement('span');
        name.textContent = (L.hidden.indexOf(key) > -1 ? '(숨김) ' : '') + b.label;
        row.appendChild(name);
        function mkBtn(txt, fn, dis) {
          var x = document.createElement('button');
          x.type = 'button'; x.textContent = txt; x.disabled = !!dis;
          x.addEventListener('click', fn);
          row.appendChild(x);
          return x;
        }
        mkBtn('▲', function () {
          if (idx === 0) return;
          var t = L.order[idx - 1]; L.order[idx - 1] = key; L.order[idx] = t;
          lsSet(HOME_KEY, L); applyHomeLayout(); render();
        }, idx === 0);
        mkBtn('▼', function () {
          if (idx === L.order.length - 1) return;
          var t = L.order[idx + 1]; L.order[idx + 1] = key; L.order[idx] = t;
          lsSet(HOME_KEY, L); applyHomeLayout(); render();
        }, idx === L.order.length - 1);
        mkBtn(L.hidden.indexOf(key) > -1 ? '보이기' : '숨기기', function () {
          var i = L.hidden.indexOf(key);
          if (i > -1) L.hidden.splice(i, 1); else L.hidden.push(key);
          lsSet(HOME_KEY, L); applyHomeLayout(); render();
        });
        panel.appendChild(row);
      });
      var reset = document.createElement('button');
      reset.type = 'button';
      reset.className = 'ds-seg';
      reset.style.cssText = 'margin-top:8px;padding:8px 12px;border-radius:10px;border:1.5px solid var(--border,#e6e2d8);background:var(--bg-subcard,#f3f1ea);font-weight:700;cursor:pointer;';
      reset.textContent = '처음 상태로 되돌리기';
      reset.addEventListener('click', function () {
        lsSet(HOME_KEY, { order: ['hero', 'shortcuts', 'learned'], hidden: [] });
        applyHomeLayout(); render();
      });
      panel.appendChild(reset);
    }
    btn.addEventListener('click', function () {
      var open = panel.hidden;
      panel.hidden = !open;
      btn.textContent = open ? '꾸미기 닫기' : '홈 꾸미기';
      if (open) render();
    });
    applyHomeLayout();
  }

  /* ---------- 오늘 흐름 살아있는 숫자 (협업관제) ---------- */
  function initFlowNumbers() {
    var box = document.querySelector('.structure-flow');
    if (!box) return;
    var nodes = $all('.sf-node', box);
    if (!nodes.length) return;
    // 각 단계 아래에 숫자 자리 만들기
    nodes.forEach(function (n) {
      if (!n.querySelector('.sf-num')) {
        var s = document.createElement('span');
        s.className = 'sf-num';
        s.textContent = '…';
        n.appendChild(s);
      }
    });
    function setNum(key, text, blocked) {
      var map = { collect: 0, clean: 1, judge: 2, save: 3, screen: 4, review: 5 };
      var n = nodes[map[key]];
      if (!n) return;
      var s = n.querySelector('.sf-num');
      if (s) s.textContent = text;
      if (blocked) n.classList.add('sf-blocked');
      else n.classList.remove('sf-blocked');
    }
    async function refresh() {
      var news = null, brief = null, tl = null, journal = null;
      try { news = await (await fetch('/api/news/feed?scope=key&sort=importance', { cache: 'no-store' })).json(); } catch (_) {}
      try { brief = await (await fetch('/api/briefing/today', { cache: 'no-store' })).json(); } catch (_) {}
      try { tl = await (await fetch('/today-learned.json', { cache: 'no-store' })).json(); } catch (_) {}
      try { journal = await (await fetch('/api/investment/journal', { cache: 'no-store' })).json(); } catch (_) {}
      // 수집: 오늘 들어온 뉴스 원문 수
      if (news && news.stats && typeof news.stats.collected === 'number') setNum('collect', news.stats.collected + '건 수집', false);
      else setNum('collect', '아직 없음', true);
      // 정제: 주요 후보로 추린 수 (중복 묶음은 같이 적음)
      if (news && news.stats && typeof news.stats.important === 'number') {
        var dup = (typeof news.stats.duplicate_groups === 'number') ? ' · 중복 ' + news.stats.duplicate_groups + '묶음' : '';
        setNum('clean', news.stats.important + '건 추림' + dup, false);
      } else setNum('clean', '아직 없음', true);
      // 판정: 오늘 브리핑이 끝났으면 완료
      if (brief && brief.briefing && brief.briefing.state === 'FULL_SUCCESS') setNum('judge', '브리핑 완료', false);
      else if (brief && brief.briefing && brief.briefing.state) setNum('judge', '판정 ' + String(brief.briefing.state).slice(0, 12), true);
      else setNum('judge', '아직 없음', true);
      // 저장: 매매 일지 기록 수
      if (journal && typeof journal.total === 'number') setNum('save', journal.total + '건 기록', false);
      else setNum('save', '아직 없음', true);
      // 화면: 오늘 배운 것 목록 수
      if (tl && Array.isArray(tl.done)) setNum('screen', tl.done.length + '건 보여줌', false);
      else setNum('screen', '아직 없음', true);
      // 복기: 막힌 일이 있으면 빨간색
      var blockedN = (tl && Array.isArray(tl.blocked)) ? tl.blocked.length : 0;
      var rulesN = (tl && Array.isArray(tl.rules)) ? tl.rules.length : 0;
      if (tl) setNum('review', '규칙 ' + rulesN + '건' + (blockedN ? ' · 막힘 ' + blockedN + '건' : ''), blockedN > 0);
      else setNum('review', '아직 없음', true);
      // 아래 막힌 일 칩에도 진짜 숫자 넣기
      $all('.sf-chip', box).forEach(function (chip) {
        if (chip.textContent.indexOf('막힌 일') > -1) {
          chip.innerHTML = '<b>막힌 일</b>' + (tl ? ('지금 ' + blockedN + '건 있어요') : '아직 없음');
        }
      });
    }
    window.__flowRefreshNow = refresh;
    refresh();
    setInterval(refresh, 5 * 60 * 1000);
  }

  function init() {
    initSearch();
    initChartZoom();
    initPullRefresh();
    initHomeEdit();
    initFlowNumbers();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
})();
