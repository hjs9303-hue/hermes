/* ===== 16-big-num.js — 큰수 주문 계산 · 전일종가 기준 거부 방지 표시 (261217-IB04) ===== */

let _bigNumDetailOpen = false;
let _bigNumAutoTried = "";

function _bnRound2(val) {
  if (!Number.isFinite(val)) return 0;
  const scaled = Math.round(val * 1000000) / 10000;
  const fl = Math.floor(scaled);
  const frac = scaled - fl;
  if (Math.abs(frac - 0.5) < 1e-9) {
    return (fl % 2 === 0 ? fl : fl + 1) / 100;
  }
  return Math.round(scaled) / 100;
}

function calcBigNumPrice(prevClose, bigPct) {
  const base = N(prevClose, 0);
  const pctVal = Math.max(-50, Math.min(200, N(bigPct, 15)));
  if (base <= 0) return 0;
  const px = _bnRound2(base * (1 + pctVal / 100));
  return px > 0 ? px : 0;
}

function calcFirstDayBigNumRows(capital, split, prevClose, selectedPct, pctList) {
  const cap = Math.max(0, N(capital, 0));
  const div = Math.max(1, Math.min(200, Math.round(N(split, 40))));
  const oneBuy = cap / div;
  const rawList = Array.isArray(pctList) ? pctList.filter((p) => (typeof p === "number" && Number.isFinite(p)) || (typeof p === "string" && /^-?\d+(\.\d+)?$/.test(p.trim()))).map((p) => Number(typeof p === "string" ? p.trim() : p)) : []; /* 261221-1510A 참값·16진·지수 비율이 엉뚱한 행으로 보임 방지, 주문 실행 아님 */
  const list = rawList.length ? rawList : [10, 15, 20, 25, 30];
  const sel = Math.round(N(selectedPct, 15) * 100) / 100;
  const merged = list.slice();
  if (!merged.some((p) => Math.abs(p - sel) < 1e-6)) {
    merged.push(sel);
    merged.sort((a, b) => a - b);
  }
  return merged.map((p) => {
    const bigPrice = calcBigNumPrice(prevClose, p);
    const qty = bigPrice > 0 ? Math.floor(oneBuy / bigPrice) : 0;
    const orderAmt = _bnRound2(qty * bigPrice);
    const remain = _bnRound2(Math.max(0, oneBuy - orderAmt));
    return {
      pct: p,
      isSelected: Math.abs(p - sel) < 1e-6,
      bigPrice,
      qty,
      orderAmt,
      remain,
      oneBuy: _bnRound2(oneBuy)
    };
  });
}

function evaluateBigNumRounds(ver, ticker, split, refPrice, prevClose, bigPct) {
  const bigPrice = calcBigNumPrice(prevClose, bigPct);
  let rows = [];
  let spec = { ver: typeof ver === "string" && ver ? ver : "V4.0", ticker: typeof ticker === "string" && ticker ? ticker : "TQQQ", split: Math.max(1, Math.round(N(split, 40))) };
  if (typeof calcRoundTableRows === "function") {
    let rt = null;
    try { rt = calcRoundTableRows(spec.ver, spec.ticker, split, refPrice); } catch (e) { rt = null; }
    if (rt && typeof rt === "object") {
      rows = Array.isArray(rt.rows) ? rt.rows.filter((r) => r && typeof r === "object") : [];
      if (rt.spec && typeof rt.spec === "object") spec = rt.spec;
    }
  }
  const evaluated = rows.map((r) => {
    const hasBuy = N(r.buyPrice, 0) > 0 && bigPrice > 0;
    // 경계 규칙: 매수가가 큰수 기준가와 딱 같으면(===) 허용, 1센트라도 높으면(>) 거부 위험
    const isOver = hasBuy ? N(r.buyPrice, 0) > bigPrice : false;
    const diff = hasBuy ? _bnRound2(N(r.buyPrice, 0) - bigPrice) : 0;
    return Object.assign({}, r, { isOver, diff });
  });
  const overRows = evaluated.filter((r) => r.isOver);
  return {
    spec,
    bigPrice,
    rows: evaluated,
    overRows,
    overCount: overRows.length,
    totalCount: evaluated.length
  };
}

function _bnCalc() {
  if (typeof INV === "undefined" || !INV || typeof INV !== "object" || !INV.S || typeof INV.S !== "object" || !INV.S.calc || typeof INV.S.calc !== "object") return null;
  return INV.S.calc;
}
function _bnTicker(c) {
  return (c && typeof c.ticker === "string" ? c.ticker : "TQQQ").trim().toUpperCase() || "TQQQ";
}
function getCurrentBigNumThreshold() {
  const c = _bnCalc();
  if (!c) return 0;
  const prevClose = N(c.prevClose, 0) > 0 ? N(c.prevClose, 0) : N(c.price, 0);
  const bigPct = (c.bigPct === undefined || c.bigPct === null || c.bigPct === "") ? 15 : N(c.bigPct, 15);
  return calcBigNumPrice(prevClose, bigPct);
}

