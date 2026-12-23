/* ===== 00-core.js — 상태·저장·라우팅 (상태는 이 파일 한 곳에서만 관리) ===== */
const INV = (() => {
  const KEY = "mw_invest_v1";
  const DEF = {
    schema: 3,
    ver: "V4.0",
    tab: "home",
    stab: "calc",
    chartTicker: "NVDA",
    // 무한매수 계산기 (달러 기준)
    calc: { ticker: "TQQQ", capital: 4000, split: 40, qty: 0, invested: 0, price: 0, avgOverride: 0, tOverride: "", prevClose: 0, prevCloseAsOf: "", bigPct: 15 },
    // VR 5.0 (달러 기준)
    vr: { ticker: "TQQQ", v: 9000, pool: 1000, g: 10, deposit: 0, band: 15, poolLimit: 50, shares: 0, curValue: 0, price: 0 },
    // 매매 기록
    trades: [],
    // 종목별 사이클 관리 (261217-IB06)
    cycles: [],
    activeCycleId: "",
    cycleHistory: [],
    // 설정
    cfg: { mode: "거치식", qldRatio: 30, locale: "ko" }
  };
  let S = load();

  function deepMerge(a, b) {
    const out = Array.isArray(a) ? a.slice() : Object.assign({}, a);
    if (!b || typeof b !== "object") return out;
    for (const k of Object.keys(b)) {
      if (b[k] && typeof b[k] === "object" && !Array.isArray(b[k])) out[k] = deepMerge(out[k] || {}, b[k]);
      else out[k] = b[k];
    }
    return out;
  }
  function load() {
    try {
      const raw = localStorage.getItem(KEY);
      if (!raw) return JSON.parse(JSON.stringify(DEF));
      const parsed = JSON.parse(raw);
      const merged = deepMerge(DEF, parsed);
      // 2단계: 옛 탭 이름을 5탭 구조로 옮긴다 (calc/vr/pct/sim → strategy 하위, mkt → news)
      const OLD = { calc: "calc", vr: "vr", pct: "pct", sim: "sim" };
      const _ptab=(typeof parsed.tab==="string")?parsed.tab.trim().toLowerCase():""; merged.tab=(typeof merged.tab==="string")?merged.tab.trim().toLowerCase():merged.tab; merged.stab=(typeof merged.stab==="string")?merged.stab.trim().toLowerCase():merged.stab; /* 261220-2361A 공백·대문자 탭값도 제 화면으로 */
      if (OLD[_ptab]) { merged.stab = OLD[_ptab]; merged.tab = "strategy"; }
      else if (_ptab === "mkt") { merged.tab = "news"; }
      if (!["home", "stocks", "brief", "chart", "news", "strategy", "record", "set"].includes(merged.tab)) merged.tab = "home";
      if (!["calc", "vr", "pct", "sim", "bt", "guide", "columns", "five"].includes(merged.stab)) merged.stab = "calc";
      merged.schema = 3;
      if (!Array.isArray(merged.cycles)) merged.cycles = [];
      if (!Array.isArray(merged.cycleHistory)) merged.cycleHistory = [];
      // v1 초기 더미 원화 기본값(10,000,000)만 남아있는 경우 달러 기본값으로 자연 전환
      if (!parsed.schema) {
        if (parsed.calc && parsed.calc.capital === 10000000 && !parsed.calc.qty && !parsed.calc.invested) {
          merged.calc.capital = DEF.calc.capital;
        }
        if (parsed.vr && parsed.vr.v === 10000000 && parsed.vr.pool === 3000000 && !parsed.vr.curValue && !parsed.vr.shares) {
          merged.vr.v = DEF.vr.v;
          merged.vr.pool = DEF.vr.pool;
        }
        merged.schema = 2;
      }
      return merged;
    } catch (e) { return JSON.parse(JSON.stringify(DEF)); }
  }
  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(S)); return true; }
    catch (e) { toast("저장하지 못했어요. 저장 공간을 확인해 주세요"); return false; }
  }
  function syncActiveCycleFromCalc() {
    if (!Array.isArray(S.cycles) || !S.cycles.length || !S.activeCycleId) return;
    const cur = S.cycles.find((x) => x.id === S.activeCycleId);
    if (!cur) return;
    cur.ver = S.ver === "VR5.0" ? cur.ver : S.ver;
    cur.ticker = S.calc.ticker;
    cur.seed = N(S.calc.capital, cur.seed);
    cur.split = N(S.calc.split, cur.split);
    cur.qty = N(S.calc.qty, 0);
    cur.invested = N(S.calc.invested, 0);
    cur.price = N(S.calc.price, 0);
    cur.avgOverride = N(S.calc.avgOverride, 0);
    cur.tOverride = S.calc.tOverride === undefined ? "" : S.calc.tOverride;
    cur.prevClose = N(S.calc.prevClose, 0);
    cur.prevCloseAsOf = S.calc.prevCloseAsOf || "";
    cur.bigPct = N(S.calc.bigPct, 15);
  }
  function set(path, val) {
    const parts = path.split(".");
    let o = S;
    for (let i = 0; i < parts.length - 1; i++) { o = o[parts[i]] = o[parts[i]] || {}; }
    o[parts[parts.length - 1]] = val;
    if (path === "ver" || path.indexOf("calc.") === 0) syncActiveCycleFromCalc();
    return save();
  }
  function resetSettings() {
    S.calc = JSON.parse(JSON.stringify(DEF.calc));
    S.vr = JSON.parse(JSON.stringify(DEF.vr));
    S.cfg = JSON.parse(JSON.stringify(DEF.cfg));
    S.ver = DEF.ver;
    S.schema = DEF.schema;
    return save();
  }
  return { get S() { return S; }, set, save, resetSettings, KEY, DEF };
})();

