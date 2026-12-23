/* --- 원문 1-356행: 상태·저장·근무 판정(entry/label/span)·상수 --- */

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

/* @@SH-SLICE-END@@ */
