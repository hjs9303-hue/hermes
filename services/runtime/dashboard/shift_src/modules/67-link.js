/* --- 원문 2268-2741행: 연동·알람·교대자료 --- */
function _lkObj(x){return x&&typeof x==='object'&&!Array.isArray(x)?x:{};}
function _lkNum(x){/* 261221-S1168A: 빈값·불리언·배열은 0으로 보지 않는다 */const n=(typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(x.trim())?Number(x.trim()):NaN);return Number.isFinite(n)?n:null;}
function umbrellaHTML(dt){
  if(key(dt)!==key(new Date())||typeof wxAt!=='function')return '';
  const w=_lkObj(wxAt(new Date())); if(!Object.keys(w).length)return '';
  if(!((_lkNum(w.precip)||0)>0||(_lkNum(w.prob)||0)>=60))return '';
  let stop='';
  for(let i=1;i<=12;i++){
    const d=new Date(Date.now()+i*3600000);
    const x=wxAt(d);
    if(x&&typeof x==='object'&&(_lkNum(x.prob)===null||_lkNum(x.prob)<40)&&!((_lkNum(x.precip)||0)>0)){stop=' · 비는 '+d.getHours()+'시쯤 그칠 것 같아요';break;}
  }
  return '<div style="margin:10px 14px 0;padding:10px 12px;border-radius:11px;background:#e8f0fe;color:#1a3a6b;font-weight:700">☂ 우산 챙기세요'+stop+'</div>';
}
function weekSummaryHTML(){
  const today=new Date(); today.setHours(0,0,0,0);
  const mon=addD(today,-(today.getDay()===0?6:today.getDay()-1));
  let pieces=0,inout=0,meals=0,longest=0;
  for(let i=0;i<7;i++){
    const dt=addD(mon,i),e=_lkObj(typeof entry==='function'?entry(dt):null);
    const p=(typeof diaPieces==='function')?diaPieces(dt,e):null;
    if(p&&Array.isArray(p.pieces))pieces+=p.pieces.length;
    const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
    const rec=num&&typeof diaRec==='function'&&typeof S!=='undefined'&&S?diaRec(S.office,dt,num):null;
    if(rec&&Array.isArray(rec.marks))inout+=rec.marks.length;
    if(typeof mealChanceHTML==='function'&&String(mealChanceHTML(dt,e)||'').includes('가능'))meals++;
    const legs=(typeof diaLegsNorm==='function')?diaLegsNorm(dt,e):null;
    if(legs){
      const groups=[];let cur=null;
      legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
      for(let j=0;j<groups.length-1;j++){
        const last=groups[j][groups[j].length-1];
        const gap=groups[j+1][0].off-(last.off+(last.end-last.start));
        if(Number.isFinite(gap)&&gap>longest)longest=gap;
      }
    }
  }
  return '<div style="margin:10px 14px 12px;color:var(--ink-3);font-size:12.5px;line-height:1.7">이번 주 조각 '+pieces+'개 · 입고·출고 '+inout+'번 · 밥 먹을 수 있는 날 '+meals+'일 · 가장 긴 대기 '+Math.floor(longest/60)+'시간 '+(longest%60)+'분</div>';
}
function mateDirHTML(dt,e){
  const mates=(typeof S!=='undefined'&&S&&Array.isArray(S.mates))?S.mates.filter(m=>m&&typeof m==='object'):[];
  if(!mates.length)return '';
  return '<div style="margin:6px 14px 0;font-size:12.5px"><button class="btn" style="padding:2px 10px;font-size:12px" onclick="goPane(\x27mate\x27)">동료 교번 보기</button> 등록된 동료 '+mates.length+'명</div>';
}

/* 261216-252: 근무 상태 색 */
function statusColor(t){return {day:'#257a5a',night:'#3a4f8a',rest:'#8a6d2f',off:'#6f6a61',d2:'#6f6a61',standby:'#a85a28',d1:'#6d4c8a'}[t]||'var(--accent)';}
/* 홈 카드 접기 구역 */
/* 261216-203: 홈 카드 크림톤 통일 — 색 그라데이션 제거 */
let _foldIdx=0;
function foldSec(title,inner,open,color){
  if(!inner)return '';
  _foldIdx++; const grad='var(--card)';
  const dot=color||({'출퇴근':'var(--accent)','날씨':'#4a7a9e','알람과 이번 주':'#a85a28'}[title]||'var(--accent)');
  const saved=pref().fold[title];
  const isOpen=saved!=null?saved:open;
  return '<details '+(isOpen?'open':'')+' ontoggle="S.pref=pref();S.pref.fold[this.querySelector(\'summary\').textContent]=this.open;save()" style="margin:12px 0 0;border-radius:20px;overflow:hidden;position:relative;background:'+grad+';border:1px solid var(--line);color:var(--ink);padding:14px 16px">'
    +"<summary style=\"font-weight:800;font-size:16px;cursor:pointer;list-style:none;letter-spacing:-.3px\"><span class=\"foldot\" style=\"background:"+dot+"\"></span>"+title+'</summary>'
    +'<div>'+inner+'</div></details>';
}

