const TABS = [
  {id:'home', label:'홈'},
  {id:'days', label:'일차별'},
  {id:'system', label:'원리·구조'},
  {id:'fault', label:'고장 찾기'},
  {id:'gloss', label:'용어 사전'},
  {id:'emg', label:'비상 대응'},
  {id:'library', label:'자료실'},
  {id:'interview', label:'면접'},
];

function _harr(v){ return Array.isArray(v)?v:[]; }
function _hl(v){ return _harr(v).filter(x=>x&&typeof x==='object'); }
function _hesc(v){ try{ return typeof esc==='function'?esc(v==null?'':v):String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }catch(e){ return ''; } } /* 261221-0534C 깨진 _hesc 정의 복원, 공식원문 무변경 */
function _hcat(v){ try{ return typeof catKey==='function'?catKey(v):'basic'; }catch(e){ return 'basic'; } }
function _hget(id){ try{ return (typeof document!=='undefined'&&document&&typeof document.getElementById==='function')?document.getElementById(id):null; }catch(e){ return null; } }
function _hmk(html){ try{ return typeof el==='function'?el(html):null; }catch(e){ return null; } }
function _hcall(fn,fb){ try{ return (typeof fn==='function')?fn():fb; }catch(e){ return fb; } } /* 261220-2036C */
function _hdata(){ try{ return (typeof DATA!=='undefined'&&DATA&&typeof DATA==='object')?DATA:{}; }catch(e){ return {}; } }
function renderTabs(){
  const _curTab=(typeof tab==='string')?tab.trim().toLowerCase():''; /* 261221-0033C 공백·대문자 탭값도 현재 표시 제자리로, 공식원문 무변경 */
  const tb = _hget('tabbar'); if(!tb||typeof tb.appendChild!=='function') return;
  try{ tb.innerHTML = ''; }catch(e){ return; } /* 261220-2036C */
  _harr(TABS).forEach(t=>{ try{
    const b = _hmk(`<button class="tab ${_curTab===t.id?'on':''}" data-tab="${t.id}">${t.label}</button>`); /* 261221-0033C */ if(!b) return;
    try{ b.onclick = ()=>{ try{ tab=t.id; q=''; const qi=_hget('q'); if(qi) qi.value=''; if(typeof render==='function') render(); if(typeof window!=='undefined'&&window.scrollTo) window.scrollTo(0,0); }catch(e){} }; }catch(e){}
    tb.appendChild(b);
  }catch(e){} });
}

function renderNav(){
  const _curTab=(typeof tab==='string')?tab.trim().toLowerCase():''; const _hasQ=(typeof q==='string'&&q.trim()!==''); /* 261221-0033C 공백 검색어는 검색 아님 */
  const nav = _hget('nav'); if(!nav||typeof nav.appendChild!=='function') return;
  const icons = {
    home:'<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/>',
    days:'<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4"/>',
    memo:'<path d="M12 3a6 6 0 0 0-6 6c0 2.2 1.2 3.5 2 4.5V17h8v-3.5c.8-1 2-2.3 2-4.5a6 6 0 0 0-6-6Z"/><path d="M9 21h6M10 17v4M14 17v4"/>',
    system:'<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/>',
    fault:'<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/>',
    gloss:'<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/>',
    library:'<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/>',
    emg:'<path d="M12 2 2 20h20L12 2Z"/><path d="M12 9v4M12 16h.01"/>',
    interview:'<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 9h8M8 13h5"/>',
  };
  try{ nav.innerHTML=''; }catch(e){ return; } /* 261220-2036C */
  _harr(TABS).forEach(t=>{ try{
    const b = _hmk(`<button data-tab="${t.id}" class="${((_curTab===t.id && !_hasQ)?'on':'')}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${icons[t.id]||''}</svg><span>${t.label}</span></button>`);
    if(!b) return;
    try{ b.onclick=()=>{ try{ tab=t.id; q=''; const qi=_hget('q'); if(qi) qi.value=''; if(typeof render==='function') render(); if(typeof window!=='undefined'&&window.scrollTo) window.scrollTo(0,0); }catch(e){} }; }catch(e){}
    nav.appendChild(b);
  }catch(e){} });
}

