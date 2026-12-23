/* life_src/modules/10-home.js — 홈 첫 화면: 오늘 챙길 것·놓친 것 먼저, 숫자 단일 출처 261217-121/122/124 */
const TAB_NAME = {family:'가족일정', home:'집안관리', money:'돈흐름', yuju:'유주기록'};
const TAB_ICON = {family:'👨‍👩‍👧', home:'🧺', money:'💳', yuju:'👧'};

function renderHome(){
  const box=document.getElementById('homeRoot'); if(!box) return;
  const all=taskItems(resolvedItems());
  const c=countsOf(all);
  const today=todayIso();
  const missed=sortItems(all.filter(it=>stateOf(it)==='missed'));
  const todayItems=sortItems(all.filter(it=>!it.done&&it.date===today));
  const soon=sortItems(all.filter(it=>stateOf(it)==='soon' && it.date!==today));
  const later=sortItems(all.filter(it=>stateOf(it)==='later'));
  const done=all.filter(it=>it.done);

  let h='<div class="sum">';
  h+='<div class="sumc s-missed'+(c.missed?' on':'')+'"><b>'+c.missed+'</b><span>놓침</span></div>';
  h+='<div class="sumc s-soon'+(c.soon?' on':'')+'"><b>'+c.soon+'</b><span>임박</span></div>';
  h+='<div class="sumc s-later'+(c.later?' on':'')+'"><b>'+c.later+'</b><span>다가옴</span></div>';
  h+='<div class="sumc s-done'+(c.done?' on':'')+'"><b>'+c.done+'</b><span>완료</span></div>';
  h+='</div>';
  h+='<div class="hint3">합계 '+(c.missed+c.soon+c.later+c.done)+'건 · 챙길 일정 '+all.length+'건 (가족일정·집안관리·돈흐름·유주기록)</div>';

  if(missed.length){
    h+='<h3 class="sec s-missed">놓친 것 '+missed.length+'</h3>'+homeListHtmlAll(missed);
  }
  if(todayItems.length){
    h+='<h3 class="sec s-soon">오늘 챙길 것 '+todayItems.length+'</h3>'+homeListHtmlAll(todayItems);
  }
  if(soon.length){
    h+='<h3 class="sec s-soon">마감 임박 '+soon.length+'</h3>'+homeListHtmlAll(soon);
  }
  if(later.length){
    h+='<h3 class="sec s-later">다가오는 것 '+later.length+'</h3>'+homeListHtmlAll(later.slice(0,4));
  }
  if(done.length){
    h+='<h3 class="sec s-done">완료 '+done.length+'</h3>'+homeListHtmlAll(done.slice(0,4));
  }
  if(!all.length){
    h+='<div class="empty">아직 아무것도 없어요. 위 탭에서 하나씩 넣어 보세요.</div>';
  }
  box.innerHTML=h;
  bindListClicks(box);
}

/* 홈 목록: 탭 이름 배지를 붙여 어느 탭 항목인지 보이게 */
function homeListHtmlAll(list){
  return '<div class="lst">'+list.map(it=>{
    const st=stateOf(it), pct=barPct(it), tab=it.tab||'family';
    const amt = (tab==='money' && it.amount!=null) ? ' · '+(Number(it.amount)||0).toLocaleString('ko-KR')+'원' : '';
    return '<div class="it s-'+st+'" data-id="'+esc(it.id)+'">'
      +'<button class="ck'+(it.done?' on':'')+'" data-act="toggle" data-id="'+esc(it.id)+'" aria-label="완료">'+(it.done?'✓':'')+'</button>'
      +'<div class="mid">'
      +'<span class="who">'+(TAB_ICON[tab]||'')+' '+esc(TAB_NAME[tab]||tab)+(it.who?' · '+esc(it.who):'')+'</span>'
      +'<b class="ttl">'+esc(it.title)+amt+'</b>'
      +'<div class="meta"><span>'+(it.date?fmtDate(it.date):'날짜 없음')+'</span>'
      +(it.date?'<span class="dd">'+ddayText(it)+'</span>':'')
      +'</div>'
      +(it.date?'<div class="bar"><i style="width:'+pct+'%"></i></div>':'')
      +'</div>'
      +'<button class="delbtn" data-act="delete" data-id="'+esc(it.id)+'" type="button">삭제</button>'
      +'</div>';
  }).join('')+'</div>';
}

/* 가족 일정 탭용 목록: 담당 가족만 표시(탭 이름은 생략) */
function listHtml(list){
  return '<div class="lst">'+list.map(it=>{
    const st=stateOf(it), pct=barPct(it);
    return '<div class="it s-'+st+'" data-id="'+esc(it.id)+'">'
      +'<button class="ck'+(it.done?' on':'')+'" data-act="toggle" data-id="'+esc(it.id)+'" aria-label="완료">'+(it.done?'✓':'')+'</button>'
      +'<div class="mid">'
      +(it.who?'<span class="who">'+(WHO_ICON[it.who]||'')+' '+esc(it.who)+'</span>':'')
      +'<b class="ttl">'+esc(it.title)+'</b>'
      +(it.note?'<div class="note">'+esc(it.note)+'</div>':'')
      +'<div class="meta"><span>'+(it.date?fmtDate(it.date):'날짜 없음')+'</span>'
      +(it.date?'<span class="dd">'+ddayText(it)+'</span>':'')
      +'</div>'
      +(it.date?'<div class="bar"><i style="width:'+pct+'%"></i></div>':'')
      +'</div>'
      +'<button class="delbtn" data-act="delete" data-id="'+esc(it.id)+'" type="button">삭제</button>'
      +'</div>';
  }).join('')+'</div>';
}

function bindListClicks(root){
  root.querySelectorAll('[data-act="toggle"]').forEach(b=>{
    b.onclick=(ev)=>{
      ev.stopPropagation();
      const id=b.dataset.id;
      const it=ITEMS.find(x=>x.id===id);
      if(!it) return;
      postItem({action:'toggle', id:id, done:!it.done});
    };
  });
  root.querySelectorAll('[data-act="delete"]').forEach(b=>{
    b.onclick=async(ev)=>{
      ev.stopPropagation();
      const id=b.dataset.id;
      const r=await postItem({action:'delete', id:id});
      if(r) toast('항목을 지웠어요');
    };
  });
}
