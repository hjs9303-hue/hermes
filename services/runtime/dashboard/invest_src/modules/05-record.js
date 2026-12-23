/* ===== 05-record.js — 매매 기록 + 체결 판정 ===== */
/* 체결 판정: 기록에 넣은 주문가와 현재가를 비교해 체결/미체결을 표시(간이).
   매수: 현재가 ≤ 주문가 → 체결 후보 · 매도: 현재가 ≥ 주문가 → 체결 후보. 실제 체결은 증권사가 결정. */

function _recSameId(a,b){ return ((typeof a==="string"&&a.trim()!=="")||(typeof a==="number"&&isFinite(a)))&&((typeof b==="string"&&b.trim()!=="")||(typeof b==="number"&&isFinite(b)))&&String(a).trim()===String(b).trim(); } /* 261221-1444A 숫자·공백 기록 번호도 같은 기록으로, 실제 주문 아님 */
function _recToday(){ const d=new Date(); const p=n=>String(n).padStart(2,"0"); return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate()); } // 261220-2307A UTC 날짜라 새벽에 전날로 찍히던 것 방지
function _recTrades(){ const tr=(typeof INV!=='undefined'&&INV.S&&Array.isArray(INV.S.trades))?INV.S.trades:[]; return tr.filter(t=>t&&typeof t==='object'&&!Array.isArray(t)); /* 261220-2326A 배열 기록 제외 */ }
function recListHtml() {
  const tr = _recTrades(); // 261220-1855A
  if (!tr.length) return `<div class="empty">아직 기록이 없어요. 아래에서 첫 거래를 추가해 보세요.</div>`;
  const rows = tr.slice().reverse().map((t) => {
    const cur = N(t.cur);
    const ord = N(t.price);
    let fill = "—";
    const _sideRaw = (typeof t.side === "string") ? t.side.trim() : ""; const _side = /^buy$/i.test(_sideRaw) ? "매수" : (/^sell$/i.test(_sideRaw) ? "매도" : _sideRaw); /* 261221-0447A buy·sell 표기도 체결 표시, 주문 실행 아님 */
    if (cur > 0 && ord > 0 && (_side === "매수" || _side === "매도")) {
      if (_side === "매수") fill = cur <= ord ? `<span class="pill b">체결가능</span>` : `<span class="pill h">미체결</span>`;
      else fill = cur >= ord ? `<span class="pill s">체결가능</span>` : `<span class="pill h">미체결</span>`;
    }
    return `<tr>
      <td>${esc(t.date)}</td>
      <td class="${_side === "매수" ? "buy" : (_side === "매도" ? "sell" : "")}">${esc(_side || "—")}</td>
      <td>${esc(t.ticker)}</td>
      <td>${ord ? ord.toLocaleString("ko-KR") : "—"}</td>
      <td>${N(t.qty)}</td>
      <td>${fill}</td>
      <td><button class="btn sm danger" data-act="delTrade:${esc((typeof t.id==="string"||typeof t.id==="number")?t.id:"")}">삭제</button></td>
    </tr>`;
  }).join("");
  return `<div class="scroll"><table>
    <tr><th>날짜</th><th>구분</th><th>종목</th><th>주문가</th><th>수량</th><th>체결</th><th></th></tr>
    ${rows}</table></div>`;
}

function renderRec() {
  if (typeof ensureCyclesInitialized === "function") ensureCyclesInitialized();
  if (typeof renderJournal === "function") return renderJournal();
  const today = _recToday();
  return `
  <div class="card">
    <h2>새 거래 기록</h2>
    <div class="grid">
      <div><label>날짜</label><input type="date" id="recDate" value="${today}"></div>
      <div><label>구분</label><select id="recSide"><option>매수</option><option>매도</option></select></div>
      <div><label>종목</label><input id="recTicker" value="${esc((typeof INV!=="undefined"&&INV.S&&INV.S.calc&&typeof INV.S.calc==="object"&&typeof INV.S.calc.ticker==="string")?INV.S.calc.ticker:"")}"></div>
      <div><label>주문가</label><input type="number" inputmode="decimal" step="0.01" id="recPrice" value="0"></div>
      <div><label>수량</label><input type="number" inputmode="numeric" id="recQty" value="0"></div>
      <div><label>현재가 (체결 판정용)</label><input type="number" inputmode="decimal" step="0.01" id="recCur" value="0"></div>
    </div>
    <div class="row" style="margin-top:10px">
      <button class="btn" data-act="addTrade">기록 추가</button>
    </div>
  </div>
  <div class="card">
    <h2>기록 <span class="hint">${_recTrades().length}건</span></h2>
    <div id="recOut">${recListHtml()}</div>
  </div>`;
}

