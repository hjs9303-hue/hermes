/* ===== 18-journal.js — 체결 일지 입력 · 보유 · 원금 · T 자동 갱신 · 수정/삭제 되돌리기 (261217-IB07) ===== */
function _jToday(){ const d=new Date(); const p=n=>String(n).padStart(2,"0"); return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate()); } // 261220-2320A UTC 날짜라 새벽에 전날로 찍히던 것 방지
/* 수기 체결 기록 전용: 매수/매도 추천이나 자동주문 기능은 넣지 않는다.
   공식 기준(IB01):
   - V2.2 / V4.0: T = 누적투입금 ÷ 1회매수금 (소수 셋째 자리 반올림)
   - V3.0: T = 누적투입금 ÷ 1회매수금 (소수 둘째 자리 올림)
   - 매수/리버스매수: 보유수량 += 수량, 누적투입금 += (체결가 × 수량 + 수수료), 평단 = 누적투입금 ÷ 보유수량
   - 매도/리버스매도: 평단 유지, 매도원가 = 평단 × 매도수량, 누적투입금 -= 매도원가, 실현손익 += (회수금 - 매도원가)
   - 수정/삭제 시 처음부터 순서대로 다시 계산해 오차 없이 되돌린다. */

let _jEditId = "";
function _jSameId(a,b){ return ((typeof a==="string"&&a.trim()!=="")||(typeof a==="number"&&isFinite(a)))&&((typeof b==="string"&&b.trim()!=="")||(typeof b==="number"&&isFinite(b)))&&String(a).trim()===String(b).trim(); } /* 261221-1209A 숫자·공백 체결 id도 같은 기록으로, 실제 주문 아님 */
let _jMktStrip = "";
let _jMktLoading = false;

function _jRound2(v) { return Math.round(N(v, 0) * 100) / 100; }
function _jRound3(v) { return Math.round(N(v, 0) * 1000) / 1000; }
function _jRound4(v) { return Math.round(N(v, 0) * 10000) / 10000; }

function calcTradeT(invested, capital, split, ver) {
  const cap = Math.max(0, N(capital, 0));
  const div = Math.max(1, Math.round(N(split, 40)));
  const oneBuy = cap / div;
  if (oneBuy <= 0 || N(invested, 0) <= 0) return 0;
  const raw = N(invested, 0) / oneBuy;
  if (String(ver || "").toUpperCase() === "V3.0") {
    return Math.ceil(raw * 100 - 1e-9) / 100;
  }
  return _jRound3(raw);
}

function getJournalTradesForCycle(cycle) {
  const all = Array.isArray(INV.S.trades) ? INV.S.trades : [];
  if (!cycle) return all.slice();
  const cTicker = String(cycle.ticker || "").trim().toUpperCase();
  return all.filter((t) => {
    if (t.cycleId) return t.cycleId === cycle.id;
    return String(t.ticker || "").trim().toUpperCase() === cTicker;
  });
}

function sortTradesChrono(list) {
  return (list || []).slice().sort((a, b) => {
    const da = String(a.date || "");
    const db = String(b.date || "");
    if (da !== db) return da < db ? -1 : 1;
    return N(a.seq, 0) - N(b.seq, 0);
  });
}

