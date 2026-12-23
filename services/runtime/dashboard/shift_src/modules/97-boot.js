/* --- 원문 6589-7030행: 달력 슬라이드·토스트·엑셀 업로드·부트 --- */
/* ── 달력 좌우 슬라이드 ───────────────────── */
(function initSwipe(){
  const main=document.querySelector('main');
  if(!main)return;
  let sx=0,sy=0,st=0,moved=false,inCal=false;
  main.addEventListener('touchstart',e=>{
    if(e.touches.length!==1)return;
    sx=e.touches[0].clientX;sy=e.touches[0].clientY;st=Date.now();moved=false;
    /* 261222-SWIPE1: 달 이동은 달력 격자 안에서 시작한 밀기만 */
    inCal=!!(e.target&&e.target.closest&&e.target.closest('.cal'));
  },{passive:true});
  main.addEventListener('touchmove',e=>{
    if(e.touches.length!==1)return;
    const dx=e.touches[0].clientX-sx,dy=e.touches[0].clientY-sy;
    if(Math.abs(dx)>12&&Math.abs(dx)>Math.abs(dy)*1.6)moved=true;
  },{passive:true});
  main.addEventListener('touchend',e=>{
    if(!moved||!inCal)return;
    const cur=document.querySelector('.pane.on');
    if(!cur||cur.id!=='pane-cal')return;
    const dx=e.changedTouches[0].clientX-sx;
    if(Math.abs(dx)<56)return;
    viewM+=(dx<0?1:-1);
    if(viewM>11){viewM=0;viewY++}
    if(viewM<0){viewM=11;viewY--}
    renderCal();
    main.scrollTop=0;
    toast(viewY+'. '+String(viewM+1).padStart(2,'0'));
  },{passive:true});
})();

let toastT;
function toast(msg){
  const t=document.getElementById('toast');
  if(!t)return;
  t.textContent=msg;t.classList.add('on');
  clearTimeout(toastT);toastT=setTimeout(()=>t.classList.remove('on'),2100);
}

function _setOfflineBadge(isOff){
  try{
    var b=document.getElementById('shiftOfflineBadge');
    if(isOff){
      if(!b){
        var ttl=document.querySelector('header .ttl');
        if(ttl){
          b=document.createElement('span');
          b.id='shiftOfflineBadge';
          b.textContent='오프라인 저장본';
          b.style.cssText='display:inline-block;margin-left:6px;padding:2px 7px;border-radius:999px;font-size:10.5px;font-weight:700;background:#b45309;color:#fff;vertical-align:middle';
          var sub=document.getElementById('hSub');
          if(sub) sub.appendChild(b); else ttl.appendChild(b);
        }
      }
      if(b) b.style.display='inline-block';
    }else if(b){
      b.style.display='none';
    }
  }catch(e){}
}

function _saveOfflineSnapshot(){
  try{
    if(!DATA) return;
    var days30={};
    var now=new Date();
    for(var i=0;i<30;i++){
      var d=new Date(now.getFullYear(),now.getMonth(),now.getDate()+i);
      var k=key(d);
      if(typeof entry==='function') days30[k]=entry(d);
    }
    localStorage.setItem('shiftApp.offline30', JSON.stringify({
      ts:Date.now(), data:DATA, dia:DIA_D||null, days30:days30
    }));
  }catch(e){}
}

function _loadOfflineSnapshot(){
  try{
    var raw=localStorage.getItem('shiftApp.offline30');
    if(!raw) return false;
    var snap=JSON.parse(raw);
    if(!snap||!snap.data) return false;
    DATA=snap.data;
    ST=DATA.st||{};
    STK=DATA.stK||null;
    PAT={gwangan:DATA.gwangan,hopo:DATA.hopo};
    START=DATA.start||'2026-05-31';
    SERV_OV=DATA.ov||{};
    TR=DATA.tr||{};
    SUBWAY=DATA.subway||null;
    COMMUTE=DATA.commute||null;
    DIA_D=snap.dia||null;
    return true;
  }catch(e){ return false; }
}

