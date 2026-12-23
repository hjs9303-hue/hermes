/* ══════ kr2: 실무 도구 ══════ */
/* 261220-S2034D: 다이아 번호는 정상 정수만, 이름은 글자일 때만 그린다 */
function _wtStr(x){return typeof x==='string'&&x?x:'';}

/* S 다음 날이 야간인 비율 — 내 패턴 120일을 센다 */
function ssNightProb(){
  const box=document.getElementById('ssProb');
  if(!box)return;
  const t=new Date();t.setHours(0,0,0,0);
  let sCnt=0, nightAfter=0, dayAfter=0, chain=0;
  const samples=[];
  for(let i=0;i<730;i++){
    const d=addD(t,i);
    const e=entry(d);
    if(e.t!=='standby')continue;
    /* 261221-S0006D: 연속 대기는 하나의 묶음으로 한 번만 센다(주석과 계산 일치) */
    if(entry(addD(d,-1)).t==='standby')continue;
    sCnt++;
    // 연속 S(SS) 도 하나의 대기 묶음으로 센다
    if(entry(addD(d,1)).t==='standby')chain++;
    // S 묶음이 끝난 다음 날 근무가 야간인가
    let j=1, nx=entry(addD(d,1));
    while(nx.t==='standby'&&j<10){j++;nx=entry(addD(d,j));}
    if(nx.t==='night'){nightAfter++;if(samples.length<3)samples.push(key(d));}
    else if(nx.t==='day')dayAfter++;
  }
  if(!sCnt){box.innerHTML='<div class="hint">앞으로 2년 안에 S 근무가 없어요.</div>';return;}
  const pct=Math.round(nightAfter/sCnt*100);
  box.innerHTML='<div class="bigres"><b>'+pct+'%</b>'
    +'<div class="bs">앞으로 2년 중 <b>S 근무 '+sCnt+'회</b>'
    +(chain?' (연속 S '+chain+'회 포함)':'')
    +' · 그 뒤에 야간이 온 경우 <b>'+nightAfter+'회</b>'
    +(dayAfter?' · 주간 '+dayAfter+'회':'')+'<br>'
    +(samples.length?'해당: '+samples.map(x=>x.replace(/-/g,'. ')).join(', ')+'<br>':'')
    +'S 뒤에 야간이 오면 운용이 이틀 전 주1에 배정하므로, 그 S에 휴가를 내려면 <b>주간·주간 2일</b>이 들어요.</div></div>';
}

/* 광안대기: 광안에서 사업 종료하고 다음 사업까지 광안에 있는 다이아 */
function eduDays(){
  const box=document.getElementById('eduList');
  if(!box)return;
  const out=[];
  const today=new Date();
  ['weekday','saturday','holiday'].forEach(kind=>{
    const by=DIA_D&&DIA_D[S.office]&&DIA_D[S.office][kind];
    if(!by||typeof by!=='object'||Array.isArray(by))return;
    Object.keys(by).forEach(n=>{
      const rec=by[n];
      /* 261220-1518: 깨진 다이아·동료·시각만 걸러 도구 전체가 죽지 않게 한다 */
      const legs=(rec&&Array.isArray(rec.legs)?rec.legs:[]).filter(l=>l&&typeof l==='object');
      const norm=legs.map(l=>{
        const toMin=t=>{const m=/^(\d{1,2}):([0-5]\d)$/.exec(String(t||''));if(!m||Number(m[1])>29)return NaN;return Number(m[1])*60+Number(m[2]);};
        if(!isFinite(toMin(l.dep))||!isFinite(toMin(l.arr)))return null;
        let dep=l.dep,arr=l.arr,from=l.fromStation,to=l.toStation;
        const _dur=(toMin(arr)-toMin(dep)+1440)%1440,_rdur=(toMin(dep)-toMin(arr)+1440)%1440;
        if(_rdur<_dur&&_rdur<180){[dep,arr]=[arr,dep];[from,to]=[to,from];}
        return {dep:dep,arr:arr,from:from,to:to,board:!!l.board,
          start:toMin(dep)+(toMin(dep)<720&&kind==='weekday'&&Number(n)<=18?1440:0),
          end:toMin(arr)+(toMin(arr)<720&&Number(n)<=18?1440:0)};
      });
      const groups=[];let cur=null;
      norm.filter(Boolean).forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
      for(let i=0;i<groups.length-1;i++){
        const last=groups[i][groups[i].length-1];
        const next=groups[i+1][0];
        if((last.to==='광안'&&next.from==='광안')||(last.to==='호포'&&next.from==='호포')){ /* 내부 키 */
          const wait=next.start-last.end;
          if(wait>0&&wait<360&&Number.isInteger(Number(n))&&Number(n)>=1&&Number(n)<=99)out.push({n:Number(n),kind:kind,wait:wait,from:last.arr,to:next.dep,place:last.to});
        }
      }
    });
  });
  out.sort((a,b)=>b.wait-a.wait);
  const kindTxt={weekday:'평일',saturday:'토요일',holiday:'공휴일'};
  if(!out.length){box.innerHTML='<div class="hint">광안대기 다이아가 없어요.</div>';return;}
  const _te=entry(today);
  const _tn=_te.t==='rest'?_te.prevNight:_te.n;
  const _td=_te.t==='rest'?addD(today,-1):today;
  const _tk=(typeof diaKindKey==='function')?diaKindKey(_td):null;
  const _isToday=o=>_tn&&Number(o.n)===Number(_tn)&&o.kind===_tk;
  let _show=out.slice(0,12);
  const _tm=out.find(_isToday);
  if(_tm&&!_show.some(_isToday))_show=[_tm].concat(_show.slice(0,11));
  box.innerHTML='<div class="edu">'+_show.map(o=>
    '<div class="ec2'+(_isToday(o)?' today':'')+'"><b>'+o.n+'다이아 '+kindTxt[o.kind]+(_isToday(o)?'<span class="todaybadge">오늘근무</span>':'')+'</b>'
    +'<span><i>'+String(o.from||'').slice(0,5)+' '+o.place+' 도착</i><i>'+String(o.to||'').slice(0,5)+' 다음 사업</i>'+o.place+'대기 '+Math.floor(o.wait/60)+'시간 '+(o.wait%60)+'분</span></div>'
  ).join('')+'</div>'
  +'<div class="hint" style="margin-top:8px">광안이나 호포에서 사업을 마치고 다음 사업까지 그곳에 머무는 다이아예요. 모두 <b>'+out.length+'건</b>이에요.</div>';
}

