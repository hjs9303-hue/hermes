/* ===== 19-etf-rsi.js — 레버리지 ETF 45종목 RSI 분포 막대 · 정렬표 (261217-IB10) ===== */
/* 저장본(/static/data/invest_etf_rsi.json)을 읽어 중복 티커를 정리한 뒤
   과매도 비중, 5구간 분포(합계 100%), TQQQ·SOXL 전체 위치, 낮은순/높은순 정렬표를 보여 준다.
   정보 표시 전용이며 사라·팔라 판단과 자동주문은 넣지 않는다. */

let _etfRsi = { data: null, err: "", busy: false, sort: "low", dir: "all", q: "" };

const ETF_RSI_BANDS = [
  { key: "oversold", label: "30 이하 (과매도)", color: "#22c55e" },
  { key: "low", label: "30 ~ 45 (낮음)", color: "#38bdf8" },
  { key: "neutral", label: "45 ~ 55 (중립)", color: "#93a4bf" },
  { key: "high", label: "55 ~ 70 (높음)", color: "#f59e0b" },
  { key: "overbought", label: "70 이상 (과매수)", color: "#ef4444" }
];

function dedupeEtfRsiItems(items) {
  const seen = new Set();
  const out = [];
  for (const raw of (Array.isArray(items) ? items : [])) { /* 261221-1402A 목록 모양이 아니면 검색·정렬이 멈추지 않게 */
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
    const tk = (typeof raw.ticker === "string" ? raw.ticker : "").trim().toUpperCase(); /* 261221-1402A 종목값이 글자가 아니면 오브젝트 글자로 둔갑 방지 */
    if (!tk || seen.has(tk)) continue;
    const _rsi = N(raw.rsi, NaN); /* 261220-2248A 깨진 RSI가 0으로 과매도에 섞임 방지 */
    if (!Number.isFinite(_rsi)) continue;
    seen.add(tk);
    const _s = (v) => (typeof v === "string" ? v : ""); /* 261221-1402A 이름·방향·배수·구간 글자 아닌 값은 빈값으로 */
    out.push(Object.assign({}, raw, { ticker: tk, name: _s(raw.name), direction: _s(raw.direction), leverage: _s(raw.leverage), band_label: _s(raw.band_label), rsi: Math.max(0, Math.min(100, _rsi)) }));
  }
  return out;
}

function etfRsiBandKey(rsi) {
  const v = N(rsi, 50);
  if (v <= 30) return "oversold";
  if (v < 45) return "low";
  if (v < 55) return "neutral";
  if (v < 70) return "high";
  return "overbought";
}

function calcEtfRsiDistribution(items) {
  const total = items.length;
  const counts = { oversold: 0, low: 0, neutral: 0, high: 0, overbought: 0 };
  for (const it of items) {
    const k = etfRsiBandKey(it.rsi);
    counts[k] = (counts[k] || 0) + 1;
  }
  if (!total) {
    return ETF_RSI_BANDS.map((b) => Object.assign({}, b, { count: 0, pct: 0 }));
  }
  const pcts = ETF_RSI_BANDS.map((b) => Math.round((counts[b.key] / total) * 1000) / 10);
  const diff = Math.round((100 - pcts.reduce((a, b) => a + b, 0)) * 10) / 10;
  if (diff !== 0) {
    let maxIdx = 0;
    for (let i = 1; i < ETF_RSI_BANDS.length; i++) {
      if (counts[ETF_RSI_BANDS[i].key] > counts[ETF_RSI_BANDS[maxIdx].key]) maxIdx = i;
    }
    pcts[maxIdx] = Math.round((pcts[maxIdx] + diff) * 10) / 10;
  }
  return ETF_RSI_BANDS.map((b, i) => Object.assign({}, b, { count: counts[b.key], pct: pcts[i] }));
}

async function loadEtfRsi(force) { // 261220-2026A
  if (_etfRsi.busy) return;
  if (!force && _etfRsi.data) { try { paintEtfRsi(); } catch (e) {} return; }
  _etfRsi.busy = true;
  try {
    try { const box = el("etfRsiOut"); if (box) box.innerHTML = `<div class="empty">레버리지 ETF RSI 저장본을 읽는 중이에요…</div>`; } catch (e) {}
    const url = "/static/data/invest_etf_rsi.json" + (force ? "?t=" + Date.now() : "");
    const res = typeof fetchJSON === "function" ? await fetchJSON(url) : await apiGet(url);
    if (res && res.ok && Array.isArray(res.items)) {
      _etfRsi.data = res;
      _etfRsi.err = "";
    } else {
      _etfRsi.data = null;
      _etfRsi.err = (res && res.error) || "레버리지 ETF RSI 저장본을 못 불러왔어요";
    }
  } catch (e) {
    _etfRsi.data = null;
    _etfRsi.err = "레버리지 ETF RSI 저장본을 못 불러왔어요";
  } finally {
    _etfRsi.busy = false;
  }
  try { paintEtfRsi(); } catch (e) {}
}