function _hdayNum(v){ /* 261221-1510C 저장된 일차값이 16진·지수·뒤글자면 숫자로 읽지 않음, 공식원문 무변경 */
  if(typeof v==='number') return (Number.isInteger(v)&&v>=1)?v:null;
  if(typeof v==='string'){ const t=v.trim(); if(!/^[0-9]{1,3}$/.test(t)) return null; const n=Number(t); return n>=1?n:null; }
  return null;
}
function dayCard(d){
  if(!d||typeof d!=='object'||Array.isArray(d)) return '';
  const ck = _hcat(d.cat);
  const _dn = _hdayNum(d.day);
  return `<div class="card"${_dn===null?'':' data-day="'+_dn+'"'}>
    <div class="card-row">
      <div class="badge ${ck}">${_dn===null?_hesc(d.day):_dn}일</div>
      <div class="card-main"><p class="t">${_hesc(d.title)}</p><p class="s">${_hesc((typeof CATNAME!=='undefined'&&CATNAME)?CATNAME[ck]:'')}</p></div>
      <svg class="chev" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m9 18 6-6-6-6"/></svg>
    </div>
  </div>`;
}

function renderHome(){
  const v = _hget('view'); if(!v) return; const D=_hdata(); /* 261220-2036C */
  const emg = _hl(D.emergency_cards).slice(0,3).map(e=>`<div class="e-item"><div class="e-t">${_hesc(e.type)}</div><div class="e-f">${_hesc(e.flow)}</div></div>`).join('');
  const hint = `<div class="hint">💡 증상이 보이면 <b>고장 찾기</b> 탭에서 계통별 처치를, 처음 배우면 <b>일차별</b> 탭에서 하루씩 보세요. 모든 처치는 <b>안내방송 → 관제 보고 → 조치 → 회송/구원</b> 순서를 지킵니다.</div>`;
  const done = [...new Set(_harr(_hcall(()=>doneDays(),[])).filter(x=>Number.isInteger(x)&&x>=1&&x<=35))]; const pct = Math.min(100,Math.round(done.length/35*100)); /* 261220-2347C 중복·범위밖 진도 제외 */
  const lastQuiz = _hcall(()=>store('quiz'),null); const _lqOk=(lastQuiz&&typeof lastQuiz==='object'&&!Array.isArray(lastQuiz)&&typeof lastQuiz.score==='number'&&isFinite(lastQuiz.score)&&lastQuiz.score>=0&&typeof lastQuiz.total==='number'&&isFinite(lastQuiz.total)&&lastQuiz.total>0); /* 261221-1402C 참값·덩어리 점수는 지난 점수로 안 보임, 공식원문 무변경 */
  const favList = _harr(_hcall(()=>favs(),[])).map(k=>{const _fk=(typeof k==='string')?k.split('|').map(s=>s.trim()).join('|'):k; return _hl(D.fault_cards).find(f=>String(f.system==null?'':f.system).trim()+'|'+String(f.symptom==null?'':f.symptom).trim()===_fk);}).filter(Boolean); /* 261221-0153C 즐겨찾기 저장키 공백 있어도 홈 목록 유지, 공식원문 무변경 */
  try{ v.innerHTML = `
    ${hint}
    <button class="course-banner" onclick="go('course')"><div class="ct">🚆 운전직 차량 공부 코스</div><div class="cs">기관사가 차량을 공부하는 순서로 7단계 · 도식과 확인 질문으로 익혀요 · 진도 ${_harr(_hcall(()=>courseDone(),[])).length}/7단계</div></button>
    <div class="feat-grid">
      <button class="feat" onclick="go('symptom')"><div class="fi">🩺</div><div class="ft">증상 찾기</div><div class="fs">지금 보이는 증상을 고르면 처치로 바로 이어져요</div></button>
      <button class="feat" onclick="go('quiz')"><div class="fi">✏️</div><div class="ft">복습 퀴즈</div><div class="fs">용어·고장 상황 10문제${_lqOk?` · 지난 점수 ${lastQuiz.score}/${lastQuiz.total}`:''}</div></button>
      <button class="feat" onclick="go('cast')"><div class="fi">📢</div><div class="ft">안내방송 문안</div><div class="fs">상황별 방송문을 큰 글씨로 보고 복사해요</div></button>
      <button class="feat" onclick="go('golden')"><div class="fi">⏱</div><div class="ft">골든타임</div><div class="fs">비상 상황 체크리스트와 타이머를 함께 봐요</div></button>
    </div>
    <div class="prog"><b>학습 진도 ${done.length}/35일</b> <span style="color:var(--muted);font-size:13px">${pct}%</span>
      <div class="prog-bar"><div class="prog-fill" style="width:${pct}%"></div></div>
      <div style="font-size:12.5px;color:var(--muted)">일차 화면 아래에서 완료로 표시하면 여기에 쌓여요. 이 휴대전화에만 저장됩니다.</div></div>
    ${_harr(_hcall(()=>store('recent'),[])).length?`<div class="sec-title">최근 본 계통</div><div class="sys-links">${_harr(_hcall(()=>store('recent'),[])).filter(id=>typeof id==='string'&&id.trim()).map(id=>{const _rid=id.trim(); const x=_hl(D.systems).find(y=>y&&typeof y.id==='string'&&y.id.trim()===_rid); /* 261221-0504C 최근 계통 번호 공백 있어도 링크, 공식원문 무변경 */return x?`<button class="sys-link" onclick="tab='system';showSystem('${_rid.replace(/'/g,'')}')">${_hesc(String(x.name||'').split(' — ')[0])}</button>`:'';}).join('')}</div>`:''}
    ${favList.length?`<div class="sec-title">즐겨찾은 고장 ${favList.length}</div>`+favList.slice(0,3).map(f=>{try{return faultCardHtml(f);}catch(e){return '';}}).join(''):''}
    <div class="ovwrap">
      <div class="ovhead">지도기관사 표준 업무 매뉴얼</div>
      <div class="ovsub">2호선 · 35일차 한눈에 보기</div>
      <div class="ovsec" style="--c:var(--teal)">
        <div class="ovbar"><b>기본</b><span>1~5일차</span></div>
        <ul><li>출무점호 · 직합검상사</li><li>인수인계 · 운전보고서 · 지정확인</li><li>MCS 표준운전(역간)</li><li>수동운전 · 정지위치수정 · 출입문</li><li>전동차 출입고 절차</li></ul>
      </div>
      <div class="ovsec" style="--c:var(--blue)">
        <div class="ovbar"><b>기기 · 용어</b><span>6~8일차</span></div>
        <ul><li>운전실 기기 명칭 · 기능</li><li>TC/M차 NFB 목록 · 기능</li><li>용어의 정의 (${_harr(D.glossary).length}개)</li></ul>
      </div>
      <div class="ovsec" style="--c:var(--clay)">
        <div class="ovbar"><b>고장 처치</b><span>9~29일차</span></div>
        <ul><li>차량고장 유형별 처치</li><li>TIDK 화면 고장처치</li><li>추진 · 보조전원 · 집전 · 제동</li><li>출입문 · PSD · ATC/ATO</li><li>구원연결</li></ul>
      </div>
      <div class="ovsec" style="--c:var(--red)">
        <div class="ovbar"><b>비상 대응</b><span>30~35일차</span></div>
        <ul><li>열차화재 · 탈선 · 충돌</li><li>태풍 · 선로침수 · 지진</li><li>폭발물 · 독극물 테러</li></ul>
      </div>
      <div class="ovsub" style="margin:18px 0 8px;color:var(--ink);font-weight:800;font-size:15px">모든 날에 공통으로 붙는 배대</div>
      <div class="ovbadge" style="--c:var(--teal)"><b>안전수칙</b><span>본인 재해 · 기기 파손, 신호 · 규정속도 준수</span></div>
      <div class="ovbadge" style="--c:var(--blue)"><b>기본방침</b><span>확인과 신속한 보고가 안전의 핵심</span></div>
      <div class="ovbadge" style="--c:var(--clay)"><b>기본 처치요령</b><span>선 보고 후 조치 · 최단시간 본선 개통 · 인명 최우선</span></div>
      <button class="ovimg" onclick="zoom('/work-app/img/overview_m.png')">🖼 한 장 그림으로 크게 보기</button>
    </div>
    <div class="sec-title" style="margin-top:18px">빠른 이동</div>
    <div class="list">
      <div class="card" onclick="go('fault')"><div class="card-row"><div class="badge fault">⚠</div><div class="card-main"><p class="t">고장 찾기</p><p class="s">계통별 증상 → 처치 카드 ${_harr(D.fault_cards).length}개</p></div></div></div>
      <div class="card" onclick="go('system')"><div class="card-row"><div class="badge" style="background:var(--purple-soft);color:var(--purple);font-size:20px">🎓</div><div class="card-main"><p class="t">원리·구조 (교육자 설명)</p><p class="s">계통이 왜 필요하고 어떻게 동작하는지 ${_harr(D.systems).length}가지</p></div></div></div>
      <div class="card" onclick="go('golden')"><div class="card-row"><div class="badge" style="background:var(--red-soft);color:var(--red);font-size:20px">⏱</div><div class="card-main"><p class="t">골든타임 체크리스트</p><p class="s">비상 상황 1분·5분 순서와 타이머</p></div></div></div>
      <div class="card" onclick="go('gloss')"><div class="card-row"><div class="badge equip">📖</div><div class="card-main"><p class="t">용어 사전</p><p class="s">MCS·PAN·SIV 등 ${_harr(D.glossary).length}개 쉬운 풀이</p></div></div></div>
      <div class="card" onclick="go('days')"><div class="card-row"><div class="badge basic">📅</div><div class="card-main"><p class="t">일차별 학습</p><p class="s">1~35일차 하루씩 쉬운 요약</p></div></div></div>
      <div class="card" onclick="go('library')"><div class="card-row"><div class="badge" style="background:var(--blue-soft);color:var(--blue);font-size:20px">📚</div><div class="card-main"><p class="t">자료실</p><p class="s">운전교범·교육자료 ${_harr(D.library).length}건 · 고장처치 원문 ${_harr(D.fault_manual).length}쪽</p></div></div></div>
    </div>
    <div class="sec-title" style="margin-top:22px">비상 대응 (골든타임)</div>
    ${emg}
    <div class="card" onclick="go('emg')" style="text-align:center;color:var(--clay);font-weight:700">비상 대응 전체 보기 →</div>
  `; }catch(e){} /* 261220-2036C */
}

