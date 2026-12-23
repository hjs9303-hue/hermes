(function(){
  if (window.__dataFreshness) return; window.__dataFreshness = true;
  var el = document.getElementById('data-freshness'); if (!el) return;
  var KEY = 'dataFreshnessLastGoodV1', STALE_MS = 180000, lastGood = null, timer = null;
  try { lastGood = JSON.parse(localStorage.getItem(KEY) || 'null'); } catch(e) {}
  function pad(n){ return (n < 10 ? '0' : '') + n; }
  function hhmmss(ms){ var d = new Date(ms); return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds()); }
  function ageText(ms){
    var s = Math.max(0, Math.round((Date.now() - ms) / 1000));
    if (s < 10) return '방금';
    if (s < 60) return s + '초 전';
    if (s < 3600) return Math.floor(s / 60) + '분 전';
    if (s < 86400) return Math.floor(s / 3600) + '시간 전';
    return Math.floor(s / 86400) + '일 전';
  }
  function countsText(c){
    if (!c) return '';
    var st=c['완료3단']; var done=st?('완료 작업 '+st['작업완료']+'·적용 '+st['적용완료']+'·최종 '+st['최종완료']+'·미분류 '+st['미분류']+'건'):('완료 '+c['완료']+'건'); return '진행중 ' + c['진행중'] + '건 · 대기 ' + c['대기'] + '건 · ' + done;
  }
  /* 261216-201 (keyring_5) + 2026-12-22 muse_4: 정상(fresh)이면 팝업·배너를 아예 띄우지 않는다
     (홈을 열 때마다 뜨던 팝업이 계속 표시로 잡힘). 낡음·오류일 때만 조건부로 남긴다. */
  var _krPop = null, _krPopT = null, _krLastState = '';
  function krPopClose(){
    clearTimeout(_krPopT);
    if (_krPop) _krPop.classList.remove('show');
  }
  function krPopup(text, state){
    if (!_krPop){
      var w = document.createElement('div');
      w.id = 'kr-status-pop';
      w.setAttribute('role', 'status');
      w.setAttribute('aria-live', 'polite');
      w.innerHTML = '<div class="kr-pop-in"><div class="kr-pop-txt"></div>'
        + '<button type="button" class="kr-pop-x" aria-label="닫기">닫기</button></div>';
      document.body.appendChild(w);
      w.addEventListener('click', function(e){
        if (e.target === w || (e.target.classList && e.target.classList.contains('kr-pop-x'))) krPopClose();
      });
      _krPop = w;
    }
    _krPop.setAttribute('data-state', state);
    var t = _krPop.querySelector('.kr-pop-txt');
    if (t) t.textContent = text;
    _krPop.classList.add('show');
    clearTimeout(_krPopT);
    _krPopT = setTimeout(krPopClose, 4500);
  }
  function show(state, text){
    if (state === 'fresh'){
      el.style.display = 'none';
      krPopClose();
    } else {
      el.style.display = '';
      el.setAttribute('data-state', state);
      el.textContent = text;
    }
    _krLastState = state;
  }
  function showLastGood(prefix){
    if (lastGood && lastGood.at && lastGood.counts) {
      show('failed', prefix + ' 마지막 정상 자료는 ' + hhmmss(lastGood.at) + ' (' + ageText(lastGood.at) + ') 기준이에요. ' + countsText(lastGood.counts) + ' (옛 숫자예요).');
    } else {
      show('failed', prefix + ' 보여줄 마지막 정상 자료가 없어 숫자를 0건으로 표시하지 않아요.');
    }
  }
  if (lastGood && lastGood.at && lastGood.counts) {
    show('stale', '작업 자료를 다시 읽는 중이에요. 마지막 정상 자료는 ' + hhmmss(lastGood.at) + ' (' + ageText(lastGood.at) + ') 기준이에요. ' + countsText(lastGood.counts) + ' (확인 전 옛 숫자예요).');
  }
  function load(){
    var ctrl = ('AbortController' in window) ? new AbortController() : null;
    var kill = ctrl ? setTimeout(function(){ ctrl.abort(); }, 8000) : null;
    fetch('/api/backlog?compact=1', {cache:'no-store', signal: ctrl ? ctrl.signal : undefined})
      .then(function(r){ if (!r.ok) throw new Error('bad'); return r.json(); })
      .then(function(d){
        if (kill) clearTimeout(kill);
        var c = d && d.counts;
        var atRaw = d && (d.read_at || (d.measure && d.measure.read_at) || d.measured_at || d.ts);
        var at = atRaw ? Date.parse(atRaw) : NaN;
        if (!d || d.ok === false || !c || c['진행중'] == null || c['대기'] == null || (c['완료'] == null && d.done_total == null) || !isFinite(at)) {
          showLastGood('작업 자료를 제대로 읽지 못했어요.'); return;
        }
        var counts = {'진행중': c['진행중'], '대기': c['대기'], '완료': (c['완료'] != null ? c['완료'] : d.done_total), '완료3단': (d.summary && d.summary.completed && d.summary.completed.stages) || null};
        lastGood = {at: at, counts: counts};
        try { localStorage.setItem(KEY, JSON.stringify(lastGood)); } catch(e) {}
        var age = Date.now() - at;
        var serverStale = !!(d.measure && d.measure.stale) || d.loading === true || (d.refreshing === true && age > 60000);
        if (age > STALE_MS || serverStale) {
          show('stale', '낡은 자료예요. 마지막으로 제대로 읽은 시각은 ' + hhmmss(at) + ' (' + ageText(at) + ')예요. ' + countsText(counts) + ' (옛 숫자예요).');
        } else {
          show('fresh', '최신 자료예요. 마지막으로 제대로 읽은 시각은 ' + hhmmss(at) + ' (' + ageText(at) + ')예요. ' + countsText(counts) + '.');
        }
      })
      .catch(function(){ if (kill) clearTimeout(kill); showLastGood('작업 자료 읽기에 실패했어요.'); });
  }
  load();
  timer = setInterval(function(){ if (!document.hidden) load(); }, 20000);
  document.addEventListener('visibilitychange', function(){ if (!document.hidden) load(); });
})();

