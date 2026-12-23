/* ===== 09-chart.js — 차트: 일봉 캔들 + 정방향 피보나치 + 15분 레이더 근거 ===== */
/* 읽는 API: /api/charts/daily-series?ticker=..&timeframe=1d , /api/investment/radar (기존 것만) */
const CHART_SYMS = [["NVDA", "엔비디아"], ["TSLA", "테슬라"], ["GOOGL", "구글"], ["BTC-USD", "비트코인"], ["005380.KS", "현대차"], ["005930.KS", "삼성전자"]];
const FIB_LEVELS = [0, 23.6, 38.2, 50, 61.8, 78.6, 100];
let _chart = { ticker: "", bars: [], radar: null, err: "", busy: false, ts: 0 };
function _chartEl(id) { try { return (typeof el === "function") ? el(id) : null; } catch (e) { return null; } } // 261220-1922A

async function loadChart() {
  if (!_chart || typeof _chart !== "object") _chart = { ticker: "", bars: [], radar: null, err: "", busy: false, ts: 0 }; // 261220-1922A
  if (_chart.busy) return;
  _chart.busy = true;
  const _s = (typeof INV !== "undefined" && INV && INV.S && typeof INV.S === "object") ? INV.S : null;
  const tk = (_s && typeof _s.chartTicker === "string" && _s.chartTicker) ? _s.chartTicker : "NVDA";
  const out = _chartEl("chartOut");
  if (out && !(Array.isArray(_chart.bars) && _chart.bars.length)) out.innerHTML = `<div class="empty">차트를 그리는 중이에요…</div>`;
  let series = null, radar = null, arts = null;
  try {
    if (typeof fetchJSON !== "function") throw new Error("조회 도구가 없어요");
    [series, radar, arts] = await Promise.all([
      fetchJSON("/api/charts/daily-series?ticker=" + encodeURIComponent(tk) + "&timeframe=1d"),
      fetchJSON("/api/investment/radar"),
      fetchJSON("/api/investment/charts-artifacts?ticker=" + encodeURIComponent(tk))
    ]);
  } catch (e) { series = null; radar = null; arts = null; }
  const bars = (series && Array.isArray(series.bars)) ? series.bars.filter((b) => b && typeof b === "object" && N(b.close) > 0) : [];
  const _err = series && (typeof series.error === "string" ? series.error : (typeof series.detail === "string" ? series.detail : ""));
  _chart = { ticker: tk, bars, radar, arts, err: bars.length ? "" : (_err || "일봉을 못 불러왔어요"), busy: false, ts: Date.now() };
  paintChartMeta();
  drawChart();
  paintEngineCharts();
  if (typeof window !== "undefined" && typeof window.renderWatchSummaryInto === "function") {
    const pair = CHART_SYMS.find(([s]) => s === tk);
    window.renderWatchSummaryInto("chartWatchSummary", tk, pair ? pair[1] : tk);
  }
}

function chartRadarItem() {
  const r = _chart.radar;
  const items = (r && r.ok && Array.isArray(r.items)) ? r.items : [];
  return items.find((it) => it && typeof it === "object" && String(it.sym || "").toUpperCase() === String((_chart && _chart.ticker) || "").toUpperCase()) || null; // 261220-1922A
}