/* 지금 같이 근무하는 동료 */
function nowMates(){
  const box=document.getElementById('nowMate');
  if(!box)return;
  const now=new Date();
  const e=entry(now);
  const me=_wtStr(S.my)||'나';
  const t=diaTimes(e);
  let meTxt='';
  if(t&&typeof t.s==='string'&&typeof t.e==='string'&&/^\d{1,2}:[0-5]\d$/.test(t.s)&&/^\d{1,2}:[0-5]\d$/.test(t.e)){
    const cur=now.getHours()*60+now.getMinutes();
    const [sh,sm]=t.s.split(':').map(Number),[eh,em]=t.e.split(':').map(Number);
    let s0=sh*60+sm, e0=eh*60+em; if(e0<s0)e0+=1440;
    let c=cur; if(c<s0&&e0>1440)c+=1440;
    meTxt=(c>=s0&&c<=e0)?'근무 중':'근무 시간 아님';
  }else{
    meTxt=KIND[e.t]||'';
  }
  const rows=['<div class="mrowm"><span class="mn2">'+esc(me)+'</span>'
    +'<span class="ms2">'+esc(_wtStr(shiftName(e)))+'</span>'
    +'<span class="mt2" style="color:#5c7c4a">'+meTxt+'</span></div>'];
  const _mates=(Array.isArray(S.mates)?S.mates:[]).filter(m=>m&&typeof m==='object');
  _mates.forEach(m=>{
    const base=mateEntry(m,now);
    const ov=mateOvOf(m,key(now));
    const show=ov?{t:ov.t,n:ov.n}:base;
    rows.push('<div class="mrowm"><span class="mn2">'+esc(_wtStr(m.name))+'</span>'
      +'<span class="ms2">'+esc(_wtStr(shiftName(show)))+'</span>'
      +'<span class="mt2" style="color:var(--ink-3)">'
      +(m.office==='gwangan'?stnLabel('gwangan'):m.office==='hopo'?stnLabel('hopo'):'교대')+'</span></div>');
  });
  if(!_mates.length)rows.push('<div class="hint" style="padding:8px 2px">동료를 등록하면 여기에 같이 떠요.</div>');
  box.innerHTML=rows.join('');
}

/* 이번 달 교번표 PDF — 인쇄용 창을 띄운다 */
function exportPDF(){
  const y=viewY, m=viewM;
  if(!Number.isInteger(y)||!Number.isInteger(m)||m<0||m>11){toast('달을 먼저 골라 주세요');return;}
  const first=new Date(y,m,1), lastDay=new Date(y,m+1,0).getDate();
  const startWd=first.getDay();
  const COL={day:'#3fbf8f',night:'#7b8ee0',rest:'#7b8ee0',off:'#b9b5ad',standby:'#f0a06a',d1:'#a78cc4',d2:'#b9b5ad'};
  let cells='';
  for(let i=0;i<startWd;i++)cells+='<td class="e"></td>';
  for(let d=1;d<=lastDay;d++){
    const dt=new Date(y,m,d),e=entry(dt);
    const st=startTime(e,dt), dg=diaTag(e);
    cells+='<td><div class="dn">'+d+'</div>'
      +'<div class="bg" style="background:'+(COL[e.t]||'#ccc')+'">'+label(e,dt)+'</div>'
      +(st?'<div class="tm">'+st+'</div>':'')
      +(dg?'<div class="sc">'+dg+'</div>':'')+'</td>';
    if((startWd+d)%7===0&&d<lastDay)cells+='</tr><tr>';
  }
  const rest=(7-((startWd+lastDay)%7))%7;
  for(let i=0;i<rest;i++)cells+='<td class="e"></td>';
  const html='<!doctype html><html><head><meta charset="utf-8"><title>'+y+'년 '+(m+1)+'월 교번표</title>'
    +'<style>body{font-family:-apple-system,"Malgun Gothic",sans-serif;margin:22px;color:#1f1e1c}'
    +'h1{font-size:22px;margin:0 0 4px}p{font-size:12px;color:#777;margin:0 0 16px}'
    +'table{border-collapse:collapse;width:100%;table-layout:fixed}'
    +'td{border:1px solid #ddd;padding:6px 3px;text-align:center;vertical-align:top;height:74px}'
    +'td.e{border:0;background:#fafafa}'
    +'.dn{font-size:10px;color:#999;text-align:left;padding-left:3px}'
    +'.bg{color:#fff;font-weight:800;font-size:13px;border-radius:6px;padding:5px 1px;margin:3px 0}'
    +'.tm{font-size:12px;font-weight:800}.sc{font-size:10px;color:#999}'
    +'th{font-size:11px;color:#888;font-weight:600;padding:6px 0}'
    +'th.sun{color:#b8695a}th.sat{color:#5c7596}'
    +'</style></head><body>'
    +'<h1>'+y+'년 '+(m+1)+'월 교번표</h1>'
    +'<p>'+esc(officeLabel(S.office))+(_wtStr(S.my)?' · '+esc(_wtStr(S.my)):'')+'</p>'
    +'<table><thead><tr><th class="sun">일</th><th>월</th><th>화</th><th>수</th><th>목</th><th>금</th><th class="sat">토</th></tr></thead>'
    +'<tbody><tr>'+cells+'</tr></tbody></table>'
    +'<p style="margin-top:14px">야간 → 비번 → 휴1 → 휴2 → 주1 → 주2 순서 · 대기2는 실제로 쉬는 날</p>'
    +'</body></html>';
  const w=window.open('','_blank');
  if(!w){toast('팝업이 막혔어요. 브라우저에서 팝업을 허용해 주세요');return;}
  w.document.write(html);
  w.document.close();
  setTimeout(()=>{try{w.focus();w.print();}catch(e){}},450);
}

/* 교환 11시간 휴양 검증 — 바꾼 근무의 퇴근부터 다음 근무 출근까지 11시간 이상인지 */
function checkRest11(dt,newT,newN){
  if(!dt||isNaN(new Date(dt).getTime()))return [];
  const prev=addD(dt,-1), next=addD(dt,1);
  const pE=entry(prev), nE=entry(next);
  const pEnd=endMinutes(pE);
  const myStart=startMinutes({t:newT,n:newN});
  const myEnd=endMinutes({t:newT,n:newN});
  const nStart=startMinutes(nE);
  const out=[];
  if(pEnd!==null&&myStart!==null){
    let gap=myStart-pEnd; if(gap<0)gap+=1440;
    out.push({label:'전날 퇴근 → 이날 출근',gap,ok:gap>=660});
  }
  if(myEnd!==null&&nStart!==null){
    let gap=nStart-myEnd; if(gap<0)gap+=1440;
    out.push({label:'이날 퇴근 → 다음날 출근',gap,ok:gap>=660});
  }
  return out;
}
function _hmMinutes(v){
  const m=/^(\d{1,2}):([0-5]\d)$/.exec(String(v||''));
  if(!m||Number(m[1])>29)return null;
  return Number(m[1])*60+Number(m[2]);
}
function startMinutes(e){
  if(!e||(e.t!=='day'&&e.t!=='night'))return null;
  return _hmMinutes(ST[String(e.n)]);
}
function endMinutes(e){
  if(!e)return null;
  if(e.t==='day'||e.t==='night'){
    const T=(typeof DIA_T!=='undefined'&&DIA_T[String(e.n)])||null;
    return T?_hmMinutes(T.e):null;
  }
  if(e.t==='rest'&&e.prevNight){
    const T=(typeof DIA_T!=='undefined'&&DIA_T[String(e.prevNight)])||null;
    return T?_hmMinutes(T.e):null;
  }
  return null;
}

