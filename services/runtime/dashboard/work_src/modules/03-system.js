const DIAGRAMS = {
 power:[['전차선','직류 1500V가 흐르는 가선','전차선에서 직류 1500V를 받아 오는 것이 모든 전기의 시작입니다.'],
  ['PAN 상승','팬터그래프가 전기를 받음','PAN이 올라가 전차선에 닿아야 103선과 주회로에 전기가 들어갑니다.'],
  ['103선 가압','제어 전원의 뼈대','103선이 살아야 기동 회로와 표시등, 방송이 동작합니다.'],
  ['저전압·축전지','직류 100V 충전','SIV가 만든 직류 100V로 축전지를 충전하고 제어 기기를 돌립니다.'],
  ['기동 완료','운전 준비 끝','전원이 순서대로 살아야 열차가 움직일 준비가 끝납니다.']],
 traction:[['마스콘 지령','기관사가 노치를 올림','기관사의 역행 지령이 PWM 신호로 바뀌어 각 차량으로 퍼집니다.'],
  ['VVVF 변환','직류를 교류로 바꿔 세기 조절','VVVF가 전압과 주파수를 조절해 견인전동기 힘을 만듭니다.'],
  ['견인전동기','바퀴를 돌리는 힘','전동기가 돌면 차축과 바퀴가 돌아 열차가 움직입니다.'],
  ['회생제동','멈출 때 전기를 되돌림','제동 때는 전동기가 발전기가 되어 전기를 전차선으로 되돌립니다. 가선 전압이 오르면 RBCON으로 차단합니다.']],
 siv:[['PAN 전기','직류 1500V 입력','전차선 전기를 받아 SIV가 변환을 시작합니다.'],
  ['SIV 변환','교류 380V와 직류 100V','교류는 냉난방과 공기압축기, 직류는 축전지 충전에 씁니다.'],
  ['객실 설비','냉난방·객실등·CM','SIV가 죽으면 냉난방과 객실등, 공기압축기가 함께 흔들립니다.'],
  ['연장급전','옆 차 전기를 넘김','한 대가 죽으면 연장급전으로 옆 차 전기를 넘겨 운행을 이어 갑니다.']],
 air:[['CM 압축','공기압축기가 공기를 모음','CM이 공기를 압축해 주공기관에 채웁니다.'],
  ['MR 주공기관','공기 저장과 공급','주공기관 압력이 제동과 출입문, PAN 동작의 바탕입니다.'],
  ['제동·출입문','공기로 움직이는 장치들','공기압이 있어야 제동 완해와 출입문 개폐가 됩니다.'],
  ['압력 저하','6.5kg/㎠ 이하 비상제동','주공기압이 6.5kg/㎠ 이하로 떨어지면 비상제동이 걸립니다.']],
 pan:[['전차선','직류 1500V','가선에 전기가 있어야 PAN을 올려도 전압이 잡힙니다.'],
  ['PAN 상승','공기압으로 밀어 올림','PAN은 공기압으로 올라가 전차선에 닿습니다.'],
  ['고전압계 확인','전압이 잡히는지 봄','고전압계로 전차선 전압이 들어오는지 확인합니다.'],
  ['주회로·SIV 공급','HSCB와 SIV로 전기 분배','받은 전기는 추진 주회로와 보조전원으로 나뉘어 갑니다.'],
  ['PAN 하강','전원 차단과 재기동','전체 PAN 하강은 정차와 관제 보고 후 재상승을 시도합니다.']],
 signal:[['지상자·궤도회로','선로에서 정보 전송','선로 설비가 허용속도와 위치 정보를 열차로 보냅니다.'],
  ['차상 ATP·ATC','정보를 받아 판단','차상 장치가 허용속도를 계산하고 과속이면 제동을 겁니다.'],
  ['ADU 표시','기관사에게 허용속도 표시','기관사는 표시기를 보고 속도를 맞춥니다.'],
  ['ATO 자동운전','가속·감속·정위치 정차','ATO가 자동으로 운전하고 기관사는 출발과 감시를 맡습니다.']],
 door:[['출입문 스위치','기관사가 열고 닫음','출입문 지령이 차상장치로 갑니다.'],
  ['차상장치 연동','PSD와 신호 주고받음','열차 출입문과 승강장 안전문이 함께 움직이도록 연동합니다.'],
  ['PSD 개폐','승강장 안전문 동작','PSD가 안 열리면 출입문·PSD 스위치를 재취급합니다.'],
  ['DILP 점등','전 차량 닫힘 확인','닫힘 표시등이 켜져야 역행할 수 있습니다.']],
 brake:[['제동 지령','마스콘·자동운전 지령','제동 지령이 회생제동과 공기제동으로 나뉩니다.'],
  ['회생제동','전기를 되돌리며 감속','먼저 회생제동으로 줄이고 부족하면 공기제동이 보충합니다.'],
  ['공기제동 보충','MR 공기로 마찰 제동','회생이 끊기면 공기제동만으로 세워 제동력이 줄 수 있습니다.'],
  ['정차·주차제동','멈춘 뒤 굴러가지 않게','정차제동과 주차제동이 정지 상태를 지킵니다.'],
  ['비상제동 루프','끊기면 바로 체결','비상 루프가 한 곳이라도 끊기면 비상제동이 걸리고 역행이 안 됩니다.']],
 tis:[['각 장치 상태','센서와 접점 정보','추진·제동·출입문 같은 장치 상태가 모입니다.'],
  ['TIS 수집','열차 전체 감시','TIS가 상태를 모아 고장 여부를 판단합니다.'],
  ['TIDK 표시','화면과 경고음','새 경고가 생기면 빨간 표시와 함께 어느 차량인지 알려 줍니다.'],
  ['경고장·중고장 구분','가벼운 경고와 큰 고장','경고장은 알림, 중고장은 조치와 운행 판단이 필요합니다.'],
  ['기관사 조치','현시를 따라 처치','표시 내용을 따라 처치하고, 화면이 죽으면 표시등으로 대신 봅니다.']],
 control:[['마스콘','역행·제동 지령','기관사 지령이 여기서 시작됩니다.'],
  ['PWM 엔코더','지령을 신호로 변환','엔코더가 지령을 펄스 신호로 바꿉니다. 둘 다 죽으면 상용제동까지 흔들립니다.'],
  ['전부차 지정','어느 운전실 지령을 따를지','전부차 지정이 되어야 지령이 닿고 PAN 상승 회로가 이어집니다.'],
  ['VVVF·제동 동작','지령대로 움직임','각 차량 장치가 지령대로 추진과 제동을 합니다.']],
 hvac:[['SIV 교류 380V','냉난방 전원','냉난방과 객실등은 SIV 전기로 돕니다.'],
  ['냉난방 장치','객실 온도 조절','1칸만 죽으면 온도 통신과 커넥터부터 확인합니다.'],
  ['객실등','조명 공급','객실등이 반으로 줄면 연장급전 상태일 수 있습니다.'],
  ['전체 정지 신호','SIV 고장 의심','전 차량 냉방이 죽으면 SIV 전체 고장의 첫 신호일 수 있습니다.']],
 broadcast:[['방송기','안내방송 송출','고장과 비상 때 안내방송이 승객 안전의 첫 조치입니다.'],
  ['객실 스피커·표시기','차내 안내 전달','행선 표시와 차내 안내가 함께 나갑니다.'],
  ['비상 인터폰','승객 호출 확인','인터폰이 동작하면 해당 객실 위치를 확인해 관제에 보고합니다.'],
  ['비상전원·메가폰','전원이 죽어도 안내','103선이 죽으면 비상전원으로 최소 안내를 잇고, 안 되면 메가폰을 씁니다.']],
};

