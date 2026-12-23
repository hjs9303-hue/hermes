/* --- 원문 3234-3390행: 날씨(Open-Meteo)·출근 조정·월간 리포트 --- */
/* ── kr2: 날씨 (Open-Meteo, 부산 부전역) ── */
const WX_KEY='kr2wx.v1';
/* 261217-108: 좌표는 PLACE_CFG.wxLat/wxLon (설정에서 바꿀 수 있음) */
let WXDATA=null;
function _wxNum(x){/* 261221-S1169A: 빈값·불리언·배열은 0으로 보지 않는다 */const n=(typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(x.trim())?Number(x.trim()):NaN);return Number.isFinite(n)?n:null;}
function wxOn(){try{const v=localStorage.getItem('kr2wxOn');return (typeof v!=='string'||v.trim()!=='0')}catch(e){return true}} /* 261221-S1152A 날씨 켜짐값 공백도 꺼짐으로, 시간표 무변경 */
function setWxOn(v){try{localStorage.setItem('kr2wxOn',v?'1':'0')}catch(e){}}
function wxCached(){
  try{const o=JSON.parse(localStorage.getItem(WX_KEY)||'null');
    /* 261220-1478: hourly 모양이 깨진 캐시는 쓰지 않는다 */
    if(o&&o.hourly&&typeof o.hourly==='object'&&!Array.isArray(o.hourly)&&Array.isArray(o.hourly.time))return o;}catch(e){}
  return null;
}
async function wxFetch(){
  /* 261220-HQ662: 저장된 날씨를 먼저 보여주고, 오래됐으면 뒤에서 갱신한다 */
  const c=wxCached();
  if(c){WXDATA=c;wxRender();try{renderHero();}catch(e){}
    /* 261220-1478: 미래 저장시각은 신선한 것으로 보지 않아 영원히 안 바뀌는 일을 막는다 */
    const _age=(typeof c.at==='number'&&isFinite(c.at))?Date.now()-c.at:-1;
    if(_age>=0&&_age<30*60*1000)return;}
  try{
    const _pc=(typeof PLACE_CFG!=='undefined'&&PLACE_CFG&&typeof PLACE_CFG==='object')?PLACE_CFG:{};
    /* 261220-S2023C: 좌표·확률·온도는 상식 범위일 때만 쓴다 */
    const _lat=_wxNum(_pc.wxLat),_lon=_wxNum(_pc.wxLon);
    if(_lat===null||_lon===null||Math.abs(_lat)>90||Math.abs(_lon)>180)throw new Error('wx cfg');
    const u='https://api.open-meteo.com/v1/forecast?latitude='+_lat+'&longitude='+_lon
      +'&hourly=precipitation,precipitation_probability,temperature_2m,weather_code'
      +'&timezone=Asia%2FSeoul&forecast_days=2';
    const r=await fetch(u,{cache:'no-store'});
    const j=await r.json();
    if(!j||!j.hourly||!j.hourly.time)throw new Error('wx invalid');
    WXDATA={at:Date.now(),hourly:j.hourly};
    try{localStorage.setItem(WX_KEY,JSON.stringify(WXDATA))}catch(e){}
  }catch(e){if(!c)WXDATA=null;}
  wxRender();
  try{renderHero();}catch(e){}
}
function wxAt(dt){
  if(!dt||typeof dt.getFullYear!=='function'||isNaN(dt.getTime()))return null;
  if(!WXDATA||!WXDATA.hourly||typeof WXDATA.hourly!=='object')return null;
  const h=WXDATA.hourly;
  const pad=n=>String(n).padStart(2,'0');
  const k=dt.getFullYear()+'-'+pad(dt.getMonth()+1)+'-'+pad(dt.getDate())+'T'+pad(dt.getHours())+':00';
  let i=Array.isArray(h.time)?h.time.indexOf(k):-1;
  if(i<0)return null;
  const _num=(arr)=>Array.isArray(arr)?_wxNum(arr[i]):null;
  const _rng=(v,lo,hi)=>v===null?null:Math.max(lo,Math.min(hi,v));
  const _temp=_num(h.temperature_2m);
  return {
    precip:_rng(_num(h.precipitation),0,500)||0,
    prob:Math.round(_rng(_num(h.precipitation_probability),0,100)||0),
    temp:(_temp!==null&&_temp>=-50&&_temp<=60)?_temp:null,
    code:Math.floor(_rng(_num(h.weather_code),0,99)||0)
  };
}
function wxIcon(code,precip,prob){
  /* 261221-S0007C: 눈 소나기 코드 85·86도 눈으로 본다 */
  if((code>=71&&code<=77)||code===85||code===86)return '❄️';
  if(code>=95)return '⛈️';
  if(code>=51&&code<=67)return '🌧️';
  if(code>=80&&code<=82)return '🌦️';
  if(precip>0||prob>=60)return '🌂';
  if(code>=1&&code<=3)return '⛅';
  return '☀️';
}
/* 비·눈이면 도보 여유를 늘린다 */
function wxExtraWalk(dt){
  if(!wxOn())return 0;
  const w=wxAt(dt); if(!w)return 0;
  const snow=((w.code>=71&&w.code<=77)||w.code===85||w.code===86); /* 261221-S0007C */
  if(snow)return 10;
  if(w.precip>=3)return 10;
  if(w.precip>0||w.prob>=60)return 5;
  return 0;
}
function wxRender(){
  const box=document.getElementById('wxNow');if(!box)return;
  const seg=document.getElementById('wxSeg');
  if(seg)seg.querySelectorAll('button').forEach(b=>b.classList.toggle('on',(b.dataset.wx==='1')===wxOn()));
  if(!wxOn()){
    box.className='wxbar';
    box.innerHTML='<span class="wxi">😴</span><span>날씨 반영을 꺼 두었어요. 출발 시각은 맑은 날 기준이에요.</span>';
    return;
  }
  if(!WXDATA||!WXDATA.hourly){
    box.className='wxbar';
    box.innerHTML='<span class="wxi">⚠️</span><span>날씨를 못 받았어요. 출발 시각은 맑은 날 기준으로 계산했어요.</span>';
    return;
  }
  const now=new Date();
  const w=wxAt(now);
  if(!w){box.className='wxbar';box.innerHTML='<span class="wxi">⚠️</span><span>지금 날씨 자료가 없어요.</span>';return;}
  const ic=wxIcon(w.code,w.precip,w.prob);
  const rain=(w.precip>0||w.prob>=60);
  box.className='wxbar'+(rain?' warn':'');
  let t='<span class="wxi">'+ic+'</span><span>';
  t+='지금 <b>'+(w.temp!=null?Math.round(w.temp)+'°':'—')+'</b>';
  if(rain){
    const ex=wxExtraWalk(now);
    t+=' · 비 올 확률 <b>'+w.prob+'%</b> · 도보 <b>+'+(15+ex)+'분</b>으로 늘려 출발을 <b>'+ex+'분</b> 앞당겨요';
  }else{
    t+=' · 비 소식 없어요. 평소대로 출발하세요';
  }
  t+='</span>';
  box.innerHTML=t;
}

