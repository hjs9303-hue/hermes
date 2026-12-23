/* ===== 15-round-table.js — 무한매수 전 회차(1~N회차) 별% · 별지점 · 매수가(-0.01) · 매도가 표 (261217-IB03) ===== */

let _roundTableOpen = false;

function _rtRound2(val) {
  if (!Number.isFinite(val)) return 0;
  const scaled = Math.round(val * 1000000) / 10000;
  const fl = Math.floor(scaled);
  const frac = scaled - fl;
  if (Math.abs(frac - 0.5) < 1e-9) {
    return (fl % 2 === 0 ? fl : fl + 1) / 100;
  }
  return Math.round(scaled) / 100;
}

function _rtNum(v, d) { if (typeof v === "number" && Number.isFinite(v)) return v; if (typeof v === "string") { const _s = v.replace(/,/g, "").trim(); if (/^[+-]?(\d+(\.\d+)?|\.\d+)$/.test(_s)) return Number(_s); } return d; } /* 261221-1941D 16진·지수 분할값 둔갑 방지, 투자판단 아님 */ /* 261220-2306A 참거짓·배열 숫자 방지 */
function getRoundTableSpec(ver, ticker, split) {
  const _vRaw = typeof ver === "string" ? ver.trim().toUpperCase() : "";
  const _vKnown = (_vRaw === "V2.2" || _vRaw === "V3.0" || _vRaw === "V4.0" || _vRaw === "VR5.0");
  const v = (_vRaw === "V2.2" || _vRaw === "V3.0") ? _vRaw : "V4.0"; /* 261220-2306A 버전 공백·소문자 정규화, PROP-603 모르는 버전은 확인 필요 표시 */
  const sym = (typeof ticker === "string" || typeof ticker === "number" ? String(ticker) : "TQQQ").trim().toUpperCase() || "TQQQ";
  const div = Math.max(1, Math.min(200, Math.round(_rtNum(split, v === "V3.0" ? 20 : 40))));
  const isSoxl = sym === "SOXL";

  let starBase = 15;
  let targetPct = 15;
  if (v === "V2.2") {
    starBase = 10;
    targetPct = 10;
  } else if (isSoxl) {
    starBase = 20;
    targetPct = 20;
  }

  const half = div / 2;
  const decay = starBase / half;
  const decayStr = Number.isInteger(decay) ? String(decay) : decay.toFixed(2).replace(/\.?0+$/, "");

  return {
    ver: v,
    verUnknown: !_vKnown,
    verRaw: _vRaw,
    ticker: sym,
    split: div,
    half,
    starBase,
    targetPct,
    decay,
    formulaText: `별% = ${starBase} − (${decayStr} × T) · 별지점 = 평단 × (1 + 별% ÷ 100) · 매수가 = 별지점 − $0.01 · 매도가 = 평단 × (1 + ${targetPct}%)`
  };
}

function calcRoundTableRows(ver, ticker, split, refPrice) {
  const spec = getRoundTableSpec(ver, ticker, split);
  const avg = _rtNum(refPrice, 0);
  const sellPrice = avg > 0 ? _rtRound2(avg * (1 + spec.targetPct / 100)) : 0;
  const rows = [];

  for (let t = 1; t <= spec.split; t++) {
    const starPct = Math.round((spec.starBase - spec.decay * t) * 10000) / 10000;
    const starPrice = avg > 0 ? _rtRound2(avg * (1 + starPct / 100)) : 0;
    const buyPrice = starPrice > 0 ? _rtRound2(starPrice - 0.01) : 0;
    const isSecondHalf = t >= spec.half;
    rows.push({
      t,
      isSecondHalf,
      starPct,
      starPrice,
      buyPrice,
      sellPrice
    });
  }
  return { spec, avg, sellPrice, rows };
}

