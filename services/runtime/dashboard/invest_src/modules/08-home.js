/* ===== 08-home.js — 홈: 6종목 신호등 · 1분 브리프 · 오늘의 V4/VR5 행동표 ===== */
/* 새 API는 만들지 않는다. 대시보드 8082의 기존 API만 읽는다.
   /api/investment/radar  /api/investment/infinite-calc  /api/investment/vr-calc  /api/briefing/today */
const HOME_SYMS = ["NVDA", "TSLA", "GOOGL", "BTC-USD", "005380.KS", "005930.KS", "TQQQ"];
const PILLAR_NAMES = {
  "005380.KS": "현대차",
  "005930.KS": "삼성전자",
  "BTC-USD": "비트코인",
  "GOOGL": "구글",
  "NVDA": "엔비디아",
  "TQQQ": "TQQQ",
  "TSLA": "테슬라"
};
const PILLAR_ORDER = ["TSLA", "NVDA", "GOOGL", "TQQQ", "BTC-USD", "005380.KS", "005930.KS"];
let _homeCache = { ts: 0, radar: null, calc: null, vr: null, brief: null, macro: null, shadow: null, pillars: null, err: "" };
let _homeBusy = false;
let _watchSel = { sym: "", name: "" };
const _watchLookupCache = {};

function _watchBadgeHtml(badge) {
  const b = badge && typeof badge === "object" ? badge : {};
  const tone = (b.tone === "ok" || b.tone === "warn") ? b.tone : "muted";
  const lbl = esc(b.label || "데이터 미확인");
  const asOf = esc(b.as_of || "미확인");
  return `<span class="safety-badge ${tone}">${lbl} · 기준 ${asOf}</span>`;
}

function _watchSummaryMarkup(sym, name, data, loading) {
  const title = esc(name || sym || "종목");
  const code = esc(sym || "");
  if (loading) {
    return `<div class="watch-summary-box"><div class="watch-summary-head"><b>${title} (${code}) 3줄 요약</b><span class="safety-badge muted">불러오는 중…</span></div><div class="note" style="margin:0">교재·카페 수집분을 확인하고 있어요.</div></div>`;
  }
  if (!data || !data.ok) {
    const err = esc((data && data.error) || "요약을 불러오지 못했어요");
    return `<div class="watch-summary-box"><div class="watch-summary-head"><b>${title} (${code}) 3줄 요약</b><span class="safety-badge muted">데이터 미확인</span></div><div class="note" style="margin:0">${err}</div></div>`;
  }
  const lines = Array.isArray(data.summary_3lines) && data.summary_3lines.length
    ? data.summary_3lines.slice(0, 3)
    : ["교재(차분남·자산제곱·지텐): 미확인", "카페 수집글: 미확인", "판정: 미확인 · 읽기 전용"];
  return `<div class="watch-summary-box">
    <div class="watch-summary-head">
      <b>${title}${code && code !== title ? " (" + code + ")" : ""} 핵심 3줄 요약</b>
      ${_watchBadgeHtml(data.safety_badge)}
    </div>
    <ol class="watch-3lines">${lines.map((ln) => `<li>${esc(ln)}</li>`).join("")}</ol>
    <div class="watch-summary-foot">
      <span>출처: 차분남·자산제곱·지텐 + 카페 수집분 (READ_ONLY)</span>
      <button type="button" class="btn sm ghost" data-act="watchGoChart:${code}" style="min-height:30px!important;height:30px;padding:0 8px;font-size:11px">차트 보기</button>
    </div>
  </div>`;
}

function _bindHomeActs(root) {
  if (!root || typeof actOf !== "function") return;
  root.querySelectorAll("[data-act]").forEach((b) => {
    b.onclick = () => {
      const fn = actOf(b.dataset.act || "");
      if (typeof fn === "function") fn(b);
    };
  });
}

async function renderWatchSummaryInto(targetId, sym, name) {
  const box = el(targetId);
  if (!box || !sym) return;
  const key = String(sym).trim().toUpperCase();
  if (_watchLookupCache[key]) {
    box.innerHTML = _watchSummaryMarkup(key, name, _watchLookupCache[key], false);
    _bindHomeActs(box);
    return;
  }
  box.innerHTML = _watchSummaryMarkup(key, name, null, true);
  const res = await fetchJSON("/api/investment/tg39-lookup?ticker=" + encodeURIComponent(key));
  if (res && res.ok) _watchLookupCache[key] = res;
  const curBox = el(targetId);
  if (curBox) {
    curBox.innerHTML = _watchSummaryMarkup(key, name, res, false);
    _bindHomeActs(curBox);
  }
}
if (typeof window !== "undefined") window.renderWatchSummaryInto = renderWatchSummaryInto;

