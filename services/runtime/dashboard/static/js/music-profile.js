/* 음악 앱 사람별 기록 층: 개인 기록은 휴대전화 안에 사람별로 나눠 저장한다.
   차트처럼 모두가 함께 보는 것은 그대로 둔다. */
(function () {
  'use strict';
  var CUR = 'mw_profile_current';
  var LIST = 'mw_profiles';
  var rawGet = Storage.prototype.getItem;
  var rawSet = Storage.prototype.setItem;
  var rawRemove = Storage.prototype.removeItem;

  function profiles() {
    try { return JSON.parse(rawGet.call(localStorage, LIST) || '[]'); } catch (e) { return []; }
  }
  function current() {
    return rawGet.call(localStorage, CUR) || '';
  }
  function isPersonal(key) {
    if (typeof key !== 'string' || key.indexOf('mw_') !== 0) return false;
    if (key === CUR || key === LIST) return false;
    if (key.indexOf('mw_chart') === 0) return false; /* 차트는 함께 본다 */
    if (key.indexOf('mw_p_') === 0) return false;
    return true;
  }
  function mapped(key) {
    var who = current();
    if (!who || !isPersonal(key)) return key;
    return 'mw_p_' + encodeURIComponent(who) + '_' + key.slice(3);
  }

  /* 이미 있는 개인 기록을 첫 사람 이름 아래로 옮긴다 */
  function migrate(who) {
    var prefix = 'mw_p_' + encodeURIComponent(who) + '_';
    var keys = [];
    for (var i = 0; i < localStorage.length; i++) keys.push(localStorage.key(i));
    keys.forEach(function (k) {
      if (!isPersonal(k)) return;
      var target = prefix + k.slice(3);
      if (rawGet.call(localStorage, target) === null) {
        rawSet.call(localStorage, target, rawGet.call(localStorage, k));
      }
    });
  }

  Storage.prototype.getItem = function (key) {
    return rawGet.call(this, mapped(key));
  };
  Storage.prototype.setItem = function (key, value) {
    return rawSet.call(this, mapped(key), value);
  };
  Storage.prototype.removeItem = function (key) {
    return rawRemove.call(this, mapped(key));
  };

  function setProfile(who) {
    who = (who || '').trim();
    if (!who) return;
    var list = profiles();
    var first = list.length === 0;
    if (list.indexOf(who) < 0) { list.push(who); rawSet.call(localStorage, LIST, JSON.stringify(list)); }
    if (first) migrate(who);
    rawSet.call(localStorage, CUR, who);
    rawSet.call(localStorage, 'mw_p_' + encodeURIComponent(who) + '_backup_who', who);
  }

  /* 아이디 로그인 기반 관리 설계(아직 만들지 않음):
     - 서버 계정 아이디를 사람 키로 쓰고, 로그인하면 그 계정 아래로 기록을 모은다.
     - 지금 이름 키(mw_p_<이름>_*) 기록은 처음 로그인할 때 계정 아래로 옮기고, 옮긴 뒤에도 이름 기록은 지우지 않는다.
     - 비밀번호는 서버 인증으로만 다루고 휴대전화 기록 키에 넣지 않는다.
     지금은 기존 사람별 기록 저장 방식을 그대로 쓴다. */
  function applyName(who) {
    who = (who || '').trim();
    if (!who || who === current()) return false;
    if (current() === '내 기록') {
      /* 처음 이름을 바꾸면 기존 기록을 그 이름 아래로 함께 옮긴다 */
      var from = 'mw_p_' + encodeURIComponent('내 기록') + '_';
      var to = 'mw_p_' + encodeURIComponent(who) + '_';
      var keys = [];
      for (var i = 0; i < localStorage.length; i++) keys.push(localStorage.key(i));
      keys.forEach(function (k) {
        if (k && k.indexOf(from) === 0 && rawGet.call(localStorage, to + k.slice(from.length)) === null) {
          rawSet.call(localStorage, to + k.slice(from.length), rawGet.call(localStorage, k));
        }
      });
    }
    setProfile(who);
    return true;
  }

  /* 이름 설정은 앱 안 입력 상자로 받아요. 브라우저 기본 입력창은 주소가 떠서 쓰지 않아요.
     이 상자는 설정 화면의 이름 바꾸기를 눌렀을 때만 열려요. */
  function ask() {
    if (document.getElementById('mw-profile-sheet')) return;
    var overlay = document.createElement('div');
    overlay.id = 'mw-profile-sheet';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-label', '쓰는 사람 이름 설정');
    overlay.style.cssText = 'position:fixed;inset:0;z-index:120;background:rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center;padding:20px;box-sizing:border-box';
    var card = document.createElement('div');
    card.style.cssText = 'width:100%;max-width:360px;max-height:86vh;overflow:auto;background:var(--bg2,#fff);color:var(--ink,#18181b);border:1px solid var(--line,rgba(0,0,0,.1));border-radius:18px;padding:20px;box-sizing:border-box;font-family:inherit';
    var title = document.createElement('div');
    title.textContent = '쓰는 사람';
    title.style.cssText = 'font-size:17px;font-weight:800;margin-bottom:6px';
    var desc = document.createElement('div');
    desc.textContent = '이름별로 재생 목록과 즐겨찾기와 설정이 이 휴대전화 안에 나뉘어 저장돼요.';
    desc.style.cssText = 'font-size:13px;line-height:1.55;color:var(--muted,#6d6d78);margin-bottom:14px';
    card.appendChild(title); card.appendChild(desc);
    var list = profiles();
    if (list.length) {
      var lab = document.createElement('div');
      lab.textContent = '있는 이름에서 고르기';
      lab.style.cssText = 'font-size:12px;font-weight:700;color:var(--muted,#6d6d78);margin-bottom:7px';
      card.appendChild(lab);
      var chips = document.createElement('div');
      chips.style.cssText = 'display:flex;flex-wrap:wrap;gap:7px;margin-bottom:14px';
      list.forEach(function (name) {
        var c = document.createElement('button');
        c.type = 'button'; c.textContent = name;
        c.style.cssText = 'min-height:38px;padding:0 14px;border-radius:999px;border:1px solid var(--line,rgba(0,0,0,.12));background:transparent;color:var(--ink,#18181b);font-size:13px;font-weight:700;font-family:inherit;cursor:pointer';
        if (name === current()) { c.style.background = 'var(--ink,#18181b)'; c.style.color = 'var(--bg,#fff)'; }
        c.addEventListener('click', function () { input.value = name; input.focus(); });
        chips.appendChild(c);
      });
      card.appendChild(chips);
    }
    var input = document.createElement('input');
    input.type = 'text'; input.autocomplete = 'off'; input.maxLength = 30;
    input.placeholder = '이름을 적어 주세요';
    input.value = current() === '내 기록' ? '' : (current() || '');
    input.setAttribute('aria-label', '이름');
    input.style.cssText = 'width:100%;box-sizing:border-box;min-height:46px;padding:0 14px;border-radius:12px;border:1px solid var(--line,rgba(0,0,0,.14));background:var(--bg,#f7f6f3);color:var(--ink,#18181b);font-size:16px;font-family:inherit;outline:none';
    card.appendChild(input);
    var btns = document.createElement('div');
    btns.style.cssText = 'display:flex;gap:8px;margin-top:16px';
    var cancel = document.createElement('button');
    cancel.type = 'button'; cancel.textContent = '취소';
    cancel.style.cssText = 'flex:1;min-height:44px;border-radius:12px;border:1px solid var(--line,rgba(0,0,0,.12));background:transparent;color:var(--ink,#18181b);font-size:14px;font-weight:700;font-family:inherit;cursor:pointer';
    var save = document.createElement('button');
    save.type = 'button'; save.textContent = '저장';
    save.style.cssText = 'flex:1;min-height:44px;border-radius:12px;border:0;background:var(--play-bg,#1d1d1f);color:var(--play-ink,#fff);font-size:14px;font-weight:800;font-family:inherit;cursor:pointer';
    btns.appendChild(cancel); btns.appendChild(save);
    card.appendChild(btns);
    overlay.appendChild(card);
    document.body.appendChild(overlay);
    function close() { if (overlay.parentNode) overlay.parentNode.removeChild(overlay); }
    cancel.addEventListener('click', close);
    overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
    function doSave() {
      var who = (input.value || '').trim();
      if (!who) { input.focus(); return; }
      close();
      if (applyName(who)) window.location.reload();
    }
    save.addEventListener('click', doSave);
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); doSave(); }
      if (e.key === 'Escape') close();
    });
    setTimeout(function () { try { input.focus(); } catch (e) {} }, 30);
  }

  function button() {
    /* 이름 설정은 설정 화면에만 보여요 (메인 탭에는 안 떠요) */
    var page = document.querySelector('.set-page');
    if (!page || document.getElementById('mw-profile-row')) return;
    var card = page.querySelector('.set-card');
    if (!card) return;
    var row = document.createElement('div');
    row.className = 'set-prow'; row.id = 'mw-profile-row';
    row.innerHTML = '<span>쓰는 사람<span class="sub">지금: ' + (current() || '내 기록') + ' · 이름별로 기록이 나뉘어요</span></span>';
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'chip'; b.textContent = '이름 바꾸기';
    b.addEventListener('click', function () { ask(); });
    row.appendChild(b);
    card.insertBefore(row, card.firstChild);
  }

  /* 관리자 모드 켜기 버튼은 설정에 남기고, 나스 곡·나스 설정은 켰을 때만 보여요.
     (예전에는 버튼까지 숨겨서 켤 길이 없었어요.) */
  function adminOn() {
    try { return rawGet.call(localStorage, mapped('mw_admin_v1')) === '1'; } catch (e) { return false; }
  }
  function hideNas() {
    var on = adminOn();
    document.querySelectorAll('.set-prow, .set-row').forEach(function (row) {
      var t = row.textContent || '';
      if (/서버\(NAS\) 자동 백업|NAS에 백업|NAS 백업에서 복원|서버 공용 곡 지우기|내부 점검/.test(t)) {
        row.style.display = on ? '' : 'none';
      }
      if (!on && /저장된 곡 · 플리/.test(t)) {
        row.querySelectorAll('span').forEach(function (sp) {
          if (/^\d+곡 · 플리 \d+곡$/.test((sp.textContent || '').trim())) sp.textContent = '개인 기록만 보여요';
        });
      }
    });
    if (!on) {
      document.querySelectorAll('.empty, .sec-sub').forEach(function (el) {
        var t = el.textContent || '';
        if (/NAS에 있는 곡은 관리자 모드에서만/.test(t)) el.style.display = 'none';
        if (t.trim() === '올린 곡 · NAS · 받아둔 곡') el.textContent = '올린 곡 · 받아둔 곡';
      });
    }
  }
  /* 가수 화면에 공식 뮤직비디오 / 공연 영상 탭을 붙여요. 누르면 영상 탭으로 가서
     그 가수 것만 걸러 보여 줘요 (조회수순·추천순·가수순 정렬은 영상 탭 그대로). */
  var artistFilter = '';
  function artistTabs() {
    var head = document.querySelector('.a-head h2');
    var btns = document.querySelector('.a-btns');
    if (!head || !btns || document.getElementById('mw-artist-video-tabs')) return;
    var name = (head.textContent || '').trim();
    if (!name) return;
    var bar = document.createElement('div');
    bar.id = 'mw-artist-video-tabs';
    bar.style.cssText = 'display:flex;gap:8px;margin:10px 0 4px';
    [['mv', '공식 뮤직비디오'], ['stage', '공연 영상']].forEach(function (pair) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'mini-btn'; b.textContent = name + ' ' + pair[1];
      b.style.flex = '1';
      b.addEventListener('click', function () {
        try { localStorage.setItem('mw_video_kind', pair[0]); } catch (e) {}
        artistFilter = name;
        var close = document.querySelector('[data-act="artist-back"]');
        if (close) close.click();
        var tab = document.querySelector('[data-tab="video"]');
        if (tab) tab.click();
        setTimeout(applyArtistFilter, 60);
      });
      bar.appendChild(b);
    });
    btns.parentNode.insertBefore(bar, btns.nextSibling);
  }
  function applyArtistFilter() {
    if (!artistFilter) return;
    var list = document.querySelector('.vid-list');
    if (!list) return;
    var shown = 0;
    list.querySelectorAll(':scope > *').forEach(function (row) {
      var hit = (row.textContent || '').indexOf(artistFilter) >= 0;
      row.style.display = hit ? '' : 'none';
      if (hit) shown++;
    });
    var old = document.getElementById('mw-artist-filter-note');
    if (old) old.remove();
    var note = document.createElement('div');
    note.id = 'mw-artist-filter-note'; note.className = 'empty';
    note.textContent = shown
      ? artistFilter + ' 영상 ' + shown + '개만 보여요. 조회수·공식 표시를 나란히 견줘 보세요.'
      : artistFilter + ' 영상이 아직 목록에 없어요. 탐색에서 검색하면 여기에 모여요.';
    var clear = document.createElement('button');
    clear.type = 'button'; clear.className = 'mini-btn'; clear.textContent = '전체 보기';
    clear.style.marginLeft = '8px';
    clear.addEventListener('click', function () { artistFilter = ''; note.remove(); applyArtistFilterAll(); });
    note.appendChild(clear);
    list.parentNode.insertBefore(note, list);
  }
  function applyArtistFilterAll() {
    var list = document.querySelector('.vid-list');
    if (list) list.querySelectorAll(':scope > *').forEach(function (row) { row.style.display = ''; });
  }
  /* 영상 목록 불러오기 실패를 조용히 넘기지 않아요. */
  var failAt = 0;
  if (window.fetch && !window.__mwFailWatch) {
    window.__mwFailWatch = true;
    var rawFetch = window.fetch;
    window.fetch = function (input, init) {
      var url = String((input && input.url) || input || '');
      return rawFetch.apply(this, arguments).then(function (r) {
        if (!r.ok && /\/videos|\/artist|\/search/.test(url)) showFail();
        return r;
      }, function (err) {
        if (/\/videos|\/artist|\/search/.test(url)) showFail();
        throw err;
      });
    };
  }
  function showFail() {
    if (Date.now() - failAt < 30000 || document.getElementById('mw-fail-note')) return;
    failAt = Date.now();
    var note = document.createElement('div');
    note.id = 'mw-fail-note';
    note.setAttribute('role', 'alert');
    note.style.cssText = 'position:fixed;left:16px;right:16px;bottom:96px;z-index:130;background:var(--ink,#18181b);color:var(--bg,#fff);border-radius:14px;padding:14px 16px;font-size:14px;line-height:1.5;box-shadow:0 8px 28px rgba(0,0,0,.25)';
    note.textContent = '목록을 불러오지 못했어요. 연결을 확인하고 다시 시도해 주세요. ';
    var b = document.createElement('button');
    b.type = 'button'; b.textContent = '다시 시도';
    b.style.cssText = 'min-height:38px;padding:0 14px;border-radius:999px;border:0;font-weight:800;cursor:pointer;font-family:inherit';
    b.addEventListener('click', function () { window.location.reload(); });
    note.appendChild(b);
    document.body.appendChild(note);
    setTimeout(function () { if (note.parentNode) note.remove(); }, 12000);
  }
  window.addEventListener('DOMContentLoaded', function () {
    var tick = function () { hideNas(); artistTabs(); if (artistFilter) applyArtistFilter(); };
    tick();
    new MutationObserver(tick).observe(document.body, { childList: true, subtree: true });
  });

  if (!current()) {
    /* 첫 열기: 기존 기록을 잃지 않게 기본 이름 아래로 먼저 옮기고 묻는다 */
    setProfile('내 기록');
    window.addEventListener('DOMContentLoaded', function () { button(); new MutationObserver(button).observe(document.body,{childList:true,subtree:true}); });
  } else {
    window.addEventListener('DOMContentLoaded', function(){ button(); new MutationObserver(button).observe(document.body,{childList:true,subtree:true}); });
  }
  window.__musicProfile = { current: current, profiles: profiles, set: setProfile };
})();
