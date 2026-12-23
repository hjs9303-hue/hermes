/* --- 원문 357-624행: 오늘 근무 히어로·좌우 스와이프·오늘 찾기 --- */
let wkOff=0;

/* ══════ kr2: 오늘 근무 히어로 ══════ */
let heroOff = 0;              // 히어로에서 넘겨 본 날짜 오프셋
function heroKindClass(e){
  if(!e||typeof e!=='object')return '';
  if(e.t==='day')return 'd-day';
  if(e.t==='night')return 'd-night';
  if(e.t==='rest')return 'd-rest';
  if(e.t==='off')return 'd-off';
  if(e.t==='d2')return 'd-d2';
  if(e.t==='standby')return 'd-standby';
  if(e.t==='d1')return 'd-d1';
  return '';
}
function heroBig(e){
  if(!e||typeof e!=='object')return '근무';
  if(e.t==='day'||e.t==='night')return String(e.n||'').padStart(2,'0')+'DIA';
  if(e.t==='rest'&&e.prevNight)return e.prevNight+'DIA';
  return KIND[e.t]||'근무';
}
function heroLabel(e,dt){
  if(!e||typeof e!=='object')return '';
  if(e.t==='day')return '주간 근무';
  if(e.t==='night')return '야간 근무';
  if(e.t==='rest')return (e.prevNight?e.prevNight+'DIA 야간을 이어서':'야간 다음 날')+' 쉬는 날';
  if(e.t==='off')return '쉬는 날';
  if(e.t==='d2')return '실제로 쉬는 날';
  if(e.t==='standby')return '불려 나갈 수 있는 대기';
  if(e.t==='d1')return '교육·대기 근무';
  return KIND[e.t]||'';
}
function hhmm2(t){const m=/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(String(t||'').trim());if(!m)return '';const h=Number(m[1]),mi=Number(m[2]),se=m[3]==null?0:Number(m[3]);return (h<=23&&mi<=59&&se<=59)?m[1]+':'+m[2]:''} /* 261221-S1162A 범위 밖 시간값은 빈 표시, 시간표 무변경 */
/* 지금이 근무 중인지, 전/후인지 */
function nowPhase(t){
  if(!t||!t.s||!t.e)return null;
  const n=new Date();
  const cur=n.getHours()*60+n.getMinutes();
  const toM=x=>{const m=/^(\d{1,2}):(\d{2})/.exec(String(x||''));if(!m)return NaN;const h=+m[1],mi=+m[2];return (h>23||mi>59)?NaN:h*60+mi};
  let s0=toM(t.s), e0=toM(t.e);
  if(!isFinite(s0)||!isFinite(e0))return null;
  if(e0<=s0)e0+=1440;                    // 야간은 익일 퇴근
  let c=cur; if(c<s0&&e0>1440)c+=1440;   // 자정 넘긴 새벽
  if(c<s0){
    const left=s0-c;
    return {phase:'before', mins:left, text:(Math.floor(left/60)>0?Math.floor(left/60)+'시간 ':'')+(left%60)+'분 뒤 출근'};
  }
  if(c<=e0){
    const pct=Math.round((c-s0)/(e0-s0)*100);
    const left=e0-c;
    return {phase:'live', pct, mins:left,
      text:(Math.floor(left/60)>0?Math.floor(left/60)+'시간 ':'')+(left%60)+'분 뒤 퇴근'};
  }
  return {phase:'after', mins:c-e0, text:'오늘 근무는 끝났어요'};
}

function isRegistered(){try{return !!(localStorage.getItem(LSKEY)||localStorage.getItem('shiftApp.v1'))}catch(e){return false}}
function registerCardHTML(){return '<div style="padding:28px 22px;text-align:center"><div style="font-size:1.15rem;font-weight:700;margin-bottom:8px">먼저 내 근무를 등록해 주세요</div><div style="font-size:.88rem;opacity:.75;line-height:1.6;margin-bottom:18px">등록하기 전에는 근무표가 뜨지 않아요.<br>소속과 조를 고르면 그때부터 보여요.</div><button onclick="goPane(\'set\')" style="padding:13px 26px;border:0;border-radius:12px;background:var(--accent);color:var(--on-accent);font-weight:700;cursor:pointer">등록하러 가기</button></div>'}