function homeMoney(sym, v) {
  const n = N(v);
  if (!Number.isFinite(n) || n <= 0) return "—";
  if (String(sym == null ? "" : sym).trim().toUpperCase().endsWith(".KS")) return Math.round(n).toLocaleString("ko-KR") + "원"; /* 261221-1155A 공백·소문자 .ks도 원화 표시, 판단 생성 아님 */
  return "$" + n.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/* 신호등: RSI 과매도/과열과 레이더 신호 문구로만 판정한다(투자 권유 아님). */
function homeSignal(it) {
  const rsi = N(it && it.rsi, NaN); /* 261221-1505A 신호 목록이 배열이 아니어도 홈 신호등 유지, 판단 생성 아님 */
  const sig = (it && Array.isArray(it.signals) ? it.signals.filter((s) => typeof s === "string") : (it && typeof it.signals === "string" ? [it.signals] : [])).join(" ");
  if ((Number.isFinite(rsi) && rsi <= 30) || /과매도/.test(sig)) return { cls: "b", txt: "매수 검토" };
  if ((Number.isFinite(rsi) && rsi >= 70) || /과열/.test(sig)) return { cls: "s", txt: "과열 주의" };
  return { cls: "h", txt: "관망" };
}

async function loadHome() {
  if (_homeBusy) return;
  _homeBusy = true;
  const out = el("homeOut");
  if (out && !_homeCache.ts) out.innerHTML = `<div class="empty">6종목 신호를 모으는 중이에요…</div>`;
  const c = INV.S.calc;
  const v = INV.S.vr;
  const cq = new URLSearchParams({
    ver: "V4.0", ticker: String(c.ticker || "TQQQ").toUpperCase(),
    capital: String(N(c.capital, 4000)), split: String(Math.max(1, Math.round(N(c.split, 40)))),
    qty: String(Math.max(0, Math.round(N(c.qty)))), invested: String(Math.max(0, N(c.invested))),
    price: String(Math.max(0, N(c.price))), avg_price: String(Math.max(0, N(c.avgOverride)))
  });
  const vq = new URLSearchParams({
    ticker: String(v.ticker || "TQQQ").toUpperCase(), v: String(N(v.v, 9000)), pool: String(N(v.pool, 1000)),
    g: String(N(v.g, 10)), deposit: String(N(v.deposit)), band: String(N(v.band, 15)),
    pool_limit: String(N(v.poolLimit, 50)), shares: String(N(v.shares)), price: String(N(v.price)),
    current_value: String(N(v.curValue))
  });
  const [radar, calc, vr, brief, macro, shadow, pillars] = await Promise.all([
    fetchJSON("/api/investment/radar"),
    fetchJSON("/api/investment/infinite-calc?" + cq.toString()),
    fetchJSON("/api/investment/vr-calc?" + vq.toString()),
    fetchJSON("/api/briefing/today"),
    fetchJSON("/api/investment/macro"),
    fetchJSON("/static/shared/invest_shadow_summary.json").catch(() => null),
    fetchJSON("/api/investment/pillars").catch(() => null)
  ]);
  _homeCache = { ts: Date.now(), radar, calc, vr, brief, macro, shadow, pillars, err: "" };
  _homeBusy = false;
  paintHome();
}

function homeBriefLines() {
  const b = _homeCache.brief;
  const sum = (b && b.briefing && (b.briefing.summary || "")) || "";
  if (!sum) return [];
  const lines = sum.split("\n").map((s) => s.trim()).filter(Boolean);
  const at = lines.findIndex((s) => /📈|투자/.test(s));
  const pick = at >= 0 ? lines.slice(at, at + 7) : lines.slice(0, 6);
  /* 긴 원문 링크는 화면을 밀어내므로 지운다(브리프 본문만 남긴다). */
  return pick.map((s) => s
    .replace(/^[•\-\s]+/, "")
    .replace(/\(원문\(?[^)]*\)?\)?/g, "")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/\s{2,}/g, " ")
    .trim())
    .filter(Boolean);
}

/* AX07 상단 요약 띠: S&P·나스닥 낙폭·코스피·환율·VIX·공포탐욕 6개.
   값은 /api/investment/macro 기존 자료만 읽고, 없으면 미확인으로 둔다(매매 판단 아님). */
