/* ---- 261217-118: 실행팀(키링·피클)에 실제 출첵을 맡긴다 ----
   지우님 지시: 버튼이 사이트만 여는 건 자동화가 아니다. 누르면 작업판에 출첵 실행 티켓이
   생기고, 실행팀이 실제로 출첵한다. 화면은 그 티켓 위치로 접수됨→실행중→완료를 보여 준다. */
var AC_STATUS={state:"",label:"",ticket:"",total:0};
function _acList(v){ return Array.isArray(v)?v.filter(function(x){return x&&typeof x==="object";}):[]; }
function _acStr(v){ return typeof v==="string"?v:""; }
function _acNum(v){ if(typeof v!=="number"&&typeof v!=="string")return 0; var _s=(typeof v==="string")?v.replace(/,/g,"").trim():""; var n=(typeof v==="number")?v:((/^\d+(\.\d+)?$/.test(_s))?Number(_s):NaN); /* 261221-1532D 16진·지수 곳수가 엉뚱하게 보임 방지, 실제 출첵 실행 아님 */ return isFinite(n)&&n>0?Math.floor(n):0; } /* 261221-1314D 쉼표 문자열 곳수도 제 곳수로, 실제 출첵 실행 아님 */ /* 261221-0205D 참값·배열 곳수 둔갑 방지 */
function _acCb(cb){ if(typeof cb==="function"){ try{cb();}catch(e){} } }
function _acToast(m){ try{ if(typeof toast==="function")toast(m); }catch(e){} }
function _acEl06(id){ try{ return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null; }catch(e){ return null; } } /* 261220-2041D */
function _acBtn06(b,dis,txt){ if(!b) return; try{ b.disabled=dis; }catch(e){} try{ b.textContent=txt; }catch(e){} }
var _acStatusGen=0; /* 261220-2335D 늦은 옛 응답이 최신 출첵 상태를 덮지 않게 */
function acLoadStatus(cb){
  var _gen=++_acStatusGen; /* 261220-2335D */
  if(typeof fetch!=="function"||typeof srvUrl!=="function"){ _acCb(cb); return; }
  try{
    fetch(srvUrl("/aptech/api/checkin-status"),{cache:"no-store"}).then(function(r){return r.json();}).then(function(d){
      if(_gen===_acStatusGen&&d&&typeof d==="object"&&d.ok){ AC_STATUS={state:_acStr(d.state),label:_acStr(d.state_label),ticket:_acStr(d.ticket),total:_acNum(d.total)}; } /* 261220-2335D */
      _acCb(cb);
    }).catch(function(){ _acCb(cb); });
  }catch(e){ _acCb(cb); }
}
function _acEsc06(v){ try{ return (typeof esc==="function")?esc(v):String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }catch(e){ return String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;"); } } /* 261220-2012D */
function acStatusLine(){
  var st=(typeof AC_STATUS==="object"&&AC_STATUS)?AC_STATUS:{};
  if(!_acStr(st.ticket).trim()) return ""; /* 261221-0010D 공백 상태값도 제 색으로, 실제 출첵 실행 아님 */
  var _st=_acStr(st.state).trim(); var _stKey=_st.replace(/\s+/g,"").toLowerCase(); var col=(_stKey==="실행중"||_stKey==="running"||_stKey==="inprogress")?"var(--cta)":"var(--accent)"; /* 261221-0504D running·실행 중 표기도 실행중 색, 실제 출첵 실행 아님 */
  return '<div style="font-size:.82rem;color:'+col+'">실행 상태: <b>'+_acEsc06(_acStr(st.label))+'</b>'+(_acNum(st.total)?' · '+_acNum(st.total)+'곳':'')+' <span style="opacity:.6">('+_acEsc06(_acStr(st.ticket))+'</span></div>';
}
var _acRunBusy=false; /* 261220-2200D 연타 중복접수 방지 */
function requestCheckinRun(){
  if(_acRunBusy) return; /* 261220-2200D */
  var t=""; try{ if(typeof todayStr==="function")t=_acStr(todayStr()); }catch(e){}
  if(!/^\d{4}-\d{2}-\d{2}$/.test(t)){ _acToast("접수하지 못했어요"); return; } /* 261220-2259D 오늘 날짜 못 읽으면 이미 한 것까지 재접수 방지 */
  var sObj=(typeof S!=="undefined"&&S&&typeof S==="object")?S:{};
  var items=[]; _acList(sObj.checkins).forEach(function(c){ try{ if((typeof c.doneDate==="string"?c.doneDate.trim():"")!==t) items.push({site:_acStr(c.site),name:_acStr(c.name),url:_acStr(c.url)}); }catch(e){} }); /* 261220-2041D */
  if(!items.length){ _acToast("오늘은 이미 다 했어요"); return; }
  var b=_acEl06("acRunBtn"); /* 261220-2041D */
  if(typeof fetch!=="function"){ _acToast("접수하지 못했어요"); return; }
  _acRunBusy=true; _acBtn06(b,true,"접수 중…"); /* 261220-2041D·2200D */
  var who=undefined; try{ who=(typeof SRV!=="undefined"&&SRV&&typeof SRV==="object")?SRV.who:undefined; }catch(e){} /* 261220-2041D */
  try{ fetch("/aptech/api/checkin-request",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({who:who,items:items})})
    .then(function(r){ return r.json().then(function(d){ return {ok:r.ok,d:d}; }); })
    .then(function(x){
      var d=(x&&x.d&&typeof x.d==="object")?x.d:{};
      if(!x.ok||!d.ok){ throw new Error(_acStr(d.error)||"접수하지 못했어요"); }
      AC_STATUS={state:_acStr(d.state)||"접수됨",label:_acStr(d.state_label)||"접수됨(대기)",ticket:_acStr(d.ticket),total:_acNum(d.total)};
      _acToast(_acStr(d.message)||"실행팀에 접수했어요");
      var box=_acEl06("acRunStatus"); if(box){ try{ box.innerHTML=acStatusLine(); }catch(e){} } /* 261220-2041D */
      _acRunBusy=false; _acBtn06(b,false,"실행팀에 맡기기"); /* 261220-2200D */
    })
    .catch(function(e){
      _acToast((e&&typeof e.message==="string"&&e.message)||"접수하지 못했어요");
      _acRunBusy=false; _acBtn06(b,false,"실행팀에 맡기기"); /* 261220-2041D·2200D 잠금 해제 */
    });
  }catch(e){ _acRunBusy=false; _acToast("접수하지 못했어요"); _acBtn06(b,false,"실행팀에 맡기기"); } /* 261220-2041D·2200D */
}
/* 261220-1842D */