Object.assign(DIAGRAMS, {
 inspect:[['일상 점검','출고 전 빠르게','외관과 기능 중심으로 빠르게 확인합니다.'],
  ['주기 검수','열어 보고 측정','대차와 하부, 전기 장치까지 열어 보고 측정값을 남깁니다.'],
  ['고장 이력 확인','약한 곳부터','TIS 경고와 반복 고장을 보고 약한 계통부터 파고듭니다.'],
  ['기능시험','실제 동작 확인','검수 후 기능시험으로 동작을 확인해야 끝납니다.'],
  ['기록 남기기','다음 검수의 출발점','측정값과 결과를 남기면 다음 검수가 가벼워집니다.']],
 bogie:[['차체 하중','위에서 눌리는 무게','차체 무게가 공기스프링을 거쳐 대차로 전달됩니다.'],
  ['공기스프링','높이 유지와 충격 흡수','차체 높이를 일정하게 지키고 요철 충격을 흡수합니다.'],
  ['대차 프레임','바퀴를 묶는 뼈대','차륜과 축상, 감속기를 한 묶음으로 받칩니다.'],
  ['차륜·축상','레일 위를 구름','차륜 마모와 축상 과열이 검수의 핵심 확인입니다.']],
 body:[['차체','승객이 타는 몸통','차체는 대차 위에 얹혀 하중을 나눠 받습니다.'],
  ['연결기','기계적 연결과 충격 흡수','차량끼리 이어 주고 출발·제동 충격을 흡수합니다.'],
  ['공기호스','주공기관 공기 연결','차량 사이로 공기가 넘어가야 제동이 한 몸처럼 동작합니다.'],
  ['잠바선','전기 신호 연결','신호와 전원이 차량 사이로 이어져 편성이 한 열차가 됩니다.']],
 depot:[['유치선·편성 확인','어느 열차인지부터','유치선과 편성번호, 이동금지 전호기를 확인합니다.'],
  ['전면·하부 점검','연결기와 호스 확인','연결기와 공기호스, 잠바선, 객실등과 냉난방을 봅니다.'],
  ['기능시험','무선·출입문·표시 확인','열차무선과 출입문 개폐, TIDK와 DILP를 확인합니다.'],
  ['가압 확인·통보','출고 준비 완료','전차선 가압 상태를 확인하고 주박 완료를 통보합니다.']],
 safety:[['단전 확인','전차선 전기 차단','작업 전 단전 상태를 확인하는 것이 첫 순서입니다.'],
  ['접지','남은 전기 빼기','접지로 잔류 전기를 땅에 흘려 감전을 막습니다.'],
  ['이동금지 전호기','차량 이동 차단','작업 중 다른 사람이 차량을 움직이지 못하게 표시합니다.'],
  ['작업·해제 순서','끝나면 순서대로 해제','공구를 치우고 안전 조치를 순서대로 해제합니다.']],
 history:[['TIS 경고 기록','고장 신호 쌓기','경고장과 중고장 기록이 약한 장치를 알려 줍니다.'],
  ['반복 찾기','같은 고장 묶기','반복되는 고장은 부품이 아니라 구조 문제일 수 있습니다.'],
  ['측정값 비교','변화량 보기','지난 측정값과 비교하면 나빠지는 속도가 보입니다.'],
  ['원인 고치기','구조 개선','원인까지 고쳐야 같은 고장이 다시 오지 않습니다.']],
});

