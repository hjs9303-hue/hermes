const SYMPTOMS = [
  ['🚫 안 움직여요', /역행|추진|VVVF|PAN|103선|저전압|비상제동/],
  ['🚪 문이 안 열리거나 안 닫혀요', /출입문|PSD/],
  ['🛑 제동이 안 풀려요', /제동|주차제동|BRK/],
  ['💡 불이 꺼지거나 냉난방이 죽었어요', /SIV|냉방|냉난방|103선|저전압/],
  ['📟 화면 경고·신호 이상', /ATC|ATO|ATP|발리스|TIDK|PIE|PWM/],
  ['💨 공기압이 떨어져요', /CM|ACM|MR|공기/],
  ['📢 방송·인터폰이 안 돼요', /방송|인터폰/],
  ['🆘 구원이 필요해요', /구원/],
];
function _quizEl(id){try{return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null;}catch(e){return null;}} /* 261220-2032C */
function _quizEsc(x){try{if(typeof x==="number"&&isFinite(x))x=String(x); if(typeof x!=="string")return ""; /* 261220-2319C 참값 문제글자 표시 방지 */ return (typeof esc==="function")?esc(x):x;}catch(e){return "";}}
function _quizStore(k){try{return (typeof store==="function")?store(k):null;}catch(e){return null;}} /* 261220-2102C */
function _quizData(k){try{return (typeof DATA!=="undefined"&&DATA&&Array.isArray(DATA[k]))?DATA[k]:[];}catch(e){return [];}}
function renderSymptom(){ try{ _renderSymptomInner(); }catch(e){} }
function _renderSymptomInner(){
  const v=_quizEl('view'); if(!v) return; let _sym='';try{const _rawSym=(typeof symCat!=="undefined")?symCat:''; _sym=(typeof _rawSym==='string'&&/^\d+$/.test(_rawSym.trim()))?String(Number(_rawSym.trim())): /* 261221-0635B 앞자리 0 분류번호도 선택 표시, 공식원문 무변경 */((typeof _rawSym==='number'&&Number.isInteger(_rawSym)&&_rawSym>=0)?String(_rawSym):'');}catch(e){} /* 261220-2319C 참값 증상분류 1번으로 열림 방지 */
  let h=`<button class="back" onclick="go('home')">← 홈</button>
    <div class="hint">🩺 지금 보이는 증상을 고르세요. 관련 고장 카드와 원문으로 바로 이어집니다. 조치 전에 안내방송과 관제 보고가 먼저인 경우가 많습니다.</div>
    <div class="chips">`+SYMPTOMS.map(([label],i)=>`<button class="chip ${_sym===String(i)?'on':''}" onclick="symCat='${i}';renderSymptom()">${label}</button>`).join('')+`</div>`;
  if(_sym!==''&&SYMPTOMS[+_sym]){
    const [label,re]=SYMPTOMS[+_sym];
    const items=_quizData('fault_cards').filter(f=>{try{return f&&typeof f.system==='string'&&typeof f.symptom==='string'&&typeof f.action==='string'&&re.test(f.system+' '+f.symptom);}catch(e){return false;}});
    h+=`<div class="sec-title">${label} · 관련 카드 ${items.length}</div>`+items.map(f=>{try{return (typeof faultCardHtml==="function")?faultCardHtml(f):'';}catch(e){return '';}}).join(''); /* 261220-2032C */
  }
  v.innerHTML=h;
}
function shuffle(a){ try{return (Array.isArray(a)?a:[]).map(x=>[Math.random(),x]).sort((x,y)=>x[0]-y[0]).map(x=>x[1]);}catch(e){return Array.isArray(a)?a.slice():[];} } // 261220-2102C
function _quizArr(k){ return _quizData(k); }
function _quizUniqWrong(vals,ans){ const seen=new Set([typeof ans==="string"?ans.trim():ans]); const out=[]; (Array.isArray(vals)?vals:[]).forEach(v=>{ if(typeof v==="string"){ const k=v.trim(); if(k&&!seen.has(k)){ seen.add(k); out.push(v); } } }); return out; } // 261221-0205C 공백만 다른 정답·보기 중복 방지, 공식원문 무변경
// 261220-1758C: 깨진 저장기록·빈 문제 방어
function safeWrong(){ const w=_quizStore('wrong'); return Array.isArray(w)?w.map(x=>{try{ if(!x||typeof x.q!=='string'||!x.q.trim()||!Array.isArray(x.opts)||typeof x.ans!=='string') return null; const opts=[...new Set(x.opts.filter(o=>typeof o==='string').map(o=>o.trim()).filter(Boolean))]; const ans=x.ans.trim(); if(opts.length<2||!opts.includes(ans)) return null; return {...x,q:x.q.trim(),opts:opts,ans:ans}; }catch(e){return null;}}).filter(Boolean):[]; } /* 261221-1248C 공백만 다른 보기 중복·정답 공백 어긋남 방지, 공식원문 무변경 */ /* 261220-2319C 중복 보기가 둘 다 정답 표시 방지 */ /* 261220-2252C 정답이 보기에 없는 틀린문제 다시풀기 깨짐 방지 */
function safeLast(){ try{const l=_quizStore('quiz'); const _n=function(v){ if(typeof v==='number'&&isFinite(v))return v; if(typeof v!=='string')return NaN; const s=v.trim(); return /^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$/.test(s)?Number(s.replace(/,/g,'')):NaN; }; /* 261221-1515C 16진·지수 표기 지난 점수 방지, 공식원문 무변경 */ /* 261221-1314C 문자열 점수·문항수도 지난 기록 유지, 참값·배열 제외, 공식원문 무변경 */ if(!l||typeof l!=='object'||Array.isArray(l))return null; const _score=_n(l.score),_total=_n(l.total); if(!Number.isFinite(_score)||!Number.isFinite(_total)||_total<=0)return null; const total=Math.floor(_total); if(total<=0)return null; return {score:Math.max(0,Math.min(total,Math.floor(_score))),total:total,at:l.at};}catch(e){return null;} } /* 261220-2319C 지난 점수 99/5 표시 방지 */
function makeQuiz(){
  const qs=[];
  shuffle(_quizArr('glossary').filter(g=>{try{return g&&typeof g.term==='string'&&g.term.trim()&&typeof g.easy==='string'&&g.easy.trim()&&typeof g.full==='string'&&g.full.trim();}catch(e){return false;}})) /* 261220-2351C 빈 용어·빈 뜻 문제 방지 */ /* 261220-2335C full 없으면 문제에 undefined 찍힘 방지 */.slice(0,5).forEach(g=>{
    try{
    const wrong=_quizUniqWrong(shuffle(_quizArr('glossary').filter(x=>{try{return x&&x.term!==g.term&&typeof x.easy==='string'&&x.easy.trim();}catch(e){return false;}})).map(x=>x.easy),g.easy).slice(0,3); // 261220-2230C
    qs.push({q:`${g.term} (${g.full})의 뜻으로 맞는 것은?`,opts:shuffle([g.easy,...wrong]),ans:g.easy,why:g.term+' · '+g.full});
    }catch(e){}
  });
  shuffle(_quizArr('fault_cards').filter(f=>{try{return f&&typeof f.system==='string'&&f.system.trim()&&typeof f.symptom==='string'&&f.symptom.trim()&&typeof f.action==='string'&&f.action.trim();}catch(e){return false;}})).slice(0,5).forEach(f=>{
    try{
    const wrong=_quizUniqWrong(shuffle(_quizArr('fault_cards').filter(x=>{try{return x!==f&&x&&typeof x.action==='string'&&x.action.trim();}catch(e){return false;}})).map(x=>x.action.slice(0,80)),f.action.slice(0,80)).slice(0,3); // 261220-2230C
    qs.push({q:`${f.system} · ${f.symptom}일 때 조치로 맞는 것은?`,opts:shuffle([f.action.slice(0,80),...wrong]),ans:f.action.slice(0,80),why:f.action});
    }catch(e){}
  });
  return shuffle(qs); // sync dispatch isolated
  return shuffle(qs);
}
function renderQuiz(){ try{ _renderQuizInner(); }catch(e){} }
function _renderQuizInner(){
  const v=_quizEl('view'); if(!v) return; /* 261220-1942C */
  if(typeof quiz==="undefined"||!quiz||typeof quiz!=="object"){
    const last=safeLast(); const wrongs=safeWrong();
    v.innerHTML=`<button class="back" onclick="go('home')">← 홈</button>
      <div class="hint">✏️ 용어 5문제, 고장 상황 5문제로 10문제를 냅니다. 틀린 문제는 저장돼서 다시 풀 수 있어요.${last?` 지난 점수는 ${last.score}/${last.total}이었어요.`:''}</div>
      <button class="done-btn" onclick="quiz={qs:makeQuiz(),i:0,score:0,wrong:[],picked:null};renderQuiz()">퀴즈 시작</button>
      ${wrongs.length?`<button class="done-btn" style="margin-top:10px" onclick="quiz={qs:safeWrong().map(w=>({...w,opts:shuffle(w.opts)})),i:0,score:0,wrong:[],picked:null};renderQuiz()">틀린 문제만 다시 풀기 ${wrongs.length}문제</button>`:''}`;
    return;
  }
  quiz.wrong=Array.isArray(quiz.wrong)?quiz.wrong.filter(w=>w&&typeof w==="object"&&!Array.isArray(w)):[]; if(!Number.isFinite(quiz.score)) quiz.score=0; if(!Number.isFinite(quiz.i)||quiz.i<0) quiz.i=0; if(quiz.picked!==null&&(!Number.isInteger(quiz.picked)||quiz.picked<0)) quiz.picked=null; /* 261220-2319C 참값 선택표시 방지 */ /* 261220-1942C */
  quiz.i=Math.floor(quiz.i); /* 261220-2343C 소수 번호로 빈 화면에 갇힘 방지 */
  if(!Array.isArray(quiz.qs)||!quiz.qs.length){ quiz=null; v.innerHTML=`<button class="back" onclick="go('home')">← 홈</button><div class="empty">낼 문제가 아직 없어요. 자료가 준비되면 다시 시도해 주세요.</div>`; return; }
  quiz.score=Math.max(0,Math.min(quiz.qs.length,Math.floor(quiz.score))); /* 261220-2343C 점수가 문제 수를 넘지 않게 */
  if(quiz.i>=quiz.qs.length){
    if(typeof store==="function"){try{store('quiz',{score:quiz.score,total:quiz.qs.length,at:Date.now()}); store('wrong',quiz.wrong);}catch(e){}} /* 261220-1942C */
    v.innerHTML=`<button class="back" onclick="go('home')">← 홈</button>
      <div class="prog"><b>점수 ${quiz.score}/${quiz.qs.length}</b>
      <div class="prog-bar"><div class="prog-fill" style="width:${Math.max(0,Math.min(100,quiz.score/quiz.qs.length*100))}%"></div></div>
      <div style="font-size:13px;color:var(--muted)">${quiz.score>=8?'잘 외웠어요. 틀린 것만 다시 보면 됩니다.':quiz.score>=5?'절반은 잡았어요. 틀린 문제를 복습해 보세요.':'처음엔 다 그래요. 틀린 문제부터 다시 보세요.'}</div></div>
      ${quiz.wrong.length?`<div class="sec-title">틀린 문제 ${quiz.wrong.length}</div>`+quiz.wrong.map(w=>`<div class="f-item"><div class="f-act"><b>${_quizEsc(w.q)}</b><br>정답: ${_quizEsc(w.ans)}<br><span style="color:var(--muted)">${_quizEsc(w.why)}</span></div></div>`).join(''):''}
      <button class="done-btn" onclick="quiz={qs:makeQuiz(),i:0,score:0,wrong:[],picked:null};renderQuiz()">새 문제로 다시</button>`;
    return;
  }
  const cur=quiz.qs[quiz.i];
  if(!cur||typeof cur!=="object"||!Array.isArray(cur.opts)){ v.innerHTML=`<button class="back" onclick="quiz=null;go('home')">← 홈</button><div class="empty">낼 문제가 아직 없어요. 자료가 준비되면 다시 시도해 주세요.</div>`; return; } /* 261220-1942C */
  v.innerHTML=`<button class="back" onclick="quiz=null;go('home')">← 홈</button>
    <div class="sec-title">복습 퀴즈 ${quiz.i+1}/${quiz.qs.length} · 맞힌 ${quiz.score}</div>
    <div class="teach"><div class="teach-body" style="font-weight:800;color:var(--ink)">${_quizEsc(cur.q)}</div></div>
    ${(()=>{const _seen=new Set();return cur.opts.map((o,idx)=>({o,idx})).filter(x=>{if(typeof x.o!=="string")return false;const k=x.o.trim();if(!k||_seen.has(k))return false;_seen.add(k);return true;});})().map(({o,idx})=>{ /* 261221-1351C 보기 공백·중복·참값 빈 버튼 방지, 원래 번호 유지, 공식원문 무변경 */
      let cls='quiz-opt';
      if(quiz.picked!==null){ if(typeof o==="string"&&typeof cur.ans==="string"&&o.trim()===cur.ans.trim()) cls+=' right'; else if(idx===quiz.picked) cls+=' wrong'; } /* 261221-0447C 정답 공백 있어도 맞음 표시, 공식원문 무변경 */
      return `<button class="${cls}" onclick="pickQuiz(${idx})">${_quizEsc(o)}</button>`;
    }).join('')}
    ${quiz.picked!==null?`<div class="hint">${quiz.optsOk?'맞았어요.':'아쉬워요. 정답을 확인하세요.'} ${_quizEsc(cur.why)}</div>
    <button class="done-btn" onclick="quiz.i++;quiz.picked=null;renderQuiz()">${quiz.i+1>=quiz.qs.length?'결과 보기':'다음 문제'}</button>`:''}`;
}
function pickQuiz(idx){
  try{
  if(typeof quiz==="undefined"||!quiz||quiz.picked!==null||!Array.isArray(quiz.qs)||!Array.isArray(quiz.wrong)) return;
  const cur=quiz.qs[quiz.i]; if(!cur||!Array.isArray(cur.opts)) return;
  if(!Number.isInteger(idx)||idx<0||idx>=cur.opts.length) return; /* 261220-2319C 깨진 보기 번호가 오답 기록 방지 */
  quiz.picked=idx; quiz.optsOk=(typeof cur.opts[idx]==="string"&&typeof cur.ans==="string"&&cur.opts[idx].trim()===cur.ans.trim()); /* 261221-0447C */
  if(quiz.optsOk) quiz.score++; else quiz.wrong.push(cur);
  }catch(e){ return; }
  try{ renderQuiz(); }catch(e){} // 261220-2032C
}
function renderCast(){ try{ _renderCastInner(); }catch(e){} }
function _renderCastInner(){
  const v=_quizEl('view'); if(!v) return; /* 261220-1942C */
  const items=_quizData('broadcasts').filter(b=>{try{return b&&typeof b.title==='string'&&typeof b.text==='string';}catch(e){return false;}});
  v.innerHTML=`<button class="back" onclick="go('home')">← 홈</button>
    <div class="hint">📢 상황별 안내방송 문안 ${items.length}가지예요. 카드를 누르면 큰 글씨로 펼쳐지고, 복사하거나 읽어줄 수 있습니다.</div>`
    +(()=>{try{if(typeof window!=="undefined")window._castTexts=items.map(b=>b.text);}catch(e){}return items;})().map((b,i)=>`<div class="f-item lib-card" onclick="this.classList.toggle('open')">
      <div class="f-top"><span class="f-sys">방송</span><span class="f-sym">${_quizEsc(b.title)}</span></div>
      <div class="lib-prev">${_quizEsc(b.text)}</div>
      <div class="lib-full"><div class="big-cast">${_quizEsc(b.text)}</div>
      <div style="margin-top:12px"><button class="fm-link" onclick="event.stopPropagation();if(typeof copyText==='function')copyText((window._castTexts||[])[${i}]||'',this)">복사하기</button>
      <button class="fm-link" onclick="event.stopPropagation();if(typeof speak==='function')speak((window._castTexts||[])[${i}]||'')">🔊 읽어주기</button></div></div>
      <div class="lib-more">눌러서 큰 글씨로 펼치기·접기</div></div>`).join('');
}
/* 261220-1905C */