function renderHomeGo(){
  const box=document.getElementById('homeGo'); if(!box)return;
  if(!isRegistered()){box.innerHTML='';return;}
  const base=new Date(); base.setHours(0,0,0,0);
  try{ box.innerHTML=goCardHTML(addD(base,heroOff)); }catch(e){ box.innerHTML=''; }
}
/* ── 261217-110: 홈 맨 위 '오늘 한눈에' 요약 카드 ── */
function _sumRow(lbl,val,sub){
  return '<div class="sumrow"><span class="sl">'+esc(lbl)+'</span><b class="sv">'+esc(val||'--')+'</b>'
    +(sub?'<span class="ss">'+esc(sub)+'</span>':'')+'</div>';
}
function renderHomeSummary(forceDate){
  const box=document.getElementById('homeSummary'); if(!box)return;
  if(!isRegistered()){box.innerHTML='';return;}
  const today=forceDate?new Date(forceDate):new Date();today.setHours(0,0,0,0);
  const e=entry(today);
  const t=diaTimes(e);
  const night=(e.t==='night');
  const workKinds={day:1,night:1};
  let h='<div class="sumcard k-'+e.t+'"><div class="sumh"><b>오늘 한눈에</b>'
    +'<span class="sumt">'+WD[today.getDay()]+'요일 · '+(today.getMonth()+1)+'/'+today.getDate()+'</span></div>';
  if(workKinds[e.t]&&e.n){
    const stn=sumHandoverStn(today);
    h+=_sumRow('오늘',shiftName(e),'교대역 '+stn+(t&&t.s?(' · 출근 '+hhmm2(t.s)):''));
    if(night&&t&&t.s)h+=_sumRow('기상',wakeBeforeTxt(t.s),'야간 출근 1시간 전');
    const li=sumLeaveInfo(today);
    if(li)h+=_sumRow('집에서 나가기',li.leave,'여유 '+li.buf+'분 · '+(commuteCfg().mode==='car'?'자차':'지하철'));
    const fm=sumFirstMeal(today);
    if(fm)h+=_sumRow('첫 식사',fm.time,fm.stn+' '+fm.name);
  }else if(e.t==='rest'&&e.prevNight){
    h+=_sumRow('오늘',shiftName(e),'전날 야간 뒤');
    const c=commuteRows(e.prevNight,today);
    if(c&&c.end){
      const ri=(typeof commuteReadyInfo==='function')?commuteReadyInfo(today,e,c.end):{ready:endReadyTime(c.end)};
      h+=_sumRow('퇴근',c.end,'탑승 가능 '+ri.ready+'부터');
    }
  }else{
    h+=_sumRow('오늘',shiftName(e),'');
  }
  // 내일: 근무가 있으면 출근·기상 시간
  const tm=new Date(today);tm.setDate(tm.getDate()+1);
  const ne=entry(tm), nt=diaTimes(ne);
  if(workKinds[ne.t]&&ne.n){
    let nsub='내일 '+(tm.getMonth()+1)+'/'+tm.getDate()+'('+WD[tm.getDay()]+')';
    let nval=shiftName(ne)+(nt&&nt.s?(' · '+hhmm2(nt.s)):'');
    if(ne.t==='night'&&nt&&nt.s)nsub+=' · 기상 '+wakeBeforeTxt(nt.s);
    h+=_sumRow('내일',nval,nsub);
  }else if(ne.t==='rest'&&ne.prevNight){
    const nt2=diaTimes(ne);
    h+=_sumRow('내일','비번'+(nt2&&nt2.e?(' · '+hhmm2(nt2.e)+' 퇴근'):''),'내일 '+(tm.getMonth()+1)+'/'+tm.getDate()+'('+WD[tm.getDay()]+')');
  }
  h+='<div class="sumbtns">'
    +'<button type="button" class="btn" id="sumBtnAlarm" onclick="sumAlarmTap()">🔔 알람 켜기</button>'
    +'<button type="button" class="btn" id="sumBtnIcs" onclick="exportICS()">📅 캘린더 등록</button>'
    +'<button type="button" class="btn" onclick="goCommuteSet()">⚙ 출퇴근 설정</button>'
    +'</div>'
    +'<div class="hint sumnote" id="sumNote"></div></div>';
  box.innerHTML=h;
}
function sumAlarmTap(){
  const n=document.getElementById('sumNote');
  if(!('Notification' in window)){if(n)n.textContent='이 브라우저는 알림을 지원하지 않아요.';return;}
  if(Notification.permission==='granted'){if(n)n.textContent='알림이 이미 허용돼 있어요. 설정 연동에서 알람을 켜고 꺼요.';return;}
  Notification.requestPermission().then(p=>{
    if(n)n.textContent=(p==='granted'?'알림을 허용했어요. 앱이 열려 있을 때 알람이 와요.':'알림이 허용되지 않았어요.');
    if(p==='granted'){try{renderHero();}catch(e){}}
  });
}