/* 261219-484 (pickle_2): 상단 고정 6숫자 SSE 바(폴백 폴링) + 제안함 큰 안건 TOP 5 원탭 승인 */
(function(){
  var bar = document.getElementById('ops6bar');
  if (bar) {
    var el = function(id){ return document.getElementById(id); };
    function fmt(v){ return (v === null || v === undefined || v === '' || isNaN(Number(v))) ? '–' : String(Math.round(Number(v)*10)/10); }
    function paint(d){
      if (!d || typeof d !== 'object') return;
      var p = (d.data && d.data.wait !== undefined) ? d.data : d;
      var set = function(id, txt){ var n = el(id); if (n && n.textContent !== txt) n.textContent = txt; };
      set('o6-done-today', fmt(p.done_today));
      set('o6-wait', fmt(p.wait));
      set('o6-doing', fmt(p.doing));
      set('o6-load', fmt(p.load1));
      set('o6-ram', (p.ram_pct == null) ? '–' : fmt(p.ram_pct) + '%');
      set('o6-done1h', fmt(p.done_last_hour));
      set('o6-failed', fmt(p.failed));
      var critN = (p.critical_count !== undefined && p.critical_count !== null) ? Number(p.critical_count) : Number(p.failed || 0);
      if (isNaN(critN)) critN = 0;
      set('o6-crit', String(critN));
      var critCell = el('o6-crit-cell');
      if (critCell) { critCell.classList.toggle('is-bad', critN > 0); critCell.classList.toggle('is-ok', critN === 0); }
      var critBadge = el('o6-crit-badge');
      if (critBadge) {
        critBadge.classList.toggle('is-bad', critN > 0);
        critBadge.classList.toggle('is-ok', critN === 0);
        var critTxt = critN > 0
          ? ('🚨 치명경보 ' + critN + '건' + (p.critical_summary ? ' · ' + p.critical_summary : ''))
          : '🟢 정상 · 치명경보 0건';
        if (critBadge.textContent !== critTxt) critBadge.textContent = critTxt;
      }
      var ew = el('o6-eta-wrap');
      if (ew) {
        if (p.eta_line) { ew.style.display = ''; set('o6-eta', p.eta_line); }
        else { ew.style.display = 'none'; }
      }
      var f = el('o6-failed'); if (f) f.classList.toggle('warn', Number(p.failed || 0) > 0);
      bar.setAttribute('data-ts', p.ts || '');
    }
    var es = null, pollTimer = null, lastAt = 0, mode = '';
    function setConn(txt, cls){ var c = el('o6-conn'); if (!c) return; c.textContent = txt; c.className = 'o6-conn' + (cls ? ' ' + cls : ''); }
    function pollOnce(){
      fetch('/api/ops6', {cache:'no-store'}).then(function(r){ return r.json(); }).then(function(d){
        paint(d); lastAt = Date.now();
        if (mode !== 'sse') setConn('', 'live');
      }).catch(function(){ setConn('연결 끊김', ''); });
    }
    function startPoll(){ if (pollTimer) return; pollOnce(); pollTimer = setInterval(pollOnce, 10000); }
    function stopPoll(){ if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }
    function startSSE(){
      if (!window.EventSource) { mode = 'poll'; startPoll(); return; }
      try { es = new EventSource('/api/ops6/stream'); } catch (e) { mode = 'poll'; startPoll(); return; }
      es.addEventListener('ops6', function(ev){
        try { paint(JSON.parse(ev.data)); lastAt = Date.now();
          if (mode !== 'sse') { mode = 'sse'; stopPoll(); setConn('', 'live'); }
        } catch (e) {}
      });
      es.onerror = function(){ mode = 'poll'; if (Date.now() - lastAt > 12000) setConn('재연결 중…', 'poll'); if (!pollTimer) startPoll(); };
    }
    startSSE();
    setInterval(function(){ if (Date.now() - lastAt > 12000 && !pollTimer) { mode = 'poll'; startPoll(); } }, 5000);
    document.addEventListener('visibilitychange', function(){ if (!document.hidden && Date.now() - lastAt > 12000) pollOnce(); });
  }

  var t5list = document.getElementById('t5-list');
  var t5msg = document.getElementById('t5-msg');
  if (!t5list) return;
  function setMsg(t){ if (t5msg) t5msg.textContent = t || ''; }
  function cleanTitle(t){
    return String(t || '')
      .replace(/\[[^\]]*\]/g, ' ')
      .replace(/\bprio\s*0\s*[~\-]\s*1\b/gi, '긴급 작업')
      .replace(/\bprio\s*2\s*이상\b/gi, '일반 작업')
      .replace(/\bprio\b/gi, '우선순위')
      .replace(/\b[\w\uAC00-\uD7A3-]+\.(?:html|js|json|md|sh|py|db|css)\b/gi, ' ')
      .replace(/(?:~\/|\.hermes\/|scripts\/|services\/runtime\/)[\w./-]*/g, ' ')
      .replace(/\buid\b/gi, ' ').replace(/제안\s*메타/g, ' ').replace(/proposal[_-]?meta/gi, ' ')
      .replace(/localhost|127\.0\.0\.1/g, ' ').replace(/\b(?:TODO|FIXME)\b/g, ' ')
      .replace(/\b\d{6}-[A-Z0-9][A-Z0-9\-]*\b/g, ' ')
      .replace(/\S+\/\S+/g, ' ')
      .replace(/\s+/g, ' ').trim();
  }
  function renderTop5(items){
    t5list.innerHTML = '';
    if (!items || !items.length) {
      var e = document.createElement('div'); e.className = 't5-msg'; e.textContent = '지금은 제안함에 큰 안건이 없어요.';
      t5list.appendChild(e); return;
    }
    items.forEach(function(it){
      var row = document.createElement('div'); row.className = 't5-row';
      var main = document.createElement('div'); main.className = 't5-main';
      var ttl = document.createElement('div'); ttl.className = 't5-ttl';
      ttl.textContent = cleanTitle(it.title || '');
      var meta = document.createElement('div'); meta.className = 't5-meta';
      meta.textContent = (it.size_label && it.size_label !== '미지정')
        ? '규모 ' + it.size_label + ' · 승인하면 대기 작업으로 넘어가요'
        : '승인하면 대기 작업으로 넘어가요';
      main.appendChild(ttl); main.appendChild(meta);
      var btn = document.createElement('button');
      btn.type = 'button'; btn.className = 't5-ok'; btn.textContent = '승인 → 대기';
      btn.addEventListener('click', function(){ approve(it, btn); });
      row.appendChild(main); row.appendChild(btn);
      t5list.appendChild(row);
    });
  }
  function approve(it, btn){
    if (!it || !it.file || btn.disabled) return;
    btn.disabled = true; var before = btn.textContent; btn.textContent = '승인 중…'; setMsg('');
    fetch('/api/debates/decide', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({file: it.file, decision: 'approve'})})
      .then(function(r){ return r.json().then(function(j){ return {status: r.status, body: j}; }); })
      .then(function(res){
        var j = res.body || {};
        if (res.status === 200 && j.ok) {
          setMsg('승인 완료 · 대기 작업으로 넘어갔어요.');
          loadTop5();
        } else if (res.status === 401) {
          setMsg('앱 잠금을 먼저 풀어 주세요(인증이 필요해요).'); btn.disabled = false; btn.textContent = before;
        } else {
          setMsg('승인하지 못했어요: ' + (j.error || res.status)); btn.disabled = false; btn.textContent = before;
        }
      })
      .catch(function(e){ setMsg('승인 요청 실패: ' + e); btn.disabled = false; btn.textContent = before; });
  }
  function loadTop5(){
    fetch('/api/proposals/top5', {cache:'no-store'})
      .then(function(r){ return r.json(); })
      .then(function(d){ var p = (d && d.data && d.data.top5) ? d.data : d; renderTop5((p && p.top5) || []); })
      .catch(function(){ t5list.innerHTML = '<div class="t5-msg">제안함을 읽지 못했어요.</div>'; });
  }
  var rb = document.getElementById('t5-refresh');
  if (rb) rb.addEventListener('click', loadTop5);
  loadTop5();
})();

