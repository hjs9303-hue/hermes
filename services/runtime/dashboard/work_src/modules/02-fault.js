/* 261220-2150C 항목getter 던짐 격리, 공식원문 무변경 */
/* 261220-1810C: 목록 모양·특수문자 방어 */
function faultItems(v,keys){ return Array.isArray(v)?v.filter(function(x){ try{ return x&&typeof x==='object'&&keys.every(function(k){return typeof x[k]==='string'&&x[k].trim()!=='';}); }catch(e){ return false; } }):[]; } /* 261220-2357C 빈 카드 방지, 공식원문 무변경 */
function jsArg(s){ try{ return String(s==null?'':s).replace(/\\/g,'\\\\').replace(/'/g,"\\'").replace(/"/g,'\\x22').replace(/\r/g,'\\r').replace(/\n/g,'\\n').replace(/</g,'\\x3c'); }catch(e){ return ''; } } /* 261220-2248C 따옴표가 버튼 속성을 깨뜨림 방지 */
const FM_LINK = [
[/SIV|보조전원/, [1,2]], [/출입문/, [3,4,5,6]], [/PSD|승강장\s*안전문/, [7,8]],
[/제동\s*불완해/, [9,10]], [/비상\s*제동/, [11]], [/주차\s*제동/, [12]],
[/VVVF|추진/, [13,14]], [/PIE|통신/, [15]], [/PWM/, [16]],
[/ATP/, [17]], [/발리스/, [18]], [/ATO|ATC/, [19]],
[/PAN|집전/, [20,21]], [/CM|공기압축/, [22]], [/MRP|주공기/, [23,24]],
[/냉방|냉난방/, [25]], [/103선|접지/, [26]], [/역행 불능/, [27]],
[/정지\s*위치|과주|미달/, [28]], [/구원/, [29,30]],
];
function _faultEsc(v){ try{ if(typeof v==='number'&&isFinite(v)) v=String(v); if(typeof v!=='string') return ''; return (typeof esc==='function')?esc(v):v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } } /* 261221-1236E 참값·배열 고장 글자 둔갑 방지, 공식원문 무변경 */
function _faultBold(v){ try{ return (typeof fmtBold==='function')?fmtBold(v):_faultEsc(v); }catch(e){ return _faultEsc(v); } }
function _faultData(key){ try{ return (typeof DATA!=='undefined'&&DATA&&typeof DATA==='object')?DATA[key]:null; }catch(e){ return null; } } /* 261220-2041C */
function _faultSet(v,html){ try{ if(v) v.innerHTML=html; }catch(e){} }
function _faultView(){ if(typeof document==='undefined'||!document||typeof document.getElementById!=='function') return null; try{ return document.getElementById('view')||null; }catch(e){ return null; } }
function fmPagesFor(f){
if(!f||typeof f!=='object') return [];
let _sys='',_sym=''; try{ _sys=typeof f.system==='string'?f.system:''; }catch(e){} try{ _sym=typeof f.symptom==='string'?f.symptom:''; }catch(e){}
const t = (_sys + ' ' + _sym).toUpperCase(); /* 261221-0400C 증상 띄어쓰기 달라도 원문 쪽 연결, 공식원문 무변경 */ /* 261221-0005C 소문자 고장 코드도 원문 쪽 연결, 공식원문 무변경 */
for(const [re,pages] of FM_LINK){ if(re.test(t)) return pages; }
return [];
}
function openFaultManual(page){ /* 261220-1955C: 그리기·스크롤 하나 던져도 원문 열기가 죽지 않게 */
const pg=(typeof page==='number')?page:((typeof page==='string'&&/^[0-9]+$/.test(page.trim()))?Number(page.trim()):NaN); if(!Number.isInteger(pg)||pg<1) return; /* 261221-1505C 16진·지수·소수 쪽번호 표기는 엉뚱한 쪽 방지, 공식원문 무변경 */ /* 261220-2306C 참거짓·배열 쪽번호 방지 */
try{ tab='library'; }catch(e){} try{ libFilter='fault'; }catch(e){} try{ q=''; }catch(e){}
if(typeof document!=='undefined'&&document&&typeof document.getElementById==='function'){ try{ const _qEl=document.getElementById('q'); if(_qEl) _qEl.value=''; }catch(e){} }
try{ if(typeof render==='function') render(); }catch(e){}
if(typeof document==='undefined'||!document||typeof document.getElementById!=='function') return;
let elx=null; try{ elx=document.getElementById('fm-'+pg); }catch(e){ return; }
if(elx){ try{ if(elx.classList&&typeof elx.classList.add==='function') elx.classList.add('open'); }catch(e){} try{ if(typeof elx.scrollIntoView==='function') elx.scrollIntoView({behavior:'smooth',block:'start'}); }catch(e){} }
}
function faultCardHtml(f){
let _fs,_fy,_fa; try{ _fs=f&&f.system; _fy=f&&f.symptom; _fa=f&&f.action; }catch(e){ return ''; } if(!f||typeof f!=='object'||typeof _fs!=='string'||typeof _fy!=='string'||typeof _fa!=='string') return '';
const pages = fmPagesFor(f);
const link = pages.length ? `<button class="fm-link" onclick="openFaultManual(${pages[0]})">고장처치 원문 ${pages.join('·')}쪽 보기 →</button>` : '';
const key = _fs+'|'+_fy;
let _favs=[]; try{ const _fv=(typeof favs==='function')?favs():null; _favs=Array.isArray(_fv)?_fv:[]; }catch(e){ _favs=[]; }
const _nk=key.split('|').map(s=>s.trim()).join('|'); const on = _favs.some(x=>typeof x==='string'&&x.split('|').map(s=>s.trim()).join('|')===_nk) ? ' on' : ''; /* 261221-0130C 즐겨찾기 공백 저장값도 별 표시, 공식원문 무변경 */
return `<div class="f-item">
<div class="f-top"><span class="f-sys">${_faultEsc(_fs)}</span><span class="f-sym">증상: ${_faultEsc(_fy)}</span>
<button class="star${on}" aria-label="즐겨찾기" onclick="toggleFav('${jsArg(key)}',this)">★</button></div>
<div class="f-act">${_faultBold(_fa)}</div>
<div>${link} <button class="fm-link" onclick="speak('${jsArg(_fs+' '+_fy+'. '+_fa)}')">🔊 읽어주기</button></div></div>`;
}
function renderFault(){
const v = _faultView(); if(!v) return; // 261220-1857C
let items = faultItems(_faultData('fault_cards'),['system','symptom','action']);
if(typeof q==='string'&&q.trim()){ const ql=q.trim().toLowerCase(); /* 261220-2306C 공백 검색어 방지 */ items = items.filter(f=>{ try{ return (typeof matchQ==='function')?!!matchQ(f.system+f.symptom+f.action):(f.system+f.symptom+f.action).toLowerCase().includes(ql); }catch(e){ return false; } }); }
if(!items.length){ _faultSet(v,'<div class="empty">검색 결과가 없어요.</div>'); return; } /* 261220-2041C */
_faultSet(v, items.map(function(f){ try{ return faultCardHtml(f); }catch(e){ return ''; } }).join('')); /* 261220-2041C */
}