Object.assign(ACT, {
  addTrade: () => {
    const t = {
      id: Date.now().toString(36),
      date: (()=>{ const _d=el("recDate")&&el("recDate").value; if(typeof _d!=="string") return _recToday(); const _s=_d.trim(); const _m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(_s); if(!_m) return _recToday(); const _dt=new Date(+_m[1],+_m[2]-1,+_m[3]); return (_dt.getFullYear()===+_m[1]&&_dt.getMonth()===+_m[2]-1&&_dt.getDate()===+_m[3])?_s:_recToday(); /* 261220-2326A 2026-99-99 같은 없는 날짜 방지 */ })(), /* 261220-2326A 깨진 날짜 저장 방지 */
      side: (()=>{ const _s=el("recSide")&&el("recSide").value; return (typeof _s==="string")?_s.trim():""; })(),
      ticker: (()=>{ const _t=el("recTicker")&&el("recTicker").value; return (typeof _t==="string"&&_t.trim())?_t.trim():"—"; })(),
      price: N(el("recPrice") && el("recPrice").value),
      qty: N(el("recQty") && el("recQty").value),
      cur: N(el("recCur") && el("recCur").value)
    };
    if (!(t.qty > 0) || !(t.price > 0) || (t.side !== "매수" && t.side !== "매도")) { toast("주문가와 수량을 입력하세요"); return; } /* 261220-2326A 음수 주문가·수량 저장 방지 */
    if (typeof INV==="undefined"||!INV.S||typeof INV.S!=="object") { toast("기록 자료를 불러오지 못했어요"); return; } // 261220-1905A
    if (!Array.isArray(INV.S.trades)) { try { INV.S.trades = []; } catch(e) { toast("기록을 저장하지 못했어요"); return; } } // 261220-1855A
    try { INV.S.trades.push(t); } catch(e) { toast("기록을 저장하지 못했어요"); return; } // 261220-2155A
    let _saved=false; try { _saved=!!INV.save(); } catch(e) { _saved=false; }
    if (!_saved) { try { const _i=INV.S.trades.indexOf(t); if (_i>=0) INV.S.trades.splice(_i,1); } catch(e) {} toast("기록을 저장하지 못했어요"); return; } // 261220-2155A 저장실패 메모리잔류 방지
    const out = el("recOut");
    if (out) out.innerHTML = recListHtml();
    bindView();
    toast("기록했어요 (" + INV.S.trades.length + "건)");
  },
  delTrade: (b) => {
    if (typeof INV==="undefined"||!INV.S||typeof INV.S!=="object"||!b||!b.dataset||typeof b.dataset.act!=="string") return; // 261220-1905A
    const id = b.dataset.act.startsWith("delTrade:") ? b.dataset.act.slice(9).trim() : ""; if (!id) return; /* 261221-1818D 빈 삭제 버튼값은 현재 기록 유지, 투자판단 아님 */
    const _prev = INV.S.trades; // 261220-2155A
    const _before = _recTrades().length; try { INV.S.trades = _recTrades().filter((x) => !_recSameId(x.id, id)); } catch(e) { toast("삭제하지 못했어요"); return; } if (INV.S.trades.length === _before) { toast("삭제할 기록을 찾지 못했어요"); return; } /* 261221-1444A 못 찾으면 삭제됐다고 알리지 않음 */
    let _saved=false; try { _saved=!!INV.save(); } catch(e) { _saved=false; }
    if (!_saved) { try { INV.S.trades = _prev; } catch(e) {} toast("삭제하지 못했어요"); return; } // 261220-2155A 삭제 성공위장 방지
    const out = el("recOut");
    if (out) out.innerHTML = recListHtml();
    bindView();
    toast("삭제했어요");
  }
});
/* 261220-1905A */
