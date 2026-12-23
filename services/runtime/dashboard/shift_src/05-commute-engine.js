/* 261221-SHIFT-P1 출퇴근 단일 계산 엔진(JS) — rules json과 동일 수치. SHIFT_SSOT_ENGINE=0 롤백 시 호출측이 기존 65-commute 사용 */
(function(g){var RULES=null;
function setRules(r){RULES=r;}
function metroRoute(frm,to){if(!RULES||!frm||!to||frm===to)return null;
 var dist={},prev={},Q=[];
 Object.keys(RULES.metro_lines).forEach(function(ln){if(RULES.metro_lines[ln].st.includes(frm)){dist[frm+"|"+ln]=0;Q.push([0,frm+"|"+ln]);}});
 while(Q.length){Q.sort(function(a,b){return a[0]-b[0];});var cur=Q.shift(),d=cur[0],k=cur[1];if(d>dist[k])continue;
  var p=k.split("|"),st=p[0],ln=p[1],arr=RULES.metro_lines[ln].st,i=arr.indexOf(st),step=RULES.metro_lines[ln].min;
  [i-1,i+1].forEach(function(j){if(j<0||j>=arr.length)return;var nk=arr[j]+"|"+ln,nd=d+step;if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;Q.push([nd,nk]);}});
  Object.keys(RULES.metro_lines).forEach(function(ln2){if(ln2===ln||!RULES.metro_lines[ln2].st.includes(st))return;var nk=st+"|"+ln2,nd=d+RULES.transfer_min;if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;Q.push([nd,nk]);}});}
 var best=null;Object.keys(dist).forEach(function(k){if(k.split("|")[0]===to&&(best==null||dist[k]<dist[best]))best=k;});
 return best==null?null:{mins:Math.round(dist[best]),from:frm,to:to};}
g.ShiftCommuteCore={setRules:setRules,metroRoute:metroRoute};
if(typeof module!=="undefined")module.exports=g.ShiftCommuteCore;
})(typeof window!=="undefined"?window:globalThis);