let flowTimer=null, flowIdx=-1, flowId=null; // 261220-2307C 재생 중인 도식 구분
function diagramHtml(s){
  if(!s||typeof s!=='object'||typeof s.id!=='string'||!s.id) return '';
  const clean=_sysNodes(s.id); /* 261220-2262C 깨진 단계 제외해 버튼 번호·설명 일치 */
  if(!clean.length) return '';
  const sid=esc(s.id), scol=esc(typeof s.color==='string'&&s.color?s.color:'ink');
  return `<div class="teach"><div class="teach-lbl" style="color:var(--${scol})">▶ 움직이는 도식 — 흐름을 따라가 보세요</div>
  <div class="flow" id="flow-${sid}">`+clean.map((n,i)=>`
    ${i?'<div class="farrow"><span class="fdot"></span><span class="fdot d2"></span></div>':''}
    <button class="fnode" data-flow="${sid}" data-i="${i}" onclick="pickNode('${sid}',${i})">
      <span class="fn-no">${i+1}</span><span><span class="fn-t">${esc(n[0])}</span><br><span class="fn-s">${esc(n[1])}</span></span>
    </button>`).join('')+`
  </div>
  <div class="flow-cap" id="flowcap-${sid}">상자를 누르면 그 단계 설명이 여기에 나옵니다. 아래 버튼으로 순서대로 재생할 수도 있어요.</div>
  <button class="flow-btn" id="flowbtn-${sid}" onclick="playFlow('${sid}')">▶ 단계 재생</button></div>`;
}
function _sysEl(id){ try{ return (typeof document!=='undefined'&&document&&typeof document.getElementById==='function')?document.getElementById(id):null; }catch(e){ return null; } } /* 261220-2051C */
function _sysHtml(el,h){ try{ if(el) el.innerHTML=h; }catch(e){} }
function _sysText(el,v){ try{ if(el) el.textContent=v; }catch(e){} }
function _sysEsc(v){ try{ if(typeof v==='number'&&isFinite(v)) v=String(v); if(typeof v!=='string') return ''; return (typeof esc==='function')?esc(v):v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } } /* 261221-1322C 참값·배열 계통값이 true 글자로 둔갑 방지, 공식원문 무변경 */
function _sysSystems(){ try{ return (typeof DATA!=='undefined'&&DATA&&typeof DATA==='object'&&Array.isArray(DATA.systems))?DATA.systems:[]; }catch(e){ return []; } }
function _sysNodes(id){ try{ const nodes=(typeof DIAGRAMS==='object'&&DIAGRAMS)?DIAGRAMS[id]:null; return Array.isArray(nodes)?nodes.filter(n=>Array.isArray(n)&&typeof n[0]==='string'&&n[0]&&typeof n[2]==='string'&&n[2]):[]; }catch(e){ return []; } } /* 261220-2262C */
function _sysDoneN(){ try{ const d=(typeof courseDone==='function')?courseDone():null; return Array.isArray(d)?d.length:0; }catch(e){ return 0; } }
function pickNode(id,i){
  if(typeof id!=='string') return; id=id.trim(); if(!id) return; /* 261221-1228C 공백 계통 id도 제 도식으로, 공식원문 무변경 */
  const nodes=_sysNodes(id); /* 261220-2051C·2262C */
  const idx=(typeof i==='number'&&Number.isFinite(i))?i:((typeof i==='string'&&/^-?\d+$/.test(i.trim()))?Number(i.trim()):NaN) /* 261221-1532C 16진·지수 단계번호가 엉뚱한 단계를 엶 방지, 공식원문 무변경 */; /* 261221-1228C 참값·배열 단계번호 방지 */
  if(!Array.isArray(nodes)||!Number.isInteger(idx)||!Array.isArray(nodes[idx])) return;
  flowIdx=idx;
  try{ if(typeof document==='undefined'||!document) return; }catch(e){ return; } /* 261220-2051C */
  try{ if(typeof document.querySelectorAll==='function'){
    const els=document.querySelectorAll(`[data-flow="${id}"]`);
    if(els&&typeof els.forEach==='function') els.forEach((el,j)=>{ try{ if(el&&el.classList&&typeof el.classList.toggle==='function') el.classList.toggle('active',j===idx); }catch(e){} });
  } }catch(e){}
  try{ _sysHtml(_sysEl('flowcap-'+id),`<b>${idx+1}. ${esc(nodes[idx][0])}</b> — ${esc(nodes[idx][2])}`); }catch(e){}
}
function playFlow(id){
  if(typeof id!=='string') return; id=id.trim(); if(!id) return; /* 261221-1228C */
  const btn=_sysEl('flowbtn-'+id); /* 261220-2051C */
  if(flowTimer){ const _same=flowId===id; try{ clearInterval(flowTimer); }catch(e){} flowTimer=null; _sysText(_sysEl('flowbtn-'+flowId),'▶ 단계 재생'); flowId=null; if(_same) return; } /* 261220-2307C 다른 도식이면 멈추지 말고 그 도식 재생 */
  const nodes=_sysNodes(id); if(!nodes.length) return; let i=0; /* 261220-2262C */
  try{ pickNode(id,0); }catch(e){} /* 261220-2051C */
  flowId=id; _sysText(btn,'⏸ 멈춤'); // 261220-2307C
  try{ flowTimer=setInterval(()=>{
    i++;
    if(i>=nodes.length){ try{ clearInterval(flowTimer); }catch(e){} flowTimer=null; flowId=null; _sysText(btn,'▶ 단계 재생'); return; }
    try{ pickNode(id,i); }catch(e){}
  },1600); }catch(e){ flowTimer=null; flowId=null; _sysText(btn,'▶ 단계 재생'); }
}