/* 261219-908: 지식그물망 미니 뷰어 — file_graph.json 파일 클릭 시 영향범위(진행·대기 티켓) */
(function(){
  if (window.__kgMini) return; window.__kgMini = true;
  var list = document.getElementById('kg-list'); if (!list) return;
  var detail = document.getElementById('kg-detail');
  var count = document.getElementById('kg-count');
  var q = document.getElementById('kg-q');
  var files = [];
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function render(){
    var needle = (q && q.value || '').trim().toLowerCase();
    var rows = files.filter(function(f){ return !needle || String(f.file).toLowerCase().indexOf(needle) > -1; }).slice(0, 24);
    list.innerHTML = rows.map(function(f, i){
      return '<button type="button" data-kg="' + i + '" style="padding:5px 9px;border-radius:9999px;border:1px solid var(--border,#cbd5e1);background:transparent;color:inherit;cursor:pointer;font-size:0.82rem;">'
        + esc(f.file) + ' · 진행 ' + (f.doing_count || 0) + ' · 대기 ' + (f.waiting_count || 0) + (f.locked ? ' · 잠김' : '') + '</button>';
    }).join('') || '<span>맞는 파일이 없어요.</span>';
    Array.prototype.forEach.call(list.querySelectorAll('[data-kg]'), function(btn){
      btn.addEventListener('click', function(){
        var f = rows[Number(btn.getAttribute('data-kg'))]; if (!f || !detail) return;
        function lines(items, label){
          if (!items || !items.length) return '';
          return '<div><b>' + label + '</b><ul style="margin:4px 0;padding-left:18px;">' + items.slice(0, 8).map(function(it){
            return '<li>' + esc(it.id || '') + ' ' + esc(it.title || '') + '</li>';
          }).join('') + '</ul></div>';
        }
        detail.innerHTML = '<b>' + esc(f.file) + '</b> 영향범위 — 진행 ' + (f.doing_count || 0) + '건 · 대기 ' + (f.waiting_count || 0) + '건'
          + lines(f.doing, '진행 중') + lines(f.waiting, '대기 중');
      });
    });
  }
  if (q) q.addEventListener('input', render);
  fetch('./file_graph.json', {cache:'no-store'})
    .then(function(r){ if (!r.ok) throw new Error('bad'); return r.json(); })
    .then(function(j){
      files = (j && j.files) || [];
      files.sort(function(a, b){ return ((b.doing_count || 0) + (b.waiting_count || 0)) - ((a.doing_count || 0) + (a.waiting_count || 0)); });
      if (count) count.textContent = '파일 ' + files.length + '개 · 눌러서 영향범위 보기';
      render();
    })
    .catch(function(){ if (count) count.textContent = '자료를 읽지 못했어요.'; });
})();

