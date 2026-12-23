/* --- 원문 3948-4517행: 비상·고장·식사창·수면·연차·연간통계·교번표그림 --- */
/* ══════════ kr2: 도구 6종 ══════════ */
let EMG=null, FAULT=null;
/* 261220-1912D: 매뉴얼 자료·칸 모양이 깨져도 도구가 죽지 않게 */
function _sixObj(x){return (x&&typeof x==='object'&&!Array.isArray(x))?x:null;}
function _sixArr(x){return Array.isArray(x)?x:[];}
function _sixCards(x){return _sixArr(x).filter(c=>_sixObj(c));}
/* 261220-S2023D: 식사·수면 숫자는 범위 안일 때만, 깨지면 --:--로 그린다 */
function _sixStr(x){return typeof x==='string'?x:'';}
/* 261221-S1165A: 빈값·불리언·배열은 숫자로 바꾸지 않는다 */
function _sixRawNum(x){if(typeof x==='number')return x;if(typeof x!=='string')return NaN;const s=x.trim();return /^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)?Number(s):NaN;}
function _sixNum(x){const n=_sixRawNum(x);return isFinite(n)?Math.max(0,Math.min(1440,Math.round(n))):0;}
function _sixHm(m){const n=_sixRawNum(m);if(!isFinite(n))return '--:--';const r=((Math.round(n)%1440)+1440)%1440;return String(Math.floor(r/60)).padStart(2,'0')+':'+String(r%60).padStart(2,'0');}

async function loadManual(){
  if(EMG&&FAULT)return;
  try{
    const r=await fetch('/work-app/data.json',{cache:'no-cache'});
    const j=await r.json();
    EMG=_sixCards(_sixObj(j)?j.emergency_cards:null);
    FAULT=_sixCards(_sixObj(j)?j.fault_cards:null);
  }catch(e){EMG=[];FAULT=[];}
}

/* ── 비상 퀵카드 ── */
function renderEmg(){
  const g=document.getElementById('emgGrid'); if(!g)return;
  if(EMG===null){g.innerHTML='<div class="hint">불러오는 중…</div>';return;}
  EMG=_sixCards(EMG);
  if(!EMG.length){g.innerHTML='<div class="hint">매뉴얼을 불러오지 못했어요.</div>';return;}
  g.innerHTML=EMG.map((c,i)=>'<button class="ec" data-i="'+i+'"><b>'+esc(c.type||'비상')+'</b>'
    +'<span>'+(c.day?'35일차 '+c.day+'일':'')+'</span></button>').join('');
  g.querySelectorAll('.ec').forEach(b=>{
    b.onclick=()=>{
      const _iv=b.dataset.i; /* 261221-1951A 비상카드·연차일수 버튼값 빈값·지수·16진이면 첫 카드·0일 방지 */
      const c=(typeof _iv==='string'&&/^\d+$/.test(_iv.trim()))?_sixCards(EMG)[Number(_iv.trim())]:null;if(!c)return;
      const body=document.getElementById('emgBody');if(!body)return;
      if(body.style.display!=='none'&&body.dataset.i===b.dataset.i){
        body.style.display='none';body.dataset.i='';return;
      }
      body.dataset.i=b.dataset.i;
      body.style.display='block';
      body.innerHTML='<b>'+esc(c.type||'비상')+'</b>\n\n'+esc(c.flow||'');
    };
  });
}

/* ── 고장 조치 ── */
let fSys=null;
function renderFaultSys(){
  const box=document.getElementById('faultSys'); if(!box)return;
  if(FAULT===null)return;
  FAULT=_sixCards(FAULT);
  const sysList=[...new Set(FAULT.map(f=>f.system).filter(x=>typeof x==='string'&&x))];
  box.innerHTML='<button class="chip'+(fSys===null?' on':'')+'" data-s="">전체</button>'
    +sysList.map(x=>'<button class="chip'+(fSys===x?' on':'')+'" data-s="'+esc(x)+'">'+esc(x)+'</button>').join('');
  box.querySelectorAll('.chip').forEach(b=>{
    b.onclick=()=>{const _s=b.dataset.s||null; if(_s!==null&&sysList.indexOf(_s)<0)return; /* 261221-2115A 목록에 없는 계통이면 고장 목록 비어 보임 방지 */ fSys=_s;renderFaultSys();renderFaultList();};
  });
}
function renderFaultList(){
  const box=document.getElementById('faultList'); if(!box)return;
  const cnt=document.getElementById('faultCnt');
  if(FAULT===null){box.innerHTML='<div class="hint">불러오는 중…</div>';return;}
  FAULT=_sixCards(FAULT);
  const qEl=document.getElementById('faultQ');
  const q=String(qEl?qEl.value||'':'').trim().toLowerCase();
  let list=FAULT.slice();
  if(fSys)list=list.filter(f=>f.system===fSys);
  if(q)list=list.filter(f=>((f.system||'')+(f.symptom||'')+(f.action||'')).toLowerCase().includes(q));
  if(cnt)cnt.textContent='('+list.length+'/'+FAULT.length+')';
  if(!list.length){box.innerHTML='<div class="hint">찾는 고장이 없어요. 검색어를 줄여 보세요.</div>';return;}
  box.innerHTML=list.map(f=>'<div class="fcard">'
    +'<div class="fs">'+esc(f.system||'')+(f.day?' · '+f.day+'일차':'')+'</div>'
    +'<div class="fy">'+esc(f.symptom||'')+'</div>'
    +'<div class="fa">'+esc(f.action||'')+'</div></div>').join('');
}

