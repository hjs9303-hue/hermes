/* ===== 17-cycles.js — 종목별 사이클 관리 · Seed · 분할 · 버전 · 이월수익 복리 설정 (261217-IB06) ===== */

const COMPOUND_MODES = {
  "단리": { label: "단리 (원금 고정)", desc: "사이클이 끝나도 처음 정한 원금 그대로 다음 회차를 시작해요." },
  "복리_절반": { label: "복리 · 수익 절반 가산 (V3)", desc: "수익이 나면 절반(50%)을 다음 원금에 더해요. 손실 시 원금은 유지돼요." },
  "복리_전액": { label: "복리 · 수익 전액 가산", desc: "실현 손익 전액을 다음 원금에 반영해요(최소 $0)." }
};

let _cycNewOpen = false;
let _cycCloseOpen = false;
let _cycHistOpen = false;
let _cycNasMsg = "";

function _cycRound2(v) {
  const n = N(v, 0);
  return Math.round(n * 100) / 100;
}

function _cycToday() { /* 261220-2335A UTC 말고 현지 날짜로 찍어 새벽 전날 방지 */
  const d = new Date(); const p = (n) => String(n).padStart(2, "0");
  return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
}

function calcNextCycleSeed(currentSeed, profit, mode, baseSeed) {
  const seed = Math.max(0, N(currentSeed, 0));
  const base = Math.max(0, N(baseSeed, seed));
  const p = N(profit, 0);
  const m = COMPOUND_MODES[mode] ? mode : "단리";
  if (m === "복리_절반") {
    const carryAdded = p > 0 ? _cycRound2(p * 0.5) : 0;
    return { carryAdded, nextSeed: _cycRound2(seed + carryAdded) };
  }
  if (m === "복리_전액") {
    const carryAdded = _cycRound2(p);
    return { carryAdded, nextSeed: Math.max(0, _cycRound2(seed + carryAdded)) };
  }
  return { carryAdded: 0, nextSeed: _cycRound2(base || seed) };
}

function ensureCyclesInitialized() { /* 261220-1942A 깨진 항목 방어 */
  const S = (typeof INV !== "undefined" && INV && INV.S && typeof INV.S === "object") ? INV.S : null;
  if (!S) return [];
  S.cycles = Array.isArray(S.cycles) ? S.cycles.filter((x) => x && typeof x === "object") : [];
  S.cycleHistory = Array.isArray(S.cycleHistory) ? S.cycleHistory.filter((x) => x && typeof x === "object") : [];
  if (!S.cycles.length) {
    const c = S.calc || {};
    const ver = (S.ver === "V2.2" || S.ver === "V3.0" || S.ver === "V4.0") ? S.ver : "V4.0";
    const ticker = String(c.ticker || "TQQQ").trim().toUpperCase() || "TQQQ";
    const seed = Math.max(100, N(c.capital, 4000));
    const id = "cyc_default_1";
    S.cycles.push({
      id,
      name: ticker + " 기본",
      ticker,
      ver,
      seed,
      baseSeed: seed,
      split: Math.max(1, Math.round(N(c.split, ver === "V3.0" ? 20 : 40))),
      compoundMode: ver === "V3.0" ? "복리_절반" : "단리",
      carryProfit: 0,
      cycleNo: 1,
      qty: Math.max(0, Math.round(N(c.qty, 0))),
      invested: Math.max(0, N(c.invested, 0)),
      price: Math.max(0, N(c.price, 0)),
      avgOverride: Math.max(0, N(c.avgOverride, 0)),
      tOverride: c.tOverride === undefined ? "" : c.tOverride,
      prevClose: Math.max(0, N(c.prevClose, 0)),
      prevCloseAsOf: c.prevCloseAsOf || "",
      bigPct: N(c.bigPct, 15),
      status: "진행중",
      startedAt: _cycToday(),
      endedAt: ""
    });
    S.activeCycleId = id;
    if (typeof INV.save === "function") INV.save();
  }
  if (!S.activeCycleId || !S.cycles.some((x) => x.id === S.activeCycleId)) {
    const active = S.cycles.find((x) => x.status !== "종료") || S.cycles[0];
    S.activeCycleId = active ? active.id : "";
  }
  return S.cycles;
}