function _applyDiaData(d){
  DIA_D=d;
  const _hm=t=>{const m=/^(\d{1,2}):([0-5]\d)(?::[0-5]\d)?$/.exec(typeof t==='string'?t.trim():'');return m?String(Number(m[1])).padStart(2,'0')+':'+m[2]:t;};
  Object.values(DIA_D||{}).forEach(off=>Object.values(off||{}).forEach(by=>Object.values(by||{}).forEach(rec=>{
    if(rec&&Array.isArray(rec.legs))rec.legs.forEach(l=>{l.dep=_hm(l.dep);l.arr=_hm(l.arr);});
    if(rec&&Array.isArray(rec.marks))rec.marks.forEach(mk=>{mk.at=_hm(mk.at);});
  })));
}

async function _resyncOnline(){
  try{
    if(navigator.onLine===false) return;
    const r=await fetch('/shift-app/data.json',{cache:'no-cache'});
    if(!r.ok) return;
    const isOff=r.headers.get('X-Shift-Offline')==='1';
    DATA=await r.json();
    ST=DATA.st||{}; STK=DATA.stK||null;
    PAT={gwangan:DATA.gwangan,hopo:DATA.hopo};
    START=DATA.start||'2026-05-31'; SERV_OV=DATA.ov||{};
    TR=DATA.tr||{}; SUBWAY=DATA.subway||null; COMMUTE=DATA.commute||null;
    try{const _dr=await fetch('/shift-app/dia.json',{cache:'no-cache'});if(_dr.ok)_applyDiaData(await _dr.json());}catch(e){}
    _saveOfflineSnapshot();
    _setOfflineBadge(isOff);
    try{if(typeof window._shiftUserSyncPull==='function')window._shiftUserSyncPull();}catch(e){}
    try{if(navigator.serviceWorker&&navigator.serviceWorker.controller)navigator.serviceWorker.controller.postMessage({type:'REFRESH_DATA'});}catch(e){}
    try{renderCal();renderHero();renderHomeMemo();}catch(e){}
  }catch(e){}
}

window.addEventListener('offline',()=>_setOfflineBadge(true));
window.addEventListener('online',()=>{ _resyncOnline(); });