function recomputeCycleFromTrades(cycle, trades) {
  const seed = Math.max(0, N(cycle && cycle.seed, N(INV.S.calc && INV.S.calc.capital, 4000)));
  const split = Math.max(1, Math.round(N(cycle && cycle.split, N(INV.S.calc && INV.S.calc.split, 40))));
  const ver = (cycle && cycle.ver) || INV.S.ver || "V4.0";
  const baseQty = Math.max(0, Math.round(N(cycle && cycle.baseSnapshot && cycle.baseSnapshot.qty, 0)));
  const baseInv = Math.max(0, N(cycle && cycle.baseSnapshot && cycle.baseSnapshot.invested, 0));

  let qty = baseQty;
  let invested = baseInv;
  let realizedProfit = 0;
  const warnings = [];
  const ordered = sortTradesChrono(trades);

  for (const t of ordered) {
    const px = Math.max(0, N(t.price, 0));
    const q = Math.max(0, Math.round(N(t.qty, 0)));
    const fee = Math.max(0, N(t.fee, 0));
    const side = String(t.side || "매수");
    if (px <= 0 || q <= 0) continue;

    if (side === "매수" || side === "리버스매수") {
      qty += q;
      invested += px * q + fee;
    } else if (side === "매도" || side === "리버스매도") {
      const sellQ = Math.min(qty, q);
      if (q > qty) {
        warnings.push(`${t.date || ""} ${side} ${q}주 중 보유(${qty}주) 초과분은 제외했어요.`);
      }
      if (sellQ > 0) {
        const avg = qty > 0 ? invested / qty : 0;
        const soldCost = avg * sellQ;
        const proceeds = px * sellQ - fee;
        realizedProfit += proceeds - soldCost;
        qty -= sellQ;
        invested = qty > 0 ? Math.max(0, invested - soldCost) : 0;
      }
    }
  }

  const avgPrice = qty > 0 && invested > 0 ? _jRound4(invested / qty) : 0;
  const roundedInv = _jRound2(invested);
  const roundedProfit = _jRound2(realizedProfit);
  const tVal = calcTradeT(roundedInv, seed, split, ver);
  const cash = _jRound2(Math.max(0, seed + roundedProfit - roundedInv));
  const progressPct = Math.min(100, Math.round((tVal / split) * 1000) / 10);

  return {
    seed,
    split,
    ver,
    qty,
    invested: roundedInv,
    avgPrice,
    T: tVal,
    cash,
    realizedProfit: roundedProfit,
    progressPct,
    tradeCount: ordered.length,
    warnings
  };
}

function _ensureCycleBaseline(cycle) {
  if (!cycle || cycle.baseSnapshot) return;
  const existing = getJournalTradesForCycle(cycle);
  if (!existing.length) {
    cycle.baseSnapshot = {
      qty: Math.max(0, Math.round(N(cycle.qty, N(INV.S.calc.qty, 0)))),
      invested: Math.max(0, N(cycle.invested, N(INV.S.calc.invested, 0))),
      avgOverride: Math.max(0, N(cycle.avgOverride, N(INV.S.calc.avgOverride, 0)))
    };
  }
}

function applyJournalToActiveCycle() {
  const cycle = typeof getActiveCycle === "function" ? getActiveCycle() : null;
  const list = getJournalTradesForCycle(cycle);
  const res = recomputeCycleFromTrades(cycle, list);

  if (cycle) {
    cycle.qty = res.qty;
    cycle.invested = res.invested;
    cycle.avgOverride = res.qty > 0 ? res.avgPrice : 0;
    cycle.tOverride = "";
    if (!list.length && cycle.baseSnapshot) {
      cycle.qty = cycle.baseSnapshot.qty;
      cycle.invested = cycle.baseSnapshot.invested;
      cycle.avgOverride = cycle.baseSnapshot.avgOverride;
      delete cycle.baseSnapshot;
    }
    if (typeof _applyCycleToCalc === "function") _applyCycleToCalc(cycle);
  } else {
    INV.S.calc.qty = res.qty;
    INV.S.calc.invested = res.invested;
    INV.S.calc.avgOverride = res.qty > 0 ? res.avgPrice : 0;
    INV.S.calc.tOverride = "";
  }
  INV.save();
  return res;
}

