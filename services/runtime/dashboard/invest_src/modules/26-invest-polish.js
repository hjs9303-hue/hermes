
/* 26-invest-polish — 카드 접기·홈 핵심만·원칙 체크 */
(function(){
  function polish(){ /* 261220-1955A: 모양 깨져도·숨긴 화면에서 타이머가 죽지 않게 */
    if(typeof document==='undefined'||!document||document.hidden||typeof document.getElementById!=='function'||typeof document.createElement!=='function') return;
    if(document.documentElement&&document.documentElement.getAttribute('data-invest-v2')==='1') return;
    var view=null; try{ view=document.getElementById('view'); }catch(e){ return; }
    if(!view||typeof view.querySelectorAll!=='function') return;
    var cards=null; try{ cards=view.querySelectorAll('.card'); }catch(e){ return; }
    if(!cards||typeof cards.forEach!=='function') return;
    cards.forEach(function(card,idx){ try{ /* 261220-2015A 카드 하나 던져도 나머지 계속 */
      if(!card||typeof card.querySelector!=='function'||!card.dataset||typeof card.dataset!=='object') return;
      if(card.dataset.foldReady) return;
      var head=null; try{ head=card.querySelector('h2,h3'); }catch(e){ return; } if(!head||typeof head.appendChild!=='function') return;
      var body=document.createElement('div'); body.className='fold-body';
      var n=head.nextSibling; while(n){var nx=n.nextSibling; body.appendChild(n); n=nx;}
      card.appendChild(body);
      var btn=document.createElement('button'); btn.type='button'; btn.className='fold-btn';
      btn.textContent='접기'; btn.style.cssText='float:right;font-size:12px;padding:3px 10px;border-radius:999px;border:1px solid #ddd6c3;background:#fff;cursor:pointer';
      head.appendChild(btn);
      var isHome=(window.INV&&INV.S&&INV.S.tab==='home');
      if(isHome&&idx>=2){body.style.display='none';btn.textContent='펼치기';}
      btn.onclick=function(e){try{if(e&&typeof e.stopPropagation==='function')e.stopPropagation();}catch(err){} try{var open=body.style.display!=='none';body.style.display=open?'none':'';btn.textContent=open?'펼치기':'접기';}catch(err){}};
      card.dataset.foldReady='1'; /* 261220-2015A 성공한 카드만 표시 */
    }catch(e){} });
    var _pcs=null; try{ _pcs=view.querySelectorAll('.principle-check'); }catch(e){ _pcs=null; }
    if(_pcs&&typeof _pcs.forEach==='function') _pcs.forEach(function(b){ try{ /* 261220-2015A */
      if(!b||!b.dataset||typeof b.dataset!=='object'||!b.style) return;
      var _pr=(typeof b.dataset.principle==='string')?b.dataset.principle.trim():''; if(!_pr||/^(undefined|null)(-|$)/.test(_pr)) return; /* 261220-2314A 깨진 원칙 이름이 같은 저장칸 공유 방지 */ var k='principle_'+_pr;
      var _sync=function(on){try{b.style.background=on?'#dcfce7':'';b.style.borderColor=on?'#86efac':'';}catch(e){}}; /* 261220-2331A 끄면 테두리까지 원래대로 */
      try{_sync(!!localStorage.getItem(k));}catch(e){}
      b.onclick=function(){var _on=null;try{var on=localStorage.getItem(k);if(on){localStorage.removeItem(k);_on=false;}else{localStorage.setItem(k,'1');_on=true;}}catch(e){_on=null;} if(_on!==null)_sync(_on);}; /* 261220-2331A 저장 실패하면 켜진 척 안 함 */
    }catch(e){} });
  }
  if(typeof setInterval==='function') setInterval(polish,700); if(typeof document!=='undefined'&&document&&typeof document.addEventListener==='function'){ try{ document.addEventListener('DOMContentLoaded',polish); }catch(e){} }
})();
