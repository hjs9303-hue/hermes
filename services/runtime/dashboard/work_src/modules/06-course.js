/* 261220-1948C: 코스·골든타임 저장·표시 모양 방어, 공식 내용 불변 */
/* 261220-2027C: 화면쓰기·타이머 던짐 격리 */
function _courseEsc(v){ try{ if(typeof v==='number'&&isFinite(v))v=String(v); if(typeof v!=='string')return ''; /* 261220-2326C 참값 글자 표시 방지 */ return (typeof esc==='function')?esc(v):v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _courseView(){ if(typeof document==='undefined'||!document||typeof document.getElementById!=='function') return null; try{ return document.getElementById('view')||null; }catch(e){ return null; } }
function _courseStoreGet(){ try{ return (typeof store==='function')?store('course'):null; }catch(e){ return null; } }
function _courseStoreSet(v){ try{ if(typeof store==='function')store('course',v); }catch(e){} }
const DRIVER_POINT = {
 power:'기관사는 기동이 안 될 때 전원이 어디서 끊겼는지 순서대로 짚을 수 있어야 합니다.',
 traction:'VVVF 대수 기준 운행·회송·구원 판단을 몸에 익히는 것이 기관사 공부 포인트입니다.',
 siv:'객실등과 냉난방이 함께 흔들리면 SIV부터 의심하는 눈을 기르세요.',
 air:'주공기압 숫자와 비상제동 체결 기준을 외워 두면 판단이 빨라집니다.',
 pan:'전체 하강과 1UNIT 하강의 처치 차이를 구분하는 것이 핵심입니다.',
 signal:'ATP·발리스·ATO 에러마다 전환 방식이 다르다는 것을 구분하세요.',
 door:'DILP가 꺼지면 역행이 안 되는 이유를 출입문 회로로 설명할 수 있어야 합니다.',
 brake:'회생제동이 끊길 때 제동력이 줄어드는 감각을 이해하세요.',
 tis:'경고장과 중고장을 구분해 운행 판단을 내리는 연습입니다.',
 control:'마스콘 지령이 PWM 신호로 퍼지는 흐름을 그릴 수 있으면 고장 판단이 쉬워집니다.',
 hvac:'냉방 불능이 SIV 고장의 첫 신호일 수 있다는 연결을 기억하세요.',
 broadcast:'안내방송이 조치보다 먼저인 상황을 판단하는 것이 기관사 몫입니다.',
 inspect:'검수 흐름을 알면 기지에서 차량 상태를 묻고 답할 때 말이 통합니다.',
 bogie:'진동과 소음이 커질 때 대차 쪽 원인을 떠올릴 수 있어야 합니다.',
 body:'구원 연결 순서를 구조로 이해하면 합병 운전이 막히지 않습니다.',
 depot:'출입고 점검 순서를 알면 출고 전 확인에서 빠지는 것이 없습니다.',
 safety:'단전·접지·이동금지는 기관사도 지켜야 할 안전 언어입니다.',
 history:'반복 고장을 읽는 눈이 있으면 같은 고장에 덜 당황합니다.',
};
const COURSE = [
 {title:'차량 전체 그림 잡기',why:'먼저 편성과 차량 구성, 검수가 어떻게 이뤄지는지 큰 그림을 잡습니다. 전체를 알아야 부분 고장이 어디에 속하는지 보입니다.',systems:['inspect','body'],q:'편성이 한 몸처럼 움직이게 이어 주는 세 가지는?',a:'연결기, 공기호스, 잠바선입니다.'},
 {title:'전기가 들어오는 길',why:'전차선에서 PAN, 103선, 축전지까지 전원 흐름을 익힙니다. 기동 불능 판단의 바탕입니다.',systems:['power','pan','siv'],q:'SIV가 만드는 두 가지 전기는 각각 어디에 쓰이나요?',a:'교류 380V는 냉난방과 공기압축기, 직류 100V는 축전지 충전에 씁니다.'},
 {title:'움직이는 원리',why:'마스콘 지령이 PWM 신호로 퍼져 VVVF와 전동기를 돌리는 흐름을 배웁니다.',systems:['control','traction','bogie'],q:'VVVF 1대, 2대, 3대 고장일 때 기준은?',a:'1대는 영업운전, 2대는 회송, 3대는 구원 요청이 기준이고 모두 관제 지시를 따릅니다.'},
 {title:'세우는 원리',why:'회생제동과 공기제동, 비상제동 루프를 이해하면 제동불완해와 비상제동 체결 판단이 됩니다.',systems:['brake','air'],q:'주공기압이 몇 이하로 떨어지면 비상제동이 걸리나요?',a:'6.5kg/㎠ 이하에서 걸리고 7.5kg/㎠에서 복귀합니다.'},
 {title:'문과 신호',why:'출입문·PSD 연동과 ATC·ATO·ATP를 배우면 역에서 가장 자주 만나는 고장을 판단할 수 있습니다.',systems:['door','signal'],q:'DILP가 꺼져 있으면 왜 역행이 안 되나요?',a:'전 차량 출입문 닫힘이 확인되지 않아 역행 회로가 만들어지지 않기 때문입니다.'},
 {title:'정보와 안내',why:'TIS·TIDK로 고장을 읽고, 방송으로 승객을 지키는 법을 배웁니다.',systems:['tis','hvac','broadcast'],q:'경고장과 중고장의 차이는?',a:'경고장은 알림 수준, 중고장은 조치와 운행 판단이 필요한 고장입니다.'},
 {title:'기지에서 차량 보기',why:'출입고 점검과 안전, 고장 이력을 배우면 검수직과 말이 통하고 차량 상태를 스스로 판단할 수 있습니다.',systems:['depot','safety','history'],q:'작업 전 안전 조치 세 가지는?',a:'단전 확인, 접지, 이동금지 전호기입니다.'},
];
function courseDone(){ const c=_courseStoreGet(); return Array.isArray(c)?[...new Set(c.map(n=>(typeof n==='string'&&/^\d+$/.test(n.trim()))?Number(n.trim()):n).filter(n=>Number.isInteger(n)&&n>=0&&n<COURSE.length))]:[]; } /* 261221-1726C 16진·지수 진도값이 공부한 단계로 잘못 표시됨 방지, 공식원문 무변경 */ /* 261221-0047C 문자열 진도 번호도 완료 표시 유지, 공식원문 무변경 */ /* 261220-1840C 깨진 저장진도 방어 · 261220-2200C 중복 제거 */
function toggleCourse(i){ if(!Number.isInteger(i)||i<0||i>=COURSE.length) return; let c=courseDone(); /* 261220-1929C */ const k=c.indexOf(i); if(k>=0) c.splice(k,1); else c.push(i); _courseStoreSet(c); renderCourse(); }
function renderCourse(){
  const v=_courseView(); if(!v) return; const done=courseDone(); /* 261220-1929C 요소 없음 방어 */
  let _html;
  try { _html=`<button class="back" onclick="go('home')">← 홈</button>
  <div class="hint">🚆 <b>운전직 차량 공부 코스</b>예요. 운전교범과 전동차 구조·기술자료를 기관사가 공부하는 순서로 묶었습니다. 단계마다 계통 도식을 보고, 확인 질문에 답해 보고, 완료로 표시하세요. 진도 ${done.length}/${COURSE.length}단계</div>`
  +COURSE.map((c,i)=>{
    /* 261221-1236C 계통 id 앞뒤 공백 정규화 비교(도식 버튼 사라짐 방지) */
    const _normSysId=v=>String(v==null?'':v).trim();
    let _systems=[]; try { _systems=(typeof DATA!=='undefined'&&DATA&&Array.isArray(DATA.systems))?DATA.systems:[]; } catch(e) { _systems=[]; } const links=(Array.isArray(c.systems)?c.systems:[]).map(id0=>{ const id=_normSysId(id0); const s=_systems.find(x=>x&&typeof x==='object'&&_normSysId(x.id)===id); const realId=s?_normSysId(s.id):id; return s?`<button class="sys-link" onclick="tab='system';showSystem('${_courseEsc(realId).replace(/[^0-9A-Za-z_\-가-힣]/g,'')}')">${_courseEsc(String(s.name||id).split(' — ')[0])} 도식 보기</button>`:''; }).join('');
    return `<div class="step-card ${done.includes(i)?'done':''}">
      <div class="step-head"><span class="step-no">${done.includes(i)?'✓':i+1}</span><span class="step-title">${_courseEsc(c.title)}</span></div>
      <div class="step-why">${_courseEsc(c.why)}</div>
      <div class="sys-links">${links}</div>
      <div class="qa"><b>확인 질문.</b> ${_courseEsc(c.q)}<br><button onclick="this.nextElementSibling.style.display='block';this.style.display='none'">답 보기</button><span style="display:none"><b>답.</b> ${_courseEsc(c.a)}</span></div>
      <button class="done-btn ${done.includes(i)?'on':''}" onclick="toggleCourse(${i})">${done.includes(i)?'✓ 공부한 단계예요 (눌러서 취소)':'이 단계 공부 완료'}</button>
    </div>`;
  }).join('')
  +`<button class="done-btn" onclick="go('quiz')">복습 퀴즈로 확인하기</button>`;
  } catch(e) { return; }
  try { v.innerHTML=_html; } catch(e) {}
}


const GOLDEN = {
 '열차화재':[['즉시','비상정차와 안내방송, 화재 위치 확인'],['1분 안','관제 보고와 대피 방향 협의'],['5분 안','승객 대피 유도, 노약자 협조 요청'],['이후','방호와 현장 상황 보고, 구원·복구 협의']],
 '사상사고':[['즉시','비상정차, 안내방송'],['1분 안','장소와 사상자 상태 관제 보고'],['5분 안','방호용품·무전기 휴대 현장 확인, 반대선 운행 중단 확인'],['이후','경상은 최근 역 인계, 중상은 119 구호와 감시자 배치 협의']],
 '정전·103선 쇼트':[['즉시','안내방송, 메가폰 준비'],['1분 안','관제 보고와 대피 협의'],['5분 안','승객 대피 또는 안전한 객실 이동 안내'],['이후','복귀 안 되면 구원 준비, 축전지 전압 보전']],
 '탈선·충돌':[['즉시','비상정차, 안내방송'],['1분 안','관제 보고, 반대선 운행 중단 확인'],['5분 안','고객 유도대피와 방호'],['이후','현장 상황 보고와 복구 협의']],
 '차량고장 정차':[['즉시','안내방송 먼저'],['1분 안','관제 보고, 고장 표시와 TIDK 확인'],['5분 안','고장 단위 확인 후 처치, 안 되면 후부 운전실 시도'],['이후','재기동 시도, 안 되면 구원 요청']],
};
let goldenType='차량고장 정차', goldenStart=null, goldenTimer=null, goldenChecked=[];
function _goldenKey(){ const k=(typeof goldenType==='string')?goldenType.trim():''; return Object.prototype.hasOwnProperty.call(GOLDEN,k)?k:'차량고장 정차'; } /* 261220-2326C 공백·깨진 상황명이 빈 화면 방지 */
function _goldenClean(n){ return Array.isArray(goldenChecked)?[...new Set(goldenChecked.map(i=>(typeof i==='string'&&/^\d+$/.test(i.trim()))?Number(i.trim()):i).filter(i=>Number.isInteger(i)&&i>=0&&i<n))]:[]; } /* 261221-1726C */ /* 261221-0055C 문자열 체크 번호도 완료 표시 유지, 공식원문 무변경 */
function renderGolden(){
  const v=_courseView(); if(!v) return; /* 261220-1929C */
  goldenType=_goldenKey();
  const items=Array.isArray(GOLDEN[goldenType])?GOLDEN[goldenType]:[];
  goldenChecked=_goldenClean(items.length);
  let _html;
  try { _html=`<button class="back" onclick="go('home')">← 홈</button>
  <div class="hint">⏱ 비상 상황에서는 <b>선 보고 후 조치, 안내방송 먼저</b>가 원칙입니다. 상황을 고르고 시작을 누르면 타이머와 함께 순서가 나옵니다. 연습용으로도 쓸 수 있어요.</div>
  <div class="chips">${Object.keys(GOLDEN).map(k=>`<button class="chip ${goldenType===k?'on':''}" onclick="goldenType='${k}';goldenChecked=[];goldenStart=null;if(goldenTimer)clearInterval(goldenTimer);goldenTimer=null;renderGolden()" /* 261220-2320C 상황 바꾸면 타이머 초기화 */>${k}</button>`).join('')}</div>
  <div class="golden-clock" id="goldenClock">00:00</div>
  <button class="done-btn" id="goldenBtn" onclick="toggleGolden()">${goldenStart?'멈추고 초기화':'골든타임 시작'}</button>
  <div style="height:14px"></div>
  ${items.map((it,i)=>`<button class="check-item ${goldenChecked.includes(i)?'done':''}" onclick="toggleCheck(${i})"><span class="box">${goldenChecked.includes(i)?'✓':''}</span><span><span class="when">${_courseEsc(it[0])}</span><br><span class="ctext">${_courseEsc(it[1])}</span></span></button>`).join('')}
  <button class="done-btn" onclick="go('cast')">안내방송 문안 보기</button>`;
  } catch(e) { return; }
  try { v.innerHTML=_html; } catch(e) {}
  if(goldenStart) { try { tickGolden(); } catch(e) {} }
}
function toggleCheck(i){ goldenType=_goldenKey(); const _items=Array.isArray(GOLDEN[goldenType])?GOLDEN[goldenType]:[]; if(!Number.isInteger(i)||i<0||i>=_items.length) return; goldenChecked=_goldenClean(_items.length); /* 261220-2326C */ const k=goldenChecked.indexOf(i); if(k>=0) goldenChecked.splice(k,1); else goldenChecked.push(i); try { renderGolden(); } catch(e) {} }
function toggleGolden(){
  if(goldenStart){ goldenStart=null; goldenChecked=[]; try { if(goldenTimer) clearInterval(goldenTimer); } catch(e) {} goldenTimer=null; try { renderGolden(); } catch(e) {} return; }
  goldenStart=Date.now(); goldenChecked=[];
  try { if(goldenTimer) clearInterval(goldenTimer); } catch(e) {}
  goldenTimer=null;
  try { goldenTimer=setInterval(tickGolden,500); } catch(e) { goldenTimer=null; }
  try { renderGolden(); } catch(e) {}
}
function tickGolden(){
  if(typeof document==='undefined'||!document||typeof document.getElementById!=='function') return;
  let el=null; try{ el=document.getElementById('goldenClock'); }catch(e){ return; }
  if(!el||!Number.isFinite(goldenStart)||!goldenStart) return;
  const sec=Math.max(0,Math.floor((Date.now()-goldenStart)/1000));
  try{ el.textContent=String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0'); }catch(e){}
  try{ if(el.classList&&typeof el.classList.toggle==='function') el.classList.toggle('over',sec>=60); }catch(e){}
  try{ const _vk=String(goldenStart); const _ds=(el.dataset&&typeof el.dataset==='object')?el.dataset:null; if(sec>=60&&typeof navigator!=='undefined'&&navigator&&typeof navigator.vibrate==='function'&&(_ds?_ds.gv!==_vk:sec===60)){ if(_ds)_ds.gv=_vk; navigator.vibrate(200); } }catch(e){} /* 261220-2255C 60초를 건너뛰어도 진동 한 번은 울리게 */
}