/* ── kr2: 월간 리포트 ── */
function renderReport(){
  const box=document.getElementById('rpGrid');if(!box)return;
  const _now=new Date();
  /* 261221-1612B: 빈문자·참값·배열은 0년·1월로 보지 않고 올해·이번 달로 집계 */
  const _y=_wxNum(stY),_m=_wxNum(stM);
  const y=_y!==null?Math.floor(_y):_now.getFullYear();
  const m=_m!==null?Math.max(0,Math.min(11,Math.floor(_m))):_now.getMonth();
  const first=(stMode==='year')?new Date(y,0,1):new Date(y,m,1);
  const last=(stMode==='year')?new Date(y,11,31):new Date(y,m+1,0);
  let work=0,night=0,day=0,holWk=0;
  let nightRun=0,nightRunMax=0;
  let workRun=0,workRunMax=0;
  let hours=0;
  const nightDates=[];
  for(let d=new Date(first);d<=last;d=addD(d,1)){
    const _er=(typeof entry==='function')?entry(d):null;
    const e=(_er&&typeof _er==='object')?_er:{};
    const dow=d.getDay();
    const isWk=(dow===0||dow===6||isHol(key(d)));
    if(e.t==='day'||e.t==='night'){
      work++;
      if(e.t==='night'){night++;nightRun++;if(nightRun>nightRunMax)nightRunMax=nightRun;
        nightDates.push(key(d));}
      else{day++;nightRun=0;}
      if(isWk)holWk++;
      workRun++; if(workRun>workRunMax)workRunMax=workRun;
      const t=(typeof diaTimes==='function')?diaTimes(e):null;
      const _hm=v=>{const mm=/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(typeof v==='string'?v:'');if(!mm)return null;const h=Number(mm[1]),mi=Number(mm[2]);return (h>=0&&h<=29&&mi>=0&&mi<=59)?h*60+mi:null;};
      /* 261222-SHIFT-STAT1: 근무시간은 출근~퇴근 간격이 아니라 다이아 근무시간(d) 합이다(수당 계산과 같은 기준) */
      const _d=t&&typeof t==='object'?_hm(t.d):null;
      if(_d!==null&&isFinite(_d))hours+=_d;
    }else if(e.t==='rest'){
      /* 비번은 전날 야간을 잇는 근무라 연속 근무가 끊기지 않는다 */
      workRun++; if(workRun>workRunMax)workRunMax=workRun;
    }else{
      nightRun=0;
      workRun=0;
    }
  }
  const hh=Math.floor(hours/60), mm=hours%60;
  const perWork=work?Math.round(hours/work/60*10)/10:0;
  let h='';
  h+='<div class="rc"><div class="rv">'+work+'일</div><div class="rl">총 근무일</div>'
    +'<div class="rsub">주간 '+day+' · 야간 '+night+'</div></div>';
  h+='<div class="rc"><div class="rv">'+hh+'시간 '+(mm?mm+'분':'')+'</div><div class="rl">총 근무시간</div>'
    +'<div class="rsub">한 근무 평균 '+perWork+'시간</div></div>';
  h+='<div class="rc"><div class="rv">'+nightRunMax+'일</div><div class="rl">야간 최장 연속</div>'
    +'<div class="rsub">'+(nightRunMax>=3?'수면 부채가 쌓이기 쉬운 구간이에요':'무리 없는 편이에요')+'</div></div>';
  h+='<div class="rc"><div class="rv">'+workRunMax+'일</div><div class="rl">최장 연속 근무</div>'
    +'<div class="rsub">휴무 없이 이어진 날</div></div>';
  h+='<div class="rc wide"><div class="rv">'+holWk+'일</div><div class="rl">주말·공휴일 근무</div>'
    +'<div class="rsub">'+(nightDates.length?('야간 근무일: '+nightDates.slice(-4).map(k=>k.slice(5)).join(', ')):'야간 근무 없음')+'</div></div>';
  box.innerHTML=h;
  const note=document.getElementById('rpNote');
  if(note)note.textContent=(stMode==='year'?y+'년':'%d년 %d월'.replace('%d',y).replace('%d',m+1))+' 기준 · 실제 지급·수당과는 달라요.';
}

/* ── kr2: 오늘 출근 카드에 날씨 줄 ── */
function wxLineHTML(dt){
  if(!wxOn())return '';
  const w=wxAt(dt); if(!w)return '';
  const ex=wxExtraWalk(dt);
  const rain=(w.precip>0||w.prob>=60);
  if(!rain)return '';
  return '<div class="wxbar warn" style="margin-top:10px"><span class="wxi">'+wxIcon(w.code,w.precip,w.prob)+'</span>'
    +'<span>그 시각 비 올 확률 <b>'+w.prob+'%</b> · 도보를 <b>'+ex+'분</b> 늘려 집에서 <b>'+ex+'분</b> 일찍 나가세요</span></div>';
}


/* @@SH-SLICE-END@@ */