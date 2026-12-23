/* life_src/modules/00-core.js — 생활앱 공통(상태·API·색 규칙·테마·자동갱신) 261217-121/122/124 */
const WHO_LIST = ['지우','유경','어머니','유주'];
const WHO_ICON = {'지우':'👨','유경':'👩','어머니':'👵','유주':'🧒'};
const API_ITEMS = '/life-app/api/items';
const API_YUJU_PHOTO = '/life-app/api/yuju/photo';
const DESIGNS = ['claude','light','dark','glass','minimal'];

let ITEMS = [];
let SYNC = {at:null, ok:true, err:'', updated:null, sig:''};
let VIEW = 'home';
let ADMIN_MODE = false;

function isoDay(d){
  const p=n=>String(n).padStart(2,'0');
  return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate());
}
function todayIso(){ return isoDay(new Date()); }
function daysLeft(ds){
  if(!ds) return 9999;
  const t=new Date(ds+'T00:00:00'), n=new Date(); n.setHours(0,0,0,0);
  return Math.round((t-n)/86400000);
}
/* 색 규칙: 놓침(빨강) · 오늘/임박 3일(주황) · 다가오는(파랑) · 완료(초록) */
function stateOf(it){
  if(it.done) return 'done';
  const d=daysLeft(it.date);
  if(d<0) return 'missed';
  if(d<=3) return 'soon';
  return 'later';
}
const ST_TEXT={missed:'놓침', soon:'임박', later:'다가옴', done:'완료'};
const ST_ORDER={missed:0, soon:1, later:2, done:3};
/* 유주 성장·사진은 '할 일'이 아니라 이미 남긴 기록 — 놓침/임박 집계에서 뺀다 */
const RECORD_KINDS={growth:1, photo:1};
function isRecord(it){
  return !!it && it.tab==='yuju' && RECORD_KINDS[it.kind||'']===1;
}
function taskItems(list){
  return list.filter(it=>!isRecord(it));
}