/* ── 비는 시간 식사·휴식 창 (261216-252: 출근→첫 승차, 하차→다음 승차, 마지막 하차→퇴근) ── */
function mealWindows(dt){
  if(!dt||!isFinite(dt.getTime()))return null;
  const e=_sixObj(entry(dt))||{t:'off'};
  let num=null;
  if(e.t==='day'||e.t==='night')num=e.n;
  else if(e.t==='rest'&&e.prevNight)num=e.prevNight;
  if(!num)return null;
  const mi=t=>{const p=String(t||'').split(':').map(Number);return p[0]*60+(p[1]||0);};
  const base=mi((_sixObj(typeof ST!=='undefined'?ST:null)?ST[String(num)]:null)||'00:00');
  const legs=_sixArr((typeof diaLegsNorm==='function')?diaLegsNorm(dt,e):null).filter(l=>_sixObj(l)&&isFinite(_sixRawNum(l.off)));
  const out=[];
  const push=(fromOff,toOff,place,kind)=>{
    const min=Math.round(toOff-fromOff);
    if(min>=10)out.push({from:base+fromOff,to:base+toOff,min:min,place:place||'',kind:kind});
  };
  if(legs&&legs.length){
    const groups=[];let cur=null;
    legs.forEach(l=>{if(l.board||!cur){cur=[];groups.push(cur);}cur.push(l);});
    push(0,groups[0][0].off,diaStnName(groups[0][0].from),'출근 뒤');
    for(let i=0;i<groups.length-1;i++){
      const last=groups[i][groups[i].length-1];
      const endOff=last.off+(last.end-last.start+1440)%1440;
      push(endOff,groups[i+1][0].off,diaStnName(diaWaitPlace(last.to,groups[i+1][0].from)),diaIsGyodae(last.to)?'하차 뒤':'회차 뒤');
    }
    const lastG=groups[groups.length-1],last=lastG[lastG.length-1];
    const lastEnd=last.off+(last.end-last.start+1440)%1440;
    const dtm=(typeof diaTimes==='function')?diaTimes(e):null;
    if(dtm&&dtm.e){
      let endOff=mi(dtm.e)-base;if(endOff<lastEnd)endOff+=1440;
      push(lastEnd,endOff,diaStnName(last.to),'퇴근 전');
    }
  }else{
    const off=S.office;
    const tr=(_sixObj(typeof DATA!=='undefined'?DATA:null)&&_sixObj(DATA.tr)&&_sixObj(DATA.tr[off]))||null;if(!tr)return null;
    const dk=dayKindFor(dt)==='토요일'?'토요일':dayKindFor(dt)==='공휴일'?'공휴일':'평일';
    const rows=_sixArr(_sixObj(tr[dk])?tr[dk][String(num)]:null).filter(r=>Array.isArray(r));
    if(!rows.length)return null;
    const boards=rows.map(r=>mi(r[1])).sort((a,b)=>a-b)
      .map(m=>{let o=m-base;if(o<-360)o+=1440;return o;}).sort((a,b)=>a-b);
    push(0,boards[0],stnLabel(off==='hopo'?'hopo':'gwangan'),'출근 뒤');
    for(let i=0;i<boards.length-1;i++)push(boards[i],boards[i+1],'','승차 사이(하차 자료 없음)');
  }
  out.sort((a,b)=>a.from-b.from);
  return {rows:out};
}
function mealLabel(r,isNight){
  r=_sixObj(r)||{min:0,to:0};
  const min=_sixNum(r.min);
  if(min>=240)return isNight?{cls:'',txt:'취침·대기'}:{cls:'good',txt:'긴 대기 · 식사 충분'};
  if(min>=70)return {cls:'good',txt:'식사 충분'};
  if(min>=45)return {cls:'good',txt:'식사 가능'};
  if(min>=30)return {cls:'warn',txt:'식사 촉박'};
  if(min>=25)return {cls:'warn',txt:'식사 촉박'};
  return {cls:'bad',txt:'식사 불가능'};
}
function renderMeal(dt){
  const box=document.getElementById('mealBox');if(!box)return;
  const w=mealWindows(dt);
  if(!w){box.innerHTML='';return;}
  const f=_sixHm;
  w.rows=_sixArr(w.rows).filter(r=>_sixObj(r));
  if(!w.rows.length){
    box.innerHTML='<div class="hint">10분 이상 비는 시간이 없어요.</div>';
    return;
  }
  box.innerHTML='<div class="meal">'+w.rows.map(r=>{
    const _et=(_sixObj(entry(dt))||{}).t; const L=mealLabel(r,_et==='night'||_et==='rest');
    return '<div class="mrow'+(L.cls?' '+L.cls:'')+'">'
      +'<span class="mt">'+f(r.from)+'~'+f(r.to)+'</span>'
      +'<span class="md">'+esc((_sixStr(r.place)?_sixStr(r.place)+' · ':'')+_sixStr(r.kind))+'</span>'
      +'<span class="mn">'+_sixNum(r.min)+'분 · '+L.txt+'</span></div>';
  }).join('')+'</div>';
}

