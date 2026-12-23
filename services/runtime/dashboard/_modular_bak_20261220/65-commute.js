/* --- 원문 1339-3233행: 퇴근·막차·집에서 나가는 시간 --- */
/* ── kr2: 퇴근·막차 ── */
function commuteRows(num,dt){
  if(!COMMUTE||!COMMUTE.by_shift)return null;
  const e=COMMUTE.by_shift[String(num)];
  if(!e)return null;
  const dk=dayKindFor(dt||new Date());
  return {end:e.end, row:(e.days&&e.days[dk])||null, dk:dk};
}

/* ── 261216-03: 집에서 나가는 시간 ── */

/* ── 출퇴근 경로: 출발역·도착역 지정 → 환승 포함 경로 계산 ── */
const METRO_LINES={
  '1호선':{min:2.3,st:['다대포해수욕장','다대포항','낫개','신장림','장림','동매','신평','하단','당리','사하','괴정','대티','서대신','동대신','토성','자갈치','남포','중앙','부산역','초량','부산진','좌천','범일','범내골','서면','부전','양정','시청','연산','교대','동래','명륜','온천장','부산대','장전','구서','두실','남산','범어사','노포']},
  '2호선':{min:2.1,st:['장산','중동','해운대','동백','벡스코','센텀시티','민락','수영','광안','금련산','남천','경성대·부경대','대연','못골','지게골','문현','국제금융센터·부산은행','전포','서면','부암','가야','동의대','개금','냉정','주례','감전','사상','모덕','덕포','모라','구남','구명','덕천','수정','화명','율리','동원','금곡','호포','증산','부산대양산캠퍼스','남양산','양산','양산중앙']},
  '3호선':{min:2.6,st:['수영','망미','배산','물만골','연산','종합운동장','사직','미남','만덕','남산정','숙등','덕천','구포','강서구청','체육공원','대저']},
  '4호선':{min:2.1,st:['미남','동래','수안','낙민','충렬사','명장','서동','금사','반여농산물시장','석대','영산대','동부산대학','고촌','안평']}
};
/* 261217-109: 사람마다 다른 분 수는 설정(PLACE_CFG)에서 읽는다. 기본값은 지금 값 유지. */
function _cfgMin(v,d){const n=Number(v);return isFinite(n)&&n>=0?n:d;}
function transferMin(){return _cfgMin(PLACE_CFG.transferMin,5);}
function endEarlyMin(){return _cfgMin(PLACE_CFG.endEarlyMin,15);}
function mealGapShort(){return _cfgMin(PLACE_CFG.mealGapShort,45);}
function metroStations(){
  const seen={},out=[];
  Object.keys(METRO_LINES).forEach(ln=>METRO_LINES[ln].st.forEach(st=>{
    if(!seen[st]){seen[st]=1;out.push(st);}
  }));
  return out;
}
/* 역·노선 상태로 최단 시간 경로 계산. 반환: {mins, legs:[{line,from,to,stops}], label} */
function metroRoute(from,to){
  if(!from||!to||from===to)return null;
  const dist={},prev={},Q=[];
  Object.keys(METRO_LINES).forEach(ln=>{
    if(METRO_LINES[ln].st.includes(from)){const k=from+'|'+ln;dist[k]=0;Q.push([0,k]);}
  });
  while(Q.length){
    Q.sort((a,b)=>a[0]-b[0]);
    const [d,k]=Q.shift();
    if(d>dist[k])continue;
    const [st,ln]=k.split('|');
    const arr=METRO_LINES[ln].st,i=arr.indexOf(st);
    const step=METRO_LINES[ln].min;
    [i-1,i+1].forEach(j=>{
      if(j<0||j>=arr.length)return;
      const nk=arr[j]+'|'+ln,nd=d+step;
      if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;prev[nk]={from:k,line:ln};Q.push([nd,nk]);}
    });
    Object.keys(METRO_LINES).forEach(ln2=>{
      if(ln2===ln||!METRO_LINES[ln2].st.includes(st))return;
      const nk=st+'|'+ln2,nd=d+transferMin();
      if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;prev[nk]={from:k,line:ln2,transfer:true};Q.push([nd,nk]);}
    });
  }
  let best=null;
  Object.keys(dist).forEach(k=>{if(k.split('|')[0]===to&&(best==null||dist[k]<dist[best]))best=k;});
  if(best==null)return null;
  const path=[];let cur=best;
  while(cur){path.unshift(cur);cur=prev[cur]?prev[cur].from:null;}
  const legs=[];let leg=null;
  for(let i=1;i<path.length;i++){
    const [st,ln]=path[i].split('|'),[pst,pln]=path[i-1].split('|');
    if(ln!==pln)continue;
    if(!leg||leg.line!==ln){leg={line:ln,from:pst,to:st,stops:1,mins:METRO_LINES[ln].min};legs.push(leg);}
    else{leg.to=st;leg.stops++;leg.mins+=METRO_LINES[ln].min;}
  }
  const label=legs.map((l,i)=>(i===0?l.from+'역 ':'')+l.line+' → '+(i<legs.length-1?l.to+' 환승':l.to+'역')).join(' · ');
  return {mins:Math.round(dist[best]),legs:legs,label:label};
}
function commuteCfg(){
  const c=(S&&S.commute)||{};
  const from=c.from||PLACE_CFG.defFrom,toKey=(S.office==='hopo'?'hopo':'gwangan'),to=stnLabel(toKey);
  const mode=(c.mode==='car')?'car':'subway';
  const carGwangan=(c.carGwangan!=null?Number(c.carGwangan):35);
  const carHopo=(c.carHopo!=null?Number(c.carHopo):50);
  const carPark=(c.carPark!=null?Number(c.carPark):10);
  const buf=(c.buf!=null?c.buf:10);
  if(mode==='car'){
    const drive=(toKey==='hopo')?carHopo:carGwangan;
    return {mode:mode,from:from,to:to,route:null,ride:drive,
      label:'집 → '+to+' 자차 '+drive+'분',
      walk:carPark,buf:buf,rideManual:false,
      carGwangan:carGwangan,carHopo:carHopo,carPark:carPark};
  }
  const route=metroRoute(from,to);
  const ride=(c.ride!=null&&c.ride!=='')?Number(c.ride):(route?route.mins:30);
  return {mode:mode,from:from,to:to,route:route,ride:ride,
    label:route?route.label:(from+'역 → '+to+'역'),
    walk:(c.walk!=null?c.walk:15),buf:buf,
    rideManual:(c.ride!=null&&c.ride!==''),
    carGwangan:carGwangan,carHopo:carHopo,carPark:carPark};
}
function renderCommuteSet(){
  const from=document.getElementById('commuteFrom'); if(!from)return;
  const to=document.getElementById('commuteTo');
  if(!from.options.length){
    from.innerHTML=metroStations().map(st=>'<option value="'+st+'">'+st+'역</option>').join('');
    to.innerHTML=['gwangan','hopo'].map(k=>'<option value="'+stnLabel(k)+'">'+stnLabel(k)+'역</option>').join('');
  }
  const c=commuteCfg();
  from.value=c.from; to.value=c.to;
  document.getElementById('commuteWalk').value=(S.commute&&S.commute.walk!=null)?S.commute.walk:15;
  document.getElementById('commuteRide').value=c.rideManual?c.ride:'';
  document.getElementById('commuteBuf').value=c.buf;
  document.getElementById('carGwangan').value=c.carGwangan;
  document.getElementById('carHopo').value=c.carHopo;
  document.getElementById('carPark').value=c.carPark;
  const seg=document.getElementById('commuteModeSeg');
  if(seg)seg.querySelectorAll('button').forEach(b=>b.classList.toggle('on',b.dataset.cm===c.mode));
  const carBox=document.getElementById('commuteCarBox');
  if(carBox)carBox.style.display=(c.mode==='car')?'block':'none';
  ['commuteSubwayRow','commuteSubwayRow2'].forEach(id=>{
    const el=document.getElementById(id);
    if(el)el.style.display=(c.mode==='car')?'none':'flex';
  });
  const note=document.getElementById('commuteRouteNote');
  if(note)note.innerHTML=(c.mode==='car')
    ?('자차 기준: <b>집 → 광안 '+c.carGwangan+'분 · 집 → 호포 '+c.carHopo+'분</b> · 주차·도보 '+c.carPark+'분 · 지금 근무지('+c.to+')는 운전 <b>'+c.ride+'분</b>으로 계산해요.')
    :(c.route?('계산된 경로: <b>'+stnHL(c.label,c)+'</b> · 이동 약 <b>'+c.route.mins+'분</b>'):'경로를 찾지 못했어요. 역을 다시 골라 주세요.');
}
function bindCommuteSet(){
  const from=document.getElementById('commuteFrom'); if(!from||from.dataset.bound)return;
  from.dataset.bound='1';
  const to=document.getElementById('commuteTo');
  const preview=()=>{
    const r=metroRoute(from.value,to.value);
    const note=document.getElementById('commuteRouteNote');
    if(note)note.innerHTML=r?('계산된 경로: <b>'+r.label+'</b> · 이동 약 <b>'+r.mins+'분</b>'):'경로를 찾지 못했어요. 역을 다시 골라 주세요.';
  };
  from.onchange=preview; to.onchange=preview;
  const collect=mode=>{
    const rideRaw=document.getElementById('commuteRide').value;
    const prev=S.commute||{};
    return {mode:mode||prev.mode||'subway',from:from.value,to:to.value,
      walk:Math.max(0,Number(document.getElementById('commuteWalk').value)||0),
      ride:(rideRaw===''?null:Math.max(0,Number(rideRaw)||0)),
      buf:Math.max(0,Number(document.getElementById('commuteBuf').value)||0),
      carGwangan:Math.max(0,Number(document.getElementById('carGwangan').value)||0),
      carHopo:Math.max(0,Number(document.getElementById('carHopo').value)||0),
      carPark:Math.max(0,Number(document.getElementById('carPark').value)||0)};
  };
  const seg=document.getElementById('commuteModeSeg');
  if(seg)seg.querySelectorAll('button').forEach(b=>{
    b.onclick=()=>{
      S.commute=collect(b.dataset.cm);
      save(); renderCommuteSet(); renderHero(); renderCal();
      toast(b.dataset.cm==='car'?'자차 기준으로 바꿨어요':'지하철 기준으로 바꿨어요');
    };
  });
  const btn=document.getElementById('btnCommuteSave');
  if(btn)btn.onclick=()=>{
    S.commute=collect();
    save(); renderCommuteSet(); renderHero(); renderCal();
    const n=document.getElementById('commuteSaveNote');
    if(n)n.textContent='저장했어요. 홈과 달력 상세의 집 출발 시간이 이 기준으로 계산돼요.';
    toast('출퇴근 설정을 저장했어요');
  };
}

