/* --- 원문 7031-7192행: 첫 진입 본인 등록 온보딩 --- */
/* 261217-9937: 기기에 등록된 사용자 정보가 없으면 첫 화면에 '내 교번 등록' 카드를 띄운다.
   등록하면 그 사람의 기지·조·기준일·그날 근무로 패턴을 잡아 달력 전체를 본인 교번으로 채운다.
   지우 님 기기(이미 S.my/S.emp 저장됨)에는 이 카드가 뜨지 않는다. */
/* 261217-9937: loadState() 가 patOffset·ownPat·uid·hireDate·soloDate 를 복원하지 않아
   새로고침하면 등록한 교번이 사라졌다. 저장값에서 한 번 직접 되살린다. */
function _onbValidOffset(v){ return typeof v==='number' && isFinite(v) && Math.floor(v)===v && v>=0 && v<1000; }
function _onbValidOffice(v){ return v==='gwangan' || v==='hopo'; }
function _onbValidDate(v){ var m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(String(v||'')); if(!m)return false; var d=new Date(Number(m[1]),Number(m[2])-1,Number(m[3])); return d.getFullYear()===Number(m[1])&&d.getMonth()===Number(m[2])-1&&d.getDate()===Number(m[3]); }
function _onbValidUid(v){ return typeof v==='string' && !!v.trim() && v.trim().length<=64 && !/[\u0000-\u001f]/.test(v); }
function _onbValidJo(v){ return (typeof v==='string' && /^[A-Za-z0-9\uac00-\ud7a3]{1,4}$/.test(v.trim())) ? v.trim() : 'A'; }
function _onbValidKind(v){ return ['day','night','rest','off','d1','standby'].indexOf(v)>=0; }
function _onbValidDia(v){ return v==null || (typeof v==='number' && isFinite(v) && Math.floor(v)===v && v>=1 && v<=60); }
function _onbDiaNum(v){ if(typeof v==='number') return (isFinite(v)&&Math.floor(v)===v)?v:null; if(typeof v==='string'&&/^\d+$/.test(v.trim())) return Number(v.trim()); return null; } /* 261221-S1225A: 참값·배열·16진·지수 표기는 다이아번호로 보지 않는다 */
(function(){
  try{
    var s=JSON.parse(localStorage.getItem(LSKEY)||'null');
    if(!s || typeof s!=='object' || Array.isArray(s)) return;
    if(_onbValidOffset(s.patOffset) && S.patOffset==null) S.patOffset=s.patOffset;
    if(_onbValidOffice(s.patOffice) && !S.patOffice) S.patOffice=s.patOffice;
    if(s.ownPat===true) S.ownPat=true;
    if(s.patSet===true && _onbValidOffset(S.patOffset)) S.patSet=true;
    if(_onbValidUid(s.uid) && !S.uid) S.uid=s.uid.trim();
    if(_onbValidDate(s.hireDate) && !S.hireDate) S.hireDate=s.hireDate;
    if(_onbValidDate(s.soloDate) && !S.soloDate) S.soloDate=s.soloDate;
  }catch(e){}
})();
function onbRegistered(){
  try{ return !!(String(S.my||'').trim() || String(S.emp||'').trim()); }catch(e){ return true; }
}
function onboardSave(){
  var nm=(document.getElementById('onbName')||{}).value||'';
  var em=(document.getElementById('onbEmp')||{}).value||'';
  var off=(document.getElementById('onbOffice')||{}).value||S.office||'gwangan';
  var jo=_onbValidJo(S.jo);
  var kind=(document.getElementById('onbKind')||{}).value||'';
  var _numRaw=(document.getElementById('onbNum')||{}).value;
  var num=(typeof _numRaw==='string'&&_numRaw.trim()==='')?null:(_onbDiaNum(_numRaw)===null?NaN:_onbDiaNum(_numRaw));
  var homeStn=(document.getElementById('onbHomeStation')||{}).value||'';
  var note=document.getElementById('onbNote');
  nm=String(nm).trim().slice(0,40); em=String(em).trim().slice(0,20);
  if(!nm){ if(note)note.textContent='이름을 넣어 주세요.'; return false; }
  if(!_onbValidOffice(off)) off='gwangan';
  var _kinds=['day','night','rest','off','d1','standby'];
  if(kind && _kinds.indexOf(kind)<0){
    if(note)note.textContent='오늘 근무 종류를 정확히 골라 주세요.'; return false;
  }
  if(num!=null && (!isFinite(num) || Math.floor(num)!==num || num<1 || num>60)){
    if(note)note.textContent='다이아 번호는 1부터 60 사이로 넣어 주세요.'; return false;
  }
  var _newOffset=null;
  if(kind){
    var _now=new Date();
    var _todayDt=_now.getFullYear()+'-'+String(_now.getMonth()+1).padStart(2,'0')+'-'+String(_now.getDate()).padStart(2,'0');
    var arr=(PAT && Array.isArray(PAT[off]))?PAT[off]:[];
    var diff=daysBetween(D(START),D(_todayDt));
    if(!arr.length || !isFinite(diff)){ if(note)note.textContent='오늘 근무를 기본 패턴에서 찾지 못했어요. 근무 종류·번호를 확인해 주세요.'; return false; }
    var best=-1;
    for(var i=0;i<arr.length;i++){
      if(Array.isArray(arr[i]) && arr[i][0]===kind && (!num||_onbDiaNum(arr[i][1])===num)){ best=i; break; }
    }
    if(best<0){ if(note)note.textContent='오늘 근무를 기본 패턴에서 찾지 못했어요. 근무 종류·번호를 확인해 주세요.'; return false; }
    _newOffset=((best-diff)%arr.length+arr.length)%arr.length;
  }
  S.my=nm; S.emp=em; setOffice(off); S.jo=jo; S.ownPat=true;
  if(_newOffset!=null){ S.patOffset=_newOffset; S.patOffice=off; S.patSet=true; }
  if(homeStn){
    try{
      if(typeof savePlaceCfg==='function' && typeof PLACE_CFG!=='undefined'){
        savePlaceCfg(Object.assign({}, PLACE_CFG, {defFrom:homeStn}));
      }else if(typeof PLACE_CFG!=='undefined'){
        PLACE_CFG.defFrom=homeStn;
        localStorage.setItem('shiftApp.placeCfg', JSON.stringify(PLACE_CFG));
      }
      S.commute=Object.assign({}, (S.commute&&typeof S.commute==='object'&&!Array.isArray(S.commute))?S.commute:{}, {from:homeStn});
    }catch(e){}
  }
  save();
  var ov=document.getElementById('onboardOv');
  if(ov)ov.remove();
  try{if(typeof renderPlaceCfg==='function')renderPlaceCfg();if(typeof renderCommuteSet==='function')renderCommuteSet();renderSet();renderTeam();renderCal();renderHero();}catch(e){}
  toast('등록했어요. '+(S.my||'')+' 님 교번으로 맞췄어요');
  return true;
}
function initOnboard(){
  try{
    if(/[?&]widget=/.test(location.search)) return;      // 위젯 모드에는 띄우지 않는다
    if(onbRegistered()) return;
    if(document.getElementById('onboardOv')) return;
    var _dg=document.getElementById('diaGuideOv'); if(_dg && _dg.style.display!=='none') return; // 261218-81: 안내 두 개 겹침 방지
    var ov=document.createElement('div');
    ov.id='onboardOv';
    ov.style.cssText='position:fixed;left:0;right:0;bottom:0;top:'+ovTopPx()+'px;z-index:9999;background:rgba(20,19,15,.55);display:flex;align-items:flex-start;justify-content:center;padding:20px 0;overflow:auto;-webkit-overflow-scrolling:touch';
    var inp='width:100%;box-sizing:border-box;padding:11px 12px;font-size:15px;border-radius:10px;border:1px solid var(--onb-line);margin-top:4px;background:var(--onb-inp);color:var(--onb-ink)';
    var lab='display:block;font-size:11.5px;color:var(--onb-lab);font-weight:700;margin-top:10px';
    var off='', stnOpts='';
    ['gwangan','hopo'].forEach(function(v){ off+='<option value="'+v+'"'+(v===(S.office||'gwangan')?' selected':'')+'>'+stnLabel(v)+'</option>'; });
    var defFrom=(typeof PLACE_CFG!=='undefined'&&PLACE_CFG.defFrom)?PLACE_CFG.defFrom:'부전';
    var stns=(typeof metroStations==='function')?metroStations():['부전','서면','광안','호포','장산','양산'];
    stns.forEach(function(st){ stnOpts+='<option value="'+st+'"'+(st===defFrom?' selected':'')+'>'+st+'역</option>'; });
    ov.innerHTML='<div style="width:100%;max-width:520px;background:var(--onb-bg);color:var(--onb-ink);border-radius:20px;padding:20px 18px calc(20px + env(safe-area-inset-bottom));box-shadow:0 -8px 30px rgba(0,0,0,.18)">'
      +'<div style="font-weight:800;font-size:18px;color:var(--onb-ink)">1분 교번 등록 (3칸)</div>'
      +'<div style="font-size:13px;line-height:1.6;color:var(--onb-sub);margin-top:4px">사번·오늘 근무·집 출발역 3칸만 넣으면 내 교번과 출근 열차가 바로 맞춰져요.</div>'
      +'<div style="margin-top:10px;padding:10px 12px;border-radius:12px;border:1px solid var(--onb-line)">'
      +'<div style="font-size:12px;font-weight:800;color:var(--onb-lab)">① 사번 · 이름</div>'
      +'<div style="display:flex;gap:8px;flex-wrap:wrap">'
      +'<label style="'+lab+';flex:1;min-width:110px">사번<input type="text" id="onbEmp" placeholder="사번 (예: 115740)" inputmode="numeric" style="'+inp+'"></label>'
      +'<label style="'+lab+';flex:1;min-width:120px">이름<input type="text" id="onbName" placeholder="이름" style="'+inp+'"></label></div></div>'
      +'<div style="margin-top:8px;padding:10px 12px;border-radius:12px;border:1px solid var(--onb-line)">'
      +'<div style="font-size:12px;font-weight:800;color:var(--onb-lab)">② 사업소 · 오늘 본다이아</div>'
      +'<div style="display:flex;gap:8px;flex-wrap:wrap">'
      +'<label style="'+lab+';flex:1;min-width:100px">사업소<select id="onbOffice" style="'+inp+'">'+off+'</select></label>'
      +'<label style="'+lab+';flex:1;min-width:110px">오늘 근무<select id="onbKind" style="'+inp+'">'
      +'<option value="">선택 (모르면 비움)</option>'
      +'<option value="day">주간 다이아</option><option value="night">야간 다이아</option>'
      +'<option value="rest">비번</option><option value="off">휴무</option>'
      +'<option value="d1">대기1</option><option value="standby">스탠바이</option></select></label>'
      +'<label style="'+lab+';flex:0.8;min-width:84px">다이아 번호<input type="number" id="onbNum" min="1" max="60" placeholder="번호" style="'+inp+'"></label></div></div>'
      +'<div style="margin-top:8px;padding:10px 12px;border-radius:12px;border:1px solid var(--onb-line)">'
      +'<div style="font-size:12px;font-weight:800;color:var(--onb-lab)">③ 집 출발역</div>'
      +'<select id="onbHomeStation" style="'+inp+'">'+stnOpts+'</select></div>'
      +'<div style="font-size:12.5px;color:var(--onb-sub);font-weight:600;padding:8px 0 0" id="onbNote"></div>'
      +'<button class="btn pri" id="onbSave" style="width:100%;margin-top:12px">등록하고 시작하기</button>'
      +'<div style="font-size:12px;color:var(--onb-sub);text-align:center;margin-top:10px;line-height:1.6">설정 탭의 <b>내 정보 등록</b>에서 언제든 바꿀 수 있어요.</div>'
      +'</div>';
    document.body.appendChild(ov);
    fitOvTop(ov);
    document.getElementById('onbSave').onclick=onboardSave;
  }catch(e){}
}
(function(){
  var n=0;
  var t=setInterval(function(){
    n++;
    try{ if(typeof S!=='undefined' && typeof DATA!=='undefined' && DATA && !onbRegistered()){ initOnboard(); } }catch(e){}
    try{ if(S&&(S.my||S.emp)){ var o=document.getElementById('onboardOv'); if(o)o.remove(); clearInterval(t); } }catch(e){}
    if(n>40)clearInterval(t);
  },300);
})();
/* 261217-9937: 본인 등록(ownPat)이면 지우 님 개인 교번(SERV_OV·PLAN2026·plan2027)을 쓰지 않는다. */
(function(){
  try{
    if(typeof entryRaw!=='function') return;
    var _origEntryRaw=entryRaw;
    entryRaw=function(dt){
      if(typeof S!=='undefined' && S && (S.ownPat || !onbRegistered())){
        var k=key(dt);
        if(S.ov && typeof S.ov==='object' && !Array.isArray(S.ov) && S.ov[k] && typeof S.ov[k]==='object' && !Array.isArray(S.ov[k])){var o=S.ov[k];if(_onbValidKind(o.t)&&_onbValidDia(o.n))return {t:o.t,n:o.n,ov:true};}
        if(S.uplan&&typeof S.uplan==='object'&&!Array.isArray(S.uplan)&&Array.isArray(S.uplan[k])){var q=S.uplan[k];if(_onbValidKind(q[0])&&_onbValidDia(q[1]))return {t:q[0],n:q[1],plan:true};}
        return baseEntry(dt);
      }
      return _origEntryRaw(dt);
    };
  }catch(e){}
})();