function maybeAutoLoadBigNumPrice() {
  const c = _bnCalc();
  if (!c) return;
  const sym = _bnTicker(c);
  if (N(c.prevClose, 0) > 0) return;
  if (_bigNumAutoTried === sym) return;
  _bigNumAutoTried = sym;
  if (typeof ACT !== "undefined" && typeof ACT.bigNumLoadPrice === "function") {
    ACT.bigNumLoadPrice(true);
  }
}

function bigNumResultHtml() {
  const c = _bnCalc() || {};
  const rawVer = (typeof INV !== "undefined" && INV && typeof INV === "object" && INV.S && typeof INV.S === "object" && typeof INV.S.ver === "string") ? INV.S.ver : "V4.0";
  const ver = rawVer === "VR5.0" ? "V4.0" : rawVer;
  const ticker = _bnTicker(c);
  const capital = Math.max(0, N(c.capital, 4000));
  const split = Math.max(1, Math.min(200, Math.round(N(c.split, ver === "V3.0" ? 20 : 40))));
  const oneBuy = capital / split;

  const prevClose = N(c.prevClose, 0) > 0 ? N(c.prevClose, 0) : N(c.price, 0);
  const bigPct = (c.bigPct === undefined || c.bigPct === null || c.bigPct === "") ? 15 : N(c.bigPct, 15);
  const bigPrice = calcBigNumPrice(prevClose, bigPct);

  const qty = Math.max(0, Math.round(N(c.qty)));
  const invested = Math.max(0, N(c.invested));
  const avgOverride = Math.max(0, N(c.avgOverride));
  const price = Math.max(0, N(c.price));
  const avgPrice = avgOverride > 0 ? avgOverride : (qty > 0 && invested > 0 ? invested / qty : 0);
  const refPrice = avgPrice > 0 ? avgPrice : (price > 0 ? price : prevClose);

  const firstRows = calcFirstDayBigNumRows(capital, split, prevClose, bigPct, [10, 15, 20, 25, 30]);
  const selectedFirst = firstRows.find((r) => r.isSelected) || firstRows[1] || { qty: 0, orderAmt: 0, remain: oneBuy, bigPrice };
  const evalRes = evaluateBigNumRounds(ver, ticker, split, refPrice, prevClose, bigPct);

  let roundBanner = "";
  if (bigPrice <= 0) {
    roundBanner = `<div class="warn" style="margin-top:9px">전일종가를 넣거나 불러오기 버튼을 누르면 큰수 기준가와 증권사 거부 주의 회차가 바로 계산돼요.</div>`;
  } else if (refPrice <= 0) {
    roundBanner = `<div class="note" style="margin-top:9px">평단가나 현재가를 입력하면 1~${split}회차 매수가 중 큰수 기준가(${usdPrice(bigPrice)})를 넘는 회차를 골라 보여줘요.</div>`;
  } else if (evalRes.overCount > 0) {
    const firstOver = evalRes.overRows[0].t;
    const lastOver = evalRes.overRows[evalRes.overRows.length - 1].t;
    const rangeTxt = firstOver === lastOver ? `T=${firstOver}` : `T=${firstOver}~${lastOver}`;
    roundBanner = `<div class="warn" style="margin-top:9px"><b>거부 주의 회차 ${evalRes.overCount}개 (${rangeTxt})</b> — 이 회차들의 매수가가 큰수 기준가(${usdPrice(bigPrice)})보다 높아요. 증권사 주문 상한에 걸릴 수 있으니 주문 전 확인하세요.</div>`;
  } else {
    roundBanner = `<div class="note" style="margin-top:9px;color:var(--buy)"><b>전 회차 통과 (1~${evalRes.totalCount}회차)</b> — 모든 회차의 매수가가 큰수 기준가(${usdPrice(bigPrice)}) 이하예요.</div>`;
  }

  const firstTableRows = firstRows.map((r) => {
    const rowStyle = r.isSelected ? "background:rgba(56,189,248,.12);font-weight:700" : "";
    const selTag = r.isSelected ? `<span class="tag ok">선택</span>` : "";
    const qtyCell = bigPrice > 0
      ? (r.qty > 0 ? `<b class="buy">${r.qty}주</b>` : `<span class="sell">0주 (1주 미만)</span>`)
      : "—";
    return `<tr style="${rowStyle}">
      <td>+${r.pct}% ${selTag}</td>
      <td>${r.bigPrice > 0 ? usdPrice(r.bigPrice) : "—"}</td>
      <td>${qtyCell}</td>
      <td>${r.bigPrice > 0 && r.qty > 0 ? usd(r.orderAmt) : "—"}</td>
    </tr>`;
  }).join("");

  const overListHtml = (bigPrice > 0 && refPrice > 0 && evalRes.rows.length > 0)
    ? `<details id="bigNumRoundsDetails" ${_bigNumDetailOpen ? "open" : ""} ontoggle="_bigNumDetailOpen=this.open" style="margin-top:10px">
        <summary>회차별 큰수 초과 여부 확인 (${evalRes.overCount}개 거부 주의 / 전체 ${evalRes.totalCount}회차)</summary>
        <div class="scroll" style="max-height:280px;overflow-y:auto;margin-top:8px;border:1px solid var(--line);border-radius:10px">
          <table>
            <thead><tr><th>회차</th><th>매수가(-0.01)</th><th>큰수 기준가</th><th>차이</th><th>상태</th></tr></thead>
            <tbody>
              ${evalRes.rows.map((r) => {
                const bg = r.isOver ? "background:rgba(239,68,68,.10);" : "";
                const badge = r.isOver
                  ? `<span class="tag" style="background:rgba(239,68,68,.2);color:#fca5a5">거부 주의</span>`
                  : `<span class="tag ok">통과</span>`;
                const diffTxt = (r.diff > 0 ? "+" : "") + usdPrice(r.diff);
                return `<tr style="${bg}">
                  <td>T=${r.t}</td>
                  <td>${r.buyPrice > 0 ? usdPrice(r.buyPrice) : "—"}</td>
                  <td>${usdPrice(bigPrice)}</td>
                  <td class="${r.isOver ? "sell" : "buy"}">${diffTxt}</td>
                  <td>${badge}</td>
                </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>
      </details>`
    : "";

  return `
    <div class="kpi">
      <div><small>큰수 기준가 (+${bigPct}%)</small><b>${bigPrice > 0 ? usdPrice(bigPrice) : "—"}</b></div>
      <div><small>1회 매수금 (${split}분할)</small><b>${usd(oneBuy)}</b></div>
      <div><small>첫날 큰수 수량</small><b class="${selectedFirst.qty > 0 ? "buy" : "sell"}">${bigPrice > 0 ? selectedFirst.qty + "주" : "—"}</b></div>
      <div><small>거부 주의 회차</small><b class="${evalRes.overCount > 0 ? "sell" : "buy"}">${bigPrice > 0 && refPrice > 0 ? evalRes.overCount + "개" : "—"}</b></div>
    </div>
    ${bigPrice > 0 && selectedFirst.qty === 0 ? `<div class="warn" style="margin-top:9px">1회 매수금(${usd(oneBuy)})이 큰수 기준가(${usdPrice(bigPrice)})보다 작아 첫날 1주도 살 수 없어요. 원금이나 분할수를 확인하세요.</div>` : ""}
    ${roundBanner}
    <div style="margin-top:10px">
      <div class="note" style="margin:0 0 6px 0"><b>첫날(T=0) 큰수 LOC 수량표</b> · 1회 매수금 ${usd(oneBuy)} 기준</div>
      <div class="scroll">
        <table>
          <tr><th>큰수 %</th><th>주문 상한가</th><th>매수 수량</th><th>예상 금액</th></tr>
          ${firstTableRows}
        </table>
      </div>
    </div>
    ${overListHtml}`;
}

function bigNumCardHtml() {
  const c = _bnCalc() || {};
  const ticker = _bnTicker(c);
  const prevClose = N(c.prevClose, 0) > 0 ? N(c.prevClose, 0) : N(c.price, 0);
  const bigPct = (c.bigPct === undefined || c.bigPct === null || c.bigPct === "") ? 15 : N(c.bigPct, 15);
  const presets = [10, 15, 20, 25, 30];
  const presetBtns = presets.map((p) => {
    const active = Math.abs(bigPct - p) < 1e-6;
    return `<button class="btn sm ${active ? "" : "ghost"}" data-act="bigPct:${p}">+${p}%</button>`;
  }).join("");
  const asOfTag = c.prevCloseAsOf
    ? `<span id="bigNumAsOfTag" class="tag ok">종가 ${esc(c.prevCloseAsOf)}</span>`
    : (N(c.prevClose, 0) <= 0 && N(c.price, 0) > 0
      ? `<span id="bigNumAsOfTag" class="tag">현재가 기준</span>`
      : `<span id="bigNumAsOfTag" class="tag">직접 입력</span>`);

  return `
  <div class="card" style="margin-top:11px">
    <h2>큰수 주문 계산 · 거부 방지 ${asOfTag}
      <button class="btn sm ghost" data-act="bigNumLoadPrice">전일종가 불러오기</button>
    </h2>
    <div class="grid" style="margin-bottom:9px">
      <div>
        <label>전일종가 ($ · ${esc(ticker)})</label>
        <input type="number" inputmode="decimal" step="0.01" data-f="calc.prevClose" value="${prevClose || ""}" placeholder="전일종가 입력">
      </div>
      <div>
        <label>큰수 비율 (%)</label>
        <input type="number" inputmode="decimal" step="1" data-f="calc.bigPct" value="${bigPct}">
      </div>
    </div>
    <div class="row" style="margin-bottom:10px" id="bigNumPresetRow">${presetBtns}</div>
    <div id="bigNumRes">${bigNumResultHtml()}</div>
    <div class="note">
      큰수 주문은 장 마감 종가(LOC)로 살 때 증권사 주문 상한에 걸리지 않도록 전일종가 × (1 + 큰수%)로 계산한 참고값이에요. 실제 주문 가능 가격 제한은 증권사마다 다르니 주문 전 화면에서 확인하세요.
    </div>
  </div>`;
}

function refreshBigNumOut() {
  const resEl = typeof el === "function" ? el("bigNumRes") : null;
  if (resEl) resEl.innerHTML = bigNumResultHtml();
  const row = typeof el === "function" ? el("bigNumPresetRow") : null;
  if (row && typeof INV !== "undefined" && INV.S && INV.S.calc) {
    const bigPct = (INV.S.calc.bigPct === undefined || INV.S.calc.bigPct === null || INV.S.calc.bigPct === "") ? 15 : N(INV.S.calc.bigPct, 15);
    row.querySelectorAll("[data-act^='bigPct:']").forEach((btn) => {
      const _pa=(btn&&btn.dataset&&typeof btn.dataset.act==="string")?btn.dataset.act:""; const p=[10,15,20,25,30].includes(Number(_pa.slice(7).trim()))&&/^\d+$/.test(_pa.slice(7).trim())?Number(_pa.slice(7).trim()):NaN; /* 261221-1806C 정해진 큰수 비율 버튼만 인정, 투자판단 아님 */
      if (Math.abs(bigPct - p) < 1e-6) btn.classList.remove("ghost");
      else btn.classList.add("ghost");
    });
  }
  const tag = typeof el === "function" ? el("bigNumAsOfTag") : null;
  if (tag && typeof INV !== "undefined" && INV.S && INV.S.calc && INV.S.calc.prevCloseAsOf) {
    tag.className = "tag ok";
    tag.textContent = "종가 " + INV.S.calc.prevCloseAsOf;
  }
}

if (typeof ACT !== "undefined") {
  Object.assign(ACT, {
    bigPct: (b) => {
      const _a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; const _v=_a.startsWith("bigPct:")?_a.slice(7).trim():""; if(!/^\d+$/.test(_v)||![10,15,20,25,30].includes(Number(_v))) return; const pctVal=Number(_v);
      if (typeof INV !== "undefined") {
        INV.set("calc.bigPct", pctVal);
        const inp = document.querySelector('[data-f="calc.bigPct"]');
        if (inp) inp.value = String(pctVal);
      }
      refreshBigNumOut();
    },
    bigNumLoadPrice: async (silent) => {
      if (typeof INV === "undefined" || typeof apiGet !== "function") return;
      const sym = _bnTicker(_bnCalc() || {});
      const res = await apiGet("/api/investment/latest-price?ticker=" + encodeURIComponent(sym));
      if (res && res.ok && N(res.price) > 0) {
        INV.set("calc.prevClose", N(res.price));
        INV.set("calc.prevCloseAsOf", res.data_as_of || "");
        if (N(INV.S.calc.price, 0) <= 0) {
          INV.set("calc.price", N(res.price));
          const pInp = document.querySelector('[data-f="calc.price"]');
          if (pInp) pInp.value = String(res.price);
        }
        const inp = document.querySelector('[data-f="calc.prevClose"]');
        if (inp) inp.value = String(res.price);
        refreshBigNumOut();
        if (typeof recalcLive === "function") recalcLive();
        if (silent !== true && typeof toast === "function") {
          toast(`${sym} 전일종가 ${usdPrice(res.price)} (${res.data_as_of || ""})`);
        }
      } else if (silent !== true && typeof toast === "function") {
        toast((res && res.error) || `${sym} 수집 종가가 없어요. 직접 입력하세요`);
      }
    }
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    _bnRound2,
    calcBigNumPrice,
    calcFirstDayBigNumRows,
    evaluateBigNumRounds,
    bigNumResultHtml,
    bigNumCardHtml
  };
}
