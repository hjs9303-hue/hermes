/* ===== 04-sim.js — 리버스모드 시뮬레이터 (소진 후 쿼터매수 · MOC매도 일별 재생, 261217-IB05) ===== */
/* 정본 규칙 (IB01 / InfiniteBuyEngineV4):
   - 진입: 분할수 소진 시점 (T >= 분할 - 1, 기본 40분할 기준 T=40)
   - 첫날: 매수 없이 보유 수량의 1/20(20분할은 1/10)을 장 마감(MOC) 매도 → T × 0.95(20분할 0.90)
   - 둘째 날부터: 매일 보유 1/20 MOC 매도 후, 남은 현금 ÷ 4 금액으로 직전 5일 종가 평균-$0.01 이하 LOC 매수
   - 매수 체결 시 T = 매도후T + (분할 - 매도후T) × 0.25, 평단가 갱신
   - 종료 조건: 종가가 평단가 -15%(SOXL은 -20%) 위로 복귀하면 일반 모드로 복귀
   - 참고용 시뮬레이터이며 매수·매도 권고나 자동주문 기능은 포함하지 않는다. */

function _simEl(id){ try{ return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null; }catch(e){ return null; } } /* 261220-2124A */
function _simSetHtml(el,h){ try{ if(el) el.innerHTML=h; }catch(e){} }
function _simRound2(v) {
  return Math.round((Number(v) + Number.EPSILON) * 100) / 100;
}

function _simNum(v) { if (typeof v === 'number') return isFinite(v) ? v : NaN; if (typeof v === 'string' && /^[+-]?(\d+(\.\d+)?|\.\d+)$/.test(v.trim())) return Number(v.trim()); return NaN; } /* 261221-1713A 참값·배열·16진·지수 입력이 엉뚱한 분할·수량·현금으로 계산됨 방지, 주문·투자판단 아님 */

function _simRound3(v) {
  return Math.round((Number(v) + Number.EPSILON) * 1000) / 1000;
}

function _simRound4(v) {
  return Math.round((Number(v) + Number.EPSILON) * 10000) / 10000;
}

const SIM_SCENARIOS = {
  rebound: {
    label: "하락 후 반등 (복귀 확인)",
    pcts: [-2.0, -1.5, -1.0, 1.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.0, 2.0]
  },
  drop: {
    label: "연속 하락 (-2%씩)",
    pcts: [-2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0, -2.0]
  },
  sideways: {
    label: "횡보 · 등락 반복",
    pcts: [-2.0, 1.5, -1.5, 1.0, -1.0, 2.0, -1.5, 1.5, -1.0, 2.0, 1.5, 2.0]
  }
};

function _simBuildPcts(scenario, days, customText) {
  scenario=(typeof scenario==="string")?scenario.trim().toLowerCase():""; /* 261221-0005A 공백·대문자 시나리오값도 제 시나리오로 */
  if (scenario === "custom") {
    const parsed = String(customText || "")
      .split(/[,\s]+/) /* 261221-1417A 빈칸·16진·지수 표기가 엉뚱한 등락률로 끼임 방지, 판단 생성 아님 */
      .filter((s) => /^[+-]?(\d+(\.\d+)?|\.\d+)$/.test(s.trim()))
      .map((s) => Number(s.trim()));
    const base = parsed.length ? parsed : [0];
    const out = [];
    for (let i = 0; i < days; i++) out.push(base[i % base.length]);
    return out;
  }
  const preset = (SIM_SCENARIOS[scenario] || SIM_SCENARIOS.rebound).pcts;
  const out = [];
  for (let i = 0; i < days; i++) out.push(preset[i % preset.length]);
  return out;
}