function renderHero(){
  const box=document.getElementById('heroCard');
  if(!box)return;
  if(!isRegistered()){box.innerHTML=registerCardHTML(); renderHomeSummary(); return;}
  const base=new Date();base.setHours(0,0,0,0);
  const dt=addD(base,heroOff);
  const e=entry(dt);
  const t=diaTimes(e);
  const ph=(heroOff===0&&e.t!=='rest')?nowPhase(t):null;
  const wd=WD[dt.getDay()];
  const isToday=heroOff===0;
  const dateTxt=(dt.getMonth()+1)+'월 '+dt.getDate()+'일 ('+wd+')';

  // 상단
  let top='<span class="hdot'+(ph&&ph.phase==='live'?' live':'')+'"></span>';
  top+= isToday?'오늘 · '+dateTxt:dateTxt+(heroOff<0?' · 지난 날':' · 앞날');

  // 근무 종류
  const big=heroBig(e);
  const lab=heroLabel(e,dt);
  const badge=seqBadge(e,dt);

  // 시간 (비번은 출근 없이 퇴근만 표시)
  let timeHtml='';
  if(t&&t.e&&e.t==='rest'){
    timeHtml='<div class="htime"><span>퇴근 '+hhmm2(t.e)+'</span><span class="arw" style="font-size:11px">전날 야간</span></div>';
  }else if(t&&t.s&&t.e){
    timeHtml='<div class="htime"><span class="go-time">'+hhmm2(t.s)+'</span><span class="arw">→</span>'
      +'<span>'+hhmm2(t.e)+'</span>'
      +(e.t==='night'?'<span class="arw" style="font-size:11px">익일</span>':'')
      +(e.t==='night'?'<span class="arw" style="font-size:12px">기상 '+wakeBeforeTxt(t.s)+'</span>':'')
      +'</div>';
  }
  // 남은 시간·진행 바
  let gapHtml='', barHtml='';
  if(ph){
    if(ph.phase==='live'){
      gapHtml='<div class="hgap">지금 근무 중 · '+ph.text+'</div>';
      barHtml='<div class="hbar"><i data-w="'+ph.pct+'"></i></div>';
    }else if(ph.phase==='before'){
      gapHtml='<div class="hgap">'+ph.text+'</div>';
    }else{
      gapHtml='<div class="hgap">'+ph.text+'</div>';
    }
  }

  // 다음 근무
  let nextHtml='';
  try{
    for(let i=1;i<=10;i++){
      const nd=addD(dt,i),ne=entry(nd),nt=diaTimes(ne);
      if(ne.t==='off'||ne.t==='d2')continue;
      nextHtml='<div class="hnext"><span>다음 근무</span><b>'
        +heroBig(ne)+' '+heroLabel(ne,nd)+'</b>'
        +'<span class="nx">'+(nd.getMonth()+1)+'/'+nd.getDate()+'('+WD[nd.getDay()]+')'
        +(nt&&nt.s?' <b class="go-time">'+hhmm2(nt.s)+'</b>':'')+'</span></div>';
      break;
    }
  }catch(_){}

  const stLbl={day:'주간',night:'야간',rest:'비번',off:'휴',d2:'휴',standby:'대기 S',d1:'대기1'}[e.t]||lab;
  let phBadge='';
  if(isToday&&ph){
    if(ph.phase==='live')phBadge='<span class="hst ph-live">근무 중</span>';
    else if(ph.phase==='before')phBadge='<span class="hst ph-before">출근 전</span>';
    else phBadge='<span class="hst ph-after">근무 끝남</span>';
  }else if(e.t==='rest'||e.t==='off'||e.t==='d2')phBadge='<span class="hst ph-off">쉬는 날</span>';
  const badgesHtml='<div class="hbadges"><span class="hst st-'+e.t+'">'+stLbl+'</span>'+phBadge+'</div>';
  box.className='hero '+heroKindClass(e);
  box.innerHTML='<div class="hin">'
    +'<div class="htop">'+top+'</div>'
    +'<div class="hmain"><div><div class="hbig">'+big+'</div>'
    +'<div class="hsub">'+lab+'</div></div>'
    +(badge&&badge!==lab?'<span class="hbadge">'+badge+'</span>':'')+'</div>'
    +badgesHtml+timeHtml+gapHtml+barHtml
    +'</div><div class="hswhint">‹ 밀어서 날짜 보기 ›</div>'+nextHtml;

  // 바 애니메이션
  const bar=box.querySelector('.hbar i');
  if(bar)setTimeout(()=>{bar.style.width=bar.dataset.w+'%';},60);

  renderHomeGo(); renderHomeSummary(); if(typeof renderWorkLifeHome==='function')renderWorkLifeHome(); tickLiveCounts();
  /* 261216-254: 화살표 버튼 제거, 스와이프로 날짜 이동 */
}
function slideHero(dir){
  const box=document.getElementById('heroCard');
  if(!box)return;
  heroOff+=dir;
  box.classList.remove('slid-l','slid-r');
  void box.offsetWidth;
  box.classList.add(dir<0?'slid-l':'slid-r');
  renderHero();
}
/* 히워 카드 좌우 스와이프 */
(function(){
  const bind=()=>{
    const box=document.getElementById('heroCard');
    if(!box||box.dataset.sw)return;
    box.dataset.sw='1';
    let sx=0,sy=0,moved=false;
    box.addEventListener('click',e=>{if(box.dataset.swiped){e.preventDefault();e.stopPropagation();}},true);
    box.addEventListener('touchstart',e=>{const t=e.touches[0];sx=t.clientX;sy=t.clientY;moved=false;},{passive:true});
    box.addEventListener('touchmove',e=>{
      if(!sx)return;
      const t=e.touches[0];
      if(Math.abs(t.clientX-sx)>Math.abs(t.clientY-sy)+8)moved=true;
    },{passive:true});
    box.addEventListener('touchend',e=>{
      if(!sx)return;
      const t=e.changedTouches[0];
      const dx=t.clientX-sx,dy=t.clientY-sy;
      if(moved&&Math.abs(dx)>40&&Math.abs(dx)>Math.abs(dy)*1.4){
        e.stopPropagation();
        slideHero(dx<0?1:-1);
        box.dataset.swiped='1';setTimeout(()=>{delete box.dataset.swiped;},350);
      }
      sx=0;
    },{passive:true});
  };
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bind);
  else bind();
})();

/* 오늘 근무를 달력에서 자동으로 찾아 강조 + 이동 */
function findToday(){
  const now=new Date();now.setHours(0,0,0,0);
  heroOff=0;
  viewY=now.getFullYear();viewM=now.getMonth();
  goPane('cal');renderCal();renderHero();
  // 오늘 칸을 반짝여 표시
  setTimeout(()=>{
    const k=key(now);
    const cells=[...document.querySelectorAll('#days .day')];
    let cell=cells.find(c=>c.classList.contains('today'));
    if(!cell)cell=cells.find(c=>!c.classList.contains('empty')&&c.querySelector('.dn')
      &&Number(c.querySelector('.dn').textContent)===now.getDate());
    if(!cell)return;
    cell.scrollIntoView({block:'center',behavior:'smooth'});
    cell.classList.add('findme');
    setTimeout(()=>cell.classList.remove('findme'),2100);
  },120);
  toast('오늘 '+(S.my||'')+' 근무: '+shiftName(entry(new Date())));
}

/* @@SH-SLICE-END@@ */