/* ── 야간 전 수면 계획 ── */
function renderSleep(dt){
  const box=document.getElementById('sleepBox'); if(!box)return;
  const e=_sixObj(entry(dt))||{t:'off'};
  if(e.t!=='night'){box.innerHTML='';return;}
  const _n=Number(e.n); if(!Number.isInteger(_n)||_n<1||_n>99){box.innerHTML='';return;}
  const st=_sixObj(typeof ST!=='undefined'?ST:null)?ST[String(_n)]:null;
  const _m=/^(\d{1,2}):([0-5]\d)$/.exec(typeof st==='string'?st:'');
  if(!_m||Number(_m[1])>23){box.innerHTML='';return;}
  const [sh,sm]=[Number(_m[1]),Number(_m[2])];
  const start=sh*60+sm;
  // 261216-269 야간 기상은 출근 1시간 전 → 그 7시간 전 취침
  const wake=start-60;
  const bed=wake-7*60;
  const f=_sixHm;
  box.innerHTML='<div class="sleepbox">'
    +'<b>'+String(_n).padStart(2,'0')+'DIA 야간</b> · 출근 <b>'+_sixHm(start)+'</b><br>'
    +'· 취침 <b>'+f(bed)+'</b> (7시간 수면 기준)<br>'
    +'· 기상 <b>'+f(wake)+'</b> (출근 1시간 전)<br>'
    +'· 출발 <b>'+f(start-40)+'</b> (집에서 40분 여유)<br>'
    +'<span style="font-size:11.5px">밤새 근무하니 낮잠 20~30분을 더하면 좋아요.</span></div>';
}

/* ── 연차 시뮬레이터 (보상·촉진·연차) ──
   규칙(지우님 2026-12-15 확인):
   · 보상휴가 = 6개/년, 매해 3월~다음 해 2월 사용
   · 촉진휴가 = 6개, 연차 = 6개, 둘 다 1월~12월 사용
   · 연차는 안 쓰면 수당으로 지급, 촉진은 소멸
   · 야간·비번은 휴가 1일로 하루를 뺀다
   · S·S 근무에서 야간 배정은 이틀 전 주1에 운용이 정한다.
     그 S에 휴가를 내려면 주간·주간으로 처리돼 휴가 2일이 든다
     (보상 2개 또는 촉진 2개로도 가능)
*/
let lvN = 1, lvKind = 'promo';

const LV_KIND = {
  promo:  {name: '촉진', cls: 'promo',  limit: 6, period: '1~12월', lose: '안 쓰면 소멸'},
  annual: {name: '연차', cls: 'annual', limit: 6, period: '1~12월', lose: '안 쓰면 수당'},
  comp:   {name: '보상', cls: 'comp',   limit: 6, period: '3월~다음 해 2월', lose: '이월 없음'}
};

/* 그날 근무를 빼는 데 드는 휴가 일수 */
function leaveCost(dt) {
  const e = _sixObj(entry(dt)) || {t:'off'};
  if (e.t === 'standby') {
    // S 다음 날이 야간이면 주1에 배정되므로 주간·주간 2일 처리
    const nx = _sixObj(entry(addD(dt, 1))) || {t:'off'};
    if (nx.t === 'night') return { cost: 2, why: '다음 날 야간 배정이라 휴가 2개를 써야 해요' };
    return { cost: 1, why: 'S 근무 하루를 쉬는 거예요' };
  }
  if (e.t === 'day' || e.t === 'night' || e.t === 'rest') {
    return { cost: 1, why: ((_sixObj(typeof KIND!=='undefined'?KIND:null)&&KIND[e.t])||'근무') + ' 근무 하루를 쉬는 거예요' };
  }
  if (e.t === 'd1' || e.t === 'd2') return { cost: 1, why: '대기 근무 하루를 쉬는 거예요' };
  return { cost: 0, why: '원래 쉬는 날이라 휴가를 안 써도 돼요' };
}

