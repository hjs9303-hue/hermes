/* static/shared/app-design.js */
/* app-design.js — 공통 디자인 모듈 (261218-10163, 1단계 토큰 통합)
 * 밝기(기기·라이트·다크) · 스타일(형태) · 강조 색상 세 축을 한곳에서 정한다.
 * 모든 앱이 이 파일 하나를 불러 쓰고, 앱은 토큰(--ds-*)을 가져다 쓰기만 한다.
 * 저장: app_design_v2 {brightness, style, accent}
 * 옛 저장값(app_design_v1 20종, dt_theme/dt_mode)은 대응표로 자동 이전한다.
 * 밝기가 명시돼 있으면 스타일이 밝기를 뒤집지 않는다(라이트+어두운 종류 충돌 제거).
 * 기본(style=default)은 앱 고유 디자인을 그대로 둔다.
 */
(function(global){
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};
  var KEY = 'app_design_v1';          // 옛 20종 저장 키 (이전용으로만 읽는다)
  var KEY2 = 'app_design_v2';         // 새 3축 저장 키
  var MODE_KEY = 'dt_mode';           // 밝기 모듈과 공유하는 밝기 키
  var DT_KEY = 'dt_theme';            // 토스 모듈과 공유하는 키

  /* ---------- 스타일: 색이 아니라 형태가 실제로 다르다 ---------- */
  var STYLES = [
    {id:'default', name:'기본(앱 고유)', desc:'앱마다 원래 디자인'},
    {id:'toss', name:'토스형', desc:'넓은 여백·알약 버튼',
     r:20, btnR:999, gap:16, pad:22, padX:20, title:24, body:16, sub:13,
     border:'0', shadow:'0 2px 10px rgba(0,0,0,.07)', motion:180, weight:700, touch:48,
     light:{bg:'#F2F4F6',card:'#FFFFFF',ink:'#191F28',sub:'#4E5968',line:'#E5E8EB'},
     dark:{bg:'#17171C',card:'#202027',ink:'#F2F4F6',sub:'#B6BEC9',line:'#33333C'}},
    {id:'dashboard', name:'촘촘한 대시보드형', desc:'좁은 간격·작은 글자·테두리',
     r:4, btnR:4, gap:6, pad:8, padX:10, title:16, body:13, sub:11,
     border:'1px solid var(--ds-line)', shadow:'none', motion:120, weight:600, touch:36,
     light:{bg:'#FFFFFF',card:'#F7F8FA',ink:'#111827',sub:'#4B5563',line:'#E5E7EB'},
     dark:{bg:'#0F1115',card:'#171A21',ink:'#E8EAED',sub:'#A8B0BC',line:'#2A2F3A'}},
    {id:'paper', name:'종이 노트형', desc:'따뜻한 바탕·넉넉한 여백·큰 제목',
     r:18, btnR:18, gap:20, pad:26, padX:24, title:28, body:17, sub:14,
     border:'0', shadow:'0 1px 4px rgba(90,70,50,.10)', motion:200, weight:600, touch:46,
     light:{bg:'#FAF9F5',card:'#FFFFFF',ink:'#1F1E1D',sub:'#5F5B54',line:'#E8E2D8'},
     dark:{bg:'#1C1A17',card:'#262320',ink:'#F0EBE2',sub:'#B8B0A2',line:'#3A352E'}},
    {id:'glass', name:'유리형', desc:'반투명 카드·큰 모서리·깊은 그림자',
     r:28, btnR:999, gap:16, pad:20, padX:20, title:24, body:16, sub:13,
     border:'1px solid var(--ds-line)', shadow:'0 14px 36px rgba(0,0,0,.32)', motion:220, weight:700, touch:48, glass:true,
     light:{bg:'#E9EEF6',card:'rgba(255,255,255,.72)',ink:'#14213D',sub:'#44506B',line:'rgba(255,255,255,.65)'},
     dark:{bg:'#10131A',card:'rgba(30,36,48,.72)',ink:'#F5F7FA',sub:'#B4BCCB',line:'rgba(255,255,255,.18)'}},
    {id:'minimal', name:'최소형', desc:'색 최소·각진 모서리·그림자 없음',
     r:0, btnR:0, gap:24, pad:24, padX:24, title:22, body:16, sub:13,
     border:'0', shadow:'none', motion:100, weight:500, touch:44,
     light:{bg:'#FFFFFF',card:'#FFFFFF',ink:'#000000',sub:'#595959',line:'#E0E0E0'},
     dark:{bg:'#0E0E10',card:'#16161A',ink:'#F2F2F5',sub:'#A8A8B2',line:'#2A2A30'}},
    {id:'industrial', name:'각진 산업형', desc:'굵은 테두리·작은 모서리·빠른 움직임',
     r:0, btnR:0, gap:6, pad:10, padX:12, title:20, body:14, sub:12,
     border:'3px solid var(--ds-line)', shadow:'none', motion:80, weight:900, touch:42,
     light:{bg:'#F5F7FA',card:'#FFFFFF',ink:'#111827',sub:'#4B5563',line:'#9AA5B5'},
     dark:{bg:'#101216',card:'#1A1D24',ink:'#EDF1F7',sub:'#A9B4C4',line:'#4A5568'}},
    {id:'large', name:'큰 글자형', desc:'큰 글자·큰 버튼·넓은 간격',
     r:20, btnR:20, gap:20, pad:24, padX:22, title:32, body:20, sub:17,
     border:'0', shadow:'0 2px 10px rgba(0,0,0,.09)', motion:160, weight:800, touch:56,
     light:{bg:'#FFFFFF',card:'#F7F8FA',ink:'#14181F',sub:'#3F4A5A',line:'#DFE4EA'},
     dark:{bg:'#121317',card:'#1D1F26',ink:'#F5F7FA',sub:'#C0C8D4',line:'#333845'}},
    {id:'photo', name:'사진 몰입형', desc:'큰 카드·알약 버튼·깊은 그림자',
     r:24, btnR:999, gap:16, pad:20, padX:20, title:26, body:16, sub:13,
     border:'0', shadow:'0 16px 40px rgba(0,0,0,.34)', motion:240, weight:800, touch:50,
     light:{bg:'#F6F6F8',card:'#FFFFFF',ink:'#141414',sub:'#555555',line:'#E6E6EA'},
     dark:{bg:'#0B0B0F',card:'#1B1B22',ink:'#FFFFFF',sub:'#B8B8C2',line:'#2C2C36'}},
    {id:'terminal', name:'터미널형', desc:'고정폭 글자·좁은 간격·테두리',
     r:0, btnR:0, gap:6, pad:10, padX:12, title:18, body:13, sub:11,
     border:'1px solid var(--ds-line)', shadow:'none', motion:60, weight:700, touch:38, mono:true,
     light:{bg:'#F4F6F4',card:'#FFFFFF',ink:'#14201A',sub:'#44554C',line:'#C9D4CC'},
     dark:{bg:'#0C1210',card:'#141D19',ink:'#D8F3E3',sub:'#9DB8AA',line:'#2C3E35'}},
    /* 261222-UI-DESIGNMD1: awesome-design-md 프리셋 (claude/linear.app/vercel DESIGN.md 토큰) */
    {id:'claude', name:'클로드형', desc:'따뜻한 크림 바탕·코랄 강조', accent:'clay',
     r:14, btnR:12, gap:16, pad:20, padX:18, title:24, body:16, sub:13,
     border:'1px solid var(--ds-line)', shadow:'0 1px 4px rgba(90,70,50,.10)', motion:180, weight:600, touch:46,
     light:{bg:'#FAF9F5',card:'#FFFFFF',ink:'#141413',sub:'#6C6A64',line:'#E6DFD8'},
     dark:{bg:'#181715',card:'#252320',ink:'#FAF9F5',sub:'#A09D96',line:'#3A362F'}},
    {id:'linear', name:'리니어형', desc:'차분한 보라·촘촘한 간격', accent:'indigo',
     r:10, btnR:8, gap:12, pad:16, padX:14, title:20, body:15, sub:12,
     border:'1px solid var(--ds-line)', shadow:'0 1px 2px rgba(0,0,0,.05)', motion:140, weight:600, touch:42,
     light:{bg:'#F5F6F6',card:'#FFFFFF',ink:'#000000',sub:'#62666D',line:'#E4E5E7'},
     dark:{bg:'#0F1011',card:'#141516',ink:'#F7F8F8',sub:'#8A8F98',line:'#23252A'}},
    {id:'vercel', name:'버셀형', desc:'흑백 바탕·파란 링크', accent:'blue',
     r:12, btnR:999, gap:14, pad:18, padX:16, title:22, body:15, sub:13,
     border:'1px solid var(--ds-line)', shadow:'0 1px 2px rgba(0,0,0,.04)', motion:140, weight:600, touch:44,
     light:{bg:'#FAFAFA',card:'#FFFFFF',ink:'#171717',sub:'#4D4D4D',line:'#EBEBEB'},
     dark:{bg:'#0A0A0A',card:'#171717',ink:'#EDEDED',sub:'#A1A1A1',line:'#2E2E2E'}}
  ];
  var STYLE_BY_ID = {};
  for (var i=0;i<STYLES.length;i++) STYLE_BY_ID[STYLES[i].id] = STYLES[i];

  /* ---------- 강조 색상: 소수만, 어두운 화면용 밝은 짝 포함 ---------- */
  var ACCENTS = [
    {id:'blue',   name:'파랑', pt:'#1B64DA', onPt:'#FFFFFF', ptDark:'#6FA8FF', onPtDark:'#0B1220'},
    {id:'green',  name:'초록', pt:'#007A33', onPt:'#FFFFFF', ptDark:'#2ED573', onPtDark:'#06130B'},
    {id:'yellow', name:'노랑', pt:'#FEE500', onPt:'#3C1E1E', ptDark:'#FEE500', onPtDark:'#3C1E1E'},
    {id:'red',    name:'빨강', pt:'#D8232A', onPt:'#FFFFFF', ptDark:'#FF6B6B', onPtDark:'#1A0505'},
    {id:'purple', name:'보라', pt:'#6D4BD8', onPt:'#FFFFFF', ptDark:'#B79CFF', onPtDark:'#150B2E'},
    {id:'orange', name:'주황', pt:'#B84A00', onPt:'#FFFFFF', ptDark:'#FF9F43', onPtDark:'#1F0E00'},
    {id:'teal',   name:'청록', pt:'#0E7C86', onPt:'#FFFFFF', ptDark:'#3FD0C9', onPtDark:'#03201F'},
    {id:'clay',   name:'흙빛', pt:'#B5542F', onPt:'#FFFFFF', ptDark:'#E08A63', onPtDark:'#220E05'},
    {id:'black',  name:'검정', pt:'#191F28', onPt:'#FFFFFF', ptDark:'#F2F4F6', onPtDark:'#17171C'},
    {id:'indigo', name:'남보라', pt:'#5E6AD2', onPt:'#FFFFFF', ptDark:'#828FFF', onPtDark:'#0B0D1A'}
  ];
  var ACCENT_BY_ID = {};
  for (var j=0;j<ACCENTS.length;j++) ACCENT_BY_ID[ACCENTS[j].id] = ACCENTS[j];

  /* ---------- 옛 20종 대응표: 이름은 스타일+강조색으로 접는다 ---------- */
  var LEGACY_MAP = {
    0:{style:'default', accent:'blue'},
    1:{style:'toss', accent:'blue'},        // 토스형
    2:{style:'dashboard', accent:'red'},    // 메리츠형
    3:{style:'paper', accent:'clay'},       // 클로드형
    4:{style:'minimal', accent:'blue', dark:true},   // 어두운형
    5:{style:'dashboard', accent:'blue'},   // 밝은형
    6:{style:'glass', accent:'purple', dark:true},   // 유리형
    7:{style:'minimal', accent:'black'},    // 최소형
    8:{style:'toss', accent:'blue'},        // 애플형
    9:{style:'toss', accent:'blue'},        // 삼성형
    10:{style:'dashboard', accent:'green'}, // 네이버형
    11:{style:'toss', accent:'yellow'},     // 카카오형
    12:{style:'photo', accent:'green', dark:true},   // 스포티파이형
    13:{style:'dashboard', accent:'red'},   // 유튜브형
    14:{style:'paper', accent:'black'},     // 노션형
    15:{style:'terminal', accent:'purple', dark:true}, // 옵시디언형
    16:{style:'photo', accent:'red'},       // 에어비앤비형
    17:{style:'toss', accent:'orange'},     // 당근형
    18:{style:'large', accent:'teal'},      // 배민형
    19:{style:'industrial', accent:'blue'}, // 은행형
    20:{style:'terminal', accent:'teal', dark:true}  // 게임형
  };
  var LEGACY_NAMES = ['기본(앱 고유)','토스형','메리츠형','클로드형','어두운형','밝은형','유리형','최소형','애플형','삼성형','네이버형','카카오형','스포티파이형','유튜브형','노션형','옵시디언형','에어비앤비형','당근형','배민형','은행형','게임형'];

  function lsGet(k){ try { return localStorage.getItem(k); } catch(e){ return null; } }
  function lsSet(k,v){ try { localStorage.setItem(k, String(v)); } catch(e){} }

  function normalize(s){
    s = s || {};
    return {
      brightness: (s.brightness==='light'||s.brightness==='dark') ? s.brightness : 'auto',
      style: STYLE_BY_ID[s.style] ? s.style : 'default',
      accent: ACCENT_BY_ID[s.accent] ? s.accent : 'blue'
    };
  }

  /* 옛 저장값에서 새 3축으로 이전. 명시된 밝기(dt_mode)가 옛 어두운 종류보다 우선한다. */
  function migrate(){
    var raw = lsGet(KEY2);
    if (raw) { try { return normalize(JSON.parse(raw)); } catch(e){} }
    var legacyId = Number(lsGet(KEY) || 0);
    var mapped = LEGACY_MAP[legacyId] || LEGACY_MAP[0];
    var mode = lsGet(MODE_KEY);
    var brightness = (mode==='light'||mode==='dark') ? mode
      : (mapped.dark ? 'dark' : 'auto');
    var style = mapped.style;
    if (legacyId === 0 && lsGet(DT_KEY) === 'toss') style = 'toss';
    var state = normalize({brightness:brightness, style:style, accent:mapped.accent});
    lsSet(KEY2, JSON.stringify(state));
    return state;
  }

  function getState(){ return migrate(); }
  function saveState(state){
    var s = normalize(state);
    lsSet(KEY2, JSON.stringify(s));
    lsSet(MODE_KEY, s.brightness);                    // 밝기 모듈과 같은 값 공유
    lsSet(DT_KEY, s.style==='toss' ? 'toss' : 'default');
    return s;
  }

  function systemDark(){
    try { return !!(global.matchMedia && global.matchMedia('(prefers-color-scheme: dark)').matches); }
    catch(e){ return false; }
  }
  function resolveBrightness(state, sysDark){
    if (state.brightness==='light' || state.brightness==='dark') return state.brightness;
    return sysDark ? 'dark' : 'light';
  }

  function tokensFor(state, sysDark){
    var s = normalize(state);
    var mode = resolveBrightness(s, sysDark);
    var st = STYLE_BY_ID[s.style];
    if (!st || s.style==='default') return {mode:mode, style:'default', vars:{}};
    var pal = mode==='dark' ? st.dark : st.light;
    var ac = ACCENT_BY_ID[s.accent];
    return { mode:mode, style:s.style, vars:{
      '--ds-bg':pal.bg, '--ds-card':pal.card, '--ds-ink':pal.ink, '--ds-sub':pal.sub,
      '--ds-line':pal.line,
      '--ds-point': mode==='dark' ? ac.ptDark : ac.pt,
      '--ds-on-point': mode==='dark' ? ac.onPtDark : ac.onPt,
      '--ds-radius':st.r+'px', '--ds-btn-radius':st.btnR+'px',
      '--ds-title-px':st.title+'px', '--ds-body-px':st.body+'px', '--ds-sub-px':st.sub+'px',
      '--ds-pad-x':st.padX+'px', '--ds-pad-card':st.pad+'px', '--ds-gap':st.gap+'px',
      '--ds-shadow':st.shadow, '--ds-border':st.border,
      '--ds-motion':st.motion+'ms', '--ds-weight':String(st.weight),
      '--ds-touch':st.touch+'px',
      '--ds-font': st.mono ? 'ui-monospace,SFMono-Regular,Menlo,Consolas,monospace'
                           : 'Pretendard,"Apple SD Gothic Neo","Noto Sans KR",sans-serif'
    }};
  }

  var DS_VARS = ['--ds-bg','--ds-card','--ds-ink','--ds-sub','--ds-line','--ds-point','--ds-on-point',
    '--ds-radius','--ds-btn-radius','--ds-title-px','--ds-body-px','--ds-sub-px','--ds-pad-x',
    '--ds-pad-card','--ds-gap','--ds-shadow','--ds-border','--ds-motion','--ds-weight','--ds-touch','--ds-font'];

  function applyState(state, root){
    var s = normalize(state || getState());
    var el = root || document.documentElement;
    var t = tokensFor(s, systemDark());
    for (var i=0;i<DS_VARS.length;i++) el.style.removeProperty(DS_VARS[i]);
    for (var k in t.vars) { if (Object.prototype.hasOwnProperty.call(t.vars,k)) el.style.setProperty(k, t.vars[k]); }
    el.setAttribute('data-ds-brightness', s.brightness);
    el.setAttribute('data-ds-mode', t.mode);
    el.setAttribute('data-dt-mode', t.mode);          // 토스 CSS와 같은 밝기
    el.setAttribute('data-dt', s.style==='toss' ? 'toss' : 'default');
    if (s.style==='default') el.removeAttribute('data-ds-style');
    else el.setAttribute('data-ds-style', s.style);
    el.setAttribute('data-ds-accent', s.accent);
    /* 옛 숫자 data-design은 앱 고유 값(claude/light/dark 등)과 충돌해 더 이상 쓰지 않는다 */
    var dd = el.getAttribute('data-design');
    if (dd !== null && /^[0-9]+$/.test(dd)) el.removeAttribute('data-design');
    try { el.style.colorScheme = t.mode; } catch(e){}
    try {
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta && t.vars['--ds-bg']) meta.setAttribute('content', t.vars['--ds-bg']);
    } catch(e){}
    return {state:s, mode:t.mode};
  }

  function setState(patch){
    var cur = getState();
    var next = normalize({
      brightness: patch && patch.brightness !== undefined ? patch.brightness : cur.brightness,
      style: patch && patch.style !== undefined ? patch.style : cur.style,
      accent: patch && patch.accent !== undefined ? patch.accent : cur.accent
    });
    saveState(next);
    applyState(next);
    dsRefresh();
    return next;
  }

  /* ---------- 옛 API 호환 (20종 id) ---------- */
  function list(){
    return LEGACY_NAMES.map(function(name, id){ return {id:id, name:name}; });
  }
  function get(){ return Number(lsGet(KEY) || 0); }
  function apply(id, root){
    if (id === undefined || id === null) return applyState(getState(), root);
    var mapped = LEGACY_MAP[Number(id)] || LEGACY_MAP[0];
    var cur = getState();
    return applyState({brightness:cur.brightness, style:mapped.style, accent:mapped.accent}, root);
  }
  function set(id){
    var n = Number(id) || 0;
    var mapped = LEGACY_MAP[n] || LEGACY_MAP[0];
    lsSet(KEY, String(n));
    var cur = getState();
    /* 명시된 밝기는 유지한다. 옛 어두운 종류를 골라도 라이트 설정이 이긴다. */
    setState({brightness:cur.brightness, style:mapped.style, accent:mapped.accent});
    return n;
  }
  function vars(t){
    if (!t || !t.id) return {};
    var mapped = LEGACY_MAP[t.id] || LEGACY_MAP[0];
    return tokensFor({brightness:getState().brightness, style:mapped.style, accent:mapped.accent}, systemDark()).vars;
  }

  /* ---------- 토큰을 화면 공통 요소에 입히는 CSS ---------- */
  var STYLE_ID = 'ds-theme-style';
  function ensureStyle(){
    if (document.getElementById(STYLE_ID)) return;
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = [
      'html[data-ds-style]{--bg:var(--ds-bg);--bg2:var(--ds-card);--card:var(--ds-card);--card2:var(--ds-card);--ink:var(--ds-ink);--ink2:var(--ds-sub);--txt:var(--ds-ink);--text:var(--ds-ink);--fg:var(--ds-ink);--line:var(--ds-line);--accent:var(--ds-point);--radius:var(--ds-radius);}',
      'html[data-ds-style] body{background:var(--ds-bg);color:var(--ds-ink);font-family:var(--ds-font);font-size:var(--ds-body-px);line-height:1.5;}',
      'html[data-ds-style] h1{font-size:var(--ds-title-px);font-weight:var(--ds-weight);line-height:1.25;}',
      'html[data-ds-style] h2{font-size:calc(var(--ds-title-px) - 4px);font-weight:var(--ds-weight);line-height:1.25;}',
      'html[data-ds-style] .card,html[data-ds-style] .ds-card,html[data-ds-style] section.card{background:var(--ds-card);color:var(--ds-ink);border:var(--ds-border);border-radius:var(--ds-radius);box-shadow:var(--ds-shadow);padding:var(--ds-pad-card);}',
      'html[data-ds-style="glass"] .card,html[data-ds-style="glass"] .ds-card{backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);}',
      'html[data-ds-style] button,html[data-ds-style] .btn{border-radius:var(--ds-btn-radius);min-height:var(--ds-touch);transition:transform var(--ds-motion) ease-out,opacity var(--ds-motion) ease-out;}',
      'html[data-ds-style] button,html[data-ds-style] .btn{padding:calc(var(--ds-gap) * .55) var(--ds-pad-x);font-size:var(--ds-body-px);font-weight:var(--ds-weight);}',
      'html[data-ds-style] input,html[data-ds-style] select,html[data-ds-style] textarea{border-radius:var(--ds-btn-radius);min-height:var(--ds-touch);padding:calc(var(--ds-gap) * .5) var(--ds-pad-x);font-size:var(--ds-body-px);font-family:var(--ds-font);}',
      'html[data-ds-style] .chip,html[data-ds-style] .tag,html[data-ds-style] .badge{border-radius:var(--ds-btn-radius);padding:calc(var(--ds-gap) * .35) calc(var(--ds-pad-x) * .7);font-size:var(--ds-sub-px);}',
      'html[data-ds-style] main,html[data-ds-style] .wrap,html[data-ds-style] .container{gap:var(--ds-gap);}',
      'html[data-ds-style] .btn-primary,html[data-ds-style] button.primary{background:var(--ds-point);color:var(--ds-on-point);}',
      'html[data-ds-style] nav,html[data-ds-style] .tabbar,html[data-ds-style] .tabs{border-radius:var(--ds-radius);gap:var(--ds-gap);}',
      'html[data-ds-style] .muted,html[data-ds-style] .sub,html[data-ds-style] small{color:var(--ds-sub);font-size:var(--ds-sub-px);}',
      '@media (prefers-reduced-motion: reduce){html[data-ds-style] *{transition-duration:0ms !important;}}'
    ].join('\n');
    (document.head||document.documentElement).appendChild(st);
  }

  function init(){
    var state = saveState(getState());
    ensureStyle();
    applyState(state);
    if (!global.__dsStorageHooked){
      global.__dsStorageHooked = true;
      global.addEventListener('storage', function(ev){
        if (!ev) return;
        if (ev.key === KEY2) { applyState(getState()); dsRefresh(); }
        else if (ev.key === MODE_KEY) {
          /* 밝기 모듈에서 바꾼 밝기를 3축 상태에 반영한다 */
          var m = ev.newValue;
          var cur = getState();
          if ((m==='light'||m==='dark'||m==='auto') && cur.brightness !== m) {
            cur.brightness = m; lsSet(KEY2, JSON.stringify(normalize(cur)));
          }
          applyState(getState()); dsRefresh();
        }
        else if (ev.key === KEY) { set(Number(ev.newValue||0)); }
      });
      try {
        var mq = global.matchMedia('(prefers-color-scheme: dark)');
        var onMq = function(){ if (getState().brightness==='auto') applyState(getState()); };
        if (mq.addEventListener) mq.addEventListener('change', onMq);
        else if (mq.addListener) mq.addListener(onMq);
      } catch(e){}
    }
    return state;
  }

  /* ---------- 설정 시트: 밝기 · 스타일 · 강조 색상 ---------- */
  var DSUI = { scrim:null, sheet:null, fab:null, lastFocus:null };
  function dsEl(tag, cls, html){
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }
  function dsStyle(){
    if (document.getElementById('ds-sheet-style')) return;
    var st = document.createElement('style');
    st.id = 'ds-sheet-style';
    st.textContent = [
      '.ds-fab{position:fixed;right:12px;bottom:calc(92px + env(safe-area-inset-bottom,0px));width:42px;height:42px;border-radius:50%;border:1px solid rgba(0,0,0,.10);background:#fff;color:#333;box-shadow:0 6px 18px rgba(17,24,39,.14);display:flex;align-items:center;justify-content:center;z-index:9000;cursor:pointer;opacity:.78;padding:0;-webkit-appearance:none;appearance:none}',
      '.ds-fab:active{-webkit-transform:scale(.94)}',
      '.ds-fab svg{width:22px;height:22px;display:block}',
      '.ds-scrim{position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:9998;opacity:0;pointer-events:none;transition:opacity .18s}',
      '.ds-scrim.on{opacity:1;pointer-events:auto}',
      '.ds-sheet{position:fixed;left:0;right:0;bottom:0;z-index:9999;background:#fff;color:#191F28;border-radius:18px 18px 0 0;padding:10px 14px calc(16px + env(safe-area-inset-bottom,0px));max-height:82vh;overflow:auto;transform:translateY(102%);transition:transform .22s;box-shadow:0 -8px 30px rgba(0,0,0,.18)}',
      '.ds-sheet.on{transform:translateY(0)}',
      '.ds-sheet h2{margin:6px 0 2px;font-size:16px}',
      '.ds-sheet h3{margin:14px 0 6px;font-size:13px;color:#4E5968}',
      '.ds-sheet p.ds-lead{margin:0 0 4px;font-size:12.5px;color:#4E5968}',
      '.ds-seg{display:flex;gap:6px}',
      '.ds-seg button{flex:1;padding:10px;border:1.5px solid rgba(0,0,0,.12);border-radius:999px;background:#fff;color:#191F28;cursor:pointer;font-size:13.5px;min-height:44px}',
      '.ds-seg button.on{border-color:#3182F6;font-weight:700;box-shadow:0 0 0 2px rgba(49,130,246,.18)}',
      '.ds-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}',
      '.ds-opt{display:flex;flex-direction:column;gap:3px;align-items:flex-start;text-align:left;padding:10px 12px;border:1.5px solid rgba(0,0,0,.12);border-radius:12px;background:#fff;color:#191F28;cursor:pointer;font-size:13.5px;line-height:1.25;min-height:44px}',
      '.ds-opt small{font-size:11.5px;color:#6B7280}',
      '.ds-opt.on{border-color:#3182F6;box-shadow:0 0 0 2px rgba(49,130,246,.18)}',
      '.ds-swatches{display:flex;gap:8px;flex-wrap:wrap}',
      '.ds-swatch{width:40px;height:40px;border-radius:50%;border:2px solid rgba(0,0,0,.14);cursor:pointer;padding:0}',
      '.ds-swatch.on{box-shadow:0 0 0 3px rgba(49,130,246,.45)}',
      '.ds-close{margin-top:14px;width:100%;padding:12px;border:0;border-radius:12px;background:#F2F4F6;color:#333;font-size:14px;cursor:pointer;min-height:44px}'
    ].join('\n');
    (document.head||document.documentElement).appendChild(st);
  }
  function dsRefresh(){
    if (!DSUI.sheet) return;
    var cur = getState();
    var bs = DSUI.sheet.querySelectorAll('[data-ds-brightness],[data-ds-style-opt],[data-ds-accent-opt]');
    for (var i=0;i<bs.length;i++){
      var on = false;
      if (bs[i].hasAttribute('data-ds-brightness')) on = bs[i].getAttribute('data-ds-brightness') === cur.brightness;
      else if (bs[i].hasAttribute('data-ds-style-opt')) on = bs[i].getAttribute('data-ds-style-opt') === cur.style;
      else if (bs[i].hasAttribute('data-ds-accent-opt')) on = bs[i].getAttribute('data-ds-accent-opt') === cur.accent;
      bs[i].classList.toggle('on', on);
      bs[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }
  function dsBuild(){
    if (DSUI.sheet) return;
    dsStyle();
    var scrim = dsEl('div','ds-scrim');
    var sheet = dsEl('div','ds-sheet');
    sheet.setAttribute('role','dialog');
    sheet.setAttribute('aria-modal','true');
    sheet.setAttribute('aria-label','디자인 설정');
    var html = '<h2>디자인</h2><p class="ds-lead">밝기, 스타일, 강조 색상을 따로 고르면 이 기기의 모든 앱에 함께 적용돼요.</p>';
    html += '<h3>밝기</h3><div class="ds-seg">'
      + '<button type="button" data-ds-brightness="auto">기기 설정</button>'
      + '<button type="button" data-ds-brightness="light">라이트</button>'
      + '<button type="button" data-ds-brightness="dark">다크</button></div>';
    html += '<h3>스타일</h3><div class="ds-grid">';
    for (var i=0;i<STYLES.length;i++){
      html += '<button type="button" class="ds-opt" data-ds-style-opt="'+STYLES[i].id+'"><span>'+STYLES[i].name+'</span><small>'+STYLES[i].desc+'</small></button>';
    }
    html += '</div><h3>강조 색상</h3><div class="ds-swatches">';
    for (var j=0;j<ACCENTS.length;j++){
      html += '<button type="button" class="ds-swatch" data-ds-accent-opt="'+ACCENTS[j].id+'" title="'+ACCENTS[j].name+'" aria-label="강조 색상 '+ACCENTS[j].name+'" style="background:'+ACCENTS[j].pt+'"></button>';
    }
    html += '</div><button type="button" class="ds-close" data-ds-close="1">닫기</button>';
    sheet.innerHTML = html;
    sheet.addEventListener('click', function(ev){
      var b = ev.target.closest ? ev.target.closest('[data-ds-brightness],[data-ds-style-opt],[data-ds-accent-opt],[data-ds-close]') : null;
      if (!b) return;
      if (b.hasAttribute('data-ds-brightness')) setState({brightness:b.getAttribute('data-ds-brightness')});
      else if (b.hasAttribute('data-ds-style-opt')) { var _sid=b.getAttribute('data-ds-style-opt'); var _st=STYLE_BY_ID[_sid]; setState(_st && _st.accent ? {style:_sid, accent:_st.accent} : {style:_sid}); }
      else if (b.hasAttribute('data-ds-accent-opt')) setState({accent:b.getAttribute('data-ds-accent-opt')});
      else dsClose();
    });
    scrim.addEventListener('click', dsClose);
    document.body.appendChild(scrim);
    document.body.appendChild(sheet);
    DSUI.scrim = scrim; DSUI.sheet = sheet;
    dsRefresh();
  }
  function dsOpen(){
    dsBuild();
    DSUI.lastFocus = document.activeElement;
    DSUI.scrim.classList.add('on');
    DSUI.sheet.classList.add('on');
    dsRefresh();
    document.addEventListener('keydown', dsKey);
  }
  function dsClose(){
    if (!DSUI.sheet) return;
    DSUI.scrim.classList.remove('on');
    DSUI.sheet.classList.remove('on');
    document.removeEventListener('keydown', dsKey);
    if (DSUI.lastFocus && DSUI.lastFocus.focus) { try { DSUI.lastFocus.focus({preventScroll:true}); } catch(e){} }
  }
  function dsKey(e){ if (e.key === 'Escape' && DSUI.sheet && DSUI.sheet.classList.contains('on')) dsClose(); }

  function mountFab(){
    if (DSUI.fab) return;
    if (document.documentElement.hasAttribute('data-ds-nofab')) return;
    if (document.querySelector('.ds-fab')) return;
    dsStyle();
    var b = dsEl('button','ds-fab');
    b.type = 'button';
    b.setAttribute('aria-label','디자인 설정');
    b.title = '디자인';
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.5"/></svg>';
    b.addEventListener('click', dsOpen);
    document.body.appendChild(b);
    DSUI.fab = b;
    try { dsAvoidPwa(); } catch(e){}
  }
  function dsAvoidPwa(){
    if (!DSUI.fab) return;
    var pc = document.getElementById('pwa-card');
    var add = !!(pc && pc.classList.contains('on'));
    var h = add ? (pc.offsetHeight || 0) : 0;
    DSUI.fab.style.bottom = (h ? (h + 18) : 92) + 'px';
    DSUI.fab.style.zIndex = h ? '2147483001' : '9000';
  }
  function dsPwaWatch(){
    try { dsAvoidPwa(); } catch(e){}
    if (window.__dsPwaObs || !window.MutationObserver) return;
    window.__dsPwaObs = true;
    var mo = new MutationObserver(function(){ try { dsAvoidPwa(); } catch(e){} });
    mo.observe(document.body, { childList:true, subtree:true, attributes:true, attributeFilter:['class','style'] });
    window.addEventListener('resize', function(){ try { dsAvoidPwa(); } catch(e){} });
  }
  function bootMount(){
    function go(){ try { mountFab(); dsPwaWatch(); } catch(e){} }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go);
    else go();
  }
  bootMount();

  AppShared.design = {
    unified: true, version: '2.0.0',
    KEY: KEY, KEY2: KEY2,
    STYLES: STYLES, ACCENTS: ACCENTS, LEGACY_MAP: LEGACY_MAP,
    list: list, get: get, set: set, apply: apply, init: init, vars: vars,
    getState: getState, setState: setState, applyState: applyState,
    tokensFor: tokensFor, resolveBrightness: resolveBrightness,
    openSheet: dsOpen, closeSheet: dsClose, mountFab: mountFab
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function(){ try{ init(); }catch(e){} });
  else { try { init(); } catch(e){} }
})(window);

