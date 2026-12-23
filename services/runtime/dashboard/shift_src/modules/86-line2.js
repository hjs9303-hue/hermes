/* --- 원문 5355-5491행: 부산 2호선 노선도·열번 위치 --- */
/* 261217-9927: 2호선 전체 노선도(장산↔양산) + 열번 위치 추적.
   자료원 1순위: /shift-app/api/line2/timetable (부산교통공사 공공데이터 캐시)
   자료원 2순위: shift_dia.json 의 다이아 구간(열번·출발·도착) — 키 입력 전에도 동작. */
const LINE2_STN=['장산','중동','해운대','동백','벡스코','센텀시티','민락','수영','광안','금련산','남천','경성대·부경대','대연','못골','지게골','문현','국제금융센터·부산은행','전포','서면','부암','가야','동의대','개금','냉정','주례','감전','사상','모덕','덕포','모라','구남','구명','덕천','수정','화명','율리','동원','금곡','호포','증산','부산대양산캠퍼스','남양산','양산','양산중앙'];
const LINE2_IX={};LINE2_STN.forEach((s,i)=>LINE2_IX[s]=i);
const LINE2_SEG_MIN=2.1;
let LINE2_API=null, LINE2_API_AT=0, LINE2_TIMER=null;

function _l2Obj(x){return !!x&&typeof x==='object'&&!Array.isArray(x)?x:null;}
function _l2Arr(x){return Array.isArray(x)?x:[];}
function _l2Str(x){return typeof x==='string'?x:(typeof x==='number'&&isFinite(x)?String(x):'');}
function _l2Esc(x){return _l2Str(x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function line2Min(t){const s=_l2Str(t).trim();const m=/^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(s);if(!m)return NaN;const h=+m[1],mi=+m[2],se=m[3]?+m[3]:0;if(h>27||mi>59||se>59)return NaN;return h*60+mi+se/60;}
function line2Hm(m){if(!isFinite(m))return '--:--';m=((m%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(Math.floor(m%60)).padStart(2,'0');}
function line2NowMin(){const d=new Date();return d.getHours()*60+d.getMinutes()+d.getSeconds()/60;}
function line2Short(s){s=_l2Str(s);/* 261220-S2152C: 역이름 도우미가 없거나 던지면 원래 이름으로 그린다 */try{if(s==='양산')return stnLabel('yangsan');if(s==='광안')return stnLabel('gwangan');if(s==='호포')return stnLabel('hopo');if(s==='장산')return stnLabel('jangsan');}catch(e){return s;}return s.replace('경성대·부경대','경성대').replace('국제금융센터·부산은행','국금센터').replace('부산대양산캠퍼스','부대양산');}
/* 261221-F03B 강차 안내: 지우님 결재(2026-12-20 22:41) 승차 강차는 호포·광안만 안내한다.
   장산·양산 종착은 회차·입고라 강차로 안내하지 않는다(66-dia diaIsGyodae와 같은 기준). */
function line2IsDropStn(s){return s==='호포'||s==='광안';}
function line2DropInfo(mine,now){
  mine=_l2Obj(mine); if(!mine||!line2IsDropStn(_l2Str(mine.to)))return null;
  const arr=line2Min(mine.arr); if(!isFinite(arr))return null;
  const n=isFinite(now)?now:line2NowMin();
  const remain=Math.round(((arr-n)%1440+1440)%1440);
  if(remain>720)return null; /* 이미 지난 강차는 안내하지 않는다 */
  return {stn:_l2Str(mine.to),at:line2Hm(arr),remain:remain,
    remainTxt:remain>=60?Math.floor(remain/60)+'시간 '+(remain%60)+'분':remain+'분'};
}

/* 열차 한 대의 지금 위치: dep~arr 구간에서 now 의 비율 */
function line2Place(tr,now){
  tr=_l2Obj(tr);if(!tr||!isFinite(now))return null;
  let dep=line2Min(tr.dep),arr=line2Min(tr.arr);
  if(!isFinite(dep)||!isFinite(arr))return null;
  if(arr<=dep)arr+=1440;
  let n=now;
  while(n<dep-720)n+=1440;
  while(n>arr+720)n-=1440;
  if(n<dep||n>arr)return null;
  const span=Math.max(arr-dep,0.5);
  const p=(n-dep)/span;
  const a=LINE2_IX[tr.from],b=LINE2_IX[tr.to];
  if(a==null||b==null)return null;
  const dir=b<a?'장산역(상선)':'양산중앙역(하선)';const lane=b<a?'up':'down';
  const lo=Math.min(a,b),hi=Math.max(a,b);
  const x=lo+(hi-lo)*p;
  const nextIx=b<a?Math.max(Math.floor(x),b):Math.min(Math.ceil(x),b);
  const nextStn=LINE2_STN[nextIx]||tr.to;
  const eta=Math.max(0,Math.round(Math.abs(nextIx-x)*LINE2_SEG_MIN));
  if(!isFinite(x))return null;
  return {train:_l2Str(tr.train),from:_l2Str(tr.from),to:_l2Str(tr.to),dir:dir,lane:lane,ix:x,nextStn:nextStn,eta:eta,
          board:!!tr.board,dep:line2Hm(dep),arr:line2Hm(arr)};
}

/* 다이아 구간 → 열차 목록 (중복 열번 합치기) */
function line2FromDia(dt){
  if(typeof DIA_D==='undefined'||!_l2Obj(DIA_D))return [];
  const _dt=new Date(dt); if(_dt.getHours()<4)_dt.setDate(_dt.getDate()-1); /* 새벽 첫차 전에는 전날 시간표 기준 */
  const kind=(typeof diaKindKey==='function')?diaKindKey(_dt):'weekday';
  const seen={},out=[];
  ['gwangan','hopo'].forEach(off=>{
    const by=_l2Obj(DIA_D[off])?_l2Obj(DIA_D[off][kind]):null;if(!by)return;
    Object.keys(by).forEach(n=>{
      const legs=_l2Arr(_l2Obj(by[n])?by[n].legs:null);
      legs.forEach(l=>{
        l=_l2Obj(l);if(!l||!_l2Str(l.train)||!_l2Str(l.fromStation)||!_l2Str(l.toStation))return;
        if(LINE2_IX[l.fromStation]==null||LINE2_IX[l.toStation]==null)return;
        if(!isFinite(line2Min(l.dep))||!isFinite(line2Min(l.arr)))return;
        /* 원자료는 출발·도착이 뒤집힌 행이 있다(261216-268 _swap 규칙과 같게 보정) */
        let dep=l.dep,arr=l.arr,fr=l.fromStation,to=l.toStation;
        const _dur=((line2Min(arr)-line2Min(dep))%1440+1440)%1440;
        const _rdur=((line2Min(dep)-line2Min(arr))%1440+1440)%1440;
        if(_rdur<_dur&&_rdur<180){const t=dep;dep=arr;arr=t;const s=fr;fr=to;to=s;}
        const span=((line2Min(arr)-line2Min(dep))%1440+1440)%1440;
        if(span<0.5||span>120)return;   // 2호선 전 구간은 90분 안쪽 — 넘으면 잘못된 행
        const k=String(l.train)+'|'+dep;
        if(seen[k])return;seen[k]=1;
        out.push({train:String(l.train),from:fr,to:to,dep:dep,arr:arr,board:!!l.board,num:String(n)});
      });
    });
  });
  return out;
}
function line2Trains(){
  const dt=new Date(), now=line2NowMin();
  let src='교번표 다이아', list=line2FromDia(dt);
  if(_l2Obj(LINE2_API)&&_l2Arr(LINE2_API.trains).length){src='공공데이터 시각표';list=_l2Arr(LINE2_API.trains);}
  const placed=[];
  list.forEach(tr=>{const p=line2Place(tr,now);if(p)placed.push(p);});
  placed.sort((a,b)=>a.ix-b.ix);
  return {src:src,trains:placed,now:now};
}
/* 내 열번: 오늘 내 근무의 승차 구간 */
function line2MyTrain(dt){
  /* 261220-AA066: 휴일·비번에는 내 열번을 표시하지 않는다 — 근무(주간·야간) 있는 날만 */
  let e=null; try{ e=(typeof entry==='function')?_l2Obj(entry(dt)):null; }catch(_){ e=null; }
  const myT=(e&&(e.t==='day'||e.t==='night'))?true:false;
  if(!myT)return null;
  const myNum=(e.n!=null)?String(e.n):'';
  const all=line2FromDia(dt).filter(t=>t.board);
  if(!all.length)return null;
  let list=all.filter(t=>!myNum||t.num===myNum);
  if(!list.length)list=all;
  const now=line2NowMin();
  let best=null;
  list.forEach(t=>{const p=line2Place(t,now);if(p&&!best)best=p;});
  if(best)return best;
  /* 지나간 열차는 표기하지 않는다 — 남은(앞으로 출발) 승차 열번 중 가장 가까운 것만 */
  let cand=null;
  list.forEach(t=>{const d=line2Min(t.dep);if(!isFinite(d))return;const gap=((d-now)%1440+1440)%1440;if(gap>720)return;if(!cand||gap<cand.gap)cand={gap:gap,t:t};});
  if(!cand)return null;
  return {train:cand.t.train,from:cand.t.from,to:cand.t.to,dir:(LINE2_IX[cand.t.to]<LINE2_IX[cand.t.from])?'장산역(상선)':'양산중앙역(하선)',lane:(LINE2_IX[cand.t.to]<LINE2_IX[cand.t.from])?'up':'down',ix:LINE2_IX[cand.t.from]||0,nextStn:cand.t.from,eta:Math.round(cand.gap),board:true,dep:line2Hm(line2Min(cand.t.dep)),arr:line2Hm(line2Min(cand.t.arr)),wait:Math.round(cand.gap)};
}

function renderLine2(){
  const box=document.getElementById('line2Body');if(!box)return;
  const st=line2Trains(), mine=line2MyTrain(new Date());
  const W=Math.max(LINE2_STN.length*46,1600), H=276; /* muse4: 폰 가독성 — 역 간격 확대 */
  const x0=28,step=(W-56)/(LINE2_STN.length-1), yUp=72, yDown=166, y=208;
  let svg='<svg viewBox="0 0 '+W+' '+H+'" width="'+W+'" height="'+H+'" style="display:block;max-width:none;width:'+W+'px;height:'+H+'px">'; /* muse4: 전역 max-width:100%가 노선도를 눌러 글자가 2px가 되던 것 차단 */
  svg+='<line x1="'+x0+'" y1="'+yUp+'" x2="'+(x0+step*(LINE2_STN.length-1))+'" y2="'+yUp+'" stroke="#3a7bd5" stroke-width="5" stroke-linecap="round"/>'
    +'<line x1="'+x0+'" y1="'+yDown+'" x2="'+(x0+step*(LINE2_STN.length-1))+'" y2="'+yDown+'" stroke="#c96442" stroke-width="5" stroke-linecap="round"/>'
    +'<text x="'+x0+'" y="20" font-size="14" font-weight="800" fill="#3a7bd5">상선 · 장산역(상선) 방면</text>'
    +'<text x="'+x0+'" y="'+(yDown-44)+'" font-size="14" font-weight="800" fill="#c96442">하선 · 양산중앙역(하선) 방면</text>';
  LINE2_STN.forEach((s,i)=>{
    const x=x0+step*i;
    const end=(i===0||i===LINE2_STN.length-1);
    if(line2IsDropStn(s)){ /* 261221-F03B 강차역(호포·광안만) 테두리 표시 */
      svg+='<circle cx="'+x+'" cy="'+yUp+'" r="8.5" fill="none" stroke="#c96442" stroke-width="2"/>'
        +'<circle cx="'+x+'" cy="'+yDown+'" r="8.5" fill="none" stroke="#c96442" stroke-width="2"/>';
    }
    svg+='<circle cx="'+x+'" cy="'+yUp+'" r="'+(end?5.5:3.5)+'" fill="#fff" stroke="#5b7089" stroke-width="2"/>'
      +'<circle cx="'+x+'" cy="'+yDown+'" r="'+(end?5.5:3.5)+'" fill="#fff" stroke="#5b7089" stroke-width="2"/>'
      +'<text x="'+x+'" y="'+(y+14)+'" text-anchor="end" font-size="13" font-weight="'+(end?800:600)+'" fill="#334155" transform="rotate(-55 '+x+' '+(y+14)+')">'+(201+i)+' '+line2Short(s)+'</text>';
  });
  /* 261220-AA066: 열번 글씨가 가까우면 겹친다 — 선 위·아래 두 줄로 번갈아 놓고, 두 줄 다 막히면(내 열번이 아니면) 글씨는 생략 */
  const mineTrain=mine?String(mine.train):'';
  const labelGap=Math.max(30,step*0.95);
  const lastX={up:[-1e9,-1e9],down:[-1e9,-1e9]};
  const ordered=_l2Arr(st.trains).filter(t=>_l2Obj(t)&&isFinite(t.ix)).slice().sort((a,b)=>{
    const ma=(mine&&a.train===mineTrain)?1:0, mb=(mine&&b.train===mineTrain)?1:0;
    return (mb-ma)||(a.ix-b.ix);
  });
  ordered.forEach(t=>{
    const x=x0+step*t.ix;
    const isMine=mine&&mine.train===t.train;
    const ly=(t.lane==='down')?yDown:yUp;
    const tyUp=ly-14, tyDn=(ly===yDown)?ly+20:ly+22;
    const L=lastX[t.lane];
    let tier=-1;
    if(x-L[0]>=labelGap)tier=0;
    else if(x-L[1]>=labelGap)tier=1;
    if(tier<0&&isMine){ tier=(x-L[0]>=x-L[1])?0:1; }
    if(tier>=0){
      L[tier]=x;
      const ty=tier===0?tyUp:tyDn;
      svg+='<text x="'+x+'" y="'+ty+'" text-anchor="middle" font-size="'+(isMine?14:13)+'" font-weight="'+(isMine?800:700)+'" fill="'+(isMine?'#e11d48':'#111827')+'" stroke="#fff" stroke-width="3" paint-order="stroke">'+_l2Esc(t.train)+'</text>';
    }
    svg+='<g><circle cx="'+x+'" cy="'+ly+'" r="'+(isMine?11:9)+'" fill="'+(isMine?'#e11d48':'#111827')+'" fill-opacity="0.18"/><circle cx="'+x+'" cy="'+ly+'" r="'+(isMine?8:6.5)+'" fill="'+(isMine?'#e11d48':'#111827')+'" stroke="#fff" stroke-width="2.5"/></g>';
  });
  svg+='</svg>';
  const rows=_l2Arr(st.trains).filter(t=>_l2Obj(t)&&isFinite(t.ix)).slice(0,14).map(t=>{
    const isMine=mine&&mine.train===t.train;
    return '<div style="display:flex;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid var(--line);font-size:12.5px">'
      +'<span style="font-weight:'+(isMine?800:600)+';color:'+(isMine?'var(--accent)':'inherit')+'">'+_l2Esc(t.train)+(isMine?' · 내 열번':'')+'</span>'
      +'<span style="flex:1;text-align:left;color:var(--ink-3)">'+_l2Esc(line2Short(t.from))+' → '+_l2Esc(line2Short(t.to))+' · '+_l2Esc(t.dir)+'</span>'
      +'<span>'+_l2Esc(line2Short(t.nextStn))+' <b>'+(t.eta<=0?'도착':t.eta+'분')+'</b></span></div>';
  }).join('');
  const drop=line2DropInfo(mine,st.now);
  const dropHtml=drop?'<br><b style="color:var(--accent)">'+_l2Esc(line2Short(drop.stn))+' 강차 '+_l2Esc(drop.at)+'</b> · 강차까지 <b>'+_l2Esc(drop.remainTxt)+'</b>':'';
  const mineHtml=mine
    ? '<div class="card" style="margin:10px 0"><h3>내 열번</h3><div class="in" style="font-size:13px;line-height:1.7">'
      +'<b style="font-size:15px">'+_l2Esc(mine.train)+'</b> · '+_l2Esc(line2Short(mine.from))+' → '+_l2Esc(line2Short(mine.to))+' · '+_l2Esc(mine.dir)+'<br>'
      +(mine.wait!=null?'출발까지 <b>'+(mine.wait>=60?Math.floor(mine.wait/60)+'시간 '+(mine.wait%60)+'분':mine.wait+'분')+'</b> ('+_l2Esc(mine.dep)+')':'다음 역 <b>'+_l2Esc(line2Short(mine.nextStn))+'</b> '+(mine.eta<=0?'도착':mine.eta+'분'))+dropHtml+'</div></div>'
    : '<div class="hint" style="margin:10px 0">오늘 내 근무에 승차 구간이 없어요.</div>';
  box.innerHTML='<div class="card"><h3>2호선 노선도 · 열번 위치 (상선 장산역 · 하선 양산중앙역)</h3><div class="in">'
    +'<div onclick="line2Zoom(this)" title="눌러서 크게 보기" style="overflow-x:auto;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain;cursor:zoom-in">'+svg+'</div>'
    +'<div class="hint" style="margin-top:6px">지금 운행 중 <b>'+_l2Arr(st.trains).length+'대</b> · 자료: '+_l2Esc(st.src)+' · '+line2Hm(st.now)+' 기준 · 테두리 역은 강차역(호포·광안) · 옆으로 밀어 보세요 · 노선도를 누르면 크게 봐요</div>'
    +'</div></div>'+mineHtml
    +'<div class="card"><h3>운행 중인 열번</h3><div class="in">'+(rows||'<div class="hint">지금 잡히는 열번이 없어요.</div>')+'</div></div>';
}

function line2Zoom(wrap){ /* muse4: 노선도 탭하면 전체화면 크게 보기 */
  try{
    var old=document.getElementById('line2ZoomOv'); if(old){old.remove();return;}
    var src=wrap&&wrap.querySelector('svg'); if(!src)return;
    var ov=document.createElement('div'); ov.id='line2ZoomOv';
    ov.style.cssText='position:fixed;inset:0;z-index:9999;background:rgba(20,18,16,.94);display:flex;flex-direction:column';
    ov.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center;padding:14px 16px;color:#fff;font-size:15px;font-weight:700"><span>2호선 노선도 · 옆으로 밀어 보세요</span><button type="button" aria-label="닫기" style="min-width:44px;min-height:44px;border:0;border-radius:12px;background:#fff;color:#111;font-size:16px;font-weight:800">닫기</button></div>'
      +'<div style="flex:1;overflow:auto;-webkit-overflow-scrolling:touch;background:#fff;margin:0 10px 14px;border-radius:14px;padding:18px 6px"></div>';
    var clone=src.cloneNode(true);
    clone.setAttribute('width','2400'); clone.setAttribute('height','297');
    clone.style.cssText='display:block;max-width:none;width:2400px;height:297px';
    ov.lastChild.appendChild(clone);
    ov.querySelector('button').onclick=function(){ov.remove();};
    ov.addEventListener('click',function(e){if(e.target===ov)ov.remove();});
    document.body.appendChild(ov);
    var mine=ov.querySelector('svg'); if(mine)ov.lastChild.scrollLeft=0;
  }catch(e){}
}
function line2Load(){
  const box=document.getElementById('line2Body');
  if(box&&!box.dataset.done){box.innerHTML='<div class="hint" style="padding:16px">2호선 자료를 불러오는 중…</div>';}
  /* 261220-S2152C: fetch 동기 던짐도 finally로 보내 다이아 기준 렌더와 타이머를 잇는다 */
  Promise.resolve().then(()=>fetch('/shift-app/api/line2/timetable',{cache:'no-cache'}))
    .then(r=>r.ok?r.json():null).then(d=>{if(_l2Obj(d)&&d.ok&&_l2Arr(d.trains).length){LINE2_API=d;LINE2_API_AT=Date.now();}})
    .catch(()=>{}).finally(()=>{if(box&&box.dataset)box.dataset.done='1';try{renderLine2();}catch(e){}});
  if(LINE2_TIMER)clearInterval(LINE2_TIMER);
  LINE2_TIMER=setInterval(()=>{try{if(document.getElementById('pane-line2').classList.contains('on'))renderLine2();}catch(e){}},30000);
}
/* @@SH-SLICE-END@@ */