function homeStripHtml(macro) {
  const risk = (macro && macro.risk && macro.risk.items) || {};
  const fx = (macro && macro.fx && macro.fx.live) || {};
  const kospi = (macro && macro.kr_market && macro.kr_market.items && macro.kr_market.items.kospi) || {};
  const sp = risk.sp500 || {}, nas = risk.nasdaq || {}, vix = risk.vix || {}, fng = risk.fear_greed || {};
  const pct = (v) => Number.isFinite(N(v, NaN)) ? (N(v) > 0 ? "+" : "") + N(v).toFixed(2) + "%" : "미확인";
  const num = (v, d) => Number.isFinite(N(v, NaN)) ? N(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) : "미확인";
  const cls = (v) => Number.isFinite(N(v, NaN)) ? (N(v) >= 0 ? "buy" : "sell") : "";
  const chip = (label, val, sub, subCls, date) => `<button data-tab="chart" style="text-align:left;background:var(--inp-bg);border:1px solid var(--line);border-radius:11px;padding:9px 10px;color:inherit;font:inherit;cursor:pointer;min-width:0">
      <small style="display:block;font-size:11px;color:var(--dim);font-weight:600">${label}</small>
      <b style="display:block;font-size:15px;font-weight:800;margin-top:2px;white-space:nowrap">${val}</b>
      <span class="${subCls}" style="display:block;font-size:11px;margin-top:1px;white-space:nowrap">${sub}</span>
      <span style="display:block;font-size:10px;color:var(--dim);margin-top:1px;white-space:nowrap">${esc(date || "기준일 미확인")}</span>
    </button>`;
  const chips = [
    chip("S&P 500", num(sp.value, 0), pct(sp.change_pct), cls(sp.change_pct), sp.date),
    chip("나스닥 낙폭", pct(nas.drawdown_pct), num(nas.value, 0), cls(nas.drawdown_pct), nas.date),
    chip("코스피", num(kospi.value, 0), pct(kospi.change_pct), cls(kospi.change_pct), kospi.date),
    chip("환율 USD/KRW", num(fx.rate, 1) + (Number.isFinite(N(fx.rate, NaN)) ? "원" : ""), pct(fx.change_pct), cls(fx.change_pct), fx.date),
    chip("VIX", num(vix.value, 2), esc(vix.level_ko || "—"), "", vix.date),
    chip("공포탐욕", Number.isFinite(N(fng.value, NaN)) ? String(Math.round(N(fng.value))) : "미확인", esc(fng.label_ko || fng.label || "—"), "", fng.date)
  ].join("");
  return `<div class="card"><h2>시장 요약 <span class="hint">누르면 차트 탭으로</span></h2>
  <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px">${chips}</div>
  <div class="note">나스닥 낙폭은 1년 고점 대비예요. 출처 Yahoo Finance·Alternative.me·Frankfurter(ECB), 값마다 기준일을 적었고 없는 값은 미확인으로 뒀어요. 매매 판단이 아니에요.</div></div>`;
}

function _slimFmtDt(raw) {
  const s = String(raw || "").trim();
  const m = s.match(/(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2}))?/);
  if (!m) return "미확인";
  return m[4] ? `${m[2]}/${m[3]} ${m[4]}:${m[5]}` : `${m[2]}/${m[3]}`;
}

function _slimIsStale(it, radarTs) {
  if (it && it.is_stale === true) return true;
  const sym = String((it && it.sym) || "").toUpperCase();
  const isCrypto = sym.includes("BTC") || sym.includes("ETH") || sym.endsWith("-USD");
  const maxHrs = isCrypto ? 24 : 96;
  const ref = (it && (it.ts || it.last_date || it.date)) || radarTs || "";
  if (!ref) return false;
  const t = Date.parse(String(ref).replace(" ", "T"));
  if (!Number.isFinite(t)) return false;
  return (Date.now() - t) / 3600000 > maxHrs;
}

function _slimShadowLine(shadow) {
  if (!shadow || typeof shadow !== "object") {
    return "신호 성적표(가상 복기·읽기전용): 집계 대기 (표본 수집 중)";
  }
  const g = Number(shadow.graded || 0);
  if (g > 0) {
    const p = (k, label) => shadow[k] ? `${label} ${shadow[k].n}건(적중 ${shadow[k].win_rate}%)` : `${label} 대기`;
    return `신호 성적표(가상 복기·읽기전용): ${p("3d", "3일")} · ${p("7d", "7일")} · ${p("30d", "30일")}`;
  }
  const rows = Number(shadow.rows || 0);
  return rows > 0
    ? `신호 성적표(가상 복기·읽기전용): 집계 대기 (표본 ${rows}건 수집 · 평가 대기)`
    : "신호 성적표(가상 복기·읽기전용): 집계 대기 (표본 0건)";
}

