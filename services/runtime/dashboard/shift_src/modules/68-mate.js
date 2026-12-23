/* --- 원문 2742-3232행: 동료·요약 --- */
/* 내 교번 패턴 설정 */
/* 261220-1903C: 설정 칸이 없어도 주기 연결이 죽지 않게 */
function _mtEl(id){try{return document.getElementById(id);}catch(e){return null;}}
function _mtObj(x){return (x&&typeof x==='object'&&!Array.isArray(x))?x:null;}
function _mtTimeMin(t){const m=/^(\d{1,2}):(\d{2})$/.exec(String(t==null?'':t).trim());if(!m)return null;const h=Number(m[1]),mi=Number(m[2]);return (h<=29&&mi<=59)?h*60+mi:null;}
function _mtFmt(min){if(!isFinite(min))return '--:--';const r=((Math.round(min)%1440)+1440)%1440;return String(Math.floor(r/60)).padStart(2,'0')+':'+String(r%60).padStart(2,'0');}
function _mtNum(x,d){/* 261221-S1174A: 참값·배열·16진수 문자열은 분으로 보지 않는다 */const n=(typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN);return isFinite(n)?Math.min(600,Math.max(0,n)):(d||0);}
function bindPattern(){
  const btn=document.getElementById('btnPatApply');
  if(!btn||btn.dataset.bound)return;
  btn.dataset.bound=1;
  const dEl=_mtEl('patDate');
  if(dEl&&!dEl.value)dEl.value=key(new Date());
  /* 261222: 체크박스 토글 새로고침 금지(사용자 신고) — 저장 후 그 자리에서 반영 */
  ['uiCalTime','uiCalMemo','uiFirstCal','uiFlipTabs'].forEach(id=>{
    const el=_mtEl(id);
    if(!el)return;
    const _def=(id==='uiCalTime'||id==='uiCalMemo');
    el.checked=(S.ui&&typeof S.ui[id]==='boolean')?S.ui[id]:_def;
    el.onchange=()=>{
      S.ui=S.ui||{};S.ui[id]=el.checked;save();
      try{
        if(id==='uiCalTime'||id==='uiCalMemo'){if(typeof renderCal==='function')renderCal();}
        else if(id==='uiFlipTabs'){
          const nav=document.querySelector('nav.tabs')||document.querySelector('.tabs');
          if(nav){[...nav.children].reverse().forEach(c=>nav.appendChild(c));}
        }
        else if(id==='uiFirstCal'&&typeof toast==='function'){
          toast(el.checked?'다음에 열 때 달력으로 시작해요':'다음에 열 때 홈으로 시작해요');
        }
      }catch(e){}
    };
  });
  const _guide=_mtEl('btnGuide');
  if(_guide)_guide.onclick=()=>{
    const g=_mtEl('guideBox');if(!g)return;
    g.style.display=g.style.display==='none'?'block':'none';
  };
  btn.onclick=()=>{
    const note=_mtEl('patNote');
    const _kindEl=_mtEl('patKind'),_numEl=_mtEl('patNum');
    if(!dEl||!_kindEl||!_mtObj(typeof S!=='undefined'?S:null)){if(note)note.textContent='설정 칸을 찾지 못했어요.';return;}
    const dt=D(dEl.value), kind=_kindEl.value;
    const _numRaw=_numEl?_numEl.value:''; const num=(typeof _numRaw==='string'&&/^\d+$/.test(_numRaw.trim()))?Number(_numRaw.trim()):((typeof _numRaw==='string'&&_numRaw.trim()==='')?null:NaN); if(Number.isNaN(num)){if(note)note.textContent='패턴에서 그 근무를 찾지 못했어요. 종류와 번호를 확인해 주세요.';return;} /* 261221-1738B 패턴 근무번호 16진·지수·소수가 엉뚱한 근무로 패턴 맞춤 방지 */
    const arr=(typeof PAT!=='undefined'&&_mtObj(PAT)&&Array.isArray(PAT[S.office]))?PAT[S.office]:[];
    const diff=daysBetween(D(START),dt);
    let best=-1;
    for(let i=0;i<arr.length;i++){
      if(!Array.isArray(arr[i]))continue;
      const [t,n]=arr[i];
      if(t===kind&&(!num||Number(n)===num)){best=i;break;}
    }
    if(best<0){if(note)note.textContent='패턴에서 그 근무를 찾지 못했어요. 종류와 번호를 확인해 주세요.';return;}
    S.patOffset=((best-diff)%arr.length+arr.length)%arr.length;S.patOffice=S.office;S.patSet=true;
    save();
    const e=baseEntry(dt);
    if(note)note.textContent='달력에 넣었어요. '+dEl.value+' 근무는 '+shiftName(e)+'로 맞춰졌어요. 홈과 달력이 이 패턴으로 다시 계산됩니다.';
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
  const note=_mtEl('linkNote');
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
    if(note)note.textContent='앞으로 90일 근무 달력 파일을 내려받았어요. 구글 캘린더나 휴대전화 달력에 가져오면 됩니다.';
  };
  /* 261220-S2152D: 복사 실패를 성공으로 숨기지 않는다 */
  const _copyText=(txt,okMsg)=>{
    const fail=()=>{if(note)note.textContent='복사하지 못했어요. 길게 눌러 직접 복사해 주세요.';};
    try{
      if(!navigator.clipboard||!navigator.clipboard.writeText){fail();return;}
      Promise.resolve(navigator.clipboard.writeText(txt)).then(()=>{if(note)note.textContent=okMsg;}).catch(fail);
    }catch(e){fail();}
  };
  const _btnWidget=_mtEl('btnWidget');
  if(_btnWidget) _btnWidget.onclick=()=>{
    const url=location.origin+location.pathname+'?widget=1';
    _copyText(url,'히어로보드 주소를 복사했어요. 웹 위젯 앱에 붙여 넣으면 오늘 근무만 크게 보여요.');
  };
  const _btnAlarmCopy=_mtEl('btnAlarmCopy');
  if(_btnAlarmCopy) _btnAlarmCopy.onclick=()=>{
    const d=new Date(),e=entry(d);
    const t=diaTimes(e);
    const txt=t?('출근 '+t.s+' · 퇴근 '+t.e+' · 집에서 나갈 시각은 홈 카드 기준'):'오늘은 출근이 없어요';
    _copyText(txt,'알람 시각을 복사했어요. '+txt);
  };
  const _btnNotify=_mtEl('btnNotify');
  if(_btnNotify) _btnNotify.onclick=()=>{
    try{
      if('Notification' in window)Promise.resolve(Notification.requestPermission()).then(p=>{
        if(note)note.textContent=p==='granted'?'알림을 허용했어요. 앱이 열려 있을 때 알람이 와요.':'알림이 허용되지 않았어요.';
      }).catch(()=>{if(note)note.textContent='알림 권한을 확인하지 못했어요.';});
      else if(note)note.textContent='이 브라우저는 알림을 지원하지 않아요.';
    }catch(e){if(note)note.textContent='알림 권한을 확인하지 못했어요.';}
  };
}
setInterval(bindLinks,1500);
/* 위젯 모드: 달력 */
const _widgetMode=(()=>{try{return new URLSearchParams(location.search).get('widget')}catch(e){return null}})(); /* 261221-S1160A 위젯 주소값 정확히 cal/1만, 시간표 무변경 */
if(_widgetMode==='cal'){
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
if(_widgetMode==='1'){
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
  const _s=_mtObj(typeof S!=='undefined'?S:null)||{};
  const raw=(_mtObj(_s.ui)&&typeof _s.ui.preset==='string'&&_s.ui.preset)||'claude';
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
  const isSepia=(root.getAttribute('data-theme')==='sepia');
  const sepiaPreset={'--bg':'#efe5d1','--bg-soft':'#e7dbc1','--card':'#f8f1e3','--line':'#d9cbb0','--ink':'#2e2418','--ink-2':'#5b4c37','--ink-3':'#7d6d56','--accent':'#6b4423'};
  const isDark=(root.getAttribute('data-theme')==='dark'||p==='dark');
  if(isDark){
    root.setAttribute('data-theme','dark');
    Object.entries(presets.dark).forEach(([k,v])=>root.style.setProperty(k,v));
  }else{
    Object.entries(isSepia?sepiaPreset:(presets[p]||presets.claude)).forEach(([k,v])=>root.style.setProperty(k,v));
  }
  root.setAttribute('data-sh-design',p);  /* 261217-114: 공용 app-design.js 의 data-design 과 충돌 회피 */
  document.querySelectorAll('[data-theme-preset]').forEach(b=>{
    b.classList.toggle('on', b.dataset.themePreset===p);
  });
  if(_mtObj(_s.ui)&&typeof _s.ui.font==='string'&&_s.ui.font&&document.body)document.body.style.fontFamily=_s.ui.font+',sans-serif';
  const sc=(isFinite(Number(_mtObj(_s.ui)?_s.ui.scale:0))&&Number(_mtObj(_s.ui)?_s.ui.scale:0)>0)?Math.min(2,Math.max(0.5,Number(_s.ui.scale))):0.9;
  if(document.body)document.body.style.zoom=sc;
}
function bindCustom(){
  const btns=document.querySelectorAll('[data-theme-preset]');
  if(!btns.length||btns[0].dataset.bound)return;
  btns[0].dataset.bound=1;
  btns.forEach(b=>b.onclick=()=>{
    S.ui=S.ui||{};
    const p=b.dataset.themePreset;
    if(['claude','light','dark','glass','minimal'].indexOf(p)<0)return; /* 261221-2035C 정해진 디자인 아니면 깨진 디자인 저장 방지 */
    S.ui.preset=p;
    if(p==='dark')S.theme='dark';
    else if(S.theme==='dark')S.theme='light';
    save();
    if(typeof applyTheme==='function')applyTheme();
    else applyCustom();
    toast('디자인을 바꿨어요');
  });
  const fs=document.getElementById('fontSel'),ss=document.getElementById('scaleSel');
  if(fs){fs.value=(S.ui&&S.ui.font)||'';fs.onchange=()=>{if(['','Pretendard','Noto Sans KR','Gowun Dodum','Gowun Batang'].indexOf(fs.value)<0)return; /* 261221-2105B 정해진 글꼴 아니면 깨진 글꼴 저장 방지 */ S.ui=S.ui||{};S.ui.font=fs.value;save();applyCustom();};}
  if(ss){ss.value=String((S.ui&&S.ui.scale)||0.9);ss.onchange=()=>{const _v=(typeof ss.value==='string'&&/^\d+(\.\d+)?$/.test(ss.value.trim()))?Number(ss.value.trim()):NaN;if(!isFinite(_v)||_v<=0)return; /* 261221-1903B 배율 빈값·지수·16진이면 0 저장 방지 */ S.ui=S.ui||{};S.ui.scale=_v;save();applyCustom();};}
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
  /* 261221-S1148A: 테마버튼 표시·순환도 공백·대문자 테마값을 정규화해 applyTheme와 맞춘다 */
  const _thm=()=>{const r=(typeof S!=='undefined'&&S&&typeof S.theme==='string')?S.theme.trim().toLowerCase():'auto';return (r==='dark'||r==='light'||r==='auto')?r:'auto';};
  const label=()=>{const th=_thm();btn.textContent=th==='dark'?'☾':th==='light'?'☀':'◐';
    btn.title='화면 '+(th==='dark'?'어둡게':th==='light'?'밝게':'자동');};
  label();
  btn.onclick=()=>{const th=_thm();
    S.theme=th==='auto'?'light':th==='light'?'dark':'auto';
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
  const walk=_mtNum((typeof WALK_MIN==='function'?WALK_MIN():15),15)+_mtNum(ex,0);
  const hhmmOf=bujeon=>{const b=_mtTimeMin(bujeon);return b==null?'--:--':_mtFmt(b-walk);};
  const addMin=(t,n)=>{const b=_mtTimeMin(t);return b==null?'--:--':_mtFmt(b+_mtNum(Math.abs(n),0)*(n<0?-1:1));};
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
    const _toMin=t=>{const v=_mtTimeMin(t);return v==null?-1:v;};
    const _done=isToday&&_ready&&_nowMin>=_toMin(_ready);
    const _commuteInner=_sheet
      ? routeTableBtn(dt,e,{noGo:true})
      : (_done
        ? commuteDoneHTML(dt,_nowMin<_toMin(_rc.end)?_ready:'')+routeTableBtn(dt,e)
        : liveCountHTML(dt,_ready,'열차 탈 수 있는 시각까지','수고하셨어요')+routeTableBtn(dt,e));
    /* 261222-SHIFT-DIA1: 휴무 날 상세에서는 출퇴근·오늘 근무를 빼고 알람·날씨만 접어 둔다 */
    if(_sheet&&(e.t==='off'||e.t==='d2')){
      return _guide+h+'</div></div>'
        +foldSec('알람과 이번 주',alarmBtnHTML()+weekSummaryHTML()+monthSummaryHTML()+swapFinderHTML()+mateDirHTML(dt,e),false)
        +foldSec('날씨',umbrellaHTML(dt)+wxPlaceHTML(dt),false);
    }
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
  if(!commuteTimetableOK(cfg)){ /* 261222 출발역이 부전이 아니면 환승·도착 경로 재계산 */
    const stt2=ST[String(num)]||'';
    const c2=commuteRows(num,dt);
    const night2=(e.t==='night');
    const exUse=(cfg.mode==='car')?0:ex;
    const total=_mtNum(cfg.walk,0)+_mtNum(exUse,0)+_mtNum(cfg.ride,0)+_mtNum(cfg.buf,0);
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
            const lv=addMin(stt2,-(_mtNum(cfg.walk,0)+_mtNum(exUse,0)+_mtNum(cfg.ride,0)+_mtNum(b,0)));
            return '<div class="goc-step'+(nm==='보통'?' rec':'')+'"><span class="rq">'+nm+' · 여유 '+b+'분'+(nm==='보통'?' · 추천':'')+'</span><b>'+lv+'</b></div>';
          }).join('')+'</div>'):'')
      +foldSec('오늘 근무',todayWorkHTML(dt,e),true,statusColor(e.t))
    +foldSec('알람과 이번 주',alarmBtnHTML()+weekSummaryHTML()+monthSummaryHTML()+swapFinderHTML()+mateDirHTML(dt,e),false)
    +foldSec('날씨',umbrellaHTML(dt)+wxPlaceHTML(dt),true)+liveCountHTML(dt,leave,'집에서 나갈 시각까지')+routeTableBtn(dt,e)+'</div>';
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
      +'<div class="goc-sub">'+cfg.from+'역 '+rec.bujeon+' 출발 → 서면역 환승'+(rec.seomyeon?(' '+rec.seomyeon+' 도착 ·'):'')+' '+rec.board+' 출발 → '+stnLabel('gwangan')+'역 '+rec.gwangan+' 도착' /* 261222 출발역·환승역·도착역 이름 표기 */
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
    +foldSec('날씨',umbrellaHTML(dt)+wxPlaceHTML(dt),true)+liveCountHTML(dt,rec?hhmmOf(rec.bujeon):'','집에서 나갈 시각까지')+routeTableBtn(dt,e)+'</div>';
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
  const walk=_mtNum((typeof WALK_MIN==='function'?WALK_MIN():15),15)+_mtNum(ex,0);
  const addMin=(t,n)=>{const b=_mtTimeMin(t);return b==null?null:_mtFmt(b+_mtNum(Math.abs(n),0)*(n<0?-1:1));};
  const hhmmOf=bujeon=>{const b=_mtTimeMin(bujeon);return b==null?null:_mtFmt(b-walk);};
  if(_mtTimeMin(stt)==null)return null;
  const cfg=commuteCfg();
  const custom=!commuteTimetableOK(cfg); /* 261222 출발역 연동 */
  if(custom){
    const exUse=(cfg.mode==='car')?0:ex;
    const total=_mtNum(cfg.walk,0)+_mtNum(exUse,0)+_mtNum(cfg.ride,0)+_mtNum(cfg.buf,0);
    return {leave:addMin(stt,-total),buf:_mtNum(cfg.buf,0)};
  }
  const sub=subwayRows(num,dt)||[];
  if(sub.length){
    const rec=sub.find(o=>o.buf>=30)||sub[sub.length-1];
    const _lv=hhmmOf(rec.bujeon);return _lv?{leave:_lv,buf:_mtNum(rec.buf,0)}:null;
  }
  const exUse=(cfg.mode==='car')?0:ex;
  return {leave:addMin(stt,-(_mtNum(cfg.walk,0)+_mtNum(exUse,0)+_mtNum(cfg.ride,0)+_mtNum(cfg.buf,0))),buf:_mtNum(cfg.buf,0)};
}
/* 첫 식사 가능 시간: mealChanceHTML 과 같은 창·식사시간 계산 */
function sumFirstMeal(dt){
  const e=entry(dt);
  const legs=diaLegsNorm(dt,e); if(!Array.isArray(legs)||!legs.length)return null;
  const groups=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
  const num=(e.t==='day'||e.t==='night')?e.n:e.prevNight;
  const base=_mtTimeMin(ST[String(num)]||'00:00'); if(base==null)return null;
  const wins=[{fromOff:0,toOff:groups[0][0].off,stn:diaIsGyodae(groups[0][0].from)?groups[0][0].from:(officeLabel(S.office))}];
  for(let i=0;i<groups.length-1;i++){
    const last=groups[i][groups[i].length-1];
    wins.push({fromOff:last.off+(last.end-last.start+1440)%1440,toOff:groups[i+1][0].off,stn:diaWaitPlace(last.to,groups[i+1][0].from)});
  }
  const lastG=groups[groups.length-1],lastL=lastG[lastG.length-1];
  const lastEnd=lastL.off+(lastL.end-lastL.start+1440)%1440;
  const dtm=(typeof diaTimes==='function')?diaTimes(e):null;
  if(dtm&&dtm.e){
    const _em=_mtTimeMin(dtm.e);
    let endOff=(_em==null?base:_em)-base;if(endOff<lastEnd)endOff+=1440;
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
