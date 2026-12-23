/* ---- 261217-115: 버튼 하나로 모두 출첵하기 (무토큰·브라우저 로그인 그대로) ----
   자동 로그인·자동 참여 없음. 지우 님 브라우저 세션으로 사이트만 차례로 열고,
   연 항목은 오늘 완료로 표시한다. 팝업이 막히면 그 사실을 화면에 보여 준다. */
function _acPopItems(v){ return Array.isArray(v)?v.filter(function(x){return x&&typeof x==="object"&&!Array.isArray(x);}):[]; } /* 261220-2319D 배열 항목 제외 */
function _acPopUrl(v){ try{ if(typeof v!=="string") return ""; var u=new URL(v.trim()); return (u.protocol==="http:"||u.protocol==="https:")?u.href:""; }catch(e){ return ""; } } /* 261220-2319D 참값·자바스크립트 주소 열기 방지 */ // 261220-1852D
function _acPopEsc(v){ try{ if(typeof v==="number"&&isFinite(v)) v=String(v); if(typeof v!=="string") return ""; /* 261220-2319D 참값 이름 표시 방지 */ return (typeof esc==="function")?esc(v):v; }catch(e){ return ""; } }
function _acPopToday(){ try{ var _v=(typeof todayStr==="function")?todayStr():""; if(typeof _v!=="string") return ""; _v=_v.trim(); var _m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(_v); if(!_m) return ""; var _d=new Date(+_m[1],+_m[2]-1,+_m[3]); return (_d.getFullYear()===+_m[1]&&_d.getMonth()===+_m[2]-1&&_d.getDate()===+_m[3])?_v:""; }catch(e){ return ""; } } /* 261221-1322F 깨진 오늘 날짜가 완료기록에 저장됨 방지, 실제 출첵 실행 아님 */
function _acPopState(){ try{ return (typeof S!=="undefined"&&S&&typeof S==="object")?S:{}; }catch(e){ return {}; } } /* 261220-2051D */
function _acPopSafe(fn,def){ try { return fn(); } catch(e) { return def; } } /* 261220-2027D */
function _acPopRender(){ try { if(typeof renderView==="function") renderView(); } catch(e) {} }
function allCheckPopup(){
  try{ if(typeof document==="undefined"||!document||typeof document.getElementById!=="function"||typeof document.createElement!=="function"||!document.body||typeof document.body.appendChild!=="function") return; }catch(e){ return; } /* 261220-2051D */
  var t=_acPopToday(); if(!t) return; /* 261220-2319D 오늘 날짜 못 읽으면 완료 기록 지움 방지 */
  var _items=_acPopItems(_acPopState().checkins);
  var list=_items.filter(function(c){ try{ return _acPopUrl(c.url)&&(typeof c.doneDate==='string'?c.doneDate.trim():c.doneDate)!==t; }catch(e){ return false; } }); /* 261221-0143D 완료 날짜 공백 있어도 끝난 곳 다시 안 뜸, 실제 출첵 실행 아님 */
  var noLink=_items.filter(function(c){ try{ return !_acPopUrl(c.url)&&(typeof c.doneDate==='string'?c.doneDate.trim():c.doneDate)!==t; }catch(e){ return false; } });
  var old=_acPopSafe(function(){return document.getElementById("allCheckPop");},null); if(old)_acPopSafe(function(){old.remove();});
  var d=null; try{ d=document.createElement("div"); }catch(e){ return; } if(!d) return; /* 261220-2051D */
  try{ d.id="allCheckPop"; }catch(e){}
  try{ if(d.style) d.style.cssText="position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:9999;display:flex;align-items:center;justify-content:center;padding:18px"; }catch(e){}
  var rows=list.map(function(c){ try{
    return '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:11px 0;border-bottom:1px solid var(--line)"><span>'+_acPopEsc(c.site)+' · '+_acPopEsc(c.name)+'</span><button data-ac="'+_acPopEsc((typeof c.id==="string"||typeof c.id==="number")?c.id:"")+'" style="padding:9px 16px;border:0;border-radius:10px;background:var(--cta);color:var(--on-cta);font-weight:700;cursor:pointer">열기</button></div>';
  }catch(e){ return ""; } }).join(""); /* 261220-2051D */
  var noLinkMsg = noLink.length ? '<div style="margin-top:10px;font-size:.8rem;color:var(--warn)">링크가 없어 여기서 못 여는 곳 '+noLink.length+'개: '+_acPopEsc(noLink.map(function(c){ try{ return (c&&typeof c.site==="string")?c.site:""; }catch(e){ return ""; } }).join(", "))+'</div>' : '';
  try{ d.innerHTML='<div style="background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:16px;padding:22px;width:100%;max-width:420px;max-height:85vh;overflow:auto"><div style="font-size:1.1rem;font-weight:700;margin-bottom:6px">모두 출첵하기</div><div style="font-size:.86rem;opacity:.75;margin-bottom:10px">열기를 누르면 사이트가 새 탭으로 열리고, 이 목록에 오늘 완료로 표시돼요. 남은 '+list.length+'개</div>'+(rows||'<div>열 링크가 남아 있지 않아요.</div>')+noLinkMsg+
    '<div id="acRunStatus" style="margin-top:12px">'+_acPopSafe(function(){return (typeof acStatusLine==="function")?acStatusLine():"";},"")+'</div>'+
    '<button id="acRunBtn" style="width:100%;margin-top:8px;padding:13px;border:0;border-radius:12px;background:var(--cta);color:var(--on-cta);font-size:.98rem;font-weight:700;cursor:pointer">실행팀에 맡기기</button>'+
    '<div style="margin-top:5px;font-size:.76rem;opacity:.7">맡기면 실행팀(키링·피클)이 실제로 출첵하고, 상태가 여기 표시돼요.</div>'+
    '<div id="allCheckAll" style="margin-top:14px"></div>'+
    '<button id="allCheckClose" style="width:100%;margin-top:12px;padding:13px;border:0;border-radius:12px;background:var(--soft);color:var(--ink);font-weight:700;cursor:pointer">닫기</button></div>'; }catch(e){ return; } /* 261220-2051D */
  try { document.body.appendChild(d); } catch(e) { return; }
  var _rb=_acPopSafe(function(){return document.getElementById("acRunBtn");},null); if(_rb&&typeof requestCheckinRun==="function") _acPopSafe(function(){_rb.onclick=requestCheckinRun;});
  _acPopSafe(function(){ if(typeof acLoadStatus==="function") acLoadStatus(function(){ var _sb=_acPopSafe(function(){return document.getElementById("acRunStatus");},null); if(_sb&&typeof acStatusLine==="function") _acPopSafe(function(){_sb.innerHTML=acStatusLine();}); }); });
  var blocked=0;
  function openOne(c){
    var w=null; var _u=_acPopUrl(c&&c.url); if(!_u||!_acPopToday()) return false; /* 261220-2319D 깨진 주소·날짜로 완료 표시 방지 */
    try{ w=window.open(_u,"_blank","noopener"); }catch(e){ w=null; }
    if(!w){ blocked++; return false; }
    try{ c.doneDate=_acPopToday(); }catch(e){} try{ c.lastDone=_acPopToday(); }catch(e){} /* 261220-2051D */ _acPopSafe(function(){ if(typeof save==="function") save(); });
    return true;
  }
  try{ (_acPopSafe(function(){return d.querySelectorAll("[data-ac]");},[])||[]).forEach(function(b){ try{
    b.onclick=function(){
      var c=_acPopItems(_acPopState().checkins).find(function(x){return (typeof x.id==="string"||typeof x.id==="number")&&String(x.id)===String(b.dataset&&b.dataset.ac)}); /* 261220-2319D 숫자 번호 버튼이 안 눌리던 것 방지 */ // 261220-1852D
      if(!c) return;
      var _opened=false; try { _opened=openOne(c); } catch(e) { _opened=false; }
      _acPopSafe(function(){
        if(_opened){ b.textContent="완료 ✓"; b.disabled=true; b.style.background="var(--accent)"; b.style.color="var(--on-accent)"; }
        else { b.textContent="팝업 막힘"; b.style.background="var(--err)"; b.style.color="var(--on-accent)"; }
      });
      _acPopRender();
    };
  }catch(e){} }); }catch(e){} /* 261220-2051D */
  var all=_acPopSafe(function(){return document.getElementById("allCheckAll");},null);
  if(list.length>1){
    var ab=null; try{ ab=document.createElement("button"); }catch(e){ ab=null; } /* 261220-2051D */
    if(ab){ try{ ab.textContent="한 번에 차례로 열기 ("+list.length+"개)";
    }catch(e){} try{ if(ab.style) ab.style.cssText="width:100%;padding:12px;border:1px solid var(--line);border-radius:12px;background:var(--accent-bg);color:var(--accent);font-weight:700;cursor:pointer"; }catch(e){}
    var _acRunning=false; // 261220-2230D 연타 중복 열기 방지
    try{ ab.onclick=function(){
      if(_acRunning) return; _acRunning=true; _acPopSafe(function(){ ab.disabled=true; });
      blocked=0;
      list.forEach(function(c,i){ _acPopSafe(function(){ setTimeout(function(){ try { openOne(c); } catch(e) {} }, i*900); }); });
      _acPopSafe(function(){ setTimeout(function(){
        _acRunning=false; // 261220-2230D
        _acPopRender();
        _acPopSafe(function(){ ab.textContent = blocked ? ("팝업이 "+blocked+"개 막혔어요 — 브라우저 팝업 차단을 풀어 주세요") : "열었어요 ✓"; ab.disabled = blocked ? false : true; }); // 261220-2230D 막히면 다시 누를 수 있게
      }, list.length*900 + 400); });
    }; }catch(e){}
    if(all&&typeof all.appendChild==="function") _acPopSafe(function(){all.appendChild(ab);}); }
    var tip=null; try{ tip=document.createElement("div"); }catch(e){ tip=null; } /* 261220-2051D */
    if(tip){ try{ if(tip.style) tip.style.cssText="margin-top:6px;font-size:.78rem;opacity:.7"; }catch(e){}
    try{ tip.textContent="팝업 차단이 켜져 있으면 일부만 열려요. 차단을 풀고 다시 눌러 주세요."; }catch(e){}
    if(all&&typeof all.appendChild==="function") _acPopSafe(function(){all.appendChild(tip);}); }
  }
  var _close=_acPopSafe(function(){return document.getElementById("allCheckClose");},null);
  if(_close) _acPopSafe(function(){ _close.onclick=function(){ _acPopSafe(function(){ if(typeof d.remove==="function")d.remove(); }); _acPopRender(); }; });
  _acPopSafe(function(){ d.onclick=function(e){if(e&&e.target===d){ _acPopSafe(function(){ if(typeof d.remove==="function")d.remove(); }); _acPopRender(); }}; });
}