function lvRange() {
  const el = document.getElementById('lvDate');
  const d = el ? el.value : '';
  if (!d) return null;
  const base = D(d);
  if (!isFinite(base.getTime())) return null;
  const n = Math.min(4, Math.max(1, Math.floor(Number(lvN)) || 1));
  const list = [];
  for (let i = 0; i < n; i++) list.push(addD(base, i));
  return { base, list };
}

function renderLeave() {
  const box = document.getElementById('lvResult');
  if (!box) return;
  const r = lvRange();
  if (!r) { box.innerHTML = '<div class="hint">날짜를 고르세요.</div>'; return; }

  // 휴가 일수 합계 + 근무별 근거
  let cost = 0;
  const rows = r.list.map(dt => {
    const c = leaveCost(dt);
    cost += c.cost;
    const wd = ['일','월','화','수','목','금','토'][dt.getDay()];
    return { dt, wd, ...c, badge: label(entry(dt), dt) };
  });

  // 연속 휴무 계산 (휴가 낸 날 + 앞뒤 원래 쉬는 날)
  const taken = new Set(r.list.map(d => key(d)));
  let s0 = r.base;
  for (let g = 0; g < 60; g++) {
    const p = addD(s0, -1), e = entry(p);
    if (taken.has(key(p)) || e.t === 'off' || e.t === 'd2' || e.t === 'rest') s0 = p;
    else break;
  }
  let e0 = r.list[r.list.length - 1];
  for (let g = 0; g < 60; g++) {
    const n = addD(e0, 1), e = entry(n);
    if (taken.has(key(n)) || e.t === 'off' || e.t === 'd2' || e.t === 'rest') e0 = n;
    else break;
  }
  const total = Math.round((e0 - s0) / 86400000) + 1;
  const restDays = total - lvN;
  const k = LV_KIND[lvKind];
  const f = d => String(d.getMonth() + 1).padStart(2, '0') + '/' + String(d.getDate()).padStart(2, '0');
  const wd = d => ['일','월','화','수','목','금','토'][d.getDay()];
  const over = cost > k.limit;

  const ex = cost === 0
    ? '예: ' + f(r.base) + '(' + wd(r.base) + ')은 원래 쉬는 날이라 휴가를 안 써도 돼요.'
    : '예: ' + f(r.base) + '(' + wd(r.base) + ')부터 ' + lvN + '일을 내면 ' + k.name + ' ' + cost + '개를 쓰고, '
      + f(s0) + '(' + wd(s0) + ')부터 ' + f(e0) + '(' + wd(e0) + ')까지 모두 ' + total + '일 연속으로 쉬어요.';
  box.innerHTML =
    '<div class="hint" style="margin-bottom:10px">' + ex + '</div>'
    + '<div class="lvsum">'
    + '<div class="lvbig">' + cost + '개<span>써요</span></div>'
    + '<div class="lvside"><b>' + k.name + '</b>는 1년에 ' + k.limit + '개까지예요. 이번에 ' + cost + '개를 써요.'
    + (over ? '<br><span class="lvwarn">가진 ' + k.limit + '개보다 많이 써야 해요</span>' : '')
    + '<br><span class="lvmuted">' + k.period + '에 써요 · ' + k.lose + '</span></div>'
    + '</div>'
    + '<div class="lvchain">'
    + '<div class="lvchainh"><b>모두 ' + total + '일 연속으로 쉬어요</b> '
    + '<span class="lvmuted">' + f(s0) + '(' + wd(s0) + ')부터 ' + f(e0) + '(' + wd(e0) + ')까지</span></div>'
    + '<div class="lvmuted">' + (restDays > 0
        ? '그중 앞뒤로 원래 쉬는 날이 ' + restDays + '일 붙어요'
        : '앞뒤로 붙는 쉬는 날은 없어요') + '</div>'
    + '</div>'
    + '<div class="lvcosts">'
    + rows.map(x => '<div class="lvrow"><span class="lvd">' + f(x.dt) + '(' + x.wd + ')</span>'
        + '<span class="lvb">' + (x.badge || '-') + '</span>'
        + '<span class="lvc' + (x.cost >= 2 ? ' two' : x.cost === 0 ? ' zero' : '') + '">'
        + (x.cost === 0 ? '안 써도 쉼' : '휴가 ' + x.cost + '개') + '</span></div>'
        + '<div class="lvwhy">' + x.why + '</div>').join('')
    + '</div>';
  renderLvPresets();
}

