/* life_src/modules/50-money.js — 돈 흐름 탭 261217-122
   월급·고정비·앱테크 포인트·카드 결제일만. 날짜와 금액만 챙긴다.
   투자 판단(매수·매도·목표가·수익률) 없음. 카드번호·계좌번호 저장 금지 — 이름과 결제일만. */
const MONEY_KINDS = [
  ['income','월급·수입'],
  ['fixed','고정비'],
  ['aptech','앱테크 포인트'],
  ['card','카드 결제']
];
const MONEY_ICON = {income:'💰', fixed:'📌', aptech:'🎁', card:'💳'};
let MONEY_KIND = 'all';
let MONEY_FILTER = 'all';

function moneyKindName(k){ const m=MONEY_KINDS.find(x=>x[0]===k); return m?m[1]:'기타'; }

/* 이번 달 결제일(day)이 지났으면 다음 달 같은 날로 — D-day 계산용 */
function moneyNextDate(day){
  const n=Number(day)||1;
  const t=new Date(); t.setHours(0,0,0,0);
  const y=t.getFullYear(), m=t.getMonth();
  const clamp=(yy,mm)=>{
    const last=new Date(yy,mm+1,0).getDate();
    return Math.min(n,last);
  };
  let d=new Date(y,m,clamp(y,m));
  if(d<t) d=new Date(y,m+1,clamp(y,m+1));
  return isoDay(d);
}
/* 돈 항목: core 의 resolvedItems() 가 day(매달 결제일)를 이번/다음 회차 date 로 바꿔 준다 */
function moneyItems(){
  return resolvedItems().filter(it=>it.tab==='money');
}
function won(n){
  const v=Number(n)||0;
  return v.toLocaleString('ko-KR')+'원';
}