;
/* ── 근무 집계 ───────────────────────────── */
let stY=null,stM=null,stMode='month';
function _statObj(x){return !!x&&typeof x==='object'&&!Array.isArray(x)?x:null;}
/* 261221-S0008C: 근무종류값 앞뒤 공백·대문자는 떼고 맞춰 센다 */
function _statT(x){return typeof x==='string'?x.trim().toLowerCase():x;}
function countRange(y,m){
  const _sn=x=>(typeof x==='number'&&isFinite(x))?x:(typeof x==='string'&&/^-?\d+$/.test(x.trim())?Number(x.trim()):null); /* 261221-S1170A: 빈 연·월은 0년·1월로 보지 않는다 */
  y=_sn(y); m=_sn(m);
  y=(y!==null&&y>0)?Math.floor(y):new Date().getFullYear();
  m=(m===null)?null:Math.max(0,Math.min(11,Math.floor(m)));
  const c={day:0,night:0,rest:0,off:0,standby:0,d1:0,d2:0,holWork:0,holPay:0,work:0,total:0};
  const first=(m===null)?new Date(y,0,1):new Date(y,m,1);
  const last=(m===null)?new Date(y,11,31):new Date(y,m+1,0);
  for(let d=new Date(first);d<=last;d=addD(d,1)){
    const e=_statObj(entry(d))||{};
    c.total++;
    const _t=_statT(e.t);
    if(_t==='d2')c.off++; else if(['day','night','rest','off','standby','d1'].indexOf(_t)>=0)c[_t]++;
    if(_t==='day'||_t==='night'){
      c.work++;
      const dow=d.getDay();
      const _wk=(dow===0||dow===6||isHol(key(d)));
      if(_wk)c.holWork++;
      /* 261222-SHIFT-STAT1: 수당 앞휴+뒷휴 횟수. 명세서 역산 단가가 이 횟수에 곱해지므로 표시도 이 값으로 맞춘다 */
      if(_t==='day'&&_wk)c.holPay++;
      if(_t==='night'){
        const _nx=addD(d,1),_nw=(_nx.getDay()===0||_nx.getDay()===6||isHol(key(_nx)));
        if(_wk||_nw)c.holPay++;
      }
    }
  }
  // 퐁당휴: 주말·공휴일에 배정됐다가 쉬는 날로 보정된 날
  let pd=0;
  for(let d=new Date(first);d<=last;d=addD(d,1)){
    const dow=d.getDay(), isWk=(dow===0||dow===6||isHol(key(d)));
    if(!isWk)continue;
    const b=_statObj(baseEntry(d))||{};
    /* 261221-S1111A: 사업소값 앞뒤 공백·대문자는 떼고 맞춰 패턴을 찾는다 */
    const _office=_statT(_statObj(S)?S.office:'');
    const arr=(typeof PAT!=='undefined'&&_statObj(PAT)&&Array.isArray(PAT[_office]))?PAT[_office]:[];
    if(!arr.length)continue;
    const diff=daysBetween(D(START),d);
    if(!isFinite(diff))continue;
    const _off=(_statObj(S)&&(!S.patOffice||_statT(S.patOffice)===_office)&&isFinite(Number(S.patOffset)))?Math.floor(Number(S.patOffset)):0;
    const idx=(((diff+_off)%arr.length)+arr.length)%arr.length;
    const raw=Array.isArray(arr[idx])?arr[idx]:[];
    if(_statT(raw[0])==='day'&&Number(raw[1])>49&&_statT(b.t)==='off')pd++; /* 261221-S0008C */
  }
  c.pdang=pd;
  return c;
}
function renderStat(){
  const box=document.getElementById('statGrid');
  if(!box)return;
  const _stNum=v=>(typeof v==='number'&&isFinite(v))?v:((typeof v==='string'&&/^-?\d+(\.\d+)?$/.test(v.trim()))?Number(v.trim()):NaN); /* 261221-1550B 빈문자·16진·지수·참값·배열 연월이 엉뚱한 해로 보임 방지 */
  if(!isFinite(_stNum(stY))||!isFinite(_stNum(stM))){const n=new Date();stY=n.getFullYear();stM=n.getMonth();} else {stY=Math.floor(_stNum(stY));stM=Math.floor(_stNum(stM));}
  stM=Math.max(0,Math.min(11,Math.floor(stM)));
  const c=countRange(stY,stMode==='year'?null:stM);
  const mon=document.getElementById('stMon');
  if(mon)mon.textContent=stMode==='year'?stY+'년':stY+'. '+String(stM+1).padStart(2,'0');
  const _sy=document.getElementById('stYear'); if(_sy&&_sy.classList)_sy.classList.toggle('on',stMode==='year');
  box.innerHTML=
    '<div class="sb day"><div class="sv">'+c.day+'</div><div class="sl">주간</div></div>'
   +'<div class="sb night"><div class="sv">'+c.night+'</div><div class="sl">야간</div></div>'
   +'<div class="sb rest"><div class="sv">'+c.rest+'</div><div class="sl">비번</div></div>'
   +'<div class="sb off"><div class="sv">'+c.off+'</div><div class="sl">휴무</div></div>'
   +'<div class="sb work"><div class="sv">'+c.work+'</div><div class="sl">총 근무</div></div>'
   +'<div class="sb hol"><div class="sv">'+c.holWork+'</div><div class="sl">휴일 근무</div></div>';
  const _tail=()=>{if(typeof renderPay==='function')renderPay(c);if(typeof renderReport==='function')renderReport();if(typeof renderYear==='function')renderYear();};
  const note=document.getElementById('statNote'); if(!note){_tail();return;}
  /* 261222-SHIFT-PROP5: 집계 기준을 숫자 옆에 적는다. entry()가 바꾼 기록(ov)을 포함해 세므로 포함 기준이다 */
  let nt=['계산 기준: 바꾼 기록 포함'];
  if(c.pdang)nt.push('퐁당휴 '+c.pdang+'일');
  if(c.standby)nt.push('스탠바이 '+c.standby+'일');
  if(c.d1)nt.push('대기1 '+c.d1+'일');
  const _pl=(typeof profDateLine==='function')?profDateLine():''; if(_pl)nt.push(_pl);
  note.textContent=nt.join(' · ');
  _tail();
}

