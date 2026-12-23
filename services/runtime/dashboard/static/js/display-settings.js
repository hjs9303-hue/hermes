/* ===== display-settings.js — 화면 보기 설정 (뮤직앱 방식)
   글씨 크기 / 화면 배율 / 밝기 / 글꼴 / 카드 간격 + 조용한 시간.
   localStorage 'hermes-display-settings'에 저장, 다음에 열어도 유지.
   <html>에 data-ds-* 값을 달고, display-settings.css가 화면을 바꿔요.
   밝기는 기존 'hermes-dashboard-theme'와도 맞춰서, 기존 밝기 버튼도 그대로 돼요. ===== */
(function () {
  'use strict';
  var KEY = 'hermes-display-settings';
  var THEME_KEY = 'hermes-dashboard-theme';
  var DEFAULTS = {
    font: 'medium',    // small | medium | large
    scale: 90,         // 80..120 (5단위), 2026-12-15 기본 90%로 변경
    scale90Default: false, // 옛 기본 100%에서 한 번만 90%로 옮긴 표시
    theme: 'auto',     // light | dark | auto
    face: 'noto',      // noto | dodum | batang
    gap: 'medium',     // wide | medium | narrow
    design: 'claude',  // claude | dark | light | glass | minimal (261215-160)
    quietOn: false,
    quietStart: '22:00',
    quietEnd: '07:00'
  };

  function load() {
    var s = {};
    try { s = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (_) { s = {}; }
    // 2026-12-15: 기본 배율 90%. 옛 기본 100%로 저장돼 있던 기기는 한 번만 90%로 옮기고,
    // 그 뒤 사용자가 직접 바꾼 값(100% 포함)은 그대로 존중한다.
    if (!s.scale90Default) {
      if (s.scale === undefined || s.scale === null || +s.scale === 100) s.scale = 90;
      s.scale90Default = true;
      try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (_) {}
    }
    var out = {};
    for (var k in DEFAULTS) out[k] = (s[k] === undefined || s[k] === null) ? DEFAULTS[k] : s[k];
    return out;
  }
  function save(s) {
    try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (_) {}
  }
  var S = load();

  function resolveTheme() {
    // 디자인 종류가 밝기를 정한다 (261215-160). 클로드형만 밝기 설정을 따라요.
    if (S.design === 'dark') return 'dark';
    if (S.design && S.design !== 'claude') return 'light';
    if (S.theme === 'light' || S.theme === 'dark') return S.theme;
    try {
      return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    } catch (_) { return 'light'; }
  }

  function apply() {
    var html = document.documentElement;
    html.setAttribute('data-ds-font', S.font);
    html.setAttribute('data-ds-scale', String(S.scale));
    html.setAttribute('data-ds-face', S.face);
    html.setAttribute('data-ds-gap', S.gap);
    html.setAttribute('data-ds-design', S.design || 'claude');
    if (!html.hasAttribute('data-ds-nozoom')) html.style.zoom = String((+S.scale || 100) / 100);
    var t = resolveTheme();
    html.setAttribute('data-ds-theme', t);
    // 기존 밝기 버튼/테마 코드와 맞춤
    html.setAttribute('data-theme', t);
    try { localStorage.setItem(THEME_KEY, t); } catch (_) {}
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = (t === 'light') ? '#fffdf9' : '#141210';
    syncThemeButton(t);
  }

  function syncThemeButton(t) {
    var label = document.getElementById('settings-theme-label');
    var hint = document.getElementById('settings-theme-hint');
    var hLabel = document.getElementById('settings-header-theme-label');
    var btn = document.getElementById('settings-theme-toggle');
    var isLight = t === 'light';
    if (label) label.textContent = isLight ? '어두운 테마 사용' : '밝은 테마 사용';
    if (hint) hint.textContent = isLight ? '차분한 어두운 화면으로 바꿉니다.' : '눈이 편한 밝은 화면으로 바꿉니다.';
    if (hLabel) hLabel.textContent = isLight ? '다크 모드' : '라이트 모드';
    if (btn) btn.setAttribute('aria-pressed', String(isLight));
  }

  function set(key, val) {
    S[key] = val;
    save(S);
    apply();
    renderState();
  }

  // 조용한 시간인지 (밤 알림 멈춤용)
  function isQuiet(now) {
    if (!S.quietOn) return false;
    var d = now || new Date();
    var mins = d.getHours() * 60 + d.getMinutes();
    function toMin(s) { var p = String(s || '00:00').split(':'); return (+p[0] || 0) * 60 + (+p[1] || 0); }
    var a = toMin(S.quietStart), b = toMin(S.quietEnd);
    if (a === b) return false;
    if (a < b) return mins >= a && mins < b;
    return mins >= a || mins < b;
  }

  // 알림 팝업(토스트) 가리기: 조용한 시간엔 안 띄움
  function wrapToasts() {
    if (window.__dsToastWrapped) return;
    window.__dsToastWrapped = true;
    if (typeof window.showToast === 'function') {
      var orig = window.showToast;
      window.showToast = function (msg) {
        if (isQuiet()) return;
        return orig.apply(null, arguments);
      };
    }
    if (window.AppShared && typeof window.AppShared.toast === 'function') {
      var o2 = window.AppShared.toast;
      window.AppShared.toast = function (msg, elId) {
        if (isQuiet()) return;
        return o2.call(window.AppShared, msg, elId);
      };
    }
  }

  // 설정 화면에 컨트롤 그리기 (설정 탭 개인화 칸의 #ds-controls 안에)
  function segRow(title, key, options) {
    var wrap = document.createElement('div');
    wrap.className = 'ds-group';
    var lab = document.createElement('label');
    lab.textContent = title;
    wrap.appendChild(lab);
    var seg = document.createElement('div');
    seg.className = 'ds-seg';
    options.forEach(function (opt) {
      var b = document.createElement('button');
      b.type = 'button';
      b.textContent = opt.label;
      b.setAttribute('aria-pressed', String(S[key] === opt.value));
      b.setAttribute('data-ds-key', key);
      b.setAttribute('data-ds-val', String(opt.value));
      b.addEventListener('click', function () {
        set(key, opt.value);
        if (key === 'theme') syncThemeButton(resolveTheme());
      });
      seg.appendChild(b);
    });
    wrap.appendChild(seg);
    return wrap;
  }

  function renderControls() {
    var box = document.getElementById('ds-controls');
    if (!box || box.dataset.dsDone) return;
    box.dataset.dsDone = '1';
    box.appendChild(segRow('글씨 크기', 'font', [
      { label: '작게', value: 'small' },
      { label: '보통', value: 'medium' },
      { label: '크게', value: 'large' }
    ]));
    // 화면 배율 슬라이더
    var g = document.createElement('div');
    g.className = 'ds-group';
    var lab = document.createElement('label');
    lab.textContent = '화면 배율';
    g.appendChild(lab);
    var row = document.createElement('div');
    row.className = 'ds-range-row';
    var range = document.createElement('input');
    range.type = 'range';
    range.min = '80'; range.max = '120'; range.step = '5';
    range.value = String(S.scale);
    range.setAttribute('aria-label', '화면 배율');
    var val = document.createElement('span');
    val.className = 'ds-range-val';
    val.textContent = S.scale + '%';
    range.addEventListener('input', function () {
      val.textContent = range.value + '%';
      set('scale', parseInt(range.value, 10));
    });
    row.appendChild(range);
    row.appendChild(val);
    g.appendChild(row);
    var note = document.createElement('div');
    note.className = 'ds-note';
    note.textContent = '화면 전체를 키우거나 줄여요. 90%가 기본이에요.';
    g.appendChild(note);
    box.appendChild(g);

    box.appendChild(segRow('밝기', 'theme', [
      { label: '밝게', value: 'light' },
      { label: '어둡게', value: 'dark' },
      { label: '자동', value: 'auto' }
    ]));
    box.appendChild(segRow('글꼴', 'face', [
      { label: 'Noto Sans KR', value: 'noto' },
      { label: '고운돋움', value: 'dodum' },
      { label: '고운바탕', value: 'batang' }
    ]));
    box.appendChild(segRow('카드 간격', 'gap', [
      { label: '넓게', value: 'wide' },
      { label: '보통', value: 'medium' },
      { label: '좁게', value: 'narrow' }
    ]));

    // 디자인 종류 (261218-10166): 미리보기 카드로 형태 차이를 보고 고릅니다.
    var designs = [
      { label: '클로드형', value: 'claude', desc: '종이빛·둥근 카드', bg: '#fffdf9', card: '#ffffff', ink: '#2b2620', sub: '#8a7f70', accent: '#c96f4a', radius: '14px', pad: '10px', border: '1px solid #e6e2d8' },
      { label: '어두운형', value: 'dark', desc: '검은 배경·밝은 글씨', bg: '#141210', card: '#211d19', ink: '#f5efe6', sub: '#b8ab9a', accent: '#e0a458', radius: '14px', pad: '10px', border: '1px solid #3a332c' },
      { label: '밝은형', value: 'light', desc: '흰 배경·파란 강조', bg: '#f4f7fb', card: '#ffffff', ink: '#17233b', sub: '#6b7a90', accent: '#2f6fed', radius: '10px', pad: '8px', border: '1px solid #dbe4f0' },
      { label: '유리형', value: 'glass', desc: '반투명·부드러운 그림자', bg: 'linear-gradient(135deg,#dfe9ff,#ffe9f2)', card: 'rgba(255,255,255,.62)', ink: '#26324d', sub: '#71809c', accent: '#7a5af8', radius: '18px', pad: '12px', border: '1px solid rgba(255,255,255,.8)' },
      { label: '최소형', value: 'minimal', desc: '여백 적게·각진 카드', bg: '#ffffff', card: '#ffffff', ink: '#111111', sub: '#777777', accent: '#111111', radius: '4px', pad: '6px', border: '1px solid #dddddd' }
    ];
    var dWrap = document.createElement('div');
    dWrap.className = 'ds-group';
    var dLab = document.createElement('label');
    dLab.textContent = '디자인 종류';
    dWrap.appendChild(dLab);
    var grid = document.createElement('div');
    grid.className = 'ds-design-grid';
    grid.style.cssText = 'display:grid;grid-template-columns:repeat(auto-fill,minmax(128px,1fr));gap:10px;';
    designs.forEach(function (d) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'ds-design-card';
      b.setAttribute('aria-pressed', String(S.design === d.value));
      b.setAttribute('data-ds-key', 'design');
      b.setAttribute('data-ds-val', d.value);
      b.setAttribute('aria-label', d.label + ' 디자인 고르기');
      b.style.cssText = 'text-align:left;cursor:pointer;padding:8px;border-radius:14px;border:2px solid ' + (S.design === d.value ? d.accent : 'transparent') + ';background:var(--bg-subcard,#f3f1ea);';
      var mock = document.createElement('div');
      mock.style.cssText = 'background:' + d.bg + ';border-radius:' + d.radius + ';padding:' + d.pad + ';border:' + d.border + ';';
      mock.innerHTML = '<div style="background:' + d.card + ';border:' + d.border + ';border-radius:' + d.radius + ';padding:' + d.pad + ';">'
        + '<div style="color:' + d.ink + ';font-weight:800;font-size:13px;">제목</div>'
        + '<div style="color:' + d.sub + ';font-size:11px;margin:4px 0 8px;">본문 글씨가 이렇게 보여요</div>'
        + '<span style="display:inline-block;background:' + d.accent + ';color:#fff;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;">버튼</span></div>';
      var name = document.createElement('div');
      name.textContent = d.label;
      name.style.cssText = 'font-weight:800;margin-top:8px;';
      var desc = document.createElement('div');
      desc.textContent = d.desc;
      desc.style.cssText = 'font-size:12px;opacity:.75;margin-top:2px;';
      b.appendChild(mock); b.appendChild(name); b.appendChild(desc);
      b.addEventListener('click', function () {
        set('design', d.value);
        grid.querySelectorAll('.ds-design-card').forEach(function (c) {
          c.style.borderColor = c.getAttribute('data-ds-val') === d.value ? d.accent : 'transparent';
        });
      });
      grid.appendChild(b);
    });
    dWrap.appendChild(grid);
    var dNote = document.createElement('div');
    dNote.className = 'ds-note';
    dNote.textContent = '미리보기 카드를 눌러 고르세요. 클로드형은 밝기 설정을 따라요.';
    dWrap.appendChild(dNote);
    box.appendChild(dWrap);

    // 조용한 시간
    var q = document.createElement('div');
    q.className = 'ds-group';
    var qlab = document.createElement('label');
    qlab.textContent = '조용한 시간 (밤 알림 멈춤)';
    q.appendChild(qlab);
    var qrow = document.createElement('div');
    qrow.style.cssText = 'display:flex;gap:8px;align-items:center;flex-wrap:wrap;';
    var onBtn = document.createElement('button');
    onBtn.type = 'button';
    onBtn.className = 'ds-seg';
    onBtn.style.cssText = 'padding:9px 12px;border-radius:10px;border:1.5px solid var(--border,#e6e2d8);background:var(--bg-subcard,#f3f1ea);font-weight:700;cursor:pointer;';
    onBtn.textContent = S.quietOn ? '켜짐' : '꺼짐';
    onBtn.addEventListener('click', function () {
      set('quietOn', !S.quietOn);
      onBtn.textContent = S.quietOn ? '켜짐' : '꺼짐';
      renderState();
    });
    qrow.appendChild(onBtn);
    var sIn = document.createElement('input');
    sIn.type = 'time'; sIn.value = S.quietStart; sIn.setAttribute('aria-label', '조용한 시간 시작');
    sIn.style.cssText = 'padding:8px;border-radius:10px;border:1.5px solid var(--border,#e6e2d8);background:var(--bg-subcard,#f3f1ea);';
    sIn.addEventListener('change', function () { set('quietStart', sIn.value || '22:00'); });
    var dash = document.createElement('span');
    dash.textContent = '~';
    var eIn = document.createElement('input');
    eIn.type = 'time'; eIn.value = S.quietEnd; eIn.setAttribute('aria-label', '조용한 시간 끝');
    eIn.style.cssText = sIn.style.cssText;
    eIn.addEventListener('change', function () { set('quietEnd', eIn.value || '07:00'); });
    qrow.appendChild(sIn); qrow.appendChild(dash); qrow.appendChild(eIn);
    q.appendChild(qrow);
    var qnote = document.createElement('div');
    qnote.className = 'ds-note';
    qnote.id = 'ds-quiet-state';
    q.appendChild(qnote);
    box.appendChild(q);
    renderState();
  }

  function renderState() {
    // 선택 표시 새로고침 (같은 그룹 버튼들)
    document.querySelectorAll('#ds-controls [data-ds-key]').forEach(function (b) {
      var k = b.getAttribute('data-ds-key');
      b.setAttribute('aria-pressed', String(String(S[k]) === b.getAttribute('data-ds-val')));
    });
    var st = document.getElementById('ds-quiet-state');
    if (st) {
      st.textContent = !S.quietOn ? '지금은 조용한 시간이 아니에요. (꺼져 있음)'
        : (isQuiet() ? '지금은 조용한 시간이에요. 앱 안 알림 팝업이 안 떠요.'
          : '조용한 시간은 ' + S.quietStart + '부터 ' + S.quietEnd + '까지예요. 지금은 아니에요.');
    }
    var saved = document.getElementById('ds-saved-note');
    if (saved) saved.textContent = '저장했어요.';
  }

  // 기존 밝기 버튼이 이 설정을 쓰게 (토글 시 밝게/어둡게로 저장)
  // theme-toggle.js보다 나중에 이 값을 다시 잡아요 (불러오는 순서가 달라도 이게 이겨요)
  function claimToggles() {
    window.toggleDashboardTheme = function () {
      var cur = resolveTheme();
      set('theme', cur === 'light' ? 'dark' : 'light');
    };
    window.toggleTheme = window.toggleDashboardTheme;
  }
  window.toggleDashboardTheme = function () {
    var cur = resolveTheme();
    set('theme', cur === 'light' ? 'dark' : 'light');
  };
  window.toggleTheme = window.toggleDashboardTheme;


  // 화면 설정을 바로 여는 단추 (홈에서 보이게)
  function openDisplaySettings() {
    var panel = document.getElementById('ds-collab-panel');
    if (panel) { panel.hidden = false; panel.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
    if (typeof window.switchTab === 'function') window.switchTab('tab-settings');
    setTimeout(function () {
      if (typeof window.switchSettingsSubTab === 'function') window.switchSettingsSubTab('personal');
      var box = document.getElementById('ds-controls');
      if (box) box.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 60);
  }
  function injectSettingsButton() {
    if (document.getElementById('ds-open-settings')) return;
    var anchor = document.getElementById('ds-home-edit-btn');
    if (!anchor || !anchor.parentNode) return;
    var b = document.createElement('button');
    b.type = 'button'; b.id = 'ds-open-settings'; b.className = 'btn-action';
    b.textContent = '화면 설정';
    b.setAttribute('aria-label', '글씨·배율·밝기·글꼴 설정 열기');
    b.addEventListener('click', openDisplaySettings);
    anchor.parentNode.insertBefore(b, anchor);
  }

  window.DS = {
    get: function () { return S; },
    set: set,
    apply: apply,
    isQuiet: isQuiet,
    renderControls: renderControls,
    open: openDisplaySettings
  };

  // 자동 밝기: 폰 설정이 바뀌면 따라감
  try {
    if (window.matchMedia) {
      window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
        if (S.theme === 'auto') apply();
      });
    }
  } catch (_) {}

  apply();
  wrapToasts();
  claimToggles();
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { renderControls(); injectSettingsButton(); wrapToasts(); claimToggles(); apply(); }, { once: true });
  } else {
    renderControls();
    injectSettingsButton();
  }
})();