/* 편의기능 설정 */
const WAKE_GAP_KEY='sh_wake_gap';
function _storedWakeGap(){
  try{const v=_lkNum(localStorage.getItem(WAKE_GAP_KEY));if(v!==null&&v>=5)return v;}catch(e){} /* 261221-S1176A: 배열·16진수 문자열은 기상 간격으로 보지 않는다 */
  return 40;
}
function pref(){const src=_lkObj(typeof S!=='undefined'&&S?S.pref:null);const p=Object.assign({alarm:30,meal:30,extra:15,scale:90,wakeGap:_storedWakeGap(),fold:{}},src);p.fold=_lkObj(p.fold);const sc=_lkNum(p.scale);p.scale=sc===null?90:Math.max(50,Math.min(200,sc));['alarm','meal','extra'].forEach(k=>{const v=_lkNum(p[k]);p[k]=v===null||v<0?{alarm:30,meal:30,extra:15}[k]:v;});return p;}
function wakeGapVal(){
  const v=_lkNum(pref().wakeGap);
  return v!==null&&v>=5?Math.min(180,v):40; /* 261221-S1159A 기상 간격 상한 180 표시·계산 일치, 시간표 무변경 */
}
function calcWakeTime(leaveStr,gap){
  if(!leaveStr||String(leaveStr).indexOf(':')<0)return '';
  const p=String(leaveStr).split(':').map(Number);
  if(!Number.isFinite(p[0])||!Number.isFinite(p[1])||p[0]<0||p[0]>23||p[1]<0||p[1]>59)return '';
  const _g=_lkNum(gap); const g=_g===null?wakeGapVal():Math.max(0,Math.min(720,_g));
  const raw=((p[0]*60+p[1]-g)%1440+1440)%1440;
  const rounded=Math.floor(raw/5)*5;
  return String(Math.floor(rounded/60)).padStart(2,'0')+':'+String(rounded%60).padStart(2,'0');
}
function adjustWakeGap(delta){
  S.pref=pref();
  const next=Math.max(5,Math.min(180,wakeGapVal()+(_lkNum(delta)||0)));
  S.pref.wakeGap=next;
  try{localStorage.setItem(WAKE_GAP_KEY,String(next));}catch(e){}
  save();
  try{renderHero();}catch(e){}
}
function wakeAlarmCardHTML(leaveStr){
  if(!leaveStr)return '';
  const gap=wakeGapVal();
  const wTime=calcWakeTime(leaveStr,gap);
  if(!wTime)return '';
  const hasUrl=(typeof macroUrl==='function')&&!!macroUrl();
  return '<div class="goc-wake">'
    +'<div class="wake-left"><span class="wake-lbl">⏰ 기상 알람</span>'
    +'<b class="wake-time">'+wTime+'</b>'
    +'<small class="wake-gap-lbl">출발 '+gap+'분 전</small></div>'
    +'<div class="wake-btns">'
    +'<button type="button" class="btn wake-minus" onclick="adjustWakeGap(-5)">-5</button>'
    +'<button type="button" class="btn wake-plus" onclick="adjustWakeGap(5)">+5</button>'
    +'<button type="button" class="btn pri wake-macro" onclick="registerWakeAlarm(\''+wTime+'\',\''+leaveStr+'\')">'+(hasUrl?'매트로이드 등록':'알람 연동')+'</button>'
    +'</div></div>';
}
function applyScale(){document.documentElement.style.fontSize=(16*pref().scale/100)+'px';}
function bindPref(){
  const map={prefAlarm:'alarm',prefMeal:'meal',prefExtra:'extra',prefScale:'scale'};
  Object.keys(map).forEach(id=>{
    const el=document.getElementById(id); if(!el||el.dataset.bound)return;
    el.dataset.bound=1; el.value=String(pref()[map[id]]);
    el.onchange=()=>{const _v=(typeof el.value==='string'&&/^\d+(\.\d+)?$/.test(el.value.trim()))?Number(el.value.trim()):NaN;if(!isFinite(_v)||_v<=0)return; /* 261221-1903A 편의설정 빈값·지수·16진이면 기준값 오염 방지 */ S.pref=pref();S.pref[map[id]]=_v;save();applyScale();try{renderHero();}catch(e){}};
  });
}
setInterval(bindPref,1500);
setTimeout(applyScale,800);