function renderDays(){
  const v = document.getElementById('view');
  const cats = [['basic','기본'],['equip','기기·용어'],['fault','고장 처치'],['emg','비상 대응']];
  let h = '';
  cats.forEach(([ck,label])=>{
    const items = _hl(DATA.days).filter(d=>catKey(d.cat)===ck);
    if(!items.length) return;
    h += `<div class="sec-title">${label}</div><div class="list">` + items.map(dayCard).join('') + '</div>';
  });
  v.innerHTML = h;
  v.querySelectorAll('[data-day]').forEach(c=>c.onclick=()=>showDay(c&&c.dataset?c.dataset.day:'')); /* 261221-1806D 일차 원문값을 검사에 그대로 넘겨 16진·지수 우회 방지, 공식원문 무변경 */
}

function showDay(day){
  const _day=_hdayNum(day); if(_day===null) return; /* 261221-1510C 16진·지수·뒤글자 일차값은 엉뚱한 날짜 화면으로 안 넘어감 · 261221-0534C 문자열·공백 일차 번호는 이동, 공식원문 무변경 */
  const d = _hl(_hdata().days).find(x=>_hdayNum(x.day)===_day);
  if(!d) return;
  const ck = catKey(d.cat);
  const v = document.getElementById('view');
  v.innerHTML = `
    <button class="back" onclick="render();window.scrollTo(0,0)">← 목록</button>
    <div class="detail-head"><div class="cat" style="color:var(--${CATCOLOR[ck]})">${_day}일차 · ${CATNAME[ck]}</div><h2>${_hesc(d.title)}</h2></div>
    ${_harr(d.points).map(p=>`<div class="pt"><span class="dot"></span><span>${fmtBold(p)}</span></div>`).join('')}
    ${(_harr(d.deep).length)?`<div class="sec-title" style="margin-top:20px">문서로 더 보기</div>`+_harr(d.deep).map(p=>`<div class="pt"><span class="dot" style="background:var(--blue)"></span><span>${fmtBold(p)}</span></div>`).join(''):''}
    <button class="done-btn ${doneDays().includes(_day)?'on':''}" onclick="toggleDone(${_day})">${doneDays().includes(_day)?'✓ 완료한 일차예요 (눌러서 취소)':'이 일차 완료로 표시'}</button>
  `;
}

function fmtBold(s){
  s = esc(s);
  s = s.replace(/(증상|조치|확인|방송):/g, '<b>$1</b>:');
  return s.replace(/^([^:]{1,18}):/, '<b>$1</b>:');
}
/* 261220-1842C */