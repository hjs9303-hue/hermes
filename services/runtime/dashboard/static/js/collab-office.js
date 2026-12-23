/* =========================================================================
   261217-9923 · 협업관제 '오피스 흐름' (pickle_2, 2026-12-17)
   회사 사무실처럼 — 대기 티켓을 사람이 집어 책상에서 일하고, 검수를 거쳐
   완료(패치노트)로 넘기는 전 과정을 실시간으로 움직이게 보여 줍니다.

   ① 결재 도장 '쾅!'  : 제안함 승인/반려 → 도장 애니메이션 → 패치노트 카드로 이동
   ② 막힘·과부하 펄스 : 평소 조용, 막히면 책상에 주황/빨강 링, 풀리면 초록

   자료는 새로 받아 오지 않습니다. collab.js 가 이미 10초마다 읽어 둔
   /api/backlog(compact) 값(S.backlog)을 3초마다 훑어 바뀐 것만 그립니다.
   SSE(/api/collab-stream → kr:soft-refresh)가 오면 그 자리에서 다시 훑습니다.
   ========================================================================= */
(function () {
  'use strict';
  if (window.__ofOffice) return;
  window.__ofOffice = true;

  var SEC = 'office-sec';
  var MAX_WAIT = 9, MAX_REVIEW = 3, MAX_DONE = 3, MAX_PATCH = 2;
  var PATCH_KEY = 'ofPatchNotesV1';

  /* ---------- 작은 도구 ---------- */
  function $(id) { return document.getElementById(id); }
  function q(sel) { try { return document.querySelector(sel); } catch (e) { return null; } }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function reduce() {
    try { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }
    catch (e) { return false; }
  }
  function tidy(t, n) {
    t = String(t == null ? '' : t).replace(/\s+/g, ' ').trim();
    if (n && t.length > n) t = t.slice(0, n - 1) + '…';
    return t;
  }
  function hhmm(iso) {
    var d = new Date(iso || '');
    if (isNaN(d.getTime())) return '';
    var p = function (n) { return (n < 10 ? '0' : '') + n; };
    return p(d.getHours()) + ':' + p(d.getMinutes());
  }
  function key(t) { return String((t && (t.id || t.uid || t.display_id)) || ''); }
  function label(t) { return String((t && (t.display_id || t.id)) || ''); }

  /* ---------- 자료 ---------- */
  var B = null;                    // 콜랩 화면 자료가 없을 때만 직접 받아 둔 사본
  var fetching = false;
  var inited = false;
  var lastSig = '';

  function backlog() {
    try {
      if (typeof S !== 'undefined' && S && S.backlog && S.backlog.columns) return S.backlog;
    } catch (e) { }
    return B;
  }
  function cols() { var b = backlog(); return (b && b.columns) || []; }
  function itemsOf(k) {
    for (var i = 0; i < cols().length; i++) if (cols()[i].key === k) return cols()[i].items || [];
    return [];
  }
  function agentList() { var b = backlog(); return (b && b.agents) || []; }
  function roster() {
    try {
      if (typeof ROSTER_DEF !== 'undefined' && ROSTER_DEF && ROSTER_DEF.length) {
        return ROSTER_DEF.map(function (p) { return { id: p.id, name: p.name, team: p.team || '' }; });
      }
    } catch (e) { }
    return agentList().map(function (a) { return { id: a.who, name: a.name || a.who, team: '' }; });
  }
  function agentRec(who) {
    var list = agentList();
    var al = who === 'cue' ? 'queing' : (who === 'queing' ? 'cue' : who);
    for (var i = 0; i < list.length; i++) {
      if (list[i].who === who || list[i].who === al) return list[i];
    }
    return null;
  }
  function stateOf(who) {
    try { if (typeof agentState === 'function') return agentState(who) || {}; } catch (e) { }
    return {};
  }
  function blockedN(who) {
    try { if (typeof blockedOf === 'function') return blockedOf(who).length; } catch (e) { }
    return 0;
  }
  function sysHot() {
    var b = backlog() || {}, s = b.system || {};
    var cores = Number(s.cpu_count || 0), l = Number(s.load1 || 0);
    return !!(cores && l >= cores * 2);
  }
  /* 지금 들고 있는 일이 '진짜로' 막혀 있는지 — 진행중 티켓의 막힘 이유로만 센다.
     오래된 보류 건수까지 세면 화면이 늘 주황이라, 실제로 걸린 일만 신호로 쓴다.
     한 번 그릴 때마다 새로 세도록 값은 data() 에서 넘겨 준다(캐시 금지). */
  function stuckMapOf(prog) {
    var m = {};
    (prog || []).forEach(function (t) {
      var w = String(t.claimed_by || t.owner || '');
      var bk = t.block_kinds || [];
      if (bk.indexOf('다시시작') >= 0 || bk.indexOf('담당쉬는중') >= 0) m[w] = (m[w] || 0) + 1;
    });
    return m;
  }
  function lifecycleCounts() {
    var b = backlog() || {};
    return (b.summary && b.summary.lifecycle_kr) || {};
  }

  /* 에이전트 한 명 → 책상 한 칸 */
  function desks(stuckMap) {
    var hot = sysHot();
    return roster().map(function (p) {
      var a = agentRec(p.id) || {};
      var st = stateOf(p.id) || {};
      var w = st.worker || {};
      var act = (a.active || [])[0] || null;
      var ticket = (act && act.id) || w.ticket || '';
      var tkLabel = '';
      if (ticket) {
        var tk = null, prog = itemsOf('진행중');
        for (var i = 0; i < prog.length; i++) if (key(prog[i]) === ticket) { tk = prog[i]; break; }
        tkLabel = (tk && tk.display_id) || '#' + String(ticket).split('-').pop();
      }
      var word = String(st.state || '');
      var blk = Math.max(Number(a.blocked || 0), blockedN(p.id));
      var busyN = (a.active || []).length;
      var stuck = (stuckMap && stuckMap[p.id]) || 0;
      var evTxt = String(a.ev_task || '') + ' ' + String(w.text || '');
      var level = '';
      if (busyN >= 3 || (busyN >= 2 && hot) || stuck >= 2) level = 'hot';
      else if (stuck >= 1 || /한도 대기|파일 겹침 대기/.test(word)
        || /needs_help|막혔|도움 요청|도와주/.test(evTxt)) level = 'help';
      else if (/작업 중|검증 중|조사 중|조율 중|검토 중/.test(word)) level = 'busy';
      else if (/기록 끊김/.test(word)) level = 'stale';
      var sub = ticket ? tkLabel : (word === '쉬는 중' ? '쉼' : (word ? word.replace(/\s*중$/, '') : '—'));
      return {
        who: p.id, name: p.name, team: p.team, ticket: ticket, label: tkLabel,
        level: level, word: word, sub: sub, blocked: blk, busyN: busyN,
        title: String((act && act.title) || w.ticket_title || '')
      };
    });
  }

  function isReview(t) {
    var lc = String(t.lifecycle || '');
    return lc === '완료보고' || lc === '자동검증';
  }

  function data() {
    var prog = itemsOf('진행중');
    var stuckMap = stuckMapOf(prog);
    var wait = itemsOf('대기').slice().sort(function (a, b) {
      var pa = Number(a.priority || 9), pb = Number(b.priority || 9);
      if (pa !== pb) return pa - pb;
      return String(a.created || '').localeCompare(String(b.created || ''));
    });
    var doneCol = itemsOf('완료');
    /* 검수 = 다 만들었다고 보고했지만 아직 최종 확인 전인 일(완료보고·자동검증) */
    var rev = doneCol.concat(prog, wait).filter(isReview);
    /* 완료 = 최종 확인까지 끝난 일 */
    var done = doneCol.filter(function (t) { return !isReview(t); });
    return { desks: desks(stuckMap), wait: wait, rev: rev, done: done, doneCol: doneCol, hot: sysHot() };
  }
  function sig(d) {
    var s = [];
    d.desks.forEach(function (x) { s.push(x.who + '|' + x.ticket + '|' + x.level + '|' + x.sub); });
    d.wait.forEach(function (t) { s.push('w' + key(t)); });
    d.rev.forEach(function (t) { s.push('r' + key(t)); });
    d.done.forEach(function (t) { s.push('d' + key(t)); });
    s.push('h' + (d.hot ? 1 : 0));
    return s.join(';');
  }

  /* ---------- 뼈대 ---------- */
  var SKELETON = ''
    + '<h2>사무실 흐름 <span class="count" id="of-sum"></span></h2>'
    + '<div class="of-pipe" id="of-pipe" role="status" aria-live="polite"></div>'
    + '<div class="of-flow">'
    + '<div class="of-lane of-lane-wait"><div class="of-lh"><span>대기 티켓</span><b id="of-wait-n">–</b></div><div class="of-chips" id="of-chips"></div></div>'
    + '<div class="of-lane of-lane-desk"><div class="of-lh"><span>책상</span><b id="of-desk-n">–</b></div><div class="of-desks" id="of-desks"></div></div>'
    + '<div class="of-lane of-lane-review"><div class="of-lh"><span>검수</span><b id="of-rev-n">–</b></div><div class="of-notes" id="of-review"></div></div>'
    + '<div class="of-lane of-lane-done"><div class="of-lh"><span>완료 · 패치노트</span><b id="of-done-n">–</b></div><div class="of-notes" id="of-done"></div></div>'
    + '</div>'
    + '<div class="of-legend"><span><i class="b"></i>일하는 중</span><span><i class="o"></i>막힘</span>'
    + '<span><i class="r"></i>과부하</span><span><i class="g"></i>막힘 풀림</span>'
    + '<span>· 사람별 자세한 사정은 에이전트 탭</span></div>';

  function ensureSection() {
    var sec = $(SEC);
    if (sec) {
      if (!$('of-chips')) sec.innerHTML = SKELETON;
      return sec;
    }
    var home = $('pane-home');
    if (!home) return null;
    sec = document.createElement('section');
    sec.id = SEC;
    sec.setAttribute('aria-label', '사무실 흐름');
    sec.innerHTML = SKELETON;
    var block = $('blocked-line');
    if (block && block.parentNode === home) home.insertBefore(sec, block.nextSibling);
    else home.insertBefore(sec, home.firstChild);
    return sec;
  }

  /* ---------- 패치노트(결재 결과) ---------- */
  var patchNotes = [];
  function loadPatch() {
    try {
      var raw = JSON.parse(localStorage.getItem(PATCH_KEY) || '[]');
      var cut = Date.now() - 2 * 864e5;
      patchNotes = (Array.isArray(raw) ? raw : []).filter(function (n) {
        return n && n.at && Date.parse(n.at) >= cut;
      }).slice(0, MAX_PATCH);
    } catch (e) { patchNotes = []; }
  }
  function savePatch() {
    try { localStorage.setItem(PATCH_KEY, JSON.stringify(patchNotes.slice(0, MAX_PATCH))); } catch (e) { }
  }

  /* ---------- 그리기 ---------- */
  var newNotes = {};   // 방금 붙은 카드에만 반짝임

  function render(d) {
    var sec = ensureSection(); if (!sec) return;
    var chipEl = $('of-chips'), deskEl = $('of-desks'), revEl = $('of-review'), doneEl = $('of-done');

    var working = d.desks.filter(function (x) {
      return x.level === 'busy' || x.level === 'hot' || x.level === 'help';
    }).length;
    var helpN = d.desks.filter(function (x) { return x.level === 'help' || x.level === 'hot'; }).length;
    var lc = lifecycleCounts();
    var nWait = d.wait.length;
    var nRev = (lc['완료보고'] != null) ? Number(lc['완료보고']) + Number(lc['자동검증'] || 0) : d.rev.length;
    var nDone = (lc['최종완료'] != null) ? Number(lc['최종완료']) : d.done.length;
    var b0 = backlog() || {};
    var doneTotal = Number((b0.summary && b0.summary.completed && b0.summary.completed.total) || nDone);

    $('of-sum').textContent = '일하는 책상 ' + working + '/' + d.desks.length
      + (helpN ? ' · 막힘 ' + helpN : '') + ' · 끝낸 일 ' + doneTotal.toLocaleString('en-US') + '건';
    $('of-pipe').innerHTML = '<span>대기 <b>' + nWait + '</b></span><span class="ar">→</span>'
      + '<span>책상 <b>' + working + '</b></span><span class="ar">→</span>'
      + '<span>검수 <b>' + nRev + '</b></span><span class="ar">→</span>'
      + '<span>완료 <b>' + nDone + '</b></span>'
      + (d.hot ? '<span>· 서버 과부하</span>' : '');

    /* 대기 토큰 */
    if (chipEl) {
      var chips = d.wait.slice(0, MAX_WAIT).map(function (t) {
        var p1 = Number(t.priority || 9) <= 1;
        return '<span class="of-chip' + (p1 ? ' p1' : '') + '" data-tk="' + esc(key(t)) + '"'
          + ' title="' + esc(tidy(t.title, 80)) + '">' + esc(label(t)) + '</span>';
      });
      if (d.wait.length > MAX_WAIT) chips.push('<span class="of-chip more">+' + (d.wait.length - MAX_WAIT) + '</span>');
      chipEl.innerHTML = chips.length ? chips.join('') : '<span class="of-empty">기다리는 티켓이 없어요</span>';
    }
    $('of-wait-n').textContent = d.wait.length;

    /* 책상 */
    if (deskEl) {
      var zones = [['총괄팀','zone-coord'],['실행팀','zone-dev'],['지원팀','zone-sup']];
      deskEl.innerHTML = zones.map(function (z) {
        var members = d.desks.filter(function (x) { return x.team === z[0]; });
        if (!members.length) return '';
        var busy = members.filter(function (x) { return x.level === 'busy' || x.level === 'hot' || x.level === 'help'; }).length;
        return '<div class="of-zone ' + z[1] + '"><div class="of-zone-h">' + z[0] + ' 구역 <span>' + busy + '/' + members.length + '명 일하는 중</span></div>'
          + '<div class="of-zone-desks">' + members.map(function (x) {
            return '<div class="of-desk ' + x.level + '" data-who="' + esc(x.who) + '" data-tk="' + esc(x.ticket) + '"'
              + ' title="' + esc(x.name + ' · ' + (x.word || '상태 모름') + (x.title ? ' · ' + tidy(x.title, 90) : '')) + '">'
              + '<i class="dt"></i>'
              + '<span class="nm">' + esc(x.name) + '</span>'
              + '<span class="st">' + esc(x.word || '상태 모름') + '</span>'
              + '<span class="tk">' + esc(x.ticket ? (x.label || x.sub) : '빈 책상') + '</span>'
              + '</div>';
          }).join('') + '</div></div>';
      }).join('');
    }
    $('of-desk-n').textContent = working + '/' + d.desks.length;

    /* 검수 */
    if (revEl) {
      var revShown = d.rev.slice(0, MAX_REVIEW);
      revEl.innerHTML = (revShown.map(function (t) {
        return '<div class="of-note"><div class="tt">' + esc(tidy(t.title, 60)) + '</div>'
          + '<span class="mt">' + esc(label(t)) + ' · 최종 확인 기다림</span></div>';
      }).join('') || ('<div class="of-empty">'
        + (nRev ? '전체 ' + nRev + '건이지만 지금 받은 목록에는 없어요 · 작업기록 탭 완료·보고 이력에서 확인하세요' : '검수로 넘어온 일이 없어요') + '</div>'))
        + (nRev > revShown.length && revShown.length ? '<div class="of-empty">전체 ' + nRev + '건 중 최근 ' + revShown.length + '건만 보여 줘요 · 나머지는 작업기록 탭에서 확인하세요</div>' : '');
    }
    $('of-rev-n').textContent = nRev;
    $('of-rev-n').title = '완료보고·자동검증 상태 전체 ' + nRev + '건 중 최근 몇 건만 보여 줍니다';

    /* 완료 · 패치노트 */
    if (doneEl) {
      var out = patchNotes.slice(0, MAX_PATCH).map(function (n) {
        var eager = n.at && (Date.now() - Date.parse(n.at) < 9000);
        return '<div class="of-note is-patch' + (n.kind === 'reject' ? ' no' : '') + (eager ? ' is-new' : '') + '">'
          + '<div class="tt">' + esc(tidy(n.title, 70)) + '</div>'
          + '<span class="mt">' + esc(n.kind === 'reject' ? '반려' : '결재 승인')
          + (n.ticket ? ' ' + esc(n.ticket) : '') + ' · ' + esc(hhmm(n.at)) + '</span></div>';
      });
      d.done.slice(0, MAX_DONE).forEach(function (t) {
        out.push('<div class="of-note"><div class="tt">' + esc(tidy(t.title, 60)) + '</div>'
          + '<span class="mt">' + esc(label(t)) + (t.claimed_by ? ' · ' + esc(t.claimed_by) : '')
          + (t.reported_at ? ' · ' + esc(hhmm(t.reported_at)) : '') + '</span></div>');
      });
      doneEl.innerHTML = out.length ? out.join('') : '<div class="of-empty">아직 끝난 일이 없어요</div>';
    }
    $('of-done-n').textContent = nDone;
    $('of-done-n').title = '최종 확인까지 끝난 일 전체 ' + nDone + '건 중 최근 몇 건과 결재 패치노트를 보여 줍니다';
    newNotes = {};
  }

  /* ---------- 움직임 ---------- */
  var snap = { desk: {}, lv: {}, done: {}, ready: false };

  function moves(d) {
    var m = { picks: [], lv: [], completes: [] };
    d.desks.forEach(function (x) {
      if (x.ticket && x.ticket !== (snap.desk[x.who] || '')) m.picks.push({ who: x.who, ticket: x.ticket });
      var before = snap.lv[x.who] || '';
      if (before !== x.level) m.lv.push({ who: x.who, from: before, to: x.level });
    });
    d.done.forEach(function (t) {
      var k = key(t);
      if (!snap.done[k]) m.completes.push({ who: String(t.claimed_by || t.owner || ''), id: k, t: t });
    });
    return m;
  }
  function saveSnap(d) {
    snap.desk = {}; d.desks.forEach(function (x) { snap.desk[x.who] = x.ticket || ''; });
    snap.lv = {}; d.desks.forEach(function (x) { snap.lv[x.who] = x.level || ''; });
    snap.done = {}; d.done.forEach(function (t) { snap.done[key(t)] = 1; });
    snap.ready = true;
  }

  function deskEl(who) { return q('#' + SEC + ' .of-desk[data-who="' + who + '"]'); }
  function chipOf(tk) { return q('#' + SEC + ' .of-chip[data-tk="' + tk + '"]'); }

  function flash(el, kind) {
    if (!el) return;
    var cls = kind === 'good' ? 'of-flash-good' : (kind === 'help' ? 'of-flash-help' : 'of-flash-pick');
    el.classList.add(cls);
    setTimeout(function () { el.classList.remove(cls); }, kind === 'good' ? 2600 : 1200);
  }

  function fly(from, to, text, good) {
    if (!from || !to || reduce()) { flash(to, good ? 'good' : 'pick'); return; }
    var a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
    if (!a.width || !b.width) { flash(to, good ? 'good' : 'pick'); return; }
    var el = document.createElement('div');
    el.className = 'of-fly' + (good ? ' done' : '');
    el.textContent = text || '';
    el.style.left = (a.left + a.width / 2) + 'px';
    el.style.top = (a.top + a.height / 2) + 'px';
    el.style.transform = 'translate(-50%,-50%) scale(.9)';
    document.body.appendChild(el);
    var dx = (b.left + b.width / 2) - (a.left + a.width / 2);
    var dy = (b.top + b.height / 2) - (a.top + a.height / 2);
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        el.classList.add('go');
        el.style.transform = 'translate(-50%,-50%) translate(' + dx + 'px,' + dy + 'px) scale(1.04)';
      });
    });
    setTimeout(function () {
      if (el.parentNode) el.parentNode.removeChild(el);
      flash(to, good ? 'good' : 'pick');
    }, 720);
  }

  function play(m) {
    if (!m) return;
    var waitLane = q('#' + SEC + ' .of-lane-wait');
    var doneLane = q('#' + SEC + ' .of-lane-done');
    m.picks.slice(0, 2).forEach(function (p) {
      var to = deskEl(p.who);
      var from = chipOf(p.ticket) || waitLane;
      fly(from, to, '#' + String(p.ticket).split('-').pop(), false);
    });
    m.completes.slice(0, 2).forEach(function (c) {
      var from = deskEl(c.who) || q('#' + SEC + ' .of-lane-desk');
      fly(from, doneLane, (c.t && c.t.display_id) || '#', true);
    });
    m.lv.forEach(function (x) {
      var el = deskEl(x.who);
      if (!el) return;
      if (x.to === 'help' || x.to === 'hot') flash(el, 'help');
      else if ((x.from === 'help' || x.from === 'hot') && x.to !== 'help' && x.to !== 'hot') flash(el, 'good');
    });
  }

  /* ---------- 한 바퀴 ---------- */
  function refresh(force) {
    ensureSection();
    if (!backlog()) { fetchBacklog(); return; }
    var d = data();
    var s = sig(d);
    if (!force && s === lastSig) { if (!inited) { render(d); saveSnap(d); inited = true; } return; }
    lastSig = s;
    var m = inited ? moves(d) : null;
    render(d);
    if (inited && m) play(m);
    saveSnap(d);
    inited = true;
  }

  function fetchBacklog() {
    if (fetching || !window.fetch) return;
    fetching = true;
    var ctrl = ('AbortController' in window) ? new AbortController() : null;
    var kill = ctrl ? setTimeout(function () { ctrl.abort(); }, 9000) : null;
    fetch('/api/backlog?compact=1', { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (kill) clearTimeout(kill);
        fetching = false;
        if (d && d.columns) { B = d; refresh(true); }
      })
      .catch(function () { if (kill) clearTimeout(kill); fetching = false; });
  }

  /* ---------- ① 결재 도장 '쾅!' → 패치노트 ---------- */
  var lastDecide = { card: null, decision: '' };

  function stampBoom(text, isNo, card) {
    var box = document.createElement('div');
    box.className = 'of-boom' + (isNo ? ' no' : '');
    box.setAttribute('aria-hidden', 'true');
    var r = card ? card.getBoundingClientRect() : null;
    var cx = r && r.width ? (r.left + r.width / 2) : window.innerWidth / 2;
    var cy = r && r.width ? (r.top + Math.min(r.height / 2, 110)) : window.innerHeight / 2;
    box.style.left = cx + 'px';
    box.style.top = cy + 'px';
    box.innerHTML = '<span class="of-boom-ring"></span><span class="of-boom-ring r2"></span>'
      + '<span class="of-boom-stamp">' + esc(text) + '</span>';
    document.body.appendChild(box);
    requestAnimationFrame(function () { box.classList.add('go'); });
    if (card && !reduce()) {
      card.classList.add('of-shake');
      setTimeout(function () { card.classList.remove('of-shake'); }, 420);
    }
    setTimeout(function () {
      if (box.parentNode) box.parentNode.removeChild(box);
    }, 1250);
  }

  function addPatch(kind, title, ticket) {
    patchNotes.unshift({ kind: kind, title: title || '제안 결재', ticket: ticket || '', at: new Date().toISOString() });
    patchNotes = patchNotes.slice(0, MAX_PATCH);
    savePatch();
    refresh(true);
    var lane = q('#' + SEC + ' .of-lane-done');
    if (lane && lane.getBoundingClientRect().width) {
      try { lane.scrollIntoView({ block: 'center', behavior: reduce() ? 'auto' : 'smooth' }); } catch (e) { lane.scrollIntoView(); }
    }
    flash(lane, 'good');
  }

  function onDecided(decision, res) {
    if (decision !== 'approve' && decision !== 'reject') return;
    var card = lastDecide.card;
    var title = '';
    try { title = (card && card.querySelector('h3') ? card.querySelector('h3').textContent : '') || ''; } catch (e) { }
    title = tidy(title, 90) || '제안 결재';
    stampBoom(decision === 'approve' ? '승인' : '반려', decision === 'reject', card);
    setTimeout(function () {
      addPatch(decision, title, (res && res.ticket) || '');
      try {
        if (typeof toast === 'function') {
          toast(decision === 'approve' ? '도장 쾅! 패치노트 카드로 옮겼어요' : '반려 도장 · 패치노트에 남겼어요');
        }
      } catch (e) { }
    }, decision === 'approve' ? 700 : 600);
  }

  function hookDecide() {
    document.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('.db-btn[data-decision]') : null;
      if (!btn) return;
      lastDecide = { card: btn.closest('.db-card'), decision: btn.getAttribute('data-decision') || '' };
    }, true);

    if (!window.fetch || window.fetch.__ofWrapped) return;
    var orig = window.fetch;
    var wrapped = function (input, init) {
      var url = (typeof input === 'string') ? input : ((input && input.url) || '');
      var p = orig.apply(this, arguments);
      if (url.indexOf('/api/debates/decide') >= 0) {
        var decision = '';
        try { decision = (JSON.parse((init && init.body) || '{}') || {}).decision || ''; } catch (e) { }
        p.then(function (r) {
          var copy = null;
          try { copy = r.clone(); } catch (e) { return; }
          copy.json().then(function (d) {
            if (d && d.ok !== false) onDecided(decision || lastDecide.decision, d);
          }).catch(function () { });
        }).catch(function () { });
      }
      return p;
    };
    wrapped.__ofWrapped = true;
    try { window.fetch = wrapped; } catch (e) { }
  }

  /* ---------- 시작 ---------- */
  function boot() {
    if (!ensureSection()) { setTimeout(boot, 400); return; }
    loadPatch();
    hookDecide();
    refresh(true);

    setInterval(function () { if (!document.hidden) refresh(false); }, 3000);
    window.addEventListener('kr:soft-refresh', function () {
      refresh(false);
      setTimeout(function () { refresh(false); }, 500);   // SSE 직후 자료가 막 도착했을 때 한 번 더
    });
    document.addEventListener('visibilitychange', function () { if (!document.hidden) refresh(false); });
    setTimeout(function () { if (!document.hidden && !backlog()) fetchBacklog(); }, 15000);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
