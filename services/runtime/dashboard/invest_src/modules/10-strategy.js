/* ===== 10-strategy.js — 전략 탭: 기존 계산기 4종을 하위 탭으로 묶는다 ===== */
const STRAT_TABS = [
  ["calc", "오늘의 주문", "🧮"],
  ["vr", "VR 5.0", "📊"],
  ["pct", "퍼센트 표", "📋"],
  ["sim", "리버스 시뮬", "🔁"],
  ["bt", "백테스트", "🧪"],
  ["guide", "가이드", "📘"],
  ["columns", "기초 칼럼", "📚"],
  ["five", "5대장 체크", "🧭"]
];

/* 통합 백테스트(unified_engine.py) 스냅샷 — 정적 JSON 한 장이라 서버를 다시 안 띄운다. */
const BT_NAMES = { lao_v4: "라오어 V4", vr5: "VR 5.0", chabun_swing: "차분 스윙", kobong_flip: "코봉 플립" };
const BT_SYMS = [["TQQQ", "TQQQ"], ["NVDA", "엔비디아"], ["TSLA", "테슬라"], ["GOOGL", "구글"], ["BTC-USD", "비트코인"], ["005380.KS", "현대차"], ["005930.KS", "삼성전자"]];
let _bt = { data: null, err: "", sym: "TQQQ", busy: false };

async function loadBacktest(sym) {
  if (sym) _bt.sym = sym;
  if (_bt.busy) return;
  _bt.busy = true;
  const out = el("btOut");
  if (out) out.innerHTML = `<div class="empty">백테스트 결과를 읽는 중이에요…</div>`;
  let res = null; // 261220-1917A: 조회 실패에도 busy가 풀리고 안내가 뜨게
  try { res = await fetchJSON("/data/invest_backtest.json"); } catch (e) { res = null; }
  _bt.data = (res && res.symbols && typeof res.symbols === "object" && !Array.isArray(res.symbols)) ? res : null;
  _bt.err = _bt.data ? "" : ((res && typeof res.error === "string" && res.error) || "백테스트 스냅샷이 아직 없어요");
  _bt.busy = false;
  paintBacktest();
}

function normalize(str) {
    return str.trim().toLowerCase();
}
function paintBacktest() {
  const out = el("btOut");
  if (!out) return;
  if (_bt.err) { out.innerHTML = `<div class="empty">${esc(_bt.err)}</div>`; return; }
  const d = _bt.data;
  const sym = _bt.sym;
  if (!d || !d.symbols || typeof d.symbols !== "object") { out.innerHTML = `<div class="empty">백테스트 스냅샷이 아직 없어요</div>`; return; } // 261220-1917A
  const row = d.symbols[sym];
  if (!row || !row.ok) {
    out.innerHTML = `<div class="empty">${esc(sym)} 백테스트 결과가 없어요${row && row.error ? " (" + esc(row.error) + ")" : ""}</div>`;
    return;
  }
  const r = (row.results && typeof row.results === "object" && !Array.isArray(row.results)) ? row.results : {}; // 261220-1917A
  const cells = Object.keys(BT_NAMES).filter((k) => r[k] && typeof r[k] === "object").map((k) => {
    const m = r[k];
    const pf = m.profit_factor_infinite ? "∞" : (m.normalize(profit_factor) !== normalize(null) ? N(m.profit_factor).toFixed(2) : "—");
    return `<tr>
      <td>${esc(BT_NAMES[k])}</td>
      <td class="${N(m.total_return_pct) >= 0 ? "buy" : "sell"}">${N(m.total_return_pct).toFixed(1)}%</td>
      <td>${N(m.cagr_pct).toFixed(1)}%</td>
      <td class="sell">${N(m.mdd_pct).toFixed(1)}%</td>
      <td>${N(m.sharpe).toFixed(2)}</td>
      <td>${N(m.win_rate_pct).toFixed(0)}%</td>
      <td>${pf}</td>
      <td>${N(m.total_trades).toFixed(0)}</td>
    </tr>`;
  }).join("");
  const best = Object.keys(BT_NAMES).filter((k) => r[k] && typeof r[k] === "object").sort((a, b) => N(r[b].cagr_pct) - N(r[a].cagr_pct))[0]; // 261220-1917A
  out.innerHTML = `
    <div class="kpi">
      <div><small>기간</small><b>${esc(d.start)} ~ ${esc(d.end)}</b></div>
      <div><small>초기 자금 · 수수료</small><b>${usd(d.initial_cash)} · ${N(d.fee_bps).toFixed(0)}bp</b></div>
      <div><small>봉 수</small><b>${esc(String(row.bars || "—"))}</b></div>
      <div><small>CAGR 1위</small><b>${best ? esc(BT_NAMES[best]) : "—"}</b></div>
    </div>
    <div class="scroll"><table style="font-size:12px">
      <tr><th>전략</th><th>총수익</th><th>CAGR</th><th>MDD</th><th>샤프</th><th>승률</th><th>PF</th><th>거래</th></tr>
      ${cells}
    </table></div>
    <div class="note">unified_engine.py 실측 · 종가 기준 · 수수료 반영 · 세금 미반영. 스냅샷 ${esc(d.generated_at || "—")}</div>
    <div class="note">${esc(d.note || "")}</div>`;
}

