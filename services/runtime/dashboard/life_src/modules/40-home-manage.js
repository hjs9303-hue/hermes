/* life_src/modules/40-home-manage.js — 집안 관리 탭 261217-122
   냉장고 식재료·자주 사는 것·장보기 목록·유통기한. 단백질 g 합계로 식단 연결 확인.
   저장 금지: 카드·계좌·개인식별 정보. 품목명·날짜·분류·단백질g·짧은 메모만. */
const HOME_CATS = [['fridge','냉장고'],['often','자주 사는 것'],['shop','장보기']];
const HOME_CAT_ICON = {fridge:'🧊', often:'🔁', shop:'🛒'};
let HOME_FILTER = 'all';
let HOME_CATF = 'all';

function homeCatName(c){ const m=HOME_CATS.find(x=>x[0]===c); return m?m[1]:'기타'; }

function homeListHtml(list){
  return '<div class="lst">'+list.map(it=>{
    const st=stateOf(it), pct=barPct(it), cat=it.cat||'fridge';
    return '<div class="it s-'+st+'" data-id="'+esc(it.id)+'">'
      +'<button class="ck'+(it.done?' on':'')+'" data-act="toggle" data-id="'+esc(it.id)+'" aria-label="완료">'+(it.done?'✓':'')+'</button>'
      +'<div class="mid">'
      +'<span class="who">'+HOME_CAT_ICON[cat]+' '+esc(homeCatName(cat))+(it.protein?' · 단백질 '+esc(it.protein)+'g':'')+'</span>'
      +'<b class="ttl">'+esc(it.title)+'</b>'
      +'<div class="meta"><span>'+(it.date?fmtDate(it.date):'날짜 없음')+'</span>'
      +(it.date?'<span class="dd">'+ddayText(it)+'</span>':'')
      +'</div>'
      +(it.date?'<div class="bar"><i style="width:'+pct+'%"></i></div>':'')
      +'</div>'
      +'<button class="delbtn" data-act="delete" data-id="'+esc(it.id)+'" type="button">삭제</button>'
      +'</div>';
  }).join('')+'</div>';
}

function renderHomeManage(){
  const box=document.getElementById('homeManageRoot'); if(!box) return;
  const all=ITEMS.filter(it=>it.tab==='home');
  const c=countsOf(all);
  const f=HOME_FILTER, cf=HOME_CATF;
  let shown = f==='all' ? all : all.filter(it=>stateOf(it)===f);
  if(cf!=='all') shown = shown.filter(it=>(it.cat||'fridge')===cf);

  /* 단백질 확보: 아직 안 쓴(냉장고·자주 사는 것) 항목의 단백질 g 합 — 단일 출처는 목록 그 자체 */
  const prot = all.filter(it=>!it.done && (it.cat==='fridge'||it.cat==='often') && it.protein)
                  .reduce((s,it)=>s+(Number(it.protein)||0),0);
  const shopN = all.filter(it=>!it.done && (it.cat==='shop')).length;

  let h='';
  h+='<div class="sum">';
  ['missed','soon','later','done'].forEach(k=>{
    h+='<button class="sumc s-'+k+(c[k]?' on':'')+(f===k?' sel':'')+'" data-f="'+k+'"><b>'+c[k]+'</b><span>'+ST_TEXT[k]+'</span></button>';
  });
  h+='</div>';
  h+='<div class="hint3">합계 '+(c.missed+c.soon+c.later+c.done)+'건 · 지금 보기 '+(f==='all'?'전체':ST_TEXT[f])+' '+shown.length+'건</div>';

  /* 식단 연결 요약 */
  h+='<div class="protline">🍗 냉장고·상비 단백질 확보 <b>'+prot+'g</b> · 🛒 장보기 남은 품목 <b>'+shopN+'</b>개</div>';

  /* 분류 필터 */
  h+='<div class="catrow">';
  h+='<button class="catchip'+(cf==='all'?' on':'')+'" data-c="all">전체</button>';
  HOME_CATS.forEach(([k,n])=>{
    h+='<button class="catchip'+(cf===k?' on':'')+'" data-c="'+k+'">'+HOME_CAT_ICON[k]+' '+n+'</button>';
  });
  h+='</div>';

  /* 추가 폼 */
  h+='<details class="addbox" id="addHomeBox"><summary>+ 품목 추가</summary>'
    +'<div class="frm">'
    +'<input id="hTitle" placeholder="품목 (예: 닭가슴살)" maxlength="60">'
    +'<div class="row2">'
    +'<select id="hCat">'+HOME_CATS.map(([k,n])=>'<option value="'+k+'">'+HOME_CAT_ICON[k]+' '+n+'</option>').join('')+'</select>'
    +'<input id="hDate" type="date" value="'+todayIso()+'">'
    +'</div>'
    +'<div class="row2">'
    +'<input id="hProtein" type="number" min="0" max="999" placeholder="단백질 g (선택)">'
    +'<input id="hNote" placeholder="메모 (선택)" maxlength="120">'
    +'</div>'
    +'<button class="btn pri" id="hBtn">저장</button>'
    +'</div></details>';

  h+='<h3 class="sec'+(f!=='all'?' s-'+f:'')+'">'+(f==='all'?'집안 관리':'')+' '+shown.length+'</h3>';
  const list=sortItems(shown);
  if(!list.length) h+='<div class="empty">'+(all.length?'이 조건에 맞는 품목이 없어요.':'아직 품목이 없어요. «+ 품목 추가»로 넣어 주세요.')+'</div>';
  else h+=homeListHtml(list);
  box.innerHTML=h;

  box.querySelectorAll('[data-f]').forEach(b=>{
    b.onclick=()=>{ HOME_FILTER=(HOME_FILTER===b.dataset.f?'all':b.dataset.f); renderHomeManage(); };
  });
  box.querySelectorAll('[data-c]').forEach(b=>{
    b.onclick=()=>{ HOME_CATF=b.dataset.c; renderHomeManage(); };
  });
  const hb=document.getElementById('hBtn');
  if(hb) hb.onclick=async()=>{
    const t=document.getElementById('hTitle').value.trim();
    const d=document.getElementById('hDate').value;
    const cat=document.getElementById('hCat').value;
    const pr=document.getElementById('hProtein').value.trim();
    const note=document.getElementById('hNote').value.trim();
    if(!t){ toast('품목 이름을 넣어 주세요'); return; }
    hb.disabled=true;
    const r=await postItem({action:'add', tab:'home', title:t, date:d||'', cat:cat,
      protein:pr?Number(pr):null, note:note});
    hb.disabled=false;
    if(r){ toast('저장했어요'); }
  };
  bindListClicks(box);
}
