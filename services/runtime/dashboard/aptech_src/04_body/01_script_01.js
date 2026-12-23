/* ---- 261212-216: NAS 동기화 ---- */
var SRV = {who:"jiwoo", lastSync:"", timer:null, busy:false, pending:false, ok:null, msg:"", monthAmount:null, monthAt:"", monthErr:false}; /* 261220-1810D */
function srvUrl(p){ return p + "?who=" + encodeURIComponent((typeof SRV!=="undefined"&&SRV&&typeof SRV.who==="string")?SRV.who.trim():""); } /* 261221-0033D 공백 낀 동기화 이름 방지, 실제 동기화 실행 아님 */ // 261220-1917D
function _srvWon(n){ var _s=(typeof n==="string")?n.replace(/,/g,"").trim():""; var v=(typeof n==="number"&&isFinite(n))?n:((/^\d+(\.\d+)?$/.test(_s))?Number(_s):0) /* 261221-1549D 16진·지수 동기화 금액이 엉뚱하게 보임 방지, 실제 출첵·동기화 실행 아님 */; try{ return (typeof won==="function")?won(v):String(v); }catch(e){ return String(v); } } /* 261221-1236D 쉼표 합계·참값·배열 금액 방지, 실제 출첵·동기화 실행 아님 */ /* 261220-2036D */
function _srvAt(){ try{ var _v=(typeof SRV!=="undefined"&&SRV&&typeof SRV.monthAt==="string")?SRV.monthAt.trim():""; var _m=/^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$/.exec(_v); if(!_m) return ""; var _d=new Date(Date.UTC(+_m[1],+_m[2]-1,+_m[3])); return (_d.getUTCFullYear()===+_m[1]&&_d.getUTCMonth()===+_m[2]-1&&_d.getUTCDate()===+_m[3])?_v:""; }catch(e){ return ""; } } /* 261221-1641D 깨진 기준 날짜 표시 방지, 실제 동기화·출첵 실행 아님 */ /* 261221-0033D */
function _srvState(){ if(typeof SRV==="undefined"||!SRV||typeof SRV!=="object") SRV={who:"",lastSync:"",timer:null,busy:false,pending:false,ok:null,msg:"",monthAmount:null,monthAt:"",monthErr:false}; return SRV; } /* 261220-1942D */
function _srvEl(id){ try{ return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null; }catch(e){ return null; } } /* 261220-2036D */
function srvMark(){
  _srvState();
  var el = _srvEl("srvState");
  if(!el) return;
  var m = "";
  if (SRV.monthErr) {
    m = (SRV.monthAmount === null || SRV.monthAmount === undefined)
      ? " · 이번 달 합계 조회 실패"
      : (" · 이번 달 합계 조회 실패 · 이전 합계 " + _srvWon(SRV.monthAmount) + "원" + (_srvAt() ? " (" + _srvAt().slice(0,10) + " 기준)" : "")); // 261220-1917D
  } else if (SRV.monthAmount !== null && SRV.monthAmount !== undefined) {
    m = " · 이번 달 합계 " + _srvWon(SRV.monthAmount) + "원" + (_srvAt() ? " (" + _srvAt().slice(0,10) + " 기준)" : ""); // 261220-1917D
  }
  var _col = (SRV.ok === null) ? "var(--muted)" : (SRV.ok ? "var(--accent)" : "var(--err)"); // 261220-1917D
  try{ el.textContent = (SRV.ok === null) ? "서버 확인 중…" : (SRV.ok ? ("서버 저장됨 " + (typeof SRV.msg==="string"?SRV.msg:"") + m) : "서버 저장 안 됨 (이 기기에만 남아요)");
  }catch(e){} try{ if(el.style) el.style.color = _col; }catch(e){} /* 261220-2036D */
}
var _srvMonthGen=0; // 261220-2307D 늦은 옛 합계가 최신 합계를 덮지 않게
function srvMonth(){
  var _gen=++_srvMonthGen; // 261220-2307D
  _srvState(); /* 261220-1942D */
  if(typeof fetch!=="function"){ SRV.monthErr=true; srvMark(); return; } // 261220-1917D
  var _pm; try{ _pm=fetch(srvUrl("/aptech/api/summary"), {cache:"no-store"}); }catch(e){ SRV.monthErr=true; srvMark(); return; } Promise.resolve(_pm) /* 261220-2036D */.then(function(r){ return r.json().then(function(d){ if(!r.ok || !d || !d.ok || !d.summary || typeof d.summary.month_amount!=="number" || !isFinite(d.summary.month_amount)) throw new Error("합계 조회 실패"); return d; }); })
  .then(function(d){
    if(_gen!==_srvMonthGen) return; // 261220-2307D
    SRV.monthAmount = d.summary.month_amount;
    SRV.monthAt = (typeof d.updated_at==="string"&&d.updated_at) || (typeof d.summary.updated_at==="string"&&d.summary.updated_at) || new Date().toISOString();
    SRV.monthErr = false; srvMark();
  }).catch(function(){ if(_gen!==_srvMonthGen) return; SRV.monthErr = true; srvMark(); }); // 261220-2307D
}
function srvLoad(){
  _srvState(); srvMark(); /* 261220-1942D */
  if(typeof fetch!=="function"){ SRV.ok=false; srvMark(); return false; } // 261220-1917D·2155D 결과 반환
  var _pl; try{ _pl=fetch(srvUrl("/aptech/api/state"), {cache:"no-store"}); }catch(e){ SRV.ok=false; srvMark(); return false; } return Promise.resolve(_pl) /* 261220-2036D·2155D */.then(function(r){ return r.json().then(function(d){ if(!r.ok) throw new Error("상태 조회 실패"); return d; }); })
  .then(function(d){
    if(!d || !d.ok){ SRV.ok=false; srvMark(); return false; } /* 261220-2155D */
    if(d.exists && (!d.state || typeof d.state!=="object" || Array.isArray(d.state))){ SRV.ok=false; srvMark(); return false; } /* 261220-2155D */
    SRV.ok = true; SRV.msg = ""; srvMark(); srvMonth();
    if(!d.exists || !d.state) { srvSave(); return true; } /* 261220-2155D */
    var remoteAt = (typeof d.updated_at==="string") ? d.updated_at : ""; // 261220-1917D
    var _localAt = (typeof S!=="undefined"&&S&&typeof S.lastSyncAt==="string") ? S.lastSyncAt : "";
    if(remoteAt && remoteAt > _localAt){
      S = (typeof normalizeState==="function")?normalizeState(d.state):d.state; /* 261220-1942D */
      S.lastSyncAt = remoteAt;
      try{ localStorage.setItem(KEY, JSON.stringify(S)); }catch(e){}
      try{ if(typeof renderAll==="function")renderAll(); }catch(e){} try{ if(typeof toast==="function")toast("서버 기록을 불러왔어요"); }catch(e){} /* 261220-2036D */
    } else if(!_localAt){
      if(typeof S!=="undefined"&&S&&typeof S==="object")S.lastSyncAt = remoteAt;
      saveLocal();
      srvSave();
    }
    return true; /* 261220-2155D */
  }).catch(function(){ SRV.ok=false; srvMark(); return false; });
}
function srvSave(){
  _srvState(); /* 261220-1942D */
  try{ if(SRV.timer) clearTimeout(SRV.timer); }catch(e){} /* 261220-2036D */
  try{ SRV.timer = setTimeout(function(){
    if(SRV.busy){ SRV.pending = true; return; } /* 261220-1810D: 저장 중 변경을 버리지 않는다 */
    if(typeof fetch!=="function"){ SRV.ok=false; srvMark(); return; } // 261220-1917D
    SRV.busy = true;
    var _ps; try{ _ps=fetch("/aptech/api/save", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({who:(typeof SRV.who==="string"?SRV.who:""), state:(typeof S!=="undefined"?S:null), updated_at:new Date().toISOString()})}); }catch(e){ SRV.busy=false; SRV.ok=false; srvMark(); if(SRV.pending){ SRV.pending=false; srvSave(); } return; } Promise.resolve(_ps) /* 261220-2036D */
    .then(function(r){ return r.json(); })
    .then(function(d){
      SRV.busy = false;
      if(SRV.pending){ SRV.pending = false; srvSave(); }
      if(d && d.ok){
        var _ua = (typeof d.updated_at==="string") ? d.updated_at : ""; // 261220-1917D
        SRV.ok = true; SRV.lastSync = _ua;
        if(typeof S!=="undefined"&&S&&typeof S==="object")S.lastSyncAt = _ua || S.lastSyncAt;
        saveLocal();
        var t = _ua.slice(11,16);
        SRV.msg = t ? t : "";
      } else { SRV.ok = false; }
      srvMark(); srvMonth();
    }).catch(function(){ SRV.busy = false; SRV.ok = false; srvMark(); srvMonth(); if(SRV.pending){ SRV.pending = false; srvSave(); } });
  }, 1200); }catch(e){ SRV.ok=false; try{ srvMark(); }catch(e2){} } /* 261220-2036D */
}
function saveLocal(){ try{ localStorage.setItem(KEY, JSON.stringify(S)); }catch(e){ try{ toast("저장 공간이 부족해 저장하지 못했어요"); }catch(e2){} } } // 261220-1917D
function save(){ saveLocal(); srvSave(); }
function toast(m){ var t=_srvEl("toast"); if(!t) return; try{ t.textContent=(m==null?"":String(m)); }catch(e){} try{ if(t.classList&&typeof t.classList.add==="function")t.classList.add("on"); }catch(e){} try{ clearTimeout(t._h); t._h=setTimeout(function(){ try{ if(t.classList&&typeof t.classList.remove==="function")t.classList.remove("on"); }catch(e){} },2000); }catch(e){} } /* 261220-2036D */ // 261220-1917D
function esc(s){ /* 261221-1402D 참값·배열 표시 방지, 실제 출첵 실행 아님 */ return ((typeof s==="string"||(typeof s==="number"&&isFinite(s)))?String(s):"").replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];}); }
function uid(){ return "e"+Date.now().toString(36)+Math.random().toString(36).slice(2,6); }
/* 261220-1917D */
