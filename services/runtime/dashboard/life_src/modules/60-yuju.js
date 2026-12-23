/* life_src/modules/60-yuju.js — 유주 기록 탭 261217-124
   예방접종·검진 일정, 어린이집 공지 확인, 성장 기록, 사진 기록.
   가족 전용: 공용 비밀번호 잠금, 사진은 NAS 가족 폴더에만 저장(외부 전송 금지).
   일정(접종·검진·공지)은 색 규칙·남은 기간 막대·완료 체크,
   기록(성장·사진)은 이미 남긴 사실이라 놓침/임박 집계에서 빼고 아래에 따로 모은다. */
const YUJU_KINDS = [
  ['vaccine','예방접종·검진'],
  ['growth','성장 기록'],
  ['notice','어린이집 공지'],
  ['photo','사진 기록']
];
const YUJU_ICON = {vaccine:'💉', growth:'📏', notice:'🎒', photo:'📸'};
const YUJU_CAREGIVERS = ['지우','유경','어머니'];
const YUJU_TASK_KINDS = {vaccine:1, notice:1};
let YUJU_KIND = 'all';
let YUJU_FILTER = 'all';

function yujuKindName(k){
  const m=YUJU_KINDS.find(x=>x[0]===k);
  return m?m[1]:'유주 기록';
}
function isYujuTask(it){
  return !!it && it.tab==='yuju' && YUJU_TASK_KINDS[it.kind||'']===1;
}
function yujuCheckLabel(k){
  return k==='notice' ? '공지를 확인했어요' : '접종·검진을 마쳤어요';
}

function openPhotoModal(url, alt){
  const pm=document.getElementById('photoModal');
  const img=document.getElementById('photoModalImg');
  if(!pm || !img) return;
  img.src=url;
  img.alt=alt||'유주 사진 크게 보기';
  pm.classList.add('on');
}

function yujuPhotoHtml(it){
  if(!it.photo) return '';
  const url=API_YUJU_PHOTO+'/'+encodeURIComponent(it.photo);
  return '<div class="yuju-card-photo">'
    +'<img class="yphoto" src="'+esc(url)+'" alt="'+esc(it.title)+'" loading="lazy" data-photo-url="'+esc(url)+'">'
    +'<span class="yuju-badge-nas">🔒 NAS 가족 폴더 보관</span>'
    +'</div>';
}

/* 일정 카드: 색 규칙·남은 기간 막대·담당 가족·완료 체크 */
function yujuTaskHtml(it){
  const st=stateOf(it), pct=barPct(it), k=it.kind||'vaccine';
  return '<div class="it s-'+st+'" data-id="'+esc(it.id)+'">'
    +'<button class="ck'+(it.done?' on':'')+'" data-act="toggle" data-id="'+esc(it.id)+'" aria-label="'+esc(yujuCheckLabel(k))+'" title="'+esc(yujuCheckLabel(k))+'">'+(it.done?'✓':'')+'</button>'
    +'<div class="mid">'
    +'<span class="who">'+YUJU_ICON[k]+' '+esc(yujuKindName(k))+(it.who?' · 담당 '+esc(it.who):'')+'</span>'
    +'<b class="ttl">'+esc(it.title)+'</b>'
    +(it.note?'<div class="note">'+esc(it.note)+'</div>':'')
    +'<div class="meta"><span>'+(it.date?fmtDate(it.date):'날짜 없음')+'</span>'
    +(it.date?'<span class="dd">'+ddayText(it)+'</span>':'')
    +'</div>'
    +(it.date?'<div class="bar"><i style="width:'+pct+'%"></i></div>':'')
    +yujuPhotoHtml(it)
    +'</div>'
    +'<button class="delbtn" data-act="delete" data-id="'+esc(it.id)+'" type="button">삭제</button>'
    +'</div>';
}

/* 기록 카드: 이미 남긴 성장·사진 — 체크 없이 값과 날짜만 */
function yujuRecordHtml(it){
  const k=it.kind||'growth';
  const bits=[];
  if(it.height_cm!=null && it.height_cm!=='') bits.push('키 '+esc(it.height_cm)+'cm');
  if(it.weight_kg!=null && it.weight_kg!=='') bits.push('몸무게 '+esc(it.weight_kg)+'kg');
  return '<div class="it s-record" data-id="'+esc(it.id)+'">'
    +'<div class="mid">'
    +'<span class="who">'+YUJU_ICON[k]+' '+esc(yujuKindName(k))+(it.who?' · 담당 '+esc(it.who):'')+'</span>'
    +'<b class="ttl">'+esc(it.title)+'</b>'
    +(bits.length?'<div>'+bits.map(g=>'<span class="growth-pill">'+g+'</span>').join('')+'</div>':'')
    +(it.note?'<div class="note">'+esc(it.note)+'</div>':'')
    +'<div class="meta"><span>'+(it.date?fmtDate(it.date):'날짜 없음')+'</span><span>기록</span></div>'
    +yujuPhotoHtml(it)
    +'</div>'
    +'<button class="delbtn" data-act="delete" data-id="'+esc(it.id)+'" type="button">삭제</button>'
    +'</div>';
}