/* 광안·호포 날씨와 주간 날씨 (261217-108: 표시명·좌표는 STN_LABEL·PLACE_CFG) */
let _wxPlace=null;   /* 내부 키: 'gwangan'|'hopo' */
/* 261220-HQ662: 저장된 날씨를 먼저 보여주고 뒤에서 갱신 */
function wxPlaceCachedHTML(place){
  try{const o=JSON.parse(localStorage.getItem('wxPlace.v1.'+place)||'null');
    if(o&&typeof o.html==='string'&&o.html)return o.html;}catch(e){}
  return stnLabel(place)+' 날씨 불러오는 중…';
}
function wxKeyOf(o){return (o==='hopo')?'hopo':'gwangan';}
function wxPlaceHTML(dt){
  const place=_wxPlace||wxKeyOf(S.office);
  return '<div style="margin:10px 14px 0">'
    +'<div style="display:flex;gap:6px">'
    +['gwangan','hopo'].map(k=>'<button class="btn" style="flex:1;padding:7px 0;font-size:13px;'+(k===place?'background:var(--accent);color:var(--on-accent,#fff)':'')+'" onclick="_wxPlace=\''+k+'\';renderHero()">'+stnLabel(k)+' 날씨</button>').join('')
    +'<button class="btn" style="flex:1;padding:7px 0;font-size:13px" onclick="loadWeekWx(this)">주간 날씨</button></div>'
    +'<div id="wxPlaceNow" style="margin-top:8px;font-size:13px">'+wxPlaceCachedHTML(place)+'</div>'
    +'<div id="wxWeek" style="margin-top:6px;font-size:12.5px;line-height:1.8"></div></div>'
    +'';
}
setInterval(()=>{const el=document.getElementById('wxPlaceNow');if(el&&!el.dataset.loading){el.dataset.loading=1;loadPlaceWx(_wxPlace||wxKeyOf(S.office));}},300);
async function loadPlaceWx(place){
  try{const o=JSON.parse(localStorage.getItem('wxPlace.v1.'+place)||'null');
    if(o&&o.at&&Date.now()-o.at<5*60*1000)return;}catch(e){}
  const _pc=_lkObj(typeof PLACE_CFG!=='undefined'?PLACE_CFG:null);
  const [lat,lon]=_lkObj(_pc.wxPlaces)[place]||[_pc.wxLat,_pc.wxLon];
  const pname=stnLabel(place);
  if(_lkNum(lat)===null||_lkNum(lon)===null){const el=document.getElementById('wxPlaceNow');if(el)el.textContent=pname+' 날씨를 불러오지 못했어요';return;}
  try{
    const r=await fetch('https://api.open-meteo.com/v1/forecast?latitude='+lat+'&longitude='+lon+'&current=temperature_2m,precipitation,weather_code&hourly=precipitation_probability&timezone=Asia%2FSeoul&forecast_days=1');
    const j=_lkObj(await r.json());
    const el=document.getElementById('wxPlaceNow'); if(!el)return;
    const cur=_lkObj(j.current),temp=_lkNum(cur.temperature_2m);
    if(temp===null)throw new Error('wx shape');
    const _probs=Array.isArray(_lkObj(j.hourly).precipitation_probability)?j.hourly.precipitation_probability:[];
    const _prob=_lkNum(_probs[new Date().getHours()]);
    const prob=_prob===null?null:Math.max(0,Math.min(100,Math.round(_prob)));
    el.innerHTML=pname+' 지금 <b>'+Math.round(temp)+'°</b>'
      +(prob!=null?' · 비 올 확률 <b>'+prob+'%</b>':'')
      +((_lkNum(cur.precipitation)||0)>0?' · 비 오는 중':'');
    try{localStorage.setItem('wxPlace.v1.'+place,JSON.stringify({at:Date.now(),html:el.innerHTML}))}catch(e){}
  }catch(e){const el=document.getElementById('wxPlaceNow');
    if(el&&el.textContent.indexOf('불러오는 중')>=0)el.textContent=pname+' 날씨를 불러오지 못했어요';}
}
async function loadWeekWx(btn){
  const place=_wxPlace||wxKeyOf(S.office);
  const _pc2=_lkObj(typeof PLACE_CFG!=='undefined'?PLACE_CFG:null);
  const [lat,lon]=_lkObj(_pc2.wxPlaces)[place]||[_pc2.wxLat,_pc2.wxLon];
  const box=document.getElementById('wxWeek');
  if(_lkNum(lat)===null||_lkNum(lon)===null){if(box)box.textContent='주간 날씨를 불러오지 못했어요';return;} if(box)box.textContent='주간 날씨 불러오는 중…';
  try{
    const r=await fetch('https://api.open-meteo.com/v1/forecast?latitude='+lat+'&longitude='+lon+'&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&timezone=Asia%2FSeoul&forecast_days=7');
    const j=_lkObj(await r.json()),daily=_lkObj(j.daily);
    const dow=['일','월','화','수','목','금','토'];
    const times=Array.isArray(daily.time)?daily.time:[];
    if(!times.length)throw new Error('wx daily');
    const _arr=k=>Array.isArray(daily[k])?daily[k]:[];
    const _fmt=v=>{const n=_lkNum(v);return n===null?'-':Math.round(n);};
    if(box)box.innerHTML=times.map((t,i)=>{
      const d=new Date(String(t)+'T00:00:00');
      if(isNaN(d.getTime()))return '';
      const _pr=_lkNum(_arr('precipitation_probability_max')[i]);
      return (d.getMonth()+1)+'/'+d.getDate()+' '+dow[d.getDay()]+'요일 · 최고 '+_fmt(_arr('temperature_2m_max')[i])+'° 최저 '+_fmt(_arr('temperature_2m_min')[i])+'° · 비 올 확률 '+(_pr===null?'-':Math.max(0,Math.min(100,Math.round(_pr))))+'%';
    }).filter(Boolean).join('<br>');
  }catch(e){if(box)box.textContent='주간 날씨를 불러오지 못했어요';}
}
/* 지금 타는 조각 강조와 다음 근무, 다이아 그림 바로가기 */
function pieceNowHTML(dt,e){
  const legs=diaLegsNorm(dt,e);if(!legs)return '';
  const groups=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  const kinds=pieceKinds(dt,e)||[];
  const split=pieceSplit(dt,e,kinds);
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const bp=String(ST[String(num)]||'00:00').split(':').map(Number);
  const base=bp[0]*60+bp[1];
  const nowMin=new Date().getHours()*60+new Date().getMinutes();
  /* 출근 기준 경과 분: 비번 날은 자정을 지난 오늘로 계산 */
  let nowOff=nowMin-base;
  if(e.t==='rest')nowOff=nowMin+(1440-base);
  else if(nowOff<-360)nowOff+=1440;
  const isToday=key(dt)===key(new Date());
  let curIdx=-1,nextIdx=-1;
  kinds.forEach((k,i)=>{
    if(isToday&&nowOff>=k.startOff&&nowOff<=k.endOff)curIdx=i;
    if(nextIdx<0&&k.startOff>nowOff)nextIdx=i;
  });
  let h='<div style="margin:8px 14px 0;font-size:13px;line-height:1.9">';
  kinds.forEach((k,i)=>{
    const mark=i===curIdx?'▶ 지금 타는 중 ':'';
    const when=split?(split.today.includes(i)?'오늘 ':'전날 야간 '):'';
    const style=i===curIdx?'background:rgba(255,255,255,.28);border-radius:8px;padding:2px 8px;font-weight:800':'';
    h+='<div style="'+style+'">'+mark+when+(i+1)+'조각 '+(k.kind?'<b>'+k.kind+'</b>':'')+dirBadge(k.dir)+'</div>';
  });
  if(curIdx>=0&&curIdx+1<kinds.length)h+='<div>다음 근무는 '+(curIdx+2)+'조각 '+(kinds[curIdx+1].kind?'<b>'+kinds[curIdx+1].kind+'</b>':'')+'예요</div>';
  else if(nextIdx>=0&&isToday)h+='<div>다음 근무는 '+(nextIdx+1)+'조각 '+(kinds[nextIdx].kind?'<b>'+kinds[nextIdx].kind+'</b>':'')+'예요</div>';
  else if(isToday)h+='<div>오늘 조각 근무는 끝났어요</div>';
  h+='<button class="btn" style="width:100%;margin-top:8px" onclick="openDiaSheet()">다이아 그림 보기</button></div>';
  return h;
}

