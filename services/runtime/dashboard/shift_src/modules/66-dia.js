/* --- 원문 1834-2267행: 다이아 조각·교대 --- */
function _diaMin(v){const m=/^(\d{1,2}):(\d{2})$/.exec(typeof v==='string'?v:'');if(!m)return null;const h=Number(m[1]),mi=Number(m[2]);return (h>=0&&h<=23&&mi>=0&&mi<=59)?h*60+mi:null;}
function _diaObj(x){return x&&typeof x==='object'&&!Array.isArray(x)?x:{};}
function tickLiveCounts(){
  document.querySelectorAll('.livecount').forEach(el=>{
    if(el.dataset.list){
      let items=[]; try{items=JSON.parse(el.dataset.list);}catch(e){items=[];}
      if(!Array.isArray(items))items=[];
      const now=new Date();
      let target=null,label='';
      for(const it of items){
        if(!it||typeof it!=='object')continue;
        const mins=_diaMin(it.t); if(mins===null)continue;
        const d=new Date(now); d.setHours(Math.floor(mins/60),mins%60,0,0);
        if(d>now){target=d;label=typeof it.label==='string'?it.label:'';break;}
      }
      const txt=el.querySelector('.lc-txt'),bar=el.querySelector('.lc-bar'),lab=el.querySelector('.lc-label');
      if(!txt||!bar||!lab)return;
      if(!target){lab.textContent='오늘 근무';txt.textContent='다 끝났어요';bar.style.width='100%';return;}
      lab.textContent=label;
      const diff=Math.round((target-now)/1000);
      const hh=Math.floor(diff/3600),mm=Math.floor(diff%3600/60),ss=diff%60;
      txt.textContent=(hh?hh+'시간 ':'')+mm+'분 '+String(ss).padStart(2,'0')+'초 남음';
      bar.style.width=Math.max(0,Math.min(100,100-diff/7200*100))+'%';
      return;
    }
    const _mins=_diaMin(el.dataset.t);
    const txt=el.querySelector('.lc-txt'),bar=el.querySelector('.lc-bar');
    if(_mins===null||!txt||!bar)return;
    const target=new Date(); target.setHours(Math.floor(_mins/60),_mins%60,0,0);
    let diff=Math.round((target-Date.now())/1000);
    if(diff>0){
      const hh=Math.floor(diff/3600),mm=Math.floor(diff%3600/60),ss=diff%60;
      txt.textContent=(hh?hh+'시간 ':'')+mm+'분 '+String(ss).padStart(2,'0')+'초 남음';
      const pct=Math.max(0,Math.min(100,100-diff/7200*100));
      bar.style.width=pct+'%';
    }else if(el.dataset.after){
      const lab=el.querySelector('.lc-label'); if(lab)lab.textContent='퇴근';
      txt.textContent=el.dataset.after;
      bar.style.width='100%';
    }else{
      const ago=-diff,mm=Math.floor(ago/60);
      txt.textContent=mm?mm+'분 지났어요':'지금이에요';
      bar.style.width='100%';
    }
  });
}
setInterval(tickLiveCounts,1000);

/* 다이아 조각: 승차·출고 시작 덩어리. 출근 시각 기준으로 정렬한다. */
function diaPieces(dt,e){
  e=_diaObj(e);
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  if(!num||typeof DATA==='undefined'||!DATA||!DATA.tr||typeof S==='undefined'||!S)return null;
  const tr=DATA.tr[S.office]; if(!tr||typeof tr!=='object')return null;
  const _dk=(typeof dayKindFor==='function')?dayKindFor(dt):'평일';
  const dk=_dk==='토요일'?'토요일':_dk==='공휴일'?'공휴일':'평일';
  const raw=(tr[dk]&&typeof tr[dk]==='object')?tr[dk][String(num)]:null;
  const rows=Array.isArray(raw)?raw.filter(r=>Array.isArray(r)&&_diaMin(typeof r[1]==='string'?r[1]:'')!==null):[];
  if(!rows.length)return null;
  const stt=(typeof ST!=='undefined'&&ST?ST[String(num)]:null)||(typeof DIA_T!=='undefined'&&DIA_T[String(num)]&&DIA_T[String(num)].s)||'00:00';
  const base=_diaMin(stt); const _base=base===null?0:base;
  const pieces=rows.map(r=>{
    const mins=_diaMin(r[1]);
    let off=mins-_base; if(off<-360)off+=1440;
    return {kind:typeof r[0]==='string'?r[0]:'',time:String(Math.floor(mins/60)).padStart(2,'0')+':'+String(mins%60).padStart(2,'0'),mins:mins,off:off};
  }).sort((a,b)=>a.off-b.off);
  if(!pieces.length)return null;
  return {num:num,pieces:pieces};
}
function pieceLineHTML(dt,e){
  const p=diaPieces(dt,e); if(!p)return '';
  const kinds0=pieceKinds(dt,e)||[];
  const split0=pieceSplit(dt,e,kinds0);
  let h;
  if(split0){
    const tn=pieceKindNames(kinds0,split0.today),pn=pieceKindNames(kinds0,split0.prev);
    h='<div style="margin:10px 14px 0;font-size:13px;line-height:1.7">오늘은 '
      +(split0.today.length===1&&tn.length===1?'<b>'+tn[0]+'</b>뿐이에요':'새벽 <b>'+split0.today.length+'조각</b> 근무예요')
      +inoutBadge(dt,e)
      +(pn.length?'<br><span style="color:var(--ink-3)">전날 야간은 '+pn.join('과 ')+'였어요</span>':'')
      +'</div>';
  }else{
    h='<div style="margin:10px 14px 0;font-size:13px">오늘은 <b>'+p.pieces.length+'조각</b> 근무예요'+inoutBadge(dt,e)+'</div>';
  }
  if(key(dt)===key(new Date())||(e.t==='rest'&&key(addD(dt,-1))===key(new Date()))){
    const items=(e.t==='rest')?[]:p.pieces.map((x,i)=>({t:x.time,label:'다음 사업 '+(i+1)+'조각 '+x.kind+'까지'}));
    const c=commuteRows(p.num,dt);
    if(c&&c.end)items.push({t:c.end,label:'퇴근까지'});
    h+='<div class="livecount" data-list=\''+JSON.stringify(items)+'\' style="margin:10px 14px 0">'
      +'<div style="display:flex;justify-content:space-between;font-size:12.5px"><span class="lc-label">다음 근무까지</span><b class="lc-txt">계산 중</b></div>'
      +'<div style="height:6px;border-radius:3px;background:var(--line);overflow:hidden;margin-top:5px">'
      +'<i class="lc-bar" style="display:block;height:100%;width:0;border-radius:3px;background:var(--accent,#c96442);transition:width 1s linear"></i></div></div>';
  }
  return h;
}