function getActiveCycle() {
  const cycles = ensureCyclesInitialized();
  if (typeof INV === "undefined" || !INV || !INV.S) return null;
  return cycles.find((x) => x.id === INV.S.activeCycleId) || cycles[0] || null;
}

function _applyCycleToCalc(cyc) {
  if (!cyc) return;
  const S = INV.S;
  S.activeCycleId = cyc.id;
  S.ver = (cyc.ver === "V2.2" || cyc.ver === "V3.0" || cyc.ver === "V4.0") ? cyc.ver : "V4.0";
  S.calc = Object.assign({}, S.calc, {
    ticker: cyc.ticker,
    capital: N(cyc.seed, 4000),
    split: Math.max(1, Math.round(N(cyc.split, S.ver === "V3.0" ? 20 : 40))),
    qty: Math.max(0, Math.round(N(cyc.qty, 0))),
    invested: Math.max(0, N(cyc.invested, 0)),
    price: Math.max(0, N(cyc.price, 0)),
    avgOverride: Math.max(0, N(cyc.avgOverride, 0)),
    tOverride: cyc.tOverride === undefined ? "" : cyc.tOverride,
    prevClose: Math.max(0, N(cyc.prevClose, 0)),
    prevCloseAsOf: cyc.prevCloseAsOf || "",
    bigPct: N(cyc.bigPct, 15)
  });
}

function switchCycle(cycleId) {
  ensureCyclesInitialized();
  const cyc = INV.S.cycles.find((x) => x.id === cycleId);
  if (!cyc) return false;
  _applyCycleToCalc(cyc);
  _cycCloseOpen = false;
  if (typeof INV.save === "function") INV.save();
  return true;
}

function createCycle(opts) {
  ensureCyclesInitialized();
  const ticker = String((opts && opts.ticker) || "TQQQ").trim().toUpperCase() || "TQQQ";
  const ver = (opts && (opts.ver === "V2.2" || opts.ver === "V3.0" || opts.ver === "V4.0")) ? opts.ver : "V4.0";
  const seed = Math.max(1, _cycRound2(N(opts && opts.seed, 4000)));
  const defaultSplit = ver === "V3.0" ? 20 : 40;
  const split = Math.max(1, Math.min(200, Math.round(N(opts && opts.split, defaultSplit))));
  const compoundMode = (opts && Object.prototype.hasOwnProperty.call(COMPOUND_MODES, opts.compoundMode)) ? opts.compoundMode : (ver === "V3.0" ? "복리_절반" : "단리"); /* 261220-1942A */
  const name = String((opts && opts.name) || "").trim() || `${ticker} ${ver}`;
  const id = "cyc_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 5);
  const cyc = {
    id,
    name,
    ticker,
    ver,
    seed,
    baseSeed: seed,
    split,
    compoundMode,
    carryProfit: 0,
    cycleNo: 1,
    qty: 0,
    invested: 0,
    price: 0,
    avgOverride: 0,
    tOverride: "",
    prevClose: 0,
    prevCloseAsOf: "",
    bigPct: 15,
    status: "진행중",
    startedAt: _cycToday(),
    endedAt: ""
  };
  INV.S.cycles.push(cyc);
  _applyCycleToCalc(cyc);
  _cycNewOpen = false;
  if (typeof INV.save === "function") INV.save();
  return cyc;
}

function updateActiveCycleSettings(patch) {
  const cyc = getActiveCycle();
  if (!cyc || !patch) return null;
  if (patch.name !== undefined) cyc.name = String(patch.name).trim() || cyc.name;
  if (patch.compoundMode !== undefined && Object.prototype.hasOwnProperty.call(COMPOUND_MODES, patch.compoundMode)) { /* 261220-1942A */
    cyc.compoundMode = patch.compoundMode;
  }
  if (patch.baseSeed !== undefined && N(patch.baseSeed) > 0) {
    cyc.baseSeed = _cycRound2(N(patch.baseSeed));
  }
  if (typeof INV.save === "function") INV.save();
  return cyc;
}