/* ── 261217-111: 자주 쓰는 휴가 조합 프리셋 ──
   기본으로 촉진 1일·연차 1일·연차 2일·보상 1일을 놓고, 지금 고른 조합을 저장해 둘 수 있다.
   저장한 조합은 S.lvPresets(폰 저장)에만 남고 백업 파일에도 들어간다. */
function lvPresetLabel(p){
  const k = LV_KIND[p && p.k] || LV_KIND.promo;
  const n = Number(p ? p.n : 1);
  return k.name + ' ' + (isFinite(n) && n > 0 ? n : 1) + '일';
}
function lvPresetUse(p){
  if (!p) return;
  lvKind = LV_KIND[p.k] ? p.k : 'promo';
  const n = Number(p.n);
  lvN = (n >= 1 && n <= 4) ? n : 1;
  const segK = document.getElementById('lvKind');
  if (segK) segK.querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.k === lvKind));
  const segN = document.getElementById('lvN');
  if (segN) segN.querySelectorAll('button').forEach(x => x.classList.toggle('on', +x.dataset.n === lvN));
  renderLeave();
  toast(lvPresetLabel(p) + ' 조합을 불러왔어요');
}
function renderLvPresets(){
  const box = document.getElementById('lvPresets');
  if (!box) return;
  const own = _sixCards(typeof lvPresets==='function'?lvPresets():null);
  const chip = (p, tag) => '<span class="lvpreset">'
    + '<button class="chip" data-lvp="' + tag + '">' + esc(lvPresetLabel(p)) + '</button>'
    + (tag.charAt(0) === 'o'
        ? '<button class="lvpx" data-lvpdel="' + tag.slice(1) + '" aria-label="' + esc(lvPresetLabel(p)) + ' 지우기">✕</button>'
        : '')
    + '</span>';
  box.innerHTML = _sixCards(typeof LV_PRESET_DEF!=='undefined'?LV_PRESET_DEF:null).map((p, i) => chip(p, 'd' + i)).join('')
    + own.map((p, i) => chip(p, 'o' + i)).join('');
  box.querySelectorAll('[data-lvp]').forEach(b => {
    b.onclick = () => {
      const tag = b.dataset.lvp || '';
      const _m = /^([do])(0|[1-9][0-9]*)$/.exec(tag); /* 261221-2000D·261221-1700E 깨진 조합 버튼값(빈값·16진 포함)은 첫 조합으로 열지 않는다 */
      if (!_m) return;
      const i = Number(_m[2]);
      const _list = _m[1] === 'o' ? own : _sixCards(typeof LV_PRESET_DEF!=='undefined'?LV_PRESET_DEF:null);
      if (i >= _list.length) return;
      lvPresetUse(_list[i]);
    };
  });
  box.querySelectorAll('[data-lvpdel]').forEach(b => {
    b.onclick = () => {
      const _dv = b.dataset.lvpdel;
      if (typeof _dv !== 'string' || !/^(0|[1-9][0-9]*)$/.test(_dv)) return; /* 261221-2000D·261221-1700E 깨진 삭제 버튼값(빈값·16진 포함)은 첫 조합을 지우지 않는다 */
      const i = Number(_dv);
      if (i >= own.length) return;
      lvPresetDel(i);
      renderLvPresets();
      try { renderRecentInfo(); } catch (e) {}
      toast('저장한 조합을 지웠어요');
    };
  });
  const note = document.getElementById('lvPresetNote');
  if (note) {
    const nm = (LV_KIND[lvKind] || LV_KIND.promo).name;
    note.innerHTML = '지금 고른 <b>' + nm + ' ' + lvN + '일</b>을 저장해 두면 다음에 한 번에 불러올 수 있어요.'
      + ' 저장한 조합은 이 폰에만 남고, 지우면 바로 사라져요.';
  }
  const sv = document.getElementById('btnLvPresetSave');
  if (sv) sv.onclick = () => {
    if (lvPresetAdd(lvKind, lvN)) {
      renderLvPresets();
      try { renderRecentInfo(); } catch (e) {}
      toast(lvPresetLabel({ k: lvKind, n: lvN }) + ' 조합을 저장했어요');
    } else {
      toast('이미 있는 조합이에요');
    }
  };
}