function paintEtfRsi() {
  const box = el("etfRsiOut");
  if (!box) return;
  if (_etfRsi.err) {
    box.innerHTML = `<div class="empty">${esc(_etfRsi.err)}</div>`;
    return;
  }
  const d = _etfRsi.data;
  if (!d) {
    box.innerHTML = `<div class="empty">아직 불러온 자료가 없어요.</div>`;
    return;
  }

  const allItems = dedupeEtfRsiItems(d.items);
  const total = allItems.length;
  const sortedByLow = allItems.slice().sort((a, b) => a.rsi - b.rsi || a.ticker.localeCompare(b.ticker));
  const rankLowMap = {};
  sortedByLow.forEach((it, idx) => { rankLowMap[it.ticker] = idx + 1; });

  const dist = calcEtfRsiDistribution(allItems);
  const distSum = Math.round(dist.reduce((s, x) => s + x.pct, 0) * 10) / 10;
  const oversoldCount = dist[0].count;
  const oversoldPct = dist[0].pct;

  const tqqq = sortedByLow.find((x) => x.ticker === "TQQQ");
  const soxl = sortedByLow.find((x) => x.ticker === "SOXL");
  const posText = (it) => {
    if (!it) return "미확인";
    const rk = rankLowMap[it.ticker] || 0;
    return `RSI ${it.rsi.toFixed(1)} · ${total}개 중 낮은순 ${rk}위`;
  };

  // 분포 막대 그래프
  const maxCnt = Math.max(1, ...dist.map((x) => x.count));
  const barsHtml = dist.map((b) => {
    const w = Math.round((b.count / maxCnt) * 100);
    return `<div style="margin-bottom:7px">
      <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px">
        <span>${esc(b.label)}</span>
        <span><b>${b.count}개</b> (${b.pct.toFixed(1)}%)</span>
      </div>
      <div style="height:9px;background:#0e1728;border-radius:999px;overflow:hidden;border:1px solid var(--line)">
        <div style="height:100%;width:${w}%;background:${b.color};border-radius:999px"></div>
      </div>
    </div>`;
  }).join("");

  // 필터·검색·정렬
  const _sort=(typeof _etfRsi.sort==="string")?_etfRsi.sort.trim().toLowerCase():""; _etfRsi.sort=["low","high","ticker"].includes(_sort)?_sort:"low"; const _dirv=(typeof _etfRsi.dir==="string")?_etfRsi.dir.trim().toLowerCase():""; _etfRsi.dir=["all","bull","bear"].includes(_dirv)?_dirv:"all"; /* 261221-0055A 공백·대문자 정렬·방향값도 제 필터로, 판단 생성 아님 */
  const q = (typeof _etfRsi.q === "string" ? _etfRsi.q : "").trim().toUpperCase(); /* 261221-1402A 검색값이 글자가 아니면 빈 검색으로 */
  let view = allItems.filter((it) => {
    const _dir = String(it.direction || "").trim(); /* 261221-0020A 공백 방향값도 필터에 맞춤, 판단 생성 아님 */
    if (_etfRsi.dir === "bull" && _dir !== "상승형") return false;
    if (_etfRsi.dir === "bear" && _dir !== "인버스") return false;
    if (q && !it.ticker.includes(q) && !String(it.name || "").toUpperCase().includes(q)) return false;
    return true;
  });

  if (_etfRsi.sort === "high") {
    view.sort((a, b) => b.rsi - a.rsi || a.ticker.localeCompare(b.ticker));
  } else if (_etfRsi.sort === "ticker") {
    view.sort((a, b) => a.ticker.localeCompare(b.ticker));
  } else {
    view.sort((a, b) => a.rsi - b.rsi || a.ticker.localeCompare(b.ticker));
  }

  const rowsHtml = view.length ? view.map((it) => {
    const rk = rankLowMap[it.ticker] || 0;
    const isCore = it.ticker === "TQQQ" || it.ticker === "SOXL";
    const rsiCls = it.rsi <= 30 ? "buy" : it.rsi >= 70 ? "sell" : "";
    const chg = N(it.change_pct, 0);
    const chgCls = chg > 0 ? "buy" : chg < 0 ? "sell" : "";
    const levBadge = String(it.direction || "").trim() === "인버스" ? "s" : "b";
    return `<tr style="${isCore ? "background:rgba(56,189,248,.08)" : ""}">
      <td>${rk}</td>
      <td><b>${esc(it.ticker)}</b>${isCore ? `<span class="tag re">핵심</span>` : ""}<div class="note" style="margin:1px 0 0;font-size:11px">${esc(it.name || "")}</div></td>
      <td><span class="pill ${levBadge}">${esc(it.leverage || "")}</span></td>
      <td class="${rsiCls}"><b>${it.rsi.toFixed(1)}</b><div class="note" style="margin:1px 0 0;font-size:10.5px">${esc(it.band_label || "")}</div></td>
      <td>$${N(it.close, 0).toFixed(2)}<div class="${chgCls}" style="font-size:11px">${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%</div></td>
    </tr>`;
  }).join("") : `<tr><td colspan="5" class="empty">조건에 맞는 ETF가 없어요.</td></tr>`;

  box.innerHTML = `
    <div class="kpi" style="margin-bottom:10px">
      <div><small>과매도 비중 (RSI 30 이하)</small><b>${oversoldCount}개 / ${total}개 (${oversoldPct.toFixed(1)}%)</b></div>
      <div><small>분포 합계 · 기준일</small><b>${distSum.toFixed(1)}% · ${esc(d.as_of || "미확인")}</b></div>
      <div><small>TQQQ 전체 위치</small><b style="font-size:13.5px">${esc(posText(tqqq))}</b></div>
      <div><small>SOXL 전체 위치</small><b style="font-size:13.5px">${esc(posText(soxl))}</b></div>
    </div>

    <div style="margin-bottom:12px">
      <div class="note" style="margin:0 0 8px"><b>RSI 구간별 분포</b> (전체 ${total}개 · 합계 ${distSum.toFixed(1)}%)</div>
      ${barsHtml}
    </div>

    <div class="row" style="margin-bottom:8px">
      <button class="btn sm ${_etfRsi.sort === "low" ? "" : "ghost"}" data-act="etfRsiSort:low">낮은순 (RSI↑)</button>
      <button class="btn sm ${_etfRsi.sort === "high" ? "" : "ghost"}" data-act="etfRsiSort:high">높은순 (RSI↓)</button>
      <button class="btn sm ${_etfRsi.sort === "ticker" ? "" : "ghost"}" data-act="etfRsiSort:ticker">티커순</button>
    </div>
    <div class="row" style="margin-bottom:8px">
      <button class="btn sm ${_etfRsi.dir === "all" ? "" : "ghost"}" data-act="etfRsiDir:all">전체</button>
      <button class="btn sm ${_etfRsi.dir === "bull" ? "" : "ghost"}" data-act="etfRsiDir:bull">상승형</button>
      <button class="btn sm ${_etfRsi.dir === "bear" ? "" : "ghost"}" data-act="etfRsiDir:bear">인버스</button>
      <input id="etfRsiSearch" type="text" value="${esc(typeof _etfRsi.q === "string" ? _etfRsi.q : "")}" placeholder="티커·이름 찾기 (예: TQQQ)" style="flex:1;min-width:140px;padding:6px 9px;font-size:13px">
    </div>

    <div class="scroll">
      <table>
        <tr><th>낮은순위</th><th>종목</th><th>배수</th><th>RSI(14)</th><th>종가</th></tr>
        ${rowsHtml}
      </table>
    </div>
    <div class="note">출처 ${esc(d.source || "미확인")} · 14일 단순평균 RSI 기준 · 이 표는 현재 위치와 분포를 보여주는 참고 정보이며 매수·매도 권유가 아니에요.</div>
  `;

  const inp = el("etfRsiSearch");
  if (inp) {
    inp.oninput = () => {
      _etfRsi.q = inp.value;
      paintEtfRsi();
      const again = el("etfRsiSearch");
      if (again) {
        again.focus();
        const len = again.value.length;
        again.setSelectionRange(len, len);
      }
    };
  }
  bindEtfRsiButtons();
}

function bindEtfRsiButtons() {
  const box = el("etfRsiOut");
  if (!box) return;
  box.querySelectorAll("[data-act]").forEach((b) => {
    b.onclick = () => {
      const k = b.dataset.act || "";
      const fn = ACT[k] || ACT[k.split(":")[0]];
      if (fn) fn(b);
    };
  });
}

function renderEtfRsiCard() {
  setTimeout(() => { loadEtfRsi(false); }, 0);
  return `
  <div class="card">
    <h2>레버리지 ETF RSI 분포 · 정렬표 <span class="hint">45종목 · 낮은순/높은순</span></h2>
    <div class="row" style="margin-bottom:8px">
      <button class="btn sm ghost" data-act="etfRsiReload">새로고침</button>
    </div>
    <div id="etfRsiOut"><div class="empty">불러오는 중이에요…</div></div>
  </div>`;
}


Object.assign(ACT, {
  etfRsiReload: () => loadEtfRsi(true),
  etfRsiSort: (b) => { _etfRsi.sort = (b.dataset.act || "").split(":")[1] || "low"; paintEtfRsi(); },
  etfRsiDir: (b) => { _etfRsi.dir = (b.dataset.act || "").split(":")[1] || "all"; paintEtfRsi(); }
});
