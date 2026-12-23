/* --- 원문 6296-6588행: 공용 유틸·ICS 내보내기·식단·탭 전환 --- */
/* 261220-S2131D: 설정 칸이 하나라도 없으면 전체가 죽지 않게 */
function _cmEl(id){try{return document.getElementById(id);}catch(e){return null;}}
function _cmVal(id){const e=_cmEl(id);return e&&e.value!=null?String(e.value):'';}
function _cmSetVal(id,v){const e=_cmEl(id);if(e)e.value=v;}
function esc(t){return String(t==null?'':t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;')}
function copyText(txt,msg){
  const done=()=>toast(msg||'복사했어요');
  if(navigator.clipboard&&navigator.clipboard.writeText){
    navigator.clipboard.writeText(txt).then(done).catch(()=>fallback());
  }else fallback();
  function fallback(){
    if(!document.body){toast('복사가 안 됐어요. 길게 눌러 복사해 주세요');return;}
    const ta=document.createElement('textarea');ta.value=txt;ta.style.position='fixed';ta.style.opacity='0';
    document.body.appendChild(ta);try{ta.select();}catch(e){}
    try{document.execCommand('copy');done()}catch(e){toast('복사가 안 됐어요. 길게 눌러 복사해 주세요')}
    try{document.body.removeChild(ta);}catch(e){}
  }
}
function exportICS(){
  const pad=n=>String(n).padStart(2,'0');
  const dtStr=(dt,mins)=>{
    let d=new Date(dt);
    while(mins>=1440){d=addD(d,1);mins-=1440}
    return d.getFullYear()+pad(d.getMonth()+1)+pad(d.getDate())+'T'+pad(Math.floor(mins/60))+pad(mins%60)+'00';
  };
  const L=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//keyring//shift//KO','CALSCALE:GREGORIAN','METHOD:PUBLISH',
    'X-WR-CALNAME:교번표('+(officeLabel(S.office))+')','X-WR-TIMEZONE:Asia/Seoul',
    'BEGIN:VTIMEZONE','TZID:Asia/Seoul','BEGIN:STANDARD','DTSTART:19700101T000000',
    'TZOFFSETFROM:+0900','TZOFFSETTO:+0900','TZNAME:KST','END:STANDARD','END:VTIMEZONE'];
  // 알람: 근무별로 출근 몇 분 전에 울릴지 (분). 0 이면 알람 없음
  const LEAD=S.alarmLead===undefined?60:S.alarmLead;
  const ALARM_TXT={0:'끔',30:'30분 전',60:'1시간 전',90:'1시간 30분 전',120:'2시간 전'};
  let dt=D(key(new Date()));const end=addD(dt,730);
  while(dt<=end){
    const e=entry(dt),sp=span(e),k=key(dt).replace(/-/g,'');
    if(sp){
      L.push('BEGIN:VEVENT','UID:sh-'+k+'@keyring','DTSTAMP:20261215T000000Z',
        'DTSTART;TZID=Asia/Seoul:'+dtStr(dt,sp[0]),'DTEND;TZID=Asia/Seoul:'+dtStr(dt,sp[1]),
        'SUMMARY:'+shiftName(e),'DESCRIPTION:근무 '+(e.n||'')+'번'+(e.ov?' (변경)':'')+' / 출근 '+fmtHM(sp[0]),'TRANSP:OPAQUE');
      if(LEAD>0){
        L.push('BEGIN:VALARM','TRIGGER:-PT'+LEAD+'M','ACTION:DISPLAY',
          'DESCRIPTION:'+shiftName(e)+' 출근 '+ALARM_TXT[LEAD]+'예요','END:VALARM');
      }
      L.push('END:VEVENT');
    }else{
      L.push('BEGIN:VEVENT','UID:sh-'+k+'a@keyring','DTSTAMP:20261215T000000Z',
        'DTSTART;VALUE=DATE:'+k,'DTEND;VALUE=DATE:'+key(addD(dt,1)).replace(/-/g,''),
        'SUMMARY:'+shiftName(e),'TRANSP:TRANSPARENT','END:VEVENT');
    }
    dt=addD(dt,1);
  }
  L.push('END:VCALENDAR');
  const blob=new Blob([L.join('\r\n')],{type:'text/calendar;charset=utf-8'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download='교번표_'+(officeLabel(S.office))+'_'+key(new Date())+'.ics';
  document.body.appendChild(a);a.click();document.body.removeChild(a);
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  toast('캘린더 파일을 내려받았어요');
}


/* ── 식단 탭 ─────────────────────────────── */
let mlMon = null; let mlOfficeView=null; /* 식사 탭 사업소는 보기 전용, 소속 설정과 분리 */   // 이번 주 월요일 Date
let mlCache = {};   // 'ds_office' -> items
let mlNote = '';     // 261219-916: 서버가 붙인 안내(최근 저장본 대체 등)
let mlPastOpen = false;   // 이번 주에서 지난 식단을 펼쳤는지
const mlItems=v=>(Array.isArray(v)?v:[]).filter(x=>x&&typeof x==='object');
let mlAnchorDay = null;   // 261218-37: 날짜 앵커 — 날이 바뀌면 오늘이 있는 주로 다시 고정
function mlKey(d){return key(d);}
function mlCurMon(){const t=new Date();t.setHours(0,0,0,0);return addD(t,-(t.getDay()===0?6:t.getDay()-1));}
async function mlLoadWeek(){
  const _ad=key(new Date());
  if(!mlMon || mlAnchorDay!==_ad){
    mlMon = mlCurMon();
    mlPastOpen = false;
  }
  mlAnchorDay=_ad;
  /* 261221-S1140A: 사업소값 앞뒤 공백·대문자는 떼고 맞춰 식단을 찾는다 */
  const off = mlOfficeView||((typeof S!=='undefined'&&S&&typeof S.office==='string'&&S.office.trim().toLowerCase()==='hopo') ? 'hopo':'gwangan');
  document.querySelectorAll('#mlOffice button').forEach(b=>b.classList.toggle('on', b.dataset.o===off));
  const lbl=document.getElementById('mlWeek');
  if(lbl){const _sun=addD(mlMon,6);const _f=d=>(d.getMonth()+1)+'월 '+d.getDate()+'일('+WD[d.getDay()]+')';lbl.textContent=mlMon.getFullYear()+'년 '+_f(mlMon)+' ~ '+_f(_sun);}
  const TIME = off==='hopo'
    ? '조식 07:30~10:00 · 중식 12:00~15:00 · 석식 17:15~20:00'
    : '중식 11:30~14:30 · 석식 16:30~19:30';
  const tm=document.getElementById('mlTime');
  if(tm) tm.textContent = TIME;
  const box=document.getElementById('mlList');
  if(box) box.innerHTML='<div class="hint" style="padding:8px 0">불러오는 중…</div>';
  const ds = mlKey(mlMon);
  const ck = ds+'_'+off;
  const storeKey='shift-meals-'+ck;
  const saved=()=>{try{const v=mlItems(JSON.parse(localStorage.getItem(storeKey)||'null'));return v.length?v:null;}catch(_){return null;}};
  try{
    if(!mlCache[ck]){
      const r = await fetch('/shift-app/api/meals?ds='+ds+'&office='+off);
      const j = await r.json();
      if(!j||typeof j!=='object'||!j.ok) throw (j&&typeof j==='object'?j:{why:'식단을 불러오지 못했어요.'});
      const items=mlItems(j.items);
      if(items.length){ mlCache[ck]=items; try{localStorage.setItem(storeKey,JSON.stringify(items));}catch(_){} }
      else mlCache[ck]=saved()||[];
      if(j.note){ mlNote=j.note; } else { mlNote=''; }
    }
    mlRender(off);
  }catch(e){
    const v=saved();
    if(v){ mlCache[ck]=v; mlRender(off); }
    else if(box){
      /* 261219-916: 원본 미등록·키 오류로 실패해도 이유와 다시 시도 버튼을 보여 준다 */
      const why=(e&&typeof e==='object'&&e.why)?e.why:'식단을 불러오지 못했어요. 이 주 식단이 아직 등록되지 않았거나 연결이 잠시 끊겼을 수 있어요.';
      box.innerHTML='<div class="hint" style="padding:8px 0;line-height:1.5">'+esc(why)
        +'</div><div class="btnrow" style="margin-top:8px"><button class="btn" id="mlRetry" style="width:100%;font-size:12.5px">다시 시도</button></div>';
      const rb=document.getElementById('mlRetry');
      if(rb) rb.onclick=function(){ try{delete mlCache[ck];}catch(_){}; mlLoad(); };
    }
  }
}
function mlDayCard(d,rows,isT,isPast){
  rows=mlItems(rows); if(!d||typeof d.getMonth!=='function'||isNaN(d.getTime())) return '';
  let h='<div class="mlday'+(isT?' today':'')+(isPast?' past':'')+'"><div class="mdh">'
    +String(d.getMonth()+1)+'월 '+String(d.getDate()).padStart(2,'0')+'일 ('+WD[d.getDay()]+')'
    +(isT?'<span class="mtod">오늘</span>':'')+'</div>';
  if(rows.length){
    ['중식','석식','조식'].forEach(t=>{
      const r=rows.find(x=>x&&x.t===t);
      if(!r)return;
      h+='<div class="mrow2"><span class="mtt">'+t+'</span><span class="mmm">'+esc(r.m)+'</span></div>';
    });
  }else{
    h+='<div class="none">식단 정보가 없어요</div>';
  }
  return h+'</div>';
}
function mlPastLabel(n,open){return '지난 식단 '+n+'일 '+(open?'접기':'보기')+'<span class="arw">▾</span>';}
/* 이번 주만: 오늘(없으면 오늘 이후)을 맨 위, 지난 요일은 맨 아래 접기. 다른 주는 월~일 그대로. */
function mlRender(off){
  const box=document.getElementById('mlList'); if(!box)return;
  const items=mlItems(mlCache[mlKey(mlMon)+'_'+off]);
  if(!items.length){
    box.innerHTML='<div class="hint" style="padding:10px 0">이 주는 식단이 아직 안 올라왔어요.</div>';
    return;
  }
  const t=new Date(); t.setHours(0,0,0,0);
  const tod=mlKey(t);
  const curW = mlKey(mlMon)===mlKey(mlCurMon());
  const ti = t.getDay()===0?6:t.getDay()-1;   // 월=0 … 일=6
  let order=[], past=[];
  if(curW){
    for(let i=ti;i<7;i++) order.push(i);
    for(let i=0;i<ti;i++) past.push(i);
  }else{
    for(let i=0;i<7;i++) order.push(i);
  }
  const rowsOf=i=>{const dd=mlKey(addD(mlMon,i)).replace(/-/g,'');return items.filter(x=>x&&String(x.d)===dd);};
  let html='';
  order.forEach(i=>{const d=addD(mlMon,i);html+=mlDayCard(d,rowsOf(i),mlKey(d)===tod,false);});
  if(past.length){
    html+='<div class="mlfold'+(mlPastOpen?' open':'')+'" id="mlFold">'
      +'<button type="button" aria-expanded="'+(mlPastOpen?'true':'false')+'" aria-controls="mlPastList"'
      +' data-n="'+past.length+'" onclick="mlTogglePast()">'+mlPastLabel(past.length,mlPastOpen)+'</button>'
      +'<div class="mlpast" id="mlPastList"'+(mlPastOpen?'':' hidden')+'>'
      +past.map(i=>{const d=addD(mlMon,i);return mlDayCard(d,rowsOf(i),false,true);}).join('')
      +'</div></div>';
  }
  box.innerHTML=html;
}
function mlTogglePast(){
  const f=document.getElementById('mlFold'); if(!f)return;
  mlPastOpen=!mlPastOpen;
  const list=document.getElementById('mlPastList');
  const btn=f.querySelector('button');
  f.classList.toggle('open',mlPastOpen);
  if(list) list.hidden=!mlPastOpen;
  if(btn){
    const _mn=btn.dataset.n; const n=(typeof _mn==='string'&&/^\d+$/.test(_mn.trim()))?Number(_mn.trim()):0; /* 261221-1720B 지난 식단 일수 글자섞임·음수가 엉뚱한 일수로 보임 방지 */
    btn.setAttribute('aria-expanded',mlPastOpen?'true':'false');
    btn.innerHTML=mlPastLabel(n,mlPastOpen);
  }
}
(function initMeal(){
  const prev=document.getElementById('mlPrev'), next=document.getElementById('mlNext');
  if(!prev)return;
  prev.onclick=()=>{mlMon=addD(mlMon,-7);mlPastOpen=false;mlLoadWeek();};
  next.onclick=()=>{mlMon=addD(mlMon,7);mlPastOpen=false;mlLoadWeek();};
  document.querySelectorAll('#mlOffice button').forEach(b=>b.onclick=()=>{
    if(b.dataset.o!=='gwangan'&&b.dataset.o!=='hopo')return;
    mlOfficeView=b.dataset.o; /* 보기만 바꾸고 소속(S.office)은 건드리지 않는다 */
    mlLoadWeek();
  });
})();

function goPane(p){
const _parent={change:'cal',mate:'cal',alldia:'cal',emg:'set'}[p]||p; /* 261222-SHIFT-DIA1: 더보기 첫 화면은 설정 */document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('on',b.dataset.p===_parent));document.querySelectorAll('.subnav button').forEach(b=>b.classList.toggle('on',b.dataset.sub===p));
  const _dir=window._paneDir||0;window._paneDir=0;
  document.querySelectorAll('.pane').forEach(x=>{
    const on=x.id==='pane-'+p;
    x.classList.toggle('on',on);
    x.classList.remove('slide-l','slide-r');
    if(on&&_dir){void x.offsetWidth;x.classList.add(_dir>0?'slide-l':'slide-r');}
  });
  const _run=()=>{
    if(p==='change'&&typeof refreshChange==='function')refreshChange();
    if(p==='team'&&typeof renderTeam==='function')renderTeam();
    if(p==='set'){
      if(typeof renderSet==='function')renderSet();
      if(typeof bindCommuteSet==='function')bindCommuteSet();
      if(typeof renderCommuteSet==='function')renderCommuteSet();
      if(typeof renderPlaceCfg==='function')renderPlaceCfg();
      if(typeof bindPlaceCfg==='function')bindPlaceCfg();
      if(typeof renderTimeCfg==='function')renderTimeCfg();
      if(typeof bindTimeCfg==='function')bindTimeCfg();
      if(typeof renderHolCfg==='function')renderHolCfg();
      if(typeof bindHolCfg==='function')bindHolCfg();
      if(typeof renderPayOpts==='function')renderPayOpts();
      if(typeof renderLeaveOpts==='function')renderLeaveOpts();
    }
    if(p==='stat'){
      if(typeof window.__initStatLazy==='function')window.__initStatLazy();
      if(typeof renderStat==='function')renderStat();
      try{if(typeof ssNightProb==='function')ssNightProb();if(typeof eduDays==='function')eduDays();if(typeof nowMates==='function')nowMates();if(typeof renderYear==='function')renderYear();if(typeof renderLeave==='function')renderLeave();if(typeof renderLeaveYear==='function')renderLeaveYear();}catch(e){}
    }
    if(p==='mate'){if(typeof renderMate==='function')renderMate();if(typeof renderMeetSeg==='function')renderMeetSeg();}
    if(p==='alldia'&&typeof renderAllDia==='function')renderAllDia();
    if(p==='meal'&&typeof mlLoadWeek==='function')mlLoadWeek();
    if(p==='line2'&&typeof line2Load==='function')line2Load();
    if(p==='emg'&&typeof loadManual==='function')loadManual().then(()=>{renderEmg();renderFaultSys();renderFaultList();});
  };
  if(window.ShiftLazy&&typeof ShiftLazy.ensureForPane==='function'){
    ShiftLazy.ensureForPane(p).then(_run).catch(()=>{});
  }else{
    _run();
  }
  const _main=document.querySelector('main');if(_main)_main.scrollTop=0;
}
// 탭 전환은 화면 그리기보다 먼저 연결한다. 그리다 오류가 나도 탭은 바뀌어야 한다.
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>goPane(b.dataset.p));

/* ── 261217-108: 역·장소 기준 설정 화면 ── */
function applyStnLabels(){document.querySelectorAll('[data-stn-label]').forEach(el=>{el.textContent=stnLabel(el.dataset.stnLabel);});}
function renderPlaceCfg(){applyStnLabels();
  const g=id=>document.getElementById(id);
  if(!g('stnLabGwangan'))return;
  _cmSetVal('stnLabGwangan',stnLabel('gwangan'));
  _cmSetVal('stnLabHopo',stnLabel('hopo'));
  _cmSetVal('stnLabJangsan',stnLabel('jangsan'));
  _cmSetVal('stnLabYangsan',stnLabel('yangsan'));
  const sel=g('placeDefFrom');
  if(sel&&sel.options&&!sel.options.length)sel.innerHTML=metroStations().map(st=>'<option value="'+st+'">'+st+'역</option>').join('');
  if(sel)sel.value=PLACE_CFG.defFrom;
  _cmSetVal('placeWxLat',PLACE_CFG.wxLat);
  _cmSetVal('placeWxLon',PLACE_CFG.wxLon);
}
function bindPlaceCfg(){
  const btn=document.getElementById('btnPlaceCfgSave'); if(!btn||btn.dataset.bound)return;
  btn.dataset.bound='1';
  btn.onclick=()=>{
    const v=id=>_cmVal(id);
    savePlaceCfg({
      placeNames:{gwangan:v('stnLabGwangan').trim()||STN_LABEL.gwangan,hopo:v('stnLabHopo').trim()||STN_LABEL.hopo,
                  jangsan:v('stnLabJangsan').trim()||STN_LABEL.jangsan,yangsan:v('stnLabYangsan').trim()||STN_LABEL.yangsan},
      defFrom:v('placeDefFrom')||PLACE_DEFAULTS.defFrom,
      wxLat:Number(v('placeWxLat'))||PLACE_DEFAULTS.wxLat,
      wxLon:Number(v('placeWxLon'))||PLACE_DEFAULTS.wxLon});
    /* 261222 muse4: 기본 출발역(defFrom) 변경 시 출퇴근 출발역도 연동해 환승역·도착역 경로가 따라 바뀐다 */
    if(typeof S!=='undefined'&&S){S.commute=Object.assign({},(S.commute&&typeof S.commute==='object'&&!Array.isArray(S.commute))?S.commute:{},{from:PLACE_CFG.defFrom});save();}
    renderPlaceCfg(); renderCommuteSet(); renderSet(); renderHero(); renderCal(); renderTeam(); renderMate();
    const n=document.getElementById('placeCfgNote'); if(n)n.textContent='저장했어요. 화면의 역 이름과 기준값에 바로 반영돼요.';
    toast('역·장소 기준을 저장했어요');
  };
  const rb=document.getElementById('btnPlaceCfgReset');
  if(rb)rb.onclick=()=>{ try{localStorage.removeItem('shiftApp.placeCfg')}catch(e){} PLACE_CFG=Object.assign({},PLACE_DEFAULTS); if(typeof S!=='undefined'&&S){S.commute=Object.assign({},(S.commute&&typeof S.commute==='object'&&!Array.isArray(S.commute))?S.commute:{},{from:PLACE_DEFAULTS.defFrom});save();} renderPlaceCfg(); renderCommuteSet(); renderSet(); renderHero(); renderCal(); renderTeam(); renderMate(); toast('기본값으로 되돌렸어요'); };
}

/* ── 261217-109: 시간 기준 설정 · 공휴일 자료 ── */
function renderTimeCfg(){
  const g=id=>document.getElementById(id);
  if(!g('cfgTransferMin'))return;
  _cmSetVal('cfgTransferMin',transferMin());
  _cmSetVal('cfgEndEarly',endEarlyMin());
  _cmSetVal('cfgMealGapShort',mealGapShort());
}
function bindTimeCfg(){
  const btn=document.getElementById('btnTimeCfgSave'); if(!btn||btn.dataset.bound)return;
  btn.dataset.bound='1';
  btn.onclick=()=>{
    const v=id=>{const s=_cmVal(id).trim();return s===''?NaN:Number(s);};
    savePlaceCfg({transferMin:isFinite(v('cfgTransferMin'))?Math.max(0,v('cfgTransferMin')):PLACE_DEFAULTS.transferMin,
                  endEarlyMin:isFinite(v('cfgEndEarly'))?Math.max(0,v('cfgEndEarly')):PLACE_DEFAULTS.endEarlyMin,
                  mealGapShort:isFinite(v('cfgMealGapShort'))?Math.max(0,v('cfgMealGapShort')):PLACE_DEFAULTS.mealGapShort});
    renderTimeCfg(); renderSet(); renderHero(); renderCal(); try{renderCommuteSet();}catch(e){}
    const n=document.getElementById('timeCfgNote'); if(n)n.textContent='저장했어요. 환승 '+transferMin()+'분 · 퇴근 준비 '+endEarlyMin()+'분 · 식사 짧은 창 '+mealGapShort()+'분으로 계산해요.';
    toast('시간 기준을 저장했어요');
  };
}
function renderHolCfg(){
  const el=document.getElementById('holYears'); if(!el)return;
  el.textContent=holYears().join(', ')||'없음';
}
function bindHolCfg(){
  const btn=document.getElementById('btnHolSave'); if(!btn||btn.dataset.bound)return;
  btn.dataset.bound='1';
  btn.onclick=()=>{
    const y=Number(_cmVal('holYearIn'));
    const raw=_cmVal('holDatesIn');
    const n=document.getElementById('holCfgNote');
    if(!y||y<2000||y>2100){if(n)n.textContent='연도를 4자리로 넣어 주세요.';return;}
    const obj={}; let bad=[];
    raw.split(',').map(x=>x.trim()).filter(Boolean).forEach(d=>{
      if(/^\d{4}-\d{2}-\d{2}$/.test(d)&&d.slice(0,4)===String(y))obj[d]=1; else bad.push(d);
    });
    if(!Object.keys(obj).length){if(n)n.textContent='날짜 형식(YYYY-MM-DD)이 맞지 않거나 해가 다릅니다.';return;}
    saveHolidayYear(y,obj); renderHolCfg(); renderCal();
    if(n)n.textContent=y+'년 공휴일 '+Object.keys(obj).length+'일 저장'+(bad.length?' · 무시한 항목: '+bad.join(', '):'');
    toast(y+'년 공휴일을 저장했어요');
  };
}

function goChange(dt){
  goPane('change');
  const k=key(dt),sel=_cmEl('ovDate');
  if(sel&&sel.options&&[...sel.options].some(o=>o.value===k))sel.value=k;
  updateOvPreview();
}
function goSwap(dt){ goChange(dt); }


/* @@SH-SLICE-END@@ */