/* 오늘 근무 카드: 기본 3줄 요약 + 자세히 보기 접기 (정보는 접기 안에 보존) */
function todayWorkHTML(dt,e){
  const p=diaPieces(dt,e);
  if(!p)return pieceLineHTML(dt,e)+pieceNowHTML(dt,e)+sleepDurHTML(dt,e)+handoverHTML(dt,e)+lastTrainWarnHTML(dt,e)+waitInfoHTML(dt,e)+mealChanceHTML(dt,e);
  const legs=diaLegsNorm(dt,e);
  const groups=[];let cur=null;
  if(legs)legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  const kinds=pieceKinds(dt,e)||[];
  const split=pieceSplit(dt,e,kinds);
  const nowMin=new Date().getHours()*60+new Date().getMinutes();
  const isToday=key(dt)===key(new Date());
  const numTW=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const bpTW=String(ST[String(numTW)]||'00:00').split(':').map(Number);
  const baseTW=bpTW[0]*60+bpTW[1];
  let nowOff=nowMin-baseTW;
  if(e.t==='rest')nowOff=nowMin+(1440-baseTW);
  else if(nowOff<-360)nowOff+=1440;
  let curIdx=-1,nextIdx=-1;
  kinds.forEach((k,i)=>{
    if(isToday&&nowOff>=k.startOff&&nowOff<=k.endOff)curIdx=i;
    if(nextIdx<0&&k.startOff>nowOff)nextIdx=i;
  });
  const finished=isToday&&curIdx<0&&nextIdx<0&&groups.length>0;
  // ① 조각 구성 한 줄 (비번은 오늘 새벽과 전날 야간 구분)
  let h;
  if(split){
    const tn=pieceKindNames(kinds,split.today),pn=pieceKindNames(kinds,split.prev);
    h='<div style="margin:10px 14px 0;font-size:13px;line-height:1.7">오늘은 '
      +(split.today.length===1&&tn.length===1?'<b>'+tn[0]+'</b>뿐이에요':'새벽 <b>'+split.today.length+'조각</b> 근무예요')
      +inoutBadge(dt,e)
      +(pn.length?'<br><span style="color:var(--ink-3)">전날 야간은 '+pn.join('과 ')+'였어요</span>':'')
      +'</div>';
  }else{
    h='<div style="margin:10px 14px 0;font-size:13px;line-height:1.7">오늘은 <b>'+p.pieces.length+'조각</b> 근무예요'+inoutBadge(dt,e)+'</div>';
  }
  // ② 지금 상태 한 줄 (+실시간 카운트)
  if(finished)h+='<div style="margin:4px 14px 0;font-size:13px"><b>수고하셨어요</b> · 오늘 조각 근무는 끝났어요</div>';
  else if(curIdx>=0)h+='<div style="margin:4px 14px 0;font-size:13px">▶ 지금 '+(curIdx+1)+'조각 '+(kinds[curIdx]&&kinds[curIdx].kind?'<b>'+kinds[curIdx].kind+'</b> ':'')+'타는 중이에요</div>';
  else if(nextIdx>=0&&isToday)h+='<div style="margin:4px 14px 0;font-size:13px">다음은 '+(nextIdx+1)+'조각 '+(kinds[nextIdx]&&kinds[nextIdx].kind?'<b>'+kinds[nextIdx].kind+'</b>':'')+'예요</div>';
  if(!finished)h+=pieceLineHTML(dt,e).replace(/^<div[^>]*>오늘은[\s\S]*?<\/div>/,'');
  // ③ 꼭 필요한 다음 행동 한 줄
  if(finished){const nw=nextWorkTxt(dt); if(nw)h+='<div style="margin:4px 14px 0;font-size:13px">'+nw+'</div>';}
  else if(curIdx>=0&&curIdx+1<kinds.length)h+='<div style="margin:4px 14px 0;font-size:13px">다음 근무는 '+(curIdx+2)+'조각 '+(kinds[curIdx+1].kind?'<b>'+kinds[curIdx+1].kind+'</b>':'')+'예요</div>';
  h+='<div style="margin:8px 14px 0"><button class="btn" style="width:100%" onclick="openDiaSheet()">다이아 그림 보기</button></div>';
  // 자세히 보기: 조각 한 줄씩(종류·하차역·뒤 대기 합침) + 나머지 안내 전부
  const pieceRows=groups.map((g,i)=>{
    const last=g[g.length-1];
    let wait='';
    if(i<groups.length-1){
      const gap=groups[i+1][0].off-(last.off+(last.end-last.start));
      if(gap>0)wait=' · 뒤 대기 '+Math.floor(gap/60)+'시간 '+(gap%60)+'분';
    }
    const mark=i===curIdx?'▶ ':'';
    const when=split?(split.today.includes(i)?'오늘 ':'전날 야간 '):'';
    return '<div>'+mark+when+(i+1)+'조각 '+(kinds[i]&&kinds[i].kind?'<b>'+kinds[i].kind+'</b> ':'')+(kinds[i]?dirBadge(kinds[i].dir):'')+' · '+diaStnName(last.to)+(diaIsGyodae(last.to)?'역 하차':(i===groups.length-1?' 입고':' 회차'))+wait+'</div>';
  }).join('');
  const detail=(pieceRows?'<div style="margin:8px 14px 0;font-size:13px;line-height:1.9">'+pieceRows+'</div>':'')
    +sleepDurHTML(dt,e)+lastTrainWarnHTML(dt,e)+mealChanceHTML(dt,e);
  if(detail)h+='<details style="margin:8px 14px 4px"><summary style="cursor:pointer;font-size:13px;font-weight:700;list-style:none">자세히 보기</summary>'+detail+'</details>';
  return h;
}
function openDiaSheet(){
  const tab=document.querySelector('button[data-p="cal"]');
  if(tab)tab.click();
  setTimeout(()=>{ openSheet(new Date()); },350);
}

