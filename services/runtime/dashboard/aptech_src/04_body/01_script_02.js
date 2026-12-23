/* ---- 집계 ---- */
function _aggList(v){ try{ return Array.isArray(v)?v.filter(function(x){ try{return x&&typeof x==="object"&&!Array.isArray(x);}catch(e){return false;} }):[]; /* 261220-2312D 배열 항목 제외 */ }catch(e){ return []; } } /* 261220-2124D */
function _aggS(){ try{ return (typeof S!=="undefined"&&S&&typeof S==="object")?S:null; }catch(e){ return null; } }
function sumBy(list,f){ var t=0; if(typeof f!=="function") return 0; _aggList(list).forEach(function(x){ try{ var _v=f(x); var _s=(typeof _v==="string")?_v.replace(/,/g,"").trim():""; var n=(typeof _v==="number"&&isFinite(_v))?_v:((/^\d+(\.\d+)?$/.test(_s))?Number(_s):0); /* 261221-1555D 16진·지수 금액이 엉뚱한 합계로 보임 방지, 실제 출첵 실행 아님 */ t+=(n>0)?n:0; }catch(e){} }); /* 261221-1248D 쉼표 문자열 금액도 합계에, 실제 출첵 실행 아님 */ /* 261220-2312D 참거짓·배열 금액 방지 */ return t; } // 261220-2026D · 261220-2255D 음수 적립이 합계에서 빠짐 방지
function confirmed(){ try{ var _s=_aggS(); return _aggList(_s&&_s.earnings).filter(function(e){ try{return (typeof e.status==="string"?e.status.trim().toLowerCase():"")==="confirmed"; /* 261221-0005D 대문자 확정 상태도 합계에 */ /* 261220-2358D 공백 낀 확정 상태도 합계에 */}catch(err){return false;} }); }catch(e){ return []; } }
function kpi(){
  var _t=""; try{ _t=todayStr(); }catch(e){} var t=(typeof _t==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(_t))?_t:"", month=t?t.slice(0,7):"\0"; /* 261220-2256D 날짜 못 읽으면 날짜없는 적립이 합계에 섞임 방지 */
  var conf=confirmed();
  var todaySum=sumBy(conf.filter(function(e){ try{return !!t&&(typeof e.date==="string"?e.date.trim():e.date)===t;}catch(err){return false;} }) /* 261221-1322D 저장된 날짜 앞뒤 공백 있어도 오늘 합계에 들어감, 실제 출첵 실행 아님 */,function(e){return e.amount;});
  var _vd=function(s){ if(typeof s!=="string") return false; var m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(s); if(!m) return false; var d=new Date(+m[1],+m[2]-1,+m[3]); return d.getFullYear()===+m[1]&&d.getMonth()===+m[2]-1&&d.getDate()===+m[3]; }; /* 261220-2351D 없는 날짜가 이번 달 합계에 섞임 방지 */ var monthSum=sumBy(conf.filter(function(e){ try{var _dd=(typeof e.date==="string")?e.date.trim():e.date; return _vd(_dd)&&_dd.slice(0,7)===month;}catch(err){return false;} }),function(e){return e.amount;}); /* 261221-1322D 날짜 공백 있어도 이번달 합계에 들어감 */
  var refundable=sumBy(conf.filter(function(e){ try{var _k=(typeof e.kind==="string")?e.kind.trim().toLowerCase():""; return (_k==="cash"||_k==="point")&&e.refundable!==false;}catch(err){return false;} }),function(e){return e.amount;});
  var todo=0;
  var _s=_aggS(); _aggList(_s&&_s.checkins).forEach(function(c){ try{ if((typeof c.doneDate==="string"?c.doneDate.trim():c.doneDate)!==t) todo++; }catch(e){} });
  _aggList(_s&&_s.surveys).forEach(function(v){ try{ var _vs=(typeof v.status==="string"?v.status.trim().toLowerCase():""); if(_vs!=="done"&&_vs!=="skip"&&_vs!=="완료"&&_vs!=="건너뜀"&&_vs!=="skipped") todo++; /* 261221-0400D 완료·건너뜀 설문은 할 일 수에서 빼기, 실제 출첵 실행 아님 */ }catch(e){} });
  return {todaySum:todaySum,monthSum:monthSum,refundable:refundable,todo:todo};
}
function _aggEl(id){ try{ return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null; }catch(e){ return null; } } // 261220-2026D
function renderKpi(){
  var k; try{ k=kpi(); }catch(e){ k={todaySum:0,monthSum:0,refundable:0,todo:0}; } var _s=_aggS();
  var _set=function(id,make){ try{ var e=_aggEl(id); if(e) e.innerHTML=(typeof make==="function")?make():make; }catch(err){} };
  var _txt=function(id,txt){ try{ var e=_aggEl(id); if(e) e.textContent=txt; }catch(err){} };
  _set("kpiToday",function(){return won(k.todaySum)+"<small>원</small>";});
  _set("kpiMonth",function(){return won(k.monthSum)+"<small>원</small>";});
  _set("kpiRefund",function(){return won(k.refundable)+"<small>원</small>";});
  _set("kpiTodo",function(){return won(k.todo)+"<small>건</small>";});
  _txt("today",function(){ try{ return new Date().toLocaleDateString("ko-KR",{month:"long",day:"numeric",weekday:"long"}); }catch(e){ return ""; } }());
  _txt("synced","저장 "+_aggList(_s&&_s.earnings).length+"건");
}
function renderChart(){
  var days=[], i, t; try{ t=new Date(); }catch(e){ return; }
  var _pad=function(x){ try{ return pad(x); }catch(e){ return String(x); } }; for(i=6;i>=0;i--){ var d=new Date(t.getTime()-i*86400000); days.push(d.getFullYear()+"-"+_pad(d.getMonth()+1)+"-"+_pad(d.getDate())); } // 261220-2026D
  var conf=confirmed();
  var vals=days.map(function(d){ return sumBy(conf.filter(function(e){ try{return (typeof e.date==='string'?e.date.trim():e.date)===d;}catch(err){return false;} }),function(e){return e.amount;}); }); /* 261221-0130D 수익 날짜 공백 있어도 주간 막대 포함, 실제 출첵 실행 아님 */
  var max=Math.max.apply(null,vals.concat([1]));
  var _chart=_aggEl("chart"); if(!_chart) return; try{ _chart.innerHTML=days.map(function(d,idx){ // 261220-2026D
    var h=Math.max(2,Math.round(vals[idx]/max*70));
    return '<div class="col"><div class="bar'+(vals[idx]?"":" zero")+'" style="height:'+h+'px"></div><div class="dl">'+(idx===6?"오늘":d.slice(5).replace("-","/"))+'</div></div>';
  }).join(""); }catch(e){}
}
/* 261220-1850D */
/* 261220-1910D */
