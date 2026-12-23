/* --- 원문 5719-5865행: 연봉·미래 월급 계산기 --- */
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

/* @@SH-SLICE-END@@ */