/* 261220-912 (keyring_4): 오늘 체감 변화 Top 3 + 원클릭 운영 5종 */
(function(){
  var box = document.getElementById('ops-quick');
  if (!box || box.getAttribute('data-wired') === '1') return;
  box.setAttribute('data-wired', '1');
  var list = document.getElementById('oq-top3-list');
  var sub = document.getElementById('oq-sub');
  var out = document.getElementById('oq-result');
  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }

  function loadTop3(){
    fetch('/api/ops/impact-top3', {cache: 'no-store'})
      .then(function(r){ return r.json(); })
      .then(function(d){
        var items = (d && d.items) || [];
        if (!items.length) {
          list.innerHTML = '<li class="oq-empty">최근 24시간 완료된 사용자 앱 변화가 아직 없어요.</li>';
        } else {
          list.innerHTML = items.slice(0, 3).map(function(it){
            var t = String(it.title || '')
              .replace(/\[[^\]]*\]/g, ' ')
              .replace(/\([^)]*(제안|티켓)[^)]*$/g, ' ')
              .replace(/\b[\w\uAC00-\uD7A3-]+\.(?:html|js|json|md|sh|py|db|css)\b/gi, ' ')
              .replace(/(?:~\/|\.hermes\/|scripts\/|services\/runtime\/)[\w./-]*/g, ' ')
              .replace(/\buid\b/gi, ' ').replace(/제안\s*메타/g, ' ').replace(/proposal[_-]?meta/gi, ' ')
              .replace(/localhost|127\.0\.0\.1/g, ' ').replace(/\b(?:TODO|FIXME)\b/g, ' ')
              .replace(/\b\d{6}-[A-Z0-9][A-Z0-9\-]*\b/g, ' ')
              .replace(/\S+\/\S+/g, ' ')
              .replace(/\s+/g, ' ').trim();
            return '<li>' + esc((it.app ? it.app + ' · ' : '') + t + (it.at ? ' (' + it.at + ')' : '')) + '</li>';
          }).join('');
        }
        if (sub) sub.textContent = '최근 24시간 · ' + (d && d.ts ? String(d.ts).slice(11, 16) : '') + ' 기준';
      })
      .catch(function(){
        list.innerHTML = '<li class="oq-empty">목록을 불러오지 못했어요.</li>';
        if (sub) sub.textContent = '최근 24시간';
      });
  }

  function setBusy(btn, on){
    var all = document.querySelectorAll('.oq-btn');
    for (var i = 0; i < all.length; i++) {
      if (on) { all[i].disabled = true; } else { all[i].disabled = false; all[i].classList.remove('oq-busy'); }
    }
    if (on && btn) btn.classList.add('oq-busy');
  }

  function runSub(btn){
    var subName = btn.getAttribute('data-oq-sub') || '';
    var outEl = (btn.closest && btn.closest('#tab-ops')) ? (document.getElementById('oq-result-ops') || out) : out;
    if (!subName) return;
    setBusy(btn, true);
    outEl.innerHTML = '<span class="oq-r-h">' + esc(btn.textContent) + '</span> 실행 중…';
    fetch('/api/ops/run-standard', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({sub: subName})
    })
      .then(function(r){ return r.json(); })
      .then(function(d){
        setBusy(null, false);
        if (!d || d.ok === undefined) { outEl.innerHTML = '<span class="oq-r-bad">결과를 받지 못했어요.</span>'; return; }
        var lines = (d.lines || []).slice(0, 3);
        var head = '<span class="oq-r-h' + (d.ok ? '' : ' oq-r-bad') + '">' + esc(d.label_ko || d.label || subName) + (d.ok ? ' 완료' : ' 확인 필요') + '</span>';
        if (d.elapsed_s) head += ' <span class="oq-sub">(' + esc(d.elapsed_s) + '초)</span>';
        if (d.error) head += ' <span class="oq-r-bad">' + esc(d.error) + '</span>';
        outEl.innerHTML = head + (lines.length ? '<br>' + lines.map(esc).join('<br>') : '');
      })
      .catch(function(){
        setBusy(null, false);
        outEl.innerHTML = '<span class="oq-r-bad">실행 요청이 서버에 닿지 못했어요.</span>';
      });
  }

  document.addEventListener('click', function(ev){
    var t = ev.target;
    while (t && t !== document.body && !(t.classList && t.classList.contains('oq-btn'))) t = t.parentNode;
    if (t && t.classList && t.classList.contains('oq-btn')) runSub(t);
  });

  loadTop3();
  window.addEventListener('load', loadTop3);
  setInterval(loadTop3, 60000);
})();