function renderYuju(){
  const box=document.getElementById('yujuRoot'); if(!box) return;
  const all=ITEMS.filter(it=>it.tab==='yuju');
  const tasks=all.filter(isYujuTask);
  const records=all.filter(it=>!isYujuTask(it));
  const c=countsOf(tasks);
  const kf=YUJU_KIND, f=YUJU_FILTER;

  let shownTasks = tasks;
  if(kf!=='all' && YUJU_TASK_KINDS[kf]===1) shownTasks = tasks.filter(it=>(it.kind||'vaccine')===kf);
  else if(kf!=='all') shownTasks = [];
  if(f!=='all') shownTasks = shownTasks.filter(it=>stateOf(it)===f);

  let shownRecords = records;
  if(kf==='growth' || kf==='photo') shownRecords = records.filter(it=>(it.kind||'growth')===kf);
  else if(kf!=='all' && YUJU_TASK_KINDS[kf]===1) shownRecords = [];
  /* 기록은 최근 것부터 */
  shownRecords = shownRecords.slice().sort((a,b)=>String(b.date||'').localeCompare(String(a.date||'')));

  /* 성장 최신값·사진 수·미확인 공지 — 모두 같은 목록에서 센다(단일 출처) */
  const growthList=records.filter(it=>it.kind==='growth' && (it.height_cm!=null || it.weight_kg!=null))
    .slice().sort((a,b)=>String(b.date||'').localeCompare(String(a.date||'')));
  const latestG=growthList[0]||null;
  const gText=latestG
    ? ((latestG.height_cm!=null?latestG.height_cm+'cm':'')+(latestG.height_cm!=null&&latestG.weight_kg!=null?' · ':'')+(latestG.weight_kg!=null?latestG.weight_kg+'kg':''))
    : '기록 없음';
  const photoCount=all.filter(it=>!!it.photo).length;
  const noticeOpen=tasks.filter(it=>it.kind==='notice' && !it.done).length;
  const taskSum=c.missed+c.soon+c.later+c.done;

  let h='';
  /* 색 규칙 요약 — 일정(접종·검진·공지)만 센다 */
  h+='<div class="sum">';
  ['missed','soon','later','done'].forEach(k=>{
    h+='<button class="sumc s-'+k+(c[k]?' on':'')+(f===k?' sel':'')+'" data-f="'+k+'" type="button"><b>'+c[k]+'</b><span>'+ST_TEXT[k]+'</span></button>';
  });
  h+='</div>';
  h+='<div class="hint3">챙길 일정 '+taskSum+'건 · 보기 '+(f==='all'?'전체':ST_TEXT[f])+' '+shownTasks.length+'건 · 남긴 기록 '+records.length+'건 · 가족 전용</div>';

  /* 성장·사진·공지 한눈 요약 */
  h+='<div class="protline">📏 최근 성장 <b>'+esc(gText)+'</b> · 📸 NAS 사진 <b>'+photoCount+'장</b> · 🎒 미확인 공지 <b>'+noticeOpen+'건</b></div>';

  /* 종류 필터 */
  h+='<div class="catrow">';
  h+='<button class="catchip'+(kf==='all'?' on':'')+'" data-yk="all" type="button">전체</button>';
  YUJU_KINDS.forEach(([k,n])=>{
    h+='<button class="catchip'+(kf===k?' on':'')+'" data-yk="'+k+'" type="button">'+YUJU_ICON[k]+' '+n+'</button>';
  });
  h+='</div>';

  /* 추가 폼 */
  h+='<details class="addbox" id="addYujuBox"><summary>+ 유주 기록 추가</summary>'
    +'<div class="frm">'
    +'<div class="row2">'
    +'<select id="yKind">'+YUJU_KINDS.map(([k,n])=>'<option value="'+k+'">'+YUJU_ICON[k]+' '+n+'</option>').join('')+'</select>'
    +'<input id="yDate" type="date" value="'+todayIso()+'">'
    +'</div>'
    +'<input id="yTitle" placeholder="제목 (예: 일본뇌염 예방접종, 어린이집 소풍)" maxlength="80">'
    +'<div class="row2" id="yWhoRow">'
    +'<select id="yWho">'+YUJU_CAREGIVERS.map(w=>'<option value="'+w+'">'+WHO_ICON[w]+' 담당 '+w+'</option>').join('')+'</select>'
    +'<input id="yNote" placeholder="메모·준비물 (선택)" maxlength="140">'
    +'</div>'
    +'<div class="row2" id="yGrowthRow" style="display:none">'
    +'<input id="yHeight" type="number" step="0.1" min="20" max="220" placeholder="키 (cm)">'
    +'<input id="yWeight" type="number" step="0.1" min="1" max="150" placeholder="몸무게 (kg)">'
    +'</div>'
    +'<div class="filebox" id="yPhotoRow" style="display:none">'
    +'<label for="yPhotoFile">📸 사진 올리기 (NAS 가족 폴더 전용 · 외부 전송 없음)</label>'
    +'<input id="yPhotoFile" type="file" accept="image/jpeg,image/png,image/webp,image/gif">'
    +'<img id="yPhotoPrev" class="yprev" alt="선택한 사진 미리보기">'
    +'</div>'
    +'<button class="btn pri" id="yBtn" type="button">저장</button>'
    +'</div></details>';

  /* 일정 목록 */
  if(kf==='all' || YUJU_TASK_KINDS[kf]===1){
    const secTitle = kf==='all' ? '챙길 일정' : yujuKindName(kf);
    h+='<h3 class="sec'+(f!=='all'?' s-'+f:'')+'">'+esc(secTitle)+' '+shownTasks.length+'</h3>';
    const list=sortItems(shownTasks);
    if(!list.length){
      h+='<div class="empty">'+(tasks.length?'이 조건에 맞는 일정이 없어요.':'아직 챙길 일정이 없어요. «+ 유주 기록 추가»에서 예방접종·검진이나 어린이집 공지를 넣어 주세요.')+'</div>';
    } else {
      h+='<div class="lst">'+list.map(yujuTaskHtml).join('')+'</div>';
    }
  }

  /* 기록 목록 */
  if(kf==='all' || YUJU_TASK_KINDS[kf]!==1){
    const recTitle = (kf==='all') ? '남긴 기록' : yujuKindName(kf);
    h+='<h3 class="sec">'+esc(recTitle)+' '+shownRecords.length+'</h3>';
    if(!shownRecords.length){
      h+='<div class="empty">'+(records.length?'이 조건에 맞는 기록이 없어요.':'아직 성장·사진 기록이 없어요. 키·몸무게나 사진을 남겨 두면 여기에 쌓여요.')+'</div>';
    } else {
      h+='<div class="lst">'+shownRecords.map(yujuRecordHtml).join('')+'</div>';
    }
  }
  box.innerHTML=h;

  /* 이벤트 바인딩 */
  box.querySelectorAll('[data-f]').forEach(b=>{
    b.onclick=()=>{ YUJU_FILTER=(YUJU_FILTER===b.dataset.f?'all':b.dataset.f); renderYuju(); };
  });
  box.querySelectorAll('[data-yk]').forEach(b=>{
    b.onclick=()=>{ YUJU_KIND=b.dataset.yk; renderYuju(); };
  });
  box.querySelectorAll('.yphoto').forEach(img=>{
    img.onclick=()=>openPhotoModal(img.dataset.photoUrl, img.alt);
    img.onerror=()=>{
      const err=document.createElement('div');
      err.className='yphoto-err';
      err.textContent='사진을 불러오지 못했어요 (NAS 가족 폴더 연결 또는 잠금 상태를 확인해 주세요)';
      img.replaceWith(err);
    };
  });

  const ykEl=document.getElementById('yKind');
  const syncKindFields=()=>{
    const k=ykEl?ykEl.value:'vaccine';
    const gr=document.getElementById('yGrowthRow');
    const pr=document.getElementById('yPhotoRow');
    if(gr) gr.style.display=(k==='growth')?'flex':'none';
    if(pr) pr.style.display=(k==='photo'||k==='growth')?'flex':'none';
  };
  if(ykEl){ ykEl.onchange=syncKindFields; syncKindFields(); }

  const pf=document.getElementById('yPhotoFile');
  if(pf){
    pf.onchange=async()=>{
      const prev=document.getElementById('yPhotoPrev');
      if(!pf.files || !pf.files[0]){
        if(prev){ prev.src=''; prev.classList.remove('on'); }
        return;
      }
      try{
        const u=await readFileAsDataUrl(pf.files[0]);
        if(prev){ prev.src=u; prev.classList.add('on'); }
      }catch(e){ toast('사진 미리보기를 열지 못했어요'); }
    };
  }

  const yb=document.getElementById('yBtn');
  if(yb) yb.onclick=async()=>{
    const kind=document.getElementById('yKind').value;
    const title=document.getElementById('yTitle').value.trim();
    const date=document.getElementById('yDate').value;
    const who=document.getElementById('yWho').value;
    const note=document.getElementById('yNote').value.trim();
    const hVal=document.getElementById('yHeight').value.trim();
    const wVal=document.getElementById('yWeight').value.trim();
    const fileInput=document.getElementById('yPhotoFile');
    if(!title){ toast('제목을 넣어 주세요'); return; }
    if((kind==='vaccine'||kind==='notice') && !date){ toast('날짜를 넣어 주세요'); return; }
    yb.disabled=true;
    let photoName='';
    if(fileInput && fileInput.files && fileInput.files[0]){
      const up=await uploadYujuPhoto(fileInput.files[0]);
      if(!up){ yb.disabled=false; return; }
      photoName=up.filename||'';
    }
    const r=await postItem({
      action:'add', tab:'yuju', kind:kind, title:title, date:date||'',
      who:who, note:note,
      height_cm:hVal?Number(hVal):null,
      weight_kg:wVal?Number(wVal):null,
      photo:photoName
    });
    yb.disabled=false;
    if(r) toast('유주 기록을 저장했어요');
  };

  bindListClicks(box);
}
