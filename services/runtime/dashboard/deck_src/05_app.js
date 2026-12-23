/* 발표자료 편집 화면 — 영역 고르기, 그 영역만 바꾸는 요청서, 스타일 고르기. */
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var S = { catalog: null, decks: [], deck: null, style: null, region: null, mode: 'slide', frameReady: false };

  function qs(name) {
    var m = new RegExp('[?&]' + name + '=([^&]*)').exec(location.search);
    return m ? decodeURIComponent(m[1].replace(/\+/g, ' ')) : '';
  }

  function fetchJSON(url) {
    return fetch(url, { cache: 'no-store' }).then(function (r) {
      if (!r.ok) { throw new Error('불러오기 실패 ' + url + ' (' + r.status + ')'); }
      return r.json();
    });
  }

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /* ---------------------------------------------------------------- 테마 */
  function applyTheme(t) {
    document.documentElement.setAttribute('data-theme', t);
    var btn = $('themeBtn');
    btn.textContent = t === 'dark' ? '밝게' : '어둡게';
    btn.setAttribute('aria-pressed', t === 'dark' ? 'true' : 'false');
    try { localStorage.setItem('deck.theme', t); } catch (e) { /* 저장 못 해도 화면은 바뀐다 */ }
  }

  function initTheme() {
    var saved = '';
    try { saved = localStorage.getItem('deck.theme') || ''; } catch (e) { saved = ''; }
    var system = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    applyTheme(qs('theme') || saved || system);
    $('themeBtn').addEventListener('click', function () {
      applyTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
    });
  }

  /* ---------------------------------------------------------------- 스타일 목록 */
  function renderCatalog() {
    var list = $('styleList');
    list.innerHTML = '';
    $('styleCount').textContent = S.catalog.styles.length + '개';
    S.catalog.styles.forEach(function (st) {
      var t = st.tokens;
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'style';
      b.setAttribute('aria-pressed', 'false');
      b.dataset.style = st.id;
      b.innerHTML =
        '<span class="sw" style="background:' + esc(t.bg) + '" aria-hidden="true">' +
        '<span style="color:' + esc(t.ink) + ';font-size:15px;font-weight:800;line-height:34px;display:block;text-align:center">가</span>' +
        '<i style="background:' + esc(t.accent) + '"></i></span>' +
        '<span class="txt"><b>' + esc(st.name) + '</b><span>' + esc(st.app) + ' · ' + esc(st.mode === 'dark' ? '어두움' : '밝음') + '</span></span>';
      b.addEventListener('click', function () { pickStyle(st); });
      list.appendChild(b);
    });
    var ali = S.catalog.aliases || [];
    $('aliasSum').textContent = '별칭으로 숨긴 스타일 ' + ali.length + '개';
    var ul = $('aliasList');
    ul.innerHTML = '';
    ali.forEach(function (a) {
      var li = document.createElement('li');
      li.innerHTML = '<code>' + esc(a.id) + '</code> → <code>' + esc(a.alias_of) + '</code> · ' + esc(a.name) + ' (' + esc(a.app) + ')';
      ul.appendChild(li);
    });
    markCurrentStyle();
  }

  function markCurrentStyle() {
    var cur = S.deck ? S.deck.style : (S.style ? S.style.id : '');
    Array.prototype.forEach.call(document.querySelectorAll('.style'), function (b) {
      b.setAttribute('aria-pressed', b.dataset.style === cur ? 'true' : 'false');
    });
  }

  function pickStyle(st) {
    S.style = st;
    var doc = frameDoc();
    if (doc) {
      var r = doc.documentElement.style;
      r.setProperty('--bg', st.tokens.bg);
      r.setProperty('--bg2', st.tokens.bg2 || st.tokens.bg);
      r.setProperty('--card', st.tokens.card || st.tokens.bg2 || st.tokens.bg);
      r.setProperty('--line', st.tokens.line || 'rgba(0,0,0,.12)');
      r.setProperty('--ink', st.tokens.ink);
      r.setProperty('--muted', st.tokens.muted || st.tokens.ink);
      r.setProperty('--accent', st.tokens.accent);
      r.setProperty('--radius', st.radius || '14px');
      r.setProperty('--font', st.font || 'system-ui,sans-serif');
      r.setProperty('--page', st.tokens.bg2 || st.tokens.bg);
    }
    markCurrentStyle();
    $('saveStyle').hidden = false;
    $('saveStyle').textContent = '‘' + st.name + '’ 로 저장 요청';
  }

  /* ---------------------------------------------------------------- 덱 */
  function fillDeckSelect() {
    var sel = $('deckSel');
    sel.innerHTML = '';
    S.decks.forEach(function (d) {
      var o = document.createElement('option');
      o.value = d.id;
      o.textContent = d.title + ' (v' + d.version + ')';
      sel.appendChild(o);
    });
    sel.addEventListener('change', function () { loadDeck(sel.value); });
  }

  function loadDeck(id) {
    return fetchJSON('/deck/data/decks/' + encodeURIComponent(id) + '.json').then(function (deck) {
      S.deck = deck;
      S.region = null;
      S.style = null;
      $('deckSel').value = deck.id;
      $('deckTitle').textContent = deck.title;
      $('verBadge').textContent = 'v' + deck.version;
      var pdf = $('pdfBadge');
      pdf.textContent = deck.pdf_ready ? 'PDF 열림' : 'PDF 잠김';
      pdf.classList.toggle('on', !!deck.pdf_ready);
      $('regBox').hidden = true;
      $('regEmpty').hidden = false;
      $('reqBox').hidden = true;
      $('saveStyle').hidden = true;
      markCurrentStyle();
      loadFrame();
      loadHistory();
    }).catch(function (err) {
      $('deckTitle').textContent = '덱을 불러오지 못했습니다';
      $('frameHint').textContent = String(err.message || err);
    });
  }

  function frameDoc() {
    var f = $('frame');
    try { return f.contentDocument; } catch (e) { return null; }
  }

  function loadFrame() {
    if (!S.deck) { return; }
    var base = '/deck/out/' + encodeURIComponent(S.deck.id) + '/';
    var src = base + (S.mode === 'card' ? 'card/index.html' : 'index.html') + '?v=' + Date.now();
    S.frameReady = false;
    $('frame').src = src;
  }

  function wireFrame() {
    var doc = frameDoc();
    if (!doc || !doc.body) { return; }
    S.frameReady = true;
    var st = doc.createElement('style');
    st.textContent = '[data-region]{cursor:pointer}' +
      '[data-region]:hover{outline:2px dashed var(--accent);outline-offset:2px}' +
      '[data-region].pick{outline:3px solid var(--accent);outline-offset:2px}' +
      '.deck .slide{transition:background .18s,color .18s}';
    doc.head.appendChild(st);

    doc.addEventListener('click', function (ev) {
      var el = ev.target.closest ? ev.target.closest('[data-region]') : null;
      if (el) { selectRegion(el.dataset.region); }
    }, true);

    var down = null;
    doc.addEventListener('mousedown', function (ev) {
      down = { x: ev.clientX, y: ev.clientY, el: ev.target.closest ? ev.target.closest('[data-region]') : null };
    }, true);
    doc.addEventListener('mouseup', function (ev) {
      if (!down) { return; }
      var moved = Math.abs(ev.clientX - down.x) + Math.abs(ev.clientY - down.y);
      var el = ev.target.closest ? ev.target.closest('[data-region]') : null;
      if (moved > 10) {
        var hit = doc.elementFromPoint(ev.clientX, ev.clientY);
        var boxed = hit && hit.closest ? hit.closest('[data-region]') : null;
        el = boxed || el || down.el;
        if (el) { $('frameHint').textContent = '끌어서 고른 영역: ' + el.dataset.region; }
      }
      if (el) { selectRegion(el.dataset.region); }
      down = null;
    }, true);

    if (S.style) { pickStyle(S.style); }
  }

  function findRegion(key) {
    if (!S.deck) { return null; }
    var parts = key.split(':');
    for (var i = 0; i < S.deck.slides.length; i++) {
      var sl = S.deck.slides[i];
      if (sl.id !== parts[0]) { continue; }
      for (var j = 0; j < sl.regions.length; j++) {
        if (sl.regions[j].id === parts[1]) { return { slide: sl, region: sl.regions[j] }; }
      }
    }
    return null;
  }

  function selectRegion(key) {
    var doc = frameDoc();
    if (doc) {
      Array.prototype.forEach.call(doc.querySelectorAll('[data-region].pick'), function (e) { e.classList.remove('pick'); });
      var el = doc.querySelector('[data-region="' + key + '"]');
      if (el) { el.classList.add('pick'); }
    }
    var found = findRegion(key);
    if (!found) { return; }
    S.region = key;
    var r = found.region;
    $('regEmpty').hidden = true;
    $('regBox').hidden = false;
    $('reqBox').hidden = true;
    $('regKey').textContent = key;
    $('regRole').textContent = roleName(r.role) + (r.hidden ? ' · 숨김' : '');
    var cur = r.items ? r.items.map(function (x, n) { return (n + 1) + '. ' + x; }).join('\n') : (r.text || '');
    $('regCur').textContent = cur;
    var op = $('op');
    var opts = Array.prototype.slice.call(op.options).map(function (o) { return o.value; });
    op.value = r.items ? 'set_item' : 'set_text';
    if (opts.indexOf(op.value) < 0) { op.value = 'set_text'; }
    $('idx').max = Math.max(0, (r.items ? r.items.length : 0) - 1);
    $('val').value = r.items ? (r.items[0] || '') : (r.text || '');
    syncOpFields();
  }

  function roleName(role) {
    return { kicker: '머리말', title: '제목', subtitle: '부제', meta: '각주', bullets: '목록',
      steps: '순서 목록', note: '설명', panel: '상자', quote: '인용' }[role] || role;
  }

  function syncOpFields() {
    var op = $('op').value;
    $('valWrap').hidden = ['tone', 'size', 'hide', 'show', 'remove_item'].indexOf(op) >= 0;
    $('idxWrap').hidden = ['set_item', 'remove_item'].indexOf(op) < 0;
    $('toneWrap').hidden = op !== 'tone';
    $('sizeWrap').hidden = op !== 'size';
  }

  /* ---------------------------------------------------------------- 미리보기 */
  function readValue() {
    var op = $('op').value;
    if (op === 'tone') { return $('toneSel').value; }
    if (op === 'size') { return $('sizeSel').value; }
    if (op === 'hide' || op === 'show') { return true; }
    return $('val').value.trim();
  }

  function previewEdit() {
    if (!S.region) { return; }
    var doc = frameDoc();
    var el = doc && doc.querySelector('[data-region="' + S.region + '"]');
    if (!el) { return; }
    var op = $('op').value;
    var val = readValue();
    var idx = parseInt($('idx').value, 10) || 0;
    if (op === 'set_text') { el.textContent = val; }
    else if (op === 'set_item' && el.children[idx]) { el.children[idx].textContent = val; }
    else if (op === 'add_item') { var li = doc.createElement('li'); li.textContent = val; el.appendChild(li); }
    else if (op === 'remove_item' && el.children[idx]) { el.removeChild(el.children[idx]); }
    else if (op === 'tone') { el.dataset.tone = val; }
    else if (op === 'size') { el.dataset.size = val; }
    else if (op === 'hide') { el.hidden = true; }
    else if (op === 'show') { el.hidden = false; }
    $('frameHint').textContent = '화면에서만 바꿔 봤습니다. 저장은 요청서로 합니다.';
  }

  function buildRequest() {
    var op = $('op').value;
    var req = { deck: S.deck.id, region: S.region, op: op };
    if (op === 'tone' || op === 'size') { req.value = $('toneSel').value; if (op === 'size') { req.value = $('sizeSel').value; } }
    else if (op === 'hide' || op === 'show') { req.value = true; }
    else if (op === 'set_item' || op === 'remove_item') { req.index = parseInt($('idx').value, 10) || 0; req.value = $('val').value.trim(); }
    else { req.value = $('val').value.trim(); }
    if (op === 'remove_item') { delete req.value; }
    return req;
  }

  function showRequest(req, note) {
    $('reqJson').textContent = JSON.stringify(req, null, 1);
    $('reqBox').hidden = false;
    $('reqBox').dataset.note = note || '';
    S.lastRequest = req;
  }

  /* ---------------------------------------------------------------- 기록 */
  function loadHistory() {
    var ol = $('hist');
    fetchJSON('/deck/out/' + encodeURIComponent(S.deck.id) + '/history.json').then(function (h) {
      ol.innerHTML = '';
      var vs = (h.versions || []).slice(-6).reverse();
      if (!vs.length) { ol.innerHTML = '<li>아직 고친 기록이 없습니다.</li>'; return; }
      vs.forEach(function (v) {
        var li = document.createElement('li');
        var tgt = v.target || ('스타일 ' + (v.deck_level ? v.deck_level.style[1] : ''));
        li.innerHTML = '<b>v' + esc(v.version) + '</b> ' + esc(v.op) + ' · ' + esc(tgt) +
          ' · 바뀐 영역 ' + esc((v.changed_regions || []).join(', ') || '없음') +
          '<br><span>' + esc(v.at || '') + (v.note ? ' · ' + esc(v.note) : '') + '</span>';
        ol.appendChild(li);
      });
    }).catch(function () { ol.innerHTML = '<li>기록을 불러오지 못했습니다.</li>'; });
  }

  /* ---------------------------------------------------------------- 붙이기 */
  function boot() {
    initTheme();
    $('op').addEventListener('change', syncOpFields);

    $('mSlide').addEventListener('click', function () { setMode('slide'); });
    $('mCard').addEventListener('click', function () { setMode('card'); });

    $('previewBtn').addEventListener('click', previewEdit);
    $('reqBtn').addEventListener('click', function () {
      if (!S.region) { return; }
      showRequest(buildRequest(), '영역');
    });
    $('saveStyle').addEventListener('click', function () {
      if (!S.style) { return; }
      showRequest({ deck: S.deck.id, op: 'set_style', value: S.style.id }, '스타일');
    });
    $('copyBtn').addEventListener('click', function () {
      var text = $('reqJson').textContent;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { $('copyBtn').textContent = '복사됨'; },
          function () { $('copyBtn').textContent = '복사 실패'; });
      }
    });
    $('dlBtn').addEventListener('click', function () {
      var text = $('reqJson').textContent;
      var blob = new Blob([text], { type: 'application/json' });
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = (S.deck ? S.deck.id : 'deck') + '-request.json';
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
    });

    $('frame').addEventListener('load', wireFrame);

    Promise.all([
      fetchJSON('/deck/data/style_catalog.json'),
      fetchJSON('/deck/data/decks.json')
    ]).then(function (res) {
      S.catalog = res[0];
      S.decks = (res[1].decks || []);
      renderCatalog();
      fillDeckSelect();
      var want = qs('deck') || (S.decks[0] && S.decks[0].id);
      if (want) { loadDeck(want); }
      if (qs('mode') === 'card') { setMode('card'); }
      if (qs('style')) {
        var found = S.catalog.styles.filter(function (x) { return x.id === qs('style'); })[0];
        if (found) { setTimeout(function () { pickStyle(found); }, 600); }
      }
    }).catch(function (err) {
      $('frameHint').textContent = '자료를 불러오지 못했습니다: ' + String(err.message || err);
    });
  }

  function setMode(mode) {
    S.mode = mode;
    $('mSlide').classList.toggle('on', mode === 'slide');
    $('mCard').classList.toggle('on', mode === 'card');
    $('mSlide').setAttribute('aria-pressed', mode === 'slide' ? 'true' : 'false');
    $('mCard').setAttribute('aria-pressed', mode === 'card' ? 'true' : 'false');
    S.region = null;
    $('regBox').hidden = true;
    $('regEmpty').hidden = false;
    loadFrame();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