;
/* ── 급여표 (부산교통공사 기본급표, upload-015f6305.pdf) ───────── */
const PAY_GRADE=["9급","8급","7급","6급","5급","4급","3급","2급","1급"];
// [등급][호봉] 1호봉부터
const PAY_TABLE={
"9급":[2406000,2474000,2542000,2610000,2787000,2856000,2926000,3003000,3094000,3161000,3245000,3356000,3425000,3495000,3630000,3699000,3768000,3881000,3950000,4019000,4088000,4157000,4226000,4295000,4363000,4431000,4500000,4569000,4637000,4706000,4775000,4844000,4912000,4981000,5050000],
"8급":[2566000,2634000,2702000,2770000,2947000,3016000,3086000,3163000,3254000,3321000,3405000,3516000,3585000,3655000,3790000,3859000,3928000,4041000,4110000,4179000,4248000,4317000,4386000,4455000,4523000,4591000,4660000,4729000,4797000,4866000,4935000,5004000,5072000,5141000,5210000],
"7급":[2766000,2834000,2902000,2970000,3147000,3216000,3286000,3363000,3454000,3521000,3605000,3716000,3785000,3855000,3990000,4059000,4128000,4241000,4310000,4379000,4448000,4517000,4586000,4655000,4723000,4791000,4860000,4929000,4997000,5066000,5135000,5204000,5272000,5341000,5410000],
"6급":[3040000,3108000,3176000,3244000,3421000,3490000,3560000,3637000,3728000,3795000,3879000,3990000,4059000,4129000,4264000,4333000,4402000,4515000,4584000,4653000,4722000,4791000,4860000,4929000,4997000,5065000,5134000,5203000,5271000,5340000,5409000,5478000,5546000,5615000,5684000],
"5급":[3263000,3331000,3399000,3467000,3644000,3713000,3783000,3860000,3951000,4018000,4102000,4213000,4282000,4352000,4487000,4556000,4625000,4738000,4807000,4876000,4945000,5014000,5083000,5152000,5220000,5288000,5357000,5426000,5494000,5563000,5632000,5701000,5769000,5838000,5907000],
"4급":[3423000,3491000,3559000,3627000,3804000,3873000,3943000,4020000,4111000,4178000,4262000,4373000,4442000,4512000,4647000,4716000,4785000,4898000,4967000,5036000,5105000,5174000,5243000,5312000,5380000,5448000,5517000,5586000,5654000,5723000,5792000,5861000,5929000,5998000,6067000],
"3급":[3629000,3697000,3765000,3833000,4010000,4079000,4149000,4226000,4317000,4384000,4468000,4579000,4648000,4718000,4853000,4922000,4991000,5104000,5173000,5242000,5311000,5380000,5449000,5518000,5586000,5654000,5723000,5792000,5860000,5929000,5998000,6067000,6135000,6204000,6273000],
"2급":[3816000,3884000,3952000,4020000,4197000,4266000,4336000,4413000,4504000,4571000,4655000,4766000,4835000,4905000,5040000,5109000,5178000,5291000,5360000,5429000,5498000,5567000,5636000,5705000,5773000,5841000,5910000,5979000,6047000,6116000,6185000,6254000,6322000,6391000,6460000],
"1급":[4261000,4329000,4397000,4465000,4642000,4711000,4781000,4858000,4949000,5016000,5100000,5211000,5280000,5350000,5485000,5554000,5623000,5736000,5805000,5874000,5943000,6012000,6081000,6150000,6218000,6286000,6355000,6424000,6492000,6561000,6630000,6699000,6767000,6836000,6905000]
};

/* ── 호봉 자동 승급 (매년 5월 1일) ───────────────── */
const STEP_MONTH=5;          // 승급월
function _payObj(v){ return (v&&typeof v==='object'&&!Array.isArray(v))?v:{}; }
/* 261220-S2138C: 집계 실패 때 달력 상태가 바뀐 채 남지 않게, 깨진 칸·도우미 격리 */
function _payEl(id){ try{ return document.getElementById(id); }catch(e){ return null; } }
function _payCall(fn,fb){ try{ const v=fn(); return v===undefined?fb:v; }catch(e){ return fb; } }
function _payState(){ if(typeof S==='undefined'||!S||typeof S!=='object')return {}; S.pay=_payObj(S.pay); return S.pay; }
function _payInt(v){ if(typeof v==='number'&&Number.isInteger(v))return v; if(typeof v==='string'&&/^-?\d+$/.test(v.trim()))return Number(v.trim()); return NaN; } /* 261221-S1232A 참값·16진·배열 호봉 둔갑 방지, 급여 지급 실행 아님 */
function autoStep(baseStep, baseYear){
  baseStep=_payInt(baseStep); if(!isFinite(baseStep)||baseStep<1)baseStep=PAY_DEF_STEP;
  baseYear=_payInt(baseYear); if(!isFinite(baseYear)||baseYear<1900||baseYear>2100)baseYear=PAY_DEF_YEAR;
  const n=new Date();
  const y=n.getFullYear(), m=n.getMonth()+1;
  // baseYear년 5월 1일 = baseStep 호봉
  let add=(y-baseYear);
  if(m<STEP_MONTH)add-=1;
  return Math.max(1,Math.min(35,baseStep+Math.max(0,add)));
}