/* 좌우 스와이프: 탭 이동, 달력에서는 달 이동 */
function bindSwipe(){
  let sx=0,sy=0,skip=false,maxDy=0;
  const inHScroll=el=>{
    for(let n=el;n&&n!==document.body;n=n.parentElement){
      if(n.scrollWidth>n.clientWidth+4){
        const ox=getComputedStyle(n).overflowX;
        if(ox==='auto'||ox==='scroll')return true;
      }
    }
    return false;
  };
  document.addEventListener('touchstart',ev=>{
    sx=ev.touches[0].clientX; sy=ev.touches[0].clientY; maxDy=0;
    /* 261216-266: 작은 달력·날짜 줄·히어로·가로 목록·팝업 안 시작은 탭 전환 금지 */
    const t=ev.target;
    skip=ev.touches.length!==1
      /* 261222-SWIPE1: 달력 격자 안은 달 이동, 그 밖은 탭 이동 */
      ||!!(t&&t.closest&&t.closest('.weekstrip,#heroCard,.cal,.sheet,.pop,.toolpop,nav,.subnav,.seg,.styleopts,.pickrow,.qstrip,.nearchips,.fchips,input,select,textarea,[data-noswipe]'))
      ||!!(t&&inHScroll(t));
  },{passive:true});
  document.addEventListener('touchmove',ev=>{
    if(skip||ev.touches.length!==1)return;
    maxDy=Math.max(maxDy,Math.abs(ev.touches[0].clientY-sy));
    if(maxDy>45)skip=true; /* 세로 움직임이 섞이면 취소 */
  },{passive:true});
  document.addEventListener('touchend',ev=>{
    if(skip){skip=false;return;}
    if(typeof uiCfg==='function'&&!uiCfg().tabSwipe)return;
    const dx=ev.changedTouches[0].clientX-sx;
    const dy=ev.changedTouches[0].clientY-sy;
    if(Math.abs(dx)<64||Math.abs(dy)>45||Math.abs(dx)<Math.abs(dy)*2.2)return; /* 261222-SWIPE1: 110은 폰에서 안 느껴져 64로 */
    const cur=document.querySelector('nav button.on');
    if(!cur)return;
    const tabs=[...document.querySelectorAll('nav button[data-p]')].filter(b=>b.style.display!=='none');
    const i=tabs.indexOf(cur);
    const next=tabs[i+(dx<0?1:-1)];
    if(next){window._paneDir=dx<0?1:-1;next.click();}
  },{passive:true});
}
setTimeout(bindSwipe,1000);

