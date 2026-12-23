/* --- 원문 5548-5718행: 급여표·호봉 승급·명세서 보정 --- */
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

/* @@SH-SLICE-END@@ */
/* 261220-1847B */