function renderSystem(){ /* 261220-2051C */
  const v = _sysEl('view');
  if(!v) return;
  const systems=_sysSystems();
  let items = []; try{ items = systems.filter(s=>{ try{ return s&&typeof s==='object'; }catch(e){ return false; } }); }catch(e){}
  let qStr=''; try{ qStr=(typeof q==='string')?q.trim():''; }catch(e){} /* 261221-0014C 검색어 앞뒤 공백 정리, 공식원문 무변경 */
  if(qStr){ const ql=qStr.toLowerCase(); const _st=v=>(typeof v==='string'?v:(typeof v==='number'&&isFinite(v)?String(v):'')); try{ items = items.filter(s=>{ try{ return (_st(s.name)+_st(s.why)+(Array.isArray(s.how)?s.how.map(_st).join(' '):'')+_st(s.tip)).toLowerCase().includes(ql); }catch(e){ return false; } }); }catch(e){} } /* 261221-1322C */
  if(!items.length){ _sysHtml(v,'<div class="empty">검색 결과가 없어요.</div>'); return; }
  const intro = `<button class="course-banner" onclick="go('course')"><div class="ct">🚆 운전직 차량 공부 코스</div><div class="cs">순서대로 공부하고 싶으면 여기서 시작하세요. 진도 ${_sysDoneN()}/7단계</div></button><div class="hint">🎓 <b>교육자처럼</b> 풀어 봅니다. 각 계통마다 <b>왜 필요한지 → 어떻게 동작하는지 → 무엇을 조심할지</b> 순서로 읽으면 원리가 잡혀요. 어려운 말은 비유로 바꿔 붙였습니다.</div>`;
  _sysHtml(v, intro + items.map(s=>{ try{ return `
    <div class="card" style="cursor:pointer" data-sys="${_sysEsc(s.id)}">
      <div class="card-row">
        <div class="badge" style="background:var(--${_sysEsc(s.color)}-soft);color:var(--${_sysEsc(s.color)});font-size:20px">${_sysEsc(s.icon)}</div>
        <div class="card-main"><p class="t">${_sysEsc(s.name)}</p><p class="s">탭해서 움직이는 도식과 원리 보기</p></div>
        <svg class="chev" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m9 18 6-6-6-6"/></svg>
      </div>
    </div>`; }catch(e){ return ''; } }).join('')); /* 261220-2051C */
  try{ if(typeof v.querySelectorAll==='function'){ const cards=v.querySelectorAll('[data-sys]'); if(cards&&typeof cards.forEach==='function') cards.forEach(c=>{ try{ if(c) c.onclick=()=>{ try{ showSystem(c.dataset&&c.dataset.sys); }catch(e){} }; }catch(e){} }); } }catch(e){} /* 261220-2051C */
}