/* 야간 박 */
function sleepPlace(num){
  num=Number(num);
  if(num===1||num===2)return stnLabel('yangsan')+' 양산박';
  if(num>=3&&num<=16)return stnLabel('hopo')+'박';
  if(num===17)return stnLabel('gwangan')+'박';
  if(num===18)return '전포박';
  return '';
}
function sleepBadge(num){
  const p=sleepPlace(num); if(!p)return '';
  return '<span style="display:inline-block;padding:2px 10px;border-radius:10px;background:rgba(255,255,255,.3);font-size:12px;font-weight:800;margin-left:8px">'+p+'</span>';
}

/* 수면 시간, 교대 위치, 한 달 요약, 막차 경고, 근무 바꾸기 */
function sleepDurHTML(dt,e){
  if(e.t!=='night'&&e.t!=='rest')return ''; /* 261222 주간에 박 수면 금지 */
  const num=e.prevNight||e.n; if(!num)return '';
  const legs=diaLegsNorm(dt,e); if(!legs)return '';
  const groups=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  if(groups.length<2)return '';
  let best=0;
  for(let i=0;i<groups.length-1;i++){
    const gap=groups[i+1][0].start-groups[i][groups[i].length-1].end;
    if(gap>best)best=gap;
  }
  if(best<120)return '';
  const p=sleepPlace(num);
  return '<div style="margin:8px 14px 0;font-size:13px">'+(p||'박')+'에서 잘 수 있는 시간 약 <b>'+Math.floor(best/60)+'시간 '+(best%60)+'분</b>이에요</div>';
}
function handoverHTML(dt,e){
  const legs=diaLegsNorm(dt,e); if(!legs)return diaHandoverHTML(dt,e); /* 261220-98 교대 다이아 정보 연결 */
  const groups=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  const lines=groups.map((g,i)=>{
    const last=g[g.length-1];
    return (i+1)+'조각은 '+last.to+'역에서 내려요';
  });
  return '<div style="margin:8px 14px 0;font-size:13px;line-height:1.8">'+lines.join('<br>')+'</div>'+diaHandoverHTML(dt,e);
}
function monthSummaryHTML(){
  const now=new Date();let night=0,day=0,meal=0,maxWait=0;const sleep={};
  for(let d=1;d<=31;d++){
    const dt=new Date(now.getFullYear(),now.getMonth(),d);
    if(dt.getMonth()!==now.getMonth())break;
    const e=entry(dt); if(!e)continue;
    if(e.t==='night'){night++;const p=sleepPlace(e.n);if(p)sleep[p]=(sleep[p]||0)+1;}
    if(e.t==='day')day++;
    try{
      const m=mealChanceHTML(dt,e);
      if(m&&m.includes('가능'))meal++;
      const legs=diaLegsNorm(dt,e);
      if(legs){const groups=[];let cur=null;
        legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
        for(let i=0;i<groups.length-1;i++){const gap=groups[i+1][0].start-groups[i][groups[i].length-1].end;if(gap>maxWait&&gap<600)maxWait=gap;}
      }
    }catch(err){}
  }
  const sleepTxt=Object.keys(sleep).map(k=>k+' '+sleep[k]+'번').join(' · ');
  return '<div style="margin:8px 14px 0;font-size:13px;line-height:1.8">이번 달 주간 '+day+'번 · 야간 '+night+'번<br>'
    +(sleepTxt?sleepTxt+'<br>':'')
    +'밥 먹을 수 있는 날 '+meal+'일 · 가장 긴 대기 '+Math.floor(maxWait/60)+'시간 '+(maxWait%60)+'분</div>';
}
function lastTrainWarnHTML(dt,e){
  const cfg=commuteCfg();
  if(cfg.mode==='car')return '';
  const st=ST[String(e.n)]||'';
  if(!st)return '';
  const [h,m]=st.split(':').map(Number);
  const leave=h*60+m-(cfg.walk+cfg.ride+cfg.buf);
  if(leave<330)return '<div style="margin:8px 14px 0;color:#c0392b;font-weight:700;font-size:13px">첫차보다 일찍 나가야 해요. 다른 길을 확인하세요</div>';
  return '';
}
function swapFinderHTML(){
  return '<div style="margin:8px 14px 0;font-size:13px">'
    +'<label style="font-size:11.5px;color:var(--ink-2)">몇 시까지 마치고 싶어요'
    +'<input type="time" id="swapEnd" value="18:00" style="width:100%;padding:9px;font-size:14px;border-radius:10px;margin-top:4px;background:var(--card);color:var(--ink);border:1px solid var(--line)"></label>'
    +'<button class="btn" style="width:100%;margin-top:8px" onclick="findSwap()">바꿀 다이아 찾기</button>'
    +'<div id="swapOut" style="margin-top:8px;line-height:1.8"></div></div>';
}
function findSwap(){
  const _se=document.getElementById('swapEnd');
  const endVal=(_se&&_se.value)||'18:00';
  let [eh,em]=endVal.split(':').map(Number);
  if(!isFinite(eh)||!isFinite(em)){eh=18;em=0;}
  const limit=eh*60+em;
  const today=new Date();
  const out=[];
  Object.keys(ST).map(Number).sort((a,b)=>a-b).forEach(n=>{
    const cm=commuteRows(n,today); if(!cm||!cm.end)return;
    const [h,m]=cm.end.split(':').map(Number);
    const endMin=h*60+m;
    const night=n<=18;
    const endAbs=night?endMin+1440:endMin;
    if(!night&&endMin<=limit){
      const st=ST[String(n)];
      /* 11시간 휴양: 이 다이아 퇴근 뒤 11시간이 지나야 다음 근무 출근 가능 */
      const nextStart=endMin+11*60;
      const nh=Math.floor(nextStart/60)%24, nm=nextStart%60;
      const nextTxt=String(nh).padStart(2,'0')+':'+String(nm).padStart(2,'0');
      out.push(n+'다이아 주간 · 출근 '+st+' · 퇴근 '+cm.end+' · 다음 근무는 '+nextTxt+' 이후 출근이면 휴양 11시간 안 걸려요');
    }
  });
  const box=document.getElementById('swapOut');
  if(box)box.innerHTML=out.length?out.slice(0,12).join('<br>'):'그 시각까지 마치는 주간 다이아가 없어요';
}

