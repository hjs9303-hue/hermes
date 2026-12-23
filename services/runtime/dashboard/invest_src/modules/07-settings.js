/* ===== 07-settings.js — 설정·저장·내보내기 ===== */
/* 261220-1927A: 설정값·도움함수 모양 방어 */
function _setEsc(v){ try{ return (typeof esc==="function")?esc(v):String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }catch(e){ return ""; } }
function _setToast(m){ if(typeof toast==="function") toast(m); }
function _setState(){ return (typeof INV!=="undefined"&&INV&&typeof INV==="object"&&INV.S&&typeof INV.S==="object"&&!Array.isArray(INV.S))?INV.S:{}; }
function _validInvestBackup(data) { // 261220-1857A
  if (!data || typeof data !== "object" || Array.isArray(data)) return false;
  if (!("cfg" in data) && !("trades" in data)) return false;
  if ("cfg" in data && (!data.cfg || typeof data.cfg !== "object" || Array.isArray(data.cfg))) return false;
  if ("trades" in data && !Array.isArray(data.trades)) return false;
  return true;
}
function renderSet() {
  const _s = _setState();
  const c = (_s.cfg && typeof _s.cfg === "object" && !Array.isArray(_s.cfg)) ? _s.cfg : {}; // 261220-1857A
  const total = Array.isArray(_s.trades) ? _s.trades.length : 0;
  let themeCard = ""; try{ themeCard = (typeof renderInvestThemeCard === "function") ? String(renderInvestThemeCard()||"") : ""; }catch(e){ themeCard=""; }
  return `
  ${themeCard}
  <div class="card">
    <h2>운용 방식</h2>
    <div class="grid">
      <div><label>유형</label>
        <select data-f="cfg.mode">
          ${["적립식", "거치식", "인출식"].map((m) => `<option ${(typeof c.mode === "string" && c.mode.trim() === m) ? "selected" : ""}>${m}</option>`).join("")} /* 261221-0504A 앞뒤 공백 운용방식도 선택 표시, 투자 판단 아님 */
        </select>
      </div>
      <div><label>QLD 모아가기 비율 (%)</label><input type="number" inputmode="decimal" data-f="cfg.qldRatio" value="${_setEsc(c.qldRatio==null?"":c.qldRatio)}"></div>
    </div>
    <div class="note">QLD 모아가기: 사이클 수익 일부를 QLD에 모아 다음 종자돈을 만드는 개념이에요. 여기선 비율만 기억해 두고 자동 이체는 하지 않아요.</div>
  </div>
  <div class="card">
    <h2>데이터</h2>
    <div class="note">저장 위치: 이 기기 브라우저. 서버로는 안 올라가요. 기기를 바꾸려면 아래 '내보내기'로 백업하세요. 매매 기록 ${total}건 저장됨.</div>
    <div class="row" style="margin-top:10px">
      <button class="btn ghost sm" data-act="exportData">내보내기 (JSON)</button>
      <button class="btn ghost sm" data-act="importData">가져오기</button>
      <button class="btn danger sm" data-act="resetCfg">설정 초기화</button>
    </div>
    <input type="file" id="importFile" accept="application/json" style="display:none">
  </div>
  <div class="card">
    <h2>안내</h2>
    <div class="note">
      · 이 앱은 <b>계산만</b> 해요. 매수·매도 추천, 자동매매, 자동 로그인은 하지 않아요.<br>
      · 비밀번호·인증번호를 저장하지 않아요.<br>
      · 숫자는 확인된 값과 직접 입력한 값만 보여줘요. 가짜 데이터를 만들지 않아요.<br>
      · 투자 판단과 책임은 본인에게 있어요.
    </div>
    <div class="row" style="margin-top:10px">
      <button class="btn ghost sm" data-act="openTour">사용 가이드 5단계 다시 보기</button>
    </div>
  </div>
  <div class="card">
    <h2>계산식 출처</h2>
    <div class="note">
      오늘의 주문 (V2.2 · V3.0 · V4.0): 헤르메스 정본 계산기(V22Calculator · V30FormulaModule · InfiniteBuyEngineV4) 직접 연동<br>
      VR 5.0 (V · 밴드 · Pool · G): 헤르메스 정본 VR5Engine(value_rebalancing_v5.py) 직접 연동<br>
      현재가 불러오기: 헤르메스 수집 일봉 종가(/api/investment/latest-price) 사용
    </div>
  </div>`;
}