function showSystem(id){ /* 261220-2051C */
  const systems=_sysSystems();
  const _id=(typeof id==='string')?id.trim():id; let s=null; try{ s = systems.find(x=>{ try{ return x&&typeof x==='object'&&typeof x.id==='string'&&x.id.trim()===_id; }catch(e){ return false; } }); }catch(e){}
  if(!s) return;
  if(typeof store==='function'){ try{ const _recent=store('recent'); const _rid=(typeof s.id==='string'&&s.id.trim())?s.id.trim():_id; store('recent',[_rid,...(Array.isArray(_recent)?_recent:[]).filter(x=>!(typeof x==='string'&&x.trim()===_rid))].slice(0,5)); }catch(e){} } /* 261221-0119C 최근 본 계통 공백 번호 중복·끊긴 링크 방지, 공식원문 무변경 */
  const v = _sysEl('view');
  if(!v) return;
  try{ v.innerHTML = `
    <button class="back" onclick="render();window.scrollTo(0,0)">← 원리·구조</button>
    <div class="detail-head">
      <div class="cat" style="color:var(--${s.color})">${s.icon} 계통 원리</div>
      <h2>${esc(s.name)}</h2>
    </div>
    <div class="teach why"><div class="teach-lbl" style="color:var(--${s.color})">① 왜 필요한가</div><div class="teach-body">${esc(s.why)}</div></div>
    <div class="teach how"><div class="teach-lbl" style="color:var(--${s.color})">② 어떻게 동작하나</div>${(Array.isArray(s.how)?s.how:[]).map(h=>`<div class="pt"><span class="dot" style="background:var(--${s.color})"></span><span>${fmtBold(h)}</span></div>`).join('')}</div>
    ${DRIVER_POINT[s.id]?`<div class="teach tip"><div class="teach-lbl" style="color:var(--teal)">🚆 기관사 공부 포인트</div><div class="teach-body">${esc(DRIVER_POINT[s.id])}</div></div>`:''}
    ${diagramHtml(s)}
    ${s.watch?`<div class="teach watch"><div class="teach-lbl" style="color:var(--red)">⚠ 조심할 점</div><div class="teach-body">${esc(s.watch)}</div></div>`:''}
    ${s.img?`<div class="teach"><div class="teach-lbl" style="color:var(--ink-2)">🖼 도면 사진으로 보기 (누르면 크게)</div><img class="sysimg" src="/work-app/img/${s.img}" alt="${esc(s.imgcap||'')}" loading="lazy" onclick="zoom(this.src)"><div class="imgcap">${esc(s.imgcap||'')}</div></div>`:''}
    ${s.memo?`<div class="teach memo"><div class="teach-lbl" style="color:var(--amber)">🔑 핵심 한 줄</div><div class="memo-big">${esc(s.memo)}</div></div>`:''}
    ${s.tip?`<div class="teach tip"><div class="teach-lbl" style="color:var(--amber)">💡 비유로 한 번 더</div><div class="teach-body">${esc(s.tip)}</div></div>`:''}
    ${(Array.isArray(s.faults)&&s.faults.length)?`<div class="teach"><div class="teach-lbl" style="color:var(--clay)">🛠 이 계통 고장 조치</div>${s.faults.map(f=>{const c=(Array.isArray(DATA.fault_cards)?DATA.fault_cards:[]).find(x=>x&&typeof x==='object'&&x.system===f); return c?`<div class="pt"><span class="dot" style="background:var(--clay)"></span><span><b>${esc(c.system)}</b> · ${esc(c.symptom)}<br>${fmtBold(c.action)}</span></div>`:''}).join('')}</div>`:''}
  `; }catch(e){} /* 261220-2051C */
}