function closeCycle(cycleId, exitAmount, restartNext, note) {
  ensureCyclesInitialized();
  const cyc = INV.S.cycles.find((x) => x.id === cycleId);
  if (!cyc) return null;
  const evalGuess = cyc.qty > 0 && cyc.price > 0 ? cyc.qty * cyc.price : 0;
  const basis = cyc.invested > 0
    ? cyc.invested
    : (cyc.qty > 0 && cyc.avgOverride > 0 ? _cycRound2(cyc.qty * cyc.avgOverride) : cyc.seed);
  const exitAmt = _cycRound2(N(exitAmount, evalGuess || basis));
  const profit = _cycRound2(exitAmt - basis);
  const returnPct = basis > 0 ? Math.round((profit / basis) * 10000) / 100 : 0;
  const { carryAdded, nextSeed } = calcNextCycleSeed(cyc.seed, profit, cyc.compoundMode, cyc.baseSeed);
  const endedAt = _cycToday();

  const histItem = {
    id: "hist_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 5),
    cycleId: cyc.id,
    cycleNo: cyc.cycleNo || 1,
    name: cyc.name,
    ticker: cyc.ticker,
    ver: cyc.ver,
    seed: _cycRound2(cyc.seed),
    basis: _cycRound2(basis),
    exitAmount: exitAmt,
    profit,
    returnPct,
    compoundMode: cyc.compoundMode,
    carryAdded,
    nextSeed,
    startedAt: cyc.startedAt || endedAt,
    endedAt,
    note: String(note || "").trim()
  };
  INV.S.cycleHistory.unshift(histItem);

  if (restartNext) {
    cyc.cycleNo = (cyc.cycleNo || 1) + 1;
    cyc.seed = nextSeed > 0 ? nextSeed : cyc.seed;
    cyc.carryProfit = carryAdded;
    cyc.qty = 0;
    cyc.invested = 0;
    cyc.avgOverride = 0;
    cyc.tOverride = "";
    cyc.status = "진행중";
    cyc.startedAt = endedAt;
    cyc.endedAt = "";
    _applyCycleToCalc(cyc);
  } else {
    cyc.status = "종료";
    cyc.endedAt = endedAt;
    const nextActive = INV.S.cycles.find((x) => x.id !== cyc.id && x.status !== "종료");
    if (nextActive) _applyCycleToCalc(nextActive);
  }

  _cycCloseOpen = false;
  if (typeof INV.save === "function") INV.save();
  return histItem;
}

function deleteCycle(cycleId) {
  ensureCyclesInitialized();
  if (INV.S.cycles.length <= 1) return false;
  INV.S.cycles = INV.S.cycles.filter((x) => x.id !== cycleId);
  if (INV.S.activeCycleId === cycleId) {
    const next = INV.S.cycles.find((x) => x.status !== "종료") || INV.S.cycles[0];
    if (next) _applyCycleToCalc(next);
  }
  if (typeof INV.save === "function") INV.save();
  return true;
}

async function backupCyclesToNas(silent) {
  if (typeof fetch !== "function") return { ok: false, error: "fetch 없음" };
  try {
    const payload = {
      app: "invest",
      version: 1,
      savedAt: new Date().toISOString(),
      who: "default",
      if_changed: true,
      keys: { [INV.KEY]: JSON.stringify(INV.S) }
    };
    const r = await fetch("/api/investment/backup/save", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(payload)
    });
    const res = await r.json().catch(() => null);
    if (r.ok && res && res.ok) {
      _cycNasMsg = res.skipped ? "NAS 최신 상태와 같아요" : `NAS 저장 완료 (${res.id || ""})`;
      const st = el("cycNasStatus");
      if (st) st.textContent = _cycNasMsg;
      if (!silent && typeof toast === "function") toast(_cycNasMsg);
      return res;
    }
    _cycNasMsg = (res && res.error) ? `NAS 저장 실패: ${res.error}` : "NAS 저장 실패";
    const st = el("cycNasStatus");
    if (st) st.textContent = _cycNasMsg;
    if (!silent && typeof toast === "function") toast(_cycNasMsg);
    return res || { ok: false };
  } catch (e) {
    _cycNasMsg = "NAS 연결 실패 (이 기기에는 저장됨)";
    const st = el("cycNasStatus");
    if (st) st.textContent = _cycNasMsg;
    return { ok: false, error: String(e && e.message || e) };
  }
}