/* ── 261217-111: 최근 선택 기억 지우기 (설정 · 동료 화면) ── */
function renderRecentInfo(){
  const c = memoryCount();
  const tot = c.mates + c.dia + c.preset;
  const info = document.getElementById('recentInfo');
  if (info) {
    info.innerHTML = tot
      ? '이 폰에만 저장돼 있어요 · 최근 고른 동료 <b>' + c.mates + '명</b> · 다이아 <b>' + c.dia + '개</b> · 저장한 휴가 조합 <b>' + c.preset + '개</b>'
      : '지금은 기억해 둔 선택이 없어요. 동료 등록·근무 바꾸기·휴가 계산기에서 고른 값이 여기에 쌓여요.';
  }
  const doClear = () => {
    const cc = memoryCount();
    const t = cc.mates + cc.dia + cc.preset;
    if (!t) { toast('지울 기억이 없어요'); return; }
    if (!confirm('최근 고른 동료·다이아와 저장한 휴가 조합을 지울까요?\n교번표와 바꾼 기록은 그대로 남아요.')) return;
    clearMemory();
    renderRecentInfo();
    try { renderLvPresets(); } catch (e) {}
    try { renderMate(); syncMateSelect(); } catch (e) {}
    try { refreshChange(); } catch (e) {}
    toast('기억해 둔 선택을 지웠어요');
  };
  ['btnRecentClear', 'btnRecentClear2'].forEach(id => {
    const b = document.getElementById(id);
    if (!b) return;
    b.disabled = !tot;
    b.style.opacity = tot ? '' : '0.78';
    b.onclick = doClear;
  });
}

/* 연차 사용 현황 — 연도별 한도와 남은 개수 */
function renderLeaveYear() {
  renderProfDates(false);
  const box = document.getElementById('lvYear');
  if (!box) return;
  const now = new Date();
  const y = now.getFullYear();
  const lbl = document.getElementById('lvYearLbl');
  if (lbl) lbl.textContent = y + '년';

  // 보상 기간: 3월~다음 해 2월 → 3월 이전이면 전년 3월 시작
  const compStartY = now.getMonth() >= 2 ? y : y - 1;
  const compFrom = new Date(compStartY, 2, 1);
  const compTo = new Date(compStartY + 1, 2, 0); /* 2월 마지막 날(윤년 29일 포함) */

  const segs = [
    { k: 'promo', from: new Date(y, 0, 1), to: new Date(y, 11, 31) },
    { k: 'annual', from: new Date(y, 0, 1), to: new Date(y, 11, 31) },
    { k: 'comp', from: compFrom, to: compTo }
  ];

  box.innerHTML = segs.map(sg => {
    const k = LV_KIND[sg.k];
    const f = d => (d.getMonth() + 1) + '/' + d.getDate();
    const left = Math.max(0, Math.round((sg.to - now) / 86400000));
    return '<div class="lvyear"><div class="lvyh"><b>' + k.name + '</b>'
      + '<span class="lvmuted">' + f(sg.from) + '~' + f(sg.to) + '</span></div>'
      + '<div class="lvyb"><span class="lvynum">' + k.limit + '</span>개</div>'
      + '<div class="lvmuted">' + (left > 0 ? '남은 기간 ' + left + '일 · ' + k.lose : '기간이 끝났어요') + '</div>'
      + '</div>';
  }).join('');

  const hint = document.getElementById('lvYearHint');
  if (hint) hint.textContent = '촉진과 연차는 1월부터 12월 사이에, 보상은 3월부터 다음 해 2월 사이에 써요. 촉진은 안 쓰면 사라지고, 연차는 안 쓰면 돈으로 돌려받아요. 실제로 몇 개 썼는지는 앱이 모르니, 1년에 몇 개까지인지만 보여 드려요.';
}

function renderLeaveOpts() {
  const sel = document.getElementById('lvDate');
  if (!sel) return;
  const t = new Date(); t.setHours(0, 0, 0, 0);
  dateOptions(sel, key(t), 120);
  sel.onchange = renderLeave;

  const seg = document.getElementById('lvN');
  if (seg) seg.querySelectorAll('button').forEach(b => {
    b.classList.toggle('on', +b.dataset.n === lvN);
    b.onclick = () => {
      const _nv=b.dataset.n;const _n=(typeof _nv==='string'&&/^[1-4]$/.test(_nv.trim()))?Number(_nv.trim()):null;
      if(_n===null)return;lvN=_n;
      seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', +x.dataset.n === lvN));
      renderLeave();
    };
  });

  const segK = document.getElementById('lvKind');
  if (segK) segK.querySelectorAll('button').forEach(b => {
    b.classList.toggle('on', b.dataset.k === lvKind);
    b.onclick = () => {
      const _lk=b.dataset.k; if(_lk!=='promo'&&_lk!=='annual'&&_lk!=='comp')return; /* 261221-2110E 촉진·연차·보상 아니면 휴가 계산 깨짐 방지 */ lvKind = _lk;
      segK.querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.k === lvKind));
      renderLeave();
    };
  });

  renderLeave();
  renderLvPresets();
  renderLeaveYear();
}