function simulateReverseMode(opts) {
  const ticker = String((opts && opts.ticker) || "TQQQ").trim().toUpperCase();
  const split = Math.max(10, Math.round(_simNum(opts && opts.split) || 40));
  const exitPct = ticker === "SOXL" ? 20 : 15;
  const mocDiv = split === 20 ? 10 : 20;
  const tDecay = split === 20 ? 0.9 : 0.95;

  let curQty = Math.max(0, Math.round(_simNum(opts && opts.qty) || 0));
  let curAvg = Math.max(0, _simNum(opts && opts.avgPrice) || 0);
  let curCash = Math.max(0, _simNum(opts && opts.cash) || 0);
  let curT = Math.max(0, _simNum(opts && opts.tStart) || split);
  const ma5Init = Math.max(0.01, _simNum(opts && opts.ma5Init) || 38.0);
  const days = Math.max(1, Math.min(30, Math.round(_simNum(opts && opts.days) || 12)));
  const pcts = _simBuildPcts(opts && opts.scenario, days, opts && opts.customPcts);

  const window5 = [ma5Init, ma5Init, ma5Init, ma5Init, ma5Init];
  let prevClose = ma5Init;
  const rows = [];
  let exitedDay = null;

  for (let i = 0; i < days; i++) {
    const day = i + 1;
    const pctChg = pcts[i];
    const closePrice = Math.max(0.01, _simRound2(prevClose * (1 + pctChg / 100)));
    const star5 = _simRound2(window5.reduce((a, b) => a + b, 0) / window5.length);
    const buyLocPrice = Math.max(0.01, _simRound2(star5 - 0.01));

    // 1. 무한매도 MOC (매일 보유 1/20, 20분할은 1/10)
    const sellQty = curQty > 0 ? Math.min(curQty, Math.max(Math.floor(curQty / mocDiv), 1)) : 0;
    const sellProceeds = _simRound2(sellQty * closePrice);
    curQty -= sellQty;
    curCash = _simRound2(curCash + sellProceeds);
    const tAfterSell = _simRound3(curT * tDecay);

    // 2. 쿼터매수 LOC (둘째 날부터, 종가 <= 5일 평균 - 0.01일 때 체결)
    let buyBudget = 0;
    let buyQty = 0;
    let buySpent = 0;
    let buyFilled = false;
    let tAfterBuy = tAfterSell;

    if (day >= 2 && curCash > 0) {
      buyBudget = _simRound2(curCash / 4);
      if (closePrice <= buyLocPrice && buyBudget >= closePrice) {
        buyQty = Math.floor(buyBudget / closePrice);
        if (buyQty > 0) {
          buySpent = _simRound2(buyQty * closePrice);
          const totalCost = curQty * curAvg + buySpent;
          curQty += buyQty;
          curAvg = curQty > 0 ? _simRound4(totalCost / curQty) : 0;
          curCash = _simRound2(curCash - buySpent);
          tAfterBuy = _simRound3(tAfterSell + (split - tAfterSell) * 0.25);
          buyFilled = true;
        }
      }
    }
    curT = tAfterBuy;

    const exitFloor = curAvg > 0 ? _simRound2(curAvg * (1 - exitPct / 100)) : 0;
    const exitMet = exitFloor > 0 && closePrice > exitFloor;
    const evalValue = _simRound2(curQty * closePrice + curCash);

    let statusText = "매도만 (종가 > 5일평균)";
    if (day === 1) statusText = "첫날: 매수 없이 MOC 매도";
    else if (buyFilled) statusText = "MOC 매도 + 쿼터매수 체결";
    if (exitMet) statusText = "탈출 조건 충족 (복귀)";

    rows.push({
      day,
      pctChg,
      closePrice,
      star5,
      buyLocPrice,
      sellQty,
      sellProceeds,
      buyBudget,
      buyQty,
      buySpent,
      buyFilled,
      qtyAfter: curQty,
      cashAfter: curCash,
      avgAfter: _simRound2(curAvg),
      tAfter: curT,
      exitFloor,
      exitMet,
      evalValue,
      statusText
    });

    window5.shift();
    window5.push(closePrice);
    prevClose = closePrice;

    if (exitMet) {
      exitedDay = day;
      break;
    }
    if (curQty <= 0 && curCash <= 0) break;
  }

  const last = rows[rows.length - 1] || null;
  const initTotal = _simRound2((_simNum(opts && opts.qty) || 0) * ma5Init + (_simNum(opts && opts.cash) || 0));
  return {
    ticker,
    split,
    exitPct,
    mocDiv,
    initTotal,
    exitedDay,
    rows,
    summary: last ? {
      finalEval: last.evalValue,
      finalQty: last.qtyAfter,
      finalCash: last.cashAfter,
      finalAvg: last.avgAfter,
      finalT: last.tAfter,
      exitFloor: last.exitFloor,
      retPct: initTotal > 0 ? _simRound2((last.evalValue / initTotal - 1) * 100) : 0
    } : null
  };
}