function renderGloss(){
const v = _faultView(); if(!v) return; // 261220-1857C
let items = faultItems(_faultData('glossary'),['term','full','easy']);
if(typeof q==='string'&&q.trim()){ const ql=q.trim().toLowerCase(); /* 261220-2306C 공백 검색어 방지 */ items = items.filter(g=>{ try{ return (g.term+g.full+g.easy).toLowerCase().includes(ql); }catch(e){ return false; } }); }
if(!items.length){ _faultSet(v,'<div class="empty">검색 결과가 없어요.</div>'); return; } /* 261220-2041C */
_faultSet(v, items.map(g=>{ try{ return `<div class="g-item">
<div class="g-term">${_faultEsc(g.term)}</div>
<div class="g-full">${_faultEsc(g.full)}</div>
<div class="g-easy">${_faultEsc(g.easy)}</div></div>`; }catch(e){ return ''; } }).join('')); /* 261220-2041C */
}

function renderEmg(){
const v = _faultView(); if(!v) return; // 261220-1857C
let items = faultItems(_faultData('emergency_cards'),['type','flow']);
if(typeof q==='string'&&q.trim()){ const ql=q.trim().toLowerCase(); /* 261220-2306C 공백 검색어 방지 */ items = items.filter(e=>{ try{ return (e.type+e.flow).toLowerCase().includes(ql); }catch(err){ return false; } }); }
if(!items.length){ _faultSet(v,'<div class="empty">검색 결과가 없어요.</div>'); return; } /* 261220-2041C */
_faultSet(v, `<div class="hint">발생(H) → +1분 보고 → +5분 초동조치 → 이후 대기/대피 → 종료·복귀. 같은 뼈대를 따릅니다.</div>
<div class="hint" role="list" aria-label="비상대응 네 단계"><b>1 조치</b> 안전 확보·초동조치 · <b>2 보고</b> 상황·위치 알리기 · <b>3 대피</b> 안내 따라 이동 · <b>4 복귀</b> 종료 확인 뒤 원래 자리로</div>` +
items.map(e=>{ try{ return `<div class="e-item"><div class="e-t">${_faultEsc(e.type)}</div><div class="e-f">${_faultEsc(e.flow)}</div></div>`; }catch(err){ return ''; } }).join('')); /* 261220-2041C */
}


