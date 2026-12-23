/* --- 원문 1339-1833행: 퇴근·막차·경로 --- */
/* ── kr2: 퇴근·막차 ── */
/* 261220-1912C: 설정 칸이 없거나 저장값 모양이 깨져도 죽지 않게 */
function _cmObj(x){return (x&&typeof x==='object'&&!Array.isArray(x))?x:null;}
function _cmArr(x){return Array.isArray(x)?x:[];}
function _cmNum(v,d){/* 261221-S1171A: 빈값·참값·배열·16진수 문자열은 분으로 보지 않는다 */const n=(typeof v==='number')?v:(typeof v==='string'&&/^(?:\d+\.?\d*|\.\d+)$/.test(v.trim())?Number(v.trim()):NaN);return isFinite(n)&&n>=0?n:d;}
function _cmSet(id,v){const el=document.getElementById(id);if(el)el.value=v;}
function _cmVal(id){const el=document.getElementById(id);return el?el.value:'';}
function commuteRows(num,dt){
  if(!_cmObj(typeof COMMUTE!=='undefined'?COMMUTE:null)||!_cmObj(COMMUTE.by_shift))return null;
  const e=_cmObj(COMMUTE.by_shift[String(num)]);
  if(!e)return null;
  const dk=dayKindFor(dt||new Date());
  return {end:e.end, row:(_cmObj(e.days)&&e.days[dk])||null, dk:dk};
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
function _cfgMin(v,d){const n=(typeof v==='number')?v:(typeof v==='string'&&/^(?:\d+\.?\d*|\.\d+)$/.test(v.trim())?Number(v.trim()):NaN);return isFinite(n)&&n>=0?n:d;}
function transferMin(){return _cfgMin(_cmObj(typeof PLACE_CFG!=='undefined'?PLACE_CFG:null)?PLACE_CFG.transferMin:null,5);}
function endEarlyMin(){return _cfgMin(_cmObj(typeof PLACE_CFG!=='undefined'?PLACE_CFG:null)?PLACE_CFG.endEarlyMin:null,15);}
function mealGapShort(){return _cfgMin(_cmObj(typeof PLACE_CFG!=='undefined'?PLACE_CFG:null)?PLACE_CFG.mealGapShort:null,45);}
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
  const c=_cmObj(typeof S!=='undefined'&&S?S.commute:null)||{};
  const from=(typeof c.from==='string'&&c.from)?c.from:((_cmObj(typeof PLACE_CFG!=='undefined'?PLACE_CFG:null)&&PLACE_CFG.defFrom)||'부전'),toKey=((typeof S!=='undefined'&&S&&typeof S.office==='string'&&S.office.trim().toLowerCase()==='hopo')?'hopo':'gwangan') /* 261221-S1149A 사업소값 공백·대문자도 호포로, 시간표 무변경 */,to=stnLabel(toKey);
  const mode=(typeof c.mode==='string'&&c.mode.trim().toLowerCase()==='car')?'car':'subway'; /* 261221-0643A 방식값 공백·대문자도 자차로, 시간표 무변경 */
  const carGwangan=_cmNum(c.carGwangan,35);
  const carHopo=_cmNum(c.carHopo,50);
  const carPark=_cmNum(c.carPark,10);
  const buf=_cmNum(c.buf,10);
  if(mode==='car'){
    const drive=(toKey==='hopo')?carHopo:carGwangan;
    return {mode:mode,from:from,to:to,route:null,ride:drive,
      label:'집 → '+to+' 자차 '+drive+'분',
      walk:carPark,buf:buf,rideManual:false,
      carGwangan:carGwangan,carHopo:carHopo,carPark:carPark};
  }
  const route=metroRoute(from,to);
  const _rideN=_cmNum(c.ride,null); const ride=(_rideN!==null)?_rideN:(route?route.mins:30);
  return {mode:mode,from:from,to:to,route:route,ride:ride,
    label:route?route.label:(from+'역 → '+to+'역'),
    walk:_cmNum(c.walk,15),buf:buf,
    rideManual:(_rideN!==null),
    carGwangan:carGwangan,carHopo:carHopo,carPark:carPark};
}
/* 261222 muse4: subwayRows 시간표는 부전→서면→광안 전용. 출발역(defFrom 등)이 바뀌면 metroRoute 경로로 계산해야 환승역·도착역이 연동된다 */
function commuteTimetableOK(cfg){return !!cfg&&cfg.mode!=='car'&&cfg.from===((typeof PLACE_DEFAULTS!=='undefined'&&PLACE_DEFAULTS.defFrom)||'부전')&&(typeof S==='undefined'||typeof S.office!=='string'||S.office.trim().toLowerCase()!=='hopo')&&!cfg.rideManual;}
function renderCommuteSet(){
  const from=document.getElementById('commuteFrom'); if(!from)return;
  const to=document.getElementById('commuteTo');
  if(!(from.options&&from.options.length)){
    from.innerHTML=metroStations().map(st=>'<option value="'+st+'">'+st+'역</option>').join('');
    if(to)to.innerHTML=['gwangan','hopo'].map(k=>'<option value="'+stnLabel(k)+'">'+stnLabel(k)+'역</option>').join('');
  }
  const c=commuteCfg();
  from.value=c.from; if(to)to.value=c.to;
  _cmSet('commuteWalk',c.walk);
  _cmSet('commuteRide',c.rideManual?c.ride:'');
  _cmSet('commuteBuf',c.buf);
  _cmSet('carGwangan',c.carGwangan);
  _cmSet('carHopo',c.carHopo);
  _cmSet('carPark',c.carPark);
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
    const r=metroRoute(from.value,to?to.value:commuteCfg().to);
    const note=document.getElementById('commuteRouteNote');
    if(note)note.innerHTML=r?('계산된 경로: <b>'+r.label+'</b> · 이동 약 <b>'+r.mins+'분</b>'):'경로를 찾지 못했어요. 역을 다시 골라 주세요.';
  };
  from.onchange=preview; if(to)to.onchange=preview;
  const collect=mode=>{
    const rideRaw=_cmVal('commuteRide');
    const prev=_cmObj(S.commute)||{};
    return {mode:mode||prev.mode||'subway',from:from.value,to:to?to.value:commuteCfg().to,
      walk:_cmNum(_cmVal('commuteWalk'),0), /* 261221-1847B 출퇴근 설정 입력 지수·16진 표기가 엉뚱한 분으로 저장 방지 */
      ride:_cmNum(rideRaw,null),
      buf:_cmNum(_cmVal('commuteBuf'),0),
      carGwangan:_cmNum(_cmVal('carGwangan'),0),
      carHopo:_cmNum(_cmVal('carHopo'),0),
      carPark:_cmNum(_cmVal('carPark'),0)};
  };
  const seg=document.getElementById('commuteModeSeg');
  if(seg)seg.querySelectorAll('button').forEach(b=>{
    b.onclick=()=>{
      if(b.dataset.cm!=='subway'&&b.dataset.cm!=='car')return; /* 261221-2035B 지하철·자차 아니면 깨진 방식 저장 방지 */ S.commute=collect(b.dataset.cm);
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
  const _tm=/^(\d{1,2}):([0-5]\d)$/.exec(typeof endHHMM==='string'?endHHMM.trim():''); /* 261221-1951C 퇴근·환승 시각 깨진 표기면 엉뚱한 시각 방지 */
  if(!_tm||Number(_tm[1])>29)return '';
  const h=Number(_tm[1]),m=Number(_tm[2]);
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
  const _tm=/^(\d{1,2}):([0-5]\d)$/.exec(typeof t==='string'?t.trim():'');
  if(!_tm||Number(_tm[1])>29||typeof n!=='number'||!isFinite(n))return '';
  const h=Number(_tm[1]),m=Number(_tm[2]);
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
  const legs=_cmArr(_cmObj(legsObj)&&_cmObj(legsObj.route)?legsObj.route.legs:null).filter(l=>_cmObj(l));
  if(!legs.length)return '';
  const dirs=legs.map(l=>metroLegDir(l)).filter(Boolean);
  const l2=legs.find(l=>l.line==='2호선');
  const main=l2?metroLegDir(l2):(dirs[0]||'');
  if(!main)return '';
  const col=main.indexOf('장산')>=0?'#2f6f4f':(main.indexOf('서면')>=0?'#c96442':'#7a4a9e');
  return '<span class="rdir-badge" style="display:inline-block;padding:1px 7px;border-radius:8px;background:'+col+';color:#fff;font-size:11px;font-weight:700;margin-left:6px;vertical-align:middle">'+main+'</span>';
}

/* 바쁨·보통·여유 시각표: 경로 구간별 시각·방면까지 계산 */
function routeLegsAt(cfg,startHHMM,reverse){
  cfg=_cmObj(cfg)||commuteCfg();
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
  cfg=_cmObj(cfg)||commuteCfg();
  const legs=routeLegsAt(cfg,ready,true);
  return legs?addMinHHMM(legs.arrive,_cmNum(cfg.walk,15)):addMinHHMM(ready,_cmNum(cfg.ride,30)+_cmNum(cfg.walk,15));
}
/* 261216-256: 설정한 역(집 근처·근무지) 강조, 중간 환승역은 보통 */
function stnHL(text,cfg){
  if(!text)return text;
  cfg=_cmObj(cfg)||{};
  const names=[...new Set([cfg.from,cfg.to].filter(x=>typeof x==='string'&&x))];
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
/* 261221-S1167A: 빈값·깨진 시각은 자정으로 보지 않는다 */
function cbMin(t){const m=/^\s*(\d{1,2}):(\d{2})(?::\d{2})?\s*$/.exec(String(t==null?'':t));if(!m)return NaN;const h=Number(m[1]),mi=Number(m[2]);return (h<=29&&mi<=59)?h*60+mi:NaN;}
function cbHm(m){const raw=(typeof m==='number')?m:(typeof m==='string'&&/^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(m.trim())?Number(m.trim()):NaN);if(!isFinite(raw))return '--:--';m=((Math.round(raw)%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');}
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
  if(!_cmObj(d)||!_cmArr(d.segs).length)return;
  const segs=_cmArr(d.segs).filter(g=>_cmObj(g)&&isFinite(Number(g.s))&&isFinite(Number(g.e)));
  if(!segs.length||!isFinite(Number(d.dep))||!isFinite(Number(d.arr)))return;
  const dep=Number(d.dep),arr=Number(d.arr),total=Math.max(1,arr-dep);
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
  const num=(_cmObj(e)&&(e.t==='day'||e.t==='night'))?e.n:(_cmObj(e)?e.prevNight:null);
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
/* @@SH-SLICE-END@@ */