function payBaseOf(grade,step){
  const a=PAY_TABLE[grade];
  if(!a)return 0;
  step=_payInt(step); if(!isFinite(step))step=1; /* 261221-S1232A */
  return a[Math.min(Math.max(step-1,0),a.length-1)]||0;
}
function renderPayOpts(){
  const g=_payEl('payGrade'), st=_payEl('payStep');
  if(!g||!st)return;
  if(!(g.options&&g.options.length)){
    g.innerHTML=PAY_GRADE.map(x=>'<option value="'+x+'">'+x+'</option>').join('');
    st.innerHTML=Array.from({length:35},(_,i)=>'<option value="'+(i+1)+'">'+(i+1)+'호봉</option>').join('');
  }
  const _pay=_payState();
  g.value=PAY_GRADE.indexOf(_pay.grade)>=0?_pay.grade:PAY_DEF_GRADE;
  // 261219-915: 호봉 기준은 baseYear·baseStep 한 곳(단일 소스). 올해 호봉은 그 값에서 파생한다.
  if(!_pay.baseYear) _pay.baseYear=PAY_DEF_YEAR;
  if(!_pay.baseStep) _pay.baseStep=PAY_DEF_STEP;
  const cur=autoStep(Number(_pay.baseStep)||PAY_DEF_STEP, Number(_pay.baseYear)||PAY_DEF_YEAR);
  st.value=String(cur);
  const by=_payEl('payBaseYear'), bs=_payEl('payBaseStep');
  if(by&&by.options&&!by.options.length){
    let h=''; for(let i=0;i<12;i++){ const y=2020+i; h+='<option value="'+y+'">'+y+'년</option>'; }
    by.innerHTML=h;
  }
  if(bs&&bs.options&&!bs.options.length){
    let h=''; for(let i=1;i<=35;i++) h+='<option value="'+i+'">'+i+'호봉</option>';
    bs.innerHTML=h;
  }
  if(by) by.value=String(Number(_pay.baseYear)||PAY_DEF_YEAR);
  if(bs) bs.value=String(Number(_pay.baseStep)||PAY_DEF_STEP);
  const _pbs=_payEl('pcBaseStep'); if(_pbs)_pbs.value=String(Number(_pay.baseStep)||PAY_DEF_STEP); const _pby=_payEl('pcBaseYear'); if(_pby)_pby.value=String(Number(_pay.baseYear)||PAY_DEF_YEAR); const _pg=_payEl('pcGrade'); if(_pg&&_pg.value!==g.value)_pg.value=g.value;
  const b=_payEl('payBase');
  // 261219-915: 캐시(S.pay.base)를 믿지 않고 호봉표에서 항상 다시 계산한다.
  const _base=payBaseOf(g.value,Number(st.value))||'';
  if(b)b.value=_base;
  _pay.base=Number(_base)||0;
  const _ph=_payEl('payHours'); if(_ph)_ph.value=Number(_pay.hours)>0?_pay.hours:209;
  const _po=_payEl('payOrdAllow'); if(_po)_po.value=Number(_pay.ordAllow)>0?_pay.ordAllow:'';
}


/* ── 명세서 기준 단가 보정 ────────────────────────────── */
function monthCount(y,m){
  const save=(typeof stY!=='undefined'?stY:undefined),saveM=(typeof stM!=='undefined'?stM:undefined),saveMode=(typeof stMode!=='undefined'?stMode:undefined);
  try{
    stY=y;stM=m;stMode='month';
    return countRange(y,m);
  }catch(e){ return {}; }
  finally{ try{ stY=save;stM=saveM;stMode=saveMode; }catch(e){} }
}
function renderCalOpts(){
  const sel=_payEl('calMonth');
  if(!sel)return;
  const now=new Date();
  let opts=[];
  for(let i=0;i<12;i++){
    const d=new Date(now.getFullYear(),now.getMonth()-i,1);
    const k=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0');
    opts.push('<option value="'+k+'">'+d.getFullYear()+'. '+String(d.getMonth()+1).padStart(2,'0')+'</option>');
  }
  sel.innerHTML=opts.join('');
  const _pay=_payState();
  sel.value=(typeof _pay.calMonth==='string'&&/^\d{4}-\d{2}$/.test(_pay.calMonth))?_pay.calMonth:(now.getFullYear()+'-'+String(now.getMonth()+1).padStart(2,'0'));
  const n=_payEl('calNight'),h=_payEl('calHol');
  if(n)n.value=_pay.calNight||''; if(h)h.value=_pay.calHol||'';
  _payCall(()=>updCalLabels());
  _payCall(()=>updCalNow());
}
function updCalLabels(){
  const sel=_payEl('calMonth');
  if(!sel)return;
  const _p=String(sel.value||'').split('-').map(Number); const y=_p[0],m=_p[1];
  if(!isFinite(y)||!isFinite(m)||m<1||m>12)return null;
  const c=_payObj(monthCount(y,m-1));
  const a=_payEl('calNightN'),b=_payEl('calHolN');
  if(a)a.textContent='이 달 야간 '+(Number(c.night)||0)+'회';
  if(b)b.textContent='이 달 휴일 '+(Number(c.holPay!=null?c.holPay:c.holWork)||0)+'회'; /* 앞휴+뒷휴, 수당 계산과 같은 횟수 */
  return c;
}
function updCalNow(){
  const el=_payEl('calNow');
  if(!el)return;
  const _pay=_payState(); const pn=Number(_pay.calPerNight)>0?Number(_pay.calPerNight):0, ph=Number(_pay.calPerHol)>0?Number(_pay.calPerHol):0;
  if(pn||ph){
    el.innerHTML='지금 적용 중: 야간 <b>'+Math.round(pn||0).toLocaleString()+'원</b> · 휴일 <b>'
      +Math.round(ph||0).toLocaleString()+'원</b> (명세서 기준)';
  }else{
    el.textContent='기본 계산식을 쓰고 있어요 (야간 0.5배·앞휴 1.5배·뒷휴 8h까지 1.5배).';
  }
}

