/* life_src/modules/20-schedule.js — 가족 일정 탭 261217-121
   문자에서 뽑은 일정만 저장(원문 저장 금지). 날짜·제목·담당 가족만. */
let SCHED_FILTER='all';

function renderFamily(){
  const box=document.getElementById('familyRoot'); if(!box) return;
  const all=ITEMS.filter(it=>it.tab==='family');
  const c=countsOf(all);
  const f=SCHED_FILTER;
  const shown=f==='all'?all:all.filter(it=>stateOf(it)===f);

  let h='';
  h+='<div class="sum">';
  ['missed','soon','later','done'].forEach(k=>{
    h+='<button class="sumc s-'+k+(c[k]?' on':'')+(f===k?' sel':'')+'" data-f="'+k+'"><b>'+c[k]+'</b><span>'+ST_TEXT[k]+'</span></button>';
  });
  h+='</div>';
  h+='<div class="hint3">합계 '+(c.missed+c.soon+c.later+c.done)+'건 · 지금 보기 '+(f==='all'?'전체':ST_TEXT[f])+' '+shown.length+'건</div>';

  /* 추가 폼 */
  h+='<details class="addbox" id="addBox"><summary>+ 일정 추가</summary>'
    +'<div class="frm">'
    +'<input id="fTitle" placeholder="할 일 (예: 유경님 시험)" maxlength="60">'
    +'<div class="row2"><input id="fDate" type="date" value="'+todayIso()+'">'
    +'<select id="fWho">'+WHO_LIST.map(w=>'<option value="'+w+'">'+WHO_ICON[w]+' '+w+'</option>').join('')+'</select></div>'
    +'<input id="fNote" placeholder="메모 (선택)" maxlength="120">'
    +'<button class="btn pri" id="fBtn">저장</button>'
    +'</div></details>';

  if(f!=='all'){
    h+='<h3 class="sec s-'+f+'">'+ST_TEXT[f]+' '+shown.length+'</h3>';
  } else {
    h+='<h3 class="sec">가족 일정 '+all.length+'</h3>';
  }
  const list=sortItems(shown);
  if(!list.length){ h+='<div class="empty">'+(all.length?'이 분류에 해당하는 일정이 없어요.':'아직 일정이 없어요.')+'</div>'; }
  else h+=listHtml(list);
  box.innerHTML=h;

  box.querySelectorAll('[data-f]').forEach(b=>{
    b.onclick=()=>{ SCHED_FILTER=(SCHED_FILTER===b.dataset.f?'all':b.dataset.f); renderFamily(); };
  });
  const fb=document.getElementById('fBtn');
  if(fb) fb.onclick=async()=>{
    const t=document.getElementById('fTitle').value.trim();
    const d=document.getElementById('fDate').value;
    const who=document.getElementById('fWho').value;
    const note=document.getElementById('fNote').value.trim();
    if(!t||!d){ toast('제목과 날짜를 넣어 주세요'); return; }
    fb.disabled=true;
    const r=await postItem({action:'add', tab:'family', title:t, date:d, who:who, note:note});
    fb.disabled=false;
    if(r){ toast('저장했어요'); }
  };
  bindListClicks(box);
}
