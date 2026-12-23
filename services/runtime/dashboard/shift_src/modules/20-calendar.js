/* --- 원문 625-848행: 달력·주간 띠·날짜 상세 시트 --- */
function _calEntry(d){ try{ const e=(typeof entry==='function')?entry(d):null; return (e&&typeof e==='object')?e:{t:'off'}; }catch(_){ return {t:'off'}; } }
function _calMemo(k){ const m=(typeof S!=='undefined'&&S&&S.memo&&typeof S.memo==='object'&&!Array.isArray(S.memo))?S.memo[k]:null; return (m&&typeof m==='object'&&typeof m.text==='string')?{text:m.text,color:['#1f1e1c','#c94a3d','#4a5d8a'].indexOf(m.color)>=0?m.color:''}:{text:'',color:''}; }
function renderWeek(){
  const box=document.getElementById('weekDays');
  if(!box)return;
  const now=new Date();now.setHours(0,0,0,0);
  const dow=now.getDay();
  const sun=addD(now,-dow+wkOff*7); // 이번 주 일요일 시작 (wkOff 로 이동)
  const lbl=document.getElementById('wkLabel');
  if(lbl){
    if(wkOff===0)lbl.textContent='이번 주';
    else{
      const s2=addD(sun,0),e2=addD(sun,6);
      lbl.textContent=(s2.getMonth()+1)+'/'+s2.getDate()+' ~ '+(e2.getMonth()+1)+'/'+e2.getDate()
        +(wkOff>0?' (다음 주)':' (지난 주)');
    }
  }
  const todayK=key(new Date());
  let h='';
  for(let i=0;i<7;i++){
    const d=addD(sun,i),e=_calEntry(d),wd=d.getDay();
    h+='<div class="wd k-'+e.t+(wd===0?' sun':'')+(wd===6?' sat':'')+(key(d)===todayK?' today':'')+'">'
      +'<div class="wn">'+((typeof WD!=='undefined'&&WD&&WD[wd])||'')+'</div>'
      +'<div class="dd">'+d.getDate()+'</div>'
      +'<span class="sc2">'+label(e,d)+'</span></div>';
  }
  box.innerHTML=h;
}

function renderCal(){
  const _ml=document.getElementById('monLabel'); if(_ml)_ml.innerHTML=viewY+' <span>'+(viewM+1)+'월</span>';
  const first=new Date(viewY,viewM,1);
  const lastDay=new Date(viewY,viewM+1,0).getDate();
  const startWd=first.getDay();
  const todayK=key(new Date());
  const box=document.getElementById('days');
  if(!box)return;
  /* 261222: 더보기 달력 표시 설정 실제 반영(끄면 숨김, 미설정은 표시) */
  const _showMemo=!(S.ui&&S.ui.uiCalMemo===false);
  const _showTime=!(S.ui&&S.ui.uiCalTime===false);
  box.innerHTML='';
  for(let i=0;i<startWd;i++){const d=document.createElement('div');d.className='day empty';box.appendChild(d);}
  for(let d=1;d<=lastDay;d++){
    const dt=new Date(viewY,viewM,d);
    const e=_calEntry(dt);
    const wd=dt.getDay();
    const el=document.createElement('div');
    el.className='day k-'+e.t+(wd===0?' sun':'')+(wd===6?' sat':'')+(key(dt)===todayK?' today':'')+(e.ov?' k-ov':'');
    const tm=startTime(e,dt);
    const _mk=_calMemo(key(dt));
    const _bd=String(label(e,dt)||''), _dt2=String(diaTag(e)||'');
    if(_bd)el.classList.add('hasb');
    const _noTime=(e.t!=='day'&&e.t!=='night');
    el.innerHTML=((_showMemo&&_mk.text)?'<i class="memo-dot" aria-label="메모 있음"></i>':'')+'<div class="dn">'+d+'</div>'
      +'<span class="bdg k-'+e.t+'" data-len="'+String(_bd).length+'">'+_bd+'</span>'
      +((_showTime&&tm)?'<div class="tm">'+tm+'</div>':'')
      +(_dt2?'<div class="sc">'+_dt2+'</div>':(_noTime?'':'<div class="sc">&nbsp;</div>'))
      +((_showMemo&&_mk.text)?'<div class="memo2" style="'+(_mk.color?'color:'+_mk.color+';':'')+'">'+esc(_mk.text)+'</div>':'');
    el.style.animationDelay=Math.min(d*8,180)+'ms';
    el.onclick=()=>openSheet(dt);
    box.appendChild(el);
  }
  renderWeek();
  renderCalDataNote();
}