/* ── 연간 통계 (작년 대비) ── */
function yearCount(y){
  let work=0,night=0,holWk=0,hours=0;
  for(let m=0;m<12;m++){
    const first=new Date(y,m,1), last=new Date(y,m+1,0);
    for(let d=new Date(first);d<=last;d=addD(d,1)){
      const e=entry(d);
      if(e.t==='day'||e.t==='night'){
        work++;
        if(e.t==='night')night++;
        const dow=d.getDay();
        if(dow===0||dow===6||isHol(key(d)))holWk++;
        const t=diaTimes(e);
        /* 261222-SHIFT-STAT1: 연간 근무시간도 다이아 근무시간(d) 합으로 맞춘다 */
        if(t&&t.d){
          const [dh,dm]=String(t.d).split(':').map(Number);
          if(isFinite(dh)&&isFinite(dm))hours+=dh*60+dm;
        }
      }
    }
  }
  return {work,night,holWk,hours};
}
function renderYear(){
  const box=document.getElementById('yrGrid'); if(!box)return;
  const y=(stY===null?new Date().getFullYear():stY);
  const a=yearCount(y), b=yearCount(y-1);
  const d=(cur,prev)=>{const v=cur-prev;return v===0?{t:'그대로',c:'same'}:v>0?{t:'+'+v,c:'up'}:{t:String(v),c:'dn'};};
  const rows=[
    ['총 근무일',a.work+'일',d(a.work,b.work)],
    ['야간',a.night+'회',d(a.night,b.night)],
    ['휴일 근무',a.holWk+'일',d(a.holWk,b.holWk)],
    ['총 근무시간',Math.floor(a.hours/60)+'시간',d(Math.round(a.hours/60),Math.round(b.hours/60))]
  ];
  box.innerHTML=rows.map(([l,v,dd])=>'<div class="rc2"><div class="rv2">'+v+'</div>'
    +'<div class="rl2">'+l+'</div>'
    +'<div class="rd2 '+dd.c+'">'+dd.t+' <span style="font-weight:600;opacity:.7">작년 '+(y-1)+'</span></div></div>').join('');
  const note=document.getElementById('yrNote');
  if(note)note.textContent=y+'년과 '+(y-1)+'년 비교예요. 작년 값은 주기 계산으로 채운 값이라 실제와 다를 수 있어요.';
}

/* ── 교번표 그림으로 저장 ── */
async function exportImage(){
  const box=document.getElementById('days');
  if(!box){toast('달력이 없어요');return;}
  try{
    const w=1080, cellW=Math.floor((w-40)/7), cellH=130;
    const c=document.createElement('canvas');
    c.width=w; c.height=150+cellH*6+60;
    const g=c.getContext('2d');
    g.fillStyle='#faf9f5'; g.fillRect(0,0,c.width,c.height);
    g.fillStyle='#1f1e1c'; g.font='bold 44px sans-serif';
    g.fillText(viewY+'년 '+(viewM+1)+'월', 28, 68);
    g.fillStyle='#8a857c'; g.font='20px sans-serif';
    g.fillText((officeLabel(S.office))+' · '+(S.my||''), 28, 100);
    const wk=['일','월','화','수','목','금','토'];
    g.font='bold 20px sans-serif';
    wk.forEach((x,i)=>{g.fillStyle=i===0?'#b8695a':i===6?'#5c7596':'#8a857c';
      g.textAlign='center';g.fillText(x,28+cellW*i+cellW/2,140);});
    g.textAlign='left';
    const first=new Date(viewY,viewM,1), lastDay=new Date(viewY,viewM+1,0).getDate();
    const startWd=first.getDay();
    const COL={day:'#e3efdc',night:'#e4e9f6',rest:'#e6edf7',off:'#eceae6',standby:'#fbeedd',d1:'#f3eef7',d2:'#eceae6'};
    const TXT={day:'#3f6b2c',night:'#3a4f8a',rest:'#3f5f9e',off:'#7d786f',standby:'#a8622f',d1:'#7a5f92',d2:'#7d786f'};
    let idx=startWd;
    for(let d=1;d<=lastDay;d++,idx++){
      const col=idx%7, row=Math.floor(idx/7);
      const x=28+cellW*col, y=150+cellH*row;
      const dt=new Date(viewY,viewM,d), e=entry(dt);
      g.fillStyle=COL[e.t]||'#f0efec';
      g.beginPath();
      const r=10, bw=cellW-8, bh=cellH-10;
      g.roundRect(x+4,y+4,bw,bh,r); g.fill();
      g.fillStyle='#8a857c'; g.font='17px sans-serif';
      g.fillText(String(d), x+12, y+26);
      g.fillStyle=TXT[e.t]||'#7d786f'; g.font='bold 26px sans-serif';
      g.textAlign='center';
      g.fillText(label(e,dt), x+4+bw/2, y+62);
      const st=startTime(e,dt);
      if(st){g.fillStyle='#1f1e1c'; g.font='bold 22px sans-serif';
        g.fillText(st, x+4+bw/2, y+92);}
      const dg=diaTag(e);
      if(dg){g.fillStyle='#8a857c'; g.font='16px sans-serif';
        g.fillText(dg, x+4+bw/2, y+114);}
      g.textAlign='left';
    }
    const url=c.toDataURL('image/png');
    const a=document.createElement('a');
    a.href=url; a.download='교번표_'+viewY+'_'+String(viewM+1).padStart(2,'0')+'.png';
    document.body.appendChild(a);a.click();document.body.removeChild(a);
    toast('교번표 그림을 저장했어요');
  }catch(e){toast('그림 저장에 실패했어요');}
}