function paintChartMeta() {
  const box = _chartEl("chartMeta"); // 261220-1922A
  if (!box) return;
  if (!_chart || typeof _chart !== "object") _chart = { ticker: "", bars: [], radar: null, err: "", busy: false, ts: 0 };
  if (_chart.err) { box.innerHTML = `<div class="empty">${esc(_chart.err)}</div>`; return; }
  const bars = (Array.isArray(_chart.bars) ? _chart.bars : []).filter((b) => b && typeof b === "object").slice(-120);
  if (!bars.length) { box.innerHTML = `<div class="empty">일봉 데이터가 없어요</div>`; return; }
  const _hiVals = bars.map((b) => N(b.high, NaN)).filter((v) => Number.isFinite(v) && v > 0); /* 261220-2262A 깨진 고가·저가가 0으로 섞이지 않게 */
  const _loVals = bars.map((b) => N(b.low, NaN)).filter((v) => Number.isFinite(v) && v > 0);
  const hi = _hiVals.length ? Math.max(..._hiVals) : N(bars[bars.length - 1].close);
  const lo = _loVals.length ? Math.min(..._loVals) : N(bars[bars.length - 1].close);
  const last = bars[bars.length - 1];
  const it = chartRadarItem();
  const cur = N(last.close);
  const pctFromHi = hi > 0 ? ((cur - hi) / hi) * 100 : 0;
  const sig = it ? homeSignal(it) : { cls: "h", txt: "—" };
  box.innerHTML = `<div class="kpi">
    <div><small>현재가</small><b>${homeMoney(_chart.ticker, cur)}</b></div>
    <div><small>구간 고점 대비</small><b class="${pctFromHi >= 0 ? "buy" : "sell"}">${pctFromHi.toFixed(1)}%</b></div>
    <div><small>구간 고점 / 저점</small><b>${homeMoney(_chart.ticker, hi)} / ${homeMoney(_chart.ticker, lo)}</b></div>
    <div><small>레이더 신호</small><b><span class="pill ${sig.cls}">${sig.txt}</span> ${it && Number.isFinite(N(it.rsi, NaN)) ? "RSI " + N(it.rsi).toFixed(1) : ""}</b></div>
  </div>
  <div class="note">최근 ${bars.length}거래일 · 마지막 봉 ${esc(last.date)} · 피보나치는 구간 고점→저점 정방향(0·23.6·38.2·50·61.8·78.6·100%)이에요.</div>`;
  const sigBox = _chartEl("chartSignals"); // 261220-1922A
  if (sigBox) {
    const list = it && Array.isArray(it.signals) && it.signals.length
      ? it.signals.map((s) => `<div class="note" style="margin-top:6px">• ${esc(s)}</div>`).join("")
      : `<div class="empty">이 종목에 걸린 레이더 신호가 없어요.</div>`;
    const _ms = (typeof trustMarketStateLabel === "function") ? trustMarketStateLabel(it && it.market_state) : ((it && it.market_state) || "");
    const extra = it ? `<div class="note">추세 ${esc(it.trend || "—")} · 손절 참고 ${it.stop_loss ? homeMoney(_chart.ticker, it.stop_loss) : "—"} · ${esc(_ms)}</div>` : "";
    sigBox.innerHTML = list + extra;
  }
}

/* 엔진 산출 차트(stock_technical_report_engine.py): 주봉·일봉·4h PNG + 기술분석 PDF.
   파일은 /api/media 로만 읽는다(경로는 charts-artifacts 가 준 절대경로 그대로). */
function paintEngineCharts() {
  const box = _chartEl("engineOut"); // 261220-1922A
  if (!box) return;
  const arts = (_chart && _chart.arts && _chart.arts.artifacts && typeof _chart.arts.artifacts === "object" && !Array.isArray(_chart.arts.artifacts)) ? _chart.arts.artifacts : {};
  const order = [["daily_chart.png", "일봉"], ["weekly_chart.png", "주봉"], ["4h_chart.png", "4시간"]];
  const imgs = order.filter(([k]) => arts[k] && typeof arts[k] === "object" && arts[k].exists && typeof arts[k].path === "string").map(([k, nm]) => { // 261220-1922A
    const src = "/api/media?path=" + encodeURIComponent(arts[k].path);
    return `<div style="margin-bottom:10px">
      <div class="note" style="margin:0 0 4px">${nm} · ${esc(String(arts[k].modified || "").slice(0, 16).replace("T", " "))}</div>
      <img src="${esc(src)}" alt="${esc(_chart.ticker)} ${nm} 차트" loading="lazy" style="width:100%;border-radius:10px;border:1px solid var(--line)">
    </div>`;
  }).join("");
  const pdf = arts["technical_analysis_report.pdf"];
  const pdfLink = pdf && typeof pdf === "object" && pdf.exists && typeof pdf.path === "string"
    ? `<a class="btn sm ghost" style="display:inline-block;text-decoration:none;margin-top:4px" href="/api/media?path=${encodeURIComponent(pdf.path)}" target="_blank" rel="noopener">기술분석 리포트 PDF 열기</a>`
    : "";
  box.innerHTML = (imgs || `<div class="empty">이 종목은 엔진 차트가 아직 없어요. (일봉 캔들은 위에 있어요)</div>`)
    + `<div class="note">엔진이 만든 원본 차트예요. 캔들·피보나치는 위쪽 내 차트를 보세요.</div>` + pdfLink;
}

