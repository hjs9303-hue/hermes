/* --- 원문 1071-1100행: 조 편성·설정 화면 --- */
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


/* @@SH-SLICE-END@@ */
