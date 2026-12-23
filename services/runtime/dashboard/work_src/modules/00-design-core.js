const WDESIGNS = ["claude","light","dark","glass","minimal"];
function wdesignGet(){ try{ var d=String(localStorage.getItem('wm_design')||'claude').trim().toLowerCase(); return WDESIGNS.indexOf(d)>=0?d:'claude'; }catch(e){ return 'claude'; } }
function _wmEl(id){ try{ return (typeof document!=='undefined'&&document&&typeof document.getElementById==='function')?document.getElementById(id):null; }catch(e){ return null; } } // 261220-1922C
function applyWdesign(d){ d = (typeof d==='string') ? d.trim().toLowerCase() : d; d = WDESIGNS.indexOf(d)>=0 ? d : 'claude'; /* 261221-0101C 공백·대문자 디자인값도 제 디자인으로, 공식원문 무변경 */ var root=(typeof document!=='undefined'&&document)?document.documentElement:null; if(root){ if(d==='claude'&&typeof root.removeAttribute==='function') root.removeAttribute('data-design'); else if(d!=='claude'&&typeof root.setAttribute==='function') root.setAttribute('data-design', d); } try{ localStorage.setItem('wm_design', d); }catch(e){} var o=_wmEl('dsOpts'); if(o&&typeof o.querySelectorAll==='function'){ Array.prototype.forEach.call(o.querySelectorAll('button'), function(b){ if(b&&b.classList&&typeof b.classList.toggle==='function') b.classList.toggle('on', !!(b.dataset&&b.dataset.wdesign===d)); }); } }
function openDesignSheet(){ var sh=_wmEl('dsSheet'); if(sh&&sh.classList&&typeof sh.classList.add==='function'){ sh.classList.add('on'); applyWdesign(wdesignGet()); } }
function closeDesignSheet(){ var sh=_wmEl('dsSheet'); if(sh&&sh.classList&&typeof sh.classList.remove==='function') sh.classList.remove('on'); }
applyWdesign(wdesignGet());
if(typeof document!=='undefined'&&document&&typeof document.addEventListener==='function') document.addEventListener('DOMContentLoaded', function(){ // 261220-1922C
  var o=_wmEl('dsOpts');
  if(o&&typeof o.addEventListener==='function') o.addEventListener('click', function(e){ var b=(e&&e.target&&typeof e.target.closest==='function')?e.target.closest('button[data-wdesign]'):null; if(!b||!b.dataset) return; applyWdesign(b.dataset.wdesign); });
});
let DATA = null;
let tab = 'home';
let q = '';
let libFilter = 'all';
let symCat = '';
let quiz = null;
function store(k,v){ try{ if(v===undefined) return JSON.parse(localStorage.getItem('wm_'+k)||'null'); localStorage.setItem('wm_'+k,JSON.stringify(v)); }catch(e){ return null; } }
function favs(){ var v=store('favs'); if(!Array.isArray(v)) return []; var out=[]; v.forEach(function(x){ if(typeof x!=='string') return; var k=x.trim(); if(k&&out.indexOf(k)<0) out.push(k); }); return out; } /* 261221-0028C 공백·겹친 즐겨찾기 키 정리, 공식원문 무변경 */ /* 261220-1805C */
function toggleFav(key,btn){ if(typeof key!=='string'||!key.trim()) return; key=key.trim(); /* 261221-0028C */ /* 261220-2312C 깨진 즐겨찾기 저장 방지 */ let f=favs(); const i=f.indexOf(key); if(i>=0) f.splice(i,1); else f.unshift(key); store('favs',f.slice(0,30)); if(btn&&btn.classList&&typeof btn.classList.toggle==='function') btn.classList.toggle('on',i<0); } // 261220-1922C
function doneDays(){ var v=store('done'); if(!Array.isArray(v)) return []; var out=[]; v.forEach(function(x){ var n=(typeof x==='number'&&Number.isInteger(x)&&x>=0)?x:((typeof x==='string'&&/^\d+$/.test(x.trim()))?Number(x.trim()):null); if(n!==null&&out.indexOf(n)<0) out.push(n); }); return out; } /* 261221-1503C 16진·지수·소수 완료일차가 엉뚱한 날 완료로 보임 방지, 공식원문 무변경 */ /* 261220-2312C 완료 표시 숫자 정규화·깨진 값 제외 */ /* 261220-1805C */
function toggleDone(day){ const _day=(typeof day==='number'&&Number.isInteger(day)&&day>=0)?day:((typeof day==='string'&&/^\d+$/.test(day.trim()))?Number(day.trim()):null); /* 261221-1503C */ if(_day===null) return; /* 261220-2312C 참거짓·배열 완료 표시 방지 */ let d=doneDays(); const i=d.indexOf(_day); if(i>=0) d.splice(i,1); else d.push(_day); store('done',d); if(typeof showDay==='function') showDay(_day); } // 261220-1922C
function speak(text){ if(typeof text==='number'&&isFinite(text)) text=String(text); if(typeof text!=='string'||!text.trim()) return; /* 261220-2312C 빈 읽어주기가 재생을 끊지 않게 */ try{ speechSynthesis.cancel(); const u=new SpeechSynthesisUtterance(text); u.lang='ko-KR'; u.rate=0.95; speechSynthesis.speak(u); }catch(e){} }
function copyText(text,btn){ if(typeof text==='number'&&isFinite(text)) text=String(text); if(typeof text!=='string'||!text.trim()) return; /* 261220-2312C 빈 복사가 클립보드를 지우지 않게 */ const done=()=>{ if(btn&&typeof btn==='object'){ const o=btn.textContent; btn.textContent='복사했어요'; setTimeout(()=>btn.textContent=o,1400); } }; // 261220-1922C
  var clip=(typeof navigator!=='undefined'&&navigator)?navigator.clipboard:null;
  if(clip&&typeof clip.writeText==='function'){ try{ var p=clip.writeText(text); if(p&&typeof p.then==='function') p.then(done).catch(()=>{}); else done(); }catch(e){} }
  else if(typeof document!=='undefined'&&document&&typeof document.createElement==='function'&&document.body&&typeof document.body.appendChild==='function'){ const t=document.createElement('textarea'); t.value=(text==null?'':String(text)); document.body.appendChild(t); if(typeof t.select==='function') t.select(); try{ if(typeof document.execCommand==='function') document.execCommand('copy'); }catch(e){} if(typeof t.remove==='function') t.remove(); done(); } }


