function render(){
  if(typeof DATA==='undefined'||!DATA) return; // 261220-1910C
  if(typeof renderNav==='function'){ try{ renderNav(); }catch(e){} } // 261220-1931C
  if(typeof q==='string'&&q.trim()){ /* 261220-2259C 공백 검색어 방지 */ if(typeof renderSearch==='function'){ try{ renderSearch(); }catch(e){} } return; } // 261220-1852C·1931C
  const _tab=(typeof tab==='string'&&tab.trim())?tab.trim().toLowerCase():'home'; /* 261220-2358C 대문자 탭값도 제 화면으로, 공식원문 무변경 */ /* 261220-2314C 공백 낀 탭값도 제 화면으로 */ // 261220-1910C
  const _renderers={ // 261220-1931C 도움함수 하나 없어도 시작이 죽지 않게
    home:(typeof renderHome==='function')?renderHome:null,
    days:(typeof renderDays==='function')?renderDays:null,
    system:(typeof renderSystem==='function')?renderSystem:null,
    fault:(typeof renderFault==='function')?renderFault:null,
    gloss:(typeof renderGloss==='function')?renderGloss:null,
    emg:(typeof renderEmg==='function')?renderEmg:null,
    library:(typeof renderLibrary==='function')?renderLibrary:null,
    symptom:(typeof renderSymptom==='function')?renderSymptom:null,
    quiz:(typeof renderQuiz==='function')?renderQuiz:null,
    cast:(typeof renderCast==='function')?renderCast:null,
    course:(typeof renderCourse==='function')?renderCourse:null,
    golden:(typeof renderGolden==='function')?renderGolden:null,
    interview:(typeof renderInterview==='function')?renderInterview:null
  };
  const _fn=(Object.prototype.hasOwnProperty.call(_renderers,_tab)?_renderers[_tab]:null)||_renderers.home; /* 261220-2259C 예약어 탭값은 홈으로 */
  if(_fn){ try{ _fn(); }catch(e){} }
}

let _qEl=null; try{ _qEl=(typeof document!=='undefined'&&document&&typeof document.getElementById==='function')?document.getElementById('q'):null; }catch(e){ _qEl=null; } // 261220-2015C 검색칸 던져도 시작 계속
try{ if(_qEl&&typeof _qEl.addEventListener==='function') _qEl.addEventListener('input', e=>{ // 261220-1931C·2155C 등록 던져도 불러오기 계속
  try{ q = (e&&e.target&&typeof e.target.value==='string')?e.target.value:''; }catch(err){ q=''; } /* 261220-2314C 입력 중 끝 띄어쓰기를 지우지 않아 두 단어 검색 가능 */
  render();
}); }catch(e){}

if(typeof load==='function'){ try{ const _lp=load(); if(_lp&&typeof _lp.catch==='function')_lp.catch(()=>{}); }catch(e){} } // 261220-1910C·1931C

if(typeof navigator!=='undefined'&&navigator&&'serviceWorker' in navigator&&navigator.serviceWorker&&typeof navigator.serviceWorker.register==='function'&&typeof window!=='undefined'&&window&&typeof window.addEventListener==='function'){ // 261220-1931C
  try{ window.addEventListener('load',()=>{ try{ const _rp=navigator.serviceWorker.register('/work-app/sw.js'); if(_rp&&typeof _rp.catch==='function')_rp.catch(()=>{}); }catch(e){} }); }catch(e){} // 261220-2015C
}
function offlineBadge(){
  if(typeof document==='undefined'||!document||typeof document.getElementById!=='function') return; // 261220-1910C
  let b=null; try{ b=document.getElementById('offlineBadge'); }catch(e){ return; } // 261220-2015C
  let _online=true; try{ _online=!(typeof navigator!=='undefined'&&navigator&&!navigator.onLine); }catch(e){ _online=true; } // 261220-2155C
  if(!_online){
    try{ if(!b&&document.body&&typeof document.createElement==='function'&&typeof document.body.appendChild==='function'){ b=document.createElement('div'); if(!b||typeof b!=='object')return; try{b.id='offlineBadge';}catch(e){} try{b.textContent='오프라인 저장본으로 보고 있어요';}catch(e){} // 261220-1852C·1931C
      try{ if(b.style&&typeof b.style==='object')b.style.cssText='position:fixed;left:50%;transform:translateX(-50%);bottom:92px;z-index:60;background:var(--ink);color:var(--bg);padding:8px 14px;border-radius:999px;font-size:13px;font-weight:700;box-shadow:0 6px 20px rgba(0,0,0,.25)'; }catch(e){}
      document.body.appendChild(b); } }catch(e){}
  } else if(b&&typeof b.remove==='function'){ try{ b.remove(); }catch(e){} } // 261220-1910C·2155C
}
if(typeof window!=='undefined'&&window&&typeof window.addEventListener==='function'){ try{ window.addEventListener('online',offlineBadge); window.addEventListener('offline',offlineBadge); }catch(e){} } // 261220-1910C·1931C
try{ offlineBadge(); }catch(e){}
/* 261220-1910C */
