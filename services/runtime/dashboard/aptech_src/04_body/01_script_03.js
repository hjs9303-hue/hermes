/* 261220-1953D: 출첵·설문 탭 도움함수 모양 방어 */
function _apEsc(v){ try{ return (typeof esc==='function')?esc(v):String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _apWon(v){ try{ if(typeof won==='function')return won(v); var _s=(typeof v==='string')?v.replace(/,/g,'').trim():''; var _n=(typeof v==='number'&&isFinite(v))?v:((/^-?\d+(\.\d+)?$/.test(_s))?Number(_s):0); return _n; /* 261221-1818B 16진·지수·참값 금액 둔갑 방지, 실제 출첵 실행 아님 */ }catch(e){ return 0; } }
function _apNum(v){ if(typeof v==='number') return isFinite(v)?v:NaN; if(typeof v==='string'){var s=v.trim().replace(/,/g,''); return /^-?\d+(\.\d+)?$/.test(s)?Number(s):NaN;} return NaN; } /* 261221-1515D 16진·지수 보상·시간이 엉뚱한 숫자로 보임 방지, 실제 출첵 실행 아님 */ /* 261221-1248E 쉼표 보상·시간은 숫자로, 참값·배열은 숫자로 둔갑 방지 */
function _apToday(){ try{ if(typeof todayStr==='function') return String(todayStr()||''); }catch(e){} var d=new Date(); return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'); }
function _apToast(m){ try{ if(typeof toast==='function')toast(m); }catch(e){} }
function _apSave(){ try{ if(typeof save==='function')save(); }catch(e){} }
function _apRenderView(){ try{ renderView(); }catch(e){} }
function _apWindow(){ try{ return (typeof window!=='undefined'&&window&&typeof window==='object')?window:null; }catch(e){ return null; } }
/* 261220-1825D: 목록 모양이 깨져도 화면이 죽지 않고 따옴표 든 값도 버튼을 깨지 않는다 */
function _arr(v){ try{return Array.isArray(v)?v.filter(function(x){try{return x&&typeof x==='object';}catch(e){return false;}}):[];}catch(e){return [];} } /* 261220-2102D */
function _panels(){ try{return (typeof PANELS!=='undefined'&&Array.isArray(PANELS))?PANELS.filter(function(x){return typeof x==='string';}):[];}catch(e){return [];} }
function _state(){ try{return (typeof S!=='undefined'&&S&&typeof S==='object'&&!Array.isArray(S))?S:{};}catch(e){return {};} }
function _apList(k){ try{return _arr(_state()[k]);}catch(e){return [];} }
function _apSetHtml(el,h){ try{if(el)el.innerHTML=h;}catch(e){} }
function _apEl(id){ try{ return (typeof document!=='undefined'&&document&&typeof document.getElementById==='function')?document.getElementById(id):null; }catch(e){ return null; } }
function _js(v){ try{return "'"+String(v==null?"":v).replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;").replace(/\\/g,"\\\\").replace(/'/g,"\\'").replace(/\n/g,"\\n").replace(/\r/g,"\\r")+"'";}catch(e){return "''";} }
/* ---- 탭 ---- */
var TABS=[["todo","오늘 할 일"],["survey","설문"],["contest","공모전·경품"],["referral","추천인·패널"],["money","수익·환급"],["plan","일정"]];
var curTab="todo";
function renderTabs(){
  var _t=_apEl("tabs"); if(!_t) return;
  var h; try{h=TABS.map(function(t){
    return '<button class="tab'+(((typeof curTab==="string")?curTab.trim().toLowerCase():"")===t[0]?" on":"")+'" onclick="setTab(\''+t[0]+'\')">'+t[1]+'</button>';
  }).join("");}catch(e){return;}
  _apSetHtml(_t,h);
}
function setTab(k){ var _k=(typeof k==="string")?k.trim().toLowerCase():""; try{curTab=TABS.some(function(t){return t[0]===_k;})?_k:"todo";}catch(e){curTab="todo";} try{renderTabs();}catch(e){} _apRenderView(); } /* 261220-2361D 공백·대문자 탭값도 제 화면으로 */

function renderView(){
  var v=_apEl("view"); if(!v) return;
  var h; try{ var _ct=(typeof curTab==="string")?curTab.trim().toLowerCase():"";
  if(_ct==="todo") h=viewTodo();
  else if(_ct==="survey") h=viewSurvey();
  else if(_ct==="contest") h=viewContest();
  else if(_ct==="referral") h=viewReferral();
  else if(_ct==="money") h=viewMoney();
  else h=viewPlan();
  }catch(e){ return; }
  _apSetHtml(v,h);
}

function viewTodo(){
  var t=_apToday(), doneN=0;
  var _ck=_apList('checkins'); var rows=_ck.slice().sort(function(a,b){try{var _dt=function(x){return (typeof x.doneDate==="string")?x.doneDate.trim():x.doneDate;};var ad=_dt(a)===t?1:0,bd=_dt(b)===t?1:0;if(ad!==bd)return ad-bd;return (a.url?0:1)-(b.url?0:1);}catch(e){return 0;}}).map(function(c){ try{
    var on=((typeof c.doneDate==="string")?c.doneDate.trim():c.doneDate)===t; if(on) doneN++; /* 261221-0534D 완료 날짜 앞뒤 공백 있어도 오늘 완료로 표시, 실제 출첵 실행 아님 */
    return '<div class="row'+(on?" done":"")+'">'+
      '<div class="chk'+(on?" on":"")+'" onclick="toggleCheckin('+_js(c.id)+')">✓</div>'+
      '<div class="main"><div class="name">'+_apEsc(c.site)+' · '+_apEsc(c.name)+'</div>'+
      '<div class="meta"><span>'+_apEsc(c.reward)+'</span><span>'+_apEsc(c.time)+'</span></div></div>'+
      '<div class="btns" style="margin:0">'+
        (c.url?'<button class="btn sm" onclick="openUrl('+_js(c.url)+')">참여</button>':'<button class="btn sm" onclick="setCheckinUrl('+_js(c.id)+')">링크 추가</button>')+
        '<button class="btn sm" onclick="addEarning('+_js(c.site)+')">적립</button>'+
      '</div></div>'; }catch(e){ return ''; }
  }).join("");
  return '<div class="card"><button id="allCheckBtn" onclick="allCheckPopup()" style="width:100%;padding:15px;border:0;border-radius:13px;background:var(--cta);color:var(--on-cta);font-size:1rem;font-weight:700;cursor:pointer;margin-bottom:12px">버튼 하나로 모두 출첵하기</button><div class="sec-t" style="margin:0 0 6px"><h2>출석체크 '+doneN+'/'+_ck.length+'</h2><span class="hint">남은 '+(_ck.length-doneN)+'개 · 링크 있는 것 먼저</span></div>'+rows+'</div>'+
    '<div class="note">참여를 눌러 사이트에서 직접 출석한 뒤 체크 표시를 눌러 주세요. 링크 없는 곳은 앱에서 직접 확인해 주세요. 자동으로 대신 출석하지 않아요.</div>';
}

function viewSurvey(){
  var _w=_apWindow(); var f=String((_w&&_w._surveyFilter)||"all").trim().toLowerCase(); if(["all","5","10","high"].indexOf(f)<0) f="all"; /* 261221-0020D 공백·대문자 필터값도 제 필터로, 실제 출첵 실행 아님 */
  var list=_apList('surveys').slice().sort(function(a,b){ try{var _da=(typeof a.deadline==='string'&&a.deadline.trim())?a.deadline.trim():'9999'; var _db=(typeof b.deadline==='string'&&b.deadline.trim())?b.deadline.trim():'9999'; return _da.localeCompare(_db);}catch(e){return 0;} });
  if(f==="5") list=list.filter(function(v){var m=_apNum(v.minutes); return isFinite(m)&&m>0&&m<=5;}); /* 261220-2343D 시간 없는 설문이 짧은 필터에 섞임 방지 */
  if(f==="10") list=list.filter(function(v){var m=_apNum(v.minutes); return isFinite(m)&&m>0&&m<=10;}); /* 261220-2343D */
  if(f==="high") list=list.filter(function(v){var m=_apNum(v.minutes),r=_apNum(v.reward); return isFinite(m)&&m>0&&isFinite(r)&&r>0&&r/m>=500;}); /* 261220-2343D */
  var rows=list.length?list.map(function(v){
    var _rw=_apNum(v.reward),_mn=_apNum(v.minutes); var per=(isFinite(_rw)&&_rw>0&&isFinite(_mn)&&_mn>0)?Math.round(_rw/_mn):null; /* 261220-2252D 음수 보상·시간이 분당 보상으로 표시됨 방지 */
    var st=(typeof v.status==="string"&&v.status.trim())?v.status.trim().toLowerCase():"todo"; /* 261221-0014D 공백·대문자 상태값도 제 배지로, 실제 출첵 실행 아님 */
    var bd=st==="done"?'<span class="badge ok">완료</span>':(st==="skip"?'<span class="badge unk">대상아님</span>':'<span class="badge wait">대기</span>');
    return '<div class="row"><div class="main"><div class="name">'+_apEsc(v.panel||"")+' · '+_apEsc(v.name||"설문")+'</div>'+
      '<div class="meta">'+bd+(isFinite(_rw)&&_rw>0?'<span>'+_apWon(_rw)+'원</span>':'')+(isFinite(_mn)&&_mn>0?'<span>'+_apEsc(_mn)+'분</span>':'')+
      (per?'<span>분당 '+_apWon(per)+'원</span>':'')+(v.deadline?'<span>마감 '+_apEsc(v.deadline)+'</span>':'')+'</div></div>'+
      '<div class="btns" style="margin:0">'+(v.url?'<button class="btn sm" onclick="openUrl('+_js(v.url)+')">참여</button>':'')+
      '<button class="btn sm" onclick="setSurvey('+_js(v.id)+',\'done\')">완료</button>'+
      '<button class="btn sm ghost" onclick="setSurvey('+_js(v.id)+',\'skip\')">대상아님</button></div></div>';
  }).join(""):'<div class="empty">아직 등록된 설문이 없어요.<br>아래 [설문 추가]로 넣거나, 뮤즈가 18:30에 찾아 주면 채워요.</div>';
  return '<div class="card"><div class="sec-t" style="margin:0 0 6px"><h2>설문 큐레이션</h2><span class="hint">마감 임박순</span></div>'+
    '<div class="filters">'+
      '<button class="btn sm'+(f==="all"?" on":"")+'" onclick="setSurveyFilter(\'all\')">전체</button>'+
      '<button class="btn sm'+(f==="5"?" on":"")+'" onclick="setSurveyFilter(\'5\')">5분 이하</button>'+
      '<button class="btn sm'+(f==="10"?" on":"")+'" onclick="setSurveyFilter(\'10\')">10분 이하</button>'+
      '<button class="btn sm'+(f==="high"?" on":"")+'" onclick="setSurveyFilter(\'high\')">고보상</button>'+
    '</div>'+rows+
    '<div class="btns"><button class="btn pri" onclick="addSurvey()">설문 추가</button></div></div>'+
    '<div class="note">패널: '+_panels().join(" · ")+' — 자동 응답은 하지 않아요. 링크는 패널 공식 사이트에서 직접 열어요.</div>';
}
function setSurveyFilter(f){ try{var _w=_apWindow(); var _f=String(f==null?'all':f).trim().toLowerCase(); if(_w) _w._surveyFilter=(["all","5","10","high"].indexOf(_f)>=0?_f:"all");}catch(e){} _apRenderView(); }
function setSurvey(id,st){ _apList('surveys').forEach(function(v){ try{var _vid=v&&v.id; if(_vid===id||(_vid!==null&&_vid!==undefined&&id!==null&&id!==undefined&&String(_vid).trim()===String(id).trim())) v.status=st;}catch(e){} }); /* 261221-0055D 숫자·문자열 설문 번호 어긋나도 완료 표시, 실제 출첵 실행 아님 */ _apSave(); _apRenderView(); _apToast(st==="done"?"완료로 표시했어요":"대상 아님으로 표시했어요"); }

function viewContest(){
  var _ct=_apList('contests').slice().sort(function(a,b){ try{var _da=(typeof a.deadline==='string'&&a.deadline.trim())?a.deadline.trim():"9999"; var _db=(typeof b.deadline==='string'&&b.deadline.trim())?b.deadline.trim():"9999"; return _da.localeCompare(_db);}catch(e){return 0;} }); /* 261221-0101D 마감일 공백 있어도 마감순, 실제 출첵 실행 아님 */ var rows=_ct.length?_ct.map(function(c){ // 261220-2245D 마감 임박순 안내대로 정렬
    return '<div class="row"><div class="main"><div class="name">'+_apEsc(c.name)+'</div>'+
      '<div class="meta">'+(c.prize?'<span>'+_apEsc(c.prize)+'</span>':'')+(c.deadline?'<span>마감 '+_apEsc(c.deadline)+'</span>':'')+
      (c.ai?'<span>AI '+_apEsc(c.ai)+'</span>':'')+'</div></div>'+
      '<div class="btns" style="margin:0">'+(c.url?'<button class="btn sm" onclick="openUrl('+_js(c.url)+')">공고</button>':'')+
      '<button class="btn sm ghost" onclick="delContest('+_js(c.id)+')">삭제</button></div></div>';
  }).join(""):'<div class="empty">등록된 공모전·경품이 없어요.<br>뮤즈가 매일 11:00에 찾아 주면 여기에 채워요.</div>';
  return '<div class="card"><div class="sec-t" style="margin:0 0 6px"><h2>공모전·경품</h2><span class="hint">마감 7일 이내 우선</span></div>'+rows+
    '<div class="btns"><button class="btn pri" onclick="addContest()">공모전·경품 추가</button></div></div>'+
    '<div class="note">참가비 없는 공모전만 담아요. <b>AI 사용이 금지이거나 불명확하면 안내만 하고 초안은 쓰지 않아요.</b> 광고 수신·구매·SNS 인증이 필수인 이벤트는 빼요.</div>';
}
function delContest(id){ if(typeof S==="undefined"||!S||typeof S!=="object") return; try{S.contests=_arr(S.contests).filter(function(c){try{return !(c.id!==null&&c.id!==undefined&&id!==null&&id!==undefined&&String(c.id).trim()===String(id).trim()); /* 261221-1218D 숫자·공백 id도 삭제, 실제 출첵 실행 아님 */}catch(e){return true;}});}catch(e){} _apSave(); _apRenderView(); _apToast("삭제했어요"); }

function viewReferral(){
  var _rf=_apList('referrals'); var rows=_rf.length?_rf.map(function(r){
    return '<div class="row"><div class="main"><div class="name">'+_apEsc(r.service)+'</div>'+
      '<div class="meta">'+(r.code?'<span>내 코드 '+_apEsc(r.code)+'</span>':'<span>코드 미입력</span>')+'</div></div>'+
      '<button class="btn sm ghost" onclick="delReferral('+_js(r.id)+')">삭제</button></div>';
  }).join(""):'<div class="empty">아직 없어요.<br>내 추천인 코드만 직접 넣어 둘 수 있어요.</div>';
  return '<div class="card"><div class="sec-t" style="margin:0 0 6px"><h2>내 추천인·패널</h2></div>'+rows+
    '<div class="btns"><button class="btn pri" onclick="addReferral()">내 추천인 추가</button></div></div>'+
    '<div class="card"><div class="sec-t" style="margin:0 0 6px"><h2>설문 패널 목록</h2><span class="hint">'+_panels().length+'곳</span></div>'+
    _panels().map(function(p){ return '<div class="row"><div class="main"><div class="name">'+_apEsc(p)+'</div></div><span class="badge unk">패널</span></div>'; }).join("")+'</div>'+
    '<div class="note">블로그 글에 있는 남의 추천인 링크·코드는 넣지 않았어요. 서비스 이름과 공식 홈페이지만 쓰고, 내 코드는 직접 넣어요.</div>';
}
function delReferral(id){ if(typeof S==="undefined"||!S||typeof S!=="object") return; try{S.referrals=_arr(S.referrals).filter(function(r){try{return !(r.id!==null&&r.id!==undefined&&id!==null&&id!==undefined&&String(r.id).trim()===String(id).trim()); /* 261221-1218D */}catch(e){return true;}});}catch(e){} _apSave(); _apRenderView(); _apToast("삭제했어요"); }

function viewMoney(){
  var list=_apList('earnings').slice().sort(function(a,b){ try{return String(b.date||"").trim().localeCompare(String(a.date||"").trim());}catch(e){return 0;} }); /* 261221-0119D 수익 날짜 공백 있어도 최신순, 실제 출첵 실행 아님 */
  var KIND={cash:"현금",point:"현금성 포인트",store:"몰 전용 적립금",coupon:"쿠폰",prize:"경품"};
  var ST={confirmed:['ok','확정'],pending:['wait','대기'],unverified:['unk','미확인']};
  var rows=list.length?list.map(function(e){
    var _stN=(typeof e.status==="string")?e.status.trim().toLowerCase():""; var _kindN=(typeof e.kind==="string")?e.kind.trim().toLowerCase():""; var st=(Object.prototype.hasOwnProperty.call(ST,_stN)&&Array.isArray(ST[_stN]))?ST[_stN]:ST.unverified; /* 261221-1219D 공백·대문자 상태·종류값도 제 표시로, 실제 출첵 실행 아님 */
    return '<div class="row"><div class="main"><div class="name">'+_apEsc(e.site||"-")+' · '+_apWon(e.amount)+'원</div>'+
      '<div class="meta"><span>'+_apEsc(e.date||"")+'</span><span>'+_apEsc((Object.prototype.hasOwnProperty.call(KIND,_kindN)?KIND[_kindN]:e.kind) /* 261221-1219D */||"")+'</span>'+
      '<span class="badge '+st[0]+'">'+st[1]+'</span>'+(e.expiry?'<span>소멸 '+_apEsc(e.expiry)+'</span>':'')+'</div></div>'+
      '<button class="btn sm ghost" onclick="delEarning('+_js(e.id)+')">삭제</button></div>';
  }).join(""):'<div class="empty">기록이 없어요. 실제 적립만 [적립 기록]으로 넣어 주세요.</div>';
  return '<div class="card"><div class="sec-t" style="margin:0 0 6px"><h2>수익·환급</h2><span class="hint">중복 합산 없음</span></div>'+rows+
    '<div class="btns"><button class="btn pri" onclick="addEarning()">적립 기록</button></div></div>'+
    '<div class="note">확정·대기·미확인을 나눠 적어요. <b>쿠폰 액면가를 현금 수익으로 계산하지 않아요.</b> 몰 전용 적립금은 환급 가능 금액에 넣지 않아요.</div>';
}
function delEarning(id){ if(typeof S==="undefined"||!S||typeof S!=="object") return; try{S.earnings=_arr(S.earnings).filter(function(e){try{return !(e.id!==null&&e.id!==undefined&&id!==null&&id!==undefined&&String(e.id).trim()===String(id).trim()); /* 261221-1218D */}catch(_e){return true;}});}catch(e){} _apSave(); try{renderAll();}catch(e){} _apToast("삭제했어요"); }

function viewPlan(){
  var rows=_apList('schedules').map(function(s){
    return '<div class="row"><div class="main"><div class="name">'+_apEsc(s.what)+'</div><div class="meta"><span>'+_apEsc(s.when)+'</span></div></div></div>';
  }).join("");
  return '<div class="card"><div class="sec-t" style="margin:0 0 6px"><h2>자동 일정</h2><span class="hint">N100 타이머</span></div>'+rows+'</div>'+
    '<div class="note">일정 4개는 N100 타이머가 시각마다 알림을 보내요. 08:30 오늘 할 일 · 11:00 경품 이벤트 · 18:30 설문 초대 · 일요일 저녁 주간 리포트. 자동 로그인·자동 참여는 하지 않아요.</div>';
}
/* 261220-1922D */