function paintSlimHome() {
  const out = el("homeOut");
  if (!out) return;
  const { radar, calc, vr, shadow } = _homeCache;
  const items = (radar && radar.ok && Array.isArray(radar.items)) ? radar.items : [];
  const picked = items.filter((it) => HOME_SYMS.includes(String(it.sym || "").toUpperCase()) || HOME_SYMS.length === 0);
  if (picked.length && (!_watchSel.sym || !picked.some((it) => String(it.sym || "").toUpperCase() === _watchSel.sym))) {
    _watchSel = { sym: String(picked[0].sym || "").toUpperCase(), name: String(picked[0].name || picked[0].sym || "") };
  }
  const watchNames = [];
  const warnNames = [];
  const cardsHtml = picked.map((it) => {
    const sig = homeSignal(it);
    const stale = _slimIsStale(it, radar && radar.ts);
    const nm = String(it.name || it.sym || "");
    const symUp = String(it.sym || "").toUpperCase();
    const isSel = _watchSel.sym === symUp;
    if (!stale && sig.cls === "b") watchNames.push(nm);
    if (stale || sig.cls === "s") warnNames.push(nm + (stale ? "(오래된 가격)" : "(과열)"));
    const plainSig = stale ? "가격 확인 필요" : (sig.cls === "b" ? "지켜보기" : sig.cls === "s" ? "과열 주의" : "관망");
    const badgeCls = stale ? "h" : sig.cls;
    return `<button type="button" class="slim-stock-item${isSel ? " on" : ""}" data-act="watchPick:${esc(symUp)}">
      <div class="slim-stock-top"><span>${esc(nm)}</span><span class="slim-stock-px">${homeMoney(it.sym, it.price)}</span></div>
      <div class="slim-stock-badges">
        <span class="pill ${badgeCls}">${plainSig}</span>
        ${stale ? `<span class="pill stale">오래된 가격</span>` : ""}
      </div>
    </button>`;
  }).join("");

  const vrCur = Number(vr && vr.current_value);
  const vrMissing = !vr || !vr.ok || !Number.isFinite(vrCur) || vrCur <= 0;
  if (vrMissing) warnNames.push("VR(값 입력 필요)");

  const visGauges = picked.map((it) => {
    const sig = homeSignal(it);
    const rsi = N(it.rsi, NaN);
    const score = Number.isFinite(rsi) ? Math.max(0, Math.min(100, Math.round(rsi))) : 0;
    const col = sig.cls === "b" ? "#16a34a" : sig.cls === "s" ? "#ef4444" : "#94a3b8";
    const ic = sig.cls === "b" ? "▲" : sig.cls === "s" ? "⚠" : "•";
    return `<span class="vis-chip" style="display:inline-flex;align-items:center;gap:5px;font-size:11.5px;font-weight:700;padding:4px 8px;border:1px solid var(--line,#d1d5db);border-radius:10px;background:var(--inp-bg,#fff)"><span style="color:${col}">${ic}</span><span>${esc(it.name || it.sym)}</span><b>${score}</b><svg width="54" height="7" viewBox="0 0 54 7" role="img" aria-label="${esc(it.name || it.sym)} 신호 ${score}" style="vertical-align:middle"><rect width="54" height="7" rx="3.5" fill="#e5e7eb"/><rect width="${Math.round(54 * score / 100)}" height="7" rx="3.5" fill="${col}"/></svg></span>`;
  }).join("");

  const summaryCard = `<div class="card" id="homeSummaryCard">
    <h2><svg width="14" height="14" viewBox="0 0 16 16" role="img" aria-label="요약" style="vertical-align:-2px;margin-right:4px"><circle cx="8" cy="8" r="7" fill="#0ea5e9"/><path d="M4.5 8.2l2.3 2.3 4.4-4.6" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>오늘 10초 요약 <span class="hint"><button type="button" class="btn sm ghost" data-act="homeReload" style="min-height:32px!important;height:32px;padding:0 8px;font-size:11.5px">새로고침</button></span></h2>
    ${visGauges ? `<div class="vis-gauge-row" style="display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 2px">${visGauges}</div>` : ""}
    <div style="display:flex;align-items:center;gap:6px;margin:2px 0 0;font-size:11px;color:var(--dim,#475569)"><svg width="120" height="8" viewBox="0 0 120 8" role="img" aria-label="볼 종목 ${watchNames.length} · 조심 ${warnNames.length}" style="flex:0 0 auto"><rect width="120" height="8" rx="4" fill="#e5e7eb"/><rect width="${Math.min(120, 120 * watchNames.length / Math.max(1, picked.length))}" height="8" rx="4" fill="#16a34a"/></svg><span>볼 종목 ${watchNames.length} · 조심 ${warnNames.length}</span><svg width="120" height="8" viewBox="0 0 120 8" role="img" aria-label="조심 종목 ${warnNames.length}" style="flex:0 0 auto"><rect width="120" height="8" rx="4" fill="#e5e7eb"/><rect width="${Math.min(120, 120 * warnNames.length / Math.max(1, picked.length))}" height="8" rx="4" fill="#ef4444"/></svg></div>
    <ul class="slim-summary-list">
      <li><span>볼 종목</span><b>${esc(watchNames.length ? watchNames.join(" · ") : "오늘은 관망 위주")}</b></li>
      <li><span>조심할 종목</span><b>${esc(warnNames.length ? warnNames.join(" · ") : "특이 위험 없음")}</b></li>
      <li><span>기준 날짜</span><b>${esc(_slimFmtDt(radar && radar.ts))}</b></li>
    </ul>
    <div class="slim-shadow-line">${esc(_slimShadowLine(shadow))}</div>
  </div>`;

  const stocksCard = `<div class="card" id="homeStocksCard">
    <h2><svg width="14" height="14" viewBox="0 0 16 16" role="img" aria-label="종목" style="vertical-align:-2px;margin-right:4px"><rect x="2" y="8" width="3" height="6" rx="1" fill="#16a34a"/><rect x="6.5" y="5" width="3" height="9" rx="1" fill="#f59e0b"/><rect x="11" y="2.5" width="3" height="11.5" rx="1" fill="#ef4444"/></svg>핵심 종목 쉬운 말 <span class="hint">누르면 3줄 요약 · 읽기 전용</span></h2>
    ${cardsHtml ? `<div class="slim-stock-grid">${cardsHtml}</div><div id="watchSummaryBox"></div>` : `<div class="empty">시세를 못 불러왔어요</div>`}
  </div>`;

  let v4Txt = "계산 대기";
  if (calc && calc.ok) {
    const bo = (calc.buy_orders || [])[0];
    const so = (calc.sell_orders || [])[0];
    const ord = bo ? `${esc(bo.label)} ${usdPrice(bo.price)}×${bo.qty}주` : (so ? `${esc(so.label)} ${usdPrice(so.price)}` : "오늘 주문 없음");
    v4Txt = `${esc(calc.ticker)} · ${N(calc.T).toFixed(1)}회차(${esc(calc.phase)}) · ${ord}`;
  }
  let vrBadge = `<span class="pill w">값 입력 필요</span>`;
  let vrMsg = "보유 수량 또는 평가금 입력 필요 (0.00 차단)";
  if (!vrMissing) {
    const act = String(vr.action || "HOLD").trim().toUpperCase();
    const actKo = act === "BUY" ? "매수" : act === "SELL" ? "매도" : "관망";
    const cls = act === "BUY" ? "b" : act === "SELL" ? "s" : "h";
    vrBadge = `<span class="pill ${cls}">${actKo}</span>`;
    vrMsg = act === "HOLD" ? "밴드 안 · 대기" : `${usd(vr.trade_value)} · ${esc(vr.reason || "")}`;
  }

  const actionCard = `<div class="card" id="homeActionCard">
    <h2>오늘의 실행 체크 <span class="hint"><button type="button" class="btn sm ghost" data-tab="strategy" style="min-height:32px!important;height:32px;padding:0 8px;font-size:11.5px">전략 탭</button></span></h2>
    <ul class="slim-summary-list">
      <li><span>무한매수</span><b>${v4Txt}</b></li>
      <li><span>VR 5.0</span><b>${vrBadge} <span style="font-weight:500;font-size:12px">${esc(vrMsg)}</span></b></li>
    </ul>
  </div>`;

  out.innerHTML = summaryCard + stocksCard + actionCard;
  _bindHomeActs(out);
  if (_watchSel.sym) renderWatchSummaryInto("watchSummaryBox", _watchSel.sym, _watchSel.name);
}

