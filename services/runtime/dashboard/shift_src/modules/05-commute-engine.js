/* --- 원문 1-1행: 출퇴근 단일 계산 엔진 (261221-SHIFT-P1) --- */
/* 규칙 정본: ~/.hermes/shared/data/shift_commute_rules.v1.json / 백엔드: shared/lib/shift_commute_core.py
   강차 안내는 호포·광안만. 장산·양산 복귀분은 역간격 2.1분에서 계산(설계서 11/5 오독 금지).
   SHIFT_SSOT_ENGINE=0 롤백 시 호출측이 기존 로컬 계산으로 복귀한다. */
(function(){
'use strict';
var CONST={workStartAfterClockInMin:40,gwanganDropExitMin:15,minRestHours:11,line2StationIntervalMin:2.1,dropStations:['호포','광안']};
var STATIONS=['장산','중동','해운대','동백','벡스코','센텀시티','민락','수영','광안','금련산','남천','경성대·부경대','대연','못골','지게골','문현','국제금융센터·부산은행','전포','서면','부암','가야','동의대','개금','냉정','주례','감전','사상','모덕','덕포','모라','구남','구명','덕천','수정','화명','율리','동원','금곡','호포','증산','부산대양산캠퍼스','남양산','양산','양산중앙'];
function toMin(hhmm,nextDay){var p=String(hhmm).trim().split(':');var h=Number(p[0]),m=Number(p[1]);if(!(h>=0&&h<=23&&m>=0&&m<=59))throw new Error('bad time: '+hhmm);return h*60+m+(nextDay?1440:0);}
function fmtMin(t){t=Math.floor(t);var mm=((t%1440)+1440)%1440;var s=String(Math.floor(mm/60)).padStart(2,'0')+':'+String(mm%60).padStart(2,'0');return t>=1440?s+'(+1)':s;}
function isDropStation(s){return CONST.dropStations.indexOf(s)>=0;}
function gwanganDropExitMin(baseMin,isDrop){return Math.floor(baseMin)+(isDrop?CONST.gwanganDropExitMin:0);}
function returnToGwanganMin(station){var i=STATIONS.indexOf(station);if(i<0)throw new Error('unknown station: '+station);return Math.round(Math.abs(i-STATIONS.indexOf('광안'))*CONST.line2StationIntervalMin*10)/10;}
function computeDiaSchedule(diaNo,dayType,rules){
  diaNo=Math.floor(Number(diaNo));dayType=dayType||'weekday';
  if(diaNo===0)return{dia:0,day_type:dayType,off_duty:true,clock_in:null,work_start:null,clock_out:null,clock_out_min:null};
  var rec=rules&&rules[dayType]?rules[dayType][String(diaNo)]:(typeof DIA_T!=='undefined'?DIA_T[String(diaNo)]:null);
  if(!rec)throw new Error('dia not found: '+diaNo);
  var clockIn=toMin(rec.s),clockOut=toMin(rec.e);
  if(clockOut<clockIn)clockOut+=1440;
  return{dia:diaNo,day_type:dayType,off_duty:false,clock_in:fmtMin(clockIn),work_start:fmtMin(clockIn+CONST.workStartAfterClockInMin),clock_out:fmtMin(clockOut),clock_out_min:clockOut,duration:rec.d||null};
}
var METRO_LINES={"1호선": {"min": 2.3, "st": ["다대포해수욕장", "다대포항", "낫개", "신장림", "장림", "동매", "신평", "하단", "당리", "사하", "괴정", "대티", "서대신", "동대신", "토성", "자갈치", "남포", "중앙", "부산역", "초량", "부산진", "좌천", "범일", "범내골", "서면", "부전", "양정", "시청", "연산", "교대", "동래", "명륜", "온천장", "부산대", "장전", "구서", "두실", "남산", "범어사", "노포"]}, "2호선": {"min": 2.1, "st": ["장산", "중동", "해운대", "동백", "벡스코", "센텀시티", "민락", "수영", "광안", "금련산", "남천", "경성대·부경대", "대연", "못골", "지게골", "문현", "국제금융센터·부산은행", "전포", "서면", "부암", "가야", "동의대", "개금", "냉정", "주례", "감전", "사상", "모덕", "덕포", "모라", "구남", "구명", "덕천", "수정", "화명", "율리", "동원", "금곡", "호포", "증산", "부산대양산캠퍼스", "남양산", "양산", "양산중앙"]}, "3호선": {"min": 2.6, "st": ["수영", "망미", "배산", "물만골", "연산", "종합운동장", "사직", "미남", "만덕", "남산정", "숙등", "덕천", "구포", "강서구청", "체육공원", "대저"]}, "4호선": {"min": 2.1, "st": ["미남", "동래", "수안", "낙민", "충렬사", "명장", "서동", "금사", "반여농산물시장", "석대", "영산대", "동부산대학", "고촌", "안평"]}};
function metroRoute(frm,to,transferMin){if(!frm||!to||frm===to)return null;var tm=(transferMin==null?5:transferMin);var dist={},pq=[];function key(s,l){return s+'|'+l;}Object.keys(METRO_LINES).forEach(function(ln){if(METRO_LINES[ln].st.indexOf(frm)>=0){dist[key(frm,ln)]=0;pq.push([0,frm,ln]);}});while(pq.length){pq.sort(function(a,b){return a[0]-b[0];});var cur=pq.shift(),d=cur[0],st=cur[1],ln=cur[2];if(d>dist[key(st,ln)])continue;var arr=METRO_LINES[ln].st,i=arr.indexOf(st),step=METRO_LINES[ln].min;[i-1,i+1].forEach(function(k){if(k>=0&&k<arr.length){var nk=key(arr[k],ln),nd=d+step;if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;pq.push([nd,arr[k],ln]);}}});Object.keys(METRO_LINES).forEach(function(ln2){if(ln2!==ln&&METRO_LINES[ln2].st.indexOf(st)>=0){var nk=key(st,ln2),nd=d+tm;if(dist[nk]==null||nd<dist[nk]){dist[nk]=nd;pq.push([nd,st,ln2]);}}});}var best=null;Object.keys(dist).forEach(function(k){if(k.split('|')[0]===to&&(best==null||dist[k]<best))best=dist[k];});return best==null?null:{mins:Math.round(best),from:frm,to:to};}
var api={CONST:CONST,STATIONS:STATIONS,toMin:toMin,fmtMin:fmtMin,isDropStation:isDropStation,gwanganDropExitMin:gwanganDropExitMin,returnToGwanganMin:returnToGwanganMin,computeDiaSchedule:computeDiaSchedule,metroRoute:metroRoute,METRO_LINES:METRO_LINES};
if(typeof window!=='undefined')window.ShiftCommuteCore=api;
if(typeof module!=='undefined'&&module.exports)module.exports=api;
})();
/* @@SH-SLICE-END@@ */