function zoom(src){ const l=_sysEl('zoomLayer'); const im=_sysEl('zoomImg'); try{ if(im&&typeof src==='string') im.src=src; }catch(e){} try{ if(l&&l.classList&&typeof l.classList.add==='function') l.classList.add('on'); }catch(e){} try{ if(document.body&&document.body.style) document.body.style.overflow='hidden'; }catch(e){} } /* 261220-2051C */
function unzoom(){ const l=_sysEl('zoomLayer'); try{ if(l&&l.classList&&typeof l.classList.remove==='function') l.classList.remove('on'); }catch(e){} try{ if(document.body&&document.body.style) document.body.style.overflow=''; }catch(e){} } /* 261220-2051C */

function go(t){ /* 261220-2012C: 검색칸·그리기 던짐에도 이동이 이어지게 */
  const _t=(typeof t==='string')?t.trim().toLowerCase():''; if(!['home','days','system','fault','gloss','emg','library','symptom','quiz','cast','course','golden','interview'].includes(_t)) return; /* 261221-1930C 모르는 이동값은 현재 화면·검색 유지, 공식원문 무변경 */
  try{ tab=_t; }catch(e){}
  try{ q=''; }catch(e){}
  try{ var _qe=(typeof document!=='undefined'&&document&&typeof document.getElementById==='function')?document.getElementById('q'):null; if(_qe) _qe.value=''; }catch(e){}
  if(typeof render==='function'){ try{ render(); }catch(e){} }
  try{ if(typeof window!=='undefined'&&window&&typeof window.scrollTo==='function') window.scrollTo(0,0); }catch(e){}
}
/* 261220-1850C */