/* ---------- 숫자·포맷 도우미 ---------- */
const N = (v, d) => { const _d = d === undefined ? 0 : d; if (typeof v === "number") return Number.isFinite(v) ? v : _d; if (typeof v === "string" && /^[+-]?(\d+\.?\d*|\.\d+)$/.test(v.trim())) { const n = Number(v); /* 261221-1941A 16진·지수 표기 금액 방지 */ return Number.isFinite(n) ? n : _d; } return _d; }; /* 261220-2312A 참거짓·배열·빈 값 숫자 방지 */
const usd = (v, d) => {
  const n = N(v);
  const digits = (typeof d === "number" && Number.isFinite(d)) ? Math.max(0, Math.min(20, Math.floor(d))) : (Math.abs(n) >= 1000 ? 0 : 2); /* 261220-2312A 깨진 소수자리 방지 */
  return "$" + n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
};
const usdPrice = (v) => "$" + N(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const won = (v) => {
  const n = N(v);
  const a = Math.abs(n);
  if (a >= 1e8) return (n / 1e8).toFixed(2).replace(/\.?0+$/, "") + "억";
  if (a >= 1e4) return Math.round(n / 1e4).toLocaleString("ko-KR") + "만";
  return Math.round(n).toLocaleString("ko-KR");
};
const wonFull = (v) => Math.round(N(v)).toLocaleString("ko-KR") + "원";
const pct = (v, d) => (N(v) * 100).toFixed((typeof d === "number" && Number.isFinite(d)) ? Math.max(0, Math.min(20, Math.floor(d))) : 2) + "%"; /* 261220-2312A */
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const el = (id) => document.getElementById(id);

async function apiGet(path) {
  try {
    const r = await fetch(path, { headers: { "Accept": "application/json" } });
    const data = await r.json().catch(() => null);
    if (!r.ok) return Object.assign({ ok: false, error: "HTTP " + r.status }, data || {});
    return data || { ok: false, error: "빈 응답" };
  } catch (e) {
    return { ok: false, error: String(e && e.message || e).slice(0, 120) };
  }
}

/* ---------- 토스트 ---------- */
let _toastT = null;
function toast(msg) {
  const t = el("toast");
  if (!t) return;
  t.textContent = msg;
  t.classList.add("on");
  clearTimeout(_toastT);
  _toastT = setTimeout(() => t.classList.remove("on"), 2200);
}

/* ---------- 동작 등록소 (모듈이 Object.assign 으로 채운다) ---------- */
/* 261221-1807A: 상속 이름(constructor·toString 등)이 버튼값으로 들어와도 내 동작만 부른다 */
const ACT = Object.create(null);
ACT.briefSub = (btn) => {
  const sub = btn && btn.dataset && btn.dataset.act ? btn.dataset.act.split(":")[1] : "news";
  INV.set("btab", sub || "news");
  render();
};
function actOf(k) {
  if (typeof k !== "string" || !k) return null;
  const key = k.split(":")[0];
  if (Object.prototype.hasOwnProperty.call(ACT, k)) return ACT[k];
  if (Object.prototype.hasOwnProperty.call(ACT, key)) return ACT[key];
  return null;
}

/* ---------- 탭 정의 (2단계: 모바일 하단 고정 5탭) ---------- */
function isInvestUiSlim() {
  try {
    if (window.INVEST_UI_SLIM_V1 === 0 || window.INVEST_UI_SLIM_V1 === "0") return false;
    if (document.documentElement.getAttribute("data-ui-slim") === "0") return false;
    return true;
  } catch (e) { return true; }
}

function isInvestDataTrust() {
  try {
    if (window.INVEST_DATA_TRUST_V1 === 0 || window.INVEST_DATA_TRUST_V1 === "0") return false;
    if (typeof document !== "undefined" && document.documentElement && document.documentElement.getAttribute("data-data-trust") === "0") return false;
    return true;
  } catch (e) { return true; }
}

function trustSourceLabel(src) {
  const s = String(src || "").trim();
  if (!s) return "미확인";
  if (!isInvestDataTrust()) return s;
  const map = {
    "daily-series": "일봉 저장값",
    "watchlist_snapshot.json": "관심종목 저장값",
    "invest_daily_guide.json": "일간 안내 저장값",
    "prices.db": "가격 저장소"
  };
  return map[s] || s;
}

function trustMarketStateLabel(st) {
  const s = String(st || "").trim();
  if (!s) return "";
  if (!isInvestDataTrust()) return s;
  const map = {
    "closed_cached": "장 마감 저장값",
    "closed": "장 마감",
    "open": "장중"
  };
  return map[s] || s;
}

function isInvestUiV2() {
  try {
    if (window.INVEST_UI_V2 === 0 || window.INVEST_UI_V2 === "0") return false;
    if (document.documentElement.getAttribute("data-invest-v2") === "0") return false;
    return true;
  } catch (e) { return true; }
}

const V2_TABS = [
  { id: "home", name: "홈", svg: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 9.5 12 3l9 6.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>' },
  { id: "stocks", name: "종목", svg: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>' },
  { id: "brief", name: "브리핑", svg: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4h16v16H4z"/><line x1="8" y1="9" x2="16" y2="9"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="12" y2="17"/></svg>' }
];

const SLIM_TABS = [
  { id: "home", name: "홈", icon: "🏠" },
  { id: "chart", name: "차트", icon: "📈" },
  { id: "strategy", name: "전략", icon: "🧮" },
  { id: "news", name: "뉴스", icon: "📰" },
  { id: "record", name: "기록", icon: "📝" }
];

const TABS = [
  { id: "home", name: "홈", icon: "🏠" },
  { id: "chart", name: "차트", icon: "📈" },
  { id: "news", name: "뉴스", icon: "📰" },
  { id: "infinite", name: "무한매수", icon: "♾️" },
  { id: "vr", name: "VR", icon: "📊" },
  { id: "strategy", name: "전략", icon: "🧮" },
  { id: "record", name: "기록", icon: "📝" }
];

function renderTabs() {
  const S = INV.S;
  if (isInvestUiV2()) {
    const activeTab = (S.tab === "stocks" || S.tab === "chart")
      ? "stocks"
      : (["brief", "news", "strategy", "infinite", "vr", "record", "rec"].includes(S.tab) ? "brief" : (S.tab === "set" ? "" : "home"));
    if (el("tabs")) el("tabs").innerHTML = "";
    el("bnav").innerHTML = V2_TABS.map((t) =>
      `<button type="button" class="${activeTab === t.id ? "on" : ""}" data-tab="${t.id}">${t.svg}<span>${t.name}</span></button>`).join("");
    return;
  }
  if (isInvestUiSlim()) {
    const activeTab = (S.tab === "infinite" || S.tab === "vr") ? "strategy" : (S.tab === "rec" ? "record" : S.tab);
    if (el("tabs")) el("tabs").innerHTML = "";
    el("bnav").innerHTML = SLIM_TABS.map((t) =>
      `<button class="${activeTab === t.id ? "on" : ""}" data-tab="${t.id}"><span>${t.icon}</span>${t.name}</button>`).join("");
    return;
  }
  el("tabs").innerHTML = TABS.map((t) =>
    `<button class="tab ${S.tab === t.id ? "on" : ""}" data-tab="${t.id}">${t.name}</button>`).join("")
    + `<button class="tab ${S.tab === "set" ? "on" : ""}" data-tab="set" title="설정">⚙️</button>`;
  el("bnav").innerHTML = TABS.map((t) =>
    `<button class="${S.tab === t.id ? "on" : ""}" data-tab="${t.id}"><span>${t.icon}</span>${t.name}</button>`).join("");
}

function syncModalOpenFlag() {
  try {
    if (!isInvestUiSlim() || !document.body) return;
    const g = document.getElementById("invGuideModal");
    const k = document.getElementById("invKBack");
    const tc = document.getElementById("team-chat-pop");
    const open = !!(g || (k && k.style.display !== "none") || (tc && tc.style.display !== "none" && tc.style.display !== ""));
    if (open) document.body.setAttribute("data-modal-open", "1");
    else document.body.removeAttribute("data-modal-open");
  } catch (e) {}
}
if (typeof MutationObserver !== "undefined" && typeof document !== "undefined") {
  try {
    const _mo = new MutationObserver(syncModalOpenFlag);
    document.addEventListener("DOMContentLoaded", () => {
      if (document.body) _mo.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });
      syncModalOpenFlag();
    });
  } catch (e) {}
}

/* ---------- 지연 로딩 (261222-INVEST-016 · 100KB 이하 경량화) ---------- */
let _lazyPromise = null;
function isLazyReady() {
  return !window.__INV_LAZY_URL__ || typeof renderChart === "function";
}
function ensureLazyModules() {
  if (isLazyReady()) return Promise.resolve();
  if (_lazyPromise) return _lazyPromise;
  _lazyPromise = new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = window.__INV_LAZY_URL__;
    s.onload = () => resolve();
    s.onerror = () => { _lazyPromise = null; reject(new Error("lazy load failed")); };
    document.head.appendChild(s);
  });
  return _lazyPromise;
}