function _v2PillarStatus(p) {
  if (!p || typeof p !== "object") return { tone: "muted", label: "미확인", hint: "데이터 대기" };
  const goj = N(p.gojiro, 0);
  const ich = N(p.ichimoku, 0);
  const rsi = N(p.rsi_14, 50);
  const macd = N(p.macd_hist, 0);
  if (rsi >= 70) return { tone: "rose", label: "과열 주의", hint: "단기 과열 구간" };
  if (goj >= 30 && ich >= 50 && macd > 0) return { tone: "teal", label: "상승 유지", hint: "추세 지표 양호" };
  if (macd > 0 || goj > 0 || ich > 0) return { tone: "amber", label: "단기 반등", hint: "혼조·관찰 구간" };
  return { tone: "muted", label: "관망", hint: "추세 약세 구간" };
}

function _v2OpenPillarSheet(sym) {
  const pillars = _homeCache.pillars && _homeCache.pillars.symbols ? _homeCache.pillars.symbols : {};
  const p = pillars[sym] || null;
  const nm = PILLAR_NAMES[sym] || sym;
  const st = _v2PillarStatus(p);
  const asOf = (p && p.date) || (_homeCache.pillars && _homeCache.pillars.as_of) || "미확인";
  const fmtN = (v, d) => Number.isFinite(N(v, NaN)) ? N(v).toFixed(d) : "미확인";
  const bodyHtml = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
      <div><div style="font-size:20px;font-weight:800;font-variant-numeric:tabular-nums">${p ? homeMoney(sym, p.close) : "미확인"}</div><div style="font-size:12px;color:var(--dim)">기준일 ${esc(asOf)} · ${esc(st.hint)}</div></div>
      <span class="inv-v2-pill ${st.tone}">${esc(st.label)}</span>
    </div>
    <div class="inv-v2-metrics">
      <div class="inv-v2-m"><small>고지로</small><b>${p ? fmtN(p.gojiro, 0) : "미확인"}</b></div>
      <div class="inv-v2-m"><small>볼린저 %B</small><b>${p ? fmtN(p.bb_pct_b, 1) + "%" : "미확인"}</b></div>
      <div class="inv-v2-m"><small>MACD 히스토그램</small><b>${p ? (N(p.macd_hist) >= 0 ? "+" : "") + fmtN(p.macd_hist, 3) : "미확인"}</b></div>
      <div class="inv-v2-m"><small>RSI (14)</small><b>${p ? fmtN(p.rsi_14, 1) : "미확인"}</b></div>
      <div class="inv-v2-m"><small>일목균형표</small><b>${p ? fmtN(p.ichimoku, 0) : "미확인"}</b></div>
      <div class="inv-v2-m"><small>모드</small><b>READ_ONLY</b></div>
    </div>
    <div id="bsWatchSummary"></div>
    <div style="display:flex;gap:8px">
      <button type="button" class="btn" style="flex:1" data-act="bsGoChart:${esc(sym)}">종목 차트 보기</button>
    </div>
  `;
  if (typeof openBottomSheet === "function") {
    openBottomSheet(`${nm} (${sym})`, bodyHtml, (box) => {
      box.querySelectorAll("[data-act]").forEach((b) => {
        b.onclick = () => {
          const fn = actOf(b.dataset.act || "");
          if (typeof fn === "function") fn(b);
        };
      });
      renderWatchSummaryInto("bsWatchSummary", sym, nm);
    });
  }
}

function paintV2Home() {
  const out = el("homeOut");
  if (!out) return;
  const { pillars, calc, vr } = _homeCache;
  const symsMap = (pillars && pillars.symbols && typeof pillars.symbols === "object") ? pillars.symbols : {};
  const keys = PILLAR_ORDER.filter((k) => symsMap[k]).concat(Object.keys(symsMap).filter((k) => !PILLAR_ORDER.includes(k)));
  let cntTeal = 0, cntAmber = 0, cntRose = 0, cntMuted = 0;
  const rowsHtml = keys.map((sym) => {
    const p = symsMap[sym];
    const nm = PILLAR_NAMES[sym] || sym;
    const st = _v2PillarStatus(p);
    if (st.tone === "teal") cntTeal++;
    else if (st.tone === "amber") cntAmber++;
    else if (st.tone === "rose") cntRose++;
    else cntMuted++;
    const px = p ? homeMoney(sym, p.close) : "—";
    const rsiTxt = (p && Number.isFinite(N(p.rsi_14, NaN))) ? "RSI " + N(p.rsi_14).toFixed(1) : "RSI —";
    return `<button type="button" class="inv-v2-row" data-act="v2Pick:${esc(sym)}">
      <div class="inv-v2-row-l">
        <span class="inv-v2-row-nm">${esc(nm)} <span style="font-weight:500;color:var(--dim);font-size:12px">${esc(sym)}</span></span>
        <span class="inv-v2-row-sub">${esc(st.hint)} · ${esc(rsiTxt)}</span>
      </div>
      <div class="inv-v2-row-r">
        <span class="inv-v2-px">${esc(px)}</span>
        <span class="inv-v2-pill ${st.tone}">${esc(st.label)}</span>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" style="color:var(--dim)" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>
      </div>
    </button>`;
  }).join("");

  const asOf = (pillars && pillars.as_of) ? pillars.as_of : "미확인";
  let headline = "핵심 종목 데이터를 불러오는 중이에요.";
  if (keys.length) {
    if (cntRose > 0) headline = `${keys.length}종목 중 ${cntTeal}개 상승 유지, ${cntRose}개 과열 주의 구간이에요.`;
    else if (cntTeal > 0) headline = `${keys.length}종목 중 ${cntTeal}개 상승 유지, ${cntAmber}개 단기 반등 흐름이에요.`;
    else headline = `${keys.length}종목 모두 관망 또는 단기 반등 구간이에요.`;
  }

  const heroCard = `<section class="card inv-v2-hero" id="plain-4pillar-card">
    <div class="inv-v2-kicker">
      <span>오늘 10초 요약 · ${keys.length}종목 (${esc(asOf)})</span>
      <button type="button" class="btn sm ghost" data-act="homeReload" aria-label="새로고침"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg> 새로고침</button>
    </div>
    <p class="inv-v2-headline">${esc(headline)}</p>
    <div class="inv-v2-counts">
      <span class="inv-v2-pill teal">상승 유지 ${cntTeal}</span>
      <span class="inv-v2-pill amber">단기 반등 ${cntAmber}</span>
      <span class="inv-v2-pill rose">과열 주의 ${cntRose}</span>
      <span class="inv-v2-pill muted">관망 ${cntMuted}</span>
    </div>
    <div class="inv-v2-list">${rowsHtml || '<div class="empty">7종목 실데이터를 불러오지 못했어요.</div>'}</div>
    <div class="note" style="margin-top:4px">종목을 누르면 5대 지표와 3줄 요약을 바텀시트로 볼 수 있어요. 읽기 전용이며 주문 기능은 없어요.</div>
  </section>`;

  let v4Summary = "계산 대기";
  if (calc && calc.ok) {
    v4Summary = `${esc(calc.ticker)} · ${N(calc.T).toFixed(1)}회차 (${esc(calc.phase)})`;
  }
  const vrCur = Number(vr && vr.current_value);
  const vrSummary = (!vr || !vr.ok || !Number.isFinite(vrCur) || vrCur <= 0)
    ? "VR 값 입력 필요"
    : `VR ${vr.action === "BUY" ? "매수 구간" : vr.action === "SELL" ? "매도 구간" : "밴드 안 대기"}`;

  const actionCard = `<button type="button" class="inv-v2-actrow" data-act="v2GoCalc">
    <div class="inv-v2-row-l">
      <span class="inv-v2-row-nm">오늘의 계산기 · ${v4Summary}</span>
      <span class="inv-v2-row-sub">${esc(vrSummary)} · 눌러서 계산기 열기</span>
    </div>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" style="color:var(--dim);flex-shrink:0" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>
  </button>`;

  out.innerHTML = heroCard + actionCard;
  _bindHomeActs(out);
}

function paintHome() {
  if (typeof isInvestUiV2 === "function" && isInvestUiV2()) { paintV2Home(); return; }
  if (typeof isInvestUiSlim === "function" && isInvestUiSlim()) { paintSlimHome(); return; }
  const out = el("homeOut");
  if (!out) return;
  const { radar, calc, vr, brief, macro } = _homeCache;

  // 1) 6종목 신호등
  let rows = "";
  const items = (radar && radar.ok && Array.isArray(radar.items)) ? radar.items : [];
  if (items.length) {
    rows = items.filter((it) => HOME_SYMS.includes(String(it.sym || "").toUpperCase()) || HOME_SYMS.length === 0)
      .map((it) => {
        const sig = homeSignal(it);
        const up = ((typeof it.trend==="string")?it.trend.trim().toUpperCase():"") === "UP"; /* 261221-0010A 공백·소문자 추세값도 제 방향으로, 판단 생성 아님 */
        const symUp = String(it.sym || "").toUpperCase();
        return `<tr data-act="watchPick:${esc(symUp)}" style="cursor:pointer">
          <td>${esc(it.name || it.sym)}<span class="tag">${esc(it.sym)}</span></td>
          <td>${homeMoney(it.sym, it.price)} <span class="${up ? "buy" : "sell"}" style="font-size:11px">${up ? "▲" : "▼"}</span></td>
          <td class="${N(it.rsi) >= 70 ? "sell" : N(it.rsi) <= 30 ? "buy" : ""}">${Number.isFinite(N(it.rsi, NaN)) ? N(it.rsi).toFixed(1) : "—"}</td>
          <td><span class="pill ${sig.cls}">${sig.txt}</span></td>
        </tr>`;
      }).join("");
  }
  const radarHtml = rows
    ? `<div class="scroll"><table><tr><th>종목</th><th>가격</th><th>RSI</th><th>신호</th></tr>${rows}</table></div>
       <div id="watchSummaryBox"></div>
       <div class="note">기준 ${esc((radar && radar.ts) || "—")} · 종목을 누르면 3줄 요약과 안전배지를 보여줘요. 주문 전 증권사에서 확인하세요.</div>`
    : `<div class="empty">시세를 못 불러왔어요${radar && radar.error ? " (" + esc(radar.error) + ")" : ""}</div>`;

  // 2) 1분 브리프
  const bl = homeBriefLines();
  const briefHtml = bl.length
    ? `<div class="note" style="white-space:pre-wrap;line-height:1.65">${esc(bl.join("\n"))}</div>
       <div class="note" style="opacity:.7">출처: 모닝 브리프 ${esc((brief && brief.briefing && brief.briefing.created_at) || "—")}</div>`
    : `<div class="empty">브리프가 아직 없어요.</div>`;

  // 3) 오늘의 V4 / VR5 행동표
  let v4 = `<div class="empty">V4 계산을 못 불러왔어요${calc && calc.error ? " (" + esc(calc.error) + ")" : ""}</div>`;
  if (calc && calc.ok) {
    const bo = (calc.buy_orders || [])[0];
    const so = (calc.sell_orders || [])[0];
    const order = bo ? `${esc(bo.label)} · ${usdPrice(bo.price)} × ${bo.qty}주` : (so ? `${esc(so.label)} · ${usdPrice(so.price)} 매도` : "오늘 낼 주문 없음");
    v4 = `<div class="kpi">
      <div><small>진행 T</small><b>${N(calc.T).toFixed(1)} (${N(calc.progress_pct).toFixed(0)}%)</b></div>
      <div><small>구간</small><b><span class="pill ${(typeof calc.phase==="string"&&calc.phase.trim()==="전반전"/*261221-0205A 구간 공백 있어도 전반전 색, 판단 아님*/)?"b":"h"}">${esc(calc.phase)}</span></b></div>
      <div><small>1회 매수금</small><b>${usd(calc.one_buy)}</b></div>
      <div><small>별% / 별지점</small><b>${N(calc.star_pct) >= 0 ? "+" : ""}${N(calc.star_pct).toFixed(2)}% ${N(calc.star_price) > 0 ? "(" + usdPrice(calc.star_price) + ")" : ""}</b></div>
    </div>
    <div class="note"><b>${esc(calc.ticker)}</b> 오늘 주문 → ${order}</div>`;
  }
  let vr5 = `<div class="empty">VR 5.0 계산을 못 불러왔어요${vr && vr.error ? " (" + esc(vr.error) + ")" : ""}</div>`;
  if (vr && vr.ok) {
    const act = String(vr.action || "HOLD").trim().toUpperCase();
    const actKo = act === "BUY" ? "매수" : act === "SELL" ? "매도" : "관망";
    const cls = act === "BUY" ? "b" : act === "SELL" ? "s" : "h";
    vr5 = `<div class="kpi">
      <div><small>오늘 행동</small><b><span class="pill ${cls}">${actKo}</span></b></div>
      <div><small>주문 금액</small><b>${usd(vr.trade_value)}</b></div>
      <div><small>밴드 상단</small><b>${usdPrice(vr.upper)}</b></div>
      <div><small>밴드 하단</small><b>${usdPrice(vr.lower)}</b></div>
    </div>
    <div class="note">${esc(vr.reason || "")}</div>`;
  }

  out.innerHTML = `
  ${homeStripHtml(macro)}
  <div class="card"><h2>6종목 신호등 <span class="hint">15분 레이더</span></h2>${radarHtml}</div>
  <div class="card"><h2>1분 브리프</h2>${briefHtml}</div>
  <div class="card"><h2>오늘의 V4 행동표 <span class="hint">무한매수</span></h2>${v4}</div>
  ${typeof orderAlertCardHtml === "function" ? orderAlertCardHtml(calc) : ""}
  <div class="card"><h2>오늘의 VR 5.0 행동표 <span class="hint">밴드 리밸런싱</span></h2>${vr5}</div>
  <div class="note">값은 대시보드 기존 API에서 그대로 읽었어요. 새로고침하면 최신으로 다시 불러와요.</div>`;
  _bindHomeActs(out);
  if (_watchSel.sym) renderWatchSummaryInto("watchSummaryBox", _watchSel.sym, _watchSel.name);
}

function renderHome() {
  if (typeof isInvestUiV2 === "function" && isInvestUiV2()) {
    return `<div id="homeOut"><div class="card"><div class="empty">7종목 실데이터를 불러오는 중이에요…</div></div></div>`;
  }
  if (typeof isInvestUiSlim === "function" && isInvestUiSlim()) {
    return `<div id="homeOut"><div class="empty">불러오는 중이에요…</div></div>`;
  }
  return `
  <div class="card">
    <h2>홈 <span class="hint">6종목 10초 요약</span></h2>
    <div class="row">
      <button class="btn sm" data-act="homeReload">새로고침</button>
      <button class="btn sm ghost" data-tab="chart">차트 보기</button>
    </div>
    <div class="note">시세·신호·브리프·오늘 주문을 한 화면에 모았어요.</div>
  </div>
  <div id="homeOut"><div class="empty">불러오는 중이에요…</div></div>`;
}

Object.assign(ACT, {
  homeReload: () => { _homeCache.ts = 0; _homeBusy = false; loadHome(); },
  watchPick: (btn) => {
    if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
    const sym = btn.dataset.act.split(":")[1];
    if (!sym) return;
    const items = (_homeCache.radar && Array.isArray(_homeCache.radar.items)) ? _homeCache.radar.items : [];
    const found = items.find((it) => String(it.sym || "").toUpperCase() === sym);
    _watchSel = { sym, name: (found && found.name) ? String(found.name) : sym };
    document.querySelectorAll(".slim-stock-item[data-act^='watchPick:']").forEach((elItem) => {
      elItem.classList.toggle("on", elItem.dataset.act === "watchPick:" + sym);
    });
    renderWatchSummaryInto("watchSummaryBox", _watchSel.sym, _watchSel.name);
  },
  watchGoChart: (btn) => {
    if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
    const sym = btn.dataset.act.split(":")[1];
    if (sym && typeof INV !== "undefined" && INV && typeof INV.set === "function") INV.set("chartTicker", sym);
    if (typeof go === "function") go(typeof isInvestUiV2 === "function" && isInvestUiV2() ? "stocks" : "chart");
  },
  v2Pick: (btn) => {
    if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
    const sym = btn.dataset.act.split(":")[1];
    if (sym) _v2OpenPillarSheet(sym);
  },
  bsGoChart: (btn) => {
    if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
    const sym = btn.dataset.act.split(":")[1];
    if (typeof closeBottomSheet === "function") closeBottomSheet();
    if (sym && typeof INV !== "undefined" && INV && typeof INV.set === "function") INV.set("chartTicker", sym);
    if (typeof go === "function") go("stocks");
  },
  v2GoCalc: () => {
    if (typeof INV !== "undefined" && INV && typeof INV.set === "function") INV.set("btab", "strategy");
    if (typeof go === "function") go("brief");
  }
});