function renderMoney(){
  const box=document.getElementById('moneyRoot'); if(!box) return;
  const all=moneyItems();
  const c=countsOf(all);
  const kf=MONEY_KIND, f=MONEY_FILTER;
  let shown = kf==='all' ? all : all.filter(it=>(it.kind||'fixed')===kf);
  if(f!=='all') shown = shown.filter(it=>stateOf(it)===f);

  /* 금액 합계 — 화면 목록과 같은 자료에서 센다(단일 출처) */
  const sumOf=k=>all.filter(it=>(it.kind||'fixed')===k && !it.done).reduce((s,it)=>s+(Number(it.amount)||0),0);
  const income=sumOf('income'), fixed=sumOf('fixed'), aptech=sumOf('aptech'), card=sumOf('card');
  const monthLeft = income - fixed - card;

  let h='';
  h+='<div class="moneysum">';
  h+='<div class="msrow"><span>💰 이번 달 들어오는 돈</span><b>'+won(income)+'</b></div>';
  h+='<div class="msrow"><span>📌 고정비</span><b>'+won(fixed)+'</b></div>';
  h+='<div class="msrow"><span>💳 카드 결제 예정</span><b>'+won(card)+'</b></div>';
  h+='<div class="msrow"><span>🎁 앱테크 포인트</span><b>'+won(aptech)+'</b></div>';
  h+='<div class="msrow total'+(monthLeft<0?' neg':'')+'"><span>남는 돈 (수입−고정비−카드)</span><b>'+won(monthLeft)+'</b></div>';
  h+='</div>';
  h+='<div class="hint3">날짜·금액만 기록합니다 · 투자 매수·매도 판단은 넣지 않아요</div>';

  /* 색 규칙 요약 */
  h+='<div class="sum">';
  ['missed','soon','later','done'].forEach(k=>{
    h+='<button class="sumc s-'+k+(c[k]?' on':'')+(f===k?' sel':'')+'" data-f="'+k+'"><b>'+c[k]+'</b><span>'+ST_TEXT[k]+'</span></button>';
  });
  h+='</div>';

  /* 종류 필터 */
  h+='<div class="catrow">';
  h+='<button class="catchip'+(kf==='all'?' on':'')+'" data-k="all">전체</button>';
  MONEY_KINDS.forEach(([k,n])=>{
    h+='<button class="catchip'+(kf===k?' on':'')+'" data-k="'+k+'">'+MONEY_ICON[k]+' '+n+'</button>';
  });
  h+='</div>';

  /* 추가 폼 */
  h+='<details class="addbox" id="addMoneyBox"><summary>+ 항목 추가</summary>'
    +'<div class="frm">'
    +'<input id="mTitle" placeholder="이름 (예: 통신비, 카드 A)" maxlength="60">'
    +'<div class="row2">'
    +'<select id="mKind">'+MONEY_KINDS.map(([k,n])=>'<option value="'+k+'">'+MONEY_ICON[k]+' '+n+'</option>').join('')+'</select>'
    +'<input id="mAmount" type="number" min="0" step="1" placeholder="금액 (원)">'
    +'</div>'
    +'<div class="row2">'
    +'<input id="mDay" type="number" min="1" max="31" placeholder="매달 결제·입금일 (1~31)">'
    +'<input id="mNote" placeholder="메모 (선택)" maxlength="120">'
    +'</div>'
    +'<button class="btn pri" id="mBtn">저장</button>'
    +'<div class="hint3">카드번호·계좌번호는 넣지 마세요. 이름과 결제일만 씁니다.</div>'
    +'</div></details>';

  h+='<h3 class="sec'+(f!=='all'?' s-'+f:'')+'">'+(kf==='all'?'돈 흐름':'')+' '+shown.length+'</h3>';
  const list=sortItems(shown);
  if(!list.length) h+='<div class="empty">'+(all.length?'이 조건에 맞는 항목이 없어요.':'아직 항목이 없어요. «+ 항목 추가»로 넣어 주세요.')+'</div>';
  else h+='<div class="lst">'+list.map(it=>{
    const st=stateOf(it), pct=barPct(it), k=it.kind||'fixed';
    return '<div class="it s-'+st+'" data-id="'+esc(it.id)+'">'
      +'<button class="ck'+(it.done?' on':'')+'" data-act="toggle" data-id="'+esc(it.id)+'" aria-label="완료">'+(it.done?'✓':'')+'</button>'
      +'<div class="mid">'
      +'<span class="who">'+MONEY_ICON[k]+' '+esc(moneyKindName(k))+'</span>'
      +'<b class="ttl">'+esc(it.title)+' · '+won(it.amount)+'</b>'
      +'<div class="meta"><span>매달 '+(it.day?esc(it.day)+'일':'—')+'</span>'
      +(it.date?'<span class="dd">'+ddayText(it)+'</span>':'')
      +'</div>'
      +(it.date?'<div class="bar"><i style="width:'+pct+'%"></i></div>':'')
      +'</div>'
      +'<button class="delbtn" data-act="delete" data-id="'+esc(it.id)+'" type="button">삭제</button>'
      +'</div>';
  }).join('')+'</div>';
  box.innerHTML=h;

  box.querySelectorAll('[data-f]').forEach(b=>{
    b.onclick=()=>{ MONEY_FILTER=(MONEY_FILTER===b.dataset.f?'all':b.dataset.f); renderMoney(); };
  });
  box.querySelectorAll('[data-k]').forEach(b=>{
    b.onclick=()=>{ MONEY_KIND=b.dataset.k; renderMoney(); };
  });
  const mb=document.getElementById('mBtn');
  if(mb) mb.onclick=async()=>{
    const t=document.getElementById('mTitle').value.trim();
    const kind=document.getElementById('mKind').value;
    const amt=document.getElementById('mAmount').value.trim();
    const day=document.getElementById('mDay').value.trim();
    const note=document.getElementById('mNote').value.trim();
    if(!t){ toast('이름을 넣어 주세요'); return; }
    if(!amt){ toast('금액을 넣어 주세요'); return; }
    mb.disabled=true;
    const r=await postItem({action:'add', tab:'money', title:t, kind:kind,
      amount:Number(amt)||0, day:day?Number(day):null, date:'', note:note});
    mb.disabled=false;
    if(r){ toast('저장했어요'); }
  };
  bindListClicks(box);
}