/* 261216-258: 입사일자·단독근무 시작일 연동 */
function elapsedOf(dateStr){
  if(!dateStr)return null;
  const a=D(dateStr),now=new Date();now.setHours(0,0,0,0);
  if(isNaN(a)||a>now)return null;
  let y=now.getFullYear()-a.getFullYear(),m=now.getMonth()-a.getMonth(),d=now.getDate()-a.getDate();
  if(d<0){m--;d+=new Date(now.getFullYear(),now.getMonth(),0).getDate();}
  if(m<0){y--;m+=12;}
  const total=Math.round((now-a)/86400000);
  return {y:y,m:m,d:d,total:total,text:(y?y+'년 ':'')+(m?m+'개월 ':'')+d+'일 (총 '+total.toLocaleString()+'일)'};
}
function profDateLine(){
  const h=elapsedOf(S.hireDate),so=elapsedOf(S.soloDate);
  if(!h&&!so)return '';
  return [h?'근속 '+h.text:'',so?'단독근무 '+so.text:''].filter(Boolean).join(' · ');
}
function renderProfDates(fill){
  const hi=document.getElementById('profHire'),so=document.getElementById('profSolo'),note=document.getElementById('profDateNote');
  if(fill&&hi)hi.value=S.hireDate||'';
  if(fill&&so)so.value=S.soloDate||'';
  if(note){
    const line=profDateLine();
    note.innerHTML=line?('<b>'+line+'</b><br>집계 탭과 연차 화면에도 같은 숫자로 보여요. 연차·촉진 개수는 근속 구간별 기준 확인이 필요해, 지금은 확인된 각 6개로 계산해요.')
      :'입사일자와 단독근무 시작일을 넣으면 근속·단독근무 경과가 집계와 연차 화면에 연동돼요.';
  }
  const lv=document.getElementById('lvProfLine');
  if(lv){
    const line=profDateLine();
    lv.innerHTML=line?('<b>'+line+'</b> · 연차·촉진 개수는 근속 구간별 기준 확인 필요라 확인된 각 6개로 계산해요.')
      :'입사일자를 넣으면 근속이 여기 연동돼요. <button type="button" class="btn" style="width:auto;padding:3px 10px;font-size:12px" onclick="goPane(\'set\');setTimeout(()=>{const c=document.getElementById(\'profileCard\');if(c){c.scrollIntoView({behavior:\'smooth\'});c.classList.add(\'set-flash\');setTimeout(()=>c.classList.remove(\'set-flash\'),1800);}},80)">설정에서 입력</button>';
  }
}
function saveProfDates(){
  const hi=document.getElementById('profHire'),so=document.getElementById('profSolo');
  const today=key(new Date());
  const _vd=v=>{if(!/^\d{4}-\d{2}-\d{2}$/.test(v))return false;const p=v.split('-').map(Number);const d=new Date(p[0],p[1]-1,p[2]);return d.getFullYear()===p[0]&&d.getMonth()===p[1]-1&&d.getDate()===p[2];}; /* 261221-2125A 깨진 날짜 저장 방지 */
  if(hi&&hi.value&&!_vd(hi.value)){toast('입사일자 날짜가 올바르지 않아요');hi.value=S.hireDate||'';return false;}
  if(so&&so.value&&!_vd(so.value)){toast('단독근무 시작일 날짜가 올바르지 않아요');so.value=S.soloDate||'';return false;}
  if(hi&&hi.value&&hi.value>today){toast('입사일자는 오늘보다 뒤일 수 없어요');hi.value=S.hireDate||'';return false;}
  if(so&&so.value&&so.value>today){toast('단독근무 시작일은 오늘보다 뒤일 수 없어요');so.value=S.soloDate||'';return false;}
  if(hi&&so&&hi.value&&so.value&&so.value<hi.value){toast('단독근무 시작일이 입사일자보다 빨라요');so.value=S.soloDate||'';return false;}
  if(hi)S.hireDate=hi.value||'';
  if(so)S.soloDate=so.value||'';
  save();renderProfDates(false);
  try{renderStat();renderLeaveYear();}catch(e){}
  return true;
}
/* 내 정보 등록 */
function bindProfile(){
  const id=document.getElementById('profId'),emp=document.getElementById('profEmp'),nm=document.getElementById('profName'),btn=document.getElementById('btnProfSave');
  if(!emp||!btn||btn.dataset.bound)return;
  btn.dataset.bound=1;
  if(id)id.value=S.uid||''; emp.value=S.emp||''; if(nm)nm.value=S.my||'';
  try{renderProfDates(true);}catch(e){}
  ['profHire','profSolo'].forEach(k=>{const el=document.getElementById(k);if(el)el.onchange=saveProfDates;});
  btn.onclick=()=>{
    if(!saveProfDates())return;
    if(id)S.uid=id.value.trim(); S.emp=emp.value.trim(); S.my=(nm?nm.value:'').trim(); save();
    const _pn=document.getElementById('profNote'); if(_pn)_pn.textContent='저장했어요. '+(S.my||'이름 없음')+(S.emp?' · 사번 '+S.emp:'');
  };
}
setInterval(bindProfile,1500);