/* 2026-12-21 muse_4: 하단 작업 탭 이동 피드백 + 투자 탭 기본 접힘
   투자 탭이 390px에서 13,000px를 넘어(카드 15개 안팎이 전부 펼쳐짐) 요약만 먼저
   보여 주고 나머지는 '투자 상세 펼치기' 뒤에 둔다. 내용은 지우지 않는다.
   늦게 그려지는 카드(거시경제·국내 낙폭·VR 리포트 등)도 접힌 상태를 유지한다. */
(function(){
  if (window.__hubFoldBound) return; window.__hubFoldBound = 1;

  /* 작업 탭: 링크 이동이 시작되면 바로 눌린 표시를 준다(느린 연결에서 무반응으로 보이지 않게) */
  document.addEventListener('click', function(ev){
    var a = ev.target && ev.target.closest ? ev.target.closest('#bottom-hub a.hub-tab[data-hub="work"]') : null;
    if (!a) return;
    document.querySelectorAll('#bottom-hub .hub-tab').forEach(function(t){
      var on = t === a;
      t.classList.toggle('active', on);
      if (on) t.setAttribute('aria-current','page'); else t.removeAttribute('aria-current');
    });
    a.classList.add('hub-loading');
  }, false);

  var panel = document.getElementById('tab-charts');
  if (!panel) return;
  var expanded = false, bar = null, btn = null, summary = null, applying = false;
  var KEEP = '.diagram-hero,.tr-banner,.iv-flow,.pills-container,#home-investment-action-card,#inv-fold-bar';
  var TITLES = {'invest-macro-card-root':'거시경제 지표','invest-kr-drawdown-root':'국내 낙폭',
                'invest-vr-cycle-report-root':'VR 사이클 리포트'};
  function titleOf(el){
    if (TITLES[el.id]) return TITLES[el.id];
    var t = el.querySelector ? el.querySelector('.card-title') : null;
    var txt = t ? String(t.textContent||'').replace(/\s+/g,' ').trim() : '';
    return txt || '';
  }
  function ensureBar(){
    if (bar && panel.contains(bar)) return;
    bar = document.createElement('div'); bar.id = 'inv-fold-bar';
    btn = document.createElement('button'); btn.type = 'button'; btn.id = 'inv-fold-btn';
    btn.setAttribute('aria-expanded','false');
    summary = document.createElement('div'); summary.id = 'inv-fold-summary';
    bar.appendChild(btn); bar.appendChild(summary);
    btn.addEventListener('click', function(){ setExpanded(!expanded); });
    var anchor = document.getElementById('home-investment-action-card');
    if (anchor && anchor.parentNode === panel) panel.insertBefore(bar, anchor.nextSibling);
    else panel.appendChild(bar);
  }
  function apply(){
    if (applying) return; applying = true;
    try {
      ensureBar();
      var titles = [], hidden = 0;
      Array.prototype.forEach.call(panel.children, function(el){
        if (el.tagName === 'SCRIPT') return;
        if (el.matches && el.matches(KEEP)) { el.classList.remove('inv-fold-hidden'); return; }
        el.classList.toggle('inv-fold-hidden', !expanded);
        if (!expanded) {
          hidden++;
          var t = titleOf(el);
          if (t && titles.indexOf(t) < 0) titles.push(t);
        }
      });
      btn.textContent = expanded ? '투자 상세 접기'
                                 : '투자 상세 펼치기 · 카드 ' + hidden + '개';
      btn.setAttribute('aria-expanded', String(expanded));
      summary.textContent = expanded ? '' : titles.join(' · ');
      summary.style.display = expanded ? 'none' : '';
    } finally { applying = false; }
  }
  function setExpanded(on){
    expanded = !!on; apply();
    if (expanded) setTimeout(function(){
      try { window.dispatchEvent(new Event('resize')); } catch(e) {}
    }, 60);
  }
  window.__invFold = { expand:function(){ setExpanded(true); },
                       collapse:function(){ setExpanded(false); },
                       isExpanded:function(){ return expanded; } };

  /* 투자 안쪽 바로가기(차트·타점/무한매수/VR)를 누르면 접힌 상세를 먼저 펼친다 */
  document.addEventListener('click', function(ev){
    var el = ev.target && ev.target.closest
      ? ev.target.closest('#tab-charts [data-act="openInvestment"]') : null;
    if (el && !expanded) setExpanded(true);
  }, true);

  var timer = null;
  new MutationObserver(function(){
    if (timer) return;
    timer = setTimeout(function(){ timer = null; apply(); }, 200);
  }).observe(panel, { childList: true });

  apply();
  if (document.readyState === 'loading')
    document.addEventListener('DOMContentLoaded', apply);
  setTimeout(apply, 900); setTimeout(apply, 2600);
})();

