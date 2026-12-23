/* 261220-2150D 저장목록·입력값 던짐 격리, 실제 출첵 실행 없음 */
/* 261220-1948D: 입력시트 상태·도움함수 모양 방어 */
function _sheetEsc(v){ try{ if(typeof v==="number"&&isFinite(v)) v=String(v); if(typeof v!=="string") return ""; return (typeof esc==='function')?esc(v):v.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }catch(e){ return ""; } } /* 261221-1610D 참값·덩어리 사이트값이 글자로 보임 방지, 실제 출첵 실행 아님 */
function _sheetToast(m){ try{ if(typeof toast==="function")toast(m); }catch(e){} }
function _sheetUid(){ try{ if(typeof uid==="function")return uid(); }catch(e){} return "id-"+Date.now()+"-"+Math.floor(Math.random()*1000000); }
function _sheetToday(){ try{ if(typeof todayStr==="function"){ var _s=String(todayStr()||"").trim(); var _m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(_s); if(_m){ var _d=new Date(+_m[1],+_m[2]-1,+_m[3]); if(_d.getFullYear()===+_m[1]&&_d.getMonth()===+_m[2]-1&&_d.getDate()===+_m[3]) return _s; } } }catch(e){} var d=new Date(); return d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0"); } /* 261221-1351D 오늘 날짜값 참값·배열·없는 날짜면 실제 오늘로, 출첵 실행 아님 */
function _sheetSave(){ try{ if(typeof save==="function")save(); }catch(e){} }
function _sheetRenderView(){ try{ if(typeof renderView==="function")renderView(); }catch(e){} }
function _sheetRenderAll(){ try{ if(typeof renderAll==="function")renderAll(); }catch(e){} }
function _sheetPanels(){ try{ return (typeof PANELS!=="undefined"&&Array.isArray(PANELS))?PANELS:[]; }catch(e){ return []; } }
function _sheetEl(id){ if(typeof document==="undefined"||!document||typeof document.getElementById!=="function") return null; try{ return document.getElementById(id)||null; }catch(e){ return null; } }
/* ---- 시트(입력) ---- */
function _ensureList(key){ try{ if(typeof S==="undefined"||!S||typeof S!=="object"||Array.isArray(S)){ try{ globalThis.S={}; }catch(e){ return null; } } if(!Array.isArray(S[key])) S[key]=[]; return Array.isArray(S[key])?S[key]:null; }catch(e){ return null; } }
function _sheetPush(key,item){ try{ var l=_ensureList(key); if(!l) return false; l.push(item); return true; }catch(e){ return false; } } /* 261220-1840D 깨진 저장목록 방어 */
var _sheetSaving=false; // 261220-2320D 저장 연타 중복 방지
function openSheet(html){ _sheetSaving=false; /* 261220-2320D 새 입력창 열 때만 다시 저장 가능 */ var p=_sheetEl("sheetPane"),s=_sheetEl("sheet"); if(!p||!s) return; try{ if(!s.classList||typeof s.classList.add!=="function") return; p.innerHTML=html; s.classList.add("on"); }catch(e){} } /* 261220-1929D 요소 없음 방어 */
function _sheetVal(id){ var el=_sheetEl(id); try{ return (el&&typeof el.value==="string")?el.value:null; }catch(e){ return null; } }
function _sheetNum(v){ var s=(typeof v==="string")?v.replace(/,/g,"").trim():""; return (typeof v==="number"&&isFinite(v))?v:((/^\d+(\.\d+)?$/.test(s))?Number(s):NaN); } /* 261221-1505D 16진·지수 표기가 엉뚱한 금액으로 저장됨 방지, 실제 출첵 실행 아님 */ /* 261221-1312B 쉼표 입력 금액도 저장에, 실제 출첵 실행 아님 */
function closeSheet(){ var s=_sheetEl("sheet"); try{ if(s&&s.classList&&typeof s.classList.remove==="function") s.classList.remove("on"); }catch(e){} }

function addEarning(site){
  openSheet('<h3>적립 기록</h3>'+
    '<div class="f"><label>사이트</label><input id="eSite" value="'+_sheetEsc(site||"")+'" placeholder="예: 지마켓"></div>'+
    '<div class="f"><label>금액(원)</label><input id="eAmt" type="number" inputmode="numeric" placeholder="0"></div>'+
    '<div class="f"><label>종류</label><select id="eKind">'+
      '<option value="cash">현금</option><option value="point">현금성 포인트</option>'+
      '<option value="store">몰 전용 적립금</option><option value="coupon">쿠폰</option><option value="prize">경품</option></select></div>'+
    '<div class="f"><label>상태</label><select id="eStatus">'+
      '<option value="confirmed">확정</option><option value="pending">대기</option><option value="unverified">미확인</option></select></div>'+
    '<div class="f"><label>소멸일(있으면)</label><input id="eExp" type="date"></div>'+
    '<div class="btns"><button class="btn pri" onclick="saveEarning()">저장</button><button class="btn ghost" onclick="closeSheet()">취소</button></div>');
}
function saveEarning(){
  if(_sheetSaving) return; // 261220-2320D
  var _site=_sheetVal("eSite"),_amt=_sheetVal("eAmt"),_kind=_sheetVal("eKind"),_status=_sheetVal("eStatus"),_exp=_sheetVal("eExp");
  if(_site===null||_amt===null||_kind===null||_status===null||_exp===null){ _sheetToast("입력 칸을 찾지 못했어요"); return; }
  var site=_site.trim();
  var amt=_sheetNum(_amt); /* 261221-1312B */
  if(!site){ _sheetToast("사이트를 적어 주세요"); return; }
  if(!isFinite(amt)||amt<=0){ _sheetToast("금액을 적어 주세요"); return; }
  var _kindN=["cash","point","store","coupon","prize"].indexOf(String(_kind).trim().toLowerCase())>=0?String(_kind).trim().toLowerCase():"cash"; var _statusN=["confirmed","pending","unverified"].indexOf(String(_status).trim().toLowerCase())>=0?String(_status).trim().toLowerCase():"unverified"; /* 261221-0153D 종류·상태 공백·대문자 있어도 확정 합계 유지, 실제 출첵 실행 아님 */
  if(!_sheetPush("earnings",{id:_sheetUid(),date:_sheetToday(),site:site,amount:amt,
    kind:_kindN,
    status:_statusN,
    expiry:_exp||""})){ _sheetToast("저장하지 못했어요"); return; }
  _sheetSaving=true; _sheetSave(); closeSheet(); /* 261220-2320D */ _sheetRenderAll(); _sheetToast("적립을 기록했어요");
}

function addSurvey(){
  openSheet('<h3>설문 추가</h3>'+
    '<div class="f"><label>패널</label><select id="vPanel">'+(_sheetPanels()).filter(function(p){return typeof p==='string';}).map(function(p){return '<option>'+_sheetEsc(p)+'</option>';}).join("")+'</select></div>'+
    '<div class="f"><label>설문명</label><input id="vName" placeholder="예: 12월 이용 만족도 조사"></div>'+
    '<div class="f"><label>예상 보상(원)</label><input id="vReward" type="number" inputmode="numeric" placeholder="0"></div>'+
    '<div class="f"><label>예상 소요(분)</label><input id="vMin" type="number" inputmode="numeric" placeholder="0"></div>'+
    '<div class="f"><label>마감일</label><input id="vDead" type="date"></div>'+
    '<div class="f"><label>참여 링크</label><input id="vUrl" placeholder="https://"></div>'+
    '<div class="btns"><button class="btn pri" onclick="saveSurvey()">저장</button><button class="btn ghost" onclick="closeSheet()">취소</button></div>');
}
function saveSurvey(){
  if(_sheetSaving) return; // 261220-2320D
  var _name=_sheetVal("vName"),_panel=_sheetVal("vPanel"),_reward=_sheetVal("vReward"),_min=_sheetVal("vMin"),_dead=_sheetVal("vDead"),_url=_sheetVal("vUrl");
  if(_name===null||_panel===null||_reward===null||_min===null||_dead===null||_url===null){ _sheetToast("입력 칸을 찾지 못했어요"); return; }
  var name=_name.trim();
  if(!name){ _sheetToast("설문명을 적어 주세요"); return; }
  var reward=_sheetNum(_reward)||0; /* 261221-1312B */
  var minutes=_sheetNum(_min)||0;
  if(!isFinite(reward)||reward<0||!isFinite(minutes)||minutes<0){ _sheetToast("보상·소요는 0 이상으로 적어 주세요"); return; }
  if(!_sheetPush("surveys",{id:_sheetUid(),panel:_panel,name:name,
    reward:reward,
    minutes:minutes,
    deadline:_dead||"",
    url:_url.trim(),status:"todo"})){ _sheetToast("저장하지 못했어요"); return; }
  _sheetSaving=true; _sheetSave(); closeSheet(); /* 261220-2320D */ _sheetRenderView(); _sheetToast("설문을 추가했어요");
}

function addContest(){
  openSheet('<h3>공모전·경품 추가</h3>'+
    '<div class="f"><label>이름</label><input id="cName" placeholder="예: ○○ 슬로건 공모전"></div>'+
    '<div class="f"><label>상금·경품</label><input id="cPrize" placeholder="예: 1만원 상품권 50명"></div>'+
    '<div class="f"><label>마감일</label><input id="cDead" type="date"></div>'+
    '<div class="f"><label>AI 사용 조건</label><select id="cAi"><option value="">모름</option><option value="허용">허용</option><option value="금지">금지</option></select></div>'+
    '<div class="f"><label>공고 링크</label><input id="cUrl" placeholder="https://"></div>'+
    '<div class="btns"><button class="btn pri" onclick="saveContest()">저장</button><button class="btn ghost" onclick="closeSheet()">취소</button></div>');
}
function saveContest(){
  if(_sheetSaving) return; // 261220-2320D
  var _name=_sheetVal("cName"),_prize=_sheetVal("cPrize"),_dead=_sheetVal("cDead"),_ai=_sheetVal("cAi"),_url=_sheetVal("cUrl");
  if(_name===null||_prize===null||_dead===null||_ai===null||_url===null){ _sheetToast("입력 칸을 찾지 못했어요"); return; }
  var name=_name.trim();
  if(!name){ _sheetToast("이름을 적어 주세요"); return; }
  if(!_sheetPush("contests",{id:_sheetUid(),name:name,prize:_prize.trim(),
    deadline:_dead||"",ai:_ai,
    url:_url.trim()})){ _sheetToast("저장하지 못했어요"); return; }
  _sheetSaving=true; _sheetSave(); closeSheet(); /* 261220-2320D */ _sheetRenderView(); _sheetToast("추가했어요");
}

function addReferral(){
  openSheet('<h3>내 추천인 추가</h3>'+
    '<div class="f"><label>서비스</label><input id="rSvc" placeholder="예: ○○패널"></div>'+
    '<div class="f"><label>내 코드·링크</label><input id="rCode" placeholder="내 추천인 코드"></div>'+
    '<div class="btns"><button class="btn pri" onclick="saveReferral()">저장</button><button class="btn ghost" onclick="closeSheet()">취소</button></div>');
}
function saveReferral(){
  if(_sheetSaving) return; // 261220-2320D
  var _svc=_sheetVal("rSvc"),_code=_sheetVal("rCode");
  if(_svc===null||_code===null){ _sheetToast("입력 칸을 찾지 못했어요"); return; }
  var s=_svc.trim();
  if(!s){ _sheetToast("서비스를 적어 주세요"); return; }
  if(!_sheetPush("referrals",{id:_sheetUid(),service:s,code:_code.trim()})){ _sheetToast("저장하지 못했어요"); return; }
  _sheetSaving=true; _sheetSave(); closeSheet(); /* 261220-2320D */ _sheetRenderView(); _sheetToast("추가했어요");
}