/* 처음 쓰는 사람 안내 */
function setupGuideHTML(){
  if(S.my&&S.emp){ if(S.ownPat&&!S.patSet){ return '<div style="margin:0 0 12px;border-radius:20px;background:var(--card);border:1px solid var(--line);color:var(--ink);padding:16px"><div style="font-weight:800;font-size:16px">내 교번 맞추기</div><div style="font-size:13px;line-height:1.8;margin-top:6px">설정의 <b>내 교번 설정</b>에서 기준 날짜와 그날 근무를 고르면 달력이 내 교번으로 맞춰져요.</div><button class="btn" style="width:100%;margin-top:10px" onclick="document.querySelector(\'button[data-p=set]\').click()">설정에서 맞추기</button></div>'; } return ''; }
  return '<div style="margin:0 0 12px;border-radius:20px;background:var(--card);border:1px solid var(--line);color:var(--ink);padding:16px">'
    +'<div style="font-weight:800;font-size:16px">처음 오셨나요</div>'
    +'<div style="font-size:13px;line-height:1.8;margin-top:6px">설정에서 아이디·사번·이름을 등록하고, 사업소와 조, 집 근처 출발역을 고르면 본인 근무로 맞춰져요.</div>'
    +'<button class="btn" style="width:100%;margin-top:10px" onclick="document.querySelector(\'button[data-p=set]\').click()">설정에서 등록하기</button></div>';
}

/* @@SH-SLICE-END@@ */