function roundTableHtml(currentT) {
  const cRaw = (typeof INV !== "undefined" && INV && typeof INV === "object" && INV.S && typeof INV.S === "object") ? INV.S.calc : null;
  const c = (cRaw && typeof cRaw === "object") ? cRaw : {};
  const rawVer = (typeof INV !== "undefined" && INV && typeof INV === "object" && INV.S && typeof INV.S === "object" && typeof INV.S.ver === "string") ? INV.S.ver : "V4.0";
  const _verNorm = rawVer.trim().toUpperCase(); const ver = _verNorm === "VR5.0" ? "V4.0" : _verNorm; /* 261221-0033A 공백·소문자 버전도 분할 기본값 제자리로, 판단 생성 아님 */
  const ticker = (typeof c.ticker === "string" ? c.ticker : "TQQQ").trim().toUpperCase() || "TQQQ";
  const split = Math.max(1, Math.min(200, Math.round(_rtNum(c.split, ver === "V3.0" ? 20 : 40))));

  const qty = Math.max(0, Math.round(N(c.qty)));
  const invested = Math.max(0, N(c.invested));
  const avgOverride = Math.max(0, N(c.avgOverride));
  const price = Math.max(0, N(c.price));
  const avgPrice = avgOverride > 0 ? avgOverride : (qty > 0 && invested > 0 ? invested / qty : 0);
  const refPrice = avgPrice > 0 ? avgPrice : price;

  const { spec, avg, rows } = calcRoundTableRows(ver, ticker, split, refPrice);
  const curRound = Math.round(_rtNum(currentT, 0));

  const trs = rows.map((r) => {
    const isCur = curRound > 0 && r.t === curRound;
    const rowBg = isCur
      ? "background:rgba(34,197,94,.14);box-shadow:inset 3px 0 0 var(--buy);"
      : (r.isSecondHalf ? "background:rgba(56,189,248,.08);" : "");
    const halfTag = r.isSecondHalf ? `<span class="tag re">후반</span>` : `<span class="tag">전반</span>`;
    const curTag = isCur ? `<span class="tag ok">현재</span>` : "";
    const pctCls = r.starPct >= 0 ? "buy" : "sell";
    return `<tr style="${rowBg}">
      <td>T=${r.t} ${halfTag}${curTag}</td>
      <td class="${pctCls}">${r.starPct >= 0 ? "+" : ""}${r.starPct.toFixed(2)}%</td>
      <td>${r.starPrice > 0 ? usdPrice(r.starPrice) : "×" + (1 + r.starPct / 100).toFixed(4)}</td>
      <td class="buy">${r.buyPrice > 0 ? usdPrice(r.buyPrice) : "—"}</td>
      <td class="sell">${r.sellPrice > 0 ? usdPrice(r.sellPrice) : "—"}</td>
    </tr>`;
  }).join("");

  const verNotice = spec.verUnknown ? `<div class="warn" style="margin-top:8px;margin-bottom:8px">버전값(${esc(spec.verRaw || "비어 있음")})을 알 수 없어요. 확인이 필요해요. 아래 표는 V4.0 기준으로 임시 계산했어요.</div>` : "";
  const refNotice = verNotice + (avg <= 0
    ? `<div class="warn" style="margin-top:8px;margin-bottom:8px">위 입력칸에 평단가(또는 현재가)를 넣으면 1~${spec.split}회차 매수가·매도가가 바로 채워져요.</div>`
    : (avgPrice <= 0 && price > 0
      ? `<div class="note" style="margin-bottom:6px">평단가가 비어 있어 현재가(${usdPrice(price)})를 기준가로 가정해 계산했어요.</div>`
: ""));

  return `
  <details id="roundTableDetails" ${_roundTableOpen ? "open" : ""} ontoggle="_roundTableOpen=this.open" style="margin-top:10px">
    <summary>1~${spec.split}회차 별지점 · 매수가 · 매도가 전 회차표 펼쳐보기</summary>
    <div style="margin-top:9px">
      <div class="note" style="margin-top:0;margin-bottom:8px">
        <b>적용 공식 (${esc(spec.ver)} · ${esc(spec.ticker)} · ${spec.split}분할)</b><br>
        <code>${esc(spec.formulaText)}</code>
      </div>
      ${refNotice}
      <div class="scroll" style="max-height:360px;overflow-y:auto;border:1px solid var(--line);border-radius:10px">
        <table>
          <thead>
            <tr><th>회차</th><th>별%</th><th>별지점</th><th>매수가(-0.01)</th><th>매도가(+${spec.targetPct}%)</th></tr>
          </thead>
          <tbody>${trs}</tbody>
        </table>
      </div>
      <div class="note">
        회차(T)가 올라갈수록 별%가 낮아져요. 전반전은 평단과 별지점에 절반씩 나누어 매수 주문을 걸고, 파란 음영으로 표시된 후반전(T ≥ ${spec.half})은 별지점 아래 가격으로 1회분을 모아 매수해요. 이 표는 계산 참고용이며 실제 매매 판단과 주문은 직접 결정하세요.
      </div>
    </div>
  </details>`;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { _rtRound2, getRoundTableSpec, calcRoundTableRows, roundTableHtml };
}
