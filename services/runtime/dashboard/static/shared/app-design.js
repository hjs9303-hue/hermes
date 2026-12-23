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