/* 261216-268 교대는 광안·호포만. 장산·양산중앙역 종착은 회차·출고·입고로 표시 */
function diaStnName(s){return s==='양산'?stnLabel('yangsan'):(s==='광안'?stnLabel('gwangan'):(s==='호포'?stnLabel('hopo'):(s==='장산'?stnLabel('jangsan'):s)));}
function diaIsGyodae(s){return s==='광안'||s==='호포';}
function diaWaitPlace(a,b){if(a===b)return a;if(!diaIsGyodae(a)&&diaIsGyodae(b))return b;return a;}
function diaStartWord(s){return diaIsGyodae(s)?'승차':'출고';}
function diaEndWord(s,isLast){return diaIsGyodae(s)?'하차':(isLast?'입고':'회차');}
/* 261216-269 야간 기상은 출근 1시간 전 */
function wakeBandTxt(n){const d=(typeof DIA_T!=='undefined')&&DIA_T[String(n)];if(!d||!d.s||!d.e)return '';
  const _s=_diaMin(d.s),_e=_diaMin(d.e); /* 261221-S1161A 깨진 시간값이면 빈 기상 문구 숨김, 시간표 무변경 */
  if(_s===null||_e===null||_s<=_e)return '';
  return ' <span style="font-weight:800;color:#3a4f8a">· 기상 '+wakeBeforeTxt(d.s)+'</span>';}
function wakeBeforeTxt(s){const mins=_diaMin(s);if(mins===null)return '';const w=((mins-60)%1440+1440)%1440;return String(Math.floor(w/60)).padStart(2,'0')+':'+String(w%60).padStart(2,'0');}
/* 회차시간과 양산중앙역발가락: 다이아 구간 자료에서 계산 */
function diaLegsNorm(dt,e){
  e=_diaObj(e);
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  if(!num||typeof diaRec!=='function'||typeof S==='undefined'||!S)return null;
  const rec=diaRec(S.office,dt,num);
  if(!rec||typeof rec!=='object'||!Array.isArray(rec.legs)||!rec.legs.length)return null;
  const stt=(typeof ST!=='undefined'&&ST?ST[String(num)]:null)||(typeof DIA_T!=='undefined'&&DIA_T[String(num)]&&DIA_T[String(num)].s)||'00:00';
  const _b=_diaMin(stt); const base=_b===null?0:_b;
  const toMin=t=>_diaMin(t);
  const legs=rec.legs.filter(l=>l&&typeof l==='object'&&toMin(l.dep)!==null&&toMin(l.arr)!==null).map(l=>{
    const d=toMin(l.dep),a=toMin(l.arr);
    const _dur=(a-d+1440)%1440,_rdur=(d-a+1440)%1440;
    const _swap=_rdur<_dur&&_rdur<180;
    const start=_swap?a:d,end=_swap?d:a;
    const fromStn=_swap?l.toStation:l.fromStation;
    const toStn=_swap?l.fromStation:l.toStation;
    let off=start-base; if(off<-360)off+=1440;
    return {train:l.train,board:!!l.board,from:fromStn,to:toStn,start:start,end:end,off:off,
      startTxt:String(Math.floor(start/60)%24).padStart(2,'0')+':'+String(start%60).padStart(2,'0')};
  }).sort((x,y)=>x.off-y.off);
  return legs.length?legs:null;
}
function turnInfoHTML(dt,e){
  const legs=diaLegsNorm(dt,e); if(!legs)return '';
  const turns=[];
  for(let i=0;i<legs.length-1;i++){
    const cur=legs[i],nxt=legs[i+1];
    if(cur.to===nxt.from&&(cur.to==='장산'||cur.to==='양산')){
      let gap=nxt.start-cur.end; if(gap<0)gap+=1440;
      if(gap>=0&&gap<=90)turns.push({stn:cur.to,gap:gap,at:nxt.startTxt});
    }
  }
  const kinds=pieceKinds(dt,e)||[];
  const splitT=pieceSplit(dt,e,kinds);
  let h='<div style="margin:10px 14px 0;font-size:13px">'
    +kinds.map((k,i)=>{
      const when=splitT?(splitT.today.includes(i)?'오늘 ':'전날 야간 '):'';
      return when+(i+1)+'조각 '+(k.kind?'<b>'+k.kind+'</b>':'')+dirBadge(k.dir);
    }).join('<br>');

  h+='</div>';
  return h;
}

