/* ==== 키링1-2 (261215-155): 면접 연결 ==== */
const INTERVIEW = {
  intro: '운전직 면접은 "무엇을 아는가"보다 "어떻게 행동하는가"를 묻습니다. 아래 답은 모두 이 앱의 매뉴얼(35일차)에서 나온 내용이라, 외운 말이 아니라 해 본 일로 말할 수 있습니다.',
  qa: [
    {q:'운전직이 하는 일을 한 문장으로 말해 보세요.',
     a:'열차를 안전하게, 정시에, 승객을 태우고 목적지까지 보내는 일입니다. 이상이 생기면 안내방송 → 관제 보고 → 조치 → 회송/구원 순서로 처리합니다. 선 보고 후 조치가 원칙입니다.'},
    {q:'가장 중요한 원칙이 무엇이라고 생각하나요?',
     a:'안전수칙이고, 그 안에서 "확인과 신속한 보고"입니다. 모든 처치의 뼈대는 안내방송 → 관제 보고 → TIDK·현상 확인 → NFB·스위치 조치 → 복귀 불능 시 회송/구원입니다.'},
    {q:'평소 자동운전인데 고장이 나면 어떻게 하나요?',
     a:'MCS(수동)로 전환해 직접 모는 것이 만능 열쇠입니다. 고장의 절반은 "MCS로 바꿔 안전하게 운행 또는 회송"으로 풀립니다. 제동은 2~3단으로 시작하고 정차 직전 제동통 압력을 낮춥니다.'},
    {q:'비상 상황이 나면 무엇을 먼저 하나요?',
     a:'골든타임 안에 순서대로 합니다. 예를 들어 열차화재는 발생 → 보고 → 초기진화·대피 → 관제 순이고, 선로 침수는 전방 일단정차·보고 뒤 레일면 기준으로 주의운전합니다. 인명 최우선, 최단시간 본선 개통입니다.'},
    {q:'차량을 공부할 때 어떻게 하나요?',
     a:'계통을 하나씩 잡고, 왜 배우는지 → 도식 → 확인 질문으로 익힙니다. 이 앱의 "원리·구조" 탭의 7단계 코스와 같은 순서입니다.'},
    {q:'입사 후 어떤 기관사가 되고 싶나요?',
     a:'매뉴얼의 기본기를 그대로 지키는 기관사입니다. 출무점호와 인수인계에서 시작해 지적확인환호를 습관으로 만들고, 모르는 것은 바로 관제에 보고합니다.'},
  ],
  cautions: [
    '가족이 회사에 있더라도 면접에서 가족 이름·직책을 꺼내지 않습니다. "아는 사람이 있어서"처럼 들리지 않게, 본인이 알고 준비한 것으로 말합니다.',
    '회사 안 이야기(특정 사람·내부 사정)는 꺼내지 않습니다. 질문이 나오면 매뉴얼과 본인 경험으로 답합니다.',
    '모르는 것은 안다고 하지 않고, "확인해서 보고하겠습니다"라고 말합니다.',
  ],
};
function _lkEl(id){try{return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null;}catch(e){return null;}} // 261220-2026C
function _lkEsc(x){try{ if(typeof x==="number"&&isFinite(x)) x=String(x); if(typeof x!=="string") return ""; /* 261221-0320C 참값·배열 질문 둔갑 방지, 공식원문·잠금 무변경 */ return (typeof esc==="function")?esc(x):x;}catch(e){return "";}}
function renderInterview(){
  const v = _lkEl('view');
  if(!v) return; // 261220-1917C
  const _qaList=Array.isArray(INTERVIEW.qa)?INTERVIEW.qa:[];
  const qa = _qaList.map(x=>{try{const o=(x&&typeof x==="object")?x:{};return `<div class="iv-card"><div class="iv-q">Q. ${_lkEsc(o.q)}</div><div class="iv-a">${_lkEsc(o.a)}</div></div>`;}catch(e){return '';}}).join('');
  const _caList=Array.isArray(INTERVIEW.cautions)?INTERVIEW.cautions:[];
  const ca = _caList.map(c=>{try{return `<div class="iv-warn">⚠️ ${_lkEsc(c)}</div>`;}catch(e){return '';}}).join('');
  try { v.innerHTML = `<div class="hint">${_lkEsc(INTERVIEW.intro)}</div>
    <div class="iv-sec">직무 이해 · 말하는 법</div>${qa}
    <div class="iv-sec">주의</div>${ca}
    <div class="hint">면접에서 바로 말할 수 있게, 이 답들은 "원리·구조"·"고장 찾기"·"비상 대응" 탭의 실제 카드와 같은 내용입니다.</div>`; } catch(e) {} /* 261220-2129C */
}