/* ---------- 바텀시트 (261223-UI-V2-INVEST 단계적 공개) ---------- */
function closeBottomSheet() {
  const back = document.getElementById("invBsBackdrop");
  if (back) back.classList.remove("open");
  if (document.body) document.body.removeAttribute("data-modal-open");
}
function openBottomSheet(title, bodyHtml, onReady) {
  let back = document.getElementById("invBsBackdrop");
  if (!back) {
    back = document.createElement("div");
    back.id = "invBsBackdrop";
    back.className = "inv-bs-backdrop";
    back.setAttribute("role", "dialog");
    back.setAttribute("aria-modal", "true");
    back.innerHTML = `<div class="inv-bs-sheet" id="invBsSheet">
      <div class="inv-bs-handle"></div>
      <div class="inv-bs-head"><h3 id="invBsTitle"></h3><button type="button" class="inv-bs-close" id="invBsClose" aria-label="닫기"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button></div>
      <div class="inv-bs-body" id="invBsBody"></div>
    </div>`;
    document.body.appendChild(back);
    back.addEventListener("click", (e) => { if (e.target === back) closeBottomSheet(); });
    back.querySelector("#invBsClose").addEventListener("click", closeBottomSheet);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeBottomSheet(); });
  }
  const tEl = document.getElementById("invBsTitle");
  const bEl = document.getElementById("invBsBody");
  if (tEl) tEl.textContent = String(title || "상세 정보");
  if (bEl) bEl.innerHTML = String(bodyHtml || "");
  back.classList.add("open");
  if (document.body) document.body.setAttribute("data-modal-open", "1");
  if (typeof onReady === "function" && bEl) onReady(bEl);
}
if (typeof window !== "undefined") {
  window.openBottomSheet = openBottomSheet;
  window.closeBottomSheet = closeBottomSheet;
}

