/* 261220-1953C: 검색결과 도움함수·자리 모양 방어, 공식 원문 불변 */
function _searchEl(id){ try{ return (typeof document!=='undefined'&&document&&typeof document.getElementById==='function')?document.getElementById(id):null; }catch(e){ return null; } } /* 261220-2124C */
function _searchSetHtml(el,h){ try{ if(el) el.innerHTML=h; }catch(e){} }
function _searchMap(list,fn){ try{ return (Array.isArray(list)?list:[]).map(x=>{ try{ return fn(x); }catch(e){ return ''; } }).join(''); }catch(e){ return ''; } }
function _searchData(){ try{ return (typeof DATA==='object'&&DATA)?DATA:{}; }catch(e){ return {}; } }
function _searchEsc(v){ try{ return (typeof esc==='function')?esc(v):String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _searchFaultCard(f){ try{ if(typeof faultCardHtml==='function') return faultCardHtml(f); }catch(e){} return '<div class="f-item"><div class="f-top"><span class="f-sys">'+_searchEsc(f&&f.system)+'</span><span class="f-sym">증상: '+_searchEsc(f&&f.symptom)+'</span></div><div class="f-act">'+_searchEsc(f&&f.action)+'</div></div>'; }
function _searchDayCard(d){ try{ if(typeof dayCard==='function') return dayCard(d); }catch(e){} return '<div class="f-item"><div class="f-sym">'+_searchEsc(d&&d.title)+'</div></div>'; }
function _searchBind(v,sel,fn){ try{ if(!v||typeof v.querySelectorAll!=='function') return; const els=v.querySelectorAll(sel); if(els&&typeof els.forEach==='function') els.forEach(fn); }catch(e){} }
/* 261220-1825C: 목록·항목 모양이 깨져도 검색 화면이 죽지 않게 맞는 것만 쓴다 */
function _q(){ return typeof q==='string'?q:''; }
function _list(v){ return Array.isArray(v)?v:[]; }
function _objs(v){ return _list(v).filter(x=>x&&typeof x==='object'); }
function _str(v){ return typeof v==='string'?v:''; }
function _join(v){ return _list(v).filter(x=>typeof x==='string').join(' '); }
function normQ(s){ return (typeof s==='string'?s:(typeof s==='number'&&isFinite(s)?String(s):'')).toLowerCase().replace(/\s+/g,''); } /* 261221-2104A 참값 본문·검색어가 true로 맞는 것 방지 */
const SYN = {'팬터':'PAN','팬터그래프':'PAN','에어컨':'냉방','스크린도어':'PSD','승강장안전문':'PSD','공기압축기':'CM','보조전원':'SIV','추진장치':'VVVF','문':'출입문','방송':'인터폰','신호':'ATC','자동운전':'ATO','수동운전':'MCS'};
function matchQ(text){
  const t = normQ(text);
  return _q().trim().split(/\s+/).every(w=>{
    if(t.includes(normQ(w))) return true;
    const syn = SYN[w];
    return syn ? t.includes(normQ(syn)) : false;
  });
}
function hl(text){ // 261220-2245C 원문에서 찾고 조각마다 이스케이프해 &amp; 같은 기호를 깨지 않게
  const raw = (typeof text==='string') ? text : ((typeof text==='number'&&isFinite(text)) ? String(text) : '');
  const _base=_q().trim().split(/\s+/).filter(Boolean); const words = [...new Set(_base.concat(_base.map(w=>SYN[w]).filter(Boolean)))].sort((a,b)=>b.length-a.length); /* 261220-2256C 동의어도 강조 */
  if(!words.length) return _searchEsc(raw);
  const re = new RegExp('(' + words.map(w=>w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|') + ')','gi');
  return raw.split(re).map(part=> words.some(w=>part.toLowerCase()===w.toLowerCase()) ? '<mark>'+_searchEsc(part)+'</mark>' : _searchEsc(part)).join('');
}
function snippet(text){
  const t = _str(text);
  const words = _q().trim().split(/\s+/).filter(Boolean);
  let idx = -1;
  const _terms=words.concat(words.map(w=>SYN[w]).filter(Boolean)); for(const w of _terms){ idx = t.toLowerCase().indexOf(w.toLowerCase()); if(idx>=0) break; } /* 261220-2256C 동의어 위치 찾기 */
  if(idx<0) return hl(t.slice(0,110)) + (t.length>110?'…':'');
  const a = Math.max(0, idx-40), b = Math.min(t.length, idx+90);
  return (a>0?'…':'') + hl(t.slice(a,b).replace(/\n/g,' ')) + (b<t.length?'…':'');
}
function fmtBody(s){
  const heads = ['고장발생','안내방송','관제보고','복귀조치','선조치','개방조치','확인','❍ 확 인'];
  return _searchEsc(_str(s)).split('\n').map(ln=>{
    const t = ln.trim();
    if(heads.includes(t) || t.startsWith('☞') || t.startsWith('❍')) return '<span class="lh">'+ln+'</span>';
    return ln;
  }).join('\n');
}
function libCard(x, badge){ try{
  return `<div class="f-item lib-card" onclick="this.classList.toggle('open')">
    <div class="f-top"><span class="f-sys">${_searchEsc(badge)}</span><span class="f-sym">${_searchEsc(x.title)}</span></div>
    <div class="lib-prev">${_searchEsc(_str(x.body).replace(/\n/g,' '))}</div>
    <div class="lib-full"><div class="lib-body">${fmtBody(_str(x.body))}</div>${x.source?`<div class="src">출처: ${_searchEsc(x.source)}</div>`:''}</div>
    <div class="lib-more">눌러서 펼치기·접기</div></div>`;
  }catch(e){ return ''; }
}
function fmCard(x){ try{
  return `<div class="f-item lib-card" id="fm-${_searchEsc(x.page)}" onclick="this.classList.toggle('open')">
    <div class="f-top"><span class="f-sys">${_searchEsc(x.page)}쪽</span><span class="f-sym">${_searchEsc(x.title)}</span></div>
    <div class="lib-prev">${_searchEsc(_str(x.body).replace(/\n/g,' '))}</div>
    <div class="lib-full"><div class="lib-body">${fmtBody(_str(x.body))}</div><div class="src">출처: ${_searchEsc(x.source||'고장처치 매뉴얼 Ver.2')} ${_searchEsc(x.page)}쪽</div></div>
    <div class="lib-more">눌러서 원문 펼치기·접기</div></div>`;
  }catch(e){ return ''; }
}

function renderSearch(){
  const v = _searchEl('view');
  if(!v) return;
  const DD = _searchData();
  const days = _objs(DD.days).filter(d=>matchQ(_str(d.title)+_join(d.points)+_join(d.deep)));
  const gl = _objs(DD.glossary).filter(g=>matchQ(_str(g.term)+_str(g.full)+_str(g.easy)));
  const fa = _objs(DD.fault_cards).filter(f=>matchQ(_str(f.system)+_str(f.symptom)+_str(f.action)));
  const em = _objs(DD.emergency_cards).filter(e=>matchQ(_str(e.type)+_str(e.flow)));
  const sy = _objs(DD.systems).filter(x=>matchQ(_str(x.name)+_str(x.why)+_join(x.how)+_str(x.tip)));
  const fm = _objs(DD.fault_manual).filter(x=>matchQ(_str(x.title)+_str(x.body))).sort((a,b)=>(matchQ(_str(b.title))?1:0)-(matchQ(_str(a.title))?1:0));
  const lb = _objs(DD.library).filter(x=>matchQ(_str(x.cat)+_str(x.title)+_str(x.body)));
  const total = days.length+gl.length+fa.length+em.length+sy.length+fm.length+lb.length;
  if(!total){ _searchSetHtml(v,'<div class="empty">"'+_searchEsc(_q())+'" 검색 결과가 없어요.<br>띄어쓰기를 빼거나 짧은 단어로 찾아보세요.</div>'); return; }
  let h = `<div class="hint">“${_searchEsc(_q())}” 결과 ${total}건이에요. 고장 처치와 원문이 먼저 나옵니다.</div>`;
  if(fa.length){ h += `<div class="sec-title">고장 처치 ${fa.length}</div>` + _searchMap(fa,_searchFaultCard); }
  if(fm.length){ h += `<div class="sec-title" style="margin-top:16px">고장처치 매뉴얼 원문 ${fm.length}</div>` + fm.map(x=>`
    <div class="f-item lib-card" onclick="this.classList.toggle('open')">
      <div class="f-top"><span class="f-sys">${_searchEsc(x.page)}쪽</span><span class="f-sym">${_searchEsc(x.title)}</span></div>
      <div class="lib-prev" style="-webkit-line-clamp:3">${snippet(x.body)}</div>
      <div class="lib-full"><div class="lib-body">${fmtBody(_str(x.body))}</div><div class="src">출처: ${_searchEsc(x.source||'고장처치 매뉴얼 Ver.2')} ${_searchEsc(x.page)}쪽</div></div>
      <div class="lib-more">눌러서 원문 펼치기·접기</div></div>`).join(''); }
  if(em.length){ h += `<div class="sec-title" style="margin-top:16px">비상 대응 ${em.length}</div>` + em.map(e=>`<div class="e-item"><div class="e-t">${_searchEsc(e.type)}</div><div class="e-f">${snippet(e.flow)}</div></div>`).join(''); }
  if(lb.length){ h += `<div class="sec-title" style="margin-top:16px">자료실 ${lb.length}</div>` + _searchMap(lb,x=>libCard(x,x.cat)); }
  if(sy.length){ h += `<div class="sec-title" style="margin-top:16px">원리·구조 ${sy.length}</div><div class="list">` + sy.map(x=>`
    <div class="card" data-sys="${_searchEsc(x.id)}"><div class="card-row">
      <div class="badge" style="background:var(--${_searchEsc(x.color)}-soft);color:var(--${_searchEsc(x.color)});font-size:20px">${_searchEsc(x.icon)}</div>
      <div class="card-main"><p class="t">${_searchEsc(x.name)}</p><p class="s">${snippet(x.why)}</p></div>
    </div></div>`).join('') + '</div>'; }
  if(gl.length){ h += `<div class="sec-title" style="margin-top:16px">용어 ${gl.length}</div>` + gl.map(g=>`<div class="g-item"><div class="g-term">${_searchEsc(g.term)}</div><div class="g-full">${_searchEsc(g.full)}</div><div class="g-easy">${snippet(g.easy)}</div></div>`).join(''); }
  if(days.length){ h += `<div class="sec-title" style="margin-top:16px">일차 ${days.length}</div><div class="list">` + _searchMap(days,_searchDayCard) + '</div>'; }
  _searchSetHtml(v,h);
  _searchBind(v,'[data-day]',c=>{ if(c) c.onclick=()=>{ try{ if(typeof showDay==='function') showDay(c.dataset?c.dataset.day:'') /* 261221-1807C 일차 원문값을 검사에 그대로 넘겨 16진·지수 우회 방지, 공식원문 무변경 */; }catch(e){} }; });
  _searchBind(v,'[data-sys]',c=>{ if(c) c.onclick=()=>{ try{ if(typeof showSystem==='function') showSystem(c.dataset&&c.dataset.sys); }catch(e){} }; });
  try{ wmServerSearch(v, fm); }catch(e){}
}

/* 261218-DB05: 매뉴얼 Postgres 전문검색 — 화면이 서버 검색(/api/work-manual/search)을 부른다.
   로컬 결과에 없던 조항만 덧붙인다(중복 없음). 실패해도 로컬 결과는 그대로. */
function wmServerSearch(base, fmLocal){
  try{
    if(typeof window==='undefined'||!window||typeof fetch!=='function'||!base||typeof base.insertAdjacentHTML!=='function') return;
    if(/\.pages\.dev$/.test(location.hostname)) return; /* 공개 프록시는 /api/* 401 — 콘솔 오류 없이 로컬 결과만 */
    const _capQ=_q(); if(!_capQ.trim()) return; /* 261220-2331C 검색 지운 뒤 늦은 결과 방지 */
    const seq = (window.__wmSeq||0)+1; window.__wmSeq = seq;
    fetch('/api/work-manual/search?q='+encodeURIComponent(_capQ), {cache:'no-store'})
      .then(r=>r.ok?r.json():null)
      .then(d=>{
        if(!d || window.__wmSeq!==seq || _q()!==_capQ || (base.isConnected===false) || !Array.isArray(d.results)) return; /* 261220-2331C 화면 옮긴 뒤 붙지 않게 */
        const _pg=x=>String(x==null?'':x).trim(); const seen = new Set((Array.isArray(fmLocal)?fmLocal:[]).filter(x=>x&&typeof x==='object').map(x=>_pg(x.page))); /* 261221-0143C 쪽번호 형식 달라도 중복 방지, 공식원문 무변경 */
        const extra = d.results.filter(x=>x&&typeof x==='object'&&String(x.kind==null?'':x.kind).trim().toLowerCase()==='fault' && !seen.has(_pg(x.page))); /* 261221-0607C 종류값 공백·대문자도 고장처치로, 공식원문 무변경 */
        if(!extra.length) return;
        const all = _objs((typeof DATA==='object'&&DATA)?DATA.fault_manual:null);
        let eh = `<div class="sec-title" style="margin-top:16px">매뉴얼 원문 더 찾기 (서버, ${extra.length})</div>`;
        eh += extra.map(x=>{
          const m = all.find(a=>_pg(a.page)===_pg(x.page)) || {page:x.page, title:x.title, body:''}; /* 261221-0143C 쪽번호 형식 달라도 원문 연결 */
          return `<div class="f-item lib-card" onclick="this.classList.toggle('open')">
            <div class="f-top"><span class="f-sys">${_searchEsc(m.page)}쪽</span><span class="f-sym">${_searchEsc(m.title||x.title)}</span></div>
            <div class="lib-prev">${_searchEsc(_str(m.body).replace(/\n/g,' ').slice(0,110))}</div>
            <div class="lib-full"><div class="lib-body">${fmtBody(_str(m.body))}</div><div class="src">출처: ${_searchEsc(m.source||'고장처치 매뉴얼 Ver.2')} ${_searchEsc(m.page)}쪽</div></div>
            <div class="lib-more">눌러서 원문 펼치기·접기</div></div>`;
        }).join('');
        base.insertAdjacentHTML('beforeend', eh);
      }).catch(()=>{});
  }catch(_e){}
}

function renderLibrary(){
  const v=_searchEl('view');
  if(!v) return;
  const _lf=(typeof libFilter==='string')?libFilter.trim().toLowerCase():''; const lf=['all','book','edu','fault'].includes(_lf)?_lf:'all'; /* 261220-2361C 공백·대문자 분류값도 제 분류로, 공식원문 무변경 */
  const DD=_searchData();
  const lib=_objs(DD.library); const fm=_objs(DD.fault_manual);
  const _cat=x=>((typeof x.cat==='string')?x.cat.trim():''); const book=lib.filter(x=>_cat(x)==='운전교범'); const edu=lib.filter(x=>_cat(x)!=='운전교범'); /* 261221-0010C 공백 분류값도 운전교범으로, 공식원문 무변경 */
  const chips=[['all','전체'],['book','운전교범 '+book.length],['edu','교육자료 '+edu.length],['fault','고장처치 원문 '+fm.length]];
  let h=`<div class="hint">📚 운전교범 2호선과 신규기관사 교육자료, 고장처치 매뉴얼 원문 ${fm.length}쪽을 모았습니다. 카드를 누르면 펼쳐지고, 위 검색창에서 이 자료까지 함께 찾습니다.</div>`;
  h+=`<div class="chips">`+chips.map(([id,label])=>`<button class="chip ${lf===id?'on':''}" onclick="libFilter='${id}';renderLibrary()">${label}</button>`).join('')+`</div>`;
  if(lf==='all'||lf==='book') h+=`<div class="sec-title">운전교범 ${book.length}</div>`+_searchMap(book,x=>libCard(x,x.cat));
  if(lf==='all'||lf==='edu') h+=`<div class="sec-title" style="margin-top:18px">신규기관사 교육자료 ${edu.length}</div>`+_searchMap(edu,x=>libCard(x,x.cat));
  if(lf==='all'||lf==='fault') h+=`<div class="sec-title" style="margin-top:18px">고장처치 매뉴얼 원문 ${fm.length}쪽</div>`+_searchMap(fm,fmCard);
  _searchSetHtml(v,h);
}