function WALK_MIN(){const m=_sixObj(typeof SUBWAY!=='undefined'?SUBWAY:null)?_sixObj(SUBWAY.meta):null;const n=_sixRawNum(m?m.walk_home_bujeon:null);return isFinite(n)&&n>0&&n<=180?n:15;} /* 261221-S1231A 참값·배열·16진수 걷는시간 둔갑 방지, 시간표 무변경 */
function doBackup(){
  const data={v:5,office:S.office,jo:S.jo,my:S.my,uid:S.uid||'',emp:S.emp||'',hireDate:S.hireDate||'',soloDate:S.soloDate||'',ov:S.ov,font:S.font||null,theme:S.theme,memo:S.memo,mates:S.mates,matePats:S.matePats||[],recent:S.recent||{},lvPresets:S.lvPresets||[],ddays:S.ddays,pay:S.pay,uplan:S.uplan||null,ui:S.ui||null,commute:S.commute||null,at:new Date().toISOString()};
  const blob=new Blob([JSON.stringify(data,null,1)],{type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);
  a.download='교번표_백업_'+key(new Date())+'.json';
  document.body.appendChild(a);a.click();document.body.removeChild(a);
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  toast('백업 파일을 내려받았어요');
}
function doRestore(file){
  if(!file){toast('파일을 읽지 못했어요');return;}
  const fr=new FileReader();
  fr.onload=()=>{
    try{
      const d=JSON.parse(fr.result);
      if(!_sixObj(d))throw 0;
      if(_sixObj(d.ov))S.ov=d.ov;
      if(d.office)setOffice(d.office);
      if(d.jo)S.jo=d.jo;
      if(typeof d.my==='string')S.my=d.my;
      if(typeof d.uid==='string')S.uid=d.uid;
      if(typeof d.emp==='string')S.emp=d.emp;
      if(typeof d.hireDate==='string')S.hireDate=d.hireDate;
      if(typeof d.soloDate==='string')S.soloDate=d.soloDate;
      if(d.font!==undefined)S.font=d.font;
      if(d.theme)S.theme=d.theme;
      if(_sixObj(d.memo))S.memo=d.memo;
      if(Array.isArray(d.mates))S.mates=d.mates;
      if(Array.isArray(d.matePats))S.matePats=d.matePats;
      if(_sixObj(d.recent))S.recent=d.recent;
      if(Array.isArray(d.lvPresets))S.lvPresets=d.lvPresets;
      if(Array.isArray(d.ddays))S.ddays=d.ddays.filter(keepDday);
      if(_sixObj(d.pay))S.pay=d.pay;
      if(_sixObj(d.uplan))S.uplan=d.uplan;
      if(_sixObj(d.ui)){S.ui=Object.assign({},_sixObj(S.ui)||{},d.ui);try{applyUiStyle();}catch(e){}}
      if(_sixObj(d.commute))S.commute=d.commute;
      save();applyTheme();renderCommuteSet();renderCal();renderSet();renderTeam();/* 기념일 제거 */renderMate();syncMateSelect();renderMeetSeg();renderStat();renderProfDates(true);renderLeaveYear();
      try{renderLvPresets();renderRecentInfo();refreshChange();}catch(e){}
      closePop('backupPop');
      toast('백업을 복원했어요');
    }catch(e){toast('파일을 읽지 못했어요')}
  };
  fr.readAsText(file);
}




/* @@SH-SLICE-END@@ */