function renderBriefHub() {
  const S = INV.S;
  const sub = S.btab || (S.tab === "strategy" || S.tab === "infinite" || S.tab === "vr" ? "strategy" : (S.tab === "record" || S.tab === "rec" ? "record" : "news"));
  const nav = `<div class="inv-subtabs">
    <button type="button" class="inv-subtab ${sub === "news" ? "on" : ""}" data-act="briefSub:news">브리핑</button>
    <button type="button" class="inv-subtab ${sub === "strategy" ? "on" : ""}" data-act="briefSub:strategy">계산기</button>
    <button type="button" class="inv-subtab ${sub === "record" ? "on" : ""}" data-act="briefSub:record">매매기록</button>
  </div>`;
  let body = "";
  if (sub === "strategy" && typeof renderStrategy === "function") body = renderStrategy();
  else if (sub === "record" && typeof renderRec === "function") body = renderRec();
  else if (typeof renderNews === "function") body = renderNews();
  return nav + body;
}

/* ---------- 화면 그리기 (스크롤 유지) ---------- */
let _lastTab = null;
function render() {
  const S = INV.S;
  const y = window.scrollY;
  renderTabs();
  if (S.tab !== "home" && !isLazyReady()) {
    el("view").innerHTML = `<div class="card"><div class="empty">화면을 불러오는 중이에요…</div></div>`;
    bindView();
    ensureLazyModules().then(() => render()).catch(() => {
      el("view").innerHTML = `<div class="card"><div class="empty">화면을 불러오지 못했어요. 새로고침해 주세요.</div></div>`;
    });
    return;
  }
  let fn = renderHome;
  if ((S.tab === "stocks" || S.tab === "chart") && typeof renderChart === "function") fn = renderChart;
  else if (S.tab === "brief" && isInvestUiV2()) fn = renderBriefHub;
  else if (S.tab === "news" && typeof renderNews === "function") fn = renderNews;
  else if (S.tab === "strategy" && typeof renderStrategy === "function") fn = renderStrategy;
  else if (S.tab === "infinite" && typeof renderStrategy === "function") fn = () => { INV.S.stab = "calc"; return renderStrategy(); };
  else if (S.tab === "vr" && typeof renderStrategy === "function") fn = () => { INV.S.stab = "vr"; return renderStrategy(); };
  else if ((S.tab === "record" || S.tab === "rec") && typeof renderRec === "function") fn = renderRec;
  else if (S.tab === "set" && typeof renderSet === "function") fn = renderSet;
  el("view").innerHTML = fn();
  bindView();
  if (_lastTab === S.tab) window.scrollTo(0, y); else window.scrollTo(0, 0);
  _lastTab = S.tab;
  const briefSub = (S.tab === "brief" && isInvestUiV2()) ? (S.btab || "news") : S.tab;
  const eff = briefSub === "infinite" ? "calc" : briefSub === "vr" ? "vr" : briefSub === "strategy" ? (S.stab || "calc") : briefSub;
  if (eff === "calc" && typeof scheduleCalcFetch === "function") scheduleCalcFetch(0);
  if (eff === "calc" && typeof maybeAutoLoadBigNumPrice === "function") maybeAutoLoadBigNumPrice();
  else if (eff === "vr" && typeof scheduleVrFetch === "function") scheduleVrFetch(0);
  else if (S.tab === "home" && typeof loadHome === "function") loadHome();
  else if ((S.tab === "stocks" || S.tab === "chart") && typeof loadChart === "function") loadChart();
  else if ((briefSub === "record" || briefSub === "rec") && typeof fetchJournalMktStrip === "function") fetchJournalMktStrip();
}