async function fetchJournalMktStrip() {
  if (_jMktLoading) return;
  _jMktLoading = true;
  const today = _jToday();
  try {
    const [macro, series] = await Promise.all([
      apiGet("/api/investment/macro"),
      apiGet("/api/charts/daily-series?ticker=TQQQ&timeframe=1d")
    ]);
    const parts = [];
    let asOf = "";
    const bars = (series && Array.isArray(series.bars)) ? series.bars.filter((b) => N(b.close) > 0) : [];
    if (bars.length) {
      const last = bars[bars.length - 1];
      const peak = Math.max.apply(null, bars.map((b) => N(b.close)));
      const dd = peak > 0 ? (N(last.close) / peak - 1) * 100 : NaN;
      if (Number.isFinite(dd)) parts.push("TQQQ 낙폭 " + dd.toFixed(1) + "%");
      asOf = String(last.date || "").slice(0, 10);
    }
    const risk = (macro && macro.risk && macro.risk.items) || {};
    const vix = risk.vix || {};
    if (Number.isFinite(N(vix.value, NaN))) parts.push("VIX " + N(vix.value).toFixed(1));
    if (!asOf && vix.date) asOf = String(vix.date).slice(0, 10);
    const fx = (macro && macro.fx && macro.fx.live) || {};
    if (Number.isFinite(N(fx.rate, NaN))) parts.push("환율 " + Math.round(N(fx.rate)).toLocaleString("ko-KR") + "원");
    _jMktStrip = parts.length ? parts.join(" · ") + " · 기준일 " + (asOf || today) : "시장 맥락 미확인 · " + today;
  } catch (e) {
    _jMktStrip = "시장 맥락 미확인 · " + today;
  }
  _jMktLoading = false;
  const box = el("jMktStrip");
  if (box) box.textContent = _jMktStrip;
}

function journalListHtml(trades) {
  if (!trades.length) {
    return `<div class="empty">아직 체결 기록이 없어요. 위에서 첫 체결을 입력해 보세요.</div>`;
  }
  const rows = sortTradesChrono(trades).reverse().map((t) => {
    const isBuy = t.side === "매수" || t.side === "리버스매수";
    const amt = _jRound2(N(t.price) * N(t.qty) + (isBuy ? N(t.fee) : -N(t.fee)));
    return `<tr>
      <td>${esc(t.date)}</td>
      <td class="${isBuy ? "buy" : "sell"}">${esc(t.side)}</td>
      <td>${esc(t.ticker)}${t.memo ? `<div class="hint">${esc(t.memo)}</div>` : ""}</td>
      <td>${usdPrice(t.price)}</td>
      <td>${N(t.qty)}주</td>
      <td>${usd(amt)}</td>
      <td style="white-space:nowrap">
        <button class="btn sm ghost" data-act="jEdit:${esc(t.id)}">수정</button>
        <button class="btn sm danger" data-act="jDelete:${esc(t.id)}">삭제</button>
      </td>
    </tr>`;
  }).join("");
  return `<div class="scroll"><table>
    <tr><th>날짜</th><th>구분</th><th>종목</th><th>체결가</th><th>수량</th><th>금액</th><th>관리</th></tr>
    ${rows}
  </table></div>`;
}

