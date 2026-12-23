/* --- 원문 5492-5547행: 근무 집계 --- */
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

/* @@SH-SLICE-END@@ */