function cycleBarHtml() {
  const cycles = ensureCyclesInitialized(); /* 261220-1942A */
  if (typeof INV === "undefined" || !INV || !INV.S) return "";
  const active = getActiveCycle();
  const hist = INV.S.cycleHistory || [];

  const chips = cycles.map((c) => {
    const isOn = active && c.id === active.id;
    const ended = (typeof c.status === "string" ? c.status.trim() : "") === "종료"; /* 261221-1220A 공백 종료값도 종료 표시로, 판단 생성 아님 */
    const _cm = (typeof c.compoundMode === "string" ? c.compoundMode.trim() : ""); const modeShort = _cm === "복리_절반" ? "복리50%" : (_cm === "복리_전액" ? "복리100%" : "단리"); /* 261221-1220A */
    return `<button class="btn sm ${isOn ? "" : "ghost"}" data-act="cycPick:${esc(c.id)}" style="${ended ? "opacity:.6" : ""}">
      ${esc(c.ticker)} · ${esc(c.ver)} · ${usd(c.seed)} · #${c.cycleNo || 1} (${modeShort})${ended ? " [종료]" : ""}
    </button>`;
  }).join("");

  const activeMode = (active && Object.prototype.hasOwnProperty.call(COMPOUND_MODES, active.compoundMode)) ? active.compoundMode : "단리"; /* 261220-1942A */
  const activeBasis = active
    ? (active.invested > 0 ? active.invested : (active.qty > 0 && active.avgOverride > 0 ? _cycRound2(active.qty * active.avgOverride) : active.seed))
    : 0;
  const evalDefault = active && active.qty > 0 && active.price > 0 ? _cycRound2(active.qty * active.price) : _cycRound2(activeBasis);

  const newForm = _cycNewOpen ? `
    <div style="border-top:1px solid var(--line);margin-top:10px;padding-top:10px">
      <div class="grid">
        <div><label>종목</label><input id="cycNewTicker" value="SOXL" placeholder="TQQQ / SOXL"></div>
        <div><label>사이클 이름</label><input id="cycNewName" value="" placeholder="예: SOXL 1기"></div>
        <div><label>버전</label>
          <select id="cycNewVer">
            <option value="V4.0">V4.0 (40분할 · 리버스)</option>
            <option value="V3.0">V3.0 (20분할 · 반복리)</option>
            <option value="V2.2">V2.2 (40분할 · +10%)</option>
          </select>
        </div>
        <div><label>시작 원금 Seed ($)</label><input id="cycNewSeed" type="number" inputmode="decimal" step="100" value="4000"></div>
        <div><label>분할수</label><input id="cycNewSplit" type="number" inputmode="numeric" value="40"></div>
        <div><label>이월수익 복리 설정</label>
          <select id="cycNewComp">
            ${Object.keys(COMPOUND_MODES).map((k) => `<option value="${k}">${esc(COMPOUND_MODES[k].label)}</option>`).join("")}
          </select>
        </div>
      </div>
      <div class="row" style="margin-top:9px">
        <button class="btn sm" data-act="cycCreate">새 사이클 만들기</button>
        <button class="btn sm ghost" data-act="cycToggleNew">취소</button>
      </div>
    </div>` : "";

  const closeForm = (_cycCloseOpen && active) ? `
    <div style="border-top:1px solid var(--line);margin-top:10px;padding-top:10px">
      <div class="note" style="margin-top:0;margin-bottom:8px">
        <b>${esc(active.name)} (#${active.cycleNo || 1})</b> 종료 정산 · 적용 방식: <b>${esc(COMPOUND_MODES[activeMode].label)}</b>
      </div>
      <div class="grid">
        <div><label>투입 기준금 ($)</label><input type="number" value="${activeBasis}" disabled></div>
        <div><label>종료 회수금 ($, 매도 총액)</label><input id="cycCloseExit" type="number" inputmode="decimal" step="0.01" value="${evalDefault}"></div>
      </div>
      <div style="margin-top:8px"><label>메모 (선택)</label><input id="cycCloseNote" placeholder="예: 목표 +15% 도달로 종료"></div>
      <div class="row" style="margin-top:9px">
        <button class="btn sm" data-act="cycCloseRestart">종료 후 다음 사이클 바로 시작</button>
        <button class="btn sm ghost" data-act="cycCloseOnly">종료하고 기록만 남기기</button>
        <button class="btn sm ghost" data-act="cycToggleClose">취소</button>
      </div>
    </div>` : "";

  const histRows = hist.length ? hist.slice(0, 20).map((h) => `
    <tr>
      <td>${esc(h.endedAt)}</td>
      <td>${esc(h.ticker)} #${h.cycleNo}</td>
      <td>${esc(h.ver)}</td>
      <td>${usd(h.seed)}</td>
      <td>${usd(h.exitAmount)}</td>
      <td class="${N(h.profit, 0) >= 0 ? "buy" : "sell"}">${N(h.profit, 0) >= 0 ? "+" : ""}${usd(h.profit)} (${N(h.returnPct, 0) >= 0 ? "+" : ""}${N(h.returnPct, 0).toFixed(1)}%)</td>
      <td>${esc(h.compoundMode === "복리_절반" ? "절반복리" : (h.compoundMode === "복리_전액" ? "전액복리" : "단리"))} (+${usd(h.carryAdded)}) → <b>${usd(h.nextSeed)}</b></td>
    </tr>`).join("") : "";

  const histBlock = `
    <details ${_cycHistOpen ? "open" : ""} id="cycHistDetails">
      <summary>사이클 기록 (${hist.length}건)</summary>
      ${hist.length ? `<div class="scroll" style="margin-top:8px"><table>
        <tr><th>종료일</th><th>종목·회</th><th>버전</th><th>시작 Seed</th><th>회수금</th><th>실현 손익</th><th>다음 Seed</th></tr>
        ${histRows}
      </table></div>` : `<div class="empty" style="padding:10px 0">아직 끝낸 사이클 기록이 없어요.</div>`}
    </details>`;

  return `
  <div class="card" id="cycleCard">
    <h2>종목별 사이클 관리 <span class="hint">${cycles.filter((x) => x.status !== "종료").length}개 진행 중</span></h2>
    <div class="row" style="margin-bottom:8px">${chips}</div>
    ${active ? `
    <div class="grid" style="margin-bottom:8px">
      <div><label>현재 사이클 이름</label><input id="cycEditName" value="${esc(active.name)}" data-act-blur="cycRename"></div>
      <div><label>이월수익 복리 설정</label>
        <select id="cycEditComp" data-cyc-comp="1">
          ${Object.keys(COMPOUND_MODES).map((k) => `<option value="${k}" ${activeMode === k ? "selected" : ""}>${esc(COMPOUND_MODES[k].label)}</option>`).join("")}
        </select>
      </div>
    </div>
    <div class="note" style="margin-top:0;margin-bottom:8px">
      ${esc(COMPOUND_MODES[activeMode].desc)}
      ${active.carryProfit > 0 ? `<br>직전 사이클 이월수익 <b>+${usd(active.carryProfit)}</b>이 현재 원금에 더해져 있어요.` : ""}
    </div>` : ""}
    <div class="row">
      <button class="btn sm ghost" data-act="cycToggleNew">${_cycNewOpen ? "새 사이클 닫기" : "+ 새 사이클"}</button>
      ${active ? `<button class="btn sm ghost" data-act="cycToggleClose">${_cycCloseOpen ? "종료 창 닫기" : "사이클 종료 · 정산"}</button>` : ""}
      <button class="btn sm ghost" data-act="cycNasSave">NAS에 저장</button>
      ${cycles.length > 1 && active ? `<button class="btn sm danger" data-act="cycDelete">삭제</button>` : ""}
    </div>
    <div class="note" id="cycNasStatus" style="margin-top:6px">${esc(_cycNasMsg || "종목마다 원금·분할·버전·기록이 따로 저장되고, NAS 백업으로 기기가 바뀌어도 이어서 쓸 수 있어요.")}</div>
    ${newForm}
    ${closeForm}
    ${histBlock}
  </div>`;
}