function renderJournal() {
  if (!_jMktStrip) fetchJournalMktStrip(); // AX27: 기록 화면 열 때 낙폭·VIX·환율 한줄 자동 첨부
  const cycle = typeof getActiveCycle === "function" ? getActiveCycle() : null;
  const trades = getJournalTradesForCycle(cycle);
  const res = recomputeCycleFromTrades(cycle, trades);
  const editing = _jEditId ? (INV.S.trades || []).find((x) => x && _jSameId(x.id,_jEditId)) : null; /* 261221-1209A */
  const today = _jToday();
  const defTicker = editing ? editing.ticker : (cycle ? cycle.ticker : INV.S.calc.ticker);
  const defSide = editing ? editing.side : "매수";

  const cycleChips = (Array.isArray(INV.S.cycles) && INV.S.cycles.length > 1)
    ? `<div class="row" style="margin-bottom:8px">${INV.S.cycles.map((c) =>
        `<button class="btn sm ${cycle && c.id === cycle.id ? "" : "ghost"}" data-act="jPickCycle:${esc(c.id)}">${esc(c.ticker)} #${c.cycleNo || 1}</button>`
      ).join("")}</div>`
    : "";

  const warns = res.warnings.map((w) => `<div class="warn">${esc(w)}</div>`).join("");

  return `
  <div class="card">
    <h2>체결 요약 · 자동 계산 <span class="tag ok">${esc(res.ver)} · ${esc(cycle ? cycle.ticker : INV.S.calc.ticker)}</span></h2>
    ${cycleChips}
    ${warns}
    <div class="kpi">
      <div><small>보유 수량</small><b>${res.qty.toLocaleString("ko-KR")}주</b></div>
      <div><small>평균 매수가 (평단)</small><b>${res.avgPrice > 0 ? usdPrice(res.avgPrice) : "미보유"}</b></div>
      <div><small>회차 T · 진행률</small><b>${res.T} / ${res.split} <small style="display:inline">(${res.progressPct}%)</small></b></div>
      <div><small>누적 투입금</small><b>${usd(res.invested)}</b></div>
      <div><small>원금 · 남은 현금</small><b>${usd(res.seed)} · ${usd(res.cash)}</b></div>
      <div><small>실현 손익 (매도 확정)</small><b class="${res.realizedProfit >= 0 ? "buy" : "sell"}">${res.realizedProfit >= 0 ? "+" : ""}${usd(res.realizedProfit)}</b></div>
    </div>
    <div class="note" id="jMktStrip">${esc(_jMktStrip || "체결을 입력하거나 고치면 보유수량·평단·원금 잔액·회차 T가 자동으로 다시 계산돼요.")}</div>
  </div>

  <div class="card">
    <h2>${editing ? "체결 기록 수정" : "새 체결 기록"} <span class="hint">수기 입력 · 자동주문 없음</span></h2>
    <div class="grid">
      <div><label>날짜</label><input type="date" id="jDate" value="${esc(editing ? editing.date : today)}"></div>
      <div><label>구분</label>
        <select id="jSide">
          ${["매수", "매도", "리버스매수", "리버스매도"].map((s) => `<option value="${s}" ${defSide === s ? "selected" : ""}>${s}</option>`).join("")}
        </select>
      </div>
      <div><label>종목</label><input id="jTicker" value="${esc(defTicker)}" placeholder="TQQQ"></div>
      <div><label>체결 단가 ($)</label><input type="number" inputmode="decimal" step="0.01" id="jPrice" value="${editing ? editing.price : ""}" placeholder="예: 50.25"></div>
      <div><label>수량 (주)</label><input type="number" inputmode="numeric" id="jQty" value="${editing ? editing.qty : ""}" placeholder="예: 10"></div>
      <div><label>수수료 ($, 선택)</label><input type="number" inputmode="decimal" step="0.01" id="jFee" value="${editing ? N(editing.fee) : 0}"></div>
    </div>
    <div style="margin-top:8px">
      <label>메모 (선택)</label>
      <input id="jMemo" value="${esc(editing ? (editing.memo || "") : "")}" placeholder="예: 전반전 별% LOC 체결">
    </div>
    <div class="row" style="margin-top:10px">
      <button class="btn" data-act="jSave">${editing ? "수정 저장 · 다시 계산" : "체결 기록 · 자동 반영"}</button>
      ${editing ? `<button class="btn ghost" data-act="jCancel">취소</button>` : ""}
    </div>
  </div>

  <div class="card">
    <h2>체결 내역 <span class="hint">${trades.length}건</span></h2>
    <div id="jListOut">${journalListHtml(trades)}</div>
  </div>`;
}

Object.assign(ACT, {
  jPickCycle: (b) => { /* 261221-1806B 없는·공백 일지 버튼값은 현재 화면 유지, 투자판단 아님 */
    const _a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; const id=_a.startsWith("jPickCycle:")?_a.slice(11).trim():""; if(!id) return;
    if (typeof switchCycle === "function" && switchCycle(id)) {
      _jEditId = "";
      render();
    }
  },
  jSave: () => {
    const _dateRaw = (el("jDate") && typeof el("jDate").value === "string") ? el("jDate").value.trim() : ""; const _dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(_dateRaw); const _dd = _dm ? new Date(+_dm[1], +_dm[2] - 1, +_dm[3]) : null; const date = (_dd && _dd.getFullYear() === +_dm[1] && _dd.getMonth() === +_dm[2] - 1 && _dd.getDate() === +_dm[3]) ? _dateRaw : _jToday(); /* 261221-2036A 없는 날짜·깨진 구분값이 엉뚱한 체결기록으로 저장됨 방지, 투자판단 아님 */
    const _sideRaw = (el("jSide") && typeof el("jSide").value === "string") ? el("jSide").value.trim() : ""; const side = /^buy$/i.test(_sideRaw) ? "매수" : (/^sell$/i.test(_sideRaw) ? "매도" : (_sideRaw === "매도" ? "매도" : "매수"));
    const ticker = String((el("jTicker") && typeof el("jTicker").value === "string" && el("jTicker").value.trim()) ? el("jTicker").value : ((INV.S && INV.S.calc && typeof INV.S.calc.ticker === "string" && INV.S.calc.ticker.trim()) ? INV.S.calc.ticker : "TQQQ")).trim().toUpperCase();
    const price = N(el("jPrice") && el("jPrice").value, 0);
    const qty = Math.round(N(el("jQty") && el("jQty").value, 0));
    const fee = Math.max(0, N(el("jFee") && el("jFee").value, 0));
    let memo = (el("jMemo") && el("jMemo").value.trim()) || "";

    if (price <= 0 || qty <= 0) {
      toast("체결 단가와 수량을 0보다 크게 입력해 주세요");
      return;
    }

    const cycle = typeof getActiveCycle === "function" ? getActiveCycle() : null;
    if (!Array.isArray(INV.S.trades)) INV.S.trades = [];

    if (_jEditId) {
      const idx = INV.S.trades.findIndex((x) => x && _jSameId(x.id,_jEditId)); /* 261221-1209A */
      if (idx >= 0) {
        INV.S.trades[idx] = Object.assign({}, INV.S.trades[idx], {
          date, side, ticker, price, qty, fee, memo,
          cycleId: INV.S.trades[idx].cycleId || (cycle ? cycle.id : "")
        });
      }
      _jEditId = "";
      toast(idx >= 0 ? "체결을 수정하고 보유·평단·T를 다시 계산했어요" : "수정할 체결 기록을 찾지 못했어요"); /* 261221-1209A 못 찾으면 수정됐다고 알리지 않음 */
    } else {
      if (_jMktStrip && _jMktStrip.indexOf("미확인") < 0 && memo.indexOf("[맥락 ") < 0) {
        memo = (memo ? memo + " " : "") + "[맥락 " + _jMktStrip + "]";
      }
      if (cycle) _ensureCycleBaseline(cycle);
      INV.S.trades.push({
        id: "tr_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 5),
        seq: Date.now(),
        cycleId: cycle ? cycle.id : "",
        date,
        side,
        ticker,
        price,
        qty,
        fee,
        memo
      });
      toast("체결을 기록하고 보유·평단·T를 반영했어요");
    }

    applyJournalToActiveCycle();
    if (typeof render === "function") render();
  },
  jEdit: (b) => {
    const _a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; const _id=_a.startsWith("jEdit:")?_a.slice(6).trim():""; if(!_id||!Array.isArray(INV.S.trades)||!INV.S.trades.some((x)=>x&&_jSameId(x.id,_id))) return; _jEditId=_id;
    if (typeof render === "function") render();
  },
  jCancel: () => {
    _jEditId = "";
    if (typeof render === "function") render();
  },
  jDelete: (b) => {
    const _a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; const id=_a.startsWith("jDelete:")?_a.slice(8).trim():"";
    if (!id || !Array.isArray(INV.S.trades) || !INV.S.trades.some((x)=>x&&_jSameId(x.id,id))) return;
    INV.S.trades = INV.S.trades.filter((x) => !(x && _jSameId(x.id,id))); /* 261221-1209A */
    if (_jSameId(_jEditId,id)) _jEditId = "";
    applyJournalToActiveCycle();
    if (typeof render === "function") render();
    toast("체결을 삭제하고 이전 상태로 되돌렸어요");
  }
});