async function boot(){
  try{loadState();}catch(e){}
  try{fontApply();}catch(e){}
  let _usedOffline=false;
  try{
    const r=await fetch('/shift-app/data.json',{cache:'no-cache'});
    if(r.headers.get('X-Shift-Offline')==='1') _usedOffline=true;
    DATA=await r.json();
    ST=DATA.st||{};
    STK=DATA.stK||null;
    PAT={gwangan:DATA.gwangan,hopo:DATA.hopo};
    START=DATA.start||'2026-05-31';
    SERV_OV=DATA.ov||{};
    TR=DATA.tr||{};
    SUBWAY=DATA.subway||null;
    COMMUTE=DATA.commute||null;
    try{const _dr=await fetch('/shift-app/dia.json',{cache:'no-cache'});if(_dr.ok){_applyDiaData(await _dr.json());}}catch(e){DIA_D=null;}
    _saveOfflineSnapshot();
    try{renderHomeMemo();}catch(e){} /* 다이아 자료가 늦게 와도 쉬는 시간 표시를 다시 맞춘다 */
  }catch(e){
    if(_loadOfflineSnapshot()){
      _usedOffline=true;
      try{renderHomeMemo();}catch(_e){}
    }else{
      const _days=document.getElementById('days');if(_days)_days.innerHTML='<div class="empty-state">데이터를 불러오지 못했어요</div>';
      _setOfflineBadge(navigator.onLine===false);
      return;
    }
  }
  _setOfflineBadge(_usedOffline || navigator.onLine===false);
  const n=new Date();viewY=n.getFullYear();viewM=n.getMonth();
  [renderCal,renderFontOpts,initUiStyle,renderReport,wxFetch].forEach(fn=>{try{if(typeof fn==='function')fn();}catch(e){}});
  try{renderHero();}catch(e){}
  try{initFolds();}catch(e){}

  // 동료 교번 화면 초기화
  (function initMate(){
    const opts=shiftOpts().map(([v,l])=>'<option value="'+v.replace(/"/g,'&quot;')+'">'+l+'</option>').join('');
    const reg=document.getElementById('btnMateReg');
    if(reg)reg.onclick=openMateReg;
    const msc=document.getElementById('mateSheetClose');if(msc)msc.onclick=mateSheetClose;
    const msh=document.getElementById('mateSheet');
    if(msh)msh.onclick=e=>{if(e.target.id==='mateSheet')mateSheetClose()};
    renderMate();syncMateSelect();if(typeof renderMeetSeg==='function')renderMeetSeg();
    const bm=document.getElementById('btnMeet');
    if(bm)bm.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['stat']).then(()=>{if(typeof findMeet==='function')findMeet();});else if(typeof findMeet==='function')findMeet();};
    const od=document.getElementById('mateOvDate');
    if(od)od.value=key(new Date());
    const os2=document.getElementById('ovShift');
    if(os2)os2.innerHTML='<option value="">선택</option>'+opts;
    const sv=document.getElementById('btnOvSave');
    if(sv)sv.onclick=()=>{ /* 261220-2397 칸없음·깨진 ov 모양에서도 던지지 않고 기존 기록 보존 */
      const _om=document.getElementById('ovMate'),_od=document.getElementById('mateOvDate');
      const mi=(_om&&typeof _om.value==='string'&&/^\d+$/.test(_om.value.trim()))?Number(_om.value.trim()):NaN; /* 261221-1850A 동료 선택 빈값·지수·16진이면 첫 동료 저장·삭제 방지 */
      const d=_od?_od.value:'';
      const sh=os2?parseOpt(os2.value):null;
      if(!Array.isArray(S.mates)||!S.mates[mi]||typeof S.mates[mi]!=='object'){toast('동료를 먼저 등록해 주세요');return}
      if(!d||!sh){toast('날짜와 바뀐 근무를 골라 주세요');return}
      if(!S.mates[mi].ov||typeof S.mates[mi].ov!=='object'||Array.isArray(S.mates[mi].ov))S.mates[mi].ov={};
      S.mates[mi].ov[d]={t:sh.t,n:sh.n};
      recentPush('mates',{name:S.mates[mi].name,office:S.mates[mi].office});
      save();renderMate();syncMateSelect();toast('변경을 저장했어요');
    };
    const cl=document.getElementById('btnOvClear');
    if(cl)cl.onclick=()=>{ /* 261220-2397 칸없음·깨진 ov 모양에서도 던지지 않고 기존 기록 보존 */
      const _om=document.getElementById('ovMate'),_od=document.getElementById('mateOvDate');
      const mi=(_om&&typeof _om.value==='string'&&/^\d+$/.test(_om.value.trim()))?Number(_om.value.trim()):NaN;
      const d=_od?_od.value:'';
      if(!Array.isArray(S.mates)||!S.mates[mi]||typeof S.mates[mi]!=='object'||!d)return;
      if(S.mates[mi].ov&&typeof S.mates[mi].ov==='object'&&!Array.isArray(S.mates[mi].ov))delete S.mates[mi].ov[d];
      save();renderMate();toast('그날 변경을 되돌렸어요');
    };
  })();

  // 집계 (지연 로딩 후 1회 초기화)
  let _statInited=false;
  window.__initStatLazy=function initStat(){
    if(_statInited)return;
    const n=new Date();stY=n.getFullYear();stM=n.getMonth();
    const pv=document.getElementById('stPrev'),nx=document.getElementById('stNext'),yr=document.getElementById('stYear');
    if(!pv)return;
    _statInited=true;
    pv.onclick=()=>{
      if(stMode==='year'){stY--;}
      else{stM--;if(stM<0){stM=11;stY--;}}
      renderStat();
    };
    nx.onclick=()=>{
      if(stMode==='year'){stY++;}
      else{stM++;if(stM>11){stM=0;stY++;}}
      renderStat();
    };
    yr.onclick=()=>{stMode=(stMode==='year')?'month':'year';renderStat();};
    renderPayOpts();
    const g=document.getElementById('payGrade'),stp=document.getElementById('payStep');
    const bs=document.getElementById('payBase'),hr=document.getElementById('payHours'),oa=document.getElementById('payOrdAllow');
    const syncBase=()=>{
      const b=payBaseOf(g.value,Number(stp.value));
      if(b){bs.value=b;bs.placeholder=b;}
    };
    if(g&&stp){
      const byEl=document.getElementById('payBaseYear'), bsEl=document.getElementById('payBaseStep');
      const upd=()=>{
        S.pay={...S.pay,grade:g.value,base:Number(bs.value)||0,hours:Number(hr.value)||209,ordAllow:oa?(Number(oa.value)||0):Number(S.pay.ordAllow)||0};
        save();renderStat();
        const _pc=document.getElementById('pcGrade'); if(_pc&&_pc.value!==g.value)_pc.value=g.value;
        const _pby=document.getElementById('pcBaseYear'); if(_pby&&S.pay.baseYear)_pby.value=String(S.pay.baseYear);
        const _pbs=document.getElementById('pcBaseStep'); if(_pbs&&S.pay.baseStep)_pbs.value=String(S.pay.baseStep);
        if(typeof pcFutureRender==='function')pcFutureRender();
      };
      const syncFromBase=()=>{ // baseYear/baseStep 이 바뀌면 올해 호봉·기본급을 다시 계산
        S.pay.baseYear=Number(byEl&&byEl.value)||PAY_DEF_YEAR;
        S.pay.baseStep=Number(bsEl&&bsEl.value)||PAY_DEF_STEP;
        if(byEl) byEl.value=String(S.pay.baseYear);
        if(bsEl) bsEl.value=String(S.pay.baseStep);
        stp.value=String(autoStep(S.pay.baseStep,S.pay.baseYear));
        syncBase();
        upd();
      };
      const syncFromStep=()=>{ // 올해 호봉을 직접 고르면 오늘 연도를 기준으로 base 를 맞춘다
        S.pay.baseYear=new Date().getFullYear();
        S.pay.baseStep=Number(stp.value)||PAY_DEF_STEP;
        if(byEl) byEl.value=String(S.pay.baseYear);
        if(bsEl) bsEl.value=String(S.pay.baseStep);
        syncBase();
        upd();
      };
      if(byEl) byEl.onchange=syncFromBase;
      if(bsEl) bsEl.onchange=syncFromBase;
      g.onchange=()=>{syncBase();upd();};
      stp.onchange=syncFromStep;
      bs.oninput=upd; hr.oninput=upd;if(oa)oa.oninput=upd;
      syncBase();
    }
    // 명세서 보정
    (function initCal(){
      const sel=document.getElementById('calMonth'), n=document.getElementById('calNight'),
            h=document.getElementById('calHol'), btn=document.getElementById('btnCal');
      if(!sel||!btn)return;
      renderCalOpts();
      sel.onchange=()=>{S.pay.calMonth=sel.value;save();updCalLabels();};
      n.oninput=()=>{S.pay.calNight=Number(n.value)||0;save();};
      h.oninput=()=>{S.pay.calHol=Number(h.value)||0;save();};
      btn.onclick=()=>{
        const [y,m]=sel.value.split('-').map(Number);
        const c=updCalLabels();
        const totN=Number(n.value)||0, totH=Number(h.value)||0;
        if(!totN&&!totH){ // 261219-915: 0원/빈 값이면 잔여 단가를 지우고 기본 계산식으로 돌아간다
          S.pay.calPerNight=0; S.pay.calPerHol=0;
          save();updCalNow();renderStat();
          toast('금액이 비어 있어 기본 계산식으로 돌아갔어요'); return;
        }
        if(totN&&!c.night){toast('그 달에 야간 근무가 없어요');return}
        if(totH&&!c.holWork){toast('그 달에 휴일 근무가 없어요');return}
        S.pay.calPerNight=totN&&c.night?totN/c.night:0;
        S.pay.calPerHol=totH&&c.holWork?totH/c.holWork:0;
        S.pay.calMonth=sel.value;
        save();updCalNow();renderStat();
        toast('명세서 기준으로 맞췄어요');
      };
      const rb=document.getElementById('btnCalReset');
      if(rb) rb.onclick=()=>{
        S.pay.calPerNight=0; S.pay.calPerHol=0;
        if(n) n.value=''; if(h) h.value='';
        save();updCalNow();renderStat();
        toast('기본 계산식으로 초기화했어요');
      };
    })();
    renderStat();
  };
  if(typeof renderStat==='function')window.__initStatLazy();


/* ── 교번계획 엑셀 업로드 ─────────────────────────── */
(function initPlanUp(){
  const file=document.getElementById('planFile');
  const btn=document.getElementById('btnPlanUp');
  const note=document.getElementById('upNote');
  const res=document.getElementById('upResult');
  if(!file||!btn)return;
  let buf=null;

  file.onchange=()=>{
    const f=file.files&&file.files[0];
    if(!f){buf=null;btn.disabled=true;return}
    if(f.size>7*1024*1024){toast('파일이 너무 커요(7MB 이하)');file.value='';return}
    const fr=new FileReader();
    fr.onload=()=>{
      const d=fr.result;
      buf=d.slice(d.indexOf(',')+1);
      note.textContent=f.name;
      btn.disabled=false;
    };
    fr.readAsDataURL(f);
  };

  btn.onclick=async()=>{
    if(!buf){toast('파일을 먼저 골라 주세요');return}
    btn.disabled=true;
    const old=btn.textContent;
    btn.textContent='읽는 중…';
    res.textContent='';
    try{
      const r=await fetch('/shift-app/api/upload',{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({file:buf,emp:S.emp||'',name:S.my||''})
      });
      const j=await r.json();
      if(!j.ok)throw new Error(j.error||'읽지 못했어요');
      // 기존 업로드 계획에 병합
      S.uplan=Object.assign({},S.uplan||{},j.plan);
      save();
      res.innerHTML='✅ <b>'+esc(j.note)+'</b> · '+j.count+'일 반영했어요.';
      toast('계획을 반영했어요');
      renderCal();
      if(typeof renderStat==='function')renderStat();
    }catch(e){
      res.innerHTML='⚠️ '+esc(e.message||'실패했어요');
    }finally{
      btn.textContent=old;
      btn.disabled=false;
    }
  };
})();

  // 바로가기 (261216-105)
  (function initQuick(){
    const g=document.getElementById('quickGrid');
    if(!g)return;
    g.querySelectorAll('.qbtn').forEach(b=>{
      b.onclick=()=>{
        const p=b.dataset.q;
        if(['change','emg','mate','meal','set','stat','alldia'].indexOf(p)<0)return; /* 261221-2050B 정해진 바로가기 아니면 빈 화면 방지 */
        const t=document.querySelector('nav button[data-p="'+p+'"]');
        if(t){t.click();return}
        goPane(p);
      };
    });
  })();


  // 테마
  (function initTheme(){
    document.querySelectorAll('[data-thm]').forEach(b=>{
      b.onclick=()=>{if(['auto','light','sepia','dark'].indexOf(b.dataset.thm)<0)return; /* 261221-2050B 정해진 테마 아니면 깨진 테마 저장 방지 */ S.theme=b.dataset.thm;save();applyTheme();toast('테마를 바꿨어요')};
    });
    applyTheme();
    try{matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if((S.theme||'auto')==='auto')applyTheme()})}catch(e){}
  })();

  const _bind=(id,prop,fn)=>{const el=document.getElementById(id);if(el)el[prop]=fn;};
  document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>goPane(b.dataset.p));
  _bind('prevM','onclick',()=>{viewM--;if(viewM<0){viewM=11;viewY--}renderCal()});
  _bind('nextM','onclick',()=>{viewM++;if(viewM>11){viewM=0;viewY++}renderCal()});
  _bind('btnToday','onclick',()=>{const d=new Date();viewY=d.getFullYear();viewM=d.getMonth();goPane('home');renderCal();renderHero()});
  const wp=document.getElementById('wkPrev'),wn=document.getElementById('wkNext');
  if(wp)wp.onclick=()=>{wkOff--;renderWeek();};
  if(wn)wn.onclick=()=>{wkOff++;renderWeek();};
  (function(){
    const ws=document.querySelector('.weekstrip');
    if(!ws)return;
    let sx=0,sy=0,lock=0; // lock: 0 미정, 1 가로(주 넘김), 2 세로(홈 스크롤)
    ws.addEventListener('touchstart',e=>{const t=e.touches[0];sx=t.clientX;sy=t.clientY;lock=0;},{passive:true});
    ws.addEventListener('touchmove',e=>{
      if(!sx)return;
      const t=e.touches[0],dx=t.clientX-sx,dy=t.clientY-sy;
      if(!lock&&(Math.abs(dx)>10||Math.abs(dy)>10))lock=Math.abs(dx)>Math.abs(dy)?1:2;
      if(lock===1)e.preventDefault(); // 가로 우세면 홈 스크롤이 끌려가지 않게
    },{passive:false});
    ws.addEventListener('touchend',e=>{
      if(!sx)return;
      const t=e.changedTouches[0];
      const dx=t.clientX-sx, dy=t.clientY-sy;
      if(lock===1)e.stopPropagation();
      if(lock===1&&Math.abs(dx)>44&&Math.abs(dx)>Math.abs(dy)*1.4){
        if(dx<0)wkOff++; else wkOff--;
        window._wkSwipeAt=Date.now();
        renderWeek();
      }
      sx=0;lock=0;
    },{passive:true});
  })();
  const ftd=document.getElementById('diaToday');
  if(ftd)ftd.onclick=findToday;
  const bt2=document.getElementById('btnToday2');
  if(bt2)bt2.onclick=()=>{const d=new Date();viewY=d.getFullYear();viewM=d.getMonth();wkOff=0;heroOff=0;goPane('cal');renderCal();renderHero()};
  _bind('shClose','onclick',closeSheet);
  const bds=document.getElementById('btnDiaSearch');
  if(bds)bds.onclick=()=>{openPop('diaPop');const _dn=document.getElementById('diaNum');if(_dn)_dn.value='';const _dr2=document.getElementById('diaRes');if(_dr2)_dr2.innerHTML=''};
  const bdt=document.getElementById('diaToday');
  if(bdt)bdt.onclick=findToday;
  const bdg=document.getElementById('diaGo');
  if(bdg)bdg.onclick=diaSearch;
  const bdn=document.getElementById('diaNum');
  if(bdn)bdn.onkeydown=e=>{if(e.key==='Enter')diaSearch()};
  const btt=document.getElementById('btnTimeTable');
  if(btt)btt.onclick=openTimeTable;
  const bbu=document.getElementById('btnBackup');
  if(bbu)bbu.onclick=()=>openPop('backupPop');
  const bbk=document.getElementById('btnBackupFile');
  if(bbk)bbk.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['emg']).then(()=>{if(typeof doBackup==='function')doBackup();});else if(typeof doBackup==='function')doBackup();};
  const brs=document.getElementById('btnRestore');
  const rfi=document.getElementById('restoreFile');
  if(brs&&rfi){brs.onclick=()=>rfi.click();rfi.onchange=()=>{if(rfi.files&&rfi.files[0]){const f=rfi.files[0];if(window.ShiftLazy)ShiftLazy.ensure(['emg']).then(()=>{if(typeof doRestore==='function')doRestore(f);});else if(typeof doRestore==='function')doRestore(f);}rfi.value=''}}

  _bind('sheet','onclick',e=>{if(e.target.id==='sheet'&&typeof closeSheet==='function')closeSheet()});
  _bind('ovDate','onchange',()=>{if(typeof updateOvPreview==='function')updateOvPreview()});
  _bind('btnSet','onclick',()=>{if(typeof doSet==='function')doSet()});
  _bind('btnReset','onclick',()=>{if(typeof doReset==='function')doReset()});
  _bind('btnIcs','onclick',exportICS);
  const bi3=document.getElementById('btnIcs2');if(bi3)bi3.onclick=exportICS;
  const bms=document.getElementById('btnMacroSave');
  if(bms)bms.onclick=()=>{
    const v=((document.getElementById('macroUrl')||{}).value||'').trim();
    if(v&&!/^https?:\/\//.test(v)){toast('https:// 로 시작하는 주소를 넣어 주세요');return}
    localStorage.setItem(MK_KEY,v);toast(v?'매크로드로이드 주소를 저장했어요':'주소를 지웠어요');
  };
  const bmg=document.getElementById('btnMacroGuide');
  if(bmg)bmg.onclick=()=>{
    mateSheetOpen('매크로 만들기 순서','MacroDroid에서 한 번만 만들면 돼요',
      '<div class="guide">'
      +'다른 앱 없이 이 순서대로 만들면 돼요.<br><br>'
      +'<b>1.</b> MacroDroid를 설치하고 열어 주세요.<br>'
      +'<b>2.</b> 매크로 추가 → 트리거에서 <b>웹훅(URL)</b>을 고르고, 식별자에 <b>근무알람세팅</b>을 넣어 주세요.<br>'
      +'<b>3.</b> 웹훅 파라미터로 변수 <b>hour</b>, <b>minute</b>, <b>msg</b>를 만들어 주세요. 이 앱이 알람 시각을 이 이름으로 보내요.<br>'
      +'<b>4.</b> 동작에 <b>조건 분기</b>를 넣어요: hour가 -1이면 기존 근무알람을 지우는 동작(알람 삭제), 아니면 <b>알람 설정</b> 동작으로 hour시 minute분, 이름은 msg로 등록해요.<br>'
      +'<b>5.</b> 매크로를 저장하고, 웹훅 URL을 복사해 이 앱 설정의 웹훅 주소 칸에 붙여 넣은 뒤 <b>주소 저장</b>을 눌러 주세요.<br>'
      +'<b>6.</b> <b>테스트 발송</b>을 눌러 2분 뒤 알람이 폰 알람 목록에 뜨는지 확인해 주세요.<br><br>'
      +'이 앱은 알람 등록 때 hour=-1로 기존 근무알람을 먼저 비우고, hour·minute·msg로 하나씩 다시 등록해요.'
      +'</div>');
  };
  const bmf=document.getElementById('btnMacroFile');
  if(bmf)bmf.onclick=()=>{
    const txt=['근무알람세팅 매크로 설정 순서','',
      '1. MacroDroid 설치: https://play.google.com/store/apps/details?id=com.arlosoft.macrodroid',
      '2. 매크로 추가 -> 트리거: 웹훅(URL), 식별자: 근무알람세팅',
      '3. 웹훅 파라미터 변수 만들기: hour, minute, msg',
      '4. 동작: 조건 분기 - hour가 -1이면 기존 근무알람 삭제, 아니면 알람 설정(hour시 minute분, 이름 msg)',
      '5. 매크로 저장 -> 웹훅 URL 복사 -> 교번앱 설정 웹훅 주소 칸에 붙여넣고 주소 저장',
      '6. 테스트 발송으로 2분 뒤 알람 확인','',
      '앱 발송 형식: GET 웹훅, hour=-1 초기화 / hour, minute, msg=근무알람 등록'].join('\n');
    const blob=new Blob([txt],{type:'text/plain;charset=utf-8'});
    const a=document.createElement('a');a.href=URL.createObjectURL(blob);
    a.download='근무알람세팅_설정순서.txt';document.body.appendChild(a);a.click();document.body.removeChild(a);
    setTimeout(()=>URL.revokeObjectURL(a.href),3000);
    toast('설정 순서 파일을 내려받았어요');
  };
  const bmt=document.getElementById('btnMacroTest');
  if(bmt)bmt.onclick=()=>{
    const v=((document.getElementById('macroUrl')||{}).value||'').trim();
    if(!v){toast('주소를 먼저 넣어 주세요');return}
    const t=new Date(Date.now()+2*60000);
    sendMacro(v,{hour:t.getHours(),minute:t.getMinutes(),msg:'근무알람 테스트'})
      .then(()=>toast('2분 뒤로 테스트 알람을 보냈어요. 폰 알람 목록을 확인해 주세요'))
      .catch(()=>toast('신호를 보내지 못했어요. 주소를 확인해 주세요'));
  };
  document.querySelectorAll('nav button').forEach(b=>{
    if(b.dataset.p==='stat')b.addEventListener('click',()=>{
      try{ssNightProb();eduDays();nowMates();renderYear();renderLeave();renderLeaveYear();}catch(e){}
    });
    if(b.dataset.p==='emg')b.addEventListener('click',()=>{
      try{Promise.resolve(loadManual()).then(()=>{try{renderEmg();renderFaultSys();renderFaultList();}catch(e){}}).catch(()=>{});}catch(e){}
    });
  });
  const wsg=document.getElementById('wxSeg');
  if(wsg)wsg.querySelectorAll('button').forEach(b=>{
    b.onclick=()=>{setWxOn(b.dataset.wx==='1');wxRender();
      if(b.dataset.wx==='1'&&!WXDATA)wxFetch();
      toast(b.dataset.wx==='1'?'날씨를 출발 시각에 반영할게요':'날씨 반영을 껐어요');};
  });
  const fq=document.getElementById('faultQ');
  if(fq)fq.oninput=()=>{if(typeof renderFaultList==='function')renderFaultList()};
  const bp2=document.getElementById('btnPdf');
  if(bp2)bp2.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['stat']).then(()=>{if(typeof exportPDF==='function')exportPDF();});else if(typeof exportPDF==='function')exportPDF();};
  const bi2=document.getElementById('btnImg');
  if(bi2)bi2.onclick=()=>{if(window.ShiftLazy)ShiftLazy.ensure(['emg']).then(()=>{if(typeof exportImage==='function')exportImage();});else if(typeof exportImage==='function')exportImage();};
  const ap=document.getElementById('alarmPop');
  if(ap){
    _bind('alarmCancel','onclick',closeAlarmPop);
    _bind('alarmDim','onclick',closeAlarmPop);
    _bind('alarmOk','onclick',()=>{if(typeof registerAlarms==='function')registerAlarms(ap._dt,ap._list||[])});
  }
  const bcw=document.getElementById('btnCopyWidget');
  if(bcw)bcw.onclick=()=>copyText(location.origin+location.pathname+'?widget=1','히어로보드 주소를 복사했어요');
  const bcw2=document.getElementById('btnCopyCalWidget');
  if(bcw2)bcw2.onclick=()=>copyText(location.origin+location.pathname+'?widget=cal','달력 주소를 복사했어요');
  const bcc=document.getElementById('btnCopyCal');
  if(bcc)bcc.onclick=()=>{
    const t=entry(new Date()),sp=span(t,new Date());
    copyText('오늘('+key(new Date())+') 근무: '+shiftName(t)+(sp?' / 출근 '+startTime(t,new Date()):''),'오늘 근무를 복사했어요');
  };
  _bind('btnClear','onclick',()=>{
    if(!confirm('바꾼 기록을 모두 지울까요?'))return;
    S.ov={};save();renderCal();refreshChange();renderSet();toast('모두 지웠어요');
  });
  document.querySelectorAll('[data-off]').forEach(b=>b.onclick=()=>{
    if(b.dataset.off!=='gwangan'&&b.dataset.off!=='hopo')return; /* 261221-2045C 정해진 사업소·조 아니면 깨진 값 저장 방지 */
    /* 261222-SHIFT-PROP5 소속 잠금: 설정 화면에서만, 확인 창을 거쳐 바꾼다.
       식사 탭 등 보기 전용 버튼은 소속을 바꾸지 못한다. */
    if(!b.closest('#pane-set'))return;
    if(normOffice(S.office)!==b.dataset.off
      &&!confirm('소속을 '+officeLabel(b.dataset.off)+(b.dataset.off==='hopo'?'로':'으로')+' 바꿀까요? 맨 위 문구와 달력이 함께 바뀌어요.'))return;
    setOffice(b.dataset.off);renderSet();renderCal();refreshChange();
    toast((officeLabel(S.office))+' 기준으로 바꿨어요');
  });
  document.querySelectorAll('[data-jo]').forEach(b=>b.onclick=()=>{if(typeof b.dataset.jo!=='string'||!/^[A-Za-z0-9\uac00-\ud7a3]{1,4}$/.test(b.dataset.jo.trim()))return;S.jo=b.dataset.jo.trim();save();renderSet();renderTeam()});
  _bind('myName','oninput',e=>{S.my=e.target.value;save();renderTeam()});
}
try{Promise.resolve(boot()).catch(()=>{});}catch(e){}
setInterval(alarmTick,60000);
setTimeout(alarmTick,3000);