/* 261217-109: 보는 달의 자료가 없으면 확인 필요를 알린다 */
function renderCalDataNote(){
  const el=document.getElementById('calDataNote'); if(!el)return;
  const msgs=[];
  if(!hasHolYear(viewY))msgs.push('⚠ '+viewY+'년 공휴일 자료가 없어요. 공휴일 판정이 틀릴 수 있으니 설정에서 연도별 자료를 넣어 주세요.');
  let cov=0, tot=new Date(viewY,viewM+1,0).getDate();
  for(let d=1;d<=tot;d++){
    const k=key(new Date(viewY,viewM,d));
    if((typeof PLAN2026!=='undefined'&&PLAN2026&&PLAN2026[k])||(typeof DATA!=='undefined'&&DATA&&DATA.plan2027&&DATA.plan2027[k]))cov++;
  }
  if(cov===0)msgs.push('⚠ 이 달은 확정 교번계획이 없어요 → '+planRuleText());
  else if(cov<tot)msgs.push(planCoverageText()+' · 이 달 '+cov+'/'+tot+'일만 계획 적용');
  /* 261222-SHIFT-DIA1: 주의 문구는 달력 위에 띄우지 않는다. 계산 기준은 그대로 두고
     필요할 때 볼 수 있게 제목 설명으로만 남긴다. */
  el.innerHTML='';
  el.title=msgs.join(' ');
}