/* 홈 카드 날씨 줄: 그 날짜 출근·퇴근 시각 기준 */
function wxCardLine(dt,hhmmStr){
  if(typeof wxOn==='function'&&!wxOn())return '';
  if(typeof wxAt!=='function')return '';
  const d=new Date(dt);
  const m=String(hhmmStr||'').match(/(\d{1,2}):(\d{2})/);
  if(m)d.setHours(Number(m[1]),Number(m[2]),0,0);
  else if(key(dt)===key(new Date()))d.setTime(Date.now());
  else d.setHours(9,0,0,0);
  const w=wxAt(d); if(!w)return '';
  const ex=(typeof wxExtraWalk==='function')?wxExtraWalk(d):0;
  const rain=(w.precip>0||w.prob>=60);
  let t='<div class="wxbar'+(rain?' warn':'')+'" style="margin:10px 14px 12px"><span class="wxi">'+wxIcon(w.code,w.precip,w.prob)+'</span><span>';
  t+=(key(dt)===key(new Date())&&!m?'지금 날씨':'그 시각 날씨');
  if(w.temp!=null)t+=' <b>'+Math.round(w.temp)+'°</b>';
  t+=' · 비 올 확률 <b>'+w.prob+'%</b>';
  if(rain&&ex)t+=' · 도보 +'+ex+'분 반영해 일찍 나가세요';
  else if(rain)t+=' · 우산 챙기세요';
  t+='</span></div>';
  return t;
}

/* 퇴근 시각은 여유가 붙은 값이다. 실제로 일을 마치고 역에 내려와 열차를 탈 수 있는 시각은 하차+10분(없으면 퇴근 15분 전)으로 본다. */
function endReadyTime(endHHMM){
  const [h,m]=String(endHHMM||'').split(':').map(Number);
  if(isNaN(h)||isNaN(m))return '';
  const d=new Date(2000,0,1,h,m-endEarlyMin());
  return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
}
function commuteReadyInfo(dt,e,endHHMM){
  if(dt&&e&&typeof diaLegsNorm==='function'){
    const legs=diaLegsNorm(dt,e);
    if(legs&&legs.length){
      const last=legs[legs.length-1];
      const em=((last.end%1440)+1440)%1440;
      const off=String(Math.floor(em/60)).padStart(2,'0')+':'+String(em%60).padStart(2,'0');
      return {ready:addMinHHMM(off,15),off:off,basis:'하차 '+off+'+15분 기준'};
    }
  }
  return {ready:endReadyTime(endHHMM),off:'',basis:'실제 퇴근 '+endHHMM+' (역 출발 '+endEarlyMin()+'분 전)'};
}
function addMinHHMM(t,n){
  const [h,m]=String(t||'').split(':').map(Number);
  if(isNaN(h)||isNaN(m))return '';
  const d=new Date(2000,0,1,h,m+n);
  return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
}

/* 261216-48: 노선 구간 방면 구분 (2호선 장산 방면 / 서면 방면 등) */
function metroLegDir(leg){
  if(!leg||!leg.line)return '';
  const arr=(METRO_LINES[leg.line]&&METRO_LINES[leg.line].st)||[];
  const a=arr.indexOf(leg.from),b=arr.indexOf(leg.to);
  if(a<0||b<0||a===b)return '';
  if(leg.line==='2호선'){
    const sm=arr.indexOf('서면');
    if(b<a)return '장산 방면';
    return (sm>=0&&a<sm)?'서면 방면':'양산 방면';
  }
  if(leg.line==='1호선')return b>a?'노포 방면':'다대포 방면';
  if(leg.line==='3호선')return b>a?'대저 방면':'수영 방면';
  if(leg.line==='4호선')return b>a?'안평 방면':'미남 방면';
  return '';
}
function routeDirBadge(legsObj){
  if(!legsObj||!legsObj.route||!legsObj.route.legs||!legsObj.route.legs.length)return '';
  const dirs=legsObj.route.legs.map(l=>metroLegDir(l)).filter(Boolean);
  const l2=legsObj.route.legs.find(l=>l.line==='2호선');
  const main=l2?metroLegDir(l2):(dirs[0]||'');
  if(!main)return '';
  const col=main.indexOf('장산')>=0?'#2f6f4f':(main.indexOf('서면')>=0?'#c96442':'#7a4a9e');
  return '<span class="rdir-badge" style="display:inline-block;padding:1px 7px;border-radius:8px;background:'+col+';color:#fff;font-size:11px;font-weight:700;margin-left:6px;vertical-align:middle">'+main+'</span>';
}

/* 바쁨·보통·여유 시각표: 경로 구간별 시각·방면까지 계산 */
function routeLegsAt(cfg,startHHMM,reverse){
  if(cfg.mode==='car')return null;
  const r=metroRoute(reverse?cfg.to:cfg.from,reverse?cfg.from:cfg.to);
  if(!r)return '';
  let t=startHHMM; const parts=[];
  r.legs.forEach((l,i)=>{
    const dir=metroLegDir(l);
    const dirTxt=dir?(' ('+dir+')'):'';
    if(i>0){t=addMinHHMM(t,transferMin());parts.push(l.from+' 환승 '+t+' 출발'+dirTxt);}
    else parts.push(l.from+'역 '+t+' 출발'+dirTxt);
    t=addMinHHMM(t,Math.round(l.mins));
    parts.push(l.to+'역 '+t+' 도착');
  });
  return {text:parts.join(' → '),arrive:t,route:r};
}
/* 퇴근 집 도착: 홈·팝업 공용 계산 (설정 경로 구간 합산 + 도보) */
function commuteHomeTime(cfg,ready){
  const legs=routeLegsAt(cfg,ready,true);
  return legs?addMinHHMM(legs.arrive,cfg.walk):addMinHHMM(ready,cfg.ride+cfg.walk);
}
/* 261216-256: 설정한 역(집 근처·근무지) 강조, 중간 환승역은 보통 */
function stnHL(text,cfg){
  if(!text)return text;
  const names=[...new Set([cfg.from,cfg.to].filter(Boolean))];
  if(!names.length)return text;
  const re=new RegExp('('+names.join('|')+')(역)?(?=[\\s·→<]|$)','g');
  return String(text).replace(re,'<span class="stn-hl">$1$2</span>');
}
function goCommuteSet(){
  goPane('set');
  setTimeout(()=>{
    const card=document.getElementById('commuteSetCard');
    if(!card)return;
    card.scrollIntoView({behavior:'smooth',block:'start'});
    card.classList.add('set-flash');
    setTimeout(()=>card.classList.remove('set-flash'),1800);
  },80);
}
/* ── 261217-9924: 출근 시각표 위 실시간 열차 위치 바 ──────────────────
   출근 이동(출발역 출발 ~ 도착역 도착)에서 지금 시각이 어느 역·어느 시각 구간인지
   노선 바 위 점으로 보여 준다. 구간 시각은 바로 아래 글과 같은 routeLegsAt() 값에서
   나오므로 표에 적힌 숫자와 어긋나지 않는다.
   · 오늘 출근이고 지하철 기준일 때만 그린다(자차·다른 날짜는 지금처럼 표만).
   · 1초마다 위치를 다시 계산하고 CSS transition 으로 이어 부드럽게 움직인다.
   · prefers-reduced-motion 이면 transition·맥박을 끄고 위치만 갱신한다. */