function drawChart() {
  const cv = _chartEl("chartCanvas"); // 261220-1922A
  if (!cv || typeof cv.getContext !== "function") return;
  const box = cv.parentElement;
  const cssW = Math.max(280, Math.floor((box && box.clientWidth) || 320));
  const cssH = 230;
  const dpr = Math.min(3, (typeof window !== "undefined" && window && window.devicePixelRatio) || 1); // 261220-1922A
  cv.width = Math.floor(cssW * dpr);
  cv.height = Math.floor(cssH * dpr);
  if (cv.style) { cv.style.width = "100%"; cv.style.height = cssH + "px"; }
  const g = cv.getContext("2d");
  if (!g) return;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, cssW, cssH);

  const bars = ((_chart && Array.isArray(_chart.bars)) ? _chart.bars : []).filter((b) => b && typeof b === "object").slice(-90); // 261220-1922A
  if (!bars.length) {
    g.fillStyle = "#93a4bf"; g.font = "13px -apple-system,sans-serif"; g.textAlign = "center";
    g.fillText("일봉 데이터가 없어요", cssW / 2, cssH / 2);
    return;
  }
  const padL = 6, padR = 54, padT = 10, padB = 18;
  const w = cssW - padL - padR, h = cssH - padT - padB;
  const _hiVals = bars.map((b) => N(b.high, NaN)).filter((v) => Number.isFinite(v) && v > 0); /* 261220-2262A 깨진 고가·저가가 0으로 섞이지 않게 */
  const _loVals = bars.map((b) => N(b.low, NaN)).filter((v) => Number.isFinite(v) && v > 0);
  const hi = _hiVals.length ? Math.max(..._hiVals) : N(bars[bars.length - 1].close);
  const lo = _loVals.length ? Math.min(..._loVals) : N(bars[bars.length - 1].close);
  const span = (hi - lo) || 1;
  const y = (v) => padT + (hi - N(v)) / span * h;
  const step = w / bars.length;
  const bw = Math.max(1.5, step * 0.62);

  // 배경 격자
  g.strokeStyle = "rgba(36,49,73,.85)"; g.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const yy = padT + (h / 4) * i;
    g.beginPath(); g.moveTo(padL, yy); g.lineTo(padL + w, yy); g.stroke();
  }

  // 캔들
  bars.forEach((b, i) => {
    const x = padL + step * i + step / 2;
    const o = N(b.open), c = N(b.close), hh = N(b.high) > 0 ? N(b.high) : Math.max(o, c), ll = N(b.low) > 0 ? N(b.low) : Math.min(o, c); /* 261220-2262A */
    const up = c >= o;
    g.strokeStyle = up ? "#22c55e" : "#ef4444";
    g.fillStyle = g.strokeStyle;
    g.lineWidth = 1;
    g.beginPath(); g.moveTo(x, y(hh)); g.lineTo(x, y(ll)); g.stroke();
    const top = y(Math.max(o, c)), bot = y(Math.min(o, c));
    g.fillRect(x - bw / 2, top, bw, Math.max(1, bot - top));
  });

  // 정방향 피보나치 (구간 고점 → 저점)
  g.setLineDash([4, 4]);
  FIB_LEVELS.forEach((pct) => {
    const price = hi - span * pct / 100;
    const yy = y(price);
    g.strokeStyle = pct === 0 || pct === 100 ? "rgba(147,164,191,.55)" : "rgba(56,189,248,.35)";
    g.beginPath(); g.moveTo(padL, yy); g.lineTo(padL + w, yy); g.stroke();
    g.setLineDash([]);
    g.fillStyle = pct === 0 || pct === 100 ? "#93a4bf" : "#7dd3fc"; g.font = "10px -apple-system,sans-serif"; g.textAlign = "left";
    g.fillText(pct + "%", padL + 2, yy - 3);
    g.setLineDash([4, 4]);
  });
  g.setLineDash([]);
  // 오른쪽 가격 눈금
  g.fillStyle = "#93a4bf"; g.font = "10px -apple-system,sans-serif"; g.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const v = hi - span * (i / 4);
    g.fillText(Number(v) >= 1000 ? Math.round(v).toLocaleString("ko-KR") : v.toFixed(2), cssW - 4, padT + (h / 4) * i + 3);
  }
  // 마지막 종가선
  const lastY = y(N(bars[bars.length - 1].close));
  g.strokeStyle = "rgba(230,237,247,.5)"; g.beginPath(); g.moveTo(padL, lastY); g.lineTo(padL + w, lastY); g.stroke();
}