;
/* static/shared/design-theme.js */
/* ============================================================
   261217-DS01 · 공통 디자인 테마 모듈
   - 설정: AppShared.design.openSheet() / set('toss'|'default')
   - 저장: localStorage 'dt_theme', 'dt_mode'  (같은 주소의 모든 앱이 함께 쓴다)
   - 즉시 전환: html[data-dt], html[data-dt-mode] 만 바꾼다. 새로고침해도 유지.
   - iframe(투자·뉴스 앱 창) 안쪽까지 storage 이벤트 + 직접 호출로 전파.
   ============================================================ */
(function (global) {
  'use strict';
  /* 261217-DS03(keyring1)의 app-design.js 와 같은 페이지에 실릴 수 있어,
     두 번 실려도 한 번만 돌고, 그쪽 AppShared.design 은 건드리지 않는다. */
  if (global.__dtThemeLoaded) return;
  global.__dtThemeLoaded = true;
  var AppShared = global.AppShared = global.AppShared || {};
  var KEY = 'dt_theme', MODE_KEY = 'dt_mode';
  var NAME = 'toss', FALLBACK = 'default';
  /* 261222-UI-DESIGNMD1: awesome-design-md 프리셋 3종(기본 웜아이보리 유지, 선택 시에만 적용) */
  var PRESETS = ['toss', 'claude', 'linear', 'vercel'];
  var PRESET_BG = { toss:['#F2F4F6','#17171C'], claude:['#FAF9F5','#181715'], linear:['#F5F6F6','#0F1011'], vercel:['#FAFAFA','#0A0A0A'] };
  var root = document.documentElement;

  function lsGet(k, d) {
    try { var v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; }
  }
  function lsSet(k, v) {
    try { localStorage.setItem(k, String(v)); return true; } catch (e) { return false; }
  }
  function param(name) {
    try {
      var m = new RegExp('[?&]' + name + '=([^&#]*)').exec(global.location.search || '');
      return m ? decodeURIComponent(m[1]) : null;
    } catch (e) { return null; }
  }

  /* --- 지금 화면이 어두운지: 앱마다 다르게 표시하므로 아는 표시를 모두 본다 --- */
  function appSaysDark() {
    var h = root, b = document.body;
    if (h.getAttribute('data-theme') === 'dark') return true;
    if (h.getAttribute('data-ds-theme') === 'dark') return true;
    if (h.getAttribute('data-design') === 'dark') return true;
    if (b) {
      if (b.getAttribute('data-design') === 'dark') return true;
      if (b.getAttribute('data-theme') === 'dark') return true;
      if (b.classList.contains('light')) return false;
      if (b.classList.contains('dark')) return true;
    }
    return null;
  }
  function systemDark() {
    try { return !!(global.matchMedia && global.matchMedia('(prefers-color-scheme: dark)').matches); }
    catch (e) { return false; }
  }
  function resolveMode() {
    var m = lsGet(MODE_KEY, 'auto');
    if (m === 'light' || m === 'dark') return m;
    var said = appSaysDark();
    if (said !== null) return said ? 'dark' : 'light';
    return systemDark() ? 'dark' : 'light';
  }

  function current() {
    var v = lsGet(KEY, FALLBACK);
    return PRESETS.indexOf(v) >= 0 ? v : FALLBACK;
  }

  function apply() {
    var name = current();
    var mode = resolveMode();
    root.setAttribute('data-dt', name);
    root.setAttribute('data-dt-mode', mode);
    // 브라우저 UI 색(아이폰 상태바)도 배경에 맞춘다
    try {
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta && PRESET_BG[name]) meta.setAttribute('content', PRESET_BG[name][mode === 'dark' ? 1 : 0]);
    } catch (e) {}
    try {
      global.dispatchEvent(new CustomEvent('dt:change', { detail: { theme: name, mode: mode } }));
    } catch (e) {}
    return { theme: name, mode: mode };
  }

  function syncFrames() {
    try {
      for (var i = 0; i < global.frames.length; i++) {
        var w = global.frames[i];
        try {
          if (w.AppShared && w.AppShared.design && w.AppShared.design.apply) w.AppShared.design.apply();
          else if (w.document && w.document.documentElement) {
            w.document.documentElement.setAttribute('data-dt', current());
            w.document.documentElement.setAttribute('data-dt-mode', resolveMode());
          }
        } catch (e) { /* 다른 주소 프레임은 건드리지 않는다 */ }
      }
    } catch (e) {}
  }

  function set(name, mode) {
    var v = (PRESETS.indexOf(name) >= 0) ? name : FALLBACK;
    lsSet(KEY, v);
    if (mode) lsSet(MODE_KEY, (mode === 'light' || mode === 'dark') ? mode : 'auto');
    var out = apply();
    syncFrames();
    return out;
  }
  function setMode(m) { return set(current(), m); }

  /* --- 설정 시트 --- */
  var ui = { scrim: null, sheet: null, fab: null, lastFocus: null };

  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function refreshUI() {
    if (!ui.sheet) return;
    var t = current(), m = lsGet(MODE_KEY, 'auto');
    var btn = ui.sheet.querySelectorAll('[data-dt-theme]');
    for (var i = 0; i < btn.length; i++) {
      btn[i].setAttribute('aria-pressed', btn[i].getAttribute('data-dt-theme') === t ? 'true' : 'false');
    }
    var mb = ui.sheet.querySelectorAll('[data-dt-mode]');
    for (var j = 0; j < mb.length; j++) {
      mb[j].setAttribute('aria-pressed', mb[j].getAttribute('data-dt-mode') === m ? 'true' : 'false');
    }
  }

  function buildSheet() {
    if (ui.sheet) return;
    var scrim = el('div', 'dt-scrim');
    var sheet = el('div', 'dt-sheet');
    sheet.setAttribute('role', 'dialog');
    sheet.setAttribute('aria-modal', 'true');
    sheet.setAttribute('aria-label', '디자인 테마 설정');
    sheet.innerHTML =
      '<div class="dt-sheet-grip"></div>' +
      '<h2>디자인 테마</h2>' +
      '<p class="dt-sheet-lead">화면 분위기를 고르면 이 기기의 모든 앱에 함께 적용돼요.</p>' +
      '<div class="dt-field-label">디자인</div>' +
      '<div class="dt-opts">' +
      '  <button class="dt-opt" data-dt-theme="default" aria-pressed="false">기본<small>지금까지 쓰던 디자인</small></button>' +
      '  <button class="dt-opt" data-dt-theme="toss" aria-pressed="false">토스<small>카드·여백·숫자 강조</small></button>' +
      '  <button class="dt-opt" data-dt-theme="claude" aria-pressed="false">클로드<small>따뜻한 크림·코랄</small></button>' +
      '  <button class="dt-opt" data-dt-theme="linear" aria-pressed="false">리니어<small>차분한 보라·촘촘</small></button>' +
      '  <button class="dt-opt" data-dt-theme="vercel" aria-pressed="false">버셀<small>흑백·파란 링크</small></button>' +
      '</div>' +
      '<div class="dt-field-label">밝기</div>' +
      '<div class="dt-seg">' +
      '  <button data-dt-mode="auto" aria-pressed="false">기기 설정</button>' +
      '  <button data-dt-mode="light" aria-pressed="false">라이트</button>' +
      '  <button data-dt-mode="dark" aria-pressed="false">다크</button>' +
      '</div>' +
      '<p class="dt-sheet-note">바로 적용되고, 앱을 닫았다 열어도 그대로 남아요. 기본을 고르면 원래 디자인으로 돌아갑니다.</p>' +
      '<button class="dt-btn dt-btn--ghost dt-sheet-close" data-dt-close="1">닫기</button>';

    sheet.addEventListener('click', function (ev) {
      var t = ev.target.closest ? ev.target.closest('[data-dt-theme],[data-dt-mode],[data-dt-close]') : null;
      if (!t) return;
      if (t.hasAttribute('data-dt-theme')) { set(t.getAttribute('data-dt-theme')); refreshUI(); }
      else if (t.hasAttribute('data-dt-mode')) { setMode(t.getAttribute('data-dt-mode')); refreshUI(); }
      else closeSheet();
    });
    scrim.addEventListener('click', closeSheet);
    document.body.appendChild(scrim);
    document.body.appendChild(sheet);
    ui.scrim = scrim; ui.sheet = sheet;
    refreshUI();
  }

  function openSheet() {
    buildSheet();
    ui.lastFocus = document.activeElement;
    ui.scrim.classList.add('on');
    ui.sheet.classList.add('on');
    refreshUI();
    var first = ui.sheet.querySelector('[data-dt-theme="toss"]');
    if (first && first.focus) { try { first.focus({ preventScroll: true }); } catch (e) {} }
    document.addEventListener('keydown', onKey);
  }
  function closeSheet() {
    if (!ui.sheet) return;
    ui.scrim.classList.remove('on');
    ui.sheet.classList.remove('on');
    document.removeEventListener('keydown', onKey);
    if (ui.lastFocus && ui.lastFocus.focus) { try { ui.lastFocus.focus({ preventScroll: true }); } catch (e) {} }
  }
  function onKey(e) { if (e.key === 'Escape' && ui.sheet && ui.sheet.classList.contains('on')) closeSheet(); }

  /* 작은 버튼 하나로 모든 앱에서 같은 자리에서 연다 */
  function mountFab() {
    if (AppShared.design && AppShared.design.unified) return;
    if (ui.fab || root.hasAttribute('data-dt-nofab')) return;
    var b = el('button', 'dt-fab');
    b.type = 'button';
    b.setAttribute('aria-label', '디자인 테마 설정');
    b.title = '디자인 테마';
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<circle cx="12" cy="12" r="3.2"/><path d="M12 3.5v2M12 18.5v2M4.9 7.5l1.7 1M17.4 15.5l1.7 1M4.9 16.5l1.7-1M17.4 8.5l1.7-1"/></svg>';
    b.addEventListener('click', openSheet);
    document.body.appendChild(b);
    ui.fab = b;
  }

  /* 앱 안의 설정 칸에 직접 한 줄로 넣고 싶을 때: AppShared.design.mount(엘리먼트) */
  function mount(target, opts) {
    var host = typeof target === 'string' ? document.querySelector(target) : target;
    if (!host) return false;
    var row = el('div', 'dt-card dt-card--tight');
    row.style.margin = '0 0 12px';
    row.innerHTML = '<div class="dt-row"><div><b style="font-size:14px;font-weight:800;letter-spacing:-.02em">디자인 테마</b>' +
      '<div style="font-size:12.5px;color:var(--dt-ink2);margin-top:2px">카드·여백·숫자 강조를 바꿔요</div></div>' +
      '<button class="dt-btn" style="min-height:40px;padding:0 14px;font-size:13.5px" data-dt-open="1">고르기</button></div>';
    row.addEventListener('click', function (e) {
      if (e.target.closest && e.target.closest('[data-dt-open]')) openSheet();
    });
    host.insertBefore(row, host.firstChild);
    return true;
  }

  var api = {
    version: '1.0.0',
    NAME: NAME, PRESETS: PRESETS, KEY: KEY, MODE_KEY: MODE_KEY,
    get: current,
    mode: function () { return lsGet(MODE_KEY, 'auto'); },
    set: set,
    setMode: setMode,
    apply: apply,
    openSheet: openSheet,
    closeSheet: closeSheet,
    mount: mount,
    mountFab: mountFab,
    refresh: refreshUI
  };
  AppShared.tossTheme = api;
  /* DS03 모듈이 없을 때만 옛 이름을 쓴다(있으면 그쪽 것을 덮지 않는다). */
  if (!AppShared.design) AppShared.design = api;
  global.DesignTheme = api;

  /* --- 화면에 닿기 전에 바로 적용 --- */
  var qp = param('dt');
  var qm = param('dtm');
  if (qp) {
    // 검수용 주소(?dt=toss&dtm=dark)는 저장하지 않는다. dtsave=1 이면 저장한다.
    root.setAttribute('data-dt', PRESETS.indexOf(qp) >= 0 ? qp : FALLBACK);
    root.setAttribute('data-dt-mode', (qm === 'dark' || qm === 'light') ? qm : resolveMode());
    if (param('dtsave') === '1') { lsSet(KEY, qp); if (qm) lsSet(MODE_KEY, qm); }
  } else {
    apply();
  }

  function boot() {
    mountFab();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  /* --- 다른 탭·앱 창에서 바꾸면 따라간다 --- */
  global.addEventListener('storage', function (e) {
    if (!e.key || e.key === KEY || e.key === MODE_KEY) { apply(); refreshUI(); }
  });
  try {
    var mq = global.matchMedia('(prefers-color-scheme: dark)');
    var onMq = function () { if (lsGet(MODE_KEY, 'auto') === 'auto') { apply(); refreshUI(); } };
    if (mq.addEventListener) mq.addEventListener('change', onMq);
    else if (mq.addListener) mq.addListener(onMq);
  } catch (e) {}
  /* 앱이 스스로 밤/낮을 바꾸면(설정 화면) 따라간다 */
  try {
    if (global.MutationObserver) {
      var mo = new MutationObserver(function () {
        if (lsGet(MODE_KEY, 'auto') === 'auto') apply();
      });
      mo.observe(root, { attributes: true, attributeFilter: ['data-theme', 'data-ds-theme', 'data-design', 'class'] });
    }
  } catch (e) {}
})(window);

