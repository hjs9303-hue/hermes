/* --- 원문 5866-6295행: 다크 모드·동료 교번 --- */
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

/* @@SH-SLICE-END@@ */