function esc(s){
  return String(s==null?'':s).replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function fmtDate(ds){
  if(!ds) return '';
  const p=ds.split('-');
  return (+p[1])+'/'+(+p[2]);
}
function ddayText(it){
  const d=daysLeft(it.date);
  if(it.done) return '완료';
  if(!it.date) return '';
  if(d===0) return '오늘';
  if(d>0) return d+'일 남음';
  return (-d)+'일 지남';
}
/* 남은 기간 막대(%): 가까울수록 길다 */
function barPct(it){
  const d=daysLeft(it.date);
  if(it.done) return 0;
  if(!it.date) return 12;
  if(d<0) return 100;
  if(d>=30) return 12;
  return Math.max(12, Math.round(100-(d/30)*88));
}

/* 탭별 자료를 화면용으로 펼친다 — 돈 항목은 매달 결제일(day)을 이번/다음 회차 날짜로 */
function resolvedItems(){
  return ITEMS.map(it=>{
    if(it.tab==='money' && it.day && typeof moneyNextDate==='function'){
      return Object.assign({}, it, {date: moneyNextDate(it.day)});
    }
    return it;
  });
}

function isTyping(){
  const a=document.activeElement;
  if(!a) return false;
  const tag=(a.tagName||'').toUpperCase();
  return tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT';
}

function preserveState(fn){
  const sy=window.scrollY||0;
  const opens=[];
  document.querySelectorAll('details[id]').forEach(d=>{ if(d.open) opens.push(d.id); });
  fn();
  opens.forEach(id=>{ const d=document.getElementById(id); if(d) d.open=true; });
  window.scrollTo(0, sy);
}

/* 브라우저가 영어로 주는 연결 오류를 화면 문구로 바꾼다 */
function friendlyErr(e){
  const m=String((e&&e.message)||e||'');
  if(/Failed to fetch|NetworkError|Load failed|network error|ERR_/i.test(m)) return '연결이 끊겼어요';
  if(/^응답 401$/.test(m)||/\block\b/i.test(m)) return '잠금이 풀리지 않았어요';
  return m;
}

async function loadItems(opts){
  const silent = !!(opts && opts.silent);
  try{
    const r=await fetch(API_ITEMS+'?t='+Date.now(), {cache:'no-store'});
    if(!r.ok) throw new Error('응답 '+r.status);
    const j=await r.json();
    if(!j.ok) throw new Error(j.error||'불러오기 실패');
    const nextItems=j.items||[];
    const sig=JSON.stringify(nextItems);
    const changed=(sig!==SYNC.sig);
    ITEMS=nextItems;
    SYNC={at:new Date(), ok:true, err:'', updated:j.updated||null, sig:sig};
    if(!silent || (changed && !isTyping())){
      preserveState(()=>{ if(typeof renderAll==='function') renderAll(); });
    } else if(typeof updateSyncBar==='function'){
      updateSyncBar();
    }
  }catch(e){
    SYNC={at:SYNC.at, ok:false, err:friendlyErr(e), updated:SYNC.updated, sig:SYNC.sig};
    if(typeof updateSyncBar==='function') updateSyncBar();
    else if(typeof renderAll==='function') renderAll();
  }
}

async function postItem(payload){
  try{
    const r=await fetch(API_ITEMS, {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify(payload)});
    const j=await r.json().catch(()=>({}));
    if(!r.ok || !j.ok){ toast(j.error||'저장 실패'); return null; }
    ITEMS=j.items||ITEMS;
    SYNC={at:new Date(), ok:true, err:'', updated:j.updated||null, sig:JSON.stringify(ITEMS)};
    preserveState(()=>{ if(typeof renderAll==='function') renderAll(); });
    return j;
  }catch(e){ toast('저장 실패: '+(e.message||e)); return null; }
}

function readFileAsDataUrl(file){
  return new Promise((resolve, reject)=>{
    const fr=new FileReader();
    fr.onload=()=>resolve(String(fr.result||''));
    fr.onerror=()=>reject(new Error('사진 파일을 읽지 못했어요'));
    fr.readAsDataURL(file);
  });
}

async function uploadYujuPhoto(file){
  if(!file) return null;
  if(file.size > 10*1024*1024){
    toast('사진 크기는 10MB 이하만 올릴 수 있어요');
    return null;
  }
  try{
    const dataUrl=await readFileAsDataUrl(file);
    const r=await fetch(API_YUJU_PHOTO, {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({data:dataUrl, name:file.name||''})
    });
    const j=await r.json().catch(()=>({}));
    if(!r.ok || !j.ok){ toast(j.error||'사진 저장 실패'); return null; }
    return j;
  }catch(e){
    toast('사진 저장 실패: '+(e.message||e));
    return null;
  }
}

function toast(msg){
  let el=document.getElementById('toast');
  if(!el){ el=document.createElement('div'); el.id='toast'; document.body.appendChild(el); }
  el.textContent=msg; el.className='show';
  clearTimeout(el._t);
  el._t=setTimeout(()=>{ el.className=''; }, 2400);
}

/* 색 규칙으로 항목 수 — 목록과 같은 자료에서 센다(단일 출처) */
function countsOf(list){
  const c={missed:0, soon:0, later:0, done:0};
  list.forEach(it=>{ c[stateOf(it)]++; });
  return c;
}
function sortItems(list){
  return list.slice().sort((a,b)=>{
    const sa=stateOf(a), sb=stateOf(b);
    if(ST_ORDER[sa]!==ST_ORDER[sb]) return ST_ORDER[sa]-ST_ORDER[sb];
    if((a.date||'9999')!==(b.date||'9999')) return (a.date||'9999')<(b.date||'9999')?-1:1;
    return String(a.title||'').localeCompare(String(b.title||''));
  });
}

/* 디자인 종류 적용 (클로드형·밝은형·어두운형·유리형·최소형) */
function getDesign(){
  try{
    const d=localStorage.getItem('life_design')||'claude';
    return DESIGNS.indexOf(d)>=0?d:'claude';
  }catch(e){ return 'claude'; }
}
function applyDesign(d){
  d=DESIGNS.indexOf(d)>=0?d:'claude';
  if(d==='claude') document.documentElement.removeAttribute('data-design');
  else document.documentElement.setAttribute('data-design', d);
  try{ localStorage.setItem('life_design', d); }catch(e){}
  document.querySelectorAll('#dsGrid .ds-opt').forEach(b=>{
    b.classList.toggle('on', b.dataset.design===d);
  });
}
function setAdminMode(on){
  ADMIN_MODE=!!on;
  document.body.classList.toggle('admin-on', ADMIN_MODE);
  const btn=document.getElementById('adminToggleBtn');
  if(btn) btn.textContent=ADMIN_MODE?'켜짐':'꺼짐';
  const cnt=document.getElementById('admCount');
  if(cnt) cnt.textContent='전체 기록 '+ITEMS.length+'건';
}