/* SHIFT_USER_SYNC: 사번 → 서버 shift_dia.db users 에 저장하고, 다른 기기에서도 같은 사번이면
   같은 교번(pat_offset)을 받게 한다. 실패해도 앱은 로컬 값으로 계속 돈다. */
(function(){
  function todayStr(){ var d=new Date(); return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'); }
  function syncPush(){
    try{
      var emp=String(S.emp||'').trim(); if(!emp) return;
      var body={emp:emp.slice(0,20), name:String(S.my||'').slice(0,40), office:_onbValidOffice(S.office)?S.office:'gwangan', jo:_onbValidJo(S.jo),
                pat_offset:(_onbValidOffset(S.patOffset)?S.patOffset:null), pat_set:S.patSet?1:0};
      fetch('/shift-app/api/user',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),credentials:'same-origin'})
        .then(function(r){return r.json()}).then(function(j){ if(j&&j.ok) window._shiftUserServer=(j.user||null); })
        .catch(function(){});
    }catch(e){}
  }
  function syncPull(){
    try{
      var emp=String(S.emp||'').trim(); if(!emp) return;
      fetch('/shift-app/api/user?emp='+encodeURIComponent(emp)+'&ds='+todayStr(),{credentials:'same-origin'})
        .then(function(r){return r.json()}).then(function(j){
          if(!j||!j.ok||!j.user||typeof j.user!=='object'||Array.isArray(j.user)) return;
          window._shiftUserServer=j.user;
          var su=j.user;
          if(!S.patSet && _onbValidOffset(su.pat_offset)){
            S.patOffset=su.pat_offset; S.patOffice=_onbValidOffice(su.office)?su.office:S.office; S.patSet=true; save();
            try{ renderCal(); renderHero(); }catch(e){}
          }
          window._shiftUserToday=(j.today&&typeof j.today==='object'&&!Array.isArray(j.today))?j.today:null;
          try{ if(typeof renderHero==='function') renderHero(); }catch(e){}
        }).catch(function(){});
    }catch(e){}
  }
  window._shiftUserSyncPush=syncPush; window._shiftUserSyncPull=syncPull;
  // 온보딩 저장 직후
  try{
    var _os=onboardSave;
    onboardSave=function(){ var _r=_os(); if(_r!==false) syncPush(); return _r; };
  }catch(e){}
  // 설정 탭 '내 정보 등록' 저장 버튼에 덧붙임
  document.addEventListener('click', function(ev){
    var t=ev.target; if(!t||!t.id) return;
    if(t.id==='btnProfSave'){ setTimeout(syncPush, 50); setTimeout(syncPull, 900); }
  }, true);
  // 부팅 뒤 한 번 당겨온다
  setTimeout(syncPull, 1800);
})();
/* @@SH-SLICE-END@@ */