/* ==== 키링1-2 (261215-155): 잠금 화면 ==== */
/* 비밀 값은 이 기기에만 저장합니다(localStorage). 서버로 보내지 않고 기록에도 남기지 않습니다. */
let LOCK_MODE = null;   // 'set' | 'verify' | 'off'
function pinGet(){ try{ return (typeof store==="function") ? String(store('pin') || '') : ''; }catch(e){ return ''; } } // 261220-1917C
function _lkText(id,txt){ const e=_lkEl(id); try{ if(e) e.textContent=txt; }catch(err){} }
function _lkShow(on){ const e=_lkEl('lockLayer'); try{ if(e&&e.classList){ if(on)e.classList.add('on'); else e.classList.remove('on'); } }catch(err){} }
function _lkVal(e){ try{ return String(e&&e.value!=null?e.value:''); }catch(err){ return ''; } }
function _lkClearFocus(e){ try{ if(e)e.value=''; }catch(err){} try{ if(e&&typeof e.focus==="function")e.focus(); }catch(err){} }
function _lkStore(v){ try{ if(typeof store!=="function")return false; store('pin',v); return true; }catch(err){ return false; } }
function openLockSettings(){
  if(pinGet()){
    LOCK_MODE = 'off';
    _lkText('lockTitle','🔒 잠금');
    _lkText('lockDesc','지금 비밀번호를 입력하면 잠금을 바꿀 수 있어요');
    _lkText('lockOpt','닫기');
  } else {
    LOCK_MODE = 'set';
    _lkText('lockTitle','🔒 잠금 설정');
    _lkText('lockDesc','새 비밀번호를 입력해 주세요 (기기에만 저장돼요)');
    _lkText('lockOpt','취소');
  }
  const _in=_lkEl('lockIn');
  _lkText('lockMsg','');
  _lkShow(true);
  _lkClearFocus(_in);
}
function lockCancel(){
  _lkShow(false);
  LOCK_MODE = null;
}
function lockSubmit(){
  const _in=_lkEl('lockIn'); if(!_in) return; // 261220-1917C
  const _val=_lkVal(_in);
  if(LOCK_MODE === 'verify'){
    if(_val === pinGet()){
      _lkShow(false);
    } else {
      _lkText('lockMsg','비밀번호가 달라요');
    }
    return;
  }
  if(LOCK_MODE === 'set'){
    const v = _val.trim();
    if(v.length < 4){ _lkText('lockMsg','4자리 이상으로 정해 주세요'); return; }
    if(!_lkStore(v)){ _lkText('lockMsg','저장하지 못했어요'); return; }
    LOCK_MODE = null;
    _lkShow(false);
    return;
  }
  if(LOCK_MODE === 'off'){
    if(_val === pinGet()){
      if(!_lkStore('')){ _lkText('lockMsg','저장하지 못했어요'); return; }
      LOCK_MODE = null;
      _lkShow(false);
    } else {
      _lkText('lockMsg','비밀번호가 달라요');
    }
  }
}
function lockAtStart(){
  if(pinGet()){
    LOCK_MODE = 'verify';
    _lkText('lockTitle','🔒 잠금');
    _lkText('lockDesc','비밀번호를 입력해 주세요');
    _lkText('lockOpt','나가기');
    _lkShow(true);
    const _in=_lkEl('lockIn'); try{ if(_in&&typeof _in.focus==="function")_in.focus(); }catch(e){}
  }
}
(function(){ const _b=_lkEl('lockBtn'); try{ if(_b)_b.textContent='열기'; }catch(e){} const _i=_lkEl('lockIn'); try{ if(_i&&typeof _i.addEventListener==="function")_i.addEventListener('keydown', e=>{ try{ if(e&&e.key==='Enter') lockSubmit(); }catch(err){} }); }catch(e){} })(); // 261220-1917C
try{ lockAtStart(); }catch(e){}
/* 261220-1917C */