/* ---------- 이벤트 ---------- */
function go(tab) { INV.set("tab", tab); render(); }

function bindView() {
  document.querySelectorAll("[data-tab]").forEach((b) => {
    b.onclick = () => go(b.dataset.tab);
  });
  document.querySelectorAll("[data-f]").forEach((inp) => {
    const onChange = () => {
      const path = inp.dataset.f;
      let v = inp.value;
      if (inp.type === "number") v = v === "" ? 0 : Number(v);
      INV.set(path, v);
      if (path === "cfg.mode") {
        const map = { "적립식": 75, "거치식": 50, "인출식": 25 };
        if (map[v] !== undefined) INV.set("vr.poolLimit", map[v]);
      }
      recalcLive();
    };
    inp.oninput = onChange;
    if (inp.tagName === "SELECT") inp.onchange = onChange;
  });
  document.querySelectorAll("[data-act]").forEach((b) => {
    b.onclick = () => {
      const k = b.dataset.act || "";
      const fn = actOf(k);
      if (typeof fn === "function") fn(b);
    };
  });
}

/* 입력하면 결과만 갱신 (화면 전체 다시 그리면 커서가 튀므로 결과 영역만) */
function recalcLive() {
  const box = el("liveOut");
  if (!box) return;
  const S = INV.S;
  const eff = S.tab === "infinite" ? "calc" : S.tab === "vr" ? "vr" : S.tab === "strategy" ? (S.stab || "calc") : S.tab;
  if (eff === "calc") {
    box.innerHTML = calcOutHtml();
    if (typeof scheduleCalcFetch === "function") scheduleCalcFetch(160);
    if (typeof refreshBigNumOut === "function") refreshBigNumOut();
  } else if (eff === "vr") {
    box.innerHTML = vrOutHtml();
    if (typeof scheduleVrFetch === "function") scheduleVrFetch(160);
  } else if (eff === "pct") box.innerHTML = pctTableHtml();
  else if (eff === "sim") box.innerHTML = simOutHtml();
}

document.addEventListener("DOMContentLoaded", () => {
  const sb = el("invSearchBtn");
  if (sb) sb.addEventListener("click", () => {
    if (!isLazyReady()) ensureLazyModules().then(() => { if (typeof window.openInvestSearch === "function") window.openInvestSearch(""); });
  });
  const tb = el("tourReopenBtn");
  if (tb) tb.addEventListener("click", () => {
    if (!isLazyReady()) ensureLazyModules().then(() => { if (typeof window.openInvestTour === "function") window.openInvestTour(0); });
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && String(e.key || "").toLowerCase() === "k" && !isLazyReady()) {
      e.preventDefault();
      ensureLazyModules().then(() => { if (typeof window.openInvestSearch === "function") window.openInvestSearch(""); });
    }
  });
  render();
});