function renderChart() {
  const _s = (typeof INV !== "undefined" && INV && INV.S && typeof INV.S === "object") ? INV.S : null; // 261220-1922A
  const cur = (_s && typeof _s.chartTicker === "string" && _s.chartTicker) ? _s.chartTicker : "NVDA";
  const trustOn = (typeof isInvestDataTrust === "function") ? isInvestDataTrust() : true;
  const hideEngine = trustOn && window.CHART_TV_V1 !== 0;
  if (typeof window !== "undefined" && typeof window.renderWatchSummaryInto === "function") {
    const pair = CHART_SYMS.find(([s]) => s === cur);
    setTimeout(() => window.renderWatchSummaryInto("chartWatchSummary", cur, pair ? pair[1] : cur), 0);
  }
  return `
  <div class="card">
    <h2>차트 <span class="hint">일봉 · 피보나치</span>${trustOn ? `<button type="button" class="btn sm ghost" data-act="chartReloadAll" style="min-height:32px!important;height:32px;padding:0 9px;font-size:12px">새로고침</button>` : ""}</h2>
    <div class="row" style="margin-bottom:8px">
      ${CHART_SYMS.map(([s, n]) => `<button class="btn sm ${cur === s ? "" : "ghost"}" data-act="chartSym:${s}">${n}</button>`).join("")}
    </div>
    <div id="chartMeta"><div class="empty">불러오는 중이에요…</div></div>
    <div id="chartWatchSummary"></div>
  </div>
  <div class="card" style="padding:8px 8px 4px" id="chartLwcCard"> <!-- 261221-INV-LWC1 -->
    <div id="chartLwc"><div class="empty">차트 엔진을 준비하고 있어요…</div></div>
  </div>
  <div class="card" style="padding:8px 8px 4px" id="chartCanvasCard">
    <h2 style="margin:0 0 6px">간단 차트 <span class="hint">엔진을 못 쓸 때도 보여요</span></h2>
    <canvas id="chartCanvas" width="320" height="230"></canvas>
  </div>
  <div class="card"><h2>15분 레이더 근거</h2><div id="chartSignals"><div class="empty">불러오는 중이에요…</div></div></div>
  <div class="card" id="chartEngineCard"${hideEngine ? ' style="display:none"' : ""}><h2>엔진 차트 <span class="hint">기술분석 리포트</span></h2><div id="engineOut"><div class="empty">불러오는 중이에요…</div></div></div>`;
}

if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") Object.assign(ACT, { // 261220-1922A
  chartReloadAll: () => {
    if (_chart && typeof _chart === "object") { _chart.busy = false; }
    try { loadChart(); } catch (e) {}
    try { if (window.INV_CHART_LWC && typeof window.INV_CHART_LWC.mount === "function") window.INV_CHART_LWC.mount(); } catch (e) {}
    try { if (typeof window.dispatchEvent === "function" && typeof CustomEvent === "function") window.dispatchEvent(new CustomEvent("invest:chart-reload")); } catch (e) {}
  },
  chartSym: (btn) => {
    if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
    const sym = btn.dataset.act.split(":")[1];
    if (!CHART_SYMS.some(([s]) => s === sym)) return;
    if (typeof INV !== "undefined" && INV && typeof INV.set === "function") INV.set("chartTicker", sym);
    if (_chart && typeof _chart === "object") { _chart.bars = []; _chart.arts = null; }
    if (typeof render === "function") render();
    // 261221-INV-LWC1: 화면이 다시 그려져 차트 자리가 새로 생겼으니 엔진 차트를 다시 붙인다.
    try { if (window.INV_CHART_LWC && typeof window.INV_CHART_LWC.mount === "function") window.INV_CHART_LWC.mount(); } catch (e) { /* noop */ }
  }
});
if (typeof window !== "undefined" && window && typeof window.addEventListener === "function") window.addEventListener("resize", () => { if (typeof INV !== "undefined" && INV && INV.S && INV.S.tab === "chart") drawChart(); }); // 261220-1922A
/* 261220-1922A */
