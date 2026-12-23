/* --- 원문 3955-4018행: 기념일 D-day·약속 잡기 --- */
/* ── 기념일·D-day ─────────────────────────── */
function ddLeft(ds){
  const t=new Date();t.setHours(0,0,0,0);
  const d=new Date(ds+'T00:00:00');
  return Math.round((d-t)/86400000);
}
function renderDD(){
  const box=document.getElementById('ddList');
  if(!box)return;
  const arr=(S.ddays||[]).map((x,i)=>({x:x,i:i})).sort((a,b)=>a.x.date.localeCompare(b.x.date));
  if(!arr.length){box.innerHTML='<div class="hint" style="padding:6px 2px 10px">등록한 기념일이 없어요.</div>';return}
  box.innerHTML=arr.map(o=>{const x=o.x,i=o.i;
    const left=ddLeft(x.date);
    const txt=left===0?'오늘':left>0?'D-'+left:'D+'+(-left);
    return '<div class="ddr"><div class="ddn">'+esc(x.name)
      +(x.fixed?'<span class="dfix">자격</span>':'')
      +'<small style="display:block;font-size:11px;color:var(--ink-3);font-weight:500">'
      +x.date.replace(/-/g,'. ')+'</small></div>'
      +'<span class="ddc'+(left<0?' past':'')+'">'+txt+'</span>'
      +(x.fixed?'':'<button class="ddx" data-ddi="'+i+'" aria-label="기념일 지우기">✕</button>')+'</div>';
  }).join('');
  box.querySelectorAll('[data-ddi]').forEach(b=>b.onclick=()=>{
    S.ddays.splice(Number(b.dataset.ddi),1);save();renderDD();toast('지웠어요');
  });
}

/* ── 약속 잡기 ───────────────────────────── */
function renderMeetSeg(){
  const seg=document.getElementById('meetSeg');
  if(!seg)return;
  const arr=S.mates||[];
  if(!arr.length){seg.innerHTML='<span class="hint" style="padding:4px">동료를 먼저 등록해 주세요</span>';return}
  seg.innerHTML=arr.map((m,i)=>'<button data-meet="'+i+'">'+esc(m.name)+'</button>').join('');
  seg.querySelectorAll('[data-meet]').forEach(b=>b.onclick=()=>{
    b.classList.toggle('on');
  });
}
function isFree(e){return e.t==='off'||e.t==='rest'}
function findMeet(){
  const box=document.getElementById('meetRes');
  const picked=[...document.querySelectorAll('[data-meet].on')].map(b=>Number(b.dataset.meet));
  if(!picked.length){box.innerHTML='<div class="hint" style="padding:8px 2px">동료를 골라 주세요.</div>';return}
  const t=new Date();t.setHours(0,0,0,0);
  const out=[];
  for(let i=0;i<60;i++){
    const d=addD(t,i);
    if(!isFree(entry(d)))continue;
    let ok=true;
    for(const mi of picked){
      const m=S.mates[mi];if(!m){ok=false;break}
      const b=mateEntry(m,d);
      const ov=(m.ov&&m.ov[key(d)])||null;
      const e=ov?{t:ov.t,n:ov.n}:b;
      if(!isFree(e)){ok=false;break}
    }
    if(ok)out.push(d);
  }
  if(!out.length){box.innerHTML='<div class="hint" style="padding:8px 2px">앞으로 60일 안에는 같이 쉬는 날이 없어요.</div>';return}
  const names=picked.map(i=>S.mates[i].name).join(', ');
  box.innerHTML='<div class="hint" style="margin-bottom:8px">'+esc(names)+' 님과 같이 쉬는 날 <b>'+out.length+'일</b></div>'
    +out.slice(0,12).map(d=>'<div class="mr2"><b>'+d.getMonth()+1+'/'+d.getDate()+'</b><span>'
      +WD[d.getDay()]+'요일'+(isHol(key(d))?' · 공휴일':'')+'</span></div>').join('');
}

/* @@SH-SLICE-END@@ */