/* 261222-UX-BRIEF10S: 홈 상단 10초 아침 성적표 (MORNING_CARD_V1=1 / 0 즉시 복귀) */
(function(){
  if (window.__morning10sBound) return; window.__morning10sBound = true;
  var card = document.getElementById('morning-10s-card');
  if (!card) return;
  var badgeEl = document.getElementById('mc10-badge');
  var detailEl = document.getElementById('mc10-detail');
  var chgEl = document.getElementById('mc10-changes');
  var appEl = document.getElementById('mc10-approvals');
  var msgEl = document.getElementById('mc10-msg');
  var qEl = document.getElementById('mc10-qcounts');
  var refBtn = document.getElementById('mc10-refresh');
  var opsQuick = document.getElementById('ops-quick');

  function esc(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function fmtVal(v, suffix){
    if (v === null || v === undefined || v === '' || (typeof v === 'string' && v.indexOf('집계') >= 0)) return '집계 대기';
    var n = Number(v);
    if (!isFinite(n)) return '집계 대기';
    return String(n) + (suffix || '');
  }
  function getOverride(){
    try {
      var sp = new URLSearchParams(window.location.search || '');
      if (sp.get('morning_card_v1') === '0' || sp.get('v1') === '0') return '0';
      if (sp.get('morning_card_v1') === '1' || sp.get('v1') === '1') return '1';
    } catch (e) {}
    return '';
  }

  function renderFallback(){
    card.hidden = true;
    card.style.display = 'none';
    if (opsQuick) opsQuick.style.display = '';
  }

  function approveItem(it, btn){
    if (!it || !it.file || btn.disabled) return;
    btn.disabled = true;
    var before = btn.textContent;
    btn.textContent = '처리 중…';
    if (msgEl) msgEl.textContent = '';
    fetch('/api/debates/decide', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({file: it.file, decision: 'approve'})
    })
      .then(function(r){ return r.json().then(function(j){ return {status: r.status, body: j}; }); })
      .then(function(res){
        var j = res.body || {};
        if (res.status === 200 && j.ok) {
          if (msgEl) msgEl.textContent = '결재 완료 · 대기 작업으로 넘겼어요.';
          loadCard();
        } else if (res.status === 401) {
          if (msgEl) msgEl.textContent = '앱 잠금을 먼저 풀어 주세요.';
          btn.disabled = false; btn.textContent = before;
        } else {
          if (msgEl) msgEl.textContent = '처리하지 못했어요: ' + (j.error || res.status);
          btn.disabled = false; btn.textContent = before;
        }
      })
      .catch(function(){
        if (msgEl) msgEl.textContent = '결재 요청이 서버에 닿지 못했어요.';
        btn.disabled = false; btn.textContent = before;
      });
  }

  function paint(d){
    if (!d || d.enabled === false) { renderFallback(); return; }
    card.hidden = false;
    card.style.display = '';
    if (opsQuick) opsQuick.style.display = 'none';

    var st = d.status || {};
    if (badgeEl) {
      badgeEl.textContent = st.badge || '집계 대기';
      badgeEl.setAttribute('data-level', st.level || 'warn');
    }
    if (detailEl) detailEl.textContent = st.detail || '집계 대기';

    var chg = Array.isArray(d.changes) ? d.changes.slice(0, 3) : [];
    if (chgEl) {
      if (chg.length) {
        chgEl.innerHTML = chg.map(function(it){
          var lbl = (it.app ? '[' + esc(it.app) + '] ' : '') + esc(it.title || '집계 대기');
          return '<li>' + lbl + '</li>';
        }).join('');
      } else {
        chgEl.innerHTML = '<li class="mc10-empty-li">' + esc(d.changes_note || '집계 대기') + '</li>';
      }
    }

    var apps = Array.isArray(d.approvals) ? d.approvals.slice(0, 3) : [];
    if (appEl) {
      appEl.innerHTML = '';
      if (!apps.length) {
        var emp = document.createElement('div');
        emp.className = 'mc10-empty';
        emp.textContent = d.approvals_empty || '오늘 누를 것 없음';
        appEl.appendChild(emp);
      } else {
        apps.forEach(function(it){
          var row = document.createElement('div');
          row.className = 'mc10-app-row';
          var txt = document.createElement('div');
          txt.className = 'mc10-app-txt';
          txt.innerHTML = esc(it.title || '') + '<span class="mc10-app-sc">우선점수 ' + esc(fmtVal(it.score, '점')) + '</span>';
          var btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'mc10-btn';
          btn.textContent = '결재';
          btn.addEventListener('click', function(){ approveItem(it, btn); });
          row.appendChild(txt);
          row.appendChild(btn);
          appEl.appendChild(row);
        });
      }
    }

    var qc = d.queue_counts || {};
    if (qEl) {
      qEl.textContent = '대기 ' + fmtVal(qc['대기'], '건')
        + ' · 진행중 ' + fmtVal(qc['진행중'], '건')
        + ' · 보류 ' + fmtVal(qc['보류'], '건')
        + ' · 제안함 ' + fmtVal(qc['제안함'], '건')
        + ' · 비용 ' + (d.cost_text || '집계 대기');
    }
  }

  function loadCard(){
    var ov = getOverride();
    if (ov === '0') { renderFallback(); return; }
    var url = '/api/morning-card' + (ov ? '?v1=' + ov : '');
    fetch(url, {cache: 'no-store'})
      .then(function(r){ return r.json(); })
      .then(paint)
      .catch(function(){
        if (badgeEl) { badgeEl.textContent = '잠깐 지연'; badgeEl.setAttribute('data-level', 'warn'); }
        if (detailEl) detailEl.textContent = '집계 대기';
        if (chgEl) chgEl.innerHTML = '<li class="mc10-empty-li">집계 대기</li>';
        if (appEl) appEl.innerHTML = '<div class="mc10-empty">집계 대기</div>';
      });
  }

  if (refBtn) refBtn.addEventListener('click', loadCard);
  loadCard();
})();


