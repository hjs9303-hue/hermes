/* --- 원문 1101-1242행: 매크로드로이드 알람·발화 기록 --- */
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


/* @@SH-SLICE-END@@ */
/* 261220-1854A */
