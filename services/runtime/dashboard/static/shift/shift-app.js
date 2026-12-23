
let DATA=null;
/* 261220-1912B: 저장값·근무 항목 모양이 깨져도 달력이 죽지 않게 */
function _coreObj(x){return (x&&typeof x==='object'&&!Array.isArray(x))?x:null;}
function _coreArr(x){return Array.isArray(x)?x:[];}
const KIND={day:'주간',night:'야간',rest:'비번',off:'휴',standby:'S',d1:'대기1',d2:'휴'};

/* 6일 주기 자리로 배지를 만든다.
   야간 → 비번 → 휴1 → 휴2 → 주1 → 주2  (그 사이에 S·대기1이 끼기도 한다)
   앞 날과 같은 종류면 두 번째(주2·휴2), 아니면 첫 번째(주1·휴1). */
function isPdangDay(dt){
  try{
    const dow=dt.getDay(), isWk=(dow===0||dow===6||isHol(key(dt)));
    if(!isWk)return false;
    const arr=PAT[S.office]; if(!arr)return false;
    const diff=daysBetween(D(START),dt);
    const idx=((diff%arr.length)+arr.length)%arr.length;
    const raw=arr[idx];
    const e=baseEntry(dt);
    return !!(raw[0]==='day'&&raw[1]&&raw[1]>49&&e.t==='off');
  }catch(_){return false;}
}
function seqBadge(e, dt, getE){
  if(!_coreObj(e)||typeof e.t!=='string')return '?';
  if(!dt) return KIND[e.t]||'?';
  const g = getE || entry;
  if(e.t==='day'){
    let y; try{ y=g(addD(dt,-1)); }catch(_){ y=null; }
    return (y&&y.t==='day')?'주2':'주1';
  }
  if(e.t==='off'){
    let y; try{ y=g(addD(dt,-1)); }catch(_){ y=null; }
    try{ if(isPdangDay(dt)) return '퐁당휴'; }catch(_){}
    return (y&&y.t==='off')?'휴2':'휴1';
  }
  if(e.t==='night')return '야간';
  if(e.t==='rest')return '비번';
  if(e.t==='standby')return 'S';
  if(e.t==='d1')return '대기1';
  if(e.t==='d2')return '휴';
  return KIND[e.t]||'?';
}

/* ── 4조 순환 (원본 앱과 같은 식, 2026-10-01 기준) ──────── */
const REF_4SHIFT='2026-10-01';
function get4Shift(ds){
  const s=new Date(REF_4SHIFT+'T00:00:00');
  const t=new Date(ds+'T00:00:00');
  let diff=Math.round((t-s)/86400000);
  if(isNaN(diff))diff=0;
  const idx=((diff%4)+4)%4;
  const map=[{day:'D',night:'A'},{day:'C',night:'D'},{day:'B',night:'C'},{day:'A',night:'B'}];
  return map[idx];
}

const TEAMS=['A','B','C','D'];

/* ── 261217-108: 역·장소 표시명과 기준값은 이 표 하나에서 관리한다 ──
   내부 키(gwangan·hopo·jangsan·yangsan)와 화면 표시명을 나눈다.
   값을 바꾸면 이 표만 고치면 된다. (localStorage 'shiftApp.placeCfg' 로 덮어쓸 수 있다) */
const STN_LABEL={gwangan:'광안',hopo:'호포',jangsan:'장산',yangsan:'양산중앙역'};
function stnLabel(k){const pn=_coreObj(typeof PLACE_CFG!=='undefined'?PLACE_CFG:null)?_coreObj(PLACE_CFG.placeNames):null;return (pn&&pn[k])||STN_LABEL[k]||k;}
function officeLabel(o){return stnLabel(o==='hopo'?'hopo':'gwangan');}
/* 261222 소속 한곳 기준: 맨 위 문구는 S.office에서만 읽는다 */
function normOffice(o){return (typeof o==='string'&&o.trim().toLowerCase()==='hopo')?'hopo':'gwangan';}
function syncOfficeHeader(){try{const el=document.getElementById('hSub');if(!el)return;const t=officeLabel(S.office)+' · 주주야비휴휴';if(el.textContent!==t)el.textContent=t;}catch(e){}}
/* 사업소 변경은 이 길로만: 바꾼 기록(ov)은 사업소별로 따로 보관해 패턴이 섞이지 않게 한다 */
function setOffice(next){next=normOffice(next);const cur=normOffice(S.office);
  if(next!==cur){S.ovByOffice=S.ovByOffice||{};S.ovByOffice[cur]=S.ov||{};S.ov=S.ovByOffice[next]||{};S.office=next;}
  else S.office=cur;
  save();syncOfficeHeader();}
function dirLabel(k){return stnLabel(k)+'방향';}
const PLACE_DEFAULTS={
  /* 261217-108: 설정으로 뺀 장소 기준값 */
  defFrom:'부전',
  transferMin:5, endEarlyMin:15, mealGapShort:45,                 /* 261217-109: 환승 여유·퇴근 준비(기본값 유지) */                                  /* 출퇴근 기본 출발역 */
  wxLat:35.1688, wxLon:129.0585,                   /* 기본 날씨 좌표(부전역) */
  wxPlaces:{gwangan:[35.153,129.118],hopo:[35.310,129.010]},
  mealTimes:{hopo:[['조식',450,600],['중식',720,900],['석식',1035,1200]],
             gwangan:[['중식',690,870],['석식',990,1170]]}
};
let PLACE_CFG=Object.assign({},PLACE_DEFAULTS);
try{const _pc=JSON.parse(localStorage.getItem('shiftApp.placeCfg')||'{}');if(_coreObj(_pc))PLACE_CFG=Object.assign({},PLACE_DEFAULTS,_pc);}catch(e){}
function savePlaceCfg(o){PLACE_CFG=Object.assign({},PLACE_CFG,_coreObj(o)||{});try{localStorage.setItem('shiftApp.placeCfg',JSON.stringify(PLACE_CFG));}catch(e){}}
const LSKEY='shiftApp.v2';
const FONT_KEY='sh_app_font';
const FONT_OPTS=[
  {id:'pretendard',name:'프리텐다드 (기본)',stack:"'Pretendard',-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic',sans-serif"},
  {id:'noto-sans-kr',name:'Noto Sans KR',stack:"'Noto Sans KR',sans-serif"},
  {id:'gowun-dodum',name:'고운돋움',stack:"'Gowun Dodum',sans-serif"},
  {id:'gowun-batang',name:'고운바탕',stack:"'Gowun Batang',serif"},
  {id:'noto-serif-kr',name:'Noto Serif KR',stack:"'Noto Serif KR',serif"}
];
function fontCurrent(){try{const v=String(localStorage.getItem(FONT_KEY)||'').trim().toLowerCase();if(v&&FONT_OPTS.some(f=>f.id===v))return v}catch(e){}return 'pretendard'} /* 261221-S0128C */
function fontApply(id){
  const wid=String(id||fontCurrent()).trim().toLowerCase(); /* 261221-417 */
  const f=FONT_OPTS.find(x=>x.id===wid)||FONT_OPTS[0];
  document.documentElement.style.setProperty('--sh-app-font',f.stack);
  return f.id;
}

/* ── 카드 접기 ───────────────────────────────────────── */
function foldKey(){return 'fold_'+location.pathname;}
function loadFold(){try{return _coreObj(JSON.parse(localStorage.getItem(foldKey())||'{}'))||{}}catch(e){return {}}}
function saveFold(o){try{localStorage.setItem(foldKey(),JSON.stringify(o))}catch(e){}}
function initFolds(){
  const st=loadFold();
  document.querySelectorAll('.pane .card').forEach((card,ix)=>{
    const h=card.querySelector(':scope > h3');
    if(!h||h.querySelector('.fdt'))return;
    const id=(card.closest('.pane')?.id||'x')+'_'+(h.textContent.trim().slice(0,18)||ix);
    const b=document.createElement('span');
    b.className='fdt'; b.setAttribute('role','button'); b.setAttribute('aria-label','접기');
    h.appendChild(b);
    if(st[id])card.classList.add('folded');
    h.addEventListener('click',ev=>{
      ev.preventDefault();
      const now=card.classList.toggle('folded');
      const cur=loadFold(); if(now)cur[id]=1; else delete cur[id]; saveFold(cur);
    });
  });
}
function foldAll(on){
  const cur=loadFold();
  document.querySelectorAll('.pane .card').forEach(card=>{
    const h=card.querySelector(':scope > h3'); if(!h)return;
    const id=(card.closest('.pane')?.id||'x')+'_'+(h.textContent.trim().slice(0,18));
    card.classList.toggle('folded',on);
    if(on)cur[id]=1; else delete cur[id];
  });
  saveFold(cur);
}

// 2026-12-15: 접기 토글 리스너는 탭 전환과 무관하게 한 번만 등록한다.
document.addEventListener('click',e=>{const b=e.target.closest('.foldall button');if(!b)return;e.preventDefault();foldAll(b.dataset.fold==='1');});


/* 261216-262/263 화면 스타일 옵션 */
function uiCfg(){S.ui=Object.assign({style:'cream',badge:1,band:1,font:'m',gap:'m',tabSwipe:1},_coreObj(S.ui)||{});return S.ui;}
function applyUiStyle(){
  const u=uiCfg(),h=document.documentElement;
  h.dataset.uistyle=u.style;h.dataset.uibadge=u.badge?'on':'off';
  h.dataset.uiband=u.band?'on':'off';h.dataset.uifont=u.font;h.dataset.uigap=u.gap;
  const mark=(id,attr,val)=>{const b=document.getElementById(id);if(b)b.querySelectorAll('button').forEach(x=>x.classList.toggle('on',String(x.dataset[attr])===String(val)));};
  mark('styleSeg','uistyle',u.style);mark('uiBadgeSeg','v',u.badge);mark('uiBandSeg','v',u.band);
  mark('uiFontSeg','v',u.font);mark('uiGapSeg','v',u.gap);mark('uiTabSwipeSeg','v',u.tabSwipe);
}
function initUiStyle(){
  applyUiStyle();
  const bind=(id,fn)=>{const b=document.getElementById(id);if(!b)return;b.querySelectorAll('button').forEach(x=>{x.onclick=()=>{fn(x);save();applyUiStyle();};});};
  bind('styleSeg',x=>{uiCfg().style=x.dataset.uistyle;toast('화면 스타일을 바꿨어요');});
  const _seg01=x=>{const v=x&&x.dataset?x.dataset.v:'';return (v==='0'||v==='1')?Number(v):null;}; /* 261221-1912A 표시 선택 빈값·지수·16진이면 꺼짐 저장 방지 */
  bind('uiBadgeSeg',x=>{const v=_seg01(x);if(v!==null)uiCfg().badge=v;});
  bind('uiBandSeg',x=>{const v=_seg01(x);if(v!==null)uiCfg().band=v;});
  bind('uiFontSeg',x=>{const _v=String(x.dataset.v||'').trim();if(_v==='s'||_v==='m'||_v==='l')uiCfg().font=_v;}); /* 261221-2035A */
  bind('uiGapSeg',x=>{const _v=String(x.dataset.v||'').trim();if(_v==='s'||_v==='m'||_v==='l')uiCfg().gap=_v;}); /* 261221-2035A */
  bind('uiTabSwipeSeg',x=>{const v=_seg01(x);if(v===null)return;uiCfg().tabSwipe=v;toast(uiCfg().tabSwipe?'탭 스와이프를 켰어요':'탭 스와이프를 껐어요');});
}
function renderFontOpts(){
  const box=document.getElementById('fontOpts');if(!box)return;
  const cur=fontCurrent();
  box.innerHTML=FONT_OPTS.map(f=>
    '<button type="button" class="fontopt'+(f.id===cur?' on':'')+'" data-font="'+f.id+'" style="font-family:'+f.stack.replace(/"/g,"'")+'">'
    +'<span class="fs">가나다라마바사</span><span class="fs" style="font-size:13px;font-weight:500">교번표 미리보기</span>'
    +'<span class="fl" style="font-family:inherit">'+f.name+'</span></button>').join('');
  box.querySelectorAll('.fontopt').forEach(b=>{
    b.onclick=()=>{
      const id=b.dataset.font;
      fontApply(id);
      try{localStorage.setItem(FONT_KEY,String(id).trim().toLowerCase())}catch(e){}
      renderFontOpts();
      const nm=(FONT_OPTS.find(x=>x.id===id)||{}).name||'';
      toast(nm+' 글꼴로 바꿨어요');
    };
  });
}
const DEF_DDAYS=[];
const OLD_FIXED_DDAYS=['철도종합 신체검사|2028-06-24','철도종합 적성검사|2036-05-10','운전면허 유효기간|2036-12-21'];
const keepDday=x=>x&&!x.fixed&&!OLD_FIXED_DDAYS.includes(x.name+'|'+x.date);
const PAY_DEF_GRADE='7급',PAY_DEF_STEP=10,PAY_DEF_YEAR=2026; /* 급·호봉 기본값은 여기 한곳, 실제 값은 설정에서 선택해 저장 */
let S={ov:{},office:'gwangan',jo:'A',my:'',emp:'',memo:{},mates:[],recent:{},lvPresets:[],ddays:DEF_DDAYS.slice(),theme:'auto',ui:{style:'cream',badge:1,band:1,font:'m',gap:'m'},pay:{grade:PAY_DEF_GRADE,baseStep:PAY_DEF_STEP,baseYear:PAY_DEF_YEAR,base:0,hours:209}};
let ST={},STK=null,PAT={},START='2026-05-31',SERV_OV={},TR={};
let SUBWAY=null, COMMUTE=null;
const DIA_W={"1":{"spot":"양산중앙역","items":["회차선 이동 시 넘어짐 사고","PSD 사용 후 잠금 미준수","첫 열차 열차지연 시 관제보고 미준수"]},"2":{"spot":"양산중앙역","items":["회차선 이동 시 넘어짐 사고","PSD 사용 후 잠금 미준수"]},"3":{"spot":"양산중앙역","items":["회차선 이동 시 넘어짐 사고","PSD 사용 후 잠금 미준수"]},"4":{"spot":"양산중앙역","items":["마지막 열차 승객 미환승(서면, 덕천)","회차선 이동 시 넘어짐 사고","PSD 사용 후 잠금 미준수"]},"5":{"spot":"구명·서면","items":["회송 시 구명역 무정차 통과","첫 열차 승객 미환승(서면)"]},"6":{"spot":"호포·양산중앙역","items":["호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수","양산중앙역 상선 운전실 교환 후 출입문 열림 재취급 미준수"]},"7":{"spot":"호포·양산중앙역","items":["호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수","양산중앙역 상선 운전실 교환 후 출입문 열림 재취급 미준수"]},"8":{"spot":"호포·양산중앙역","items":["호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수","양산중앙역 상선 운전실 교환 후 출입문 열림 재취급 미준수"]},"9":{"spot":"광안·호포","items":["시각표 확인 미흡으로 결승(광안)","호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"10":{"spot":"호포","items":["호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"11":{"spot":"장산·호포","items":["회차선 지정 이동로 미준수(장산)","호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"12":{"spot":"호포","items":["호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"13":{"spot":"호포기지","items":["출고 중 기지구내 할출 및 탈선"]},"14":{"spot":"호포","items":["호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"15":{"spot":"호포","items":["호포회송 시 수정 정지위치 미준수","호포상선 회송후 EX2 입고시 신호·진로확인","호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"16":{"spot":"호포","items":["호포회송 시 수정 정지위치 미준수","호포상선 회송후 EX2 입고시 신호·진로확인","호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"17":{"spot":"호포","items":["호포회송 시 수정 정지위치 미준수","호포상선 회송후 EX2 입고시 신호·진로확인","호포 출고 시 신호모진(구분진로)","호포역 하선 운전실 교환 후 출입문 열림 재취급 미준수"]},"18":{"spot":"전포","items":["주박지 출고시간 지연","출고 시 진행방향 오인"]},"19":{"spot":"운용실·호포","items":["숙취 미해소로 인한 음주 출근","빈번한 승·하차로 결승(호포)"]},"25":{"spot":"본선","items":["점심 식후 졸음운전"]}};
const DIA_T={"1":{"s":"19:55:35","e":"07:34:30","d":"09:55:20"},"20":{"s":"06:38:30","e":"14:12:30","d":"09:03:00"},"53":{"s":"14:02:30","e":"22:17:35","d":"09:46:25"},"2":{"s":"20:59:35","e":"08:28:30","d":"10:06:45"},"21":{"s":"06:50:30","e":"15:05:00","d":"09:08:30"},"35":{"s":"08:16:00","e":"18:53:35","d":"09:28:50"},"3":{"s":"17:53:05","e":"07:08:30","d":"09:32:55"},"D1":{"s":"07:00:00","e":"16:00:00","d":"09:00:00"},"29":{"s":"07:26:35","e":"17:32:00","d":"09:05:25"},"42":{"s":"10:10:00","e":"19:55:05","d":"08:38:20"},"4":{"s":"17:58:05","e":"07:48:30","d":"09:36:35"},"22":{"s":"06:55:30","e":"14:29:05","d":"09:13:10"},"50":{"s":"13:04:05","e":"21:13:35","d":"09:10:30"},"5":{"s":"18:18:05","e":"08:00:30","d":"09:33:20"},"30":{"s":"07:36:30","e":"18:07:35","d":"09:52:25"},"36":{"s":"08:35:00","e":"19:13:05","d":"09:09:00"},"45":{"s":"11:02:30","e":"20:29:35","d":"09:12:40"},"6":{"s":"18:34:05","e":"08:05:30","d":"09:58:30"},"31":{"s":"07:48:00","e":"18:02:35","d":"10:09:15"},"39":{"s":"09:20:05","e":"19:39:30","d":"09:13:35"},"7":{"s":"18:39:35","e":"08:15:00","d":"09:28:20"},"33":{"s":"08:21:30","e":"18:22:05","d":"09:08:30"},"44":{"s":"10:55:00","e":"20:17:05","d":"10:00:10"},"8":{"s":"18:45:05","e":"08:33:00","d":"09:36:20"},"34":{"s":"08:03:30","e":"18:40:05","d":"10:10:45"},"51":{"s":"13:49:05","e":"21:21:35","d":"09:04:00"},"9":{"s":"18:09:30","e":"08:46:30","d":"09:34:55"},"23":{"s":"07:04:05","e":"15:35:00","d":"09:12:05"},"40":{"s":"09:40:00","e":"19:49:35","d":"09:10:10"},"10":{"s":"19:07:05","e":"08:37:30","d":"09:55:20"},"46":{"s":"11:17:30","e":"20:57:35","d":"10:29:25"},"11":{"s":"19:19:35","e":"08:42:00","d":"10:35:20"},"28":{"s":"07:23:00","e":"17:08:35","d":"09:51:25"},"41":{"s":"09:56:35","e":"20:00:35","d":"08:48:50"},"12":{"s":"19:26:05","e":"08:51:00","d":"10:40:50"},"D2":{"s":"13:30:00","e":"22:30:00","d":"09:00:00"},"26":{"s":"07:13:05","e":"17:03:05","d":"09:23:40"},"32":{"s":"08:11:35","e":"19:06:00","d":"09:04:25"},"25":{"s":"07:08:35","e":"15:50:00","d":"09:11:25"},"54":{"s":"14:55:00","e":"22:09:35","d":"09:10:40"},"13":{"s":"20:03:35","e":"09:21:35","d":"10:03:10"},"47":{"s":"12:11:35","e":"21:05:35","d":"10:11:15"},"14":{"s":"20:35:35","e":"09:31:30","d":"10:08:00"},"38":{"s":"09:17:30","e":"19:44:05","d":"09:10:40"},"43":{"s":"10:40:00","e":"19:38:35","d":"08:43:25"},"15":{"s":"21:23:35","e":"09:13:30","d":"10:01:10"},"19":{"s":"06:24:30","e":"14:14:05","d":"09:23:15"},"52":{"s":"13:55:00","e":"22:01:35","d":"09:47:25"},"16":{"s":"21:51:35","e":"09:45:00","d":"09:24:35"},"27":{"s":"07:17:35","e":"17:15:00","d":"09:05:55"},"37":{"s":"09:06:30","e":"19:18:05","d":"09:41:50"},"17":{"s":"19:16:00","e":"08:18:35","d":"09:36:25"},"24":{"s":"07:05:00","e":"15:21:35","d":"09:10:40"},"49":{"s":"13:02:30","e":"21:45:35","d":"09:44:25"},"18":{"s":"21:22:00","e":"08:59:05","d":"08:38:50"},"48":{"s":"12:41:35","e":"20:36:05","d":"09:09:00"}};

const D=s=>{const[y,m,d]=String(s||'').split('-').map(Number);return new Date(y,m-1,d)};
const key=dt=>(dt&&isFinite(dt.getTime()))?dt.getFullYear()+'-'+String(dt.getMonth()+1).padStart(2,'0')+'-'+String(dt.getDate()).padStart(2,'0'):'';
const addD=(dt,n)=>{const x=new Date(dt);x.setDate(x.getDate()+n);return x};
const daysBetween=(a,b)=>Math.round((b-a)/86400000);
const WD=['일','월','화','수','목','금','토'];

function loadState(){
  try{
    const s=JSON.parse(localStorage.getItem(LSKEY)||'null');
    if(_coreObj(s)){S.ov=_coreObj(s.ov)||{};S.office=normOffice(s.office);S.ovByOffice=_coreObj(s.ovByOffice)||{};S.jo=s.jo||'A';S.my=s.my||'';S.memo=_coreObj(s.memo)||{};S.mates=_coreArr(s.mates);S.matePats=_coreArr(s.matePats);
      S.recent=_coreObj(s.recent)||{};S.lvPresets=_coreArr(s.lvPresets);S.ddays=_coreArr(s.ddays).filter(keepDday);S.theme=s.theme||'auto';S.emp=s.emp||'';S.pay=_coreObj(s.pay)||{night:0,hol:0};return;}
  }catch(e){}
  // v1 마이그레이션
  try{
    const o=JSON.parse(localStorage.getItem('shiftApp.v1')||'null');
    if(_coreObj(o)&&_coreObj(o.ov)){S.ov=o.ov;S.office=normOffice(o.office);S.jo=o.jo||'A';S.my=o.my||'';S.ddays=DEF_DDAYS.slice();save();}
  }catch(e){}
}
function save(){try{localStorage.setItem(LSKEY,JSON.stringify(S))}catch(e){}syncOfficeHeader();}

/* ── 261217-111: 최근 고른 동료·다이아 기억과 휴가 조합 프리셋 ──
   저장은 이 폰(localStorage 의 S)에만 쌓이고, 백업 파일(JSON)에도 함께 들어간다.
   설정 탭의 '최근 선택 기억' 카드에서 한 번에 지울 수 있다. */
const RECENT_MAX=8;
const LV_PRESET_DEF=[{k:'promo',n:1},{k:'annual',n:1},{k:'annual',n:2},{k:'comp',n:1}];
function recStore(){if(!_coreObj(S.recent))S.recent={};return S.recent}
function recList(kind){const r=recStore();return Array.isArray(r[kind])?r[kind]:[]}
function sameRecent(kind,a,b){
  if(!a||!b)return false;
  if(kind==='mates')return String(a.name||'')===String(b.name||'');
  return Number(a.n)===Number(b.n);
}
function recentPush(kind,item){
  if(!item)return;
  if(kind==='mates'){if(!item.name)return;}
  else if(item.n==null)return;
  const r=recStore();
  const keep=recList(kind).filter(x=>x&&!sameRecent(kind,x,item));
  keep.unshift(Object.assign({},item,{at:Date.now()}));
  r[kind]=keep.slice(0,RECENT_MAX);
  save();
}
function recentMates(){return recList('mates').filter(x=>x&&x.name)}
function recentDias(){return recList('dia').filter(x=>x&&x.n!=null)}
function recentMateRank(name){const i=recentMates().findIndex(x=>x.name===name);return i<0?999:i}
function recentNamesFirst(names){
  return _coreArr(names).slice().sort((a,b)=>recentMateRank(a)-recentMateRank(b)||String(a).localeCompare(String(b),'ko'));
}
function recentDiaRank(t,n){
  const l=recentDias();
  let i=l.findIndex(x=>Number(x.n)===Number(n)&&(t==null||(x.t||'')===(t||'')));
  if(i<0)i=l.findIndex(x=>Number(x.n)===Number(n));
  return i<0?999:i;
}
function recentDiaFirst(list){
  return _coreArr(list).filter(x=>_coreObj(x)).map((x,i)=>[x,i])
    .sort((a,b)=>recentDiaRank(a[0].t,a[0].n)-recentDiaRank(b[0].t,b[0].n)||a[1]-b[1])
    .map(x=>x[0]);
}
function recentDiaNumsFirst(nums){return recentDiaFirst(_coreArr(nums).map(n=>({n:n}))).map(o=>Number(o.n))}
function lvPresets(){return Array.isArray(S.lvPresets)?S.lvPresets:[]}
function lvPresetSame(a,b){return !!(a&&b)&&a.k===b.k&&Number(a.n)===Number(b.n)}
function lvPresetAdd(k,n){
  const cur=lvPresets().slice();
  if(LV_PRESET_DEF.some(x=>lvPresetSame(x,{k:k,n:n}))||cur.some(x=>lvPresetSame(x,{k:k,n:n})))return false;
  cur.push({k:k,n:Number(n)});S.lvPresets=cur;save();return true;
}
function lvPresetDel(i){const cur=lvPresets().slice();if(i<0||i>=cur.length)return;cur.splice(i,1);S.lvPresets=cur;save();}
function memoryCount(){return {mates:recentMates().length,dia:recentDias().length,preset:lvPresets().length}}
function clearMemory(){S.recent={};S.lvPresets=[];save();}

/* 261221-1636B: 패턴 오프셋 참값·문자·배열·16진·지수 방어.
   예전엔 (S.patOffset||0) 를 그대로 더해 문자열이면 문자 연결, 배열이면 엉뚱한 값,
   참값(boolean)이면 NaN 이 되어 idx 가 깨져 근무 패턴이 통째로 밀렸다.
   정수로 읽히는 값만 받고(음수·소수·Infinity·16진·지수 표기 제외), 아니면 0으로 둔다. */
function _corePatOffset(v){
  if(typeof v==='number')return (isFinite(v)&&Math.floor(v)===v&&v>=0)?v:0;
  if(typeof v==='string'){const t=v.trim();if(!/^\d+$/.test(t))return 0;const n=Number(t);return (isFinite(n)&&n>=0)?n:0;}
  return 0;
}
function baseEntry(dt){
  const arr=_coreArr(_coreObj(PAT)?PAT[S.office]:null);if(!arr.length||!dt||!isFinite(dt.getTime()))return{t:'off'};
  const diff=daysBetween(D(START),dt);
  const _off=(S.patOffice&&S.patOffice!==S.office)?0:_corePatOffset(S.patOffset);const idx=(((diff+_off)%arr.length)+arr.length)%arr.length;
  let [t,n]=_coreArr(arr[idx]);if(typeof t!=='string')return{t:'off'};
  // 주말·공휴일 보정: 그날 시간표에 없는 번호가 배정되면 쉬는 날(퐁당휴)
  const k=key(dt), dow=dt.getDay(), isWk=(dow===0||dow===6||isHol(k));
  if(isWk && t==='day' && n){
    const lim=(dow===0)?49:49;   // 일요일·토요일 모두 49까지 시간표가 있다
    if(n>lim) t='off';
  }
  return {t,n};
}
function prevNightNo(dt){
  // 비번은 전날 야간 근무의 뒷부분을 잇는 근무라, 전날 야간 번호를 함께 들고 다닌다
  const y=new Date(dt);y.setDate(y.getDate()-1);
  const ye=entryRaw(y);
  return (ye.t==='night'&&ye.n)?ye.n:null;
}
const PLAN2026={"2026-10-01":["off",null],"2026-10-02":["day",20],"2026-10-03":["off",null],"2026-10-04":["night",2],"2026-10-05":["rest",2],"2026-10-06":["off",null],"2026-10-07":["off",null],"2026-10-08":["day",21],"2026-10-09":["day",35],"2026-10-10":["night",3],"2026-10-11":["rest",3],"2026-10-12":["off",null],"2026-10-13":["d1",null],"2026-10-14":["day",29],"2026-10-15":["day",42],"2026-10-16":["night",4],"2026-10-17":["rest",4],"2026-10-18":["off",null],"2026-10-19":["off",null],"2026-10-20":["day",22],"2026-10-21":["day",50],"2026-10-22":["night",5],"2026-10-23":["rest",5],"2026-10-24":["off",null],"2026-10-25":["off",null],"2026-10-26":["day",30],"2026-10-27":["day",36],"2026-10-28":["standby",null],"2026-10-29":["standby",null],"2026-10-30":["off",null],"2026-11-01":["standby",null],"2026-11-02":["day",45],"2026-11-03":["night",6],"2026-11-04":["rest",6],"2026-11-05":["off",null],"2026-11-06":["off",null],"2026-11-07":["day",31],"2026-11-08":["day",39],"2026-11-09":["night",7],"2026-11-10":["rest",7],"2026-11-11":["off",null],"2026-11-12":["standby",null],"2026-11-13":["day",33],"2026-11-14":["day",44],"2026-11-15":["night",8],"2026-11-16":["rest",8],"2026-11-17":["off",null],"2026-11-18":["off",null],"2026-11-19":["day",34],"2026-11-20":["day",51],"2026-11-21":["night",9],"2026-11-22":["rest",9],"2026-11-23":["off",null],"2026-11-24":["off",null],"2026-11-25":["day",23],"2026-11-26":["day",40],"2026-11-27":["night",10],"2026-11-28":["rest",10],"2026-11-29":["off",null],"2026-11-30":["off",null]};
function entryRaw(dt){
  const k=key(dt);
  if(_coreObj(S.ov)&&_coreObj(S.ov[k])&&typeof S.ov[k].t==='string'){const o=S.ov[k];return {t:o.t,n:o.n,ov:true};}
  if(_coreObj(S.uplan)&&Array.isArray(S.uplan[k])&&typeof S.uplan[k][0]==='string'){const p=S.uplan[k];return {t:p[0],n:p[1],plan:true};}
  if(_coreObj(SERV_OV)&&_coreObj(SERV_OV[k])&&typeof SERV_OV[k].t==='string'){const o=SERV_OV[k];return {t:o.t,n:o.n,ov:true,serv:true};}
  // 2027년은 실제 확정 교번계획을 우선한다
  if(k.startsWith('2027-')&&_coreObj(DATA)&&_coreObj(DATA.plan2027)&&Array.isArray(DATA.plan2027[k])&&typeof DATA.plan2027[k][0]==='string'){
    const p=DATA.plan2027[k];return {t:p[0],n:p[1],plan:true};
  }
  if(PLAN2026[k]){const p=PLAN2026[k];return {t:p[0],n:p[1],plan:true};}
  return baseEntry(dt);
}
function entry(dt){
  const e=entryRaw(dt);
  if(e.t==='rest')e.prevNight=prevNightNo(dt);
  return e;
}
/* ── 261217-109: 확정 교번계획 적용 범위와, 계획이 없을 때 돌아가는 규칙 ──
   · PLAN2026: 2026-10-01 ~ 2026-11-30 (코드 내 확정 계획)
   · plan2027: shift_data.json 의 2027년 확정 계획(있으면 2027년 전체)
   · 그 밖의 날짜: 확정 계획 없음 → 기본 패턴 = START(기본 2026-05-31)부터 4조 순환(PAT)으로 계산 */
function planSpan2026(){const ks=Object.keys(PLAN2026).sort();return ks.length?[ks[0],ks[ks.length-1]]:null;}
function planSpan2027(){const p=(_coreObj(DATA)&&_coreObj(DATA.plan2027))||{};const ks=Object.keys(p).sort();return ks.length?[ks[0],ks[ks.length-1]]:null;}
function planCoverageText(){
  const a=planSpan2026(),b=planSpan2027();
  const f=r=>r?(r[0]+' ~ '+r[1]):'없음';
  return '확정 계획: 2026 '+f(a)+' · 2027 '+f(b);
}
function planRuleText(){return '확정 계획이 없는 날은 시작일 '+START+' 기준 4조 순환(사업소 패턴)으로 계산한 값이에요.';}

function stFor(n,dt){
  /* 261219-285: 요일별 출근시각 정본(평일56·토요일54·휴일50). 없으면 평일 ST 로. */
  try{
    if(STK){
      const k=(typeof dayKindOf==='function')?dayKindOf(dt||new Date()):'평일';
      const kk=(k==='토요일')?'saturday':(k==='공휴일'?'holiday':'weekday');
      const m=STK[kk]||{};
      if(m[String(n)])return m[String(n)];
    }
  }catch(e){}
  return (_coreObj(ST)?ST[String(n)]:null)||null;
}
function startTime(e,dt){
  if(!_coreObj(e)||(e.t!=='day'&&e.t!=='night'))return null;
  return stFor(e.n,dt);
}
// 달력 칸: 비번은 전날 야간 번호를 붙여 "~6" 처럼 보여 준다
function label(e,dt,getE){
  return seqBadge(e,dt,getE);
}
/* 달력 칸에 함께 보여 줄 DIA 번호 */
function diaTag(e){
  if(!_coreObj(e))return '';
  if(e.t==='day'||e.t==='night')return String(e.n||'').padStart(2,'0')+'DIA';
  if(e.t==='rest'&&e.prevNight)return '~'+e.prevNight;
  return '';
}
// 상세 시트·목록: "6DIA(비번)" 처럼 풀어 쓴다
function shiftName(e){
  if(!_coreObj(e)||typeof e.t!=='string')return '?';
  if(e.t==='day')return String(e.n||'').padStart(2,'0')+'DIA(주간)';
  if(e.t==='night')return String(e.n||'').padStart(2,'0')+'DIA(야간)';
  if(e.t==='rest'&&e.prevNight)return e.prevNight+'DIA(비번)';
  if(e.t==='d2')return '휴 (실제 쉬는 날)';
  return KIND[e.t]||'?';
}
function span(e,dt){
  const s=startTime(e,dt);if(!s)return null;
  const[h,m]=String(s).split(':').map(Number);if(!isFinite(h)||!isFinite(m))return null;
  let st=h*60+m;
  if(e.t==='night'&&h<12)st+=1440;
  if(e.t==='day'&&h<6)st+=1440;
  return [st,st+9*60+30];
}
function fmtHM(mins){
  mins=Number(mins);if(!isFinite(mins))mins=0;
  const d=Math.floor(mins/1440),r=mins%1440;
  return (d?'익일 ':'')+String(Math.floor(r/60)).padStart(2,'0')+':'+String(r%60).padStart(2,'0');
}

/* ── 261217-109: 공휴일 자료는 연도별 표다. 해마다 그 해 자료만 갈아끼우면 된다. ──
   자료가 없는 해는 hasHolYear()=false → 달력에 '공휴일 자료 없음 · 확인 필요'를 띄운다.
   지어낸 공휴일은 넣지 말 것. 설정 화면에서 연도별 JSON 으로 덧붙일 수도 있다(shiftApp.holidays). */
const HOLIDAYS={
 '2026':{'2026-01-01':1,'2026-02-16':1,'2026-02-17':1,'2026-02-18':1,'2026-03-01':1,'2026-05-05':1,'2026-05-24':1,'2026-06-06':1,'2026-08-15':1,'2026-09-24':1,'2026-09-25':1,'2026-09-26':1,'2026-10-03':1,'2026-10-09':1,'2026-12-25':1},
 '2027':{'2027-01-01':1,'2027-02-06':1,'2027-02-07':1,'2027-02-08':1,'2027-03-01':1,'2027-05-05':1,'2027-05-13':1,'2027-06-06':1,'2027-08-15':1,'2027-09-14':1,'2027-09-15':1,'2027-09-16':1,'2027-10-03':1,'2027-10-09':1,'2027-10-11':1,'2027-12-25':1},
};
let HOL_CFG={years:HOLIDAYS};
try{const _hc=JSON.parse(localStorage.getItem('shiftApp.holidays')||'null');if(_coreObj(_hc)&&_coreObj(_hc.years))HOL_CFG={years:_hc.years};}catch(e){}
function holYear(y){const ys=_coreObj(HOL_CFG)?_coreObj(HOL_CFG.years):null;return (ys&&_coreObj(ys[String(y)]))||null;}
function hasHolYear(y){const h=holYear(y);return !!(h&&Object.keys(h).length);}
function holYears(){return Object.keys((_coreObj(HOL_CFG)&&_coreObj(HOL_CFG.years))||{}).filter(y=>hasHolYear(y)).sort();}
function isHol(k){const h=holYear(String(k).slice(0,4));return !!(h&&h[k]);}
function saveHolidayYear(y,obj){const ys=Object.assign({},(_coreObj(HOL_CFG)&&_coreObj(HOL_CFG.years))||{});ys[String(y)]=_coreObj(obj)||{};HOL_CFG={years:ys};try{localStorage.setItem('shiftApp.holidays',JSON.stringify(HOL_CFG));}catch(e){}}

let viewY,viewM;

(function(global){
  'use strict';
  const _loaded = Object.create(null);
  const _inflight = Object.create(null);

  function _urls(){
    return (global.__SHIFT_CHUNKS__ && typeof global.__SHIFT_CHUNKS__ === 'object')
      ? global.__SHIFT_CHUNKS__
      : {
          line2: '/shift-app/assets/shift-lazy-line2.js',
          stat: '/shift-app/assets/shift-lazy-stat.js',
          emg: '/shift-app/assets/shift-lazy-emg.js',
          caltools: '/shift-app/assets/shift-lazy-caltools.js'
        };
  }

  function loadChunk(name){
    if(_loaded[name]) return Promise.resolve(true);
    if(_inflight[name]) return _inflight[name];
    const url = _urls()[name];
    if(!url) return Promise.resolve(false);
    _inflight[name] = new Promise(function(resolve, reject){
      const s = document.createElement('script');
      s.src = url;
      s.async = false;
      s.onload = function(){
        _loaded[name] = true;
        delete _inflight[name];
        resolve(true);
      };
      s.onerror = function(){
        delete _inflight[name];
        if(typeof global.toast === 'function'){
          try{ global.toast('화면을 불러오지 못했어요. 다시 눌러 주세요'); }catch(e){}
        }
        reject(new Error('chunk_load_failed:' + name));
      };
      document.head.appendChild(s);
    });
    return _inflight[name];
  }

  function ensure(names){
    const list = Array.isArray(names) ? names : [names];
    return Promise.all(list.map(loadChunk));
  }

  const PANE_CHUNKS = {
    line2: ['line2'],
    stat: ['stat'],
    mate: ['stat'],
    change: ['caltools'],
    team: ['caltools'],
    emg: ['emg'],
    set: ['caltools', 'stat', 'emg']
  };

  function ensureForPane(pane){
    const req = PANE_CHUNKS[pane];
    if(!req || !req.length) return Promise.resolve([]);
    return ensure(req);
  }

  global.ShiftLazy = {
    load: loadChunk,
    ensure: ensure,
    ensureForPane: ensureForPane,
    isLoaded: function(name){ return !!_loaded[name]; }
  };
})(window);
/* 규칙 정본: ~/.hermes/shared/data/shift_commute_rules.v1.json / 백엔드: shared/lib/shift_commute_core.py
   강차 안내는 호포·광안만. 장산·양산 복귀분은 역간격 2.1분에서 계산(설계서 11/5 오독 금지).
   SHIFT_SSOT_ENGINE=0 롤백 시 호출측이 기존 로컬 계산으로 복귀한다. */
(function(){
'use strict';
var CONST={workStartAfterClockInMin:40,gwanganDropExitMin:15,minRestHours:11,line2StationIntervalMin:2.1,dropStations:['호포','광안']};
var STATIONS=['장산','중동','해운대','동백','벡스코','센텀시티','민락','수영','광안','금련산','남천','경성대·부경대','대연','못골','지게골','문현','국제금융센터·부산은행','전포','서면','부암','가야','동의대','개금','냉정','주례','감전','사상','모덕','덕포','모라','구남','구명','덕천','수정','화명','율리','동원','금곡','호포','증산','부산대양산캠퍼스','남양산','양산','양산중앙'];
function toMin(hhmm,nextDay){var p=String(hhmm).trim().split(':');var h=Number(p[0]),m=Number(p[1]);if(!(h>=0&&h<=23&&m>=0&&m<=59))throw new Error('bad time: '+hhmm);return h*60+m+(nextDay?1440:0);}
function fmtMin(t){t=Math.floor(t);var mm=((t%1440)+1440)%1440;var s=String(Math.floor(mm/60)).padStart(2,'0')+':'+String(mm%60).padStart(2,'0');return t>=1440?s+'(+1)':s;}
function isDropStation(s){return CONST.dropStations.indexOf(s)>=0;}
function gwanganDropExitMin(baseMin,isDrop){return Math.floor(baseMin)+(isDrop?CONST.gwanganDropExitMin:0);}
function returnToGwanganMin(station){var i=STATIONS.indexOf(station);if(i<0)throw new Error('unknown station: '+station);return Math.round(Math.abs(i-STATIONS.indexOf('광안'))*CONST.line2StationIntervalMin*10)/10;}
function computeDiaSchedule(diaNo,dayType,rules){
  diaNo=Math.floor(Number(diaNo));dayType=dayType||'weekday';
  if(diaNo===0)return{dia:0,day_type:dayType,off_duty:true,clock_in:null,work_start:null,clock_out:null,clock_out_min:null};
  var rec=rules&&rules[dayType]?rules[dayType][String(diaNo)]:(typeof DIA_T!=='undefined'?DIA_T[String(diaNo)]:null);
  if(!rec)throw new Error('dia not found: '+diaNo);
  var clockIn=toMin(rec.s),clockOut=toMin(rec.e);
  if(clockOut<clockIn)clockOut+=1440;
  return{dia:diaNo,day_type:dayType,off_duty:false,clock_in:fmtMin(clockIn),work_start:fmtMin(clockIn+CONST.workStartAfterClockInMin),clock_out:fmtMin(clockOut),clock_out_min:clockOut,duration:rec.d||null};
}
var METRO_LINES={"1호선": {"min": 2.3, "st": ["다대포해수욕장", "다대포항", "낫개", "신장림", "장림", "동매", "신평", "하단", "당리", "사하", "괴정", "대티", "서대신", "동대신", "토성", "자갈치", "남포", "중앙", "부산역", "초량", "부산진", "좌천", "범일", "범내골", "서면", "부전", "양정", "시청", "연산", "교대", "동래", "명륜", "온천장", "부산대", "장전", "구서", "두실", "남산", "범어사", "노포"]}, "2호선": {"min": 2.1, "st": ["장산", "중동", "해운대", "동백", "벡스코", "센텀시티", "민락", "수영", "광안", "금련산", "남천", "경성대·부경대", "대연", "못골", "지게골", "문현", "국제금융센터·부산은행", "전포", "서면", "부암", "가야", "동의대", "개금", "냉정", "주례", "감전", "사상", "모덕", "덕포", "모라", "구남", "구명", "덕천", "수정", "화명", "율리", "동원", "금곡", "호포", "증산", "부산대양산캠퍼스", "남양산", "양산", "양산중앙"]}, "3호선": {"min": 2.6, "st": ["수영", "망미", "배산", "물만골", "연산", "종합운동장", "사직", "미남", "만덕", "남산정", "숙등", "덕천", "구포", "강서구청", "체육공원", "대저"]}, "4호선": {"min": 2.1, "st": ["미남", "동래", "수안", "낙민", "충렬사", "명장", "서동", "금사", "반여농산물시장", "석대", "영산대", "동부산대학", "고촌", "안평"]}};
function metroRoute(frm,to,transferMin){if(!frm||!to||frm===to)return null;var tm=(transferMin==null?5:transferMin);var dist={},pq=[];function key(s,l){return s+'|'+l;}Object.keys(METRO_LINES).forEach(function(ln){if(METRO_LINES[ln].st.indexOf(frm)>=0){dist[key(frm,ln)]=0;pq.push([0,frm,ln]);}});while(pq.length){pq.sort(function(a,b){return a[0]-b[0];});var cur=pq.shift(),d=cur[0],st=cur[1],ln=cur[2];if(d>dist[key(st,ln)])continue;var arr=METRO_LINES[ln].st,i=arr.indexOf(st),step=METRO_LINES[ln].min;[i-1,i+1].forEach(function(k){if(k>=0&&k<arr.length){var nk=key(arr[k],ln),nd=d+step;if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;pq.push([nd,arr[k],ln]);}}});Object.keys(METRO_LINES).forEach(function(ln2){if(ln2!==ln&&METRO_LINES[ln2].st.indexOf(st)>=0){var nk=key(st,ln2),nd=d+tm;if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;pq.push([nd,st,ln2]);}}});}var best=null;Object.keys(dist).forEach(function(k){if(k.split('|')[0]===to&&(best==null||dist[k]<best))best=dist[k];});return best==null?null:{mins:Math.round(best),from:frm,to:to};}
var api={CONST:CONST,STATIONS:STATIONS,toMin:toMin,fmtMin:fmtMin,isDropStation:isDropStation,gwanganDropExitMin:gwanganDropExitMin,returnToGwanganMin:returnToGwanganMin,computeDiaSchedule:computeDiaSchedule,metroRoute:metroRoute,METRO_LINES:METRO_LINES};
if(typeof window!=='undefined')window.ShiftCommuteCore=api;
if(typeof module!=='undefined'&&module.exports)module.exports=api;
})();
let wkOff=0;

/* ══════ kr2: 오늘 근무 히어로 ══════ */
let heroOff = 0;              // 히어로에서 넘겨 본 날짜 오프셋
function heroKindClass(e){
  if(!e||typeof e!=='object')return '';
  if(e.t==='day')return 'd-day';
  if(e.t==='night')return 'd-night';
  if(e.t==='rest')return 'd-rest';
  if(e.t==='off')return 'd-off';
  if(e.t==='d2')return 'd-d2';
  if(e.t==='standby')return 'd-standby';
  if(e.t==='d1')return 'd-d1';
  return '';
}
function heroBig(e){
  if(!e||typeof e!=='object')return '근무';
  if(e.t==='day'||e.t==='night')return String(e.n||'').padStart(2,'0')+'DIA';
  if(e.t==='rest'&&e.prevNight)return e.prevNight+'DIA';
  return KIND[e.t]||'근무';
}
function heroLabel(e,dt){
  if(!e||typeof e!=='object')return '';
  if(e.t==='day')return '주간 근무';
  if(e.t==='night')return '야간 근무';
  if(e.t==='rest')return (e.prevNight?e.prevNight+'DIA 야간을 이어서':'야간 다음 날')+' 쉬는 날';
  if(e.t==='off')return '쉬는 날';
  if(e.t==='d2')return '실제로 쉬는 날';
  if(e.t==='standby')return '불려 나갈 수 있는 대기';
  if(e.t==='d1')return '교육·대기 근무';
  return KIND[e.t]||'';
}
function hhmm2(t){const m=/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(String(t||'').trim());if(!m)return '';const h=Number(m[1]),mi=Number(m[2]),se=m[3]==null?0:Number(m[3]);return (h<=23&&mi<=59&&se<=59)?m[1]+':'+m[2]:''} /* 261221-S1162A 범위 밖 시간값은 빈 표시, 시간표 무변경 */
/* 지금이 근무 중인지, 전/후인지 */
function nowPhase(t){
  if(!t||!t.s||!t.e)return null;
  const n=new Date();
  const cur=n.getHours()*60+n.getMinutes();
  const toM=x=>{const m=/^(\d{1,2}):(\d{2})/.exec(String(x||''));if(!m)return NaN;const h=+m[1],mi=+m[2];return (h>23||mi>59)?NaN:h*60+mi};
  let s0=toM(t.s), e0=toM(t.e);
  if(!isFinite(s0)||!isFinite(e0))return null;
  if(e0<=s0)e0+=1440;                    // 야간은 익일 퇴근
  let c=cur; if(c<s0&&e0>1440)c+=1440;   // 자정 넘긴 새벽
  if(c<s0){
    const left=s0-c;
    return {phase:'before', mins:left, text:(Math.floor(left/60)>0?Math.floor(left/60)+'시간 ':'')+(left%60)+'분 뒤 출근'};
  }
  if(c<=e0){
    const pct=Math.round((c-s0)/(e0-s0)*100);
    const left=e0-c;
    return {phase:'live', pct, mins:left,
      text:(Math.floor(left/60)>0?Math.floor(left/60)+'시간 ':'')+(left%60)+'분 뒤 퇴근'};
  }
  return {phase:'after', mins:c-e0, text:'오늘 근무는 끝났어요'};
}

function isRegistered(){try{return !!(localStorage.getItem(LSKEY)||localStorage.getItem('shiftApp.v1'))}catch(e){return false}}
function registerCardHTML(){return '<div style="padding:28px 22px;text-align:center"><div style="font-size:1.15rem;font-weight:700;margin-bottom:8px">먼저 내 근무를 등록해 주세요</div><div style="font-size:.88rem;opacity:.75;line-height:1.6;margin-bottom:18px">등록하기 전에는 근무표가 뜨지 않아요.<br>소속과 조를 고르면 그때부터 보여요.</div><button onclick="goPane(\'set\')" style="padding:13px 26px;border:0;border-radius:12px;background:var(--accent);color:var(--on-accent);font-weight:700;cursor:pointer">등록하러 가기</button></div>'}

function renderHomeGo(){
  const box=document.getElementById('homeGo'); if(!box)return;
  if(!isRegistered()){box.innerHTML='';return;}
  const base=new Date(); base.setHours(0,0,0,0);
  try{ box.innerHTML=goCardHTML(addD(base,heroOff)); }catch(e){ box.innerHTML=''; }
}
/* ── 261217-110: 홈 맨 위 '오늘 한눈에' 요약 카드 ── */
function _sumRow(lbl,val,sub){
  return '<div class="sumrow"><span class="sl">'+esc(lbl)+'</span><b class="sv">'+esc(val||'--')+'</b>'
    +(sub?'<span class="ss">'+esc(sub)+'</span>':'')+'</div>';
}
function renderHomeSummary(forceDate){
  const box=document.getElementById('homeSummary'); if(!box)return;
  if(!isRegistered()){box.innerHTML='';return;}
  const today=forceDate?new Date(forceDate):new Date();today.setHours(0,0,0,0);
  const e=entry(today);
  const t=diaTimes(e);
  const night=(e.t==='night');
  const workKinds={day:1,night:1};
  let h='<div class="sumcard k-'+e.t+'"><div class="sumh"><b>오늘 한눈에</b>'
    +'<span class="sumt">'+WD[today.getDay()]+'요일 · '+(today.getMonth()+1)+'/'+today.getDate()+'</span></div>';
  if(workKinds[e.t]&&e.n){
    const stn=sumHandoverStn(today);
    h+=_sumRow('오늘',shiftName(e),'교대역 '+stn+(t&&t.s?(' · 출근 '+hhmm2(t.s)):''));
    if(night&&t&&t.s)h+=_sumRow('기상',wakeBeforeTxt(t.s),'야간 출근 1시간 전');
    const li=sumLeaveInfo(today);
    if(li)h+=_sumRow('집에서 나가기',li.leave,'여유 '+li.buf+'분 · '+(commuteCfg().mode==='car'?'자차':'지하철'));
    const fm=sumFirstMeal(today);
    if(fm)h+=_sumRow('첫 식사',fm.time,fm.stn+' '+fm.name);
  }else if(e.t==='rest'&&e.prevNight){
    h+=_sumRow('오늘',shiftName(e),'전날 야간 뒤');
    const c=commuteRows(e.prevNight,today);
    if(c&&c.end){
      const ri=(typeof commuteReadyInfo==='function')?commuteReadyInfo(today,e,c.end):{ready:endReadyTime(c.end)};
      h+=_sumRow('퇴근',c.end,'탑승 가능 '+ri.ready+'부터');
    }
  }else{
    h+=_sumRow('오늘',shiftName(e),'');
  }
  // 내일: 근무가 있으면 출근·기상 시간
  const tm=new Date(today);tm.setDate(tm.getDate()+1);
  const ne=entry(tm), nt=diaTimes(ne);
  if(workKinds[ne.t]&&ne.n){
    let nsub='내일 '+(tm.getMonth()+1)+'/'+tm.getDate()+'('+WD[tm.getDay()]+')';
    let nval=shiftName(ne)+(nt&&nt.s?(' · '+hhmm2(nt.s)):'');
    if(ne.t==='night'&&nt&&nt.s)nsub+=' · 기상 '+wakeBeforeTxt(nt.s);
    h+=_sumRow('내일',nval,nsub);
  }else if(ne.t==='rest'&&ne.prevNight){
    const nt2=diaTimes(ne);
    h+=_sumRow('내일','비번'+(nt2&&nt2.e?(' · '+hhmm2(nt2.e)+' 퇴근'):''),'내일 '+(tm.getMonth()+1)+'/'+tm.getDate()+'('+WD[tm.getDay()]+')');
  }
  h+='<div class="sumbtns">'
    +'<button type="button" class="btn" id="sumBtnAlarm" onclick="sumAlarmTap()">🔔 알람 켜기</button>'
    +'<button type="button" class="btn" id="sumBtnIcs" onclick="exportICS()">📅 캘린더 등록</button>'
    +'<button type="button" class="btn" onclick="goCommuteSet()">⚙ 출퇴근 설정</button>'
    +'</div>'
    +'<div class="hint sumnote" id="sumNote"></div></div>';
  box.innerHTML=h;
}
function sumAlarmTap(){
  const n=document.getElementById('sumNote');
  if(!('Notification' in window)){if(n)n.textContent='이 브라우저는 알림을 지원하지 않아요.';return;}
  if(Notification.permission==='granted'){if(n)n.textContent='알림이 이미 허용돼 있어요. 설정 연동에서 알람을 켜고 꺼요.';return;}
  Notification.requestPermission().then(p=>{
    if(n)n.textContent=(p==='granted'?'알림을 허용했어요. 앱이 열려 있을 때 알람이 와요.':'알림이 허용되지 않았어요.');
    if(p==='granted'){try{renderHero();}catch(e){}}
  });
}

function renderHero(){
  const box=document.getElementById('heroCard');
  if(!box)return;
  if(!isRegistered()){box.innerHTML=registerCardHTML(); renderHomeSummary(); return;}
  const base=new Date();base.setHours(0,0,0,0);
  const dt=addD(base,heroOff);
  const e=entry(dt);
  const t=diaTimes(e);
  const ph=(heroOff===0&&e.t!=='rest')?nowPhase(t):null;
  const wd=WD[dt.getDay()];
  const isToday=heroOff===0;
  const dateTxt=(dt.getMonth()+1)+'월 '+dt.getDate()+'일 ('+wd+')';

  // 상단
  let top='<span class="hdot'+(ph&&ph.phase==='live'?' live':'')+'"></span>';
  top+= isToday?'오늘 · '+dateTxt:dateTxt+(heroOff<0?' · 지난 날':' · 앞날');

  // 근무 종류
  const big=heroBig(e);
  const lab=heroLabel(e,dt);
  const badge=seqBadge(e,dt);

  // 시간 (비번은 출근 없이 퇴근만 표시)
  let timeHtml='';
  if(t&&t.e&&e.t==='rest'){
    timeHtml='<div class="htime"><span>퇴근 '+hhmm2(t.e)+'</span><span class="arw" style="font-size:11px">전날 야간</span></div>';
  }else if(t&&t.s&&t.e){
    timeHtml='<div class="htime"><span class="go-time">'+hhmm2(t.s)+'</span><span class="arw">→</span>'
      +'<span>'+hhmm2(t.e)+'</span>'
      +(e.t==='night'?'<span class="arw" style="font-size:11px">익일</span>':'')
      +(e.t==='night'?'<span class="arw" style="font-size:12px">기상 '+wakeBeforeTxt(t.s)+'</span>':'')
      +'</div>';
  }
  // 남은 시간·진행 바
  let gapHtml='', barHtml='';
  if(ph){
    if(ph.phase==='live'){
      gapHtml='<div class="hgap">지금 근무 중 · '+ph.text+'</div>';
      barHtml='<div class="hbar"><i data-w="'+ph.pct+'"></i></div>';
    }else if(ph.phase==='before'){
      gapHtml='<div class="hgap">'+ph.text+'</div>';
    }else{
      gapHtml='<div class="hgap">'+ph.text+'</div>';
    }
  }

  // 다음 근무
  let nextHtml='';
  try{
    for(let i=1;i<=10;i++){
      const nd=addD(dt,i),ne=entry(nd),nt=diaTimes(ne);
      if(ne.t==='off'||ne.t==='d2')continue;
      nextHtml='<div class="hnext"><span>다음 근무</span><b>'
        +heroBig(ne)+' '+heroLabel(ne,nd)+'</b>'
        +'<span class="nx">'+(nd.getMonth()+1)+'/'+nd.getDate()+'('+WD[nd.getDay()]+')'
        +(nt&&nt.s?' <b class="go-time">'+hhmm2(nt.s)+'</b>':'')+'</span></div>';
      break;
    }
  }catch(_){}

  const stLbl={day:'주간',night:'야간',rest:'비번',off:'휴',d2:'휴',standby:'대기 S',d1:'대기1'}[e.t]||lab;
  let phBadge='';
  if(isToday&&ph){
    if(ph.phase==='live')phBadge='<span class="hst ph-live">근무 중</span>';
    else if(ph.phase==='before')phBadge='<span class="hst ph-before">출근 전</span>';
    else phBadge='<span class="hst ph-after">근무 끝남</span>';
  }else if(e.t==='rest'||e.t==='off'||e.t==='d2')phBadge='<span class="hst ph-off">쉬는 날</span>';
  const badgesHtml='<div class="hbadges"><span class="hst st-'+e.t+'">'+stLbl+'</span>'+phBadge+'</div>';
  box.className='hero '+heroKindClass(e);
  box.innerHTML='<div class="hin">'
    +'<div class="htop">'+top+'</div>'
    +'<div class="hmain"><div><div class="hbig">'+big+'</div>'
    +'<div class="hsub">'+lab+'</div></div>'
    +(badge&&badge!==lab?'<span class="hbadge">'+badge+'</span>':'')+'</div>'
    +badgesHtml+timeHtml+gapHtml+barHtml
    +'</div><div class="hswhint">‹ 밀어서 날짜 보기 ›</div>'+nextHtml;

  // 바 애니메이션
  const bar=box.querySelector('.hbar i');
  if(bar)setTimeout(()=>{bar.style.width=bar.dataset.w+'%';},60);

  renderHomeGo(); renderHomeSummary(); if(typeof renderWorkLifeHome==='function')renderWorkLifeHome(); tickLiveCounts();
  /* 261216-254: 화살표 버튼 제거, 스와이프로 날짜 이동 */
}
function slideHero(dir){
  const box=document.getElementById('heroCard');
  if(!box)return;
  heroOff+=dir;
  box.classList.remove('slid-l','slid-r');
  void box.offsetWidth;
  box.classList.add(dir<0?'slid-l':'slid-r');
  renderHero();
}
/* 히워 카드 좌우 스와이프 */
(function(){
  const bind=()=>{
    const box=document.getElementById('heroCard');
    if(!box||box.dataset.sw)return;
    box.dataset.sw='1';
    let sx=0,sy=0,moved=false;
    box.addEventListener('click',e=>{if(box.dataset.swiped){e.preventDefault();e.stopPropagation();}},true);
    box.addEventListener('touchstart',e=>{const t=e.touches[0];sx=t.clientX;sy=t.clientY;moved=false;},{passive:true});
    box.addEventListener('touchmove',e=>{
      if(!sx)return;
      const t=e.touches[0];
      if(Math.abs(t.clientX-sx)>Math.abs(t.clientY-sy)+8)moved=true;
    },{passive:true});
    box.addEventListener('touchend',e=>{
      if(!sx)return;
      const t=e.changedTouches[0];
      const dx=t.clientX-sx,dy=t.clientY-sy;
      if(moved&&Math.abs(dx)>40&&Math.abs(dx)>Math.abs(dy)*1.4){
        e.stopPropagation();
        slideHero(dx<0?1:-1);
        box.dataset.swiped='1';setTimeout(()=>{delete box.dataset.swiped;},350);
      }
      sx=0;
    },{passive:true});
  };
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bind);
  else bind();
})();

/* 오늘 근무를 달력에서 자동으로 찾아 강조 + 이동 */
function findToday(){
  const now=new Date();now.setHours(0,0,0,0);
  heroOff=0;
  viewY=now.getFullYear();viewM=now.getMonth();
  goPane('cal');renderCal();renderHero();
  // 오늘 칸을 반짝여 표시
  setTimeout(()=>{
    const k=key(now);
    const cells=[...document.querySelectorAll('#days .day')];
    let cell=cells.find(c=>c.classList.contains('today'));
    if(!cell)cell=cells.find(c=>!c.classList.contains('empty')&&c.querySelector('.dn')
      &&Number(c.querySelector('.dn').textContent)===now.getDate());
    if(!cell)return;
    cell.scrollIntoView({block:'center',behavior:'smooth'});
    cell.classList.add('findme');
    setTimeout(()=>cell.classList.remove('findme'),2100);
  },120);
  toast('오늘 '+(S.my||'')+' 근무: '+shiftName(entry(new Date())));
}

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
/* 261220-1520: 칸이 없거나 교환기록 모양이 깨져도 교환 화면이 죽지 않게 한다 */
function _ovObj(){if(typeof S==='undefined'||!S||typeof S!=='object')return {};if(!S.ov||typeof S.ov!=='object'||Array.isArray(S.ov))S.ov={};return S.ov;}
/* 261220-S2043D: 근무기록이 비거나 깨져도 교환 화면이 죽지 않게 한다 */
function _chObj(x){return (x&&typeof x==='object'&&!Array.isArray(x))?x:{};}
function _chEntry(d){try{return _chObj(typeof entry==='function'?entry(d):null);}catch(_){return {};}}
function _chBase(d){try{return _chObj(typeof baseEntry==='function'?baseEntry(d):null);}catch(_){return {};}}
function _chName(e){try{const v=(typeof shiftName==='function')?shiftName(_chObj(e)):'';return typeof v==='string'?v:'';}catch(_){return '';}}
function _chLabel(e,dt){try{const v=(typeof label==='function')?label(_chObj(e),dt):'';return typeof v==='string'?v:'';}catch(_){return '';}}
function _chDate(v){return (typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v))?v:'';}
function closeSheet(){const el=document.getElementById('sheet');if(el)el.classList.remove('on')}

/* ── kr2: 교환 날짜 빠른 선택 ── */
const KR2_QW=['일','월','화','수','목','금','토'];
function renderOvQuick(){
  const box=document.getElementById('ovQuick');if(!box)return;
  const _od=document.getElementById('ovDate');const sel=_od?_od.value:'';
  const t=new Date();t.setHours(0,0,0,0);
  let h='';
  for(let i=0;i<10;i++){
    const dt=addD(t,i),e=_chEntry(dt),k=key(dt);
    const nm=i===0?'오늘':i===1?'내일':i===2?'모레':KR2_QW[dt.getDay()];
    h+='<button class="qday'+(k===sel?' on':'')+'" data-k="'+k+'">'
      +'<span>'+nm+'</span><b>'+dt.getDate()+'</b>'
      +'<span class="qs'+(['day','night','rest','off','d1','d2','standby'].indexOf(e.t)>=0?' k-'+e.t:'')+'">'+_chLabel(e,dt)+'</span></button>';
  }
  box.innerHTML=h;
  box.querySelectorAll('.qday').forEach(b=>{
    b.onclick=()=>{
      const s2=document.getElementById('ovDate');if(!s2)return;
      const _qk=b.dataset.k;const _qm=/^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof _qk==='string'?_qk:'');if(!_qm||new Date(+_qm[1],+_qm[2]-1,+_qm[3]).getDate()!==+_qm[3])return; /* 261221-2035D 실제 날짜 아니면 이전 날짜 유지 */
      if(![...s2.options].some(o=>o.value===b.dataset.k))dateOptions(s2,key(new Date()),150);
      s2.value=b.dataset.k;updateOvPreview();
      box.querySelectorAll('.qday').forEach(x=>x.classList.toggle('on',x.dataset.k===b.dataset.k));
    };
  });
}
function renderOvNear(){
  const box=document.getElementById('ovNear');if(!box)return;
  const _od=document.getElementById('ovDate');const d=_chDate(_od?_od.value:'');
  if(!d){box.innerHTML='';return;}
  const cur=_chEntry(D(d));
  let base=null;
  if(cur.t==='day'||cur.t==='night')base=cur.n;
  if(!Number.isInteger(base)||base<1){box.innerHTML='';return;}
  const isNight=base<=18, lo=isNight?1:19, hi=isNight?18:54;
  const list=[];
  for(let n=base-3;n<=base+3;n++)if(n>=lo&&n<=hi)list.push(n);
  box.innerHTML='<span class="ntag">근처</span>'
    +list.map(n=>'<button class="chip'+(n===base?' on':'')+'" data-n="'+n+'">'+String(n).padStart(2,'0')+'DIA</button>').join('');
  box.querySelectorAll('.chip').forEach(b=>{
    const _nv=b.dataset.n; /* 261221-1948A 근무변경 다이아 버튼값 빈값·지수·16진이면 0번 선택 방지 */
    const n=(typeof _nv==='string'&&/^\d+$/.test(_nv.trim()))?Number(_nv.trim()):null;
    b.onclick=()=>{
      if(n===null||n<1)return;
      box.querySelectorAll('.chip').forEach(c=>c.classList.remove('on'));
      b.classList.add('on');
      pickT=isNight?'night':'day';pickN=n;
      document.querySelectorAll('#pane-change .chipbox .chip').forEach(c=>{
        const cn=c.dataset.n;
        c.classList.toggle('on',c.dataset.t===pickT&&cn!==undefined&&+cn===n);
      });
      updateOvPreview();
    };
  });
}

/* ── kr2: 아래로 쓸어내려 닫기 ── */
(function(){
  function attach(id,sel){
    const root=document.getElementById(id);if(!root)return;
    const box=root.querySelector(sel);if(!box)return;
    let sy=0,dy=0,drag=false;
    const scroller=()=>box.querySelector('.bd,.shbody');
    box.addEventListener('touchstart',e=>{
      if(e.touches.length!==1)return;
      sy=e.touches[0].clientY;dy=0;drag=true;box.style.transition='none';
    },{passive:true});
    box.addEventListener('touchmove',e=>{
      if(!drag)return;
      dy=e.touches[0].clientY-sy;
      if(dy<=0){box.style.transform='';return;}
      const sc=scroller();
      if(sc&&sc.scrollTop>2){drag=false;box.style.transform='';dy=0;return;}
      box.style.transform='translateY('+dy+'px)';
    },{passive:true});
    box.addEventListener('touchend',()=>{
      if(!drag)return;drag=false;
      box.style.transition='transform .22s cubic-bezier(.32,.72,0,1)';
      if(dy>90){
        box.style.transform='translateY(112%)';
        setTimeout(()=>{root.classList.remove('on');box.style.transition='';box.style.transform='';},170);
      }else{
        box.style.transform='translateY(0)';
        setTimeout(()=>{box.style.transition='';},240);
      }
      dy=0;
    });
    box.addEventListener('touchcancel',()=>{
      drag=false;dy=0;box.style.transition='';box.style.transform='';
    });
  }
  attach('sheet','.sheetbox');
  attach('alarmPop','.box');
  attach('diaPop','.box');
  attach('timePop','.box');
})();


function dateOptions(sel,from,days){
  if(!sel)return;
  days=Number.isInteger(days)?Math.min(Math.max(days,0),366):0;
  sel.innerHTML='';
  const start=D(from);
  if(!start||isNaN(start.getTime()))return;
  for(let i=0;i<days;i++){
    const dt=addD(start,i),e=_chEntry(dt);
    const o=document.createElement('option');
    o.value=key(dt);
    o.textContent=(dt.getMonth()+1)+'/'+dt.getDate()+'('+WD[dt.getDay()]+') '+_chName(e);
    sel.appendChild(o);
  }
}
function refreshChange(){
  const today=key(new Date());
  dateOptions(document.getElementById('ovDate'),today,120);
  renderOvChips();renderOvList();renderOvQuick();updateOvPreview();
}
let pickT=null,pickN=null;
/* 261217-111: 최근에 고른 다이아를 맨 앞 줄에 모아 둔다 */
function renderOvRecent(nums){
  const box=document.getElementById('chRecent');if(!box)return;
  const grp=document.getElementById('grpRecent');
  nums=Array.isArray(nums)?nums:[];
  const _rd=recentDias();
  const _rf=recentDiaFirst((Array.isArray(_rd)?_rd:[]).filter(x=>x&&typeof x==='object'&&nums.indexOf(Number(x.n))>=0));
  const list=(Array.isArray(_rf)?_rf:[]).filter(x=>x&&typeof x==='object'&&Number.isInteger(Number(x.n))).slice(0,8);
  if(!list.length){box.innerHTML='';if(grp)grp.style.display='none';return;}
  if(grp)grp.style.display='';
  box.innerHTML=list.map(x=>{
    const n=Number(x.n);
    const t=(x.t==='day'||x.t==='night')?x.t:(n<=18?'night':'day');
    return '<button class="chip rec" data-t="'+t+'" data-n="'+n+'">'+String(n).padStart(2,'0')+'DIA</button>';
  }).join('');
  box.querySelectorAll('.chip').forEach(b=>{
    b.onclick=()=>{
      document.querySelectorAll('#pane-change .chip').forEach(c=>c.classList.remove('on'));
      const _nv=b.dataset.n;const _n=(typeof _nv==='string'&&/^\d+$/.test(_nv.trim()))?Number(_nv.trim()):null;
      if(_n===null||_n<1||(b.dataset.t!=='day'&&b.dataset.t!=='night'))return;
      b.classList.add('on');pickT=b.dataset.t;pickN=_n;updateOvPreview();
    };
  });
}
function renderOvChips(){
  const mk=(boxId,list)=>{
    const box=document.getElementById(boxId);if(!box)return;box.innerHTML='';
    list.forEach(([t,n,nm])=>{
      const b=document.createElement('button');
      b.className='chip';b.textContent=nm;b.dataset.t=t;if(n!=null)b.dataset.n=n;
      b.onclick=()=>{
        document.querySelectorAll('#pane-change .chip').forEach(c=>c.classList.remove('on'));
        b.classList.add('on');pickT=t;pickN=(n!=null?n:null);updateOvPreview();
      };
      box.appendChild(b);
    });
  };
  const nums=Object.keys((typeof ST!=='undefined'&&ST&&typeof ST==='object'&&!Array.isArray(ST))?ST:{}).map(Number).sort((a,b)=>a-b);
  renderOvRecent(nums);
  mk('chNight',nums.filter(n=>n>=1&&n<=18).map(n=>['night',n,String(n).padStart(2,'0')+'DIA']));
  mk('chDay',nums.filter(n=>n>=19&&n<=54).map(n=>['day',n,String(n).padStart(2,'0')+'DIA']));
  mk('chEtc',[['rest',null,'비번'],['off',null,'휴'],['standby',null,'S'],['d1',null,'대기1'],['d2',null,'휴(대기2)']]);
  pickT=null;pickN=null;
}
function updateOvPreview(){
  const _od=document.getElementById('ovDate');const d=_chDate(_od?_od.value:'');
  const nowEl=document.getElementById('ovNow');
  const p=document.getElementById('ovPreview');
  if(!nowEl||!p)return;
  if(!d){nowEl.textContent='';p.textContent='날짜를 고르세요.';return;}
  const cur=_chEntry(D(d));
  const b=_chBase(D(d));
  nowEl.innerHTML='<b>'+d+'</b> 지금 근무: <b>'+_chName(cur)+'</b>'
    +(cur.ov?' (바꾼 값)':'')
    +(cur.ov&&(b.t!==cur.t||b.n!==cur.n)?'<br><span style="color:#8a6a30">원래 근무는 '+_chName(b)+'</span>':'');
  renderOvNear();
  if(!pickT){p.textContent='바꿀 근무를 고르세요.';return;}
  const fake={t:pickT,n:pickN};
  let html='<b>'+d+'</b> → <b>'+_chName(fake)+'</b>'+(startTime(fake,d)?' ('+startTime(fake,d)+' 출근)':'');
  // 11시간 휴양 검증
  try{
    const rs=checkRest11(D(d),pickT,pickN);
    if(Array.isArray(rs)&&rs.length){
      html+='<div class="rest11box">';
      rs.forEach(r0=>{
        const r=_chObj(r0);const gap=(typeof r.gap==='number'&&isFinite(r.gap))?r.gap:((typeof r.gap==='string'&&/^-?\d+(\.\d+)?$/.test(r.gap.trim()))?Number(r.gap.trim()):0); /* 261221-1700D 휴양 간격값 참값·16진·배열이 엉뚱한 시간으로 보임 방지 */
        const hh=Math.floor(Math.abs(gap)/60), mm=Math.abs(gap)%60;
        html+='<div class="r11'+(r.ok?' ok':' bad')+'">'
          +(r.ok?'✓':'⚠')+' '+(typeof r.label==='string'?r.label:'')+' <b>'+hh+'시간 '+(mm?mm+'분 ':'')+'</b>'
          +(r.ok?'':'<span>11시간 미달</span>')+'</div>';
      });
      html+='</div>';
    }
  }catch(e){}
  p.innerHTML=html;
}
function doSet(){
  const _od=document.getElementById('ovDate');const d=_od?_od.value:'';
  if(!d){toast('날짜를 골라 주세요');return;}
  if(!pickT){toast('바꿀 근무를 골라 주세요');return;}
  const t=pickT;
  const n=(t==='day'||t==='night')?pickN:null;
  const o={t};if(n)o.n=n;
  recentPush('dia',{t:t,n:(n||null)});
  const _base=_chBase(D(d));
  _ovObj()[d]=o;
  let _msg=d+' → '+_chName({t,n})+' 로 바꿨어요';
  if(t==='night'&&(_base.t==='off'||_base.t==='standby')){
    const _nd=addD(D(d),1),_nk=key(_nd);
    _ovObj()[_nk]={t:'rest',prevNight:n};
    _msg+=_base.t==='off'?' · 휴무 충당이라 다음 날 주1은 비번으로 대체했어요':' · S야간이라 다음 날 주간은 비번으로 바꿨어요';
  }
  if((_base.t==='off')&&(t==='day'||t==='night'))_msg+=' · 충당 근무예요';
  save();renderCal();refreshChange();toast(_msg);
}
function doReset(){
  const _od=document.getElementById('ovDate');const d=_od?_od.value:'';
  if(!d)return;
  if(!_ovObj()[d]){toast('이 날은 바꾼 기록이 없어요');return;}
  delete _ovObj()[d];save();renderCal();refreshChange();toast('기본값으로 되돌렸어요');
}
function renderOvList(){
  const box=document.getElementById('ovList');if(!box)return;
  const ov=_ovObj();
  const keys=Object.keys(ov).filter(k=>/^\d{4}-\d{2}-\d{2}$/.test(k)&&ov[k]&&typeof ov[k]==='object'&&!isNaN(D(k).getTime())).sort();
  const _oc=document.getElementById('ovCount');if(_oc)_oc.textContent=keys.length?'('+keys.length+'일)':'';
  if(!keys.length){box.innerHTML='<div class="empty-state">바꾼 날짜가 없어요</div>';return;}
  box.innerHTML=keys.map(k=>{
    const e=ov[k],b=_chBase(D(k)),dt=D(k);
    return '<div class="row"><div class="lbl">'+k.slice(5)+' ('+WD[dt.getDay()]+')'
      +'<small>원래 '+_chName(b)+'</small></div>'
      +'<span class="val">'+_chName(e)+'</span>'
      +'<button class="chip" style="padding:5px 10px;font-size:11.5px" onclick="delOv(\''+k+'\')">되돌리기</button></div>';
  }).join('');
}
window.delOv=function(k){delete _ovObj()[k];save();renderCal();refreshChange();toast('되돌렸어요')};

function _teamObj(x){return !!x&&typeof x==='object'&&!Array.isArray(x)?x:null;}
function _teamStr(x){return typeof x==='string'&&x?x:(typeof x==='number'&&isFinite(x)?String(x):'');}
function _teamEsc(x){return _teamStr(x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
/* 261220-S2105C: 조회·요소·이름 읽기가 던져도 화면이 죽지 않게 한다 */
function _teamTry(fn,fb){try{const v=fn();return v===undefined?fb:v;}catch(e){return fb;}}
function _teamEl(id){return _teamTry(()=>document.getElementById(id),null);}
function _teamAll(sel){const v=_teamTry(()=>document.querySelectorAll(sel),null);return (v&&typeof v.forEach==='function')?v:[];}
function renderTeam(){
  const _sh=_teamObj(_teamTry(()=>(typeof get4Shift==='function')?get4Shift(key(new Date())):null,null));
  const sh={day:_teamStr(_sh&&_sh.day)||'A',night:_teamStr(_sh&&_sh.night)||'C'};
  ['gwangan','hopo'].forEach(off=>{
    const el=_teamEl(off==='gwangan'?'teamGw':'teamHp');
    if(!el)return;
    el.innerHTML='<div class="row"><div class="lbl">오늘 주간조 <b style="color:#c96442">'+_teamEsc(sh.day)+'</b> · 야간조 <b style="color:#4a5d8a">'+_teamEsc(sh.night)+'</b></div></div>'
      +'<div class="hint" style="padding:4px 0 0">조는 교번과 따로 도는 4일 주기라 내 조를 따로 고르지 않아요. 내 근무 교번은 달력에 나와요.</div>';
  });
}

function renderSet(){
  const _S=_teamObj(typeof S!=='undefined'?S:null)||{};
  /* 261221-S0006C: 저장값 앞뒤 공백·대문자는 떼고 맞춰 본다 */
  const _off=_teamStr(_S.office).trim().toLowerCase(), _jo=_teamStr(_S.jo).trim().toLowerCase();
  _teamAll('[data-off]').forEach(b=>{if(b&&b.classList&&b.dataset)_teamTry(()=>b.classList.toggle('on',_teamStr(b.dataset.off).trim().toLowerCase()===_off));});
  _teamAll('[data-jo]').forEach(b=>{if(b&&b.classList&&b.dataset)_teamTry(()=>b.classList.toggle('on',_teamStr(b.dataset.jo).trim().toLowerCase()===_jo));});
  /* 261220-1497: 칸이 없거나 바꾼 기록이 깨져도 설정 화면 전체가 죽지 않게 한다 */
  const _mn=_teamEl('myName'); if(_mn)_teamTry(()=>{_mn.value=_teamStr(_S.my);});
  const _ov=_teamObj(_S.ov)||{};
  const _di=_teamEl('dataInfo');
  const _pat=(typeof PAT!=='undefined'&&_teamObj(PAT)&&Array.isArray(PAT[_off]))?PAT[_off]:[];
  if(_di)_di.innerHTML=
    '사업소 <b>'+_teamEsc(_teamTry(()=>typeof officeLabel==='function'?officeLabel(_off||_S.office):(_off||_S.office),_off||_S.office))+'</b> · 패턴 '+Math.min(9999,_pat.length)+'일 주기 · 바꾼 기록 <b>'+Math.min(9999,Object.keys(_ov).length)+'일</b>';
  const _hs=_teamEl('hSub'); if(_hs)_teamTry(()=>{_hs.textContent=_teamStr(_teamTry(()=>typeof officeLabel==='function'?officeLabel(_off||_S.office):(_off||_S.office),_off||_S.office))+' · 주주야비휴휴';});
  const mu=_teamEl('macroUrl');
  if(mu)_teamTry(()=>{mu.value=_teamStr(_teamTry(()=>typeof macroUrl==='function'?macroUrl():'',''));});
  const wi=_teamEl('widgetInfo');
  if(wi){
    const t=_teamObj(_teamTry(()=>typeof entry==='function'?entry(new Date()):null,null));
    const _st=t?_teamStr(_teamTry(()=>typeof startTime==='function'?startTime(t,new Date()):'','')):'';
    wi.innerHTML='오늘은 <b>'+_teamEsc(t?_teamTry(()=>typeof shiftName==='function'?shiftName(t):'',''):'')+'</b>'+(_st?' · '+_teamEsc(_st)+' 출근':'');
  }
  try{renderRecentInfo();}catch(e){}
}


/* ── 매크로드로이드 알람 연동 ────────────────────────────
   원본 앱과 같은 방식: 승차 시각 N분 전에 매크로드로이드 웹훅을 GET 으로 호출.
   앱을 켜 둔 동안 그 시각이 되면 자동으로 부르고, 등록 버튼으로 수동 등록도 한다. */
const MK_KEY='sh_macro_url';
const AL_KEY='sh_alarm_lead';
const AL_FIRED='sh_alarm_fired';
function _alObj(x){return !!x&&typeof x==='object'&&!Array.isArray(x)?x:null;}
function _alEsc(x){return String(x==null?'':x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
/* ── 261220-APP1: 휴무·비번·연차·퐁당휴 HARD DENY 잠금 ───────────────
   설계 정본(2026-12-20_교번앱_0오류_알림설계.md) 1장·2장 규칙을 알람 입구에서 강제한다.
   · 휴무/비번/휴/연차·병가·퐁당휴가 걸린 날은 출근·기상 알람을 만들지 않는다(생성 금지).
   · 이미 매크로드로이드에 올라간 그날 알람은 지운다(hour=-1 초기화).
   · 시각 계산은 HH:MM 문자열 단독 비교 대신 KST 절대 분으로 한다. */
const AL_KST_OFF_MIN = 9*60;               /* Asia/Seoul UTC+09:00 */
const AL_DENY_LABEL = {off:'휴무', rest:'비번', d2:'휴'};
const AL_DENY_WORDS = /연차|병가|휴가|퐁당|공가|특휴|대체휴/;
function _alNum(x){/* 261221-S1173A: 참값·배열·16진수 문자열은 분으로 보지 않는다 */const n=(typeof x==='number')?x:(typeof x==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(x.trim())?Number(x.trim()):NaN);return isFinite(n)?n:null;}
/* 그 순간을 KST 절대 분(1970-01-01 00:00 KST = 0)으로. 문자열 비교 금지용. */
function alKstMinutes(dt){
  if(!dt||typeof dt.getTime!=='function')return null;
  const t=dt.getTime(); if(!isFinite(t))return null;
  return Math.floor((t+AL_KST_OFF_MIN*60000)/60000);
}
/* 그 날 0시(KST)의 절대 분 */
function alKstDayStart(dt){
  const m=alKstMinutes(dt); if(m===null)return null;
  return Math.floor(m/1440)*1440;
}
/* 자정 넘김 정규화: 1440 을 넘는 분은 다음 날로 귀속시킨다(E08·E10·E17).
   {dayOffset, min} 을 돌려준다. 음수도 받는다. */
function alRollover(baseMin){
  const n=_alNum(baseMin); if(n===null)return null;
  return {dayOffset:Math.floor(n/1440), min:((n%1440)+1440)%1440};
}
/* 윤년 포함 일수 차 — 수동 +1 금지, UTC 자정 기준으로만 센다(E12·E13). */
function alDiffDays(y1,m1,d1,y2,m2,d2){
  const a=Date.UTC(y1,m1-1,d1), b=Date.UTC(y2,m2-1,d2);
  if(!isFinite(a)||!isFinite(b))return null;
  return Math.round((b-a)/86400000);
}
/* 120일 주기 위치 — 윤년이 끼어도 하루 밀리지 않는다(E13). */
function alCycleIndex(anchorY,anchorM,anchorD,y,m,d,cycle){
  const c=_alNum(cycle)||120;
  const diff=alDiffDays(anchorY,anchorM,anchorD,y,m,d);
  if(diff===null)return null;
  return ((diff%c)+c)%c;
}
/* 광안 강차 +15분 — 기준값에서 한 번만 더한다(멱등). 누적 +30 금지(E15·E16). */
function alGwanganDrop(baseMin, isDrop){
  const n=_alNum(baseMin); if(n===null)return null;
  return isDrop?(n+15):n;
}
/* 이 날짜의 알람을 막아야 하는가. e 를 안 주면 그날 교번으로 판단한다.
   구분이 중요하다(261220-APP1 실측):
   · 휴무·휴·연차·퐁당휴  → 출근 알람도 기상 알람도 전부 잠근다(deny=true).
   · 비번               → 그날 '출근' 알람은 없지만, 원본 앱은 비번 날 아침에
                          전날 야간 근무의 마지막 승차(12시 이전)를 알려 준다.
                          이건 출근 알람이 아니라 밤샘 근무의 꼬리라서 살린다.
                          대신 '기상 알람'(집에서 나갈 시각 기준)은 잠근다(wakeDeny=true).
   이 구분을 안 하면 쓰던 기능이 조용히 사라진다. */
function alDenyReason(e){
  const o=_alObj(e); if(!o)return '교번 미확정';
  const t=String(o.t==null?'':o.t);
  if(!t)return '교번 미확정';
  if(t==='rest')return '';                 /* 비번: 아래 alarmDeny 에서 따로 다룬다 */
  if(AL_DENY_LABEL[t])return AL_DENY_LABEL[t];
  const memo=String(o.reason||o.memo||o.ovReason||o.label||'').trim();
  if(memo&&AL_DENY_WORDS.test(memo))return memo;
  return '';
}
function alarmDeny(dt,e){
  let ee=_alObj(e);
  if(!ee){try{ee=_alObj(typeof entry==='function'?entry(dt):null);}catch(_){ee=null;}}
  if(!ee)ee={t:'off'};
  const t=String(ee.t==null?'':ee.t);
  const reason=alDenyReason(ee);
  let k=''; try{k=typeof key==='function'?key(dt):'';}catch(_){k='';}
  return {
    deny:!!reason,                       /* 출근 알람 생성 금지 */
    wakeDeny:!!reason || t==='rest',     /* 기상 알람 생성 금지(비번 포함) */
    reason:reason || (t==='rest'?'비번':''),
    date:k, type:t
  };
}
function macroUrl(){try{const v=localStorage.getItem(MK_KEY);return typeof v==='string'?v.trim():''}catch(e){return ''}} /* 261221-S1155A 매크로 주소 공백 정규화, 시간표 무변경 */
function alarmLead(){try{const v=localStorage.getItem(AL_KEY);const n=(typeof v!=='string'||!/^(?:\d+\.?\d*|\.\d+)$/.test(v.trim()))?10:Number(v.trim());return isFinite(n)?Math.max(0,Math.min(120,Math.round(n))):10}catch(e){return 10}} /* 261221-S1157A 알람 앞당김 빈값은 기본10분, 시간표 무변경 */
function setAlarmLead(v){const n=(typeof v==='number')?v:(typeof v==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(v.trim())?Number(v.trim()):NaN);try{localStorage.setItem(AL_KEY,String(isFinite(n)?Math.max(0,Math.min(120,Math.round(n))):10))}catch(e){}}
function firedSet(){try{const v=JSON.parse(localStorage.getItem(AL_FIRED)||'[]');return new Set(Array.isArray(v)?v.filter(x=>typeof x==='string'):[])}catch(e){return new Set()}}
function markFired(k){
  const st=firedSet();st.add(k);
  const arr=[...st].slice(-200);
  try{localStorage.setItem(AL_FIRED,JSON.stringify(arr));}catch(e){}
}
// 그날의 알람 목록. 원본 앱과 같은 규칙을 쓴다:
//   주간 → 그날 승차 전부 / 야간 → 12시 이후 승차 / 비번 → 전날 야간의 12시 이전(출고 포함)
//   출고는 60분 전, 승차는 10분 전. 비번은 첫 항목에 기상 알람 60분 전을 더한다.
function alarmList(dt,e){
  if(!dt||typeof dt.getDay!=='function'||isNaN(dt.getTime()))return [];
  e=_alObj(e); if(!e)return [];
  // 261220-APP1 HARD DENY: 휴무·비번·연차·퐁당휴 날에는 출근 알람을 만들지 않는다
  if(alarmDeny(dt,e).deny)return [];
  const off=(_alObj(typeof S!=='undefined'?S:null)||{}).office;
  const _tr=_alObj(typeof DATA!=='undefined'?DATA:null);
  const tr=(_tr&&_alObj(_tr.tr)&&_alObj(_tr.tr[off]))||null;
  if(!tr)return [];
  const wd=dt.getDay();
  const g=(isHol(key(dt))||wd===0)?'공휴일':(wd===6?'토요일':'평일');
  let num=null,kind=e.t;
  if(e.t==='day'||e.t==='night')num=e.n;
  else if(e.t==='rest'&&e.prevNight){num=e.prevNight;kind='rest';}
  else return [];
  // 261220-1464: 99:99 같은 깨진 승차시각 행은 알람으로 만들지 않는다
  const validRow=r=>Array.isArray(r)&&typeof r[1]==='string'&&/^([01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$/.test(r[1].trim()); /* 261221-1946C 승차시각 뒤 글자·숫자 붙은 깨진 행 알람 방지 */
  const _day=_alObj(tr[g]);
  const rows=(Array.isArray(_day&&_day[String(num)])?_day[String(num)]:[]).filter(validRow);
  let filtered;
  if(kind==='day')filtered=rows;
  else if(kind==='night')filtered=rows.filter(r=>parseInt(r[1].split(':')[0],10)>=12);
  else filtered=rows.filter(r=>parseInt(r[1].split(':')[0],10)<12);
  const alarms=[];
  filtered.forEach((r,idx)=>{
    const [hh,mm]=r[1].split(':').map(Number);
    if(!isFinite(hh)||!isFinite(mm))return;
    // 261220-APP1: 광안 강차면 +15분을 한 번만 더한다(멱등, 누적 금지)
    const base=alGwanganDrop(hh*60+mm, !!(e&&e.drop15===true));
    // 261220-APP1: 0시 직전으로 넘어가는 알람은 버리지 않고 전날로 귀속한다(E17)
    if(kind==='rest'&&idx===0){
      const wm=base-60;
      if(wm>=-1440)alarms.push({min:wm,label:'기상 알람 (60분 전)',board:r[1].split(':').slice(0,2).map(x=>x.padStart(2,'0')).join(':'),n:num,tag:'기상'});
    }
    const tag=(typeof r[0]==='string'&&r[0])?r[0]:'승차';
    const before=(tag==='출고')?60:10;
    alarms.push({min:base-before,label:tag+' 알람 ('+before+'분 전)',board:r[1].split(':').slice(0,2).map(x=>x.padStart(2,'0')).join(':'),n:num,tag:tag});
  });
  // 같은 시각은 하나만 (원본과 동일)
  const seen=new Set();
  return alarms.sort((a,b)=>a.min-b.min).filter(a=>{
    const k=String(a.min);if(seen.has(k))return false;seen.add(k);return true;
  }).map(a=>{
    // 261220-APP1: 자정을 넘어간 알람은 다음 날로 귀속한다(E10·E17)
    const rr=alRollover(a.min);
    return rr?(a.dayOffset=rr.dayOffset, a.min=rr.min, a):a;
  });
}
function openAlarmPop(dt){
  if(!dt||typeof dt.getDay!=='function'||isNaN(dt.getTime()))return;
  const e=_alObj(typeof entry==='function'?entry(dt):null)||{t:'off'};
  const list=alarmList(dt,e);
  const _at=document.getElementById('alarmTitle'); if(!_at)return;
  const _kind=(_alObj(typeof KIND!=='undefined'?KIND:null)||{})[e.t];
  _at.textContent='근무 상세 알람 ('+(e.t==='night'?'NIGHT':e.t==='day'?'DAY':String(_kind||'').toUpperCase())+')';
  const _as=document.getElementById('alarmSub');
  if(_as)_as.textContent=String(typeof key==='function'?key(dt):'').replace(/-/g,'. ')+' · '+(typeof shiftName==='function'?shiftName(e):'');
  const body=document.getElementById('alarmBody'); if(!body)return;
  const _dn=alarmDeny(dt,e);
  if(_dn.deny){
    body.innerHTML='<div class="noalrm">'+_alEsc(_dn.reason)+' 날이라 출근·기상 알람을 잠갔어요.<br>이 날은 알람을 등록하지 않아요(휴무 HARD DENY).</div>';
    const _pop0=document.getElementById('alarmPop'); if(_pop0){_pop0.classList.add('on');_pop0._dt=dt;_pop0._list=[];}
    return;
  }
  if(!list.length){
    body.innerHTML='<div class="noalrm">이 날은 승차 알람이 없어요.<br>설정에서 알람 시점을 바꾸거나 매크로드로이드 주소를 넣어 주세요.</div>';
  }else{
    body.innerHTML=list.map(a=>'<div class="alrmrow"><span class="tm">'
      +(a.dayOffset?'다음날 ':'')
      +String(Math.floor(a.min/60)).padStart(2,'0')+':'+String(a.min%60).padStart(2,'0')
      +'</span><span class="lb">'+_alEsc(a.label)+'<br><span style="color:var(--ink-3)">'+_alEsc(a.board)+' 승차</span></span></div>').join('');
  }
  const pop=document.getElementById('alarmPop'); if(!pop)return;
  pop.classList.add('on');
  pop._dt=dt; pop._list=list;
}
function closeAlarmPop(){const p=document.getElementById('alarmPop');if(p&&p.classList)p.classList.remove('on')}
// 원본 앱과 같은 방식으로 매크로드로이드에 넘긴다.
//   1) hour=-1 로 기존 근무알람 초기화
//   2) hour·minute·msg 로 하나씩 등록 (1.5초 간격)
function sendMacro(url,params){
  let u; try{u=new URL(url);}catch(e){return Promise.resolve();}
  if(u.protocol!=='http:'&&u.protocol!=='https:')return Promise.resolve();
  Object.keys(_alObj(params)||{}).forEach(k=>u.searchParams.append(k,params[k]));
  try{return fetch(u.toString(),{mode:'no-cors'}).catch(()=>{});}catch(e){return Promise.resolve();}
}
async function registerAlarms(dt,list){
  const url=macroUrl();
  if(!url){closeAlarmPop();toast('설정에서 매크로드로이드 주소를 먼저 넣어 주세요');goPane('set');return}
  list=(Array.isArray(list)?list:[]).filter(a=>_alObj(a)&&isFinite(a.min)&&a.min>=0&&a.min<1440);
  if(!dt||typeof dt.getDay!=='function'||isNaN(dt.getTime())){closeAlarmPop();return}
  // 261220-APP1 HARD DENY: 휴무·비번·연차·퐁당휴는 매크로드로이드에도 올리지 않는다
  const _den=alarmDeny(dt);
  if(_den.deny){
    closeAlarmPop();
    await sendMacro(url,{hour:-1});
    toast(_den.reason+' 날이라 근무알람을 지웠어요 (등록 안 함)');
    return;
  }
  if(!list.length){closeAlarmPop();toast('등록할 알람이 없어요');return}
  closeAlarmPop();
  toast('기존 근무알람을 초기화하는 중이에요');
  await sendMacro(url,{hour:-1});
  await new Promise(r=>setTimeout(r,1500));
  let n=0;
  for(const a of list){
    await sendMacro(url,{hour:Math.floor(a.min/60),minute:a.min%60,msg:'근무알람'});
    markFired(key(dt)+'-'+a.min+'-'+a.n);
    n++;
    toast('알람 등록 중 ('+n+'/'+list.length+') '+String(Math.floor(a.min/60)).padStart(2,'0')+':'+String(a.min%60).padStart(2,'0'));
    await new Promise(r=>setTimeout(r,1500));
  }
  toast('알람 '+n+'건을 매크로드로이드로 보냈어요');
}
async function registerWakeAlarm(wakeStr,leaveStr){
  const url=macroUrl();
  if(!url){toast('설정에서 매크로드로이드 주소를 먼저 넣어 주세요');if(typeof goPane==='function')goPane('set');return false;}
  if(!wakeStr||wakeStr.indexOf(':')<0){toast('기상 시각을 계산할 수 없어요');return false;}
  // 261220-APP1 HARD DENY: 휴무·비번·연차·퐁당휴 날에는 기상 알람도 잠근다
  const _wden=alarmDeny(new Date());
  if(_wden.wakeDeny){toast(_wden.reason+' 날이라 기상 알람을 잠갔어요');return false;}
  const p=String(wakeStr).split(':').map(Number);
  if(!Number.isFinite(p[0])||!Number.isFinite(p[1])||p[0]<0||p[0]>23||p[1]<0||p[1]>59)return false;
  await sendMacro(url,{hour:p[0],minute:p[1],msg:'기상알람'});
  markFired('wake-'+key(new Date())+'-'+wakeStr);
  toast('기상 알람 '+wakeStr+'을 매크로드로이드로 보냈어요'+(leaveStr?' (출발 '+leaveStr+')':''));
  return true;
}
// 앱을 켜 둔 동안 1분마다 확인해서 그 시각이 되면 웹훅을 부른다
function alarmTick(){
  const url=macroUrl();if(!url)return;
  const now=new Date();
  const nowK=alKstMinutes(now);
  if(nowK===null)return;
  /* 261220-APP1: 어제·오늘·내일 3일 슬라이딩 윈도우(E05).
     자정 넘김 알람은 dayOffset 으로 실제 날짜를 옮겨 계산한다(E10·E17). */
  for(let off=-1;off<=1;off++){
    const dt=new Date(now);dt.setDate(dt.getDate()+off);dt.setHours(0,0,0,0);
    const e=_alObj(typeof entry==='function'?entry(dt):null)||{t:'off'};
    const day0=alKstDayStart(dt);
    if(day0===null)continue;
    // HARD DENY: 잠긴 날은 웹훅을 한 번도 부르지 않는다. 이미 울린 기록만 정리한다.
    if(alarmDeny(dt,e).deny)continue;
    alarmList(dt,e).forEach(a=>{
      const at=day0+((a.dayOffset||0)*1440)+a.min;   // KST 절대 분
      const diff=nowK-at;   // 261220-S2124B: nowK·at 모두 KST 절대 분이라 분 차이 그대로 비교
      const k=key(dt)+'-'+a.min+'-'+a.n;
      if(diff>=0&&diff<=2&&!firedSet().has(k)){
        markFired(k);
        sendMacro(url,{hour:Math.floor(a.min/60),minute:a.min%60,msg:'근무알람'});
        toast(shiftName(e)+' '+a.board+' '+a.label);
      }
    });
    if(!alarmDeny(dt,e).wakeDeny && typeof sumLeaveInfo==='function'&&typeof calcWakeTime==='function'){
      let info=null; try{info=sumLeaveInfo(dt);}catch(_e){info=null;}
      if(info&&info.leave){
        const wStr=calcWakeTime(info.leave);
        if(wStr&&wStr.indexOf(':')>=0){
          const wp=wStr.split(':').map(Number);
          if(wp[0]>=0&&wp[0]<=23&&wp[1]>=0&&wp[1]<=59){
            // 261220-APP1: 기상 알람도 절대 분으로 비교(문자열·Date 단독 비교 금지)
            const at=day0+wp[0]*60+wp[1];
            const wdiff=nowK-at;   // 261220-S2124B: 기상 알람도 분 차이 그대로
            const wk='wake-'+key(dt)+'-'+wStr;
            if(wdiff>=0&&wdiff<=2&&!firedSet().has(wk)){
              markFired(wk);
              sendMacro(url,{hour:wp[0],minute:wp[1],msg:'기상알람'});
              toast('기상 알람 '+wStr+' (집 출발 '+info.leave+')');
            }
          }
        }
      }
    }
  }
}
/* 261220-APP1: 잠긴 날의 예약 알람을 지운다. 날짜가 바뀌거나 동기화될 때 부른다(E04). */
function purgeDeniedAlarms(dt){
  const url=macroUrl(); if(!url)return false;
  let d=dt;
  if(!d||typeof d.getDay!=='function'||isNaN(d.getTime()))d=new Date();
  const dn=alarmDeny(d);
  if(!dn.deny)return false;
  try{sendMacro(url,{hour:-1});}catch(_e){return false;}
  return true;
}


/* ── 다이아 검색 · 시간표 · 백업/복원 ─────────────────── */
/* 261220-1498: 없는 팝업 id여도 죽지 않게 있는 팝업에만 붙인다 */
/* 261220-S2224A: 다이아검색 결과 줄도 _tlKey·_tlWd로 읽는다 */
/* 261220-S2201C: 칸·날짜·근무 도우미가 동기 던져도 도구 화면이 죽지 않게 한다 */
function _tlTry(fn,fb){try{const v=fn();return v===undefined?fb:v;}catch(e){return fb;}}
function _tlEl(id){return _tlTry(()=>document.getElementById(id),null);}
function _tlKey(d){return _tlTry(()=>key(d),d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'));}
function _tlAddD(d,n){const r=_tlTry(()=>addD(d,n),null);return (r&&isFinite(r.getTime()))?r:new Date(d.getTime()+n*86400000);}
function _tlWd(d){const w=(typeof WD!=='undefined'&&Array.isArray(WD))?WD[d.getDay()]:'';return typeof w==='string'?w:'';}
function openPop(id){const el=_tlEl(id);if(el)_tlTry(()=>el.classList.add('on'));}
function closePop(id){const el=_tlEl(id);if(el)_tlTry(()=>el.classList.remove('on'));}
document.addEventListener('click',e=>{
  const t=_tlTry(()=>(e.target&&e.target.closest)?e.target.closest('[data-close]'):null,null);
  if(t&&t.dataset)closePop(t.dataset.close);
});
/* 261220-S2043C: 근무기록·패턴이 비거나 깨져도 검색 화면이 죽지 않게 한다 */
function _tlEntry(d){try{const e=(typeof entry==='function')?entry(d):null;return (e&&typeof e==='object'&&!Array.isArray(e))?e:null;}catch(_){return null;}}
function _tlDiaNum(v){return (typeof v==='number'&&Number.isInteger(v))?v:(typeof v==='string'&&/^\d+$/.test(v.trim())?Number(v.trim()):NaN);} /* 261221-1746B 다이아검색 근무번호 지수·16진 표기가 엉뚱한 근무를 찾는 것 방지 */
function diaSearch(){
  const _in=_tlEl('diaNum');
  const n=_in?_tlDiaNum(_in.value):NaN;
  const box=_tlEl('diaRes');
  if(!box)return;
  /* 261220-1498: 1.5 같은 소수 번호는 근무번호가 아니므로 안내로 끝낸다 */
  if(!Number.isInteger(n)||n<1){box.innerHTML='<div class="r"><span>번호를 넣어 주세요</span></div>';return}
  const want=(n<=18)?'night':'day';
  const arr=(typeof PAT!=='undefined'&&PAT&&typeof PAT==='object'&&typeof S!=='undefined'&&S)?PAT[S.office]:null;
  if(!Array.isArray(arr)){box.innerHTML='<div class="r"><span>이 근무는 찾지 못했어요</span></div>';return}
  const today=new Date();today.setHours(0,0,0,0);
  const tk=_tlKey(today);
  const out=[];
  // 오늘부터 1년 앞까지, 오늘 근무가 맨 위로 오게 정렬
  const end=_tlAddD(today,365);
  for(let d=new Date(today);d<=end;d=_tlAddD(d,1)){
    const e=_tlEntry(d);if(!e)continue;
    if(e.t===want&&_tlDiaNum(e.n)===n){
      const sp=_tlTry(()=>span(e),null);
      const isT=_tlKey(d)===tk;
      out.push('<div class="r'+(isT?' now':'')+'">'
        +'<b>'+(isT?'<span class="nowtag">오늘</span>':'')+_tlKey(d).replace(/-/g,'. ')+' ('+_tlWd(d)+')</b>'
        +'<span>'+(sp?_tlTry(()=>startTime(e,d),'')+' 출근':'')+(e.ov?' · 변경됨':'')+'</span></div>');
    }
  }
  // 지난 날짜도 보여 준다(올해 초부터 어제까지)
  const y0=new Date(today.getFullYear(),0,1);
  const past=[];
  for(let d=new Date(y0);d<today;d=_tlAddD(d,1)){
    const e=_tlEntry(d);if(!e)continue;
    if(e.t===want&&_tlDiaNum(e.n)===n){
      const sp=_tlTry(()=>span(e),null);
      past.push('<div class="r past"><b>'+_tlKey(d).replace(/-/g,'. ')+' ('+_tlWd(d)+')</b><span>'
        +(sp?_tlTry(()=>startTime(e,d),'')+' 출근':'')+'</span></div>');
    }
  }
  let html='';
  if(out.length)html+='<div class="dlab">앞으로</div>'+out.join('');
  if(past.length)html+='<div class="dlab">지난 날짜</div>'+past.reverse().join('');
  if(!html)html='<div class="r"><span>이 근무는 찾지 못했어요</span></div>';
  box.innerHTML=html;
  box.scrollTop=0;
}
/* ── 출근 시간표: 근무별 지하철 출발안(여유 3단계) ──────────
   SUBWAY 는 shift_data.json 의 subway 키(근무번호→요일별 3단계). */
function dayKindFor(dt){
  if(!dt||!isFinite(new Date(dt).getTime()))dt=new Date(); else dt=new Date(dt);
  const k=_tlKey(dt);
  if(_tlTry(()=>isHol(k),false))return '일/공휴일';
  const dow=dt.getDay();
  if(dow===0)return '일/공휴일';
  if(dow===6)return '토요일';
  return '평일';
}
function subwayRows(num,dt){
  if(typeof SUBWAY==='undefined'||!SUBWAY||typeof SUBWAY!=='object'||!SUBWAY.by_shift||typeof SUBWAY.by_shift!=='object'||Array.isArray(SUBWAY.by_shift))return [];
  const e=SUBWAY.by_shift[String(num)];
  if(!e||typeof e!=='object'||Array.isArray(e))return [];
  const dk=dayKindFor(dt||new Date());
  const rows=(e.days&&typeof e.days==='object'&&!Array.isArray(e.days))?e.days[dk]:null;
  return Array.isArray(rows)?rows:[];
}
function openTimeTable(){
  /* 261220-S1953C: 근무번호는 정상 정수 키만, 시각은 HH:MM 모양일 때만 계산한다 */
  const _ST=(typeof ST!=='undefined'&&ST&&typeof ST==='object'&&!Array.isArray(ST))?ST:{};
  const nums=Object.keys(_ST).map(Number).filter(n=>Number.isInteger(n)&&n>=1&&n<=99).sort((a,b)=>a-b);
  const today=new Date();
  const dk=dayKindFor(today);
  const cfg=_tlTry(()=>commuteCfg(),null)||{};
  const _hm=t=>{const m=/^(\d{1,2}):(\d{2})$/.exec(String(t||'').trim());if(!m)return null;const h=Number(m[1]),mi=Number(m[2]);return (h<=23&&mi<=59)?String(h).padStart(2,'0')+':'+m[2]:null;};
  const _fin=v=>{/* 261221-S1172A: 참값·배열·16진수 문자열은 분으로 보지 않는다 */const n=(typeof v==='number')?v:(typeof v==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(v.trim())?Number(v.trim()):NaN);return isFinite(n)?n:0;};
  const addT=(t,n)=>{const s=_hm(t);const _nn=(typeof n==='number')?n:(typeof n==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(n.trim())?Number(n.trim()):NaN);if(!s||!isFinite(_nn))return '--:--';const [h,m]=s.split(':').map(Number);const d=new Date(2000,0,1,h,m+_nn);
    return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');};
  let todayNum=null;
  try{const te=entry(today);if(te&&(te.t==='day'||te.t==='night'))todayNum=(typeof te.n==='number'&&Number.isInteger(te.n))?te.n:(typeof te.n==='string'&&/^\d+$/.test(te.n.trim())?Number(te.n.trim()):null);}catch(e){}
  const rows=nums.map(n=>{
    const night=n<=18;
    const st=_hm(_ST[String(n)])||'';
    const dep=st?addT(st,-(_fin(cfg.ride)+_fin(cfg.buf)+(cfg.mode==='car'?_fin(cfg.walk):0))):'';
    const arr=st?addT(st,-_fin(cfg.buf)):'';
    const subTxt=st?((cfg.mode==='car'?('집 '+dep+' → '+String(cfg.to||'')+' '+arr):(String(cfg.from||'')+' '+dep+' → '+String(cfg.to||'')+' '+arr))+' (여유 '+cfg.buf+'분)'):'';
    const cm=_tlTry(()=>commuteRows(n,today),null);
    const end=(cm&&_hm(cm.end))?_hm(cm.end):'';
    const home=end?addT(_tlTry(()=>endReadyTime(end),end),_fin(cfg.ride)+_fin(cfg.walk)):'';
    const cmTxt=end?(end+' 퇴근 → 집 '+home):'';
    const hi=(n===todayNum)?' style="background:#fdf3e3"':'';
    return '<tr'+hi+'><td><b>'+String(n).padStart(2,'0')+'DIA</b><br><span style="font-size:11px;color:#888">'+(night?'야간':'주간')+'</span></td>'
      +'<td>'+st+'</td>'
      +'<td style="font-size:12px;line-height:1.5">'+subTxt+'</td>'
      +'<td style="font-size:12px;line-height:1.5">'+cmTxt+'</td></tr>';
  }).join('');
  const route=(cfg.mode==='car')?null:_tlTry(()=>metroRoute(cfg.from,cfg.to),null);
  const routeTxt=(cfg.mode==='car')?cfg.label:(route?String(route.label||''):(String(cfg.from||'')+'역 → '+String(cfg.to||'')+'역'));
  const _tb=_tlEl('timeBody');if(!_tb)return;
  _tb.innerHTML=
    '<div class="hint" style="margin-bottom:10px">설정한 기준 <b>'+routeTxt+'</b>이에요. '+(cfg.mode==='car'?('운전 '+cfg.ride+'분, 주차·도보 '+cfg.walk+'분'):('이동 약 '+cfg.ride+'분, 도보 '+cfg.walk+'분'))+', 여유 '+cfg.buf+'분으로 계산해요. 설정에서 바꾸면 이 표도 따라 바뀌어요.</div>'
    +'<table class="tbl"><thead><tr><th>근무</th><th>출근</th><th>'+(cfg.mode==='car'?'자차(집 출발)':('지하철('+String(cfg.from||'')+' 출발)'))+'</th><th>퇴근</th></tr></thead><tbody>'+rows+'</tbody></table>';
  openPop('timePop');
}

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


/* 261218-9964: Open-Meteo 실시간 부산 바람·강수·기온·특보 판정 독립 모듈 (바로가기 금지) */
(function(){
  const BWX_CACHE_PFX = 'bwx.v1.';
  const BWX_TTL_MS = 15 * 60 * 1000;
  const BWX_PLACES = {
    bujeon:  { label: '부산('+(PLACE_CFG.defFrom||PLACE_DEFAULTS.defFrom)+String.fromCharCode(41), lat: PLACE_CFG.wxLat, lon: PLACE_CFG.wxLon },
    gwangan: { label: stnLabel('gwangan'), lat: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).gwangan[0], lon: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).gwangan[1] },
    hopo:    { label: stnLabel('hopo'), lat: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).hopo[0], lon: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).hopo[1] }
  };
  let _bwxPlace = null;
  let _bwxData = null;
  let _bwxLoading = false;
  let _bwxErr = false;
  /* 261221-S1164A: 빈값·불리언·배열은 숫자로 바꾸지 않는다 */
  function bwxRawNum(x){ if(typeof x==='number')return x; if(typeof x!=='string')return NaN; const s=x.trim(); return /^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)?Number(s):NaN; }
  function bwxNum(x, fallback){ const n=bwxRawNum(x); return isFinite(n)?n:(fallback==null?0:fallback); }
  function bwxObj(x){ return !!x&&typeof x==='object'&&!Array.isArray(x)?x:{}; }
  function bwxProb(x){ const n=bwxRawNum(x); return isFinite(n)?Math.max(0,Math.min(100,Math.round(n))):null; }
  function bwxFmt1(x){ return Math.max(0,Math.min(999,bwxNum(x,0))).toFixed(1); }
  function bwxTemp(x){ const n=bwxRawNum(x); return isFinite(n)?Math.round(Math.max(-60,Math.min(60,n)))+'°':'—'; }

  function bwxDefaultPlace(){
    try{
      if(typeof S !== 'undefined' && S && S.office){
        /* 261221-S0745A: 사업소값 앞뒤 공백·대문자는 떼고 맞춰 본다 */
        const _off = (typeof S.office === 'string') ? S.office.trim().toLowerCase() : S.office;
        if(_off === 'hopo') return 'hopo';
        if(_off === 'gwangan') return 'gwangan';
      }
    }catch(e){}
    return 'gwangan'; /* 261220-HQ662: 광안 기본값 */
  }

  function bwxInjectStyle(){
    if(document.getElementById('bwxStyle')) return;
    const st = document.createElement('style');
    st.id = 'bwxStyle';
    st.textContent = [
      '.bwx-card{margin:12px 16px 0;border-radius:18px;background:var(--card);border:1px solid var(--line);padding:13px 14px;color:var(--ink);box-sizing:border-box}',
      '.bwx-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}',
      '.bwx-title{display:flex;align-items:center;gap:6px;font-size:13px;font-weight:800;letter-spacing:-.2px}',
      '.bwx-places{display:flex;align-items:center;gap:4px}',
      '.bwx-pbtn{border:1px solid var(--line);background:var(--bg-soft);color:var(--ink-2);font-size:11px;font-weight:600;padding:3px 8px;border-radius:999px;cursor:pointer;line-height:1.3}',
      '.bwx-pbtn.on{background:var(--accent);color:var(--on-accent,#fff);border-color:var(--accent)}',
      '.bwx-right{display:flex;align-items:center;gap:6px;margin-left:auto}',
      '.bwx-badge{font-size:11px;font-weight:700;padding:3px 8px;border-radius:999px;background:var(--bg-soft);border:1px solid var(--line);color:var(--ink-2);white-space:nowrap}',
      '.bwx-badge.ok{background:#edf7f1;color:#1d6b45;border-color:#bfe3ce}',
      '.bwx-badge.warn{background:#fdf5e9;color:#8a5a19;border-color:#e8c796}',
      '.bwx-badge.danger{background:#fdecec;color:#a32626;border-color:#f0b4b4}',
      'html[data-theme="dark"] .bwx-badge.ok{background:#1b3326;color:#8ee0b4;border-color:#2d5740}',
      'html[data-theme="dark"] .bwx-badge.warn{background:#3a2d1b;color:#f0c37e;border-color:#5e4829}',
      'html[data-theme="dark"] .bwx-badge.danger{background:#3d1f1f;color:#f29b9b;border-color:#693232}',
      '.bwx-ref{border:1px solid var(--line);background:var(--bg-soft);color:var(--ink-2);width:26px;height:26px;border-radius:999px;font-size:13px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;padding:0}',
      '.bwx-main{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:10px}',
      '.bwx-tempbox{display:flex;align-items:center;gap:8px;min-width:0}',
      '.bwx-ico{font-size:28px;line-height:1;flex:none}',
      '.bwx-temp{font-size:25px;font-weight:800;letter-spacing:-.8px;line-height:1.05}',
      '.bwx-desc{font-size:12px;color:var(--ink-2);font-weight:600;margin-top:2px}',
      '.bwx-time{font-size:11px;color:var(--ink-3);text-align:right;white-space:nowrap}',
      '.bwx-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:10px}',
      '.bwx-cell{background:var(--bg-soft);border:1px solid var(--line-soft,var(--line));border-radius:11px;padding:7px 8px;min-width:0}',
      '.bwx-clbl{font-size:10.5px;color:var(--ink-3);font-weight:600}',
      '.bwx-cval{font-size:12.5px;font-weight:800;color:var(--ink);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.bwx-csub{font-size:10.5px;color:var(--ink-2);margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.bwx-caution{margin-top:9px;padding:8px 10px;border-radius:11px;font-size:12px;line-height:1.45;font-weight:600;background:var(--bg-soft);border:1px solid var(--line);color:var(--ink-2)}',
      '.bwx-caution.warn{background:#fdf5e9;border-color:#e8c796;color:#7d5014}',
      '.bwx-caution.danger{background:#fdecec;border-color:#f0b4b4;color:#992222}',
      'html[data-theme="dark"] .bwx-caution.warn{background:#3a2d1b;border-color:#5e4829;color:#f0c37e}',
      'html[data-theme="dark"] .bwx-caution.danger{background:#3d1f1f;border-color:#693232;color:#f29b9b}',
      '.bwx-fc{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:8px}',
      '.bwx-fci{display:flex;flex-direction:column;gap:2px;padding:6px 8px;border-radius:9px;background:var(--bg-soft);font-size:10.5px;color:var(--ink-2);min-width:0}',
      '.bwx-fci-top{display:flex;align-items:center;justify-content:space-between;width:100%;font-size:11px}',
      '.bwx-fci-top b{color:var(--ink);font-weight:800}'
    ].join('\n');
    document.head.appendChild(st);
  }

  function bwxEnsureCard(){
    const home = document.getElementById('pane-home');
    if(!home) return null;
    let card = document.getElementById('busanWxCard');
    if(!card){
      card = document.createElement('div');
      card.id = 'busanWxCard';
      card.className = 'bwx-card';
      card.setAttribute('aria-live', 'polite');
      home.appendChild(card);   /* 261219-916: 출근 정보가 최상단, 기상은 아래로 */
    }
    return card;
  }

  function bwxWindDir(deg){
    const n = bwxRawNum(deg);
    if(!isFinite(n)) return '';
    const dirs = ['북풍','북동풍','동풍','남동풍','남풍','남서풍','서풍','북서풍'];
    const norm = ((n % 360) + 360) % 360;
    return dirs[Math.round(norm / 45) % 8];
  }

  function bwxCodeInfo(code, precip){
    const c = bwxNum(code, 0);
    if(c >= 95) return { ico: '⛈️', txt: '천둥·번개' };
    if((c >= 71 && c <= 77) || c === 85 || c === 86) return { ico: '❄️', txt: '눈' };
    if((c >= 61 && c <= 67) || (c >= 80 && c <= 82)) return { ico: '🌧️', txt: '비' };
    if(c >= 51 && c <= 57) return { ico: '🌦️', txt: '이슬비' };
    if(c === 45 || c === 48) return { ico: '🌫️', txt: '안개' };
    if(c === 3) return { ico: '☁️', txt: '흐림' };
    if(c === 1 || c === 2) return { ico: '⛅', txt: '구름 조금' };
    if(bwxNum(precip,0) > 0) return { ico: '🌦️', txt: '약한 비' };
    return { ico: '☀️', txt: '맑음' };
  }

  function bwxAlertLevel(cur, prob){
    cur = bwxObj(cur); prob = bwxProb(prob);
    const wind = Math.max(0,bwxNum(cur.wind_speed_10m,0));
    const gusts = Math.max(0,bwxNum(cur.wind_gusts_10m,0));
    const precip = Math.max(0,bwxNum(cur.precipitation,0));
    const temp = cur.temperature_2m==null?NaN:bwxNum(cur.temperature_2m,NaN);
    const app = cur.apparent_temperature==null?NaN:bwxNum(cur.apparent_temperature,NaN);
    const code = bwxNum(cur.weather_code,0);

    const alerts = [];
    let level = 'ok';

    if(gusts >= 26 || wind >= 21){
      alerts.push('강풍경보급');
      level = 'danger';
    }else if(gusts >= 20 || wind >= 14){
      alerts.push('강풍주의보급');
      level = 'danger';
    }else if(gusts >= 14 || wind >= 9){
      alerts.push('강풍 주의');
      if(level === 'ok') level = 'warn';
    }

    if(code >= 95){
      alerts.push('뇌우 주의');
      level = 'danger';
    }
    if(precip >= 30){
      alerts.push('호우주의보급');
      level = 'danger';
    }else if(precip >= 1 || (prob != null && prob >= 60)){
      alerts.push('비·우산 필요');
      if(level === 'ok') level = 'warn';
    }
    if((code >= 71 && code <= 77) || code === 85 || code === 86){
      alerts.push('눈·결빙 주의');
      if(level === 'ok') level = 'warn';
    }
    if(!isNaN(temp)){
      if(temp <= -12){ alerts.push('한파 주의'); level = 'danger'; }
      else if(temp >= 33){ alerts.push('폭염 주의'); level = 'danger'; }
      else if(!isNaN(app) && app <= -5 && level === 'ok'){ alerts.push('체감 추위'); level = 'warn'; }
    }

    return {
      level: level,
      badge: alerts.length ? alerts[0] : '특보 없음 · 평온',
      summary: alerts.length ? alerts.join(' · ') : '특보 없음'
    };
  }

  function bwxWorkNote(cur, prob, alert){
    let shiftTxt = '';
    try{
      if(typeof entry === 'function'){
        const e = entry(new Date());
        if(e && e.t === 'night') shiftTxt = '오늘 야간 근무 · ';
        else if(e && e.t === 'day') shiftTxt = '오늘 주간 근무 · ';
        else if(e && e.t === 'rest') shiftTxt = '비번 퇴근길 · ';
      }
    }catch(e){}

    cur = bwxObj(cur); prob = bwxProb(prob); alert = bwxObj(alert);
    const wind = Math.max(0,bwxNum(cur.wind_speed_10m,0));
    const gusts = Math.max(0,bwxNum(cur.wind_gusts_10m,0));
    const precip = Math.max(0,bwxNum(cur.precipitation,0));
    const app = cur.apparent_temperature==null?NaN:bwxNum(cur.apparent_temperature,NaN);
    const code = bwxNum(cur.weather_code,0);

    if(gusts >= 20 || wind >= 14){
      return shiftTxt + '강한 바람이 불어요. 지상 구간·승강장 돌풍과 시설물 안전에 각별히 유의하세요.';
    }
    if(code >= 95){
      return shiftTxt + '천둥·번개 가능 구간이에요. 야외 이동 시 안전에 주의하세요.';
    }
    if((code >= 71 && code <= 77) || code === 85 || code === 86){
      return shiftTxt + '눈·노면 미끄럼이 우려돼요. 평소보다 10분 일찍 출발하세요.';
    }
    if(precip >= 1 || (prob != null && prob >= 60)){
      return shiftTxt + '비 소식이 있어요. 우산을 챙기고 도보 이동 여유를 5~10분 더 잡으세요.';
    }
    if(gusts >= 14 || wind >= 9){
      return shiftTxt + '바람이 다소 강해요. 지상 역사와 출퇴근길 돌풍에 유의하세요.';
    }
    if(!isNaN(app) && app <= 2){
      return shiftTxt + '체감 온도가 낮아요. 새벽·야간 교대 시 겉옷으로 보온을 챙기세요.';
    }
    if(alert.level === 'ok'){
      return shiftTxt + '바람·강수 특이사항 없이 안정적이에요. 안전하게 근무·이동하세요.';
    }
    return shiftTxt + '기상 변화를 확인하며 여유 있게 이동하세요.';
  }

  function bwxCurrentHourIndex(hourly){
    if(!hourly || !Array.isArray(hourly.time)) return -1;
    const d = new Date();
    const pad = n => String(n).padStart(2, '0');
    const k = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':00';
    return hourly.time.indexOf(k);
  }

  function bwxRender(){
    bwxInjectStyle();
    const card = bwxEnsureCard();
    if(!card) return;
    if(!_bwxPlace) _bwxPlace = bwxDefaultPlace();

    const placeButtons = Object.keys(BWX_PLACES).map(k =>
      '<button type="button" class="bwx-pbtn' + (k === _bwxPlace ? ' on' : '') + '" data-bwx-place="' + k + '">' + BWX_PLACES[k].label.replace('부산(', '').replace(')', '') + '</button>'
    ).join('');

    if(_bwxLoading && !_bwxData){
      card.innerHTML = '<div class="bwx-head"><div class="bwx-title">🌬️ 부산 실시간 기상</div><div class="bwx-places">' + placeButtons + '</div></div>'
        + '<div class="bwx-caution" style="margin-top:10px">부산 바람·기온·강수 정보를 불러오는 중이에요…</div>';
      bwxBindEvents(card);
      return;
    }

    if(_bwxErr || !_bwxData || !_bwxData.current){
      card.innerHTML = '<div class="bwx-head"><div class="bwx-title">🌬️ 부산 실시간 기상</div><div class="bwx-right"><div class="bwx-places">' + placeButtons + '</div><button type="button" class="bwx-ref" id="bwxRefBtn" title="새로고침">↻</button></div></div>'
        + '<div class="bwx-caution warn" style="margin-top:10px">부산 기상 정보를 불러오지 못했어요. 잠시 후 다시 눌러 주세요.</div>';
      bwxBindEvents(card);
      return;
    }

    const cur = _bwxData.current;
    const h = _bwxData.hourly || {};
    const hIdx = bwxCurrentHourIndex(h);
    const curProb = bwxProb((hIdx >= 0 && Array.isArray(h.precipitation_probability)) ? h.precipitation_probability[hIdx] : null);
    const info = bwxCodeInfo(cur.weather_code, cur.precipitation);
    const alert = bwxAlertLevel(cur, curProb);
    const wDir = bwxWindDir(cur.wind_direction_10m);
    const windMs = bwxFmt1(cur.wind_speed_10m);
    const gustMs = bwxFmt1(cur.wind_gusts_10m);
    const tempTxt = bwxTemp(cur.temperature_2m);
    const appTxt = bwxTemp(cur.apparent_temperature);
    const precTxt = bwxNum(cur.precipitation,0) > 0 ? bwxFmt1(cur.precipitation) + 'mm' : '0mm';
    const probTxt = curProb != null ? curProb + '%' : '—';

    const _updRaw = _bwxData.at ? new Date(_bwxData.at) : new Date(); const upd = isNaN(_updRaw.getTime()) ? new Date() : _updRaw;
    const updTxt = String(upd.getHours()).padStart(2, '0') + ':' + String(upd.getMinutes()).padStart(2, '0') + ' 기준';

    let fcHtml = '';
    if(hIdx >= 0 && Array.isArray(h.time)){
      const steps = [3, 6, 9];
      const items = steps.map(off => {
        const idx = hIdx + off;
        if(typeof h.time[idx] !== 'string') return '';
        const hh = h.time[idx].slice(11, 13) + '시';
        const fCode = Array.isArray(h.weather_code) ? h.weather_code[idx] : 0;
        const fPrec = Array.isArray(h.precipitation) ? h.precipitation[idx] : 0;
        const fProb = bwxProb(Array.isArray(h.precipitation_probability) ? h.precipitation_probability[idx] : null) || 0;
        const fTemp = Array.isArray(h.temperature_2m) ? bwxTemp(h.temperature_2m[idx]).replace('°','') : '—';
        const fWind = Array.isArray(h.wind_speed_10m) ? bwxFmt1(h.wind_speed_10m[idx]) : '—';
        const fIco = bwxCodeInfo(fCode, fPrec).ico;
        return '<div class="bwx-fci"><div class="bwx-fci-top"><span>' + hh + ' ' + fIco + '</span><b>' + fTemp + '°</b></div><span>' + fWind + 'm/s · ' + fProb + '%</span></div>';
      }).filter(Boolean);
      if(items.length) fcHtml = '<div class="bwx-fc">' + items.join('') + '</div>';
    }

    card.innerHTML = ''
      + '<div class="bwx-head">'
      + '  <div class="bwx-title">🌬️ 부산 기상</div>'
      + '  <div class="bwx-places">' + placeButtons + '</div>'
      + '  <div class="bwx-right">'
      + '    <span class="bwx-badge ' + alert.level + '">' + alert.badge + '</span>'
      + '    <button type="button" class="bwx-ref" id="bwxRefBtn" aria-label="기상 새로고침" title="새로고침">↻</button>'
      + '  </div>'
      + '</div>'
      + '<div class="bwx-main">'
      + '  <div class="bwx-tempbox">'
      + '    <span class="bwx-ico">' + info.ico + '</span>'
      + '    <div>'
      + '      <div class="bwx-temp">' + tempTxt + ' <span style="font-size:13px;font-weight:600;color:var(--ink-2)">체감 ' + appTxt + '</span></div>'
      + '      <div class="bwx-desc">' + BWX_PLACES[_bwxPlace].label + ' · ' + info.txt + '</div>'
      + '    </div>'
      + '  </div>'
      + '  <div class="bwx-time">Open-Meteo<br>' + updTxt + '</div>'
      + '</div>'
      + '<div class="bwx-grid">'
      + '  <div class="bwx-cell"><div class="bwx-clbl">바람</div><div class="bwx-cval">' + (wDir ? wDir + ' ' : '') + windMs + 'm/s</div><div class="bwx-csub">순간 ' + gustMs + 'm/s</div></div>'
      + '  <div class="bwx-cell"><div class="bwx-clbl">강수</div><div class="bwx-cval">' + precTxt + '</div><div class="bwx-csub">확률 ' + probTxt + '</div></div>'
      + '  <div class="bwx-cell"><div class="bwx-clbl">특보 판정</div><div class="bwx-cval">' + alert.summary + '</div><div class="bwx-csub">' + (alert.level === 'ok' ? '정상 근무 권장' : '주의 확인 필요') + '</div></div>'
      + '</div>'
      + '<div class="bwx-caution ' + (alert.level === 'ok' ? '' : alert.level) + '">' + bwxWorkNote(cur, curProb, alert) + '</div>'
      + fcHtml;

    bwxBindEvents(card);
  }

  function bwxBindEvents(card){
    card.querySelectorAll('[data-bwx-place]').forEach(btn => {
      btn.onclick = () => {
        const p = btn.getAttribute('data-bwx-place');
        if(p && BWX_PLACES[p] && p !== _bwxPlace){
          _bwxPlace = p;
          bwxLoad(false);
        }
      };
    });
    const ref = document.getElementById('bwxRefBtn');
    if(ref){
      ref.onclick = () => bwxLoad(true);
    }
  }

  async function bwxLoad(force){
    if(!_bwxPlace) _bwxPlace = bwxDefaultPlace();
    const cacheKey = BWX_CACHE_PFX + _bwxPlace;
    if(!force){
      try{
        const raw = JSON.parse(localStorage.getItem(cacheKey) || 'null');
        if(raw && raw.current && typeof raw.current==='object' && !Array.isArray(raw.current)){
          /* 261220-HQ662: 저장된 날씨 먼저 보여주고 오래됐으면 뒤에서 갱신 */
          _bwxData = raw;
          _bwxErr = false;
          bwxRender();
          const _bwxAge=(typeof raw.at==='number'&&isFinite(raw.at))?Date.now()-raw.at:-1;
          if(_bwxAge>=0 && _bwxAge < BWX_TTL_MS) return; /* 261220-2398: 미래 저장시각은 신선한 캐시로 보지 않음 */
        }
      }catch(e){}
    }
    _bwxLoading = true;
    _bwxErr = false;
    bwxRender();
    const coords = BWX_PLACES[_bwxPlace] || BWX_PLACES.bujeon;
    const url = 'https://api.open-meteo.com/v1/forecast?latitude=' + coords.lat
      + '&longitude=' + coords.lon
      + '&current=temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,wind_gusts_10m,wind_direction_10m'
      + '&hourly=temperature_2m,precipitation,precipitation_probability,weather_code,wind_speed_10m,wind_gusts_10m'
      + '&wind_speed_unit=ms&timezone=Asia%2FSeoul&forecast_days=2';
    try{
      const r = await fetch(url, { cache: 'no-store' });
      if(!r.ok) throw new Error('http ' + r.status);
      const j = await r.json();
      if(!j || !j.current) throw new Error('invalid');
      _bwxData = { at: Date.now(), current: j.current, hourly: j.hourly };
      _bwxErr = false;
      try{ localStorage.setItem(cacheKey, JSON.stringify(_bwxData)); }catch(e){}
    }catch(e){
      _bwxErr = !_bwxData;
    }finally{
      _bwxLoading = false;
      bwxRender();
    }
  }

  function bwxInit(){
    bwxInjectStyle();
    bwxEnsureCard();
    bwxLoad(false);
  }

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', bwxInit);
  }else{
    setTimeout(bwxInit, 0);
  }
  setInterval(() => bwxLoad(true), BWX_TTL_MS);
})();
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

/* ══════════ kr2: 도구 6종 ══════════ */
let EMG=null, FAULT=null;
/* 261220-1912D: 매뉴얼 자료·칸 모양이 깨져도 도구가 죽지 않게 */
function _sixObj(x){return (x&&typeof x==='object'&&!Array.isArray(x))?x:null;}
function _sixArr(x){return Array.isArray(x)?x:[];}
function _sixCards(x){return _sixArr(x).filter(c=>_sixObj(c));}
/* 261220-S2023D: 식사·수면 숫자는 범위 안일 때만, 깨지면 --:--로 그린다 */
function _sixStr(x){return typeof x==='string'?x:'';}
/* 261221-S1165A: 빈값·불리언·배열은 숫자로 바꾸지 않는다 */
function _sixRawNum(x){if(typeof x==='number')return x;if(typeof x!=='string')return NaN;const s=x.trim();return /^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)?Number(s):NaN;}
function _sixNum(x){const n=_sixRawNum(x);return isFinite(n)?Math.max(0,Math.min(1440,Math.round(n))):0;}
function _sixHm(m){const n=_sixRawNum(m);if(!isFinite(n))return '--:--';const r=((Math.round(n)%1440)+1440)%1440;return String(Math.floor(r/60)).padStart(2,'0')+':'+String(r%60).padStart(2,'0');}

async function loadManual(){
  if(EMG&&FAULT)return;
  try{
    const r=await fetch('/work-app/data.json',{cache:'no-cache'});
    const j=await r.json();
    EMG=_sixCards(_sixObj(j)?j.emergency_cards:null);
    FAULT=_sixCards(_sixObj(j)?j.fault_cards:null);
  }catch(e){EMG=[];FAULT=[];}
}

/* ── 비상 퀵카드 ── */
function renderEmg(){
  const g=document.getElementById('emgGrid'); if(!g)return;
  if(EMG===null){g.innerHTML='<div class="hint">불러오는 중…</div>';return;}
  EMG=_sixCards(EMG);
  if(!EMG.length){g.innerHTML='<div class="hint">매뉴얼을 불러오지 못했어요.</div>';return;}
  g.innerHTML=EMG.map((c,i)=>'<button class="ec" data-i="'+i+'"><b>'+esc(c.type||'비상')+'</b>'
    +'<span>'+(c.day?'35일차 '+c.day+'일':'')+'</span></button>').join('');
  g.querySelectorAll('.ec').forEach(b=>{
    b.onclick=()=>{
      const _iv=b.dataset.i; /* 261221-1951A 비상카드·연차일수 버튼값 빈값·지수·16진이면 첫 카드·0일 방지 */
      const c=(typeof _iv==='string'&&/^\d+$/.test(_iv.trim()))?_sixCards(EMG)[Number(_iv.trim())]:null;if(!c)return;
      const body=document.getElementById('emgBody');if(!body)return;
      if(body.style.display!=='none'&&body.dataset.i===b.dataset.i){
        body.style.display='none';body.dataset.i='';return;
      }
      body.dataset.i=b.dataset.i;
      body.style.display='block';
      body.innerHTML='<b>'+esc(c.type||'비상')+'</b>\n\n'+esc(c.flow||'');
    };
  });
}

/* ── 고장 조치 ── */
let fSys=null;
function renderFaultSys(){
  const box=document.getElementById('faultSys'); if(!box)return;
  if(FAULT===null)return;
  FAULT=_sixCards(FAULT);
  const sysList=[...new Set(FAULT.map(f=>f.system).filter(x=>typeof x==='string'&&x))];
  box.innerHTML='<button class="chip'+(fSys===null?' on':'')+'" data-s="">전체</button>'
    +sysList.map(x=>'<button class="chip'+(fSys===x?' on':'')+'" data-s="'+esc(x)+'">'+esc(x)+'</button>').join('');
  box.querySelectorAll('.chip').forEach(b=>{
    b.onclick=()=>{const _s=b.dataset.s||null; if(_s!==null&&sysList.indexOf(_s)<0)return; /* 261221-2115A 목록에 없는 계통이면 고장 목록 비어 보임 방지 */ fSys=_s;renderFaultSys();renderFaultList();};
  });
}
function renderFaultList(){
  const box=document.getElementById('faultList'); if(!box)return;
  const cnt=document.getElementById('faultCnt');
  if(FAULT===null){box.innerHTML='<div class="hint">불러오는 중…</div>';return;}
  FAULT=_sixCards(FAULT);
  const qEl=document.getElementById('faultQ');
  const q=String(qEl?qEl.value||'':'').trim().toLowerCase();
  let list=FAULT.slice();
  if(fSys)list=list.filter(f=>f.system===fSys);
  if(q)list=list.filter(f=>((f.system||'')+(f.symptom||'')+(f.action||'')).toLowerCase().includes(q));
  if(cnt)cnt.textContent='('+list.length+'/'+FAULT.length+')';
  if(!list.length){box.innerHTML='<div class="hint">찾는 고장이 없어요. 검색어를 줄여 보세요.</div>';return;}
  box.innerHTML=list.map(f=>'<div class="fcard">'
    +'<div class="fs">'+esc(f.system||'')+(f.day?' · '+f.day+'일차':'')+'</div>'
    +'<div class="fy">'+esc(f.symptom||'')+'</div>'
    +'<div class="fa">'+esc(f.action||'')+'</div></div>').join('');
}

/* ── 비는 시간 식사·휴식 창 (261216-252: 출근→첫 승차, 하차→다음 승차, 마지막 하차→퇴근) ── */
function mealWindows(dt){
  if(!dt||!isFinite(dt.getTime()))return null;
  const e=_sixObj(entry(dt))||{t:'off'};
  let num=null;
  if(e.t==='day'||e.t==='night')num=e.n;
  else if(e.t==='rest'&&e.prevNight)num=e.prevNight;
  if(!num)return null;
  const mi=t=>{const p=String(t||'').split(':').map(Number);return p[0]*60+(p[1]||0);};
  const base=mi((_sixObj(typeof ST!=='undefined'?ST:null)?ST[String(num)]:null)||'00:00');
  const legs=_sixArr((typeof diaLegsNorm==='function')?diaLegsNorm(dt,e):null).filter(l=>_sixObj(l)&&isFinite(_sixRawNum(l.off)));
  const out=[];
  const push=(fromOff,toOff,place,kind)=>{
    const min=Math.round(toOff-fromOff);
    if(min>=10)out.push({from:base+fromOff,to:base+toOff,min:min,place:place||'',kind:kind});
  };
  if(legs&&legs.length){
    const groups=[];let cur=null;
    legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
    push(0,groups[0][0].off,diaStnName(groups[0][0].from),'출근 뒤');
    for(let i=0;i<groups.length-1;i++){
      const last=groups[i][groups[i].length-1];
      const endOff=last.off+(last.end-last.start+1440)%1440;
      push(endOff,groups[i+1][0].off,diaStnName(diaWaitPlace(last.to,groups[i+1][0].from)),diaIsGyodae(last.to)?'하차 뒤':'회차 뒤');
    }
    const lastG=groups[groups.length-1],last=lastG[lastG.length-1];
    const lastEnd=last.off+(last.end-last.start+1440)%1440;
    const dtm=(typeof diaTimes==='function')?diaTimes(e):null;
    if(dtm&&dtm.e){
      let endOff=mi(dtm.e)-base;if(endOff<lastEnd)endOff+=1440;
      push(lastEnd,endOff,diaStnName(last.to),'퇴근 전');
    }
  }else{
    const off=S.office;
    const tr=(_sixObj(typeof DATA!=='undefined'?DATA:null)&&_sixObj(DATA.tr)&&_sixObj(DATA.tr[off]))||null;if(!tr)return null;
    const dk=dayKindFor(dt)==='토요일'?'토요일':dayKindFor(dt)==='공휴일'?'공휴일':'평일';
    const rows=_sixArr(_sixObj(tr[dk])?tr[dk][String(num)]:null).filter(r=>Array.isArray(r));
    if(!rows.length)return null;
    const boards=rows.map(r=>mi(r[1])).sort((a,b)=>a-b)
      .map(m=>{let o=m-base;if(o<-360)o+=1440;return o;}).sort((a,b)=>a-b);
    push(0,boards[0],stnLabel(off==='hopo'?'hopo':'gwangan'),'출근 뒤');
    for(let i=0;i<boards.length-1;i++)push(boards[i],boards[i+1],'','승차 사이(하차 자료 없음)');
  }
  out.sort((a,b)=>a.from-b.from);
  return {rows:out};
}
function mealLabel(r,isNight){
  r=_sixObj(r)||{min:0,to:0};
  const min=_sixNum(r.min);
  if(min>=240)return isNight?{cls:'',txt:'취침·대기'}:{cls:'good',txt:'긴 대기 · 식사 충분'};
  if(min>=70)return {cls:'good',txt:'식사 충분'};
  if(min>=45)return {cls:'good',txt:'식사 가능'};
  if(min>=30)return {cls:'warn',txt:'식사 촉박'};
  if(min>=25)return {cls:'warn',txt:'식사 촉박'};
  return {cls:'bad',txt:'식사 불가능'};
}
function renderMeal(dt){
  const box=document.getElementById('mealBox');if(!box)return;
  const w=mealWindows(dt);
  if(!w){box.innerHTML='';return;}
  const f=_sixHm;
  w.rows=_sixArr(w.rows).filter(r=>_sixObj(r));
  if(!w.rows.length){
    box.innerHTML='<div class="hint">10분 이상 비는 시간이 없어요.</div>';
    return;
  }
  box.innerHTML='<div class="meal">'+w.rows.map(r=>{
    const _et=(_sixObj(entry(dt))||{}).t; const L=mealLabel(r,_et==='night'||_et==='rest');
    return '<div class="mrow'+(L.cls?' '+L.cls:'')+'">'
      +'<span class="mt">'+f(r.from)+'~'+f(r.to)+'</span>'
      +'<span class="md">'+esc((_sixStr(r.place)?_sixStr(r.place)+' · ':'')+_sixStr(r.kind))+'</span>'
      +'<span class="mn">'+_sixNum(r.min)+'분 · '+L.txt+'</span></div>';
  }).join('')+'</div>';
}

/* ── 야간 전 수면 계획 ── */
function renderSleep(dt){
  const box=document.getElementById('sleepBox'); if(!box)return;
  const e=_sixObj(entry(dt))||{t:'off'};
  if(e.t!=='night'){box.innerHTML='';return;}
  const _n=Number(e.n); if(!Number.isInteger(_n)||_n<1||_n>99){box.innerHTML='';return;}
  const st=_sixObj(typeof ST!=='undefined'?ST:null)?ST[String(_n)]:null;
  const _m=/^(\d{1,2}):([0-5]\d)$/.exec(typeof st==='string'?st:'');
  if(!_m||Number(_m[1])>23){box.innerHTML='';return;}
  const [sh,sm]=[Number(_m[1]),Number(_m[2])];
  const start=sh*60+sm;
  // 261216-269 야간 기상은 출근 1시간 전 → 그 7시간 전 취침
  const wake=start-60;
  const bed=wake-7*60;
  const f=_sixHm;
  box.innerHTML='<div class="sleepbox">'
    +'<b>'+String(_n).padStart(2,'0')+'DIA 야간</b> · 출근 <b>'+_sixHm(start)+'</b><br>'
    +'· 취침 <b>'+f(bed)+'</b> (7시간 수면 기준)<br>'
    +'· 기상 <b>'+f(wake)+'</b> (출근 1시간 전)<br>'
    +'· 출발 <b>'+f(start-40)+'</b> (집에서 40분 여유)<br>'
    +'<span style="font-size:11.5px">밤새 근무하니 낮잠 20~30분을 더하면 좋아요.</span></div>';
}

/* ── 연차 시뮬레이터 (보상·촉진·연차) ──
   규칙(지우님 2026-12-15 확인):
   · 보상휴가 = 6개/년, 매해 3월~다음 해 2월 사용
   · 촉진휴가 = 6개, 연차 = 6개, 둘 다 1월~12월 사용
   · 연차는 안 쓰면 수당으로 지급, 촉진은 소멸
   · 야간·비번은 휴가 1일로 하루를 뺀다
   · S·S 근무에서 야간 배정은 이틀 전 주1에 운용이 정한다.
     그 S에 휴가를 내려면 주간·주간으로 처리돼 휴가 2일이 든다
     (보상 2개 또는 촉진 2개로도 가능)
*/
let lvN = 1, lvKind = 'promo';

const LV_KIND = {
  promo:  {name: '촉진', cls: 'promo',  limit: 6, period: '1~12월', lose: '안 쓰면 소멸'},
  annual: {name: '연차', cls: 'annual', limit: 6, period: '1~12월', lose: '안 쓰면 수당'},
  comp:   {name: '보상', cls: 'comp',   limit: 6, period: '3월~다음 해 2월', lose: '이월 없음'}
};

/* 그날 근무를 빼는 데 드는 휴가 일수 */
function leaveCost(dt) {
  const e = _sixObj(entry(dt)) || {t:'off'};
  if (e.t === 'standby') {
    // S 다음 날이 야간이면 주1에 배정되므로 주간·주간 2일 처리
    const nx = _sixObj(entry(addD(dt, 1))) || {t:'off'};
    if (nx.t === 'night') return { cost: 2, why: '다음 날 야간 배정이라 휴가 2개를 써야 해요' };
    return { cost: 1, why: 'S 근무 하루를 쉬는 거예요' };
  }
  if (e.t === 'day' || e.t === 'night' || e.t === 'rest') {
    return { cost: 1, why: ((_sixObj(typeof KIND!=='undefined'?KIND:null)&&KIND[e.t])||'근무') + ' 근무 하루를 쉬는 거예요' };
  }
  if (e.t === 'd1' || e.t === 'd2') return { cost: 1, why: '대기 근무 하루를 쉬는 거예요' };
  return { cost: 0, why: '원래 쉬는 날이라 휴가를 안 써도 돼요' };
}

function lvRange() {
  const el = document.getElementById('lvDate');
  const d = el ? el.value : '';
  if (!d) return null;
  const base = D(d);
  if (!isFinite(base.getTime())) return null;
  const n = Math.min(4, Math.max(1, Math.floor(Number(lvN)) || 1));
  const list = [];
  for (let i = 0; i < n; i++) list.push(addD(base, i));
  return { base, list };
}

function renderLeave() {
  const box = document.getElementById('lvResult');
  if (!box) return;
  const r = lvRange();
  if (!r) { box.innerHTML = '<div class="hint">날짜를 고르세요.</div>'; return; }

  // 휴가 일수 합계 + 근무별 근거
  let cost = 0;
  const rows = r.list.map(dt => {
    const c = leaveCost(dt);
    cost += c.cost;
    const wd = ['일','월','화','수','목','금','토'][dt.getDay()];
    return { dt, wd, ...c, badge: label(entry(dt), dt) };
  });

  // 연속 휴무 계산 (휴가 낸 날 + 앞뒤 원래 쉬는 날)
  const taken = new Set(r.list.map(d => key(d)));
  let s0 = r.base;
  for (let g = 0; g < 60; g++) {
    const p = addD(s0, -1), e = entry(p);
    if (taken.has(key(p)) || e.t === 'off' || e.t === 'd2' || e.t === 'rest') s0 = p;
    else break;
  }
  let e0 = r.list[r.list.length - 1];
  for (let g = 0; g < 60; g++) {
    const n = addD(e0, 1), e = entry(n);
    if (taken.has(key(n)) || e.t === 'off' || e.t === 'd2' || e.t === 'rest') e0 = n;
    else break;
  }
  const total = Math.round((e0 - s0) / 86400000) + 1;
  const restDays = total - lvN;
  const k = LV_KIND[lvKind];
  const f = d => String(d.getMonth() + 1).padStart(2, '0') + '/' + String(d.getDate()).padStart(2, '0');
  const wd = d => ['일','월','화','수','목','금','토'][d.getDay()];
  const over = cost > k.limit;

  const ex = cost === 0
    ? '예: ' + f(r.base) + '(' + wd(r.base) + ')은 원래 쉬는 날이라 휴가를 안 써도 돼요.'
    : '예: ' + f(r.base) + '(' + wd(r.base) + ')부터 ' + lvN + '일을 내면 ' + k.name + ' ' + cost + '개를 쓰고, '
      + f(s0) + '(' + wd(s0) + ')부터 ' + f(e0) + '(' + wd(e0) + ')까지 모두 ' + total + '일 연속으로 쉬어요.';
  box.innerHTML =
    '<div class="hint" style="margin-bottom:10px">' + ex + '</div>'
    + '<div class="lvsum">'
    + '<div class="lvbig">' + cost + '개<span>써요</span></div>'
    + '<div class="lvside"><b>' + k.name + '</b>는 1년에 ' + k.limit + '개까지예요. 이번에 ' + cost + '개를 써요.'
    + (over ? '<br><span class="lvwarn">가진 ' + k.limit + '개보다 많이 써야 해요</span>' : '')
    + '<br><span class="lvmuted">' + k.period + '에 써요 · ' + k.lose + '</span></div>'
    + '</div>'
    + '<div class="lvchain">'
    + '<div class="lvchainh"><b>모두 ' + total + '일 연속으로 쉬어요</b> '
    + '<span class="lvmuted">' + f(s0) + '(' + wd(s0) + ')부터 ' + f(e0) + '(' + wd(e0) + ')까지</span></div>'
    + '<div class="lvmuted">' + (restDays > 0
        ? '그중 앞뒤로 원래 쉬는 날이 ' + restDays + '일 붙어요'
        : '앞뒤로 붙는 쉬는 날은 없어요') + '</div>'
    + '</div>'
    + '<div class="lvcosts">'
    + rows.map(x => '<div class="lvrow"><span class="lvd">' + f(x.dt) + '(' + x.wd + ')</span>'
        + '<span class="lvb">' + (x.badge || '-') + '</span>'
        + '<span class="lvc' + (x.cost >= 2 ? ' two' : x.cost === 0 ? ' zero' : '') + '">'
        + (x.cost === 0 ? '안 써도 쉼' : '휴가 ' + x.cost + '개') + '</span></div>'
        + '<div class="lvwhy">' + x.why + '</div>').join('')
    + '</div>';
  renderLvPresets();
}

/* ── 261217-111: 자주 쓰는 휴가 조합 프리셋 ──
   기본으로 촉진 1일·연차 1일·연차 2일·보상 1일을 놓고, 지금 고른 조합을 저장해 둘 수 있다.
   저장한 조합은 S.lvPresets(폰 저장)에만 남고 백업 파일에도 들어간다. */
function lvPresetLabel(p){
  const k = LV_KIND[p && p.k] || LV_KIND.promo;
  const n = Number(p ? p.n : 1);
  return k.name + ' ' + (isFinite(n) && n > 0 ? n : 1) + '일';
}
function lvPresetUse(p){
  if (!p) return;
  lvKind = LV_KIND[p.k] ? p.k : 'promo';
  const n = Number(p.n);
  lvN = (n >= 1 && n <= 4) ? n : 1;
  const segK = document.getElementById('lvKind');
  if (segK) segK.querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.k === lvKind));
  const segN = document.getElementById('lvN');
  if (segN) segN.querySelectorAll('button').forEach(x => x.classList.toggle('on', +x.dataset.n === lvN));
  renderLeave();
  toast(lvPresetLabel(p) + ' 조합을 불러왔어요');
}
function renderLvPresets(){
  const box = document.getElementById('lvPresets');
  if (!box) return;
  const own = _sixCards(typeof lvPresets==='function'?lvPresets():null);
  const chip = (p, tag) => '<span class="lvpreset">'
    + '<button class="chip" data-lvp="' + tag + '">' + esc(lvPresetLabel(p)) + '</button>'
    + (tag.charAt(0) === 'o'
        ? '<button class="lvpx" data-lvpdel="' + tag.slice(1) + '" aria-label="' + esc(lvPresetLabel(p)) + ' 지우기">✕</button>'
        : '')
    + '</span>';
  box.innerHTML = _sixCards(typeof LV_PRESET_DEF!=='undefined'?LV_PRESET_DEF:null).map((p, i) => chip(p, 'd' + i)).join('')
    + own.map((p, i) => chip(p, 'o' + i)).join('');
  box.querySelectorAll('[data-lvp]').forEach(b => {
    b.onclick = () => {
      const tag = b.dataset.lvp || '';
      const _m = /^([do])(0|[1-9][0-9]*)$/.exec(tag); /* 261221-2000D·261221-1700E 깨진 조합 버튼값(빈값·16진 포함)은 첫 조합으로 열지 않는다 */
      if (!_m) return;
      const i = Number(_m[2]);
      const _list = _m[1] === 'o' ? own : _sixCards(typeof LV_PRESET_DEF!=='undefined'?LV_PRESET_DEF:null);
      if (i >= _list.length) return;
      lvPresetUse(_list[i]);
    };
  });
  box.querySelectorAll('[data-lvpdel]').forEach(b => {
    b.onclick = () => {
      const _dv = b.dataset.lvpdel;
      if (typeof _dv !== 'string' || !/^(0|[1-9][0-9]*)$/.test(_dv)) return; /* 261221-2000D·261221-1700E 깨진 삭제 버튼값(빈값·16진 포함)은 첫 조합을 지우지 않는다 */
      const i = Number(_dv);
      if (i >= own.length) return;
      lvPresetDel(i);
      renderLvPresets();
      try { renderRecentInfo(); } catch (e) {}
      toast('저장한 조합을 지웠어요');
    };
  });
  const note = document.getElementById('lvPresetNote');
  if (note) {
    const nm = (LV_KIND[lvKind] || LV_KIND.promo).name;
    note.innerHTML = '지금 고른 <b>' + nm + ' ' + lvN + '일</b>을 저장해 두면 다음에 한 번에 불러올 수 있어요.'
      + ' 저장한 조합은 이 폰에만 남고, 지우면 바로 사라져요.';
  }
  const sv = document.getElementById('btnLvPresetSave');
  if (sv) sv.onclick = () => {
    if (lvPresetAdd(lvKind, lvN)) {
      renderLvPresets();
      try { renderRecentInfo(); } catch (e) {}
      toast(lvPresetLabel({ k: lvKind, n: lvN }) + ' 조합을 저장했어요');
    } else {
      toast('이미 있는 조합이에요');
    }
  };
}

/* ── 261217-111: 최근 선택 기억 지우기 (설정 · 동료 화면) ── */
function renderRecentInfo(){
  const c = memoryCount();
  const tot = c.mates + c.dia + c.preset;
  const info = document.getElementById('recentInfo');
  if (info) {
    info.innerHTML = tot
      ? '이 폰에만 저장돼 있어요 · 최근 고른 동료 <b>' + c.mates + '명</b> · 다이아 <b>' + c.dia + '개</b> · 저장한 휴가 조합 <b>' + c.preset + '개</b>'
      : '지금은 기억해 둔 선택이 없어요. 동료 등록·근무 바꾸기·휴가 계산기에서 고른 값이 여기에 쌓여요.';
  }
  const doClear = () => {
    const cc = memoryCount();
    const t = cc.mates + cc.dia + cc.preset;
    if (!t) { toast('지울 기억이 없어요'); return; }
    if (!confirm('최근 고른 동료·다이아와 저장한 휴가 조합을 지울까요?\n교번표와 바꾼 기록은 그대로 남아요.')) return;
    clearMemory();
    renderRecentInfo();
    try { renderLvPresets(); } catch (e) {}
    try { renderMate(); syncMateSelect(); } catch (e) {}
    try { refreshChange(); } catch (e) {}
    toast('기억해 둔 선택을 지웠어요');
  };
  ['btnRecentClear', 'btnRecentClear2'].forEach(id => {
    const b = document.getElementById(id);
    if (!b) return;
    b.disabled = !tot;
    b.style.opacity = tot ? '' : '0.78';
    b.onclick = doClear;
  });
}

/* 연차 사용 현황 — 연도별 한도와 남은 개수 */
function renderLeaveYear() {
  renderProfDates(false);
  const box = document.getElementById('lvYear');
  if (!box) return;
  const now = new Date();
  const y = now.getFullYear();
  const lbl = document.getElementById('lvYearLbl');
  if (lbl) lbl.textContent = y + '년';

  // 보상 기간: 3월~다음 해 2월 → 3월 이전이면 전년 3월 시작
  const compStartY = now.getMonth() >= 2 ? y : y - 1;
  const compFrom = new Date(compStartY, 2, 1);
  const compTo = new Date(compStartY + 1, 2, 0); /* 2월 마지막 날(윤년 29일 포함) */

  const segs = [
    { k: 'promo', from: new Date(y, 0, 1), to: new Date(y, 11, 31) },
    { k: 'annual', from: new Date(y, 0, 1), to: new Date(y, 11, 31) },
    { k: 'comp', from: compFrom, to: compTo }
  ];

  box.innerHTML = segs.map(sg => {
    const k = LV_KIND[sg.k];
    const f = d => (d.getMonth() + 1) + '/' + d.getDate();
    const left = Math.max(0, Math.round((sg.to - now) / 86400000));
    return '<div class="lvyear"><div class="lvyh"><b>' + k.name + '</b>'
      + '<span class="lvmuted">' + f(sg.from) + '~' + f(sg.to) + '</span></div>'
      + '<div class="lvyb"><span class="lvynum">' + k.limit + '</span>개</div>'
      + '<div class="lvmuted">' + (left > 0 ? '남은 기간 ' + left + '일 · ' + k.lose : '기간이 끝났어요') + '</div>'
      + '</div>';
  }).join('');

  const hint = document.getElementById('lvYearHint');
  if (hint) hint.textContent = '촉진과 연차는 1월부터 12월 사이에, 보상은 3월부터 다음 해 2월 사이에 써요. 촉진은 안 쓰면 사라지고, 연차는 안 쓰면 돈으로 돌려받아요. 실제로 몇 개 썼는지는 앱이 모르니, 1년에 몇 개까지인지만 보여 드려요.';
}

function renderLeaveOpts() {
  const sel = document.getElementById('lvDate');
  if (!sel) return;
  const t = new Date(); t.setHours(0, 0, 0, 0);
  dateOptions(sel, key(t), 120);
  sel.onchange = renderLeave;

  const seg = document.getElementById('lvN');
  if (seg) seg.querySelectorAll('button').forEach(b => {
    b.classList.toggle('on', +b.dataset.n === lvN);
    b.onclick = () => {
      const _nv=b.dataset.n;const _n=(typeof _nv==='string'&&/^[1-4]$/.test(_nv.trim()))?Number(_nv.trim()):null;
      if(_n===null)return;lvN=_n;
      seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', +x.dataset.n === lvN));
      renderLeave();
    };
  });

  const segK = document.getElementById('lvKind');
  if (segK) segK.querySelectorAll('button').forEach(b => {
    b.classList.toggle('on', b.dataset.k === lvKind);
    b.onclick = () => {
      const _lk=b.dataset.k; if(_lk!=='promo'&&_lk!=='annual'&&_lk!=='comp')return; /* 261221-2110E 촉진·연차·보상 아니면 휴가 계산 깨짐 방지 */ lvKind = _lk;
      segK.querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.k === lvKind));
      renderLeave();
    };
  });

  renderLeave();
  renderLvPresets();
  renderLeaveYear();
}

/* ── 연간 통계 (작년 대비) ── */
function yearCount(y){
  let work=0,night=0,holWk=0,hours=0;
  for(let m=0;m<12;m++){
    const first=new Date(y,m,1), last=new Date(y,m+1,0);
    for(let d=new Date(first);d<=last;d=addD(d,1)){
      const e=entry(d);
      if(e.t==='day'||e.t==='night'){
        work++;
        if(e.t==='night')night++;
        const dow=d.getDay();
        if(dow===0||dow===6||isHol(key(d)))holWk++;
        const t=diaTimes(e);
        /* 261222-SHIFT-STAT1: 연간 근무시간도 다이아 근무시간(d) 합으로 맞춘다 */
        if(t&&t.d){
          const [dh,dm]=String(t.d).split(':').map(Number);
          if(isFinite(dh)&&isFinite(dm))hours+=dh*60+dm;
        }
      }
    }
  }
  return {work,night,holWk,hours};
}
function renderYear(){
  const box=document.getElementById('yrGrid'); if(!box)return;
  const y=(stY===null?new Date().getFullYear():stY);
  const a=yearCount(y), b=yearCount(y-1);
  const d=(cur,prev)=>{const v=cur-prev;return v===0?{t:'그대로',c:'same'}:v>0?{t:'+'+v,c:'up'}:{t:String(v),c:'dn'};};
  const rows=[
    ['총 근무일',a.work+'일',d(a.work,b.work)],
    ['야간',a.night+'회',d(a.night,b.night)],
    ['휴일 근무',a.holWk+'일',d(a.holWk,b.holWk)],
    ['총 근무시간',Math.floor(a.hours/60)+'시간',d(Math.round(a.hours/60),Math.round(b.hours/60))]
  ];
  box.innerHTML=rows.map(([l,v,dd])=>'<div class="rc2"><div class="rv2">'+v+'</div>'
    +'<div class="rl2">'+l+'</div>'
    +'<div class="rd2 '+dd.c+'">'+dd.t+' <span style="font-weight:600;opacity:.7">작년 '+(y-1)+'</span></div></div>').join('');
  const note=document.getElementById('yrNote');
  if(note)note.textContent=y+'년과 '+(y-1)+'년 비교예요. 작년 값은 주기 계산으로 채운 값이라 실제와 다를 수 있어요.';
}

/* ── 교번표 그림으로 저장 ── */
async function exportImage(){
  const box=document.getElementById('days');
  if(!box){toast('달력이 없어요');return;}
  try{
    const w=1080, cellW=Math.floor((w-40)/7), cellH=130;
    const c=document.createElement('canvas');
    c.width=w; c.height=150+cellH*6+60;
    const g=c.getContext('2d');
    g.fillStyle='#faf9f5'; g.fillRect(0,0,c.width,c.height);
    g.fillStyle='#1f1e1c'; g.font='bold 44px sans-serif';
    g.fillText(viewY+'년 '+(viewM+1)+'월', 28, 68);
    g.fillStyle='#8a857c'; g.font='20px sans-serif';
    g.fillText((officeLabel(S.office))+' · '+(S.my||''), 28, 100);
    const wk=['일','월','화','수','목','금','토'];
    g.font='bold 20px sans-serif';
    wk.forEach((x,i)=>{g.fillStyle=i===0?'#b8695a':i===6?'#5c7596':'#8a857c';
      g.textAlign='center';g.fillText(x,28+cellW*i+cellW/2,140);});
    g.textAlign='left';
    const first=new Date(viewY,viewM,1), lastDay=new Date(viewY,viewM+1,0).getDate();
    const startWd=first.getDay();
    const COL={day:'#e3efdc',night:'#e4e9f6',rest:'#e6edf7',off:'#eceae6',standby:'#fbeedd',d1:'#f3eef7',d2:'#eceae6'};
    const TXT={day:'#3f6b2c',night:'#3a4f8a',rest:'#3f5f9e',off:'#7d786f',standby:'#a8622f',d1:'#7a5f92',d2:'#7d786f'};
    let idx=startWd;
    for(let d=1;d<=lastDay;d++,idx++){
      const col=idx%7, row=Math.floor(idx/7);
      const x=28+cellW*col, y=150+cellH*row;
      const dt=new Date(viewY,viewM,d), e=entry(dt);
      g.fillStyle=COL[e.t]||'#f0efec';
      g.beginPath();
      const r=10, bw=cellW-8, bh=cellH-10;
      g.roundRect(x+4,y+4,bw,bh,r); g.fill();
      g.fillStyle='#8a857c'; g.font='17px sans-serif';
      g.fillText(String(d), x+12, y+26);
      g.fillStyle=TXT[e.t]||'#7d786f'; g.font='bold 26px sans-serif';
      g.textAlign='center';
      g.fillText(label(e,dt), x+4+bw/2, y+62);
      const st=startTime(e,dt);
      if(st){g.fillStyle='#1f1e1c'; g.font='bold 22px sans-serif';
        g.fillText(st, x+4+bw/2, y+92);}
      const dg=diaTag(e);
      if(dg){g.fillStyle='#8a857c'; g.font='16px sans-serif';
        g.fillText(dg, x+4+bw/2, y+114);}
      g.textAlign='left';
    }
    const url=c.toDataURL('image/png');
    const a=document.createElement('a');
    a.href=url; a.download='교번표_'+viewY+'_'+String(viewM+1).padStart(2,'0')+'.png';
    document.body.appendChild(a);a.click();document.body.removeChild(a);
    toast('교번표 그림을 저장했어요');
  }catch(e){toast('그림 저장에 실패했어요');}
}

function WALK_MIN(){const m=_sixObj(typeof SUBWAY!=='undefined'?SUBWAY:null)?_sixObj(SUBWAY.meta):null;const n=_sixRawNum(m?m.walk_home_bujeon:null);return isFinite(n)&&n>0&&n<=180?n:15;} /* 261221-S1231A 참값·배열·16진수 걷는시간 둔갑 방지, 시간표 무변경 */
function doBackup(){
  const data={v:5,office:S.office,jo:S.jo,my:S.my,uid:S.uid||'',emp:S.emp||'',hireDate:S.hireDate||'',soloDate:S.soloDate||'',ov:S.ov,font:S.font||null,theme:S.theme,memo:S.memo,mates:S.mates,matePats:S.matePats||[],recent:S.recent||{},lvPresets:S.lvPresets||[],ddays:S.ddays,pay:S.pay,uplan:S.uplan||null,ui:S.ui||null,commute:S.commute||null,at:new Date().toISOString()};
  const blob=new Blob([JSON.stringify(data,null,1)],{type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);
  a.download='교번표_백업_'+key(new Date())+'.json';
  document.body.appendChild(a);a.click();document.body.removeChild(a);
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  toast('백업 파일을 내려받았어요');
}
function doRestore(file){
  if(!file){toast('파일을 읽지 못했어요');return;}
  const fr=new FileReader();
  fr.onload=()=>{
    try{
      const d=JSON.parse(fr.result);
      if(!_sixObj(d))throw 0;
      if(_sixObj(d.ov))S.ov=d.ov;
      if(d.office)setOffice(d.office);
      if(d.jo)S.jo=d.jo;
      if(typeof d.my==='string')S.my=d.my;
      if(typeof d.uid==='string')S.uid=d.uid;
      if(typeof d.emp==='string')S.emp=d.emp;
      if(typeof d.hireDate==='string')S.hireDate=d.hireDate;
      if(typeof d.soloDate==='string')S.soloDate=d.soloDate;
      if(d.font!==undefined)S.font=d.font;
      if(d.theme)S.theme=d.theme;
      if(_sixObj(d.memo))S.memo=d.memo;
      if(Array.isArray(d.mates))S.mates=d.mates;
      if(Array.isArray(d.matePats))S.matePats=d.matePats;
      if(_sixObj(d.recent))S.recent=d.recent;
      if(Array.isArray(d.lvPresets))S.lvPresets=d.lvPresets;
      if(Array.isArray(d.ddays))S.ddays=d.ddays.filter(keepDday);
      if(_sixObj(d.pay))S.pay=d.pay;
      if(_sixObj(d.uplan))S.uplan=d.uplan;
      if(_sixObj(d.ui)){S.ui=Object.assign({},_sixObj(S.ui)||{},d.ui);try{applyUiStyle();}catch(e){}}
      if(_sixObj(d.commute))S.commute=d.commute;
      save();applyTheme();renderCommuteSet();renderCal();renderSet();renderTeam();/* 기념일 제거 */renderMate();syncMateSelect();renderMeetSeg();renderStat();renderProfDates(true);renderLeaveYear();
      try{renderLvPresets();renderRecentInfo();refreshChange();}catch(e){}
      closePop('backupPop');
      toast('백업을 복원했어요');
    }catch(e){toast('파일을 읽지 못했어요')}
  };
  fr.readAsText(file);
}




/* 261217-123: 출근 준비물 체크, 야간 수면 계획(기상=출근 1시간 전), 식사 시간, 퇴근 후 운동을
   근무표와 함께 시각화(초록 완료 / 주황 남음 / 빨강 놓침 + 수면·식사·운동 시간 막대). */

const WL_DEF_PREP = [
  { id: 'prep_id', name: '사원증·운전면허증', scope: 'work' },
  { id: 'prep_key', name: '열쇠·무전기·손전등', scope: 'work' },
  { id: 'prep_water', name: '물·도시락·간식', scope: 'work' },
  { id: 'prep_charger', name: '충전기·보조배터리', scope: 'work' },
  { id: 'prep_night', name: '안대·귀마개·여벌옷', scope: 'night' },
  { id: 'prep_rest', name: '수분 보충·가벼운 정리', scope: 'off' }
];

let WL_LAST_AT = Date.now();
let WL_TIMER = null;
let WL_OPEN_STATE = {};

function wlStore() {
  if (!S.workLife || typeof S.workLife !== 'object') {
    S.workLife = { checks: {}, customPrep: [] };
  }
  if (!S.workLife.checks || typeof S.workLife.checks !== 'object') S.workLife.checks = {};
  if (!Array.isArray(S.workLife.customPrep)) S.workLife.customPrep = [];
  return S.workLife;
}

function wlToMin(hhmm) {
  /* 261220-S1953D: 범위 밖 시각(25:99·-1:30)은 분으로 바꾸지 않는다 */
  /* 261221-S1163A: 앞부분만 잘라 보지 않고 전체 모양·초 범위까지 검사한다 */
  if (!hhmm || typeof hhmm !== 'string') return null;
  const m = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(hhmm.trim());
  if (!m) return null;
  const h = Number(m[1]), mi = Number(m[2]), se = m[3] == null ? 0 : Number(m[3]);
  if (h > 23 || mi > 59 || se > 59) return null;
  return h * 60 + mi;
}

function wlFmtMin(m) {
  /* 261221-S1166A: 빈값·불리언·배열은 숫자로 바꾸지 않는다 */
  const raw = (typeof m === 'number') ? m : (typeof m === 'string' && /^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(m.trim()) ? Number(m.trim()) : NaN);
  if (!isFinite(raw)) return '--:--';
  const n = ((Math.round(raw) % 1440) + 1440) % 1440;
  return String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0');
}

function wlNowMin() {
  const n = new Date();
  return n.getHours() * 60 + n.getMinutes();
}

function wlFullStn(name) {
  if (!name) return '';
  if (name === '양산' || name === '양산역') return '양산중앙역';
  return String(name).replace(/(^|[\s·])양산(?=[\s·]|$)/g, '$1양산중앙역');
}

/* 특정 날짜의 근무 생활 데이터(단일 출처: 카드 숫자·막대·목록 모두 이 배열에서 계산) */
function buildWorkLifeData(dt) {
  const d = new Date(dt);
  d.setHours(0, 0, 0, 0);
  const dk = key(d);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const dayDiff = Math.round((d - today) / 86400000);
  const nowM = wlNowMin();

  const e = entry(d);
  const t = diaTimes(e);
  const isWork = (e.t === 'day' || e.t === 'night');
  const isNight = (e.t === 'night');
  const isRest = (e.t === 'rest');
  const st = wlStore();
  const checkedMap = st.checks[dk] || {};

  const sMin = (t && t.s) ? wlToMin(t.s) : null;
  let eMin = (t && t.e) ? wlToMin(t.e) : null;
  if (sMin !== null && eMin !== null && eMin <= sMin) eMin += 1440;

  // 1) 근무 막대
  const lanes = [];
  if (isWork && sMin !== null && eMin !== null) {
    lanes.push({
      kind: 'work',
      label: '근무',
      start: sMin,
      end: eMin,
      text: wlFmtMin(sMin) + '~' + wlFmtMin(eMin) + (isNight ? ' (익일)' : ''),
      note: shiftName(e)
    });
  } else if (isRest && eMin !== null) {
    lanes.push({
      kind: 'work',
      label: '퇴근',
      start: Math.max(0, eMin - 120),
      end: eMin,
      text: '~' + wlFmtMin(eMin) + ' 퇴근',
      note: '전날 야간'
    });
  } else {
    lanes.push({
      kind: 'work',
      label: '근무',
      start: null,
      end: null,
      text: shiftName(e),
      note: '쉬는 날'
    });
  }

  // 2) 수면 계획 (기상 = 출근 1시간 전 규칙 유지)
  let sleepStart = null, sleepEnd = null, sleepText = '', sleepSub = '';
  if (isNight && sMin !== null) {
    sleepEnd = sMin - 60;         // 출근 1시간 전 기상
    sleepStart = sleepEnd - 420;  // 7시간 수면 기준
    sleepText = wlFmtMin(sleepStart) + '~' + wlFmtMin(sleepEnd);
    sleepSub = '기상 ' + wlFmtMin(sleepEnd) + ' (출근 1시간 전) · 낮잠 20~30분 권장';
  } else if (e.t === 'day' && sMin !== null) {
    sleepEnd = sMin - 60;         // 출근 1시간 전 기상
    sleepStart = sleepEnd - 420;  // 7시간 수면 기준
    sleepText = wlFmtMin(sleepStart) + '~' + wlFmtMin(sleepEnd);
    sleepSub = '기상 ' + wlFmtMin(sleepEnd) + ' (출근 1시간 전)';
  } else if (isRest && eMin !== null) {
    sleepStart = (eMin % 1440) + 60;
    sleepEnd = sleepStart + 270;  // 회복 수면 4시간 30분
    sleepText = wlFmtMin(sleepStart) + '~' + wlFmtMin(sleepEnd);
    sleepSub = '퇴근 뒤 회복 수면 (4시간 30분)';
  } else {
    sleepStart = 23 * 60;
    sleepEnd = 31 * 60;
    sleepText = '23:00~07:00';
    sleepSub = '충분한 수면으로 리듬 유지';
  }
  lanes.push({
    kind: 'sleep',
    label: '수면',
    start: sleepStart,
    end: sleepEnd,
    text: sleepText,
    note: sleepSub
  });

  // 3) 식사 시간 (기존 mealWindows 단일 출처 연동)
  let mealStart = null, mealEnd = null, mealText = '', mealSub = '';
  const mw = (typeof mealWindows === 'function') ? mealWindows(d) : null;
  if (isWork && mw && mw.rows && mw.rows.length) {
    const pick = mw.rows.find(r => r.min >= 45 && r.min < 240)
      || mw.rows.find(r => r.min >= 25 && r.min < 240)
      || mw.rows[0];
    if (pick) {
      mealStart = pick.from;
      mealEnd = Math.min(pick.to, pick.from + 60);
      const pl = wlFullStn(pick.place);
      mealText = wlFmtMin(pick.from) + '~' + wlFmtMin(pick.to);
      mealSub = (pl ? pl + ' · ' : '') + pick.kind + ' (' + pick.min + '분)';
    }
  }
  if (mealStart === null) {
    if (isRest) {
      mealStart = 14 * 60; mealEnd = 15 * 60;
      mealText = '14:00~15:00';
      mealSub = '회복 수면 뒤 첫 식사';
    } else if (isWork && sMin !== null) {
      mealStart = sMin - 120; mealEnd = sMin - 75;
      mealText = wlFmtMin(mealStart) + '~' + wlFmtMin(mealEnd);
      mealSub = '출근 전 식사';
    } else {
      mealStart = 12 * 60; mealEnd = 13 * 60;
      mealText = '12:00~13:00';
      mealSub = '규칙적인 식사 시간';
    }
  }
  lanes.push({
    kind: 'meal',
    label: '식사',
    start: mealStart,
    end: mealEnd,
    text: mealText,
    note: mealSub
  });

  // 4) 퇴근 후 운동
  let exStart = null, exEnd = null, exText = '', exSub = '';
  if (e.t === 'day' && eMin !== null) {
    exStart = eMin + 45;
    exEnd = exStart + 45;
    exText = wlFmtMin(exStart) + '~' + wlFmtMin(exEnd);
    exSub = '퇴근 뒤 45분 운동 (귀가 후 시작)';
  } else if (isNight && eMin !== null) {
    const nextEnd = eMin % 1440;
    exStart = nextEnd + 360; // 퇴근 + 회복수면 뒤
    exEnd = exStart + 35;
    exText = '익일 ' + wlFmtMin(exStart) + '~' + wlFmtMin(exEnd);
    exSub = '야간 퇴근·회복 수면 뒤 가벼운 운동 35분';
  } else if (isRest) {
    exStart = 16 * 60; exEnd = 16 * 60 + 40;
    exText = '16:00~16:40';
    exSub = '회복 수면 뒤 가벼운 걷기·스트레칭';
  } else {
    exStart = 10 * 60; exEnd = 11 * 60;
    exText = '10:00~11:00';
    exSub = '쉬는 날 여유 운동 60분';
  }
  lanes.push({
    kind: 'exercise',
    label: '운동',
    start: exStart,
    end: exEnd,
    text: exText,
    note: exSub
  });

  // 5) 체크리스트 항목 생성 (수면·식사·운동만, 출근준비물 제거 261218-10152)
  const items = [];
  items.push({
    id: 'life_sleep',
    group: '수면',
    name: isNight ? '야간 수면 계획 (기상 출근 1시간 전)' : (isWork ? '출근 전 수면' : '회복·충분한 수면'),
    time: sleepText,
    deadline: (sleepEnd !== null && sleepEnd < 1440) ? sleepEnd : 1439
  });
  items.push({
    id: 'life_meal',
    group: '식사',
    name: '식사 챙기기',
    time: mealText + (mealSub ? ' · ' + mealSub : ''),
    deadline: (mealEnd !== null && mealEnd < 1440) ? mealEnd : 1439
  });
  items.push({
    id: 'life_exercise',
    group: '운동',
    name: isWork ? '퇴근 후 운동' : '오늘 운동·스트레칭',
    time: exText,
    deadline: (exEnd !== null && exEnd < 1440 && !isNight) ? exEnd : 1439
  });

  // 상태 판정 (초록 완료 / 주황 남음 / 빨강 놓침)
  items.forEach(it => {
    if (checkedMap[it.id]) {
      it.status = 'done';
    } else if (dayDiff < 0 || (dayDiff === 0 && it.deadline !== null && nowM > it.deadline)) {
      it.status = 'missed';
    } else {
      it.status = 'todo';
    }
  });

  // 정렬: 놓친 것(빨강) → 남은 것(주황) → 완료(초록)
  const ord = { missed: 0, todo: 1, done: 2 };
  items.sort((a, b) => ord[a.status] - ord[b.status]);

  // 숫자 단일 출처
  const total = items.length;
  const done = items.filter(x => x.status === 'done').length;
  const missed = items.filter(x => x.status === 'missed').length;
  const todo = items.filter(x => x.status === 'todo').length;

  return {
    dateKey: dk,
    dt: d,
    entry: e,
    lanes,
    items,
    counts: { total, done, todo, missed },
    pct: {
      done: total ? Math.round(done / total * 100) : 0,
      todo: total ? Math.round(todo / total * 100) : 0,
      missed: total ? Math.round(missed / total * 100) : 0
    }
  };
}

/* 24시간 축(00~24시) 위에 겹치지 않는 가로 막대 세그먼트 생성 */
function wlBarSegments(start, end) {
  const _wlNum=v=>(typeof v==='number'&&isFinite(v))?v:((typeof v==='string'&&/^-?\d+(\.\d+)?$/.test(v.trim()))?Number(v.trim()):NaN); /* 261221-1622C 빈문자·참값·16진·배열 막대값이 엉뚱한 시간으로 보임 방지 */
  if (!isFinite(_wlNum(start)) || !isFinite(_wlNum(end))) return [];
  start = _wlNum(start); end = _wlNum(end);
  let s = ((start % 1440) + 1440) % 1440;
  let dur = end - start;
  if (dur <= 0) dur = 60;
  if (dur > 1440) dur = 1440;
  const segs = [];
  if (s + dur <= 1440) {
    segs.push({ left: (s / 1440) * 100, width: Math.max(3, (dur / 1440) * 100) });
  } else {
    const first = 1440 - s;
    const second = dur - first;
    segs.push({ left: (s / 1440) * 100, width: Math.max(2.5, (first / 1440) * 100) });
    segs.push({ left: 0, width: Math.max(2.5, (second / 1440) * 100) });
  }
  return segs;
}

function wlStatusLabel(st) {
  if (st === 'done') return '완료';
  if (st === 'missed') return '놓침';
  return '남음';
}

function wlFreshText() {
  const d = new Date(WL_LAST_AT);
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  const stale = (Date.now() - WL_LAST_AT) > 5 * 60 * 1000;
  return '마지막 갱신 ' + hh + ':' + mm + (stale ? ' · 낡음' : '');
}

/* 근무 생활 카드 HTML 생성 (홈 & 달력 상세 공용) */
function workLifeCardHTML(dt, mode) {
  const data = buildWorkLifeData(dt);
  const c = data.counts;
  const p = data.pct;
  const dk = data.dateKey;
  const detKey = (mode || 'home') + '_' + dk;
  const isOpen = (detKey in WL_OPEN_STATE) ? !!WL_OPEN_STATE[detKey] : (mode === 'sheet' || c.missed > 0);
  const isAdmin = !!(S.ui && S.ui.admin);

  // 상단 요약 배지
  let topBadge = '';
  if (c.todo > 0) {
    topBadge = '<span class="wl-bdg wl-b-todo">남음 ' + c.todo + '</span>';
  } else {
    topBadge = '<span class="wl-bdg wl-b-done">준비 완료</span>';
  }

  const progHtml = '';

  // 수면·식사·운동·근무 24시간 막대 (겹침 방지 4레인)
  const lanesHtml = '<div class="wl-lanes">'
    + '<div class="wl-axis"><span>00시</span><span>06시</span><span>12시</span><span>18시</span><span>24시</span></div>'
    + data.lanes.map(ln => {
      const segs = wlBarSegments(ln.start, ln.end);
      const bars = segs.map(sg => '<i class="wl-bar wl-k-' + ln.kind + '" style="left:' + sg.left.toFixed(1) + '%;width:' + sg.width.toFixed(1) + '%"></i>').join('');
      return '<div class="wl-lane">'
        + '<div class="wl-lh"><span class="wl-lk wl-k-' + ln.kind + '">' + esc(ln.label) + '</span>'
        + '<span class="wl-lt">' + esc(ln.text) + '</span></div>'
        + '<div class="wl-track">' + (bars || '<span class="wl-track-empty">' + esc(ln.note) + '</span>') + '</div>'
        + (ln.note && bars ? '<div class="wl-lnote">' + esc(ln.note) + '</div>' : '')
        + '</div>';
    }).join('')
    + '</div>';

  // 체크리스트 항목 (놓친 것 먼저)
  const listHtml = '<div class="wl-list">'
    + data.items.map(it => {
      const chk = it.status === 'done' ? ' checked' : '';
      return '<label class="wl-item wl-st-' + it.status + '">'
        + '<input type="checkbox" class="wl-chk" data-wl-date="' + dk + '" data-wl-id="' + esc(it.id) + '"' + chk + '>'
        + '<span class="wl-ibody">'
        + '<span class="wl-iname">' + esc(it.name) + '</span>'
        + '<span class="wl-itime">' + esc(it.group) + ' · ' + esc(it.time) + '</span>'
        + '</span>'
        + '<span class="wl-ibdg wl-b-' + it.status + '">' + wlStatusLabel(it.status) + '</span>'
        + '</label>';
    }).join('')
    + '</div>';

  // 준비물 빠른 추가 + 관리자 초기화
  const ctrlHtml = ''
    + '<div class="wl-foot">'
    + '<span class="wl-fresh" id="wlFresh_' + (mode || 'home') + '">' + wlFreshText() + '</span>'
    + '<div class="wl-fbtns">'
    + '<button type="button" class="wl-mini-btn" data-wl-refresh="1">새로고침</button>'
    + (isAdmin ? '<button type="button" class="wl-mini-btn wl-mini-dan admin-only" data-wl-reset="' + dk + '">오늘 초기화</button>' : '')
    + '</div></div>';

  return '<div class="wl-card" data-wl-card="' + (mode || 'home') + '" data-wl-date="' + dk + '">'
    + '<div class="wl-head">'
    + '<div class="wl-ttl"><b>오늘 근무 생활</b><span class="wl-sub">' + esc(shiftName(data.entry)) + ' · ' + (data.dt.getMonth() + 1) + '/' + data.dt.getDate() + '(' + WD[data.dt.getDay()] + ')</span></div>'
    + topBadge
    + '</div>'
    + progHtml
    + lanesHtml
    + '</div>';
}

function bindWorkLifeEvents(container) {
  if (!container) return;
  container.querySelectorAll('.wl-det').forEach(det => {
    const k = det.dataset.wlDet;
    const syncLbl = () => {
      const ch = det.querySelector('.wl-chev');
      if (ch) ch.textContent = det.open ? '접기' : '펼치기';
    };
    syncLbl();
    det.addEventListener('toggle', () => {
      if (k) WL_OPEN_STATE[k] = det.open;
      syncLbl();
    });
  });

  container.querySelectorAll('.wl-chk').forEach(chk => {
    chk.onchange = () => {
      const dk = chk.dataset.wlDate;
      const id = chk.dataset.wlId;
      const _wm=/^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof dk==='string'?dk:'');if(!_wm||new Date(+_wm[1],+_wm[2]-1,+_wm[3]).getDate()!==+_wm[3]||typeof id!=='string'||!/^[A-Za-z0-9_-]{1,64}$/.test(id))return; /* 261221-2035E 깨진 날짜·항목이면 엉뚱한 날 체크 저장 방지 */
      const st = wlStore();
      st.checks[dk] = st.checks[dk] || {};
      st.checks[dk][id] = !!chk.checked;
      WL_LAST_AT = Date.now();
      save();
      refreshWorkLifeAll();
    };
  });

  container.querySelectorAll('[data-wl-add-btn]').forEach(btn => {
    btn.onclick = () => {
      const dk = btn.dataset.wlAddBtn;
      const _am=/^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof dk==='string'?dk:''); if(!_am||+_am[2]<1||+_am[2]>12||new Date(+_am[1],+_am[2]-1,+_am[3]).getDate()!==+_am[3])return; /* 261221-2120A 깨진 날짜면 추가·초기화 오알림 방지 */
      const inp = container.querySelector('[data-wl-add-in="' + dk + '"]');
      const val = (inp && inp.value || '').trim();
      if (!val) { toast('추가할 준비물 이름을 넣어 주세요'); return; }
      const st = wlStore();
      st.customPrep.push({ id: 'c_' + Date.now(), name: val, scope: 'work' });
      WL_LAST_AT = Date.now();
      save();
      toast('준비물을 추가했어요');
      refreshWorkLifeAll();
    };
  });

  container.querySelectorAll('[data-wl-refresh]').forEach(btn => {
    btn.onclick = () => {
      WL_LAST_AT = Date.now();
      refreshWorkLifeAll();
      toast('근무 생활 상태를 새로고침했어요');
    };
  });

  container.querySelectorAll('[data-wl-reset]').forEach(btn => {
    btn.onclick = () => {
      const dk = btn.dataset.wlReset;
      const _rm=/^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof dk==='string'?dk:''); if(!_rm||+_rm[2]<1||+_rm[2]>12||new Date(+_rm[1],+_rm[2]-1,+_rm[3]).getDate()!==+_rm[3])return;
      const st = wlStore();
      delete st.checks[dk];
      WL_LAST_AT = Date.now();
      save();
      toast('오늘 체크를 초기화했어요');
      refreshWorkLifeAll();
    };
  });
}

function renderHomeMemo(){
  const box=document.getElementById('homeMemo'); if(!box)return;
  const dt=new Date(); dt.setHours(0,0,0,0); const k=key(dt);
  const memo=(S.memo&&S.memo[k])||{text:''};
  /* 261222-SHIFT-DIA1: 운동·수면·근무 막대는 빼고, 사업 사이 쉬는 시간만
     기존 식사 규칙(mealWindows·mealLabel)으로 밥 먹을 수 있는지 체크해 보여 준다. */
  let bar='';
  try{
    const w=(typeof mealWindows==='function')?mealWindows(dt):null;
    const rows=(w&&Array.isArray(w.rows))?w.rows.filter(r=>r&&r.min>=10):[];
    if(rows.length){
      const f=t=>{const m=((Math.round(t)%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');};
      bar='<div class="restwins"><div class="rw-h">사업 사이 쉬는 시간</div>'
        +rows.map(r=>{
          const _et=(typeof entry==='function'?(entry(dt)||{}).t:''); const _isN=_et==='night'||_et==='rest';
          const L=(typeof mealLabel==='function')?mealLabel(r,_isN):{cls:'',txt:''};
          const can=L.cls==='good'?'🍚 밥 가능':(L.cls==='warn'?'🍚 '+L.txt:(r.min>=240?(_isN?'취침·대기':'🍚 밥 가능'):'밥 어려움'));
          return '<div class="rw-row"><span class="rw-t">'+f(r.from)+'~'+f(r.to)+'</span>'
            +'<span class="rw-p">'+esc((r.place||'')+(r.kind?' · '+r.kind:''))+'</span>'
            +'<span class="rw-m">'+r.min+'분 · '+can+'</span></div>';
        }).join('')+'</div>';
    }
  }catch(e){}
  box.innerHTML='<div class="home-memo hp-card"><div class="hm-row"><b>📝 오늘 메모</b><small>달력 날짜 메모와 같아요</small></div>'
    +'<textarea id="homeMemoText" rows="2" maxlength="90" placeholder="간단히 적어 두세요">'+esc(memo.text||'')+'</textarea>'
    +'<div class="hm-row" style="margin-top:8px"><small>'+k+'</small><button type="button" class="btn pri" id="homeMemoSave" style="width:auto;padding:7px 14px">저장</button></div>'+bar+'</div>';
  const b=document.getElementById('homeMemoSave');
  if(b)b.onclick=()=>{
    /* 261220-S2225A: 칸이 없으면 기존 메모를 건드리지 않고 중단, memo 모양이 깨졌으면 빈 객체로 복구 */
    const el=document.getElementById('homeMemoText');
    if(!el||typeof el.value!=='string'){toast('메모 칸을 찾지 못해 저장하지 않았어요');return;}
    const t=el.value.split('\n').slice(0,3).join('\n');
    if(!S.memo||typeof S.memo!=='object'||Array.isArray(S.memo))S.memo={};
    if(t.trim())S.memo[k]={text:t,color:(S.memo[k]&&S.memo[k].color)||''}; else delete S.memo[k];
    save();renderCal();toast('메모를 저장했어요');
  };
  const hb=document.querySelector('nav button[data-p="home"] .wl-nav-dot'); if(hb)hb.remove();
}
function renderWorkLifeHome(){renderHomeMemo();}
function updateWorkLifeNavBadge(){const b=document.querySelector('nav button[data-p="home"] .wl-nav-dot');if(b)b.remove();}
function refreshWorkLifeAll(){renderHomeMemo();}

/* 관리자 모드 적용 (일반 화면에서 관리자 전용 설정 숨김) */
function applyAdminMode() {
  const on = !!(S.ui && S.ui.admin);
  document.documentElement.setAttribute('data-admin', on ? '1' : '0');
  const chk = document.getElementById('uiAdminMode');
  if (chk) chk.checked = on;
  const note = document.getElementById('adminModeNote');
  if (note) note.textContent = on
    ? '관리자 모드가 켜져 있어요. 백업·복원, 엑셀 가져오기, 초기화 메뉴가 보여요.'
    : '기본은 꺼짐이에요. 켜면 백업·복원, 엑셀 가져오기, 초기화 메뉴가 나타나요.';
}

function initWorkLifeAuto() {
  applyAdminMode();
  const chk = document.getElementById('uiAdminMode');
  if (chk && !chk.dataset.bound) {
    chk.dataset.bound = '1';
    chk.onchange = () => {
      S.ui = S.ui || {};
      S.ui.admin = !!chk.checked;
      save();
      applyAdminMode();
      refreshWorkLifeAll();
      toast(S.ui.admin ? '관리자 모드를 켰어요' : '관리자 모드를 껐어요');
    };
  }
  if (!WL_TIMER) {
    WL_TIMER = setInterval(() => {
      // 입력 중이면 덮어쓰지 않음
      const act = document.activeElement;
      if (act && act.classList && act.classList.contains('wl-add-in')) return;
      WL_LAST_AT = Date.now();
      refreshWorkLifeAll();
    }, 30000);
  }
  window.addEventListener('storage', ev => {
    if (ev.key === LSKEY) {
      try { load(); } catch (e) {}
      WL_LAST_AT = Date.now();
      applyAdminMode();
      refreshWorkLifeAll();
    }
  });
}
window.addEventListener('load', () => setTimeout(() => { initWorkLifeAuto(); renderWorkLifeHome(); }, 150));
/* ── 다이아 시간표 그림(앱에서 직접 그린다) ────────────────
   원본 규칙: 그날의 요일 종류(평일/토요일/공휴일) 표를 쓰되,
   야간은 '전날 종류 → 오늘 종류' 전환으로 표가 갈린다.
   비번은 전날 야간 표를 그대로 쓴다. */
function dayKindOf(dt){
  const k=key(dt);
  if(isHol(k))return '공휴일';
  const w=dt.getDay();
  if(w===0)return '공휴일';     // 원본은 일요일도 공휴일 표
  if(w===6)return '토요일';
  return '평일';
}
function kindLabel(k){return k==='평일'?'평일':k==='토요일'?'토요일':'휴일'}
function trTable(office,kind,n){
  const off=(typeof TR!=='undefined'&&TR&&typeof TR==='object')?TR[office]:null;if(!off||typeof off!=='object')return null;
  return (off[kind]||{})[String(n)]||null;
}
// 야간 전환: 전날 종류 → 오늘 종류
function nightKindPair(dt){
  const y=new Date(dt);y.setDate(y.getDate()-1);
  return [dayKindOf(y),dayKindOf(dt)];
}
function rowsFor(office,dt,e){
  // e: 그날 근무(비번이면 prevNight 사용)
  if(!e||typeof e!=='object'||!dt||isNaN(new Date(dt).getTime()))return null;
  let n=null,t=e.t,note='';
  if(t==='day'||t==='night')n=e.n;
  else if(t==='rest'&&e.prevNight){n=e.prevNight;t='night';note='전날 야간에서 이어짐';}
  if(!n)return null;
  const today=dayKindOf(dt);
  if(t==='day')return {kind:today,rows:trTable(office,today,n),note:''};
  // 야간: 오늘 표를 기본으로, 전날과 다르면 전환 표기가 된다
  const y=new Date(dt);y.setDate(y.getDate()-1);
  const yk=dayKindOf(y);
  const rows=trTable(office,today,n);
  const conv=(yk!==today)?(kindLabel(yk)+' → '+kindLabel(today)):'';
  return {kind:today,rows,note:conv||note,conv:conv};
}
function _diaTimeParts(t){const m=/^(\d{1,2}):([0-5]\d)(?::([0-5]\d))?$/.exec(typeof t==='string'?t.trim():'');if(!m||Number(m[1])>29)return null;return [Number(m[1]),Number(m[2]),Number(m[3]||0)];}
function _diaEsc(x){return String(x==null?'':x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function hhmm(t){
  const p=_diaTimeParts(t);if(!p)return '--:--';
  return String(p[0]).padStart(2,'0')+':'+String(p[1]).padStart(2,'0');
}
function toMin(t){const p=_diaTimeParts(t);return p?p[0]*60+p[1]+p[2]/60:null}
function drawDia(office,dt,e){
  const info=rowsFor(office,dt,e);
  if(!info||!info.rows||!info.rows.length)return null;
  const rows=info.rows;
  // 시간순 정렬: 출고는 새벽(이른 시각), 승차는 저녁
  // 야간은 저녁 승차 → 다음 날 새벽 출고 순서다. 새벽(<12시) 항목은 출고로 본다.
  const isNight=(e.t==='night'||(e.t==='rest'&&e.prevNight));
  const items=(Array.isArray(rows)?rows:[]).filter(r=>Array.isArray(r)&&typeof r[0]==='string'&&toMin(r[1])!==null).map(([st,tm])=>{
    let m=toMin(tm);
    if(isNight&&m<12*60){m+=1440;st='출고';}
    return {st:st.slice(0,10),tm,min:m};
  });
  if(!items.length)return null;
  items.sort((a,b)=>a.min-b.min);
  // 첫 출고 ~ 마지막 승차+구간
  const first=items[0], last=items[items.length-1];
  const t0=first.min, t1=last.min+45;
  const span=Math.max(t1-t0,60);
  const H=132, W=318, L=46, R=W-10, PAD=20;
  const yOf=m=>PAD+((m-t0)/span)*(H-PAD*2);
  let svg='';
  // 세로 시간축
  svg+='<line x1="'+(L+18)+'" y1="'+(PAD-4)+'" x2="'+(L+18)+'" y2="'+(H-PAD+8)+'" stroke="#dcd8cf" stroke-width="1.5"/>';
  // 라벨이 겹치지 않게 최소 15px 간격을 벌린다
  let prevY=-99;
  items.forEach(it=>{
    let y=yOf(it.min);
    if(y-prevY<15)y=prevY+15;
    it._y=y;prevY=y;
  });
  items.forEach((it,i)=>{
    const y=it._y;
    const isOut=it.st==='출고';
    const col=isOut?'#c96442':'#5c7c4a';
    const bg=isOut?'#f5e9e3':'#eef2e8';
    svg+='<circle cx="'+(L+18)+'" cy="'+y.toFixed(1)+'" r="4" fill="'+col+'"/>';
    // 시간 라벨
    svg+='<text x="'+(L+10)+'" y="'+(y+4).toFixed(1)+'" text-anchor="end" font-size="11.5" font-weight="700" fill="'+col+'">'+hhmm(it.tm)+'</text>';
    // 가로선
    svg+='<line x1="'+(L+26)+'" y1="'+y.toFixed(1)+'" x2="'+(R-32)+'" y2="'+y.toFixed(1)+'" stroke="'+col+'" stroke-width="1.5" stroke-opacity=".5" stroke-dasharray="'+(i%2?'3 3':'0')+'"/>';
    // 구분 배지 (선 오른쪽 끝)
    svg+='<rect x="'+(R-30)+'" y="'+(y-8.5).toFixed(1)+'" width="30" height="17" rx="5" fill="'+bg+'"/>';
    svg+='<text x="'+(R-15)+'" y="'+(y+3.5).toFixed(1)+'" text-anchor="middle" font-size="9.5" font-weight="700" fill="'+col+'">'+_diaEsc(it.st)+'</text>';
  });

  const _hn=Number(e.n||e.prevNight);const head=(e.t==='day'?'주간':e.t==='night'?'야간':'비번')+' '+(isFinite(_hn)&&_hn>0?String(Math.min(Math.floor(_hn),99)).padStart(2,'0'):'--')+'DIA';
  let html='<div class="diabox">';
  html+='<div class="diah"><b>'+head+'</b>';
  if(info.conv)html+='<span class="diacv">'+info.conv+'</span>';
  html+='<span class="diak">'+kindLabel(info.kind)+' 표</span></div>';
  html+='<svg viewBox="-24 -16 '+(W+48)+' '+(H+32)+'" class="diasvg" preserveAspectRatio="xMidYMid meet">'+svg+'</svg>';
  if(info.note&&!info.conv)html+='<div class="hint" style="margin-top:6px">'+info.note+'</div>';
  html+='</div>';
  return html;
}


/* ── 근무 시간대 뱃지 (운용조 기준) ───────────────────── */
function diaTimes(e, dt){
  /* 261222-SHIFT-STAT1: DIA_T 시각은 시:분:초다. 입구에서 시:분으로 맞춰
     집계·수당·동료 화면이 전부 같은 값을 읽게 한다(초를 못 읽어 근무시간 0이 되던 문제). */
  const _norm=d=>d?Object.assign({},d,{s:hhmm(d.s)||d.s,e:hhmm(d.e)||d.e,d:hhmm(d.d)||d.d}):null;
  if(e.t==='day'||e.t==='night'){
    const d=DIA_T[String(e.n)];
    if(d&&d.s){
      // 261219-916: 요일별 정본(평일56·토54·휴50) 출근시각이 있으면 그 값을 쓴다.
      try{
        const _dt=dt||(e._dt)||null;
        const _s=stFor(e.n,_dt||new Date());
        if(_s && _s!==d.s) return _norm(Object.assign({}, d, {s:_s}));
      }catch(_){}
      return _norm(d);
    }
  }
  if(e.t==='rest'&&e.prevNight){
    const d=DIA_T[String(e.prevNight)];
    if(d&&d.s)return Object.assign(_norm(d),{rest:true});
  }
  if(e.t==='d1')return _norm(DIA_T['D1']||null);
  if(e.t==='d2')return null;
  return null;
}
function shiftTimeBand(e){
  const t=diaTimes(e);
  if(!t)return '';
  if(e.t==='rest')return '비번 · 전날 야간 '+hhmm(t.e)+' 퇴근';
  const kind=e.t==='day'?'주간':e.t==='night'?'야간':e.t==='d1'?'대기1':e.t==='d2'?'대기2':'';
  const over=(e.t==='night');
  return kind+' '+hhmm(t.s)+' 출근 ~ '+hhmm(t.e)+' 퇴근'+(over?' (익일)':'');
}
/* ── 261215-157: 다이아 시간표 SVG (추출 데이터 shift_dia.json 기반) ── */
let DIA_D=null;
function diaKindKey(dt){const k=dayKindOf(dt);return k==='토요일'?'saturday':k==='공휴일'?'holiday':'weekday';}
/* 261222-SHIFT-DIA1: 구간 시각은 시:분:초로 들어온다. 입구에서 시:분으로 맞춰
   그림·조각·대기 계산이 전부 같은 값을 쓰게 한다(NaN·역전 방지). */
function _diaHm(t){const p=_diaTimeParts(t);return p?String(p[0]).padStart(2,'0')+':'+String(p[1]).padStart(2,'0'):t;}
function diaRec(office,dt,n){
  if(!DIA_D||!DIA_D[office])return null;
  const by=DIA_D[office][diaKindKey(dt)];
  if(!by)return null;
  const rec=by[String(Number(n))]||by[String(n)]||null;
  if(!rec||!Array.isArray(rec.legs))return rec;
  return Object.assign({},rec,{
    legs:rec.legs.map(l=>Object.assign({},l,{dep:_diaHm(l.dep),arr:_diaHm(l.arr)})),
    marks:(rec.marks||[]).map(mk=>Object.assign({},mk,{at:_diaHm(mk.at)}))
  });
}
function diaHour(t){const p=_diaTimeParts(t);return p?p[0]:null;}
function diaSvgHTML(rec,kindKey,n,dt){
  const legs=((rec&&rec.legs)||[]).map(l=>{
    const toMin=t=>{const m=/^(\d{1,2}):([0-5]\d)(?::([0-5]\d))?$/.exec(typeof t==='string'?t.trim():'');return (m&&Number(m[1])<=29)?Number(m[1])*60+Number(m[2])+Number(m[3]||0)/60:NaN;}; /* 261221-2030A 다이아 그림 시각 깨진 표기면 구간·대기 엉뚱한 계산 방지 */
    let dep=l.dep,arr=l.arr,from=l.fromStation,to=l.toStation;
    const _dur=(toMin(arr)-toMin(dep)+1440)%1440,_rdur=(toMin(dep)-toMin(arr)+1440)%1440;
    if(_rdur<_dur&&_rdur<180){[dep,arr]=[arr,dep];[from,to]=[to,from];}
    return Object.assign({},l,{dep:dep,arr:arr,fromStation:from,toStation:to});
  });
  if(!legs.length)return '';
  // 조각으로 묶기: 승차에서 다음 승차 전까지가 한 조각
  const pieces=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];pieces.push(cur);}cur.push(l);});
  const W=414;
  /* 역 순서는 설정(PLACE_CFG.diaStations)으로 바꿀 수 있다. 자료에 있는 역이
     순서표에 없으면 뒤에 붙여 선 위치와 역 기둥이 어긋나지 않게 한다. */
  const _cfgStn=(typeof PLACE_CFG!=='undefined'&&PLACE_CFG&&Array.isArray(PLACE_CFG.diaStations))
    ?PLACE_CFG.diaStations.filter(x=>typeof x==='string'&&x):[];
  const STN=_cfgStn.length>=2?_cfgStn.slice():['양산','호포','광안','장산'];
  legs.forEach(l=>{[l.fromStation,l.toStation].forEach(st=>{if(st&&!STN.includes(st))STN.push(st);});});
  const SX={};STN.forEach((k,i)=>{SX[k]=Math.round(96+(338-96)*(STN.length<2?0:i/(STN.length-1)));});
  const toMin=t=>{const m=/^(\d{1,2}):([0-5]\d)(?::([0-5]\d))?$/.exec(typeof t==='string'?t.trim():'');return (m&&Number(m[1])<=29)?Number(m[1])*60+Number(m[2])+Number(m[3]||0)/60:NaN;};
  const sm=(rec&&rec.summary)||{};
  const rows=[['영업','회송','계'],['운전','준비','대기'],['편승','감시','합계']];
  const markCount=piece=>{const f=piece[0],l=piece[piece.length-1];
    return (rec.marks||[]).filter(mk=>mk&&mk.at===l.arr).length;};
  const startMarkCount=piece=>{const f=piece[0],l=piece[piece.length-1];
    return (rec.marks||[]).filter(mk=>mk&&mk.at===f.dep&&mk.at!==l.arr).length;};
  const waitOf=pi=>{
    if(pi>=pieces.length-1)return null;
    const last=pieces[pi][pieces[pi].length-1],next=pieces[pi+1][0];
    let gap=toMin(next.dep)-toMin(last.arr);if(gap<0)gap+=1440;
    return (isFinite(gap)&&gap>=20)?{gap:gap,last:last,next:next}:null;
  };
  const pieceH=pieces.map((p,pi)=>50+p.length*54+markCount(p)*20+startMarkCount(p)*30+12+(waitOf(pi)?30:0));
  const H=76+pieceH.reduce((a,b)=>a+b,0)+14+rows.length*20+30;
  const val=k=>{let v=sm[k];if(!v&&k==='계')v=sm['합계'];if(!v&&k==='합계')v=sm['계'];return v?String(v):'–';};
  let s='<rect x="8" y="8" width="'+(W-16)+'" height="'+(H-16)+'" rx="18" fill="#fffdf8" stroke="#e7dcc8"/>';
  STN.forEach(k=>{
    s+='<text x="'+SX[k]+'" y="42" text-anchor="middle" font-size="16" font-weight="800" fill="#2e2619">'+diaStnName(k)+'</text>';
    s+='<line x1="'+SX[k]+'" y1="52" x2="'+SX[k]+'" y2="'+(H-120)+'" stroke="#f0e6d2" stroke-dasharray="3 5"/>';
  });
  const isPrevDia=dt&&key(addD(dt,1))===key(new Date());
  const isTodayDia=dt&&(key(dt)===key(new Date())||isPrevDia);
  const nowMinDia=new Date().getHours()*60+new Date().getMinutes();
  const legState=l=>{
    if(!isTodayDia)return 'future';
    let d=toMin(l.dep),a=toMin(l.arr),now=nowMinDia;
    if(a<d)a+=1440;
    if(isPrevDia&&now<720&&d>1080)now+=1440;
    if(now>=d&&now<=a)return 'now';
    return a<now?'past':'future';
  };
  let y=76;
  pieces.forEach((piece,pi)=>{
    const first=piece[0],last=piece[piece.length-1];
    // 조각 머리: 어디서 타고 어디서 내리는지
    s+='<rect x="20" y="'+y+'" width="'+(W-40)+'" height="30" rx="10" fill="#f3ecd9"/>';
    s+='<text x="32" y="'+(y+20)+'" font-size="13.5" font-weight="800" fill="#2e2619">'
      +(pi+1)+'조각 · '+esc(diaStnName(first.fromStation))+' '+diaStartWord(first.fromStation)+' '+esc((first.dep||'').slice(0,5))
      +' → '+esc(diaStnName(last.toStation))+' '+diaEndWord(last.toStation,pi===pieces.length-1)+' '+esc((last.arr||'').slice(0,5))+'</text>';
    y+=50;
    let startMarks=0;
    (rec.marks||[]).forEach(mk=>{
      if(mk&&mk.at===first.dep&&mk.at!==last.arr){
        s+='<text x="24" y="'+(y+4+startMarks*16)+'" font-size="12.5" font-weight="700" fill="#8a6a30">'+(mk.type==='triangle'?'▲ 입고':'● 출고')+' '+esc((mk.at||'').slice(0,5))+'</text>';
        startMarks++;
      }
    });
    if(startMarks)y+=30;
    piece.forEach((l,i)=>{
      const fx=(l.fromStation in SX)?SX[l.fromStation]:W/2,tx=(l.toStation in SX)?SX[l.toStation]:W/2;
      const dir=diaStnName(tx>fx?STN[STN.length-1]:STN[0])+'방향';
      const st=legState(l);
      const op=st==='past'?' opacity="0.42"':'';
      const lw=st==='now'?'4.6':'2.4';
      const lc=st==='now'?'#c96442':'#2e2619';
      s+='<g'+op+'>';
      // 구간선 (모든 운행 구간은 실선으로 그린다)
      s+='<line data-train="'+esc(l.train||'')+'" data-from="'+esc(l.fromStation||'')+'" data-to="'+esc(l.toStation||'')+'" x1="'+fx+'" y1="'+y+'" x2="'+tx+'" y2="'+y+'" stroke="'+lc+'" stroke-width="'+lw+'" stroke-linecap="round"/>';
      s+='<circle cx="'+fx+'" cy="'+y+'" r="'+(st==='now'?'5.5':'4.5')+'" fill="'+(l.board?'#7cb342':'#fff')+'" stroke="'+lc+'" stroke-width="2"/>';
      s+='<circle cx="'+tx+'" cy="'+y+'" r="'+(st==='now'?'5.5':'4.5')+'" fill="'+lc+'"/>';
      // 열차번호와 방향
      const cx=Math.round((fx+tx)/2);
      s+='<text x="'+cx+'" y="'+(y-10)+'" text-anchor="middle" font-size="12.5" font-weight="'+(st==='now'?'900':'700')+'" fill="'+lc+'">'+esc(l.train||'')+' '+dir+'</text>';
      // 출발·도착 시각: 점 바깥쪽으로 정렬해 짧은 바퀴에서도 닿지 않게
      const depA=fx<tx?'end':'start', arrA=fx<tx?'start':'end';
      const depX=fx<tx?fx-8:fx+8, arrX=fx<tx?tx+8:tx-8;
      s+='<text x="'+depX+'" y="'+(y+19)+'" text-anchor="'+depA+'" font-size="12" font-weight="700" fill="#4a3f30">'+esc((l.dep||'').slice(0,5))+'</text>';
      s+='<text x="'+arrX+'" y="'+(y+19)+'" text-anchor="'+arrA+'" font-size="12" font-weight="700" fill="#4a3f30">'+esc((l.arr||'').slice(0,5))+'</text>';
      s+='</g>';
      // 회차 안내: 점선 가운데, 시각·다음 열차번호와 겹치지 않는 높이
      const nxt=piece[i+1];
      if(nxt){
        let gap=toMin(nxt.dep)-toMin(l.arr);if(gap<0)gap+=1440;
        const nx=SX[nxt.fromStation]||262;
        s+='<path d="M'+tx+' '+y+' V'+(y+54)+' H'+nx+'" fill="none" stroke="#96793f" stroke-width="2" stroke-dasharray="4 3"/>';
        const mx=Math.round((tx+nx)/2);
        const txA=tx>=300?'start':(tx<=110?'end':'middle');
        const txX=tx>=300?tx+12:(tx<=110?tx-8:mx);
        if(isFinite(gap)&&gap>=0&&gap<=240)s+='<text x="'+txX+'" y="'+(y+36)+'" text-anchor="'+txA+'" font-size="11.5" font-weight="700" fill="#8a6a30">회차 '+gap+'분</text>';
      }
      y+=54;
    });
    // 입고·출고: 바퀴 끝점 가까이
    (rec.marks||[]).forEach(mk=>{
      if(mk&&mk.at===last.arr){
        const mkX=SX[last.toStation]||262;
        s+='<text x="'+mkX+'" y="'+(y-12)+'" text-anchor="middle" font-size="12.5" font-weight="700" fill="#8a6a30">'+(mk.type==='triangle'?'▲ 입고':'● 출고')+' '+esc((mk.at||'').slice(0,5))+'</text>';
        y+=20;
      }
    });
    const _w=waitOf(pi);
    if(_w){
      const _wp=diaWaitPlace(_w.last.toStation,_w.next.fromStation);
      const _isN=Number(n)>=1&&Number(n)<=18; const _sp=(_isN&&_w.gap>=240&&typeof sleepPlace==='function')?sleepPlace(n):'';
      const _place=(_sp?esc(_sp)+' 취침·대기':esc(diaStnName(_wp))+' '+(_w.gap>=240?(_isN?'취침·대기':'긴 대기'):'대기'))
        +(_w.last.toStation!==_w.next.fromStation
          ? ' ('+esc(diaStnName(_w.last.toStation))+' '+diaEndWord(_w.last.toStation,false)+' → '+esc(diaStnName(_w.next.fromStation))+' '+diaStartWord(_w.next.fromStation)+')':'');
      const _gt=Math.floor(_w.gap/60)?Math.floor(_w.gap/60)+'시간 '+(_w.gap%60)+'분':(_w.gap%60)+'분';
      s+='<rect x="20" y="'+(y+2)+'" width="'+(W-40)+'" height="26" rx="9" fill="#f7f1e2" stroke="#e7dcc8" stroke-dasharray="4 3"/>';
      s+='<text x="'+(W/2)+'" y="'+(y+19)+'" text-anchor="middle" font-size="12.5" font-weight="800" fill="#8a6a30">⏳ '+_place+' '+_gt+' ('+esc((_w.last.arr||'').slice(0,5))+' → '+esc((_w.next.dep||'').slice(0,5))+')</text>';
      y+=30;
    }
    y+=12;
  });
  const ty=y+6;
  s+='<line x1="20" y1="'+ty+'" x2="'+(W-20)+'" y2="'+ty+'" stroke="#e7dcc8"/>';
  rows.forEach((r,ri)=>{
    const ry=ty+20+ri*20;
    r.forEach((k,ci)=>{
      const lx=28+ci*132;
      s+='<text x="'+lx+'" y="'+ry+'" font-size="12.5" fill="#8a7a63">'+k+'</text>';
      s+='<text x="'+(lx+38)+'" y="'+ry+'" font-size="13" font-weight="700" fill="#2e2619">'+esc(val(k))+'</text>';
    });
  });
  return '<div class="dsv"><div class="dsv-band" style="cursor:pointer" onclick="toggleDiaPhoto(this)" title="누르면 원본 사진">'+esc(String(n))+' : '+esc(rec.title||'')+wakeBandTxt(n)+' <span style="font-weight:600;opacity:.75">· 누르면 원본 사진</span></div>'
    +'<svg class="dsv-svg" viewBox="-16 -12 '+(W+32)+' '+(H+24)+'" preserveAspectRatio="xMidYMid meet" role="img" aria-label="'+esc(String(n))+'DIA 시간표">'+s+'</svg></div>';
}


/* 다이아 번호 누르면 원본 사진 ↔ 그림 */
function toggleDiaPhoto(band){
  const wrap=band.closest('.dsv');
  const photo=wrap?wrap.parentElement.querySelector('.dia-photo'):null;
  const svg=wrap?wrap.querySelector('.dsv-svg'):null;
  if(!photo)return;
  const show=photo.style.display==='none';
  photo.style.display=show?'block':'none';
  if(svg)svg.style.display=show?'none':'block';
}
/* 261219-SHIFTCOV1: 안내·등록 창이 탭 막대를 덮지 않게, 창은 탭 아래부터 띄운다. */
function ovTopPx(){
  try{ var n=document.querySelector('nav');
    if(n){ var b=Math.round(n.getBoundingClientRect().bottom); if(b>0) return b; } }catch(e){}
  return 0;
}
/* 창을 띄울 때마다·화면 크기가 바뀔 때마다 탭 막대 아래로 다시 맞춘다. */
function fitOvTop(el){ if(el) el.style.top=ovTopPx()+'px'; }
window.addEventListener('resize',function(){
  try{ ['diaGuideOv','onboardOv'].forEach(function(id){ fitOvTop(document.getElementById(id)); }); }catch(e){}
});
/* 처음 안내 화면 2장: 한 번 확인하면 다시 안 뜨고, 설정에서 다시 보기 */
function showDiaGuide(){
  let ov=document.getElementById('diaGuideOv');
  if(ov){fitOvTop(ov);ov.style.display='flex';return;}
  ov=document.createElement('div');
  ov.id='diaGuideOv';
  ov.style.cssText='position:fixed;left:0;right:0;bottom:0;top:'+ovTopPx()+'px;z-index:9999;background:rgba(30,25,18,.55);display:flex;align-items:center;justify-content:center;padding:18px';
  const card='background:#fffdf8;color:#2e2619;border-radius:20px;padding:22px;max-width:420px;width:100%;max-height:88vh;overflow:auto';
  const btn='width:100%;padding:14px;border:0;border-radius:14px;background:#a34728;color:#fff;font-size:16px;font-weight:800;cursor:pointer;margin-top:16px';
  ov.innerHTML='<div style="'+card+'">'
    +'<div id="dgPage1"><div style="font-size:20px;font-weight:900">다이아를 노선 그림으로 봐요</div>'
    +'<div style="font-size:14px;line-height:1.7;margin-top:8px;color:#4a3f30">달력에서 날짜를 누르면 사진 대신 노선 그림이 먼저 나와요. 지금 타는 바퀴는 굵게, 지난 바퀴는 옅게 보여요.</div>'
    +'<svg viewBox="0 0 360 150" style="width:100%;height:auto;margin-top:12px;background:#fff;border:1px solid #e7dcc8;border-radius:14px">'
    +'<text x="60" y="24" text-anchor="middle" font-size="13" font-weight="800" fill="#2e2619">'+stnLabel('hopo')+'</text><text x="180" y="24" text-anchor="middle" font-size="13" font-weight="800" fill="#2e2619">'+stnLabel('gwangan')+'</text><text x="300" y="24" text-anchor="middle" font-size="13" font-weight="800" fill="#2e2619">장산</text>'
    +'<line x1="180" y1="60" x2="300" y2="60" stroke="#c96442" stroke-width="5" stroke-linecap="round"/><circle cx="180" cy="60" r="6" fill="#7cb342" stroke="#c96442" stroke-width="2"/><circle cx="300" cy="60" r="6" fill="#c96442"/>'
    +'<text x="240" y="48" text-anchor="middle" font-size="12" font-weight="800" fill="#c96442">2255 '+dirLabel('jangsan')+'</text>'
    +'<line x1="300" y1="105" x2="60" y2="105" stroke="#2e2619" stroke-width="2.4" opacity="0.45"/><circle cx="300" cy="105" r="5" fill="#fff" stroke="#2e2619" stroke-width="2" opacity="0.45"/><circle cx="60" cy="105" r="5" fill="#2e2619" opacity="0.45"/>'
    +'<text x="180" y="132" text-anchor="middle" font-size="12" fill="#8a7a63">굵은 선이 지금 타는 바퀴예요</text></svg>'
    +'<button style="'+btn+'" onclick="document.getElementById(\'dgPage1\').style.display=\'none\';document.getElementById(\'dgPage2\').style.display=\'block\'">다음</button></div>'
    +'<div id="dgPage2" style="display:none"><div style="font-size:20px;font-weight:900">이렇게 쓰면 돼요</div>'
    +'<div style="font-size:14px;line-height:1.85;margin-top:10px;color:#4a3f30">'
    +'1. <b>노선 그림으로 보기</b> — 달력 날짜를 누르면 그림이 나와요.<br>'
    +'2. <b>번호 누르면 원본 사진</b> — 그림 위 다이아 번호를 누르면 원래 사진과 비교할 수 있어요. 다시 누르면 그림으로 돌아가요.<br>'
    +'3. <b>잠금화면</b> — 웹앱이라 폰 잠금화면에 직접 띄우지는 못해요. 대신 홈 화면에 추가하거나 설정의 위젯 주소를 쓰면 바로 열려요.<br>'
    +'4. <b>실제 다이아와 꼭 확인해 주세요.</b> 그림은 자료를 옮긴 것이라 틀린 부분이 있을 수 있어요.</div>'
    +'<button style="'+btn+'" onclick="try{localStorage.setItem(\'diaGuideSeen\',\'1\')}catch(e){}document.getElementById(\'diaGuideOv\').style.display=\'none\'">확인했어요</button></div>'
    +'</div>';
  document.body.appendChild(ov);
  fitOvTop(ov);
}
setTimeout(()=>{try{if(!localStorage.getItem('diaGuideSeen') && !document.getElementById('onboardOv'))showDiaGuide();}catch(e){}},900); // 261218-81: 등록 안내와 겹치면 다음 방문에

window.__svgDia=function(office,y,m,d){
  const dt=new Date(y,m,d);
  const out=drawDia(office,dt,entry(dt));
  return out||'<div class="noimg">이 근무 시간표 그림이 없어요</div>';
};

/* 261217-9927: 2호선 전체 노선도(장산↔양산) + 열번 위치 추적.
   자료원 1순위: /shift-app/api/line2/timetable (부산교통공사 공공데이터 캐시)
   자료원 2순위: shift_dia.json 의 다이아 구간(열번·출발·도착) — 키 입력 전에도 동작. */
const LINE2_STN=['장산','중동','해운대','동백','벡스코','센텀시티','민락','수영','광안','금련산','남천','경성대·부경대','대연','못골','지게골','문현','국제금융센터·부산은행','전포','서면','부암','가야','동의대','개금','냉정','주례','감전','사상','모덕','덕포','모라','구남','구명','덕천','수정','화명','율리','동원','금곡','호포','증산','부산대양산캠퍼스','남양산','양산','양산중앙'];
const LINE2_IX={};LINE2_STN.forEach((s,i)=>LINE2_IX[s]=i);
const LINE2_SEG_MIN=2.1;
let LINE2_API=null, LINE2_API_AT=0, LINE2_TIMER=null;

function _l2Obj(x){return !!x&&typeof x==='object'&&!Array.isArray(x)?x:null;}
function _l2Arr(x){return Array.isArray(x)?x:[];}
function _l2Str(x){return typeof x==='string'?x:(typeof x==='number'&&isFinite(x)?String(x):'');}
function _l2Esc(x){return _l2Str(x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function line2Min(t){const s=_l2Str(t).trim();const m=/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(s);if(!m)return NaN;const h=+m[1],mi=+m[2],se=m[3]?+m[3]:0;if(h>27||mi>59||se>59)return NaN;return h*60+mi+se/60;}
function line2Hm(m){if(!isFinite(m))return '--:--';m=((m%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(Math.floor(m%60)).padStart(2,'0');}
function line2NowMin(){const d=new Date();return d.getHours()*60+d.getMinutes()+d.getSeconds()/60;}
function line2Short(s){s=_l2Str(s);/* 261220-S2152C: 역이름 도우미가 없거나 던지면 원래 이름으로 그린다 */try{if(s==='양산')return stnLabel('yangsan');if(s==='광안')return stnLabel('gwangan');if(s==='호포')return stnLabel('hopo');if(s==='장산')return stnLabel('jangsan');}catch(e){return s;}return s.replace('경성대·부경대','경성대').replace('국제금융센터·부산은행','국금센터').replace('부산대양산캠퍼스','부대양산');}
/* 261221-F03B 강차 안내: 지우님 결재(2026-12-20 22:41) 승차 강차는 호포·광안만 안내한다.
   장산·양산 종착은 회차·입고라 강차로 안내하지 않는다(66-dia diaIsGyodae와 같은 기준). */
function line2IsDropStn(s){return s==='호포'||s==='광안';}
function line2DropInfo(mine,now){
  mine=_l2Obj(mine); if(!mine||!line2IsDropStn(_l2Str(mine.to)))return null;
  const arr=line2Min(mine.arr); if(!isFinite(arr))return null;
  const n=isFinite(now)?now:line2NowMin();
  const remain=Math.round(((arr-n)%1440+1440)%1440);
  if(remain>720)return null; /* 이미 지난 강차는 안내하지 않는다 */
  return {stn:_l2Str(mine.to),at:line2Hm(arr),remain:remain,
    remainTxt:remain>=60?Math.floor(remain/60)+'시간 '+(remain%60)+'분':remain+'분'};
}

/* 열차 한 대의 지금 위치: dep~arr 구간에서 now 의 비율 */
function line2Place(tr,now){
  tr=_l2Obj(tr);if(!tr||!isFinite(now))return null;
  let dep=line2Min(tr.dep),arr=line2Min(tr.arr);
  if(!isFinite(dep)||!isFinite(arr))return null;
  if(arr<=dep)arr+=1440;
  let n=now;
  while(n<dep-720)n+=1440;
  while(n>arr+720)n-=1440;
  if(n<dep||n>arr)return null;
  const span=Math.max(arr-dep,0.5);
  const p=(n-dep)/span;
  const a=LINE2_IX[tr.from],b=LINE2_IX[tr.to];
  if(a==null||b==null)return null;
  const dir=b<a?'장산역(상선)':'양산중앙역(하선)';const lane=b<a?'up':'down';
  const lo=Math.min(a,b),hi=Math.max(a,b);
  const x=lo+(hi-lo)*p;
  const nextIx=b<a?Math.max(Math.floor(x),b):Math.min(Math.ceil(x),b);
  const nextStn=LINE2_STN[nextIx]||tr.to;
  const eta=Math.max(0,Math.round(Math.abs(nextIx-x)*LINE2_SEG_MIN));
  if(!isFinite(x))return null;
  return {train:_l2Str(tr.train),from:_l2Str(tr.from),to:_l2Str(tr.to),dir:dir,lane:lane,ix:x,nextStn:nextStn,eta:eta,
          board:!!tr.board,dep:line2Hm(dep),arr:line2Hm(arr)};
}

/* 다이아 구간 → 열차 목록 (중복 열번 합치기) */
function line2FromDia(dt){
  if(typeof DIA_D==='undefined'||!_l2Obj(DIA_D))return [];
  const _dt=new Date(dt); if(_dt.getHours()<4)_dt.setDate(_dt.getDate()-1); /* 새벽 첫차 전에는 전날 시간표 기준 */
  const kind=(typeof diaKindKey==='function')?diaKindKey(_dt):'weekday';
  const seen={},out=[];
  ['gwangan','hopo'].forEach(off=>{
    const by=_l2Obj(DIA_D[off])?_l2Obj(DIA_D[off][kind]):null;if(!by)return;
    Object.keys(by).forEach(n=>{
      const legs=_l2Arr(_l2Obj(by[n])?by[n].legs:null);
      legs.forEach(l=>{
        l=_l2Obj(l);if(!l||!_l2Str(l.train)||!_l2Str(l.fromStation)||!_l2Str(l.toStation))return;
        if(LINE2_IX[l.fromStation]==null||LINE2_IX[l.toStation]==null)return;
        if(!isFinite(line2Min(l.dep))||!isFinite(line2Min(l.arr)))return;
        /* 원자료는 출발·도착이 뒤집힌 행이 있다(261216-268 _swap 규칙과 같게 보정) */
        let dep=l.dep,arr=l.arr,fr=l.fromStation,to=l.toStation;
        const _dur=((line2Min(arr)-line2Min(dep))%1440+1440)%1440;
        const _rdur=((line2Min(dep)-line2Min(arr))%1440+1440)%1440;
        if(_rdur<_dur&&_rdur<180){const t=dep;dep=arr;arr=t;const s=fr;fr=to;to=s;}
        const span=((line2Min(arr)-line2Min(dep))%1440+1440)%1440;
        if(span<0.5||span>120)return;   // 2호선 전 구간은 90분 안쪽 — 넘으면 잘못된 행
        const k=String(l.train)+'|'+dep;
        if(seen[k])return;seen[k]=1;
        out.push({train:String(l.train),from:fr,to:to,dep:dep,arr:arr,board:!!l.board,num:String(n)});
      });
    });
  });
  return out;
}
function line2Trains(){
  const dt=new Date(), now=line2NowMin();
  let src='교번표 다이아', list=line2FromDia(dt);
  if(_l2Obj(LINE2_API)&&_l2Arr(LINE2_API.trains).length){src='공공데이터 시각표';list=_l2Arr(LINE2_API.trains);}
  const placed=[];
  list.forEach(tr=>{const p=line2Place(tr,now);if(p)placed.push(p);});
  placed.sort((a,b)=>a.ix-b.ix);
  return {src:src,trains:placed,now:now};
}
/* 내 열번: 오늘 내 근무의 승차 구간 */
function line2MyTrain(dt){
  /* 261220-AA066: 휴일·비번에는 내 열번을 표시하지 않는다 — 근무(주간·야간) 있는 날만 */
  let e=null; try{ e=(typeof entry==='function')?_l2Obj(entry(dt)):null; }catch(_){ e=null; }
  const myT=(e&&(e.t==='day'||e.t==='night'))?true:false;
  if(!myT)return null;
  const myNum=(e.n!=null)?String(e.n):'';
  const all=line2FromDia(dt).filter(t=>t.board);
  if(!all.length)return null;
  let list=all.filter(t=>!myNum||t.num===myNum);
  if(!list.length)list=all;
  const now=line2NowMin();
  let best=null;
  list.forEach(t=>{const p=line2Place(t,now);if(p&&!best)best=p;});
  if(best)return best;
  /* 지나간 열차는 표기하지 않는다 — 남은(앞으로 출발) 승차 열번 중 가장 가까운 것만 */
  let cand=null;
  list.forEach(t=>{const d=line2Min(t.dep);if(!isFinite(d))return;const gap=((d-now)%1440+1440)%1440;if(gap>720)return;if(!cand||gap<cand.gap)cand={gap:gap,t:t};});
  if(!cand)return null;
  return {train:cand.t.train,from:cand.t.from,to:cand.t.to,dir:(LINE2_IX[cand.t.to]<LINE2_IX[cand.t.from])?'장산역(상선)':'양산중앙역(하선)',lane:(LINE2_IX[cand.t.to]<LINE2_IX[cand.t.from])?'up':'down',ix:LINE2_IX[cand.t.from]||0,nextStn:cand.t.from,eta:Math.round(cand.gap),board:true,dep:line2Hm(line2Min(cand.t.dep)),arr:line2Hm(line2Min(cand.t.arr)),wait:Math.round(cand.gap)};
}

function renderLine2(){
  const box=document.getElementById('line2Body');if(!box)return;
  const st=line2Trains(), mine=line2MyTrain(new Date());
  const W=Math.max(LINE2_STN.length*46,1600), H=276; /* muse4: 폰 가독성 — 역 간격 확대 */
  const x0=28,step=(W-56)/(LINE2_STN.length-1), yUp=72, yDown=166, y=208;
  let svg='<svg viewBox="0 0 '+W+' '+H+'" width="'+W+'" height="'+H+'" style="display:block;max-width:none;width:'+W+'px;height:'+H+'px">'; /* muse4: 전역 max-width:100%가 노선도를 눌러 글자가 2px가 되던 것 차단 */
  svg+='<line x1="'+x0+'" y1="'+yUp+'" x2="'+(x0+step*(LINE2_STN.length-1))+'" y2="'+yUp+'" stroke="#3a7bd5" stroke-width="5" stroke-linecap="round"/>'
    +'<line x1="'+x0+'" y1="'+yDown+'" x2="'+(x0+step*(LINE2_STN.length-1))+'" y2="'+yDown+'" stroke="#c96442" stroke-width="5" stroke-linecap="round"/>'
    +'<text x="'+x0+'" y="20" font-size="14" font-weight="800" fill="#3a7bd5">상선 · 장산역(상선) 방면</text>'
    +'<text x="'+x0+'" y="'+(yDown-44)+'" font-size="14" font-weight="800" fill="#c96442">하선 · 양산중앙역(하선) 방면</text>';
  LINE2_STN.forEach((s,i)=>{
    const x=x0+step*i;
    const end=(i===0||i===LINE2_STN.length-1);
    if(line2IsDropStn(s)){ /* 261221-F03B 강차역(호포·광안만) 테두리 표시 */
      svg+='<circle cx="'+x+'" cy="'+yUp+'" r="8.5" fill="none" stroke="#c96442" stroke-width="2"/>'
        +'<circle cx="'+x+'" cy="'+yDown+'" r="8.5" fill="none" stroke="#c96442" stroke-width="2"/>';
    }
    svg+='<circle cx="'+x+'" cy="'+yUp+'" r="'+(end?5.5:3.5)+'" fill="#fff" stroke="#5b7089" stroke-width="2"/>'
      +'<circle cx="'+x+'" cy="'+yDown+'" r="'+(end?5.5:3.5)+'" fill="#fff" stroke="#5b7089" stroke-width="2"/>'
      +'<text x="'+x+'" y="'+(y+14)+'" text-anchor="end" font-size="13" font-weight="'+(end?800:600)+'" fill="#334155" transform="rotate(-55 '+x+' '+(y+14)+')">'+(201+i)+' '+line2Short(s)+'</text>';
  });
  /* 261220-AA066: 열번 글씨가 가까우면 겹친다 — 선 위·아래 두 줄로 번갈아 놓고, 두 줄 다 막히면(내 열번이 아니면) 글씨는 생략 */
  const mineTrain=mine?String(mine.train):'';
  const labelGap=Math.max(30,step*0.95);
  const lastX={up:[-1e9,-1e9],down:[-1e9,-1e9]};
  const ordered=_l2Arr(st.trains).filter(t=>_l2Obj(t)&&isFinite(t.ix)).slice().sort((a,b)=>{
    const ma=(mine&&a.train===mineTrain)?1:0, mb=(mine&&b.train===mineTrain)?1:0;
    return (mb-ma)||(a.ix-b.ix);
  });
  ordered.forEach(t=>{
    const x=x0+step*t.ix;
    const isMine=mine&&mine.train===t.train;
    const ly=(t.lane==='down')?yDown:yUp;
    const tyUp=ly-14, tyDn=(ly===yDown)?ly+20:ly+22;
    const L=lastX[t.lane];
    let tier=-1;
    if(x-L[0]>=labelGap)tier=0;
    else if(x-L[1]>=labelGap)tier=1;
    if(tier<0&&isMine){ tier=(x-L[0]>=x-L[1])?0:1; }
    if(tier>=0){
      L[tier]=x;
      const ty=tier===0?tyUp:tyDn;
      svg+='<text x="'+x+'" y="'+ty+'" text-anchor="middle" font-size="'+(isMine?14:13)+'" font-weight="'+(isMine?800:700)+'" fill="'+(isMine?'#e11d48':'#111827')+'" stroke="#fff" stroke-width="3" paint-order="stroke">'+_l2Esc(t.train)+'</text>';
    }
    svg+='<g><circle cx="'+x+'" cy="'+ly+'" r="'+(isMine?11:9)+'" fill="'+(isMine?'#e11d48':'#111827')+'" fill-opacity="0.18"/><circle cx="'+x+'" cy="'+ly+'" r="'+(isMine?8:6.5)+'" fill="'+(isMine?'#e11d48':'#111827')+'" stroke="#fff" stroke-width="2.5"/></g>';
  });
  svg+='</svg>';
  const rows=_l2Arr(st.trains).filter(t=>_l2Obj(t)&&isFinite(t.ix)).slice(0,14).map(t=>{
    const isMine=mine&&mine.train===t.train;
    return '<div style="display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid var(--line);font-size:12.5px">'
      +'<span style="font-weight:'+(isMine?800:600)+';color:'+(isMine?'var(--accent)':'inherit')+'">'+_l2Esc(t.train)+(isMine?' · 내 열번':'')+'</span>'
      +'<span style="flex:1;text-align:left;color:var(--ink-3)">'+_l2Esc(line2Short(t.from))+' → '+_l2Esc(line2Short(t.to))+' · '+_l2Esc(t.dir)+'</span>'
      +'<span>'+_l2Esc(line2Short(t.nextStn))+' <b>'+(t.eta<=0?'도착':t.eta+'분')+'</b></span></div>';
  }).join('');
  const drop=line2DropInfo(mine,st.now);
  const dropHtml=drop?'<br><b style="color:var(--accent)">'+_l2Esc(line2Short(drop.stn))+' 강차 '+_l2Esc(drop.at)+'</b> · 강차까지 <b>'+_l2Esc(drop.remainTxt)+'</b>':'';
  const mineHtml=mine
    ? '<div class="card" style="margin:10px 0"><h3>내 열번</h3><div class="in" style="font-size:13px;line-height:1.7">'
      +'<b style="font-size:15px">'+_l2Esc(mine.train)+'</b> · '+_l2Esc(line2Short(mine.from))+' → '+_l2Esc(line2Short(mine.to))+' · '+_l2Esc(mine.dir)+'<br>'
      +(mine.wait!=null?'출발까지 <b>'+(mine.wait>=60?Math.floor(mine.wait/60)+'시간 '+(mine.wait%60)+'분':mine.wait+'분')+'</b> ('+_l2Esc(mine.dep)+')':'다음 역 <b>'+_l2Esc(line2Short(mine.nextStn))+'</b> '+(mine.eta<=0?'도착':mine.eta+'분'))+dropHtml+'</div></div>'
    : '<div class="hint" style="margin:10px 0">오늘 내 근무에 승차 구간이 없어요.</div>';
  box.innerHTML='<div class="card"><h3>2호선 노선도 · 열번 위치 (상선 장산역 · 하선 양산중앙역)</h3><div class="in">'
    +'<div onclick="line2Zoom(this)" title="눌러서 크게 보기" style="overflow-x:auto;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain;cursor:zoom-in">'+svg+'</div>'
    +'<div class="hint" style="margin-top:6px">지금 운행 중 <b>'+_l2Arr(st.trains).length+'대</b> · 자료: '+_l2Esc(st.src)+' · '+line2Hm(st.now)+' 기준 · 테두리 역은 강차역(호포·광안) · 옆으로 밀어 보세요 · 노선도를 누르면 크게 봐요</div>'
    +'</div></div>'+mineHtml
    +'<div class="card"><h3>운행 중인 열번</h3><div class="in">'+(rows||'<div class="hint">지금 잡히는 열번이 없어요.</div>')+'</div></div>';
}

function line2Zoom(wrap){ /* muse4: 노선도 탭하면 전체화면 크게 보기 */
  try{
    var old=document.getElementById('line2ZoomOv'); if(old){old.remove();return;}
    var src=wrap&&wrap.querySelector('svg'); if(!src)return;
    var ov=document.createElement('div'); ov.id='line2ZoomOv';
    ov.style.cssText='position:fixed;inset:0;z-index:9999;background:rgba(20,18,16,.94);display:flex;flex-direction:column';
    ov.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center;padding:14px 16px;color:#fff;font-size:15px;font-weight:700"><span>2호선 노선도 · 옆으로 밀어 보세요</span><button type="button" aria-label="닫기" style="min-width:44px;min-height:44px;border:0;border-radius:12px;background:#fff;color:#111;font-size:16px;font-weight:800">닫기</button></div>'
      +'<div style="flex:1;overflow:auto;-webkit-overflow-scrolling:touch;background:#fff;margin:0 10px 14px;border-radius:14px;padding:18px 6px"></div>';
    var clone=src.cloneNode(true);
    clone.setAttribute('width','2400'); clone.setAttribute('height','297');
    clone.style.cssText='display:block;max-width:none;width:2400px;height:297px';
    ov.lastChild.appendChild(clone);
    ov.querySelector('button').onclick=function(){ov.remove();};
    ov.addEventListener('click',function(e){if(e.target===ov)ov.remove();});
    document.body.appendChild(ov);
    var mine=ov.querySelector('svg'); if(mine)ov.lastChild.scrollLeft=0;
  }catch(e){}
}
function line2Load(){
  const box=document.getElementById('line2Body');
  if(box&&!box.dataset.done){box.innerHTML='<div class="hint" style="padding:16px">2호선 자료를 불러오는 중…</div>';}
  /* 261220-S2152C: fetch 동기 던짐도 finally로 보내 다이아 기준 렌더와 타이머를 잇는다 */
  Promise.resolve().then(()=>fetch('/shift-app/api/line2/timetable',{cache:'no-cache'}))
    .then(r=>r.ok?r.json():null).then(d=>{if(_l2Obj(d)&&d.ok&&_l2Arr(d.trains).length){LINE2_API=d;LINE2_API_AT=Date.now();}})
    .catch(()=>{}).finally(()=>{if(box&&box.dataset)box.dataset.done='1';try{renderLine2();}catch(e){}});
  if(LINE2_TIMER)clearInterval(LINE2_TIMER);
  LINE2_TIMER=setInterval(()=>{try{if(document.getElementById('pane-line2').classList.contains('on'))renderLine2();}catch(e){}},30000);
}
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

/* ── 다크 모드 ───────────────────────────── */
/* 261220-1903B: 동료 패턴 저장값 모양이 깨져도 계산이 죽지 않게 */
function _thArr(x){return Array.isArray(x)?x:[];}
function _thObj(x){return (x&&typeof x==='object'&&!Array.isArray(x))?x:null;}
function _thMatePats(){return _thArr(typeof S!=='undefined'&&S?S.matePats:null).filter(x=>_thObj(x));}
function _thMates(){return _thArr(typeof S!=='undefined'&&S?S.mates:null);}
function _thPatArr(x){return _thArr(x).filter(e=>Array.isArray(e)&&e.length&&typeof e[0]==='string');}
/* 261220-S2131C: 동료 시트 칸이 하나라도 없으면 전체가 죽지 않게 */
function _thEl(id){try{return document.getElementById(id);}catch(e){return null;}}
function _thVal(id){const e=_thEl(id);return e&&e.value!=null?String(e.value):'';}
function applyTheme(){
  /* 261221-S1145A: 테마값 앞뒤 공백·대문자는 떼고 맞추고, 모르는 값은 자동으로 본다 */
  const _raw=(_thObj(typeof S!=='undefined'?S:null)&&typeof S.theme==='string')?S.theme.trim().toLowerCase():'auto';
  const t=(_raw==='dark'||_raw==='light'||_raw==='sepia'||_raw==='auto')?_raw:'auto';
  let use=t;
  if(t==='auto')use=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
  document.documentElement.setAttribute('data-theme',use);
  document.documentElement.setAttribute('data-ds-theme',use);
  document.documentElement.setAttribute('data-pt',use==='dark'?'dark':'light');
  document.querySelectorAll('[data-thm]').forEach(b=>b.classList.toggle('on',b.dataset.thm===t));
  if(typeof applyCustom==='function')applyCustom();
}

/* ── 동료 교번: 기준일 하나로 패턴 전체를 되짚는다 ──────────
   원본 패턴에서 같은 근무(주간 NN/야간 NN)는 한 번만 나오므로,
   기준일의 근무를 넣으면 그 위치를 찾아 앞뒤로 계산할 수 있다.
   비번·휴·스탠바이는 여러 번 나오므로 '다음 날 근무'로 후보를 좁힌다. */
function mateArrFor(patKey,office){
  const pats=(typeof PAT!=='undefined'&&_thObj(PAT))?PAT:{};
  if(typeof patKey==='string'&&patKey.indexOf('custom:')===0){
    const cp=_thMatePats().find(x=>String(x.id)===patKey.slice(7));
    if(cp){
      const base=_thPatArr(pats[cp.base]||pats.gwangan);
      if(base.length){
        const cyc=Math.min(366,Math.max(1,Math.floor(Number(cp.cycle))||base.length));
        const out=[];for(let i=0;i<cyc;i++)out.push(base[i%base.length]);
        return out;
      }
    }
  }
  return _thPatArr(pats[patKey]||pats[office]||pats.gwangan);
}
function matePatOf(m){return _thObj(m)?(m.patKey||m.patOffice||m.office):undefined;}
function mateCandidates(office,sh,next,arr){
  arr=_thPatArr(arr||((typeof PAT!=='undefined'&&_thObj(PAT))?PAT[office]:null));
  if(!_thObj(sh)||typeof sh.t!=='string')return [];
  if(next&&!_thObj(next))next=null;
  const out=[];
  for(let i=0;i<arr.length;i++){
    const [t,n]=arr[i];
    if(t!==sh.t)continue;
    if((sh.n||null)!==(n||null))continue;
    if(next){
      const nx=arr[(i+1)%arr.length];
      if(nx[0]!==next.t)continue;
      if((next.n||null)!==(nx[1]||null))continue;
    }
    out.push(i);
  }
  return out;
}
/* 261221-1636C: 동료 패턴 위치값이 빈문자·참값·배열·16진수 문자열이면
   Number() 가 0·1·16 으로 바꿔 엉뚱한 근무로 계산되던 것 방지.
   정수 모양만 위치로 인정하고, 아니면 근무·다음날로 후보를 찾는 길로 넘긴다. */
function _thIdxNum(x){
  const n=(typeof x==='number')?x:((typeof x==='string'&&/^-?\d+$/.test(x.trim()))?Number(x.trim()):NaN);
  return (typeof n==='number'&&isFinite(n)&&Number.isInteger(n))?n:null;
}
function mateIdx0(m,arr){
  arr=_thPatArr(arr);if(!_thObj(m)||!arr.length)return undefined;
  const _i=_thIdxNum(m.idx);
  if(_i!==null)return ((_i%arr.length)+arr.length)%arr.length;
  return mateCandidates(m.office,m.shift,m.next,arr)[0];
}
function mateEntry(m,dt){
  if(!_thObj(m))return {t:'off'};
  const arr=mateArrFor(matePatOf(m),m.office);if(!arr.length)return {t:'off'};
  const base=(typeof D==='function'?D(m.date):new Date(m.date+'T00:00:00'));base.setHours(0,0,0,0);if(!isFinite(base.getTime()))return {t:'off'};
  const idx0=mateIdx0(m,arr);
  if(idx0===undefined)return {t:'off'};
  const diff=Math.round((new Date(dt).setHours(0,0,0,0)-base.getTime())/86400000);
  const i=((idx0+diff)%arr.length+arr.length)%arr.length;
  const [t,n]=arr[i];
  const e={t,n};
  if(t==='rest'){
    const prev=arr[(i-1+arr.length)%arr.length];
    if(prev[0]==='night'&&prev[1])e.prevNight=prev[1];
  }
  return e;
}
function mateIdxToday(m){
  if(!_thObj(m))return null;
  const arr=mateArrFor(matePatOf(m),m.office);if(!arr.length)return null;
  const idx0=mateIdx0(m,arr);if(idx0===undefined)return null;
  const base=(typeof D==='function'?D(m.date):new Date(m.date+'T00:00:00'));base.setHours(0,0,0,0);if(!isFinite(base.getTime()))return null;
  const now=new Date();now.setHours(0,0,0,0);
  const diff=Math.round((now-base)/86400000);
  return ((idx0+diff)%arr.length+arr.length)%arr.length;
}
function patLabel(x){
  if(!x)return '?';
  const [t,n]=x;
  if(t==='day'||t==='night')return n+'DIA';
  if(t==='rest')return '비번(~)';
  if(t==='off')return '휴';
  if(t==='standby')return 'S';
  if(t==='d1')return '대기1(D1)';
  if(t==='d2')return '대기2(D2)';
  return KIND[t]||t;
}
let mateSel={idx:null,patKey:''};
function mateCurPatKey(){
  const sel=document.getElementById('matePat');
  return sel&&sel.value?sel.value:'gwangan';
}
function matePatName(patKey){
  if(patKey&&patKey.indexOf('custom:')===0){
    const cp=_thMatePats().find(x=>x.id===patKey.slice(7));
    if(cp)return cp.name+' ('+cp.cycle+'일)';
  }
  const arr=PAT[patKey]||[];
  return stnLabel(patKey==='hopo'?'hopo':'gwangan')+' 기본 교번표 ('+arr.length+'일)';
}
function renderMatePatOpts(keep){
  const sel=document.getElementById('matePat');if(!sel)return;
  const cur=keep||sel.value||'gwangan';
  let h='<option value="gwangan">'+stnLabel('gwangan')+' 기본 교번표 ('+((PAT.gwangan||[]).length)+'일)</option>'
    +'<option value="hopo">'+stnLabel('hopo')+' 기본 교번표 ('+((PAT.hopo||[]).length)+'일)</option>';
  _thMatePats().forEach(cp=>{
    h+='<option value="custom:'+cp.id+'">'+esc(cp.name)+' · 시행일 '+cp.start+' · '+cp.cycle+'일</option>';
  });
  sel.innerHTML=h;
  sel.value=[...sel.options].some(o=>o.value===cur)?cur:'gwangan';
  const del=document.getElementById('btnMatePatDel');
  if(del)del.style.display=sel.value.indexOf('custom:')===0?'':'none';
}
function mateSheetOpen(title,sub,html){
  const _t=_thEl('mateSheetTitle'),_s=_thEl('mateSheetSub'),_b=_thEl('mateSheetBody'),_sh=_thEl('mateSheet');
  if(_t)_t.textContent=title||'';
  if(_s)_s.textContent=sub||'';
  if(_b)_b.innerHTML=html||'';
  if(_sh&&_sh.classList)_sh.classList.add('on');
}
function mateSheetClose(){const _sh=_thEl('mateSheet');if(_sh&&_sh.classList)_sh.classList.remove('on')}
function pickMateIdx(idx){
  const patKey=mateCurPatKey();
  const arr=mateArrFor(patKey);
  if(!arr.length||idx<0||idx>=arr.length)return;
  mateSel={idx:idx,patKey:patKey};
  const today=key(new Date());
  const md=document.getElementById('mateDate');if(md)md.value=today;
  const val=x=>(x[0]==='day'||x[0]==='night')?JSON.stringify({t:x[0],n:x[1]}):x[0];
  const ms=document.getElementById('mateShift'),ns=document.getElementById('mateNext');
  if(ms)ms.value=val(arr[idx]);
  if(ns)ns.value=val(arr[(idx+1)%arr.length]);
  const sum=document.getElementById('mateTodaySel');
  if(sum)sum.innerHTML='오늘은 <b>'+(idx+1)+'일차 · '+patLabel(arr[idx])+'</b>로 입력했어요. 내일은 '+patLabel(arr[(idx+1)%arr.length])+'예요. ('+esc(matePatName(patKey))+')';
  mateSheetClose();
  toast('오늘 '+(idx+1)+'일차 '+patLabel(arr[idx])+'로 입력했어요');
}
function mateCandHTML(arr,idx){
  const L=arr.length;
  return '<button class="mpcand" data-mate-idx="'+idx+'"><b>'+(idx+1)+'일차 · '+patLabel(arr[idx])+'</b><br>'
    +'전날 '+patLabel(arr[(idx-1+L)%L])+' → 그날 '+patLabel(arr[idx])+' → 다음 날 '+patLabel(arr[(idx+1)%L])+'</button>';
}
function bindMateCand(box,cb){
  box.querySelectorAll('[data-mate-idx]').forEach(b=>b.onclick=()=>{const _v=b.dataset.mateIdx; if(typeof _v!=='string'||!/^\d+$/.test(_v.trim()))return; (cb||pickMateIdx)(Number(_v.trim()));}); /* 261221-2015A 빈값·지수·16진 일차면 첫 일차 입력 방지 */
}
function openMateDiaPop(){
  const patKey=mateCurPatKey(),arr=mateArrFor(patKey);
  if(!arr.length){toast('교번표 자료를 아직 불러오지 못했어요');return}
  const nums=recentDiaNumsFirst([...new Set(arr.filter(x=>x[1]).map(x=>x[1]))].sort((a,b)=>a-b));
  const kinds=[['rest','비번'],['off','휴'],['standby','S'],['d1','대기1'],['d2','대기2']]
    .filter(([t])=>arr.some(x=>x[0]===t));
  let auto='';
  if(patKey.indexOf('custom:')===0){
    const cp=_thMatePats().find(x=>x.id===patKey.slice(7));
    if(cp&&cp.start){
      const now=new Date();now.setHours(0,0,0,0);
      const diff=Math.round((now-D(cp.start))/86400000);
      const idx=((diff%arr.length)+arr.length)%arr.length;
      auto='<div class="hint" style="margin-bottom:10px">시행일 '+esc(cp.start)+' 기준으로 오늘은 <b>'+(idx+1)+'일차 · '+patLabel(arr[idx])+'</b>예요.</div>'
        +mateCandHTML(arr,idx);
    }
  }
  mateSheetOpen('오늘 몇 다이아예요?',matePatName(patKey),
    auto+'<div class="hint">오늘 다이아 번호를 눌러 주세요. 비번·휴·S처럼 여러 번 나오는 근무는 후보 일차를 보여 드려요.</div>'
    +'<div class="mpdia">'+nums.map(n=>'<button data-mate-dia="'+n+'">'+n+'</button>').join('')+'</div>'
    +'<div class="mpdia">'+kinds.map(([t,l])=>'<button data-mate-kind="'+t+'">'+l+'</button>').join('')+'</div>'
    +'<div id="mateCandBoxDia"></div>');
  const body=document.getElementById('mateSheetBody');
  bindMateCand(body);
  const showCands=list=>{
    const box=document.getElementById('mateCandBoxDia');
    if(!list.length){box.innerHTML='<div class="hint">이 교번표에 없는 근무예요.</div>';return}
    if(list.length===1){pickMateIdx(list[0]);return}
    box.innerHTML='<div class="hint" style="margin:6px 0 10px">후보가 '+list.length+'곳이에요. 어제·내일 근무를 보고 맞는 일차를 골라 주세요.</div>'
      +list.map(i=>mateCandHTML(arr,i)).join('');
    bindMateCand(box);
    box.scrollIntoView({behavior:'smooth',block:'start'});
  };
  body.querySelectorAll('[data-mate-dia]').forEach(b=>b.onclick=()=>{
    const _dv=b.dataset.mateDia; if(typeof _dv!=='string'||!/^[1-9]\d*$/.test(_dv.trim()))return; const n=Number(_dv.trim());
    showCands(arr.map((x,i)=>x[1]===n?i:-1).filter(i=>i>=0));
  });
  body.querySelectorAll('[data-mate-kind]').forEach(b=>b.onclick=()=>{
    const t=b.dataset.mateKind;
    showCands(arr.map((x,i)=>x[0]===t?i:-1).filter(i=>i>=0));
  });
}
function openMateGridPop(){
  const patKey=mateCurPatKey(),arr=mateArrFor(patKey);
  if(!arr.length){toast('교번표 자료를 아직 불러오지 못했어요');return}
  mateSheetOpen('교번표에서 오늘 칸 고르기',matePatName(patKey)+' · 오늘 칸을 눌러 주세요',
    '<div class="mpgrid">'+arr.map((x,i)=>
      '<button data-mate-idx="'+i+'"><small>'+(i+1)+'일차</small><b>'+patLabel(x).replace('비번(~)','~').replace('대기1(D1)','D1').replace('대기2(D2)','D2')+'</b></button>'
    ).join('')+'</div>');
  bindMateCand(document.getElementById('mateSheetBody'));
}
function openMatePatNew(){
  mateSheetOpen('새 교번표 등록','동료 각자 시행일이 다를 때 등록해요',
    '<div class="mpform">'
    +'<label>교번표 이름</label><input type="text" id="mpName" placeholder="예: 홍길동 교번표">'
    +'<label>교번 시행일 (1일차 날짜)</label><input type="date" id="mpStart" value="'+key(new Date())+'">'
    +'<label>순환 주기 (일수)</label><input type="number" id="mpCycle" min="1" max="366" value="'+((PAT.gwangan||[]).length||120)+'">'
    +'<label>기준 교번표 (패턴 순서)</label><select id="mpBase"><option value="gwangan">광안 기본 ('+((PAT.gwangan||[]).length)+'일)</option><option value="hopo">호포 기본 ('+((PAT.hopo||[]).length)+'일)</option></select>'
    +'<div class="hint" style="margin-top:12px">패턴 순서는 기준 교번표를 따르고, 시행일과 순환 주기만 따로 등록돼요. 주기가 기준보다 짧으면 앞부분만, 길면 처음부터 이어서 써요.</div>'
    +'<div class="btnrow" style="margin-top:14px"><button class="btn pri" id="mpSave" style="width:100%">교번표 등록</button></div></div>');
  const _mpSave=_thEl('mpSave');if(_mpSave)_mpSave.onclick=()=>{
    const name=_thVal('mpName').trim();
    const start=_thVal('mpStart');
    const cycle=Number(_thVal('mpCycle'));
    const base=_thVal('mpBase')||'gwangan';
    if(!name){toast('교번표 이름을 넣어 주세요');return}
    if(!start){toast('시행일을 골라 주세요');return}
    if(!cycle||cycle<1||cycle>366){toast('순환 주기를 넣어 주세요');return}
    S.matePats=_thMatePats();
    const id='p'+Date.now().toString(36);
    S.matePats.push({id:id,name:name,start:start,cycle:cycle,base:base});
    save();
    if(mateReg.name){mateReg.patKey='custom:'+id;openMateDateDia();}
    else mateSheetClose();
    toast(name+' 교번표를 등록했어요');
  };
}

/* 261216-265: 동료 등록 팝업 (이름 직접 입력 → 달력 날짜 → 그날 다이아 → 자동 등록) */
let mateReg={name:'',office:'gwangan',date:'',patKey:'',calY:0,calM:0};
function openMateReg(){
  mateReg={name:'',office:'gwangan',date:key(new Date()),patKey:'',calY:0,calM:0};
  // 261216-253: 이름 목록은 등록 팝업 안에서만. 운용팀 명단은 265 에서 지웠으니 이미 등록한 동료 이름만 보여 준다.
  const prev=[];
  _thMates().forEach(m=>{if(m&&m.name&&!prev.some(x=>x.n===m.name))prev.push({n:m.name,o:m.office||'gwangan'});});
  prev.sort((x,y)=>{const d=recentMateRank(x.n)-recentMateRank(y.n);return d||x.n.localeCompare(y.n,'ko');});
  const recNames=recentMates().map(x=>x.name);
  const rows=prev.map(x=>'<button data-mp-name="'+esc(x.n)+'" data-mp-off="'+x.o+'" style="display:flex;align-items:center;gap:8px;width:100%;padding:9px 12px;margin:0 0 4px;border:1px solid #e3e3ea;border-radius:10px;background:#fff;font-size:14px;text-align:left">'
    +'<b style="flex:1">'+esc(x.n)+'</b>'
    +(recNames.indexOf(x.n)>=0?'<span class="recbadge">최근</span>':'')
    +'<span style="font-size:11.5px;color:#888">'+(x.o==='hopo'?stnLabel('hopo'):x.o==='shift'?'교대':stnLabel('gwangan'))+'</span></button>').join('');
  mateSheetOpen('동료 등록','이름을 고르면 사업소·교번표는 알아서 잡혀요',
    (prev.length
      ? '<input type="text" id="mpSearch" placeholder="이름 검색" autocomplete="off" style="width:100%;padding:11px 13px;font-size:14px;border-radius:11px">'
        +'<div id="mpList" style="max-height:38vh;overflow:auto;margin-top:10px;padding-right:2px">'+rows+'</div>'
      : '<div class="hint">한 번 등록한 동료가 여기 목록으로 떠요. 최근에 고른 동료가 맨 위에 있어요. 처음이면 아래에 이름을 넣어 주세요.</div>')
    +'<div style="margin-top:12px;text-align:center"><button class="btn" id="mpDirectTgl" style="padding:6px 12px;font-size:12.5px">'+(prev.length?'목록에 없어요 · 직접 입력':'이름 직접 입력')+'</button></div>'
    +'<div id="mpDirectBox" style="display:'+(prev.length?'none':'')+';margin-top:10px">'
      +'<div style="display:flex;gap:8px"><input type="text" id="mpDirect" placeholder="동료 이름" autocomplete="off" style="flex:1;min-width:0;padding:11px 13px;font-size:14px;border-radius:11px">'
      +'<select id="mpDirectOffice" style="flex:none;padding:11px 10px;font-size:13.5px;border-radius:11px"><option value="gwangan">광안</option><option value="hopo">호포</option></select>'
      +'<button class="btn pri" id="mpDirectGo" style="flex:none;width:auto;padding:11px 16px">다음</button></div></div>'
    +'<div style="margin-top:14px;text-align:center"><button class="btn" id="mpPatNew" style="padding:6px 12px;font-size:12px">새 교번표가 필요해요</button></div>');
  const body=_thEl('mateSheetBody');if(!body)return;
  const pick=(nm,off)=>{
    if(!nm){toast('이름을 넣어 주세요');return}
    mateReg.name=nm;mateReg.office=off||'gwangan';mateReg.patKey=mateReg.office;
    recentPush('mates',{name:nm,office:mateReg.office});
    openMateDateDia();
  };
  body.querySelectorAll('[data-mp-name]').forEach(bt=>bt.onclick=()=>pick(bt.dataset.mpName,bt.dataset.mpOff));
  const sr=document.getElementById('mpSearch');
  if(sr)sr.oninput=()=>{
    const q=sr.value.trim().toLowerCase();
    body.querySelectorAll('[data-mp-name]').forEach(bt=>{
      bt.style.display=(!q||bt.dataset.mpName.toLowerCase().indexOf(q)>=0)?'':'none';
    });
  };
  const tg=document.getElementById('mpDirectTgl'),db=document.getElementById('mpDirectBox');
  if(tg&&db)tg.onclick=()=>{const open=db.style.display==='none';db.style.display=open?'':'none';if(open){const i=document.getElementById('mpDirect');if(i)i.focus();}};
  const go=()=>pick(_thVal('mpDirect').trim(),_thVal('mpDirectOffice')||'gwangan');
  const _dg=_thEl('mpDirectGo');if(_dg)_dg.onclick=go;
  const _di=_thEl('mpDirect');if(_di)_di.onkeydown=e=>{if(e.key==='Enter')go();};
  const pn=document.getElementById('mpPatNew');if(pn)pn.onclick=openMatePatNew;
  setTimeout(()=>{const i=document.getElementById('mpSearch')||document.getElementById('mpDirect');if(i)i.focus();},60);
}
function openMateDateDia(){
  const now=new Date();
  if(!mateReg.calY){mateReg.calY=now.getFullYear();mateReg.calM=now.getMonth();}
  const patKey=mateReg.patKey||mateReg.office;
  const arr=mateArrFor(patKey,mateReg.office);
  if(!arr.length){toast('교번표 자료를 아직 불러오지 못했어요');return}
  const y=mateReg.calY,m=mateReg.calM;
  const first=new Date(y,m,1),startDow=first.getDay();
  const days=new Date(y,m+1,0).getDate();
  const todayK=key(new Date());
  let cal='<div style="display:flex;align-items:center;gap:8px"><button class="btn" id="mpCalPrev" aria-label="이전 달" style="flex:none;width:auto;padding:7px 13px">‹</button>'
    +'<b style="flex:1;text-align:center;font-size:15px">'+y+'년 '+(m+1)+'월</b>'
    +'<button class="btn" id="mpCalNext" aria-label="다음 달" style="flex:none;width:auto;padding:7px 13px">›</button></div>'
    +'<div class="mpcal">'+['일','월','화','수','목','금','토'].map(d=>'<div class="wdh">'+d+'</div>').join('');
  for(let i=0;i<startDow;i++)cal+='<div class="empty"></div>';
  for(let d=1;d<=days;d++){
    const k=y+'-'+String(m+1).padStart(2,'0')+'-'+String(d).padStart(2,'0');
    cal+='<button data-mp-date="'+k+'" class="'+(k===mateReg.date?'sel':'')+(k===todayK?' today':'')+'">'+d+'</button>';
  }
  cal+='</div>';
  const nums=recentDiaNumsFirst([...new Set(arr.filter(x=>x[1]).map(x=>x[1]))].sort((a,b)=>a-b));
  const kinds=[['rest','비번'],['off','휴'],['standby','S'],['d1','대기1'],['d2','대기2']]
    .filter(([t])=>arr.some(x=>x[0]===t));
  const patSel=_thMatePats().length
    ?'<div style="margin-top:12px"><select id="mpPatSel" style="width:100%;padding:10px;font-size:13px;border-radius:11px">'
      +'<option value="'+mateReg.office+'">'+stnLabel(mateReg.office==='hopo'?'hopo':'gwangan')+' 기본 교번표 ('+arr.length+'일)</option>'
      +_thMatePats().map(cp=>'<option value="custom:'+cp.id+'"'+(patKey==='custom:'+cp.id?' selected':'')+'>'+esc(cp.name)+' · '+cp.cycle+'일</option>').join('')
      +'</select></div>':'';
  mateSheetOpen(mateReg.name+' 등록',
    stnLabel(mateReg.office==='hopo'?'hopo':'gwangan')+' · 날짜를 고르고 그날 다이아를 눌러 주세요',
    cal+patSel
    +'<div class="hint" style="margin-top:12px"><b id="mpDateLbl">'+mateReg.date+'</b> 근무를 골라 주세요. 고르면 바로 등록돼요.</div>'
    +'<div class="mpdia">'+nums.map(n=>'<button data-mp-dia="'+n+'"'+(recentDiaRank(n<=18?'night':'day',n)<999?' class="rec"':'')+'>'+n+'</button>').join('')+'</div>'
    +'<div class="mpdia">'+kinds.map(([t,l])=>'<button data-mp-kind="'+t+'">'+l+'</button>').join('')+'</div>'
    +'<div id="mateCandBoxDate"></div>');
  const body=_thEl('mateSheetBody');if(!body)return;
  const _cp=_thEl('mpCalPrev');if(_cp)_cp.onclick=()=>{mateReg.calM--;if(mateReg.calM<0){mateReg.calM=11;mateReg.calY--;}openMateDateDia();};
  const _cn=_thEl('mpCalNext');if(_cn)_cn.onclick=()=>{mateReg.calM++;if(mateReg.calM>11){mateReg.calM=0;mateReg.calY++;}openMateDateDia();};
  body.querySelectorAll('[data-mp-date]').forEach(b=>b.onclick=()=>{
    mateReg.date=b.dataset.mpDate;
    body.querySelectorAll('[data-mp-date]').forEach(x=>x.classList.toggle('sel',x===b));
    const _dl=_thEl('mpDateLbl');if(_dl)_dl.textContent=mateReg.date;
  });
  const ps=document.getElementById('mpPatSel');
  if(ps)ps.onchange=()=>{mateReg.patKey=ps.value;openMateDateDia();};
  const showCands=list=>{
    const box=_thEl('mateCandBoxDate');if(!box)return;
    if(!list.length){box.innerHTML='<div class="hint">이 교번표에 없는 근무예요.</div>';return}
    if(list.length===1){registerMateIdx(list[0]);return}
    box.innerHTML='<div class="hint" style="margin:6px 0 10px">후보가 '+list.length+'곳이에요. 전날·다음 날 근무를 보고 맞는 일차를 골라 주세요.</div>'
      +list.map(i=>mateCandHTML(arr,i)).join('');
    bindMateCand(box,registerMateIdx);
    box.scrollIntoView({behavior:'smooth',block:'start'});
  };
  body.querySelectorAll('[data-mp-dia]').forEach(b=>b.onclick=()=>{
    const _pv=b.dataset.mpDia; if(typeof _pv!=='string'||!/^[1-9]\d*$/.test(_pv.trim()))return; const n=Number(_pv.trim());
    showCands(arr.map((x,i)=>x[1]===n?i:-1).filter(i=>i>=0));
  });
  body.querySelectorAll('[data-mp-kind]').forEach(b=>b.onclick=()=>{
    const t=b.dataset.mateKind||b.dataset.mpKind;
    showCands(arr.map((x,i)=>x[0]===t?i:-1).filter(i=>i>=0));
  });
}
function registerMateIdx(idx){
  const patKey=mateReg.patKey||mateReg.office;
  const arr=mateArrFor(patKey,mateReg.office);
  if(!arr.length||idx<0||idx>=arr.length)return;
  const x=arr[idx],y=arr[(idx+1)%arr.length];
  recentPush('mates',{name:mateReg.name,office:mateReg.office});
  recentPush('dia',{t:x[0],n:(x[1]||null)});
  const rec={name:mateReg.name,office:mateReg.office,date:mateReg.date,
    shift:{t:x[0],n:x[1]||undefined},next:{t:y[0],n:y[1]||undefined},
    idx:idx,patKey:patKey};
  S.mates=_thMates();
  S.mates.push(rec);save();renderMate();syncMateSelect();renderMeetSeg();
  mateSheetClose();
  const todayIdx=mateIdxToday(rec);
  toast(mateReg.name+' 님을 등록했어요 · 오늘 '+(todayIdx!==null?(todayIdx+1)+'일차 '+patLabel(arr[todayIdx]):''));
}

function shiftOpts(){
  const opts=[['standby','스탠바이'],['rest','비번'],['off','휴무'],['d1','대기1'],['d2','대기2']];
  for(let n=1;n<=18;n++)opts.push([JSON.stringify({t:'night',n}),'야간 '+String(n).padStart(2,'0')+'DIA']);
  for(let n=19;n<=54;n++)opts.push([JSON.stringify({t:'day',n}),'주간 '+String(n).padStart(2,'0')+'DIA']);
  return opts;
}
function parseOpt(v){
  /* 261220-S2112B: 깨진 선택값은 던지지 않고 없음으로 돌려 안내 문구로 끝낸다 */
  if(typeof v!=='string'||!v)return null;
  if(['standby','rest','off','d1','d2'].indexOf(v)>=0)return {t:v};
  if(v[0]==='{'){
    try{
      const o=JSON.parse(v);
      if(!o||typeof o!=='object'||Array.isArray(o))return null;
      const n=Number(o.n);
      if(o.t==='night'&&Number.isInteger(n)&&n>=1&&n<=18)return {t:'night',n:n};
      if(o.t==='day'&&Number.isInteger(n)&&n>=19&&n<=54)return {t:'day',n:n};
      return null;
    }catch(e){return null;}
  }
  return null;
}
function mateOvOf(m,k){return (m.ov&&m.ov[k])||null}
function mateShow(m,d){
  const base=mateEntry(m,d), ov=mateOvOf(m,key(d));
  return ov?{t:ov.t,n:ov.n}:base;
}
function _mateIdxV(v,len){ /* 261221-1727B 빈값·16진 위치값으로 첫 동료 삭제·순서변경 방지 */ if(typeof v!=='string'||!/^[0-9]+$/.test(v.trim()))return -1; const i=Number(v.trim()); return (i>=0&&i<len)?i:-1; }
function renderMate(){
  const box=document.getElementById('mateCards');
  if(!box)return;
  const arr=_thMates();
  const now=new Date();now.setHours(0,0,0,0);
  const todayK=key(now);
  const sun=addD(now,-now.getDay());
  let h='';
  // 나
  const myRow=[];
  for(let i=0;i<7;i++){
    const d=addD(sun,i),e=entry(d),wd=d.getDay();
    const mk=(S.memo&&S.memo[key(d)])||null;
    myRow.push('<div class="md'+(key(d)===todayK?' today':'')+(wd===0?' sun':'')+(wd===6?' sat':'')+'">'
      +'<span class="mdn">'+d.getDate()+'</span>'
      +'<span class="mc2 k-'+e.t+'">'+label(e,d)+'</span>'
      +(mk&&mk.text?'<span class="mdot"></span>':'')+'</div>');
  }
  h+='<div class="mcard me"><div class="mch"><b>나</b><span class="mtag">'+(officeLabel(S.office))+'</span></div>'
    +'<div class="mstrip">'+myRow.join('')+'</div></div>';

  if(!arr.length){
    h+='<div class="hint" style="padding:20px 4px;text-align:center">아직 등록한 동료가 없어요. 위에서 원래 근무를 넣어 등록해 주세요.</div>';
  }
  arr.forEach((m,idx)=>{
    const row=[];
    for(let i=0;i<7;i++){
      const d=addD(sun,i),wd=d.getDay(),k=key(d);
      const base=mateEntry(m,d);
      const ov=mateOvOf(m,k);
      const show=ov?{t:ov.t,n:ov.n}:base;
      const changed=ov&&(ov.t!==base.t||(ov.n||null)!==(base.n||null));
      row.push('<div class="md'+(k===todayK?' today':'')+(wd===0?' sun':'')+(wd===6?' sat':'')+'">'
        +'<span class="mdn">'+d.getDate()+'</span>'
        +'<span class="mc2 k-'+show.t+(changed?' chg':'')+'">'+label(show,d,(dd)=>mateShow(m,dd))+'</span>'
        +(changed?'<span class="mbase">본 '+label(base,d,(dd)=>mateShow(m,dd))+'</span>':'')+'</div>');
    }
    const _ti=mateIdxToday(m);const _te=mateShow(m,new Date());
    h+='<div class="mcard"><div class="mch"><b>'+esc(m.name)+'</b>'
      +'<span class="mtag">'+(m.office==='gwangan'?stnLabel('gwangan'):m.office==='hopo'?stnLabel('hopo'):'교대')+'</span>'
      +(_ti!==null?'<span class="mtag">오늘 '+(_ti+1)+'일차 · '+patLabel([_te.t,_te.n])+'</span>':'')
      +'<div class="macts"><button data-up="'+idx+'" aria-label="동료 위로">▲</button><button data-dn="'+idx+'" aria-label="동료 아래로">▼</button>'
      +'<button class="mdel" data-del="'+idx+'">제외</button></div></div>'
      +'<div class="mstrip">'+row.join('')+'</div></div>';
  });
  box.innerHTML=h;

  box.querySelectorAll('[data-del]').forEach(b=>b.onclick=()=>{
    const _di=_mateIdxV(b.dataset.del,_thMates().length);if(_di<0)return;(S.mates=_thMates()).splice(_di,1);save();renderMate();syncMateSelect();
    toast('동료를 제외했어요');
  });
  box.querySelectorAll('[data-up]').forEach(b=>b.onclick=()=>{
    const i=_mateIdxV(b.dataset.up,_thMates().length);if(i<=0)return;
    const a=(S.mates=_thMates());[a[i-1],a[i]]=[a[i],a[i-1]];save();renderMate();syncMateSelect();
  });
  box.querySelectorAll('[data-dn]').forEach(b=>b.onclick=()=>{
    const i=_mateIdxV(b.dataset.dn,_thMates().length);if(i<0||i>=_thMates().length-1)return;
    const a=(S.mates=_thMates());[a[i+1],a[i]]=[a[i],a[i+1]];save();renderMate();syncMateSelect();
  });
}
function syncMateSelect(){
  const sel=document.getElementById('ovMate');
  if(!sel)return;
  const arr=_thMates();
  if(!arr.length){sel.innerHTML='<option value="">동료 없음</option>';return;}
  // 261217-111: 최근에 고른 동료를 맨 앞에 (값은 S.mates 의 자리 번호 그대로)
  const order=arr.map((m,i)=>i)
    .sort((a,b)=>recentMateRank(arr[a].name)-recentMateRank(arr[b].name)||a-b);
  sel.innerHTML=order.map(i=>'<option value="'+i+'">'+esc(arr[i].name)+'</option>').join('');
}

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


/* ── 달력 좌우 슬라이드 ───────────────────── */
(function initSwipe(){
  const main=document.querySelector('main');
  if(!main)return;
  let sx=0,sy=0,st=0,moved=false,inCal=false;
  main.addEventListener('touchstart',e=>{
    if(e.touches.length!==1)return;
    sx=e.touches[0].clientX;sy=e.touches[0].clientY;st=Date.now();moved=false;
    /* 261222-SWIPE1: 달 이동은 달력 격자 안에서 시작한 밀기만 */
    inCal=!!(e.target&&e.target.closest&&e.target.closest('.cal'));
  },{passive:true});
  main.addEventListener('touchmove',e=>{
    if(e.touches.length!==1)return;
    const dx=e.touches[0].clientX-sx,dy=e.touches[0].clientY-sy;
    if(Math.abs(dx)>12&&Math.abs(dx)>Math.abs(dy)*1.6)moved=true;
  },{passive:true});
  main.addEventListener('touchend',e=>{
    if(!moved||!inCal)return;
    const cur=document.querySelector('.pane.on');
    if(!cur||cur.id!=='pane-cal')return;
    const dx=e.changedTouches[0].clientX-sx;
    if(Math.abs(dx)<56)return;
    viewM+=(dx<0?1:-1);
    if(viewM>11){viewM=0;viewY++}
    if(viewM<0){viewM=11;viewY--}
    renderCal();
    main.scrollTop=0;
    toast(viewY+'. '+String(viewM+1).padStart(2,'0'));
  },{passive:true});
})();

let toastT;
function toast(msg){
  const t=document.getElementById('toast');
  if(!t)return;
  t.textContent=msg;t.classList.add('on');
  clearTimeout(toastT);toastT=setTimeout(()=>t.classList.remove('on'),2100);
}

function _setOfflineBadge(isOff){
  try{
    var b=document.getElementById('shiftOfflineBadge');
    if(isOff){
      if(!b){
        var ttl=document.querySelector('header .ttl');
        if(ttl){
          b=document.createElement('span');
          b.id='shiftOfflineBadge';
          b.textContent='오프라인 저장본';
          b.style.cssText='display:inline-block;margin-left:6px;padding:2px 7px;border-radius:999px;font-size:10.5px;font-weight:700;background:#b45309;color:#fff;vertical-align:middle';
          var sub=document.getElementById('hSub');
          if(sub) sub.appendChild(b); else ttl.appendChild(b);
        }
      }
      if(b) b.style.display='inline-block';
    }else if(b){
      b.style.display='none';
    }
  }catch(e){}
}

function _saveOfflineSnapshot(){
  try{
    if(!DATA) return;
    var days30={};
    var now=new Date();
    for(var i=0;i<30;i++){
      var d=new Date(now.getFullYear(),now.getMonth(),now.getDate()+i);
      var k=key(d);
      if(typeof entry==='function') days30[k]=entry(d);
    }
    localStorage.setItem('shiftApp.offline30', JSON.stringify({
      ts:Date.now(), data:DATA, dia:DIA_D||null, days30:days30
    }));
  }catch(e){}
}

function _loadOfflineSnapshot(){
  try{
    var raw=localStorage.getItem('shiftApp.offline30');
    if(!raw) return false;
    var snap=JSON.parse(raw);
    if(!snap||!snap.data) return false;
    DATA=snap.data;
    ST=DATA.st||{};
    STK=DATA.stK||null;
    PAT={gwangan:DATA.gwangan,hopo:DATA.hopo};
    START=DATA.start||'2026-05-31';
    SERV_OV=DATA.ov||{};
    TR=DATA.tr||{};
    SUBWAY=DATA.subway||null;
    COMMUTE=DATA.commute||null;
    DIA_D=snap.dia||null;
    return true;
  }catch(e){ return false; }
}

function _applyDiaData(d){
  DIA_D=d;
  const _hm=t=>{const m=/^(\d{1,2}):([0-5]\d)(?::[0-5]\d)?$/.exec(typeof t==='string'?t.trim():'');return m?String(Number(m[1])).padStart(2,'0')+':'+m[2]:t;};
  Object.values(DIA_D||{}).forEach(off=>Object.values(off||{}).forEach(by=>Object.values(by||{}).forEach(rec=>{
    if(rec&&Array.isArray(rec.legs))rec.legs.forEach(l=>{l.dep=_hm(l.dep);l.arr=_hm(l.arr);});
    if(rec&&Array.isArray(rec.marks))rec.marks.forEach(mk=>{mk.at=_hm(mk.at);});
  })));
}

async function _resyncOnline(){
  try{
    if(navigator.onLine===false) return;
    const r=await fetch('/shift-app/data.json',{cache:'no-cache'});
    if(!r.ok) return;
    const isOff=r.headers.get('X-Shift-Offline')==='1';
    DATA=await r.json();
    ST=DATA.st||{}; STK=DATA.stK||null;
    PAT={gwangan:DATA.gwangan,hopo:DATA.hopo};
    START=DATA.start||'2026-05-31'; SERV_OV=DATA.ov||{};
    TR=DATA.tr||{}; SUBWAY=DATA.subway||null; COMMUTE=DATA.commute||null;
    try{const _dr=await fetch('/shift-app/dia.json',{cache:'no-cache'});if(_dr.ok)_applyDiaData(await _dr.json());}catch(e){}
    _saveOfflineSnapshot();
    _setOfflineBadge(isOff);
    try{if(typeof window._shiftUserSyncPull==='function')window._shiftUserSyncPull();}catch(e){}
    try{if(navigator.serviceWorker&&navigator.serviceWorker.controller)navigator.serviceWorker.controller.postMessage({type:'REFRESH_DATA'});}catch(e){}
    try{renderCal();renderHero();renderHomeMemo();}catch(e){}
  }catch(e){}
}

window.addEventListener('offline',()=>_setOfflineBadge(true));
window.addEventListener('online',()=>{ _resyncOnline(); });

async function boot(){
  try{loadState();}catch(e){}
  try{fontApply();}catch(e){}
  let _usedOffline=false;
  try{
    const r=await fetch('/shift-app/data.json',{cache:'no-cache'});
    if(r.headers.get('X-Shift-Offline')==='1') _usedOffline=true;
    DATA=await r.json();
    ST=DATA.st||{};
    STK=DATA.stK||null;
    PAT={gwangan:DATA.gwangan,hopo:DATA.hopo};
    START=DATA.start||'2026-05-31';
    SERV_OV=DATA.ov||{};
    TR=DATA.tr||{};
    SUBWAY=DATA.subway||null;
    COMMUTE=DATA.commute||null;
    try{const _dr=await fetch('/shift-app/dia.json',{cache:'no-cache'});if(_dr.ok){_applyDiaData(await _dr.json());}}catch(e){DIA_D=null;}
    _saveOfflineSnapshot();
    try{renderHomeMemo();}catch(e){} /* 다이아 자료가 늦게 와도 쉬는 시간 표시를 다시 맞춘다 */
  }catch(e){
    if(_loadOfflineSnapshot()){
      _usedOffline=true;
      try{renderHomeMemo();}catch(_e){}
    }else{
      const _days=document.getElementById('days');if(_days)_days.innerHTML='<div class="empty-state">데이터를 불러오지 못했어요</div>';
      _setOfflineBadge(navigator.onLine===false);
      return;
    }
  }
  _setOfflineBadge(_usedOffline || navigator.onLine===false);
  const n=new Date();viewY=n.getFullYear();viewM=n.getMonth();
  [renderCal,renderFontOpts,initUiStyle,renderReport,wxFetch].forEach(fn=>{try{if(typeof fn==='function')fn();}catch(e){}});
  try{renderHero();}catch(e){}
  try{initFolds();}catch(e){}

  // 동료 교번 화면 초기화
  (function initMate(){
    const opts=shiftOpts().map(([v,l])=>'<option value="'+v.replace(/"/g,'&quot;')+'">'+l+'</option>').join('');
    const reg=document.getElementById('btnMateReg');
    if(reg)reg.onclick=openMateReg;
    const msc=document.getElementById('mateSheetClose');if(msc)msc.onclick=mateSheetClose;
    const msh=document.getElementById('mateSheet');
    if(msh)msh.onclick=e=>{if(e.target.id==='mateSheet')mateSheetClose()};
    renderMate();syncMateSelect();if(typeof renderMeetSeg==='function')renderMeetSeg();
    const bm=document.getElementById('btnMeet');
    if(bm)bm.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['stat']).then(()=>{if(typeof findMeet==='function')findMeet();});else if(typeof findMeet==='function')findMeet();};
    const od=document.getElementById('mateOvDate');
    if(od)od.value=key(new Date());
    const os2=document.getElementById('ovShift');
    if(os2)os2.innerHTML='<option value="">선택</option>'+opts;
    const sv=document.getElementById('btnOvSave');
    if(sv)sv.onclick=()=>{ /* 261220-2397 칸없음·깨진 ov 모양에서도 던지지 않고 기존 기록 보존 */
      const _om=document.getElementById('ovMate'),_od=document.getElementById('mateOvDate');
      const mi=(_om&&typeof _om.value==='string'&&/^\d+$/.test(_om.value.trim()))?Number(_om.value.trim()):NaN; /* 261221-1850A 동료 선택 빈값·지수·16진이면 첫 동료 저장·삭제 방지 */
      const d=_od?_od.value:'';
      const sh=os2?parseOpt(os2.value):null;
      if(!Array.isArray(S.mates)||!S.mates[mi]||typeof S.mates[mi]!=='object'){toast('동료를 먼저 등록해 주세요');return}
      if(!d||!sh){toast('날짜와 바뀐 근무를 골라 주세요');return}
      if(!S.mates[mi].ov||typeof S.mates[mi].ov!=='object'||Array.isArray(S.mates[mi].ov))S.mates[mi].ov={};
      S.mates[mi].ov[d]={t:sh.t,n:sh.n};
      recentPush('mates',{name:S.mates[mi].name,office:S.mates[mi].office});
      save();renderMate();syncMateSelect();toast('변경을 저장했어요');
    };
    const cl=document.getElementById('btnOvClear');
    if(cl)cl.onclick=()=>{ /* 261220-2397 칸없음·깨진 ov 모양에서도 던지지 않고 기존 기록 보존 */
      const _om=document.getElementById('ovMate'),_od=document.getElementById('mateOvDate');
      const mi=(_om&&typeof _om.value==='string'&&/^\d+$/.test(_om.value.trim()))?Number(_om.value.trim()):NaN;
      const d=_od?_od.value:'';
      if(!Array.isArray(S.mates)||!S.mates[mi]||typeof S.mates[mi]!=='object'||!d)return;
      if(S.mates[mi].ov&&typeof S.mates[mi].ov==='object'&&!Array.isArray(S.mates[mi].ov))delete S.mates[mi].ov[d];
      save();renderMate();toast('그날 변경을 되돌렸어요');
    };
  })();

  // 집계 (지연 로딩 후 1회 초기화)
  let _statInited=false;
  window.__initStatLazy=function initStat(){
    if(_statInited)return;
    const n=new Date();stY=n.getFullYear();stM=n.getMonth();
    const pv=document.getElementById('stPrev'),nx=document.getElementById('stNext'),yr=document.getElementById('stYear');
    if(!pv)return;
    _statInited=true;
    pv.onclick=()=>{
      if(stMode==='year'){stY--;}
      else{stM--;if(stM<0){stM=11;stY--;}}
      renderStat();
    };
    nx.onclick=()=>{
      if(stMode==='year'){stY++;}
      else{stM++;if(stM>11){stM=0;stY++;}}
      renderStat();
    };
    yr.onclick=()=>{stMode=(stMode==='year')?'month':'year';renderStat();};
    renderPayOpts();
    const g=document.getElementById('payGrade'),stp=document.getElementById('payStep');
    const bs=document.getElementById('payBase'),hr=document.getElementById('payHours'),oa=document.getElementById('payOrdAllow');
    const syncBase=()=>{
      const b=payBaseOf(g.value,Number(stp.value));
      if(b){bs.value=b;bs.placeholder=b;}
    };
    if(g&&stp){
      const byEl=document.getElementById('payBaseYear'), bsEl=document.getElementById('payBaseStep');
      const upd=()=>{
        S.pay={...S.pay,grade:g.value,base:Number(bs.value)||0,hours:Number(hr.value)||209,ordAllow:oa?(Number(oa.value)||0):Number(S.pay.ordAllow)||0};
        save();renderStat();
        const _pc=document.getElementById('pcGrade'); if(_pc&&_pc.value!==g.value)_pc.value=g.value;
        const _pby=document.getElementById('pcBaseYear'); if(_pby&&S.pay.baseYear)_pby.value=String(S.pay.baseYear);
        const _pbs=document.getElementById('pcBaseStep'); if(_pbs&&S.pay.baseStep)_pbs.value=String(S.pay.baseStep);
        if(typeof pcFutureRender==='function')pcFutureRender();
      };
      const syncFromBase=()=>{ // baseYear/baseStep 이 바뀌면 올해 호봉·기본급을 다시 계산
        S.pay.baseYear=Number(byEl&&byEl.value)||PAY_DEF_YEAR;
        S.pay.baseStep=Number(bsEl&&bsEl.value)||PAY_DEF_STEP;
        if(byEl) byEl.value=String(S.pay.baseYear);
        if(bsEl) bsEl.value=String(S.pay.baseStep);
        stp.value=String(autoStep(S.pay.baseStep,S.pay.baseYear));
        syncBase();
        upd();
      };
      const syncFromStep=()=>{ // 올해 호봉을 직접 고르면 오늘 연도를 기준으로 base 를 맞춘다
        S.pay.baseYear=new Date().getFullYear();
        S.pay.baseStep=Number(stp.value)||PAY_DEF_STEP;
        if(byEl) byEl.value=String(S.pay.baseYear);
        if(bsEl) bsEl.value=String(S.pay.baseStep);
        syncBase();
        upd();
      };
      if(byEl) byEl.onchange=syncFromBase;
      if(bsEl) bsEl.onchange=syncFromBase;
      g.onchange=()=>{syncBase();upd();};
      stp.onchange=syncFromStep;
      bs.oninput=upd; hr.oninput=upd;if(oa)oa.oninput=upd;
      syncBase();
    }
    // 명세서 보정
    (function initCal(){
      const sel=document.getElementById('calMonth'), n=document.getElementById('calNight'),
            h=document.getElementById('calHol'), btn=document.getElementById('btnCal');
      if(!sel||!btn)return;
      renderCalOpts();
      sel.onchange=()=>{S.pay.calMonth=sel.value;save();updCalLabels();};
      n.oninput=()=>{S.pay.calNight=Number(n.value)||0;save();};
      h.oninput=()=>{S.pay.calHol=Number(h.value)||0;save();};
      btn.onclick=()=>{
        const [y,m]=sel.value.split('-').map(Number);
        const c=updCalLabels();
        const totN=Number(n.value)||0, totH=Number(h.value)||0;
        if(!totN&&!totH){ // 261219-915: 0원/빈 값이면 잔여 단가를 지우고 기본 계산식으로 돌아간다
          S.pay.calPerNight=0; S.pay.calPerHol=0;
          save();updCalNow();renderStat();
          toast('금액이 비어 있어 기본 계산식으로 돌아갔어요'); return;
        }
        if(totN&&!c.night){toast('그 달에 야간 근무가 없어요');return}
        if(totH&&!c.holWork){toast('그 달에 휴일 근무가 없어요');return}
        S.pay.calPerNight=totN&&c.night?totN/c.night:0;
        S.pay.calPerHol=totH&&c.holWork?totH/c.holWork:0;
        S.pay.calMonth=sel.value;
        save();updCalNow();renderStat();
        toast('명세서 기준으로 맞췄어요');
      };
      const rb=document.getElementById('btnCalReset');
      if(rb) rb.onclick=()=>{
        S.pay.calPerNight=0; S.pay.calPerHol=0;
        if(n) n.value=''; if(h) h.value='';
        save();updCalNow();renderStat();
        toast('기본 계산식으로 초기화했어요');
      };
    })();
    renderStat();
  };
  if(typeof renderStat==='function')window.__initStatLazy();


/* ── 교번계획 엑셀 업로드 ─────────────────────────── */
(function initPlanUp(){
  const file=document.getElementById('planFile');
  const btn=document.getElementById('btnPlanUp');
  const note=document.getElementById('upNote');
  const res=document.getElementById('upResult');
  if(!file||!btn)return;
  let buf=null;

  file.onchange=()=>{
    const f=file.files&&file.files[0];
    if(!f){buf=null;btn.disabled=true;return}
    if(f.size>7*1024*1024){toast('파일이 너무 커요(7MB 이하)');file.value='';return}
    const fr=new FileReader();
    fr.onload=()=>{
      const d=fr.result;
      buf=d.slice(d.indexOf(',')+1);
      note.textContent=f.name;
      btn.disabled=false;
    };
    fr.readAsDataURL(f);
  };

  btn.onclick=async()=>{
    if(!buf){toast('파일을 먼저 골라 주세요');return}
    btn.disabled=true;
    const old=btn.textContent;
    btn.textContent='읽는 중…';
    res.textContent='';
    try{
      const r=await fetch('/shift-app/api/upload',{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({file:buf,emp:S.emp||'',name:S.my||''})
      });
      const j=await r.json();
      if(!j.ok)throw new Error(j.error||'읽지 못했어요');
      // 기존 업로드 계획에 병합
      S.uplan=Object.assign({},S.uplan||{},j.plan);
      save();
      res.innerHTML='✅ <b>'+esc(j.note)+'</b> · '+j.count+'일 반영했어요.';
      toast('계획을 반영했어요');
      renderCal();
      if(typeof renderStat==='function')renderStat();
    }catch(e){
      res.innerHTML='⚠️ '+esc(e.message||'실패했어요');
    }finally{
      btn.textContent=old;
      btn.disabled=false;
    }
  };
})();

  // 바로가기 (261216-105)
  (function initQuick(){
    const g=document.getElementById('quickGrid');
    if(!g)return;
    g.querySelectorAll('.qbtn').forEach(b=>{
      b.onclick=()=>{
        const p=b.dataset.q;
        if(['change','emg','mate','meal','set','stat','alldia'].indexOf(p)<0)return; /* 261221-2050B 정해진 바로가기 아니면 빈 화면 방지 */
        const t=document.querySelector('nav button[data-p="'+p+'"]');
        if(t){t.click();return}
        goPane(p);
      };
    });
  })();


  // 테마
  (function initTheme(){
    document.querySelectorAll('[data-thm]').forEach(b=>{
      b.onclick=()=>{if(['auto','light','sepia','dark'].indexOf(b.dataset.thm)<0)return; /* 261221-2050B 정해진 테마 아니면 깨진 테마 저장 방지 */ S.theme=b.dataset.thm;save();applyTheme();toast('테마를 바꿨어요')};
    });
    applyTheme();
    try{matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if((S.theme||'auto')==='auto')applyTheme()})}catch(e){}
  })();

  const _bind=(id,prop,fn)=>{const el=document.getElementById(id);if(el)el[prop]=fn;};
  document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>goPane(b.dataset.p));
  _bind('prevM','onclick',()=>{viewM--;if(viewM<0){viewM=11;viewY--}renderCal()});
  _bind('nextM','onclick',()=>{viewM++;if(viewM>11){viewM=0;viewY++}renderCal()});
  _bind('btnToday','onclick',()=>{const d=new Date();viewY=d.getFullYear();viewM=d.getMonth();goPane('home');renderCal();renderHero()});
  const wp=document.getElementById('wkPrev'),wn=document.getElementById('wkNext');
  if(wp)wp.onclick=()=>{wkOff--;renderWeek();};
  if(wn)wn.onclick=()=>{wkOff++;renderWeek();};
  (function(){
    const ws=document.querySelector('.weekstrip');
    if(!ws)return;
    let sx=0,sy=0,lock=0; // lock: 0 미정, 1 가로(주 넘김), 2 세로(홈 스크롤)
    ws.addEventListener('touchstart',e=>{const t=e.touches[0];sx=t.clientX;sy=t.clientY;lock=0;},{passive:true});
    ws.addEventListener('touchmove',e=>{
      if(!sx)return;
      const t=e.touches[0],dx=t.clientX-sx,dy=t.clientY-sy;
      if(!lock&&(Math.abs(dx)>10||Math.abs(dy)>10))lock=Math.abs(dx)>Math.abs(dy)?1:2;
      if(lock===1)e.preventDefault(); // 가로 우세면 홈 스크롤이 끌려가지 않게
    },{passive:false});
    ws.addEventListener('touchend',e=>{
      if(!sx)return;
      const t=e.changedTouches[0];
      const dx=t.clientX-sx, dy=t.clientY-sy;
      if(lock===1)e.stopPropagation();
      if(lock===1&&Math.abs(dx)>44&&Math.abs(dx)>Math.abs(dy)*1.4){
        if(dx<0)wkOff++; else wkOff--;
        window._wkSwipeAt=Date.now();
        renderWeek();
      }
      sx=0;lock=0;
    },{passive:true});
  })();
  const ftd=document.getElementById('diaToday');
  if(ftd)ftd.onclick=findToday;
  const bt2=document.getElementById('btnToday2');
  if(bt2)bt2.onclick=()=>{const d=new Date();viewY=d.getFullYear();viewM=d.getMonth();wkOff=0;heroOff=0;goPane('cal');renderCal();renderHero()};
  _bind('shClose','onclick',closeSheet);
  const bds=document.getElementById('btnDiaSearch');
  if(bds)bds.onclick=()=>{openPop('diaPop');const _dn=document.getElementById('diaNum');if(_dn)_dn.value='';const _dr2=document.getElementById('diaRes');if(_dr2)_dr2.innerHTML=''};
  const bdt=document.getElementById('diaToday');
  if(bdt)bdt.onclick=findToday;
  const bdg=document.getElementById('diaGo');
  if(bdg)bdg.onclick=diaSearch;
  const bdn=document.getElementById('diaNum');
  if(bdn)bdn.onkeydown=e=>{if(e.key==='Enter')diaSearch()};
  const btt=document.getElementById('btnTimeTable');
  if(btt)btt.onclick=openTimeTable;
  const bbu=document.getElementById('btnBackup');
  if(bbu)bbu.onclick=()=>openPop('backupPop');
  const bbk=document.getElementById('btnBackupFile');
  if(bbk)bbk.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['emg']).then(()=>{if(typeof doBackup==='function')doBackup();});else if(typeof doBackup==='function')doBackup();};
  const brs=document.getElementById('btnRestore');
  const rfi=document.getElementById('restoreFile');
  if(brs&&rfi){brs.onclick=()=>rfi.click();rfi.onchange=()=>{if(rfi.files&&rfi.files[0]){const f=rfi.files[0];if(window.ShiftLazy)ShiftLazy.ensure(['emg']).then(()=>{if(typeof doRestore==='function')doRestore(f);});else if(typeof doRestore==='function')doRestore(f);}rfi.value=''}}

  _bind('sheet','onclick',e=>{if(e.target.id==='sheet'&&typeof closeSheet==='function')closeSheet()});
  _bind('ovDate','onchange',()=>{if(typeof updateOvPreview==='function')updateOvPreview()});
  _bind('btnSet','onclick',()=>{if(typeof doSet==='function')doSet()});
  _bind('btnReset','onclick',()=>{if(typeof doReset==='function')doReset()});
  _bind('btnIcs','onclick',exportICS);
  const bi3=document.getElementById('btnIcs2');if(bi3)bi3.onclick=exportICS;
  const bms=document.getElementById('btnMacroSave');
  if(bms)bms.onclick=()=>{
    const v=((document.getElementById('macroUrl')||{}).value||'').trim();
    if(v&&!/^https?:\/\//.test(v)){toast('https:// 로 시작하는 주소를 넣어 주세요');return}
    localStorage.setItem(MK_KEY,v);toast(v?'매크로드로이드 주소를 저장했어요':'주소를 지웠어요');
  };
  const bmg=document.getElementById('btnMacroGuide');
  if(bmg)bmg.onclick=()=>{
    mateSheetOpen('매크로 만들기 순서','MacroDroid에서 한 번만 만들면 돼요',
      '<div class="guide">'
      +'다른 앱 없이 이 순서대로 만들면 돼요.<br><br>'
      +'<b>1.</b> MacroDroid를 설치하고 열어 주세요.<br>'
      +'<b>2.</b> 매크로 추가 → 트리거에서 <b>웹훅(URL)</b>을 고르고, 식별자에 <b>근무알람세팅</b>을 넣어 주세요.<br>'
      +'<b>3.</b> 웹훅 파라미터로 변수 <b>hour</b>, <b>minute</b>, <b>msg</b>를 만들어 주세요. 이 앱이 알람 시각을 이 이름으로 보내요.<br>'
      +'<b>4.</b> 동작에 <b>조건 분기</b>를 넣어요: hour가 -1이면 기존 근무알람을 지우는 동작(알람 삭제), 아니면 <b>알람 설정</b> 동작으로 hour시 minute분, 이름은 msg로 등록해요.<br>'
      +'<b>5.</b> 매크로를 저장하고, 웹훅 URL을 복사해 이 앱 설정의 웹훅 주소 칸에 붙여 넣은 뒤 <b>주소 저장</b>을 눌러 주세요.<br>'
      +'<b>6.</b> <b>테스트 발송</b>을 눌러 2분 뒤 알람이 폰 알람 목록에 뜨는지 확인해 주세요.<br><br>'
      +'이 앱은 알람 등록 때 hour=-1로 기존 근무알람을 먼저 비우고, hour·minute·msg로 하나씩 다시 등록해요.'
      +'</div>');
  };
  const bmf=document.getElementById('btnMacroFile');
  if(bmf)bmf.onclick=()=>{
    const txt=['근무알람세팅 매크로 설정 순서','',
      '1. MacroDroid 설치: https://play.google.com/store/apps/details?id=com.arlosoft.macrodroid',
      '2. 매크로 추가 -> 트리거: 웹훅(URL), 식별자: 근무알람세팅',
      '3. 웹훅 파라미터 변수 만들기: hour, minute, msg',
      '4. 동작: 조건 분기 - hour가 -1이면 기존 근무알람 삭제, 아니면 알람 설정(hour시 minute분, 이름 msg)',
      '5. 매크로 저장 -> 웹훅 URL 복사 -> 교번앱 설정 웹훅 주소 칸에 붙여넣고 주소 저장',
      '6. 테스트 발송으로 2분 뒤 알람 확인','',
      '앱 발송 형식: GET 웹훅, hour=-1 초기화 / hour, minute, msg=근무알람 등록'].join('\n');
    const blob=new Blob([txt],{type:'text/plain;charset=utf-8'});
    const a=document.createElement('a');a.href=URL.createObjectURL(blob);
    a.download='근무알람세팅_설정순서.txt';document.body.appendChild(a);a.click();document.body.removeChild(a);
    setTimeout(()=>URL.revokeObjectURL(a.href),3000);
    toast('설정 순서 파일을 내려받았어요');
  };
  const bmt=document.getElementById('btnMacroTest');
  if(bmt)bmt.onclick=()=>{
    const v=((document.getElementById('macroUrl')||{}).value||'').trim();
    if(!v){toast('주소를 먼저 넣어 주세요');return}
    const t=new Date(Date.now()+2*60000);
    sendMacro(v,{hour:t.getHours(),minute:t.getMinutes(),msg:'근무알람 테스트'})
      .then(()=>toast('2분 뒤로 테스트 알람을 보냈어요. 폰 알람 목록을 확인해 주세요'))
      .catch(()=>toast('신호를 보내지 못했어요. 주소를 확인해 주세요'));
  };
  document.querySelectorAll('nav button').forEach(b=>{
    if(b.dataset.p==='stat')b.addEventListener('click',()=>{
      try{ssNightProb();eduDays();nowMates();renderYear();renderLeave();renderLeaveYear();}catch(e){}
    });
    if(b.dataset.p==='emg')b.addEventListener('click',()=>{
      try{Promise.resolve(loadManual()).then(()=>{try{renderEmg();renderFaultSys();renderFaultList();}catch(e){}}).catch(()=>{});}catch(e){}
    });
  });
  const wsg=document.getElementById('wxSeg');
  if(wsg)wsg.querySelectorAll('button').forEach(b=>{
    b.onclick=()=>{setWxOn(b.dataset.wx==='1');wxRender();
      if(b.dataset.wx==='1'&&!WXDATA)wxFetch();
      toast(b.dataset.wx==='1'?'날씨를 출발 시각에 반영할게요':'날씨 반영을 껐어요');};
  });
  const fq=document.getElementById('faultQ');
  if(fq)fq.oninput=()=>{if(typeof renderFaultList==='function')renderFaultList()};
  const bp2=document.getElementById('btnPdf');
  if(bp2)bp2.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['stat']).then(()=>{if(typeof exportPDF==='function')exportPDF();});else if(typeof exportPDF==='function')exportPDF();};
  const bi2=document.getElementById('btnImg');
  if(bi2)bi2.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['emg']).then(()=>{if(typeof exportImage==='function')exportImage();});else if(typeof exportImage==='function')exportImage();};
  const ap=document.getElementById('alarmPop');
  if(ap){
    _bind('alarmCancel','onclick',closeAlarmPop);
    _bind('alarmDim','onclick',closeAlarmPop);
    _bind('alarmOk','onclick',()=>{if(typeof registerAlarms==='function')registerAlarms(ap._dt,ap._list||[])});
  }
  const bcw=document.getElementById('btnCopyWidget');
  if(bcw)bcw.onclick=()=>copyText(location.origin+location.pathname+'?widget=1','히어로보드 주소를 복사했어요');
  const bcw2=document.getElementById('btnCopyCalWidget');
  if(bcw2)bcw2.onclick=()=>copyText(location.origin+location.pathname+'?widget=cal','달력 주소를 복사했어요');
  const bcc=document.getElementById('btnCopyCal');
  if(bcc)bcc.onclick=()=>{
    const t=entry(new Date()),sp=span(t,new Date());
    copyText('오늘('+key(new Date())+') 근무: '+shiftName(t)+(sp?' / 출근 '+startTime(t,new Date()):''),'오늘 근무를 복사했어요');
  };
  _bind('btnClear','onclick',()=>{
    if(!confirm('바꾼 기록을 모두 지울까요?'))return;
    S.ov={};save();renderCal();refreshChange();renderSet();toast('모두 지웠어요');
  });
  document.querySelectorAll('[data-off]').forEach(b=>b.onclick=()=>{
    if(b.dataset.off!=='gwangan'&&b.dataset.off!=='hopo')return; /* 261221-2045C 정해진 사업소·조 아니면 깨진 값 저장 방지 */
    /* 261222-SHIFT-PROP5 소속 잠금: 설정 화면에서만, 확인 창을 거쳐 바꾼다.
       식사 탭 등 보기 전용 버튼은 소속을 바꾸지 못한다. */
    if(!b.closest('#pane-set'))return;
    if(normOffice(S.office)!==b.dataset.off
      &&!confirm('소속을 '+officeLabel(b.dataset.off)+(b.dataset.off==='hopo'?'로':'으로')+' 바꿀까요? 맨 위 문구와 달력이 함께 바뀌어요.'))return;
    setOffice(b.dataset.off);renderSet();renderCal();refreshChange();
    toast((officeLabel(S.office))+' 기준으로 바꿨어요');
  });
  document.querySelectorAll('[data-jo]').forEach(b=>b.onclick=()=>{if(typeof b.dataset.jo!=='string'||!/^[A-Za-z0-9\uac00-\ud7a3]{1,4}$/.test(b.dataset.jo.trim()))return;S.jo=b.dataset.jo.trim();save();renderSet();renderTeam()});
  _bind('myName','oninput',e=>{S.my=e.target.value;save();renderTeam()});
}
try{Promise.resolve(boot()).catch(()=>{});}catch(e){}
setInterval(alarmTick,60000);
setTimeout(alarmTick,3000);

/* 261218-37: 날짜 앵커 — 자정이 지나거나 앱을 다시 열었을 때 '오늘 근무' 기준을 새 날짜로 다시 고정한다. */
let dayAnchorKey=key(new Date());
function checkDayAnchor(){
  const now=new Date(), k=key(now);
  if(k===dayAnchorKey) return;
  const prevM=String(dayAnchorKey).slice(0,7), nowM=k.slice(0,7);
  dayAnchorKey=k;
  if(typeof heroOff!=='undefined') heroOff=0;
  if(typeof viewY!=='undefined' && viewY+'-'+String(viewM+1).padStart(2,'0')===prevM && nowM!==prevM){ viewY=now.getFullYear(); viewM=now.getMonth(); }
  try{ if(typeof renderHero==='function') renderHero(); }catch(e){}
  try{ if(typeof renderCal==='function') renderCal(); }catch(e){}
  try{
    const mp=document.getElementById('pane-meal');
    if(mp && mp.classList.contains('on') && typeof mlLoadWeek==='function') mlLoadWeek();
  }catch(e){}
}
document.addEventListener('visibilitychange',()=>{ if(document.visibilityState==='visible') checkDayAnchor(); });
window.addEventListener('focus', checkDayAnchor);
setInterval(checkDayAnchor,60000);

/* 261217-9937: 기기에 등록된 사용자 정보가 없으면 첫 화면에 '내 교번 등록' 카드를 띄운다.
   등록하면 그 사람의 기지·조·기준일·그날 근무로 패턴을 잡아 달력 전체를 본인 교번으로 채운다.
   지우 님 기기(이미 S.my/S.emp 저장됨)에는 이 카드가 뜨지 않는다. */
/* 261217-9937: loadState() 가 patOffset·ownPat·uid·hireDate·soloDate 를 복원하지 않아
   새로고침하면 등록한 교번이 사라졌다. 저장값에서 한 번 직접 되살린다. */
function _onbValidOffset(v){ return typeof v==='number' && isFinite(v) && Math.floor(v)===v && v>=0 && v<1000; }
function _onbValidOffice(v){ return v==='gwangan' || v==='hopo'; }
function _onbValidDate(v){ var m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(String(v||'')); if(!m)return false; var d=new Date(Number(m[1]),Number(m[2])-1,Number(m[3])); return d.getFullYear()===Number(m[1])&&d.getMonth()===Number(m[2])-1&&d.getDate()===Number(m[3]); }
function _onbValidUid(v){ return typeof v==='string' && !!v.trim() && v.trim().length<=64 && !/[\u0000-\u001f]/.test(v); }
function _onbValidJo(v){ return (typeof v==='string' && /^[A-Za-z0-9\uac00-\ud7a3]{1,4}$/.test(v.trim())) ? v.trim() : 'A'; }
function _onbValidKind(v){ return ['day','night','rest','off','d1','standby'].indexOf(v)>=0; }
function _onbValidDia(v){ return v==null || (typeof v==='number' && isFinite(v) && Math.floor(v)===v && v>=1 && v<=60); }
function _onbDiaNum(v){ if(typeof v==='number') return (isFinite(v)&&Math.floor(v)===v)?v:null; if(typeof v==='string'&&/^\d+$/.test(v.trim())) return Number(v.trim()); return null; } /* 261221-S1225A: 참값·배열·16진·지수 표기는 다이아번호로 보지 않는다 */
(function(){
  try{
    var s=JSON.parse(localStorage.getItem(LSKEY)||'null');
    if(!s || typeof s!=='object' || Array.isArray(s)) return;
    if(_onbValidOffset(s.patOffset) && S.patOffset==null) S.patOffset=s.patOffset;
    if(_onbValidOffice(s.patOffice) && !S.patOffice) S.patOffice=s.patOffice;
    if(s.ownPat===true) S.ownPat=true;
    if(s.patSet===true && _onbValidOffset(S.patOffset)) S.patSet=true;
    if(_onbValidUid(s.uid) && !S.uid) S.uid=s.uid.trim();
    if(_onbValidDate(s.hireDate) && !S.hireDate) S.hireDate=s.hireDate;
    if(_onbValidDate(s.soloDate) && !S.soloDate) S.soloDate=s.soloDate;
  }catch(e){}
})();
function onbRegistered(){
  try{ return !!(String(S.my||'').trim() || String(S.emp||'').trim()); }catch(e){ return true; }
}
function onboardSave(){
  var nm=(document.getElementById('onbName')||{}).value||'';
  var em=(document.getElementById('onbEmp')||{}).value||'';
  var off=(document.getElementById('onbOffice')||{}).value||S.office||'gwangan';
  var jo=_onbValidJo(S.jo);
  var kind=(document.getElementById('onbKind')||{}).value||'';
  var _numRaw=(document.getElementById('onbNum')||{}).value;
  var num=(typeof _numRaw==='string'&&_numRaw.trim()==='')?null:(_onbDiaNum(_numRaw)===null?NaN:_onbDiaNum(_numRaw));
  var homeStn=(document.getElementById('onbHomeStation')||{}).value||'';
  var note=document.getElementById('onbNote');
  nm=String(nm).trim().slice(0,40); em=String(em).trim().slice(0,20);
  if(!nm){ if(note)note.textContent='이름을 넣어 주세요.'; return false; }
  if(!_onbValidOffice(off)) off='gwangan';
  var _kinds=['day','night','rest','off','d1','standby'];
  if(kind && _kinds.indexOf(kind)<0){
    if(note)note.textContent='오늘 근무 종류를 정확히 골라 주세요.'; return false;
  }
  if(num!=null && (!isFinite(num) || Math.floor(num)!==num || num<1 || num>60)){
    if(note)note.textContent='다이아 번호는 1부터 60 사이로 넣어 주세요.'; return false;
  }
  var _newOffset=null;
  if(kind){
    var _now=new Date();
    var _todayDt=_now.getFullYear()+'-'+String(_now.getMonth()+1).padStart(2,'0')+'-'+String(_now.getDate()).padStart(2,'0');
    var arr=(PAT && Array.isArray(PAT[off]))?PAT[off]:[];
    var diff=daysBetween(D(START),D(_todayDt));
    if(!arr.length || !isFinite(diff)){ if(note)note.textContent='오늘 근무를 기본 패턴에서 찾지 못했어요. 근무 종류·번호를 확인해 주세요.'; return false; }
    var best=-1;
    for(var i=0;i<arr.length;i++){
      if(Array.isArray(arr[i]) && arr[i][0]===kind && (!num||_onbDiaNum(arr[i][1])===num)){ best=i; break; }
    }
    if(best<0){ if(note)note.textContent='오늘 근무를 기본 패턴에서 찾지 못했어요. 근무 종류·번호를 확인해 주세요.'; return false; }
    _newOffset=((best-diff)%arr.length+arr.length)%arr.length;
  }
  S.my=nm; S.emp=em; setOffice(off); S.jo=jo; S.ownPat=true;
  if(_newOffset!=null){ S.patOffset=_newOffset; S.patOffice=off; S.patSet=true; }
  if(homeStn){
    try{
      if(typeof savePlaceCfg==='function' && typeof PLACE_CFG!=='undefined'){
        savePlaceCfg(Object.assign({}, PLACE_CFG, {defFrom:homeStn}));
      }else if(typeof PLACE_CFG!=='undefined'){
        PLACE_CFG.defFrom=homeStn;
        localStorage.setItem('shiftApp.placeCfg', JSON.stringify(PLACE_CFG));
      }
      S.commute=Object.assign({}, (S.commute&&typeof S.commute==='object'&&!Array.isArray(S.commute))?S.commute:{}, {from:homeStn});
    }catch(e){}
  }
  save();
  var ov=document.getElementById('onboardOv');
  if(ov)ov.remove();
  try{if(typeof renderPlaceCfg==='function')renderPlaceCfg();if(typeof renderCommuteSet==='function')renderCommuteSet();renderSet();renderTeam();renderCal();renderHero();}catch(e){}
  toast('등록했어요. '+(S.my||'')+' 님 교번으로 맞췄어요');
  return true;
}
function initOnboard(){
  try{
    if(/[?&]widget=/.test(location.search)) return;      // 위젯 모드에는 띄우지 않는다
    if(onbRegistered()) return;
    if(document.getElementById('onboardOv')) return;
    var _dg=document.getElementById('diaGuideOv'); if(_dg && _dg.style.display!=='none') return; // 261218-81: 안내 두 개 겹침 방지
    var ov=document.createElement('div');
    ov.id='onboardOv';
    ov.style.cssText='position:fixed;left:0;right:0;bottom:0;top:'+ovTopPx()+'px;z-index:9999;background:rgba(20,19,15,.55);display:flex;align-items:flex-start;justify-content:center;padding:20px 0;overflow:auto;-webkit-overflow-scrolling:touch';
    var inp='width:100%;box-sizing:border-box;padding:11px 12px;font-size:15px;border-radius:10px;border:1px solid var(--onb-line);margin-top:4px;background:var(--onb-inp);color:var(--onb-ink)';
    var lab='display:block;font-size:11.5px;color:var(--onb-lab);font-weight:700;margin-top:10px';
    var off='', stnOpts='';
    ['gwangan','hopo'].forEach(function(v){ off+='<option value="'+v+'"'+(v===(S.office||'gwangan')?' selected':'')+'>'+stnLabel(v)+'</option>'; });
    var defFrom=(typeof PLACE_CFG!=='undefined'&&PLACE_CFG.defFrom)?PLACE_CFG.defFrom:'부전';
    var stns=(typeof metroStations==='function')?metroStations():['부전','서면','광안','호포','장산','양산'];
    stns.forEach(function(st){ stnOpts+='<option value="'+st+'"'+(st===defFrom?' selected':'')+'>'+st+'역</option>'; });
    ov.innerHTML='<div style="width:100%;max-width:520px;background:var(--onb-bg);color:var(--onb-ink);border-radius:20px;padding:20px 18px calc(20px + env(safe-area-inset-bottom));box-shadow:0 -8px 30px rgba(0,0,0,.18)">'
      +'<div style="font-weight:800;font-size:18px;color:var(--onb-ink)">1분 교번 등록 (3칸)</div>'
      +'<div style="font-size:13px;line-height:1.6;color:var(--onb-sub);margin-top:4px">사번·오늘 근무·집 출발역 3칸만 넣으면 내 교번과 출근 열차가 바로 맞춰져요.</div>'
      +'<div style="margin-top:10px;padding:10px 12px;border-radius:12px;border:1px solid var(--onb-line)">'
      +'<div style="font-size:12px;font-weight:800;color:var(--onb-lab)">① 사번 · 이름</div>'
      +'<div style="display:flex;gap:8px;flex-wrap:wrap">'
      +'<label style="'+lab+';flex:1;min-width:110px">사번<input type="text" id="onbEmp" placeholder="사번 (예: 115740)" inputmode="numeric" style="'+inp+'"></label>'
      +'<label style="'+lab+';flex:1;min-width:120px">이름<input type="text" id="onbName" placeholder="이름" style="'+inp+'"></label></div></div>'
      +'<div style="margin-top:8px;padding:10px 12px;border-radius:12px;border:1px solid var(--onb-line)">'
      +'<div style="font-size:12px;font-weight:800;color:var(--onb-lab)">② 사업소 · 오늘 본다이아</div>'
      +'<div style="display:flex;gap:8px;flex-wrap:wrap">'
      +'<label style="'+lab+';flex:1;min-width:100px">사업소<select id="onbOffice" style="'+inp+'">'+off+'</select></label>'
      +'<label style="'+lab+';flex:1;min-width:110px">오늘 근무<select id="onbKind" style="'+inp+'">'
      +'<option value="">선택 (모르면 비움)</option>'
      +'<option value="day">주간 다이아</option><option value="night">야간 다이아</option>'
      +'<option value="rest">비번</option><option value="off">휴무</option>'
      +'<option value="d1">대기1</option><option value="standby">스탠바이</option></select></label>'
      +'<label style="'+lab+';flex:0.8;min-width:84px">다이아 번호<input type="number" id="onbNum" min="1" max="60" placeholder="번호" style="'+inp+'"></label></div></div>'
      +'<div style="margin-top:8px;padding:10px 12px;border-radius:12px;border:1px solid var(--onb-line)">'
      +'<div style="font-size:12px;font-weight:800;color:var(--onb-lab)">③ 집 출발역</div>'
      +'<select id="onbHomeStation" style="'+inp+'">'+stnOpts+'</select></div>'
      +'<div style="font-size:12.5px;color:var(--onb-sub);font-weight:600;padding:8px 0 0" id="onbNote"></div>'
      +'<button class="btn pri" id="onbSave" style="width:100%;margin-top:12px">등록하고 시작하기</button>'
      +'<div style="font-size:12px;color:var(--onb-sub);text-align:center;margin-top:10px;line-height:1.6">설정 탭의 <b>내 정보 등록</b>에서 언제든 바꿀 수 있어요.</div>'
      +'</div>';
    document.body.appendChild(ov);
    fitOvTop(ov);
    document.getElementById('onbSave').onclick=onboardSave;
  }catch(e){}
}
(function(){
  var n=0;
  var t=setInterval(function(){
    n++;
    try{ if(typeof S!=='undefined' && typeof DATA!=='undefined' && DATA && !onbRegistered()){ initOnboard(); } }catch(e){}
    try{ if(S&&(S.my||S.emp)){ var o=document.getElementById('onboardOv'); if(o)o.remove(); clearInterval(t); } }catch(e){}
    if(n>40)clearInterval(t);
  },300);
})();
/* 261217-9937: 본인 등록(ownPat)이면 지우 님 개인 교번(SERV_OV·PLAN2026·plan2027)을 쓰지 않는다. */
(function(){
  try{
    if(typeof entryRaw!=='function') return;
    var _origEntryRaw=entryRaw;
    entryRaw=function(dt){
      if(typeof S!=='undefined' && S && (S.ownPat || !onbRegistered())){
        var k=key(dt);
        if(S.ov && typeof S.ov==='object' && !Array.isArray(S.ov) && S.ov[k] && typeof S.ov[k]==='object' && !Array.isArray(S.ov[k])){var o=S.ov[k];if(_onbValidKind(o.t)&&_onbValidDia(o.n))return {t:o.t,n:o.n,ov:true};}
        if(S.uplan&&typeof S.uplan==='object'&&!Array.isArray(S.uplan)&&Array.isArray(S.uplan[k])){var q=S.uplan[k];if(_onbValidKind(q[0])&&_onbValidDia(q[1]))return {t:q[0],n:q[1],plan:true};}
        return baseEntry(dt);
      }
      return _origEntryRaw(dt);
    };
  }catch(e){}
})();

/* SHIFT_USER_SYNC: 사번 → 서버 shift_dia.db users 에 저장하고, 다른 기기에서도 같은 사번이면
   같은 교번(pat_offset)을 받게 한다. 실패해도 앱은 로컬 값으로 계속 돈다. */
(function(){
  function todayStr(){ var d=new Date(); return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'); }
  function syncPush(){
    try{
      var emp=String(S.emp||'').trim(); if(!emp) return;
      var body={emp:emp.slice(0,20), name:String(S.my||'').slice(0,40), office:_onbValidOffice(S.office)?S.office:'gwangan', jo:_onbValidJo(S.jo),
                pat_offset:(_onbValidOffset(S.patOffset)?S.patOffset:null), pat_set:S.patSet?1:0};
      fetch('/shift-app/api/user',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),credentials:'same-origin'})
        .then(function(r){return r.json()}).then(function(j){ if(j&&j.ok) window._shiftUserServer=(j.user||null); })
        .catch(function(){});
    }catch(e){}
  }
  function syncPull(){
    try{
      var emp=String(S.emp||'').trim(); if(!emp) return;
      fetch('/shift-app/api/user?emp='+encodeURIComponent(emp)+'&ds='+todayStr(),{credentials:'same-origin'})
        .then(function(r){return r.json()}).then(function(j){
          if(!j||!j.ok||!j.user||typeof j.user!=='object'||Array.isArray(j.user)) return;
          window._shiftUserServer=j.user;
          var su=j.user;
          if(!S.patSet && _onbValidOffset(su.pat_offset)){
            S.patOffset=su.pat_offset; S.patOffice=_onbValidOffice(su.office)?su.office:S.office; S.patSet=true; save();
            try{ renderCal(); renderHero(); }catch(e){}
          }
          window._shiftUserToday=(j.today&&typeof j.today==='object'&&!Array.isArray(j.today))?j.today:null;
          try{ if(typeof renderHero==='function') renderHero(); }catch(e){}
        }).catch(function(){});
    }catch(e){}
  }
  window._shiftUserSyncPush=syncPush; window._shiftUserSyncPull=syncPull;
  // 온보딩 저장 직후
  try{
    var _os=onboardSave;
    onboardSave=function(){ var _r=_os(); if(_r!==false) syncPush(); return _r; };
  }catch(e){}
  // 설정 탭 '내 정보 등록' 저장 버튼에 덧붙임
  document.addEventListener('click', function(ev){
    var t=ev.target; if(!t||!t.id) return;
    if(t.id==='btnProfSave'){ setTimeout(syncPush, 50); setTimeout(syncPull, 900); }
  }, true);
  // 부팅 뒤 한 번 당겨온다
  setTimeout(syncPull, 1800);
})();