function cbMin(t){const a=String(t||'').split(':').map(Number);return (a[0]||0)*60+(a[1]||0);}
function cbHm(m){m=((Math.round(m)%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');}
function cbSh(s){s=String(s||'');
  if(s==='양산')return stnLabel('yangsan');if(s==='광안')return stnLabel('gwangan');
  if(s==='호포')return stnLabel('hopo');if(s==='장산')return stnLabel('jangsan');
  return s.replace('경성대·부경대','경성대').replace('국제금융센터·부산은행','국금센터').replace('부산대양산캠퍼스','부대양산');}
/* 경로를 시간축으로 편다: 출발·도착(분) + 구간별 시작·끝·정차 수 */
function cbPlan(legs,stDep){
  if(!legs||!legs.route||!legs.route.legs||!legs.route.legs.length)return null;
  const tf=transferMin();
  let t=cbMin(stDep);
  const dep=t,segs=[];
  legs.route.legs.forEach((l,i)=>{
    if(i>0)t+=tf;
    const dur=Math.max(1,Math.round(l.mins));
    segs.push({line:l.line||'',from:l.from,to:l.to,stops:Math.max(1,Number(l.stops)||1),s:t,e:t+dur});
    t+=dur;
  });
  if(!(t>dep))return null;
  return {dep:dep,arr:t,segs:segs};
}
/* 한 구간 안에서 지금 지나고 있는 역 이름 두 개(출발역→도착역 방향) */
function cbSegPair(seg,frac){
  const line=METRO_LINES[seg.line];
  const arr=(line&&line.st)||[];
  const a=arr.indexOf(seg.from),b=arr.indexOf(seg.to);
  if(a<0||b<0)return [seg.from,seg.to];
  const dir=b>=a?1:-1;
  const k=Math.max(0,Math.min(seg.stops-1,Math.floor(frac*seg.stops)));
  return [arr[a+dir*k]||seg.from,arr[a+dir*Math.min(k+1,seg.stops)]||seg.to];
}
function commuteBarHTML(row,cfg,goDate){
  if(!row||!cfg||cfg.mode==='car')return '';
  if(!goDate||key(goDate)!==key(new Date()))return '';
  const plan=cbPlan(row.legs,row.stDep);
  if(!plan)return '';
  const total=Math.max(1,plan.arr-plan.dep);
  const pos=v=>Math.max(0,Math.min(100,(v-plan.dep)/total*100)).toFixed(2)+'%';
  let ticks='';
  plan.segs.forEach((sg,si)=>{
    for(let k=(si===0?0:1);k<=sg.stops;k++)ticks+='<i class="cbar-tk" style="--tp:'+pos(sg.s+(sg.e-sg.s)*k/sg.stops)+'"></i>';
  });
  const first=plan.segs[0],last=plan.segs[plan.segs.length-1];
  let xfer='';
  if(plan.segs.length>1){
    const sg1=plan.segs[1];
    xfer='<span class="cb-x">'+cbSh(sg1.from)+' 환승 '+cbHm(sg1.s)
      +(plan.segs.length>2?(' 외 '+(plan.segs.length-2)):'')+'</span>';
  }
  const labels='<span class="cb-l"><b>'+cbSh(first.from)+'</b> '+cbHm(plan.dep)+'</span>'
    +'<span class="cb-r"><b>'+cbSh(last.to)+'</b> '+cbHm(plan.arr)+'</span>';
  const data=JSON.stringify({dep:plan.dep,arr:plan.arr,segs:plan.segs}).replace(/'/g,'&#39;');
  return '<div class="cbar" data-cb=\''+data+'\'>'
    +'<div class="cbar-h"><span class="cb-basis">'+row.name+' 기준</span>'
    +'<span class="cb-now">지금 '+cbSh(first.from)+' 출발 전</span>'
    +'<span class="cb-eta"></span></div>'
    +'<div class="cbar-track"><i class="cbar-fill"></i>'+ticks+'<i class="cbar-dot"></i></div>'
    +'<div class="cbar-lbl">'+labels+'</div>'
    +'<div class="cbar-ft">'+xfer+'<span class="cbar-sub"></span></div>'
    +'</div>';
}
/* 바 하나를 지금 시각에 맞춰 다시 칠한다(now: 0시부터 지난 분, 소수 허용) */
function cbPaint(el,now){
  let d=null;
  try{d=JSON.parse(el.getAttribute('data-cb')||'null')}catch(e){return}
  if(!d||!d.segs||!d.segs.length)return;
  const dep=d.dep,arr=d.arr,total=Math.max(1,arr-dep),segs=d.segs;
  let n=now;
  while(n<dep-720)n+=1440;   /* 자정을 넘는 이동도 같은 축에서 본다 */
  while(n>arr+720)n-=1440;
  const first=segs[0],last=segs[segs.length-1];
  let p=0,run=false,name='',eta='',sub='';
  if(n<dep){
    name='아직 출발 전';
    eta=Math.max(1,Math.round(dep-n))+'분 뒤 '+cbSh(first.from)+' 출발';
    sub=cbHm(dep)+' '+cbSh(first.from)+'역 출발 예정';
  }else if(n>=arr){
    p=1;name=cbSh(last.to)+' 도착';
    sub=cbHm(arr)+' '+cbSh(last.to)+'역 도착';
  }else{
    run=true;p=(n-dep)/total;
    let sg=null,frac=0,gap=null;
    for(let i=0;i<segs.length;i++){
      const g=segs[i];
      if(n>=g.s&&n<=g.e){sg=g;frac=(n-g.s)/Math.max(1,g.e-g.s);break;}
      if(i<segs.length-1&&n>g.e&&n<segs[i+1].s){gap={a:g,b:segs[i+1]};break;}
    }
    if(gap){
      name=cbSh(gap.a.to)+'에서 환승 중';
      eta='도착까지 '+Math.max(0,Math.round(arr-n))+'분';
      sub=cbHm(gap.a.e)+'~'+cbHm(gap.b.s)+' 환승';
    }else{
      if(!sg){sg=last;frac=1;}
      const nm=cbSegPair(sg,frac);
      name='지금 '+cbSh(nm[0])+' → '+cbSh(nm[1]);
      eta='도착까지 '+Math.max(0,Math.round(arr-n))+'분';
      const k=Math.floor(frac*sg.stops);
      sub='이 구간 '+cbHm(sg.s+(sg.e-sg.s)*k/sg.stops)+'~'+cbHm(sg.s+(sg.e-sg.s)*(k+1)/sg.stops);
    }
  }
  const pc=Math.max(0,Math.min(100,p*100)).toFixed(2)+'%';
  el.style.setProperty('--p',pc);
  el.classList.toggle('run',run);
  const nowEl=el.querySelector('.cb-now'),etaEl=el.querySelector('.cb-eta'),subEl=el.querySelector('.cbar-sub');
  if(nowEl&&nowEl.textContent!==name)nowEl.textContent=name;
  if(etaEl&&etaEl.textContent!==eta)etaEl.textContent=eta;
  if(subEl&&subEl.textContent!==sub)subEl.textContent=sub;
  const fv=parseFloat(pc)||0;
  el.querySelectorAll('.cbar-tk').forEach(t=>{
    const tp=parseFloat(t.style.getPropertyValue('--tp'))||0;
    t.classList.toggle('pass',tp<=fv+0.5);
  });
}
function tickCommuteBars(nowMin){
  const els=document.querySelectorAll('.cbar');
  if(!els.length)return 0;
  let now=nowMin;
  if(now==null){const d=new Date();now=d.getHours()*60+d.getMinutes()+d.getSeconds()/60;}
  els.forEach(el=>{try{cbPaint(el,now)}catch(e){}});
  return els.length;
}
setInterval(function(){try{tickCommuteBars()}catch(e){}},1000);

function routeTableHTML(dt,e,opts){
  opts=opts||{};
  const cfg=commuteCfg();
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  /* 출근: 오늘 근무면 그 출근, 휴무면 다음 근무 출근. 비번(rest)은 출근 제거 */
  let goNum=null,goDate=null,goStt='';
  if(e.t==='day'||e.t==='night'){goNum=e.n;goDate=dt;goStt=ST[String(e.n)]||'';}
  else if(e.t!=='rest'){
    for(let i=1;i<=14;i++){
      const nd=addD(dt,i),ne=entry(nd);
      if((ne.t==='day'||ne.t==='night')&&ne.n&&ST[String(ne.n)]){goNum=ne.n;goDate=nd;goStt=ST[String(ne.n)];break;}
    }
  }
  const c=num?commuteRows(num,dt):null;
  const hasGo=!!(goNum&&goStt)&&!opts.noGo&&e.t!=='rest';
  const hasBack=!!(c&&c.end);
  if(!hasGo&&!hasBack)return '';
  let goH='',backH='';
  if(hasGo){
    const when=(key(goDate)===key(dt))?'오늘':((goDate.getMonth()+1)+'/'+goDate.getDate()+' '+WD[goDate.getDay()]+'요일');
    const goRows=[['바쁨',0],['보통',cfg.buf],['여유',cfg.buf+pref().extra]].map(([name,buf])=>{
      const home=addMinHHMM(goStt,-(cfg.walk+cfg.ride+buf));
      const stDep=addMinHHMM(home,cfg.walk);
      const legs=routeLegsAt(cfg,stDep,false);
      const detail=(cfg.mode==='car')
        ?('집 '+home+' 출발 → '+cfg.to+' '+addMinHHMM(home,cfg.ride)+' 도착 · 주차·도보 '+cfg.walk+'분')
        :(legs?stnHL(legs.text,cfg):'');
      return {name:name,buf:buf,home:home,stDep:stDep,legs:legs,detail:detail};
    });
    const goBadge=cfg.mode==='car'?'':routeDirBadge(goRows[0].legs);
    goH='<div style="font-weight:700;font-size:13px;margin:4px 0 6px">출근 시각표 · '+when+' '+String(goNum).padStart(2,'0')+'DIA 출근 '+hhmm(goStt)+' · '+(cfg.mode==='car'?('집 → '+cfg.to+' 자차'):stnHL(cfg.from+'역 → '+cfg.to+'역',cfg))+goBadge+'</div>';
    /* 261217-9924: 출근이 오늘이면 그 위에 실시간 위치 바를 얹는다(보통 시각표 기준) */
    goH+=commuteBarHTML(goRows[Math.min(1,goRows.length-1)],cfg,goDate);
    goH+=goRows.map(r=>'<div style="padding:8px 0;border-top:1px solid var(--line)"><b>'+r.name+'</b> · 집에서 <b>'+r.home+'</b> 출발'
        +'<div style="color:var(--ink-3);font-size:12px;line-height:1.6">'+r.detail+' · 출근 '+hhmm(goStt)+' (여유 '+r.buf+'분)</div></div>').join('');
  }
  if(hasBack){
    const ri=commuteReadyInfo(dt,e,c.end);
    const ready=ri.ready;
    const backSample=routeLegsAt(cfg,ready,true);
    const backBadge=cfg.mode==='car'?'':routeDirBadge(backSample);
    backH='<div style="font-weight:700;font-size:13px;margin:4px 0 6px">퇴근 시각표 · '+(cfg.mode==='car'?(cfg.to+' → 집 자차'):stnHL(cfg.to+'역 → '+cfg.from+'역',cfg))+backBadge+' <span style="font-weight:600;color:var(--ink-3);font-size:11.5px">('+ri.basis+')</span></div>';
    [['바쁨',0],['보통',10],['여유',20]].forEach(([name,wait])=>{
      const dep=addMinHHMM(ready,wait);
      const legs=routeLegsAt(cfg,dep,true);
      const home=commuteHomeTime(cfg,dep);
      const detail=(cfg.mode==='car')
        ?(cfg.to+' '+dep+' 출발 → 집 '+addMinHHMM(dep,cfg.ride)+' 도착 · 주차·도보 '+cfg.walk+'분')
        :(legs?stnHL(legs.text,cfg):'');
      backH+='<div style="padding:8px 0;border-top:1px solid var(--line)"><b>'+name+'</b> · '+(cfg.mode==='car'?cfg.to:stnHL(cfg.to+'역',cfg))+'에서 <b>'+dep+'</b> 출발'
        +'<div style="color:var(--ink-3);font-size:12px;line-height:1.6">'+detail+' · 집 도착 '+home+'</div></div>';
    });
  }
  /* 261216-48: 출근·퇴근 모두 있으면 기본 동시 표시 */
  const def=(hasGo&&hasBack)?'both':(hasGo?'go':'back');
  let h='<div class="rtable" style="display:none;margin:0 14px 12px">';
  if(hasGo&&hasBack){
    h+='<div class="rttoggle">'
      +'<button type="button" class="'+(def==='both'?'on':'')+'" onclick="rtToggle(this,\'both\')">출근·퇴근 동시</button>'
      +'<button type="button" class="'+(def==='go'?'on':'')+'" onclick="rtToggle(this,\'go\')">출근</button>'
      +'<button type="button" class="'+(def==='back'?'on':'')+'" onclick="rtToggle(this,\'back\')">퇴근</button></div>';
  }
  if(hasGo)h+='<div data-rt="go" style="display:'+((def==='both'||def==='go')?'block':'none')+'">'+goH+'</div>';
  if(hasBack)h+='<div data-rt="back" style="display:'+((def==='both'||def==='back')?'block':'none')+';'+(hasGo?'border-top:2px dashed var(--line);margin-top:10px;padding-top:10px':'')+'">'+backH+'</div>';
  h+='<div style="color:var(--ink-3);font-size:11px;margin-top:6px">'+(cfg.mode==='car'?'자차 운전 시간은 설정에 넣은 값으로 계산해요.':'역 사이 시간은 노선별 평균으로 계산한 대략값이에요.')+'</div>'
    +'<button type="button" class="btn" style="width:100%;margin-top:8px" onclick="goCommuteSet()">⚙ 출퇴근 설정 바꾸기</button></div>';
  return h;
}
function rtToggle(btn,which){
  const box=btn.closest('.rtable');if(!box)return;
  box.querySelectorAll('.rttoggle button').forEach(b=>b.classList.toggle('on',b===btn));
  box.querySelectorAll('[data-rt]').forEach(d=>{d.style.display=(which==='both'||d.dataset.rt===which)?'block':'none';});
  try{tickCommuteBars()}catch(e){}   /* 탭을 열면 바로 지금 위치로 */
}
function routeTableBtn(dt,e,opts){
  const tbl=routeTableHTML(dt,e,opts);
  if(!tbl)return '';
  const onlyBack=(e&&e.t==='rest')||(opts&&opts.noGo);
  const openTxt=onlyBack?'퇴근 시각표 보기':'출근·퇴근 시각표 보기';
  return '<div style="margin:0 14px 12px;display:flex;gap:8px"><button class="btn" style="flex:1" onclick="var t=this.parentElement.nextElementSibling;var on=t.style.display!==\'none\';t.style.display=on?\'none\':\'block\';this.textContent=on?\''+openTxt+'\':\'시각표 접기\'">'+openTxt+'</button><button type="button" class="btn" style="width:auto;padding:0 14px" title="출퇴근 설정" onclick="goCommuteSet()">⚙ 설정</button></div>'
    +tbl;
}

/* 남은 시간 실시간 표시: 1초마다 갱신, 막대 애니메이션 */
function liveCountHTML(dt,hhmmStr,label,afterText){
  if(key(dt)!==key(new Date()))return '';
  if(!/^\d{1,2}:\d{2}$/.test(String(hhmmStr||'')))return '';
  return '<div class="livecount" data-t="'+hhmmStr+'" data-label="'+label+'"'+(afterText?' data-after="'+afterText+'"':'')+' style="margin:10px 14px 0">'
    +'<div style="display:flex;justify-content:space-between;font-size:12.5px"><span class="lc-label">'+label+'</span><b class="lc-txt">계산 중</b></div>'
    +'<div style="height:6px;border-radius:3px;background:var(--line);overflow:hidden;margin-top:5px">'
    +'<i class="lc-bar" style="display:block;height:100%;width:0;border-radius:3px;background:var(--accent,#c96442);transition:width 1s linear"></i></div></div>';
}
function tickLiveCounts(){
  document.querySelectorAll('.livecount').forEach(el=>{
    if(el.dataset.list){
      const items=JSON.parse(el.dataset.list);
      const now=new Date();
      let target=null,label='';
      for(const it of items){
        const [h,m]=it.t.split(':').map(Number);
        const d=new Date(now); d.setHours(h,m,0,0);
        if(d>now){target=d;label=it.label;break;}
      }
      const txt=el.querySelector('.lc-txt'),bar=el.querySelector('.lc-bar'),lab=el.querySelector('.lc-label');
      if(!target){lab.textContent='오늘 근무';txt.textContent='다 끝났어요';bar.style.width='100%';return;}
      lab.textContent=label;
      const diff=Math.round((target-now)/1000);
      const hh=Math.floor(diff/3600),mm=Math.floor(diff%3600/60),ss=diff%60;
      txt.textContent=(hh?hh+'시간 ':'')+mm+'분 '+String(ss).padStart(2,'0')+'초 남음';
      bar.style.width=Math.max(0,Math.min(100,100-diff/7200*100))+'%';
      return;
    }
    const [h,m]=el.dataset.t.split(':').map(Number);
    const target=new Date(); target.setHours(h,m,0,0);
    let diff=Math.round((target-Date.now())/1000);
    const txt=el.querySelector('.lc-txt'),bar=el.querySelector('.lc-bar');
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
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  if(!num||!DATA.tr)return null;
  const tr=DATA.tr[S.office]; if(!tr)return null;
  const dk=dayKindFor(dt)==='토요일'?'토요일':dayKindFor(dt)==='공휴일'?'공휴일':'평일';
  const rows=(tr[dk]&&tr[dk][String(num)])||[];
  if(!rows.length)return null;
  const stt=ST[String(num)]||(typeof DIA_T!=='undefined'&&DIA_T[String(num)]&&DIA_T[String(num)].s)||'00:00';
  const [sh,sm]=stt.split(':').map(Number);
  const base=sh*60+sm;
  const pieces=rows.map(r=>{
    const [h,m]=String(r[1]).split(':').map(Number);
    let mins=h*60+m;
    let off=mins-base; if(off<-360)off+=1440;
    return {kind:r[0],time:String(h).padStart(2,'0')+':'+String(m).padStart(2,'0'),mins:mins,off:off};
  }).sort((a,b)=>a.off-b.off);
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
  const p=x=>{const a=String(x).split(':').map(Number);return a[0]*60+(a[1]||0);};
  if(p(d.s)<=p(d.e))return '';
  return ' <span style="font-weight:800;color:#3a4f8a">· 기상 '+wakeBeforeTxt(d.s)+'</span>';}
function wakeBeforeTxt(s){const p=String(s).split(':').map(Number);const w=((p[0]*60+p[1]-60)%1440+1440)%1440;return String(Math.floor(w/60)).padStart(2,'0')+':'+String(w%60).padStart(2,'0');}
/* 회차시간과 양산중앙역발가락: 다이아 구간 자료에서 계산 */
function diaLegsNorm(dt,e){
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  if(!num||typeof diaRec!=='function')return null;
  const rec=diaRec(S.office,dt,num);
  if(!rec||!rec.legs||!rec.legs.length)return null;
  const stt=ST[String(num)]||(typeof DIA_T!=='undefined'&&DIA_T[String(num)]&&DIA_T[String(num)].s)||'00:00';
  const [sh,sm]=stt.split(':').map(Number);
  const base=sh*60+sm;
  const toMin=t=>{const p=String(t||'').split(':').map(Number);return p[0]*60+(p[1]||0);};
  const legs=rec.legs.map(l=>{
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
  return legs;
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
      +(gap>=240?((i+1)+'조각 뒤 '+(sleepPlace(num)||diaStnName(last.to)+'박')+' 취침 · 기상 '+fmt(absNext-60)+' (다음 조각 1시간 전)<br>'):'')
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
      h+='<div style="margin:6px 14px 0;font-size:12.5px;line-height:1.6">밥은 '+w.stn+'에서 '+(gap<mealGapShort()?fmt(absNext-14)+'까지 바로 먹어야 해요':fmt(absNext-30)+'까지 먹기 시작, '+fmt(absNext-10)+' 출발')+'</div>';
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
  const [bsh,bsm]=(ST[String(num)]||'00:00').split(':').map(Number);
  const base=new Date(now);base.setHours(bsh,bsm,0,0);
  const fire=(when,title,body)=>{
    const diff=when-now;
    if(diff>0&&diff<70000){
      const k=title+when.getTime();
      if(!_alarmed.has(k)){_alarmed.add(k);new Notification(title,{body:body});}
    }
  };
  for(let i=0;i<groups.length-1;i++){
    const nextOff=groups[i+1][0].off;
    const absNext=new Date(base.getTime()+nextOff*60000);
    fire(new Date(absNext-120*60000),'승차신고 시작','지금부터 승차신고할 수 있어요.');
    fire(new Date(absNext-30*60000),'승차신고 마감 임박','15분 뒤 마감이에요. 지금 신고해 주세요.');
    fire(new Date(absNext-60*60000),'기상 시간','사업 시작 1시간 전이에요.');
  }
}
setInterval(checkReportAlarms,30000);

const HANDOVER={"weekday": {"4": [["2024", "광안", "20"]], "5": [["2028", "광안", "21"]], "6": [["2030", "광안", "22"]], "8": [["2042", "광안", "28"]], "9": [["2048", "광안", "30"], ["2287", "광안", "10"]], "14": [["2068", "광안", "33"], ["2314", "광안", "18"]], "15": [["2060", "광안", "34"]], "16": [["2074", "광안", "36"]], "17": [["2309", "광안", "16"]], "18": [["2047", "광안", "31"]], "19": [["2098", "광안", "40"], ["2143", "광안", "50"]], "20": [["2152", "광안", "49"]], "21": [["2097", "호포", "30"], ["2111", "호포", "31"], ["2166", "광안", "52"]], "25": [["2113", "호포", "33"], ["2178", "광안", "33"]], "27": [["2202", "광안", "38"]], "28": [["2116", "광안", "22"]], "29": [["2117", "호포", "36"], ["2208", "광안", "41"]], "30": [["2118", "광안", "44"]], "31": [["2072", "호포", "21"]], "34": [["2172", "호포", "39"]], "38": [["2255", "광안", "6"]], "39": [["2262", "광안", "54"]], "40": [["2129", "광안", "47"], ["2257", "광안", "7"]], "42": [["2137", "광안", "48"], ["2210", "호포", "51"], ["2259", "광안", "8"]], "43": [["2114", "호포", "21"], ["2198", "호포", "48"]], "45": [["2151", "광안", "34"], ["2271", "광안", "11"]], "46": [["2155", "광안", "51"]], "47": [["2150", "호포", "27"], ["2281", "광안", "1"]], "48": [["2193", "호포", "28"]], "50": [["2253", "호포", "43"]], "54": [["2297", "광안", "2"]]}, "saturday": {"2": [["2034", "광안", "22"]], "6": [["2028", "광안", "19"]], "7": [["2030", "광안", "20"]], "8": [["2260", "광안", "17"]], "9": [["2048", "광안", "25"], ["2271", "광안", "12"]], "11": [["2050", "광안", "27"]], "13": [["2052", "광안", "29"], ["2288", "광안", "9"]], "14": [["2296", "광안", "18"]], "16": [["2056", "광안", "31"]], "17": [["2291", "광안", "16"]], "18": [["2054", "광안", "30"]], "20": [["2059", "광안", "34"]], "21": [["2164", "광안", "52"]], "22": [["2094", "호포", "37"]], "23": [["2075", "호포", "24"], ["2166", "광안", "30"]], "26": [["2198", "광안", "39"]], "27": [["2116", "광안", "46"]], "28": [["2163", "호포", "22"]], "30": [["2087", "광안", "42"]], "31": [["2089", "광안", "43"], ["2217", "광안", "50"]], "32": [["2082", "광안", "38"]], "33": [["2223", "광안", "3"]], "35": [["2159", "호포", "46"]], "36": [["2227", "광안", "5"]], "37": [["2229", "광안", "6"]], "38": [["2231", "광안", "7"]], "39": [["2239", "광안", "10"]], "40": [["2102", "호포", "23"]], "41": [["2243", "광안", "3"]], "43": [["2247", "광안", "5"]], "46": [["2116", "호포", "26"], ["2182", "광안", "33"], ["2253", "광안", "12"]], "48": [["2269", "광안", "11"]], "49": [["2275", "광안", "1"]], "50": [["2279", "광안", "2"]], "51": [["2199", "광안", "48"], ["2273", "광안", "14"]], "52": [["2281", "광안", "13"]]}, "holiday": {"1": [["2260", "광안", "9"]], "2": [["2032", "광안", "21"]], "5": [["2228", "광안", "48"]], "6": [["2028", "광안", "19"]], "9": [["2046", "광안", "25"], ["2243", "광안", "13"]], "10": [["2240", "광안", "17"]], "11": [["2048", "광안", "27"]], "12": [["2035", "광안", "18"]], "13": [["2050", "광안", "30"]], "14": [["2270", "광안", "18"]], "16": [["2054", "광안", "32"]], "17": [["2265", "광안", "16"]], "18": [["2052", "광안", "31"]], "19": [["2092", "광안", "39"]], "20": [["2098", "호포", "22"], ["2151", "광안", "36"]], "22": [["2154", "광안", "27"]], "23": [["2075", "호포", "20"], ["2176", "광안", "34"]], "24": [["2186", "광안", "35"]], "25": [["2077", "광안", "37"]], "26": [["2190", "광안", "38"]], "30": [["2120", "호포", "23"], ["2192", "광안", "39"]], "31": [["2085", "광안", "41"], ["2150", "호포", "28"]], "32": [["2201", "광안", "4"]], "33": [["2203", "광안", "5"]], "35": [["2219", "광안", "4"]], "38": [["2223", "광안", "11"]], "39": [["2225", "광안", "6"]], "40": [["2239", "광안", "11"]], "42": [["2189", "호포", "31"]], "43": [["2167", "호포", "30"], ["2237", "광안", "10"]], "48": [["2199", "광안", "3"], ["2255", "광안", "13"]]}};

function handoverHTML(dt,e){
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
          const guide=gap<mealGapShort()?' ('+fmt(absEnd-14)+'까지 바로 먹어야 해요)':'';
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
function umbrellaHTML(dt){
  if(key(dt)!==key(new Date())||typeof wxAt!=='function')return '';
  const w=wxAt(new Date()); if(!w)return '';
  if(!(w.precip>0||w.prob>=60))return '';
  let stop='';
  for(let i=1;i<=12;i++){
    const d=new Date(Date.now()+i*3600000);
    const x=wxAt(d);
    if(x&&x.prob<40&&!(x.precip>0)){stop=' · 비는 '+d.getHours()+'시쯤 그칠 것 같아요';break;}
  }
  return '<div style="margin:10px 14px 0;padding:10px 12px;border-radius:11px;background:#e8f0fe;color:#1a3a6b;font-weight:700">☂ 우산 챙기세요'+stop+'</div>';
}
function weekSummaryHTML(){
  const today=new Date(); today.setHours(0,0,0,0);
  const mon=addD(today,-(today.getDay()===0?6:today.getDay()-1));
  let pieces=0,inout=0,meals=0,longest=0;
  for(let i=0;i<7;i++){
    const dt=addD(mon,i),e=entry(dt);
    const p=diaPieces(dt,e);
    if(p)pieces+=p.pieces.length;
    const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
    const rec=num&&typeof diaRec==='function'?diaRec(S.office,dt,num):null;
    if(rec&&rec.marks)inout+=rec.marks.length;
    if(mealChanceHTML(dt,e).includes('가능'))meals++;
    const legs=diaLegsNorm(dt,e);
    if(legs){
      const groups=[];let cur=null;
      legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
      for(let j=0;j<groups.length-1;j++){
        const last=groups[j][groups[j].length-1];
        const gap=groups[j+1][0].off-(last.off+(last.end-last.start));
        if(gap>longest)longest=gap;
      }
    }
  }
  return '<div style="margin:10px 14px 12px;color:var(--ink-3);font-size:12.5px;line-height:1.7">이번 주 조각 '+pieces+'개 · 입고·출고 '+inout+'번 · 밥 먹을 수 있는 날 '+meals+'일 · 가장 긴 대기 '+Math.floor(longest/60)+'시간 '+(longest%60)+'분</div>';
}
function mateDirHTML(dt,e){
  const mates=(S.mates||[]);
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
  try{const v=Number(localStorage.getItem(WAKE_GAP_KEY));if(Number.isFinite(v)&&v>=5)return v;}catch(e){}
  return 40;
}
function pref(){return Object.assign({alarm:30,meal:30,extra:15,scale:90,wakeGap:_storedWakeGap(),fold:{}},S.pref||{});}
function wakeGapVal(){
  const v=Number(pref().wakeGap);
  return Number.isFinite(v)&&v>=5?v:40;
}
function calcWakeTime(leaveStr,gap){
  if(!leaveStr||String(leaveStr).indexOf(':')<0)return '';
  const p=String(leaveStr).split(':').map(Number);
  if(!Number.isFinite(p[0])||!Number.isFinite(p[1]))return '';
  const g=Number.isFinite(Number(gap))?Number(gap):wakeGapVal();
  const raw=((p[0]*60+p[1]-g)%1440+1440)%1440;
  const rounded=Math.floor(raw/5)*5;
  return String(Math.floor(rounded/60)).padStart(2,'0')+':'+String(rounded%60).padStart(2,'0');
}
function adjustWakeGap(delta){
  S.pref=pref();
  const next=Math.max(5,Math.min(180,wakeGapVal()+delta));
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
    el.onchange=()=>{S.pref=pref();S.pref[map[id]]=Number(el.value);save();applyScale();try{renderHero();}catch(e){}};
  });
}
setInterval(bindPref,1500);
setTimeout(applyScale,800);

/* 광안·호포 날씨와 주간 날씨 (261217-108: 표시명·좌표는 STN_LABEL·PLACE_CFG) */
let _wxPlace=null;   /* 내부 키: 'gwangan'|'hopo' */
function wxKeyOf(o){return (o==='hopo')?'hopo':'gwangan';}
function wxPlaceHTML(dt){
  const place=_wxPlace||wxKeyOf(S.office);
  return '<div style="margin:10px 14px 0">'
    +'<div style="display:flex;gap:6px">'
    +['gwangan','hopo'].map(k=>'<button class="btn" style="flex:1;padding:7px 0;font-size:13px;'+(k===place?'background:var(--accent);color:var(--on-accent,#fff)':'')+'" onclick="_wxPlace=\''+k+'\';renderHero()">'+stnLabel(k)+' 날씨</button>').join('')
    +'<button class="btn" style="flex:1;padding:7px 0;font-size:13px" onclick="loadWeekWx(this)">주간 날씨</button></div>'
    +'<div id="wxPlaceNow" style="margin-top:8px;font-size:13px">'+stnLabel(place)+' 날씨 불러오는 중…</div>'
    +'<div id="wxWeek" style="margin-top:6px;font-size:12.5px;line-height:1.8"></div></div>'
    +'';
}
setInterval(()=>{const el=document.getElementById('wxPlaceNow');if(el&&el.textContent.indexOf('불러오는 중')>=0&&!el.dataset.loading){el.dataset.loading=1;loadPlaceWx(_wxPlace||wxKeyOf(S.office));}},1200);
async function loadPlaceWx(place){
  const [lat,lon]=(PLACE_CFG.wxPlaces||{})[place]||[PLACE_CFG.wxLat,PLACE_CFG.wxLon];
  const pname=stnLabel(place);
  try{
    const r=await fetch('https://api.open-meteo.com/v1/forecast?latitude='+lat+'&longitude='+lon+'&current=temperature_2m,precipitation,weather_code&hourly=precipitation_probability&timezone=Asia%2FSeoul&forecast_days=1');
    const j=await r.json();
    const el=document.getElementById('wxPlaceNow'); if(!el)return;
    const prob=j.hourly&&j.hourly.precipitation_probability?j.hourly.precipitation_probability[new Date().getHours()]:null;
    el.innerHTML=pname+' 지금 <b>'+Math.round(j.current.temperature_2m)+'°</b>'
      +(prob!=null?' · 비 올 확률 <b>'+prob+'%</b>':'')
      +(j.current.precipitation>0?' · 비 오는 중':'');
  }catch(e){const el=document.getElementById('wxPlaceNow');if(el)el.textContent=pname+' 날씨를 불러오지 못했어요';}
}
async function loadWeekWx(btn){
  const place=_wxPlace||wxKeyOf(S.office);
  const [lat,lon]=(PLACE_CFG.wxPlaces||{})[place]||[PLACE_CFG.wxLat,PLACE_CFG.wxLon];
  const box=document.getElementById('wxWeek'); if(box)box.textContent='주간 날씨 불러오는 중…';
  try{
    const r=await fetch('https://api.open-meteo.com/v1/forecast?latitude='+lat+'&longitude='+lon+'&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&timezone=Asia%2FSeoul&forecast_days=7');
    const j=await r.json();
    const dow=['일','월','화','수','목','금','토'];
    if(box)box.innerHTML=j.daily.time.map((t,i)=>{
      const d=new Date(t+'T00:00:00');
      return (d.getMonth()+1)+'/'+d.getDate()+' '+dow[d.getDay()]+'요일 · 최고 '+Math.round(j.daily.temperature_2m_max[i])+'° 최저 '+Math.round(j.daily.temperature_2m_min[i])+'° · 비 올 확률 '+(j.daily.precipitation_probability_max[i]??'-')+'%';
    }).join('<br>');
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
      ||!!(t&&t.closest&&t.closest('.weekstrip,#heroCard,.sheet,.pop,.toolpop,nav,.seg,.styleopts,.pickrow,.qstrip,.nearchips,.fchips,input,select,textarea,[data-noswipe]'))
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
    if(Math.abs(dx)<110||Math.abs(dy)>45||Math.abs(dx)<Math.abs(dy)*2.2)return;
    const cur=document.querySelector('nav button.on');
    if(!cur)return;
    if(cur.dataset.p==='cal')return; /* 달력은 달 이동이 따로 있음 */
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
  const legs=diaLegsNorm(dt,e); if(!legs)return '';
  const groups=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  const lines=groups.map((g,i)=>{
    const last=g[g.length-1];
    return (i+1)+'조각은 '+last.to+'역에서 내려요';
  });
  return '<div style="margin:8px 14px 0;font-size:13px;line-height:1.8">'+lines.join('<br>')+'</div>';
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
  const endVal=document.getElementById('swapEnd').value||'18:00';
  const [eh,em]=endVal.split(':').map(Number);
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
  box.innerHTML=out.length?out.slice(0,12).join('<br>'):'그 시각까지 마치는 주간 다이아가 없어요';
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
  if(!id||id.dataset.bound)return;
  id.dataset.bound=1;
  id.value=S.uid||''; emp.value=S.emp||''; nm.value=S.my||'';
  renderProfDates(true);
  ['profHire','profSolo'].forEach(k=>{const el=document.getElementById(k);if(el)el.onchange=saveProfDates;});
  btn.onclick=()=>{
    if(!saveProfDates())return;
    S.uid=id.value.trim(); S.emp=emp.value.trim(); S.my=nm.value.trim(); save();
    document.getElementById('profNote').textContent='저장했어요. '+(S.my||'이름 없음')+(S.emp?' · 사번 '+S.emp:'');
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

/* 내 교번 패턴 설정 */
function bindPattern(){
  const btn=document.getElementById('btnPatApply');
  if(!btn||btn.dataset.bound)return;
  btn.dataset.bound=1;
  const dEl=document.getElementById('patDate');
  if(!dEl.value)dEl.value=key(new Date());
  ['uiCalTime','uiCalMemo','uiFirstCal','uiFlipTabs'].forEach(id=>{
    const el=document.getElementById(id);
    if(el){el.checked=!!(S.ui&&S.ui[id]);el.onchange=()=>{S.ui=S.ui||{};S.ui[id]=el.checked;save();location.reload();};}
  });
  document.getElementById('btnGuide').onclick=()=>{
    const g=document.getElementById('guideBox');
    g.style.display=g.style.display==='none'?'block':'none';
  };
  btn.onclick=()=>{
    const note=document.getElementById('patNote');
    const dt=D(dEl.value), kind=document.getElementById('patKind').value;
    const num=Number(document.getElementById('patNum').value)||null;
    const arr=PAT[S.office]||[];
    const diff=daysBetween(D(START),dt);
    let best=-1;
    for(let i=0;i<arr.length;i++){
      const [t,n]=arr[i];
      if(t===kind&&(!num||Number(n)===num)){best=i;break;}
    }
    if(best<0){note.textContent='패턴에서 그 근무를 찾지 못했어요. 종류와 번호를 확인해 주세요.';return;}
    S.patOffset=((best-diff)%arr.length+arr.length)%arr.length;S.patOffice=S.office;S.patSet=true;
    save();
    const e=baseEntry(dt);
    note.textContent='달력에 넣었어요. '+dEl.value+' 근무는 '+shiftName(e)+'로 맞춰졌어요. 홈과 달력이 이 패턴으로 다시 계산됩니다.';
    setTimeout(()=>location.reload(),900);
  };
}
setInterval(bindPattern,1500);
/* 첫 화면·탭 순서 설정 */
window.addEventListener('load',()=>{
  setTimeout(()=>{
    if(S.ui&&S.ui.uiFirstCal){const t=document.querySelector('button[data-p="cal"]');if(t)t.click();}
    if(S.ui&&S.ui.uiFlipTabs){
      const nav=document.querySelector('nav.tabs')||document.querySelector('.tabs');
      if(nav){[...nav.children].reverse().forEach(c=>nav.appendChild(c));}
    }
  },600);
});

/* 연동: 달력 파일, 위젯 주소, 알람 복사 */
function bindLinks(){
  const ics=document.getElementById('btnIcs');
  if(!ics||ics.dataset.bound)return;
  ics.dataset.bound=1;
  const note=document.getElementById('linkNote');
  ics.onclick=()=>{
    const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//교번표//KO'];
    const t0=new Date();t0.setHours(0,0,0,0);
    for(let i=0;i<90;i++){
      const d=addD(t0,i),e=entry(d);
      const ymd=key(d).replace(/-/g,'');
      lines.push('BEGIN:VEVENT','UID:'+ymd+'@shift','DTSTART;VALUE=DATE:'+ymd,
        'SUMMARY:'+shiftName(e),'END:VEVENT');
    }
    lines.push('END:VCALENDAR');
    const blob=new Blob([lines.join('\r\n')],{type:'text/calendar'});
    const a=document.createElement('a');
    a.href=URL.createObjectURL(blob);a.download='교번표.ics';a.click();
    note.textContent='앞으로 90일 근무 달력 파일을 내려받았어요. 구글 캘린더나 휴대전화 달력에 가져오면 됩니다.';
  };
  document.getElementById('btnWidget').onclick=()=>{
    const url=location.origin+location.pathname+'?widget=1';
    if(navigator.clipboard)navigator.clipboard.writeText(url);
    note.textContent='히어로보드 주소를 복사했어요. 웹 위젯 앱에 붙여 넣으면 오늘 근무만 크게 보여요.';
  };
  document.getElementById('btnAlarmCopy').onclick=()=>{
    const d=new Date(),e=entry(d);
    const t=diaTimes(e);
    const txt=t?('출근 '+t.s+' · 퇴근 '+t.e+' · 집에서 나갈 시각은 홈 카드 기준'):'오늘은 출근이 없어요';
    if(navigator.clipboard)navigator.clipboard.writeText(txt);
    note.textContent='알람 시각을 복사했어요. '+txt;
  };
  document.getElementById('btnNotify').onclick=()=>{
    if('Notification' in window)Notification.requestPermission().then(p=>{
      note.textContent=p==='granted'?'알림을 허용했어요. 앱이 열려 있을 때 알람이 와요.':'알림이 허용되지 않았어요.';
    });
  };
}
setInterval(bindLinks,1500);
/* 위젯 모드: 달력 */
if(location.search.indexOf('widget=cal')>=0){
  window.addEventListener('load',()=>setTimeout(()=>{
    const now=new Date(),y=now.getFullYear(),m=now.getMonth();
    const first=new Date(y,m,1),last=new Date(y,m+1,0).getDate();
    let cells='';
    for(let i=0;i<first.getDay();i++)cells+='<div></div>';
    for(let d=1;d<=last;d++){
      const dt=new Date(y,m,d),e=entry(dt);
      const today=d===now.getDate();
      cells+='<div style="text-align:center;padding:5px 0;border-radius:8px;'+(today?'background:#f3e2d3;font-weight:800':'')+'">'
        +'<div style="font-size:11px;color:#8a7a63">'+d+'</div>'
        +'<div style="font-size:12px;font-weight:700">'+label(e,dt)+'</div></div>';
    }
    document.body.innerHTML='<div style="padding:16px;font-family:sans-serif">'
      +'<div style="font-size:16px;font-weight:800;text-align:center;margin-bottom:10px">'+y+'년 '+(m+1)+'월 교번표</div>'
      +'<div style="display:grid;grid-template-columns:repeat(7,1fr);gap:2px">'+cells+'</div></div>';
  },800));
}
/* 위젯 모드: 오늘 근무만 크게 */
if(location.search.indexOf('widget=1')>=0){
  window.addEventListener('load',()=>setTimeout(()=>{
    const e=entry(new Date());
    document.body.innerHTML='<div style="padding:24px;font-family:sans-serif;text-align:center">'
      +'<div style="font-size:15px;color:#8a7a63">오늘 근무</div>'
      +'<div style="font-size:40px;font-weight:800;margin:10px 0">'+shiftName(e)+'</div>'
      +'<div style="font-size:16px">'+(diaTimes(e)?diaTimes(e).s+' 출근 · '+diaTimes(e).e+' 퇴근':'')+'</div></div>';
  },800));
}

/* 테마와 글자 커스텀 (261217-123: 5종 디자인 클로드형·밝은형·어두운형·유리형·최소형 지원) */
function applyCustom(){
  const raw=(S.ui&&S.ui.preset)||'claude';
  const alias={cream:'claude',pastel:'glass',mono:'minimal'};
  const p=alias[raw]||raw;
  const root=document.documentElement;
  const presets={
    claude:{'--bg':'#faf6ee','--bg-soft':'#f3ecdd','--card':'#fffdf8','--line':'#e7dcc8','--ink':'#1f1e1c','--ink-2':'#4e4a44','--ink-3':'#635e56','--accent':'#b3512f'},
    light:{'--bg':'#f6f8fb','--bg-soft':'#eaf0f7','--card':'#ffffff','--line':'#d6dfeb','--ink':'#151b26','--ink-2':'#3e4959','--ink-3':'#556275','--accent':'#2557a7'},
    dark:{'--bg':'#141311','--bg-soft':'#1e1d1a','--card':'#22201d','--line':'#3a3630','--ink':'#f5f2ea','--ink-2':'#d4cfc5','--ink-3':'#b3ada2','--accent':'#f08c63'},
    glass:{'--bg':'#eef4f8','--bg-soft':'#e1ebf2','--card':'rgba(255,255,255,0.88)','--line':'#c7d8e6','--ink':'#17212b','--ink-2':'#3d4e5e','--ink-3':'#526475','--accent':'#1d6f8a'},
    minimal:{'--bg':'#f7f7f8','--bg-soft':'#ededf0','--card':'#ffffff','--line':'#dcdce2','--ink':'#18181b','--ink-2':'#45454d','--ink-3':'#5c5c66','--accent':'#27272a'}
  };
  const isDark=(root.getAttribute('data-theme')==='dark'||p==='dark');
  if(isDark){
    root.setAttribute('data-theme','dark');
    Object.entries(presets.dark).forEach(([k,v])=>root.style.setProperty(k,v));
  }else{
    Object.entries(presets[p]||presets.claude).forEach(([k,v])=>root.style.setProperty(k,v));
  }
  root.setAttribute('data-sh-design',p);  /* 261217-114: 공용 app-design.js 의 data-design 과 충돌 회피 */
  document.querySelectorAll('[data-theme-preset]').forEach(b=>{
    b.classList.toggle('on', b.dataset.themePreset===p);
  });
  if(S.ui&&S.ui.font)document.body.style.fontFamily=S.ui.font+',sans-serif';
  const sc=(S.ui&&S.ui.scale)||0.9;
  document.body.style.zoom=sc;
}
function bindCustom(){
  const btns=document.querySelectorAll('[data-theme-preset]');
  if(!btns.length||btns[0].dataset.bound)return;
  btns[0].dataset.bound=1;
  btns.forEach(b=>b.onclick=()=>{
    S.ui=S.ui||{};
    const p=b.dataset.themePreset;
    S.ui.preset=p;
    if(p==='dark')S.theme='dark';
    else if(S.theme==='dark')S.theme='light';
    save();
    if(typeof applyTheme==='function')applyTheme();
    else applyCustom();
    toast('디자인을 바꿨어요');
  });
  const fs=document.getElementById('fontSel'),ss=document.getElementById('scaleSel');
  if(fs){fs.value=(S.ui&&S.ui.font)||'';fs.onchange=()=>{S.ui=S.ui||{};S.ui.font=fs.value;save();applyCustom();};}
  if(ss){ss.value=String((S.ui&&S.ui.scale)||0.9);ss.onchange=()=>{S.ui=S.ui||{};S.ui.scale=Number(ss.value);save();applyCustom();};}
  applyCustom();
}
setInterval(bindCustom,1500);
window.addEventListener('load',()=>setTimeout(applyCustom,500));

/* 261216-253: 이름 칩 제거 — 이름 목록은 등록 팝업 안에서만 */
function renderMatePick(){const box=document.getElementById('matePick');if(box)box.innerHTML='';}

/* 홈 화면 테마 버튼 */
function bindThemeBtn(){
  const btn=document.getElementById('themeBtn');
  if(!btn||btn.dataset.bound)return;
  btn.dataset.bound=1;
  const label=()=>{btn.textContent=S.theme==='dark'?'☾':S.theme==='light'?'☀':'◐';
    btn.title='화면 '+(S.theme==='dark'?'어둡게':S.theme==='light'?'밝게':'자동');};
  label();
  btn.onclick=()=>{
    S.theme=S.theme==='auto'?'light':S.theme==='light'?'dark':'auto';
    save();applyTheme();label();
  };
}
setInterval(bindThemeBtn,1500);

/* 맨 밑 주 달력: 눌러서 다이아 그림, 밀어서 주 이동, 달력과 연동 */
function bindWeekStrip(){
  const box=document.getElementById('weekDays');
  if(!box||box.dataset.bound)return;
  box.dataset.bound=1;
  box.addEventListener('click',e=>{
    if(Date.now()-(window._wkSwipeAt||0)<350)return;
    const cell=e.target.closest('.wd');
    if(!cell)return;
    const cells=[...box.querySelectorAll('.wd')];
    const idx=cells.indexOf(cell);
    if(idx<0)return;
    const now=new Date();now.setHours(0,0,0,0);
    const sun=addD(now,-now.getDay()+wkOff*7);
    const dt=addD(sun,idx);
    viewY=dt.getFullYear();viewM=dt.getMonth();
    if(typeof renderCal==='function')renderCal();
    openSheet(dt);
  });
}
setInterval(bindWeekStrip,1500);
function goCardHTML(dt,opts){ opts=opts||{}; const _sheet=!!opts.sheet; _foldIdx=0; const _guide=_sheet?'':setupGuideHTML();
  const e=entry(dt);
  const ex=(typeof wxExtraWalk==='function')?wxExtraWalk(dt):0;
  const walk=(typeof WALK_MIN==='function'?WALK_MIN():15)+ex;
  const hhmmOf=bujeon=>{
    const [bh,bm]=String(bujeon).split(':').map(Number);
    const d=new Date(2000,0,1,bh,bm-walk);
    return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
  };
  const addMin=(t,n)=>{
    const [h,m]=String(t).split(':').map(Number);
    const d=new Date(2000,0,1,h,m+n);
    return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
  };
  // 상태 카드: 오늘은 몇 비번/휴무예요 · 다음 주간은 몇 다이아예요
  if(e.t!=='day'&&e.t!=='night'){
    const isToday=key(dt)===key(new Date());
    const dayWord=isToday?'오늘은':(dt.getMonth()+1)+'월 '+dt.getDate()+'일은';
    const badge=(typeof seqBadge==='function')?seqBadge(e,dt):'';
    let title;
    const badgeHtml=badge?'<span class="gobadge" style="display:inline-block;padding:2px 10px;border-radius:10px;background:'+statusColor(e.t)+';color:#fff;font-size:12px;font-weight:800;margin-left:8px;vertical-align:middle">'+badge+'</span>':'';
    if(e.t==='rest'&&e.prevNight)title=dayWord+' '+e.prevNight+' 비번이에요'+badgeHtml+sleepBadge(e.prevNight);
    else if(badge)title=(dt.getMonth()+1)+'월 '+dt.getDate()+'일('+WD[dt.getDay()]+')은 휴일이에요'+badgeHtml;
    else title=dayWord+' 쉬는 날이에요';
    let nextDay='';
    for(let i=1;i<=14;i++){
      const nd=addD(dt,i),ne=entry(nd);
      if(ne.t==='day'&&ne.n){
        nextDay='다음 근무는 '+i+'일 뒤 '+(nd.getMonth()+1)+'/'+nd.getDate()+' '+WD[nd.getDay()]+'요일 <b>'+ne.n+'다이아</b>예요'
          +(!_sheet&&ST[String(ne.n)]?' · 출근 <b class="go-time">'+hhmm(ST[String(ne.n)])+'</b>':'');
        break;
      }
    }
    let h='<div class="gocard k-'+e.t+'"><div class="goc-h"><b>'+title+'</b>'
      +(e.t==='rest'&&e.prevNight?'<span class="goc-t">전날 야간 '+String(e.prevNight).padStart(2,'0')+'DIA</span>':'')
      +'</div><div class="goc-off"><div style="color:rgba(255,255,255,.9);font-size:12.5px;margin-bottom:6px">오늘은 '+WD[new Date().getDay()]+'요일이에요</div>';
    if(e.t==='rest'&&e.prevNight){
      const c=commuteRows(e.prevNight,dt);
      if(c&&c.end){
        const cfg=commuteCfg();
        const ri=commuteReadyInfo(dt,e,c.end);
        const ready=ri.ready;
        const home=commuteHomeTime(cfg,ready);
        h+='전날 야간 <b>'+c.end+'</b> 퇴근 → <b>'+home+'</b> 집 도착<br>'
          +'<span style="color:var(--ink-3)">'+(cfg.mode==='car'?('실제로는 '+ready+'부터 출발할 수 있어요 ('+ri.basis+') · '+cfg.to+' → 집 자차 '+cfg.ride+'분'):('실제로는 '+ready+'부터 열차를 탈 수 있어요 ('+ri.basis+') · '+cfg.to+'역 → '+cfg.from+'역'))+'</span>';
      }
    }
    if(nextDay)h+='<br>'+nextDay;
    const _rc=commuteRows(e.prevNight||0,dt);
    const _ready=_rc&&_rc.end?commuteReadyInfo(dt,e,_rc.end).ready:'';
    const _nowMin=new Date().getHours()*60+new Date().getMinutes();
    const _toMin=t=>{const q=String(t||'').split(':').map(Number);return q[0]*60+(q[1]||0);};
    const _done=isToday&&_ready&&_nowMin>=_toMin(_ready);
    const _commuteInner=_sheet
      ? routeTableBtn(dt,e,{noGo:true})
      : (_done
        ? commuteDoneHTML(dt,_nowMin<_toMin(_rc.end)?_ready:'')+routeTableBtn(dt,e)
        : liveCountHTML(dt,_ready,'열차 탈 수 있는 시각까지','수고하셨어요')+wxCardLine(dt,_rc&&_rc.end)+routeTableBtn(dt,e));
    h+='</div></div>'+foldSec('출퇴근',_commuteInner,true)
    +foldSec('오늘 근무',todayWorkHTML(dt,e),true,statusColor(e.t))
    +foldSec('알람과 이번 주',alarmBtnHTML()+weekSummaryHTML()+monthSummaryHTML()+swapFinderHTML()+mateDirHTML(dt,e),false)
    +foldSec('날씨',umbrellaHTML(dt)+wxPlaceHTML(dt),true);
    return _guide+h;
  }
  const num=e.n;
  const cfg=commuteCfg();
  if(_sheet){
    return '<div class="gocard k-'+e.t+'">'
      +foldSec('오늘 근무',todayWorkHTML(dt,e),true,statusColor(e.t))
      +foldSec('날씨',umbrellaHTML(dt)+wxPlaceHTML(dt),true)
      +routeTableBtn(dt,e,{noGo:true})+'</div>';
  }
  if(!(cfg.from===PLACE_CFG.defFrom&&S.office!=='hopo'&&!cfg.rideManual)){
    const stt2=ST[String(num)]||'';
    const c2=commuteRows(num,dt);
    const night2=(e.t==='night');
    const exUse=(cfg.mode==='car')?0:ex;
    const total=cfg.walk+exUse+cfg.ride+cfg.buf;
    const leave=stt2?addMin(stt2,-total):'';
    const ri2=(c2&&c2.end)?commuteReadyInfo(dt,e,c2.end):null;
    const home2=ri2?commuteHomeTime(cfg,ri2.ready):'';
    return '<div class="gocard k-'+e.t+'"><div class="goc-h"><b>🏠 집에서 나가는 시간</b>'
      +'<span style="display:flex;gap:6px;align-items:center;margin-left:auto"><span class="goc-t">'+String(num).padStart(2,'0')+'DIA · '+dayKindFor(dt)+'</span><button type="button" class="btn" style="width:auto;padding:4px 10px;font-size:12px" onclick="goCommuteSet()">⚙ 설정</button></span></div>'
      +'<div class="goc-main"><div class="goc-lbl">집에서 나가면 돼요 (여유 '+cfg.buf+'분)</div>'
      +'<div class="goc-big">'+leave+'</div>'
      +'<div class="goc-sub">'+cfg.label+' · '+((cfg.mode==='car')?('운전 '+cfg.ride+'분 + 주차·도보 '+cfg.walk+'분'):('도보 '+cfg.walk+'분 + 이동 '+cfg.ride+'분'))
      +(exUse?' · 비 와서 도보 +'+exUse+'분 반영':'')+'</div></div>'
      +wakeAlarmCardHTML(leave)
      +'<div class="goc-row">'
      +'<div><span>출근</span><b class="go-time">'+hhmm(stt2||'--:--')+(night2?'<small>야간</small>':'')+'</b>'+(night2&&stt2?'<small style="display:block;color:var(--ink-3);margin-top:2px">기상 '+wakeBeforeTxt(stt2)+'</small>':'')+'</div>'
      +'<div><span>퇴근</span><b>'+(c2?c2.end:'--:--')+(night2?'<small>익일</small>':'')+'</b><small style="display:block;color:var(--ink-3)">'+(ri2?ri2.ready+'부터 '+((cfg.mode==='car')?'출발':'탑승')+' ('+ri2.basis+')':'')+'</small></div>'
      +'<div><span>집 도착</span><b>'+(home2||'--:--')+(night2?'<small>익일</small>':'')+'</b></div>'
      +'</div>'
      +(stt2?('<div class="goc-steps"><div class="gt">여유 두고 나가는 시간</div>'
        +[['바쁨',0],['보통',cfg.buf],['여유',cfg.buf+pref().extra]].map(([nm,b])=>{
            const lv=addMin(stt2,-(cfg.walk+exUse+cfg.ride+b));
            return '<div class="goc-step'+(nm==='보통'?' rec':'')+'"><span class="rq">'+nm+' · 여유 '+b+'분'+(nm==='보통'?' · 추천':'')+'</span><b>'+lv+'</b></div>';
          }).join('')+'</div>'):'')
      +foldSec('오늘 근무',todayWorkHTML(dt,e),true,statusColor(e.t))
    +foldSec('알람과 이번 주',alarmBtnHTML()+weekSummaryHTML()+monthSummaryHTML()+swapFinderHTML()+mateDirHTML(dt,e),false)
    +foldSec('날씨',umbrellaHTML(dt)+wxPlaceHTML(dt),true)+liveCountHTML(dt,leave,'집에서 나갈 시각까지')+wxCardLine(dt,leave)+routeTableBtn(dt,e)+'</div>';
  }
  const sub=subwayRows(num,dt)||[];
  const c=commuteRows(num,dt);
  if(!sub.length&&!c)return '';
  let rec=sub.find(o=>o.buf>=30)||sub[sub.length-1]||null;
  const stt=ST[String(num)]||'';
  const night=(e.t==='night');
  const dk=dayKindFor(dt);

  let h='<div class="gocard k-'+e.t+'">'
    +'<div class="goc-h"><b>🏠 집에서 나가는 시간</b>'
    +'<span style="display:flex;gap:6px;align-items:center;margin-left:auto"><span class="goc-t">'+String(num).padStart(2,'0')+'DIA · '+dk+'</span><button type="button" class="btn" style="width:auto;padding:4px 10px;font-size:12px" onclick="goCommuteSet()">⚙ 설정</button></span></div>';
  if(rec){
    h+='<div class="goc-main"><div class="goc-lbl">집에서 나가면 돼요 (여유 '+rec.buf+'분)</div>'
      +'<div class="goc-big">'+hhmmOf(rec.bujeon)+'</div>'
      +'<div class="goc-sub">'+stnLabel('gwangan')+' · '+stnLabel('hopo')+' 방면 '+rec.bujeon+' 출발 → '+rec.board+' → '+rec.gwangan+' 도착'
      +(ex?' · 비 와서 도보 +'+ex+'분 반영':'')+'</div></div>'
      +wakeAlarmCardHTML(hhmmOf(rec.bujeon));
  }
  const ri1=(c&&c.end)?commuteReadyInfo(dt,e,c.end):null;
  h+='<div class="goc-row">'
    +'<div><span>출근</span><b class="go-time">'+hhmm(stt||'--:--')+(night?'<small>야간</small>':'')+'</b>'+(night&&stt?'<small style="display:block;color:var(--ink-3);margin-top:2px">기상 '+wakeBeforeTxt(stt)+'</small>':'')+'</div>'
    +'<div><span>퇴근</span><b>'+(c?c.end:'--:--')+(night?'<small>익일</small>':'')+'</b><small style="display:block;color:var(--ink-3)">'+(ri1?ri1.ready+'부터 탑승 ('+ri1.basis+')':'')+'</small></div>'
    +'<div><span>집 도착</span><b>'+(ri1?commuteHomeTime(cfg,ri1.ready):'--:--')+(night?'<small>익일</small>':'')+'</b></div>'
    +'</div>';
  if(sub.length){
    h+='<div class="goc-steps"><div class="gt">여유 두고 나가는 시간</div>'
      +sub.map(o=>{
          const isRec=(rec&&o===rec);
          return '<div class="goc-step'+(isRec?' rec':'')+'">'
            +'<span class="rq">여유 '+o.buf+'분'+(isRec?' · 추천':'')+'</span>'
            +'<b>'+hhmmOf(o.bujeon)+'</b></div>';
        }).join('')
      +'</div>';
  }
  h+=foldSec('오늘 근무',todayWorkHTML(dt,e),true,statusColor(e.t))
    +foldSec('알람과 이번 주',alarmBtnHTML()+weekSummaryHTML()+monthSummaryHTML()+swapFinderHTML()+mateDirHTML(dt,e),false)
    +foldSec('날씨',umbrellaHTML(dt)+wxPlaceHTML(dt),true)+liveCountHTML(dt,rec?hhmmOf(rec.bujeon):'','집에서 나갈 시각까지')+wxCardLine(dt,rec?hhmmOf(rec.bujeon):stt)+routeTableBtn(dt,e)+'</div>';
  return h;
}


/* 261217-110: PLACE_CFG.mealTimes 키는 내부 키(gwangan/hopo)인데 화면 표시명이 들어올 때가 있다 */
function mealStnKey(s){
  if(s==='gwangan'||s==='hopo')return s;
  if(s===stnLabel('hopo')||s==='호포')return 'hopo';
  if(s===stnLabel('gwangan')||s==='광안')return 'gwangan';
  return 'gwangan';
}
/* ── 261217-110: 홈 '오늘 한눈에' 요약용 계산 — 기존 카드와 같은 함수를 그대로 쓴다 ── */
function sumLeaveInfo(dt){
  const e=entry(dt);
  if(e.t!=='day'&&e.t!=='night')return null;
  const num=e.n; const stt=ST[String(num)]||'';
  if(!num||!stt)return null;
  const ex=(typeof wxExtraWalk==='function')?wxExtraWalk(dt):0;
  const walk=(typeof WALK_MIN==='function'?WALK_MIN():15)+ex;
  const addMin=(t,n)=>{const [h,m]=String(t).split(':').map(Number);const d=new Date(2000,0,1,h,m+n);
    return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');};
  const hhmmOf=bujeon=>{const [bh,bm]=String(bujeon).split(':').map(Number);
    const d=new Date(2000,0,1,bh,bm-walk);
    return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');};
  const cfg=commuteCfg();
  const custom=!(cfg.from===PLACE_CFG.defFrom&&S.office!=='hopo'&&!cfg.rideManual);
  if(custom){
    const exUse=(cfg.mode==='car')?0:ex;
    const total=cfg.walk+exUse+cfg.ride+cfg.buf;
    return {leave:addMin(stt,-total),buf:cfg.buf};
  }
  const sub=subwayRows(num,dt)||[];
  if(sub.length){
    const rec=sub.find(o=>o.buf>=30)||sub[sub.length-1];
    return {leave:hhmmOf(rec.bujeon),buf:rec.buf};
  }
  const exUse=(cfg.mode==='car')?0:ex;
  return {leave:addMin(stt,-(cfg.walk+exUse+cfg.ride+cfg.buf)),buf:cfg.buf};
}
/* 첫 식사 가능 시간: mealChanceHTML 과 같은 창·식사시간 계산 */
function sumFirstMeal(dt){
  const e=entry(dt);
  const legs=diaLegsNorm(dt,e); if(!legs)return null;
  const groups=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const [bsh,bsm]=(ST[String(num)]||'00:00').split(':').map(Number);
  const base=bsh*60+bsm;
  const wins=[{fromOff:0,toOff:groups[0][0].off,stn:diaIsGyodae(groups[0][0].from)?groups[0][0].from:(officeLabel(S.office))}];
  for(let i=0;i<groups.length-1;i++){
    const last=groups[i][groups[i].length-1];
    wins.push({fromOff:last.off+(last.end-last.start+1440)%1440,toOff:groups[i+1][0].off,stn:diaWaitPlace(last.to,groups[i+1][0].from)});
  }
  const lastG=groups[groups.length-1],lastL=lastG[lastG.length-1];
  const lastEnd=lastL.off+(lastL.end-lastL.start+1440)%1440;
  const dtm=(typeof diaTimes==='function')?diaTimes(e):null;
  if(dtm&&dtm.e){
    const p=String(dtm.e).split(':').map(Number);
    let endOff=p[0]*60+p[1]-base;if(endOff<lastEnd)endOff+=1440;
    wins.push({fromOff:lastEnd,toOff:endOff,stn:diaIsGyodae(lastL.to)?lastL.to:(officeLabel(S.office))});
  }
  let best=null;
  wins.forEach(w=>{
    const gap=w.toOff-w.fromOff;
    if(gap<pref().meal||gap>=240)return;
    const absStart=base+w.fromOff,absEnd=base+w.toOff;
    ((PLACE_CFG.mealTimes||{})[mealStnKey(w.stn)]||[]).forEach(([name,ms,me])=>{
      [0,1440,2880].forEach(shift=>{
        const overlap=Math.min(absEnd,me+shift)-Math.max(absStart,ms+shift);
        if(overlap>=pref().meal){
          const s0=Math.max(absStart,ms+shift);
          if(!best||s0<best.startMin)best={startMin:s0,stn:w.stn,name:name};
        }
      });
    });
  });
  if(!best)return null;
  const r=((Math.round(best.startMin)%1440)+1440)%1440;
  return {time:String(Math.floor(r/60)).padStart(2,'0')+':'+String(r%60).padStart(2,'0'),stn:best.stn,name:best.name};
}
/* 교대역: 다이아 마지막 하차역이 광안·호포면 그 역, 아니면 근무지 사업소 */
function sumHandoverStn(dt){
  const e=entry(dt);
  const legs=diaLegsNorm(dt,e);
  if(legs&&legs.length){
    const last=legs[legs.length-1];
    if(diaIsGyodae(last.to))return diaStnName(last.to);
  }
  return officeLabel(S.office);
}

/* 다음 근무 한 줄: 상단 히어로 카드와 같은 값으로 연계 */
function nextWorkTxt(dt){
  for(let i=1;i<=10;i++){
    const nd=addD(dt,i),ne=entry(nd),nt=diaTimes(ne);
    if(ne.t==='off'||ne.t==='d2')continue;
    return '다음 근무는 '+(i===1?'내일':i+'일 뒤 ')+(nd.getMonth()+1)+'/'+nd.getDate()+'('+WD[nd.getDay()]+') <b>'
      +heroBig(ne)+' '+heroLabel(ne,nd)+'</b>'+(nt&&nt.s?' · 출근 <b class="go-time">'+hhmm2(nt.s)+'</b>':'');
  }
  return '';
}
function commuteDoneHTML(dt,ready){
  return '<div style="margin:10px 14px 0;font-size:14px;line-height:1.8">'
    +'<b>수고하셨어요</b>'
    +(ready?'<br><span style="color:var(--ink-3);font-size:12.5px">'+((commuteCfg().mode==='car')?('퇴근 출발은 '+ready+'부터 할 수 있어요'):('퇴근 열차는 '+ready+'부터 탈 수 있어요'))+'</span>':'')
    +(nextWorkTxt(dt)?'<br>'+nextWorkTxt(dt):'')
    +'</div>';
}
function commuteCardHTML(dt){
  const e=entry(dt);
  let num=null,kind=e.t;
  if(e.t==='day'||e.t==='night')num=e.n;
  else if(e.t==='rest'&&e.prevNight){num=e.prevNight;kind='rest';}
  if(num==null)return '';
  const c=commuteRows(num,dt);
  if(!c||!c.end)return '';
  const cfg=commuteCfg();
  const ri=commuteReadyInfo(dt,e,c.end);
  const ready=ri.ready;
  const legs=routeLegsAt(cfg,ready,true);
  const over=(e.t==='night'||kind==='rest');
  let h='<div class="cmc" style="margin-top:14px">'
    +'<div class="cmc-h"><b>'+((cfg.mode==='car')?'🚗 퇴근 · 자차':'🚇 퇴근 · 막차')+'</b>'+(cfg.mode==='car'?'':routeDirBadge(legs))+'<span class="cmc-t">'+String(num).padStart(2,'0')+'DIA · '+c.dk+'</span><button type="button" class="btn" style="width:auto;padding:4px 10px;font-size:12px;margin-left:auto" onclick="goCommuteSet()">⚙ 설정</button></div>'
    +'<div class="cmc-b"><ul>';
  h+='<li>퇴근 <b>'+c.end+'</b>'+(over?' <span style="color:#8a6a30">(익일)</span>':'')+'</li>';
  if(legs)h+='<li>'+stnHL(legs.text,cfg)+'</li>';
  h+='<li>'+((cfg.mode==='car')?'실제로 출발할 수 있는 시각 약':'실제로 열차를 탈 수 있는 시각 약')+' <b>'+ready+'</b>부터 ('+ri.basis+')</li>';
  h+='<li>집 도착 약 <b>'+commuteHomeTime(cfg,ready)+'</b> ('+((cfg.mode==='car')?(cfg.to+' → 집 자차 운전 '+cfg.ride+'분 · 주차·도보 '+cfg.walk+'분'):(stnHL(cfg.to+'역 → '+cfg.from+'역',cfg)+' · 도보 '+cfg.walk+'분'))+')</li>';
  h+='</ul>';
  const r=c.row;
  const firstLeg=(legs&&legs.route&&legs.route.legs.length)?legs.route.legs[0]:null;
  const lastApplies=!!(r&&r.last&&firstLeg&&firstLeg.from==='광안'
    &&legs.route.legs.some(l=>l.from==='서면'||l.to==='서면'));
  if(lastApplies){
    const lastLabel=firstLeg.from+'→'+firstLeg.to+' 막차';
    if(r.last_ok===false){
      h+='<div class="cmc-s" style="color:#c94a3d">'+lastLabel+'(<b>'+r.last+'</b>)를 놓쳐요. 택시나 다른 방법을 보세요.</div>';
    }else{
      h+='<div class="cmc-s">'+lastLabel+' <b>'+r.last+'</b> · 이 시간표로 타면 돼요</div>';
    }
  }else if(cfg.mode!=='car'&&r&&r.last){
    h+='<div class="cmc-s">설정 경로('+stnHL(cfg.to+'역 → '+cfg.from+'역',cfg)+') 막차 자료가 없어요. 막차 시각은 따로 확인해 주세요.</div>';
  }
  h+='</div></div>';
  return h;
}

/* @@SH-SLICE-END@@ */