;
/* static/shared/app-core.js */
(function(global){
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};
  AppShared.version = '1.0.0';

  AppShared.esc = function(s){
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  };

  AppShared.clamp = function(v, min, max){
    var n = Number(v);
    if (!isFinite(n)) return min;
    return Math.max(min, Math.min(max, n));
  };

  AppShared.fmtNum = function(n){
    var v = Number(n);
    return isFinite(v) ? v.toLocaleString('ko-KR') : '0';
  };

  AppShared.fmtKRW = function(n){
    return AppShared.fmtNum(Math.round(Number(n) || 0)) + '원';
  };

  AppShared.lsGet = function(key, fallback){
    try {
      var v = localStorage.getItem(key);
      return v == null ? fallback : v;
    } catch(e){ return fallback; }
  };

  AppShared.lsSet = function(key, val){
    try { localStorage.setItem(key, String(val)); return true; }
    catch(e){ return false; }
  };

  AppShared.fetchJSON = function(url, opts){
    return fetch(url, opts || {}).then(function(r){
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  };

  AppShared.toast = function(msg, elId){
    var el = document.getElementById(elId || 'toast');
    if (!el) return;
    el.textContent = String(msg || '');
    el.classList.add('on');
    clearTimeout(el._sharedToastT);
    el._sharedToastT = setTimeout(function(){ el.classList.remove('on'); }, 2200);
  };
})(window);

;
/* static/shared/app-settings.js */
(function(global){
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};
  var FONT_SCALES = { s: 0.88, m: 1, l: 1.14 };

  function clampZoom(v){
    var n = Math.round(Number(v));
    if (!isFinite(n)) return 100;
    return Math.max(80, Math.min(120, n));
  }

  function applyFontSize(prefix, size){
    var key = FONT_SCALES[size] ? size : 'm';
    if (AppShared.lsSet) AppShared.lsSet(prefix + 'fsize', key);
    document.documentElement.style.setProperty('--app-font-scale', String(FONT_SCALES[key]));
    return key;
  }

  function applyZoom(prefix, pct){
    var z = clampZoom(pct);
    if (AppShared.lsSet) AppShared.lsSet(prefix + 'zoom', String(z));
    document.documentElement.style.zoom = z === 100 ? '' : String(z / 100);
    return z;
  }

  function applyTheme(prefix, mode){
    var m = (mode === 'light' || mode === 'dark' || mode === 'auto') ? mode : 'auto';
    if (AppShared.lsSet) AppShared.lsSet(prefix + 'theme', m);
    var isLight = m === 'light' || (m === 'auto' && global.matchMedia && !global.matchMedia('(prefers-color-scheme: dark)').matches);
    document.body && document.body.classList.toggle('light', !!isLight);
    return m;
  }

  function applySwipe(on){
    var v = on === false || on === '0' || on === 0 ? false : true;
    if (AppShared.lsSet) AppShared.lsSet('app_swipe', v ? '1' : '0');
    if (AppShared.gesture && AppShared.gesture.setSwipe) AppShared.gesture.setSwipe(v);
    return v;
  }

  AppShared.settings = {
    FONT_SCALES: FONT_SCALES,
    clampZoom: clampZoom,
    applyFontSize: applyFontSize,
    applyZoom: applyZoom,
    applyTheme: applyTheme,
    applySwipe: applySwipe,
    init: function(opts){
      var prefix = (opts && opts.prefix) ? String(opts.prefix) : 'app_';
      var fsize = AppShared.lsGet ? AppShared.lsGet(prefix + 'fsize', 'm') : 'm';
      var zoom = AppShared.lsGet ? AppShared.lsGet(prefix + 'zoom', '100') : '100';
      applyFontSize(prefix, fsize);
      applyZoom(prefix, zoom);
      return { fsize: fsize, zoom: clampZoom(zoom) };
    }
  };
})(window);