Object.assign(ACT, {
  cycPick: (b) => { /* 261221-1806A 없는·공백 사이클 버튼값은 현재 사이클 유지, 투자판단 아님 */
    const _a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; const id=_a.startsWith("cycPick:")?_a.slice(8).trim():""; if(!id) return;
    if (switchCycle(id)) {
      render();
      const act = getActiveCycle();
      if (act) toast(`${act.ticker} #${act.cycleNo || 1} 사이클로 전환했어요`);
    }
  },
  cycToggleNew: () => { _cycNewOpen = !_cycNewOpen; _cycCloseOpen = false; render(); },
  cycToggleClose: () => { _cycCloseOpen = !_cycCloseOpen; _cycNewOpen = false; render(); },
  cycCreate: () => {
    const ticker = el("cycNewTicker") ? el("cycNewTicker").value : "TQQQ";
    const name = el("cycNewName") ? el("cycNewName").value : "";
    const ver = el("cycNewVer") ? el("cycNewVer").value : "V4.0";
    const seed = el("cycNewSeed") ? N(el("cycNewSeed").value, 4000) : 4000;
    const split = el("cycNewSplit") ? N(el("cycNewSplit").value, 40) : 40;
    const compoundMode = el("cycNewComp") ? el("cycNewComp").value : "단리";
    if (seed <= 0) { toast("시작 원금은 0보다 커야 해요"); return; }
    const cyc = createCycle({ ticker, name, ver, seed, split, compoundMode });
    render();
    backupCyclesToNas(true);
    toast(`${cyc.ticker} 새 사이클을 만들었어요`);
  },
  cycCloseRestart: () => {
    const act = getActiveCycle();
    if (!act) return;
    const exitAmt = el("cycCloseExit") ? N(el("cycCloseExit").value, 0) : 0;
    const note = el("cycCloseNote") ? el("cycCloseNote").value : "";
    const h = closeCycle(act.id, exitAmt, true, note);
    _cycHistOpen = true;
    render();
    backupCyclesToNas(true);
    if (h) toast(`#${h.cycleNo} 종료 · 다음 원금 ${usd(h.nextSeed)}으로 시작했어요`);
  },
  cycCloseOnly: () => {
    const act = getActiveCycle();
    if (!act) return;
    const exitAmt = el("cycCloseExit") ? N(el("cycCloseExit").value, 0) : 0;
    const note = el("cycCloseNote") ? el("cycCloseNote").value : "";
    const h = closeCycle(act.id, exitAmt, false, note);
    _cycHistOpen = true;
    render();
    backupCyclesToNas(true);
    if (h) toast(`${h.ticker} #${h.cycleNo} 사이클을 종료했어요`);
  },
  cycDelete: () => {
    const act = getActiveCycle();
    if (!act) return;
    if (INV.S.cycles.length <= 1) { toast("마지막 사이클은 지울 수 없어요"); return; }
    if (!confirm(`'${act.name}' 사이클을 지울까요?\n이미 남긴 종료 기록은 그대로 유지돼요.`)) return;
    deleteCycle(act.id);
    render();
    backupCyclesToNas(true);
    toast("사이클을 지웠어요");
  },
  cycNasSave: () => { backupCyclesToNas(false); }
});

document.addEventListener("change", (e) => {
  const t = e.target;
  if (!t) return;
  if (t.id === "cycEditComp") {
    updateActiveCycleSettings({ compoundMode: t.value });
    render();
    toast("복리 설정을 바꿨어요");
  } else if (t.id === "cycEditName") {
    updateActiveCycleSettings({ name: t.value });
  } else if (t.id === "cycNewVer") {
    const sp = el("cycNewSplit");
    const cp = el("cycNewComp");
    if (sp) sp.value = t.value === "V3.0" ? "20" : "40";
    if (cp) cp.value = t.value === "V3.0" ? "복리_절반" : "단리";
  }
});

document.addEventListener("toggle", (e) => {
  if (e.target && e.target.id === "cycHistDetails") {
    _cycHistOpen = e.target.open;
  }
}, true);