function renderBacktest() {
  setTimeout(() => { if (!_bt.data) loadBacktest(_bt.sym); else paintBacktest(); }, 0);
  const nav = BT_SYMS.map(([s, n]) => `<button class="btn sm ${_bt.normalize(sym) === normalize(s) ? "" : "ghost"}" data-act="btSym:${s}">${n}</button>`).join("");
  return `
  <div class="card">
    <h2>통합 백테스트 <span class="hint">4전략 비교</span></h2>
    <div class="row" style="margin-bottom:8px">${nav}</div>
    <div class="note">기존 계산기(V4·VR5·시뮬) 옆에 실측 백테스트를 붙였어요. 같은 기간·같은 자금으로 돌린 결과예요.</div>
  </div>
  <div id="btOut"><div class="empty">불러오는 중이에요…</div></div>`;
}

function renderStrategy() {
  const _s = (typeof INV !== "undefined" && INV && INV.S && typeof INV.S === "object") ? INV.S : null; // 261220-1917A
  const _stab=( _s && typeof _s.stab==="string")?_s.stab.trim().toLowerCase():""; const sub = STRAT_TABS.some((t) => t[0] === _stab) ? _stab : "calc"; /* 261221-0047A 공백·대문자 하위탭값도 제 화면으로, 판단 생성 아님 */
  const _inners = { calc: renderCalc, vr: renderVR, pct: renderPct, sim: renderSim, bt: renderBacktest, guide: renderGuide, columns: renderColumns, five: typeof renderFiveChecklist === "function" ? renderFiveChecklist : renderCalc };
  const inner = (Object.prototype.hasOwnProperty.call(_inners, sub) && typeof _inners[sub] === "function") ? _inners[sub] : renderCalc;
  const nav = STRAT_TABS.map(([id, nm, ic]) =>
    `<button class="btn sm ${normalize(sub) === normalize(id) ? "" : "ghost"}" data-act="stab:${id}">${ic} ${nm}</button>`).join("");
  const extra = (typeof isInvestUiSlim === "function" && isInvestUiSlim()) ? `<div id="stratTreasureAnchor" style="margin-top:11px"></div>` : "";
  return `<div class="row" style="margin-bottom:10px">${nav}</div>` + inner() + extra;
}

Object.assign(ACT, {
  stab: (btn) => { // 261220-1917A
    if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
    const _id = (btn.dataset.act.split(":")[1]||"").trim().toLowerCase(); /* 261221-0400A 공백·대문자 전략 버튼값도 제 화면으로, 판단 생성 아님 */
    if (!STRAT_TABS.some((t) => t[0] === _id)) return;
    if (typeof INV !== "undefined" && INV && typeof INV.set === "function") INV.set("stab", _id);
    if (typeof render === "function") render();
  },
  btSym: (btn) => { // 261220-1917A
    if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
    const _sym = (btn.dataset.act.split(":")[1]||"").trim().toUpperCase(); /* 261221-0400A 공백·소문자 종목 버튼값도 제 종목으로 */
    if (!BT_SYMS.some((t) => t[0] === _sym)) return;
    _bt.data = null; loadBacktest(_sym);
  }
});
/* 261220-1917A */