function _simReadOpts() {
  const g = (id, d) => { try{ const node=_simEl(id); return node ? node.value : d; }catch(e){ return d; } };
  return {
    ticker: g("simTicker", "TQQQ"),
    split: _simNum(g("simSplit", 40)),
    qty: _simNum(g("simQty", 80)),
    avgPrice: _simNum(g("simAvg", 50)),
    cash: _simNum(g("simCash", 200)),
    tStart: _simNum(g("simT", 40)),
    ma5Init: _simNum(g("simMa5", 38)),
    days: _simNum(g("simDays", 12)),
    scenario: g("simScenario", "rebound"),
    customPcts: g("simCustom", "-2, -1.5, -1, 1.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5")
  };
}

function simRun() {
  const opts = _simReadOpts();
  const customBox = _simEl("simCustomWrap");
  try{ if (customBox) customBox.style.display = ((typeof opts.scenario==="string")?opts.scenario.trim().toLowerCase():"") === "custom" ? "block" : "none"; }catch(e){}

  const out = _simEl("simOut");
  if (!out) return;

  if (!(opts.qty > 0) || !(opts.avgPrice > 0)) { /* 261221-1713A */
    _simSetHtml(out, `<div class="warn">보유 수량과 평단가를 0보다 크게 입력하면 리버스모드 일별 재생이 계산돼요.</div>`);
    return;
  }

  const res = simulateReverseMode(opts);
  const s = res.summary;
  const fmtUsd = (v) => "$" + ((typeof v === "number" && Number.isFinite(v)) ? v : 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); /* 261221-1959B 참값·16진 재생금액 둔갑 방지, 투자판단 아님 */
  const escFn = (x) => { try{ return typeof esc === "function" ? esc(x) : String(x == null ? "" : x); }catch(e){ return String(x == null ? "" : x); } };

  const exitBadge = res.exitedDay
    ? `<span class="pill b">${res.exitedDay}일차 탈출 (평단 -${res.exitPct}% 위 복귀)</span>`
    : `<span class="pill s">재생 기간 내 리버스 유지 (기준가 ${fmtUsd(s.exitFloor)})</span>`;

  const rowHtml = res.rows.map((r) => {
    const trStyle = r.exitMet ? ` style="background:rgba(34,197,94,.10)"` : "";
    const chgCls = r.pctChg >= 0 ? "buy" : "sell";
    const chgStr = (r.pctChg >= 0 ? "+" : "") + r.pctChg.toFixed(1) + "%";
    const buyStr = r.buyQty > 0
      ? `<span class="buy">+${r.buyQty}주</span> (${fmtUsd(r.buySpent)})`
      : (r.day === 1 ? "매수 없음" : "미체결");
    return `<tr${trStyle}>
      <td>${r.day}일</td>
      <td class="${chgCls}">${fmtUsd(r.closePrice)} <small style="color:var(--dim)">(${chgStr})</small></td>
      <td>${fmtUsd(r.star5)}</td>
      <td class="sell">-${r.sellQty}주</td>
      <td>${buyStr}</td>
      <td>${r.qtyAfter}주</td>
      <td>${fmtUsd(r.cashAfter)}</td>
      <td>${fmtUsd(r.avgAfter)}</td>
      <td><b>${r.tAfter.toFixed(2)}</b></td>
      <td>${r.exitMet ? `<span class="pill b">복귀</span>` : `<span style="color:var(--dim);font-size:11.5px">${escFn(r.statusText)}</span>`}</td>
    </tr>`;
  }).join("");

  _simSetHtml(out, `
    <div class="kpi">
      <div><small>종료 조건 (평단 -${res.exitPct}% 위)</small><b>${exitBadge}</b></div>
      <div><small>최종 평단 · 탈출 기준가</small><b>${fmtUsd(s.finalAvg)} · ${fmtUsd(s.exitFloor)}</b></div>
      <div><small>최종 보유 · 남은 현금</small><b>${s.finalQty}주 · ${fmtUsd(s.finalCash)}</b></div>
      <div><small>최종 T · 총 평가금</small><b>${s.finalT.toFixed(2)} · ${fmtUsd(s.finalEval)}</b></div>
    </div>
    <div class="card" style="margin-top:11px">
      <h2>일별 재생 표 <span class="tag ok">${escFn(res.ticker)} · ${res.split}분할 · 1/${res.mocDiv} MOC</span></h2>
      <div class="scroll">
        <table style="font-size:12px">
          <tr>
            <th>일차</th>
            <th>종가(등락)</th>
            <th>5일평균</th>
            <th>MOC매도</th>
            <th>쿼터매수(LOC)</th>
            <th>보유</th>
            <th>잔금</th>
            <th>평단</th>
            <th>T</th>
            <th>상태</th>
          </tr>
          ${rowHtml}
        </table>
      </div>
      <div class="note">첫날은 매수 없이 보유의 1/${res.mocDiv}을 장 마감(MOC) 매도하고, 둘째 날부터 종가가 5일 평균-$0.01 이하일 때만 남은 현금의 1/4로 추가 매수해요. 종가가 평단 -${res.exitPct}% 위로 올라오면 리버스모드가 끝나요.</div>
    </div>`);
}