/* 261218-37: 날짜 앵커 — 자정이 지나거나 앱을 다시 열었을 때 '오늘 근무' 기준을 새 날짜로 다시 고정한다. */
let dayAnchorKey=key(new Date());
function checkDayAnchor(){
  const now=new Date(), k=key(now);
  if(k===dayAnchorKey) return;
  const prevM=String(dayAnchorKey).slice(0,7), nowM=k.slice(0,7);
  dayAnchorKey=k;
  if(typeof heroOff!=='undefined') heroOff=0;
  if(typeof viewY!=='undefined' && viewY+'-'+String(viewM+1).padStart(2,'0')===prevM && nowM!==prevM){ viewY=now.getFullYear(); viewM=now.getMonth(); }
  try{ if(typeof renderHero==='function') renderHero(); }catch(e){}
  try{ if(typeof renderCal==='function') renderCal(); }catch(e){}
  try{
    const mp=document.getElementById('pane-meal');
    if(mp && mp.classList.contains('on') && typeof mlLoadWeek==='function') mlLoadWeek();
  }catch(e){}
}
document.addEventListener('visibilitychange',()=>{ if(document.visibilityState==='visible') checkDayAnchor(); });
window.addEventListener('focus', checkDayAnchor);
setInterval(checkDayAnchor,60000);

/* @@SH-SLICE-END@@ */
