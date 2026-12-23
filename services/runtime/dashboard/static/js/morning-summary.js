(function(){
'use strict';
var ICONS={
 news:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="5" width="15" height="14" rx="2"/><path d="M18 9h2v8a2 2 0 0 1-2 2M7 9h7M7 13h7M7 17h4"/></svg>',
 invest:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 20V9M10 20V5M16 20v-8M22 20H2"/><path d="m4 12 5-4 4 3 6-6"/></svg>',
 todo:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="4" width="14" height="17" rx="2"/><path d="m8.5 12 2.2 2.2L15.5 9M9 18h6"/></svg>',
 health:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 12h4l2.5-6 4 12 2.5-6H21"/></svg>',
 blocked:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><path d="M6 6l12 12"/></svg>'};
function clean(s){return String(s||'').replace(/[\u{1F000}-\u{1FAFF}\u2600-\u27BF\uFE0F]/gu,'').replace(/\s+/g,' ').trim();}
function esc(s){return clean(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function ageText(v){
 if(!v) return '기준 시각 없음';
 var t=new Date(v); if(isNaN(t)) return '기준 '+clean(v);
 var mins=Math.max(0,Math.round((Date.now()-t.getTime())/60000));
 if(mins<2) return '방금 기준';
 if(mins<60) return mins+'분 전 기준';
 if(mins<1440) return Math.floor(mins/60)+'시간 전 기준';
 var days=Math.floor(mins/1440); return days+'일 전 자료';
}
function dateAge(v){
 if(!v) return '날짜 없음';
 var t=new Date(String(v).replace(' ','T')); if(isNaN(t)) return clean(v);
 var days=Math.floor((new Date().setHours(0,0,0,0)-new Date(t).setHours(0,0,0,0))/86400000);
 if(days<=0) return '오늘 자료';
 if(days===1) return '어제 자료';
 return days+'일 전 자료';
}
function getJson(url){return fetch(url,{headers:{'Accept':'application/json'}}).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();});}
function card(kind,title,main,detail,age,action){
 return '<button type="button" class="ms-card '+kind+'" data-action="'+action+'"><h3>'+ICONS[kind]+esc(title)+'</h3><div class="ms-main">'+esc(main)+'</div>'+(detail?'<div class="ms-detail">'+esc(detail)+'</div>':'')+'<div class="ms-age">'+esc(age)+'</div></button>';
}
function render(data){
 var snap=data[0]||{}, backlog=data[1]||{}, temp=data[2]||{}, fit=data[3]||{};
 var feed=snap.news_feed||{}, items=feed.items||[], stats=feed.stats||{};
 var newsMain=items.length?clean(items[0].title):'핵심 뉴스가 아직 없어요';
 var newsDetail=items.length>1?clean(items[1].title):('수집 '+(stats.collected||0)+'건 · 주요 후보 '+(stats.important||items.length)+'건');
 var investMain=temp.temperature!=null?('시장 온도 '+temp.temperature+'도 · '+clean(temp.zone_label||'')):'투자 판단 자료가 아직 없어요';
 var investDetail=clean(temp.guide||'').slice(0,90);
 var counts=backlog.counts||{}, summary=backlog.summary||{}, tickets=summary.tickets||{};
 var cols=backlog.columns||[], doing=[];
 cols.forEach(function(c){if(c.key==='진행중')doing=c.items||[];});
 var todoMain='진행중 '+(counts['진행중']||tickets.in_progress||0)+'건 · 대기 '+(counts['대기']||tickets.waiting||0)+'건';
 var todoDetail=doing.length?clean(doing[0].title):'지금 진행 중인 일이 없어요';
 var ha=(fit.health_activity||{}).latest||{}, body=(fit.body_metrics||{}).latest||{};
 var healthMain=ha.total_energy_kcal!=null?('총 소모 열량 '+Math.round(ha.total_energy_kcal)+'킬로칼로리'):'건강 기록이 아직 없어요';
 var missing=[];
 if(ha.step_count==null)missing.push('걸음');
 if(ha.sleep_minutes==null)missing.push('수면');
 if(ha.weight_kg==null&&!body.weight_kg)missing.push('체중');
 var healthDetail=missing.length?missing.join(', ')+' 기록은 아직 안 들어왔어요':(body.weight_kg?('체중 '+body.weight_kg+'킬로그램'):'');
 var healthAge=ha.recorded_date?dateAge(ha.recorded_date):dateAge(body.recorded_date);
 var held=tickets.held||0, waiting=tickets.waiting||counts['대기']||0;
 var blockedMain=held?('보류 '+held+'건'):'막힌 일이 없어요';
 var blockedDetail='대기 '+waiting+'건 · 작업 중 '+((summary.agents||{}).working||0)+'명';
 var flow=['news:뉴스','invest:투자','todo:할 일','health:건강','blocked:막힌 일'].map(function(x,i){
  var p=x.split(':');return (i?'<span class="ms-arrow">→</span>':'')+'<span class="ms-node">'+ICONS[p[0]]+p[1]+'</span>';
 }).join('');
 return '<div class="ms-head"><div><div class="ms-kicker">아침 한 장</div><div class="ms-title">오늘 핵심만 먼저 봐요</div><div class="ms-sub">칸을 누르면 그 자리로 이동해요</div></div><button type="button" class="ms-fold" aria-expanded="true">접기</button></div>'+
 '<div class="ms-body"><div class="ms-flow">'+flow+'</div><div class="ms-grid">'+
 card('news','뉴스 핵심',newsMain,newsDetail,ageText(feed.snapshot||snap.cached_at),'tab-briefing')+
 card('invest','투자 판단',investMain,investDetail,ageText(temp.updated_at),'tab-charts')+
 card('todo','오늘 할 일',todoMain,todoDetail,ageText(backlog.ts||summary.measured_at),'collab')+
 card('health','건강 기록',healthMain,healthDetail,healthAge,'tab-fitness')+
 card('blocked','막힌 일',blockedMain,blockedDetail,ageText(backlog.ts||summary.measured_at),'collab')+
 '</div></div>';
}
function init(){
 var home=document.getElementById('tab-home'); if(!home||document.getElementById('morning-summary'))return;
 var box=document.createElement('section'); box.id='morning-summary'; box.className='morning-summary';
 box.innerHTML='<div class="ms-head"><div><div class="ms-kicker">아침 한 장</div><div class="ms-title">오늘 핵심을 불러오는 중이에요</div></div></div>';
 home.insertBefore(box,home.firstChild);
 Promise.allSettled([
  getJson('/api/home/snapshot'),getJson('/api/backlog'),
  getJson('/api/investment/market-temperature'),getJson('/api/fitness/dashboard')
 ]).then(function(rs){
  var data=rs.map(function(r){return r.status==='fulfilled'?r.value:null;});
  box.innerHTML=render(data);
  var folded=false; try{folded=localStorage.getItem('morningSummaryFold')==='1';}catch(e){}
  var btn=box.querySelector('.ms-fold');
  function apply(){box.classList.toggle('folded',folded);btn.textContent=folded?'펼치기':'접기';btn.setAttribute('aria-expanded',String(!folded));}
  btn.addEventListener('click',function(){folded=!folded;try{localStorage.setItem('morningSummaryFold',folded?'1':'0');}catch(e){}apply();});
  apply();
  box.querySelectorAll('.ms-card').forEach(function(el){
   el.addEventListener('click',function(){
    var a=el.getAttribute('data-action');
    if(a==='collab'){location.href='/collab.html';}
    else if(typeof window.switchTab==='function'){window.switchTab(a);window.scrollTo({top:0,behavior:'smooth'});}
   });
  });
 });
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
