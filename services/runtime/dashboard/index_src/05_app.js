/* 261224-GEM23: 홈 1탭 모드 전환 — localStorage 'home_mode_v1' 기억.
   롤백: URL ?HOME_MODE_V1=0 또는 localStorage HOME_MODE_V1=0 -> 토글 숨김·기존 홈 그대로. */
(function(){
  var KEY='home_mode_v1';
  var OFF_KEY='HOME_MODE_V1';
  function isOff(){
    try{
      if(typeof URLSearchParams==='function'){var p=new URLSearchParams(location.search);
        if(p.get(OFF_KEY)==='0')return true;}
      if(localStorage.getItem(OFF_KEY)==='0')return true;
    }catch(e){}
    return false;
  }
  var MODES={
    jiwoo:{label:'지우님 모드',sub:'투자·투자교재·오픈짐·시스템 카드를 먼저 보여요',
      hint:'투자·투자교재·오픈짐·시스템 카드부터',cards:[
        {n:'투자',d:'차트·타점·보유 점검',ic:'📈',act:'openInvestment',arg:'charts'},
        {n:'투자서재',d:'30일 투자교재',ic:'📚',href:'/invest_library.html'},
        {n:'투자교재 30강',d:'원전 읽기·체크',ic:'📖',href:'/invest-textbook/'},
        {n:'오픈짐 3축',d:'근비대·파워·다이어트',ic:'🏋️',href:'/opengym/'},
        {n:'AI 떠먹여',d:'오늘 3분 AI 한 입',ic:'🥄',href:'/ai_spoonfeed'},
        {n:'시스템',d:'운영·작업 상태 한눈에',ic:'🛠️',act:'switchTab',arg:'tab-ops'}
      ]},
    wife:{label:'아내분 모드',sub:'교번표·공부방·식사·일정을 먼저 보여요',
      hint:'교번표·공부방·식사·일정 카드부터',cards:[
        {n:'교번표',d:'오늘 근무·시간표',ic:'📅',href:'/shift-app'},
        {n:'공부방',d:'기계·NCS 문제 풀기',ic:'📖',href:'/study.html'},
        {n:'식사',d:'오늘 식단·건강 기록',ic:'🍚',href:'/health.html'},
        {n:'일정',d:'가족 일정·챙길 것',ic:'🗓️',href:'/life.html'}
      ]}
  };
  function esc(x){return String(x==null?'':x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
  function cardHTML(c){
    var inner='<span class="hmc-ic" aria-hidden="true">'+esc(c.ic)+'</span><span class="hmc-n">'+esc(c.n)+'</span><span class="hmc-d">'+esc(c.d)+'</span>';
    if(c.href)return '<a class="hmc-card" href="'+esc(c.href)+'" data-hm-card="'+esc(c.n)+'">'+inner+'</a>';
    return '<button type="button" class="hmc-card" data-hm-card="'+esc(c.n)+'" onclick="'+esc(c.act)+'(\''+esc(c.arg)+'\')">'+inner+'</button>';
  }
  function apply(mode){
    if(mode!=='wife')mode='jiwoo';
    var m=MODES[mode];
    try{document.documentElement.setAttribute('data-home-mode',mode);}catch(e){}
    var bar=document.getElementById('home-mode-bar'); if(bar)bar.hidden=false;
    var btns=bar?bar.querySelectorAll('.hmb-btn'):[];
    for(var i=0;i<btns.length;i++){
      var on=btns[i].getAttribute('data-home-mode')===mode;
      btns[i].setAttribute('aria-selected',on?'true':'false');
      btns[i].tabIndex=on?0:-1;
    }
    var hint=document.getElementById('hmb-hint'); if(hint)hint.textContent=m.hint;
    var title=document.getElementById('hmc-title'); if(title)title.textContent=m.label;
    var sub=document.getElementById('hmc-sub'); if(sub)sub.textContent=m.sub;
    var grid=document.getElementById('hmc-grid');
    var sec=document.getElementById('home-mode-cards');
    if(grid&&sec){
      grid.innerHTML=m.cards.map(cardHTML).join('');
      sec.hidden=false;
    }
    try{window.dispatchEvent(new CustomEvent('home-mode-change',{detail:{mode:mode}}));}catch(e){}
  }
  function setMode(mode){
    try{localStorage.setItem(KEY,mode==='wife'?'wife':'jiwoo');}catch(e){}
    apply(mode);
  }
  function init(){
    if(isOff()){try{document.documentElement.setAttribute('data-home-mode','off');}catch(e){}return;}
    var bar=document.getElementById('home-mode-bar'); if(!bar)return;
    bar.hidden=false;
    bar.addEventListener('click',function(ev){
      var t=ev.target; while(t&&t!==bar&&!t.classList.contains('hmb-btn'))t=t.parentElement;
      if(!t||t===bar)return;
      setMode(t.getAttribute('data-home-mode'));
    });
    var mode='jiwoo';
    try{var v=localStorage.getItem(KEY); if(v==='wife'||v==='jiwoo')mode=v;}catch(e){}
    apply(mode);
  }
  /* 261225-UX-SPEED: 첫 페인트 전에 모드 카드를 그려 DCL 시점 레이아웃 흔들림(CLS)을 없앤다 */
  try{init();}catch(e){}
  window.homeSetMode=setMode;
})();