if (typeof ACT!=="undefined"&&ACT&&typeof ACT==="object") Object.assign(ACT, {
  exportData: () => {
    try{
      if(typeof Blob==="undefined"||typeof document==="undefined"||!document||typeof document.createElement!=="function"||typeof URL==="undefined"||!URL||typeof URL.createObjectURL!=="function"){ _setToast("내보내기를 쓸 수 없어요"); return; }
      const blob = new Blob([JSON.stringify(_setState(), null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      if(!a||typeof a.click!=="function"){ _setToast("내보내기를 쓸 수 없어요"); return; }
      a.href = URL.createObjectURL(blob);
      const _bd = new Date(); const _bp = (n) => String(n).padStart(2, "0"); a.download = "invest-backup-" + _bd.getFullYear() + "-" + _bp(_bd.getMonth() + 1) + "-" + _bp(_bd.getDate()) + ".json"; /* 261220-2343A UTC 말고 현지 날짜로 찍어 새벽 전날 방지 */
      a.click();
      if(typeof URL.revokeObjectURL==="function") setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      _setToast("내보냈어요");
    }catch(e){ _setToast("내보내지 못했어요"); }
  },
  importData: () => { try{ const f = (typeof el==="function")?el("importFile"):null; if (f&&typeof f.click==="function") f.click(); }catch(e){} },
  resetCfg: () => {
    if (typeof confirm!=="function"||!confirm("설정값(계산기 입력·VR 값·설정)을 처음 상태로 되돌려요.\n매매 기록은 그대로 남아요.\n\n계속할까요?")) return;
    if(typeof INV==="undefined"||!INV||typeof INV.resetSettings!=="function"){ _setToast("초기화를 쓸 수 없어요"); return; }
    INV.resetSettings();
    if(typeof render==="function") render();
    _setToast("설정을 초기화했어요");
  }
});

if (typeof document!=="undefined"&&document&&typeof document.addEventListener==="function") document.addEventListener("change", (e) => {
  const target=(e&&typeof e==="object")?e.target:null;
  if (target && target.id === "importFile" && target.files && target.files[0]) {
    const file = target.files[0];
    try{ target.value=""; }catch(e){} // 261220-2245A 같은 파일 다시 골라도 change가 다시 뜨게
    if(typeof FileReader==="undefined"){ _setToast("가져오기를 쓸 수 없어요"); return; }
    let rd=null; try{ rd = new FileReader(); }catch(err){ _setToast("가져오기를 쓸 수 없어요"); return; }
    if(!rd||typeof rd.readAsText!=="function"){ _setToast("가져오기를 쓸 수 없어요"); return; }
    rd.onload = () => {
      try {
        const data = JSON.parse(rd.result);
        if (!_validInvestBackup(data)) throw new Error("형식 오류"); // 261220-1857A 배열·빈파일이 기존 자료를 덮지 않게
        if(typeof localStorage==="undefined"||!localStorage||typeof localStorage.setItem!=="function"||typeof INV==="undefined"||!INV||typeof INV.KEY!=="string"||!INV.KEY) throw new Error("저장 자리 없음");
        localStorage.setItem(INV.KEY, JSON.stringify(data));
        _setToast("가져왔어요. 새로고침할게요");
        setTimeout(() => { if(typeof location!=="undefined"&&location&&typeof location.reload==="function") location.reload(); }, 800);
      } catch (err) {
        _setToast("가져오지 못했어요: " + String((err&&err.message)||err||"").slice(0, 60));
      }
    };
    rd.onerror = () => { _setToast("가져오지 못했어요"); }; // 261220-2245A 읽기 실패를 조용히 넘기지 않게
    try{ rd.readAsText(file); }catch(err){ _setToast("가져오지 못했어요"); }
  }
});