/* 조각 종류 분류: 다섯 가지 모양 */
function pieceKinds(dt,e){
  const legs=diaLegsNorm(dt,e); if(!legs)return null;
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const rec=diaRec(S.office,dt,num);
  const groups=[]; let cur=null;
  legs.forEach(l=>{
    if(l.board||!cur){cur=[];groups.push(cur);}
    cur.push(l);
  });
  return groups.map(g=>{
    const seq=[g[0].from]; g.forEach(l=>{if(seq[seq.length-1]!==l.to)seq.push(l.to);});
    const key=seq.join('-');
    const has=s=>seq.includes(s);
    let kind;
    if(key==='광안-장산-광안')kind='장산발가락';
    else if(key==='호포-양산-호포')kind='양산중앙역발가락';
    else if(key==='광안-호포-광안')kind='광안호포 1시간';
    else if(key==='광안-장산-호포')kind='갈고리';
    else if(key==='광안-호포')kind='일자';
    else if(key==='호포-광안')kind='일자';
    else if(seq[0]==='광안'&&seq[seq.length-1]==='광안'&&has('양산')&&has('장산'))kind='깔끔한 한바퀴';
    else if(seq[0]==='호포'&&has('양산')&&has('장산')&&seq[seq.length-1]==='광안')kind='S자근무';
    else kind=''; /* 261216-255: 모르는 모양은 이름 없이 */
    const order={'양산':0,'호포':1,'광안':2,'장산':3};
    const dir=(order[g[0].to]>order[g[0].from])?dirLabel('jangsan'):dirLabel('yangsan');
    const lastL=g[g.length-1];
    return {kind:kind,seq:key,dir:dir,startOff:g[0].off,endOff:lastL.off+(lastL.end-lastL.start+1440)%1440,from:g[0].from,to:lastL.to};
  });
}

/* 261216-255: 비번 날 조각을 전날 야간과 오늘 새벽으로 나누기 */
function pieceSplit(dt,e,kinds){
  if(e.t!=='rest'||!kinds||!kinds.length)return null;
  const num=e.prevNight;if(!num)return null;
  const p=String(ST[String(num)]||'00:00').split(':').map(Number);
  const midOff=1440-(p[0]*60+p[1]); /* 자정 기준 */
  const prev=[],today=[];
  kinds.forEach((k,i)=>{(k.startOff>=midOff?today:prev).push(i);});
  return {prev:prev,today:today,midOff:midOff};
}
function pieceKindNames(kinds,idxs){
  const names=[];
  idxs.forEach(i=>{const k=kinds[i]&&kinds[i].kind;if(k&&!names.includes(k))names.push(k);});
  return names;
}
/* 입고·출고 배지: 다이아 자료의 표시(▲ 입고, ● 출고) 기준 */
function inoutBadge(dt,e){
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  if(!num||typeof diaRec!=='function')return '';
  const rec=diaRec(S.office,dt,num);
  if(!rec||!rec.marks||!rec.marks.length)return '';
  const hasIn=rec.marks.some(m=>m.type==='triangle');
  const hasOut=rec.marks.some(m=>m.type==='dot');
  const badge=t=>'<span style="display:inline-block;padding:1px 7px;border-radius:8px;background:var(--accent);color:var(--on-accent,#fff);font-size:11px;font-weight:700;margin-left:5px">'+t+'</span>';
  return (hasIn?badge('입고'):'')+(hasOut?badge('출고'):'');
}

function dirBadge(dir){
  const col=dir===dirLabel('jangsan')?'#2f6f4f':'#7a4a9e';
  return '<span style="display:inline-block;padding:1px 7px;border-radius:8px;background:'+col+';color:#fff;font-size:11px;font-weight:700;margin-left:4px">'+dir+'</span>';
}

/* 조각 사이 대기시간 */
function waitInfoHTML(dt,e){
  const legs=diaLegsNorm(dt,e); if(!legs)return '';
  const groups=[]; let cur=null;
  legs.forEach(l=>{ if(l.board||!cur){cur=[];groups.push(cur);} cur.push(l); });
  if(groups.length<2)return '';
  const waits=[];
  for(let i=0;i<groups.length-1;i++){
    const endOff=groups[i][groups[i].length-1].off
      +(groups[i][groups[i].length-1].end-groups[i][groups[i].length-1].start);
    const nextOff=groups[i+1][0].off;
    const gap=nextOff-endOff;
    if(gap>0)waits.push((i+1)+'조각 뒤 대기 '+Math.floor(gap/60)+'시간 '+(gap%60)+'분');
  }
  if(!waits.length)return '';
  return '<div style="margin:6px 14px 0;color:var(--ink-3);font-size:12px;line-height:1.6">'+waits.join('<br>')+'</div>';
}