function openSheet(dt){
  if(!dt||typeof dt.getFullYear!=='function'||isNaN(dt.getTime()))return;
  const e=_calEntry(dt);
  const _shDate=document.getElementById('shDate'); if(!_shDate)return;
  _shDate.textContent=
    dt.getFullYear()+'. '+String(dt.getMonth()+1).padStart(2,'0')+'. '+String(dt.getDate()).padStart(2,'0')+' ('+((typeof WD!=='undefined'&&WD&&WD[dt.getDay()])||'')+')'+(e.ov?' · 변경됨':'');
  const _shShift=document.getElementById('shShift'); if(_shShift)_shShift.textContent=shiftName(e);
  const sp=span(e,dt),tm=startTime(e,dt);
  let timeTxt='';
  const dtm=diaTimes(e);
  if(dtm&&dtm.e&&e.t==='rest'){
    timeTxt='전날 야간 이어서 · 퇴근 <b>'+hhmm(dtm.e)+'</b>';
  }else if(dtm&&dtm.s){
    const over=(e.t==='night');
    timeTxt='출근 <b class="go-time">'+hhmm(dtm.s)+'</b> · 퇴근 '+hhmm(dtm.e)+(over?' (익일)':'');
    if(dtm.d)timeTxt+=' · '+String(dtm.d).replace(/^0/,'');
    if(e.t==='night')timeTxt+=' · 기상 '+wakeBeforeTxt(dtm.s);
  }
  const _shTime=document.getElementById('shTime'); if(_shTime)_shTime.innerHTML=timeTxt
    || (e.t==='off'?'휴무'
      :e.t==='rest'?(e.prevNight?'전날 야간 '+String(e.prevNight).padStart(2,'0')+'DIA 이어서':'비번')
      :e.t==='standby'?'S (스탠바이)':e.t==='d1'?'대기1':e.t==='d2'?'실제로 쉬는 날이에요':'');
  const body=document.getElementById('shBody'); if(!body)return;
  const _base=(typeof baseEntry==='function')?baseEntry(dt):null; const base=(_base&&typeof _base==='object')?_base:{t:'off'};
  let html='';
  const kind=(dt.getDay()===0||isHol(key(dt)))?'holiday':(dt.getDay()===6?'saturday':'weekday');
  // 시간표 그림은 근무번호로 연결한다. 비번은 전날 야간 근무 그림을 그대로 쓴다(원본 앱과 같은 규칙).
  let picN=null,picT=null,picNote='';
  if(e.t==='day'||e.t==='night'){ picN=e.n; picT=e.t; }
  else if(e.t==='rest'){
    const y=new Date(dt);y.setDate(y.getDate()-1);
    const ye=_calEntry(y);
    if(ye.t==='night'&&ye.n){ picN=ye.n; picT='night'; picNote='전날 야간 '+String(ye.n).padStart(2,'0')+'DIA 시간표예요.'; }
  }
  if(picN){
    // 261215-157: 추출 데이터(shift_dia.json)가 있으면 앱이 직접 SVG 로 그린다.
    const kn=diaKindKey(dt);
    /* 261221-S1137A: 사업소값 앞뒤 공백·대문자는 떼고 맞춰 시간표그림을 찾는다 */
    const _office=(typeof S!=='undefined'&&S&&typeof S.office==='string')?S.office.trim().toLowerCase():'';
    const rec=diaRec(_office,dt,picN);
    const tg=shiftTimeBand(e);
    const recSvg=(rec&&(rec.legs||[]).length)?diaSvgHTML(rec,kn,picN,dt):'';
    // 261216-214: 호포는 원본 사진이 hopo_ 접두 파일로 들어온다(광안은 기존 이름 그대로).
    const picPre=(_office==='hopo'?'hopo_':'');
    if(recSvg){
      html+=recSvg;
      html+='<div class="dia-photo" style="display:none;margin-top:10px"><img class="picimg" src="/shift-app/img/'+picPre+kn+'_'+String(picN).padStart(2,'0')+'.webp" alt="'+String(picN).padStart(2,'0')+'DIA 원본 사진" loading="lazy" onerror="this.outerHTML=\'<div class=&quot;noimg&quot;>원본 사진이 없어요</div>\'"><div class="hint" style="margin-top:6px">원본 사진이에요. 위 번호를 다시 누르면 그림으로 돌아가요.</div></div>';
      if(tg)html+='<div class="hint" style="margin-top:6px">'+tg+'</div>';
      if(picNote)html+='<div class="hint" style="margin-top:6px">'+picNote+'</div>';
    }else{
      // 데이터가 없으면 원본 승무사업 그림을 그대로 쓴다(안전망).
      const imgName=picPre+kn+'_'+String(picN).padStart(2,'0')+'.webp';
      html+='<div class="picwrap">';
      if(tg)html+='<div class="tband">'+tg+'</div>';
      html+='<img class="picimg" src="/shift-app/img/'+imgName+'" alt="'+String(picN).padStart(2,'0')+'DIA 승무사업" loading="lazy"'
        +' onerror="var d=this.closest(\'.picwrap\');d.outerHTML=window.__svgDia(\''+_office+'\','+dt.getFullYear()+','+dt.getMonth()+','+dt.getDate()+')">';
      html+='</div>';
      if(picNote)html+='<div class="hint" style="margin-top:8px">'+picNote+'</div>';
    }
  }else{
    html+='<div class="noimg">'+(e.t==='off'?'휴무일이에요':e.t==='rest'?'비번이에요':e.t==='standby'?'스탠바이예요':e.t==='d1'?'대기1이에요':e.t==='d2'?'실제로 쉬는 날이에요':'해당 없음')+'</div>';
  }
  html+=goCardHTML(dt,{sheet:true});
  if(e.ov&&(base.t!==e.t||base.n!==e.n)){
    html+='<div class="hint" style="margin-top:12px;padding:11px 13px;background:#f7f1e2;border-radius:10px;color:#8a6a30">'
      +'원래 근무는 <b>'+shiftName(base)+'</b>인데 <b>'+shiftName(e)+'</b>로 바꿔 두셨어요.</div>';
  }
  // 위험포인트 (접이식, 맨 아래)
  const _wnRaw=(e.t==='day'||e.t==='night')?String(e.n):(e.t==='rest'&&e.prevNight?String(e.prevNight):null);
  /* 261221-S0009C: 다이아 번호에 공백이 섞여도 DIA_W 키가 어긋나지 않게 정규화 */
  const _wn=(_wnRaw==null)?null:(String(_wnRaw).trim()||null);
  const _wRaw=(_wn&&typeof DIA_W!=='undefined'&&DIA_W&&typeof DIA_W==='object')?DIA_W[_wn]:null;
  const _w=(_wRaw&&typeof _wRaw==='object'&&Array.isArray(_wRaw.items))?_wRaw:null;
  if(_w){
    const _ok='warnopen_'+(_wn||'');
    let _op=false; try{const _ov=localStorage.getItem(_ok);_op=(String(_ov==null?'':_ov).trim()==='1');}catch(e){} /* 261220-S2112C 261221-S0009C */
    html+='<div class="warnacc'+( _op?' open':'')+'" id="warnAcc">'
      +'<button class="wach" id="warnToggle">'
      +'<span class="wat">⚠️ 이 다이아 위험포인트 <span class="wcnt">'+_w.items.length+'</span></span>'
      +(_w.spot?'<span class="wspot">'+esc(_w.spot)+'</span>':'')
      +'<span class="wchev">'+( _op?'▲':'▼')+'</span></button>'
      +'<div class="wabody"><ul>'
      +_w.items.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul></div></div>';
  }
  /* 261222-SHIFT-DIA1: 휴무 날에는 근무 관련 카드를 숨기고 근무 바꾸기만 남긴다 */
  const _isOff=(e.t==='off'||e.t==='d2');
  if(!_isOff){
    /* 261222-SHIFT-PROP5: 다이아 그림 먼저, 밑 카드는 요약만. 식사·출퇴근은 접어 둔다 */
    html+='<details class="memofold" style="margin-top:14px"><summary style="cursor:pointer;font-size:13px;font-weight:700;color:var(--ink-2)">자세히 보기 (식사·휴식·출퇴근)</summary>'
      +'<div class="wcard" style="margin-top:10px"><div class="wch"><b>🍚 비는 시간 식사·휴식</b></div>'
      +'<div class="wbody" id="mealBox"></div></div>'
      +'<div id="sleepBox"></div>';
    html+=commuteCardHTML(dt)+'</details>';
    html+='<div class="btnrow" style="gap:8px">'
      +'<button class="btn" id="shAlarm" style="flex:1">⏰ 알람 설정</button>'
      +'<button class="btn pri" id="shChange" style="flex:1">✏️ 근무 바꾸기</button></div>';
  }else{
    html+='<div class="btnrow" style="gap:8px">'
      +'<button class="btn" id="shChange" style="flex:1">✏️ 근무 바꾸기</button></div>';
  }

  // 이 날의 조 편성: 원본 앱과 같은 4조 순환식 (2026-10-01 기준)
  const _joRaw=(typeof get4Shift==='function')?get4Shift(key(dt)):null;
  const _jo=(_joRaw&&typeof _joRaw==='object')?_joRaw:{};
  const dayJo=_jo.day||'', nightJo=_jo.night||'';
  if(e.t==='day'||e.t==='night'||e.t==='rest'){
    const myJo=(e.t==='night'||(e.t==='rest'&&e.prevNight))?nightJo:dayJo;
    html+='<details class="memofold" style="margin-top:14px"><summary style="cursor:pointer;font-size:13px;font-weight:700;color:var(--ink-2)">조 편성 보기</summary><div class="jocard">'
      +'<div class="jc'+(myJo===dayJo?' mine':'')+'"><span class="jt" style="color:#c96442">주간조</span>'
      +'<b class="jb">'+dayJo+'</b>'
      +'<div class="jtime">09:00 ~ 18:00</div></div>'
      +'<div class="jc'+(myJo===nightJo?' mine':'')+'"><span class="jt" style="color:#4a5d8a">야간조</span>'
      +'<b class="jb">'+nightJo+'</b>'
      +'<div class="jtime">18:00 ~ 09:00</div></div></div>'
      +'<div class="hint" style="margin-top:8px">운용조는 <b>주 → 야 → 비 → 휴</b> 4일 주기로 돌아가요. 교번표(다이아)와는 다른 편성이에요.</div></details>';
  }

  // 메모
  const memo=_calMemo(key(dt));
  if(_isOff)html+='<details class="memofold" style="margin-top:14px"><summary style="cursor:pointer;font-size:13px;font-weight:700;color:var(--ink-2)">📝 메모</summary>';
  html+='<div class="memowrap"><div class="mlab">📝 메모 (최대 3줄)</div>'
    +'<textarea id="memoText" rows="3" maxlength="90" placeholder="메모 입력 (줄바꿈으로 최대 3줄)">'+esc(memo.text||'')+'</textarea>'
    +'<div class="mcolors">'
    +'<button class="mc'+(memo.color==='#1f1e1c'?' on':'')+'" data-mc="#1f1e1c" aria-label="검정 메모 색">●</button>'
    +'<button class="mc'+(memo.color==='#c94a3d'?' on':'')+'" data-mc="#c94a3d" aria-label="빨강 메모 색">●</button>'
    +'<button class="mc'+(memo.color==='#4a5d8a'?' on':'')+'" data-mc="#4a5d8a" aria-label="파랑 메모 색">●</button>'
    +'</div>'
    +'<div class="btnrow" style="gap:8px;margin-top:8px">'
    +'<button class="btn dan" id="memoDel" style="flex:1">삭제</button>'
    +'<button class="btn pri" id="memoSave" style="flex:1">메모 저장</button></div></div>';
  if(_isOff)html+='</details>';

  body.innerHTML=html;
  const _sheet=document.getElementById('sheet'); if(_sheet)_sheet.classList.add('on');
  const bc=document.getElementById('shChange');if(bc)bc.onclick=()=>{const _go=()=>{if(typeof closeSheet==='function')closeSheet();if(typeof goChange==='function')goChange(dt);};if(window.ShiftLazy)ShiftLazy.ensure(['caltools']).then(_go);else _go();};
  const wt=document.getElementById('warnToggle');
  if(wt){
    const _kRaw=(e.t==='day'||e.t==='night')?String(e.n):(e.t==='rest'&&e.prevNight?String(e.prevNight):'');
    const _k='warnopen_'+String(_kRaw||'').trim(); /* 261221-S0009C: 렌더와 같은 키가 되도록 공백 제거 */
    wt.onclick=()=>{
      /* 261220-S2112C: 상자·저장소가 던져도 상세가 죽지 않게 한다 */
      let box=null; try{box=document.getElementById('warnAcc');}catch(e){}
      if(!box||!box.classList)return;
      let on=false; try{on=!!box.classList.toggle('open');}catch(e){return;}
      try{localStorage.setItem(_k,on?'1':'0');}catch(e){}
      let ch=null; try{ch=box.querySelector?box.querySelector('.wchev'):null;}catch(e){}
      if(ch)try{ch.textContent=on?'▲':'▼';}catch(e){}
    };
  }
  const _shMeal=()=>{try{if(typeof renderMeal==='function')renderMeal(dt);}catch(e){} try{if(typeof renderSleep==='function')renderSleep(dt);}catch(e){}};
  if(typeof renderMeal==='function'&&typeof renderSleep==='function'){_shMeal();}
  else if(window.ShiftLazy){ShiftLazy.ensure(['emg']).then(_shMeal).catch(()=>{});} /* 261220-S2112C: 한쪽이 던져도 알람·메모 연결 유지 */
  const ba=document.getElementById('shAlarm');if(ba)ba.onclick=()=>{if(typeof closeSheet==='function')closeSheet();openAlarmPop(dt)};
  const bi=document.getElementById('shAlarmIcon');if(bi)bi.onclick=()=>{if(typeof closeSheet==='function')closeSheet();openAlarmPop(dt)};
  let mcolor=memo.color||'';
  document.querySelectorAll('[data-mc]').forEach(b=>b.onclick=()=>{
    if(['#1f1e1c','#c94a3d','#4a5d8a'].indexOf(b.dataset.mc)<0)return; /* 261221-2045B 정해진 색 아니면 깨진 색 저장 방지 */ mcolor=b.dataset.mc;
    document.querySelectorAll('[data-mc]').forEach(x=>x.classList.toggle('on',x===b));
  });
  const ms=document.getElementById('memoSave');
  if(ms)ms.onclick=()=>{
    const _mt=document.getElementById('memoText'); /* 261220-S2112C */
    const t=String((_mt&&typeof _mt.value==='string')?_mt.value:'').split('\n').slice(0,3).join('\n');
    if(!S.memo||typeof S.memo!=='object'||Array.isArray(S.memo))S.memo={};
    if(t.trim())S.memo[key(dt)]={text:t,color:mcolor};
    else delete S.memo[key(dt)];
    save();renderCal();renderHomeMemo();toast('메모를 저장했어요');
  };
  const md=document.getElementById('memoDel');
  if(md)md.onclick=()=>{
    if(S.memo)delete S.memo[key(dt)];
    save();const _md=document.getElementById('memoText'); if(_md)try{_md.value='';}catch(e){} renderCal();renderHomeMemo();toast('메모를 지웠어요'); /* 261220-S2112C */
  };

}
/* @@SH-SLICE-END@@ */
/* 261220-1847C */