function _hh2m(x){ const a=String(x||'').split(':').map(Number); return (isFinite(a[0])?a[0]:0)*60+(isFinite(a[1])?a[1]:0); }
function _diaWork(n){
  const t=(typeof DIA_T!=='undefined'&&DIA_T&&typeof DIA_T==='object')?DIA_T[String(n)]:null;
  if(!t||typeof t!=='object') return null;
  let d=_hh2m(t.d);
  if(!d){ const s0=_hh2m(t.s), e0=_hh2m(t.e); d=((e0-s0)%1440+1440)%1440||0; }
  return {hours:d/60, start:_hh2m(t.s)};
}
function _nightHours(n){
  // 22:00~익일 06:00 겹침 시간(시간). 그날 다이아 출무시각부터 근무시간만큼 흐른다고 본다.
  const w=_diaWork(n); if(!w) return 0;
  const dur=Math.round(w.hours*60); let m=0;
  for(let i=0;i<dur;i++){ const t=(w.start+i)%1440; if(t>=22*60||t<6*60) m++; }
  return m/60;
}
function renderPay(c){
  const box=_payEl('payBox');
  if(!box)return;
  if(!c)c=_payCall(()=>countRange(stY,stMode==='year'?null:stM),{});
  const _pb=_payEl('payBase'),_ph2=_payEl('payHours');
  const _baseRaw=_pb?_pb.value:''; const base=(typeof _baseRaw==='string'&&/^\d+(?:\.\d+)?$/.test(_baseRaw.trim()))?Number(_baseRaw.trim()):0; /* 261221-1756B 기본급 음수·지수가 가산수당 음수·엉뚱 계산 방지 */
  const _hoursRaw=_ph2?_ph2.value:''; const _hoursNum=(typeof _hoursRaw==='string'&&/^\d+(?:\.\d+)?$/.test(_hoursRaw.trim()))?Number(_hoursRaw.trim()):NaN; const hours=_hoursNum>0?_hoursNum:209; /* 261221-1756B 근무시간 음수·지수 표기 방지 */
  const _po2=_payEl('payOrdAllow'); const _oaRaw=_po2?_po2.value:''; const ordAllow=(typeof _oaRaw==='string'&&/^\d+(?:\.\d+)?$/.test(_oaRaw.trim()))?Number(_oaRaw.trim()):0;
  const hourly=hours>0?(base+ordAllow)/hours:0;
  /* 261219-915 공식:
     - 야간: 통상시급 × 0.5 × 야간근로시간(22:00~06:00 겹침)
     - 앞휴(주간 휴일): 통상시급 × 1.5 × 근무시간
     - 뒷휴(야간이 휴일·비번에 걸친 경우): 8시간까지 ×1.5, 초과분 ×2.0 (+야간 가산 0.5) */
  const _y=(typeof stY!=='undefined'&&isFinite(Number(stY)))?Number(stY):new Date().getFullYear();
  const _m=(typeof stM!=='undefined'&&isFinite(Number(stM)))?Number(stM):new Date().getMonth();
  const _mode=(typeof stMode!=='undefined')?stMode:'month';
  const first=(_mode==='year')?new Date(_y,0,1):new Date(_y,_m,1);
  const last=(_mode==='year')?new Date(_y,11,31):new Date(_y,_m+1,0);
  let nCnt=0, nAmt=0, fCnt=0, fAmt=0, bCnt=0, bAmt=0;
  for(let d=new Date(first);d<=last;d=_payCall(()=>addD(d,1),new Date(d.getTime()+86400000))){
    const e=(typeof entry==='function')?_payCall(()=>entry(d),null):null; if(!e||(e.t!=='day'&&e.t!=='night')) continue;
    const w=_diaWork(e.n)||{hours:8,start:0};
    const dow=d.getDay(), isWk=(dow===0||dow===6||_payCall(()=>isHol(key(d)),false));
    if(e.t==='night'){
      const nh=_nightHours(e.n);
      nCnt++; nAmt += hourly*0.5*nh;
      const nx=_payCall(()=>addD(d,1),new Date(d.getTime()+86400000)), nw=(nx.getDay()===0||nx.getDay()===6||_payCall(()=>isHol(key(nx)),false));
      if(isWk||nw){
        bCnt++;
        bAmt += hourly*(1.5*Math.min(w.hours,8) + 2.0*Math.max(0,w.hours-8));
      }
    } else if(isWk){
      fCnt++; fAmt += hourly*1.5*w.hours;
    }
  }
  const _pay2=_payState(); const ovN=Number(_pay2.calPerNight)>0?Number(_pay2.calPerNight):0, ovH=Number(_pay2.calPerHol)>0?Number(_pay2.calPerHol):0;
  const nTot = ovN ? ovN*nCnt : nAmt;
  const hTot = ovH ? ovH*(fCnt+bCnt) : (fAmt+bAmt);
  const fmt=x=>Math.round(isFinite(Number(x))?Number(x):0).toLocaleString();
  box.innerHTML=
     '<div class="pr"><span>통상시급</span><b>'+fmt(hourly)+'원</b></div>'
    +'<div class="pr"><span>야간 '+nCnt+'회 · 야간가산(×0.5)</span><b>'+fmt(nTot)+'원</b></div>'
    +'<div class="pr"><span>앞휴 '+fCnt+'회 · 휴일근무(×1.5)</span><b>'+fmt(ovH?ovH*fCnt:fAmt)+'원</b></div>'
    +'<div class="pr"><span>뒷휴 '+bCnt+'회 · 휴일근무(8h×1.5, 초과×2.0)</span><b>'+fmt(ovH?ovH*bCnt:bAmt)+'원</b></div>'
    +'<div class="pr tot"><span>가산 수당 합계</span><span>'+fmt(nTot+hTot)+'원</span></div>'
    +'<div class="hint" style="margin-top:10px;padding:0">'
    +(ovN||ovH?'야간·휴일 단가는 <b>명세서 금액에서 역산</b>한 값이에요.'
              :'야간은 22:00~06:00 겹친 시간의 0.5배, 앞휴는 1.5배, 뒷휴는 8시간까지 1.5배·초과분 2배로 계산해요.')
    +' 기본급·열차운전수당·열차승무수당·가족수당 등은 빠져 있어요.</div>';
}

;
/* 261219-915: 개인 급여명세서 하드코딩 제거.
   사용자가 직접 넣은 값(S.pay.slips)만 쓰고, 없으면 기본 공제율 26% 추정치를 쓴다. */