;
/* static/shared/shared_app_core.js */
/* shared_app_core.js — 4대 앱(교번·공부·MuseWave·8082) 공통 뼈대 (261218-46)
 *
 * 한 파일로 네 가지 공통 기능을 맡는다. 기존 app-core.js / app-settings.js / app-gesture.js /
 * app-design.js 는 그대로 두고, 그 위에 AppShared.core 를 덧붙인다(하위호환 유지).
 *
 *   ① 캐시          AppShared.cache  — 작은 JSON 의 TTL 캐시(localStorage), 실패하면 옛값,
 *                                       주소에 버전 붙이기, 새 서비스워커 막대
 *   ② 모바일 2줄    AppShared.mobile — [data-two-line] 에 2줄 제한 적용, 가로 넘침 픽셀 잽기
 *   ③ 팝업(다시 보지 않기) AppShared.notice — HermesDismiss 호환(같은 저장 키 hd_dismiss_*)
 *   ④ 에러 감지     AppShared.errors — window error / unhandledrejection 수집, 첫 오류에만 안내 막대
 *
 * 쓰는 법:
 *   AppShared.notice.show({id:'shift-guide', title:'안내', body:'...'});
 *   AppShared.cache.fetchJSON('/api/x', {cacheKey:'x', ttlMs:60000});
 *   AppShared.errors.list(); AppShared.errors.total;
 *
 * 지키는 선: 개인정보·PIN·내부 파일 이름을 화면에 쓰지 않는다. API 응답 전체를 오래 쌓지 않는다.
 */