function simSyncFromCalc() {
  let c=null; try{ if (typeof INV === "undefined" || !INV.S || !INV.S.calc) return; c = INV.S.calc; }catch(e){ return; }
  const setVal = (id, v) => { try{
    const node = _simEl(id);
    if (node && v !== undefined && v !== null && v !== "") node.value = v;
  }catch(e){} };
  const ticker = String(c.ticker || "TQQQ").toUpperCase() === "SOXL" ? "SOXL" : "TQQQ";
  setVal("simTicker", ticker);
  const _simNum = (v) => { const s = (typeof v === "string") ? v.replace(/,/g, "").trim() : ""; return (typeof v === "number" && isFinite(v)) ? v : ((s !== "" && isFinite(Number(s))) ? Number(s) : 0); }; /* 261221-1312A 참값·배열이 수량·금액으로 둔갑 방지, 판단 생성 아님 */
  setVal("simSplit", _simNum(c.split) === 20 ? 20 : 40);
  if (_simNum(c.qty) > 0) setVal("simQty", Math.round(_simNum(c.qty)));
  const avg = _simNum(c.avgOverride) > 0 ? _simNum(c.avgOverride) : (_simNum(c.qty) > 0 && _simNum(c.invested) > 0 ? _simNum(c.invested) / _simNum(c.qty) : 0);
  if (avg > 0) setVal("simAvg", avg.toFixed(2));
  const remCash = Math.max(0, _simNum(c.capital) - _simNum(c.invested));
  setVal("simCash", remCash.toFixed(2));
  if (c.tOverride !== "" && _simNum(c.tOverride) > 0) setVal("simT", _simNum(c.tOverride));
  if (_simNum(c.price) > 0) setVal("simMa5", _simNum(c.price).toFixed(2));
  try{ simRun(); }catch(e){}
  try{ if (typeof toast === "function") toast("오늘의 주문 입력값을 불러왔어요"); }catch(e){}
}


/* ===== Pool 소진 속도: 대표 하락 경로 재생 (261217-AX24) =====
   실제 과거 종가가 아니라 하락 모양을 본뜬 대표 경로 가정이다.
   VR 규칙: 2주 1사이클, V_next = V + Pool/G + 적립, 밴드 아래면
   하단까지 필요금액과 Pool×한도 중 작은 만큼 매수, 밴드 위면 V_next까지 매도.
   계산만 하며 매매 판단·자동주문은 하지 않는다. */
const POOL_DRAIN_PATHS = {
  sharp: { label: "급락 후 횡보 (대표 경로 가정)", pcts: [-18, -12, -8, -4, 0, 3, 5, 4] },
  long: { label: "긴 하락 (대표 경로 가정)", pcts: [-10, -9, -8, -7, -6, -5, -4, -2, 0, 2] }
};

function simulatePoolDrain(opts) {
  const path = POOL_DRAIN_PATHS[(opts && opts.path) || "sharp"] || POOL_DRAIN_PATHS.sharp;
  const _poolNum = (x, d) => { const n = _simNum(x); return isFinite(n) ? n : d; }; /* 261221-1736A 0 입력이 기본값으로 되돌아감 방지, 주문·투자판단 아님 */
  let value = Math.max(0, _poolNum(opts && opts.value, 10000));
  let pool = Math.max(0, _poolNum(opts && opts.pool, 5000));
  let v = Math.max(0, _poolNum(opts && opts.v, value));
  const g = Math.max(1, _poolNum(opts && opts.g, 10));
  const band = Math.max(0, _poolNum(opts && opts.band, 15)) / 100;
  const limit = Math.max(0, Math.min(100, _poolNum(opts && opts.limit, 50))) / 100;
  const deposit = _poolNum(opts && opts.deposit, 0);
  const startPool = pool;
  let cumBuy = 0;
  let exhaustedCycle = pool <= 0 ? 0 : null;
  const rows = [];
  path.pcts.forEach((pct, i) => {
    value = _simRound2(value * (1 + pct / 100));
    const vNext = _simRound2(v + pool / g + deposit);
    const lower = _simRound2(vNext * (1 - band));
    const upper = _simRound2(vNext * (1 + band));
    let action = "유지";
    let trade = 0;
    if (value < lower && pool > 0) {
      trade = _simRound2(Math.min(lower - value, pool * limit, pool));
      if (trade > 0) { value = _simRound2(value + trade); pool = _simRound2(pool - trade); cumBuy = _simRound2(cumBuy + trade); action = "매수"; }
    } else if (value > upper) {
      trade = _simRound2(value - vNext);
      value = _simRound2(value - trade); pool = _simRound2(pool + trade); action = "매도";
    }
    if (exhaustedCycle === null && pool <= 0) exhaustedCycle = i + 1;
    rows.push({ cycle: i + 1, pct, value, vNext, lower, upper, action, trade, pool,
      poolPct: startPool > 0 ? _simRound2(pool / startPool * 100) : 0 });
    v = vNext;
  });
  return { label: path.label, rows, startPool, finalPool: pool, cumBuy, exhaustedCycle,
    finalValue: value, finalV: v };
}

