(function(){
'use strict';
var ICONS={
 home:'<svg viewBox="0 0 24 24"><path d="M4 10.5 12 4l8 6.5"/><path d="M6.5 9.5V20h11V9.5"/></svg>',
 money:'<svg viewBox="0 0 24 24"><path d="M3.5 20h17"/><path d="M7 20v-7M12 20V6M17 20v-4.5"/></svg>',
 study:'<svg viewBox="0 0 24 24"><path d="M5 4.5A2.5 2.5 0 0 1 7.5 2H20v17.5H7.5A2.5 2.5 0 0 0 5 22z"/><path d="M5 19.5V4.5M9 7h7M9 11h5"/></svg>',
 health:'<svg viewBox="0 0 24 24"><path d="M3.5 12h4l2.5-5.5 4 11L16.5 12h4"/></svg>',
 music:'<svg viewBox="0 0 24 24"><path d="M9 18V6l10-2v11"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="15" r="2.5"/></svg>',
 collab:'<svg viewBox="0 0 24 24"><rect x="4" y="4.5" width="16" height="15" rx="2"/><path d="M8 9.5h8M8 13h5M8 16.5h3"/></svg>',
 settings:'<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3M6 6l2 2M16 16l2 2M18 6l-2 2M8 16l-2 2"/></svg>'};
function go(action){
 if(action==='morning'){var m=document.getElementById('morning-summary');if(m)m.scrollIntoView({behavior:'smooth',block:'start'});return;}
 if(action.indexOf('/')===0){location.href=action;return;}
 if(typeof window.switchTab==='function')window.switchTab(action);
}
function node(kind,label,action){
 return '<button type="button" class="sa-node" data-go="'+action+'">'+ICONS[kind]+label+'</button>';
}
function card(kind,title,main,detail,action){
 return '<button type="button" class="sa-card" data-go="'+action+'"><h3>'+ICONS[kind]+title+'</h3><div class="sa-main">'+main+'</div><div class="sa-detail">'+detail+'</div></button>';
}
function init(){
 var home=document.getElementById('tab-home');
 if(!home||document.getElementById('super-app'))return;
 var flow=[['home','홈','tab-home'],['money','돈','tab-charts'],['study','공부','/study.html'],['health','건강','tab-fitness'],['music','음악','/music.html'],['collab','협업','/collab.html'],['settings','설정','tab-settings']]
  .map(function(x,i){return (i?'<span class="sa-arrow">→</span>':'')+node(x[0],x[1],x[2]);}).join('');
 var box=document.createElement('section');
 box.id='super-app';box.className='super-app';box.setAttribute('aria-label','슈퍼앱 홈');
 box.innerHTML='<div class="sa-kicker">헤르메스 슈퍼앱</div><div class="sa-title">오늘 필요한 것을 한곳에서</div><div class="sa-sub">카드를 누르면 그 자리로 바로 이동해요. 지금 탭은 그대로예요.</div>'+
  '<div class="sa-flow">'+flow+'</div><div class="sa-grid">'+
  card('home','아침 한 장','뉴스, 투자, 할 일, 건강','오늘 핵심만 먼저 봐요','morning')+
  card('money','돈','자산과 투자 판단','시장 온도, 차트, 복기','tab-charts')+
  card('study','공부','공부방과 교재','오답노트, 유튜브 교재, 매일 교재','/study.html')+
  card('health','건강','몸 기록과 오늘 퀘스트','워치 기록이 자동으로 쌓여요','tab-fitness')+
  card('music','음악','차트와 내 재생 목록','사람별 기록으로 나눠 써요','/music.html')+
  card('collab','협업','작업 중, 대기, 막힌 일','품질 숫자와 워치 상태','/collab.html')+
  '</div>';
 var morning=document.getElementById('morning-summary');
 if(morning&&morning.parentNode===home)home.insertBefore(box,morning);
 else home.insertBefore(box,home.firstChild);
 box.addEventListener('click',function(e){
  var b=e.target.closest('[data-go]');if(!b)return;
  go(b.getAttribute('data-go'));
 });
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);
else init();
})();
