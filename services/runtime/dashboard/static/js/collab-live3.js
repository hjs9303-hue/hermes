/* 실시간 정보 3종 (티켓 261217-9931 · pickle_2)
 * 1) 일꾼 작업·점유·부하 — /api/live3/stream 의 live 이벤트(1초)
 * 2) 무료 모델 프록시(:18081) 신호등 — 초록/노랑/빨강·응답속도·오류율·자동 우회
 * 3) 0원 생활 레이더 상단 1줄
 * 화면 조각은 이 파일이 스스로 만든다(HTML 은 script 한 줄만 붙는다).
 * 값이 없으면 '미연동/확인 필요'로 적고 숫자를 지어내지 않는다.
 */
(function () {
  if (window.__live3) return;
  window.__live3 = true;

  var CSS = [
    '#live3,#live3 *{box-sizing:border-box}',
    '#live3{font-family:inherit;margin:0 0 10px;display:block}',
    '#live3 .l3-banner{display:flex;gap:8px;align-items:center;cursor:pointer;',
    '  border:1px solid #ddd6c6;border-radius:12px;padding:7px 11px;background:#fffdf6;',
    '  font-size:12.5px;line-height:1.35;color:#4a4438;overflow:hidden}',
    '#live3 .l3-banner .l3-dot{flex:0 0 auto;width:8px;height:8px;border-radius:50%;background:#c9a227}',
    '#live3 .l3-banner[data-state="ok"] .l3-dot{background:#2f8f5b}',
    '#live3 .l3-banner[data-state="warn"] .l3-dot{background:#c9a227}',
    '#live3 .l3-banner[data-state="error"] .l3-dot{background:#c0392b}',
    '#live3 .l3-banner[data-state="unknown"] .l3-dot{background:#9a9384}',
    '#live3 .l3-line{flex:1 1 auto;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
    '#live3 .l3-more{flex:0 0 auto;font-size:11px;color:#8b8271;margin-left:8px;white-space:nowrap}',
    '#live3 .l3-detail{display:none;margin:6px 0 0;border:1px solid #e7dfcd;border-radius:12px;',
    '  padding:8px 11px;background:#fffef9;font-size:12px;line-height:1.5;color:#4a4438}',
    '#live3[data-open="1"] .l3-detail{display:block}',
    '#live3:not([data-open="1"]) .l3-bar,#live3:not([data-open="1"]) .l3-link{display:none!important}',
    '#live3[data-open="1"] .l3-bar{display:flex}',
    '#live3[data-open="1"] .l3-link{display:flex}',
    '#live3 .l3-detail li{margin:2px 0 2px 14px;list-style:disc}',
    '#live3 .l3-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:6px;',
    '  font-size:11.5px;color:#5d564a}',
    '#live3 .l3-light{display:inline-flex;align-items:center;gap:6px;border:1px solid #ddd6c6;',
    '  border-radius:99px;padding:3px 9px;background:#fffdf6}',
    '#live3 .l3-light i{width:9px;height:9px;border-radius:50%;display:inline-block;background:#9a9384}',
    '#live3 .l3-light[data-state="green"] i{background:#2f8f5b;box-shadow:0 0 0 3px rgba(47,143,91,.16)}',
    '#live3 .l3-light[data-state="yellow"] i{background:#d4a017;box-shadow:0 0 0 3px rgba(212,160,23,.18)}',
    '#live3 .l3-light[data-state="red"] i{background:#c0392b;box-shadow:0 0 0 3px rgba(192,57,43,.18)}',
    '#live3 .l3-link{max-width:100%;overflow-x:auto;white-space:nowrap;-webkit-overflow-scrolling:touch;',
    '  display:flex;gap:6px;padding-bottom:2px}',
    '#live3 .l3-chip{flex:0 0 auto;display:inline-flex;gap:5px;align-items:center;border:1px solid #e0d9c9;',
    '  border-radius:9px;padding:3px 8px;background:#fffef9;font-size:11px}',
    '#live3 .l3-chip b{font-weight:700;color:#3f3a31}',
    '#live3 .l3-chip[data-state="작업"]{border-color:#bcd9c8;background:#f2f9f4}',
    '#live3 .l3-chip[data-state="대기"]{background:#f7f4ea}',
    '#live3 .l3-chip[data-state="쉼"],#live3 .l3-chip[data-state="없음"]{opacity:.66}',
    '#live3 .l3-conn{font-size:11px;color:#8b8271}',
    '#live3 .l3-conn[data-state="ok"]{color:#2f8f5b}',
    '#live3 .l3-conn[data-state="bad"]{color:#c0392b}',
    'html[data-theme="dark"] #live3 .l3-banner,html[data-theme="dark"] #live3 .l3-light,',
    'html[data-theme="dark"] #live3 .l3-chip{background:#24231f;border-color:#3a3833;color:#dcd6c8}',
    'html[data-theme="dark"] #live3 .l3-detail{background:#20201d;border-color:#3a3833;color:#dcd6c8}',
    'html[data-theme="dark"] #live3 .l3-chip b{color:#efe9dc}',
    'html[data-theme="dark"] #live3 .l3-conn{color:#a49d8d}',
    '@media (max-width:520px){#live3 .l3-banner{font-size:12px;padding:6px 9px}',
    '  #live3 .l3-bar{font-size:11px}}'
  ].join('\n');

  var style = document.createElement('style');
  style.id = 'live3-css';
  style.textContent = CSS;
  document.head.appendChild(style);

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function setText(node, text) {
    if (!node) return;
    if (node.textContent !== text) node.textContent = text;
  }
  function won(n) {
    if (n == null || isNaN(n)) return '—';
    return Number(n).toLocaleString('ko-KR');
  }
  function ago(s) {
    if (s == null) return '시각 없음';
    if (s < 10) return '방금';
    if (s < 60) return s + '초 전';
    if (s < 3600) return Math.floor(s / 60) + '분 전';
    if (s < 86400) return Math.floor(s / 3600) + '시간 전';
    return Math.floor(s / 86400) + '일 전';
  }

  var root = el('section');
  root.id = 'live3';
  root.setAttribute('aria-label', '실시간 정보 3종');

  var banner = el('div', 'l3-banner');
  banner.setAttribute('role', 'button');
  banner.setAttribute('tabindex', '0');
  banner.setAttribute('title', '누르면 0원 생활 레이더 자세히 보기');
  var dot = el('span', 'l3-dot');
  var line = el('span', 'l3-line', '0원 생활 레이더 읽는 중…');
  var more = el('span', 'l3-more', '자세히');
  banner.appendChild(dot); banner.appendChild(line); banner.appendChild(more);

  var detail = el('div', 'l3-detail');
  var detailList = el('ul');
  detail.appendChild(detailList);
  var detailNote = el('div', '', '');
  detailNote.style.marginTop = '4px';
  detailNote.style.color = '#8b8271';
  detail.appendChild(detailNote);

  var bar = el('div', 'l3-bar');
  var light = el('span', 'l3-light');
  light.appendChild(el('i'));
  var lightText = el('span', '', '프록시 확인 중…');
  light.appendChild(lightText);
  var conn = el('span', 'l3-conn', '연결 준비 중');
  var workersHead = el('span', '', '');
  bar.appendChild(light); bar.appendChild(workersHead); bar.appendChild(conn);

  var strip = el('div', 'l3-link');
  root.appendChild(banner);
  root.appendChild(detail);
  root.appendChild(bar);
  root.appendChild(strip);

  function mount() {
    var host = document.body;
    if (!host) return false;
    host.insertBefore(root, host.firstChild);
    return true;
  }
  if (!mount()) document.addEventListener('DOMContentLoaded', mount);

  function toggle() {
    root.setAttribute('data-open', root.getAttribute('data-open') === '1' ? '0' : '1');
    more.textContent = root.getAttribute('data-open') === '1' ? '접기' : '자세히';
  }
  banner.addEventListener('click', toggle);
  banner.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); }
  });

  var lastSeq = null;
  var lastAt = 0;
  var beats = 0;

  function renderBanner(life) {
    if (!life) return;
    banner.setAttribute('data-state', life.state || 'unknown');
    var text = life.line || life.text || '0원 생활 레이더 자료가 없어요';
    setText(line, text);
    detailList.innerHTML = '';
    var items = life.items || [];
    if (!items.length) {
      var li0 = el('li', '', '표시할 항목이 아직 없어요.');
      li0.style.listStyle = 'none';
      detailList.appendChild(li0);
    }
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      var li = el('li', '', it.text + (it.from ? ' (' + it.from + ')' : ''));
      if (it.state === 'warn') li.style.color = '#a05a00';
      if (it.state === 'error') li.style.color = '#b42318';
      detailList.appendChild(li);
    }
    setText(detailNote, '자료 시각 ' + (life.at || '—') + ' · 출처 ' + (life.source || '—'));
  }

  function renderProxy(p) {
    if (!p) return;
    var map = { green: 'green', yellow: 'yellow', red: 'red' };
    light.setAttribute('data-state', map[p.state] || '');
    var bits = [p.label || '프록시 상태 확인 중'];
    if (p.avg_ms != null) bits.push('응답 ' + (p.avg_ms >= 1000 ? (p.avg_ms / 1000).toFixed(1) + '초' : p.avg_ms + 'ms'));
    if (p.error_rate_pct != null) bits.push('오류 ' + p.error_rate_pct + '%');
    if (p.requests_total) bits.push('요청 ' + won(p.requests_total) + '건');
    setText(lightText, bits.join(' · '));
    var tip = [];
    (p.providers || []).forEach(function (pr) {
      tip.push(pr.name + ': ' + (pr.healthy ? '정상' : '이상') +
        (pr.keys_available != null ? ' · 키 ' + pr.keys_available + '/' + pr.keys + ' 사용가능' : '') +
        (pr.keys_in_cooldown ? ' · 쿨다운 ' + pr.keys_in_cooldown : '') +
        (pr.in_flight ? ' · 처리중 ' + pr.in_flight : ''));
    });
    if (p.fallback && p.fallback.default_order && p.fallback.default_order.length) {
      tip.push('자동 우회 순서: ' + p.fallback.default_order.join(' → '));
    }
    if (p.quota_note) tip.push(p.quota_note);
    if (p.today_tokens) {
      var tk = [];
      for (var k in p.today_tokens) if (p.today_tokens.hasOwnProperty(k)) tk.push(k + ' ' + won(p.today_tokens[k]));
      if (tk.length) tip.push('오늘 무료 모델 사용 토큰: ' + tk.join(', '));
    }
    light.setAttribute('title', tip.join('\n'));
  }

  function renderWorkers(w) {
    if (!w) return;
    var rows = w.rows || [];
    var c = w.counts || {};
    var head = '일꾼 ' + (w.total || rows.length) + '명 · 작업 ' + (c['작업'] || 0) +
      ' · 대기 ' + (c['대기'] || 0) + ' · 최근 붙음 ' + (c['fresh'] || 0);
    var html = [];
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      var bits = [r.state];
      if (r.ticket) bits.push(r.ticket);
      if (r.slot != null && r.concurrency != null) bits.push('점유 ' + r.slot + '/' + r.concurrency);
      if (r.tokens_5m) bits.push('부하 ' + won(r.tokens_5m) + '토큰/5분');
      else if (r.calls_5m) bits.push('부하 ' + r.calls_5m + '회/5분');
      var chip = '<span class="l3-chip" data-state="' + r.state + '" title="' +
        (r.note ? r.note.replace(/"/g, '') + ' · ' : '') + '마지막 ' + ago(r.age_s) + '"><b>' +
        (r.name || r.id).replace(/</g, '&lt;') + '</b>' + bits.join(' · ') + '</span>';
      html.push(chip);
    }
    if (w.usage_5m) {
      html.push('<span class="l3-chip">공용 호출 ' + w.usage_5m.calls + '회/5분 · ' +
        won(w.usage_5m.tokens) + '토큰</span>');
    }
    setText(workersHead, head);
    var merged = head + ' | ' + html.join('');
    if (strip.getAttribute('data-sig') !== merged) {
      strip.setAttribute('data-sig', merged);
      strip.innerHTML = html.join('');
    }
  }

  function onLive(data) {
    if (!data || !data.ok) return;
    lastSeq = data.seq;
    lastAt = Date.now();
    beats++;
    try { renderBanner(data.life); } catch (e) {}
    try { renderProxy(data.proxy); } catch (e) {}
    try { renderWorkers(data.workers); } catch (e) {}
    conn.setAttribute('data-state', 'ok');
    setText(conn, '1초 실시간 · ' + beats + '번째 수신 · ' + (data.ts || ''));
    // 점검용(화면을 붙잡지 않음): 1초 스트림이 실제로 오는지 밖에서 재어 볼 수 있게 한다.
    window.__live3state = {
      beats: beats, seq: data.seq || null, ts: data.ts || '', at: lastAt,
      workers: data.workers ? data.workers.total : null,
      proxy: data.proxy ? data.proxy.state : null,
      life: data.life ? data.life.state : null
    };
  }

  function connect() {
    if (!window.EventSource) {
      conn.setAttribute('data-state', 'bad');
      setText(conn, '이 브라우저는 실시간 수신을 지원하지 않아요');
      return;
    }
    var es;
    try { es = new EventSource('/api/live3/stream'); } catch (e) {
      conn.setAttribute('data-state', 'bad');
      setText(conn, '실시간 연결을 열지 못했어요');
      return;
    }
    es.addEventListener('live', function (ev) {
      var data = null;
      try { data = JSON.parse(ev.data); } catch (e) { return; }
      onLive(data);
    });
    es.onopen = function () {
      conn.setAttribute('data-state', 'ok');
      setText(conn, '1초 실시간 연결됨');
    };
    es.onerror = function () {
      conn.setAttribute('data-state', 'bad');
      setText(conn, '실시간이 끊겼어요 — 다시 붙는 중' + (lastAt ? ' · 마지막 수신 ' + ago(Math.round((Date.now() - lastAt) / 1000)) : ''));
    };
    window.addEventListener('beforeunload', function () { try { es.close(); } catch (e) {} });
  }

  // 한 번은 즉시 채워 두고(화면이 비어 보이지 않게), 그다음 1초 스트림으로 갱신한다.
  function bootstrap() {
    var ctrl = ('AbortController' in window) ? new AbortController() : null;
    var kill = ctrl ? setTimeout(function () { ctrl.abort(); }, 6000) : null;
    fetch('/api/live3/snapshot', { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) { if (!r.ok) throw new Error('bad'); return r.json(); })
      .then(function (d) { if (kill) clearTimeout(kill); onLive(d); })
      .catch(function () { if (kill) clearTimeout(kill); })
      .then(function () { connect(); });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootstrap);
  } else {
    bootstrap();
  }
})();