function poolDrainRun() {
  const out = _simEl("poolDrainOut");
  if (!out) return;
  const g = (id, d) => { try{ const n=_simEl(id); return n ? n.value : d; }catch(e){ return d; } };
  const res = simulatePoolDrain({
    path: g("poolPath", "sharp"), value: g("poolValue", 10000),
    pool: g("poolCash", 5000), v: g("poolV", 10000),
    g: g("poolG", 10), band: g("poolBand", 15),
    limit: g("poolLimit", 50), deposit: g("poolDeposit", 0)
  });
  const fmt = (x) => "$" + ((typeof x === "number" && Number.isFinite(x)) ? x : 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
  const rows = res.rows.map((r) => `<tr><td>${r.cycle}사이클</td><td class="${r.pct >= 0 ? "buy" : "sell"}">${r.pct > 0 ? "+" : ""}${r.pct}%</td><td>${fmt(r.value)}</td><td>${fmt(r.lower)}</td><td>${r.action}${r.trade ? " " + fmt(r.trade) : ""}</td><td>${fmt(r.pool)} (${r.poolPct}%)</td></tr>`).join("");
  _simSetHtml(out, `
    <div class="kpi">
      <div><small>Pool 소진</small><b>${res.exhaustedCycle === null ? "재생 기간 내 소진 없음" : res.exhaustedCycle + "사이클째 소진"}</b></div>
      <div><small>누적 매수</small><b>${fmt(res.cumBuy)}</b></div>
      <div><small>남은 Pool</small><b>${fmt(res.finalPool)}</b></div>
      <div><small>최종 평가금 · V</small><b>${fmt(res.finalValue)} · ${fmt(res.finalV)}</b></div>
    </div>
    <div class="scroll" style="margin-top:11px"><table style="font-size:12px">
      <tr><th>사이클</th><th>가격 변화</th><th>평가금</th><th>밴드 하단</th><th>거래</th><th>남은 Pool</th></tr>${rows}
    </table></div>
    <div class="note">가정: ${res.label}. 실제 과거 종가가 아니에요. 2주 1사이클, V_next = V + Pool/G + 적립, 밴드 아래에서는 하단까지 필요금액과 Pool×한도 중 작은 만큼만 매수해요. 계산만 하고 매매 판단은 하지 않아요.</div>`);
}

function renderPoolDrainCard() {
  return `
  <div class="card" id="poolDrainCard">
    <h2>Pool 소진 속도 <span class="tag ok">대표 하락 경로 재생</span></h2>
    <div class="note" style="margin-top:0;margin-bottom:10px">하락이 이어질 때 Pool이 몇 사이클 버티는지 VR 규칙대로 재생해요. 실제 과거 종가가 아닌 대표 경로 가정이에요.</div>
    <div class="grid">
      <div style="grid-column:1/-1"><label>하락 경로</label>
        <select id="poolPath" onchange="poolDrainRun()">
          <option value="sharp" selected>급락 후 횡보 (8사이클)</option>
          <option value="long">긴 하락 (10사이클)</option>
        </select></div>
      <div><label>평가금 ($)</label><input type="number" inputmode="decimal" id="poolValue" value="10000" min="0" oninput="poolDrainRun()"></div>
      <div><label>Pool ($)</label><input type="number" inputmode="decimal" id="poolCash" value="5000" min="0" oninput="poolDrainRun()"></div>
      <div><label>V ($)</label><input type="number" inputmode="decimal" id="poolV" value="10000" min="0" oninput="poolDrainRun()"></div>
      <div><label>G</label><input type="number" inputmode="decimal" id="poolG" value="10" min="1" oninput="poolDrainRun()"></div>
      <div><label>밴드 (%)</label><input type="number" inputmode="decimal" id="poolBand" value="15" min="0" oninput="poolDrainRun()"></div>
      <div><label>Pool 한도 (%)</label><input type="number" inputmode="decimal" id="poolLimit" value="50" min="0" max="100" oninput="poolDrainRun()"></div>
      <div><label>사이클 적립 ($)</label><input type="number" inputmode="decimal" id="poolDeposit" value="0" oninput="poolDrainRun()"></div>
    </div>
    <div id="poolDrainOut" style="margin-top:11px"></div>
  </div>`;
}

function renderSim() {
  try{ setTimeout(() => { try{ simRun(); }catch(e){} try{ poolDrainRun(); }catch(e){} }, 0); }catch(e){}
  return `
  <div class="card">
    <h2>리버스모드 시뮬레이터 <span class="tag re">소진 후 일별 재생</span></h2>
    <div class="note" style="margin-top:0;margin-bottom:10px">투자금이 소진된 뒤 하락장에서는 조금씩 현금을 만들어 평단을 낮추고, 반등 시 평단 -15%(-20%) 위로 복귀할 때까지의 일별 변화를 확인하는 참고용 도구예요. 사라·팔라 판단이나 자동주문은 하지 않아요.</div>
    <div class="row" style="margin-bottom:10px">
      <button class="btn sm ghost" type="button" onclick="simSyncFromCalc()">내 계산기 값 불러오기</button>
    </div>
    <div class="grid">
      <div>
        <label>종목 기준 (탈출 조건)</label>
        <select id="simTicker" onchange="simRun()">
          <option value="TQQQ" selected>TQQQ / 일반 (평단 -15% 위 복귀)</option>
          <option value="SOXL">SOXL (평단 -20% 위 복귀)</option>
        </select>
      </div>
      <div>
        <label>분할수</label>
        <select id="simSplit" onchange="simRun()">
          <option value="40" selected>40분할 (1/20 MOC · T×0.95)</option>
          <option value="20">20분할 (1/10 MOC · T×0.90)</option>
        </select>
      </div>
      <div><label>보유수량 (주)</label><input type="number" inputmode="numeric" id="simQty" value="80" min="1" oninput="simRun()"></div>
      <div><label>평단가 ($)</label><input type="number" inputmode="decimal" step="0.01" id="simAvg" value="50.00" min="0.01" oninput="simRun()"></div>
      <div><label>남은 잔금 ($)</label><input type="number" inputmode="decimal" step="1" id="simCash" value="200" min="0" oninput="simRun()"></div>
      <div><label>소진 T</label><input type="number" inputmode="decimal" step="0.5" id="simT" value="40" min="1" oninput="simRun()"></div>
      <div><label>시작 5일 종가 평균 ($)</label><input type="number" inputmode="decimal" step="0.01" id="simMa5" value="38.00" min="0.01" oninput="simRun()"></div>
      <div><label>재생 일수 (1~30일)</label><input type="number" inputmode="numeric" id="simDays" value="12" min="1" max="30" oninput="simRun()"></div>
    </div>
    <div class="grid" style="margin-top:8px">
      <div style="grid-column:1/-1">
        <label>가격 시나리오</label>
        <select id="simScenario" onchange="simRun()">
          <option value="rebound" selected>하락 후 반등 (복귀 확인)</option>
          <option value="drop">연속 하락 (-2%씩)</option>
          <option value="sideways">횡보 · 등락 반복</option>
          <option value="custom">직접 입력 (일별 등락률 %)</option>
        </select>
      </div>
    </div>
    <div id="simCustomWrap" style="display:none;margin-top:8px">
      <label>일별 등락률 % (쉼표로 구분)</label>
      <input id="simCustom" value="-2, -1.5, -1, 1.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5" oninput="simRun()">
    </div>
  </div>
  <div id="simOut"></div>${(()=>{ try{ return renderPoolDrainCard(); }catch(e){ return ""; } })()}`;
}

try{ if (typeof ACT !== "undefined") Object.assign(ACT, {}); }catch(e){}
try{ if (typeof module !== "undefined" && module.exports) module.exports = { simulateReverseMode, simulatePoolDrain }; }catch(e){}
