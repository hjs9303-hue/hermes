/* ---- 동작 ---- */
function _acItems(v){ return Array.isArray(v)?v.filter(function(x){return x&&typeof x==='object'&&!Array.isArray(x);}):[]; } /* 261220-2314D 배열 항목 제외 */ // 261220-1855D
function _acS(){ return (typeof S!=="undefined"&&S&&typeof S==="object")?S:null; } // 261220-1905D
/* 261220-1931D: 도움함수 모양 방어 */
function _acToday(){ try{ var _v=(typeof todayStr==="function")?todayStr():""; if(typeof _v!=="string") return ""; _v=_v.trim(); var _m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(_v); if(!_m) return ""; var _d=new Date(+_m[1],+_m[2]-1,+_m[3]); return (_d.getFullYear()===+_m[1]&&_d.getMonth()===+_m[2]-1&&_d.getDate()===+_m[3])?_v:""; }catch(e){ return ""; } } /* 261221-1614D 참값·없는 날짜가 오늘 날짜로 기록됨 방지, 실제 출첵 실행 아님 */
function _acToast(m){ try{ if(typeof toast==="function")toast(m); }catch(e){} }
function _acEsc(v){ try{ if(typeof v==="number"&&isFinite(v)) v=String(v); if(typeof v!=="string") return ""; /* 261220-2314D 참값 이름 표시 방지 */ return (typeof esc==="function")?esc(v):v.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }catch(e){ return ""; } }
function _acWon(v){ try{ var _s=(typeof v==="string")?v.replace(/,/g,"").trim():""; var n=(typeof v==="number"&&isFinite(v))?v:((/^-?\d+(\.\d+)?$/.test(_s))?Number(_s):0); return (typeof won==="function")?won(n):n; }catch(e){ return 0; } } /* 261221-1503D 16진·지수 금액이 엉뚱한 금액으로 보임 방지, 실제 출첵 실행 아님 */ /* 261221-1228D 쉼표 금액도 제 금액으로, 실제 출첵 실행 아님 */ /* 261220-2314D 참거짓·배열 금액 방지 */
function toggleCheckin(id){
  var t=_acToday(); var _s=_acS(); if(!_s||!t) return;
  if(!((typeof id==="string"&&id.trim()!=="")||(typeof id==="number"&&isFinite(id)))) return; /* 261220-2314D 깨진 번호가 이름 없는 항목 전부 토글 방지 */ var _done=false; _acItems(_s.checkins).forEach(function(c){ try{ if(!_done&&(typeof c.id==="string"||typeof c.id==="number")&&String(c.id).trim()===String(id).trim()){ /* 261221-0320D 공백·숫자문자열 토글 번호도 제 항목으로, 실제 출첵 실행 아님 */ _done=true; c.doneDate=(c.doneDate===t)?"":t; c.lastDone=t; } }catch(e){} }); /* 261220-2314D 중복 번호는 첫 항목만 */ // 261220-2032D
  if(typeof save==="function"){ try{save();}catch(e){} }
  if(typeof renderAll==="function"){ try{renderAll();}catch(e){} }
}
function openUrl(u){ if(typeof u!=="string") return; u=u.trim(); if(!/^https?:\/\//i.test(u)) return; /* 261220-2357D javascript 등 비웹 주소 열림 방지 */ try{ if(typeof window!=="undefined"&&window&&typeof window.open==="function"){ window.open(u,"_blank","noopener"); return; } throw 0; }catch(e){ try{ if(typeof location!=="undefined"&&location)location.href=u; }catch(e2){} } }
function refreshAll(){ if(typeof renderAll==="function"){ try{renderAll();}catch(e){} } /* 261220-2155D 실패면 성공안내 금지 */
  if(typeof srvLoad!=="function"){ _acToast("현황을 새로 불러오지 못했어요"); return; }
  var _p=null; try{ _p=srvLoad(); }catch(e){ _acToast("현황을 새로 불러오지 못했어요"); return; }
  if(_p&&typeof _p.then==="function"){ _p.then(function(v){ _acToast(v===false?"현황을 새로 불러오지 못했어요":"현황을 새로 불러왔어요"); },function(){ _acToast("현황을 새로 불러오지 못했어요"); }); }
  else _acToast(_p===false?"현황을 새로 불러오지 못했어요":"현황을 새로 불러왔어요");
} // 261220-2032D·2155D
function showExpiring(){
  if(typeof openSheet!=="function") return;
  var t=new Date(), lim=new Date(t.getFullYear(),t.getMonth(),t.getDate()+7,23,59,59,999); /* 261220-2347D 딱 7일째 소멸분까지 포함 */
  var _s=_acS(); var soon=_acItems(_s&&_s.earnings).filter(function(e){ // 261220-1855D·1905D
    if(typeof e.expiry!=='string'||!e.expiry) return false;
    var _m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(e.expiry.trim()); if(!_m) return false; /* 261220-2248D 없는 날짜가 다음달로 밀림 방지 */
    var d=new Date(e.expiry.trim()+"T23:59:59");
    if(isNaN(d.getTime())||d.getFullYear()!==+_m[1]||d.getMonth()!==+_m[2]-1||d.getDate()!==+_m[3]) return false;
    return d>=t && d<=lim;
  });
  try{ openSheet('<h3>7일 안에 소멸</h3>'+(soon.length?soon.map(function(e){ // 261220-2032D
    return '<div class="row"><div class="main"><div class="name">'+_acEsc(e.site)+' · '+_acWon(e.amount)+'원</div><div class="meta"><span>소멸 '+_acEsc(e.expiry)+'</span></div></div></div>';
  }).join(""):'<div class="empty">7일 안에 소멸하는 적립이 없어요.</div>')+
  '<div class="btns"><button class="btn" onclick="closeSheet()">닫기</button></div>'); }catch(e){ _acToast("소멸 안내를 열지 못했어요"); }
}
function exportJson(){
  try{
    var _s=_acS(); if(!_s){ _acToast("내보낼 자료가 없어요"); return; } // 261220-1905D 빈 백업 방지
    if(typeof Blob==="undefined"||typeof document==="undefined"||!document||typeof document.createElement!=="function"||!document.body||typeof document.body.appendChild!=="function"||typeof URL==="undefined"||!URL||typeof URL.createObjectURL!=="function"){ _acToast("내보내지 못했어요"); return; } // 261220-1931D
    var blob=new Blob([JSON.stringify(_s,null,2)],{type:"application/json"});
    var a=document.createElement("a");
    if(!a||typeof a!=="object"||typeof a.click!=="function"){ _acToast("내보내지 못했어요"); return; }
    a.href=URL.createObjectURL(blob);
    a.download="aptech-backup-"+(_acToday()||"backup")+".json";
    document.body.appendChild(a); a.click(); try{ if(typeof a.remove==="function")a.remove(); }catch(e){} // 261220-2032D
    try{ if(typeof URL.revokeObjectURL==="function")setTimeout(function(){ try{ URL.revokeObjectURL(a.href); }catch(e){} },3000); }catch(e){}
    _acToast("내보냈어요");
  }catch(e){ _acToast("내보내지 못했어요"); }
}
/* 261220-1905D */
