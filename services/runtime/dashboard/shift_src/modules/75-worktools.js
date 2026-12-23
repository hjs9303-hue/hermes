/* --- 원문 3748-3947행: 실무 도구(S야간확률·교육가능일·동료·PDF·11시간) --- */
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

/* @@SH-SLICE-END@@ */