const CATCOLOR = {basic:'teal',equip:'blue',fault:'clay',emg:'red'};
const CATNAME = {basic:'기본',equip:'기기·용어',fault:'고장 처치',emg:'비상 대응'};
function catKey(c){ var _c=(typeof c==='string')?c.replace(/[\s·]/g,''):''; return _c==='기기용어'?'equip':(_c==='고장'||_c==='고장처치')?'fault':(_c==='비상대응'||_c==='비상')?'emg':'basic'; } /* 261221-1602C 빈·알 수 없는 분류가 비상 대응으로 보임 방지, 공식원문 무변경 */ /* 261221-0020C 기기·용어 표기도 제 분류로, 공식원문 무변경 */

async function load(){
  // 261220-1750C: 자료 실패·깨진 모양이면 빈 화면 대신 안내를 보여준다
  try{
    const r = await fetch('/work-app/data.json', {cache:'no-store'});
    if(!r.ok) throw new Error('자료 응답 '+r.status);
    const d = await r.json();
    if(!d || typeof d!=='object' || Array.isArray(d)) throw new Error('자료 모양이 달라요');
    ['days','glossary','fault_cards','emergency_cards','systems','fault_manual','library'].forEach(k=>{ if(!Array.isArray(d[k])) d[k]=[]; });
    DATA = d;
    if(typeof render==='function') render(); // 261220-1922C
  }catch(e){
    const v=_wmEl('view');
    if(v) v.innerHTML='<div class="empty">자료를 불러오지 못했어요. 연결을 확인하고 새로고침해 주세요.</div>';
  }
}

function el(h){ if(typeof document==='undefined'||!document||typeof document.createElement!=='function') return null; const t=document.createElement('template'); t.innerHTML=String(h==null?'':h).trim(); return (t.content&&t.content.firstChild)||null; } // 261220-1922C
function esc(s){ return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); } /* 261221-1700C 따옴표가 alt 속성을 깨는 것 방지, 공식원문 무변경 */
/* 261220-1922C */

/* 261220-UI3 디자인 3종 경량 토큰·SVG 규격 흡수 (기존 --ink-2·--radius·--accent 는 유지, ds- 접두로 격리) */
(function(){ try{
  if(typeof document==='undefined'||!document||typeof document.createElement!=='function') return;
  if(document.getElementById('dsTokens')) return;
  var st=document.createElement('style'); st.id='dsTokens';
  st.textContent=':root{--ds-surface-0:#161616;--ds-surface-1:#1f1f1f;--ds-surface-2:#282828;--ds-surface-3:#333333;--ds-ink-1:#f2f2ef;--ds-ink-2:#b5b5ae;--ds-tap-min:44px;--ds-safe-b:env(safe-area-inset-bottom,0px)}.num,time,td.metric{font-variant-numeric:tabular-nums}.study-svg{width:100%;height:auto;shape-rendering:geometricPrecision}.study-svg path,.study-svg line,.study-svg rect{stroke-width:1px}';
  (document.head||document.documentElement).appendChild(st);
}catch(e){} })();
