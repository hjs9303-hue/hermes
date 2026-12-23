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

;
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