(function (global) {
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};
  if (AppShared.core && AppShared.core.__installed) return;

  var VERSION = '1.0.0';
  var doc = global.document;

  function lsGet(k, fb) { try { var v = global.localStorage.getItem(k); return v == null ? fb : v; } catch (e) { return fb; } }
  function lsSet(k, v) { try { global.localStorage.setItem(k, String(v)); return true; } catch (e) { return false; } }
  function lsDel(k) { try { global.localStorage.removeItem(k); } catch (e) {} }
  function jsonGet(k, fb) { try { var raw = global.localStorage.getItem(k); return raw == null ? fb : JSON.parse(raw); } catch (e) { return fb; } }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function dateKey(d) { d = d || new Date(); return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
  function escHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function onReady(fn) {
    if (!doc) return;
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', fn);
    else fn();
  }

  /* ============================================================
   * ① 캐시 — localStorage TTL 캐시 + 옛값 살리기 + 주소 버전 + 새 버전 막대
   * ============================================================ */
  var CACHE_NS = 'ac.core.cache.';
  var cache = {};
  cache.ns = CACHE_NS;
  cache.key = function (name) { return CACHE_NS + String(name); };
  cache.get = function (name, fallback) {
    var rec = jsonGet(CACHE_NS + String(name), null);
    if (!rec || typeof rec !== 'object') return fallback;
    if (rec.exp && rec.exp > 0 && rec.exp < Date.now()) { lsDel(CACHE_NS + String(name)); return fallback; }
    return rec.value === undefined ? fallback : rec.value;
  };
  cache.peek = function (name, fallback) {
    var rec = jsonGet(CACHE_NS + String(name), null);
    if (!rec || typeof rec !== 'object' || rec.value === undefined) return fallback;
    return rec.value;
  };
  cache.set = function (name, value, ttlMs) {
    var rec = { v: 1, at: Date.now(), exp: ttlMs ? Date.now() + Math.max(0, Number(ttlMs) || 0) : 0, value: value };
    try { lsSet(CACHE_NS + String(name), JSON.stringify(rec)); } catch (e) {}
    return value;
  };
  cache.del = function (name) { lsDel(CACHE_NS + String(name)); };
  cache.clear = function () {
    try {
      var out = [], i, k;
      for (i = 0; i < global.localStorage.length; i++) {
        k = global.localStorage.key(i);
        if (k && k.indexOf(CACHE_NS) === 0) out.push(k);
      }
      for (i = 0; i < out.length; i++) global.localStorage.removeItem(out[i]);
      return out.length;
    } catch (e) { return 0; }
  };
  cache.purge = function () {
    var n = 0;
    try {
      var out = [], i, k, rec;
      for (i = 0; i < global.localStorage.length; i++) {
        k = global.localStorage.key(i);
        if (k && k.indexOf(CACHE_NS) === 0) out.push(k);
      }
      for (i = 0; i < out.length; i++) {
        rec = jsonGet(out[i], null);
        if (!rec || (rec.exp && rec.exp > 0 && rec.exp < Date.now())) { global.localStorage.removeItem(out[i]); n++; }
      }
    } catch (e) {}
    return n;
  };
  cache.bust = function (url) {
    url = String(url || '');
    if (!url) return url;
    if (/[?&]v=/.test(url)) return url;
    return url + (url.indexOf('?') >= 0 ? '&' : '?') + 'v=' + Date.now();
  };
  cache.fetchJSON = function (url, opts) {
    opts = opts || {};
    var ck = opts.cacheKey || String(url);
    var ttl = opts.ttlMs == null ? 60000 : opts.ttlMs;
    var force = !!opts.force;
    if (!force) {
      var hit = cache.get(ck, undefined);
      if (hit !== undefined) return Promise.resolve(hit);
    }
    var fopts = {}, k;
    for (k in opts) {
      if (Object.prototype.hasOwnProperty.call(opts, k) && k !== 'cacheKey' && k !== 'ttlMs' && k !== 'force') fopts[k] = opts[k];
    }
    if (!fopts.cache) fopts.cache = 'no-store';
    return global.fetch(url, fopts).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (data) {
      if (ttl > 0) cache.set(ck, data, ttl);
      return data;
    }).catch(function (err) {
      var old = cache.peek(ck, undefined);
      if (old !== undefined) return old;
      throw err;
    });
  };

  /* 새 버전(서비스워커) 막대 — pwa-install.js 가 이미 띄운 막대가 있으면 그걸 쓴다 */
  cache.showUpdateBar = function (reg, force) {
    var UPD_KEY = 'pwa.upd.dismissed.shared'; /* 261222-BOARD-FIX1 */
    if (!reg || !reg.waiting) { try { global.localStorage.removeItem(UPD_KEY); } catch (e) {} return null; }
    if (!doc || !doc.body) return null;
    try { if (!force && global.localStorage.getItem(UPD_KEY) === '1') return null; } catch (e) {}
    var b = doc.getElementById('pwa-upd');
    if (!b) {
      b = doc.getElementById('ac-upd');
      if (!b) {
        b = doc.createElement('div');
        b.id = 'ac-upd';
        b.innerHTML = '<span>새 버전이 준비됐어요</span><button type="button" class="ac-upd-go">새로고침</button><button type="button" class="ac-upd-x" aria-label="닫기">닫기</button>';
        doc.body.appendChild(b);
        b.querySelector('.ac-upd-go').addEventListener('click', function () {
          try { global.localStorage.setItem(UPD_KEY, '1'); } catch (e) {}
          b.classList.remove('on');
          var done = false;
          function go() { if (!done) { done = true; global.location.reload(); } }
          try { global.navigator.serviceWorker.addEventListener('controllerchange', go, { once: true }); } catch (e) {}
          try { if (reg.waiting) reg.waiting.postMessage({ type: 'SKIP_WAITING' }); } catch (e) {}
          setTimeout(go, 1500);
        });
        b.querySelector('.ac-upd-x').addEventListener('click', function () {
          try { global.localStorage.setItem(UPD_KEY, '1'); } catch (e) {}
          b.classList.remove('on');
        });
      }
      b.classList.add('on');
      return b;
    }
    b.classList.add('on');
    return b;
  };
  cache.registerSW = function (swUrl, scope) {
    if (!swUrl || !('serviceWorker' in global.navigator)) return Promise.resolve(null);
    var opts = scope ? { scope: scope } : undefined;
    return global.navigator.serviceWorker.register(swUrl, opts).then(function (reg) {
      cache.showUpdateBar(reg);
      try {
        reg.addEventListener('updatefound', function () {
          var w = reg.installing;
          if (!w) return;
          w.addEventListener('statechange', function () {
            if (w.state === 'installed' && global.navigator.serviceWorker.controller) { try { global.localStorage.removeItem('pwa.upd.dismissed.shared'); } catch (e) {} cache.showUpdateBar(reg, true); }
          });
        });
      } catch (e) {}
      return reg;
    }).catch(function () { return null; });
  };

  /* ============================================================
   * ② 모바일 2줄 — 2줄 제한 부품 + 가로 넘침 잽기
   * ============================================================ */
  var mobile = {};
  mobile.breakpoint = 480;
  mobile.isMobile = function () { return (global.innerWidth || 0) <= mobile.breakpoint; };
  mobile.overflowPx = function () {
    try {
      var d = doc.documentElement;
      var w = global.innerWidth || d.clientWidth || 0;
      var sw = d.scrollWidth || 0;
      return Math.max(0, sw - w);
    } catch (e) { return 0; }
  };
  mobile.applyTwoLine = function (root) {
    var scope = root || doc;
    if (!scope || !scope.querySelectorAll) return 0;
    var els = scope.querySelectorAll('[data-two-line], [data-app-2line]');
    for (var i = 0; i < els.length; i++) {
      els[i].classList.add('app-2line');
      els[i].setAttribute('data-app-2line', '1');
    }
    return els.length;
  };
  mobile.scan = function (root) { return mobile.applyTwoLine(root); };
  mobile.onOverflowChange = function (cb) {
    if (typeof cb !== 'function' || !global.addEventListener) return;
    var last = -1, t = null;
    function check() {
      var px = mobile.overflowPx();
      if (px !== last) { last = px; try { cb(px); } catch (e) {} }
    }
    global.addEventListener('resize', function () { clearTimeout(t); t = setTimeout(check, 120); });
    onReady(check);
  };

  /* ============================================================
   * ③ 팝업(다시 보지 않기) — HermesDismiss 와 같은 저장 키(hd_dismiss_*)를 쓴다
   * ============================================================ */
  var NOTICE_PREFIX = 'hd_dismiss_';
  var notice = {};

  notice.isDismissed = function (id) {
    if (!id) return false;
    try {
      var v = global.localStorage.getItem(NOTICE_PREFIX + id);
      if (!v) return false;
      if (v === 'forever') return true;
      return v === dateKey();
    } catch (e) { return false; }
  };
  notice.dismiss = function (id, mode) {
    if (!id) return;
    lsSet(NOTICE_PREFIX + id, mode === 'forever' ? 'forever' : dateKey());
  };
  notice.reset = function (id) { if (id) lsDel(NOTICE_PREFIX + id); };

  /* 기존 [data-dismiss-id] 요소에 '오늘 하루 보지 않기'·'다시 보지 않기' 버튼을 붙인다 */
  notice.attachControls = function (el) {
    if (!el || el.__hdAttached) return;
    var id = el.getAttribute && el.getAttribute('data-dismiss-id');
    if (!id) return;
    if (notice.isDismissed(id)) { el.style.display = 'none'; return; }
    el.__hdAttached = true;
    var bar = doc.createElement('div');
    bar.className = 'ac-note-bar';
    bar.style.cssText = 'display:flex;gap:8px;justify-content:flex-end;margin-top:6px;font-size:12px;opacity:.88;';
    var bToday = doc.createElement('button');
    bToday.type = 'button'; bToday.className = 'ac-note-btn ac-note-today'; bToday.textContent = '오늘 하루 보지 않기';
    var bForever = doc.createElement('button');
    bForever.type = 'button'; bForever.className = 'ac-note-btn ac-note-forever'; bForever.textContent = '다시 보지 않기';
    [bToday, bForever].forEach(function (b) {
      b.style.cssText = 'border:1px solid currentColor;background:transparent;color:inherit;border-radius:6px;padding:3px 8px;cursor:pointer;';
    });
    bToday.addEventListener('click', function () { notice.dismiss(id, 'today'); el.style.display = 'none'; });
    bForever.addEventListener('click', function () { notice.dismiss(id, 'forever'); el.style.display = 'none'; });
    bar.appendChild(bToday); bar.appendChild(bForever); el.appendChild(bar);
  };
  notice.scan = function (root) {
    var scope = root || doc;
    if (!scope || !scope.querySelectorAll) return;
    var els = scope.querySelectorAll('[data-dismiss-id]');
    for (var i = 0; i < els.length; i++) notice.attachControls(els[i]);
  };
  /* 한 줄 안내 배너 — 기존 dismiss-notice.js 의 showBanner 와 같은 모양 */
  notice.showBanner = function (opts) {
    if (!opts || !opts.id || notice.isDismissed(opts.id) || !doc || !doc.body) return null;
    var box = doc.createElement('div');
    box.className = 'ac-banner';
    box.setAttribute('data-dismiss-id', opts.id);
    box.style.cssText = 'margin:8px 12px;padding:10px 12px;border-radius:10px;border:1px solid rgba(128,128,128,.35);background:rgba(128,128,128,.08);font-size:13px;line-height:1.45;';
    var h = doc.createElement('div'); h.style.fontWeight = '700'; h.textContent = opts.title || '안내';
    var p = doc.createElement('div'); p.textContent = opts.body || '';
    box.appendChild(h); box.appendChild(p);
    doc.body.insertBefore(box, doc.body.firstChild);
    notice.attachControls(box);
    return box;
  };

  var noteState = { el: null, timer: null };
  notice.close = function () {
    clearTimeout(noteState.timer);
    if (noteState.el && noteState.el.parentNode) noteState.el.parentNode.removeChild(noteState.el);
    noteState.el = null;
  };
  /* 팝업 하나 — opts: {id, title, body, actionLabel, onAction, autoCloseMs, dismissible} */
  notice.show = function (opts) {
    opts = opts || {};
    if (opts.id && notice.isDismissed(opts.id)) return null;
    if (!doc || !doc.body) return null;
    notice.close();

    var el = doc.createElement('div');
    el.id = 'ac-note';
    el.className = 'ac-note on';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-live', 'polite');
    el.setAttribute('data-notice-id', opts.id || '');

    var head = doc.createElement('div'); head.className = 'ac-note-h';
    var title = doc.createElement('b'); title.className = 'ac-note-title'; title.textContent = opts.title || '안내';
    var x = doc.createElement('button'); x.type = 'button'; x.className = 'ac-note-x'; x.setAttribute('aria-label', '닫기'); x.textContent = '✕';
    head.appendChild(title); head.appendChild(x);

    var body = doc.createElement('div'); body.className = 'ac-note-b';
    if (opts.bodyHtml != null) body.innerHTML = String(opts.bodyHtml); else body.textContent = opts.body || '';

    var acts = doc.createElement('div'); acts.className = 'ac-note-acts';
    if (opts.actionLabel !== false) {
      var main = doc.createElement('button');
      main.type = 'button'; main.className = 'ac-note-btn ac-note-main';
      main.textContent = opts.actionLabel || '확인';
      main.addEventListener('click', function () {
        try { if (typeof opts.onAction === 'function') opts.onAction(); } catch (e) {}
        notice.close();
      });
      acts.appendChild(main);
    }
    if (opts.dismissible !== false && opts.id) {
      var today = doc.createElement('button');
      today.type = 'button'; today.className = 'ac-note-btn ac-note-today'; today.textContent = '오늘 하루 보지 않기';
      today.addEventListener('click', function () { notice.dismiss(opts.id, 'today'); notice.close(); });
      var forever = doc.createElement('button');
      forever.type = 'button'; forever.className = 'ac-note-btn ac-note-forever'; forever.textContent = '다시 보지 않기';
      forever.addEventListener('click', function () { notice.dismiss(opts.id, 'forever'); notice.close(); });
      acts.appendChild(today); acts.appendChild(forever);
    }
    x.addEventListener('click', function () { notice.close(); });

    el.appendChild(head); el.appendChild(body);
    if (acts.childNodes.length) el.appendChild(acts);
    doc.body.appendChild(el);
    noteState.el = el;
    if (opts.autoCloseMs) noteState.timer = setTimeout(notice.close, Number(opts.autoCloseMs) || 0);
    return { el: el, close: notice.close };
  };

  /* 기존 dismiss-notice.js 와 같은 API — 화면이 이미 HermesDismiss 를 불러도 이 한 벌만 쓴다 */
  var compatDismiss = {
    isDismissed: function (id) { return notice.isDismissed(id); },
    dismiss: function (id, mode) { notice.dismiss(id, mode); },
    reset: function (id) { notice.reset(id); },
    attachControls: function (el) { notice.attachControls(el); },
    scan: function () { notice.scan(); },
    showBanner: function (opts) { return notice.showBanner(opts); }
  };

  /* ============================================================
   * ④ 에러 감지 — window error / unhandledrejection 을 한 곳에 모은다
   * ============================================================ */
  var errors = {
    total: 0,
    entries: [],
    installed: false,
    max: 30,
    _cbs: []
  };
  var errBarShown = false;
  function showErrorBar() {
    if (errBarShown || !doc || !doc.body) return;
    errBarShown = true;
    if (doc.getElementById('ac-err')) return;
    var bar = doc.createElement('div');
    bar.id = 'ac-err';
    bar.setAttribute('role', 'status');
    bar.innerHTML = '<span>화면에 문제가 생겼어요. 계속 그러면 새로고침해 주세요.</span>' +
      '<span class="ac-err-acts"><button type="button" class="ac-err-reload">새로고침</button>' +
      '<button type="button" class="ac-err-x" aria-label="닫기">✕</button></span>';
    doc.body.appendChild(bar);
    bar.querySelector('.ac-err-reload').addEventListener('click', function () { try { global.location.reload(); } catch (e) {} });
    bar.querySelector('.ac-err-x').addEventListener('click', function () { if (bar.parentNode) bar.parentNode.removeChild(bar); });
  }
  function recordError(kind, message, source, line, col) {
    var entry = {
      kind: kind,
      message: String(message == null ? '' : message).slice(0, 300),
      source: String(source || '').slice(0, 200),
      line: Number(line) || 0,
      col: Number(col) || 0,
      at: Date.now()
    };
    errors.entries.push(entry);
    if (errors.entries.length > errors.max) errors.entries.shift();
    errors.total = Number(errors.total) + 1;
    try {
      global.sessionStorage.setItem('ac.core.errors', JSON.stringify({ total: errors.total, last: errors.entries.slice(-5) }));
    } catch (e) {}
    for (var i = 0; i < errors._cbs.length; i++) {
      try { errors._cbs[i](entry); } catch (e) {}
    }
    /* 그림·영상 하나 못 불러온 것은 조용히 넘긴다 — 알림 막대는 코드 오류에만 */
    if (kind !== 'resource') showErrorBar();
    return entry;
  }
  errors.install = function () {
    if (errors.installed) return errors;
    errors.installed = true;
    if (!global.addEventListener) return errors;
    global.addEventListener('error', function (ev) {
      try {
        var t = ev && ev.target;
        if (t && t !== global && t.tagName) {
          recordError('resource', t.tagName + ' ' + (t.currentSrc || t.src || t.href || ''), '', 0, 0);
          return;
        }
        var err = ev && ev.error;
        recordError('error', (ev && ev.message) || (err && err.message) || 'error',
          (ev && ev.filename) || '', (ev && ev.lineno) || 0, (ev && ev.colno) || 0);
      } catch (e) {}
    }, true);
    global.addEventListener('unhandledrejection', function (ev) {
      try {
        var r = ev && ev.reason;
        var msg = (r && (r.message || r)) || 'rejection';
        recordError('rejection', msg, '', 0, 0);
      } catch (e) {}
    });
    return errors;
  };
  errors.onError = function (cb) { if (typeof cb === 'function') errors._cbs.push(cb); };
  errors.list = function () { return errors.entries.slice(); };
  errors.last = function () { return errors.entries[errors.entries.length - 1] || null; };
  errors.clear = function () { errors.entries = []; errors.total = 0; };
  errors.report = function () {
    var kinds = { error: 0, rejection: 0, resource: 0 }, i;
    for (i = 0; i < errors.entries.length; i++) kinds[errors.entries[i].kind] = (kinds[errors.entries[i].kind] || 0) + 1;
    return { total: errors.total, kinds: kinds, last: errors.last() };
  };

  /* ============================================================
   * 붙이기
   * ============================================================ */
  AppShared.cache = cache;
  AppShared.ui = AppShared.ui || {};
  AppShared.ui.withButtonBusy = function (button, asyncFn) {
    if (!button || typeof asyncFn !== "function") return Promise.resolve();
    if (button.getAttribute && button.getAttribute("aria-busy") === "true") return Promise.resolve();
    var originalText = button.textContent;
    var originalDisabled = !!button.disabled;
    var originalAriaBusy = button.getAttribute ? button.getAttribute("aria-busy") : null;
    var originalWidth = button.style ? button.style.width : "";
    var shown = false;
    var timer = setTimeout(function () {
      shown = true;
      if (button.style && button.offsetWidth) button.style.width = button.offsetWidth + "px";
      button.textContent = "처리중...";
      button.disabled = true;
      if (button.setAttribute) button.setAttribute("aria-busy", "true");
    }, 300);
    function restore() {
      clearTimeout(timer);
      if (!shown) return;
      button.textContent = originalText;
      button.disabled = originalDisabled;
      if (button.style) button.style.width = originalWidth || "";
      if (button.setAttribute) {
        if (originalAriaBusy == null) button.removeAttribute("aria-busy");
        else button.setAttribute("aria-busy", originalAriaBusy);
      }

    }
    return Promise.resolve().then(asyncFn).then(function (result) { restore(); return result; }, function (err) { restore(); throw err; });
  };

  AppShared.mobile = mobile;
  AppShared.notice = notice;
  AppShared.errors = errors;
  AppShared.core = {
    version: VERSION,
    __installed: true,
    cache: cache,
    mobile: mobile,
    notice: notice,
    errors: errors,
    esc: escHtml,
    dateKey: dateKey
  };
  if (AppShared.version == null) AppShared.version = VERSION;

  /* 기존 dismiss-notice.js 보다 먼저 자리를 잡아 한 벌만 쓰게 한다(API·저장 키 그대로) */
  global.HermesDismiss = compatDismiss;

  errors.install();

  onReady(function () {
    try { doc.documentElement.setAttribute('data-ac', VERSION); } catch (e) {}
    mobile.scan();
    notice.scan();
    cache.purge();
  });
})(window);

;
/* static/js/hermes-paper-ui.js */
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