/* 261223-CORE-034 하이브마인드 실시간 카드 (읽기 전용 · 되돌리기: 이 블록 삭제 후 build.py --write) */
(function(){
  function esc(s){ return String(s==null?"":s).replace(/[&<>"]/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]; }); }
  function build(){
    if (document.getElementById('hive-live-card')) return true;
    var host = document.getElementById('tab-home');
    var anchor = document.getElementById('today-learned-card');
    if (!host) return false;
    var box = document.createElement('div');
    box.className = 'card'; box.id = 'hive-live-card';
    box.innerHTML = '<div class="card-header"><span class="card-title">하이브마인드 실시간</span><div class="bots-actions" style="display:flex;gap:8px;align-items:center"><span class="badge" id="hive-live-badge">확인 중</span><button class="btn-action" id="hive-live-ref" style="padding:4px 10px;font-size:0.75rem">새로고침</button></div></div>'
      + '<div style="font-size:0.8rem;color:var(--text-sub);margin-bottom:8px">인증 SSOT · C1~C5 계약 · 교대 타임라인을 한 장으로 (10초마다 자동 갱신)</div>'
      + '<div id="hive-live-body" style="font-size:0.82rem;line-height:1.7">불러오는 중…</div>';
    if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(box, anchor.nextSibling);
    else host.appendChild(box);
    return true;
  }
  function paint(d){
    var el = document.getElementById('hive-live-body'); if (!el) return;
    var a = d.auth_ssot || {}, c = d.contracts || {}, st = d.sleep_timeline_recent || [];
    var chips = Object.keys(c).sort().map(function(k){
      var v = String(c[k] == null ? '-' : c[k]); var ok = v.indexOf('OK') === 0;
      return '<span style="display:inline-block;margin:2px 6px 2px 0;padding:1px 8px;border-radius:999px;font-size:0.75rem;border:1px solid ' + (ok ? 'rgba(16,185,129,.45)' : 'rgba(248,113,113,.5)') + ';color:' + (ok ? '#059669' : '#b91c1c') + '">' + esc(k) + ' ' + esc(v) + '</span>';
    }).join('');
    var auth = (a.naver_cookie_ok ? '네이버 쿠키 OK' : '네이버 쿠키 만료') + ' · ' + esc(a.naver_status || '-') + ' · OAuth 실패 ' + esc(a.oauth_active_fail) + ' · 보관 ' + esc(a.oauth_stale_archived);
    var sl = st.length ? st.slice(-5).reverse().map(function(x){ return '<div>' + esc(x.ts_kst || x.ts) + ' · ' + esc(x.type) + ' · ' + esc(x.agent) + '</div>'; }).join('') : '<div style="color:var(--text-sub)">최근 교대 기록 없음</div>';
    el.innerHTML = '<div><b>인증</b> ' + auth + '</div><div style="margin:4px 0"><b>계약</b> ' + chips + '</div><div><b>교대 타임라인</b>' + sl + '</div>';
    var b = document.getElementById('hive-live-badge'); if (b) b.textContent = (d.ts_kst || '');
  }
  function load(){
    fetch('/static/data/hive_live_view.json', {cache:'no-store'}).then(function(r){ return r.json(); }).then(paint).catch(function(){
      var el = document.getElementById('hive-live-body'); if (el) el.textContent = '실시간 뷰를 아직 받지 못했어요.';
    });
  }
  function start(){
    if (build()) {
      load();
      var rf = document.getElementById('hive-live-ref'); if (rf) rf.addEventListener('click', load);
      setInterval(function(){ if (!document.hidden) load(); }, 10000);
    } else setTimeout(start, 1500);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