function pcNum(v){/* 261221-S1182A: 참값·배열·16진수 문자열은 금액으로 보지 않는다 */
  if(typeof v==='string'){v=v.replace(/,/g,'').trim(); if(!/^-?(?:\d+\.?\d*|\.\d+)$/.test(v))return NaN;}
  const n=(typeof v==='number'||typeof v==='string')?Number(v):NaN; return isFinite(n)?n:NaN;
}
function pcSlips(){
  const p=(typeof S!=='undefined'&&S&&S.pay)||{};
  /* 261220-1481: 글자·음수·0·실수령이 세전보다 큰 깨진 명세서는 평균·공제율에서 뺀다 */
  return Array.isArray(p.slips)?p.slips.filter(r=>{
    if(!r||typeof r!=='object'||r.skip)return false;
    const g=pcNum(r.gross),n=pcNum(r.net);
    return g>0&&n>=0&&n<=g;
  }).map(r=>({gross:pcNum(r.gross),net:pcNum(r.net)})):[];
}
function pcDeductRate(){
  const arr=pcSlips(); let s=0,g=0;
  arr.forEach(r=>{ s+=Number(r.net)||0; g+=Number(r.gross)||0; });
  const d=g>0 ? 1-s/g : 0.19;
  return Math.max(0, Math.min(0.6, d));
}
function pcAvgGross(){
  const arr=pcSlips(); if(!arr.length) return 0;
  let s=0; arr.forEach(r=>{ s+=Number(r.gross)||0; });
  return Math.round(s/arr.length);
}
function pcAvgFixed(){
  const v=pcNum(((typeof S!=='undefined'&&S&&S.pay)||{}).fixedAvg);
  return v>0?v:0;
}
function pcAvgVar(){ return 0; }
function pcFmt(x){ const n=(typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN); return (isFinite(n)?Math.round(n):0).toLocaleString(); }
function _pcObj(x){return !!x&&typeof x==='object'&&!Array.isArray(x)?x:null;}
/* 261220-S2138D: 상태가 없거나 약속찾기 도우미가 던져도 계산 화면이 죽지 않게 */
function _pcEl(id){ try{ return document.getElementById(id); }catch(e){ return null; } }
function _pcCall(fn,fb){ try{ const v=fn(); return v===undefined?fb:v; }catch(e){ return fb; } }
function _pcEsc(x){ try{ return String(esc(String(x==null?'':x))); }catch(e){ return String(x==null?'':x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); } }
function _pcState(){ return _pcObj(typeof S!=='undefined'?S:null); }
function _pcVal(id){const e=_pcEl(id);const n=e?pcNum(e.value):NaN;return isFinite(n)?n:0;} /* 261221-1843B 급여계산 입력 지수·16진 표기가 엉뚱한 금액으로 계산·저장 방지 */
function _pcInt(v){ if(typeof v==='number'&&Number.isInteger(v))return v; if(typeof v==='string'&&/^-?\d+$/.test(v.trim()))return Number(v.trim()); return NaN; } /* 261221-S1233A 참값·16진·배열 기준값 둔갑 방지, 급여 지급 실행 아님 */
function pcBaseCfg(){
  const py=(typeof S!=='undefined'&&S&&S.pay)||{};
  const byRaw=_pcInt(py.baseYear), bsRaw=_pcInt(py.baseStep);
  const by=isFinite(byRaw)&&byRaw>=2020&&byRaw<=2031?Math.floor(byRaw):PAY_DEF_YEAR;
  const bs=isFinite(bsRaw)?bsRaw:PAY_DEF_STEP;
  return {year:by, step:Math.max(1,Math.min(35,Math.floor(bs)||PAY_DEF_STEP))};
}
function pcStepAt(y,mo){
  const c=pcBaseCfg();
  y=_pcInt(y); y=isFinite(y)?y:c.year; /* 261221-S1233A */
  mo=_pcInt(mo); mo=isFinite(mo)?Math.max(1,Math.min(12,mo)):1;
  let add=(y-c.year); if(mo<5)add-=1;
  return Math.max(1, Math.min(35, c.step+Math.max(0,add)));
}
function pcAnnualRender(){
  const el=_pcEl('pcAnnual'); if(!el)return;
  const g=Math.max(0,Math.min(1e9,_pcVal('pcGross')));
  const rt=Math.max(-50,Math.min(100,_pcVal('pcRaise')));
  const dr=pcDeductRate();
  const y0=g*12, y1=y0*(1+rt/100);
  const n0=y0*(1-dr), n1=y1*(1-dr);
  el.innerHTML=
     '<div class="pr"><span>지금 세전 연봉</span><b>'+pcFmt(y0)+'원</b></div>'
    +'<div class="pr"><span>인상률 '+rt+'% 적용</span><b>'+pcFmt(y1)+'원</b></div>'
    +'<div class="pr"><span>지금 실수령 연봉</span><b>'+pcFmt(n0)+'원</b></div>'
    +'<div class="pr"><span>인상 후 실수령 연봉</span><b>'+pcFmt(n1)+'원</b></div>'
    +'<div class="pr tot"><span>월 실수령 차이</span><span>'+pcFmt((n1-n0)/12)+'원</span></div>'
    +'<div class="hint" style="margin-top:10px;padding:0">평균 공제율 '+(dr*100).toFixed(1)+'% ('+(pcSlips().length?('명세서 '+pcSlips().length+'개월 기준'):'기본 26% 추정')+').</div>';
}
function pcFutureRender(){
  const el=_pcEl('pcFuture'); if(!el)return;
  const yRaw=_pcVal('pcYear'), moRaw=_pcVal('pcMonth');
  const y=yRaw>=2026&&yRaw<=2050?Math.floor(yRaw):2027;
  const mo=moRaw>=1&&moRaw<=12?Math.floor(moRaw):1;
  const grade=(typeof S!=='undefined'&&S&&S.pay&&S.pay.grade)||PAY_DEF_GRADE;
  const step=pcStepAt(y,mo);
  const _baseRaw=(typeof payBaseOf==='function')?_pcCall(()=>payBaseOf(grade,step),0):0;
  const base=isFinite(Number(_baseRaw))?Math.max(0,Number(_baseRaw)):0;
  const gross=base+pcAvgFixed()+pcAvgVar();
  const net=gross*(1-pcDeductRate());
  el.innerHTML=
     '<div class="pr"><span>'+y+'년 '+mo+'월 · '+grade+' '+step+'호봉</span><b>기본급 '+pcFmt(base)+'원</b></div>'
    +'<div class="pr"><span>고정·변동수당 평균</span><b>'+pcFmt(pcAvgFixed()+pcAvgVar())+'원</b></div>'
    +'<div class="pr"><span>예상 세전 월급</span><b>'+pcFmt(gross)+'원</b></div>'
    +'<div class="pr tot"><span>예상 실수령</span><span>'+pcFmt(net)+'원</span></div>'
    +'<div class="hint" style="margin-top:10px;padding:0">5월 호봉은 위에서 설정한 기준을 써요. 매년 5월에 한 칸 오르고 35호봉에서 멈춰요. 수당은 위에 넣은 평균값이에요.</div>';
}
function pcInit(){
  const box=_pcEl('payCalcCard'); if(!box)return;
  const g=_pcEl('pcGross'); if(!g)return;
  const pf=_pcEl('pcFixed');
  const _S=_pcObj(typeof S!=='undefined'?S:null)||{};
  if(pf){ pf.value=pcAvgFixed()||0;
    pf.oninput=()=>{ const _st=_pcState(); if(_st){ if(!_pcObj(_st.pay)) _st.pay={}; _st.pay.fixedAvg=Math.max(0,pcNum(pf.value)||0); try{save();}catch(e){} } _pcCall(()=>pcFutureRender()); };
  }
  if(pcAvgGross()) g.value=pcAvgGross();
  const bys=_pcEl('pcBaseYear'), bss=_pcEl('pcBaseStep');
  const pgr=_pcEl('pcGrade');
  if(pgr&&pgr.options&&!pgr.options.length&&typeof PAY_GRADE!=='undefined'){
    pgr.innerHTML=PAY_GRADE.map(x=>'<option value="'+x+'">'+x+'</option>').join('');
  }
  if(pgr){ const _g=((_pcObj(_S.pay)||{}).grade)||PAY_DEF_GRADE; pgr.value=_g;
    pgr.onchange=()=>{ if(typeof PAY_GRADE==='undefined'||PAY_GRADE.indexOf(pgr.value)<0)return; /* 261221-2055A 정해진 급 아니면 깨진 직급 저장 방지 */ const _st=_pcState(); if(_st){ if(!_pcObj(_st.pay))_st.pay={}; _st.pay.grade=pgr.value; try{save();}catch(e){} }
      if(typeof renderPayOpts==='function'){ try{renderPayOpts();}catch(e){} } _pcCall(()=>pcFutureRender()); };
  }
  const bc=pcBaseCfg();
  if(bys&&bys.options&&!bys.options.length){
    let h=''; for(let i=0;i<12;i++){ const y=2020+i; h+='<option value="'+y+'">'+y+'년</option>'; }
    bys.innerHTML=h;
  }
  if(bss&&bss.options&&!bss.options.length){
    let h=''; for(let i=1;i<=35;i++) h+='<option value="'+i+'">'+i+'호봉</option>';
    bss.innerHTML=h;
  }
  if(bys) bys.value=String(bc.year);
  if(bss) bss.value=String(bc.step);
  const saveBase=()=>{
    const _st=_pcState(); if(_st){ if(!_pcObj(_st.pay)) _st.pay={};
    const _yr=(bys&&typeof bys.value==='string'&&/^\d+$/.test(bys.value.trim()))?Number(bys.value.trim()):NaN; /* 261221-1912B 기준 연도·호봉 지수·16진 저장 방지 */
    _st.pay.baseYear=isFinite(_yr)&&_yr>0?_yr:PAY_DEF_YEAR;
    const _stp=(bss&&typeof bss.value==='string'&&/^\d+$/.test(bss.value.trim()))?Number(bss.value.trim()):NaN;
    _st.pay.baseStep=isFinite(_stp)&&_stp>0?_stp:PAY_DEF_STEP; }
    try{ save(); }catch(e){}
    if(typeof renderPayOpts==='function'){ try{ renderPayOpts(); }catch(e){} }
    _pcCall(()=>pcFutureRender());
  };
  if(bys) bys.onchange=saveBase;
  if(bss) bss.onchange=saveBase;
  const yrs=_pcEl('pcYear');
  if(yrs&&yrs.options&&!yrs.options.length){
    let h=''; for(let i=0;i<25;i++){ const y=2026+i; h+='<option value="'+y+'">'+y+'년</option>'; }
    yrs.innerHTML=h; yrs.value=String(new Date().getFullYear()+1);
  }
  const mos=_pcEl('pcMonth');
  if(mos&&mos.options&&!mos.options.length){
    let h=''; for(let m=1;m<=12;m++) h+='<option value="'+m+'">'+m+'월</option>';
    mos.innerHTML=h; mos.value=String(new Date().getMonth()+1);
  }
  g.oninput=pcAnnualRender;
  const _raise=_pcEl('pcRaise'); if(_raise)_raise.oninput=pcAnnualRender;
  if(yrs) yrs.onchange=pcFutureRender;
  if(mos) mos.onchange=pcFutureRender;
  _pcCall(()=>pcAnnualRender()); _pcCall(()=>pcFutureRender());
}
setTimeout(function(){ try{ pcInit(); }catch(e){} }, 0);
/* ── 약속 잡기 ───────────────────────────── */
function renderMeetSeg(){
  const seg=_pcEl('meetSeg');
  if(!seg)return;
  const _S=_pcObj(typeof S!=='undefined'?S:null)||{};
  const arr=(Array.isArray(_S.mates)?_S.mates:[]).filter(m=>_pcObj(m)&&typeof m.name==='string'&&m.name);
  if(!arr.length){seg.innerHTML='<span class="hint" style="padding:4px">동료를 먼저 등록해 주세요</span>';return}
  seg.innerHTML=arr.map((m,i)=>'<button data-meet="'+i+'">'+_pcEsc(m.name)+'</button>').join('');
  _pcCall(()=>{ const _btns=seg.querySelectorAll('[data-meet]'); if(_btns&&_btns.forEach)_btns.forEach(b=>{ if(b)b.onclick=()=>{ _pcCall(()=>b.classList.toggle('on')); }; }); });
}
function isFree(e){return !!_pcObj(e)&&(e.t==='off'||e.t==='rest')}
function findMeet(){
  const box=_pcEl('meetRes'); if(!box)return;
  const _S=_pcObj(typeof S!=='undefined'?S:null)||{};
  const mates=(Array.isArray(_S.mates)?_S.mates:[]).filter(m=>_pcObj(m)&&typeof m.name==='string'&&m.name);
  const picked=_pcCall(()=>[...document.querySelectorAll('[data-meet].on')],[]).map(b=>{const _mv=b&&b.dataset?b.dataset.meet:undefined;return (typeof _mv==='string'&&/^\d+$/.test(_mv.trim()))?Number(_mv.trim()):NaN;}).filter(i=>Number.isInteger(i)&&mates[i]); /* 261221-1727C 약속찾기 동료 위치값 빈값·16진이 첫 동료로 계산 방지 */
  if(!picked.length){box.innerHTML='<div class="hint" style="padding:8px 2px">동료를 골라 주세요.</div>';return}
  const t=new Date();t.setHours(0,0,0,0);
  const out=[];
  for(let i=0;i<60;i++){
    const d=_pcCall(()=>addD(t,i),new Date(t.getTime()+i*86400000));
    if(!isFree(_pcCall(()=>entry(d),null)))continue;
    let ok=true;
    for(const mi of picked){
      const m=mates[mi];if(!m){ok=false;break}
      const b=(typeof mateEntry==='function')?_pcCall(()=>mateEntry(m,d),null):null;
      const ov=(_pcObj(m.ov)&&_pcObj(m.ov[_pcCall(()=>key(d),'')]))||null;
      const e=ov?{t:ov.t,n:ov.n}:b;
      if(!isFree(e)){ok=false;break}
    }
    if(ok)out.push(d);
  }
  if(!out.length){box.innerHTML='<div class="hint" style="padding:8px 2px">앞으로 60일 안에는 같이 쉬는 날이 없어요.</div>';return}
  const names=picked.map(i=>mates[i].name).join(', ');
  box.innerHTML='<div class="hint" style="margin-bottom:8px">'+_pcEsc(names)+' 님과 같이 쉬는 날 <b>'+out.length+'일</b></div>'
    +out.slice(0,12).map(d=>'<div class="mr2"><b>'+(d.getMonth()+1)+'/'+d.getDate()+'</b><span>'
      +(((typeof WD!=='undefined'&&WD)&&WD[d.getDay()])||'')+'요일'+((typeof isHol==='function'&&_pcCall(()=>isHol(key(d)),false))?' · 공휴일':'')+'</span></div>').join('');
}