/* 대기시간 식사창: 식사시간은 PLACE_CFG.mealTimes (261217-108: 코드에서 뺌) */
/* 대기시간에 밥 먹을 수 있는지: 식사시간과 겹침, 대기 위치 기준 */
function goMealTab(stn){
  const off=(stn==='호포'||stn===stnLabel('hopo'))?'hopo':'gwangan';
  const tab=document.querySelector('button[data-p="meal"]');
  if(tab)tab.click();
  const seg=document.querySelector('#mlOffice button[data-o="'+off+'"]');
  if(seg)seg.click();
}

/* 대기 안내: 취침·기상, 승차신고 시간 */
function waitGuideHTML(dt,e){
  const legs=diaLegsNorm(dt,e); if(!legs)return '';
  const groups=[]; let cur=null;
  legs.forEach(l=>{ if(l.board||!cur){cur=[];groups.push(cur);} cur.push(l); });
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const [bsh,bsm]=(ST[String(num)]||'00:00').split(':').map(Number);
  const base=bsh*60+bsm;
  const fmt=m=>{m=((m%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');};
  let h='';
  for(let i=0;i<groups.length-1;i++){
    const last=groups[i][groups[i].length-1];
    const endOff=last.off+(last.end-last.start), nextOff=groups[i+1][0].off;
    const gap=nextOff-endOff;
    if(gap<60)continue;
    const absEnd=base+endOff, absNext=base+nextOff;
    h+='<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.6">'
      +(gap>=240?((e.t==='night'||e.t==='rest')?((i+1)+'조각 뒤 '+(sleepPlace(num)||diaStnName(last.to)+'박')+' 취침 · 기상 '+fmt(absNext-60)+' (다음 조각 1시간 전)<br>'):((i+1)+'조각 뒤 긴 대기 '+Math.floor(gap/60)+'시간 '+(gap%60)+'분 · '+diaStnName(last.to)+'에서 밥 가능<br>')):'')
      +'승차신고 '+fmt(absNext-120)+'~'+fmt(absNext-15)+' (그 뒤 미승차 문자)</div>';
  }
  h+='<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.6">출근 40분 뒤 일 시작 · 출고 있으면 50분 전 신고 · 대기 1시간 넘으면 계속 신고</div>';
  return h;
}

/* 연동 전부: 승차신고·기상 알람, 취침 날씨, 교대 상대, 식사 역산, 막차 경고 */
function allLinkHTML(dt,e){
  const legs=diaLegsNorm(dt,e); if(!legs)return '';
  const groups=[]; let cur=null;
  legs.forEach(l=>{ if(l.board||!cur){cur=[];groups.push(cur);} cur.push(l); });
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const [bsh,bsm]=(ST[String(num)]||'00:00').split(':').map(Number);
  const base=bsh*60+bsm;
  const fmt=m=>{m=((m%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');};
  let h='';
  // 교대 상대: 조각마다 내리는 역 + 등록 동료
  const mates=(S.mates||[]).map(m=>m.name).filter(Boolean);
  if(mates.length)h+='<div style="margin:6px 14px 0;font-size:12.5px">등록 동료: '+esc(mates.join(', '))+'</div>';
  // 식사 역산 (261216-252: 출근 뒤 창부터 실제 비는 시간 기준)
  {
    const wins2=[{fromOff:0,toOff:groups[0][0].off,stn:diaIsGyodae(groups[0][0].from)?groups[0][0].from:(officeLabel(S.office))}];
    for(let i=0;i<groups.length-1;i++){
      const last=groups[i][groups[i].length-1];
      wins2.push({fromOff:last.off+(last.end-last.start+1440)%1440,toOff:groups[i+1][0].off,stn:diaWaitPlace(last.to,groups[i+1][0].from)});
    }
    for(const w of wins2){
      const gap=w.toOff-w.fromOff;
      if(gap<30||gap>=240)continue;
      const absNext=base+w.toOff;
      h+='<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.6">밥은 '+w.stn+'에서 '+(gap<mealGapShort()?'식사 촉박 · '+fmt(absNext-14)+'까지':fmt(absNext-30)+'까지 먹기 시작, '+fmt(absNext-10)+' 출발')+'</div>';
      break;
    }
  }
  // 막차·첫차 경고
  const depMin=base;
  if(depMin<330)h+='<div style="margin:6px 14px 0;font-size:12.5px;color:#c96442;font-weight:700">첫차보다 일찍 나가야 하는 날이에요. 이동 수단을 확인해 주세요.</div>';
  // 취침 날씨 자리
  h+='<div id="sleepWx" data-place="'+(typeof sleepPlace==='function'?sleepPlace(num):'')+'" style="margin:6px 14px 0;font-size:12.5px;line-height:1.6"></div>';
  return h;
}
function loadSleepWx(){
  const box=document.getElementById('sleepWx');
  if(!box||box.dataset.done)return;
  box.dataset.done=1;
  fetch('https://api.open-meteo.com/v1/forecast?latitude='+PLACE_CFG.wxPlaces.hopo[0]+'&longitude='+PLACE_CFG.wxPlaces.hopo[1]+'&hourly=temperature_2m,precipitation_probability&forecast_days=2&timezone=Asia%2FSeoul')
    .then(r=>r.json()).then(d=>{
      const t=d.hourly.temperature_2m[5],p=d.hourly.precipitation_probability[5];
      box.textContent=(box.dataset.place||'호포박')+' 새벽 날씨: '+Math.round(t)+'° · 비 올 확률 '+p+'%';
    }).catch(()=>{});
}
setInterval(loadSleepWx,2000);
/* 승차신고·기상 알람 */
function checkReportAlarms(){
  if(!('Notification' in window)||Notification.permission!=='granted')return;
  const now=new Date();
  const e=entry(now);
  const legs=diaLegsNorm(now,e); if(!legs)return;
  const groups=[]; let cur=null;
  legs.forEach(l=>{ if(l.board||!cur){cur=[];groups.push(cur);} cur.push(l); });
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  /* 261221-1948B: 깨진 사업시각 표기(25:70·문자 등)는 setHours 롤오버로 다음날 엉뚱한 알림이 되므로 _diaMin 검증 실패 시 알림 자체를 건너뛴다 */
  const baseMin=_diaMin(ST[String(num)]);
  if(baseMin==null)return;
  const base=new Date(now);base.setHours(Math.floor(baseMin/60),baseMin%60,0,0);
  const fire=(when,title,body)=>{
    const diff=when-now;
    if(diff>0&&diff<70000){
      const k=title+when.getTime();
      if(!_alarmed.has(k)){_alarmed.add(k);new Notification(title,{body:body});}
    }
  };
  for(let i=0;i<groups.length-1;i++){
    const nextOff=groups[i+1][0].off; if(!Number.isFinite(nextOff))continue; /* 261221-1948B */
    const absNext=new Date(base.getTime()+nextOff*60000);
    fire(new Date(absNext-120*60000),'승차신고 시작','지금부터 승차신고할 수 있어요.');
    fire(new Date(absNext-30*60000),'승차신고 마감 임박','15분 뒤 마감이에요. 지금 신고해 주세요.');
    fire(new Date(absNext-60*60000),'기상 시간','사업 시작 1시간 전이에요.');
  }
}
setInterval(checkReportAlarms,30000);

const HANDOVER={"weekday": {"4": [["2024", "광안", "20"]], "5": [["2028", "광안", "21"]], "6": [["2030", "광안", "22"]], "8": [["2042", "광안", "28"]], "9": [["2048", "광안", "30"], ["2287", "광안", "10"]], "14": [["2068", "광안", "33"], ["2314", "광안", "18"]], "15": [["2060", "광안", "34"]], "16": [["2074", "광안", "36"]], "17": [["2309", "광안", "16"]], "18": [["2047", "광안", "31"]], "19": [["2098", "광안", "40"], ["2143", "광안", "50"]], "20": [["2152", "광안", "49"]], "21": [["2097", "호포", "30"], ["2111", "호포", "31"], ["2166", "광안", "52"]], "25": [["2113", "호포", "33"], ["2178", "광안", "33"]], "27": [["2202", "광안", "38"]], "28": [["2116", "광안", "22"]], "29": [["2117", "호포", "36"], ["2208", "광안", "41"]], "30": [["2118", "광안", "44"]], "31": [["2072", "호포", "21"]], "34": [["2172", "호포", "39"]], "38": [["2255", "광안", "6"]], "39": [["2262", "광안", "54"]], "40": [["2129", "광안", "47"], ["2257", "광안", "7"]], "42": [["2137", "광안", "48"], ["2210", "호포", "51"], ["2259", "광안", "8"]], "43": [["2114", "호포", "21"], ["2198", "호포", "48"]], "45": [["2151", "광안", "34"], ["2271", "광안", "11"]], "46": [["2155", "광안", "51"]], "47": [["2150", "호포", "27"], ["2281", "광안", "1"]], "48": [["2193", "호포", "28"]], "50": [["2253", "호포", "43"]], "54": [["2297", "광안", "2"]]}, "saturday": {"2": [["2034", "광안", "22"]], "6": [["2028", "광안", "19"]], "7": [["2030", "광안", "20"]], "8": [["2260", "광안", "17"]], "9": [["2048", "광안", "25"], ["2271", "광안", "12"]], "11": [["2050", "광안", "27"]], "13": [["2052", "광안", "29"], ["2288", "광안", "9"]], "14": [["2296", "광안", "18"]], "16": [["2056", "광안", "31"]], "17": [["2291", "광안", "16"]], "18": [["2054", "광안", "30"]], "20": [["2059", "광안", "34"]], "21": [["2164", "광안", "52"]], "22": [["2094", "호포", "37"]], "23": [["2075", "호포", "24"], ["2166", "광안", "30"]], "26": [["2198", "광안", "39"]], "27": [["2116", "광안", "46"]], "28": [["2163", "호포", "22"]], "30": [["2087", "광안", "42"]], "31": [["2089", "광안", "43"], ["2217", "광안", "50"]], "32": [["2082", "광안", "38"]], "33": [["2223", "광안", "3"]], "35": [["2159", "호포", "46"]], "36": [["2227", "광안", "5"]], "37": [["2229", "광안", "6"]], "38": [["2231", "광안", "7"]], "39": [["2239", "광안", "10"]], "40": [["2102", "호포", "23"]], "41": [["2243", "광안", "3"]], "43": [["2247", "광안", "5"]], "46": [["2116", "호포", "26"], ["2182", "광안", "33"], ["2253", "광안", "12"]], "48": [["2269", "광안", "11"]], "49": [["2275", "광안", "1"]], "50": [["2279", "광안", "2"]], "51": [["2199", "광안", "48"], ["2273", "광안", "14"]], "52": [["2281", "광안", "13"]]}, "holiday": {"1": [["2260", "광안", "9"]], "2": [["2032", "광안", "21"]], "5": [["2228", "광안", "48"]], "6": [["2028", "광안", "19"]], "9": [["2046", "광안", "25"], ["2243", "광안", "13"]], "10": [["2240", "광안", "17"]], "11": [["2048", "광안", "27"]], "12": [["2035", "광안", "18"]], "13": [["2050", "광안", "30"]], "14": [["2270", "광안", "18"]], "16": [["2054", "광안", "32"]], "17": [["2265", "광안", "16"]], "18": [["2052", "광안", "31"]], "19": [["2092", "광안", "39"]], "20": [["2098", "호포", "22"], ["2151", "광안", "36"]], "22": [["2154", "광안", "27"]], "23": [["2075", "호포", "20"], ["2176", "광안", "34"]], "24": [["2186", "광안", "35"]], "25": [["2077", "광안", "37"]], "26": [["2190", "광안", "38"]], "30": [["2120", "호포", "23"], ["2192", "광안", "39"]], "31": [["2085", "광안", "41"], ["2150", "호포", "28"]], "32": [["2201", "광안", "4"]], "33": [["2203", "광안", "5"]], "35": [["2219", "광안", "4"]], "38": [["2223", "광안", "11"]], "39": [["2225", "광안", "6"]], "40": [["2239", "광안", "11"]], "42": [["2189", "호포", "31"]], "43": [["2167", "호포", "30"], ["2237", "광안", "10"]], "48": [["2199", "광안", "3"], ["2255", "광안", "13"]]}};

function diaHandoverHTML(dt,e){ /* 261220-98: 67-link handoverHTML과 이름 겹침 분리 */
  const num=(e.t==='day'||e.t==='night')?String(e.n):(e.prevNight?String(e.prevNight):null);
  if(!num)return '';
  const kind=diaKindKey(dt);
  const pairs=(HANDOVER[kind]||{})[num]||[];
  const rev=[];
  Object.entries(HANDOVER[kind]||{}).forEach(([from,list])=>{
    list.forEach(([train,stn,to])=>{if(to===num)rev.push([train,stn,from]);});
  });
  let h='';
  if(pairs.length)h+='<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.6">교대해 주는 다이아: '
    +pairs.map(([train,stn,to])=>(stn+'에서 '+to+'다이아 ('+train+')')).join(' · ')+'</div>';
  if(rev.length)h+='<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.6">교대받는 다이아: '
    +rev.map(([train,stn,from])=>(stn+'에서 '+from+'다이아 ('+train+')')).join(' · ')+'</div>';
  return h;
}

/* 야간 배정 우선순위 */
function nightPrioHTML(dt,e){
  const seq=[-1,0,1,2].map(o=>baseEntry(addD(dt,o)).t);
  let rank='';
  if(seq[1]==='standby'&&seq[2]==='standby')rank='야간 배정 1순위예요. S가 연속인 날이에요.';
  else if(seq[1]==='standby'&&seq[0]==='off')rank='야간 배정 2순위예요. 휴2에 S인 날이에요.';
  else if(seq[1]==='standby'&&seq[2]==='day')rank='야간 배정 3순위예요. S 다음에 주간인 날이에요.';
  if(!rank)return '';
  return '<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.6;font-weight:700">'+rank+'</div>';
}
function mealChanceHTML(dt,e){
  const legs=diaLegsNorm(dt,e);if(!legs)return '';
  const groups=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const [bsh,bsm]=(ST[String(num)]||'00:00').split(':').map(Number);
  const base=bsh*60+bsm;
  const fmt=m=>{m=((Math.round(m)%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');};
  /* 261216-252: 실제 비는 시간 창 (출근→첫 승차, 하차→다음 승차, 마지막 하차→퇴근) */
  const wins=[{fromOff:0,toOff:groups[0][0].off,stn:diaIsGyodae(groups[0][0].from)?groups[0][0].from:(officeLabel(S.office)),where:'출근 뒤'}];
  for(let i=0;i<groups.length-1;i++){
    const last=groups[i][groups[i].length-1];
    wins.push({fromOff:last.off+(last.end-last.start+1440)%1440,toOff:groups[i+1][0].off,stn:diaWaitPlace(last.to,groups[i+1][0].from),where:(i+1)+'조각 뒤 대기 때'});
  }
  const lastG=groups[groups.length-1],lastL=lastG[lastG.length-1];
  const lastEnd=lastL.off+(lastL.end-lastL.start+1440)%1440;
  const dtm=(typeof diaTimes==='function')?diaTimes(e):null;
  if(dtm&&dtm.e){
    const p=String(dtm.e).split(':').map(Number);
    let endOff=p[0]*60+p[1]-base;if(endOff<lastEnd)endOff+=1440;
    wins.push({fromOff:lastEnd,toOff:endOff,stn:diaIsGyodae(lastL.to)?lastL.to:(officeLabel(S.office)),where:'퇴근 전'});
  }
  const lines=[];
  wins.forEach(w=>{
    const gap=w.toOff-w.fromOff;
    if(gap<pref().meal||gap>=240)return;
    const absStart=base+w.fromOff,absEnd=base+w.toOff;
    ((PLACE_CFG.mealTimes||{})[mealStnKey(w.stn)]||[]).forEach(([name,ms,me])=>{
      [0,1440,2880].forEach(shift=>{
        const overlap=Math.min(absEnd,me+shift)-Math.max(absStart,ms+shift);
        if(overlap>=pref().meal){
          const guide=gap<mealGapShort()?' (식사 촉박 · '+fmt(absEnd-14)+'까지)':'';
          lines.push({txt:w.where+' '+w.stn+'에서 '+name+' 가능'+guide,stn:w.stn});
        }
      });
    });
  });
  if(!lines.length)return waitGuideHTML(dt,e)+allLinkHTML(dt,e)+nightPrioHTML(dt,e)+'<div style="margin:6px 14px 0;color:var(--ink-3);font-size:12px">비는 시간에 구내식당 밥시간과 맞는 때가 없어요</div>';
  const uniq=[...new Map(lines.map(l=>[l.txt,l])).values()];
  return waitGuideHTML(dt,e)+allLinkHTML(dt,e)+nightPrioHTML(dt,e)+'<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.9">'
    +uniq.map(l=>'🍚 '+l.txt+' <button class="btn" style="padding:2px 10px;font-size:12px" onclick="goMealTab(\''+l.stn+'\')">'+l.stn+' 식단 보기</button>').join('<br>')+'</div>';
}

/* 기능 연동: 알람, 우산, 한 주 요약, 동료 방향 */
function alarmBtnHTML(){
  if(!('Notification' in window))return '';
  const on=Notification.permission==='granted';
  return '<div style="margin:10px 14px 0"><button class="btn" style="width:100%" onclick="enableAlarm()">'
    +(on?'알람 켜져 있어요 · 집 출발과 다음 사업 전에 알려 드려요':'알람 켜기 · 집 출발과 다음 사업 전에 알려 드려요')+'</button></div>';
}
function enableAlarm(){
  if(!('Notification' in window))return;
  Notification.requestPermission().then(()=>{try{renderHero();}catch(e){}});
}
const _alarmed=new Set();
function checkAlarms(){
  if(!('Notification' in window)||Notification.permission!=='granted')return;
  document.querySelectorAll('.livecount[data-t]').forEach(el=>{
    const [h,m]=el.dataset.t.split(':').map(Number);
    const target=new Date(); target.setHours(h,m,0,0);
    const diff=(target-Date.now())/60000;
    [pref().alarm,10].forEach(min=>{
      const k=el.dataset.t+'_'+min;
      if(diff<=min&&diff>min-1&&!_alarmed.has(k)){
        _alarmed.add(k);
        new Notification('교번표',{body:el.dataset.label+' '+min+'분 전이에요 ('+el.dataset.t+')'});
      }
    });
  });
}
setInterval(checkAlarms,30000);

/* ── 전체 근무표 (사진 방식: 광안/호포 · 평일/토요일/공휴일 · 다이아 카드 3열) ──
   자료는 기존 DIA_D(shift_dia.json) 그대로 쓴다. 없는 조합은 없다고 표시하고
   가짜 카드를 만들지 않는다. 사업소 선택은 보기 전용이라 소속(S.office)은 안 바꾼다. */
let _adOffice=null,_adKind=null,_adLoading=false;
const _AD_KIND_LABEL={weekday:'평일',saturday:'토요일',holiday:'공휴일'};
const _AD_OFFICE_LABEL={gwangan:'광안',hopo:'호포'};
function _adState(){
  if(_adOffice&&_adKind)return;
  try{const s=JSON.parse(localStorage.getItem('shiftApp.allDia')||'{}');
    if(s.office==='gwangan'||s.office==='hopo')_adOffice=s.office;
    if(_AD_KIND_LABEL[s.kind])_adKind=s.kind;}catch(e){}
  if(!_adOffice)_adOffice=(typeof S!=='undefined'&&S&&(S.office==='hopo'||S.office==='gwangan'))?S.office:'gwangan';
  if(!_adKind){try{_adKind=diaKindKey(new Date());}catch(e){_adKind='weekday';}}
  if(!_AD_KIND_LABEL[_adKind])_adKind='weekday';
}
function _adSave(){try{localStorage.setItem('shiftApp.allDia',JSON.stringify({office:_adOffice,kind:_adKind}));}catch(e){}}
function _adBy(){
  if(typeof DIA_D==='undefined'||!DIA_D||!DIA_D[_adOffice])return null;
  const by=DIA_D[_adOffice][_adKind];
  return (by&&typeof by==='object')?by:null;
}
function _adNums(by){return Object.keys(by||{}).filter(k=>/^\d+$/.test(k)).sort((a,b)=>Number(a)-Number(b));}
function _adSumVal(rec,k){
  const sm=(rec&&rec.summary)||{};let v=sm[k];
  if(!v&&k==='계')v=sm['합계'];
  return v?String(v):'–';
}
function renderAllDia(){
  const grid=document.getElementById('adGrid');if(!grid)return;
  _adState();
  document.querySelectorAll('#adOffice button').forEach(b=>{
    b.classList.toggle('on',b.dataset.adOffice===_adOffice);
    b.onclick=()=>{if(b.dataset.adOffice!==_adOffice){_adOffice=b.dataset.adOffice;_adSave();renderAllDia();}};
  });
  document.querySelectorAll('#adKind button').forEach(b=>{
    b.classList.toggle('on',b.dataset.adKind===_adKind);
    b.onclick=()=>{if(b.dataset.adKind!==_adKind){_adKind=b.dataset.adKind;_adSave();renderAllDia();}};
  });
  const count=document.getElementById('adCount');
  const label=_AD_OFFICE_LABEL[_adOffice]+' · '+_AD_KIND_LABEL[_adKind];
  if(typeof DIA_D==='undefined'||!DIA_D){
    if(count)count.textContent=label;
    grid.innerHTML='<div class="ad-empty" style="grid-column:1/-1">근무표 자료를 불러오는 중이에요…</div>';
    _adEnsureData();return;
  }
  const by=_adBy(),nums=_adNums(by);
  if(!by||!nums.length){
    if(count)count.textContent=label+' · 0개';
    grid.innerHTML='<div class="ad-empty" style="grid-column:1/-1">'+esc(label)+' 근무표 자료가 없어요.<br>다른 사업소나 요일 종류를 골라 보세요.</div>';
    return;
  }
  if(count)count.textContent=label+' · 다이아 '+nums.length+'개';
  grid.innerHTML=nums.map(n=>{
    const rec=by[n]||{};
    let pic='';
    try{pic=(typeof diaSvgHTML==='function')?diaSvgHTML(rec,_adKind,n,null):'';}catch(e){pic='';}
    if(!pic)pic='<div style="font-size:11px;color:var(--ink-3);padding:14px 2px">시간표 그림 없음</div>';
    return '<button type="button" class="ad-card" data-ad-n="'+esc(n)+'" aria-label="'+esc(label+' '+n+'번 다이아 크게 보기')+'">'
      +'<div class="ad-num">'+esc(n)+'</div>'
      +'<div class="ad-pic">'+pic+'</div>'
      +'<table class="ad-sum"><tr><th>영업</th><th>회송</th><th>계</th></tr><tr>'
      +'<td>'+esc(_adSumVal(rec,'영업'))+'</td><td>'+esc(_adSumVal(rec,'회송'))+'</td><td>'+esc(_adSumVal(rec,'계'))+'</td>'
      +'</tr></table></button>';
  }).join('');
  grid.querySelectorAll('.ad-card').forEach(c=>{c.onclick=()=>openAllDiaCard(c.dataset.adN);});
}
function _adEnsureData(){
  if(_adLoading)return;_adLoading=true;
  fetch('/shift-app/dia.json',{cache:'no-cache'}).then(r=>{if(!r.ok)throw new Error('dia '+r.status);return r.json();})
    .then(j=>{DIA_D=j;_adLoading=false;renderAllDia();})
    .catch(()=>{_adLoading=false;
      const grid=document.getElementById('adGrid');
      if(grid)grid.innerHTML='<div class="ad-empty" style="grid-column:1/-1">근무표 자료를 불러오지 못했어요.<br><button type="button" class="btn" onclick="renderAllDia()">다시 불러오기</button></div>';
    });
}
function openAllDiaCard(n){
  _adState();
  const by=_adBy(),nums=_adNums(by);
  if(!by||!by[String(n)])return;
  let ov=document.getElementById('adOv');
  if(!ov){
    ov=document.createElement('div');ov.id='adOv';ov.className='ad-ov';
    ov.innerHTML='<div class="ad-ov-card" role="dialog" aria-modal="true" aria-label="다이아 크게 보기">'
      +'<div class="ad-ov-head"><b id="adOvNum"></b><span id="adOvLabel"></span>'
      +'<button type="button" class="ad-ov-close" id="adOvClose" aria-label="닫기">✕</button></div>'
      +'<div id="adOvBody"></div>'
      +'<div class="ad-ov-nav"><button type="button" id="adOvPrev">‹ 이전 다이아</button>'
      +'<button type="button" id="adOvNext">다음 다이아 ›</button></div></div>';
    document.body.appendChild(ov);
    ov.addEventListener('click',e=>{if(e.target===ov)closeAllDiaCard();});
    document.getElementById('adOvClose').onclick=closeAllDiaCard;
    document.addEventListener('keydown',e=>{if(e.key==='Escape')closeAllDiaCard();});
  }
  const idx=nums.indexOf(String(n));
  document.getElementById('adOvNum').textContent=n+'번 다이아';
  document.getElementById('adOvLabel').textContent=_AD_OFFICE_LABEL[_adOffice]+' · '+_AD_KIND_LABEL[_adKind];
  let pic='';
  try{pic=(typeof diaSvgHTML==='function')?diaSvgHTML(by[String(n)],_adKind,n,null):'';}catch(e){pic='';}
  document.getElementById('adOvBody').innerHTML=pic||'<div class="ad-empty">이 다이아 시간표 그림이 없어요.</div>';
  const prev=document.getElementById('adOvPrev'),next=document.getElementById('adOvNext');
  prev.disabled=idx<=0;next.disabled=idx<0||idx>=nums.length-1;
  prev.style.opacity=prev.disabled?'.4':'1';next.style.opacity=next.disabled?'.4':'1';
  prev.onclick=()=>{if(idx>0)openAllDiaCard(nums[idx-1]);};
  next.onclick=()=>{if(idx>=0&&idx<nums.length-1)openAllDiaCard(nums[idx+1]);};
  ov.classList.add('on');
  const card=ov.querySelector('.ad-ov-card');if(card)card.scrollTop=0;
}
function closeAllDiaCard(){const ov=document.getElementById('adOv');if(ov)ov.classList.remove('on');}

/* @@SH-SLICE-END@@ */
