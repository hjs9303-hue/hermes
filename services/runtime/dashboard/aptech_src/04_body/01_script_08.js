/* 261217-115: 링크 없는 출첵 항목에 지우 님이 직접 주소를 넣는다.
   주소를 지어내지 않고, 한 번 넣으면 서버(localStorage+NAS)에 남는다. */
/* 261220-1927D: 주소입력·첫그리기 도움함수 모양 방어 */
function _acUrlToast(m){ try{ if(typeof toast==="function") toast(m); }catch(e){} } /* 261220-2015D 알림 던져도 저장 흐름 유지 */
function _acUrlGet(o,k,fb){ try{ var v=o?o[k]:undefined; return v===undefined?fb:v; }catch(e){ return fb; } } /* 261220-2129D */
function setCheckinUrl(id){
  var _checkins=_acUrlGet((typeof S!=="undefined"&&S&&typeof S==="object")?S:null,"checkins",[]);
  var _list=Array.isArray(_checkins)?_checkins:[];
  var c=null; try{ c=_list.find(function(x){if(!x||typeof x!=="object")return false; var _xid=_acUrlGet(x,"id",null); return _xid===id||(_xid!==null&&_xid!==undefined&&id!==null&&id!==undefined&&String(_xid).trim()===String(id).trim());}); }catch(e){ c=null; } /* 261221-0047D 숫자·문자열 항목 번호 어긋나도 주소 입력 열리게, 실제 출첵 실행 아님 */
  if(!c) return;
  var _url=_acUrlGet(c,"url",""); var cur=(typeof _url==="string")?_url:"";
  var _siteRaw=_acUrlGet(c,"site",""); var _site=(typeof _siteRaw==="string"&&_siteRaw.trim())?_siteRaw.trim():"출첵"; /* 261220-2306D 공백 이름 방지 */
  if(typeof window==="undefined"||!window||typeof window.prompt!=="function"){ _acUrlToast("주소 입력을 쓸 수 없어요"); return; }
  var v=null; try{ v=window.prompt(_site+" 출첵 주소를 붙여넣어 주세요.\n(예: https://...)", cur); }catch(e){ _acUrlToast("주소 입력을 쓸 수 없어요"); return; } /* 261220-2015D */
  if(v===null||v===undefined) return;
  try{ v=String(v).trim(); }catch(e){ _acUrlToast("주소 입력을 쓸 수 없어요"); return; }
  if(!v){ _acUrlToast("주소를 넣지 않았어요"); return; }
  if(!/^https?:\/\//i.test(v)) v="https://"+v;
  if(/\s/.test(v)||!/^https?:\/\/[^\s\/]+(?:\/[^\s]*)?$/i.test(v)){ _acUrlToast("주소를 다시 확인해 주세요"); return; } /* 261220-2262D 주소 없는 https·공백 주소 저장 방지 */
  var _hostPort=v.split('/')[2]; var _portM=_hostPort.match(/:(\d+)$/); if(_portM&&(Number(_portM[1])<1||Number(_portM[1])>65535)){ _acUrlToast("주소를 다시 확인해 주세요"); return; } /* 261220-2331D 범위 밖 포트 저장 방지 */
  var _host=_hostPort.replace(/:\d+$/,''); if(!_host.split('.').every(function(x){return /^[\p{L}\p{N}](?:[\p{L}\p{N}-]*[\p{L}\p{N}])?$/u.test(x);})){ _acUrlToast("주소를 다시 확인해 주세요"); return; } /* 261220-2306D 점만 있는 주소 저장 방지 */
  try{ c.url=v; }catch(e){ _acUrlToast("주소를 저장하지 못했어요"); return; } /* 261220-1955D */
  var _saved=true; try{ if(typeof save==="function") save(); }catch(e){ _saved=false; } /* 261220-2331D 저장 실패를 성공으로 알리지 않음 */
  try{ if(typeof renderView==="function") renderView(); }catch(e){}
  _acUrlToast(_saved?(_site+" 링크를 저장했어요"):"링크를 저장하지 못했어요");
}
function renderAll(){ /* 261220-1955D: 하나 던져도 나머지가 죽지 않게 */
  [typeof renderKpi==="function"?renderKpi:null,typeof renderChart==="function"?renderChart:null,typeof renderTabs==="function"?renderTabs:null,typeof renderView==="function"?renderView:null].forEach(function(fn){ try{ if(fn) fn(); }catch(e){} });
}
try{ renderAll(); }catch(e){}
try{ if(typeof srvLoad==="function"){ var _sl=srvLoad(); if(_sl&&typeof _sl.catch==="function")_sl.catch(function(){}); } }catch(e){} /* 261220-2015D */
