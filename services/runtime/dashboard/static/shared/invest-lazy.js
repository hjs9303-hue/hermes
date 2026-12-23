/* ===== 01-calc.js ===== */
/* ===== 01-calc.js — 오늘의 주문 계산기 (헤르메스 무한매수법 V2.2 / V3.0 / V4.0 엔진 연동) ===== */
/* 백엔드 정본 연결:
   GET /api/investment/infinite-calc  (V22Calculator / V30FormulaModule / InfiniteBuyEngineV4)
   GET /api/investment/latest-price   (watchlist_snapshot / invest_daily_guide / prices.db) */

const VERSIONS = {
  "V2.2": { split: 40, label: "V2.2 · 40분할 · 별%=10−T÷2 · 평단+10%" },
  "V3.0": { split: 20, label: "V3.0 · 20분할 · 반복리 · TQQQ +15% / SOXL +20%" },
  "V4.0": { split: 40, label: "V4.0 · 잔금÷(분할−T) · 리버스모드(5일 평균)" },
  "VR5.0": { split: 40, label: "VR 5.0 · 2주 밴드 리밸런싱 (VR 5.0 탭)" }
};

let _calcRes = null;
let _calcErr = "";
let _calcTimer = null;
let _calcSeq = 0;
let _calcMarket = null;
let _calcMarketLoading = false;
let _calcMarketAt = 0;
let _calcMarketRetried = false;

function scheduleCalcFetch(delayMs) {
  clearTimeout(_calcTimer);
  _calcTimer = setTimeout(fetchInfiniteCalc, delayMs === undefined ? 120 : delayMs);
}

async function fetchInfiniteCalc() {
  const c = INV.S.calc;
  const ver = INV.S.ver === "VR5.0" ? "V4.0" : INV.S.ver;
  const seq = ++_calcSeq;
  const qs = new URLSearchParams({
    ver,
    ticker: ((typeof c.ticker === "string" && c.ticker.trim()) ? c.ticker.trim() : "TQQQ").toUpperCase(), /* 261221-1314A 숫자·참값·배열 종목값이 trim에서 멈춤 방지, 판단 생성 아님 */
    capital: String(N(c.capital, 4000)),
    split: String(Math.max(1, Math.round(N(c.split, ver === "V3.0" ? 20 : 40)))),
    qty: String(Math.max(0, Math.round(N(c.qty)))),
    invested: String(Math.max(0, N(c.invested))),
    price: String(Math.max(0, N(c.price))),
    avg_price: String(Math.max(0, N(c.avgOverride)))
  });
  const _tOv = (typeof c.tOverride === "number" && Number.isFinite(c.tOverride)) ? c.tOverride : ((typeof c.tOverride === "string" && /^-?\d+(\.\d+)?$/.test(c.tOverride.trim())) ? Number(c.tOverride.trim()) : null); /* 261221-1515A 참값·16진·지수·배열 회차값이 엉뚱한 회차로 들어감 방지, 주문 실행 아님 */
  if (_tOv !== null) qs.set("t", String(_tOv));
  const res = await apiGet("/api/investment/infinite-calc?" + qs.toString());
  if (seq !== _calcSeq) return;
  if (res && res.ok) {
    _calcRes = res;
    _calcErr = "";
  } else {
    _calcErr = (res && res.error) || "계산 결과를 불러오지 못했어요";
  }
  const box = el("liveOut");
  if (box && (INV.S.tab === "strategy" ? INV.S.stab === "calc" : INV.S.tab === "calc")) box.innerHTML = calcOutHtml();
}


async function fetchCalcMarket() {
  if (_calcMarketLoading || Date.now() - _calcMarketAt < 10 * 60 * 1000) return;
  _calcMarketLoading = true;
  try {
    const r = await apiGet("/api/investment/macro");
    if (r && r.ok) {
      const nasdaq = r.risk && r.risk.items ? r.risk.items.nasdaq : null;
      const fx = r.fx && r.fx.live ? r.fx.live : null;
      _calcMarket = { nasdaq, fx };
      _calcMarketAt = Date.now();
      const box = el("liveOut");
      if (box && (INV.S.tab === "strategy" ? INV.S.stab === "calc" : INV.S.tab === "calc")) {
        box.innerHTML = calcOutHtml();
      }
      if (!nasdaq && !_calcMarketRetried) {
        _calcMarketRetried = true;
        _calcMarketAt = 0;
        setTimeout(fetchCalcMarket, 15000);
      }
    }
  } catch (e) {
    // 시장 맥락을 못 받아도 무한매수 계산은 그대로 보여 준다.
  } finally {
    _calcMarketLoading = false;
  }
}

function calcMarketTilesHtml() {
  const nasdaq = _calcMarket && _calcMarket.nasdaq;
  const fx = _calcMarket && _calcMarket.fx;
  const _num = (v) => { if (typeof v === "number" && Number.isFinite(v)) return v; if (typeof v === "string") { const _s = v.replace(/,/g, "").trim(); if (/^[+-]?(\d+(\.\d+)?|\.\d+)$/.test(_s)) return Number(_s); } return null; }; /* 261221-1959A 16진·지수 낙폭·환율 둔갑 방지, 투자판단 아님 */ /* 261220-2347A 빈값이 0으로 보이지 않게 */
  const dd = nasdaq ? _num(nasdaq.drawdown_pct) : null;
  const rate = fx ? _num(fx.rate) : null;
  return `
    <div><small>나스닥 낙폭 · 1년 고점 대비</small><b>${dd === null ? "미확인" : dd.toFixed(2) + "%"}</b></div>
    <div><small>환율 · USD/KRW</small><b>${rate === null ? "미확인" : Math.round(rate).toLocaleString("ko-KR") + "원"}</b></div>`;
}

function calcMarketNoteHtml() {
  const nasdaq = _calcMarket && _calcMarket.nasdaq;
  const fx = _calcMarket && _calcMarket.fx;
  const nasdaqText = nasdaq
    ? `나스닥종합 ${esc(nasdaq.date || "기준일 미확인")} · Yahoo Finance`
    : "나스닥종합 미확인";
  const fxText = fx
    ? `환율 ${esc(fx.date || "기준일 미확인")} · Frankfurter(ECB)`
    : "환율 미확인";
  return `<div class="note">시장 맥락: ${nasdaqText} · ${fxText}. 정보 표시 전용이에요.</div>`;
}

function calcOutHtml() {
  const isVR = INV.S.ver === "VR5.0";
  const vrBanner = isVR
    ? `<div class="warn">VR 5.0은 분할 매수 대신 <b>2주 밴드(V±15%)</b>로 계산해요. <button class="btn sm" data-act="stab:vr" style="margin-left:6px">VR 5.0 탭 열기</button></div>`
    : "";
  if (_calcErr && !_calcRes) {
    return vrBanner + `<div class="warn">헤르메스 계산기 연결 오류: ${esc(_calcErr)}</div>`;
  }
  if (!_calcRes) {
    return vrBanner + `<div class="empty">헤르메스 정본 계산기에서 계산 중이에요…</div>`;
  }
  return vrBanner + calcMainHtml(_calcRes);
}

function calcMainHtml(d) {
  const phaseCls = d.phase === "리버스모드" || d.phase === "쿼터손절" || d.phase === "쿼터모드" ? "s"
    : (d.phase === "전반전" ? "b" : "h");
  const buyRows = (d.buy_orders || []).map((o) => `
    <tr>
      <td>${esc(o.label)}</td>
      <td class="buy">${o.price > 0 ? usdPrice(o.price) : "—"}</td>
      <td>${o.qty !== undefined ? o.qty + "주" : "—"}</td>
      <td>${o.amount > 0 ? usd(o.amount) : "—"}</td>
    </tr>`).join("");
  const sellRows = (d.sell_orders || []).map((o) => `
    <tr>
      <td>${esc(o.label)}</td>
      <td class="sell">${o.price > 0 ? usdPrice(o.price) : "—"}</td>
      <td>${o.qty !== undefined ? o.qty + "주" : "—"}</td>
      <td>${esc(o.note || "지정/LOC")}</td>
    </tr>`).join("");

  const warns = (d.warnings || []).map((w) => `<div class="warn">${esc(w)}</div>`).join("");
  const rev = d.reverse && d.reverse.active ? `
    <div class="card" style="margin-top:11px;border-color:rgba(245,158,11,.45)">
      <h2>리버스모드 상세 <span class="tag re">5일 종가 평균</span></h2>
      <div class="kpi">
        <div><small>5일 평균 별지점 (${d.reverse.last5_used}일)</small><b>${usdPrice(d.reverse.star_level)}</b></div>
        <div><small>탈출 기준가 (평단−목표%)</small><b>${d.reverse.exit_threshold > 0 ? usdPrice(d.reverse.exit_threshold) : "—"}</b></div>
        <div><small>매도 후 예상 T</small><b>${d.reverse.t_after_sell}</b></div>
        <div><small>매수 후 예상 T</small><b>${d.reverse.t_after_buy}</b></div>
      </div>
      <div class="note">${esc(d.reverse.description || "")}</div>
    </div>` : "";

  return `
  ${_calcErr ? `<div class="warn">최신 계산 갱신 실패(${esc(_calcErr)}) — 직전 계산 결과를 표시해요.</div>` : ""}
  ${warns}
  <div class="kpi">
    <div><small>1회 매수금 (${d.split}분할)</small><b>${usd(d.one_buy)}</b></div>
    <div><small>회차 T · 진행률</small><b>${d.T} <small style="display:inline">(${d.progress_pct}%)</small></b></div>
    <div><small>현재 구간</small><b><span class="pill ${phaseCls}">${esc(d.phase)}</span></b></div>
    <div><small>별% · 별지점</small><b>${d.star_pct >= 0 ? "+" : ""}${d.star_pct.toFixed(2)}% ${d.star_price > 0 ? "(" + usdPrice(d.star_price) + ")" : ""}</b></div>
    <div><small>평단가</small><b>${d.avg_price > 0 ? usdPrice(d.avg_price) : "미입력"}</b></div>
    ${calcMarketTilesHtml()}
    <div><small>평가금 / 손익</small><b class="${d.pl_pct >= 0 ? "buy" : "sell"}">${d.eval_value > 0 ? usd(d.eval_value) : "—"} (${d.pl_pct >= 0 ? "+" : ""}${d.pl_pct.toFixed(2)}%)</b></div>
  </div>
  ${calcMarketNoteHtml()}
  <div class="card" style="margin-top:11px">
    <h2>오늘 낼 주문 <span class="tag ok">${esc(d.ver)} · ${esc(d.ticker)}</span></h2>
    ${buyRows || sellRows ? `<div class="scroll"><table>
      <tr><th>구분</th><th>가격</th><th>수량</th><th>금액/비고</th></tr>
      ${buyRows}
      ${sellRows}
    </table></div>` : `<div class="empty">현재가 또는 평단가를 입력하면 오늘 주문 단가와 수량이 나와요.</div>`}
    <div class="note">남은 현금 ${usd(d.cash)} · 수량은 1주 단위 내림. 실제 주문 전 증권사 화면에서 확인하세요.</div>
    ${typeof roundTableHtml === "function" ? roundTableHtml(d.T) : ""}
  </div>
  ${rev}
  <div class="card" style="margin-top:11px">
    <h2>사용된 헤르메스 계산식 <span class="tag ok">정본 연동</span></h2>
    <div class="note">${esc(d.formula_summary || "")}<br>연결 엔진: <code>${esc(d.engine || "")}</code></div>
  </div>`;
}

function renderCalc() {
  fetchCalcMarket();
  if (typeof ensureCyclesInitialized === "function") ensureCyclesInitialized();
  const c = INV.S.calc;
  const ver = INV.S.ver;
  return `
  ${typeof cycleBarHtml === "function" ? cycleBarHtml() : ""}
  <div class="card">
    <h2>버전 <span class="tag ok">헤르메스 공식 연동</span></h2>
    <div class="row">
      ${Object.keys(VERSIONS).map((v) => `<button class="btn sm ${ver === v ? "" : "ghost"}" data-act="ver:${v}">${v}</button>`).join("")}
    </div>
    <div class="note">${esc(VERSIONS[ver] ? VERSIONS[ver].label : "")}</div>
  </div>
  <div class="card">
    <h2>종목 · 금액 (달러 $)
      <button class="btn sm ghost" data-act="calcLoadPrice">현재가 불러오기</button>
    </h2>
    <div class="row" style="margin-bottom:9px">
      ${["TQQQ", "SOXL", "QLD", "UPRO"].map((sym) => `<button class="btn sm ${String(c.ticker==null?"":c.ticker).trim().toUpperCase() === sym ? "" : "ghost"}" data-act="calcSym:${sym}">${sym}</button>`).join("")} /* 261221-0130A 종목값 공백 있어도 선택 표시, 판단 생성 아님 */
    </div>
    <div class="grid">
      <div><div class="lbl-row"><label>종목</label><button type="button" class="info-i" data-help="calc.ticker" aria-label="종목 도움말">i</button></div><input data-f="calc.ticker" value="${esc(c.ticker)}" placeholder="TQQQ"></div>
      <div><div class="lbl-row"><label>투자원금 ($)</label><button type="button" class="info-i" data-help="calc.capital" aria-label="투자원금 도움말">i</button></div><input type="number" inputmode="decimal" step="100" data-f="calc.capital" value="${c.capital}"></div>
      <div><div class="lbl-row"><label>분할수</label><button type="button" class="info-i" data-help="calc.split" aria-label="분할수 도움말">i</button></div><input type="number" inputmode="numeric" data-f="calc.split" value="${c.split}"></div>
      <div><div class="lbl-row"><label>보유수량 (주)</label><button type="button" class="info-i" data-help="calc.qty" aria-label="보유수량 도움말">i</button></div><input type="number" inputmode="numeric" data-f="calc.qty" value="${c.qty}"></div>
      <div><div class="lbl-row"><label>현재가 ($)</label><button type="button" class="info-i" data-help="calc.price" aria-label="현재가 도움말">i</button></div><input type="number" inputmode="decimal" step="0.01" data-f="calc.price" value="${c.price}"></div>
      <div><div class="lbl-row"><label>누적 투입금 ($)</label><button type="button" class="info-i" data-help="calc.invested" aria-label="누적 투입금 도움말">i</button></div><input type="number" inputmode="decimal" step="0.01" data-f="calc.invested" value="${c.invested}"></div>
      <div><div class="lbl-row"><label>평단가 ($, 직접 입력 시 우선)</label><button type="button" class="info-i" data-help="calc.avgOverride" aria-label="평단가 도움말">i</button></div><input type="number" inputmode="decimal" step="0.01" data-f="calc.avgOverride" value="${c.avgOverride}"></div>
      <div><div class="lbl-row"><label>회차 T (선택 · 비우면 자동)</label><button type="button" class="info-i" data-help="calc.tOverride" aria-label="회차 T 도움말">i</button></div><input type="text" inputmode="decimal" data-f="calc.tOverride" value="${esc(c.tOverride === undefined ? "" : c.tOverride)}" placeholder="자동 계산"></div>
    </div>
  </div>
  <div id="liveOut">${calcOutHtml()}</div>
  <div id="bigNumOut">${typeof bigNumCardHtml === "function" ? bigNumCardHtml() : ""}</div>
  <details class="card" style="margin-top:11px">
    <summary style="cursor:pointer;font-size:14px;font-weight:700">무매 하이브리드 · 원펀치 0.875 체크리스트 <span class="tag ok">READ_ONLY</span></summary>
    <div class="note" style="margin-top:8px">
      <b>TQQQ 무매 하이브리드 3축</b><br>
      · 전체 목표 익절: 계좌 수익률 +15% 도달 기준 확인<br>
      · 상단 쿼터 익절: 당일 별% 가격 이상 슈팅 시 쿼터 물량(1/4) 점검<br>
      · 하단 스나이퍼 대기선: 볼린저 하한가 등 방어선 이탈 시 1회 매수액 한도 내 점검<br><br>
      <b>원펀치매매 0.875 핵심</b><br>
      · 1차 상승→조정→2차 상승 종목만 선정, 피보나치 0.875/0.625 대기<br>
      · 1회 손실 한도 원금 1% 이내 고정(손절가 하향 이동·물타기 금지)<br>
      · 목표가 도달 시 1차 50% 분할매도 후 잔여 물량 분할 청산<br><br>
      <b>무매 4.0 정밀 계산 · 폭락장 줍줍 팁</b><br>
      · 평단가 정밀도: 반올림 전 실제 평단가로 별지점을 계산해야 $0.01 오차를 막을 수 있어요.<br>
      · 별지점 매수가: 매도선과 겹치지 않게 반드시 별지점 − $0.01을 사용해요.<br>
      · 보너스 줍줍: 기본 수량 1주 이상일 때 1회 예산 ÷ (기본 수량 + n) 소수 둘째 자리 버림으로 추가 LOC 덫을 계산해요.
    </div>
  </details>`;
}

/* ---------- 동작 ---------- */
function _calcActVal(b, n) { try { return (b && b.dataset && typeof b.dataset.act === "string") ? b.dataset.act.slice(n).trim().toUpperCase() : ""; } catch (e) { return ""; } } /* 261221-1800A 모르는 버전·종목 버튼값은 저장·전일종가 삭제 없이 무시, 주문·가격재수집·투자판단 아님 */
Object.assign(ACT, {
  ver: (b) => {
    const nextVer = _calcActVal(b, 4);
    if (!Object.prototype.hasOwnProperty.call(VERSIONS, nextVer)) return;
    INV.set("ver", nextVer);
    const _split = (INV.S && INV.S.calc && typeof INV.S.calc === "object") ? INV.S.calc.split : null;
    if (nextVer === "V3.0" && _split === 40) INV.set("calc.split", 20);
    else if ((nextVer === "V2.2" || nextVer === "V4.0") && _split === 20) INV.set("calc.split", 40);
    render();
    toast("버전 " + nextVer);
  },
  calcSym: async (b) => {
    const sym = _calcActVal(b, 8);
    if (["TQQQ", "SOXL", "QLD", "UPRO"].indexOf(sym) < 0) return;
    INV.set("calc.ticker", sym);
    INV.set("calc.prevClose", 0);
    INV.set("calc.prevCloseAsOf", "");
    render();
    await ACT.calcLoadPrice(true);
  },
  calcLoadPrice: async (silent) => {
    const sym = ((typeof INV.S.calc.ticker === "string" && INV.S.calc.ticker.trim()) ? INV.S.calc.ticker.trim() : "TQQQ").toUpperCase(); /* 261221-1314A */
    const res = await apiGet("/api/investment/latest-price?ticker=" + encodeURIComponent(sym));
    if (res && res.ok && N(res.price) > 0) {
      INV.set("calc.price", N(res.price));
      INV.set("calc.prevClose", N(res.price));
      INV.set("calc.prevCloseAsOf", res.data_as_of || "");
      const inp = document.querySelector('[data-f="calc.price"]');
      if (inp) inp.value = String(res.price);
      const prevInp = document.querySelector('[data-f="calc.prevClose"]');
      if (prevInp) prevInp.value = String(res.price);
      await fetchInfiniteCalc();
      if (typeof refreshBigNumOut === "function") refreshBigNumOut();
      toast(`${sym} 종가 ${usdPrice(res.price)} (${res.data_as_of || ""})`);
    } else if (silent !== true) {
      toast((res && res.error) || `${sym} 수집 종가가 없어요. 직접 입력하세요`);
    }
  }
});

/* ===== 02-vr.js ===== */
/* ===== 02-vr.js — VR 5.0 (헤르메스 정본 VR5Engine + 시세 연동) ===== */
/* 백엔드 정본 연결:
   GET /api/investment/vr-calc      (libs.engines.value_rebalancing_v5.VR5Engine)
   GET /api/investment/latest-price (TQQQ·SOXL 최신 일봉 종가) */

let _vrRes = null;
let _vrErr = "";
let _vrTimer = null;
let _vrSeq = 0;

/* 261220-1948A: VR 상태·조회 모양 방어 */
function _vrObj(v){ return (v&&typeof v==='object'&&!Array.isArray(v))?v:{}; }
function _vrState(){ try{ return _vrObj((typeof INV!=='undefined'&&INV)?INV.S:null); }catch(e){ return {}; } }
function _vrEsc(v){ try{ return (typeof esc==='function')?esc(v):String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _vrN(v,d){ try{ if(typeof N==='function'){ const n=Number(N(v,d)); return isFinite(n)?n:(Number(d)||0); } }catch(e){} const n=Number(v); return isFinite(n)?n:(Number(d)||0); }
function _vrUsd(v,d){ try{ return (typeof usd==='function')?usd(v,d):('$'+_vrN(v)); }catch(e){ return '$'+_vrN(v); } }
function _vrUsdPrice(v){ try{ return (typeof usdPrice==='function')?usdPrice(v):('$'+_vrN(v)); }catch(e){ return '$'+_vrN(v); } }
function _vrField(v,k){ const x=_vrObj(v)[k]; return (x==null)?'':_vrEsc(x); }
function _vrToast(m){ try{ if(typeof toast==='function')toast(m); }catch(e){} }
function _vrRender(){ try{ if(typeof render==='function')render(); }catch(e){} }
function _vrSet(k,v){ try{ if(typeof INV!=='undefined'&&INV&&typeof INV.set==='function')INV.set(k,v); }catch(e){} } /* 261220-2358A 자기 자신 재귀호출로 저장이 안 되던 것 */
async function _vrApi(url){ if(typeof apiGet!=='function') throw new Error('VR 계산 결과를 불러오지 못했어요'); return await apiGet(url); }
function _vrActVal(b){ try{ return (b&&b.dataset&&typeof b.dataset.act==='string')?b.dataset.act:''; }catch(e){ return ''; } }
function _vrActNum(b,idx,fb){ var s=String(_vrActVal(b).split(':')[idx]||'').trim(); return (/^\d+(\.\d+)?$/.test(s)&&Number(s)>0)?Number(s):fb; } /* 261221-1755A 빈값·16진·지수 버튼값은 기본값·기존값 유지, 주문·투자판단 아님 */

/* 261221-1930A: 버튼값이 정해진 값이 아니면 설정을 바꾸지 않는다.
   화면에 있는 버튼의 값(운용방식 3종·종목 2종·G 4종·밴드 3종)만 받는다. */
var _VR_MODES = { "적립식": 75, "거치식": 50, "인출식": 25 };
var _VR_SYMS = ["TQQQ", "SOXL"];
var _VR_GS = [10, 20, 30, 40];
var _VR_BANDS = [10, 15, 20];
function _vrModeSpec(b) {
  var parts = String(_vrActVal(b)).split(":");
  var name = String(parts[1] || "").trim();
  if (!Object.prototype.hasOwnProperty.call(_VR_MODES, name)) return null;
  var lim = String(parts[2] || "").trim();
  if (lim !== "" && Number(lim) !== _VR_MODES[name]) return null;   // 이름과 한도가 어긋나면 무시
  return { name: name, limit: _VR_MODES[name] };
}
function _vrSymSpec(b) {
  var sym = String(_vrActVal(b)).slice(6).trim().toUpperCase();
  return _VR_SYMS.indexOf(sym) >= 0 ? sym : "";
}

function scheduleVrFetch(delayMs) {
  try{ clearTimeout(_vrTimer); }catch(e){}
  try{ _vrTimer = setTimeout(fetchVrCalc, delayMs === undefined ? 120 : delayMs); }catch(e){}
}

async function fetchVrCalc() {
  const _st = _vrState();
  const v = _vrObj(_st.vr);
  const mode = _vrObj(_st.cfg).mode || "거치식";
  const seq = ++_vrSeq;
  const qs = new URLSearchParams({
    v: String(Math.max(0, _vrN(v.v))),
    pool: String(Math.max(0, _vrN(v.pool))),
    g: String(Math.max(1, _vrN(v.g, 10))),
    deposit: String(_vrN(v.deposit)),
    band: String(Math.max(0, _vrN(v.band, 15))),
    pool_limit: String(Math.max(0, Math.min(100, _vrN(v.poolLimit, 50)))),
    mode,
    shares: String(Math.max(0, _vrN(v.shares))),
    price: String(Math.max(0, _vrN(v.price))),
    cur_value: String(Math.max(0, _vrN(v.curValue)))
  });
  let res = null;
  try{ res = await _vrApi("/api/investment/vr-calc?" + qs.toString()); }catch(e){ res = { ok:false, error:(e&&typeof e.message==='string'&&e.message)?e.message:"VR 계산 결과를 불러오지 못했어요" }; }
  if (seq !== _vrSeq) return;
  if (res && res.ok) {
    _vrRes = res;
    _vrErr = "";
  } else {
    _vrErr = (res && res.error) || "VR 계산 결과를 불러오지 못했어요";
  }
  let box = null; try{ box = (typeof el==='function') ? el("liveOut") : null; }catch(e){ box = null; }
  const _now = _vrState();
  if (box && (_now.tab === "strategy" ? _now.stab === "vr" : _now.tab === "vr")) { try{ box.innerHTML = vrOutHtml(); }catch(e){} }
}

function vrOutHtml() {
  if (_vrErr && !_vrRes) {
    return `<div class="warn">헤르메스 VR5 엔진 연결 오류: ${_vrEsc(_vrErr)}</div>`;
  }
  if (!_vrRes) {
    return `<div class="empty">헤르메스 VR 5.0 정본 엔진에서 계산 중이에요…</div>`;
  }
  const r = _vrRes;
  const _slim = (typeof isInvestUiSlim === "function") ? isInvestUiSlim() : (typeof document !== "undefined" && document.documentElement.getAttribute("data-ui-slim") === "1");
  const _curValNum = Number(r.current_value);
  const _valMissing = _slim && (!Number.isFinite(_curValNum) || _curValNum <= 0);
  const _act = (typeof r.action === "string") ? r.action.trim().toUpperCase() : ""; /* 261221-0028A 공백·소문자 판단값도 제 표시로, 판단 생성 아님 */
  const _known = _act === "BUY" || _act === "SELL" || _act === "HOLD"; /* PROP-597 정규화 뒤에도 모르는 값은 유지로 넘기지 않음 */
  const cls = _valMissing ? "hold" : (_act === "BUY" ? "buy" : _act === "SELL" ? "sell" : "hold");
  const pillCls = _valMissing ? "w" : (_act === "BUY" ? "b" : _act === "SELL" ? "s" : "h");
  const label = _valMissing ? "값 입력 필요" : (_act === "BUY" ? "매수" : _act === "SELL" ? "매도" : _act === "HOLD" ? "유지" : "확인 필요");
  const position = _valMissing ? "평가금 미입력 (0.00)" : (_act === "SELL" ? "밴드 위 (매도 구간)" : _act === "BUY" ? "밴드 아래 (매수 구간)" : _act === "HOLD" ? "밴드 안 (유지)" : "판단값 확인 필요");
  const hasSharesPrice = _vrN(_vrObj(_vrState().vr).shares) > 0 && _vrN(r.price) > 0;

  return `
  ${_vrErr ? `<div class="warn">최신 계산 갱신 실패(${_vrEsc(_vrErr)}) — 직전 계산 결과를 표시해요.</div>` : ""}
  <div class="kpi">
    <div><small>다음 V (V_next)</small><b>${_vrUsd(r.V_next)}</b></div>
    <div><small>판단 (${_vrEsc(r.mode)})</small><b><span class="pill ${pillCls}">${label}</span></b></div>
    <div><small>밴드 상단 (매도선)</small><b class="sell">${_vrUsd(r.upper)}</b></div>
    <div><small>밴드 하단 (매수선)</small><b class="buy">${_vrUsd(r.lower)}</b></div>
    <div><small>현재 평가금</small><b>${_vrUsd(r.current_value)}</b></div>
    <div><small>예상 Pool · 다다음 V</small><b>${_vrUsd(r.new_P)} · ${_vrUsd(r.next_cycle_V)}</b></div>
  </div>
  <div class="card" style="margin-top:11px">
    <h2>이번 사이클 주문 <span class="tag ok">${_vrEsc(position)}</span></h2>
    ${_valMissing
      ? `<div class="empty">보유 주식 수·현재가 또는 현재 평가금을 입력해야 계산해요. (0.00 미입력 시 매수 오표시 차단)</div>`
      : !_known /* PROP-597 */
      ? `<div class="empty">판단값을 알 수 없어 확인이 필요해요. 거래 표시는 하지 않아요.</div>`
      : _act === "HOLD" /* 261221-0028A */
      ? `<div class="empty">밴드 안이라 거래하지 않아요. 다음 2주 사이클까지 기다려요.</div>`
      : `<table><tr><th>구분</th><th>금액</th><th>수량</th></tr>
        <tr><td class="${cls}">${label}</td><td>${_vrUsd(r.trade_value, 2)}</td><td>${r.price > 0 ? r.shares_to_trade + "주" : "현재가 입력"}</td></tr></table>
        <div class="note">${_vrEsc(r.reason || "")}</div>`}
    ${hasSharesPrice ? `<div class="note">보유 ${r.shares}주 × ${_vrUsdPrice(r.price)} = ${_vrUsd(r.current_value, 2)} 기준 계산</div>` : ""}
    <div class="note">적용 Pool 한도 ${r.pool_limit_pct}% · 연결 엔진: <code>${_vrEsc(r.engine || "VR5Engine")}</code></div>
  </div>`;
}

function renderVR() {
  const _st = _vrState();
  const v = _vrObj(_st.vr);
  const mode = _vrObj(_st.cfg).mode || "거치식";
  const modes = [
    { name: "적립식", limit: 75 },
    { name: "거치식", limit: 50 },
    { name: "인출식", limit: 25 }
  ];
  return `
  <div class="warn">VR 5.0은 <b>2주마다</b> 한 번만 판단해요. 중간 가격 변동으로 임의 매매하지 않아요.</div>
  <div class="card">
    <h2>운용 방식 <span class="tag ok">헤르메스 VR5 엔진</span></h2>
    <div class="row">
      ${modes.map((m) => `<button class="btn sm ${mode === m.name ? "" : "ghost"}" data-act="vrMode:${m.name}:${m.limit}">${m.name} (Pool ${m.limit}%)</button>`).join("")}
    </div>
    <div class="note">방식을 고르면 Pool 한도 예시값(적립 75%·거치 50%·인출 25%)이 맞춰지고 아래 칸에서 직접 바꿀 수도 있어요.</div>
  </div>
  <div class="card">
    <h2>V · Pool · G · 보유 현황 (달러 $)
      <button class="btn sm ghost" data-act="vrLoadPrice">현재가 불러오기</button>
    </h2>
    <div class="row" style="margin-bottom:9px">
      ${["TQQQ", "SOXL"].map((sym) => `<button class="btn sm ${(String(v.ticker==null?"":v.ticker).trim().toUpperCase()||"TQQQ") === sym ? "" : "ghost"}" data-act="vrSym:${sym}">${sym}</button>`).join("")} /* 261221-0143A VR 종목값 공백 있어도 선택 표시, 판단 생성 아님 */
    </div>
    <div class="grid">
      <div><div class="lbl-row"><label>V (목표 평가금 $)</label><button type="button" class="info-i" data-help="vr.v" aria-label="V 목표 평가금 도움말">i</button></div><input type="number" inputmode="decimal" step="100" data-f="vr.v" value="${_vrField(v,'v')}"></div>
      <div><div class="lbl-row"><label>Pool (대기 현금 $)</label><button type="button" class="info-i" data-help="vr.pool" aria-label="Pool 대기 현금 도움말">i</button></div><input type="number" inputmode="decimal" step="50" data-f="vr.pool" value="${_vrField(v,'pool')}"></div>
      <div><div class="lbl-row"><label>G (완충 계수)</label><button type="button" class="info-i" data-help="vr.g" aria-label="G 완충 계수 도움말">i</button></div><input type="number" inputmode="decimal" data-f="vr.g" value="${_vrField(v,'g')}"></div>
      <div><div class="lbl-row"><label>사이클 적립/인출 ($)</label><button type="button" class="info-i" data-help="vr.deposit" aria-label="사이클 적립 인출 도움말">i</button></div><input type="number" inputmode="decimal" step="50" data-f="vr.deposit" value="${_vrField(v,'deposit')}"></div>
      <div><div class="lbl-row"><label>밴드폭 (%)</label><button type="button" class="info-i" data-help="vr.band" aria-label="밴드폭 도움말">i</button></div><input type="number" inputmode="decimal" data-f="vr.band" value="${_vrField(v,'band')}"></div>
      <div><div class="lbl-row"><label>Pool 한도 (%)</label><button type="button" class="info-i" data-help="vr.poolLimit" aria-label="Pool 한도 도움말">i</button></div><input type="number" inputmode="decimal" data-f="vr.poolLimit" value="${_vrField(v,'poolLimit')}"></div>
      <div><label>종목</label><input data-f="vr.ticker" value="${_vrEsc(v.ticker || "TQQQ")}" placeholder="TQQQ"></div>
      <div><label>보유 주식 수 (주)</label><input type="number" inputmode="decimal" step="1" data-f="vr.shares" value="${_vrN(v.shares)}"></div>
      <div><label>현재가 (1주 $)</label><input type="number" inputmode="decimal" step="0.01" data-f="vr.price" value="${_vrField(v,'price')}"></div>
      <div><label>현재 평가금 (수량 0일 때 직접 입력)</label><input type="number" inputmode="decimal" step="10" data-f="vr.curValue" value="${_vrField(v,'curValue')}"></div>
    </div>
  </div>
  <div id="liveOut">${vrOutHtml()}</div>
  <div class="card">
    <h2>계산식 <span class="hint">헤르메스 VR5 정본</span></h2>
    <div class="note">
      V_next = V + (Pool ÷ G) + 적립/인출<br>
      상단 = V_next × (1 + 밴드%) · 하단 = V_next × (1 − 밴드%)<br>
      평가금 &gt; 상단 → 평가금을 V_next까지 되돌리는 만큼 매도<br>
      평가금 &lt; 하단 → 필요금액과 (Pool × 한도) 중 작은 만큼 매수 · 밴드 안 → 유지
    </div>
  </div>
  <div class="warn">
    <b>강세장 구간 편향 주의 (2011~2020)</b>: 아래 표의 과거 수치는 10년 중 9년이 상승장·저금리였던 시기의 결과예요.
    /10이 가장 높게 나왔다고 미래에도 똑같이 작동한다는 뜻이 아니며, 실제 운용은 내 자금 성격과 현금 여력에 맞춰 고르세요.
    (세부 기준: 백테스트 탭 · 칼럼 8편 참고 · 시장온도 배지 AX22 연결 예정)
  </div>
  <div class="card">
    <h2>G값 선택 도우미 <span class="tag re">현금 비중 조절</span></h2>
    <div class="note" style="margin-top:0;margin-bottom:8px">G값이 클수록 V가 천천히 올라 현금을 더 두껍게 남겨 두고, 작을수록 공격적으로 따라가요. 아래 버튼을 누르면 위 G 입력칸에 바로 채워져요.</div>
    <div class="row" style="margin-bottom:9px">
      ${[10, 20, 30, 40].map((gv) => `<button class="btn sm ${_vrN(v.g, 10) === gv ? "" : "ghost"}" data-act="vrSetG:${gv}">G = /${gv}</button>`).join("")}
    </div>
    <table>
      <tr><th>G값</th><th>평균 P/V</th><th>평균 현금 비중</th><th>수익 배수</th><th>위험 배수</th><th>어울리는 경우</th></tr>
      <tr><td>/10</td><td>0.152</td><td>13.2%</td><td>2.98배</td><td>2.37배</td><td>적립·거치 초기, 소액 시작</td></tr>
      <tr><td>/20</td><td>~0.27</td><td>~21%</td><td>2.74배</td><td>2.18배</td><td>자산이 커진 거치식 · 인출식 시작</td></tr>
      <tr><td>/30</td><td>~0.38</td><td>~27%</td><td>2.53배</td><td>2.03배</td><td>변동성 부담을 낮추는 중·대형 계좌</td></tr>
      <tr><td>/40</td><td>0.4672</td><td>31.84%</td><td>2.38배</td><td>1.91배</td><td>보수적 운용 (QLD 2배와 유사한 위험 관리)</td></tr>
    </table>
    <div class="note">출처: 라오어 VR 5.0 2011~2020년 거치식 백테스트(밴드 ±15% 고정) 정리표. 참고용 수치이며 매매 추천이 아니에요.</div>
  </div>
  <div class="card">
    <h2>밴드폭 비교와 유형 전환 원칙 <span class="hint">운용 가이드</span></h2>
    <div class="row" style="margin-bottom:9px">
      ${[10, 15, 20].map((bv) => `<button class="btn sm ${_vrN(v.band, 15) === bv ? "" : "ghost"}" data-act="vrSetBand:${bv}">밴드 ±${bv}%</button>`).join("")}
    </div>
    <table>
      <tr><th>밴드폭</th><th>거래 빈도</th><th>장기 수익·위험 차이</th><th>특징</th></tr>
      <tr><td>±15% (기본)</td><td>보통 (몇 주 쉼)</td><td>기준선</td><td>수수료 부담과 지루함 사이의 균형</td></tr>
      <tr><td>±10%</td><td>거의 매 사이클</td><td>매우 미세</td><td>자주 움직여 지루함은 적으나 환전·수수료 증가</td></tr>
      <tr><td>±5%</td><td>매우 잦음</td><td>매우 미세</td><td>작은 흔들림에도 바로 반응</td></tr>
      <tr><td>+25% / −20%</td><td>드묾</td><td>매우 미세</td><td>초기 비대칭 기준</td></tr>
    </table>
    <details>
      <summary style="cursor:pointer;font-size:13px;font-weight:600;color:var(--acc)">유형 전환과 Pool 사용한도 (적립 75% · 거치 50% · 인출 25%)</summary>
      <div class="note" style="margin-top:8px">
        · <b>적립식 (Pool 75%)</b>: 매 사이클 돈이 새로 들어오므로 하락장에서 Pool을 최대 75%까지 써도 다음 납입으로 채워져요.<br>
        · <b>거치식 (Pool 50%)</b>: 추가 납입이 없어 실탄 절반을 남겨 두어야 다음 하락을 버틸 수 있어요.<br>
        · <b>인출식 (Pool 25%)</b>: 매 사이클 돈을 빼서 쓰므로 현금 고갈을 막기 위해 25% 한도로 가장 보수적으로 써요.<br>
        · <b>유형 바꿀 때 주의</b>: 세 유형은 계산식이 같고 적립/인출 항만 달라지지만, Pool 한도가 함께 바뀌어요(예: 적립→거치 시 75%→50%). 수개월 단위로 미리 계획해 바꾸고, 2주마다 시황을 보고 임의로 바꾸지 않아요.
      </div>
    </details>
  </div>
  <details class="card" style="margin-top:11px">
    <summary style="cursor:pointer;font-size:14px;font-weight:700">VR · 무매 하이브리드 · 원펀치 0.875 점검표 <span class="tag ok">READ_ONLY</span></summary>
    <div class="note" style="margin-top:8px">
      · 2주 사이클 기준일·Pool 한도(적립75/거치50/인출25%) 준수 여부 확인<br>
      · 무매 병행 시 전체 +15% 익절선·별% 쿼터 물량·하단 볼린저 방어선 분리 관리<br>
      · 원펀치 0.875 병행 시 1회 손실 한도(원금 1%)와 손절선 사전 고정
    </div>
  </details>`;
}

if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") Object.assign(ACT, {
  vrMode: (b) => {
    /* 261221-1930A: 정해진 운용방식(적립식/거치식/인출식)이 아니면 아무것도 바꾸지 않는다 */
    const spec = _vrModeSpec(b);
    if (!spec) return;
    _vrSet("cfg.mode", spec.name);
    _vrSet("vr.poolLimit", spec.limit);
    _vrRender();
    _vrToast(`${spec.name} (Pool 한도 ${spec.limit}%)`);
  },
  vrSetG: (b) => {
    /* 261221-1930A: G 4종(10·20·30·40)이 아니면 기존 값을 그대로 둔다 */
    const gv = _vrActNum(b, 1, null);
    if (gv === null || _VR_GS.indexOf(gv) < 0) return;
    _vrSet("vr.g", gv);
    _vrRender();
    _vrToast(`G값을 /${gv}로 맞췄어요`);
  },
  vrSetBand: (b) => {
    /* 261221-1930A: 밴드 3종(10·15·20)이 아니면 기존 값을 그대로 둔다 */
    const bv = _vrActNum(b, 1, null);
    if (bv === null || _VR_BANDS.indexOf(bv) < 0) return;
    _vrSet("vr.band", bv);
    _vrRender();
    _vrToast(`밴드폭을 ±${bv}%로 맞췄어요`);
  },
  vrSym: async (b) => {
    /* 261221-1930A: TQQQ·SOXL 외의 종목값이면 바꾸지 않는다 */
    const sym = _vrSymSpec(b);
    if (!sym) return;
    _vrSet("vr.ticker", sym);
    _vrRender();
    await ACT.vrLoadPrice(true);
  },
  vrLoadPrice: async (silent) => {
    const _ticker = _vrObj(_vrState().vr).ticker;
    const sym = ((typeof _ticker === "string" && _ticker.trim()) ? _ticker : "TQQQ").trim().toUpperCase();
    let res = null;
    try{ res = await _vrApi("/api/investment/latest-price?ticker=" + encodeURIComponent(sym)); }catch(e){ res = { ok:false, error:(e&&typeof e.message==='string'&&e.message)?e.message:"" }; }
    if (res && res.ok && _vrN(res.price) > 0) {
      const px = _vrN(res.price);
      _vrSet("vr.price", px);
      const inp = (typeof document!=="undefined"&&document&&typeof document.querySelector==="function") ? document.querySelector('[data-f="vr.price"]') : null;
      if (inp) inp.value = String(px);
      if (_vrN(_vrObj(_vrState().vr).shares) > 0) {
        const cv = Math.round(_vrN(_vrObj(_vrState().vr).shares) * px * 100) / 100;
        _vrSet("vr.curValue", cv);
        const cvInp = (typeof document!=="undefined"&&document&&typeof document.querySelector==="function") ? document.querySelector('[data-f="vr.curValue"]') : null;
        if (cvInp) cvInp.value = String(cv);
      }
      await fetchVrCalc();
      _vrToast(`${sym} 종가 ${_vrUsdPrice(px)} (${res.data_as_of || ""})`);
    } else if (silent !== true) {
      _vrToast((res && res.error) || `${sym} 수집 종가가 없어요. 직접 입력하세요`);
    }
  }
});

/* ===== 03-pct.js ===== */
/* ===== 03-pct.js — 회차 T별 별% 표 (헤르메스 V2.2 / V3.0 / V4.0 공식) + 무한4 LOC 사다리 ===== */

const PCT_RULES = {
  "V4_TQQQ_40": { name: "V4.0 · TQQQ 40분할", maxT: 40, step: 2, fn: (t) => 15 - 0.75 * t, desc: "별% = 15 − 0.75×T · 목표 +15%" },
  "V4_SOXL_40": { name: "V4.0 · SOXL 40분할", maxT: 40, step: 2, fn: (t) => 20 - 1.0 * t, desc: "별% = 20 − T · 목표 +20%" },
  "V3_TQQQ_20": { name: "V3.0 · TQQQ 20분할", maxT: 20, step: 1, fn: (t) => 15 - 1.5 * t, desc: "별% = 15 − 1.5×T · 목표 +15%" },
  "V3_SOXL_20": { name: "V3.0 · SOXL 20분할", maxT: 20, step: 1, fn: (t) => 20 - 2.0 * t, desc: "별% = 20 − 2×T · 목표 +20%" },
  "V22_40":     { name: "V2.2 · 40분할 공통", maxT: 40, step: 2, fn: (t) => 10 - 0.5 * t, desc: "별% = 10 − T÷2 · 목표 +10%" }
};

let _pctRule = "V4_TQQQ_40";

function pctTableHtml() {
  const _pctKey=(typeof _pctRule==="string")?_pctRule.trim().toUpperCase():""; const _pctSel=(Object.prototype.hasOwnProperty.call(PCT_RULES,_pctKey)&&PCT_RULES[_pctKey]&&typeof PCT_RULES[_pctKey].fn==="function")?_pctKey:"V4_TQQQ_40"; const r=PCT_RULES[_pctSel]; /* 261221-0153A 규칙값 공백·소문자 있어도 표·버튼 일치, 판단 생성 아님 */
  const avg = N(el("pctAvg") && el("pctAvg").value, 0);
  const rows = [];
  for (let t = 0; t <= r.maxT; t += r.step) {
    const s = r.fn(t);
    const starPx = avg > 0 ? usdPrice(avg * (1 + s / 100)) : "—";
    const halfLabel = t < r.maxT / 2 ? "전반" : "후반";
    rows.push(`<tr>
      <td>T=${t} <span class="tag">${halfLabel}</span></td>
      <td class="${s >= 0 ? "buy" : "sell"}">${s >= 0 ? "+" : ""}${s.toFixed(2)}%</td>
      <td>${(1 + s / 100).toFixed(4)}</td>
      <td>${starPx}</td>
    </tr>`);
  }
  return `
  <div class="card">
    <h2>회차 T별 별% 표 <span class="tag ok">${esc(r.name)}</span></h2>
    <div class="row" style="margin-bottom:9px">
      ${Object.keys(PCT_RULES).map((k) => `<button class="btn sm ${_pctSel === k ? "" : "ghost"}" data-act="pctRule:${k}">${esc(PCT_RULES[k].name)}</button>`).join("")}
    </div>
    <div style="margin-bottom:9px">
      <label>평단가 ($, 입력 시 별지점 가격까지 표시)</label>
      <input type="number" inputmode="decimal" step="0.01" id="pctAvg" value="${avg || ""}" placeholder="예: 46.20" oninput="pctRefresh()">
    </div>
    <div class="scroll"><table>
      <tr><th>회차 T</th><th>별%</th><th>별지점 배수</th><th>별지점 ($)</th></tr>
      ${rows.join("")}
    </table></div>
    <div class="note">${esc(r.desc)}. 전반전은 별%가 양수(+), 후반전(T ≥ 분할÷2)부터 0% 및 음수(−)로 내려가며 탈출 확률을 높여요.</div>
  </div>
  <div class="card">
    <h2>무한4 · 하방 LOC 사다리</h2>
    <div class="grid g3">
      <div><label>기준가 ($)</label><input type="number" inputmode="decimal" step="0.01" id="ladBase" value="100" oninput="ladRender()"></div>
      <div><label>칸 간격 (%)</label><input type="number" inputmode="decimal" id="ladGap" value="5" oninput="ladRender()"></div>
      <div><label>칸 수</label><input type="number" inputmode="numeric" id="ladN" value="10" oninput="ladRender()"></div>
    </div>
    <div id="ladOut" style="margin-top:10px"></div>
    <div class="note">기준가에서 간격%씩 내려가며 매수 지정가를 칸마다 걸어 두는 표예요(무한4 계열 하방 LOC). 실제 주문 전 증권사 화면에서 확인하세요.</div>
  </div>
  <div class="card">
    <h2>큰수 % (V4.0 후반전)</h2>
    <div class="note">분할을 거의 다 쓴 뒤(T ≥ 분할수−1)에는 리버스모드(5일 종가 평균 별지점 기준, 보유 일부 MOC 매도 후 잔금 1/4 쿼터매수)로 이어가요.</div>
  </div>`;
}

function pctRefresh() {
  const _val=(id)=>{ try{ const e=el(id); return e?e.value:""; }catch(err){ return ""; } }; // 261220-2200A
  const avgVal = _val("pctAvg");
  const ladVals = { ladBase:_val("ladBase"), ladGap:_val("ladGap"), ladN:_val("ladN") }; // 261220-2200A 사다리 입력 유지
  let v=null; try{ v=el("view"); }catch(e){ return; }
  const _s = (typeof INV!=="undefined" && INV && INV.S && typeof INV.S==="object") ? INV.S : null; // 261220-1910A
  if (v && _s && (_s.tab === "strategy" ? _s.stab === "pct" : _s.tab === "pct")) {
    try{ v.innerHTML = pctTableHtml(); }catch(e){ return; }
    const inp = (()=>{ try{ return el("pctAvg"); }catch(e){ return null; } })();
    if (inp) { try{ inp.value = avgVal; }catch(e){} try{ inp.focus(); }catch(e){} }
    for (const id of Object.keys(ladVals)) { if (ladVals[id]!=="") { try{ const e=el(id); if(e) e.value=ladVals[id]; }catch(err){} } }
    try{ bindView(); }catch(e){}
    try{ ladRender(); }catch(e){}
  }
}

function ladRender() {
  const _baseRaw = el("ladBase") && el("ladBase").value; const base = (typeof _baseRaw === "string" && _baseRaw.trim() !== "") ? N(_baseRaw, 0) : (typeof _baseRaw === "number" ? N(_baseRaw, 0) : 0); /* 261220-2351A 빈 기준가가 100달러로 둔갑 방지 */
  const gap = Math.max(0, Math.min(0.99, N(el("ladGap") && el("ladGap").value, 5) / 100)); // 261220-1910A 음수 가격 방지
  const n = Math.max(1, Math.min(60, Math.round(N(el("ladN") && el("ladN").value, 10))));
  const out = el("ladOut");
  if (!out) return;
  if (!(base > 0) || !isFinite(base)) { out.innerHTML = `<div class="empty">기준가를 0보다 크게 입력해 주세요</div>`; return; } // 261220-1910A NaN% 방지
  let rows = "";
  for (let i = 1; i <= n; i++) {
    const p = base * Math.pow(1 - gap, i);
    rows += `<tr><td>${i}칸</td><td>${usdPrice(p)}</td><td class="buy">${((p / base - 1) * 100).toFixed(1)}%</td></tr>`;
  }
  out.innerHTML = `<div class="scroll"><table><tr><th>칸</th><th>매수 지정가</th><th>기준가 대비</th></tr>${rows}</table></div>`;
}

function renderPct() {
  const h = pctTableHtml();
  setTimeout(ladRender, 0);
  return h;
}

Object.assign(ACT, {
  pctRule: (b) => {
    if (!b || !b.dataset || typeof b.dataset.act !== "string") return; // 261220-1910A
    const _k = b.dataset.act.slice(8).trim().toUpperCase(); /* 261221-564 버튼값 공백·소문자도 규칙 전환, 판단 생성 아님 */
    if (!Object.prototype.hasOwnProperty.call(PCT_RULES, _k)) return;
    _pctRule = _k;
    render();
    setTimeout(ladRender, 0);
  }
});
/* 261220-1910A */

/* ===== 04-sim.js ===== */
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

/* ===== 05-record.js ===== */
/* ===== 05-record.js — 매매 기록 + 체결 판정 ===== */
/* 체결 판정: 기록에 넣은 주문가와 현재가를 비교해 체결/미체결을 표시(간이).
   매수: 현재가 ≤ 주문가 → 체결 후보 · 매도: 현재가 ≥ 주문가 → 체결 후보. 실제 체결은 증권사가 결정. */

function _recSameId(a,b){ return ((typeof a==="string"&&a.trim()!=="")||(typeof a==="number"&&isFinite(a)))&&((typeof b==="string"&&b.trim()!=="")||(typeof b==="number"&&isFinite(b)))&&String(a).trim()===String(b).trim(); } /* 261221-1444A 숫자·공백 기록 번호도 같은 기록으로, 실제 주문 아님 */
function _recToday(){ const d=new Date(); const p=n=>String(n).padStart(2,"0"); return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate()); } // 261220-2307A UTC 날짜라 새벽에 전날로 찍히던 것 방지
function _recTrades(){ const tr=(typeof INV!=='undefined'&&INV.S&&Array.isArray(INV.S.trades))?INV.S.trades:[]; return tr.filter(t=>t&&typeof t==='object'&&!Array.isArray(t)); /* 261220-2326A 배열 기록 제외 */ }
function recListHtml() {
  const tr = _recTrades(); // 261220-1855A
  if (!tr.length) return `<div class="empty">아직 기록이 없어요. 아래에서 첫 거래를 추가해 보세요.</div>`;
  const rows = tr.slice().reverse().map((t) => {
    const cur = N(t.cur);
    const ord = N(t.price);
    let fill = "—";
    const _sideRaw = (typeof t.side === "string") ? t.side.trim() : ""; const _side = /^buy$/i.test(_sideRaw) ? "매수" : (/^sell$/i.test(_sideRaw) ? "매도" : _sideRaw); /* 261221-0447A buy·sell 표기도 체결 표시, 주문 실행 아님 */
    if (cur > 0 && ord > 0 && (_side === "매수" || _side === "매도")) {
      if (_side === "매수") fill = cur <= ord ? `<span class="pill b">체결가능</span>` : `<span class="pill h">미체결</span>`;
      else fill = cur >= ord ? `<span class="pill s">체결가능</span>` : `<span class="pill h">미체결</span>`;
    }
    return `<tr>
      <td>${esc(t.date)}</td>
      <td class="${_side === "매수" ? "buy" : (_side === "매도" ? "sell" : "")}">${esc(_side || "—")}</td>
      <td>${esc(t.ticker)}</td>
      <td>${ord ? ord.toLocaleString("ko-KR") : "—"}</td>
      <td>${N(t.qty)}</td>
      <td>${fill}</td>
      <td><button class="btn sm danger" data-act="delTrade:${esc((typeof t.id==="string"||typeof t.id==="number")?t.id:"")}">삭제</button></td>
    </tr>`;
  }).join("");
  return `<div class="scroll"><table>
    <tr><th>날짜</th><th>구분</th><th>종목</th><th>주문가</th><th>수량</th><th>체결</th><th></th></tr>
    ${rows}</table></div>`;
}

function renderRec() {
  if (typeof ensureCyclesInitialized === "function") ensureCyclesInitialized();
  if (typeof renderJournal === "function") return renderJournal();
  const today = _recToday();
  return `
  <div class="card">
    <h2>새 거래 기록</h2>
    <div class="grid">
      <div><label>날짜</label><input type="date" id="recDate" value="${today}"></div>
      <div><label>구분</label><select id="recSide"><option>매수</option><option>매도</option></select></div>
      <div><label>종목</label><input id="recTicker" value="${esc((typeof INV!=="undefined"&&INV.S&&INV.S.calc&&typeof INV.S.calc==="object"&&typeof INV.S.calc.ticker==="string")?INV.S.calc.ticker:"")}"></div>
      <div><label>주문가</label><input type="number" inputmode="decimal" step="0.01" id="recPrice" value="0"></div>
      <div><label>수량</label><input type="number" inputmode="numeric" id="recQty" value="0"></div>
      <div><label>현재가 (체결 판정용)</label><input type="number" inputmode="decimal" step="0.01" id="recCur" value="0"></div>
    </div>
    <div class="row" style="margin-top:10px">
      <button class="btn" data-act="addTrade">기록 추가</button>
    </div>
  </div>
  <div class="card">
    <h2>기록 <span class="hint">${_recTrades().length}건</span></h2>
    <div id="recOut">${recListHtml()}</div>
  </div>`;
}

Object.assign(ACT, {
  addTrade: () => {
    const t = {
      id: Date.now().toString(36),
      date: (()=>{ const _d=el("recDate")&&el("recDate").value; if(typeof _d!=="string") return _recToday(); const _s=_d.trim(); const _m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(_s); if(!_m) return _recToday(); const _dt=new Date(+_m[1],+_m[2]-1,+_m[3]); return (_dt.getFullYear()===+_m[1]&&_dt.getMonth()===+_m[2]-1&&_dt.getDate()===+_m[3])?_s:_recToday(); /* 261220-2326A 2026-99-99 같은 없는 날짜 방지 */ })(), /* 261220-2326A 깨진 날짜 저장 방지 */
      side: (()=>{ const _s=el("recSide")&&el("recSide").value; return (typeof _s==="string")?_s.trim():""; })(),
      ticker: (()=>{ const _t=el("recTicker")&&el("recTicker").value; return (typeof _t==="string"&&_t.trim())?_t.trim():"—"; })(),
      price: N(el("recPrice") && el("recPrice").value),
      qty: N(el("recQty") && el("recQty").value),
      cur: N(el("recCur") && el("recCur").value)
    };
    if (!(t.qty > 0) || !(t.price > 0) || (t.side !== "매수" && t.side !== "매도")) { toast("주문가와 수량을 입력하세요"); return; } /* 261220-2326A 음수 주문가·수량 저장 방지 */
    if (typeof INV==="undefined"||!INV.S||typeof INV.S!=="object") { toast("기록 자료를 불러오지 못했어요"); return; } // 261220-1905A
    if (!Array.isArray(INV.S.trades)) { try { INV.S.trades = []; } catch(e) { toast("기록을 저장하지 못했어요"); return; } } // 261220-1855A
    try { INV.S.trades.push(t); } catch(e) { toast("기록을 저장하지 못했어요"); return; } // 261220-2155A
    let _saved=false; try { _saved=!!INV.save(); } catch(e) { _saved=false; }
    if (!_saved) { try { const _i=INV.S.trades.indexOf(t); if (_i>=0) INV.S.trades.splice(_i,1); } catch(e) {} toast("기록을 저장하지 못했어요"); return; } // 261220-2155A 저장실패 메모리잔류 방지
    const out = el("recOut");
    if (out) out.innerHTML = recListHtml();
    bindView();
    toast("기록했어요 (" + INV.S.trades.length + "건)");
  },
  delTrade: (b) => {
    if (typeof INV==="undefined"||!INV.S||typeof INV.S!=="object"||!b||!b.dataset||typeof b.dataset.act!=="string") return; // 261220-1905A
    const id = b.dataset.act.startsWith("delTrade:") ? b.dataset.act.slice(9).trim() : ""; if (!id) return; /* 261221-1818D 빈 삭제 버튼값은 현재 기록 유지, 투자판단 아님 */
    const _prev = INV.S.trades; // 261220-2155A
    const _before = _recTrades().length; try { INV.S.trades = _recTrades().filter((x) => !_recSameId(x.id, id)); } catch(e) { toast("삭제하지 못했어요"); return; } if (INV.S.trades.length === _before) { toast("삭제할 기록을 찾지 못했어요"); return; } /* 261221-1444A 못 찾으면 삭제됐다고 알리지 않음 */
    let _saved=false; try { _saved=!!INV.save(); } catch(e) { _saved=false; }
    if (!_saved) { try { INV.S.trades = _prev; } catch(e) {} toast("삭제하지 못했어요"); return; } // 261220-2155A 삭제 성공위장 방지
    const out = el("recOut");
    if (out) out.innerHTML = recListHtml();
    bindView();
    toast("삭제했어요");
  }
});
/* 261220-1905A */

/* ===== 07-settings.js ===== */
/* ===== 07-settings.js — 설정·저장·내보내기 ===== */
/* 261220-1927A: 설정값·도움함수 모양 방어 */
function _setEsc(v){ try{ return (typeof esc==="function")?esc(v):String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }catch(e){ return ""; } }
function _setToast(m){ if(typeof toast==="function") toast(m); }
function _setState(){ return (typeof INV!=="undefined"&&INV&&typeof INV==="object"&&INV.S&&typeof INV.S==="object"&&!Array.isArray(INV.S))?INV.S:{}; }
function _validInvestBackup(data) { // 261220-1857A
  if (!data || typeof data !== "object" || Array.isArray(data)) return false;
  if (!("cfg" in data) && !("trades" in data)) return false;
  if ("cfg" in data && (!data.cfg || typeof data.cfg !== "object" || Array.isArray(data.cfg))) return false;
  if ("trades" in data && !Array.isArray(data.trades)) return false;
  return true;
}
function renderSet() {
  const _s = _setState();
  const c = (_s.cfg && typeof _s.cfg === "object" && !Array.isArray(_s.cfg)) ? _s.cfg : {}; // 261220-1857A
  const total = Array.isArray(_s.trades) ? _s.trades.length : 0;
  let themeCard = ""; try{ themeCard = (typeof renderInvestThemeCard === "function") ? String(renderInvestThemeCard()||"") : ""; }catch(e){ themeCard=""; }
  return `
  ${themeCard}
  <div class="card">
    <h2>운용 방식</h2>
    <div class="grid">
      <div><label>유형</label>
        <select data-f="cfg.mode">
          ${["적립식", "거치식", "인출식"].map((m) => `<option ${(typeof c.mode === "string" && c.mode.trim() === m) ? "selected" : ""}>${m}</option>`).join("")} /* 261221-0504A 앞뒤 공백 운용방식도 선택 표시, 투자 판단 아님 */
        </select>
      </div>
      <div><label>QLD 모아가기 비율 (%)</label><input type="number" inputmode="decimal" data-f="cfg.qldRatio" value="${_setEsc(c.qldRatio==null?"":c.qldRatio)}"></div>
    </div>
    <div class="note">QLD 모아가기: 사이클 수익 일부를 QLD에 모아 다음 종자돈을 만드는 개념이에요. 여기선 비율만 기억해 두고 자동 이체는 하지 않아요.</div>
  </div>
  <div class="card">
    <h2>데이터</h2>
    <div class="note">저장 위치: 이 기기 브라우저. 서버로는 안 올라가요. 기기를 바꾸려면 아래 '내보내기'로 백업하세요. 매매 기록 ${total}건 저장됨.</div>
    <div class="row" style="margin-top:10px">
      <button class="btn ghost sm" data-act="exportData">내보내기 (JSON)</button>
      <button class="btn ghost sm" data-act="importData">가져오기</button>
      <button class="btn danger sm" data-act="resetCfg">설정 초기화</button>
    </div>
    <input type="file" id="importFile" accept="application/json" style="display:none">
  </div>
  <div class="card">
    <h2>안내</h2>
    <div class="note">
      · 이 앱은 <b>계산만</b> 해요. 매수·매도 추천, 자동매매, 자동 로그인은 하지 않아요.<br>
      · 비밀번호·인증번호를 저장하지 않아요.<br>
      · 숫자는 확인된 값과 직접 입력한 값만 보여줘요. 가짜 데이터를 만들지 않아요.<br>
      · 투자 판단과 책임은 본인에게 있어요.
    </div>
    <div class="row" style="margin-top:10px">
      <button class="btn ghost sm" data-act="openTour">사용 가이드 5단계 다시 보기</button>
    </div>
  </div>
  <div class="card">
    <h2>계산식 출처</h2>
    <div class="note">
      오늘의 주문 (V2.2 · V3.0 · V4.0): 헤르메스 정본 계산기(V22Calculator · V30FormulaModule · InfiniteBuyEngineV4) 직접 연동<br>
      VR 5.0 (V · 밴드 · Pool · G): 헤르메스 정본 VR5Engine(value_rebalancing_v5.py) 직접 연동<br>
      현재가 불러오기: 헤르메스 수집 일봉 종가(/api/investment/latest-price) 사용
    </div>
  </div>`;
}

if (typeof ACT!=="undefined"&&ACT&&typeof ACT==="object") Object.assign(ACT, {
  exportData: () => {
    try{
      if(typeof Blob==="undefined"||typeof document==="undefined"||!document||typeof document.createElement!=="function"||typeof URL==="undefined"||!URL||typeof URL.createObjectURL!=="function"){ _setToast("내보내기를 쓸 수 없어요"); return; }
      const blob = new Blob([JSON.stringify(_setState(), null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      if(!a||typeof a.click!=="function"){ _setToast("내보내기를 쓸 수 없어요"); return; }
      a.href = URL.createObjectURL(blob);
      const _bd = new Date(); const _bp = (n) => String(n).padStart(2, "0"); a.download = "invest-backup-" + _bd.getFullYear() + "-" + _bp(_bd.getMonth() + 1) + "-" + _bp(_bd.getDate()) + ".json"; /* 261220-2343A UTC 말고 현지 날짜로 찍어 새벽 전날 방지 */
      a.click();
      if(typeof URL.revokeObjectURL==="function") setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      _setToast("내보냈어요");
    }catch(e){ _setToast("내보내지 못했어요"); }
  },
  importData: () => { try{ const f = (typeof el==="function")?el("importFile"):null; if (f&&typeof f.click==="function") f.click(); }catch(e){} },
  resetCfg: () => {
    if (typeof confirm!=="function"||!confirm("설정값(계산기 입력·VR 값·설정)을 처음 상태로 되돌려요.\n매매 기록은 그대로 남아요.\n\n계속할까요?")) return;
    if(typeof INV==="undefined"||!INV||typeof INV.resetSettings!=="function"){ _setToast("초기화를 쓸 수 없어요"); return; }
    INV.resetSettings();
    if(typeof render==="function") render();
    _setToast("설정을 초기화했어요");
  }
});

if (typeof document!=="undefined"&&document&&typeof document.addEventListener==="function") document.addEventListener("change", (e) => {
  const target=(e&&typeof e==="object")?e.target:null;
  if (target && target.id === "importFile" && target.files && target.files[0]) {
    const file = target.files[0];
    try{ target.value=""; }catch(e){} // 261220-2245A 같은 파일 다시 골라도 change가 다시 뜨게
    if(typeof FileReader==="undefined"){ _setToast("가져오기를 쓸 수 없어요"); return; }
    let rd=null; try{ rd = new FileReader(); }catch(err){ _setToast("가져오기를 쓸 수 없어요"); return; }
    if(!rd||typeof rd.readAsText!=="function"){ _setToast("가져오기를 쓸 수 없어요"); return; }
    rd.onload = () => {
      try {
        const data = JSON.parse(rd.result);
        if (!_validInvestBackup(data)) throw new Error("형식 오류"); // 261220-1857A 배열·빈파일이 기존 자료를 덮지 않게
        if(typeof localStorage==="undefined"||!localStorage||typeof localStorage.setItem!=="function"||typeof INV==="undefined"||!INV||typeof INV.KEY!=="string"||!INV.KEY) throw new Error("저장 자리 없음");
        localStorage.setItem(INV.KEY, JSON.stringify(data));
        _setToast("가져왔어요. 새로고침할게요");
        setTimeout(() => { if(typeof location!=="undefined"&&location&&typeof location.reload==="function") location.reload(); }, 800);
      } catch (err) {
        _setToast("가져오지 못했어요: " + String((err&&err.message)||err||"").slice(0, 60));
      }
    };
    rd.onerror = () => { _setToast("가져오지 못했어요"); }; // 261220-2245A 읽기 실패를 조용히 넘기지 않게
    try{ rd.readAsText(file); }catch(err){ _setToast("가져오지 못했어요"); }
  }
});

/* ===== 09-chart.js ===== */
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

/* ===== 10-strategy.js ===== */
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

/* ===== 11-news.js ===== */
/* ===== 11-news.js — 4단계: 6종목 뉴스 노이즈 제거 + 4대 채널(차분남·지텐·자산제곱·코봉) 요약·타점 연동 ===== */
/* 읽는 것(새 API 없음):
   /api/news/feed              텔레그램 수집 원장(오늘 KST 구간)
   /api/news/feed?snapshot=…   같은 원장의 하루 전 구간(48시간 커버용)
   /api/investment/contrarian-index  4대 채널 톤·건수(역발상 지표 산출물)
   /api/investment/radar       6종목 레이더 신호([코봉] 등 채널 타점)
   원칙: 못 받은 값은 지어내지 않고 '미수집'으로 표시한다. */

const NEWS_WATCH = [
  { sym: "NVDA", name: "엔비디아" },
  { sym: "TSLA", name: "테슬라" },
  { sym: "GOOGL", name: "구글" },
  { sym: "BTC-USD", name: "비트코인" },
  { sym: "005380.KS", name: "현대차" },
  { sym: "005930.KS", name: "삼성전자" }
];
const NEWS_CHANNELS = [
  { label: "차분남", user: "chavoonnam" },
  { label: "지텐", user: "Ten_level" },
  { label: "자산제곱", user: "assets_x2" },
  { label: "코봉", user: "cobong_edu" }
];
const NEWS_ALIAS = {
  "엔비디아": "NVDA", "nvidia": "NVDA", "nvda": "NVDA",
  "테슬라": "TSLA", "tesla": "TSLA", "tsla": "TSLA",
  "구글": "GOOGL", "알파벳": "GOOGL", "googl": "GOOGL", "google": "GOOGL",
  "비트코인": "BTC-USD", "btc": "BTC-USD", "bitcoin": "BTC-USD",
  "현대차": "005380.KS", "현대자동차": "005380.KS",
  "삼성전자": "005930.KS", "삼전": "005930.KS"
};
/* 광고·청산지도·숫자 도배 같은 노이즈 패턴 (원장에도 걸러지지만 화면에서 한 번 더) */
const NEWS_NOISE_PAT = /(청산\s*지도|추정\s*청산|레퍼럴|가입\s*링크|가입\s*이벤트|광고\s*문의|파트너스|CVD\s*구매|만원\s*챌린지|수수료\s*할인|전용\s*링크|프로모션\s*코드|수익\s*인증|체험단|리딩방|무료\s*방)/;
/* 시장과 무관한 잡담(개인 경험담·SNS 이야기)을 거르는 최소 관련 낱말 */
const NEWS_MARKET_RE = /(주가|주식|증시|시장|지수|금리|연준|FOMC|물가|환율|실적|매출|영업이익|수출|수입|반도체|메모리|HBM|AI|데이터센터|전기차|배터리|비트코인|이더리움|코인|가상자산|ETF|공매도|상장|인수|합병|유가|원유|관세|무역|투자|매수|매도|공시|배당|자사주|수주|계약|리콜|파업|신고가|급등|급락|상승|하락)/;
const NEWS_EMOJI_RE = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}\u{2190}-\u{21FF}\u{2700}-\u{27BF}]/gu;

let _newsState = { scope: "watch", channel: "all", ts: 0, busy: false };
let _newsData = { items: [], dropped: [], stats: null, channels: [], ci: null, radar: null, errs: [] };

function newsStrip(s) {
  return String(s == null ? "" : s)
    .replace(/https?:\/\/\S+/g, " ")
    .replace(NEWS_EMOJI_RE, " ")
    .replace(/[#*_~`>|]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function newsWatchHit(text) {
  const low = String(text || "").toLowerCase();
  const hits = [];
  for (const w of NEWS_WATCH) {
    if (low.includes(w.name.toLowerCase()) || low.includes(w.sym.toLowerCase().split(".")[0])) hits.push(w.sym);
  }
  for (const k of Object.keys(NEWS_ALIAS)) {
    if (low.includes(k)) {
      const s = NEWS_ALIAS[k];
      if (!hits.includes(s)) hits.push(s);
    }
  }
  return hits;
}

/* 노이즈 판정: 사유를 돌려주면 버린다. */
function newsRejectReason(it, seenGroups) {
  if (!it || typeof it !== "object" || Array.isArray(it)) return "제목 없음·너무 짧음";
  const raw = String(it.title || "");
  const clean = newsStrip(raw.split("\n")[0]);
  if (!clean || clean.length < 12) return "제목 없음·너무 짧음";
  if (NEWS_NOISE_PAT.test(raw)) return "광고·청산지도 등 노이즈";
  const digits = (clean.match(/[0-9]/g) || []).length;
  const letters = (clean.match(/[가-힣A-Za-z]/g) || []).length;
  if (letters < 8) return "글자보다 기호·숫자 위주";
  if (digits / Math.max(letters, 1) > 0.6) return "숫자 도배";
  if (/^(\S+\s*){1,3}$/.test(clean) && clean.length < 20) return "단문 한 줄";
  /* 제목+요약 어디에도 시장 관련 낱말이 없으면 잡담·개인사로 본다. */
  if (!NEWS_MARKET_RE.test(raw + " " + String(it.summary || ""))) return "시장과 무관한 잡담";
  /* 1인칭 경험담(수다) 걸러내기 */
  if (/(저도|제가|저는|나는|내가|제 경험|저 같|제 생각엔|합니다만|하네요|하더라구요|네요\.{0,3}$)/.test(clean) && clean.length > 40) return "개인 경험담·수다";
  if (it.group_key && seenGroups && typeof seenGroups.has === "function" && seenGroups.has(it.group_key)) return "같은 내용 중복";
  return null;
}

const NEWS_TICKER_STOP = new Set(["AI", "FED", "USD", "CPI", "PCE", "GDP", "VIX", "FOMC", "BTC", "ETH", "KRW", "SPX", "NDX"]);

/* 종목 티커: 원장이 붙인 값 중 6종목만 남기고 나머지는 '무관 티커'로 따로 표시한다.
   (원장 추출기가 엉뚱한 티커를 붙이는 경우가 있어 화면에 그대로 쓰지 않는다) */
function newsCleanTickers(it) {
  const keep = [];
  const rejected = [];
  for (const t of ((it && typeof it === "object" && Array.isArray(it.tickers)) ? it.tickers : [])) {
    const up = String(t || "").toUpperCase().trim();
    if (!up) continue;
    if (NEWS_WATCH.some((w) => w.sym === up)) {
      if (!keep.includes(up)) keep.push(up);
    } else if (!NEWS_TICKER_STOP.has(up) && !rejected.includes(up)) {
      rejected.push(up);
    }
  }
  return { keep, rejected };
}

function newsTimeKST(iso) {
  if (typeof iso !== "string") return "—"; /* 261221-1614A 참값·배열 시각이 1970년·엉뚱한 시각으로 보임 방지, 수집 실행 아님 */
  const _m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?)?$/.exec(iso.trim());
  if (!_m) return "—";
  const _chk = new Date(Date.UTC(+_m[1], +_m[2] - 1, +_m[3]));
  if (_chk.getUTCFullYear() !== +_m[1] || _chk.getUTCMonth() !== +_m[2] - 1 || _chk.getUTCDate() !== +_m[3] || +(_m[4] || 0) > 23 || +(_m[5] || 0) > 59 || +(_m[6] || 0) > 59) return "—";
  const _tz = _m[7] ? (_m[7] === "Z" ? "Z" : _m[7].replace(/^([+-]\d{2})(\d{2})$/, "$1:$2")) : "+09:00";
  const d = new Date(_m[1] + "-" + _m[2] + "-" + _m[3] + "T" + (_m[4] || "00") + ":" + (_m[5] || "00") + ":" + (_m[6] || "00") + _tz);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleString("ko-KR", {
    timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false
  });
}

function newsWatchName(sym) {
  const w = NEWS_WATCH.find((x) => x && x.sym === sym);
  return w ? w.name : (typeof sym === "string" ? sym : "—");
}

async function loadNews() {
  const out = el("newsOut");
  if (out) out.innerHTML = `<div class="empty">불러오는 중이에요…</div>`;
  if (_newsState.busy) return;
  _newsState.busy = true;
  const errs = [];
  /* 어제(KST) 하루 전체를 한 번에 받으려면 스냅샷을 어제 23:59:59 KST 로 준다.
     원장 API 는 스냅샷이 속한 KST 날짜의 00:00 부터 스냅샷까지만 돌려주기 때문. */
  const nowK = new Date(Date.now() + 9 * 3600 * 1000);
  const yK = new Date(nowK.getTime() - 24 * 3600 * 1000);
  yK.setUTCHours(14, 59, 59, 0); /* KST 23:59:59 = UTC 14:59:59 */
  const snap = yK.toISOString();
  const [today, prev, ci, radar] = await Promise.all([
    apiGet("/api/news/feed"),
    apiGet("/api/news/feed?snapshot=" + encodeURIComponent(snap)),
    apiGet("/api/investment/contrarian-index"),
    apiGet("/api/investment/radar")
  ]);
  /* 채널 요약은 그 채널의 최근 발언이 필요하므로 채널별로 따로 받는다
     (전체 피드는 페이지당 25건이라 채널별 발언이 잘린다).
     요청 수를 줄이려고 채널별로는 '어제 하루'만 받고, 오늘 것은 위 전체 피드에서 보탠다. */
  const chanFeeds = await Promise.all(NEWS_CHANNELS.map((c) =>
    apiGet("/api/news/feed?channel=" + encodeURIComponent(c.user) + "&snapshot=" + encodeURIComponent(snap))
  ));
  if (today && today.error) errs.push("오늘 뉴스: " + today.error);
  if (prev && prev.error) errs.push("하루 전 뉴스: " + prev.error);
  if (ci && ci.ok === false) errs.push("채널 지표: " + (ci.error || "미수집"));
  if (radar && radar.ok === false) errs.push("레이더: " + (radar.error || "미수집"));

  const merged = [];
  const byId = new Set();
  for (const src of [today, prev]) {
    for (const it of ((src && src.items) || [])) {
      if (byId.has(it.id)) continue;
      byId.add(it.id);
      merged.push(it);
    }
  }
  merged.sort((a, b) => String(b.published_at || "").trim().localeCompare(String(a.published_at || "").trim())); /* 261221-0101A 발행시각 공백 있어도 최신순, 판단 생성 아님 */

  const seenGroups = new Set();
  const seenTitles = new Set();
  const kept = [];
  const dropped = [];
  for (const it of merged) {
    const r = newsRejectReason(it, seenGroups);
    if (r) { dropped.push({ title: newsStrip(String(it.title || "").split("\n")[0]).slice(0, 60), reason: r }); continue; }
    /* 제목 앞부분이 사실상 같은 기사(말만 조금 바꾼 중복)는 한 번만 보여 준다. */
    const tkey = newsStrip(String(it.title || "").split("\n")[0]).replace(/\s/g, "").slice(0, 22);
    if (tkey.length >= 12 && seenTitles.has(tkey)) {
      dropped.push({ title: tkey.slice(0, 40), reason: "같은 내용 중복" });
      continue;
    }
    seenTitles.add(tkey);
    if (it.group_key) seenGroups.add(it.group_key);
    const tk = newsCleanTickers(it);
    const hit = newsWatchHit(String(it.title || "") + " " + String(it.summary || ""));
    const syms = tk.keep.slice();
    for (const s of hit) if (!syms.includes(s)) syms.push(s);
    kept.push(Object.assign({}, it, { _syms: syms, _dropTickers: tk.rejected }));
  }

  const chCount = {};
  for (const it of kept) {
    const key = String(it.source || "").trim(); /* 261221-1206A 채널 건수 출처 공백도 같은 채널로, 판단 생성 아님 */
    chCount[key] = (chCount[key] || 0) + 1;
  }

  /* 채널별 최근 발언: 6종목 관련성과 상관없이 '광고·도배만' 걸러 낸 목록에서 뽑는다.
     (채널 요약은 그 채널이 무슨 말을 했는지 보는 자리라 종목 필터를 걸지 않는다) */
  const chanRecent = {};
  NEWS_CHANNELS.forEach((c, i) => {
    const pool = [];
    const seen = new Set();
    /* 오늘 것은 전체 피드(merged)에서, 어제 것은 채널별 피드에서 모은다. */
    for (const it of merged) {
      if (String(it.source || "").trim() !== String(c.user || "").trim() || seen.has(it.id)) continue; /* 261221-1206A */
      seen.add(it.id);
      pool.push(it);
    }
    for (const it of ((chanFeeds[i] && chanFeeds[i].items) || [])) {
      if (seen.has(it.id)) continue;
      seen.add(it.id);
      pool.push(it);
    }
    pool.sort((a, b) => String(b.published_at || "").trim().localeCompare(String(a.published_at || "").trim())); /* 261221-0101A */
    for (const it of pool) {
      const raw = String(it.title || "");
      const clean = newsStrip(raw.split("\n")[0]);
      if (!clean || clean.length < 12) continue;
      if (NEWS_NOISE_PAT.test(raw)) continue;
      (chanRecent[c.user] = chanRecent[c.user] || []).push(Object.assign({}, it, { _clean: clean }));
    }
  });

  _newsData = {
    items: kept, dropped, channels: (ci && ci.channels) || [], ci: (ci && ci.ok !== false) ? ci : null,
    radar: (radar && radar.ok) ? radar : null, errs, chCount, chanRecent,
    stats: { collected: (today && today.stats && today.stats.collected) || 0, total: merged.length }
  };
  _newsState.ts = Date.now();
  _newsState.busy = false;
  paintNews();
}

function newsFiltered() {
  let items = _newsData.items.slice();
  if (_newsState.scope === "watch") items = items.filter((it) => it._syms.length > 0);
  const _chF=(typeof _newsState.channel==="string")?_newsState.channel.trim():""; if (_chF && _chF.toLowerCase() !== "all") items = items.filter((it) => String(it.source || "").trim() === _chF); /* 261221-0119A 채널 필터·출처 공백과 ALL 대문자도 제 채널로, 판단 생성 아님 */
  return items;
}

function paintNews() {
  const out = el("newsOut");
  if (!out) return;
  const D = _newsData;

  /* ---- ① 노이즈 제거 요약 ---- */
  const dropByReason = {};
  for (const d of D.dropped) dropByReason[d.reason] = (dropByReason[d.reason] || 0) + 1;
  const dropTxt = Object.keys(dropByReason).map((k) => `${esc(k)} ${dropByReason[k]}건`).join(" · ") || "걸러낸 항목 없음";
  const noiseCard = `<div class="card">
    <h2>노이즈 제거 <span class="hint">48시간 원장</span></h2>
    <div class="kpi">
      <div><small>원장 수집</small><b>${D.stats.total}건</b></div>
      <div><small>화면 표시</small><b>${D.items.length}건</b></div>
    </div>
    <div class="note">걸러냄 ${D.dropped.length}건 — ${dropTxt}</div>
    ${D.errs.length ? `<div class="warn">${D.errs.map(esc).join("<br>")}</div>` : ""}
  </div>`;

  /* ---- ② 6종목 뉴스 (KST 시간순) ---- */
  const items = newsFiltered();
  let listHtml;
  if (items.length) {
    listHtml = items.slice(0, 20).map((it) => {
      const title = esc(newsStrip(String(it.title || "").split("\n")[0]).slice(0, 100));
      const url = it.url && /^https?:/.test(it.url) ? it.url : "";
      const inner = url ? `<a href="${esc(url)}" target="_blank" rel="noopener" style="color:var(--tx);text-decoration:none">${title}</a>` : title;
      const chips = it._syms.map((s) => `<span class="tag ok">${esc(newsWatchName(s))}</span>`).join("");
      const dropped = it._dropTickers.length ? `<span class="tag">무관 티커 ${esc(it._dropTickers.slice(0, 3).join(", "))} 제외</span>` : "";
      return `<div style="padding:8px 0;border-bottom:1px solid var(--line);font-size:13px">
        ${inner}${chips}
        <div class="note" style="margin:3px 0 0">${esc(newsTimeKST(it.published_at))} KST · ${esc(it.channel_name || it.source || "")}${dropped}</div>
      </div>`;
    }).join("");
  } else {
    listHtml = `<div class="empty">${_newsState.scope === "watch" ? "48시간 안에 6종목과 직접 맞닿은 기사가 없어요. '전체'로 넓혀 보세요." : "표시할 기사가 없어요."}</div>`;
  }
  const scopeBtn = (id, label) => `<button class="btn sm ${_newsState.scope === id ? "" : "ghost"}" data-act="newsScope" data-v="${id}">${label}</button>`;
  const chBtns = [`<button class="btn sm ${_newsState.channel === "all" ? "" : "ghost"}" data-act="newsChannel" data-v="all">전체 채널</button>`]
    .concat(NEWS_CHANNELS.map((c) =>
      `<button class="btn sm ${_newsState.channel === c.user ? "" : "ghost"}" data-act="newsChannel" data-v="${c.user}">${esc(c.label)}</button>`))
    .join("");  const newsCard = `<div class="card">
    <h2>6종목 뉴스 <span class="hint">${items.length}건 · KST 최신순</span></h2>
    <div class="row" style="margin-bottom:8px">${scopeBtn("watch", "6종목만")}${scopeBtn("all", "전체")}</div>
    <div class="row" style="margin-bottom:6px">${chBtns}</div>
    ${listHtml}
    <div class="note">제목·요약에 6종목 이름·티커가 닿은 기사만 남기고, 광고·청산지도·숫자 도배·중복은 걸렀어요. 원문 확인은 링크로 하세요.</div>
  </div>`;

  /* ---- ③ 4대 채널 요약 ---- */
  /* 채널별 최근 정리된 발언(광고·도배만 걸러 낸 것 중 최신 2건)을 원장에서 바로 뽑는다. */
  const byChan = D.chanRecent || {};
  let chHtml;
  if (D.channels.length) {
    chHtml = D.channels.map((c) => {
      const tone = c.tone || "근거 부족";
      const cls = tone === "긍정 우위" ? "buy" : tone === "부정 우위" ? "sell" : "hold";
      const recent = (byChan[c.username] || []).slice(0, 2);
      const lines = recent.length
        ? recent.map((it) => {
            const t = esc(String(it._clean || "").slice(0, 80));
            const u = it.url && /^https?:/.test(it.url) ? it.url : "";
            const inner = u ? `<a href="${esc(u)}" target="_blank" rel="noopener" style="color:var(--tx);text-decoration:none">${t}</a>` : t;
            return `<li style="margin:2px 0">${inner} <span class="note" style="display:inline">${esc(newsTimeKST(it.published_at))}</span></li>`;
          }).join("")
        : `<li class="note" style="list-style:none;margin-left:-16px">최근 48시간에 정리해 보여 줄 발언이 없어요.</li>`;
      return `<div style="padding:9px 0;border-bottom:1px solid var(--line)">
        <div class="row" style="justify-content:space-between;align-items:baseline;gap:6px">
          <b style="font-size:13.5px">${esc(c.channel)}</b>
          <span class="note" style="margin:0">최근 7일 ${N(c.messages)}건 · 긍정 ${N(c.bull_hits)} / 부정 ${N(c.bear_hits)} · <span class="${cls}">${esc(tone)}</span></span>
        </div>
        <ul style="margin:5px 0 0 16px;padding:0;font-size:12.5px">${lines}</ul>
      </div>`;
    }).join("");
  } else {
    chHtml = `<div class="empty">채널 톤 지표를 못 받았어요${D.ci && D.ci.error ? " (" + esc(D.ci.error) + ")" : ""}</div>`;
  }
  const ciLine = D.ci && D.ci.score != null
    ? `<div class="kpi" style="margin-top:8px">
         <div><small>역발상 지수</small><b>${N(D.ci.score).toFixed(1)}</b></div>
         <div><small>구간</small><b>${esc(D.ci.zone || "—")}</b></div>
       </div>
       ${D.ci.guide ? `<div class="note">${esc(D.ci.guide)}</div>` : ""}
       <div class="note" style="opacity:.75">기준 ${esc(String(D.ci.generated_at || "—").replace("T", " ").slice(0, 16))} · ${esc(D.ci.disclaimer || "참고 지표입니다.")}</div>`
    : "";
  const channelCard = `<div class="card">
    <h2>4대 채널 요약 <span class="hint">차분남·지텐·자산제곱·코봉</span></h2>
    ${chHtml}${ciLine}
  </div>`;

  /* ---- ④ 타점 관점 ---- */
  const sigByChannel = {};
  const rsiRows = [];
  if (D.radar && Array.isArray(D.radar.items)) {
    for (const r of D.radar.items) {
      if (!r || typeof r !== "object") continue; /* 261220-2255A 깨진 종목 항목이 타점 화면 전체를 죽임 방지 */
      const rsi = Math.max(0, Math.min(100, N(r.rsi))); /* 261220-2255A RSI 범위 밖 값 방지 */
      rsiRows.push({ name: r.name || r.sym, sym: r.sym, rsi, trend: r.trend, stop: r.stop_loss });
      for (const s of (Array.isArray(r.signals) ? r.signals : [])) { /* 261220-2255A 신호가 문자열이면 글자 단위로 쪼개짐 방지 */
        const m = String(s).match(/^\[(.+?)\]\s*(.*)$/);
        const who = m ? m[1] : "공통";
        const txt = m ? m[2] : String(s);
        (sigByChannel[who] = sigByChannel[who] || []).push(`${r.name || r.sym}: ${txt}`);
      }
    }
  }
  const sigKeys = Object.keys(sigByChannel);
  let sigHtml;
  if (sigKeys.length) {
    sigHtml = sigKeys.map((k) => `<div style="padding:6px 0;border-bottom:1px solid var(--line)">
      <b style="font-size:13px">${esc(k)}</b>
      <ul style="margin:4px 0 0 16px;padding:0;font-size:12.5px;color:var(--tx)">${sigByChannel[k].map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
    </div>`).join("");
  } else {
    sigHtml = `<div class="empty">지금은 채널 타점 신호가 없어요(레이더 신호 0건).</div>`;
  }
  const noSig = NEWS_CHANNELS.filter((c) => !sigKeys.includes(c.label)).map((c) => c.label);
  /* 받침 유무에 따라 '은/는' 을 고른다 (예: 코봉은 / 지텐은 / 자산제곱은 / 차분남은) */
  const josa = (word) => {
    const s = String(word || "");
    const ch = s.charCodeAt(s.length - 1);
    if (ch < 0xac00 || ch > 0xd7a3) return "는";
    return (ch - 0xac00) % 28 === 0 ? "는" : "은";
  };
  const noSigTxt = noSig.length
    ? `${noSig.join("·")}${josa(noSig[noSig.length - 1])} 오늘 신호가 없어요(없는 신호는 만들지 않습니다).`
    : "";
  const rsiHtml = rsiRows.length ? `<div class="scroll"><table>
      <tr><th>종목</th><th>RSI</th><th>주봉 추세</th><th>손절선</th></tr>
      ${rsiRows.map((r) => {
        const cls = r.rsi >= 70 ? "sell" : r.rsi <= 30 ? "buy" : "";
        const up = r.trend === "UP";
        return `<tr><td>${esc(r.name)}</td><td class="${cls}">${r.rsi ? r.rsi.toFixed(1) : "—"}</td>
          <td class="${up ? "buy" : "sell"}">${up ? "▲상승" : r.trend ? "▼하락" : "—"}</td>
          <td>${r.stop ? N(r.stop).toLocaleString("ko-KR", { maximumFractionDigits: 2 }) : "—"}</td></tr>`;
      }).join("")}
    </table></div>` : "";
  const sigCard = `<div class="card">
    <h2>타점 관점 <span class="hint">레이더 신호 · 채널별</span></h2>
    ${sigHtml}
    ${noSigTxt ? `<div class="note">${esc(noSigTxt)}</div>` : ""}
    ${rsiHtml}
    <div class="note">기준 ${esc((D.radar && D.radar.ts) || "—")} · 참고용이지 매수·매도 지시가 아니에요.</div>
  </div>`;

  out.innerHTML = noiseCard + newsCard + channelCard + sigCard;
  if (typeof isInvestUiSlim === "function" && isInvestUiSlim() && typeof homeBriefLines === "function") {
    const bl = homeBriefLines();
    if (bl.length) {
      out.insertAdjacentHTML("afterbegin", `<div class="card"><h2>1분 브리프 <span class="hint">홈에서 이동</span></h2><div class="note" style="white-space:pre-wrap;line-height:1.6">${esc(bl.join("\n"))}</div></div>`);
    }
  }
}

function renderNews() {
  setTimeout(() => {
    if (!_newsState.ts) loadNews(); else paintNews();
    /* 기존 '시세·공포탐욕' 화면은 접어 두고 필요할 때만 부른다(기능을 잃지 않게). */
    const wrap = el("mktWrap");
    if (wrap && !wrap.dataset.bound) {
      wrap.dataset.bound = "1";
      wrap.addEventListener("toggle", () => {
        if (wrap.open && typeof loadMarket === "function") loadMarket();
      });
    }
  }, 0);
  return `
  <div class="card">
    <h2>뉴스·채널 <span class="hint">노이즈 제거 · 4대 채널</span></h2>
    <div class="row">
      <button class="btn sm" data-act="newsReload">새로고침</button>
    </div>
    <div class="note">수집 원장에서 6종목과 직접 닿은 기사만 KST 시간순으로 보여 주고, 4대 채널 톤과 레이더 타점 신호를 함께 붙여요.</div>
  </div>
  <div id="newsOut"></div>
  <details id="mktWrap" style="margin-top:4px">
    <summary>시세·공포탐욕·레버리지 ETF RSI 보기</summary>
    <div id="mktOut"></div>
  </details>`;
}

function _newsBtnVal(b) { try { return (b && b.dataset && typeof b.dataset.v === "string") ? b.dataset.v.trim() : ""; } catch (e) { return ""; } } /* 261221-1830A 모르는 범위·채널 버튼값은 현재 화면 유지하고 무시, 뉴스 수집·투자판단 아님 */
Object.assign(ACT, {
  newsReload: () => { _newsState.ts = 0; loadNews(); },
  newsScope: (b) => { const v = _newsBtnVal(b).toLowerCase(); if (v !== "watch" && v !== "all") return; _newsState.scope = v; paintNews(); },
  newsChannel: (b) => { const v = _newsBtnVal(b); const ok = v.toLowerCase() === "all" || (Array.isArray(_newsData.channels) && _newsData.channels.some((c) => c && typeof c.user === "string" && c.user.trim() === v)); if (!ok) return; _newsState.channel = v.toLowerCase() === "all" ? "all" : v; paintNews(); }
});

/* ===== 12-macro.js ===== */
/* ============================================================
   261218-9961 · 투자앱 세계은행·거시경제 지표 카드 (독립 모듈 12-macro.js)
   - #tab-charts 안의 #invest-macro-card-root 에 직접 그린다.
   - 데이터: /api/investment/macro
       세계은행(World Bank) Open Data API — 실질이자율·소비자물가·공식환율·GDP 성장률(한국·미국, 연간)
       Frankfurter(ECB) USD/KRW 최근 30일 · Yahoo Finance(VIX·미 10년물·S&P500·금·WTI) · Alternative.me 공포탐욕
   - 외부 바로가기 링크 없음. 숫자·추세 차트(SVG)·요약을 앱 안에 그대로 보여 준다.
   - 정보 표시 전용(매매 판단 아님).
   ============================================================ */
(function () {
  'use strict';
  if (window.__investMacroLoaded) return;
  window.__investMacroLoaded = true;

  var API = '/api/investment/macro';
  var ROOT_ID = 'invest-macro-card-root';
  var STYLE_ID = 'invest-macro-style';
  var refreshTimer = null;
  var inFlight = false;

  /* ---------------------------------------------------------------- 공통 */
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) {
    return typeof v === 'number' && isFinite(v);
  }
  function fx(v, d) {
    return isNum(v) ? v.toFixed(d == null ? 2 : d) : '—';
  }
  function fint(v) {
    return isNum(v) ? Math.round(v).toLocaleString('ko-KR') : '—';
  }
  function frate(v) {
    if (!isNum(v)) return '—';
    try {
      return v.toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    } catch (e) {
      return v.toFixed(2);
    }
  }
  function chgHtml(delta, digits, suffix) {
    if (!isNum(delta)) return '';
    var cls = delta > 0 ? 'up' : (delta < 0 ? 'down' : 'flat');
    var arrow = delta > 0 ? '▲' : (delta < 0 ? '▼' : '–');
    return '<span class="im-chg ' + cls + '">' + arrow + ' ' +
      Math.abs(delta).toFixed(digits == null ? 2 : digits) + (suffix || '') + '</span>';
  }
  function kstShort(iso) {
    // "2026-12-18T14:05:00+09:00" -> "12-18 14:05"
    var s = String(iso || '');
    var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(s);
    if (!m) return s.slice(0, 16);
    return m[2] + '-' + m[3] + ' ' + m[4] + ':' + m[5];
  }
  function shortDate(d) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(d || ''));
    return m ? (m[2] + '-' + m[3]) : String(d || '');
  }

  /* ---------------------------------------------------------------- SVG 차트 */
  function lineChart(seriesList, opts) {
    opts = opts || {};
    var W = 200, H = 60, padX = 6, padT = 8, padB = 8;
    var allYears = [], allVals = [];
    seriesList.forEach(function (s) {
      (s.points || []).forEach(function (p) {
        if (p.year != null && allYears.indexOf(p.year) < 0) allYears.push(p.year);
        if (isNum(p.value)) allVals.push(p.value);
      });
    });
    if (allVals.length < 2) {
      return '<div class="im-nochart">추이 자료가 아직 없어요</div>';
    }
    allYears.sort(function (a, b) { return a - b; });
    var mn = Math.min.apply(null, allVals);
    var mx = Math.max.apply(null, allVals);
    if (mn === mx) { mn -= 1; mx += 1; }
    var span = mx - mn;
    var lo = mn - span * 0.14;
    var hi = mx + span * 0.14;
    function X(year) {
      if (allYears.length < 2) return W / 2;
      var i = allYears.indexOf(year);
      return padX + (W - padX * 2) * (i / (allYears.length - 1));
    }
    function Y(v) {
      return padT + (H - padT - padB) * (1 - (v - lo) / (hi - lo));
    }
    var out = '<svg class="im-svg" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true" focusable="false">';
    if (lo < 0 && hi > 0) {
      var y0 = Y(0).toFixed(1);
      out += '<line class="im-zero" x1="' + padX + '" x2="' + (W - padX) + '" y1="' + y0 + '" y2="' + y0 + '"/>';
    }
    seriesList.forEach(function (s) {
      var pts = (s.points || []).filter(function (p) { return isNum(p.value); });
      if (!pts.length) return;
      var coords = pts.map(function (p) { return X(p.year).toFixed(1) + ',' + Y(p.value).toFixed(1); });
      if (opts.area && pts.length > 1) {
        var base = (H - padB).toFixed(1);
        out += '<polygon class="im-area" points="' + X(pts[0].year).toFixed(1) + ',' + base + ' '
          + coords.join(' ') + ' ' + X(pts[pts.length - 1].year).toFixed(1) + ',' + base + '"/>';
      }
      out += '<polyline class="im-line ' + (s.cls || '') + '" fill="none" points="' + coords.join(' ')
        + '" vector-effect="non-scaling-stroke"/>';
      var last = pts[pts.length - 1];
      out += '<circle class="im-dot ' + (s.cls || '') + '" cx="' + X(last.year).toFixed(1)
        + '" cy="' + Y(last.value).toFixed(1) + '" r="2.4"/>';
    });
    out += '</svg>';
    if (opts.xlab && allYears.length > 1) {
      out += '<div class="im-xlab"><span>' + esc(String(allYears[0]).slice(2)) + '년</span><span>'
        + esc(String(allYears[allYears.length - 1]).slice(2)) + '년</span></div>';
    }
    return out;
  }

  function wbPoints(c) {
    if (!c || !c.series) return [];
    return c.series.map(function (p) { return { year: p.year, value: p.value }; });
  }

  function legRow(c, cls) {
    if (!c || !c.latest) return '';
    return '<div class="im-leg-row"><i class="im-sw ' + cls + '"></i>'
      + '<span class="im-leg-name">' + esc(c.name || c.code) + '</span>'
      + '<span class="im-leg-val">' + fx(c.latest.value, 2) + '%</span>'
      + chgHtml(c.change, 2, '')
      + '<span class="im-leg-yr">' + esc(String((c.latest || {}).year || '').slice(2)) + '년</span></div>';
  }

  function wbYearNote(a, b) {
    // 두 나라의 최신 가용 연도가 다르면 작은 글씨로 알려 준다(세계은행은 나라별로 최신 연도가 다르다).
    if (a && b && a.latest && b.latest && a.latest.year !== b.latest.year) {
      return '<div class="im-tnote">' + esc(b.name || b.code) + ' ' + esc(b.latest.year) + '년 · '
        + esc(a.name || a.code) + ' ' + esc(a.latest.year) + '년 기준</div>';
    }
    return '';
  }

  function tileHead(label, sub) {
    return '<div class="im-th"><span class="im-tk">' + esc(label) + '</span>'
      + '<span class="im-ts">' + esc(sub || '') + '</span></div>';
  }

  function tileEmpty(label, sub) {
    return '<div class="im-tile"><div class="im-th"><span class="im-tk">' + esc(label) + '</span>'
      + '<span class="im-ts">' + esc(sub || '') + '</span></div>'
      + '<div class="im-tv">—</div><div class="im-tc">자료를 받지 못했어요</div></div>';
  }

  /* ---------------------------------------------------------------- 타일 4종 */
  function tileInterest(d) {
    if (!d || !d.ok) return tileEmpty('금리', '실질이자율');
    var c = d.countries || {};
    var kor = c.KOR, usa = c.USA;
    var us10y = d.us10y;
    var main, cap;
    if (us10y && isNum(us10y.value)) {
      main = fx(us10y.value, 2) + '<small>%</small>';
      cap = '미 10년물 수익률 · ' + esc(us10y.date || '');
    } else if (kor && kor.latest) {
      main = fx(kor.latest.value, 2) + '<small>%</small>';
      cap = '한국 실질이자율 · ' + esc(kor.latest.year) + '년';
    } else {
      main = '—'; cap = '금리 자료 없음';
    }
    var chart = lineChart([
      { cls: 'im-a', points: wbPoints(kor) },
      { cls: 'im-b', points: wbPoints(usa) }
    ], { xlab: true });
    return '<div class="im-tile">' + tileHead('금리', '실질이자율·미 10년물')
      + '<div class="im-tv">' + main + '</div>'
      + '<div class="im-tc">' + cap + (us10y && isNum(us10y.change_pct) ? ' ' + chgHtml(us10y.change_pct, 2, '%') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + legRow(kor, 'im-a') + legRow(usa, 'im-b') + '</div>'
      + wbYearNote(kor, usa) + '</div>';
  }

  function tileInflation(d) {
    if (!d || !d.ok) return tileEmpty('물가', '소비자물가');
    var c = d.countries || {};
    var kor = c.KOR, usa = c.USA;
    var headVal = '—', cap = '물가 자료 없음';
    if (kor && kor.latest) {
      headVal = fx(kor.latest.value, 2) + '<small>%</small>';
      cap = '한국 소비자물가 · ' + esc(kor.latest.year) + '년';
    }
    var chart = lineChart([
      { cls: 'im-a', points: wbPoints(kor) },
      { cls: 'im-b', points: wbPoints(usa) }
    ], { xlab: true });
    return '<div class="im-tile">' + tileHead('물가', '소비자물가 상승률')
      + '<div class="im-tv">' + headVal + '</div>'
      + '<div class="im-tc">' + cap + (kor && isNum(kor.change) ? ' ' + chgHtml(kor.change, 2, '%p') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + legRow(kor, 'im-a') + legRow(usa, 'im-b') + '</div>'
      + wbYearNote(kor, usa) + '</div>';
  }

  function tileGdp(d) {
    if (!d || !d.ok) return tileEmpty('GDP', '성장률');
    var c = d.countries || {};
    var kor = c.KOR, usa = c.USA;
    var headVal = '—', cap = 'GDP 자료 없음';
    if (kor && kor.latest) {
      headVal = fx(kor.latest.value, 2) + '<small>%</small>';
      cap = '한국 GDP 성장률 · ' + esc(kor.latest.year) + '년';
    }
    var chart = lineChart([
      { cls: 'im-a', points: wbPoints(kor) },
      { cls: 'im-b', points: wbPoints(usa) }
    ], { xlab: true });
    return '<div class="im-tile">' + tileHead('GDP', '실질 성장률')
      + '<div class="im-tv">' + headVal + '</div>'
      + '<div class="im-tc">' + cap + (kor && isNum(kor.change) ? ' ' + chgHtml(kor.change, 2, '%p') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + legRow(kor, 'im-a') + legRow(usa, 'im-b') + '</div>'
      + wbYearNote(kor, usa) + '</div>';
  }

  function tileFx(d) {
    if (!d || !d.ok) return tileEmpty('환율', 'USD/KRW');
    var live = d.live;
    var wb = d.worldbank || {};
    var kor = (wb.countries || {}).KOR;
    var main = '—', cap = '환율 자료 없음';
    if (live && isNum(live.rate)) {
      main = frate(live.rate) + '<small>원</small>';
      cap = 'USD/KRW · ' + esc(live.date || '');
    }
    var chart = '';
    if (live && live.series && live.series.length > 1) {
      chart = lineChart([{
        cls: 'im-a',
        points: live.series.map(function (p) { return { year: p.date, value: p.value }; })
      }], { area: true });
      // 날짜 x축(시작~끝)
      chart += '<div class="im-xlab"><span>' + esc(shortDate(live.series[0].date)) + '</span><span>'
        + esc(shortDate(live.series[live.series.length - 1].date)) + '</span></div>';
    } else {
      chart = '<div class="im-nochart">추이 자료가 아직 없어요</div>';
    }
    var leg = '';
    if (live && isNum(live.change)) {
      leg += '<div class="im-leg-row"><span class="im-leg-name">전일 대비</span>'
        + '<span class="im-leg-val">' + (live.change > 0 ? '+' : '') + fx(live.change, 2) + '원</span>'
        + chgHtml(live.change_pct, 2, '%') + '</div>';
    }
    if (kor && kor.latest) {
      leg += '<div class="im-leg-row"><i class="im-sw im-b"></i>'
        + '<span class="im-leg-name">연평균</span>'
        + '<span class="im-leg-val">' + fint(kor.latest.value) + '원</span>'
        + '<span class="im-leg-yr">' + esc(String(kor.latest.year).slice(2)) + '년</span></div>';
    }
    return '<div class="im-tile">' + tileHead('환율', 'USD/KRW')
      + '<div class="im-tv">' + main + '</div>'
      + '<div class="im-tc">' + cap + (live && isNum(live.change_pct) ? ' ' + chgHtml(live.change_pct, 2, '%') : '') + '</div>'
      + '<div class="im-tchart">' + chart + '</div>'
      + '<div class="im-tleg">' + leg + '</div></div>';
  }

  /* ---------------------------------------------------------------- 리스크 */
  function riskCell(label, value, subHtml) {
    return '<div class="im-rm"><span class="im-rm-k">' + esc(label) + '</span>'
      + '<span class="im-rm-v">' + value + '</span>'
      + '<span class="im-rm-c">' + (subHtml || '&nbsp;') + '</span></div>';
  }


  /* 시장 온도 지수 (261217-IB09): VIX 40 · 공포탐욕 40 · Forward P/E 20 가중.
     Forward P/E 는 무료 수집 경로(Yahoo quoteSummary)가 인증을 요구해 현재 미수집이며,
     값이 없을 때는 남은 두 지표 가중치를 비율 그대로 재배분하고 화면에 그 사실을 적는다.
     VIX 점수는 기존 시장온도 수집기와 같은 12~35 구간을 100~0 으로 뒤집어 쓴다. */
  function clamp100(v) { return Math.max(0, Math.min(100, v)); }
  function tempCalc(vixVal, fngVal, fpeVal) {
    var parts = [];
    if (isNum(vixVal)) parts.push({ k: 'VIX', w: 40, score: clamp100((35 - vixVal) / 23 * 100) });
    if (isNum(fngVal)) parts.push({ k: '공포탐욕', w: 40, score: clamp100(fngVal) });
    if (isNum(fpeVal)) parts.push({ k: 'Forward P/E', w: 20, score: clamp100((fpeVal - 10) / 20 * 100) });
    if (!parts.length) return null;
    var wsum = parts.reduce(function (a, x) { return a + x.w; }, 0);
    var score = parts.reduce(function (a, x) { return a + x.score * x.w; }, 0) / wsum;
    var zone = score < 30 ? '냉각' : (score < 50 ? '안정' : (score < 70 ? '과열' : '극단과열'));
    return { score: Math.round(score * 10) / 10, zone: zone, parts: parts, weightSum: wsum };
  }
  function tempBlock(vix, fng) {
    var vixVal = (vix && isNum(vix.value)) ? vix.value : null;
    var fngVal = (fng && isNum(fng.value)) ? fng.value : null;
    var t = tempCalc(vixVal, fngVal, null);
    if (!t) return '';
    var date = (vix && vix.date) || (fng && fng.date) || '';
    var comp = t.parts.map(function (x) {
      return x.k + ' 점수 ' + Math.round(x.score) + ' (가중 ' + Math.round(x.w / t.weightSum * 100) + '%)';
    }).join(' · ');
    return '<div class="im-temp" role="img" aria-label="시장 온도 ' + t.score + '도 ' + esc(t.zone) + '">'
      + '<div class="im-temp-top"><span class="im-temp-k">시장 온도</span>'
      + '<span class="im-temp-v">' + t.score.toFixed(1) + '도 · ' + esc(t.zone) + '</span>'
      + (date ? '<span class="im-temp-date">기준 ' + esc(date) + '</span>' : '') + '</div>'
      + '<div class="im-temp-bar"><i class="im-temp-z1"></i><i class="im-temp-z2"></i>'
      + '<i class="im-temp-z3"></i><i class="im-temp-z4"></i>'
      + '<b class="im-temp-mark" style="left:' + t.score + '%"></b></div>'
      + '<div class="im-temp-lab"><span>0 냉각</span><span>30 안정</span><span>50 과열</span><span>70 극단과열</span></div>'
      + '<div class="im-temp-note">' + esc(comp) + ' · Forward P/E 미수집(무료 수집 경로 인증 필요)으로 가중치 재배분</div>'
      + '</div>';
  }

  /* 심리 비교 (261217-AX09): 공포탐욕·VIX 현재값을 1주·1달·1년 전과 나란히.
     과거 값은 목표 날짜 이전 가장 가까운 날을 쓰고, 없으면 미확인으로 적는다. */
  function agoPoint(series, days) { /* 261221-1627A 없는 날짜·배열 날짜가 다음달 값으로 비교됨 방지, 가격수집·투자판단 아님 */
    if (!Array.isArray(series) || !series.length) return null;
    var _dp = function (v) { if (typeof v !== 'string') return NaN; var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v.trim()); if (!m) return NaN; var d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])); return (d.getUTCFullYear() === +m[1] && d.getUTCMonth() === +m[2] - 1 && d.getUTCDate() === +m[3]) ? d.getTime() : NaN; };
    var last = series[series.length - 1];
    var base = _dp(last && last.date);
    if (!isFinite(base)) return null;
    var target = base - days * 86400000;
    var found = null;
    for (var i = 0; i < series.length; i++) {
      var ts = _dp(series[i] && series[i].date);
      if (isFinite(ts) && ts <= target && isNum(series[i].value)) found = series[i];
    }
    return found;
  }
  function sentRow(label, item, digits) {
    if (!item || !isNum(item.value)) {
      return '<div class="im-sent-row"><span class="im-sent-k">' + esc(label) + '</span>'
        + '<span class="im-sent-v">미확인</span></div>';
    }
    var spans = [[7, '1주 전'], [30, '1달 전'], [365, '1년 전']].map(function (sp) {
      var p = agoPoint(item.series, sp[0]);
      if (!p) return '<span class="im-sent-c"><small>' + sp[1] + '</small>미확인</span>';
      var diff = item.value - p.value;
      var sign = diff > 0 ? '+' : '';
      return '<span class="im-sent-c"><small>' + sp[1] + ' ' + esc(shortDate(p.date)) + '</small>'
        + fx(p.value, digits) + ' <em>(' + sign + fx(diff, digits) + ')</em></span>';
    }).join('');
    return '<div class="im-sent-row"><span class="im-sent-k">' + esc(label) + '</span>'
      + '<span class="im-sent-now"><small>현재</small>' + fx(item.value, digits) + '</span>'
      + spans + '</div>';
  }
  function sentimentBlock(vix, fng) {
    return '<div class="im-sent"><div class="im-sent-top"><span class="im-sent-title">심리 비교</span>'
      + '<span class="im-sent-hint">괄호는 현재와의 차이 · 참고 지표, 매매 판단 아님</span></div>'
      + sentRow('공포탐욕', fng, 0)
      + sentRow('VIX', vix, 2)
      + '</div>';
  }

  function riskBlock(r) {
    if (!r || !r.ok) {
      return '<div class="im-risk"><div class="im-risk-top"><span class="im-risk-k">글로벌 리스크</span>'
        + '<span class="im-pill im-tone-neutral">미확인</span></div>'
        + '<div class="im-risk-sum">글로벌 리스크 자료를 받지 못했어요.</div></div>';
    }
    var it = r.items || {};
    var vix = it.vix, fng = it.fear_greed, us10y = it.us10y, sp = it.sp500, gold = it.gold, oil = it.oil;
    var cells = '';
    if (vix && isNum(vix.value)) {
      cells += riskCell('VIX', fx(vix.value, 2), chgHtml(vix.change_pct, 1, '%'));
    } else {
      cells += riskCell('VIX', '—', '');
    }
    if (fng && isNum(fng.value)) {
      cells += riskCell('공포탐욕', String(fng.value), esc(fng.label_ko || fng.label || ''));
    } else {
      cells += riskCell('공포탐욕', '—', '');
    }
    if (us10y && isNum(us10y.value)) {
      cells += riskCell('미 10년물', fx(us10y.value, 2) + '%', chgHtml(us10y.change, 3, '%p'));
    } else {
      cells += riskCell('미 10년물', '—', '');
    }
    if (sp && isNum(sp.value)) {
      cells += riskCell('S&P 500', fint(sp.value), chgHtml(sp.change_pct, 2, '%'));
    } else {
      cells += riskCell('S&P 500', '—', '');
    }
    if (gold && isNum(gold.value)) {
      cells += riskCell('금(온스)', '$' + fint(gold.value), chgHtml(gold.change_pct, 1, '%'));
    } else {
      cells += riskCell('금(온스)', '—', '');
    }
    if (oil && isNum(oil.value)) {
      cells += riskCell('WTI', '$' + fx(oil.value, 1), chgHtml(oil.change_pct, 1, '%'));
    } else {
      cells += riskCell('WTI', '—', '');
    }
    var tone = r.tone || 'neutral';
    var vixNote = '';
    if (vix && vix.series && vix.series.length > 1) {
      vixNote = '<div class="im-vixchart">' + lineChart([{
        cls: 'im-b',
        points: vix.series.slice(-24).map(function (p) { return { year: p.date, value: p.value }; })
      }], { area: true }).replace(/<div class="im-xlab">[\s\S]*?<\/div>/, '')
        + '<span class="im-vixcap">VIX 1개월</span></div>';
    }
    return '<div class="im-risk">'
      + '<div class="im-risk-top"><span class="im-risk-k">글로벌 리스크</span>'
      + '<span class="im-pill im-tone-' + esc(tone) + '">' + esc(r.level_ko || '보통') + '</span>'
      + '<span class="im-risk-hint">VIX·공포탐욕 기준</span></div>'
      + '<div class="im-risk-sum">' + esc(r.summary || '') + '</div>'
      + tempBlock(vix, fng)
      + sentimentBlock(vix, fng)
      + '<div class="im-risk-grid">' + cells + '</div>'
      + vixNote
      + '</div>';
  }

  /* ---------------------------------------------------------------- 렌더 */
  function render(root, data) {
    var updated = data.fetched_at ? kstShort(data.fetched_at) : '';
    var staleNote = (String(data.cache || '').trim().toLowerCase() === 'stale') ? ' · 새 값 받는 중…' : ''; // 261221-0534A
    var html = '<section class="im-card" id="im-card" aria-labelledby="im-title">'
      + '<div class="im-head"><div class="im-head-l">'
      + '<span class="im-dot" aria-hidden="true"></span>'
      + '<span class="im-title" id="im-title">세계은행 거시지표</span>'
      + '<span class="im-badge">세계은행 Open Data</span></div>'
      + '<div class="im-updated">' + (updated ? ('갱신 ' + esc(updated) + ' · 6시간 캐시') : '') + esc(staleNote) + '</div></div>'
      + riskBlock(data.risk)
      + '<div class="im-grid">'
      + tileInterest(data.interest)
      + tileInflation(data.inflation)
      + tileFx(data.fx)
      + tileGdp(data.gdp)
      + '</div>'
      + '<div class="im-foot">출처: 세계은행 Open Data(연간, 최신 가용 연도) · Frankfurter(ECB) 환율'
      + ' · Yahoo Finance(VIX·미 10년물·지수·원자재) · Alternative.me(공포탐욕). 투자 판단이 아닌 참고용 지표입니다.</div>'
      + '</section>';
    root.innerHTML = html;
    root.setAttribute('data-im-state', 'ready');
  }

  function renderLoading(root) {
    root.innerHTML = '<section class="im-card im-placeholder"><div class="im-head"><div class="im-head-l">'
      + '<span class="im-dot" aria-hidden="true"></span><span class="im-title">세계은행 거시지표</span>'
      + '<span class="im-badge">세계은행 Open Data</span></div></div>'
      + '<div class="im-loadmsg">세계은행·거시지표를 불러오는 중…</div></section>';
    root.setAttribute('data-im-state', 'loading');
  }

  function renderError(root, detail) {
    if (root.getAttribute('data-im-state') === 'ready') return; // 이미 좋은 값이 있으면 그대로 둔다
    root.innerHTML = '<section class="im-card im-placeholder"><div class="im-head"><div class="im-head-l">'
      + '<span class="im-dot" aria-hidden="true"></span><span class="im-title">세계은행 거시지표</span>'
      + '<span class="im-badge">세계은행 Open Data</span></div></div>'
      + '<div class="im-loadmsg">거시지표를 불러오지 못했어요. 잠시 뒤 다시 시도합니다.'
      + (detail ? '<small>' + esc(String(detail).slice(0, 80)) + '</small>' : '') + '</div></section>';
    root.setAttribute('data-im-state', 'error');
  }

  function scheduleRetry(root, ms) {
    if (refreshTimer) clearTimeout(refreshTimer);
    refreshTimer = setTimeout(function () {
      refreshTimer = null;
      load(root);
    }, ms);
  }

  function load(root) {
    if (inFlight) return;
    inFlight = true;
    var url = API + '?_=' + Date.now();
    fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        inFlight = false;
        if (!data || !data.ok) {
          renderError(root, (data && data.error) || 'no data');
          scheduleRetry(root, 15000);
          return;
        }
        render(root, data);
        if (String(data.cache || '').trim().toLowerCase() === 'stale' || data.refreshing) scheduleRetry(root, 20000);
      })
      .catch(function (err) {
        inFlight = false;
        renderError(root, (err && err.message) || 'network');
        scheduleRetry(root, 20000);
      });
  }

  /* ---------------------------------------------------------------- 스타일 */
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#invest-macro-card-root{',
      '--im-card:#FFFFFF;--im-soft:#FBF8F1;--im-ink:#1B1913;--im-muted:#5C574B;--im-line:#DDD3BE;',
      '--im-a:#2F5D8C;--im-b:#A04A22;--im-area:rgba(47,93,140,.13);',
      '--im-up:#B3261E;--im-down:#1B64DA;',
      '--im-danger:#B3261E;--im-danger-bg:#FBEDEC;--im-warn:#8A5A00;--im-warn-bg:#FBF3DF;',
      '--im-calm:#2F5D3A;--im-calm-bg:#EDF4EE;--im-neutral:#2F5D8C;--im-neutral-bg:#EDF2F8;',
      'width:100%;max-width:100%;min-width:0;box-sizing:border-box;margin:0;color:var(--im-ink);',
      'font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard",sans-serif;',
      'line-height:1.4;letter-spacing:-.01em;-webkit-text-size-adjust:100%}',
      'html[data-theme="dark"] #invest-macro-card-root,html[data-ds-theme="dark"] #invest-macro-card-root{',
      '--im-card:#211E1A;--im-soft:#2B2721;--im-ink:#F2EDE3;--im-muted:#C9C2B2;--im-line:#453E33;',
      '--im-a:#9CC0E8;--im-b:#F0A37E;--im-area:rgba(156,192,232,.16);',
      '--im-up:#FCA5A5;--im-down:#9CC0E8;',
      '--im-danger:#FCA5A5;--im-danger-bg:#38211E;--im-warn:#F0C36D;--im-warn-bg:#38301C;',
      '--im-calm:#8FC49A;--im-calm-bg:#22301F;--im-neutral:#9CC0E8;--im-neutral-bg:#1F2A38}',
      'html[data-dt="toss"] #invest-macro-card-root{',
      '--im-card:var(--dt-card);--im-soft:var(--dt-card2);--im-ink:var(--dt-ink);--im-muted:var(--dt-ink2);',
      '--im-line:var(--dt-line);--im-a:var(--dt-accent);--im-b:var(--dt-up);--im-area:rgba(27,100,218,.12);',
      '--im-up:var(--dt-up);--im-down:var(--dt-down);',
      '--im-danger:var(--dt-up);--im-danger-bg:rgba(216,35,42,.10);--im-warn:var(--dt-warn);--im-warn-bg:rgba(255,196,107,.14);',
      '--im-calm:var(--dt-down);--im-calm-bg:rgba(27,100,218,.10);--im-neutral:var(--dt-accent);--im-neutral-bg:var(--dt-accent-soft)}',
      'html[data-dt="toss"][data-dt-mode="dark"] #invest-macro-card-root{--im-area:rgba(111,168,255,.16)}',
      '#invest-macro-card-root *{box-sizing:border-box}',
      '#invest-macro-card-root .im-card{background:var(--im-card);color:var(--im-ink);border:1px solid var(--im-line);',
      'border-top:3px solid var(--im-a);border-radius:16px;padding:14px;box-shadow:0 2px 10px rgba(90,70,40,.07);',
      'width:100%;max-width:100%;min-width:0;overflow:hidden}',
      'html[data-dt="toss"] #invest-macro-card-root .im-card{border-radius:var(--dt-radius);border-color:var(--dt-line);',
      'border-top-color:var(--dt-accent);box-shadow:var(--dt-shadow)}',
      '#invest-macro-card-root .im-head{display:flex;align-items:center;justify-content:space-between;gap:6px 8px;',
      'flex-wrap:wrap;margin:0 0 10px;padding:0 0 8px;border-bottom:1.5px dashed var(--im-line)}',
      '#invest-macro-card-root .im-head-l{display:flex;align-items:center;gap:7px;min-width:0;flex-wrap:wrap}',
      '#invest-macro-card-root .im-dot{width:9px;height:9px;border-radius:50%;border:2px solid var(--im-a);',
      'background:var(--im-card);flex:0 0 auto}',
      '#invest-macro-card-root .im-title{font-size:16px;font-weight:800;letter-spacing:-.02em;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-badge{font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;',
      'background:var(--im-neutral-bg);color:var(--im-neutral);border:1px solid var(--im-line);white-space:nowrap}',
      '#invest-macro-card-root .im-updated{font-size:11.5px;color:var(--im-muted);white-space:nowrap}',
      /* 글로벌 리스크 */
      '#invest-macro-card-root .im-risk{background:var(--im-soft);border:1px solid var(--im-line);border-radius:12px;',
      'padding:10px 11px;margin:0 0 9px;min-width:0}',
      '#invest-macro-card-root .im-risk-top{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-macro-card-root .im-risk-k{font-size:13px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-risk-hint{font-size:10.5px;color:var(--im-muted);white-space:nowrap}',
      '#invest-macro-card-root .im-pill{font-size:11px;font-weight:800;padding:2px 8px;border-radius:999px;',
      'white-space:nowrap;border:1px solid transparent}',
      '#invest-macro-card-root .im-tone-danger{background:var(--im-danger-bg);color:var(--im-danger);border-color:var(--im-danger)}',
      '#invest-macro-card-root .im-tone-warn{background:var(--im-warn-bg);color:var(--im-warn);border-color:var(--im-warn)}',
      '#invest-macro-card-root .im-tone-calm{background:var(--im-calm-bg);color:var(--im-calm);border-color:var(--im-calm)}',
      '#invest-macro-card-root .im-tone-neutral{background:var(--im-neutral-bg);color:var(--im-neutral);border-color:var(--im-neutral)}',
      '#invest-macro-card-root .im-risk-sum{font-size:12px;line-height:1.5;color:var(--im-muted);margin:5px 0 0;',
      'word-break:keep-all;overflow-wrap:anywhere}',
      '#invest-macro-card-root .im-risk-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;margin-top:8px}',
      '#invest-macro-card-root .im-rm{background:var(--im-card);border:1px solid var(--im-line);border-radius:9px;',
      'padding:6px 7px;min-width:0;display:flex;flex-direction:column;gap:1px}',
      '#invest-macro-card-root .im-rm-k{font-size:10px;font-weight:700;color:var(--im-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-rm-v{font-size:13px;font-weight:800;color:var(--im-ink);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-rm-c{font-size:10px;font-weight:700;color:var(--im-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-rm-c .im-chg{font-size:10px;margin-left:0}',
      '#invest-macro-card-root .im-vixchart{display:flex;align-items:center;gap:8px;margin-top:7px;min-width:0}',
      '#invest-macro-card-root .im-vixchart .im-svg{flex:1 1 auto;height:30px;min-width:0}',
      '#invest-macro-card-root .im-vixcap{font-size:10px;font-weight:700;color:var(--im-muted);white-space:nowrap;flex:0 0 auto}',
      '#invest-macro-card-root .im-temp{margin-top:8px;background:var(--im-card);border:1px solid var(--im-line);border-radius:9px;padding:7px 8px;min-width:0}',
      '#invest-macro-card-root .im-temp-top{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-macro-card-root .im-temp-k{font-size:12px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-temp-v{font-size:13px;font-weight:800;color:var(--im-ink);font-variant-numeric:tabular-nums;white-space:nowrap}',
      '#invest-macro-card-root .im-temp-date{font-size:10px;font-weight:600;color:var(--im-muted);white-space:nowrap;margin-left:auto}',
      '#invest-macro-card-root .im-temp-bar{position:relative;display:flex;height:8px;border-radius:99px;overflow:visible;margin-top:6px}',
      '#invest-macro-card-root .im-temp-bar i{display:block;height:100%}',
      '#invest-macro-card-root .im-temp-z1{width:30%;background:var(--im-calm-bg);border-radius:99px 0 0 99px}',
      '#invest-macro-card-root .im-temp-z2{width:20%;background:var(--im-neutral-bg)}',
      '#invest-macro-card-root .im-temp-z3{width:20%;background:var(--im-warn-bg)}',
      '#invest-macro-card-root .im-temp-z4{width:30%;background:var(--im-danger-bg);border-radius:0 99px 99px 0}',
      '#invest-macro-card-root .im-temp-mark{position:absolute;top:-3px;width:3px;height:14px;border-radius:2px;background:var(--im-ink);transform:translateX(-50%)}',
      '#invest-macro-card-root .im-temp-lab{display:flex;justify-content:space-between;gap:4px;font-size:9.5px;font-weight:600;color:var(--im-muted);margin-top:3px;white-space:nowrap;overflow:hidden}',
      '#invest-macro-card-root .im-sent{margin-top:8px;background:var(--im-soft);border:1px solid var(--im-line);border-radius:9px;padding:7px 8px;min-width:0}',
      '#invest-macro-card-root .im-sent-top{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-macro-card-root .im-sent-title{font-size:12px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-hint{font-size:9.5px;font-weight:600;color:var(--im-muted);word-break:keep-all}',
      '#invest-macro-card-root .im-sent-row{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;margin-top:5px;min-width:0;font-variant-numeric:tabular-nums}',
      '#invest-macro-card-root .im-sent-k{font-size:11px;font-weight:800;color:var(--im-ink);min-width:44px;white-space:nowrap}',
      '#invest-macro-card-root .im-sent-now{font-size:13px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-c{font-size:11px;font-weight:700;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-row small{display:block;font-size:9px;font-weight:600;color:var(--im-muted);white-space:nowrap}',
      '#invest-macro-card-root .im-sent-c em{font-style:normal;color:var(--im-muted);font-weight:600}',
      '#invest-macro-card-root .im-temp-note{font-size:10px;line-height:1.45;color:var(--im-muted);margin-top:3px;word-break:keep-all;overflow-wrap:anywhere}',
      /* 지표 타일 4종 */
      '#invest-macro-card-root .im-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;min-width:0}',
      '@media (min-width:640px){#invest-macro-card-root .im-grid{grid-template-columns:repeat(4,minmax(0,1fr))}',
      '#invest-macro-card-root .im-risk-grid{grid-template-columns:repeat(6,minmax(0,1fr))}}',
      '#invest-macro-card-root .im-tile{background:var(--im-soft);border:1px solid var(--im-line);border-radius:12px;',
      'padding:9px 9px 8px;min-width:0;display:flex;flex-direction:column;gap:2px}',
      '#invest-macro-card-root .im-th{display:flex;align-items:baseline;justify-content:space-between;gap:4px;min-width:0}',
      '#invest-macro-card-root .im-tk{font-size:12.5px;font-weight:800;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-ts{font-size:10px;font-weight:600;color:var(--im-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}',
      '#invest-macro-card-root .im-tv{font-size:23px;font-weight:800;letter-spacing:-.03em;color:var(--im-ink);',
      'line-height:1.15;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '#invest-macro-card-root .im-tv small{font-size:13px;font-weight:700;color:var(--im-muted);margin-left:1px;letter-spacing:0}',
      '#invest-macro-card-root .im-tc{font-size:10.5px;font-weight:600;color:var(--im-muted);line-height:1.35;',
      'word-break:keep-all;overflow-wrap:anywhere;min-height:14px}',
      '#invest-macro-card-root .im-tc .im-chg{font-size:10.5px}',
      '#invest-macro-card-root .im-tchart{margin-top:4px;min-width:0}',
      '#invest-macro-card-root .im-svg{display:block;width:100%;height:auto;overflow:visible}',
      '#invest-macro-card-root .im-line{stroke-width:2;stroke-linecap:round;stroke-linejoin:round}',
      '#invest-macro-card-root .im-line.im-a{stroke:var(--im-a)}',
      '#invest-macro-card-root .im-line.im-b{stroke:var(--im-b)}',
      '#invest-macro-card-root .im-dot.im-a{fill:var(--im-a)}',
      '#invest-macro-card-root .im-dot.im-b{fill:var(--im-b)}',
      '#invest-macro-card-root .im-area{fill:var(--im-area);stroke:none}',
      '#invest-macro-card-root .im-zero{stroke:var(--im-line);stroke-width:1;stroke-dasharray:3 3}',
      '#invest-macro-card-root .im-nochart{font-size:10.5px;color:var(--im-muted);padding:12px 0;text-align:center}',
      '#invest-macro-card-root .im-xlab{display:flex;justify-content:space-between;font-size:9.5px;color:var(--im-muted);',
      'margin-top:1px;font-variant-numeric:tabular-nums;line-height:1.2}',
      '#invest-macro-card-root .im-tleg{display:flex;flex-direction:column;gap:1px;margin-top:3px;min-width:0}',
      '#invest-macro-card-root .im-tnote{font-size:9.5px;font-weight:600;color:var(--im-muted);line-height:1.35;margin-top:2px;word-break:keep-all}',
      '#invest-macro-card-root .im-leg-row{display:flex;align-items:center;gap:4px;min-width:0;font-size:10.5px;line-height:1.4}',
      '#invest-macro-card-root .im-sw{width:7px;height:7px;border-radius:2px;flex:0 0 auto}',
      '#invest-macro-card-root .im-sw.im-a{background:var(--im-a)}',
      '#invest-macro-card-root .im-sw.im-b{background:var(--im-b)}',
      '#invest-macro-card-root .im-leg-name{font-weight:700;color:var(--im-ink);white-space:nowrap}',
      '#invest-macro-card-root .im-leg-val{margin-left:auto;font-weight:800;color:var(--im-ink);',
      'font-variant-numeric:tabular-nums;white-space:nowrap}',
      '#invest-macro-card-root .im-leg-yr{font-size:9px;color:var(--im-muted);white-space:nowrap;flex:0 0 auto}',
      '#invest-macro-card-root .im-chg{font-size:10.5px;font-weight:800;white-space:nowrap;font-variant-numeric:tabular-nums}',
      '#invest-macro-card-root .im-chg.up{color:var(--im-up)}',
      '#invest-macro-card-root .im-chg.down{color:var(--im-down)}',
      '#invest-macro-card-root .im-chg.flat{color:var(--im-muted)}',
      '#invest-macro-card-root .im-foot{font-size:10.5px;color:var(--im-muted);line-height:1.5;margin-top:9px;',
      'padding-top:7px;border-top:1px dashed var(--im-line);word-break:keep-all;overflow-wrap:anywhere}',
      '#invest-macro-card-root .im-loadmsg{font-size:13px;color:var(--im-muted);padding:14px 0 10px;line-height:1.5}',
      '#invest-macro-card-root .im-loadmsg small{display:block;font-size:11px;margin-top:4px;opacity:.8}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  /* ---------------------------------------------------------------- 시작 */
  function init() {
    injectStyle();
    var root = document.getElementById(ROOT_ID);
    if (!root) return;
    renderLoading(root);
    load(root);
  }

  window.InvestMacro = { tempCalc: tempCalc, reload: function () { var r = document.getElementById(ROOT_ID); if (r) load(r); } };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

/* ===== 13-kr-drawdown.js ===== */
/* ============================================================
   261217-AX14 · 코스피·코스닥·삼성전자 3종 낙폭 카드 + 국내 비중 자리
   - #tab-charts 안의 #invest-kr-drawdown-root 에 직접 그린다.
   - 데이터: /api/investment/kr-drawdown (Yahoo Finance, 실패 시 캐시 날짜 배지)
   - 정보 표시 전용(사라·팔라·목표가 판단 없음).
   ============================================================ */
(function () {
  'use strict';
  if (window.__investKrDrawdownLoaded) return;
  window.__investKrDrawdownLoaded = true;

  var API = '/api/investment/kr-drawdown';
  var ROOT_ID = 'invest-kr-drawdown-root';
  var STYLE_ID = 'invest-kr-drawdown-style';
  var WEIGHT_KEY = 'hermes_kr_asset_weight_pct';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) {
    return typeof v === 'number' && isFinite(v);
  }
  function fmtVal(v, digits, unit) {
    if (!isNum(v)) return '미확인';
    var dg = Math.max(0, Math.min(10, Math.floor(Number(digits) || 0))); /* 261220-2036A */
    var s; try { s = Number(v).toLocaleString('ko-KR', { minimumFractionDigits: dg, maximumFractionDigits: dg }); } catch (e) { s = String(v); }
    return unit === '원' ? (s + '원') : s;
  }
  function chgHtml(delta) {
    if (!isNum(delta)) return '<span class="kd-flat">미확인</span>';
    var cls = delta > 0 ? 'up' : (delta < 0 ? 'down' : 'flat');
    var arrow = delta > 0 ? '▲' : (delta < 0 ? '▼' : '–');
    return '<span class="kd-chg ' + cls + '">' + arrow + ' ' + Math.abs(delta).toFixed(2) + '%</span>';
  }
  function sparkSvg(series) {
    var pts = Array.isArray(series) ? series.filter(function (p) { return p && isNum(p.value); }) : []; /* 261220-2036A */
    if (pts.length < 2) return '<div class="kd-nochart">추이 자료 미확인</div>';
    var W = 180, H = 44, pad = 4;
    var vals = pts.map(function (p) { return p.value; });
    var mn = Math.min.apply(null, vals);
    var mx = Math.max.apply(null, vals);
    if (mn === mx) { mn -= 1; mx += 1; }
    var coords = pts.map(function (p, i) {
      var x = pad + (i / (pts.length - 1)) * (W - pad * 2);
      var y = pad + (1 - (p.value - mn) / (mx - mn)) * (H - pad * 2);
      return x.toFixed(1) + ',' + y.toFixed(1);
    });
    var last = pts[pts.length - 1].value;
    var first = pts[0].value;
    var color = last >= first ? '#16a34a' : '#e11d48';
    return '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" aria-hidden="true">'
      + '<polyline fill="none" stroke="' + color + '" stroke-width="1.8" points="' + coords.join(' ') + '"/>'
      + '</svg>';
  }

  function loadWeight() {
    try {
      var raw = localStorage.getItem(WEIGHT_KEY);
      if (typeof raw !== 'string' || !/^-?\d+(\.\d+)?$/.test(raw.trim())) return 20; /* 261221-1503A 16진·지수·공백 비중이 엉뚱한 값으로 보임 방지, 가격 수집·판단 아님 */
      var n = Number(raw.trim());
      if (!isFinite(n)) return 20;
      return Math.max(0, Math.min(100, Math.round(n * 10) / 10));
    } catch (e) {
      return 20;
    }
  }
  function saveWeight(v) {
    try {
      localStorage.setItem(WEIGHT_KEY, String(v));
    } catch (e) {}
  }

  function renderTile(item) {
    if (!item || !item.ok) {
      var title = (item && item.name) ? item.name : '국내 지표';
      var sym = (item && item.symbol) ? item.symbol : '';
      return '<div class="kd-tile">'
        + '<div class="kd-th"><span>' + esc(title) + ' <small>' + esc(sym) + '</small></span>'
        + '<span class="kd-badge kd-bad">수집 실패 · 미확인</span></div>'
        + '<div class="kd-val">미확인</div>'
        + '<div class="kd-sub">1년 고점 대비 낙폭: 미확인</div>'
        + '<div class="kd-meta">기준일: 미확인 · 출처: 미확인</div>'
        + '</div>';
    }
    var dd = isNum(item.drawdown_pct) ? (item.drawdown_pct.toFixed(2) + '%') : '미확인';
    var ddTone = isNum(item.drawdown_pct) && item.drawdown_pct <= -20 ? 'kd-dd-deep'
      : (isNum(item.drawdown_pct) && item.drawdown_pct <= -10 ? 'kd-dd-mid' : 'kd-dd-ok');
    var dateBadge = item.stale
      ? '<span class="kd-badge kd-warn">수집 실패 · 기준일 ' + esc(item.date || '미확인') + ' 캐시</span>'
      : '<span class="kd-badge kd-ok">기준일 ' + esc(item.date || '미확인') + '</span>';
    return '<div class="kd-tile">'
      + '<div class="kd-th"><span>' + esc(item.name) + ' <small>' + esc(item.symbol) + '</small></span>' + dateBadge + '</div>'
      + '<div class="kd-row"><span class="kd-val">' + esc(fmtVal(item.value, item.digits, item.unit)) + '</span>' + chgHtml(item.change_pct) + '</div>'
      + '<div class="kd-dd ' + ddTone + '">1년 고점 대비 낙폭 <b>' + esc(dd) + '</b></div>'
      + '<div class="kd-sub">1년 최고 ' + esc(fmtVal(item.peak_52w, item.digits, item.unit))
      + (item.peak_date ? (' (' + esc(item.peak_date) + ')') : '') + '</div>'
      + '<div class="kd-spark">' + sparkSvg(item.series) + '</div>'
      + '<div class="kd-meta">출처: ' + esc(item.source || 'Yahoo Finance') + '</div>'
      + '</div>';
  }

  function render(root, data) {
    var items = (data && data.items) || {};
    var order = ['kospi', 'kosdaq', 'samsung'];
    var tiles = order.map(function (k) { return renderTile(items[k]); }).join('');
    var w = loadWeight();
    var rest = Math.round((100 - w) * 10) / 10;
    var staleTop = (data && data.stale)
      ? '<span class="kd-badge kd-warn">일부 국내 수집 실패 · 캐시 날짜 표시</span>'
      : '<span class="kd-badge kd-ok">국내 3종 정상</span>';

    try { root.innerHTML = ''
      + '<section class="kd-card" id="kd-card" aria-labelledby="kd-title">'
      + '  <div class="kd-head">'
      + '    <div class="kd-head-l"><span class="kd-dot" aria-hidden="true"></span>'
      + '      <span class="kd-title" id="kd-title">국내 3종 낙폭 · 비중 자리</span>' + staleTop
      + '    </div>'
      + '    <button type="button" class="kd-reload" id="kd-reload-btn">새로고침</button>'
      + '  </div>'
      + '  <div class="kd-grid">' + tiles + '</div>'
      + '  <div class="kd-baro">'
      + '    <div class="kd-baro-t">삼성전자 코스피 비중 20%+ 바로미터</div>'
      + '    <div class="kd-baro-p">삼성전자는 코스피 전체 시가총액에서 약 20% 안팎을 차지하는 대표 종목이라, 삼성전자 흐름이 코스피 지수 방향에 큰 영향을 주는 바로미터 역할을 합니다. (실시간 시총 비중 정확값은 미확인 · 참고용 구조 설명이며 매매 판단이 아닙니다.)</div>'
      + '  </div>'
      + '  <div class="kd-alloc">'
      + '    <div class="kd-alloc-top">'
      + '      <label for="kd-weight-input" class="kd-alloc-l">내 국내 자산 비중 입력 (%)</label>'
      + '      <div class="kd-alloc-ctrl">'
      + '        <input id="kd-weight-input" type="number" min="0" max="100" step="1" value="' + w + '">'
      + '        <button type="button" class="kd-preset" data-w="0">0%</button>'
      + '        <button type="button" class="kd-preset" data-w="20">20%</button>'
      + '        <button type="button" class="kd-preset" data-w="50">50%</button>'
      + '        <button type="button" class="kd-preset" data-w="100">100%</button>'
      + '      </div>'
      + '    </div>'
      + '    <div class="kd-bar"><div class="kd-bar-kr" id="kd-bar-kr" style="width:' + w + '%"></div></div>'
      + '    <div class="kd-alloc-sum" id="kd-alloc-sum">국내 ' + w + '% · 해외/기타 ' + rest + '% (이 기기 브라우저에 저장)</div>'
      + '  </div>'
      + '</section>'; } catch (e) { return; } /* 261220-2036A */

    var inp = document.getElementById('kd-weight-input');
    var bar = document.getElementById('kd-bar-kr');
    var sum = document.getElementById('kd-alloc-sum');
    function updateW(val) {
      var _s = (typeof val === 'string') ? val.trim() : val; if ((typeof _s !== 'string' && typeof _s !== 'number') || (typeof _s === 'string' && !/^-?\d+(\.\d+)?$/.test(_s))) return; var _n = Number(_s); if (!isFinite(_n)) return; var n = Math.max(0, Math.min(100, _n)); /* 261221-1750A 빈값·지수·16진 입력은 저장값 유지, 주문·투자판단 아님 */
      n = Math.round(n * 10) / 10;
      try { if (inp) inp.value = n; } catch (e) {}
      saveWeight(n);
      var r = Math.round((100 - n) * 10) / 10;
      try { if (bar) bar.style.width = n + '%'; } catch (e) {}
      try { if (sum) sum.textContent = '국내 ' + n + '% · 해외/기타 ' + r + '% (이 기기 브라우저에 저장)'; } catch (e) {}
    }
    try { if (inp) inp.addEventListener('input', function () { try { updateW(inp.value); } catch (e) {} }); } catch (e) {} /* 261220-2036A */
    try { root.querySelectorAll('.kd-preset').forEach(function (b) { try { b.addEventListener('click', function () { try { updateW(b.getAttribute('data-w')); } catch (e) {} }); } catch (e) {} }); } catch (e) {}
    var rbtn = null; try { rbtn = document.getElementById('kd-reload-btn'); } catch (e) {}
    try { if (rbtn) rbtn.addEventListener('click', function () { load(root, true); }); } catch (e) {}
    try { root.setAttribute('data-kd-state', 'ready'); } catch (e) {}
  }

  function load(root, force) {
    var url = API + (force ? '?force=1&_=' : '?_=' ) + Date.now();
    var _p; try { _p = fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' }); } catch (e) { try { render(root, { ok: false, stale: true, items: {} }); } catch (e2) {} return; } /* 261220-2036A */
    Promise.resolve(_p)
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (data) { render(root, data); })
      .catch(function () {
        var _st = null; try { _st = root.getAttribute('data-kd-state'); } catch (e) {}
        if (_st !== 'ready') {
          render(root, { ok: false, stale: true, items: {} });
        }
      });
  }

  function injectStyle() {
    try { if (document.getElementById(STYLE_ID)) return; } catch (e) { return; } /* 261220-2036A */
    var s = document.createElement('style');
    s.id = STYLE_ID;
    s.textContent = ''
      + '#invest-kr-drawdown-root{margin:12px 0 14px}'
      + '.kd-card{background:#fffdf7;border:1px solid #e7ddc8;border-radius:14px;padding:14px;color:#292524;font-size:13px}'
      + '.kd-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:10px}'
      + '.kd-head-l{display:flex;align-items:center;gap:8px;flex-wrap:wrap}'
      + '.kd-dot{width:8px;height:8px;border-radius:999px;background:#38bdf8}'
      + '.kd-title{font-weight:800;font-size:15px;color:#292524}'
      + '.kd-reload{background:#fff;border:1px solid #ddd6c3;color:#44403c;border-radius:8px;padding:4px 10px;font-size:12px;cursor:pointer}'
      + '.kd-badge{font-size:11px;padding:2px 8px;border-radius:999px;font-weight:700}'
      + '.kd-ok{background:rgba(16,185,129,.14);color:#15803d;border:1px solid rgba(16,185,129,.3)}'
      + '.kd-warn{background:rgba(245,158,11,.16);color:#b45309;border:1px solid rgba(245,158,11,.35)}'
      + '.kd-bad{background:rgba(244,63,94,.16);color:#be123c;border:1px solid rgba(244,63,94,.35)}'
      + '.kd-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;margin-bottom:10px}'
      + '.kd-tile{background:#ffffff;border:1px solid #e7ddc8;border-radius:12px;padding:11px;overflow:hidden}'
      + '.kd-th{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:6px;font-weight:700;color:#292524}'
      + '.kd-th small{color:#78716c;font-weight:500}'
      + '.kd-row{display:flex;align-items:baseline;gap:8px;margin-bottom:4px}'
      + '.kd-val{font-size:19px;font-weight:800;color:#1c1917}'
      + '.kd-chg{font-size:12px;font-weight:700}.kd-chg.up{color:#15803d}.kd-chg.down{color:#be123c}.kd-chg.flat,.kd-flat{color:#78716c}'
      + '.kd-dd{font-size:12.5px;margin-bottom:3px}.kd-dd-ok{color:#0369a1}.kd-dd-mid{color:#b45309}.kd-dd-deep{color:#be123c}'
      + '.kd-sub,.kd-meta{font-size:11.5px;color:#78716c;line-height:1.4}'
      + '.kd-spark{height:44px;margin:6px 0 4px;overflow:hidden}.kd-spark svg{width:100%!important;height:44px!important;max-height:44px!important;display:block}'
      + '.kd-nochart{font-size:11px;color:#64748b;padding:10px 0}'
      + '.kd-baro{background:#f0f9ff;border:1px solid #bae6fd;border-radius:10px;padding:10px 12px;margin-bottom:10px}'
      + '.kd-baro-t{font-weight:700;color:#0369a1;margin-bottom:4px;font-size:12.5px}'
      + '.kd-baro-p{font-size:12px;color:#44403c;line-height:1.5;word-break:keep-all}'
      + '.kd-alloc{background:#ffffff;border:1px solid #e7ddc8;border-radius:10px;padding:10px 12px}'
      + '.kd-alloc-top{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px}'
      + '.kd-alloc-l{font-weight:700;color:#292524;font-size:12.5px}'
      + '.kd-alloc-ctrl{display:flex;align-items:center;gap:6px;flex-wrap:wrap}'
      + '#kd-weight-input{width:68px;padding:4px 8px;border-radius:8px;border:1px solid rgba(148,163,184,.3);background:#fff;color:#292524;font-weight:700}'
      + '.kd-preset{background:#fff;border:1px solid #ddd6c3;color:#44403c;border-radius:7px;padding:3px 8px;font-size:11.5px;cursor:pointer}'
      + '.kd-bar{height:8px;border-radius:999px;background:#e7e5e4;overflow:hidden;margin-bottom:6px}'
      + '.kd-bar-kr{height:100%;background:linear-gradient(90deg,#38bdf8,#34d399)}'
      + '.kd-alloc-sum{font-size:11.5px;color:#78716c}';
    try { document.head.appendChild(s); } catch (e) {}
  }

  function ensureRoot() {
    var r = null; try { r = document.getElementById(ROOT_ID); } catch (e) { return null; } /* 261220-2036A */
    if (r) return r;
    var macro = null; try { macro = document.getElementById('invest-macro-card-root'); } catch (e) { return null; }
    if (macro && macro.parentNode) {
      r = document.createElement('div');
      r.id = ROOT_ID;
      try { macro.parentNode.insertBefore(r, macro.nextSibling); } catch (e) { return null; }
      return r;
    }
    return null;
  }

  function init() {
    injectStyle();
    var root = ensureRoot();
    if (!root) return;
    load(root, false);
  }

  try { if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', function () { try { init(); } catch (e) {} }); } else { init(); } } catch (e) {} /* 261220-2036A */
  window.InvestKrDrawdown = { reload: function (force) { var r = ensureRoot(); if (r) load(r, !!force); } };
})();

/* ===== 14-vr-cycle-report.js ===== */
/* ============================================================
   261217-AX25 · VR 2주 사이클 리포트 자동 생성 · 지표 변화 요약 · NAS 저장
   - #tab-charts 안의 #invest-vr-cycle-report-root 에 직접 그린다.
   - 데이터: GET/POST /api/investment/vr-cycle-report
   - 정보 복기 전용(사라·팔라·목표가 판단 문구 금지).
   ============================================================ */
(function () {
  'use strict';
  try { if (typeof window === 'undefined' || !window || window.__investVrCycleReportLoaded) return; window.__investVrCycleReportLoaded = true; } catch (e) { return; } /* 261220-2041A */

  var API = '/api/investment/vr-cycle-report';
  var ROOT_ID = 'invest-vr-cycle-report-root';
  var STYLE_ID = 'invest-vr-cycle-report-style';
  var _busy = false;
  var _msg = '';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtBytes(n) {
    if (typeof n !== 'number' || !isFinite(n)) return '미확인';
    if (n >= 1024) return (n / 1024).toFixed(1) + ' KB (' + n + ' B)';
    return n + ' B';
  }

  function injectStyle() {
    try { if (typeof document === 'undefined' || !document || document.getElementById(STYLE_ID)) return; } catch (e) { return; } /* 261220-2041A */
    var s = null; try { s = document.createElement('style'); } catch (e) { return; } if (!s) return;
    s.id = STYLE_ID;
    s.textContent = ''
      + '#invest-vr-cycle-report-root{margin:12px 0 14px}'
      + '.vcr-card{background:linear-gradient(180deg,rgba(15,23,42,.92),rgba(17,24,39,.94));border:1px solid rgba(148,163,184,.18);border-radius:14px;padding:14px;color:#e2e8f0;font-size:13px}'
      + '.vcr-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:10px}'
      + '.vcr-head-l{display:flex;align-items:center;gap:8px;flex-wrap:wrap}'
      + '.vcr-dot{width:8px;height:8px;border-radius:999px;background:#a78bfa}'
      + '.vcr-title{font-weight:800;font-size:15px;color:#f8fafc}'
      + '.vcr-badge{font-size:11px;padding:2px 8px;border-radius:999px;font-weight:700}'
      + '.vcr-ok{background:rgba(16,185,129,.14);color:#6ee7b7;border:1px solid rgba(16,185,129,.3)}'
      + '.vcr-warn{background:rgba(245,158,11,.16);color:#fcd34d;border:1px solid rgba(245,158,11,.35)}'
      + '.vcr-bad{background:rgba(244,63,94,.16);color:#fda4af;border:1px solid rgba(244,63,94,.35)}'
      + '.vcr-ctrl{display:flex;align-items:flex-end;gap:8px;flex-wrap:wrap;margin-bottom:10px;background:rgba(30,41,59,.55);border:1px solid rgba(148,163,184,.14);border-radius:10px;padding:10px}'
      + '.vcr-field{display:flex;flex-direction:column;gap:4px;font-size:11.5px;color:#cbd5e1}'
      + '.vcr-field input,.vcr-field select{width:105px;padding:5px 8px;border-radius:8px;border:1px solid rgba(148,163,184,.3);background:#0f172a;color:#f8fafc;font-weight:700;font-size:12.5px}'
      + '.vcr-btn{background:rgba(56,189,248,.18);border:1px solid rgba(56,189,248,.4);color:#e0f2fe;border-radius:8px;padding:6px 12px;font-size:12px;font-weight:700;cursor:pointer}'
      + '.vcr-btn:disabled{opacity:.5;cursor:not-allowed}'
      + '.vcr-btn-sub{background:rgba(148,163,184,.12);border:1px solid rgba(148,163,184,.25);color:#cbd5e1;border-radius:8px;padding:5px 10px;font-size:12px;cursor:pointer}'
      + '.vcr-meta{font-size:12px;color:#94a3b8;margin-bottom:8px;line-height:1.5}'
      + '.vcr-list{display:flex;flex-direction:column;gap:6px;margin-bottom:10px}'
      + '.vcr-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;background:rgba(30,41,59,.45);border:1px solid rgba(148,163,184,.12);border-radius:8px;padding:7px 10px;font-size:12px}'
      + '.vcr-pre{white-space:pre-wrap;word-break:break-word;background:#0b1220;border:1px solid rgba(148,163,184,.16);border-radius:10px;padding:10px 12px;font-size:12px;line-height:1.55;color:#cbd5e1;max-height:280px;overflow:auto;margin:0}';
    try { if (document.head) document.head.appendChild(s); } catch (e) {} /* 261220-2041A */
  }

  function render(root, data) { /* 261220-1929A 목록·검출 모양 방어 */
    if (!root) return;
    if (!data || !data.ok) {
      try { root.innerHTML = '<div class="vcr-card"><div class="vcr-head"><div class="vcr-head-l"><span class="vcr-dot"></span><span class="vcr-title">VR 2주 사이클 리포트</span><span class="vcr-badge vcr-bad">불러오기 실패</span></div><button type="button" class="vcr-btn-sub" id="vcr-reload-btn">다시 확인</button></div><div class="vcr-meta">' + esc((data && data.error) || '리포트 상태를 확인하지 못했어요.') + '</div></div>';
      } catch (e) {} var rb = null; try { rb = document.getElementById('vcr-reload-btn'); } catch (e) {} /* 261220-2041A */
      try { if (rb) rb.addEventListener('click', function () { load(root, false); }); } catch (e) {}
      return;
    }

    var latest = data.latest;
    var lint = (data.latest_lint && typeof data.latest_lint === 'object') ? data.latest_lint : { ok: true, violations: [] };
    var violations = Array.isArray(lint.violations) ? lint.violations.filter(function (x) { return typeof x === 'string'; }) : [];
    var lintBadge = lint.ok
      ? '<span class="vcr-badge vcr-ok">판단 문구 0건 통과</span>'
      : '<span class="vcr-badge vcr-bad">금지어 검출: ' + esc(violations.join(', ')) + '</span>';

    var reports = Array.isArray(data.reports) ? data.reports.filter(function (r) { return r && typeof r === 'object'; }) : [];
    var listHtml = reports.length
      ? reports.slice(0, 5).map(function (r) {
          return '<div class="vcr-row"><span><strong>' + esc(r.name) + '</strong></span><span>' + esc(fmtBytes(r.bytes)) + ' · ' + esc(String(r.mtime || '').slice(0, 16).replace('T', ' ')) + '</span></div>';
        }).join('')
      : '<div class="vcr-meta">아직 저장된 2주 사이클 리포트가 없어요. 아래 버튼으로 첫 리포트를 만들 수 있어요.</div>';

    try { root.innerHTML = ''
      + '<div class="vcr-card">'
      + '  <div class="vcr-head">'
      + '    <div class="vcr-head-l">'
      + '      <span class="vcr-dot"></span>'
      + '      <span class="vcr-title">VR 2주 사이클 리포트 (NAS 자동 저장)</span>'
      + '      ' + lintBadge
      + '    </div>'
      + '    <button type="button" class="vcr-btn-sub" id="vcr-reload-btn">새로고침</button>'
      + '  </div>'
      + '  <div class="vcr-meta">저장 위치: <code>' + esc(data.nas_dir || '미확인') + '</code> · 주기: ' + esc(data.cycle_days || 14) + '일 · 누적 스냅샷: ' + esc(data.snapshots_count || 0) + '건</div>'
      + '  <div class="vcr-ctrl">'
      + '    <label class="vcr-field">종목<select id="vcr-in-sym"><option value="TQQQ">TQQQ</option><option value="SOXL">SOXL</option></select></label>'
      + '    <label class="vcr-field">방식<select id="vcr-in-mode"><option value="거치식">거치식</option><option value="적립식">적립식</option><option value="인출식">인출식</option></select></label>'
      + '    <label class="vcr-field">V ($)<input id="vcr-in-v" type="number" step="100" value="10000"></label>'
      + '    <label class="vcr-field">Pool ($)<input id="vcr-in-pool" type="number" step="50" value="5000"></label>'
      + '    <label class="vcr-field">G (완충)<input id="vcr-in-g" type="number" step="1" value="10"></label>'
      + '    <label class="vcr-field">적립/인출 ($)<input id="vcr-in-dep" type="number" step="50" value="500"></label>'
      + '    <button type="button" class="vcr-btn" id="vcr-gen-btn"' + (_busy ? ' disabled' : '') + '>' + (_busy ? '생성 중…' : '리포트 생성·NAS 저장') + '</button>'
      + '  </div>'
      + (_msg ? '<div class="vcr-meta" style="color:#7dd3fc">' + esc(_msg) + '</div>' : '')
      + '  <div class="vcr-list">' + listHtml + '</div>'
      + (latest && data.latest_markdown
          ? '<pre class="vcr-pre">' + esc(data.latest_markdown) + '</pre>'
          : '')
      + '</div>'; } catch (e) { return; } /* 261220-2041A */

    var rbtn = null; try { rbtn = document.getElementById('vcr-reload-btn'); } catch (e) {}
    try { if (rbtn) rbtn.addEventListener('click', function () { load(root, false); }); } catch (e) {}
    var gbtn = null; try { gbtn = document.getElementById('vcr-gen-btn'); } catch (e) {}
    try { if (gbtn) gbtn.addEventListener('click', function () { generate(root); }); } catch (e) {}
  }

  function load(root, autoCheck) {
    if (typeof fetch !== 'function') { render(root, { ok: false, error: '조회 기능을 쓸 수 없어요.' }); return; }
    var url = API + (autoCheck ? '?auto=1&_=' : '?_=' ) + Date.now();
    var _p; try { _p = fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' }); } catch (e) { render(root, { ok: false, error: '조회 기능을 쓸 수 없어요.' }); return; } /* 261220-2041A */
    Promise.resolve(_p)
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (data) { render(root, data); })
      .catch(function (err) { render(root, { ok: false, error: err && err.message }); });
  }

  function generate(root) {
    if (_busy) return;
    if (typeof fetch !== 'function') { _msg = '요청 오류: 조회 기능을 쓸 수 없어요.'; render(root, { ok: false, error: _msg }); return; }
    _busy = true;
    _msg = '';
    var _val = function (id, fb) { try { var e = document.getElementById(id); return (e && e.value) || fb; } catch (e) { return fb; } }; /* 261220-2041A */
    var _num = function (id, fb) { var t = String(_val(id, fb)).trim(); return /^-?(0|[1-9]\d*)(\.\d+)?$/.test(t) ? Number(t) : fb; }; /* 261221-1941B 빈값·16진·지수 표기는 기본값으로 */
    var payload = { symbol: _val('vcr-in-sym', 'TQQQ'), mode: _val('vcr-in-mode', '거치식'), v: _num('vcr-in-v', 10000), pool: _num('vcr-in-pool', 5000), g: _num('vcr-in-g', 10), deposit: _num('vcr-in-dep', 500) };
    var gbtn = null; try { gbtn = document.getElementById('vcr-gen-btn'); } catch (e) {}
    try { if (gbtn) { gbtn.disabled = true; gbtn.textContent = '생성 중…'; } } catch (e) {}
    var _pg; try { _pg = fetch(API, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(payload)
    }); } catch (e) { _busy = false; _msg = '요청 오류: 조회 기능을 쓸 수 없어요.'; render(root, { ok: false, error: _msg }); return; } /* 261220-2041A 잠금 해제 */
    Promise.resolve(_pg)
      .then(function (r) { return r.json(); })
      .then(function (res) {
        _busy = false;
        if (res && res.ok) {
          _msg = '저장 완료: ' + res.report_path + ' (' + fmtBytes(res.bytes) + ')';
        } else {
          _msg = '생성 실패: ' + ((res && res.error) || '알 수 없는 오류');
        }
        load(root, false);
      })
      .catch(function (err) {
        _busy = false;
        _msg = '요청 오류: ' + (err && err.message);
        load(root, false);
      });
  }

  function ensureRoot() {
    var r = null; try { r = document.getElementById(ROOT_ID); } catch (e) { return null; } /* 261220-2041A */
    if (r) return r;
    var anchor = null; try { anchor = document.getElementById('invest-kr-drawdown-root') || document.getElementById('invest-macro-card-root'); } catch (e) { return null; }
    try { if (anchor && anchor.parentNode) { r = document.createElement('div'); if (!r) return null; r.id = ROOT_ID; anchor.parentNode.insertBefore(r, anchor.nextSibling); return r; } } catch (e) { return null; }
    return null;
  }

  function init() {
    injectStyle();
    var root = ensureRoot();
    if (!root) return;
    load(root, true);
  }

  try { if (typeof document !== 'undefined' && document && document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', function () { try { init(); } catch (e) {} }); } else { init(); } } catch (e) {} /* 261220-2041A */
  try { window.InvestVrCycleReport = { reload: function () { var r = ensureRoot(); if (r) load(r, false); } }; } catch (e) {}
})();

/* ===== 15-round-table.js ===== */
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

/* ===== 16-big-num.js ===== */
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

/* ===== 17-cycles.js ===== */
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

/* ===== 18-journal.js ===== */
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

/* ===== 19-etf-rsi.js ===== */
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

/* ===== 20-guide.js ===== */
/* ===== 19-guide.js — 무한매수·VR 가이드 문서 (목차·검색·이전/다음·우리말 재작성, 261217-IB11) ===== */

const GUIDE_DOCS = [
  {
    id: "version-select",
    cat: "기초·버전",
    title: "1. 버전 선택 가이드 (V2.2 · V3.0 · V4.0 · VR 5.0)",
    summary: "내 투자 성향과 분할 수에 맞는 버전을 고르는 기준과 버전별 별% 공식 비교",
    tags: ["버전", "V2.2", "V3.0", "V4.0", "VR5.0", "별%", "분할"],
    sections: [
      {
        heading: "한눈에 보는 버전 차이",
        body: "무한매수법은 시장을 맞히려는 방식이 아니라 정해진 규칙대로 쪼개서 사고파는 방법이에요. 버전이 올라갈수록 하락장에서 자금이 너무 빨리 바닥나는 일을 줄이고 탈출 기회를 넓히는 방향으로 다듬어졌어요.",
        table: {
          headers: ["버전", "기본 분할", "TQQQ 별% 공식", "SOXL 별% 공식", "목표 매도"],
          rows: [
            ["V2.2", "40분할", "10 − (T ÷ 2)", "10 − (T ÷ 2)", "평단 +10%"],
            ["V3.0", "20분할", "15 − (1.5 × T)", "20 − (2 × T)", "TQQQ +15% / SOXL +20%"],
            ["V4.0", "40분할", "15 − (0.75 × T)", "20 − T", "TQQQ +15% / SOXL +20%"],
            ["VR 5.0", "2주 주기", "밴드(V±15%) 비교", "밴드(V±15%) 비교", "상단 초과 시 리밸런싱"]
          ]
        }
      },
      {
        heading: "어떤 버전을 고르면 좋을까?",
        list: [
          "V4.0 (40분할): 현재 가장 많이 쓰이는 기본형이에요. 남은 현금을 남은 회차(분할수−T)로 나누어 매수금을 정하고, 분할을 다 쓰면 리버스모드로 넘어가요.",
          "V3.0 (20분할): 자금 회전이 빠르지만 그만큼 하락장에서 소진이 빨라요. 수익을 다음 사이클에 바로 보태는 반복리 성격이 강해요.",
          "V2.2 (40분할): 목표 수익률이 +10%로 낮아 비교적 자주 익절하지만, 하락장 방어 규칙은 V4.0보다 단순해요.",
          "VR 5.0 (밸류 리밸런싱): 매일 주문하는 무한매수와 달리 2주에 한 번만 평가금과 목표값(V)을 비교해 사고팔아요."
        ]
      }
    ],
    note: "이 앱의 오늘의 주문 계산기는 V2.2·V3.0·V4.0 정본 엔진과 직접 연결되어 있고, VR 5.0은 전용 탭에서 계산해요."
  },
  {
    id: "fund-design",
    cat: "주문·자금",
    title: "2. 자금 설계 (시드 분할 · 예비금 · QLD 모아가기)",
    summary: "총 투자금(Seed)을 나누는 법, 1회 매수금 계산, 하락장 대비 예비 자금 설계",
    tags: ["자금설계", "시드", "분할", "1회매수금", "예비금", "QLD"],
    sections: [
      {
        heading: "총 투자금과 1회 매수금",
        list: [
          "투자원금(Seed)은 한 사이클에 넣기로 정한 전체 달러 금액이에요. 중간에 생활비로 빼지 않을 여유 자금으로 잡아요.",
          "V2.2·V3.0은 원금 ÷ 분할수로 1회 매수금을 고정하지만, V4.0은 남은 현금 ÷ (분할수 − T)로 매 회차 다시 계산해요.",
          "한 주 가격이 1회 매수금보다 비싸면 0주가 되어 주문이 안 나갈 수 있어요. 최소 1회 매수금이 대상 종목 1~2주 가격 이상이 되도록 원금과 분할수를 맞추세요."
        ]
      },
      {
        heading: "하락장 대비와 QLD 모아가기",
        list: [
          "40분할이 모두 소진된 뒤에도 주가가 더 내릴 수 있어요. V4.0에서는 소진 후 리버스모드로 넘어가 남은 현금을 4등분(쿼터매수)해 대응해요.",
          "QLD 모아가기 개념: 사이클이 끝날 때마다 나온 수익 일부를 바로 원금에 합치지 않고, 변동성이 상대적으로 완만한 QLD(나스닥100 2배)에 따로 모아 두었다가 다음 종자돈이 차면 새 사이클을 여는 방식이에요.",
          "설정 탭의 QLD 모아가기 비율은 기록·참고용이며 앱이 자동으로 이체하거나 주문하지 않아요."
        ]
      }
    ],
    note: "사이클 도중에 분할 수를 임의로 바꾸면 회차 T와 별% 기준선이 어긋날 수 있어요. 새 사이클을 시작할 때 바꾸는 편이 안전해요."
  },
  {
    id: "loc-moc",
    cat: "주문·자금",
    title: "3. LOC · MOC 주문 규칙과 큰수 주의",
    summary: "장마감 지정가(LOC)와 장마감 시장가(MOC)의 차이, 별지점 - $0.01 규칙",
    tags: ["LOC", "MOC", "별지점", "큰수", "지정가", "쿼터매도"],
    sections: [
      {
        heading: "LOC와 MOC가 무엇인가요?",
        list: [
          "LOC (Limit On Close, 장마감 지정가): 정규장이 끝날 때 종가가 내가 적은 가격보다 유리할 때만 체결되는 주문이에요. 매수 LOC는 종가가 주문가 이하일 때, 매도 LOC는 종가가 주문가 이상일 때 체결돼요.",
          "MOC (Market On Close, 장마감 시장가): 가격을 정하지 않고 정규장 마감 종가로 무조건 체결하는 주문이에요. V4.0 리버스모드에서 보유 수량 일부를 정리할 때 주로 써요.",
          "일반 지정가(Limit): 장중에도 가격이 닿으면 바로 체결돼요. 무한매수법에서는 목표 수익률(+10%/+15%/+20%) 매도에만 일반 지정가를 걸어 둬요."
        ]
      },
      {
        heading: "가격 정하는 기본 규칙",
        table: {
          headers: ["주문 종류", "가격 공식", "체결 조건", "비고"],
          rows: [
            ["전반전 평단 매수", "평단 × 1.00 (또는 LOC)", "종가 ≤ 평단", "전반전(T < 분할÷2)"],
            ["별지점 매수", "별지점 − $0.01", "종가 ≤ 별지점−0.01", "매도선과 1센트 분리"],
            ["쿼터 매도 (1/4)", "별지점 그대로", "종가 ≥ 별지점", "LOC 매도"],
            ["목표가 매도 (3/4)", "평단 × (1 + 목표%)", "장중/종가 ≥ 목표가", "일반 지정가"]
          ]
        }
      },
      {
        heading: "큰수 주문 거부 방지",
        body: "전반전 초반에는 별%가 +12%~+20%로 높아서 별지점이 전일 종가보다 훨씬 높게 나올 수 있어요. 증권사마다 전일 종가 대비 일정 비율을 넘는 LOC 주문을 막는 경우가 있으므로, 오늘의 주문 화면의 큰수 계산 카드를 함께 확인하고 증권사 주문 가능 범위를 먼저 보세요."
      }
    ],
    note: "매수가에서 $0.01을 빼는 이유는 같은 날 매수 LOC와 매도 LOC가 같은 가격에 걸려 동시에 체결되거나 주문이 꼬이는 일을 막기 위해서예요."
  },
  {
    id: "vr-guide",
    cat: "VR·운용",
    title: "4. VR 5.0 운용 유형과 G값·밴드·Pool 한도",
    summary: "2주 주기 밸류 리밸런싱의 핵심 변수(V·Pool·G·밴드), G /10~/40 비교, 유형 전환 원칙",
    tags: ["VR", "VR5.0", "V", "Pool", "G", "G값", "밴드", "적립식", "거치식", "인출식", "강세장", "편향"],
    sections: [
      {
        heading: "VR 5.0 핵심 용어 4가지",
        list: [
          "V (목표 평가금): 이번 2주 사이클에서 기준이 되는 목표 주식 평가 금액이에요. 다음 사이클 목표는 V + (Pool ÷ G) + 적립/인출금으로 정해요.",
          "Pool (대기 현금): 주식을 사기 위해 계좌에 남겨 둔 현금이에요. 주식을 팔면 Pool이 늘고, 주식을 사면 Pool이 줄어요.",
          "G (완충 계수): Pool을 얼마나 천천히 V에 반영할지 정하는 숫자예요(기본 10). G가 클수록 한 번에 늘어나는 V가 완만해져 현금 비중이 높아져요.",
          "밴드폭 (±15%): 현재 주식 평가금이 V의 ±15% 안에 있으면 매매하지 않고 그대로 기다려요. 상단을 넘으면 넘친 만큼 팔고, 하단 아래로 내려가면 모자란 만큼 사요."
        ]
      },
      {
        heading: "G값(/10 ~ /40) 선택 도우미 표 (밴드 ±15% 고정, 2011~2020년)",
        table: {
          headers: ["G값", "평균 P/V", "평균 현금 비중", "수익 배수", "위험 배수", "추천 단계"],
          rows: [
            ["/10", "0.152", "13.2%", "2.98배", "2.37배", "적립식·거치식 초기"],
            ["/20", "~0.27", "~21%", "2.74배", "2.18배", "자산 증가 후 · 인출식 시작"],
            ["/30", "~0.38", "~27%", "2.53배", "2.03배", "변동성 완화 중·대형 계좌"],
            ["/40", "0.4672", "31.84%", "2.38배", "1.91배", "보수적 운용 (QLD 2배급 위험)"]
          ]
        }
      },
      {
        heading: "밴드폭 비교 (G=/10 고정)",
        table: {
          headers: ["밴드폭", "거래 빈도", "수익·위험 영향", "특징"],
          rows: [
            ["±15% (기본)", "보통 (몇 주 쉼)", "기준선", "비용과 지루함의 균형"],
            ["±10%", "거의 매 사이클", "매우 미세", "자주 거래해 지루함은 적으나 수수료 증가"],
            ["±5%", "매우 잦음", "매우 미세", "작은 변동에도 즉시 반응"],
            ["+25% / −20%", "드묾", "매우 미세", "초기 비대칭 기준"]
          ]
        }
      },
      {
        heading: "운용 유형별 Pool 사용한도와 유형 전환 원칙",
        table: {
          headers: ["운용 방식", "기본 Pool 한도", "특징", "적합한 상황"],
          rows: [
            ["적립식", "75%", "매달/2주마다 현금을 추가 납입", "급여 등 꾸준한 현금 흐름이 있을 때"],
            ["거치식", "50%", "추가 입출금 없이 초기 자금으로 운용", "목돈을 한 번에 넣어 굴릴 때"],
            ["인출식", "25%", "정기적으로 현금을 빼서 생활비로 사용", "은퇴 자금 등에서 현금을 인출할 때"]
          ]
        },
        list: [
          "세 유형은 V 계산식이 같고 적립/인출 항 부호만 달라요. 하지만 유형을 바꾸면 Pool 한도(75%→50%→25%)도 함께 바뀌므로 전환 시 한도부터 먼저 맞춰야 해요.",
          "시황을 보고 2주마다 유형을 바꾸면 규칙 매매가 흔들려요. 전환은 수개월 단위로 미리 계획해서 실행하세요."
        ]
      },
      {
        heading: "강세장 구간 편향 경고 (2011~2020년)",
        body: "위 G값 비교 표의 숫자는 미국 증시가 10년 중 9년 상승하고 금리가 거의 0%였던 2011~2020년 구간의 결과예요. 상승장에서는 현금을 적게 쥔 /10이 유리해 보이지만, 하락·횡보장이 길어지면 /20~/40의 높은 현금 비중이 계좌를 버티게 해 줘요. 과거 숫자만으로 미래 수익을 기대하지 말고 내 계좌 규모와 생활 현금 흐름에 맞춰 정하세요."
      }
    ],
    note: "VR 5.0은 2주마다 정해진 날에만 평가금을 확인해 주문해요. 2주 중간에 가격이 오르내려도 임의로 사고팔지 않는 것이 원칙이에요."
  },
  {
    id: "tax-fee",
    cat: "세금·실수",
    title: "5. 미국 ETF 세금과 수수료 기초",
    summary: "해외주식 양도소득세 기본공제 250만원과 배당세, 수수료 확인 포인트",
    tags: ["세금", "양도소득세", "250만원", "배당세", "수수료", "환전"],
    sections: [
      {
        heading: "해외주식 양도소득세 구조",
        list: [
          "1월 1일부터 12월 31일까지 미국 주식을 팔아 확정된 순수익(이익 − 손실 − 매매수수료)을 합산해요.",
          "연간 순수익에서 기본공제 250만원을 뺀 나머지 금액에 22%(양도소득세 20% + 지방소득세 2%) 세율이 적용돼요.",
          "익절이 잦은 무한매수법 특성상 수익이 커지면 다음 해 5월 종합소득세·양도소득세 신고 기간에 납부할 세금 현금을 미리 따로 챙겨 두는 편이 좋아요."
        ]
      },
      {
        heading: "배당세와 거래 비용",
        list: [
          "미국 상장 ETF 배당금에는 지급 시점에 15% 배당소득세가 원천징수돼요.",
          "증권사마다 매매 수수료(거래세·SEC Fee 포함)와 달러 환전 스프레드 우대율이 달라요. 잦은 분할 매매를 하므로 수수료 우대 여부를 증권사 앱에서 확인하세요.",
          "같은 종목을 여러 번 나눠 사고팔 때 증권사별로 이동평균법 또는 선입선출법으로 평단과 양도차익을 계산하므로 내 증권사 기준을 확인해야 해요."
        ]
      }
    ],
    note: "세법과 공제 요건은 개인 소득 상황과 개정에 따라 달라질 수 있어요. 실제 신고 전에는 증권사 양도세 조회 화면이나 세무 전문가 안내를 확인하세요."
  },
  {
    id: "mistakes-10",
    cat: "세금·실수",
    title: "6. 초보자 실수 10가지 체크리스트",
    summary: "무한매수법·VR을 처음 쓸 때 가장 자주 겪는 입력·주문 실수 10가지",
    tags: ["실수", "체크리스트", "초보", "주의", "오류"],
    sections: [
      {
        heading: "주문 전에 꼭 확인하는 10가지",
        list: [
          "1. V4.0에서 1회 매수금을 '총원금 ÷ 분할수'로 고정 계산하는 실수 — V4.0은 남은 현금을 남은 회차(분할수−T)로 나눠요.",
          "2. 후반전(T ≥ 분할÷2)인데 별% 부호를 더하기(+)로 착각 — 후반전에는 별%가 0% 또는 마이너스(−)가 되어 평단보다 낮은 가격에도 매도 기준선이 내려와요.",
          "3. LOC 대신 일반 지정가나 시장가로 주문 — 장중 변동에 바로 체결되어 종가 기준 규칙이 깨질 수 있어요.",
          "4. 매수 LOC와 매도 LOC 가격을 똑같이 입력 — 매수가는 반드시 별지점 − $0.01로 1센트 낮춰야 해요.",
          "5. 큰수 주문 거부 미확인 — 전일 종가 대비 별지점이 너무 높으면 증권사가 주문을 막을 수 있어요.",
          "6. 리버스모드에서 매도만 하고 쿼터매수를 빠뜨리는 실수 — 리버스모드는 보유 일부 MOC 매도와 남은 현금 1/4 쿼터매수를 규칙대로 진행해요.",
          "7. 사이클 도중에 임의로 분할 수를 바꾸는 실수 — T 진행률과 별% 표가 어긋나요.",
          "8. 소수점 수량이나 수수료 차이를 방치 — 실제 체결된 주수와 누적 투입금을 일지에 맞춰 주어야 평단 오차가 안 쌓여요.",
          "9. VR 5.0을 매일 열어 보고 임의 매매 — VR은 2주 주기가 핵심이에요.",
          "10. 연말 양도소득세(250만원 초과 수익 22%) 예비 현금을 고려하지 않고 전액 재투자하는 실수."
        ]
      }
    ],
    note: "이 앱의 모든 계산 결과는 참고용이며, 실제 주문 전 증권사 주문창의 수량·주문유형·예상금액을 반드시 한 번 더 확인하세요."
  },
  {
    id: "sniper-jubjub-bot",
    cat: "주문·자금",
    title: "7. 무매 4.0 정밀 계산 · 스나이퍼 · 자동화 참고",
    summary: "평단가 소수점 오차 방지, 폭락장 보너스 줍줍 공식, 하이브리드 스나이퍼 3축과 시트·봇 참고사항",
    tags: ["별지점", "평단가", "줍줍", "스나이퍼", "자동화", "구글시트"],
    sections: [
      {
        heading: "평단가 정밀도와 폭락장 보너스 줍줍",
        list: [
          "평단가 오차 방지: 증권사 실제 평단가(소수점 4자리 등)를 반올림한 값으로 별지점을 계산하면 $0.01~$0.03 역산 오차가 생길 수 있어요. 계산 시 원평단가 기준으로 별값을 구한 뒤 마지막에 반올림하세요.",
          "별% 공식(40분할·목표 15%): 별% = 15 − 0.75×T (예: T=1.5일 때 13.875%), 별값 = 평단가 × (1 + 별%). 별지점 매수는 매도선과 겹치지 않게 별지점 − $0.01로 둬요.",
          "보너스 줍줍 공식: 기본 매수 수량(Q_Base)이 1주 이상일 때, 1회 예산 ÷ (Q_Base + n) 값을 소수 둘째 자리 버림(ROUNDDOWN)해 $0.01 초과 구간마다 1주씩 추가 LOC 덫을 세워 급락장 체결을 노려요."
        ]
      },
      {
        heading: "TQQQ 무매 하이브리드 스나이퍼 3축 (참고)",
        list: [
          "전체 잔고청산(15%): 계좌 수익률이 목표(+15%)에 도달했을 때 1/4 쿼터 물량이 종가(LOC)로 미체결되는 일을 줄이기 위한 전체 정리 기준이에요.",
          "상단 쿼터 익절: 당일 별% 가격 이상 장중 슈팅이 나올 때 쿼터 물량(1/4)을 점검하는 기준이에요.",
          "하단 스나이퍼 대기선: 볼린저밴드 하한가 등 방어선 이하 급락 시 1회 매수액 한도 안에서 대응하는 기준이에요."
        ]
      },
      {
        heading: "구글 시트 · 봇 · 매크로 활용 시 주의점",
        list: [
          "구글 시트 연동(Apps Script): 시트의 행·열을 임의로 추가하거나 삭제하면 셀 좌표가 어긋날 수 있고, 외부 AI API 키는 비공개로 유지하며 월 지출 한도를 먼저 잠그는 편이 안전해요.",
          "자동화 도구와 법규: 증권사 API나 텔레그램 알림 봇을 직접 만들더라도 타인 계좌에 자동 주문을 넣어 주는 서비스는 투자일임업 인가 대상이므로 개인 학습·조회 용도로만 구분해야 해요.",
          "이 앱은 조회·계산·알림 확인 전용(READ_ONLY)으로 동작하며 직접 주문을 실행하지 않아요."
        ]
      }
    ],
    note: "카페 실전 복기·지식팩 정리 내용을 바탕으로 연결한 참고 안내이며, 증권사별 화면 명칭과 조건은 수시로 바뀔 수 있으니 실제 창에서 확인하세요."
  }
];

let _guideState = {
  q: "",
  cat: "전체",
  docId: GUIDE_DOCS[0].id
};


/* 261220-1953A: 가이드 도움함수·검색자리 모양 방어 */
function _guideEsc(v){ try{ return (typeof esc==='function')?esc(v):String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _guideEl(id){ try{ return (typeof el==='function')?el(id):null; }catch(e){ return null; } }
function _guideRender(){ try{ if(typeof render==='function')render(); }catch(e){} }
function _guideActVal(b){ try{ return (b&&b.dataset&&typeof b.dataset.act==='string')?b.dataset.act:''; }catch(e){ return ''; } }
function _guideEnsureState(){ if(!_guideState||typeof _guideState!=='object'||Array.isArray(_guideState)) _guideState={q:'',cat:'전체',docId:(GUIDE_DOCS[0]&&GUIDE_DOCS[0].id)||''}; return _guideState; }

function _guideFiltered() {
  _guideEnsureState();
  const q = String(_guideState.q || "").trim().toLowerCase();
  const cat = _guideState.cat || "전체";
  return GUIDE_DOCS.filter((d) => {
    if (cat !== "전체" && d.cat !== cat) return false;
    if (!q) return true;
    const hay = [
      d.cat, d.title, d.summary, d.note || "",
      (d.tags || []).join(" "),
      (d.sections || []).map((s) => [
        s.heading || "", s.body || "",
        (s.list || []).join(" "),
        s.table ? s.table.headers.join(" ") + " " + s.table.rows.map((r) => r.join(" ")).join(" ") : ""
      ].join(" ")).join(" ")
    ].join(" ").toLowerCase();
    return hay.includes(q);
  });
}

function _guideDocHtml(doc, idx, total, prevDoc, nextDoc) {
  const secHtml = (doc.sections || []).map((s) => {
    let html = `<div style="margin-top:12px"><div style="font-size:13.5px;font-weight:700;color:var(--acc);margin-bottom:6px">${_guideEsc(s.heading || "")}</div>`;
    if (s.body) html += `<div class="note" style="margin-top:0;color:var(--tx);font-size:13px">${_guideEsc(s.body)}</div>`;
    if (s.list && s.list.length) {
      html += `<ul style="margin:6px 0 0;padding-left:18px;font-size:13px;line-height:1.6;color:var(--tx)">` +
        s.list.map((item) => `<li style="margin-bottom:4px">${_guideEsc(item)}</li>`).join("") + `</ul>`;
    }
    if (s.table) {
      const ths = s.table.headers.map((h) => `<th>${_guideEsc(h)}</th>`).join("");
      const trs = s.table.rows.map((r) => `<tr>${r.map((c) => `<td>${_guideEsc(c)}</td>`).join("")}</tr>`).join("");
      html += `<div class="scroll" style="margin-top:6px"><table><tr>${ths}</tr>${trs}</table></div>`;
    }
    html += `</div>`;
    return html;
  }).join("");

  const tagsHtml = (doc.tags || []).map((t) => `<span class="tag">#${_guideEsc(t)}</span>`).join("");

  return `
  <div class="card" id="guideDocCard">
    <h2>${_guideEsc(doc.title)} <span class="tag ok">${_guideEsc(doc.cat)} · ${idx + 1}/${total}</span></h2>
    <div class="note" style="margin-top:0;margin-bottom:6px">${_guideEsc(doc.summary)}</div>
    <div style="margin-bottom:8px">${tagsHtml}</div>
    ${secHtml}
    ${doc.note ? `<div class="warn" style="margin-top:12px;margin-bottom:0">${_guideEsc(doc.note)}</div>` : ""}
    <div class="row" style="margin-top:12px;justify-content:space-between">
      <button class="btn sm ghost" data-act="guideGo:${prevDoc ? prevDoc.id : ""}" ${prevDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>◀ 이전${prevDoc ? ": " + _guideEsc(prevDoc.title.split("(")[0].trim()) : ""}</button>
      <button class="btn sm ghost" data-act="guideGo:${nextDoc ? nextDoc.id : ""}" ${nextDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>다음${nextDoc ? ": " + _guideEsc(nextDoc.title.split("(")[0].trim()) : ""} ▶</button>
    </div>
  </div>`;
}

function renderGuide() {
  _guideEnsureState();
  const cats = ["전체", "기초·버전", "주문·자금", "VR·운용", "세금·실수"];
  const list = _guideFiltered();
  let curIdx = list.findIndex((d) => d.id === _guideState.docId);
  if (curIdx < 0 && list.length > 0) {
    curIdx = 0;
    _guideState.docId = list[0].id;
  }
  const curDoc = curIdx >= 0 ? list[curIdx] : null;
  const prevDoc = curIdx > 0 ? list[curIdx - 1] : null;
  const nextDoc = (curIdx >= 0 && curIdx < list.length - 1) ? list[curIdx + 1] : null;

  const catBtns = cats.map((c) =>
    `<button class="btn sm ${_guideState.cat === c ? "" : "ghost"}" data-act="guideCat:${c}">${_guideEsc(c)}</button>`
  ).join("");

  const tocHtml = list.length ? list.map((d, i) => {
    const active = curDoc && d.id === curDoc.id;
    return `<button class="btn sm ${active ? "" : "ghost"}" data-act="guideGo:${d.id}" style="text-align:left;width:100%;justify-content:flex-start;margin-bottom:5px;display:flex;gap:6px;align-items:center">
      <span class="tag ${active ? "ok" : ""}" style="margin-left:0">${_guideEsc(d.cat)}</span>
      <span>${_guideEsc(d.title)}</span>
    </button>`;
  }).join("") : `<div class="empty">검색어에 맞는 문서가 없어요. <button class="btn sm ghost" data-act="guideReset">전체 보기</button></div>`;

  return `
  <div class="card">
    <h2>무한매수 · VR 가이드 <span class="tag ok">우리말 정본 ${GUIDE_DOCS.length}편</span></h2>
    <div style="margin-bottom:8px">
      <label for="guideSearchInput">문서 검색 (키워드: V4.0, LOC, 별지점, 세금, 실수 등)</label>
      <div class="row">
        <input id="guideSearchInput" type="search" value="${_guideEsc(_guideState.q)}" placeholder="찾고 싶은 용어나 주제를 입력하세요" style="flex:1;min-width:180px" oninput="guideOnSearch(this.value)">
        <button class="btn sm ghost" data-act="openTour">5단계 처음 안내</button>
        ${_guideState.q || _guideState.cat !== "전체" ? `<button class="btn sm ghost" data-act="guideReset">초기화</button>` : ""}
      </div>
    </div>
    <div class="row" style="margin-bottom:10px">${catBtns}</div>
    <div class="note" style="margin-top:0;margin-bottom:8px">검색 결과 ${list.length}건 / 전체 ${GUIDE_DOCS.length}건</div>
    <div id="guideToc">${tocHtml}</div>
  </div>
  <div id="guideBody">${curDoc ? _guideDocHtml(curDoc, curIdx, list.length, prevDoc, nextDoc) : ""}</div>
  <div class="card">
    <h2>안내 <span class="hint">학습 참고용</span></h2>
    <div class="note">
      · 이 문서는 라오어 무한매수법·VR 5.0 원리 학습을 돕기 위해 쉬운 우리말로 다시 쓴 안내서예요.<br>
      · 특정 종목 매수·매도 추천이나 자동 주문 기능은 제공하지 않아요.
    </div>
    <div class="row" style="margin-top:8px">
      <button class="btn sm ghost" data-act="stab:columns">📚 레버리지 기초 칼럼 9편 보기</button>
    </div>
    <!-- 261219-F01: 구글드라이브 원본 시트 연결 -->
    <div class="row" style="margin-top:8px;flex-wrap:wrap;gap:6px">
      <a class="btn sm ghost" style="min-height:44px;display:inline-flex;align-items:center" href="https://docs.google.com/spreadsheets/d/1Rsm9Ant1bYrcTwciT9T3XHjr2dM832aK2STMs8oYRSc/edit?usp=drivesdk" target="_blank" rel="noopener">📈 VR 루나시트 원본 ↗</a>
      <a class="btn sm ghost" style="min-height:44px;display:inline-flex;align-items:center" href="https://docs.google.com/spreadsheets/d/1vZG5-Drk6D-N1X_5Ww8YvAkwzEa2WGe4t7rsZ9dZKtE/edit?usp=drivesdk" target="_blank" rel="noopener">무매법 통합 v1.2 원본 ↗</a>
      <a class="btn sm ghost" style="min-height:44px;display:inline-flex;align-items:center" href="https://docs.google.com/spreadsheets/d/1HrV93cNaFEBliEkAY1nSSSKdf_c5J0x1tdBnaly_u8Q/edit?usp=drivesdk" target="_blank" rel="noopener">배당 로드맵 Ver2.0 원본 ↗</a>
    </div>
  </div>`;
}

function guideOnSearch(val) {
  _guideEnsureState();
  _guideState.q = val;
  const list = _guideFiltered();
  if (list.length > 0 && !list.some((d) => d.id === _guideState.docId)) {
    _guideState.docId = list[0].id;
  }
  const v = _guideEl("view");
  if (v) {
    const pos = _guideEl("guideSearchInput") ? _guideEl("guideSearchInput").selectionStart : null;
    v.innerHTML = renderGuide();
    try{ if (typeof bindView === "function") bindView(); }catch(e){}
    const inp = _guideEl("guideSearchInput");
    if (inp) {
      try{ if(typeof inp.focus==="function") inp.focus(); }catch(e){}
      if (pos !== null && typeof inp.setSelectionRange === "function") {
        try { inp.setSelectionRange(pos, pos); } catch (_) {}
      }
    }
  }
}

if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") Object.assign(ACT, {
  guideCat: (b) => { /* 261221-1959C 모르는 가이드 분류·글값은 현재 화면 유지, 투자판단 아님 */
    const _cat = _guideActVal(b).startsWith("guideCat:") ? _guideActVal(b).slice(9).trim() : "";
    if (!["전체","기초·버전","주문·자금","VR·운용","세금·실수"].includes(_cat)) return;
    _guideEnsureState(); _guideState.cat = _cat;
    const list = _guideFiltered();
    if (list.length > 0 && !list.some((d) => d.id === _guideState.docId)) {
      _guideState.docId = list[0].id;
    }
    _guideRender();
  },
  guideGo: (b) => {
    const id = _guideActVal(b).startsWith("guideGo:") ? _guideActVal(b).slice(8).trim() : "";
    if (!id || !(Array.isArray(GUIDE_DOCS) && GUIDE_DOCS.some((d) => d && d.id === id))) return;
    _guideState.docId = id;
    _guideRender();
    const card = _guideEl("guideDocCard");
    if (card && typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  },
  guideReset: () => {
    _guideEnsureState();
    _guideState.q = "";
    _guideState.cat = "전체";
    _guideState.docId = (GUIDE_DOCS[0]&&GUIDE_DOCS[0].id)||"";
    _guideRender();
  }
});

/* ===== 21-columns.js ===== */
/* ===== 21-columns.js — 레버리지 기초 칼럼 9편 (변동성 끌림·분할 수학·20 vs 40·TQQQ vs SOXL, AX30 용어사전 연결, 261217-IB12) ===== */

const COL_GLOSSARY = {
  "변동성 끌림": "기초지수가 오르내리며 제자리로 돌아와도, 일간 3배 복리 구조 때문에 3배 ETF 원금이 조금씩 줄어드는 현상이에요.",
  "일간 수익률 3배": "TQQQ·SOXL은 지수 가격 자체가 아니라 '오늘 하루 등락률'의 3배를 따라가도록 매일 새로 계산되는 상품이에요.",
  "조화평균": "매번 같은 금액(정액)으로 나눠 살 때 만들어지는 평균단가예요. 1회 매수 금액이 얼마든 같은 가격대에 샀다면 평단은 똑같이 나와요.",
  "별지점": "현재 보유 평단에 그날의 별%를 더한 기준 가격이에요. V2.2·V3.0·V4.0에서 매수·쿼터매도 기준선으로 써요.",
  "리버스모드": "정해진 분할(예: 40회)을 다 쓴 뒤에도 매도가 안 됐을 때, 남은 현금으로 4등분 쿼터매수와 5일 종가 평균 기준 MOC 매도를 번갈아 쓰는 방어 규칙이에요.",
  "경기순환 업종": "반도체처럼 호황과 불황(설비 증설→공급 과잉→감산→부족) 주기가 뚜렷해 주가 등락폭이 큰 업종을 말해요.",
  "손실·회복 비대칭": "원금이 반토막(-50%) 나면 본전을 찾으려면 +50%가 아니라 +100%가 올라야 하는 비대칭 수학 성질이에요.",
  "생존 편향": "끝까지 살아남아 성과가 좋았던 종목·기간만 골라 테스트해서 실제보다 훨씬 안전해 보이게 만드는 착시예요.",
  "G값 (완충 계수)": "VR 5.0에서 대기 현금(Pool)을 목표 평가금(V)에 얼마나 천천히 반영할지 정하는 숫자예요. G가 클수록 보수적으로 움직여요.",
  "VIX": "앞으로 30일 시장 변동성 기대를 나타내는 지수예요. 높을수록 투자자들이 불안해한다는 뜻으로 읽어요.",
  "공포탐욕지수": "시장 심리를 0(극단적 공포)~100(극단적 탐욕)으로 나타낸 지표예요. 숫자 자체보다 방향과 극단 구간을 봐요.",
  "낙폭": "고점에서 현재까지 얼마나 떨어졌는지를 %로 나타낸 값이에요. -10%면 고점 대비 10% 하락했다는 뜻이에요.",
  "환율": "달러 1개를 사는 데 필요한 원화예요. 오르면 원화 가치가 떨어진 것이고, 미국 주식 원화 평가액에는 플러스로 작용해요.",
  "기준금리": "중앙은행이 정하는 정책 금리예요. 오르면 돈 빌리는 비용이 비싸져 주식 밸류에이션에 부담이 돼요.",
  "하이일드 스프레드": "신용등급 낮은 회사채 금리와 국채 금리의 차이예요. 벌어질수록 신용 불안을 크게 본다는 신호예요.",
  "역레포": "은행·펀드가 남는 현금을 연준에 하룻밤 맡기는 창구예요. 잔액이 줄면 그 돈이 시장으로 나왔다는 뜻으로 읽어요.",
  "TGA": "미국 재무부의 연준 계좌 잔액이에요. 늘면 시중 유동성이 흡수되고, 줄면 풀리는 방향으로 봐요.",
  "MMF": "단기 국채 등에 투자하는 머니마켓펀드예요. 잔액이 크면 대기 자금이 많다는 뜻으로 읽어요.",
  "섹터": "비슷한 업종끼리 묶은 분류예요. 반도체·금융처럼 섹터별로 강약을 비교하면 돈이 어디로 가는지 보여요.",
  "상관관계": "두 자산이 같이 움직이는 정도예요. 1에 가까우면 같은 방향, -1에 가까우면 반대 방향으로 움직여요.",
  "백테스트": "과거 데이터로 규칙을 시험해 보는 거예요. 과거에 잘 됐다고 미래가 보장되지는 않아요.",
  "평단": "평균단가의 줄임말로, 내가 산 주식의 평균 매수 가격이에요.",
  "쿼터매도": "보유량의 4분의 1만 파는 규칙이에요. 리버스모드에서 현금을 조금씩 만들 때 써요.",
  "MOC": "장 마감 가격으로 체결되는 주문 방식이에요. 종가 기준 규칙에서 써요."
};

const COL_DOCS = [
  {
    id: "volatility-decay",
    cat: "레버리지 원리",
    title: "1. 변동성 끌림 — 제자리에 와도 왜 손실이 날까?",
    summary: "일간 3배 복리 구조 때문에 횡보장에서 원금이 깎이는 이유와 왕복·10일 횡보 숫자 예시",
    source: "quantstack.app/analysis/volatility-decay/",
    terms: ["변동성 끌림", "일간 수익률 3배"],
    sections: [
      {
        heading: "핵심 원리: 가격 3배가 아니라 '하루 수익률 3배'",
        body: "TQQQ나 SOXL은 지수가 한 달간 +10% 올랐다고 +30% 오르는 상품이 아니에요. 매일 장이 끝날 때마다 '그날 하루 등락률 × 3'을 적용해 새로 시작하기 때문에, 오르내림이 반복되면 기준점이 달라져 원금이 조금씩 줄어들어요."
      },
      {
        heading: "숫자 예시 ①: 한 번 오르고 원점 복귀할 때",
        table: {
          headers: ["구분", "시작", "1일차 (+10%)", "2일차 (-9.09%)", "최종 손익"],
          rows: [
            ["기초지수 (1배)", "100.00", "110.00", "100.00", "0.00% (제자리)"],
            ["3배 ETF (일간 3배)", "100.00", "130.00 (+30%)", "94.55 (-27.27%)", "-5.45% (원금 감소)"]
          ]
        }
      },
      {
        heading: "숫자 예시 ②: 매일 ±5%씩 10일(5회 왕복) 횡보할 때",
        list: [
          "1배 기초지수: (1.05 × 0.95)를 5번 곱하면 98.76이 되어 -1.24% 손실에 그쳐요.",
          "3배 ETF: 하루 +15%, 다음 날 -15%가 5번 반복되면 (1.15 × 0.85)^5 = 89.24가 되어 -10.76%가 빠져요.",
          "결론: 방향 없이 위아래로 크게 흔들리는 장이 길어질수록 3배 상품은 가만히 있어도 원금이 녹아요."
        ]
      }
    ],
    note: "변동성 끌림은 규칙이 고장 나서 생기는 게 아니라 일간 3배 상품의 수학적 성질이에요. 그래서 무한매수법은 한 번에 다 넣지 않고 나눠 사는 규칙을 씁니다."
  },
  {
    id: "split-buying-math",
    cat: "분할 수학",
    title: "2. 분할 매수 수학 — 나눠 사면 평단이 어떻게 움직일까?",
    summary: "한 번에 살 때와 4일 나눠 살 때의 평단·수익률 차이, 감정적 물타기와의 구분",
    source: "quantstack.app/analysis/split-buying-math/",
    terms: ["조화평균", "별지점"],
    sections: [
      {
        heading: "평단의 기본 공식",
        body: "평균단가(평단)는 '내가 넣은 총 달러 ÷ 내가 가진 총 주식 수'예요. 같은 금액을 넣더라도 주가가 내려갔을 때 사면 주식을 더 많이 받기 때문에 평단이 아래로 내려와요."
      },
      {
        heading: "숫자 예시: 주가 100 → 90 → 80 → 90 (4일째 $90 종료)",
        table: {
          headers: ["방식", "매수 내역", "보유 수량", "평단", "최종 평가금 (손익)"],
          rows: [
            ["일시불 ($400)", "1일차 $100에 전액", "4.0000주", "$100.00", "$360.00 (-10.00%)"],
            ["4일 분할 ($100×4)", "1.00 + 1.1111 + 1.25 + 1.1111주", "4.4722주", "$89.44", "$402.50 (+0.63%)"]
          ]
        }
      },
      {
        heading: "감정적 물타기와 무엇이 다를까?",
        list: [
          "감정적 물타기: '이제 바닥이겠지' 하는 느낌으로 금액과 시점을 즉흥적으로 정해 실탄이 금방 마릅니다.",
          "규칙 분할 매수: 총 시드를 미리 쪼개 두고(V2.2·V4.0은 40분할, V3.0은 20분할) 정해진 가격 공식(평단·별지점)으로만 기계적으로 나눠 삽니다."
        ]
      }
    ],
    note: "분할 매수는 주가가 떨어질 때 싸게 수량을 모아 반등 시 탈출 문턱을 낮춰 주는 계산법이에요."
  },
  {
    id: "split-count",
    cat: "분할 수학",
    title: "3. 20분할 vs 40분할 — 실제로 무엇이 달라질까?",
    summary: "정액 분할의 평단은 조화평균이라 같지만, 투입 속도와 평가 손실 금액이 2배 차이 나는 이유",
    source: "quantstack.app/analysis/split-count/",
    terms: ["조화평균"],
    sections: [
      {
        heading: "흔한 오해: '40분할이 20분할보다 평단이 더 잘 내려간다?'",
        body: "매일 같은 금액 M을 가격 p₁, p₂, … pₙ에 나눠 사면 평단은 'n ÷ (1/p₁ + 1/p₂ + … + 1/pₙ)'가 돼요. 이 식에서 1회 매수 금액 M이 위아래로 약분되어 사라지므로, 같은 날 같은 가격에 샀다면 20분할이든 40분할이든 평단과 수익률(%)은 완전히 같아요."
      },
      {
        heading: "숫자 예시: $100에서 10거래일간 매일 -2% 하락 ($83.37 도달, 시드 $4,000)",
        table: {
          headers: ["항목", "40분할 ($100/일)", "20분할 ($200/일)", "차이"],
          rows: [
            ["10일간 총 투입금", "$1,000 (시드의 25%)", "$2,000 (시드의 50%)", "투입 속도 2배"],
            ["조화평균 평단", "$91.16", "$91.16", "동일"],
            ["수익률 (종가 $83.37 기준)", "-8.54%", "-8.54%", "동일"],
            ["실제 평가 손익 금액", "-$85.36", "-$170.73", "손실 금액 2배"]
          ]
        }
      },
      {
        heading: "결국 무엇을 고르는 선택인가요?",
        list: [
          "20분할 (V3.0 기본): 20일 만에 실탄을 다 쓰므로 상승장에선 회전이 빠르지만, 긴 하락장에선 2배 빨리 현금이 바닥나요.",
          "40분할 (V2.2·V4.0 기본): 같은 하락장에서 절반만 투입한 채 버틸 수 있어 하락장 방어 여유가 더 큽니다."
        ]
      }
    ],
    note: "분할 수를 늘리는 건 평단을 더 낮추기 위해서가 아니라, 하락이 길어질 때 내 현금이 버티는 날짜를 늘리기 위해서예요."
  },
  {
    id: "tqqq-vs-soxl",
    cat: "종목·버전",
    title: "4. TQQQ vs SOXL — 왜 숫자 기준이 다를까?",
    summary: "나스닥100(100종목)과 반도체(약 30종목)의 구조 차이와 IB01 검증 별% 공식 비교",
    source: "quantstack.app/analysis/tqqq-vs-soxl/",
    terms: ["경기순환 업종", "별지점", "리버스모드"],
    sections: [
      {
        heading: "기초지수의 성격 차이",
        list: [
          "TQQQ (나스닥100 3배): 빅테크·소프트웨어·소비재·헬스케어 등 100개 대형주가 섞여 있어 한 업종 충격이 어느 정도 분산돼요.",
          "SOXL (반도체 3배): 약 30개 반도체 기업에 집중된 경기순환 업종이라 호황·불황에 따라 일간 등락폭이 훨씬 커요."
        ]
      },
      {
        heading: "IB01 정본 기준 두 종목의 공식 차이",
        table: {
          headers: ["기준 항목", "TQQQ", "SOXL"],
          rows: [
            ["목표 수익률 (V3.0·V4.0)", "+15%", "+20%"],
            ["40분할 별% 공식 (V4.0)", "15 − (0.75 × T)", "20 − T"],
            ["20분할 별% 공식 (V3.0)", "15 − (1.5 × T)", "20 − (2 × T)"],
            ["리버스모드 탈출 기준", "평단 대비 -15% 회복", "평단 대비 -20% 회복"]
          ]
        }
      }
    ],
    note: "SOXL은 하루 변동폭이 크기 때문에 목표 수익률(+20%)과 별% 폭을 TQQQ(+15%)보다 넓게 잡아 잦은 흔들림을 견디게 설계됐어요."
  },
  {
    id: "five-misconceptions",
    cat: "레버리지 원리",
    title: "5. 시작 전 바로잡는 3배 레버리지 오해 5가지",
    summary: "수익률 3배 착각, 무패 신화, 기한 있는 자금 투입 등 계좌가 흔들리는 대표 이유 5가지",
    source: "quantstack.app/analysis/five-misconceptions/",
    terms: ["변동성 끌림", "일간 수익률 3배"],
    sections: [
      {
        heading: "규칙보다 먼저 짚어야 할 5가지 착각",
        list: [
          "1. '지수가 10% 오르면 30% 번다' — 횡보 구간이 끼면 일간 3배 복리 때문에 30%보다 적게 오르거나 오히려 손실이 날 수 있어요.",
          "2. '규칙대로만 하면 절대 안 잃는다' — 분할 매수는 반등 확률과 회복 속도를 높이는 관리 도구이지 무패 보증서가 아니에요.",
          "3. '곧 쓸 돈도 분할이니 괜찮다' — 전세금·세금처럼 기한이 정해진 돈은 가장 싸게 담아야 할 하락 구간에서 강제로 팔게 만들어요.",
          "4. '40분할이면 무조건 버틴다' — 큰 하락장에서는 40회차가 모두 찰 수 있으므로 소진 후 리버스모드(또는 예비금) 규칙을 미리 알아둬야 해요.",
          "5. '장중에 싸 보이면 바로 산다' — LOC 종가 기준 규칙을 어기고 장중 감으로 매수하면 회차(T)와 별% 기준선이 꼬여요."
        ]
      }
    ],
    note: "투자앱은 규칙 계산과 기록을 도와주는 도구일 뿐이며, 언제 사고팔지 최종 판단은 본인의 자금 계획에 따라 직접 결정해야 해요."
  },
  {
    id: "version-evolution",
    cat: "종목·버전",
    title: "6. 무한매수법 버전 진화 (V2.2 → V3.0 → V4.0)",
    summary: "IB01 검증 정본 기준으로 정리한 버전별 핵심 변화와 설계 의도",
    source: "quantstack.app/analysis/version-evolution/",
    terms: ["별지점", "리버스모드"],
    sections: [
      {
        heading: "왜 버전이 계속 바뀌었을까?",
        body: "버전이 올라갈수록 핵심 목표는 세 가지였어요. ① 사람마다 다르게 해석하지 않게 가격 규칙을 딱 정하기, ② 후반전과 실탄 소진 뒤 탈출 방법 만들기, ③ 수익을 다음 사이클에 자연스럽게 이어 주기."
      },
      {
        heading: "IB01 검증 정본 버전 비교",
        table: {
          headers: ["버전", "기본 분할", "1회 매수금", "핵심 특징"],
          rows: [
            ["V2.2", "40분할", "총원금 ÷ 40 (고정)", "별%=10−T÷2, 평단+10% 목표, 단순 표준형"],
            ["V3.0", "20분할", "총원금 ÷ 20 (고정)", "TQQQ +15%/SOXL +20%, 반복리·빠른 회전"],
            ["V4.0", "40분할", "남은현금 ÷ (분할−T)", "소진 시 5일 종가 평균 기반 리버스모드 전환"]
          ]
        }
      }
    ],
    note: "구버전(V2.0·V2.1)은 현재 실사용 빈도가 낮아 별도 계산기 화면을 두지 않고, 앱에서는 V2.2·V3.0·V4.0 정본 엔진만 연결해요."
  },
  {
    id: "loss-recovery",
    cat: "레버리지 원리",
    title: "7. 손실과 회복의 비대칭 — -50%면 왜 +100%가 필요할까?",
    summary: "낙폭이 깊어질수록 본전 회복에 필요한 상승률이 기하급수적으로 커지는 수학",
    source: "quantstack.app/basics/loss-recovery/",
    terms: ["손실·회복 비대칭"],
    sections: [
      {
        heading: "회복률 공식: 손실률 ÷ (1 − 손실률)",
        body: "100달러가 50% 빠져 50달러가 되면, 다시 100달러가 되기 위해서는 50달러 기준으로 +50달러(+100%)가 올라야 해요. 기준 금액이 줄어들었기 때문이에요."
      },
      {
        heading: "주요 낙폭별 본전 회복 필요 수익률",
        table: {
          headers: ["현재 손실률", "남은 원금 ($100 기준)", "본전 회복 필요 상승률"],
          rows: [
            ["-10%", "$90.00", "+11.1%"],
            ["-30%", "$70.00", "+42.9%"],
            ["-50%", "$50.00", "+100.0%"],
            ["-80%", "$20.00", "+400.0%"]
          ]
        }
      }
    ],
    note: "3배 레버리지 ETF는 큰 하락이 오면 -50% 이상 빠지는 경우가 잦아서, 처음부터 시드를 쪼개 평단을 낮추는 구조가 중요해요."
  },
  {
    id: "backtest-trap",
    cat: "리스크·VR",
    title: "8. 백테스트 함정과 검수 기준 (IB14 연계)",
    summary: "과거 수익률 그래프만 보고 안심하면 위험한 3가지 이유와 검수 체크포인트",
    source: "quantstack.app/analysis/backtest-trap/",
    terms: ["생존 편향"],
    sections: [
      {
        heading: "과거 숫자를 그대로 믿으면 안 되는 이유",
        list: [
          "1. 구간 선택 편향: 2011~2021년처럼 미국 빅테크가 길게 오른 기간만 자르면 어떤 규칙도 좋아 보여요.",
          "2. 생존 편향: 지금 살아남아 인기 있는 종목만 골라 돌리면 망하거나 상장폐지된 위험이 빠져요.",
          "3. 비용·세금 누락: 매매 수수료, 환전 비용, 연 22% 양도소득세(250만원 공제 후)를 빼고 계산하면 실제 손에 쥐는 돈과 크게 달라져요."
        ]
      }
    ],
    note: "우리 앱의 '전략 > 백테스트' 탭은 수수료(bp)와 기간·종목을 함께 표시하며, 261217-IB14 검수 기준에 따라 세금 미반영 한계를 함께 고지해요."
  },
  {
    id: "vr-parameters",
    cat: "리스크·VR",
    title: "9. VR 5.0 파라미터(G·밴드·Pool)와 자금 설계 (IB13 연계)",
    summary: "G값 10과 20의 차이, ±15% 밴드, 적립·거치·인출식 Pool 한도 이해하기",
    source: "quantstack.app/analysis/vr-parameters/",
    terms: ["G값 (완충 계수)"],
    sections: [
      {
        heading: "핵심 공식: 다음 V = 현재 V + (Pool ÷ G) + 적립/인출",
        list: [
          "G값(완충 계수): Pool이 $2,000일 때 G=10이면 다음 V가 +$200 오르지만, G=20이면 +$100만 올라 더 천천히 보수적으로 늘어나요.",
          "밴드폭 ±15%: V가 $10,000이면 평가금이 $8,500 ~ $11,500 사이에 있을 땐 매매하지 않고 2주를 그냥 넘겨요.",
          "유형별 Pool 한도: 적립식은 현금 유입이 있어 Pool을 75%까지 쓰고, 거치식은 50%, 인출식은 현금 확보를 위해 25% 한도로 보수적 운용을 해요."
        ]
      }
    ],
    note: "실제 내 숫자를 넣어 계산해 보려면 '전략 > VR 5.0' 탭을 이용하세요."
  }
];

let _colState = {
  q: "",
  cat: "전체",
  docId: COL_DOCS[0].id,
  showGlossary: false,
  calcUpPct: 10,
  calcLossPct: 50
};

function _colFiltered() {
  const q = String(_colState.q || "").trim().toLowerCase();
  const cat = _colState.cat || "전체";
  return COL_DOCS.filter((d) => {
    if (cat !== "전체" && d.cat !== cat) return false;
    if (!q) return true;
    const hay = [
      d.cat, d.title, d.summary, d.source, d.note || "",
      (d.terms || []).join(" "),
      (d.sections || []).map((s) => [
        s.heading || "", s.body || "",
        (s.list || []).join(" "),
        s.table ? s.table.headers.join(" ") + " " + s.table.rows.map((r) => r.join(" ")).join(" ") : ""
      ].join(" ")).join(" ")
    ].join(" ").toLowerCase();
    return hay.includes(q);
  });
}

function _colNum(v) { if (typeof v === "number" && isFinite(v)) return v; if (typeof v !== "string") return 0; const s = v.trim(); return /^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$/.test(s) ? Number(s.replace(/,/g, "")) : 0; } /* 261221-1726A 16진·지수·쉼표 표기가 엉뚱한 퍼센트로 계산됨 방지, 투자판단 아님 */ /* 261221-1228A 참값·배열이 숫자로 둔갑 방지, 판단 생성 아님 */
function calcColVolatility(upPct) {
  const u = Math.max(0, Math.min(30, _colNum(upPct) || 0)) / 100;
  // 왕복 원점 복귀: 올랐다가(1+u) 정확히 원점(1)으로 돌아오는 하락률 d = u / (1 + u)
  const d = u / (1 + u);
  const etf3 = 100 * (1 + 3 * u) * (1 - 3 * d);
  const ret3 = etf3 - 100;
  return { upPct: u * 100, downPct: d * 100, etf3, ret3 };
}

function calcColRecovery(lossPct) {
  const l = Math.max(0, Math.min(99, _colNum(lossPct) || 0)) / 100; /* 261221-1228A */
  const need = l > 0 ? (1 / (1 - l) - 1) * 100 : 0;
  return { lossPct: l * 100, remain: 100 * (1 - l), need };
}

function _colGlossaryHtml(terms) {
  const full = !(terms && terms.length);
  const keys = full ? Object.keys(COL_GLOSSARY) : terms;
  const search = full ? '<input type="search" placeholder="용어 검색 (예: VIX, 낙폭)" aria-label="용어 검색" style="width:100%;box-sizing:border-box;padding:10px;margin-bottom:8px" oninput="var q=this.value.trim();document.querySelectorAll(\'.gloss-card\').forEach(function(c){c.style.display=(!q||c.textContent.indexOf(q)>=0)?\'\':\'none\'})"><div class="note" style="margin:0 0 8px">카드를 누르면 설명이 뒤집혀 나와요. 용어 ' + keys.length + '개</div>' : "";
  return search + keys.map((k) => {
    const desc = COL_GLOSSARY[k];
    if (!desc) return "";
    const flip = full ? ' onclick="var d=this.querySelector(\'.gloss-desc\');d.style.display=d.style.display===\'none\'?\'\':\'none\'" role="button" tabindex="0" title="눌러서 설명 보기"' : "";
    const descStyle = full ? "display:none;" : "";
    return `<div class="gloss-card" data-term="${esc(k)}"${flip} style="padding:7px 9px;background:var(--inp-bg);border:1px solid var(--line);border-radius:9px;margin-bottom:6px;cursor:${full ? "pointer" : "default"}">
      <div style="font-size:12.5px;font-weight:700;color:var(--acc)">${esc(k)}${full ? " · 눌러보기" : ""}</div>
      <div class="gloss-desc" style="${descStyle}font-size:12px;color:var(--tx);margin-top:2px;line-height:1.5">${esc(desc)}</div>
    </div>`;
  }).join("");
}

function _colDocHtml(doc, idx, total, prevDoc, nextDoc) {
  const secHtml = (doc.sections || []).map((s) => {
    let html = `<div style="margin-top:12px"><div style="font-size:13.5px;font-weight:700;color:var(--acc);margin-bottom:6px">${esc(s.heading || "")}</div>`;
    if (s.body) html += `<div class="note" style="margin-top:0;color:var(--tx);font-size:13px">${esc(s.body)}</div>`;
    if (s.list && s.list.length) {
      html += `<ul style="margin:6px 0 0;padding-left:18px;font-size:13px;line-height:1.6;color:var(--tx)">` +
        s.list.map((item) => `<li style="margin-bottom:4px">${esc(item)}</li>`).join("") + `</ul>`;
    }
    if (s.table) {
      const ths = s.table.headers.map((h) => `<th>${esc(h)}</th>`).join("");
      const trs = s.table.rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("");
      html += `<div class="scroll" style="margin-top:6px"><table><tr>${ths}</tr>${trs}</table></div>`;
    }
    html += `</div>`;
    return html;
  }).join("");

  const termTags = (doc.terms || []).map((t) => `<span class="tag re">용어: ${esc(t)}</span>`).join("");

  return `
  <div class="card" id="colDocCard">
    <h2>${esc(doc.title)} <span class="tag ok">${esc(doc.cat)} · ${idx + 1}/${total}</span></h2>
    <div class="note" style="margin-top:0;margin-bottom:6px">${esc(doc.summary)}</div>
    <div class="note" style="margin-top:0;margin-bottom:8px">출처: ${esc(doc.source)} ${termTags}</div>
    ${secHtml}
    ${(doc.terms && doc.terms.length) ? `<div style="margin-top:12px"><div style="font-size:12px;font-weight:700;color:var(--dim);margin-bottom:6px">AX30 용어사전 연결</div>${_colGlossaryHtml(doc.terms)}</div>` : ""}
    ${doc.note ? `<div class="warn" style="margin-top:10px;margin-bottom:0">${esc(doc.note)}</div>` : ""}
    <div class="row" style="margin-top:12px;justify-content:space-between">
      <button class="btn sm ghost" data-act="colGo:${prevDoc ? prevDoc.id : ""}" ${prevDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>◀ 이전${prevDoc ? ": " + esc(prevDoc.title.split("—")[0].trim()) : ""}</button>
      <button class="btn sm ghost" data-act="colGo:${nextDoc ? nextDoc.id : ""}" ${nextDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>다음${nextDoc ? ": " + esc(nextDoc.title.split("—")[0].trim()) : ""} ▶</button>
    </div>
  </div>`;
}

function renderColumns() {
  const cats = ["전체", "레버리지 원리", "분할 수학", "종목·버전", "리스크·VR"];
  const list = _colFiltered();
  let curIdx = list.findIndex((d) => d.id === _colState.docId);
  if (curIdx < 0 && list.length > 0) {
    curIdx = 0;
    _colState.docId = list[0].id;
  }
  const curDoc = curIdx >= 0 ? list[curIdx] : null;
  const prevDoc = curIdx > 0 ? list[curIdx - 1] : null;
  const nextDoc = (curIdx >= 0 && curIdx < list.length - 1) ? list[curIdx + 1] : null;

  const catBtns = cats.map((c) =>
    `<button class="btn sm ${_colState.cat === c ? "" : "ghost"}" data-act="colCat:${c}">${esc(c)}</button>`
  ).join("");

  const tocHtml = list.length ? list.map((d) => {
    const active = curDoc && d.id === curDoc.id;
    return `<button class="btn sm ${active ? "" : "ghost"}" data-act="colGo:${d.id}" style="text-align:left;width:100%;justify-content:flex-start;margin-bottom:5px;display:flex;gap:6px;align-items:center">
      <span class="tag ${active ? "ok" : ""}" style="margin-left:0">${esc(d.cat)}</span>
      <span>${esc(d.title)}</span>
    </button>`;
  }).join("") : `<div class="empty">검색어에 맞는 칼럼이 없어요. <button class="btn sm ghost" data-act="colReset">전체 보기</button></div>`;

  const vCalc = calcColVolatility(_colState.calcUpPct);
  const rCalc = calcColRecovery(_colState.calcLossPct);

  return `
  <div class="card">
    <h2>레버리지 기초 칼럼 <span class="tag ok">${COL_DOCS.length}편 · 쉬운말 재작성</span></h2>
    <div style="margin-bottom:8px">
      <label for="colSearchInput">칼럼 검색 (예: 변동성 끌림, 조화평균, 20분할, SOXL, 회복)</label>
      <div class="row">
        <input id="colSearchInput" type="search" value="${esc(_colState.q)}" placeholder="찾고 싶은 주제나 용어를 입력하세요" style="flex:1;min-width:180px" oninput="colOnSearch(this.value)">
        <button class="btn sm ghost" data-act="colToggleGlossary">${_colState.showGlossary ? "용어사전 닫기" : "AX30 용어사전"}</button>
        ${_colState.q || _colState.cat !== "전체" ? `<button class="btn sm ghost" data-act="colReset">초기화</button>` : ""}
      </div>
    </div>
    <div class="row" style="margin-bottom:10px">${catBtns}</div>
    <div class="note" style="margin-top:0;margin-bottom:8px">검색 결과 ${list.length}편 / 전체 ${COL_DOCS.length}편 · 공식 검증은 261217-IB01 기준</div>
    ${_colState.showGlossary ? `<div style="margin-bottom:10px">${_colGlossaryHtml()}</div>` : ""}
    <div id="colToc">${tocHtml}</div>
  </div>
  <div id="colBody">${curDoc ? _colDocHtml(curDoc, curIdx, list.length, prevDoc, nextDoc) : ""}</div>
  <div class="card">
    <h2>숫자 직접 확인해 보기 <span class="hint">공부용 미니 계산</span></h2>
    <div class="grid">
      <div>
        <label for="colUpInput">기초지수 왕복 등락폭 (+%, 최대 30)</label>
        <input id="colUpInput" type="number" min="0" max="30" step="1" value="${esc(_colState.calcUpPct)}" oninput="colCalcChange('up', this.value)">
        <div class="note" id="colVolOut">기초 +${vCalc.upPct.toFixed(0)}% 후 -${vCalc.downPct.toFixed(2)}% (원점) → 3배 ETF ${vCalc.etf3.toFixed(2)} (${vCalc.ret3.toFixed(2)}%)</div>
      </div>
      <div>
        <label for="colLossInput">계좌 손실률 (-%, 0~99)</label>
        <input id="colLossInput" type="number" min="0" max="99" step="1" value="${esc(_colState.calcLossPct)}" oninput="colCalcChange('loss', this.value)">
        <div class="note" id="colRecOut">-${rCalc.lossPct.toFixed(0)}% 하락(남은 돈 $${rCalc.remain.toFixed(0)}) → 본전 회복 필요 +${rCalc.need.toFixed(1)}%</div>
      </div>
    </div>
  </div>
  <div class="card">
    <h2>출처 및 안내 <span class="hint">참고 학습용</span></h2>
    <div class="note">
      · 출처: quantstack.app/analysis/ · quantstack.app/basics/ 칼럼을 바탕으로 우리 쉬운 말로 다시 썼어요.<br>
      · 공식·수치는 261217-IB01 검증 기준을 따르며, 사라·팔라 판단이나 자동 주문 기능은 제공하지 않아요.
    </div>
  </div>`;
}

function colOnSearch(val) {
  _colState.q = val;
  const list = _colFiltered();
  if (list.length > 0 && !list.some((d) => d.id === _colState.docId)) {
    _colState.docId = list[0].id;
  }
  const v = el("view");
  if (v) {
    const pos = el("colSearchInput") ? el("colSearchInput").selectionStart : null;
    v.innerHTML = renderColumns();
    if (typeof bindView === "function") bindView();
    const inp = el("colSearchInput");
    if (inp) {
      inp.focus();
      if (pos !== null && typeof inp.setSelectionRange === "function") {
        try { inp.setSelectionRange(pos, pos); } catch (_) {}
      }
    }
  }
}

function colCalcChange(kind, val) {
  if (kind === "up") {
    _colState.calcUpPct = val;
    const vCalc = calcColVolatility(val);
    const out = el("colVolOut");
    if (out) out.textContent = `기초 +${vCalc.upPct.toFixed(0)}% 후 -${vCalc.downPct.toFixed(2)}% (원점) → 3배 ETF ${vCalc.etf3.toFixed(2)} (${vCalc.ret3.toFixed(2)}%)`;
  } else if (kind === "loss") {
    _colState.calcLossPct = val;
    const rCalc = calcColRecovery(val);
    const out = el("colRecOut");
    if (out) out.textContent = `-${rCalc.lossPct.toFixed(0)}% 하락(남은 돈 $${rCalc.remain.toFixed(0)}) → 본전 회복 필요 +${rCalc.need.toFixed(1)}%`;
  }
}

function _colBtnVal(b,prefix){ try{ const a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; return a.startsWith(prefix)?a.slice(prefix.length).trim():""; }catch(e){ return ""; } } /* 261221-1805A 모르는 분류·글 버튼값은 현재 화면 유지하고 무시, 투자판단 아님 */
Object.assign(ACT, {
  colCat: (b) => {
    const cat = _colBtnVal(b,"colCat:"); if (["전체","레버리지 원리","분할 수학","종목·버전","리스크·VR"].indexOf(cat)<0) return; _colState.cat = cat;
    const list = _colFiltered();
    if (list.length > 0 && !list.some((d) => d.id === _colState.docId)) {
      _colState.docId = list[0].id;
    }
    render();
  },
  colGo: (b) => {
    const id = _colBtnVal(b,"colGo:");
    if (!id || !COL_DOCS.some((d)=>d&&d.id===id)) return;
    _colState.docId = id;
    render();
    const card = el("colDocCard");
    if (card && typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  },
  colToggleGlossary: () => {
    _colState.showGlossary = !_colState.showGlossary;
    render();
  },
  colReset: () => {
    _colState.q = "";
    _colState.cat = "전체";
    _colState.docId = COL_DOCS[0].id;
    render();
  }
});

/* ===== 22-onboarding.js ===== */
/* ===== 22-onboarding.js — 사용 가이드 5단계 첫 안내 모달 · 다시 보기 · 항목별 도움말(i) 버튼 (261217-IB15) ===== */
(() => {
  const TOUR_KEY = "mw_invest_tour_v1_done";

  /* 5단계 처음 열기 안내 (쉬운 우리말 · IB01 정본 공식 기준 · 매매 추천/자동주문 배제) */
  const TOUR_STEPS = [
    {
      step: 1,
      badge: "1단계 · 앱 소개",
      title: "무한매수 · VR 5.0 계산 도우미",
      summary: "정해진 규칙대로 분할 매수·매도 가격을 계산해 주는 도구예요.",
      points: [
        "이 앱은 계산만 해요. 종목 추천, 사라·팔라 판단, 자동주문은 하지 않아요.",
        "아래 5개 탭(홈 · 차트 · 뉴스 · 전략 · 기록)으로 오늘 확인할 숫자를 한곳에 모았어요.",
        "처음 쓰신다면 5단계 안내를 끝까지 넘겨 보시고, 언제든 화면 위 '? 안내'로 다시 열 수 있어요."
      ],
      tip: "모든 입력값은 서버가 아니라 내 기기 브라우저에만 저장돼요."
    },
    {
      step: 2,
      badge: "2단계 · 버전과 원금",
      title: "내 방식과 투자원금(Seed) 정하기",
      summary: "전략 → 오늘의 주문에서 버전과 분할 수를 먼저 맞춰요.",
      points: [
        "V4.0(기본 · 40분할): 남은 현금을 남은 회차(분할수 − T)로 나누어 1회 매수금을 정해요.",
        "V3.0(20분할)은 회전이 빠르고, V2.2(40분할)는 평단 +10%를 목표로 잡아요.",
        "투자원금(Seed)은 중간에 생활비로 빼지 않을 여유 달러 금액으로 정하는 게 좋아요."
      ],
      tip: "1회 매수금이 대상 종목 1~2주 가격보다 작으면 0주가 될 수 있어요."
    },
    {
      step: 3,
      badge: "3단계 · 오늘의 주문 읽기",
      title: "별지점과 LOC · 지정가 주문",
      summary: "IB01 검증 공식으로 오늘의 기준선(별지점)을 계산해요.",
      points: [
        "별% 공식: V4.0 기준 TQQQ는 15 − (0.75 × T), SOXL은 20 − T예요.",
        "매수 LOC: 정규장 종가가 내가 적은 가격 이하일 때만 체결돼요. (큰수 매수는 별지점 − $0.01)",
        "목표 매도(+10% / +15% / +20%)는 장중에도 체결되는 일반 지정가로 걸어 둬요."
      ],
      tip: "실제 주문 전에는 증권사 화면에서 가격과 수량을 한 번 더 확인하세요."
    },
    {
      step: 4,
      badge: "4단계 · 회차 T와 기록",
      title: "체결 후 기록 남기고 흐름 이어가기",
      summary: "기록 탭에 체결 내역을 적으면 보유 수량과 회차(T)가 자동으로 맞춰져요.",
      points: [
        "회차 T는 누적 투입금을 1회 매수금으로 나눈 진행 단계예요. (소수 둘째 자리 올림)",
        "분할 수(예: 40회)를 모두 쓴 뒤에도 매도가 안 되면 V4.0 리버스모드 규칙으로 방어해요.",
        "VR 5.0은 매일 주문 대신 2주마다 목표 평가금(V)과 밴드(±15%)를 비교해 판단해요."
      ],
      tip: "설정 탭의 내보내기(JSON)로 매매 기록을 언제든 백업할 수 있어요."
    },
    {
      step: 5,
      badge: "5단계 · 도움말(i) 활용",
      title: "궁금한 칸 옆의 i 버튼을 눌러 보세요",
      summary: "입력칸마다 쉬운말 도움말과 지표사전 연결을 붙였어요.",
      points: [
        "투자원금, 분할수, 회차 T, Pool, G값 등 라벨 옆 i 버튼을 누르면 바로 뜻과 예시가 열려요.",
        "더 깊은 설명이 필요하면 전략 → 가이드(6편)와 기초 칼럼(9편 · 용어사전)을 참고하세요.",
        "이제 아래 '완료하고 시작하기'를 누르면 바로 계산기를 쓸 수 있어요."
      ],
      tip: "다시 보고 싶을 때는 상단 '? 안내' 버튼이나 설정 → '5단계 안내 다시 보기'를 누르세요."
    }
  ];

  /* 항목별 도움말 사전 (21-columns.js COL_GLOSSARY 재사용 + 입력칸별 쉬운말) */
  function getHelpTip(key) {
    const g = (typeof COL_GLOSSARY === "object" && COL_GLOSSARY) ? COL_GLOSSARY : {};
    const dict = {
      "calc.ticker": {
        title: "종목 (티커)",
        body: "계산할 미국 ETF 종목 코드예요. 주로 나스닥 3배(TQQQ), 반도체 3배(SOXL), 나스닥 2배(QLD) 등을 입력해요.",
        example: "위 버튼(TQQQ · SOXL · QLD · UPRO)을 누르면 바로 바뀌고 종가도 함께 불러와요."
      },
      "calc.capital": {
        title: "투자원금 (Seed, $)",
        body: "한 사이클에 투입하기로 정한 전체 달러 금액이에요. 이 금액을 분할수로 나누어 1회 매수금을 계산해요.",
        example: "예: $4,000을 40분할로 시작하면 1회 매수금은 $100예요."
      },
      "calc.split": {
        title: "분할수",
        body: "투자원금을 몇 번에 나누어 살지 정하는 숫자예요. 숫자가 클수록 하락장이 길어질 때 현금이 더 오래 버텨요.",
        example: "V2.2 · V4.0 기본은 40분할, V3.0 기본은 20분할이에요."
      },
      "calc.qty": {
        title: "보유수량 (주)",
        body: "이번 사이클에서 지금까지 체결되어 계좌에 실제로 들고 있는 주식 수예요.",
        example: "아직 첫 매수 전이라면 0을 입력해요."
      },
      "calc.price": {
        title: "현재가 ($)",
        body: "주문 수량을 계산할 때 기준으로 쓰는 1주 가격이에요. '현재가 불러오기'를 누르면 최근 수집 종가가 들어가요.",
        example: "장 시작 전에는 전일 종가를 기준으로 넣으면 돼요."
      },
      "calc.invested": {
        title: "누적 투입금 ($)",
        body: "이번 사이클을 시작하고 지금까지 매수에 쓴 총 달러 금액이에요. 회차 T와 남은 현금을 계산할 때 쓰여요.",
        example: "V4.0은 (투자원금 − 누적 투입금) ÷ (분할수 − T)로 1회 매수금을 계산해요."
      },
      "calc.avgOverride": {
        title: "평단가 ($)",
        body: g["별지점"]
          ? "내 보유 주식의 평균 매수 단가예요. 비워 두면(0) 누적 투입금 ÷ 보유수량으로 자동 계산해요. " + g["별지점"]
          : "내 보유 주식의 평균 매수 단가예요. 비워 두면(0) 누적 투입금 ÷ 보유수량으로 자동 계산해요.",
        example: "증권사 앱에 찍힌 평단가와 소수점 차이가 날 때 직접 입력해 맞출 수 있어요."
      },
      "calc.tOverride": {
        title: "회차 T",
        body: "전체 분할 중 몇 회차까지 진행됐는지 보여 주는 숫자예요. 비워 두면 누적 투입금 ÷ 1회 매수금으로 자동 계산돼요.",
        example: "T가 분할수의 절반 미만이면 전반전, 절반 이상이면 후반전으로 나뉘어요."
      },
      "vr.v": {
        title: "V (목표 평가금, $)",
        body: "VR 5.0에서 기준이 되는 목표 주식 평가금이에요. 2주마다 현재 평가금이 V의 ±밴드 밖으로 나가면 매수·매도를 계산해요.",
        example: "다음 V = 현재 V + (Pool ÷ G) + 적립/인출금"
      },
      "vr.pool": {
        title: "Pool (대기 현금, $)",
        body: "주가가 밴드 아래로 내려갔을 때 매수에 쓸 수 있도록 따로 떼어 둔 현금이에요.",
        example: "매도하면 Pool이 늘어나고, 매수하면 Pool이 줄어들어요."
      },
      "vr.g": {
        title: "G (완충 계수)",
        body: g["G값 (완충 계수)"] || "대기 현금(Pool)을 목표 평가금(V)에 얼마나 천천히 반영할지 정하는 숫자예요. G가 클수록 보수적으로 움직여요.",
        example: "초기·소액은 /10, 자산이 커지거나 보수적 운용은 /20 ~ /40을 많이 써요."
      },
      "vr.deposit": {
        title: "사이클 적립 / 인출 ($)",
        body: "2주 사이클마다 계좌에 새로 넣는 돈(+)이나 생활비로 빼는 돈(−)이에요. 거치식은 0을 입력해요.",
        example: "적립식이면 +250, 인출식이면 −250처럼 적어요."
      },
      "vr.band": {
        title: "밴드폭 (%)",
        body: "목표 평가금(V)에서 위아래 몇 % 이상 벗어났을 때 거래할지 정하는 기준이에요.",
        example: "기본 ±15%를 쓰면 V의 85% ~ 115% 안에서는 거래하지 않고 기다려요."
      },
      "vr.poolLimit": {
        title: "Pool 한도 (%)",
        body: "한 번의 2주 사이클에서 대기 현금(Pool) 중 최대 몇 %까지만 매수에 쓸지 제한하는 안전장치예요.",
        example: "보통 적립식 75%, 거치식 50%, 인출식 25%를 기준으로 잡아요."
      }
    };
    return (typeof key === "string" && Object.prototype.hasOwnProperty.call(dict, key)) ? dict[key] : null; /* 261221-2036B 상속 이름 도움말이 빈 창으로 열림 방지, 투자판단 아님 */
  }

  function injectTourStyles() {
    if (document.getElementById("invTourStyles")) return;
    const st = document.createElement("style");
    st.id = "invTourStyles";
    st.textContent = `
      .tour-reopen-btn{margin-left:auto;border:1px solid var(--line,#243149);background:#151f33;color:#93a4bf;border-radius:999px;padding:4px 10px;font-size:11.5px;font-weight:700;cursor:pointer;font-family:inherit;white-space:nowrap}
      .tour-reopen-btn:hover{color:#e6edf7;border-color:#38bdf8}
      .lbl-row{display:flex;align-items:center;justify-content:space-between;gap:4px;margin-bottom:3px}
      .lbl-row label{margin-bottom:0}
      .info-i{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:999px;border:1px solid rgba(56,189,248,.45);background:rgba(56,189,248,.12);color:#7dd3fc;font-size:11px;font-weight:800;font-style:italic;cursor:pointer;padding:0;flex:0 0 auto;line-height:1;font-family:Georgia,serif}
      .info-i:hover{background:rgba(56,189,248,.25);color:#fff}
      .inv-modal-back{position:fixed;inset:0;background:rgba(5,9,18,.76);backdrop-filter:blur(3px);z-index:100;display:flex;align-items:center;justify-content:center;padding:14px}
      .inv-modal{width:100%;max-width:460px;background:#151f33;border:1px solid #2b3c5a;border-radius:16px;padding:16px;color:#e6edf7;box-shadow:0 18px 48px rgba(0,0,0,.55);max-height:88vh;overflow-y:auto}
      .inv-modal-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}
      .inv-modal-badge{display:inline-block;padding:3px 9px;border-radius:999px;background:rgba(56,189,248,.16);color:#7dd3fc;font-size:11.5px;font-weight:700}
      .inv-modal-x{border:0;background:#1d2b45;color:#93a4bf;width:28px;height:28px;border-radius:8px;font-size:14px;font-weight:700;cursor:pointer}
      .inv-dots{display:flex;gap:5px;margin-bottom:12px}
      .inv-dot{flex:1;height:4px;border-radius:999px;background:#243149;transition:background .2s}
      .inv-dot.on{background:#38bdf8}
      .inv-dot.done{background:rgba(56,189,248,.45)}
      .inv-modal h3{margin:0 0 6px;font-size:17px;line-height:1.35;color:#f8fafc}
      .inv-modal-sum{font-size:13px;color:#93a4bf;margin:0 0 12px;line-height:1.5}
      .inv-modal-pts{margin:0;padding-left:18px;font-size:13.5px;line-height:1.6;color:#e6edf7}
      .inv-modal-pts li{margin-bottom:7px}
      .inv-modal-tip{margin-top:12px;padding:9px 11px;border-radius:10px;background:#0e1728;border:1px solid #243149;font-size:12px;color:#93a4bf;line-height:1.5}
      .inv-modal-foot{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:14px;padding-top:12px;border-top:1px solid #243149}
      .inv-help-card{max-width:400px}
    `;
    document.head.appendChild(st);
  }

  let _tourIdx = 0;

  function closeModal() {
    const m = document.getElementById("invGuideModal");
    if (m) m.remove();
  }

  function markTourDone() {
    try { localStorage.setItem(TOUR_KEY, "1"); } catch (e) {}
  }

  function renderTourModal() {
    injectTourStyles();
    closeModal();
    const s = TOUR_STEPS[_tourIdx] || TOUR_STEPS[0];
    const dots = TOUR_STEPS.map((_, i) =>
      `<div class="inv-dot ${i === _tourIdx ? "on" : (i < _tourIdx ? "done" : "")}"></div>`
    ).join("");
    const isFirst = _tourIdx === 0;
    const isLast = _tourIdx === TOUR_STEPS.length - 1;
    const wrap = document.createElement("div");
    wrap.id = "invGuideModal";
    wrap.className = "inv-modal-back";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.innerHTML = `
      <div class="inv-modal">
        <div class="inv-modal-top">
          <span class="inv-modal-badge">${escLocal(s.badge)} (${s.step}/${TOUR_STEPS.length})</span>
          <button type="button" class="inv-modal-x" data-tour-act="skip" aria-label="안내 닫기">✕</button>
        </div>
        <div class="inv-dots">${dots}</div>
        <h3>${escLocal(s.title)}</h3>
        <p class="inv-modal-sum">${escLocal(s.summary)}</p>
        <ul class="inv-modal-pts">${s.points.map((p) => `<li>${escLocal(p)}</li>`).join("")}</ul>
        <div class="inv-modal-tip">${escLocal(s.tip)}</div>
        <div class="inv-modal-foot">
          <button type="button" class="btn sm ghost" data-tour-act="skip">건너뛰기</button>
          <div class="row" style="gap:6px">
            ${isFirst ? "" : `<button type="button" class="btn sm ghost" data-tour-act="prev">이전</button>`}
            <button type="button" class="btn sm" data-tour-act="${isLast ? "finish" : "next"}">${isLast ? "완료하고 시작하기" : "다음"}</button>
          </div>
        </div>
      </div>`;
    wrap.addEventListener("click", (e) => {
      if (e.target === wrap) {
        markTourDone();
        closeModal();
        return;
      }
      const btn = e.target.closest("[data-tour-act]");
      if (!btn) return;
      const act = btn.dataset.tourAct;
      if (act === "prev" && _tourIdx > 0) {
        _tourIdx--;
        renderTourModal();
      } else if (act === "next" && _tourIdx < TOUR_STEPS.length - 1) {
        _tourIdx++;
        renderTourModal();
      } else if (act === "finish") {
        markTourDone();
        closeModal();
        if (typeof toast === "function") toast("5단계 사용 안내를 마쳤어요");
      } else if (act === "skip") {
        markTourDone();
        closeModal();
      }
    });
    document.body.appendChild(wrap);
  }

  function openHelpModal(key) {
    const tip = getHelpTip(key);
    if (!tip) return;
    injectTourStyles();
    closeModal();
    const wrap = document.createElement("div");
    wrap.id = "invGuideModal";
    wrap.className = "inv-modal-back";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.innerHTML = `
      <div class="inv-modal inv-help-card">
        <div class="inv-modal-top">
          <span class="inv-modal-badge">항목 도움말 (i)</span>
          <button type="button" class="inv-modal-x" data-help-close="1" aria-label="도움말 닫기">✕</button>
        </div>
        <h3>${escLocal(tip.title)}</h3>
        <p class="inv-modal-sum" style="color:#e6edf7;margin-top:6px">${escLocal(tip.body)}</p>
        ${tip.example ? `<div class="inv-modal-tip">${escLocal(tip.example)}</div>` : ""}
        <div class="inv-modal-foot">
          ${typeof INV === "object" && typeof renderGuide === "function"
            ? `<button type="button" class="btn sm ghost" data-help-guide="1">가이드 탭 보기</button>`
            : `<span></span>`}
          <button type="button" class="btn sm" data-help-close="1">확인</button>
        </div>
      </div>`;
    wrap.addEventListener("click", (e) => {
      if (e.target === wrap || e.target.closest("[data-help-close]")) {
        closeModal();
        return;
      }
      if (e.target.closest("[data-help-guide]")) {
        closeModal();
        if (typeof INV === "object" && typeof render === "function") {
          INV.set("tab", "strategy");
          INV.set("stab", "guide");
          render();
        }
      }
    });
    document.body.appendChild(wrap);
  }

  function escLocal(s) {
    return typeof esc === "function"
      ? esc(s)
      : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /* 261221-1552A 16진·지수·참거짓·배열 표기 단계값이 엉뚱한 단계로 열리는 것 방지, 투자판단 아님 */
  function _tourStepNum(v) {
    let n = NaN;
    if (typeof v === "number") n = v;
    else if (typeof v === "string") {
      const t = v.trim();
      if (/^[+-]?\d+(\.\d+)?$/.test(t)) n = Number(t);
    }
    if (!Number.isFinite(n)) return 0;
    n = Math.floor(n);
    if (!Number.isFinite(n) || n < 0) return 0;
    return Math.min(TOUR_STEPS.length - 1, n);
  }

  window.openInvestTour = function openInvestTour(stepIdx) {
    _tourIdx = _tourStepNum(stepIdx);
    renderTourModal();
  };

  window.openFieldHelp = function openFieldHelp(key) {
    openHelpModal(key);
  };

  window.INV_TOUR_STEPS = TOUR_STEPS;
  window.getInvestHelpTip = getHelpTip;

  if (typeof ACT === "object" && ACT) {
    ACT.openTour = () => window.openInvestTour(0);
  }

  document.addEventListener("click", (e) => {
    const h = e.target.closest("[data-help]");
    if (h) {
      e.preventDefault();
      e.stopPropagation();
      openHelpModal(h.dataset.help);
      return;
    }
    const t = e.target.closest("#tourReopenBtn");
    if (t) {
      e.preventDefault();
      window.openInvestTour(0);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const m = document.getElementById("invGuideModal");
      if (m) {
        markTourDone();
        closeModal();
      }
    }
  });

  function initTour() {
    injectTourStyles();
    let done = false;
    try { done = localStorage.getItem(TOUR_KEY) === "1"; } catch (e) {}
    const slim = (typeof document !== "undefined" && document.documentElement.getAttribute("data-ui-slim") === "1");
    if (!done && !slim && window.INV_TOUR_AUTO !== false) {
      setTimeout(() => window.openInvestTour(0), 180);
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTour);
  } else {
    initTour();
  }
})();

/* ===== 23-search-theme.js ===== */
/* ===== 23-search-theme.js — 문서·앱 통합 검색(Ctrl+K) + 테마 자동/밝게/어둡게 (261217-IB16) ===== */
(function () {
  "use strict";

  const SEARCH_MODAL_ID = "invSearchModal";
  const STYLE_ID = "invSearchThemeStyle";
  const MODE_LABELS = { auto: "자동 (기기 설정)", light: "밝게", dark: "어둡게" };

  let _state = {
    open: false,
    q: "",
    activeIdx: 0,
    lastFocus: null
  };

  function getDesignApi() {
    if (window.AppShared && window.AppShared.design) return window.AppShared.design;
    if (window.DesignTheme) return window.DesignTheme;
    return null;
  }

  // 261221-0635A: 모드·테마 값의 공백·대문자를 정규화해 밝게/어둡게 표시가 어긋나지 않게 한다.
  function _normMode(v) {
    const s = String(v == null ? "" : v).trim().toLowerCase();
    return (s === "light" || s === "dark") ? s : "auto";
  }

  function _normThemeName(v) {
    const s = String(v == null ? "" : v).trim().toLowerCase();
    return s === "toss" ? "toss" : "default";
  }

  function getThemeMode() {
    const api = getDesignApi();
    if (api && typeof api.mode === "function") return _normMode(api.mode());
    try {
      return _normMode(localStorage.getItem("dt_mode"));
    } catch (e) {
      return "auto";
    }
  }

  function getResolvedThemeMode() {
    const m = getThemeMode();
    if (m === "light" || m === "dark") return m;
    try {
      return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
    } catch (e) {
      return "dark";
    }
  }

  function getThemeName() {
    const api = getDesignApi();
    if (api && typeof api.get === "function") return _normThemeName(api.get());
    try {
      return _normThemeName(localStorage.getItem("dt_theme"));
    } catch (e) {
      return "default";
    }
  }

  function applyDefaultMetaColor() {
    const name = getThemeName();
    if (name === "toss") return;
    const resolved = getResolvedThemeMode();
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", resolved === "dark" ? "#0b1220" : "#f4f6f9");
  }

  function setThemeMode(mode) {
    const next = _normMode(mode);
    const api = getDesignApi();
    if (api && typeof api.setMode === "function") {
      api.setMode(next);
    } else {
      try { localStorage.setItem("dt_mode", next); } catch (e) {}
      const resolved = next === "auto" ? getResolvedThemeMode() : next;
      document.documentElement.setAttribute("data-dt", getThemeName());
      document.documentElement.setAttribute("data-dt-mode", resolved);
    }
    applyDefaultMetaColor();
    syncThemeButtons();
    if (typeof toast === "function") toast("테마를 '" + (MODE_LABELS[next] || next) + "'(으)로 바꿨어요");
    return next;
  }

  function syncThemeButtons() {
    const mode = getThemeMode();
    const resolved = getResolvedThemeMode();
    const name = getThemeName();
    document.querySelectorAll("[data-inv-theme-mode]").forEach((btn) => {
      const m = btn.getAttribute("data-inv-theme-mode");
      const on = m === mode;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.classList.toggle("ghost", !on);
    });
    const statusEl = document.getElementById("invThemeStatusText");
    if (statusEl) {
      const themeLabel = name === "toss" ? "토스 스타일" : "기본 스타일";
      const modeLabel = MODE_LABELS[mode] || "자동";
      const resLabel = mode === "auto" ? ` (현재 ${resolved === "dark" ? "어둡게" : "밝게"})` : "";
      statusEl.textContent = `현재: ${themeLabel} · ${modeLabel}${resLabel}`;
    }
  }

  function buildSearchItems() {
    const items = [];

    const navTargets = [
      { id: "nav-home", group: "화면", title: "홈 대시보드", desc: "시장 온도, 주요 지수, 오늘 요약 보기", keys: "홈 대시보드 시장온도 요약", run: () => { if (typeof go === "function") go("home"); } },
      { id: "nav-chart", group: "화면", title: "차트 보기", desc: "TQQQ·SOXL·QLD·개별 종목 가격 차트", keys: "차트 그래프 주가 tqqq soxl qld", run: () => { if (typeof go === "function") go("chart"); } },
      { id: "nav-news", group: "화면", title: "뉴스 · 시장 브리핑", desc: "시장 뉴스와 주요 지표 확인", keys: "뉴스 브리핑 시장", run: () => { if (typeof go === "function") go("news"); } },
      { id: "nav-calc", group: "전략", title: "오늘의 주문 (무한매수 계산기)", desc: "V2.2·V3.0·V4.0 분할 매수·매도 주문표 계산", keys: "오늘의 주문 무한매수 계산기 v2.2 v3.0 v4.0 별지점 큰수", run: () => jumpStrategy("calc") },
      { id: "nav-vr", group: "전략", title: "VR 5.0 (밸류 리밸런싱)", desc: "목표 평가금(V)·밴드·Pool·G값 계산", keys: "vr 5.0 밸류 리밸런싱 pool 밴드 g값", run: () => jumpStrategy("vr") },
      { id: "nav-pct", group: "전략", title: "퍼센트 표 (전 회차표)", desc: "회차별 별%와 목표 매도가 한눈에 보기", keys: "퍼센트 표 전회차표 회차별", run: () => jumpStrategy("pct") },
      { id: "nav-sim", group: "전략", title: "리버스 시뮬레이터", desc: "40회 소진 후 쿼터매수·MOC 매도 흐름 확인", keys: "리버스 시뮬레이터 쿼터매수 moc", run: () => jumpStrategy("sim") },
      { id: "nav-bt", group: "전략", title: "통합 백테스트", desc: "라오어 V4 · VR 5.0 · 차분 스윙 · 코봉 플립 비교", keys: "백테스트 성과 비교 cagr mdd", run: () => jumpStrategy("bt") },
      { id: "nav-guide", group: "문서", title: "무한매수 · VR 가이드", desc: "버전 선택, 자금 설계, 주문 방식 쉬운 안내", keys: "가이드 문서 설명서", run: () => jumpStrategy("guide") },
      { id: "nav-columns", group: "문서", title: "레버리지 기초 칼럼", desc: "변동성 끌림, 조화평균, 20분할 vs 40분할", keys: "칼럼 레버리지 변동성 끌림 조화평균", run: () => jumpStrategy("columns") },
      { id: "nav-record", group: "화면", title: "매매 기록 · 사이클 일지", desc: "체결 일지, 사이클 관리, 백업·복원", keys: "기록 일지 매매 사이클 백업", run: () => { if (typeof go === "function") go("record"); } },
      { id: "nav-set", group: "화면", title: "앱 설정", desc: "운용 방식, 화면 테마(자동/밝게/어둡게), 데이터 백업", keys: "설정 테마 백업 내보내기 가져오기", run: () => { if (typeof go === "function") go("set"); } }
    ];
    navTargets.forEach((x) => items.push(x));

    if (typeof GUIDE_DOCS !== "undefined" && Array.isArray(GUIDE_DOCS)) {
      GUIDE_DOCS.forEach((doc) => { /* 261221-1322A 깨진 문서 항목이 검색을 멈춤 방지, 판단 생성 아님 */
        if (!doc || typeof doc !== "object" || Array.isArray(doc)) return;
        const _txt = (v) => (typeof v === "string" ? v : (typeof v === "number" && isFinite(v) ? String(v) : ""));
        const secText = (Array.isArray(doc.sections) ? doc.sections : []).map((s) =>
          (s && typeof s === "object") ? [_txt(s.heading), _txt(s.body), ...(Array.isArray(s.list) ? s.list.map(_txt) : [])].join(" ") : ""
        ).join(" ");
        items.push({
          id: "guide-" + doc.id,
          group: "가이드",
          title: _txt(doc.title),
          desc: _txt(doc.summary) || _txt(doc.cat),
          keys: [_txt(doc.cat), _txt(doc.title), _txt(doc.summary), ...(Array.isArray(doc.tags) ? doc.tags.map(_txt) : []), secText].join(" "),
          run: () => {
            if (typeof _guideState === "object" && _guideState) {
              _guideState.q = "";
              _guideState.cat = "전체";
              _guideState.docId = doc.id;
            }
            jumpStrategy("guide", "guideDocCard");
          }
        });
      });
    }

    if (typeof COL_DOCS !== "undefined" && Array.isArray(COL_DOCS)) {
      COL_DOCS.forEach((doc) => { /* 261221-1322A */
        if (!doc || typeof doc !== "object" || Array.isArray(doc)) return;
        const _txt = (v) => (typeof v === "string" ? v : (typeof v === "number" && isFinite(v) ? String(v) : ""));
        const secText = (Array.isArray(doc.sections) ? doc.sections : []).map((s) =>
          (s && typeof s === "object") ? [_txt(s.heading), _txt(s.body), ...(Array.isArray(s.list) ? s.list.map(_txt) : [])].join(" ") : ""
        ).join(" ");
        items.push({
          id: "col-" + doc.id,
          group: "칼럼",
          title: _txt(doc.title),
          desc: _txt(doc.summary) || _txt(doc.cat),
          keys: [_txt(doc.cat), _txt(doc.title), _txt(doc.summary), ...(Array.isArray(doc.terms) ? doc.terms.map(_txt) : []), secText].join(" "),
          run: () => {
            if (typeof _colState === "object" && _colState) {
              _colState.q = "";
              _colState.cat = "전체";
              _colState.docId = doc.id;
            }
            jumpStrategy("columns", "colDocCard");
          }
        });
      });
    }

    if (typeof COL_GLOSSARY === "object" && COL_GLOSSARY) {
      Object.keys(COL_GLOSSARY).forEach((term) => {
        const _m = COL_GLOSSARY[term]; const meaning = (typeof _m === "string" ? _m : (typeof _m === "number" && isFinite(_m) ? String(_m) : "")); /* 261221-1322A 참값·배열 뜻이 true 글자로 둔갑 방지 */
        items.push({
          id: "term-" + term,
          group: "용어",
          title: term,
          desc: meaning,
          keys: term + " " + meaning,
          run: () => {
            if (typeof _colState === "object" && _colState) {
              _colState.q = term;
              _colState.cat = "전체";
              if (typeof _colFiltered === "function") {
                const list = _colFiltered();
                if (list.length > 0) _colState.docId = list[0].id;
              }
            }
            jumpStrategy("columns", "colDocCard");
          }
        });
      });
    }

    items.push(
      { id: "theme-auto", group: "테마", title: "화면 밝기: 자동 (기기 설정)", desc: "기기 낮/밤 설정에 맞춰 자동으로 전환해요", keys: "테마 자동 기기 설정 다크 라이트 auto", run: () => setThemeMode("auto") },
      { id: "theme-light", group: "테마", title: "화면 밝기: 밝게 (라이트)", desc: "항상 밝은 바탕 화면으로 유지해요", keys: "테마 밝게 라이트 화이트 light", run: () => setThemeMode("light") },
      { id: "theme-dark", group: "테마", title: "화면 밝기: 어둡게 (다크)", desc: "항상 어두운 바탕 화면으로 유지해요", keys: "테마 어둡게 다크 블랙 dark", run: () => setThemeMode("dark") },
      {
        id: "theme-sheet",
        group: "테마",
        title: "전 앱 디자인 테마 열기 (기본 / 토스)",
        desc: "모든 대시보드 앱과 함께 쓰는 디자인·밝기 시트 열기",
        keys: "디자인 테마 토스 기본 시트 전앱",
        run: () => {
          const api = getDesignApi();
          if (api && typeof api.openSheet === "function") api.openSheet();
          else if (typeof go === "function") go("set");
        }
      }
    );

    return items;
  }

  function jumpStrategy(stab, scrollTargetId) { /* 261221-2046A 모르는 전략 하위탭값은 현재 화면 유지, 투자판단 아님 */
    const _stab = (typeof stab === "string") ? stab.trim().toLowerCase() : "";
    if (!["calc","vr","pct","sim","bt","guide","columns"].includes(_stab)) return;
    if (typeof INV === "object" && INV && typeof INV.set === "function") {
      INV.set("tab", "strategy");
      INV.set("stab", _stab);
    }
    if (typeof render === "function") render();
    if (scrollTargetId) {
      setTimeout(() => {
        const node = document.getElementById(scrollTargetId);
        if (node && typeof node.scrollIntoView === "function") {
          node.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }, 30);
    }
  }

  function filterSearchItems(query) {
    const all = buildSearchItems();
    const q = (typeof query === "string" ? query : (typeof query === "number" && isFinite(query) ? String(query) : "")).trim().toLowerCase();
    if (!q) {
      const defaults = all.filter((x) => x.group === "화면" || x.group === "전략" || x.group === "테마");
      return defaults.slice(0, 12);
    }
    const tokens = q.split(/\s+/).filter(Boolean);
    const scored = [];
    for (const item of all) {
      const _txt = (v) => (typeof v === "string" ? v : (typeof v === "number" && isFinite(v) ? String(v) : "")); /* 261221-1322A */
      const titleL = _txt(item && item.title).toLowerCase();
      const descL = _txt(item && item.desc).toLowerCase();
      const keysL = _txt(item && item.keys).toLowerCase();
      const hay = titleL + " " + descL + " " + keysL + " " + _txt(item && item.group).toLowerCase();
      let ok = true;
      for (const tk of tokens) {
        if (!hay.includes(tk)) { ok = false; break; }
      }
      if (!ok) continue;
      let score = 0;
      if (titleL.startsWith(q)) score += 100;
      else if (titleL.includes(q)) score += 60;
      else if (descL.includes(q)) score += 30;
      else score += 10;
      scored.push({ item, score });
    }
    scored.sort((a, b) => b.score - a.score);
    return scored.slice(0, 20).map((s) => s.item);
  }

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const st = document.createElement("style");
    st.id = STYLE_ID;
    st.textContent = `
      .inv-search-trigger{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line,#243149);background:var(--ghost-bg,#1d2b45);color:var(--tx,#e6edf7);border-radius:999px;padding:4px 10px;font-size:11.5px;font-weight:700;cursor:pointer;font-family:inherit;white-space:nowrap}
      .inv-search-trigger kbd{font-family:inherit;font-size:10px;padding:1px 5px;border-radius:5px;border:1px solid var(--line,#243149);color:var(--dim,#93a4bf);background:var(--inp-bg,#0e1728)}
      @media (max-width:480px){.inv-search-trigger kbd{display:none}}
      .inv-k-back{position:fixed;inset:0;z-index:9995;background:rgba(4,8,16,.65);display:flex;align-items:flex-start;justify-content:center;padding:56px 12px 20px;backdrop-filter:blur(2px)}
      .inv-k-box{width:100%;max-width:560px;background:var(--card,#151f33);color:var(--tx,#e6edf7);border:1px solid var(--line,#243149);border-radius:16px;box-shadow:0 20px 52px rgba(0,0,0,.45);overflow:hidden;display:flex;flex-direction:column;max-height:78vh}
      .inv-k-head{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid var(--line,#243149)}
      .inv-k-head input{flex:1;border:0;background:transparent;color:var(--tx,#e6edf7);font-size:15px;padding:4px 2px;outline:none}
      .inv-k-list{overflow-y:auto;padding:6px;display:flex;flex-direction:column;gap:3px}
      .inv-k-item{width:100%;text-align:left;border:1px solid transparent;background:transparent;color:var(--tx,#e6edf7);border-radius:11px;padding:9px 11px;cursor:pointer;display:flex;align-items:flex-start;gap:10px;font-family:inherit}
      .inv-k-item:hover,.inv-k-item.on{background:var(--ghost-bg,#1d2b45);border-color:var(--acc,#38bdf8)}
      .inv-k-badge{flex:0 0 auto;font-size:10.5px;font-weight:700;padding:2px 7px;border-radius:6px;background:var(--inp-bg,#0e1728);color:var(--acc,#38bdf8);border:1px solid var(--line,#243149);margin-top:2px}
      .inv-k-main{min-width:0;flex:1}
      .inv-k-title{font-size:13.5px;font-weight:700;line-height:1.35}
      .inv-k-desc{font-size:11.5px;color:var(--dim,#93a4bf);margin-top:2px;line-height:1.4;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
      .inv-k-foot{display:flex;justify-content:space-between;align-items:center;padding:8px 12px;border-top:1px solid var(--line,#243149);font-size:11px;color:var(--dim,#93a4bf)}
      .inv-theme-seg{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin-top:8px}
      .inv-theme-seg button{min-height:38px}
      .inv-theme-seg button[aria-pressed="true"]{outline:2px solid var(--acc,#38bdf8)}
    `;
    document.head.appendChild(st);
  }

  function escLocal(s) {
    return typeof esc === "function"
      ? esc(s)
      : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function closeSearch() {
    const m = document.getElementById(SEARCH_MODAL_ID);
    if (m) m.remove();
    _state.open = false;
    if (_state.lastFocus && typeof _state.lastFocus.focus === "function") {
      try { _state.lastFocus.focus({ preventScroll: true }); } catch (e) {}
    }
    _state.lastFocus = null;
  }

  function runItem(item) {
    if (!item || typeof item.run !== "function") return;
    closeSearch();
    item.run();
  }

  function renderResults() {
    const listEl = document.getElementById("invSearchResults");
    const countEl = document.getElementById("invSearchCount");
    if (!listEl) return;
    const results = filterSearchItems(_state.q);
    if (_state.activeIdx >= results.length) _state.activeIdx = 0;
    if (_state.activeIdx < 0) _state.activeIdx = Math.max(0, results.length - 1);

    if (countEl) countEl.textContent = results.length ? `${results.length}건` : "결과 없음";
    if (!results.length) {
      listEl.innerHTML = `<div class="empty">찾는 내용이 없어요. 다른 단어(예: 별지점, VR, 테마, 기록)를 입력해 보세요.</div>`;
      return;
    }

    listEl.innerHTML = results.map((item, idx) => `
      <button type="button" class="inv-k-item ${idx === _state.activeIdx ? "on" : ""}" data-k-idx="${idx}">
        <span class="inv-k-badge">${escLocal(item.group)}</span>
        <span class="inv-k-main">
          <div class="inv-k-title">${escLocal(item.title)}</div>
          ${item.desc ? `<div class="inv-k-desc">${escLocal(item.desc)}</div>` : ""}
        </span>
      </button>
    `).join("");

    listEl.querySelectorAll("[data-k-idx]").forEach((btn) => {
      btn.onclick = () => {
        const _kRaw = btn.getAttribute("data-k-idx"); const idx = (typeof _kRaw === "string" && /^\d+$/.test(_kRaw.trim())) ? Number(_kRaw.trim()) : NaN; /* 261221-1740A 검색 위치값 빈값·16진이 엉뚱한 항목 열기 방지, 주문·투자판단 아님 */
        if (results[idx]) runItem(results[idx]);
      };
    });
  }

  function openSearch(initialQuery) {
    injectStyles();
    if (document.getElementById(SEARCH_MODAL_ID)) {
      const inp = document.getElementById("invSearchInput");
      if (inp) inp.focus();
      return;
    }
    _state.lastFocus = document.activeElement;
    _state.open = true;
    _state.activeIdx = 0;
    if (typeof initialQuery === "string") _state.q = initialQuery;

    const wrap = document.createElement("div");
    wrap.id = SEARCH_MODAL_ID;
    wrap.className = "inv-k-back";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.setAttribute("aria-label", "문서 및 앱 통합 검색");
    wrap.innerHTML = `
      <div class="inv-k-box">
        <div class="inv-k-head">
          <span aria-hidden="true">🔍</span>
          <input id="invSearchInput" type="search" value="${escLocal(_state.q)}" placeholder="문서, 용어, 화면, 테마 검색 (예: 별지점, 변동성 끌림, 밝게)" autocomplete="off">
          <button type="button" class="btn sm ghost" data-k-close="1">닫기</button>
        </div>
        <div class="inv-k-list" id="invSearchResults"></div>
        <div class="inv-k-foot">
          <span>↑↓ 이동 · Enter 열기 · Esc 닫기</span>
          <span id="invSearchCount"></span>
        </div>
      </div>
    `;

    wrap.addEventListener("click", (e) => {
      if (e.target === wrap || e.target.closest("[data-k-close]")) closeSearch();
    });

    document.body.appendChild(wrap);
    const inp = document.getElementById("invSearchInput");
    if (inp) {
      inp.focus();
      inp.oninput = (e) => {
        _state.q = e.target.value;
        _state.activeIdx = 0;
        renderResults();
      };
      inp.onkeydown = (e) => {
        const results = filterSearchItems(_state.q);
        if (e.key === "ArrowDown") {
          e.preventDefault();
          if (results.length) {
            _state.activeIdx = (_state.activeIdx + 1) % results.length;
            renderResults();
          }
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          if (results.length) {
            _state.activeIdx = (_state.activeIdx - 1 + results.length) % results.length;
            renderResults();
          }
        } else if (e.key === "Enter") {
          e.preventDefault();
          if (results[_state.activeIdx]) runItem(results[_state.activeIdx]);
        }
      };
    }
    renderResults();
  }

  function renderThemeCardHtml() {
    const mode = getThemeMode();
    const resolved = getResolvedThemeMode();
    const name = getThemeName();
    const themeLabel = name === "toss" ? "토스 스타일" : "기본 스타일";
    const modeLabel = MODE_LABELS[mode] || "자동";
    const resLabel = mode === "auto" ? ` (현재 ${resolved === "dark" ? "어둡게" : "밝게"})` : "";
    return `
      <div class="card">
        <h2>화면 테마 · 밝기 <span class="hint">전 앱 공통 저장</span></h2>
        <div class="note" id="invThemeStatusText" style="margin-top:0">현재: ${escLocal(themeLabel)} · ${escLocal(modeLabel)}${escLocal(resLabel)}</div>
        <div class="inv-theme-seg">
          <button type="button" class="btn sm ${mode === "auto" ? "" : "ghost"}" data-act="setThemeMode:auto" data-inv-theme-mode="auto" aria-pressed="${mode === "auto" ? "true" : "false"}">자동</button>
          <button type="button" class="btn sm ${mode === "light" ? "" : "ghost"}" data-act="setThemeMode:light" data-inv-theme-mode="light" aria-pressed="${mode === "light" ? "true" : "false"}">밝게</button>
          <button type="button" class="btn sm ${mode === "dark" ? "" : "ghost"}" data-act="setThemeMode:dark" data-inv-theme-mode="dark" aria-pressed="${mode === "dark" ? "true" : "false"}">어둡게</button>
        </div>
        <div class="row" style="margin-top:8px">
          <button type="button" class="btn sm ghost" data-act="openDesignSheet">디자인 테마(기본·토스) 고르기</button>
          <button type="button" class="btn sm ghost" data-act="openQuickSearch">🔍 통합 검색 (Ctrl+K)</button>
        </div>
        <div class="note">설정한 밝기와 디자인은 이 기기의 다른 대시보드 앱과도 함께 유지돼요.</div>
      </div>
    `;
  }

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && String(e.key || "").toLowerCase() === "k") {
      e.preventDefault();
      if (_state.open) closeSearch();
      else openSearch("");
    } else if (e.key === "Escape" && _state.open) {
      e.preventDefault();
      closeSearch();
    }
  });

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("#invSearchBtn");
    if (btn) {
      e.preventDefault();
      openSearch("");
    }
  });

  window.addEventListener("dt:change", () => {
    applyDefaultMetaColor();
    syncThemeButtons();
  });

  window.addEventListener("storage", (e) => {
    if (!e.key || e.key === "dt_theme" || e.key === "dt_mode") {
      applyDefaultMetaColor();
      syncThemeButtons();
    }
  });

  if (typeof ACT === "object" && ACT) {
    ACT.setThemeMode = (b) => {
      const _a=(b && b.dataset && typeof b.dataset.act==="string") ? b.dataset.act : ""; const m=_a.startsWith("setThemeMode:")?_a.slice(13).trim().toLowerCase():""; /* 261221-1807D 정해진 테마 버튼만 인정 */
      if (!["auto","light","dark"].includes(m)) return;
      setThemeMode(m);
    };
    ACT.openDesignSheet = () => {
      const api = getDesignApi();
      if (api && typeof api.openSheet === "function") api.openSheet();
      else if (typeof toast === "function") toast("공통 디자인 시트를 불러오지 못했어요");
    };
    ACT.openQuickSearch = () => openSearch("");
  }

  window.openInvestSearch = openSearch;
  window.closeInvestSearch = closeSearch;
  window.filterInvestSearch = filterSearchItems;
  window.setInvestThemeMode = setThemeMode;
  window.getInvestThemeMode = getThemeMode;
  window.renderInvestThemeCard = renderThemeCardHtml;

  function _initSearchTheme() {
    injectStyles();
    applyDefaultMetaColor();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", _initSearchTheme);
  } else {
    _initSearchTheme();
  }
})();

/* ===== 24-order-alert.js ===== */
/* ===== 24-order-alert.js — 장 시작 전 오늘 주문 카드 한줄 요약 · 하루 1회 알림 (261217-IB17) ===== */

let _orderAlertCache = {
  loaded: false,
  busy: false,
  items: [],
  has_active: false,
  warnings: [],
  message: "",
  reason: "",
  status: { sent_today: false, last_sent_at: "", blocked_today: 0 },
  lastActionMsg: ""
};

function _oaCycles() {
  if (typeof ensureCyclesInitialized === "function") ensureCyclesInitialized();
  const list = Array.isArray(INV.S.cycles) ? INV.S.cycles : [];
  return list.filter((c) => c && ((typeof c.status==="string"&&c.status.trim())?c.status.trim():"진행중") === "진행중"); /* 261221-0014A 공백 상태값도 진행중으로, 알림 발송 아님 */
}

function buildLocalOrderSummary(cycles, calcRes) {
  const active = (cycles || []).filter((c) => c && ((typeof c.status==="string"&&c.status.trim())?c.status.trim():"진행중") === "진행중");
  if (!active.length) {
    return { has_active: false, items: [], warnings: [], reason: "진행 중인 사이클이 없어 알림을 보내지 않아요." };
  }
  const items = active.map((c) => {
    const ver = String(c.ver || "V4.0").trim().toUpperCase() || "V4.0";
    const ticker = String(c.ticker || "TQQQ").trim().toUpperCase() || "TQQQ";
    const split = Math.max(1, Math.round(N(c.split, ver === "V3.0" ? 20 : 40)));
    const seed = N(c.seed, 4000);
    const oneBuy = seed / split;
    const tVal = ((typeof c.tOverride === "number" && Number.isFinite(c.tOverride)) || (typeof c.tOverride === "string" && /^-?\d+(\.\d+)?$/.test(c.tOverride.trim()))) /* 261221-1549A 16진·지수 회차값이 소진으로 보임 방지, 알림 발송 아님 */
      ? N(c.tOverride, 0)
      : (oneBuy > 0 ? Math.round((N(c.invested, 0) / oneBuy) * 100) / 100 : 0);

    const matchedCalc = (calcRes && calcRes.ok && String(calcRes.ticker || "").trim().toUpperCase() === ticker && String(calcRes.ver || "").trim().toUpperCase() === ver) ? calcRes : null;
    const phase = matchedCalc ? String(matchedCalc.phase || "").trim() : (tVal >= split ? "사이클 소진" : (ver === "V4.0" && tVal > split - 1 ? "리버스모드" : (tVal < split / 2 ? "전반전" : "후반전")));
    const isExhausted = phase === "사이클 소진" || tVal >= split;
    const isReverse = phase === "리버스모드" || Boolean(matchedCalc && matchedCalc.reverse && matchedCalc.reverse.active);
    const isQuarter = phase === "쿼터모드" || phase === "쿼터손절";

    let warn_code = "NORMAL";
    let warn_tag = "";
    if (isExhausted) { warn_code = "EXHAUSTED"; warn_tag = "소진 경고"; }
    else if (isReverse) { warn_code = "REVERSE"; warn_tag = "리버스 경고"; }
    else if (isQuarter) { warn_code = "QUARTER"; warn_tag = "쿼터 경고"; }

    let detail = "단가 입력 필요";
    if (matchedCalc) {
      const bo = (matchedCalc.buy_orders || [])[0];
      const so = (matchedCalc.sell_orders || []).slice(-1)[0];
      const parts = [];
      if (bo && bo.price > 0) parts.push("매수 " + usdPrice(bo.price) + (bo.qty > 0 ? "×" + bo.qty + "주" : ""));
      else if (isReverse && matchedCalc.reverse && matchedCalc.reverse.star_level > 0) parts.push("5일평균 별지점 " + usdPrice(matchedCalc.reverse.star_level));
      else if (isExhausted) parts.push("분할 한도 도달(연장·정산 확인)");
      if (so && so.price > 0) parts.push("매도 " + usdPrice(so.price) + (so.qty > 0 ? "×" + so.qty + "주" : ""));
      if (parts.length) detail = parts.join(" / ");
    } else if (isExhausted) {
      detail = "분할 한도 도달(연장·정산 확인)";
    } else if (N(c.price, 0) > 0 || N(c.avgOverride, 0) > 0) {
      const ref = N(c.avgOverride, 0) > 0 ? N(c.avgOverride, 0) : N(c.price, 0);
      detail = "기준가 " + usdPrice(ref);
    }

    const prefix = warn_tag ? "⚠️ " + warn_tag + ": " : "";
    return {
      id: c.id || "",
      ticker,
      ver,
      T: tVal,
      split,
      phase,
      warn_code,
      warn_tag,
      line: `${prefix}${ticker} (${ver} · ${tVal}/${split}회) · ${detail}`
    };
  });

  return {
    has_active: true,
    items,
    warnings: items.filter((x) => x.warn_code !== "NORMAL").map((x) => x.warn_tag),
    reason: ""
  };
}

function orderAlertInnerHtml(calcRes) {
  const active = _oaCycles();
  const data = _orderAlertCache.loaded ? _orderAlertCache : buildLocalOrderSummary(active, calcRes);
  const st = _orderAlertCache.status || {};
  const sentToday = Boolean(st.sent_today);
  const statusTag = sentToday
    ? `<span class="tag ok">오늘 발송됨</span>`
    : `<span class="tag">하루 1회</span>`;

  let body = "";
  if (!data.has_active || !data.items.length) {
    body = `<div class="empty">진행 중인 사이클이 없어 알림을 보내지 않아요.</div>`;
  } else {
    body = data.items.map((it) => {
      const pillCls = it.warn_code === "NORMAL" ? "b" : "s";
      const badge = it.warn_tag ? `<span class="pill ${pillCls}" style="margin-right:6px">${esc(it.warn_tag)}</span>` : "";
      return `<div style="padding:7px 0;border-bottom:1px solid var(--line);font-size:12.5px;line-height:1.5">${badge}${esc(it.line)}</div>`;
    }).join("");
  }

  const actionNote = _orderAlertCache.lastActionMsg
    ? `<div class="warn" id="orderAlertMsg" style="margin-top:9px;margin-bottom:0">${esc(_orderAlertCache.lastActionMsg)}</div>`
    : (sentToday && st.last_sent_at
      ? `<div class="note" id="orderAlertMsg">오늘(${esc(st.last_sent_at.slice(11, 16))}) 이미 발송했어요. 같은 날 다시 눌러도 중복 차단됩니다.</div>`
      : `<div class="note" id="orderAlertMsg">진행 중인 사이클만 하루 1회 요약해 보내요. 매수·매도 추천이나 자동주문은 하지 않아요.</div>`);

  return `
  <h2>오늘 주문 카드 알림 ${statusTag}</h2>
  ${body}
  <div class="row" style="margin-top:10px">
    <button class="btn sm" data-act="sendOrderAlert" ${(!data.has_active || _orderAlertCache.busy) ? "disabled" : ""}>${_orderAlertCache.busy ? "처리 중…" : "오늘 요약 알림 보내기"}</button>
    <button class="btn sm ghost" data-act="refreshOrderAlert" ${_orderAlertCache.busy ? "disabled" : ""}>미리보기 새로고침</button>
  </div>
  ${actionNote}`;
}

function orderAlertCardHtml(calcRes) {
  return `<div class="card" id="orderAlertBox">${orderAlertInnerHtml(calcRes)}</div>`;
}

function _repaintOrderAlertBox() {
  const box = el("orderAlertBox");
  if (!box) return;
  box.innerHTML = orderAlertInnerHtml();
  if (typeof bindActions === "function") bindActions(box);
  else {
    box.querySelectorAll("[data-act]").forEach((b) => {
      b.onclick = () => {
        const _a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; const k=_a.split(":")[0]; /* 261221-1807B 없는·상속 버튼값은 무시, 알림 발송 아님 */
        if (typeof ACT!=="undefined"&&ACT&&Object.prototype.hasOwnProperty.call(ACT,k)&&typeof ACT[k]==="function") ACT[k](b);
      };
    });
  }
}

async function _callOrderAlertApi(send) {
  if (_orderAlertCache.busy) return null;
  _orderAlertCache.busy = true;
  _repaintOrderAlertBox();
  try {
    if (typeof ensureCyclesInitialized === "function") ensureCyclesInitialized();
    const qs = new URLSearchParams({
      send: send ? "1" : "0",
      cycles: JSON.stringify(INV.S.cycles || [])
    });
    const r = await fetch("/api/investment/order-alert?" + qs.toString(), {
      headers: { "Accept": "application/json" }
    });
    const res = await r.json().catch(() => ({ ok: false, error: "응답 파싱 실패" }));
    if (res && res.ok) {
      _orderAlertCache.loaded = true;
      _orderAlertCache.items = res.items || [];
      _orderAlertCache.has_active = Boolean(res.has_active);
      _orderAlertCache.warnings = res.warnings || [];
      _orderAlertCache.message = res.message || "";
      _orderAlertCache.reason = res.reason || "";
      _orderAlertCache.status = res.status || _orderAlertCache.status;
      if (send) {
        if (res.sent) {
          _orderAlertCache.lastActionMsg = "오늘 주문 카드 알림을 1건 발송했어요.";
          toast("주문 카드 알림을 보냈어요");
        } else if (res.blocked) {
          _orderAlertCache.lastActionMsg = res.reason || "오늘 이미 발송해 반복 알림을 차단했어요.";
          toast("오늘 이미 보냈어요 (반복 차단)");
        } else {
          _orderAlertCache.lastActionMsg = res.reason || "발송할 진행 중 사이클이 없어요.";
        }
      }
    } else if (send) {
      _orderAlertCache.lastActionMsg = (res && (res.reason || res.error)) || "알림을 보내지 못했어요.";
      toast(_orderAlertCache.lastActionMsg);
    }
    return res;
  } catch (e) {
    if (send) {
      _orderAlertCache.lastActionMsg = "연결 오류: " + String(e && e.message || e).slice(0, 80);
    }
    return null;
  } finally {
    _orderAlertCache.busy = false;
    _repaintOrderAlertBox();
  }
}

Object.assign(ACT, {
  sendOrderAlert: () => _callOrderAlertApi(true),
  refreshOrderAlert: () => _callOrderAlertApi(false)
});

/* ===== 25-invest-templates.js ===== */
/* ===== 25-invest-templates.js — 투자 체크리스트·종목요약 템플릿 10종 (261219-GM3) =====
   원본: 공유/공부앱_도식화/invest_templates_10.json (IV01~IV10)
   실측 수치가 아닌 개인 체크리스트 템플릿이며, 투자 권유가 아니다. */
const INVEST_TEMPLATES = [
  {
    "id": "IV01",
    "category": "거시",
    "title": "거시 유동성 · 금리차",
    "api_keys": [
      "T10Y2Y",
      "T10Y3M",
      "M2"
    ],
    "checklist": [
      "장단기 금리차 방향",
      "유동성 증감 추세",
      "중앙은행 스탠스"
    ],
    "rule": "금리차 급해소·유동성 축소 동시 발생 시 방어 비중 점검",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV02",
    "category": "거시",
    "title": "신용스프레드 · VIX",
    "api_keys": [
      "BAMLH0A0HYM2",
      "VIXCLS"
    ],
    "checklist": [
      "HY OAS 기울기",
      "VIX 레벨/피크아웃",
      "신용등급별 괴리"
    ],
    "rule": "스프레드 상승 가속 중에는 레버리지 축소 우선",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV03",
    "category": "실적",
    "title": "실적 서프라이즈 · 가이던스",
    "api_keys": [
      "EPS_ACT",
      "REV_ACT",
      "GUIDANCE"
    ],
    "checklist": [
      "매출·EPS 예상 대비",
      "다음 분기 가이던스",
      "마진율 추세"
    ],
    "rule": "과거 실적보다 향후 가이던스 상/하향에 우선 가중치",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV04",
    "category": "가치",
    "title": "밸류에이션 멀티플",
    "api_keys": [
      "PER",
      "PBR",
      "EV_EBITDA"
    ],
    "checklist": [
      "과거 5년 밴드 위치",
      "동종 업계 대비",
      "실질금리 부담"
    ],
    "rule": "단독 저PER보다 이익 역성장(가치함정) 여부 동시 체크",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV05",
    "category": "재무",
    "title": "현금흐름 · 재무건전성",
    "api_keys": [
      "FCF",
      "DEBT_RATIO",
      "ICR"
    ],
    "checklist": [
      "영업현금흐름 흑자",
      "잉여현금흐름(FCF)",
      "이자보상배율"
    ],
    "rule": "적자 지속·고부채 기업은 긴축 국면에서 비중 제한",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV06",
    "category": "수급",
    "title": "수급 (외국인·기관·개인)",
    "api_keys": [
      "FOR_NET",
      "INST_NET",
      "RET_NET"
    ],
    "checklist": [
      "연속 순매수 일수",
      "거래대금 동반 여부",
      "프로그램/ETF 흐름"
    ],
    "rule": "하루 수급보다 주간·월간 누적 방향성 확인",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV07",
    "category": "기술",
    "title": "기술적 추세 · 지지/저항",
    "api_keys": [
      "MA20",
      "MA60",
      "MA200"
    ],
    "checklist": [
      "이동평균 배열",
      "핵심 지지·저항 박스",
      "리테스트 확인"
    ],
    "rule": "추격 돌파보다 지지 확인 후 손익비 확보 진입",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV08",
    "category": "섹터",
    "title": "섹터 로테이션 · 상대강도",
    "api_keys": [
      "RS_LINE",
      "SECTOR_FLOW"
    ],
    "checklist": [
      "지수 대비 상대강도",
      "주도 섹터 변화",
      "시장 폭(Breadth)"
    ],
    "rule": "지수 하락 시 덜 빠지는 섹터를 다음 주도 후보로 기록",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV09",
    "category": "리스크",
    "title": "포지션 사이징 · 손익비(R:R)",
    "api_keys": [
      "ENTRY",
      "STOP_LOSS",
      "RR_RATIO"
    ],
    "checklist": [
      "1회 최대 손실액",
      "진입·손절·목표가",
      "분할 회차"
    ],
    "rule": "R:R 1:2 미만 또는 손절 기준 없음이면 패스 원칙",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV10",
    "category": "점검",
    "title": "주간 리밸런싱 · 리스크 체크",
    "api_keys": [
      "PORT_WEIGHT",
      "CASH_BUF",
      "LOG"
    ],
    "checklist": [
      "목표 비중 이탈폭",
      "현금 버퍼 수준",
      "매매 일지 복기"
    ],
    "rule": "감정 대응 대신 주간 마감 기준 체크리스트로 실행",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  }
];
function renderInvestTemplates() {
  const cards = INVEST_TEMPLATES.map((t) => { try{ return ` /* 261220-2051A */
    <div class="card" style="margin:0">
      <h3>${esc(t.id)} · ${esc(t.title)} <span class="tag">${esc(t.category)}</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        ${(Array.isArray(t.checklist)?t.checklist:[]).map((x,i) => { try{ return `<li>${esc(x)} <button type="button" class="principle-check" data-principle="${esc(t.id)}-${i}" title="이해했어요" style="width:22px;height:22px;padding:0;font-size:12px;border-radius:999px;border:1px solid #d6d3d1;background:#fff;cursor:pointer;vertical-align:middle">✓</button></li>`; }catch(e){ return ""; } }).join("")}
      </ul>
      <div class="note" style="margin:0">${esc(t.rule || "")}</div>
      <div class="hint" style="margin-top:7px">${esc(t.status_label || "")}<br>${esc(t.disclaimer || "")}</div>
    </div>`; }catch(e){ return ""; } }).join(""); /* 261220-2051A */
  return `
  <div class="card" id="investTemplatesCard">
    <h2>투자 원칙 공부 <span class="tag ok">${INVEST_TEMPLATES.length}종</span></h2>
    <div class="note" style="margin-top:0">체크리스트가 아니라 공부할 투자 원칙이에요. 하나씩 읽고 이해하면 작은 ✓ 버튼으로 표시해 두세요.</div>
    <div class="card" style="margin:10px 0 0" id="creditAlertCard">
      <h3>신용 경보 한눈에 <span class="tag">값 미확인</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>장단기 금리차(T10Y2Y)</b> · 0 아래면 역전. 역전 뒤 시차는 보통 12~24개월로 보되, 그 자체로 시점을 단정하지 않아요.</li>
        <li><b>하이일드 스프레드</b> · 3~4% 평온, 4~6% 주의, 8% 안팎이면 신용 경계 구간으로 봐요.</li>
        <li><b>금융스트레스(STLFSI)</b> · 0 아래 평온, 0~1 주의, 3 안팎이면 강한 스트레스 구간으로 봐요.</li>
      </ul>
      <div class="hint">출처는 FRED 지표 이름으로 확인하고, 실제 값과 기준일은 연동 전까지 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="employmentMoneyCard">
      <h3>고용과 통화 한눈에 <span class="tag">값 미확인</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>M2 통화량</b> · 달마다 나오는 돈의 양이에요. 늘면 유동성이 풀리는 쪽, 줄면 조이는 쪽으로 봐요.</li>
        <li><b>실업률</b> · 4% 안팎을 기준선으로 두고, 그 위로 빠르게 오르면 고용이 식는 신호로 봐요.</li>
        <li><b>신규 실업수당 청구</b> · 주마다 나와요. 30만 건 안팎으로 급증하면 고용 충격을 의심해요.</li>
      </ul>
      <div class="hint">다음 발표일과 실제 값·기준일은 연동 전까지 미확인으로 둬요. 출처는 FRED 지표 이름으로 확인하고, 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="liquidityCard">
      <h3>유동성 종합 그림 <span class="tag">2026-12-16 주 기준</span></h3>
      <div class="hint" style="margin:0 0 4px">돈이 풀리는지 조이는지를 다섯 지표의 전주대비 변화(십억달러)로 봐요. 막대 길이는 변화 크기예요. VR Pool과는 다른 시장 전체 유동성이에요.</div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>연준 총자산(WALCL)</b> <span style="color:#2563eb;font-weight:700">공급 쪽</span><br><span style="font-size:12px;opacity:.75">전주 6,743.1 → 이번 주 6,749.7 (십억달러)</span></div>
        <div style="font-weight:800">+6.6</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:28%;height:100%;background:#2563eb"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>지급준비금(WRESBAL·주간평균)</b> <span style="color:#2563eb;font-weight:700">공급 쪽</span><br><span style="font-size:12px;opacity:.75">전주 2,992.3 → 이번 주 2,995.7 (십억달러)</span></div>
        <div style="font-weight:800">+3.4</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:15%;height:100%;background:#2563eb"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>역레포(RRPONTSYD)</b> <span style="color:#ea580c;font-weight:700">흡수 쪽</span><br><span style="font-size:12px;opacity:.75">전주 0.3 → 이번 주 9.9 (십억달러)</span></div>
        <div style="font-weight:800">+9.6</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:41%;height:100%;background:#ea580c"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>TGA(WTREGEN·주간평균)</b> <span style="color:#2563eb;font-weight:700">공급 쪽(TGA 감소)</span><br><span style="font-size:12px;opacity:.75">전주 867.5 → 이번 주 849.7 (십억달러)</span></div>
        <div style="font-weight:800">-17.8</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:77%;height:100%;background:#2563eb"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>MMF 잔액(ICI)</b> <span style="color:#64748b;font-weight:700">대기 자금 감소</span><br><span style="font-size:12px;opacity:.75">전주 8,090.8 → 이번 주 8,067.6 (십억달러)</span></div>
        <div style="font-weight:800">-23.2</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:100%;height:100%;background:#64748b"></div></div>
      </div>
      <div class="hint" style="margin-top:8px">규칙으로만 읽어요: 총자산·지급준비금이 늘고 역레포·TGA가 줄면 공급 쪽, 반대면 흡수 쪽이에요. 이번 주는 총자산·지급준비금 소폭 증가와 TGA 감소가 공급 쪽, 역레포 증가가 흡수 쪽이라 방향이 섞여 있어요. 역레포는 늘어도 잔액 자체가 9.9십억달러로 거의 비어 있는 수준이에요.</div>
      <div class="hint">출처: 연준 H.4.1(FRED WALCL·WRESBAL·WTREGEN), 뉴욕연준 역레포(RRPONTSYD), ICI MMF 주간 잔액. 기준일은 모두 2026-12-16 주(전주는 2026-12-09 주)예요. 자동 연동 전 스냅샷이라 다음 주 값은 아직 확인 안 됨으로 봐야 해요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="optionFearCard">
      <h3>옵션 공포 한눈에 <span class="tag">값 미확인</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>SKEW</b> · 큰 하락에 대비하는 풋옵션 값을 재는 꼬리 위험 지표예요. 100 안팎이면 평온, 130을 넘으면 주의, 140 위면 꼬리 위험 경계 구간으로 봐요.</li>
        <li><b>VVIX</b> · VIX 자체가 얼마나 흔들릴지를 재요. 90~110이면 평온한 편, 130 안팎이면 변동성이 다시 튈 수 있는 구간으로 봐요.</li>
        <li><b>OVX</b> · 원유 가격의 변동성 지표예요. 30~40이면 평온, 60 안팎이면 원유 충격 경계 구간으로 봐요.</li>
        <li><b>풋콜비율(PCR)</b> · 풋 거래량을 콜 거래량으로 나눈 값이에요. 0.7 아래면 낙관이 과한 쪽, 1.0 위면 방어 심리가 강한 쪽으로 봐요.</li>
      </ul>
      <div class="hint">풋콜비율은 만기일 거래와 헤지 거래가 섞여 실시간 값만으로 방향을 단정할 수 없어요. 거래량 기준인지 미결제약정 기준인지도 함께 봐야 해요. 실제 값과 기준일은 연동 전까지 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="oilCopperCard">
      <h3>WTI 원유와 구리 경기선행 <span class="tag" id="wtiTag">값 불러오는 중</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>WTI 원유</b> · <span id="wtiValue">미확인</span> <span id="wtiTrend"></span><br>60달러 아래면 물가 압력이 누그러지는 쪽, 80~100달러면 물가·금리 압력이 커지는 쪽, 100달러 위면 성장주에 부담이 커지는 구간으로 봐요. 구간만으로 방향을 단정하지 않아요.</li>
        <li><b>구리</b> · 값 미확인(연동 전, 단위 달러/파운드)<br>전기·건설·제조에 두루 쓰여 경기 수요를 먼저 비추는 금속으로 봐요. 가격이 오르면 수요가 살아나는 쪽, 내리면 식는 쪽으로 읽되, 한국 수출과의 연결은 출처로 확인될 때만 적어요.</li>
      </ul>
      <div class="hint" id="wtiSource">WTI 값은 매크로 자료(Yahoo Finance CL=F)에서 불러오고, 실패하면 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="grid" style="margin-top:10px">${cards}</div>
  </div>`;
}
function _tplEl(id){ try{ return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null; }catch(e){ return null; } } /* 261220-2051A */
function _tplText(el,v){ try{ if(el) el.textContent=v; }catch(e){} }
function loadOilCopperCard() {
  var el = _tplEl("wtiValue");
  if (!el) return;
  var _fail=function(){ _tplText(el,"미확인"); _tplText(_tplEl("wtiTag"),"값 미확인"); };
  var _p; try { _p = fetch("/api/investment/macro", { headers: { Accept: "application/json" }, cache: "no-store" }); } catch(e){ _fail(); return; } /* 261220-2051A */
  Promise.resolve(_p)
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var oil = d && d.risk && d.risk.items && d.risk.items.oil;
      if (!oil || typeof oil.value !== "number") throw new Error("oil missing");
      _tplText(el, oil.value.toFixed(1) + "달러/배럴 (기준일 " + (oil.date || "미확인") + ")");
      _tplText(_tplEl("wtiTag"), "WTI 실측");
      try {
        var trend = _tplEl("wtiTrend");
        if (trend && Array.isArray(oil.series) && oil.series.length > 1) {
          var first = oil.series[0], last = oil.series[oil.series.length - 1];
          if (first && last && typeof first.value === "number" && isFinite(first.value) && typeof last.value === "number" && isFinite(last.value)) _tplText(trend, "· 최근 추이 " + first.date + " " + first.value.toFixed(1) + "달러 → " + last.date + " " + last.value.toFixed(1) + "달러"); /* 261221-1555A 16진·지수·참값·빈값 추이가 엉뚱한 가격으로 보임 방지, 가격 수집·투자 판단 아님 */
        }
      } catch(e) {}
      _tplText(_tplEl("wtiSource"), "출처: Yahoo Finance WTI 선물(CL=F), 매크로 자료 기준일 " + (oil.date || "미확인") + ". 구리 값은 연동 전까지 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.");
    })
    .catch(_fail);
}
const _renderGuideBeforeTemplates = renderGuide;
renderGuide = function() {
  var html = _renderGuideBeforeTemplates() + renderInvestTemplates();
  try { setTimeout(function(){ try{ loadOilCopperCard(); }catch(e){} }, 0); } catch(e) {} /* 261220-2051A */
  return html;
};


/* 261219-GM9: 무한매수법 v2.2 · VR 밴드 개념 계산기 (원본 공유/공부앱_도식화/invest_mu_vr_calc.json/.html) */
function gm9Nf(x) { /* 261221-2046B 참값·배열·문자열 숫자가 숫자로 둔갑하지 않게 숫자만 통과 */ return (typeof x === "number" && Number.isFinite(x)) ? x.toLocaleString("ko-KR", { maximumFractionDigits: 2 }) : "--"; }
function renderMuVrCalcCard() {
  return `
  <div class="card" id="gm9MuVrCalc">
    <h2>무한매수 v2.2 · VR 밴드 개념 계산기 <span class="tag">개념 예시</span></h2>
    <div class="note" style="margin-top:0">개념 계산기(예시)예요. 투자 권유가 아니고, 실측 가격은 N100 API와 따로예요.</div>
    <div class="card" style="margin:10px 0 0">
      <h3>1. 무한매수 v2.2</h3>
      <div style="display:grid;gap:8px">
        <label>총투자금 <input id="gm9m_total" type="number" value="10000" oninput="gm9CalcM()"></label>
        <label>분할 수 <input id="gm9m_splits" type="number" value="40" oninput="gm9CalcM()"></label>
        <label>투입금 <input id="gm9m_inv" type="number" value="2500" oninput="gm9CalcM()"></label>
        <label>보유 수량 <input id="gm9m_qty" type="number" value="50" oninput="gm9CalcM()"></label>
        <label>현재가 <input id="gm9m_price" type="number" value="55" oninput="gm9CalcM()"></label>
      </div>
      <div class="note" id="gm9m_out" style="margin-top:8px"></div>
    </div>
    <div class="card" style="margin:10px 0 0">
      <h3>2. VR (밸류 리밸런싱 ±밴드)</h3>
      <div style="display:grid;gap:8px">
        <label>이전 목표 V <input id="gm9v_prev" type="number" value="5000" oninput="gm9CalcV()"></label>
        <label>현금 Pool <input id="gm9v_pool" type="number" value="1000" oninput="gm9CalcV()"></label>
        <label>기울기 G <input id="gm9v_g" type="number" value="10" oninput="gm9CalcV()"></label>
        <label>주기 적립금 <input id="gm9v_dep" type="number" value="250" oninput="gm9CalcV()"></label>
        <label>밴드 폭 (%) <input id="gm9v_band" type="number" value="15" oninput="gm9CalcV()"></label>
        <label>현재 평가액 (예시) <input id="gm9v_eval" type="number" value="5400" oninput="gm9CalcV()"></label>
      </div>
      <div class="note" id="gm9v_out" style="margin-top:8px"></div>
    </div>
  </div>`;
}
function gm9N(id) { try{ var e=_tplEl(id); /* 261221-2046B 참값(boolean)·배열·객체는 글자 입력이 아니므로 숫자로 바꾸지 않는다(Number(true)=1 방지) */ if (!e || typeof e.value !== "string") return NaN; var _s=e.value.replace(/,/g,"").trim(); return (/^-?\d+(\.\d+)?$/.test(_s))?Number(_s):NaN; /* 261221-1930B 빈값·16진·지수 예시입력 둔갑 방지, 투자판단 아님 */ }catch(err){ return NaN; } } /* 261220-2051A */
function gm9CalcM() {
  var out = _tplEl("gm9m_out"); if (!out) return;
  var tot = gm9N("gm9m_total"), sp = gm9N("gm9m_splits"), inv = gm9N("gm9m_inv"),
      qty = gm9N("gm9m_qty"), pr = gm9N("gm9m_price");
  var one = sp > 0 ? tot / sp : NaN, t = one > 0 ? inv / one : NaN, avg = qty > 0 ? inv / qty : NaN;
  var star = Number.isFinite(t) ? 10 - (t / 2) : NaN, ret = avg > 0 ? (pr - avg) / avg * 100 : NaN;
  var stage = Number.isFinite(t) ? (t < sp / 2 ? "전반전" : "후반전") : "--";
  try { out.innerHTML = "<div>1회 매수금 <b>" + gm9Nf(one) + "</b></div>" +
    "<div>진행 회차 (T) <b>" + gm9Nf(t) + " (" + stage + ")</b></div>" +
    "<div>평단가 <b>" + gm9Nf(avg) + "</b></div>" +
    "<div>별% 예시 <b>" + gm9Nf(star) + "%</b></div>" +
    "<div>평가손익률 <b>" + gm9Nf(ret) + "%</b></div>"; } catch(e) {} /* 261220-2051A */
}
function gm9CalcV() {
  var out = _tplEl("gm9v_out"); if (!out) return;
  var vp = gm9N("gm9v_prev"), pl = gm9N("gm9v_pool"), g = gm9N("gm9v_g"),
      dp = gm9N("gm9v_dep"), bd = gm9N("gm9v_band") / 100, ev = gm9N("gm9v_eval");
  var vn = g > 0 ? vp + (pl / g) + dp : NaN, lo = vn * (1 - bd), hi = vn * (1 + bd);
  var act = "관망 (밴드 내부)";
  if (ev < lo) act = "매수 검토 (" + gm9Nf(lo - ev) + ")";
  else if (ev > hi) act = "매도 검토 (" + gm9Nf(ev - hi) + ")";
  try { out.innerHTML = "<div>다음 목표 V <b>" + gm9Nf(vn) + "</b></div>" +
    "<div>최소 밴드 <b>" + gm9Nf(lo) + "</b></div>" +
    "<div>최대 밴드 <b>" + gm9Nf(hi) + "</b></div>" +
    "<div>신호 <b>" + act + "</b></div>"; } catch(e) {} /* 261220-2051A */
}
var _gm9RenderGuideBeforeCalc = renderGuide;
renderGuide = function () {
  var html = _gm9RenderGuideBeforeCalc() + renderMuVrCalcCard();
  try { setTimeout(function () { try{ gm9CalcM(); }catch(e){} try{ gm9CalcV(); }catch(e){} }, 0); } catch(e) {} /* 261220-2051A */
  return html;
};

/* ===== 27-ax29-briefing.js ===== */
/* ===== 27-ax29-briefing.js — 오늘 시장 한줄 브리핑 (261217-AX29) =====
   변화 큰 지표 5개를 골라 한 문장으로 만든다. 매매 판단 표현은 넣지 않고,
   숫자는 출처·기준일과 함께, 없는 값은 미확인으로 둔다. */
(function () { /* 261220-2012A: 모양 깨져도 타이머가 죽지 않게 */
  if (typeof window === "undefined" || !window || typeof window !== "object") return;
  if (window.__ax29BriefingLoaded) return;
  window.__ax29BriefingLoaded = true;
  var BLOCKED = ["사라", "팔라", "목표가", "매수 추천", "매도 추천"];
  function num(v) { if (typeof v === 'number') return Number.isFinite(v) ? v : null; if (typeof v !== 'string') return null; var s = v.trim(); return /^-?\d+(\.\d+)?$/.test(s) ? Number(s) : null; } /* 261221-1455A 빈값·참거짓·배열·16진 지표가 0·1·엉뚱한 값으로 보임 방지, 매매판단 아님 */
  function items(macro) {
    var risk = (macro && macro.risk && macro.risk.items) || {};
    var fx = (macro && macro.fx && macro.fx.live) || {};
    var kospi = (macro && macro.kr_market && macro.kr_market.items && macro.kr_market.items.kospi) || {};
    var raw = [
      { label: "S&P 500", value: num((risk.sp500 || {}).value), change: num((risk.sp500 || {}).change_pct), date: (risk.sp500 || {}).date, unit: "" },
      { label: "나스닥", value: num((risk.nasdaq || {}).value), change: num((risk.nasdaq || {}).change_pct), date: (risk.nasdaq || {}).date, unit: "" },
      { label: "코스피", value: num(kospi.value), change: num(kospi.change_pct), date: kospi.date, unit: "" },
      { label: "환율 USD/KRW", value: num(fx.rate), change: num(fx.change_pct), date: fx.date, unit: "원" },
      { label: "VIX", value: num((risk.vix || {}).value), change: num((risk.vix || {}).change_pct), date: (risk.vix || {}).date, unit: "" },
      { label: "공포탐욕", value: num((risk.fear_greed || {}).value), change: num((risk.fear_greed || {}).change_pct), date: (risk.fear_greed || {}).date, unit: "" }
    ];
    return raw.filter(function (x) { return x.value !== null; });
  }
  function make(macro) {
    var list = items(macro).sort(function (a, b) {
      return Math.abs(b.change || 0) - Math.abs(a.change || 0);
    }).slice(0, 5);
    if (!list.length) return "오늘 시장 한줄: 지표 자료가 없어 미확인입니다.";
    var parts = list.map(function (x) {
      var chg = x.change === null ? "변화 미확인" : ((x.change > 0 ? "+" : "") + x.change.toFixed(2) + "%");
      return x.label + " " + x.value.toLocaleString("en-US", { maximumFractionDigits: 2 }) + x.unit + " (" + chg + ", " + (x.date || "기준일 미확인") + ")";
    });
    var sentence = "오늘 시장 한줄: " + parts.join(" · ") + ". 출처 Yahoo Finance·Alternative.me·Frankfurter(ECB), 매매 판단이 아닌 참고용입니다.";
    for (var i = 0; i < BLOCKED.length; i++) {
      if (sentence.indexOf(BLOCKED[i]) >= 0) return "오늘 시장 한줄: 검수에서 막힌 표현이 있어 표시하지 않습니다.";
    }
    return sentence;
  }

  // 261220-APP2: 아침 30초 1장 브리핑 3단 JSON 스키마 (결론→이유→상세)
  // 금액 소수2자리·비율 소수4자리 문자열, 결측은 0으로 바꾸지 않고 null+MISSING.
  function dec(v, places, zeroMissing) {
    if (v === null || v === undefined || v === "" || typeof v === "boolean") return null; /* 261221-1554A 16진·지수·배열·공백 숫자값이 엉뚱하게 보임 방지, 투자 판단 아님 */
    if (typeof v === "string" && !/^-?\d+(\.\d+)?$/.test(v.trim())) return null;
    if (typeof v !== "number" && typeof v !== "string") return null;
    var n = Number(v);
    if (!Number.isFinite(n)) return null;
    if (zeroMissing && n === 0) return null;
    return n.toFixed(places);
  }
  function field(v, places, zeroMissing) {
    var s = dec(v, places, zeroMissing);
    return s === null ? { value: null, status: "MISSING" } : { value: s, status: "OK" };
  }
  function schema(macro, extra) {
    extra = (extra && typeof extra === "object") ? extra : {};
    var fx = (macro && macro.fx && macro.fx.live) || {};
    var rate = field(fx.rate, 2, true);
    var reasons = [];
    if (rate.status === "MISSING") reasons.push({ code: "MISSING_ZERO_GUARD", severity: "WARN", summary: "환율 결측이라 0으로 계산하지 않고 미확인으로 둬요." });
    var news = Array.isArray(extra.news) ? extra.news.slice(0, 3).map(function (x) {
      x = (x && typeof x === "object") ? x : {};
      return { topic: String(x.topic || "미확인"), fact_summary: String(x.fact_summary || "미확인"), verification_status: String(x.verification_status || "원문 대조 필요") };
    }) : [];
    return {
      schema_version: "1.0.0", mode: "READ_ONLY_CALC_ALERT", order_execution_enabled: false,
      freshness_status: rate.status === "OK" ? "OK" : "PARTIAL",
      tier1_conclusion: { headline: make(macro), read_time_target_sec: 30, active_alert_count: reasons.length, data_integrity: rate.status === "OK" ? "OK" : "PARTIAL_OK" },
      tier2_reasons: reasons,
      tier3_details: {
        fx: { pair: "USD/KRW", rate: rate.value, daily_change_ratio: field(fx.change_pct == null ? null : Number(fx.change_pct) / 100, 4, false).value, source: fx.date ? "기준일 " + fx.date : "미확인", status: rate.status },
        calculators: {
          infinite_buy_mumae: { cycle_progress_ratio: field((extra.mumae || {}).cycle_progress_ratio, 4, false).value, avg_cost_usd: field((extra.mumae || {}).avg_cost_usd, 2, true).value, status: (extra.mumae && dec(extra.mumae.avg_cost_usd, 2, true) !== null) ? "OK" : "MISSING" },
          value_rebalancing_vr: { target_v_usd: field((extra.vr || {}).target_v_usd, 2, true).value, pool_usd: field((extra.vr || {}).pool_usd, 2, true).value, band_status: String((extra.vr || {}).band_status || "MISSING") },
          dividend: { estimated_annual_div_usd: field((extra.dividend || {}).estimated_annual_div_usd, 2, true).value, yield_on_cost_ratio: field((extra.dividend || {}).yield_on_cost_ratio, 4, false).value, next_ex_date: String((extra.dividend || {}).next_ex_date || "미확인") }
        },
        telegram_news_signals: news,
        outcome_tracking_refs: { horizons_days: [3, 7, 30], tracker_module: "decision_outcome_tracker.py", last_logged_at: "미확인" }
      }
    };
  }
  window.AX29Briefing = { make: make, items: items, schema: schema };
  function _ax29Note(card, txt) { try { var n = (card && typeof card.querySelector === "function") ? card.querySelector(".note") : null; if (n) n.textContent = txt; } catch (e) {} }
  function paint() { /* 261220-2012A */
    try {
      if (typeof document === "undefined" || !document || typeof document.getElementById !== "function" || typeof document.querySelectorAll !== "function" || typeof document.createElement !== "function") return;
      if (document.getElementById("ax29-briefing")) return;
      var heads = document.querySelectorAll("h2");
      if (!heads || typeof heads.length !== "number") return;
      var anchor = null;
      for (var i = 0; i < heads.length; i++) {
        var h = heads[i];
        if (h && /시장 요약/.test(h.textContent || "") && typeof h.closest === "function") { try { anchor = h.closest(".card"); } catch (e) { anchor = null; } break; }
      }
      if (!anchor || !anchor.parentNode || typeof anchor.parentNode.insertBefore !== "function") return;
      var card = document.createElement("div");
      if (!card || typeof card !== "object") return;
      card.className = "card"; card.id = "ax29-briefing";
      card.innerHTML = "<h2>오늘 시장 한줄</h2><div class=\"note\">지표를 읽는 중이에요.</div>";
      anchor.parentNode.insertBefore(card, anchor.nextSibling);
      if (typeof fetch !== "function") { _ax29Note(card, "오늘 시장 한줄: 지표 자료를 못 불러와 미확인입니다."); return; }
      var _p = fetch("/api/investment/macro", { cache: "no-store" });
      if (!_p || typeof _p.then !== "function") { _ax29Note(card, "오늘 시장 한줄: 지표 자료를 못 불러와 미확인입니다."); return; }
      _p.then(function (r) { return r.json(); })
        .then(function (d) { _ax29Note(card, make(d)); })
        .catch(function () { _ax29Note(card, "오늘 시장 한줄: 지표 자료를 못 불러와 미확인입니다."); });
    } catch (e) {}
  }
  var timer = (typeof setInterval === "function") ? setInterval(function () { paint(); try { if (typeof document !== "undefined" && document && typeof document.getElementById === "function" && document.getElementById("ax29-briefing")) clearInterval(timer); } catch (e) {} }, 1500) : null;
  if (typeof setTimeout === "function") setTimeout(function () { if (timer !== null && typeof clearInterval === "function") clearInterval(timer); }, 60000);
})();

/* ===== 27-sector-heatmap.js ===== */
/* ============================================================
   261217-AX18 · 섹터 히트맵 (11개 섹터 ETF + 반도체 강조)
   - 차트 탭(#view, INV.S.tab==='chart')에 카드로 직접 붙는다.
     기존 거시/국내 카드처럼 붙을 자리가 없어 사라지는 일을 막기 위해
     모듈이 스스로 자리를 만들고, 탭을 오가도 다시 붙는다.
   - 데이터: 기존 /api/investment/latest-price?ticker=XX 재사용(새 API 없음).
     전일 대비 등락률(change_pct)·기준일(data_as_of)·출처(source)를 그대로 쓴다.
   - 정보 표시 전용(사라·팔라·목표가 판단 없음). 못 받은 값은 미확인으로 둔다.
   ============================================================ */
(function () {
  'use strict';
  if (window.__investSectorHeatmapLoaded) return;
  window.__investSectorHeatmapLoaded = true;

  var ROOT_ID = 'invest-sector-heatmap-root';
  var STYLE_ID = 'invest-sector-heatmap-style';
  var CACHE_MS = 5 * 60 * 1000;

  /* S&P 500 11개 섹터 대표 ETF (Select Sector SPDR) */
  var SECTORS = [
    ['XLK', '기술'], ['XLF', '금융'], ['XLE', '에너지'], ['XLV', '헬스케어'],
    ['XLY', '임의소비재'], ['XLP', '필수소비재'], ['XLI', '산업재'],
    ['XLB', '소재'], ['XLRE', '부동산'], ['XLU', '유틸리티'], ['XLC', '커뮤니케이션']
  ];
  /* 반도체 따로 한 줄: SMH(반도체 ETF)·SOXL(반도체 3배, 레버리지 주의 표시) */
  var SEMI = [['SMH', '반도체'], ['SOXL', '반도체 3배']];

  var cache = { ts: 0, data: null };
  var inFlight = false;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }

  /* 등락률 → 배경색. ±3%에서 가장 진하게, 0% 근처는 옅게 (한국식: 상승 빨강·하락 파랑) */
  function colorFor(pct) {
    if (!isNum(pct)) return 'rgba(120,120,120,.14)';
    var a = Math.min(Math.abs(pct) / 3, 1);
    var alpha = (0.10 + a * 0.62).toFixed(2);
    if (pct > 0) return 'rgba(220,38,38,' + alpha + ')';
    if (pct < 0) return 'rgba(37,99,235,' + alpha + ')';
    return 'rgba(120,120,120,.14)';
  }
  function textFor(pct) {
    if (!isNum(pct)) return '미확인';
    var arrow = pct > 0 ? '▲' : (pct < 0 ? '▼' : '–');
    return arrow + ' ' + (pct > 0 ? '+' : '') + pct.toFixed(2) + '%';
  }
  /* 등락 큰 순 정렬, 미확인은 맨 뒤 */
  function sortItems(items) {
    return items.slice().sort(function (a, b) {
      var av = isNum(a.change_pct) ? a.change_pct : null; /* 261220-2256A 미확인끼리 NaN 정렬 방지 */
      var bv = isNum(b.change_pct) ? b.change_pct : null;
      if (av === null && bv === null) return 0;
      if (av === null) return 1;
      if (bv === null) return -1;
      return bv - av;
    });
  }

  function tileHtml(it, highlight) {
    var pct = isNum(it.change_pct) ? it.change_pct : null;
    var strong = pct !== null && Math.abs(pct) >= 1.8;
    return '<div class="sh-tile' + (highlight ? ' sh-hl' : '') + '" style="background:' + colorFor(pct) + '">'
      + '<div class="sh-name">' + esc(it.name) + (highlight ? ' <span class="sh-star">★</span>' : '') + '</div>'
      + '<div class="sh-sym">' + esc(it.symbol) + (isNum(it.price) && it.price > 0 ? ' · $' + it.price.toFixed(2) : '') /* 261220-2256A 음수·0 가격 표시 방지 */ + '</div>'
      + '<div class="sh-pct' + (strong ? ' sh-strong' : '') + '">' + textFor(pct) + '</div>'
      + '</div>';
  }

  function renderHtml(data) {
    var sectors = sortItems(data.sectors || []);
    var okCount = sectors.filter(function (s) { return isNum(s.change_pct); }).length;
    var xlk = (data.sectors || []).filter(function (s) { return s.symbol === 'XLK'; })[0] || {};
    var smh = (data.semi || []).filter(function (s) { return s.symbol === 'SMH'; })[0] || {};
    var soxl = (data.semi || []).filter(function (s) { return s.symbol === 'SOXL'; })[0] || {};

    var semiLine = '반도체 따로 보기: SMH ' + textFor(isNum(smh.change_pct) ? smh.change_pct : null)
      + ' · SOXL(3배) ' + textFor(isNum(soxl.change_pct) ? soxl.change_pct : null)
      + ' · 기술 섹터 XLK ' + textFor(isNum(xlk.change_pct) ? xlk.change_pct : null);
    if (isNum(smh.change_pct) && isNum(xlk.change_pct)) {
      var diff = smh.change_pct - xlk.change_pct;
      semiLine += ' — 반도체가 기술 섹터보다 ' + Math.abs(diff).toFixed(2) + '%p '
        + (diff > 0 ? '강해요' : (diff < 0 ? '약해요' : '같아요')) + ' (숫자 비교일 뿐 매매 판단은 아니에요)';
    }

    var srcLabel = (typeof trustSourceLabel === 'function') ? trustSourceLabel(data.source) : (data.source || '미확인');
    return '<div class="card sh-card">'
      + '<h2>섹터 히트맵 <span class="hint">11개 섹터 ETF 전일 등락 · ★기술(XLK) 강조</span></h2>'
      + '<div class="sh-grid">' + sectors.map(function (s) { return tileHtml(s, s.symbol === 'XLK'); }).join('') + '</div>'
      + '<div class="sh-semi">' + esc(semiLine) + '</div>'
      + '<div class="note">기준일 ' + esc(data.as_of || '미확인') + ' · 출처 ' + esc(srcLabel)
      + ' · ' + okCount + '/11개 확인 · 빨강 상승·파랑 하락, 진할수록 등락이 커요(±3% 기준).'
      + ' SOXL은 하루 등락의 3배를 노리는 레버리지 상품이라 섹터 ETF와 직접 비교하면 안 돼요.'
      + ' 참고 지표이며 사라·팔라 같은 투자 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="sh-reload" type="button">새로고침</button></div>'
      + '</div>';
  }

  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0}',
      '#' + ROOT_ID + ' .sh-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:6px;margin:8px 0}',
      '#' + ROOT_ID + ' .sh-tile{border-radius:10px;padding:8px 9px;min-height:64px;border:1px solid rgba(127,127,127,.25)}',
      '#' + ROOT_ID + ' .sh-hl{outline:2px solid #f59e0b;outline-offset:-2px}',
      '#' + ROOT_ID + ' .sh-name{font-weight:800;font-size:13px}',
      '#' + ROOT_ID + ' .sh-star{color:#f59e0b}',
      '#' + ROOT_ID + ' .sh-sym{font-size:11px;opacity:.75}',
      '#' + ROOT_ID + ' .sh-pct{font-size:15px;font-weight:700;margin-top:2px}',
      '#' + ROOT_ID + ' .sh-strong{color:#fff;text-shadow:0 1px 2px rgba(0,0,0,.45)}',
      '#' + ROOT_ID + ' .sh-semi{font-size:13px;font-weight:700;padding:8px 10px;border:1px dashed rgba(245,158,11,.7);border-radius:10px;margin:4px 0}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  function fetchOne(sym, name) {
    return fetch('/api/investment/latest-price?ticker=' + encodeURIComponent(sym),
      { headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.json().catch(function () { return null; }); })
      .then(function (d) {
        if (!d || !d.ok) return { symbol: sym, name: name, ok: false };
        return {
          symbol: sym, name: name, ok: true,
          price: isNum(d.price) ? d.price : null,
          change_pct: isNum(d.change_pct) ? d.change_pct : null,
          as_of: d.data_as_of || null, source: d.source || null
        };
      })
      .catch(function () { return { symbol: sym, name: name, ok: false }; });
  }

  function load(root, force) {
    if (inFlight) return;
    if (!force && cache.data && (Date.now() - cache.ts) < CACHE_MS) { paint(root, cache.data); return; }
    inFlight = true;
    root.innerHTML = '<div class="card"><h2>섹터 히트맵</h2><div class="empty">11개 섹터 등락을 불러오는 중이에요…</div></div>';
    var jobs = SECTORS.concat(SEMI).map(function (p) { return fetchOne(p[0], p[1]); });
    Promise.all(jobs).then(function (all) {
      inFlight = false;
      var sectors = all.slice(0, SECTORS.length);
      var semi = all.slice(SECTORS.length);
      var dated = all.filter(function (x) { return x.as_of; });
      var data = {
        sectors: sectors, semi: semi,
        as_of: dated.length ? dated.map(function (x) { return x.as_of; }).sort().pop() : null,
        source: (all.filter(function (x) { return x.source; })[0] || {}).source || null
      };
      cache = { ts: Date.now(), data: data };
      paint(root, data);
    }).catch(function () {
      inFlight = false;
      root.innerHTML = '<div class="card"><h2>섹터 히트맵</h2><div class="empty">섹터 등락을 못 불러왔어요 (미확인)</div></div>';
    });
  }

  function paint(root, data) {
    root.innerHTML = renderHtml(data);
    var btn = document.getElementById('sh-reload');
    if (btn) btn.onclick = function () { load(root, true); };
  }

  /* 차트 탭일 때만 #view 끝에 붙인다. 탭 전환으로 화면이 갈리면 다시 붙는다. */
  function ensure() {
    injectStyle();
    var view = document.getElementById('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    var root = document.getElementById(ROOT_ID);
    if (tab !== 'chart') return;
    if (root && view.contains(root)) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
  else ensure();
  setInterval(ensure, 700);
  try { window.addEventListener('invest:chart-reload', function () { var r = document.getElementById(ROOT_ID); if (r) load(r, true); }); } catch (e) {}

  window.InvestSectorHeatmap = {
    colorFor: colorFor, textFor: textFor, sortItems: sortItems, renderHtml: renderHtml,
    reload: function () { var r = document.getElementById(ROOT_ID); if (r) load(r, true); }
  };
})();

/* ===== 28-ax21-volatility-distribution.js ===== */
/* ===== 28-ax21-volatility-distribution.js — 변동성 구간별 TQQQ 과거 분포 (261217-AX21) =====
   VIX 주봉 종가 구간마다 그 뒤 TQQQ 1주·4주 움직임의 표본 수와 중앙값을 보여준다.
   과거 분포만 표시하며 매매 판단이나 VR 규칙 변경 근거로 쓰지 않는다. */
(function () {
  'use strict';
  if (window.__ax21VolatilityLoaded) return;
  window.__ax21VolatilityLoaded = true;
  var ROOT_ID = 'invest-ax21-root';
  var STYLE_ID = 'invest-ax21-style';
  var BUCKETS = [
    { label: '15 미만', lo: 0, hi: 15 },
    { label: '15–20', lo: 15, hi: 20 },
    { label: '20–25', lo: 20, hi: 25 },
    { label: '25–30', lo: 25, hi: 30 },
    { label: '30–40', lo: 30, hi: 40 },
    { label: '40 이상', lo: 40, hi: Infinity }
  ];
  var cache = null, inFlight = false;

  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function pctile(sorted, p) {
    if (!sorted.length) return null;
    var i = (sorted.length - 1) * p, lo = Math.floor(i), hi = Math.min(lo + 1, sorted.length - 1);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (i - lo);
  }
  function stats(values) {
    if (!values.length) return { n: 0, median: null, p25: null, p75: null, upRate: null };
    var a = values.slice().sort(function (x, y) { return x - y; });
    var up = a.filter(function (x) { return x > 0; }).length;
    return { n: a.length, median: pctile(a, 0.5), p25: pctile(a, 0.25), p75: pctile(a, 0.75), upRate: up / a.length * 100 };
  }
  function compute(tqqqBars, vixBars) { /* 261221-1638A 참값·배열·16진 날짜·종가가 표본에 섞임 방지, 가격수집·투자판단 아님 */
    var _barMap = function (bars) { var m = {}; (Array.isArray(bars) ? bars : []).forEach(function (b) { try { if (!b || typeof b !== 'object' || Array.isArray(b) || typeof b.date !== 'string') return; var _d = b.date.trim(), _dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(_d); if (!_dm) return; var _dt = new Date(Date.UTC(+_dm[1], +_dm[2] - 1, +_dm[3])); if (_dt.getUTCFullYear() !== +_dm[1] || _dt.getUTCMonth() !== +_dm[2] - 1 || _dt.getUTCDate() !== +_dm[3]) return; var _c = (typeof b.close === 'number' && isFinite(b.close)) ? b.close : ((typeof b.close === 'string' && /^\d+(\.\d+)?$/.test(b.close.trim())) ? Number(b.close.trim()) : NaN); if (isNum(_c) && _c > 0) m[_d] = _c; } catch (e) {} }); return m; };
    var t = _barMap(tqqqBars), v = _barMap(vixBars);
    var dates = Object.keys(t).filter(function (d) { return d in v; }).sort();
    var rows = BUCKETS.map(function (bucket) {
      var r1 = [], r4 = [];
      dates.forEach(function (d, i) {
        if (v[d] < bucket.lo || v[d] >= bucket.hi) return;
        if (i + 1 < dates.length) r1.push((t[dates[i + 1]] / t[d] - 1) * 100);
        if (i + 4 < dates.length) r4.push((t[dates[i + 4]] / t[d] - 1) * 100);
      });
      return { label: bucket.label, lo: bucket.lo, hi: bucket.hi, week1: stats(r1), week4: stats(r4) };
    });
    var lastDate = dates.length ? dates[dates.length - 1] : null;
    return {
      rows: rows,
      from: dates.length ? dates[0] : null,
      to: lastDate,
      total: dates.length,
      latestVix: lastDate ? v[lastDate] : null
    };
  }
  function fmt(v) {
    if (!isNum(v)) return '미확인';
    return (v > 0 ? '+' : '') + v.toFixed(2) + '%';
  }
  function cell(s) {
    if (!s || !s.n) return '<div class="ax21-num">미확인</div><div class="ax21-sub">표본 0</div>';
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    var rateTxt = (trustOn && s.n < 5) ? '표본 부족 (5주 미만)' : (s.upRate.toFixed(1) + '%');
    return '<div class="ax21-num">' + fmt(s.median) + '</div>'
      + '<div class="ax21-sub">가운데 절반 ' + fmt(s.p25) + ' ~ ' + fmt(s.p75) + '<br>오른 비율 ' + rateTxt + '</div>';
  }
  function renderHtml(data) {
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    var rows = data.rows.map(function (r) {
      var current = isNum(data.latestVix) && data.latestVix >= r.lo && data.latestVix < r.hi;
      return '<div class="ax21-row' + (current ? ' ax21-current' : '') + '">'
        + '<div><div class="ax21-bucket">VIX ' + esc(r.label) + (current ? ' <span class="ax21-now">지금</span>' : '') + '</div>'
        + '<div class="ax21-sub">표본 ' + r.week1.n + '주</div></div>'
        + '<div>' + cell(r.week1) + '</div>'
        + '<div>' + cell(r.week4) + '</div></div>';
    }).join('');
    var body = '<div class="ax21-head"><div>VIX 구간</div><div>뒤 1주</div><div>뒤 4주</div></div>'
      + rows
      + '<div class="note">기간 ' + esc(data.from || '미확인') + ' ~ ' + esc(data.to || '미확인')
      + ' · 겹치는 주 ' + data.total + '개 · 최근 VIX ' + (isNum(data.latestVix) ? data.latestVix.toFixed(2) : '미확인')
      + ' · 출처 기존 일봉 API의 TQQQ·^VIX 주봉 종가(수정주가 표시). '
      + '4주 표본은 서로 겹쳐 독립 표본이 아니고, 표본이 적은 구간은 흔들림이 커요. '
      + '과거 분포일 뿐 매매 판단이나 VR 규칙을 바꾸는 근거가 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax21-reload" type="button">새로고침</button></div>';
    if (trustOn) {
      return '<div class="card ax21-card"><details class="trust-fold"><summary>변동성 구간별 TQQQ 과거 움직임 <span class="hint">VIX 구간 뒤 1주·4주</span></summary>' + body + '</details></div>';
    }
    return '<div class="card ax21-card"><h2>변동성 구간별 TQQQ 과거 움직임 '
      + '<span class="hint">VIX 구간 뒤 1주·4주 중앙값</span></h2>' + body + '</div>';
  }
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax21-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax21-head,#' + ROOT_ID + ' .ax21-row{display:grid;grid-template-columns:1.05fr 1fr 1fr;gap:8px;align-items:start}',
      '#' + ROOT_ID + ' .ax21-head{font-size:12px;font-weight:800;color:#5C574B;padding:6px 8px;border-bottom:1px solid #DDD3BE}',
      '#' + ROOT_ID + ' .ax21-row{padding:9px 8px;border-bottom:1px solid #EEE6D6}',
      '#' + ROOT_ID + ' .ax21-current{background:#FFF7E6;border-radius:10px;outline:1px solid #E8C87A}',
      '#' + ROOT_ID + ' .ax21-bucket{font-weight:800;font-size:14px}',
      '#' + ROOT_ID + ' .ax21-now{font-size:11px;background:#B3261E;color:#fff;border-radius:999px;padding:1px 7px;vertical-align:1px}',
      '#' + ROOT_ID + ' .ax21-num{font-weight:800;font-size:16px}',
      '#' + ROOT_ID + ' .ax21-sub{font-size:11.5px;line-height:1.45;color:#5C574B;margin-top:2px}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
  }
  function fetchSeries(ticker) {
    return fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1w',
      { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
  }
  function load(root, force) {
    if (inFlight) return;
    if (!force && cache) { paint(root, cache); return; }
    inFlight = true;
    root.innerHTML = '<div class="card"><h2>변동성 구간별 TQQQ 과거 움직임</h2><div class="empty">주봉 자료를 불러오는 중이에요…</div></div>';
    Promise.all([fetchSeries('TQQQ'), fetchSeries('^VIX')]).then(function (all) {
      inFlight = false;
      cache = compute(all[0].bars, all[1].bars);
      paint(root, cache);
    }).catch(function () {
      inFlight = false;
      root.innerHTML = '<div class="card"><h2>변동성 구간별 TQQQ 과거 움직임</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>';
    });
  }
  function paint(root, data) {
    root.innerHTML = renderHtml(data);
    var btn = document.getElementById('ax21-reload');
    if (btn) btn.onclick = function () { load(root, true); };
  }
  function ensure() {
    injectStyle();
    var view = document.getElementById('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = document.getElementById(ROOT_ID);
    if (root && view.contains(root)) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
  else ensure();
  setInterval(ensure, 700);
  try { window.addEventListener('invest:chart-reload', function () { var r = document.getElementById(ROOT_ID); if (r) load(r, true); }); } catch (e) {}
  window.AX21VolatilityDistribution = { compute: compute, renderHtml: renderHtml, stats: stats };
})();

/* ===== 30-ax13-gold-btc.js ===== */
/* ===== 30-ax13-gold-btc.js — 금과 비트코인 위험선호 비교와 TQQQ 상관 (261217-AX13) =====
   GLD(금)·BTC-USD·TQQQ 일봉 종가의 최근 90거래일 일간수익률 상관을 보여준다.
   숫자만 표시하며 매매 판단은 넣지 않는다. 자료가 없으면 미확인으로 적는다. */
(function () {
  'use strict';
  if (window.__ax13GoldBtcLoaded) return;
  window.__ax13GoldBtcLoaded = true;
  var ROOT_ID = 'invest-ax13-root';
  var STYLE_ID = 'invest-ax13-style';
  var WINDOW = 90;
  var cache = null, inFlight = false;

  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>\"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function seriesMap(bars) { /* 261221-1641A 참값·배열·없는 날짜·16진 종가가 표본에 섞임 방지, 가격수집·투자판단 아님 */
    var m = {};
    (Array.isArray(bars) ? bars : []).forEach(function (b) {
      try { if (!b || typeof b !== 'object' || Array.isArray(b) || typeof b.date !== 'string') return; var _d = b.date.trim(), _dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(_d); if (!_dm) return; var _dt = new Date(Date.UTC(+_dm[1], +_dm[2] - 1, +_dm[3])); if (_dt.getUTCFullYear() !== +_dm[1] || _dt.getUTCMonth() !== +_dm[2] - 1 || _dt.getUTCDate() !== +_dm[3]) return; var _c = (typeof b.close === 'number' && isFinite(b.close)) ? b.close : ((typeof b.close === 'string' && /^\d+(\.\d+)?$/.test(b.close.trim())) ? Number(b.close.trim()) : NaN); if (isNum(_c) && _c > 0) m[_d] = _c; } catch (e) {}
    });
    return m;
  }
  function _setHtml(root, html) { try { if (root) root.innerHTML = html; } catch (e) {} }
  function corr(xs, ys) {
    var n = Math.min(xs.length, ys.length);
    if (n < 10) return null;
    var mx = 0, my = 0, i;
    for (i = 0; i < n; i++) { mx += xs[i]; my += ys[i]; }
    mx /= n; my /= n;
    var sxy = 0, sxx = 0, syy = 0;
    for (i = 0; i < n; i++) {
      var dx = xs[i] - mx, dy = ys[i] - my;
      sxy += dx * dy; sxx += dx * dx; syy += dy * dy;
    }
    if (!sxx || !syy) return null;
    return sxy / Math.sqrt(sxx * syy);
  }
  function compute(goldBars, btcBars, tqqqBars) {
    var g = seriesMap(goldBars), b = seriesMap(btcBars), t = seriesMap(tqqqBars);
    var dates = Object.keys(t).filter(function (d) { return d in g && d in b; }).sort();
    var used = dates.slice(-(WINDOW + 1));
    function returns(m) {
      var out = [];
      for (var i = 1; i < used.length; i++) out.push(Math.log(m[used[i]] / m[used[i - 1]]));
      return out;
    }
    function change(m) {
      if (used.length < 2) return null;
      return (m[used[used.length - 1]] / m[used[0]] - 1) * 100;
    }
    var rg = returns(g), rb = returns(b), rt = returns(t);
    return {
      from: used.length ? used[0] : null,
      to: used.length ? used[used.length - 1] : null,
      n: Math.max(0, used.length - 1),
      goldChange: change(g), btcChange: change(b), tqqqChange: change(t),
      goldTqqq: corr(rg, rt), btcTqqq: corr(rb, rt), goldBtc: corr(rg, rb)
    };
  }
  function fmtPct(v) { return isNum(v) ? (v > 0 ? '+' : '') + v.toFixed(1) + '%' : '미확인'; }
  function fmtCorr(v) { return isNum(v) ? v.toFixed(2) : '미확인'; }
  function renderHtml(d) {
    function row(name, change, c) {
      return '<div class="ax13-row"><div class="ax13-name">' + esc(name) + '</div>'
        + '<div>' + fmtPct(change) + '</div><div>' + fmtCorr(c) + '</div></div>';
    }
    return '<div class="card ax13-card"><h2>금과 비트코인, TQQQ와 얼마나 같이 움직였나 '
      + '<span class="hint">최근 90거래일</span></h2>'
      + '<div class="ax13-head"><div>자산</div><div>기간 변화</div><div>TQQQ와 상관</div></div>'
      + row('금 (GLD)', d.goldChange, d.goldTqqq)
      + row('비트코인 (BTC-USD)', d.btcChange, d.btcTqqq)
      + row('TQQQ', d.tqqqChange, 1)
      + '<div class="note">금과 비트코인끼리 상관은 ' + fmtCorr(d.goldBtc) + '예요. '
      + '상관은 -1~1 사이로, 1에 가까울수록 같은 방향, 0 근처면 따로, 음수면 반대 방향으로 움직였다는 뜻이에요. '
      + '기간 ' + esc(d.from || '미확인') + ' ~ ' + esc(d.to || '미확인') + ' · 일간수익률 ' + d.n + '개 · '
      + '출처 기존 일봉 API(GLD·BTC-USD·TQQQ 종가). 세 자산이 모두 있는 거래일만 썼고, '
      + '과거 움직임일 뿐 앞으로도 같다는 뜻이나 매매 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax13-reload" type="button">새로고침</button></div></div>';
  }
  function injectStyle() {
    try {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax13-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax13-head,#' + ROOT_ID + ' .ax13-row{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:8px;align-items:center}',
      '#' + ROOT_ID + ' .ax13-head{font-size:12px;font-weight:800;color:#5C574B;padding:6px 8px;border-bottom:1px solid #DDD3BE}',
      '#' + ROOT_ID + ' .ax13-row{padding:9px 8px;border-bottom:1px solid #EEE6D6;font-weight:700}',
      '#' + ROOT_ID + ' .ax13-name{font-weight:800}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
    } catch (e) {}
  }
  function fetchSeries(ticker) {
    try {
      return Promise.resolve(fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1d',
        { headers: { Accept: 'application/json' }, cache: 'no-store' }))
        .then(function (r) { if (!r || !r.ok) throw new Error('HTTP ' + (r && r.status)); return r.json(); });
    } catch (e) { return Promise.reject(e); }
  }
  function load(root, force) {
    if (inFlight) return;
    if (!force && cache) { paint(root, cache); return; }
    inFlight = true;
    _setHtml(root, '<div class="card"><h2>금과 비트코인, TQQQ와 얼마나 같이 움직였나</h2><div class="empty">일봉 자료를 불러오는 중이에요…</div></div>');
    var req;
    try { req = Promise.all([fetchSeries('GLD'), fetchSeries('BTC-USD'), fetchSeries('TQQQ')]); }
    catch (e) { req = Promise.reject(e); }
    req.then(function (all) {
      inFlight = false;
      try { cache = compute(all && all[0] && all[0].bars, all && all[1] && all[1].bars, all && all[2] && all[2].bars); }
      catch (e) { cache = compute([], [], []); }
      paint(root, cache);
    }).catch(function () {
      inFlight = false;
      _setHtml(root, '<div class="card"><h2>금과 비트코인, TQQQ와 얼마나 같이 움직였나</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>');
    });
  }
  function paint(root, data) {
    var html;
    try { html = renderHtml(data || {}); } catch (e) { html = '<div class="card"><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'; }
    _setHtml(root, html);
    var btn = null;
    try { btn = document.getElementById('ax13-reload'); } catch (e) {}
    try { if (btn) btn.onclick = function () { load(root, true); }; } catch (e) {}
  }
  function ensure() {
    try { injectStyle(); } catch (e) {}
    var view = null;
    try { view = document.getElementById('view'); } catch (e) { return; }
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = null;
    try { root = document.getElementById(ROOT_ID); } catch (e) {}
    try { if (root && view.contains(root)) return; } catch (e) {}
    if (!root) { try { root = document.createElement('div'); root.id = ROOT_ID; } catch (e) { return; } }
    try { view.appendChild(root); } catch (e) { return; }
    try { load(root, false); } catch (e) { inFlight = false; }
  }
  try {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
    else ensure();
  } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  window.AX13GoldBtc = { compute: compute, renderHtml: renderHtml, corr: corr };
})();

/* ===== 31-ax15-emerging-etf.js ===== */
/* ===== 31-ax15-emerging-etf.js — 신흥국 ETF 상대강도 (261217-AX15) =====
   EWZ(브라질)·INDA(인도)·VNM(베트남)·EWJ(일본)와 코스피(^KS11)의
   같은 기간(공통 거래일 최근 90일) 변화와 고점 대비 낙폭을 한 표로 보여준다.
   숫자만 표시하며 매매 판단은 넣지 않는다. 자료가 없으면 미확인으로 적는다. */
(function () {
  'use strict';
  try { if (window.__ax15EmergingLoaded) return; window.__ax15EmergingLoaded = true; } catch (e) {} /* 261220-2102A */
  function _el(id) { try { return document.getElementById(id); } catch (e) { return null; } }
  function _setHtml(el, html) { try { if (el) el.innerHTML = html; } catch (e) {} }
  var ROOT_ID = 'invest-ax15-root';
  var STYLE_ID = 'invest-ax15-style';
  var WINDOW = 90;
  var ASSETS = [
    { ticker: 'EWZ', name: '브라질 (EWZ)' },
    { ticker: 'INDA', name: '인도 (INDA)' },
    { ticker: 'VNM', name: '베트남 (VNM)' },
    { ticker: 'EWJ', name: '일본 (EWJ)' },
    { ticker: '^KS11', name: '코스피 (^KS11)' }
  ];
  var cache = null, inFlight = false;
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function seriesMap(bars) {
    var m = {};
    (Array.isArray(bars) ? bars : []).forEach(function (b) {
      try { var _d=b&&b.date,_c=b&&b.close; if (typeof _d==='string' && /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(_d) && (typeof _c==='number'||(typeof _c==='string'&&_c.trim()!=='')) && isNum(Number(_c)) && Number(_c) > 0) m[_d] = Number(_c); } catch (e) {} /* 261220-2259A 깨진 날짜·참거짓 가격 제외 */
    });
    return m;
  }
  function compute(allBars) {
    var maps = ASSETS.map(function (_, i) { try { return seriesMap(Array.isArray(allBars) ? allBars[i] : null); } catch (e) { return {}; } });
    var dates = Object.keys(maps[0]).filter(function (d) {
      return maps.every(function (m) { return d in m; });
    }).sort();
    var used = dates.slice(-WINDOW);
    var rows = ASSETS.map(function (a, i) {
      if (used.length < 2) return { name: a.name, change: null, drawdown: null, last: null };
      var vals = used.map(function (d) { return maps[i][d]; });
      var peak = Math.max.apply(null, vals);
      var last = vals[vals.length - 1];
      return {
        name: a.name,
        change: (last / vals[0] - 1) * 100,
        drawdown: peak > 0 ? (last / peak - 1) * 100 : null,
        last: last
      };
    });
    return { rows: rows, from: used.length ? used[0] : null, to: used.length ? used[used.length - 1] : null, n: used.length };
  }
  function fmtPct(v) { return isNum(v) ? (v > 0 ? '+' : '') + v.toFixed(1) + '%' : '미확인'; }
  function renderHtml(d) {
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    var rows = (d && Array.isArray(d.rows) ? d.rows : []).map(function (r) { r = r || {};
      return '<div class="ax15-row"><div class="ax15-name">' + esc(r.name) + '</div>'
        + '<div>' + fmtPct(r.change) + '</div><div>' + fmtPct(r.drawdown) + '</div></div>';
    }).join('');
    var body = '<div class="ax15-head"><div>자산</div><div>기간 변화</div><div>기간 고점 대비</div></div>'
      + rows
      + '<div class="note">기간 ' + esc(d.from || '미확인') + ' ~ ' + esc(d.to || '미확인')
      + ' · 다섯 자산이 모두 있는 거래일 ' + d.n + '개 · 출처 기존 일봉 API(EWZ·INDA·VNM·EWJ·^KS11 종가). '
      + '달러 약세 때 신흥국 자산이 상대적으로 강해지는 경향과 나란히 보는 분산 공부 재료예요. '
      + '과거 움직임일 뿐 앞으로도 같다는 뜻이나 매매 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax15-reload" type="button">새로고침</button></div>';
    if (trustOn) {
      return '<div class="card ax15-card"><details class="trust-fold"><summary>신흥국 ETF와 코스피, 같은 기간 얼마나 움직였나 <span class="hint">최근 90거래일</span></summary>' + body + '</details></div>';
    }
    return '<div class="card ax15-card"><h2>신흥국 ETF와 코스피, 같은 기간 얼마나 움직였나 '
      + '<span class="hint">최근 90거래일</span></h2>' + body + '</div>';
  }
  function injectStyle() {
    try {
    if (_el(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax15-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax15-head,#' + ROOT_ID + ' .ax15-row{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:8px;align-items:center}',
      '#' + ROOT_ID + ' .ax15-head{font-size:12px;font-weight:800;color:#5C574B;padding:6px 8px;border-bottom:1px solid #DDD3BE}',
      '#' + ROOT_ID + ' .ax15-row{padding:9px 8px;border-bottom:1px solid #EEE6D6;font-weight:700}',
      '#' + ROOT_ID + ' .ax15-name{font-weight:800}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
    } catch (e) {}
  }
  function fetchSeries(ticker) {
    try {
      return Promise.resolve(fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1d',
        { headers: { Accept: 'application/json' }, cache: 'no-store' }))
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
    } catch (e) { return Promise.reject(e); }
  }
  function load(root, force) {
    if (inFlight) return;
    if (!force && cache) { paint(root, cache); return; }
    inFlight = true;
    _setHtml(root, '<div class="card"><h2>신흥국 ETF와 코스피</h2><div class="empty">일봉 자료를 불러오는 중이에요…</div></div>');
    Promise.all(ASSETS.map(function (a) { return fetchSeries(a.ticker); })).then(function (all) {
      inFlight = false;
      cache = compute((Array.isArray(all) ? all : []).map(function (x) { try { return x && x.bars; } catch (e) { return null; } }));
      paint(root, cache);
    }).catch(function () {
      inFlight = false;
      _setHtml(root, '<div class="card"><h2>신흥국 ETF와 코스피</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>');
    });
  }
  function paint(root, data) {
    var html;
    try { html = renderHtml(data); } catch (e) { html = '<div class="card"><h2>신흥국 ETF와 코스피</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'; }
    _setHtml(root, html);
    var btn = _el('ax15-reload');
    try { if (btn) btn.onclick = function () { try { load(root, true); } catch (e) {} }; } catch (e) {}
  }
  function ensure() {
    try {
    injectStyle();
    var view = _el('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = _el(ROOT_ID);
    var contained = false;
    try { contained = !!(root && view.contains(root)); } catch (e) {}
    if (contained) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
    } catch (e) {}
  }
  try {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensure);
    else ensure();
  } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  try { window.addEventListener('invest:chart-reload', function () { var r = _el(ROOT_ID); if (r) load(r, true); }); } catch (e) {}
  try { window.AX15Emerging = { compute: compute, renderHtml: renderHtml }; } catch (e) {}
})();

/* ===== 32-ax20-correlation-heatmap.js ===== */
/* ===== 32-ax20-correlation-heatmap.js — 자산 상관관계 히트맵 (261217-AX20) =====
   S&P500(SPY)·미국채(TLT)·금(GLD)·달러(UUP)·원유(USO)·BTC(BTC-USD)·TQQQ·SOXL
   일봉 종가의 일간수익률 상관을 최근 30·90·180거래일(기본 90)로 보여준다.
   숫자만 표시하며 매매 판단은 넣지 않는다. 자료가 없으면 미확인으로 적는다. */
(function () {
  'use strict';
  try { if (typeof window === 'undefined' || !window || window.__ax20CorrLoaded) return; window.__ax20CorrLoaded = true; } catch (e) { return; } /* 261220-2129A */
  var ROOT_ID = 'invest-ax20-root';
  var STYLE_ID = 'invest-ax20-style';
  var ASSETS = [
    { ticker: 'SPY', name: 'S&P500' },
    { ticker: 'TLT', name: '미국채' },
    { ticker: 'GLD', name: '금' },
    { ticker: 'UUP', name: '달러' },
    { ticker: 'USO', name: '원유' },
    { ticker: 'BTC-USD', name: 'BTC' },
    { ticker: 'TQQQ', name: 'TQQQ' },
    { ticker: 'SOXL', name: 'SOXL' }
  ];
  var WINDOWS = [30, 90, 180];
  var win = 90;
  var cache = null, inFlight = false;

  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function esc(s) {
    try { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    }); } catch (e) { return ''; }
  }
  function _ax20El(id) { try { return (typeof document !== 'undefined' && document && typeof document.getElementById === 'function') ? document.getElementById(id) : null; } catch (e) { return null; } }
  function _ax20SetHtml(el, html) { if (!el) return false; try { el.innerHTML = html; return true; } catch (e) { return false; } }
  function seriesMap(bars) {
    var m = {};
    (Array.isArray(bars) ? bars : []).forEach(function (b) {
      try { if (!b || typeof b !== 'object' || Array.isArray(b) || typeof b.date !== 'string') return; var _d = b.date.trim(), _dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(_d); if (!_dm) return; var _dt = new Date(Date.UTC(+_dm[1], +_dm[2] - 1, +_dm[3])); if (_dt.getUTCFullYear() !== +_dm[1] || _dt.getUTCMonth() !== +_dm[2] - 1 || _dt.getUTCDate() !== +_dm[3]) return; var _c = (typeof b.close === 'number' && isFinite(b.close)) ? b.close : ((typeof b.close === 'string' && /^\d+(\.\d+)?$/.test(b.close.trim())) ? Number(b.close.trim()) : NaN); if (isNum(_c) && _c > 0) m[_d] = _c; } catch (e) {} /* 261221-1710A 참값·배열·없는 날짜·16진 종가가 상관 표본에 섞임 방지, 가격수집·투자판단 아님 */
    });
    return m;
  }
  function corr(xs, ys) {
    var n = Math.min(xs.length, ys.length);
    if (n < 10) return null;
    var mx = 0, my = 0, i;
    for (i = 0; i < n; i++) { mx += xs[i]; my += ys[i]; }
    mx /= n; my /= n;
    var sxy = 0, sxx = 0, syy = 0;
    for (i = 0; i < n; i++) {
      var dx = xs[i] - mx, dy = ys[i] - my;
      sxy += dx * dy; sxx += dx * dx; syy += dy * dy;
    }
    if (!sxx || !syy) return null;
    return sxy / Math.sqrt(sxx * syy);
  }
  function compute(allBars, w) {
    var maps = (Array.isArray(allBars) ? allBars : []).map(seriesMap);
    while (maps.length < ASSETS.length) maps.push({});
    var dates = Object.keys(maps[0]).filter(function (d) {
      return maps.every(function (m) { return d in m; });
    }).sort();
    var used = dates.slice(-(w + 1));
    var rets = maps.map(function (m) {
      var out = [];
      for (var i = 1; i < used.length; i++) out.push(Math.log(m[used[i]] / m[used[i - 1]]));
      return out;
    });
    var matrix = ASSETS.map(function (_, i) {
      return ASSETS.map(function (_, j) { return i === j ? 1 : corr(rets[i], rets[j]); });
    });
    return {
      matrix: matrix, win: w,
      from: used.length ? used[0] : null,
      to: used.length ? used[used.length - 1] : null,
      n: Math.max(0, used.length - 1)
    };
  }
  function cellStyle(v) {
    if (!isNum(v)) return '';
    var a = Math.min(1, Math.abs(v)).toFixed(2);
    return v >= 0
      ? 'background:rgba(194,65,12,' + a + ');color:' + (v > 0.55 ? '#FFFFFF' : '#1B1913')
      : 'background:rgba(29,78,216,' + a + ');color:' + (v < -0.55 ? '#FFFFFF' : '#1B1913');
  }
  function renderHtml(d) {
    var trustOn = (typeof isInvestDataTrust === 'function') ? isInvestDataTrust() : true;
    if (!d || typeof d !== 'object' || !Array.isArray(d.matrix)) d = { matrix: ASSETS.map(function () { return ASSETS.map(function () { return null; }); }), win: win, from: null, to: null, n: 0 };
    var head = '<tr><th></th>' + ASSETS.map(function (a) {
      return '<th>' + esc(a.name) + '</th>';
    }).join('') + '</tr>';
    var rows = ASSETS.map(function (a, i) {
      var cells = (Array.isArray(d.matrix[i]) ? d.matrix[i] : []).map(function (v) {
        return '<td style="' + cellStyle(v) + '">' + (isNum(v) ? v.toFixed(2) : '미확인') + '</td>';
      }).join('');
      return '<tr><th class="ax20-name">' + esc(a.name) + '</th>' + cells + '</tr>';
    }).join('');
    var btns = WINDOWS.map(function (w) {
      return '<button class="btn sm ' + (w === d.win ? '' : 'ghost') + '" data-ax20-win="' + w
        + '" type="button">' + w + '일</button>';
    }).join(' ');
    var body = '<div class="row" style="margin:4px 0 8px">' + btns + '</div>'
      + '<div class="ax20-wrap"><table class="ax20-table"><thead>' + head + '</thead>'
      + '<tbody>' + rows + '</tbody></table></div>'
      + '<div class="note">붉을수록 같은 방향, 푸를수록 반대 방향으로 움직였다는 뜻이에요. '
      + '1에 가까우면 분산 효과가 작고, 0 근처나 음수면 따로 움직인 편이에요. '
      + '기간 ' + esc(d.from || '미확인') + ' ~ ' + esc(d.to || '미확인')
      + ' · 여덟 자산이 모두 있는 거래일 일간수익률 ' + d.n + '개 · '
      + '출처 기존 일봉 API(SPY·TLT·GLD·UUP·USO·BTC-USD·TQQQ·SOXL 종가). '
      + '과거 움직임일 뿐 앞으로도 같다는 뜻이나 매매 판단이 아니에요.</div>'
      + '<div class="row" style="margin-top:6px"><button class="btn sm ghost" id="ax20-reload" type="button">새로고침</button></div>';
    if (trustOn) {
      return '<div class="card ax20-card"><details class="trust-fold"><summary>자산 상관관계 히트맵 (8×8) <span class="hint">최근 ' + d.win + '거래일</span></summary>' + body + '</details></div>';
    }
    return '<div class="card ax20-card"><h2>자산 상관관계 히트맵 '
      + '<span class="hint">최근 ' + d.win + '거래일</span></h2>' + body + '</div>';
  }
  function injectStyle() {
    try {
    if (typeof document === 'undefined' || !document || typeof document.createElement !== 'function' || !document.head) return;
    if (_ax20El(STYLE_ID)) return;
    var css = [
      '#' + ROOT_ID + '{margin:12px 0;color:#1B1913}',
      '#' + ROOT_ID + ' .ax20-card{background:#FFFFFF}',
      '#' + ROOT_ID + ' .ax20-wrap{overflow-x:auto}',
      '#' + ROOT_ID + ' .ax20-table{border-collapse:collapse;font-size:11px;min-width:520px;width:100%}',
      '#' + ROOT_ID + ' .ax20-table th,#' + ROOT_ID + ' .ax20-table td{padding:6px 4px;text-align:center;border:1px solid #EEE6D6;font-weight:700}',
      '#' + ROOT_ID + ' .ax20-table thead th{background:#F7F2E7;color:#5C574B}',
      '#' + ROOT_ID + ' .ax20-name{background:#F7F2E7;text-align:left;white-space:nowrap}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID; st.textContent = css; document.head.appendChild(st);
    } catch (e) {}
  }
  function fetchSeries(ticker) {
    var _f; try { _f = fetch('/api/charts/daily-series?ticker=' + encodeURIComponent(ticker) + '&timeframe=1d',
      { headers: { Accept: 'application/json' }, cache: 'no-store' }); } catch (e) { return Promise.reject(e); }
    return Promise.resolve(_f).then(function (r) { if (!r || !r.ok) throw new Error('HTTP ' + (r && r.status)); return r.json(); });
  }
  function load(root, force) {
    if (inFlight || !root) return;
    if (!force && cache) { try { paint(root, compute(cache, win)); } catch (e) { _ax20SetHtml(root, '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'); } return; }
    inFlight = true;
    _ax20SetHtml(root, '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">일봉 자료를 불러오는 중이에요…</div></div>');
    Promise.all(ASSETS.map(function (a) { return fetchSeries(a.ticker); })).then(function (all) {
      inFlight = false;
      cache = (Array.isArray(all) ? all : []).map(function (x) { try { return x && x.bars; } catch (e) { return null; } });
      paint(root, compute(cache, win));
    }).catch(function () {
      inFlight = false;
      _ax20SetHtml(root, '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>');
    });
  }
  function paint(root, data) {
    if (!root) return;
    var html; try { html = renderHtml(data); } catch (e) { html = '<div class="card"><h2>자산 상관관계 히트맵</h2><div class="empty">자료를 못 불러와 미확인입니다.</div></div>'; }
    _ax20SetHtml(root, html);
    var btn = _ax20El('ax20-reload');
    try { if (btn) btn.onclick = function () { load(root, true); }; } catch (e) {}
    var wins = []; try { wins = (typeof root.querySelectorAll === 'function' && root.querySelectorAll('[data-ax20-win]')) || []; } catch (e) { wins = []; }
    for (var i = 0; i < wins.length; i++) {
      try { wins[i].onclick = function () {
        try { var _wRaw = this.getAttribute('data-ax20-win'); win = (_wRaw === '30' || _wRaw === '90' || _wRaw === '180') ? Number(_wRaw) : 90; } catch (e) { win = 90; } /* 261221-1742A 기간값 허용목록 밖이면 기본 90, 주문·투자판단 아님 */
        try { if (cache) paint(root, compute(cache, win)); else load(root, false); } catch (e) {}
      }; } catch (e) {}
    }
  }
  function ensure() {
    try {
    injectStyle();
    var view = _ax20El('view');
    if (!view) return;
    var tab = '';
    try { tab = (typeof INV !== 'undefined' && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
    if (tab !== 'chart') return;
    var root = _ax20El(ROOT_ID);
    if (root && typeof view.contains === 'function' && view.contains(root)) return;
    if (!root) { root = document.createElement('div'); root.id = ROOT_ID; }
    view.appendChild(root);
    load(root, false);
    } catch (e) {}
  }
  try { if (typeof document !== 'undefined' && document && document.readyState === 'loading' && typeof document.addEventListener === 'function') document.addEventListener('DOMContentLoaded', ensure); else ensure(); } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  try { window.addEventListener('invest:chart-reload', function () { var r = _ax20El(ROOT_ID); if (r) load(r, true); }); } catch (e) {}
  try { window.AX20Corr = { compute: compute, renderHtml: renderHtml }; } catch (e) {}
})();

/* ===== 33-tg39-treasure.js ===== */
/* ============================================================
   261221-TG39CARD · 📚 NAS 보물창고 · 0토큰 실전 카드 (독립 모듈 33-tg39-treasure.js)
   - 홈 탭(#homeOut) 아래에 카드 4종을 가로 알약 탭으로 하나씩만 그린다(261221_tabs).
       🔥 신고가 TOP20(AWAKE 52주 신고가 TOP 20) · 📊 성적표(바른투자 13개월 매매성적표) ·
       📗 교과서 대조(신규 글 vs 교과서 합의/충돌) · ⚠️ 반대의견(키워드 반대의견 샘플)
     선택한 탭은 메모리(state.tab) + sessionStorage('invest_tg39_tab_v1')에 기억한다.
   - 데이터: /api/investment/tg39-treasure (로컬 NVMe 리포트 markdown만 읽음 · 0토큰)
     빠른 조회(버튼을 누를 때만): /api/investment/tg39-lookup?q=...
   - INVEST_TG39_CARD=0 이면 서버가 disabled 를 돌려주고 이 섹션은 숨는다.
   - 정보 표시 전용(매매 판단·주문 기능 없음).
   ============================================================ */
(function () {
  'use strict';
  if (typeof window === 'undefined' || !window || window.__investTg39Loaded) return;
  window.__investTg39Loaded = true;

  var API = '/api/investment/tg39-treasure';
  var LOOKUP = '/api/investment/tg39-lookup';
  var ROOT_ID = 'invest-tg39-root';
  var STYLE_ID = 'invest-tg39-style';

  var state = { data: null, ts: 0, busy: false, disabled: false, err: '', lastTry: 0, obs: null, obsFor: null, tab: '' };
  var lookupState = { q: '', res: null, busy: false, err: '' };

  /* 261221-TABS: 카드 4종을 가로 알약 탭으로 하나씩만 보여 준다. 선택 탭은 메모리 + sessionStorage에 기억. */
  var TAB_KEY = 'invest_tg39_tab_v1';
  var TABS = [
    { key: 'awake', label: '🔥 신고가 TOP20' },
    { key: 'bareun', label: '📊 성적표' },
    { key: 'social', label: '📗 교과서 대조' },
    { key: 'opposing', label: '⚠️ 반대의견' }
  ];
  function tabValid(k) {
    for (var i = 0; i < TABS.length; i++) if (TABS[i].key === k) return true;
    return false;
  }
  function readTab() {
    var k = '';
    try { k = window.sessionStorage.getItem(TAB_KEY) || ''; } catch (e) { k = ''; }
    if (!tabValid(k)) k = tabValid(state.tab) ? state.tab : 'awake';
    return k;
  }
  function saveTab(k) {
    state.tab = k;
    try { window.sessionStorage.setItem(TAB_KEY, k); } catch (e) {}
  }
  state.tab = readTab();

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function fmtNum(v, d) {
    if (!isNum(v)) return '—';
    var f = Math.max(0, Math.min(6, d == null ? 0 : d));
    try { return Number(v).toLocaleString('ko-KR', { minimumFractionDigits: f, maximumFractionDigits: f }); }
    catch (e) { return String(v); }
  }
  function fmtUsd(v, signed) {
    if (!isNum(v)) return '—';
    var body = '$' + fmtNum(Math.abs(v), 2);
    if (!signed) return (v < 0 ? '-' : '') + body;
    return (v > 0 ? '+' : (v < 0 ? '-' : '')) + body;
  }
  function fmtPct(v) {
    if (!isNum(v)) return '—';
    return (v > 0 ? '+' : '') + v.toFixed(2) + '%';
  }
  function toneCls(v) { return isNum(v) ? (v > 0 ? 'tg39-up' : (v < 0 ? 'tg39-down' : 'tg39-flat')) : 'tg39-flat'; }

  /* ---------------------------------------------------------------- 스타일 */
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '#invest-tg39-root{margin:0 0 11px}',
      '#invest-tg39-root .tg39-shell{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 12px 10px;color:var(--tx)}',
      '#invest-tg39-root .tg39-head{display:flex;align-items:center;justify-content:space-between;gap:6px 8px;flex-wrap:wrap;margin-bottom:8px}',
      '#invest-tg39-root .tg39-head-l{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}',
      '#invest-tg39-root .tg39-title{font-size:14.5px;font-weight:800;letter-spacing:-.01em;white-space:nowrap}',
      '#invest-tg39-root .tg39-badge{font-size:10.5px;font-weight:700;padding:2px 8px;border-radius:999px;background:var(--ghost-bg);color:var(--dim);border:1px solid var(--line);white-space:nowrap}',
      '#invest-tg39-root .tg39-head-r{display:flex;align-items:center;gap:6px;flex-wrap:wrap}',
      '#invest-tg39-root .tg39-upd{font-size:10.5px;color:var(--dim);white-space:nowrap}',
      '#invest-tg39-root .tg39-btn{border:1px solid var(--line);background:var(--ghost-bg);color:var(--tx);border-radius:8px;padding:6px 10px;font-size:11.5px;font-weight:700;font-family:inherit;cursor:pointer;white-space:nowrap}',
      '#invest-tg39-root .tg39-btn:disabled{opacity:.6}',
      '#invest-tg39-root .tg39-look{display:flex;gap:6px;margin-bottom:8px}',
      '#invest-tg39-root .tg39-look input{flex:1 1 auto;min-width:0;background:var(--inp-bg);border:1px solid var(--line);color:var(--tx);border-radius:9px;padding:8px 10px;font-size:13px;font-family:inherit}',
      '#invest-tg39-root .tg39-look input:focus{outline:0;border-color:var(--acc)}',
      '#invest-tg39-root .tg39-lookout{margin:0 0 8px}',
      '#invest-tg39-root .tg39-lookout:empty{display:none}',
      '#invest-tg39-root .tg39-lookbox{background:var(--inp-bg);border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:12px;line-height:1.5}',
      '#invest-tg39-root .tg39-lookbox .tg39-msg{font-weight:700;margin-bottom:3px}',
      '#invest-tg39-root .tg39-tabs{display:flex;gap:6px;max-width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch;scrollbar-width:none;padding:1px 0 8px;margin:0}',
      '#invest-tg39-root .tg39-tabs::-webkit-scrollbar{display:none}',
      '#invest-tg39-root .tg39-tab{flex:0 0 auto;display:inline-flex;align-items:center;justify-content:center;min-height:30px;border:1px solid var(--line);background:var(--ghost-bg);color:var(--dim);border-radius:999px;padding:4px 12px;font-size:11.5px;font-weight:800;font-family:inherit;line-height:1.25;white-space:nowrap;cursor:pointer}',
      '#invest-tg39-root .tg39-tab.on{background:var(--acc);border-color:var(--acc);color:var(--bg);box-shadow:0 1px 4px rgba(0,0,0,.18)}',
      '#invest-tg39-root .tg39-panel{min-width:0}',
      '#invest-tg39-root .tg39-sub{background:var(--inp-bg);border:1px solid var(--line);border-radius:12px;padding:10px 10px 8px;min-width:0;overflow:hidden}',
      '#invest-tg39-root .tg39-h{display:flex;align-items:center;justify-content:space-between;gap:4px 6px;flex-wrap:wrap;font-size:13px;font-weight:800;margin:0 0 5px}',
      '#invest-tg39-root .tg39-hint{font-size:10.5px;font-weight:600;color:var(--dim);white-space:nowrap}',
      '#invest-tg39-root .tg39-meta{font-size:10.5px;color:var(--dim);line-height:1.45;margin-bottom:6px;word-break:keep-all}',
      '#invest-tg39-root .tg39-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}',
      '#invest-tg39-root table.tg39-t{width:100%;border-collapse:collapse;font-size:11.5px;font-variant-numeric:tabular-nums}',
      '#invest-tg39-root table.tg39-t th,#invest-tg39-root table.tg39-t td{padding:4px 5px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}',
      '#invest-tg39-root table.tg39-t th:first-child,#invest-tg39-root table.tg39-t td:first-child{text-align:left}',
      '#invest-tg39-root table.tg39-t th{color:var(--dim);font-size:10.5px;font-weight:700}',
      '#invest-tg39-root table.tg39-t td.name{white-space:normal;min-width:84px;line-height:1.25}',
      '#invest-tg39-root .tg39-sub2{font-size:10px;color:var(--dim);font-weight:600;margin-left:3px}',
      '#invest-tg39-root .tg39-kpi{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-bottom:6px}',
      '#invest-tg39-root .tg39-kpi>div{background:var(--card);border:1px solid var(--line);border-radius:9px;padding:6px 8px;min-width:0}',
      '#invest-tg39-root .tg39-kpi small{display:block;font-size:10px;color:var(--dim);font-weight:600}',
      '#invest-tg39-root .tg39-kpi b{display:block;font-size:14px;font-weight:800;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}',
      '#invest-tg39-root .tg39-up{color:var(--buy)}',
      '#invest-tg39-root .tg39-down{color:var(--sell)}',
      '#invest-tg39-root .tg39-flat{color:var(--dim)}',
      '#invest-tg39-root .tg39-kw{padding:5px 0;border-top:1px dashed var(--line)}',
      '#invest-tg39-root .tg39-kw:first-of-type{border-top:0}',
      '#invest-tg39-root .tg39-kwtop{display:flex;align-items:center;gap:4px 5px;flex-wrap:wrap}',
      '#invest-tg39-root .tg39-kwname{font-weight:800;font-size:12.5px}',
      '#invest-tg39-root .tg39-chip{font-size:10px;font-weight:700;padding:1px 7px;border-radius:999px;background:var(--ghost-bg);color:var(--dim);white-space:nowrap}',
      '#invest-tg39-root .tg39-chip.warn{color:var(--warn);border:1px solid rgba(245,158,11,.45)}',
      '#invest-tg39-root .tg39-quote{font-size:11.5px;line-height:1.45;color:var(--tx);margin-top:2px;word-break:keep-all;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}',
      '#invest-tg39-root .tg39-ul{margin:4px 0 0;padding-left:16px;font-size:11.5px;line-height:1.5}',
      '#invest-tg39-root details.tg39-det{border-top:1px dashed var(--line);margin-top:5px;padding-top:5px}',
      '#invest-tg39-root details.tg39-det>summary{cursor:pointer;font-size:11.5px;color:var(--acc);font-weight:700}',
      '#invest-tg39-root .tg39-opp{padding:5px 0;border-top:1px dashed var(--line)}',
      '#invest-tg39-root .tg39-opp:first-of-type{border-top:0}',
      '#invest-tg39-root .tg39-opp>summary{cursor:pointer;font-size:12px;font-weight:800;color:var(--tx)}',
      '#invest-tg39-root .tg39-opp>summary span{font-weight:600;color:var(--dim);font-size:10.5px;margin-left:4px}',
      '#invest-tg39-root .tg39-sample{margin:5px 0 0;padding:6px 8px;background:var(--card);border:1px solid var(--line);border-radius:8px;font-size:11.5px;line-height:1.45;word-break:keep-all;overflow-wrap:anywhere}',
      '#invest-tg39-root .tg39-src{display:block;font-size:10px;color:var(--dim);margin-top:3px;white-space:normal}',
      '#invest-tg39-root .tg39-risk{display:inline-block;font-size:10px;font-weight:700;color:var(--warn);margin-right:4px}',
      '#invest-tg39-root .tg39-foot{font-size:10.5px;color:var(--dim);margin-top:8px;line-height:1.45}',
      '#invest-tg39-root .tg39-miss{font-size:12px;color:var(--dim);padding:6px 0}',
      '#invest-tg39-root .tg39-miss.err{color:var(--sell)}'
    ].join('\n');
    var st = document.createElement('style');
    st.id = STYLE_ID;
    st.textContent = css;
    document.head.appendChild(st);
  }

  /* ---------------------------------------------------------------- 카드 4종 */
  function renderAwake(c) {
    var h = '<div class="tg39-sub" data-card="awake">'
      + '<div class="tg39-h"><span>🔥 AWAKE 52주 신고가 TOP 20</span><span class="tg39-hint">반복 신고가 주도주</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    var meta = [];
    if (c.generated) meta.push('생성 ' + esc(c.generated));
    if (c.date_range) meta.push(esc(c.date_range));
    if (isNum(c.total_alerts)) meta.push('알림 ' + fmtNum(c.total_alerts) + '건');
    if (isNum(c.unique_tickers)) meta.push('고유 ' + fmtNum(c.unique_tickers) + '종목');
    h += '<div class="tg39-meta">' + meta.join(' · ') + '</div>';
    function head() {
      return '<tr><th>순위</th><th>종목</th><th>알림</th><th>일수</th><th>마지막</th></tr>';
    }
    function rowHtml(r) {
      return '<tr><td>' + esc(r.rank) + '</td>'
        + '<td class="name">' + esc(r.name) + '<span class="tg39-sub2">' + esc(r.ticker) + '</span></td>'
        + '<td>' + fmtNum(r.alerts) + '</td><td>' + fmtNum(r.days) + '</td><td>' + esc(r.last || '—') + '</td></tr>';
    }
    var rows = Array.isArray(c.rows) ? c.rows : [];
    var top = rows.slice(0, 10), rest = rows.slice(10);
    h += '<div class="tg39-scroll"><table class="tg39-t">' + head() + top.map(rowHtml).join('') + '</table></div>';
    if (rest.length) {
      h += '<details class="tg39-det"><summary>11~' + rows.length + '위 더 보기 (' + rest.length + '개)</summary>'
        + '<div class="tg39-scroll"><table class="tg39-t">' + head() + rest.map(rowHtml).join('') + '</table></div></details>';
    }
    return h + '</div>';
  }

  function renderBareun(c) {
    var h = '<div class="tg39-sub" data-card="bareun">'
      + '<div class="tg39-h"><span>📊 바른투자 매매성적표</span><span class="tg39-hint">13개월 요약</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    var t = c.total || {};
    var meta = [];
    if (c.generated) meta.push('생성 ' + esc(c.generated));
    if (isNum(c.months_count)) meta.push(c.months_count + '개월');
    if (isNum(c.file_count)) meta.push('xlsx ' + c.file_count + '개 → 고유본 ' + (isNum(c.unique_files) ? c.unique_files : '—') + '개');
    h += '<div class="tg39-meta">' + meta.join(' · ') + '</div>';
    var months = Array.isArray(c.months) ? c.months : [];
    var rated = months.filter(function (m) { return m && isNum(m.return_pct); }).length;
    h += '<div class="tg39-kpi">'
      + '<div><small>13개월 순손익</small><b class="' + toneCls(t.net) + '">' + fmtUsd(t.net, true) + '</b></div>'
      + '<div><small>익절 합계</small><b class="tg39-up">' + fmtUsd(t.gain_sum, true) + '</b></div>'
      + '<div><small>손절 합계</small><b class="tg39-down">' + fmtUsd(t.loss_sum, true) + '</b></div>'
      + '<div><small>플러스 달</small><b>' + (isNum(c.positive_months) ? c.positive_months : '—') + ' / ' + (rated || '—') + '</b></div>'
      + '</div>';
    if (c.best || c.worst) {
      var parts = [];
      if (c.best) parts.push('최고 ' + esc(c.best.month) + ' <span class="' + toneCls(c.best.return_pct) + '">' + fmtPct(c.best.return_pct) + '</span>');
      if (c.worst) parts.push('최저 ' + esc(c.worst.month) + ' <span class="' + toneCls(c.worst.return_pct) + '">' + fmtPct(c.worst.return_pct) + '</span>');
      h += '<div class="tg39-meta">' + parts.join(' · ') + '</div>';
    }
    var rows = months.map(function (m) {
      return '<tr><td>' + esc(m.month) + '</td><td>' + fmtNum(m.entries) + '</td>'
        + '<td class="' + toneCls(m.net) + '">' + fmtUsd(m.net, true) + '</td>'
        + '<td class="' + toneCls(m.return_pct) + '">' + fmtPct(m.return_pct) + '</td></tr>';
    }).join('');
    h += '<details class="tg39-det"><summary>월별 ' + months.length + '개월 표 보기</summary>'
      + '<div class="tg39-scroll"><table class="tg39-t"><tr><th>월</th><th>진입</th><th>순손익</th><th>수익률</th></tr>' + rows + '</table></div></details>';
    h += '<div class="tg39-meta" style="margin-top:5px;margin-bottom:0">원본 xlsx 누적 행 값 그대로라 월별 합과 다를 수 있어요.</div>';
    return h + '</div>';
  }

  function renderSocial(c) {
    var h = '<div class="tg39-sub" data-card="social">'
      + '<div class="tg39-h"><span>📗 신규 글 vs 교과서 합의·충돌</span><span class="tg39-hint">1장 요약</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    var meta = [];
    if (c.generated) meta.push('생성 ' + esc(c.generated));
    if (isNum(c.textbook_total)) meta.push('교과서 ' + fmtNum(c.textbook_total) + '개 파일 훑음');
    h += '<div class="tg39-meta">' + meta.join(' · ') + '</div>';
    (c.info || []).forEach(function (it) {
      if (!it || !it.v) return;
      if (/^비교에 쓴 키워드/.test(it.k || '')) h += '<div class="tg39-meta"><b>비교 키워드</b> ' + esc(it.v) + '</div>';
      else if (/^참고/.test(it.k || '')) h += '<div class="tg39-meta">' + esc(it.v) + '</div>';
    });
    (c.rows || []).forEach(function (r) {
      var q = r.quote || '';
      h += '<div class="tg39-kw"><div class="tg39-kwtop"><span class="tg39-kwname">' + esc(r.keyword) + '</span>'
        + '<span class="tg39-chip">' + esc(r.tone || '—') + '</span>'
        + '<span class="tg39-chip' + (/확인 필요/.test(r.verdict || '') ? ' warn' : '') + '">' + esc(r.verdict || '—') + '</span>'
        + (isNum(r.textbook_files) ? '<span class="tg39-chip">교과서 ' + fmtNum(r.textbook_files) + '개</span>' : '')
        + '</div><div class="tg39-quote" title="' + esc(q) + '">' + esc(q || '—') + '</div></div>';
    });
    if ((c.principles || []).length) {
      h += '<details class="tg39-det"><summary>교과서 공통 리스크 원칙 ' + c.principles.length + '줄</summary><ul class="tg39-ul">'
        + c.principles.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join('') + '</ul></details>';
    }
    if ((c.conclusion || []).length) {
      h += '<div class="tg39-meta" style="margin-top:5px;margin-bottom:0"><b>한 줄 결론</b> ' + esc(c.conclusion[0]) + '</div>';
    }
    return h + '</div>';
  }

  function renderOpposing(c) {
    var h = '<div class="tg39-sub" data-card="opposing">'
      + '<div class="tg39-h"><span>⚠️ 키워드 반대의견 샘플</span><span class="tg39-hint">위험·경고 문장</span></div>';
    if (!c || !c.ok) return h + '<div class="tg39-miss">' + esc((c && c.error) || '자료 없음') + '</div></div>';
    if (c.generated) h += '<div class="tg39-meta">생성 ' + esc(c.generated) + '</div>';
    function sampleHtml(it) {
      var risk = (it.risk_words || []).map(function (w) { return '<span class="tg39-risk">' + esc(w) + '</span>'; }).join('');
      return '<div class="tg39-sample">' + risk + esc(it.text || '') + '<span class="tg39-src">' + esc(it.source || '') + '</span></div>';
    }
    (c.keywords || []).forEach(function (kw, idx) {
      var opp = Array.isArray(kw.opposing) ? kw.opposing : [];
      h += '<details class="tg39-opp"' + (idx === 0 ? ' open' : '') + '><summary>' + esc(kw.keyword)
        + '<span>원문 ' + fmtNum(kw.total_hits) + '건 · 반대·경고 ' + fmtNum(kw.opposing_hits) + '건</span></summary>';
      if (!opp.length) h += '<div class="tg39-meta" style="margin:4px 0 0">반대·경고 문장이 없어요.</div>';
      opp.slice(0, 2).forEach(function (it) { h += sampleHtml(it); });
      if (opp.length > 2) {
        h += '<details class="tg39-det"><summary>샘플 더 보기 (' + (opp.length - 2) + '건)</summary>'
          + opp.slice(2).map(sampleHtml).join('') + '</details>';
      }
      h += '</details>';
    });
    return h + '</div>';
  }

  function renderCard(cards, key) {
    if (key === 'bareun') return renderBareun(cards.bareun);
    if (key === 'social') return renderSocial(cards.social);
    if (key === 'opposing') return renderOpposing(cards.opposing);
    return renderAwake(cards.awake);
  }

  function tabsHtml(active) {
    var h = '<div class="tg39-tabs" id="tg39-tabs" role="tablist" aria-label="보물창고 카드">';
    TABS.forEach(function (t) {
      var on = t.key === active;
      h += '<button type="button" class="tg39-tab' + (on ? ' on' : '') + '" role="tab" data-tg39-tab="' + t.key + '"'
        + ' aria-selected="' + (on ? 'true' : 'false') + '" aria-controls="tg39-panel">' + esc(t.label) + '</button>';
    });
    return h + '</div>';
  }

  function panelHtml(cards, active) {
    return '<div class="tg39-panel" id="tg39-panel" role="tabpanel">' + renderCard(cards, active) + '</div>';
  }

  function buildHtml(data) {
    var cards = (data && data.cards) || {};
    var active = tabValid(state.tab) ? state.tab : 'awake';
    var upd = [];
    if (data && data.ts) upd.push('기준 ' + data.ts);
    if (data && isNum(data.read_ms)) upd.push('읽기 ' + Number(data.read_ms).toFixed(1) + 'ms');
    return '<div class="tg39-shell" data-ready="1">'
      + '<div class="tg39-head"><div class="tg39-head-l">'
      + '<span class="tg39-title">📚 NAS 보물창고 · 0토큰 실전 카드</span>'
      + '<span class="tg39-badge">NVMe 로컬 · 0토큰</span></div>'
      + '<div class="tg39-head-r"><span class="tg39-upd">' + esc(upd.join(' · ')) + '</span>'
      + '<button type="button" class="tg39-btn" id="tg39-reload">새로고침</button></div></div>'
      + '<div class="tg39-look"><input id="tg39-q" type="text" maxlength="40" placeholder="빠른 조회: 티커·키워드 (예: SOXL, NVDA)" autocomplete="off">'
      + '<button type="button" class="tg39-btn" id="tg39-go">조회</button></div>'
      + '<div id="tg39-look-out" class="tg39-lookout"></div>'
      + tabsHtml(active)
      + panelHtml(cards, active)
      + '<div class="tg39-foot">0토큰 로컬 리포트(텔레그램 39채널 · NAS 03_실전_지식팩)에서 읽은 참고 자료예요. 매매 판단·주문 기능이 아니에요.</div>'
      + '</div>';
  }

  /* ---------------------------------------------------------------- 빠른 조회 결과 */
  function paintLookup(root) {
    if (!root) return;
    var out = null;
    try { out = root.querySelector('#tg39-look-out'); } catch (e) { out = null; }
    if (!out) return;
    var s = lookupState;
    if (s.busy) { out.innerHTML = '<div class="tg39-lookbox"><div class="tg39-msg">조회 중…</div></div>'; return; }
    if (s.err) { out.innerHTML = '<div class="tg39-lookbox"><span class="tg39-down">' + esc(s.err) + '</span></div>'; return; }
    var r = s.res;
    if (!r) { out.innerHTML = ''; return; }
    var h = '<div class="tg39-lookbox">';
    if (r.message) h += '<div class="tg39-msg">' + esc(r.message) + '</div>';
    if (r.ptp_checked) {
      h += '<div><b>PTP(미국 파트너십) 조회 ' + esc(r.ticker) + ':</b> '
        + (r.ptp ? '<span class="tg39-down">목록에 있음</span>' : '<span class="tg39-up">목록에 없음</span>')
        + (isNum(r.ptp_count) ? ' <span class="tg39-sub2">목록 ' + fmtNum(r.ptp_count) + '개 ' + esc(r.ptp_source || '') + '</span>' : '')
        + '</div>';
    } else if (r.ptp_error) {
      h += '<div class="tg39-meta">PTP 조회 실패: ' + esc(r.ptp_error) + '</div>';
    }
    if (r.social) {
      h += '<div class="tg39-meta" style="margin-top:2px">교과서 톤: <b>' + esc(r.social.tone || '—') + '</b> · 판정: ' + esc(r.social.verdict || '—') + '</div>';
    }
    var samples = Array.isArray(r.opposing) ? r.opposing : [];
    if (samples.length) {
      h += '<div style="margin-top:4px">' + samples.map(function (it) {
        var risk = (it.risk_words || []).map(function (w) { return '<span class="tg39-risk">' + esc(w) + '</span>'; }).join('');
        return '<div class="tg39-sample">' + risk + esc(it.text || '') + '<span class="tg39-src">' + esc(it.source || '') + '</span></div>';
      }).join('') + '</div>';
    }
    h += '</div>';
    out.innerHTML = h;
  }

  function runLookup(root) {
    var qEl = null;
    try { qEl = root.querySelector('#tg39-q'); } catch (e) { qEl = null; }
    var q = qEl ? String(qEl.value || '').trim() : '';
    if (!q) {
      lookupState.q = ''; lookupState.res = null; lookupState.busy = false;
      lookupState.err = '티커나 키워드를 넣어 주세요';
      paintLookup(root);
      return;
    }
    lookupState.q = q; lookupState.res = null; lookupState.err = ''; lookupState.busy = true;
    paintLookup(root);
    fetch(LOOKUP + '?q=' + encodeURIComponent(q), { headers: { 'Accept': 'application/json' }, cache: 'no-store' })
      .then(function (r) { return r.json().catch(function () { return null; }).then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        lookupState.busy = false;
        if (!res.ok || !res.body || !res.body.ok) {
          lookupState.err = (res.body && res.body.error) || '조회에 실패했어요';
        } else {
          lookupState.res = res.body;
        }
        var rt = document.getElementById(ROOT_ID);
        if (rt) paintLookup(rt);
      })
      .catch(function (e) {
        lookupState.busy = false;
        lookupState.err = String((e && e.message) || e).slice(0, 100);
        var rt = document.getElementById(ROOT_ID);
        if (rt) paintLookup(rt);
      });
  }

  /* ---------------------------------------------------------------- 그리기 */
  function switchTab(root, key) {
    if (!root || !tabValid(key)) return;
    saveTab(key);
    try {
      var btns = root.querySelectorAll('.tg39-tab');
      for (var i = 0; i < btns.length; i++) {
        var on = btns[i].getAttribute('data-tg39-tab') === key;
        if (on) btns[i].classList.add('on'); else btns[i].classList.remove('on');
        btns[i].setAttribute('aria-selected', on ? 'true' : 'false');
      }
      var panel = root.querySelector('#tg39-panel');
      if (panel && state.data) {
        panel.innerHTML = renderCard((state.data && state.data.cards) || {}, key);
      }
    } catch (e) {}
  }

  function bind(root) {
    var rb = null, go = null, q = null;
    try {
      var tbs = root.querySelectorAll('.tg39-tab');
      for (var ti = 0; ti < tbs.length; ti++) {
        (function (b) {
          b.onclick = function () { switchTab(root, b.getAttribute('data-tg39-tab')); };
        })(tbs[ti]);
      }
    } catch (e) {}
    try { rb = root.querySelector('#tg39-reload'); } catch (e) { rb = null; }
    if (rb) rb.onclick = function () { fetchData(true); };
    try { go = root.querySelector('#tg39-go'); } catch (e) { go = null; }
    if (go) go.onclick = function () { runLookup(root); };
    try { q = root.querySelector('#tg39-q'); } catch (e) { q = null; }
    if (q) {
      if (lookupState.q) q.value = lookupState.q;
      q.onkeydown = function (ev) {
        if (ev && (ev.key === 'Enter' || ev.keyCode === 13)) {
          if (ev.preventDefault) ev.preventDefault();
          runLookup(root);
        }
      };
    }
    paintLookup(root);
  }

  function paint(root) {
    if (!root || !state.data) return;
    try { root.innerHTML = buildHtml(state.data); root.setAttribute('data-ready', '1'); } catch (e) { return; }
    bind(root);
  }

  function paintLoading(root) {
    if (!root) return;
    root.innerHTML = '<div class="tg39-shell"><div class="tg39-head"><div class="tg39-head-l">'
      + '<span class="tg39-title">📚 NAS 보물창고 · 0토큰 실전 카드</span>'
      + '<span class="tg39-badge">NVMe 로컬 · 0토큰</span></div></div>'
      + '<div class="tg39-miss">자료를 불러오는 중이에요…</div></div>';
  }

  function paintError(root, msg) {
    if (!root) return;
    root.innerHTML = '<div class="tg39-shell"><div class="tg39-head"><div class="tg39-head-l">'
      + '<span class="tg39-title">📚 NAS 보물창고 · 0토큰 실전 카드</span></div>'
      + '<div class="tg39-head-r"><button type="button" class="tg39-btn" id="tg39-reload">다시 시도</button></div></div>'
      + '<div class="tg39-miss err">보물창고 카드를 불러오지 못했어요: ' + esc(msg || '알 수 없는 오류') + '</div></div>';
    var rb = null;
    try { rb = root.querySelector('#tg39-reload'); } catch (e) { rb = null; }
    if (rb) rb.onclick = function () { paintLoading(root); fetchData(true); };
  }

  function fetchData(force) {
    if (state.busy) return;
    state.busy = true;
    state.lastTry = Date.now();
    var url = API + (force ? ('?t=' + Date.now()) : '');
    fetch(url, { headers: { 'Accept': 'application/json' }, cache: 'no-store' })
      .then(function (r) { return r.json().catch(function () { return null; }).then(function (j) { return { ok: r.ok, status: r.status, body: j }; }); })
      .then(function (res) {
        state.busy = false;
        var body = res && res.body;
        if (body && body.disabled) {
          state.disabled = true; state.data = null;
          var r1 = document.getElementById(ROOT_ID);
          if (r1 && r1.parentNode) { try { r1.parentNode.removeChild(r1); } catch (e) {} }
          return;
        }
        if (!res.ok || !body || !body.ok) {
          state.err = (body && body.error) || ('HTTP ' + ((res && res.status) || '오류'));
          var r2 = document.getElementById(ROOT_ID);
          if (r2) paintError(r2, state.err);
          return;
        }
        state.data = body; state.err = ''; state.ts = Date.now();
        var r3 = document.getElementById(ROOT_ID);
        if (r3) paint(r3); else ensure();
      })
      .catch(function (e) {
        state.busy = false;
        state.err = String((e && e.message) || e).slice(0, 120);
        var r4 = document.getElementById(ROOT_ID);
        if (r4) paintError(r4, state.err);
      });
  }

  /* ---------------------------------------------------------------- 붙이기 */
  function observeHome(home) {
    if (typeof MutationObserver === 'undefined') return;
    if (state.obsFor === home) return;
    try { if (state.obs) state.obs.disconnect(); } catch (e) {}
    try {
      state.obs = new MutationObserver(function () {
        try {
          if (state.disabled) return;
          var h = document.getElementById('homeOut');
          if (!h) return;
          var r = document.getElementById(ROOT_ID);
          if (r && r.parentNode === h) return;
          ensure();
        } catch (e) {}
      });
      state.obs.observe(home, { childList: true });
      state.obsFor = home;
    } catch (e) {}
  }

  function ensure() {
    try {
      injectStyle();
      if (state.disabled) return;
      var tab = '';
      try { tab = (typeof INV !== 'undefined' && INV && INV.S && INV.S.tab) || ''; } catch (e) { tab = ''; }
      var slim = (typeof document !== 'undefined' && document.documentElement.getAttribute('data-ui-slim') === '1');
      if (slim) {
        var stratAnchor = document.getElementById('stratTreasureAnchor');
        if (!stratAnchor) return;
        var r0 = document.getElementById(ROOT_ID);
        if (r0 && r0.parentNode === stratAnchor) return;
        r0 = document.createElement('div');
        r0.id = ROOT_ID;
        stratAnchor.appendChild(r0);
        if (state.data) paint(r0);
        else { paintLoading(r0); fetchData(false); }
        return;
      }
      if (tab !== 'home') return;
      var home = document.getElementById('homeOut');
      if (!home) return;
      observeHome(home);
      var root = document.getElementById(ROOT_ID);
      if (root && root.parentNode === home) return;
      root = document.createElement('div');
      root.id = ROOT_ID;
      home.appendChild(root);
      if (state.data) {
        paint(root);
        if (!state.busy && Date.now() - state.ts > 120000) fetchData(false);
      } else if (state.err && Date.now() - state.lastTry < 30000) {
        paintError(root, state.err);
      } else {
        paintLoading(root);
        fetchData(false);
      }
    } catch (e) {}
  }

  try {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () { try { ensure(); } catch (e) {} });
    } else {
      ensure();
    }
  } catch (e) {}
  try { setInterval(ensure, 700); } catch (e) {}
  window.InvestTg39 = {
    ensure: ensure,
    reload: function () { fetchData(true); },
    getTab: function () { return state.tab; },
    setTab: function (k) {
      if (!tabValid(k)) return false;
      var root = document.getElementById(ROOT_ID);
      if (root) switchTab(root, k); else saveTab(k);
      return true;
    }
  };
})();

/* ===== 34-chart-lwc.js ===== */
/* ===== 34-chart-lwc.js — TradingView Lightweight Charts v5.4.0 기반 차트 (261221-INV-LWC1) =====
   설계 원칙
   - 라이브러리는 '차트' 탭에 처음 들어올 때만 지연 로드한다(다른 탭 성능 영향 0).
   - 로드 실패·차단·구버전 브라우저는 조용히 기존 캔버스 차트(09-chart.js)로 폴백한다.
     강제 폴백 스위치: window.CHART_TV_V1 = 0
   - 읽기 전용. 주문/매매/전송 경로를 만들지 않는다(조회 API만).
   - 조회 API: /api/charts/daily-series?ticker=..&timeframe=1h|4h|1d|1w|1M
*/
(function () {
  "use strict";
  if (typeof window === "undefined" || !window) return;
  if (window.INV_CHART_LWC && window.INV_CHART_LWC.__v === 1) return; // 중복 주입 방지

  var VENDOR = "/static/vendor/lightweight-charts/5.4.0/lightweight-charts.standalone.production.js";
  var MOUNT_ID = "chartLwc";
  var TF = [["1h", "1시간"], ["4h", "4시간"], ["1d", "일봉"], ["1w", "주봉"], ["1M", "월봉"]];
  var MAXBARS = { "1h": 240, "4h": 240, "1d": 260, "1w": 260, "1M": 69 };

  /* ── 261221-INV-CHART-PRESET: 단일 ChartLayerRegistry ──
     프리셋 3종 배타 전환 + 오브젝트 하드 캡 + 마커 스냅 + Y축 ±15% 클램프.
     window.CHART_PRESET_V1 = 0 이면 이 레지스트리를 끄고 예전 프리셋만 쓴다. */
  var CAPS = { max_price_lines: 8, max_box_primitives: 6, max_markers: 15, y_axis_clamp_pct: 0.15 };
  var LAYER_PRESETS = {
    SWING_TREND: { label: "스윙·장기 추세", allowed_tfs: ["1d", "1w", "1M"],
      layers: ["candles", "volume", "ema_20_60_120", "bb_20", "chabun_sr", "kobong_markers"] },
    ICT_TACTICAL: { label: "단기 ICT 타점", allowed_tfs: ["1h", "4h", "1d"],
      layers: ["candles", "volume", "ict_fvg_fresh", "ict_ob_top3", "ict_sweep_markers", "ict_ote_band", "ict_killzone_intraday_only"] },
    VR_MUMMAE_BAND: { label: "VR·무매 기준선", allowed_tfs: ["1d", "1w"],
      layers: ["candles", "volume", "vr_upper_lower_band", "avg_cost_line", "split_buy_levels", "high_52w_line"] }
  };
  var RP_VISUAL = {
    SWING_TREND: { ma: [20, 60, 120], bb: true, fib: true, note: "이평 20·60·120 + 볼린저 + 분할선(캡 8)" },
    ICT_TACTICAL: { ma: [20], bb: false, fib: false, note: "이평 20 + ICT 스윕 마커(스냅·캡 15)" },
    VR_MUMMAE_BAND: { ma: [20], bb: false, fib: false, note: "이평 20 + 종가 ±15% 밴드" }
  };
  function presetOn() { return window.CHART_PRESET_V1 !== 0; }

  // 주말·휴장일 마커를 실존 봉으로 스냅(이진 탐색) + 정렬 + 최근 15개 캡
  function sanitizeMarkersForLwc(bars, rawMarkers) {
    if (!bars || !bars.length || !rawMarkers || !rawMarkers.length) return [];
    var times = bars.map(function (b) { return b.time; });
    var minT = times[0], maxT = times[times.length - 1];
    var snapped = [];
    for (var i = 0; i < rawMarkers.length; i++) {
      var m = rawMarkers[i];
      if (!m || !m.time || m.time < minT || m.time > maxT) continue;
      var lo = 0, hi = times.length - 1, ans = hi;
      while (lo <= hi) {
        var mid = (lo + hi) >> 1;
        if (times[mid] >= m.time) { ans = mid; hi = mid - 1; } else { lo = mid + 1; }
      }
      var out = {};
      for (var k in m) { if (Object.prototype.hasOwnProperty.call(m, k)) out[k] = m[k]; }
      out.time = times[ans];
      snapped.push(out);
    }
    snapped.sort(function (a, b) { return a.time < b.time ? -1 : a.time > b.time ? 1 : 0; });
    // 같은 봉에 겹친 마커는 하나만 남긴다
    var dedup = [], lastT = "";
    for (var j = 0; j < snapped.length; j++) {
      if (snapped[j].time === lastT) continue;
      dedup.push(snapped[j]); lastT = snapped[j].time;
    }
    return dedup.slice(-CAPS.max_markers);
  }

  function clampRange(bars) {
    var hi = -Infinity, lo = Infinity;
    for (var i = 0; i < bars.length; i++) {
      if (bars[i].high > hi) hi = bars[i].high;
      if (bars[i].low < lo) lo = bars[i].low;
    }
    if (!isFinite(hi) || !isFinite(lo) || hi <= lo) return null;
    var pad = (hi - lo) * CAPS.y_axis_clamp_pct;
    return { min: lo - pad, max: hi + pad };
  }

  /* ── 261221-CHART-TV1: 지지·저항·추세선 오버레이 ──
     daily-series 응답의 overlays(support/resistance/trendlines)를 그대로 그린다.
     window.INV_OVERLAY_V1 = 0 이면 끈다. 레지스트리 프리셋이 chabun_sr 를 빼면 그리지 않는다. */
  function overlayOn() { return window.INV_OVERLAY_V1 !== 0; }
  function srLayerOn(presetName) {
    if (!presetName) return true;
    var pr = LAYER_PRESETS[presetName];
    if (!pr) return true;
    return (pr.layers || []).indexOf("chabun_sr") >= 0;
  }
  function snapTime(bars, iso) {
    var d = String(iso || "").slice(0, 10);
    if (!d || !bars || !bars.length) return "";
    var times = bars.map(function (b) { return b.time; });
    if (d < times[0] || d > times[times.length - 1]) return "";
    var lo = 0, hi = times.length - 1, ans = hi;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (times[mid] >= d) { ans = mid; hi = mid - 1; } else { lo = mid + 1; }
    }
    return times[ans];
  }
  function drawSrOverlays(bars, clamp) {
    if (!overlayOn() || !S.overlays || !S.series || !bars || !bars.length) return;
    var ov = S.overlays;
    var sup = Array.isArray(ov.support) ? ov.support : [];
    var res = Array.isArray(ov.resistance) ? ov.resistance : [];
    var i, pv;
    for (i = 0; i < sup.length; i++) {
      pv = num(sup[i], NaN);
      if (!Number.isFinite(pv) || pv <= 0) continue;
      if (clamp && (pv < clamp.min || pv > clamp.max)) continue;
      if (S.priceLines.length >= CAPS.max_price_lines) break;
      try {
        S.priceLines.push(S.series.createPriceLine({
          price: pv, color: "rgba(34,197,94,.75)", lineWidth: 1, lineStyle: 2,
          axisLabelVisible: true, title: "지지 " + i
        }));
      } catch (e) { /* noop */ }
    }
    for (i = 0; i < res.length; i++) {
      pv = num(res[i], NaN);
      if (!Number.isFinite(pv) || pv <= 0) continue;
      if (clamp && (pv < clamp.min || pv > clamp.max)) continue;
      if (S.priceLines.length >= CAPS.max_price_lines) break;
      try {
        S.priceLines.push(S.series.createPriceLine({
          price: pv, color: "rgba(239,68,68,.75)", lineWidth: 1, lineStyle: 2,
          axisLabelVisible: true, title: "저항 " + i
        }));
      } catch (e) { /* noop */ }
    }
    var trs = Array.isArray(ov.trendlines) ? ov.trendlines : [];
    var LWC = window.LightweightCharts;
    for (i = 0; i < trs.length && i < 2; i++) {
      var tr = trs[i] || {};
      var t1 = snapTime(bars, tr.x1_timestamp), t2 = snapTime(bars, tr.x2_timestamp);
      var y1 = num(tr.y1, NaN), y2 = num(tr.y2, NaN);
      if (!t1 || !t2 || t1 === t2 || !Number.isFinite(y1) || !Number.isFinite(y2)) continue;
      try {
        var ls = S.chart.addSeries(LWC.LineSeries, {
          color: String(tr.type || "").indexOf("하락") >= 0 ? "rgba(234,88,12,.85)" : "rgba(234,179,8,.85)",
          lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
          title: txt(tr.type) || "추세선"
        });
        ls.setData([{ time: t1, value: y1 }, { time: t2, value: y2 }]);
        S.trendSeries.push(ls);
      } catch (e) { /* noop */ }
    }
  }

  // 레지스트리 레벨 타임프레임 정합성: 일봉 이상이면 장중 전용 킬존 레이어 제거
  function activeLayers(presetName, tf) {
    var pr = LAYER_PRESETS[presetName];
    if (!pr) return [];
    var intraday = (tf === "1h" || tf === "4h");
    return pr.layers.filter(function (l) {
      if (l === "ict_killzone_intraday_only") return intraday;
      return true;
    });
  }

  // 프리셋 3종 — 무엇을 그리는지 화면에 그대로 적는다(이름만 보고 추측하지 않게).
  var PRESETS = {
    basic: { label: "기본", ma: [5, 20], bb: false, vol: true, fib: false, note: "이평 5·20 + 거래량" },
    trend: { label: "추세", ma: [20, 60, 200], bb: true, vol: true, fib: false, note: "이평 20·60·200 + 볼린저" },
    swing: { label: "스윙", ma: [5, 20], bb: false, vol: true, fib: true, note: "이평 5·20 + 피보나치" }
  };

  var S = {
    libState: "idle",     // idle | loading | ready | failed
    chart: null,
    series: null,
    volSeries: null,
    maSeries: {},
    bbUpper: null,
    bbLower: null,
    priceLines: [],
    trendSeries: [],
    bars: [],
    ticker: "",
    timeframe: "1d",
    preset: "basic",
    theme: "dark",
    themeSig: "",
    err: "",
    token: 0,             // 늦게 도착한 응답이 최신 화면을 덮지 않게 하는 세대 번호
    mountTries: 0,
    retryTimer: null,     // 261221-MD0049B 교훈: 재시도 사슬은 하나만
    mo: null,
    drawing: { mode: "", points: [] },
    rpreset: "",          // ChartLayerRegistry 프리셋 (SWING_TREND | ICT_TACTICAL | VR_MUMMAE_BAND)
    replayDate: "",       // ?replay_date=YYYY-MM-DD 이면 그 날짜까지만 그린다
    markers: [],
    overlays: null,       // 261221-CHART-TV1: daily-series overlays(support/resistance/trendlines)
    cobongOn: false,      // 261222-INVEST-001: 코봉 10.5V·VW-MACD·VPVR 오버레이 (기본 OFF)
    cobongInfo: null,
    ugaOn: false,         // 261222-INVEST-013: UGA FINAL v6 피보나치 피벗·STATE 엔진 마커 (기본 OFF)
    ugaInfo: null,
    evidenceOpen: false,  // 261222-86: ctx_compress FTS5 근거 서랍
    evidenceQuery: ""
  };

  function $(id) { try { return document.getElementById(id); } catch (e) { return null; } }
  function num(v, d) { var _d = (d === undefined ? 0 : d); if (typeof v === "number") return Number.isFinite(v) ? v : _d; if (typeof v === "string") { var _s = v.replace(/,/g, "").trim(); if (/^[+-]?(\d+(\.\d+)?|\.\d+)$/.test(_s)) return Number(_s); } return _d; } /* 261221-1941C 참값·16진·지수 차트숫자 둔갑 방지, 투자판단 아님 */
  function txt(v) {
    if (v === null || v === undefined) return "";
    var t = typeof v;
    if (t === "string") return v;
    if (t === "number") return Number.isFinite(v) ? String(v) : "";
    if (t === "boolean") return v ? "예" : "아니오";
    return "";
  }
  function esc(s) {
    return String(s === null || s === undefined ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fetchJSON(url) {
    if (typeof window.fetchJSON === "function") return window.fetchJSON(url);
    return fetch(url, { credentials: "same-origin" }).then(function (r) { return r.json(); });
  }
  function parseDeepLink() {
    try {
      var q = new URLSearchParams(window.location.search || "");
      var sym = q.get("sym"), pre = q.get("preset"), rd = q.get("replay_date");
      if (sym) {
        S.ticker = String(sym).toUpperCase();
        try { if (typeof INV !== "undefined" && INV && INV.S) INV.S.chartTicker = S.ticker; } catch (e) {}
      }
      if (pre) {
        if (LAYER_PRESETS[pre]) { S.rpreset = pre; }
        else if (PRESETS[pre]) { S.preset = pre; S.rpreset = ""; }
      }
      if (rd && /^\d{4}-\d{2}-\d{2}$/.test(rd)) S.replayDate = rd;
    } catch (e) { /* noop */ }
  }

  function effectivePreset() {
    if (presetOn() && S.rpreset && RP_VISUAL[S.rpreset]) {
      var v = RP_VISUAL[S.rpreset], lp = LAYER_PRESETS[S.rpreset];
      return { label: lp.label, ma: v.ma, bb: v.bb, vol: true, fib: v.fib, note: v.note };
    }
    return PRESETS[S.preset] || PRESETS.basic;
  }

  function currentTicker() {
    try {
      if (typeof INV !== "undefined" && INV && INV.S && typeof INV.S.chartTicker === "string" && INV.S.chartTicker) return INV.S.chartTicker;
    } catch (e) { /* noop */ }
    return S.ticker || "NVDA";
  }
  function themeName() {
    var r = document.documentElement;
    if (r) {
      var pt = r.getAttribute("data-pt");
      if (pt === "warm-ivory") return "light";
      if (pt === "dark") return "dark";
      var tv2 = r.getAttribute("data-theme-v2");
      if (tv2 === "warm-ivory" || tv2 === "sepia" || tv2 === "ivory" || tv2 === "white") return "light";
      if (tv2 === "dark") return "dark";
      var dt = r.getAttribute("data-theme");
      if (dt === "light") return "light";
      if (dt === "dark") return "dark";
      var dtm = r.getAttribute("data-dt-mode");
      if (dtm === "light") return "light";
      if (dtm === "dark") return "dark";
    }
    var b = document.body;
    if (!b || !b.classList) return "dark";
    if (b.getAttribute("data-theme") === "light" || b.classList.contains("theme-toss") || b.classList.contains("theme-light") || b.classList.contains("light")) return "light";
    return "dark";
  }
  function themeSig() {
    var r = document.documentElement;
    var b = document.body;
    return [
      themeName(),
      r ? (r.getAttribute("data-pt") || "") : "",
      r ? (r.getAttribute("data-theme-v2") || "") : "",
      r ? (r.getAttribute("data-theme") || "") : "",
      r ? (r.getAttribute("data-dt") || "") : "",
      r ? (r.getAttribute("data-dt-mode") || "") : "",
      b ? (b.className || "") : ""
    ].join("|");
  }
  function readCssVar(names, fallback) {
    try {
      var rs = getComputedStyle(document.documentElement);
      var bs = document.body ? getComputedStyle(document.body) : null;
      for (var i = 0; i < names.length; i++) {
        var v = rs ? rs.getPropertyValue(names[i]).trim() : "";
        if (!v && bs) v = bs.getPropertyValue(names[i]).trim();
        if (v) return v;
      }
    } catch (e) { /* noop */ }
    return fallback;
  }
  function themeColors() {
    var light = S.theme === "light";
    return {
      text: readCssVar(["--pt-ink2", "--dv2-ink2", "--dim", "--muted", "--tx"], light ? "#3b4a63" : "#93a4bf"),
      line: readCssVar(["--pt-line", "--dv2-line", "--line", "--border"], light ? "rgba(148,163,184,.45)" : "rgba(36,49,73,.85)"),
      up: readCssVar(["--pt-up", "--dv2-up", "--buy", "--up"], light ? "#0f9d58" : "#22c55e"),
      down: readCssVar(["--pt-down", "--dv2-down", "--sell", "--down"], light ? "#d93025" : "#ef4444"),
      bg: readCssVar(["--pt-bg", "--dv2-bg", "--bg"], light ? "#ffffff" : "transparent")
    };
  }

  /* ---------- 라이브러리 지연 로드 ---------- */
  function loadLib() {
    if (S.libState === "ready") return Promise.resolve(true);
    if (S.libState === "loading") return S.pending || Promise.resolve(false);
    if (window.LightweightCharts) { S.libState = "ready"; return Promise.resolve(true); }
    S.libState = "loading";
    S.pending = new Promise(function (resolve) {
      var sc = document.createElement("script");
      sc.src = VENDOR;
      sc.async = true;
      sc.onload = function () {
        S.libState = window.LightweightCharts ? "ready" : "failed";
        resolve(S.libState === "ready");
      };
      sc.onerror = function () { S.libState = "failed"; resolve(false); };
      document.head.appendChild(sc);
    });
    return S.pending;
  }

  /* ---------- 마운트 감시 (탭이 그려질 때 한 번만) ---------- */
  function ensureMount() {
    var host = $(MOUNT_ID);
    if (!host) return false;
    if (host.getAttribute("data-lwc-bound") === "1") return true;
    host.setAttribute("data-lwc-bound", "1");
    start(host);
    return true;
  }
  function scheduleMount() {
    if (S.retryTimer) { clearTimeout(S.retryTimer); S.retryTimer = null; }
    if (ensureMount()) return;
    if (S.mountTries++ > 40) return;          // 약 20초 뒤 포기(기존 캔버스 차트가 그대로 보인다)
    S.retryTimer = setTimeout(scheduleMount, 500);
  }

  /* ---------- 데이터 ---------- */
  function load() {
    var tk = currentTicker();
    var tf = S.timeframe;
    var gen = ++S.token;
    S.err = "";
    var url = "/api/charts/daily-series?ticker=" + encodeURIComponent(tk) + "&timeframe=" + encodeURIComponent(tf);
    return fetchJSON(url).then(function (d) {
      if (gen !== S.token) return;             // 더 새 요청이 있으면 버린다
      var raw = (d && Array.isArray(d.bars)) ? d.bars : [];
      var bars = [];
      for (var i = 0; i < raw.length; i++) {
        var b = raw[i];
        if (!b || typeof b !== "object") continue;
        var c = num(b.close, NaN);
        if (!Number.isFinite(c) || c <= 0) continue;
        var t = String(b.date || b.timestamp || "");
        if (!t) continue;
        bars.push({
          time: t.slice(0, 10) === t ? t : t.slice(0, 10),
          open: num(b.open, c), high: num(b.high, c), low: num(b.low, c), close: c,
          volume: num(b.volume, 0),
          ma5: b.ma5, ma20: b.ma20, ma40: b.ma40, ma200: b.ma200,
          bb_upper: b.bb_upper, bb_lower: b.bb_lower
        });
      }
      bars.sort(function (a, b) { return a.time < b.time ? -1 : a.time > b.time ? 1 : 0; });
      if (S.replayDate) bars = bars.filter(function (b) { return b.time <= S.replayDate; });
      var lim = MAXBARS[tf] || 260;
      if (bars.length > lim) bars = bars.slice(-lim);
      S.bars = bars;
      S.overlays = (d && d.overlays && typeof d.overlays === "object") ? d.overlays : null;
      S.ticker = tk;
      if (!bars.length) {
        var e = (d && (txt(d.error) || txt(d.detail))) || "이 기간의 봉을 못 불러왔어요";
        S.err = e;
      }
      paint();
    }).catch(function () {
      if (gen !== S.token) return;
      S.bars = [];
      S.err = "차트 자료를 못 불러왔어요";
      paint();
    });
  }

  /* ---------- 그리기 ---------- */
  function clearOverlays() {
    var i;
    if (S.series) {
      for (i = 0; i < S.priceLines.length; i++) {
        try { S.series.removePriceLine(S.priceLines[i]); } catch (e) { /* noop */ }
      }
    }
    S.priceLines = [];
    var keys = Object.keys(S.maSeries);
    for (i = 0; i < keys.length; i++) {
      try { S.chart.removeSeries(S.maSeries[keys[i]]); } catch (e) { /* noop */ }
    }
    S.maSeries = {};
    if (S.bbUpper) { try { S.chart.removeSeries(S.bbUpper); } catch (e) { /* noop */ } S.bbUpper = null; }
    if (S.bbLower) { try { S.chart.removeSeries(S.bbLower); } catch (e) { /* noop */ } S.bbLower = null; }
    for (i = 0; i < S.trendSeries.length; i++) {
      try { S.chart.removeSeries(S.trendSeries[i]); } catch (e) { /* noop */ }
    }
    S.trendSeries = [];
  }

  function maSeriesData(bars, period) {
    var out = [];
    for (var i = 0; i < bars.length; i++) {
      var key = "ma" + period;
      var v = bars[i][key];
      if (v === null || v === undefined) {
        if (i + 1 >= period) {
          var sum = 0, ok = true;
          for (var j = i - period + 1; j <= i; j++) {
            var c = bars[j] && bars[j].close;
            if (!Number.isFinite(c)) { ok = false; break; }
            sum += c;
          }
          if (ok) v = sum / period;
        }
      }
      var n = num(v, NaN);
      if (Number.isFinite(n) && n > 0) out.push({ time: bars[i].time, value: n });
    }
    return out;
  }

  function paint() {
    if (!S.chart) return;
    var col = themeColors();
    clearOverlays();
    if (S.volSeries) { try { S.chart.removeSeries(S.volSeries); } catch (e) { /* noop */ } S.volSeries = null; }
    if (S.series) { try { S.chart.removeSeries(S.series); } catch (e) { /* noop */ } S.series = null; }

    S.chart.applyOptions({
      layout: { background: { color: col.bg }, textColor: col.text },
      grid: { vertLines: { color: col.line }, horzLines: { color: col.line } },
      rightPriceScale: { borderColor: col.line },
      timeScale: { borderColor: col.line }
    });

    var bars = S.bars;
    if (!bars.length) { paintMeta(); return; }
    var LWC = window.LightweightCharts;
    var p = effectivePreset();
    var clamp = clampRange(bars);

    S.series = S.chart.addSeries(LWC.CandlestickSeries, {
      upColor: col.up, downColor: col.down,
      borderUpColor: col.up, borderDownColor: col.down,
      wickUpColor: col.up, wickDownColor: col.down,
      autoscaleInfoProvider: function (original) {
        if (!clamp) return original();
        return { priceRange: { minValue: clamp.min, maxValue: clamp.max } };
      }
    });
    S.series.setData(bars.map(function (b) {
      return { time: b.time, open: b.open, high: b.high, low: b.low, close: b.close };
    }));

    if (p.vol) {
      S.volSeries = S.chart.addSeries(LWC.HistogramSeries, {
        priceFormat: { type: "volume" },
        priceScaleId: "vol",
        lastValueVisible: false,
        priceLineVisible: false
      });
      S.chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      S.volSeries.setData(bars.map(function (b) {
        return {
          time: b.time,
          value: b.volume,
          color: b.close >= b.open ? "rgba(34,197,94,.42)" : "rgba(239,68,68,.42)"
        };
      }));
    }

    p.ma.forEach(function (period, idx) {
      var s = S.chart.addSeries(LWC.LineSeries, {
        color: ["#7dd3fc", "#fbbf24", "#a78bfa", "#f472b6"][idx % 4],
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
        title: "MA" + period
      });
      s.setData(maSeriesData(bars, period));
      S.maSeries["ma" + period] = s;
    });

    if (p.bb) {
      var up = [], lo = [];
      bars.forEach(function (b) {
        var u = num(b.bb_upper, NaN), l = num(b.bb_lower, NaN);
        if (Number.isFinite(u) && u > 0) up.push({ time: b.time, value: u });
        if (Number.isFinite(l) && l > 0) lo.push({ time: b.time, value: l });
      });
      if (up.length) {
        S.bbUpper = S.chart.addSeries(LWC.LineSeries, { color: "rgba(125,211,252,.55)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "BB상단" });
        S.bbUpper.setData(up);
      }
      if (lo.length) {
        S.bbLower = S.chart.addSeries(LWC.LineSeries, { color: "rgba(125,211,252,.55)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "BB하단" });
        S.bbLower.setData(lo);
      }
    }

    if (p.fib) {
      var his = [], los = [];
      bars.forEach(function (b) {
        if (Number.isFinite(b.high) && b.high > 0) his.push(b.high);
        if (Number.isFinite(b.low) && b.low > 0) los.push(b.low);
      });
      if (his.length && los.length) {
        var hi = Math.max.apply(null, his), lo2 = Math.min.apply(null, los);
        var span = (hi - lo2) || 1;
        [0, 23.6, 38.2, 50, 61.8, 78.6, 100].forEach(function (pct) {
          if (S.priceLines.length >= CAPS.max_price_lines) return;
          var price = hi - span * pct / 100;
          if (clamp && (price < clamp.min || price > clamp.max)) return;
          try {
            S.priceLines.push(S.series.createPriceLine({
              price: price,
              color: (pct === 0 || pct === 100) ? "rgba(147,164,191,.55)" : "rgba(56,189,248,.45)",
              lineWidth: 1,
              lineStyle: 2,
              axisLabelVisible: true,
              title: pct + "%"
            }));
          } catch (e) { /* noop */ }
        });
      }
    }

    // 사용자가 그린 수평선
    S.drawing.lines = S.drawing.lines || [];
    S.drawing.lines.forEach(function (price) {
      if (S.priceLines.length >= CAPS.max_price_lines) return;
      try {
        S.priceLines.push(S.series.createPriceLine({
          price: price, color: "#f59e0b", lineWidth: 2, lineStyle: 0,
          axisLabelVisible: true, title: "그은 선"
        }));
      } catch (e) { /* noop */ }
    });

    // 사용자가 그린 2점 추세선 (별도 라인 시리즈로 두 점만 이어 긋는다)
    (S.drawing.trends || []).forEach(function (seg) {
      var ls = S.chart.addSeries(LWC.LineSeries, {
        color: "#f59e0b", lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false
      });
      ls.setData([{ time: seg[0].time, value: seg[0].value }, { time: seg[1].time, value: seg[1].value }]);
      S.trendSeries.push(ls);
    });

    // 261221-CHART-TV1: 지지·저항·추세선 (daily-series overlays)
    drawSrOverlays(bars, clamp);

    // 261222-INVEST-001: 코봉 10.5V + ZL-VW-MACD+DB + VPVR B/C구간 (기본 OFF 토글)
    S.cobongInfo = null;
    var cobongMarkers = [];
    if (S.cobongOn && window.CobongChannel && bars.length >= 20) {
      try {
        var CC = window.CobongChannel;
        var closes = bars.map(function (b) { return b.close; });
        var lr = CC.linregSeries(closes, 100, 2);
        if (lr && lr.startIdx < lr.endIdx) {
          var tStart = bars[lr.startIdx].time, tEnd = bars[lr.endIdx].time;
          if (tStart !== tEnd) {
            [
              { y1: lr.upperStart, y2: lr.upperEnd, color: "rgba(239,68,68,.75)", title: "코봉 상단(+2σ)" },
              { y1: lr.midStart, y2: lr.midEnd, color: "rgba(148,163,184,.7)", title: "코봉 중심" },
              { y1: lr.lowerStart, y2: lr.lowerEnd, color: "rgba(34,197,94,.75)", title: "코봉 하단(-2σ)" }
            ].forEach(function (seg) {
              var ls = S.chart.addSeries(LWC.LineSeries, {
                color: seg.color, lineWidth: 1, lineStyle: 2,
                priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
                title: seg.title
              });
              ls.setData([{ time: tStart, value: seg.y1 }, { time: tEnd, value: seg.y2 }]);
              S.trendSeries.push(ls);
            });
          }
        }
        var hmaArr = CC.hma(closes, 55), hmaData = [], hmaTrend = "중립";
        for (var hi = 0; hi < bars.length; hi++) {
          if (hmaArr[hi] !== null && Number.isFinite(hmaArr[hi])) hmaData.push({ time: bars[hi].time, value: hmaArr[hi] });
        }
        if (hmaData.length >= 2) {
          var hLast = hmaData[hmaData.length - 1].value, hPrev = hmaData[hmaData.length - 2].value;
          hmaTrend = hLast > hPrev ? "상승" : hLast < hPrev ? "하락" : "횡보";
          var hmaS = S.chart.addSeries(LWC.LineSeries, {
            color: hLast >= hPrev ? "rgba(56,189,248,.9)" : "rgba(244,114,182,.9)",
            lineWidth: 2, priceLineVisible: false, lastValueVisible: false, title: "HMA 55"
          });
          hmaS.setData(hmaData);
          S.trendSeries.push(hmaS);
        }
        var vpvr = CC.vpvrProfile(bars, 24);
        if (vpvr) {
          [
            { p: vpvr.poc, col: "rgba(250,204,21,.8)", title: "VPVR POC" },
            { p: vpvr.vah, col: "rgba(248,113,113,.55)", title: "VAH" },
            { p: vpvr.val, col: "rgba(74,222,128,.55)", title: "VAL" }
          ].forEach(function (lv) {
            if (S.priceLines.length >= CAPS.max_price_lines) return;
            if (clamp && (lv.p < clamp.min || lv.p > clamp.max)) return;
            try {
              S.priceLines.push(S.series.createPriceLine({
                price: lv.p, color: lv.col, lineWidth: 1, lineStyle: 1,
                axisLabelVisible: true, title: lv.title
              }));
            } catch (e) { /* noop */ }
          });
        }
        var rsiArr = CC.rsi(closes, 12), lastRsi = rsiArr[rsiArr.length - 1];
        var vwm = CC.vwMacdState(bars, 12, 26, 10, 50, 2.5, 14, 0.05);
        var divs = CC.pivotDivergence(closes, rsiArr, 4, 3);
        (vwm.flips || []).slice(-6).forEach(function (f) {
          if (bars[f.index]) cobongMarkers.push({
            time: bars[f.index].time,
            position: f.state === "BULL" ? "belowBar" : "aboveBar",
            color: f.state === "BULL" ? "#22c55e" : "#ef4444",
            shape: f.state === "BULL" ? "arrowUp" : "arrowDown",
            text: f.state
          });
        });
        (divs || []).slice(-4).forEach(function (dv) {
          if (bars[dv.index]) cobongMarkers.push({
            time: bars[dv.index].time,
            position: dv.kind === "bullish" ? "belowBar" : "aboveBar",
            color: dv.kind === "bullish" ? "#38bdf8" : "#f59e0b",
            shape: dv.kind === "bullish" ? "circle" : "square",
            text: dv.kind === "bullish" ? "상승괴리" : "하락괴리"
          });
        });
        var lastClose = closes[closes.length - 1];
        S.cobongInfo = {
          rsi: Number.isFinite(lastRsi) ? lastRsi : null,
          macdState: vwm.state || "중립",
          hmaTrend: hmaTrend,
          zone: CC.bcZone(lastClose, lr, vpvr),
          poc: vpvr ? vpvr.poc : null
        };
      } catch (e) { /* noop */ }
    }

    // 261222-INVEST-013: UGA FINAL v6 (피보나치 피벗·Structure·STATE 엔진, READ_ONLY 기본 OFF)
    S.ugaInfo = null;
    var ugaMarkers = [];
    if (S.ugaOn && window.UGA_V6 && window.UGA_V6.enabled && window.UGA_V6.enabled() && bars.length >= 35) {
      try {
        var ug = window.UGA_V6.analyze(bars);
        if (ug && ug.ok) {
          S.ugaInfo = ug;
          ugaMarkers = window.UGA_V6.toMarkers(ug, 12);
        }
      } catch (e) { /* noop */ }
    }

    // VR·무매 기준선: 종가 ±15% 밴드 (자료가 없을 때의 기준선 자리)
    if (presetOn() && S.rpreset === "VR_MUMMAE_BAND") {
      var lastC = bars[bars.length - 1].close;
      [[1.15, "VR상단 +15%"], [0.85, "VR하단 -15%"]].forEach(function (pair) {
        if (S.priceLines.length >= CAPS.max_price_lines) return;
        var pv = lastC * pair[0];
        if (clamp && (pv < clamp.min || pv > clamp.max)) return;
        try {
          S.priceLines.push(S.series.createPriceLine({
            price: pv, color: "rgba(244,114,182,.6)", lineWidth: 1, lineStyle: 2,
            axisLabelVisible: true, title: pair[1]
          }));
        } catch (e) { /* noop */ }
      });
    }

    // 마커: 35-ict-lab 등이 window.INV_ICT_MARKERS 에 넣어 두면 스냅·캡해서 그린다 (+ 코봉 마커)
    try {
      var rawM = (window.INV_ICT_MARKERS && window.INV_ICT_MARKERS.length) ? window.INV_ICT_MARKERS : S.markers;
      var mergedM = (presetOn() && rawM && rawM.length ? rawM : []).concat(cobongMarkers).concat(ugaMarkers);
      if (mergedM.length && typeof LWC.createSeriesMarkers === "function") {
        var safe = sanitizeMarkersForLwc(bars, mergedM);
        if (safe.length) LWC.createSeriesMarkers(S.series, safe);
      }
    } catch (e) { /* noop */ }

    S.chart.timeScale().fitContent();
    paintMeta();
    paintLegend();
  }

  function paintMeta() {
    var box = $("chartLwcMeta");
    if (!box) return;
    var bars = S.bars;
    if (S.err && !bars.length) {
      box.innerHTML = '<div class="empty">' + esc(S.err) + '</div><div class="note">위의 기본 차트를 그대로 쓸 수 있어요.</div>';
      return;
    }
    if (!bars.length) { box.innerHTML = '<div class="empty">봉이 없어요.</div>'; return; }
    var last = bars[bars.length - 1];
    var his = [], los = [];
    bars.forEach(function (b) { if (b.high > 0) his.push(b.high); if (b.low > 0) los.push(b.low); });
    var hi = his.length ? Math.max.apply(null, his) : last.close;
    var lo = los.length ? Math.min.apply(null, los) : last.close;
    var pct = hi > 0 ? ((last.close - hi) / hi) * 100 : 0;
    box.innerHTML =
      '<div class="note" style="margin:0 0 6px">' +
      esc(S.ticker) + ' · ' + esc(barLabel()) + ' ' + bars.length + '봉 · 마지막 ' + esc(last.time) +
      ' · 종가 ' + fmt(last.close) +
      ' · 구간 고점 대비 <b>' + pct.toFixed(1) + '%</b>' +
      ' · 구간 ' + fmt(hi) + ' / ' + fmt(lo) +
      '</div>';
  }

  function barLabel() {
    for (var i = 0; i < TF.length; i++) if (TF[i][0] === S.timeframe) return TF[i][1];
    return S.timeframe;
  }
  function fmt(v) {
    var n = num(v, NaN);
    if (!Number.isFinite(n)) return "—";
    return Math.abs(n) >= 1000 ? Math.round(n).toLocaleString("ko-KR") : n.toFixed(2);
  }

  function paintLegend() {
    var box = $("chartLwcLegend");
    if (!box) return;
    var p = effectivePreset();
    var cb = "";
    if (S.cobongOn && S.cobongInfo) {
      var ci = S.cobongInfo;
      var rsiTxt = ci.rsi !== null ? (ci.rsi.toFixed(1) + (ci.rsi >= 70 ? "(과매수)" : ci.rsi <= 30 ? "(과매도)" : "")) : "—";
      cb = '<div class="note" style="margin:3px 0 0">코봉 10.5V: HMA55 <b>' + esc(ci.hmaTrend) +
        '</b> · VW-MACD <b>' + esc(ci.macdState) + '</b> · RSI12 <b>' + esc(rsiTxt) +
        '</b> · <b>' + esc(ci.zone) + '</b>' +
        (ci.poc !== null ? ' · POC ' + fmt(ci.poc) : '') + '</div>';
    }
    var ugTxt = "";
    if (S.ugaOn && S.ugaInfo && window.UGA_V6 && window.UGA_V6.summary) {
      ugTxt = '<div class="note" style="margin:3px 0 0">' + esc(window.UGA_V6.summary(S.ugaInfo)) +
        ' · <span class="hint">읽기 전용 계산</span></div>';
    }
    box.innerHTML = '<span class="note">지금 그린 것: <b>' + esc(p.label) + '</b> — ' + esc(p.note) +
      (S.drawing.lines && S.drawing.lines.length ? ' · 수평선 ' + S.drawing.lines.length + '개' : '') +
      (S.drawing.trends && S.drawing.trends.length ? ' · 추세선 ' + S.drawing.trends.length + '개' : '') +
      '</span>' + cb + ugTxt;
  }

  /* ---------- 컨트롤 ---------- */
  function setTimeframe(tf) {
    if (!tf) return;
    S.timeframe = tf;
    syncButtons();
    load();
  }
  function setPreset(name) {
    if (!PRESETS[name]) return;
    S.preset = name;
    S.rpreset = "";
    syncButtons();
    paint();
  }
  function setRegistryPreset(name) {
    if (!LAYER_PRESETS[name]) return;
    S.rpreset = name;
    var allow = LAYER_PRESETS[name].allowed_tfs || [];
    if (allow.length && allow.indexOf(S.timeframe) < 0) {
      S.timeframe = allow[0];
      syncButtons();
      load();
      return;
    }
    syncButtons();
    paint();
  }
  function syncButtons() {
    var host = $(MOUNT_ID);
    if (!host) return;
    var tfBtns = host.querySelectorAll("[data-lwc-tf]");
    for (var i = 0; i < tfBtns.length; i++) {
      tfBtns[i].className = "btn sm" + (tfBtns[i].getAttribute("data-lwc-tf") === S.timeframe ? "" : " ghost");
    }
    var pBtns = host.querySelectorAll("[data-lwc-preset]");
    for (var j = 0; j < pBtns.length; j++) {
      pBtns[j].className = "btn sm" + (pBtns[j].getAttribute("data-lwc-preset") === S.preset ? "" : " ghost");
    }
    var rBtns = host.querySelectorAll("[data-lwc-rpreset]");
    for (var r = 0; r < rBtns.length; r++) {
      rBtns[r].className = "btn sm" + (rBtns[r].getAttribute("data-lwc-rpreset") === S.rpreset ? "" : " ghost");
    }
    var dBtn = host.querySelector("[data-lwc-draw]");
    if (dBtn) dBtn.className = "btn sm" + (S.drawing.mode ? "" : " ghost");
    if (dBtn) dBtn.textContent = S.drawing.mode === "line" ? "수평선: 찍어 주세요" : (S.drawing.mode === "trend" ? "추세선: 두 점" : "그리기");
    var cBtn = host.querySelector("[data-lwc-cobong]");
    if (cBtn) cBtn.className = "btn sm" + (S.cobongOn ? "" : " ghost");
    var uBtn = host.querySelector("[data-lwc-uga]");
    if (uBtn) uBtn.className = "btn sm" + (S.ugaOn ? "" : " ghost");
    var eBtn = host.querySelector("[data-lwc-evidence]");
    if (eBtn) eBtn.className = "btn sm" + (S.evidenceOpen ? "" : " ghost");
  }

  function closeEvidence() {
    S.evidenceOpen = false;
    var box = $("chartLwcEvidence");
    if (box) box.style.display = "none";
    syncButtons();
  }

  function openEvidence(ticker, eventText) {
    if (window.INV_CTX_DRAWER_V1 === 0) return;
    var box = $("chartLwcEvidence");
    if (!box) return;
    var tk = String(ticker || S.ticker || currentTicker() || "").trim();
    var ev = String(eventText || "").trim();
    var qLabel = [tk, ev].filter(Boolean).join(" · ") || "전체";
    S.evidenceOpen = true;
    S.evidenceQuery = qLabel;
    syncButtons();
    box.style.display = "block";
    box.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px">' +
      '<strong style="font-size:13px">FTS5 근거 서랍 · ' + esc(qLabel) + '</strong>' +
      '<button type="button" class="btn sm ghost" data-lwc-ev-close="1" style="padding:2px 8px">닫기</button>' +
      '</div>' +
      '<div class="note">근거를 찾고 있어요…</div>';
    var url = "/api/investment/ctx-evidence?ticker=" + encodeURIComponent(tk) +
      (ev ? "&event=" + encodeURIComponent(ev) : "") + "&limit=5";
    fetchJSON(url).then(function (res) {
      if (!S.evidenceOpen) return;
      var items = (res && Array.isArray(res.items)) ? res.items : [];
      var hdr =
        '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px">' +
        '<strong style="font-size:13px">FTS5 근거 서랍 · ' + esc(qLabel) + '</strong>' +
        '<button type="button" class="btn sm ghost" data-lwc-ev-close="1" style="padding:2px 8px">닫기</button>' +
        '</div>';
      if (!items.length) {
        var msg = (res && (res.note || res.error)) ? (res.note || res.error) : "해당 종목·이벤트로 색인된 FTS5 근거가 아직 없어요.";
        box.innerHTML = hdr + '<div class="note">' + esc(msg) + '</div>';
        return;
      }
      box.innerHTML = hdr + items.map(function (it) {
        var src = String(it.source || "").split("/").slice(-2).join("/");
        var ln = it.line_no ? (":" + it.line_no) : "";
        return '<div style="padding:6px 0;border-top:1px solid var(--pt-line,var(--line));font-size:12.5px;line-height:1.45">' +
          '<div class="note" style="margin:0 0 2px;font-weight:600">' + esc(src + ln) + '</div>' +
          '<div style="white-space:pre-wrap;word-break:break-word">' + esc(it.snippet || it.raw || "") + '</div>' +
          '</div>';
      }).join("");
    }).catch(function () {
      if (!S.evidenceOpen) return;
      var box2 = $("chartLwcEvidence");
      if (box2) box2.innerHTML = '<div class="note">근거 서랍 조회 중 오류가 났어요.</div>';
    });
  }

  function buildUI(host) {
    host.innerHTML =
      '<div class="row" style="margin:0 0 6px;flex-wrap:wrap;gap:6px">' +
      TF.map(function (t) { return '<button type="button" class="btn sm ghost" data-lwc-tf="' + t[0] + '">' + t[1] + '</button>'; }).join("") +
      '</div>' +
      (presetOn() ? '<div class="row" style="margin:0 0 6px;flex-wrap:wrap;gap:6px" aria-label="차트 프리셋">' +
        Object.keys(LAYER_PRESETS).map(function (k) {
          return '<button type="button" class="btn sm ghost" data-lwc-rpreset="' + k + '">' + esc(LAYER_PRESETS[k].label) + '</button>';
        }).join("") + '</div>' : "") +
      '<div class="row" style="margin:0 0 6px;flex-wrap:wrap;gap:6px">' +
      Object.keys(PRESETS).map(function (k) {
        return '<button type="button" class="btn sm ghost" data-lwc-preset="' + k + '">' + esc(PRESETS[k].label) + '</button>';
      }).join("") +
      '<button type="button" class="btn sm ghost" data-lwc-cobong="1">코봉 10.5V</button>' +
      '<button type="button" class="btn sm ghost" data-lwc-uga="1">UGA v6</button>' +
      '<button type="button" class="btn sm ghost" data-lwc-draw="1">그리기</button>' +
      '<button type="button" class="btn sm ghost" data-lwc-clear="1">지우기</button>' +
      (window.INV_CTX_DRAWER_V1 === 0 ? "" : '<button type="button" class="btn sm ghost" data-lwc-evidence="1">근거 서랍</button>') +
      '</div>' +
      '<div id="chartLwcLegend" style="margin:0 0 4px"></div>' +
      '<div id="chartLwcBox" style="width:100%;height:300px"></div>' +
      '<div id="chartLwcMeta" style="margin-top:6px"><div class="empty">불러오는 중이에요…</div></div>' +
      '<div id="chartLwcEvidence" style="display:none;margin-top:8px;padding:10px 12px;border:1px solid var(--pt-line,var(--line));border-radius:var(--pt-radius-sm,10px);background:var(--pt-card2,var(--card))"></div>' +
      '<div class="note" style="margin-top:4px">TradingView Lightweight Charts v5.4.0 (Apache-2.0) · 읽기 전용 조회 화면이에요. 주문 기능은 없습니다.</div>';

    host.addEventListener("click", function (ev) {
      var t = ev.target;
      if (!t || !t.getAttribute) return;
      var tf = t.getAttribute("data-lwc-tf");
      if (tf) { setTimeframe(tf); return; }
      var rp = t.getAttribute("data-lwc-rpreset");
      if (rp) { setRegistryPreset(rp); return; }
      var pr = t.getAttribute("data-lwc-preset");
      if (pr) { setPreset(pr); return; }
      if (t.getAttribute("data-lwc-cobong")) {
        S.cobongOn = !S.cobongOn;
        syncButtons();
        paint();
        return;
      }
      if (t.getAttribute("data-lwc-uga")) {
        S.ugaOn = !S.ugaOn;
        syncButtons();
        paint();
        return;
      }
      if (t.getAttribute("data-lwc-draw")) {
        S.drawing.mode = S.drawing.mode === "" ? "line" : (S.drawing.mode === "line" ? "trend" : "");
        S.drawing.points = [];
        syncButtons();
        return;
      }
      if (t.getAttribute("data-lwc-evidence")) {
        if (S.evidenceOpen) closeEvidence();
        else openEvidence(S.ticker || currentTicker(), "");
        return;
      }
      if (t.getAttribute("data-lwc-ev-close")) {
        closeEvidence();
        return;
      }
      if (t.getAttribute("data-lwc-clear")) {
        S.drawing.lines = [];
        S.drawing.trends = [];
        S.drawing.points = [];
        S.drawing.mode = "";
        syncButtons();
        paint();
      }
    });
  }

  function bindChartClick(chart) {
    chart.subscribeClick(function (param) {
      if (!param || !param.time) return;
      if (!S.drawing.mode) {
        if (window.INV_CTX_DRAWER_V1 !== 0) {
          var evStr = typeof param.time === "string" ? param.time : "";
          openEvidence(S.ticker || currentTicker(), evStr);
        }
        return;
      }
      var price = param.seriesData && S.series ? (function () {
        var d = param.seriesData.get(S.series);
        return d ? num(d.close, NaN) : NaN;
      })() : NaN;
      if (!Number.isFinite(price)) return;
      var pt = { time: param.time, value: price };
      if (S.drawing.mode === "line") {
        S.drawing.lines = S.drawing.lines || [];
        S.drawing.lines.push(price);
        S.drawing.mode = "";
        syncButtons();
        paint();
        return;
      }
      S.drawing.points.push(pt);
      if (S.drawing.points.length >= 2) {
        S.drawing.trends = S.drawing.trends || [];
        S.drawing.trends.push([S.drawing.points[0], S.drawing.points[1]]);
        S.drawing.points = [];
        S.drawing.mode = "";
        syncButtons();
        paint();
      }
    });
  }

  function showFallbackEngineCard() {
    try {
      var ec = document.getElementById("chartEngineCard");
      if (ec) ec.style.display = "";
    } catch (e) {}
  }

  function start(host) {
    if (window.CHART_TV_V1 === 0) { showFallbackEngineCard(); host.innerHTML = '<div class="empty">차트 엔진이 꺼져 있어요(설정 CHART_TV_V1=0).</div>'; return; }
    parseDeepLink();
    buildUI(host);
    S.theme = themeName();
    S.themeSig = themeSig();
    loadLib().then(function (ok) {
      if (!ok) {
        showFallbackEngineCard();
        var box = $("chartLwcBox");
        if (box) box.innerHTML = '<div class="empty">차트 엔진을 못 불러왔어요. 위의 기본 차트를 쓰세요.</div>';
        var m = $("chartLwcMeta");
        if (m) m.innerHTML = '<div class="note">인터넷이 막혔거나 파일이 없을 때 나오는 안내예요. 화면은 그대로 쓸 수 있어요.</div>';
        return;
      }
      try {
        var box2 = $("chartLwcBox");
        if (!box2) return;
        S.chart = window.LightweightCharts.createChart(box2, {
          width: box2.clientWidth || 320,
          height: 300,
          layout: { background: { color: themeColors().bg }, textColor: themeColors().text, attributionLogo: true },
          grid: { vertLines: { color: themeColors().line }, horzLines: { color: themeColors().line } },
          rightPriceScale: { borderColor: themeColors().line },
          timeScale: { borderColor: themeColors().line, timeVisible: S.timeframe === "1h" || S.timeframe === "4h" },
          crosshair: { mode: 0 },
          localization: { locale: "ko-KR" }
        });
        bindChartClick(S.chart);
        S.ticker = currentTicker();
        load();
        // 테마 전환(common_design_tokens.css / common_design_v2.css / 다크·라이트·토스)을 따라간다.
        if (!S.mo && window.MutationObserver) {
          var onThemeMutate = function () {
            var sig = themeSig();
            if (sig !== S.themeSig) { S.themeSig = sig; S.theme = themeName(); paint(); }
          };
          S.mo = new MutationObserver(onThemeMutate);
          S.mo.observe(document.body, { attributes: true, attributeFilter: ["class", "data-theme"] });
          if (document.documentElement) {
            S.mo.observe(document.documentElement, {
              attributes: true,
              attributeFilter: ["class", "data-pt", "data-theme", "data-theme-v2", "data-dt", "data-dt-mode", "data-design-v2"]
            });
          }
          window.addEventListener("pt-theme-change", onThemeMutate);
        }
      } catch (e) {
        showFallbackEngineCard();
        S.err = "차트를 그리지 못했어요";
        var m2 = $("chartLwcMeta");
        if (m2) m2.innerHTML = '<div class="empty">차트를 그리지 못했어요. 위의 기본 차트를 쓰세요.</div>';
      }
    });
  }

  // 창 크기 변경 시 폭 맞춤(디바운스 1개만)
  var rzT = null;
  window.addEventListener("resize", function () {
    if (rzT) clearTimeout(rzT);
    rzT = setTimeout(function () {
      var box = $("chartLwcBox");
      if (S.chart && box) { try { S.chart.applyOptions({ width: box.clientWidth || 320 }); } catch (e) { /* noop */ } }
    }, 160);
  });

  // 다른 탭에 있다가 '차트' 탭이 그려지면 마운트. (DOMContentLoaded·자동 새로고침 신호 공통)
  window.addEventListener("DOMContentLoaded", scheduleMount);
  window.addEventListener("kr:soft-refresh", scheduleMount);
  document.addEventListener("kr:soft-refresh", scheduleMount);

  // 261221-INV-LWC1: 탭을 바꾸면 #view 가 통째로 새로 그려져 #chartLwc 가 새로 생긴다.
  // DOMContentLoaded 만 기다리면 탭 전환 뒤 차트가 안 붙으므로, 그 자리가 생기는 순간을 지켜본다.
  var viewMo = null;
  function watchView() {
    if (viewMo || !window.MutationObserver) return;
    var view = $("view");
    if (!view) return;
    viewMo = new MutationObserver(function () {
      if ($(MOUNT_ID) && $(MOUNT_ID).getAttribute("data-lwc-bound") !== "1") scheduleMount();
    });
    viewMo.observe(view, { childList: true, subtree: true });
  }
  window.addEventListener("DOMContentLoaded", watchView);
  document.addEventListener("kr:soft-refresh", watchView);
  if (document.readyState !== "loading") { watchView(); scheduleMount(); }
  // render() 가 끝난 직후에도 한 번 더 (옵저버가 없는 환경 대비)
  if (typeof window.render === "function" && !window.render.__lwcWrapped) {
    var _origRender = window.render;
    window.render = function () {
      var r = _origRender.apply(this, arguments);
      if (typeof scheduleMount === "function") setTimeout(scheduleMount, 0);
      return r;
    };
    window.render.__lwcWrapped = true;
  }

  window.INV_CHART_LAYERS = {
    caps: CAPS,
    presets: LAYER_PRESETS,
    activeLayers: activeLayers,
    sanitizeMarkersForLwc: sanitizeMarkersForLwc,
    clampRange: clampRange,
    setPreset: setRegistryPreset,
    current: function () { return S.rpreset || ""; },
    setMarkers: function (arr) { S.markers = Array.isArray(arr) ? arr : []; if (S.chart) paint(); }
  };

  window.INV_CHART_LWC = {
    __v: 1,
    mount: scheduleMount,
    refresh: load,
    setTimeframe: setTimeframe,
    setPreset: setRegistryPreset,
    setCobong: function (on) { S.cobongOn = !!on; syncButtons(); if (S.chart) paint(); },
    setUga: function (on) { S.ugaOn = !!on; syncButtons(); if (S.chart) paint(); },
    openEvidence: openEvidence,
    closeEvidence: closeEvidence,
    state: function () { return { lib: S.libState, tf: S.timeframe, preset: S.rpreset || S.preset, rpreset: S.rpreset, cobong: S.cobongOn, uga: S.ugaOn, bars: S.bars.length, replayDate: S.replayDate, err: S.err, overlay: overlayOn(), sr: (S.overlays && S.overlays.support ? S.overlays.support.length : 0) + (S.overlays && S.overlays.resistance ? S.overlays.resistance.length : 0), trend: (S.overlays && S.overlays.trendlines ? S.overlays.trendlines.length : 0), priceLines: S.priceLines.length, trendSeries: S.trendSeries.length }; }
  };
})();

/* ===== 35-ict-lab.js ===== */
/* ============================================================
   261221-ICT-UI1 · 35-ict-lab.js
   독립 ICT 오버레이·KST 세션 시계·커버리지 배지·30일 플랜 탭 (/invest 전용)
   261221-ICT-EXT1 실전확장 탭: 아침1장·1초브레이크·1년궁합표·내선복기 (window.ICT_EXT_V1=0 즉시 OFF, READ_ONLY)
   - study.html, routes/study.py, 34-chart-lwc.js, 09-chart.js 무수정
   - window.ICT_LAB_V1 === 0 시 즉시 OFF
   - window.lwcChartHook 존재 시 연동, 미존재 시 독립 카드 안전 렌더
   ============================================================ */
(function () {
  "use strict";
  if (typeof window === "undefined" || !window) return;
  if (window.ICT_LAB_V1 === 0) return;
  // 261221-ICT-SKILL1: ICT 스킬(오버레이·타점 연동)만 따로 끄는 스위치. window.ICT_SKILL_V1 = 0 이면 즉시 OFF
  if (window.ICT_SKILL_V1 === 0) return;
  if (window.__investIctLabLoaded) return;
  window.__investIctLabLoaded = true;

  var ROOT_ID = "invest-ict-lab-root";
  var STYLE_ID = "invest-ict-lab-style";
  var API_OVL = "/api/investment/ict-overlay";
  var API_PLAN = "/api/investment/ict-30day-plan";
  var API_EXT = "/api/investment/ict-ext"; // 261221-ICT-EXT1
  var STATIC_EXT = "/ict_ext.json"; // 261221-ICT-EXT1 정적 폴백(사전계산 사본)

  var TOGGLES = [
    { id: "ict-toggle-master", key: "master", label: "ICT 전체" },
    { id: "ict-toggle-fvg", key: "fvg", label: "FVG" },
    { id: "ict-toggle-ob", key: "ob", label: "OB" },
    { id: "ict-toggle-sweep", key: "sweep", label: "스윕" },
    { id: "ict-toggle-mss", key: "mss", label: "MSS" },
    { id: "ict-toggle-ote", key: "ote", label: "OTE" },
    { id: "ict-toggle-pd", key: "pd", label: "P/D" },
    { id: "ict-toggle-killzone", key: "killzone", label: "킬존" }
  ];

  var TABS = [
    { id: "ict-tab-drill", key: "drill", label: "🎯 타점 드릴" },
    { id: "ict-tab-quiz", key: "quiz", label: "📝 퀴즈" },
    { id: "ict-tab-score", key: "score", label: "⚖️ 교차합의" },
    { id: "ict-tab-plan30", key: "plan30", label: "📘 30일 플랜" }
  ];
  if (window.ICT_EXT_V1 !== 0) TABS.push({ id: "ict-tab-ext", key: "ext", label: "🚀 실전확장" });

  var state = {
    toggles: { master: true, fvg: true, ob: true, sweep: true, mss: true, ote: false, pd: false, killzone: true },
    tab: "score",
    ovl: null,
    plan: null,
    ext: null,
    extErr: "",
    ovlErr: "",
    planErr: "",
    busy: false,
    planDay: null,
    quizAns: null,
    planQuiz: {}
  };

  // 261221-ICT-UPG1: Day 완료·퀴즈 진행은 localStorage ict_30d_progress 한 곳
  function loadProgress() {
    try {
      var p = JSON.parse(localStorage.getItem("ict_30d_progress") || "{}");
      return (p && typeof p === "object") ? p : {};
    } catch (e) { return {}; }
  }
  function saveProgress(p) {
    try { localStorage.setItem("ict_30d_progress", JSON.stringify(p)); } catch (e) {}
  }
  function mountFeedback(root) {
    if (window.ICT_FEEDBACK_V1 === 0) return;  // 261221-ICT-QUAL-UI1 즉시 OFF
    try {
      var host = root && root.querySelector ? root.querySelector("[data-textbook-feedback]") : null;
      if (!host || host.getAttribute("data-tb-mounted")) return;
      var doMount = function () {
        if (window.TextbookFeedback && window.TextbookFeedback.mount) {
          host.setAttribute("data-tb-mounted", "1");
          window.TextbookFeedback.mount(host, { scope: "ict_chart", docId: host.getAttribute("data-doc-id") || "" });
        }
      };
      if (window.TextbookFeedback) { doMount(); return; }
      var s = document.createElement("script");
      s.src = "/static/shared/textbook-feedback.js";
      s.onload = doMount;
      document.head.appendChild(s);
    } catch (e) {}
  }

  try {
    var savedT = sessionStorage.getItem("invest_ict_toggles_v1");
    if (savedT) {
      var parsed = JSON.parse(savedT);
      if (parsed && typeof parsed === "object") state.toggles = Object.assign({}, state.toggles, parsed);
    }
    var savedTab = sessionStorage.getItem("invest_ict_tab_v1");
    if (savedTab && ["drill", "quiz", "score", "plan30", "ext"].indexOf(savedTab) >= 0) state.tab = savedTab;
  } catch (e) {}

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function kstClockText(ovl) {
    if (ovl && ovl.kst_session_clock && ovl.kst_session_clock.label) {
      return String(ovl.kst_session_clock.label);
    }
    var d = new Date();
    var kst = new Date(d.getTime() + (9 * 60 + d.getTimezoneOffset()) * 60000);
    var hh = kst.getHours(), mm = kst.getMinutes();
    var pad = function (n) { return n < 10 ? "0" + n : String(n); };
    var sess = (hh >= 9 && hh < 15) ? "아시아/서울 장중" : (hh >= 16 && hh < 21) ? "런던 세션" : (hh >= 21 || hh < 5) ? "뉴욕 세션·킬존 구간" : "프리/애프터 대기";
    return "KST " + pad(hh) + ":" + pad(mm) + " · " + sess;
  }

  function injectStyle() {
    if (typeof document === "undefined" || document.getElementById(STYLE_ID)) return;
    var st = document.createElement("style");
    st.id = STYLE_ID;
    st.textContent = [
      "#" + ROOT_ID + "{margin:12px 0;padding:14px;border-radius:14px;background:#faf7f0;border:1px solid #e6dfd1;color:#2c2620;font-size:13px}",
      "#" + ROOT_ID + " .ict-hd{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px}",
      "#" + ROOT_ID + " .ict-title{font-weight:700;font-size:15px}",
      "#" + ROOT_ID + " .ict-badges{display:flex;flex-wrap:wrap;gap:6px}",
      "#" + ROOT_ID + " .ict-b{padding:3px 8px;border-radius:999px;font-size:11px;font-weight:600;background:#ece5d6;color:#4a4035}",
      "#" + ROOT_ID + " .ict-b.warn{background:#fbe8d3;color:#9a4d0c}",
      "#" + ROOT_ID + " .ict-b.conf{background:#fde2e1;color:#9b1c1c}",
      "#" + ROOT_ID + " .ict-row{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}",
      "#" + ROOT_ID + " .ict-btn{border:1px solid #d7cebc;background:#fff;color:#4a4035;border-radius:999px;padding:4px 10px;font-size:12px;cursor:pointer}",
      "#" + ROOT_ID + " .ict-btn.on{background:#2c5e4f;border-color:#2c5e4f;color:#fff}",
      "#" + ROOT_ID + " .ict-tab.on{background:#3c342b;border-color:#3c342b;color:#fff}",
      "#" + ROOT_ID + " .ict-box{background:#fff;border:1px solid #e8e1d3;border-radius:10px;padding:10px 12px;line-height:1.5}"
    ].join("");
    (document.head || document.documentElement).appendChild(st);
  }

  // 261221-INV-CHART-PRESET: 오버레이를 단일 ChartLayerRegistry 로 넘긴다.
  // master(ICT 전체) 가 켜지면 ICT_TACTICAL 프리셋, 꺼지면 프리셋을 놓는다.
  function syncChartRegistry() {
    try {
      var reg = window.INV_CHART_LAYERS;
      if (!reg) return;
      if (window.CHART_PRESET_V1 === 0) return;
      var on = !!state.toggles.master;
      if (on && reg.current() !== "ICT_TACTICAL") reg.setPreset("ICT_TACTICAL");
      if (!on && reg.current() === "ICT_TACTICAL") reg.setPreset("SWING_TREND");
    } catch (e) {}
  }

  function pushIctMarkers() {
    try {
      var ovl = state.ovl || {};
      var raw = Array.isArray(ovl.markers) ? ovl.markers : [];
      var out = [];
      for (var i = 0; i < raw.length; i++) {
        var m = raw[i];
        if (!m || !m.time) continue;
        var txt0 = String(m.text || m.label || m.kind || "");
        if (!state.toggles.master) continue;
        if (m.kind === "sweep" && !state.toggles.sweep) continue;
        if (m.kind === "mss" && !state.toggles.mss) continue;
        if (m.kind === "fvg" && !state.toggles.fvg) continue;
        if (m.kind === "ob" && !state.toggles.ob) continue;
        out.push({ time: String(m.time).slice(0, 10), position: m.position || "aboveBar",
                   color: m.color || "#f59e0b", shape: m.shape || "circle", text: txt0.slice(0, 12) });
      }
      window.INV_ICT_MARKERS = out;
      if (window.INV_CHART_LAYERS && typeof window.INV_CHART_LAYERS.setMarkers === "function") {
        window.INV_CHART_LAYERS.setMarkers(out);
      }
    } catch (e) {}
  }

  function notifyLwcHook() {
    try {
      syncChartRegistry();
      pushIctMarkers();
      if (typeof window.lwcChartHook === "function") {
        window.lwcChartHook({ source: "35-ict-lab", toggles: Object.assign({}, state.toggles), overlay: state.ovl });
      }
    } catch (e) {}
  }

  function renderBody() {
    var ovl = state.ovl;
    if (state.tab === "score") {
      if (!ovl) {
        return '<div class="ict-box">교차합의 데이터를 불러오는 중이거나 아직 사전계산 전입니다.' +
          (state.ovlErr ? ' <span style="color:#888">(' + esc(state.ovlErr) + ')</span>' : '') + '</div>';
      }
      var trustOn = (typeof isInvestDataTrust === "function") ? isInvestDataTrust() : true;
      var mods = Array.isArray(ovl.modules) ? ovl.modules : [];
      var activeMods = mods.filter(function (m) { return m && m.active === true; });
      var sc = ovl.confluence_score != null ? ovl.confluence_score : "-";
      if (trustOn && ovl.confluence_score == null) {
        var sumScore = 0, sumMax = 0;
        activeMods.forEach(function (m) {
          sumScore += Number(m.score) || 0;
          sumMax += Number(m.max || m.weight) || 0;
        });
        sc = sumMax > 0 ? (Math.round(sumScore / sumMax * 100) + "점 (수신 " + activeMods.length + "/" + mods.length + "개 기준)") : "미집계(-)";
      }
      var rows = mods.map(function (m) {
        var unreceived = trustOn && m && m.active === false;
        var sigTxt = unreceived ? "미집계(-)" : (m.signal || "-");
        return "<li><b>" + esc(m.name || m.id) + "</b>: " + esc(sigTxt) + " (가중 " + esc(m.weight || "-") + ")</li>";
      }).join("");
      return '<div class="ict-box"><b>정규화 교차합의 점수: ' + esc(sc) + '</b>' + (rows ? "<ul style='margin:6px 0 0 16px'>" + rows + "</ul>" : "<div style='margin-top:4px'>활성 모듈 요약 대기 중</div>") + "</div>";
    }
    if (state.tab === "drill") {
      var active = TOGGLES.filter(function (t) { return t.key !== "master" && state.toggles[t.key]; }).map(function (t) { return t.label; });
      return '<div class="ict-box"><b>오늘의 타점 드릴 체크리스트</b><ul style="margin:6px 0 0 16px">' +
        '<li>현재 켠 오버레이: ' + esc(active.join(", ") || "없음") + '</li>' +
        '<li>① 상위 타임프레임(1d/1w) 프리미엄·디스카운트 위치 먼저 확인</li>' +
        '<li>② 유동성 스윕 직후 MSS(시장구조 전환) + FVG 발생 여부 확인</li>' +
        '<li>③ 손익비 1:2 이상 무효화(손절) 자리 고정 후 진입</li></ul></div>';
    }
    if (state.tab === "quiz") {
      var ansMsg = state.quizAns === "B" ? "✅ 정답! 유동성 스윕 후 MSS와 함께 생긴 FVG가 핵심 타점 근거입니다." : (state.quizAns ? "❌ 다시 생각해 보세요. 스윕+MSS 동반 FVG가 정석입니다." : "");
      return '<div class="ict-box"><b>미니 퀴즈</b><div>Q. ICT에서 단순 FVG보다 신뢰도가 가장 높은 조건은?</div>' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">' +
        '<button class="ict-btn" data-ict-quiz="A">A. 거래량 없는 횡보 FVG</button>' +
        '<button class="ict-btn" data-ict-quiz="B">B. 유동성 스윕 + MSS 직후 FVG</button>' +
        '<button class="ict-btn" data-ict-quiz="C">C. 이평선 역배열 무시 진입</button></div>' +
        (ansMsg ? '<div style="margin-top:6px;font-weight:600">' + esc(ansMsg) + '</div>' : '') + '</div>';
    }

    if (state.tab === "ext") { // 261221-ICT-EXT1 실전확장 4종
      var ex = state.ext;
      if (!ex) return '<div class="ict-box">실전확장 사전계산(ict_ext_build.py) 대기 중입니다.' +
        (state.extErr ? ' <span style="color:#888">(' + esc(state.extErr) + ')</span>' : '') + '</div>';
      var bl = (ex.briefing_lines || []).map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("");
      var warn = (ex.brakes || []).filter(function (b) { return b.warn; });
      var brakeHtml = warn.length ? warn.map(function (b) {
        return '<div style="margin-top:4px"><span class="ict-b warn">' + esc(b.name || b.symbol) + "</span> " + esc(b.badge) + "</div>";
      }).join("") : '<div style="margin-top:4px">브레이크 경고 없음 (전 종목 Premium·유동성 직전 아님)</div>';
      function stat(s) {
        if (!s || !s.n) return "표본 0";
        return s.n + "회·승률 " + s.win_rate + "%·평균 " + s.avg_r + "R";
      }
      var rows = (ex.compat_table || []).map(function (r) {
        return '<div style="margin-top:6px;padding-top:6px;border-top:1px solid #eee5d3;word-break:keep-all">' +
          "<b>" + esc(r.name || r.symbol) + "</b> <span style=\"color:#776c5e\">" + esc(r.symbol) + "</span>" +
          (r.kojro_stage ? ' · 고지로 ' + esc(r.kojro_stage) + "단계 " + esc(r.kojro_label || "") : "") +
          "<br>ICT 1년: " + esc(stat(r.ict_1y)) + "<br>고지로 1년: " + esc(stat(r.kojro_1y)) + "</div>";
      }).join("");
      var rev = ex.my_lines_review || {};
      var revHtml = rev.status === "OK"
        ? "내선 " + esc(rev.n) + "개 · 정석 겹침률 " + esc(rev.overlap_rate) + "% · +7일 적중률 " +
          (rev.hit7_rate == null ? "채점대기" : esc(rev.hit7_rate) + "% (" + esc(rev.hit7_n) + "개)")
        : esc(rev.note || "그린 선 채점 대기");
      return '<div class="ict-box"><b>☀️ 아침 1장 ICT 브리핑</b>' +
        (bl ? '<ul style="margin:6px 0 0 16px">' + bl + "</ul>"
            : '<div style="margin-top:4px">' + esc(ex.briefing_note || "걸린 종목 없음") + "</div>") +
        '<div style="margin-top:10px"><b>🛑 매수 전 1초 브레이크</b></div>' + brakeHtml +
        '<div style="margin-top:10px"><b>📊 종목별 1년 궁합표</b> <span style="color:#776c5e;font-size:12px">(ICT vs 고지로 5·20·40·200)</span></div>' + rows +
        '<div style="margin-top:10px"><b>✏️ 내선 vs ICT 정석 복기</b><div style="margin-top:4px">' + revHtml + "</div></div>" +
        '<div style="margin-top:8px;color:#776c5e;font-size:12px">' + esc(ex.rules || "") +
        " 기준 " + esc(String(ex.generated_at || "").slice(0, 16).replace("T", " ")) + "</div></div>";
    }
    // plan30
    var plan = state.plan;
    if (window.ICT_DRILL_V1 === 0) return "";  // 261221-ICT-QUAL-UI1 즉시 OFF
    if (plan && plan.enabled === false) return "";  // 261221-ICT-UPG1 OFF 즉시 숨김
    var days = (plan && Array.isArray(plan.days)) ? plan.days : [];
    if (!days.length) {
      return '<div class="ict-box"><b>ICT 30일 플랜 교재</b><div>Day 1~10 기초(유동성·FVG·OB) → Day 11~20 구조(MSS·OTE·킬존) → Day 21~30 실전(SMT·복합 타점) 순으로 연동됩니다.</div>' +
        '<div style="margin-top:4px;color:#776c5e;font-size:12px">상세 JSON은 <code>261221-ICT-PLAN30</code> 완료 시 자동 연결됩니다.</div></div>';
    }
    var picked = state.planDay ? days.filter(function (x) { return String(x.day) === String(state.planDay); })[0] : null;
    var pickedHtml = "";
    if (picked && picked.evidence_slot) {
      var ev = picked.evidence_slot;
      var slotKeys = ["원리", "비유", "판별조건", "함정", "영상인용", "수치사례"];
      pickedHtml = '<div class="ict-box hp-card" id="ict-plan-v2" style="margin-top:8px">' +
        '<b>Day ' + esc(picked.day) + ' · ' + esc(picked.title) + '</b>' +
        '<div style="margin-top:4px">' + esc(picked.principle) + '</div>' +
        '<div style="margin-top:4px;color:#776c5e;font-size:12px">' + esc(picked.analogy) + '</div>' +
        slotKeys.map(function (k) {
          var rows = (ev[k] || []).slice(0, 2).map(function (t) { return "<li>" + esc(String(t).slice(0, 180)) + "</li>"; }).join("");
          return rows ? '<div style="margin-top:6px"><b>' + esc(k) + '</b><ul style="margin:2px 0 0 16px">' + rows + "</ul></div>" : "";
        }).join("") +
        '<div style="margin-top:6px;color:#776c5e;font-size:12px">체크리스트: ' + esc((picked.checklist || []).join(" / ")) + '</div>' +
        ((picked.drills || []).length ? '<div style="margin-top:8px"><b>드릴</b><ul style="margin:4px 0 0 16px">' +
          picked.drills.map(function (dr) { return "<li>" + esc(dr.type || "") + " · " + esc(dr.prompt || "") + "</li>"; }).join("") + "</ul></div>" : "") +
        ((picked.quiz || []).length ? '<div style="margin-top:8px"><b>퀴즈</b>' +
          picked.quiz.map(function (q, qi) {
            var key = picked.day + ":" + qi;
            var chosen = state.planQuiz[key];
            var opts = (q.options || []).map(function (op, oi) {
              var mark = chosen == null ? "" : (oi === q.answer ? " ✅" : (oi === chosen ? " ❌" : ""));
              return '<button class="ict-btn" data-ict-plan-quiz="' + esc(key + ":" + oi) + '">' + esc(op) + mark + "</button>";
            }).join(" ");
            var exp = chosen == null ? "" : '<div style="margin-top:4px;color:#4a4035">' + esc(q.explain || "") + "</div>";
            return '<div style="margin-top:6px">' + esc(q.q || "") + '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px">' + opts + "</div>" + exp + "</div>";
          }).join("") + "</div>" : "") +
        '<label style="display:block;margin-top:10px"><input type="checkbox" data-ict-progress="' + esc(picked.day) + '"' +
          (loadProgress()[String(picked.day)] ? " checked" : "") + "> Day " + esc(picked.day) + " 완료</label>" +
        '<div data-textbook-feedback data-scope="ict_chart" data-doc-id="ict-day-' + esc(picked.day) + '" style="margin-top:10px"></div>' +
        '</div>';
    }
    return '<div class="ict-box"><b>ICT 30일 플랜 (' + days.length + '일)</b>' +
      '<div style="margin-top:4px;color:#776c5e;font-size:12px">날짜를 누르면 그날의 6슬롯 근거 카드를 봅니다.</div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px">' +
      days.map(function (d) {
        var done = loadProgress()[String(d.day)] ? "✓ " : "";
        return '<button class="ict-btn" data-ict-day="' + esc(d.day) + '">' + done + esc(d.day) + '. ' + esc(String(d.title || "").slice(0, 14)) + '</button>';
      }).join("") + '</div></div>' + pickedHtml;
  }

  function render() {
    if (window.ICT_LAB_V1 === 0 || typeof document === "undefined") return;
    var root = document.getElementById(ROOT_ID);
    if (!root) return;
    var ovl = state.ovl;
    var cov = (ovl && ovl.coverage_badge) || (ovl ? "NORMAL" : "WAIT_OVL1");
    var conflict = ovl && ovl.conflict_badge;
    var trustOn = (typeof isInvestDataTrust === "function") ? isInvestDataTrust() : true;
    var covLabel = trustOn ? ({ "LOW_COVERAGE": "일부 엔진만 수신", "NORMAL": "전체 수신", "WAIT_OVL1": "불러오는 중" }[cov] || cov) : cov;
    var badges = '<span class="ict-b">' + esc(kstClockText(ovl)) + '</span>' +
      '<span class="ict-b' + (cov === "LOW_COVERAGE" ? " warn" : "") + '">수신 상태: ' + esc(covLabel) + '</span>' +
      (conflict ? '<span class="ict-b conf">' + (trustOn ? "의견 갈림" : "CONFLICT") + '</span>' : '');

    var tBtns = TOGGLES.map(function (t) {
      var on = !!state.toggles[t.key];
      return '<button id="' + t.id + '" class="ict-btn' + (on ? " on" : "") + '" data-ict-toggle="' + t.key + '">' + esc(t.label) + '</button>';
    }).join("");

    var planOff = state.plan && state.plan.enabled === false;
    if (planOff && state.tab === "plan30") state.tab = "score";
    var tabBtns = TABS.filter(function (t) { return !(planOff && t.key === "plan30"); }).map(function (t) {
      var on = state.tab === t.key;
      return '<button id="' + t.id + '" class="ict-btn ict-tab' + (on ? " on" : "") + '" data-ict-tab="' + t.key + '">' + esc(t.label) + '</button>';
    }).join("");

    root.innerHTML =
      '<div class="ict-hd"><div class="ict-title">🧭 ICT Lab · 차트 오버레이 &amp; 30일 학습</div><div class="ict-badges">' + badges + '</div></div>' +
      '<div class="ict-row" aria-label="ICT 오버레이 토글">' + tBtns + '</div>' +
      '<div class="ict-row" aria-label="ICT 학습 탭">' + tabBtns + '</div>' +
      renderBody();
    mountFeedback(root);
  }

  function loadData(force) {
    // 2026-12-21 전앱검수: mount가 반복될 때마다 같은 API를 다시 불러
    // 실패가 6건으로 불었다. 한 번 시도했으면 force일 때만 다시 부른다.
    if (state.busy || (state.attempted && !force) || typeof fetch !== "function") return;
    state.busy = true;
    state.attempted = true;
    Promise.all([
      fetch(API_OVL).then(function (r) { return r.ok ? r.json() : Promise.reject("HTTP " + r.status); }).catch(function (e) { state.ovlErr = String(e); return null; }),
      fetch(API_PLAN).then(function (r) { return r.ok ? r.json() : Promise.reject("HTTP " + r.status); }).catch(function (e) { state.planErr = String(e); return null; }),
      (window.ICT_EXT_V1 === 0 ? Promise.resolve(null)
        : fetch(API_EXT).then(function (r) { return r.ok ? r.json() : Promise.reject("HTTP " + r.status); })
            // 261221-ICT-EXT1: 라우트가 아직 프로세스에 안 실렸을 때 정적 사본으로 폴백
            .catch(function () { return fetch(STATIC_EXT).then(function (r) { return r.ok ? r.json() : null; }); })
            .catch(function (e) { state.extErr = String(e); return null; }))
    ]).then(function (res) {
      state.ovl = res[0];
      state.plan = res[1];
      state.ext = res[2];
      pushIctMarkers();
      state.busy = false;
      notifyLwcHook();
      render();
    });
  }

  function mount() {
    if (window.ICT_LAB_V1 === 0 || typeof document === "undefined") return;
    injectStyle();
    if (document.getElementById(ROOT_ID)) return;
    var slim = document.documentElement.getAttribute("data-ui-slim") === "1";
    var anchor = slim ? document.getElementById("chartLwc") : (document.getElementById("chartLwc") || document.getElementById("homeOut") || document.getElementById("view"));
    if (!anchor || !anchor.parentNode) return;
    var box = document.createElement("div");
    box.id = ROOT_ID;
    if (anchor.id === "chartLwc") anchor.parentNode.insertBefore(box, anchor.nextSibling);
    else anchor.appendChild(box);
    box.addEventListener("click", function (ev) {
      var btn = ev.target && ev.target.closest ? ev.target.closest("button") : null;
      if (!btn) return;
      var tg = btn.getAttribute("data-ict-toggle");
      var tb = btn.getAttribute("data-ict-tab");
      var qz = btn.getAttribute("data-ict-quiz");
      var pd = btn.getAttribute("data-ict-day");
      var pq = btn.getAttribute("data-ict-plan-quiz");
      if (tg) {
        if (tg === "master") {
          var next = !state.toggles.master;
          TOGGLES.forEach(function (x) { state.toggles[x.key] = next; });
        } else {
          state.toggles[tg] = !state.toggles[tg];
        }
        try { sessionStorage.setItem("invest_ict_toggles_v1", JSON.stringify(state.toggles)); } catch (e) {}
        notifyLwcHook();
        render();
      } else if (tb) {
        state.tab = tb;
        try { sessionStorage.setItem("invest_ict_tab_v1", tb); } catch (e) {}
        render();
      } else if (qz) {
        state.quizAns = qz;
        render();
      } else if (pq) {
        var parts = pq.split(":");
        state.planQuiz[parts[0] + ":" + parts[1]] = Number(parts[2]);
        render();
      } else if (pd) {
        state.planDay = pd;
        render();
      }
    });
    box.addEventListener("change", function (ev) {
      var cb = ev.target && ev.target.getAttribute ? ev.target.getAttribute("data-ict-progress") : null;
      if (!cb) return;
      var prog = loadProgress();
      if (ev.target.checked) prog[String(cb)] = true; else delete prog[String(cb)];
      saveProgress(prog);
      render();
    });
    render();
    syncChartRegistry();
    if (!state.ovl && !state.plan && !state.ext) loadData();
  }

  window.INVEST_ICT_LAB = { mount: mount, render: render, load: function () { loadData(true); }, state: state };
  if (typeof document !== "undefined") {
    window.addEventListener("DOMContentLoaded", mount);
    window.addEventListener("kr:soft-refresh", mount);
    if (typeof MutationObserver !== "undefined") {
      var mo = new MutationObserver(function () { if (!document.getElementById(ROOT_ID)) mount(); });
      window.addEventListener("DOMContentLoaded", function () {
        var v = document.getElementById("view") || document.body;
        if (v) mo.observe(v, { childList: true, subtree: true });
      });
    }
  }
})();

/* ===== 36-cockpit-home.js ===== */
/* ===== 36-cockpit-home.js — 261221-INV-COCKPIT-UI 4단계 의사결정 조종석 홈 =====
   기본값 INVEST_COCKPIT_V1=0 (꺼짐): 기존 화면을 전혀 건드리지 않는다.
   켜는 법: 주소에 ?cockpit=1 또는 localStorage INVEST_COCKPIT_V1=1.
   끄는 법: ?cockpit=0 또는 localStorage INVEST_COCKPIT_V1=0 (즉시 기존 탭 복귀).
   READ_ONLY: 주문·매매 실행 없음, 새 API 호출 없음. 기존 탭(go)으로만 이동한다.
   스냅샷(INV-COCKPIT-SNAP) 연결 전이라 수치는 만들지 않고 단계 안내만 보여준다. */
(function () {
  "use strict";
  var STEPS = [
    { n: "1단계", title: "시장 체온", desc: "환율·지수·오늘 일정부터 1분 확인", tab: "news", cta: "뉴스·일정 보기" },
    { n: "2단계", title: "전략·거부권", desc: "종목별 전략 태그와 하드 거부권 먼저", tab: "strategy", cta: "전략·자산 보기" },
    { n: "3단계", title: "차트·합의", desc: "행동 후보 1~2개만 차트와 찬반 확인", tab: "chart", cta: "실전 차트 보기" },
    { n: "4단계", title: "결정·복기", desc: "관망·분할·보류 사유를 기록해 복기", tab: "record", cta: "교재·복기 보기" }
  ];
  var MAIN_TABS = [
    { name: "오늘의 결정", tab: "home" },
    { name: "실전 차트", tab: "chart" },
    { name: "전략·자산", tab: "strategy" },
    { name: "교재·복기", tab: "record" }
  ];
  function cockpitEnabled() {
    try {
      var q = new URLSearchParams(window.location.search || "");
      if (q.get("cockpit") === "1") return true;
      if (q.get("cockpit") === "0") return false;
      return window.localStorage && window.localStorage.getItem("INVEST_COCKPIT_V1") === "1";
    } catch (e) { return false; }
  }
  function esc(s) {
    if (typeof s === "number" && isFinite(s)) s = String(s); if (typeof s !== "string") return "";
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function drawerHtml() {
    var tabs = [];
    try { tabs = (typeof TABS !== "undefined" && Array.isArray(TABS)) ? TABS.slice() : []; } catch (e) { tabs = []; }
    tabs = tabs.filter(function (t) { return t && typeof t === "object" && typeof t.id === "string" && t.id.trim() && typeof t.name === "string" && t.name.trim(); }); /* 261221-2104B 깨진 서랍 항목이 조종석 홈을 죽임 방지, 투자판단 아님 */
    tabs.push({ id: "set", name: "설정", icon: "⚙️" });
    return tabs.map(function (t) {
      return '<button type="button" data-cockpit-tab="' + esc(t.id) + '" style="min-height:44px;padding:8px 10px;border:1px solid var(--line);border-radius:10px;background:var(--ghost-bg);color:var(--tx);font:inherit;font-size:13px;font-weight:700;cursor:pointer">' + esc(t.icon || "") + " " + esc(t.name) + "</button>";
    }).join("");
  }
  function cockpitHtml() {
    var steps = STEPS.map(function (s) {
      return '<section style="min-width:0;border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--card)">'
        + '<div style="font-size:12px;font-weight:800;color:var(--acc)">' + esc(s.n) + " · " + esc(s.title) + "</div>"
        + '<p style="margin:6px 0 10px;font-size:13px;line-height:1.5;color:var(--dim);word-break:keep-all">' + esc(s.desc) + "</p>"
        + '<button type="button" data-cockpit-tab="' + esc(s.tab) + '" style="min-height:44px;width:100%;padding:8px;border:0;border-radius:10px;background:var(--acc);color:#fff;font:inherit;font-size:13px;font-weight:800;cursor:pointer">' + esc(s.cta) + "</button></section>";
    }).join("");
    var main = MAIN_TABS.map(function (t) {
      return '<button type="button" data-cockpit-tab="' + esc(t.tab) + '" style="flex:1 1 0;min-width:0;min-height:44px;padding:8px 2px;border:1px solid var(--line);border-radius:10px;background:var(--ghost-bg);color:var(--tx);font:inherit;font-size:12.5px;font-weight:800;cursor:pointer;word-break:keep-all">' + esc(t.name) + "</button>";
    }).join("");
    return '<div id="cockpitHome" style="box-sizing:border-box;max-width:100%;margin:0 0 14px;padding:14px;border:1px solid var(--line);border-radius:14px;background:var(--card);color:var(--tx)">'
      + '<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:baseline;justify-content:space-between"><strong style="font-size:16px">🧭 오늘의 결정 조종석</strong><span style="font-size:12px;color:var(--dim)">10분 4단계 · READ_ONLY</span></div>'
      + '<p style="margin:6px 0 10px;font-size:13px;line-height:1.5;color:var(--dim)">시장 체온 → 전략·거부권 → 차트·합의 → 결정·복기 순서로만 봅니다. 수치는 스냅샷 연결 전이라 만들지 않습니다.</p>'
      + '<nav aria-label="주력 4탭" style="display:flex;gap:6px;margin:0 0 10px">' + main + "</nav>"
      + '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:8px">' + steps + "</div>"
      + '<details style="margin-top:10px"><summary style="min-height:44px;display:flex;align-items:center;font-size:13px;font-weight:800;cursor:pointer">☰ 도구 서랍 (기존 탭 전부)</summary>'
      + '<div style="display:flex;flex-wrap:wrap;gap:6px;padding:8px 0 2px">' + drawerHtml() + "</div></details></div>";
  }
  function mountCockpit() {
    if (!cockpitEnabled()) return false;
    try {
      var view = document.getElementById("view");
      if (!view || document.getElementById("cockpitHome")) return false;
      var tab = (typeof INV !== "undefined" && INV.S) ? INV.S.tab : "home";
      if (tab !== "home") return false;
      var wrap = document.createElement("div");
      wrap.innerHTML = cockpitHtml();
      view.insertBefore(wrap.firstChild, view.firstChild);
      view.querySelectorAll("[data-cockpit-tab]").forEach(function (b) {
        b.onclick = function () { if (typeof go === "function") go(b.getAttribute("data-cockpit-tab")); };
      });
      return true;
    } catch (e) { return false; }
  }
  window.INVEST_COCKPIT_V1 = cockpitEnabled() ? 1 : 0;
  window.cockpitHtml = cockpitHtml;
  window.cockpitEnabled = cockpitEnabled;
  window.mountCockpit = mountCockpit;
  if (cockpitEnabled() && typeof document !== "undefined") {
    document.addEventListener("DOMContentLoaded", function () {
      mountCockpit();
      /* 탭을 오가며 홈으로 돌아올 때 다시 붙인다(기존 render는 건드리지 않음). */
      setInterval(mountCockpit, 800);
    });
  }
})();

/* ===== 37-cobong-channel.js ===== */
// 37-cobong-channel.js — 261222-INVEST-003
// 이중 선형회귀 채널(100, ±2σ) + RSI12/Stoch14 다이버전스 피벗 + MACD(12/26/10) 데드밴드.
// 원본 Pine의 기능 스펙만 일반 수식으로 재구현했다. 실거래 주문 연결 없음(READ_ONLY).
// 값방어: 비유한값·자료 부족·0 나눗셈에서는 빈 결과/null을 돌려 화면이 죽지 않게 한다.
(function (global) {
  "use strict";
  function clean(values) {
    if (!Array.isArray(values)) return [];
    return values.map(function (v) { var n = Number(v); return Number.isFinite(n) ? n : null; });
  }
  function ema(values, len) {
    values = clean(values);
    var out = new Array(values.length).fill(null);
    if (!(len >= 1) || values.length < len) return out;
    var k = 2 / (len + 1), prev = null, seed = 0, cnt = 0;
    for (var i = 0; i < values.length; i++) {
      var v = values[i]; if (v === null) continue;
      if (prev === null) { seed += v; cnt++; if (cnt === len) { prev = seed / len; out[i] = prev; } }
      else { prev = v * k + prev * (1 - k); out[i] = prev; }
    }
    return out;
  }
  function linregChannel(closes, len, mult) {
    len = Math.max(2, Math.min(5000, Math.floor(len) || 100));
    mult = Number.isFinite(mult) && mult > 0 ? mult : 2;
    var v = clean(closes), n = Math.min(len, v.length);
    if (n < 2) return null;
    var pts = [];
    for (var i = v.length - n; i < v.length; i++) if (v[i] !== null) pts.push([i - (v.length - n), v[i]]);
    if (pts.length < 2) return null;
    var sx = 0, sy = 0; pts.forEach(function (p) { sx += p[0]; sy += p[1]; });
    var mx = sx / pts.length, my = sy / pts.length, num = 0, den = 0;
    pts.forEach(function (p) { num += (p[0] - mx) * (p[1] - my); den += (p[0] - mx) * (p[0] - mx); });
    if (!den) return null;
    var slope = num / den, intercept = my - slope * mx, ss = 0;
    pts.forEach(function (p) { var d = p[1] - (intercept + slope * p[0]); ss += d * d; });
    var sd = Math.sqrt(ss / pts.length);
    var lastX = n - 1, mid = intercept + slope * lastX;
    return { mid: mid, upper: mid + mult * sd, lower: mid - mult * sd, slope: slope, sd: sd, points: pts.length };
  }
  function rsi(closes, len) {
    len = Math.max(1, Math.floor(len) || 12);
    var v = clean(closes), out = new Array(v.length).fill(null);
    if (v.length <= len) return out;
    var gain = 0, loss = 0;
    for (var i = 1; i <= len; i++) {
      if (v[i] === null || v[i - 1] === null) return out;
      var d = v[i] - v[i - 1]; if (d >= 0) gain += d; else loss -= d;
    }
    gain /= len; loss /= len;
    out[len] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    for (var j = len + 1; j < v.length; j++) {
      if (v[j] === null || v[j - 1] === null) continue;
      var dd = v[j] - v[j - 1];
      gain = (gain * (len - 1) + Math.max(dd, 0)) / len;
      loss = (loss * (len - 1) + Math.max(-dd, 0)) / len;
      out[j] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    }
    return out;
  }
  function macdState(closes, fast, slow, sig, deadband) {
    var v = clean(closes);
    var ef = ema(v, fast || 12), es = ema(v, slow || 26);
    var line = v.map(function (_, i) { return ef[i] !== null && es[i] !== null ? ef[i] - es[i] : null; });
    var signal = ema(line.map(function (x) { return x === null ? NaN : x; }), sig || 10);
    var db = Number.isFinite(deadband) && deadband >= 0 ? deadband : 0;
    var state = null, flips = [];
    for (var i = 0; i < v.length; i++) {
      if (line[i] === null || signal[i] === null) continue;
      var diff = line[i] - signal[i];
      var next = diff > db ? "BULL" : diff < -db ? "BEAR" : state;
      if (next && state && next !== state) flips.push({ index: i, state: next });
      if (next) state = next;
    }
    return { line: line, signal: signal, state: state, flips: flips };
  }
  function pivotDivergence(closes, osc, left, right) {
    left = Math.max(1, Math.floor(left) || 4); right = Math.max(1, Math.floor(right) || 3);
    var v = clean(closes), o = clean(osc), lows = [], highs = [];
    for (var i = left; i + right < v.length; i++) {
      if (v[i] === null || o[i] === null) continue;
      var isLow = true, isHigh = true;
      for (var j = i - left; j <= i + right; j++) {
        if (v[j] === null) { isLow = isHigh = false; break; }
        if (v[j] < v[i]) isLow = false;
        if (v[j] > v[i]) isHigh = false;
      }
      if (isLow) lows.push(i); if (isHigh) highs.push(i);
    }
    var out = [];
    for (var a = 1; a < lows.length; a++) {
      var p = lows[a - 1], q = lows[a];
      if (v[q] < v[p] && o[q] > o[p]) out.push({ index: q, kind: "bullish" });
    }
    for (var b = 1; b < highs.length; b++) {
      var p2 = highs[b - 1], q2 = highs[b];
      if (v[q2] > v[p2] && o[q2] < o[p2]) out.push({ index: q2, kind: "bearish" });
    }
    return out;
  }
  function linregSeries(closes, len, mult) {
    len = Math.max(2, Math.min(5000, Math.floor(len) || 100));
    mult = Number.isFinite(mult) && mult > 0 ? mult : 2;
    var v = clean(closes), n = Math.min(len, v.length);
    if (n < 2) return null;
    var startIdx = v.length - n, pts = [];
    for (var i = startIdx; i < v.length; i++) if (v[i] !== null) pts.push([i - startIdx, v[i]]);
    if (pts.length < 2) return null;
    var sx = 0, sy = 0; pts.forEach(function (p) { sx += p[0]; sy += p[1]; });
    var mx = sx / pts.length, my = sy / pts.length, num = 0, den = 0;
    pts.forEach(function (p) { num += (p[0] - mx) * (p[1] - my); den += (p[0] - mx) * (p[0] - mx); });
    if (!den) return null;
    var slope = num / den, intercept = my - slope * mx, ss = 0, syy = 0;
    pts.forEach(function (p) {
      var fit = intercept + slope * p[0];
      var d = p[1] - fit; ss += d * d;
      var dy = p[1] - my; syy += dy * dy;
    });
    var sd = Math.sqrt(ss / pts.length);
    var pearsonR = syy > 0 ? Math.sqrt(Math.max(0, 1 - ss / syy)) * (slope >= 0 ? 1 : -1) : 0;
    var lastX = n - 1, midStart = intercept, midEnd = intercept + slope * lastX;
    return {
      startIdx: startIdx, endIdx: v.length - 1,
      midStart: midStart, midEnd: midEnd,
      upperStart: midStart + mult * sd, upperEnd: midEnd + mult * sd,
      lowerStart: midStart - mult * sd, lowerEnd: midEnd - mult * sd,
      slope: slope, sd: sd, pearsonR: pearsonR
    };
  }
  function wma(values, len) {
    len = Math.max(1, Math.floor(len) || 1);
    var out = new Array(values.length).fill(null), wsum = len * (len + 1) / 2;
    for (var i = len - 1; i < values.length; i++) {
      var acc = 0, ok = true;
      for (var k = 0; k < len; k++) {
        var val = values[i - k];
        if (val === null || !Number.isFinite(val)) { ok = false; break; }
        acc += val * (len - k);
      }
      if (ok) out[i] = acc / wsum;
    }
    return out;
  }
  function hma(closes, len) {
    len = Math.max(2, Math.floor(len) || 55);
    var v = clean(closes);
    var half = Math.max(1, Math.floor(len / 2)), sq = Math.max(1, Math.round(Math.sqrt(len)));
    var w1 = wma(v, half), w2 = wma(v, len), diff = new Array(v.length).fill(null);
    for (var i = 0; i < v.length; i++) if (w1[i] !== null && w2[i] !== null) diff[i] = 2 * w1[i] - w2[i];
    return wma(diff, sq);
  }
  function vwMacdState(bars, fast, slow, sig, volMaLen, capMult, atrLen, dbK) {
    if (!Array.isArray(bars) || bars.length < 30) return { line: [], signal: [], hist: [], state: null, flips: [], crosses: [] };
    fast = fast || 12; slow = slow || 26; sig = sig || 10;
    volMaLen = volMaLen || 50; capMult = capMult || 2.5; atrLen = atrLen || 14; dbK = dbK === undefined ? 0.05 : dbK;
    var n = bars.length, closes = [], vols = [], trs = [];
    for (var i = 0; i < n; i++) {
      var b = bars[i] || {}, c = Number(b.close), h = Number(b.high), l = Number(b.low), vol = Number(b.volume);
      closes.push(Number.isFinite(c) ? c : null);
      vols.push(Number.isFinite(vol) && vol >= 0 ? vol : 0);
      var prevC = i > 0 ? Number((bars[i - 1] || {}).close) : c;
      var tr = (Number.isFinite(h) && Number.isFinite(l) && Number.isFinite(prevC))
        ? Math.max(h - l, Math.abs(h - prevC), Math.abs(l - prevC)) : 0;
      trs.push(tr);
    }
    var vCap = new Array(n).fill(0);
    for (var j = 0; j < n; j++) {
      var s = 0, cnt = 0;
      for (var m = Math.max(0, j - volMaLen + 1); m <= j; m++) { s += vols[m]; cnt++; }
      var baseV = cnt > 0 ? s / cnt : vols[j];
      vCap[j] = Math.min(vols[j], baseV * capMult);
    }
    function vwEma(len) {
      var vc = closes.map(function (c, idx) { return c === null ? null : vCap[idx] * c; });
      var numArr = ema(vc, len), denArr = ema(vCap, len), res = new Array(n).fill(null);
      for (var idx = 0; idx < n; idx++) {
        if (numArr[idx] !== null && denArr[idx] !== null && denArr[idx] > 1e-10) res[idx] = numArr[idx] / denArr[idx];
      }
      return res;
    }
    var ef = vwEma(fast), es = vwEma(slow);
    var hasVol = vols.some(function (x) { return x > 0; });
    if (!hasVol) { ef = ema(closes, fast); es = ema(closes, slow); }
    var line = closes.map(function (_, idx) { return ef[idx] !== null && es[idx] !== null ? ef[idx] - es[idx] : null; });
    var signal = ema(line.map(function (x) { return x === null ? NaN : x; }), sig);
    var atrArr = ema(trs, atrLen);
    var hist = new Array(n).fill(null), state = null, flips = [], crosses = [];
    for (var t = 0; t < n; t++) {
      if (line[t] === null || signal[t] === null) continue;
      var diff = line[t] - signal[t];
      hist[t] = diff;
      var db = (atrArr[t] !== null ? atrArr[t] : 0) * dbK;
      if (t > 0 && line[t - 1] !== null && signal[t - 1] !== null) {
        var prevD = line[t - 1] - signal[t - 1];
        if (prevD <= 0 && diff > 0) crosses.push({ index: t, kind: "GC" });
        else if (prevD >= 0 && diff < 0) crosses.push({ index: t, kind: "DC" });
      }
      var next = diff > db ? "BULL" : diff < -db ? "BEAR" : state;
      if (next && state && next !== state) flips.push({ index: t, state: next });
      if (next) state = next;
    }
    return { line: line, signal: signal, hist: hist, state: state, flips: flips, crosses: crosses };
  }
  function vpvrProfile(bars, bins) {
    if (!Array.isArray(bars) || !bars.length) return null;
    bins = Math.max(8, Math.min(48, Math.floor(bins) || 24));
    var lo = Infinity, hi = -Infinity;
    for (var i = 0; i < bars.length; i++) {
      var b = bars[i] || {}, h = Number(b.high), l = Number(b.low);
      if (Number.isFinite(h) && h > hi) hi = h;
      if (Number.isFinite(l) && l < lo) lo = l;
    }
    if (!Number.isFinite(lo) || !Number.isFinite(hi) || hi <= lo) return null;
    var step = (hi - lo) / bins, volBins = new Array(bins).fill(0), totalVol = 0;
    for (var j = 0; j < bars.length; j++) {
      var bar = bars[j] || {}, tp = (Number(bar.high) + Number(bar.low) + Number(bar.close)) / 3;
      var vol = Number(bar.volume);
      if (!Number.isFinite(tp) || !Number.isFinite(vol) || vol <= 0) continue;
      var idx = Math.min(bins - 1, Math.max(0, Math.floor((tp - lo) / step)));
      volBins[idx] += vol; totalVol += vol;
    }
    if (totalVol <= 0) return null;
    var pocIdx = 0;
    for (var k = 1; k < bins; k++) if (volBins[k] > volBins[pocIdx]) pocIdx = k;
    var vaVol = volBins[pocIdx], lIdx = pocIdx, rIdx = pocIdx, target = totalVol * 0.7;
    while (vaVol < target && (lIdx > 0 || rIdx < bins - 1)) {
      var lv = lIdx > 0 ? volBins[lIdx - 1] : -1, rv = rIdx < bins - 1 ? volBins[rIdx + 1] : -1;
      if (lv >= rv && lIdx > 0) { lIdx--; vaVol += volBins[lIdx]; }
      else if (rIdx < bins - 1) { rIdx++; vaVol += volBins[rIdx]; }
      else break;
    }
    return {
      poc: lo + (pocIdx + 0.5) * step,
      val: lo + lIdx * step,
      vah: lo + (rIdx + 1) * step,
      totalVol: totalVol
    };
  }
  function bcZone(lastClose, lr, vpvr) {
    if (!Number.isFinite(lastClose)) return "미확인";
    if (lr && Number.isFinite(lr.lowerEnd) && Number.isFinite(lr.upperEnd)) {
      if (lastClose <= lr.lowerEnd || (vpvr && lastClose <= vpvr.val)) return "C구간(과매도·하단)";
      if (lastClose >= lr.upperEnd || (vpvr && lastClose >= vpvr.vah)) return "A구간(과열·상단)";
      return "B구간(중립·매물대)";
    }
    if (vpvr) {
      if (lastClose <= vpvr.val) return "C구간(하단)";
      if (lastClose >= vpvr.vah) return "A구간(상단)";
      return "B구간(가치영역)";
    }
    return "미확인";
  }
  var api = {
    linregChannel: linregChannel, linregSeries: linregSeries,
    rsi: rsi, hma: hma, macdState: macdState, vwMacdState: vwMacdState,
    pivotDivergence: pivotDivergence, vpvrProfile: vpvrProfile, bcZone: bcZone
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  global.CobongChannel = api;
})(typeof window !== "undefined" ? window : globalThis);

/* ===== 38-vr-charts.js ===== */
// 38-vr-charts.js — 261222-INVEST-012 투자탭 VR 4종 차트 뷰 (READ_ONLY)
// 1) 계좌총액 vs 목표 계획선  2) TQQQ 평가액 vs Vmax·Vmin 밴드  3) 자산 비중 도넛  4) 적립식·거치식·인출식 마감 기록
// 계산은 전부 브라우저 안의 수식뿐(0토큰): V_next = V + Pool/G ± 적립/인출. 주문·실거래 연결 없음.
// 롤백: localStorage VR_CHART_V1 = "0" (또는 window.VR_CHART_V1 = 0) 이면 기존 VR 화면 그대로.
(function (global) {
  "use strict";
  var REC_KEY = "mw_vr_chart_rec_v1";
  var FLAG_KEY = "VR_CHART_V1";

  function num(v, d) { var n = Number(v); return isFinite(n) ? n : (d || 0); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function enabled() {
    try { if (global.VR_CHART_V1 === 0 || global.VR_CHART_V1 === "0" || global.VR_CHART_V1 === false) return false; } catch (e) {}
    try { if (global.localStorage && global.localStorage.getItem(FLAG_KEY) === "0") return false; } catch (e) {}
    return true;
  }
  function usd(n) { n = num(n); return (n < 0 ? "-$" : "$") + Math.abs(Math.round(n)).toLocaleString("en-US"); }
  function krw(n) { n = num(n); return (n < 0 ? "-₩" : "₩") + Math.abs(Math.round(n)).toLocaleString("ko-KR"); }
  function pct(n, d) { return num(n).toFixed(d == null ? 1 : d) + "%"; }

  // ── 순수 계산 ────────────────────────────────────────────────
  // 설정: {v,pool,g,band,deposit,mode,poolLimit}. 인출식은 deposit 을 인출액(양수)으로 보고 뺀다.
  function cycleDelta(mode, amount) {
    amount = Math.abs(num(amount));
    return mode === "인출식" ? -amount : mode === "적립식" ? amount : 0;
  }
  function bands(cfg) {
    var g = Math.max(1, num(cfg.g, 10)), band = Math.max(0, num(cfg.band, 15)) / 100;
    var vNext = num(cfg.v) + Math.max(0, num(cfg.pool)) / g + cycleDelta(cfg.mode, cfg.deposit);
    return { vNext: vNext, vmax: vNext * (1 + band), vmin: vNext * (1 - band) };
  }
  // 계획선: n 사이클 뒤 목표 계좌총액 = V_n + Pool_n. V 는 매 사이클 Pool/G 만큼 오르고 Pool 은 적립/인출만큼 변한다.
  function planLine(cfg, cycles) {
    var g = Math.max(1, num(cfg.g, 10)), v = num(cfg.v), p = Math.max(0, num(cfg.pool)), out = [];
    var d = cycleDelta(cfg.mode, cfg.deposit);
    for (var i = 0; i <= cycles; i++) {
      out.push({ i: i, v: v, pool: p, total: v + p });
      v = v + p / g;
      p = Math.max(0, p - p / g + d);
    }
    return out;
  }
  // 현재 총액이 계획선의 몇 주 지점인가. 양수 = 계획보다 빠름(주), 음수 = 늦음.
  function weeksAhead(plan, startIdx, total) {
    if (!plan.length) return 0;
    var cur = plan[Math.min(startIdx, plan.length - 1)].total;
    if (total === cur) return 0;
    var k = startIdx;
    if (total > cur) { while (k < plan.length - 1 && plan[k].total < total) k++; }
    else { while (k > 0 && plan[k].total > total) k--; }
    return (k - startIdx) * 2;
  }
  function summarize(rec, cfg, fx) {
    var list = rec.slice().sort(function (a, b) { return a.d < b.d ? -1 : a.d > b.d ? 1 : 0; });
    var last = list.length ? list[list.length - 1] : null;
    var prev = list.length > 1 ? list[list.length - 2] : null;
    var b = bands(cfg);
    var total = last ? num(last.total) : num(cfg.v) + num(cfg.pool);
    var tq = last ? num(last.tqqq) : num(cfg.curValue);
    var pool = last ? num(last.pool) : num(cfg.pool);
    var invested = last ? num(last.invested) : (num(cfg.v) + num(cfg.pool));
    var withdrawn = last ? num(last.withdrawn) : 0;
    var plan = planLine(cfg, Math.max(12, list.length + 6));
    var idx = Math.max(0, list.length - 1);
    var ahead = weeksAhead(plan, idx, total);
    var target = plan[Math.min(idx, plan.length - 1)].total;
    var profit = total + withdrawn - invested;
    var tot = tq + pool;
    return {
      list: list, last: last, bands: b, total: total, tqqq: tq, pool: pool, invested: invested, withdrawn: withdrawn,
      plan: plan, ahead: ahead, target: target, achieve: target > 0 ? total / target * 100 : 0,
      profit: profit, profitPct: invested > 0 ? profit / invested * 100 : 0,
      poolPct: tot > 0 ? pool / tot * 100 : 0, tqqqPct: tot > 0 ? tq / tot * 100 : 0,
      weekPL: prev ? total - num(prev.total) - 0 : 0,
      poolUsedPct: (last && num(cfg.pool) > 0) ? Math.max(0, Math.min(100, (1 - pool / num(cfg.pool)) * 100)) : 0,
      fx: fx
    };
  }

  // ── 저장 ────────────────────────────────────────────────
  function loadRec() {
    try { var a = JSON.parse(global.localStorage.getItem(REC_KEY) || "{}"); return { list: Array.isArray(a.list) ? a.list : [], fx: num(a.fx, 1400) || 1400 }; }
    catch (e) { return { list: [], fx: 1400 }; }
  }
  function saveRec(o) { try { global.localStorage.setItem(REC_KEY, JSON.stringify(o)); } catch (e) {} }

  // ── SVG 차트 ────────────────────────────────────────────────
  var W = 320, H = 170, PL = 40, PR = 8, PT = 10, PB = 22;
  function scale(min, max, a, b) { var r = max - min || 1; return function (x) { return a + (x - min) / r * (b - a); }; }
  function chartTotal(S) {
    var n = Math.max(S.list.length, 2), plan = S.plan.slice(0, Math.max(n, 8));
    var vals = plan.map(function (p) { return p.total; }).concat(S.list.map(function (r) { return num(r.total); }), S.list.map(function (r) { return num(r.invested); }));
    var mn = Math.min.apply(null, vals), mx = Math.max.apply(null, vals);
    if (mn === mx) { mn -= 1; mx += 1; }
    var pad = (mx - mn) * 0.1; mn -= pad; mx += pad;
    var xs = scale(0, plan.length - 1, PL, W - PR), ys = scale(mn, mx, H - PB, PT);
    var line = function (arr, key) { return arr.map(function (p, i) { return (i ? "L" : "M") + xs(i).toFixed(1) + " " + ys(num(p[key])).toFixed(1); }).join(" "); };
    var bars = S.list.map(function (r, i) { var h = (H - PB) - ys(mn + num(r.withdrawn)) ; return h > 0 ? '<rect x="' + (xs(i) - 3).toFixed(1) + '" y="' + (H - PB - h).toFixed(1) + '" width="6" height="' + h.toFixed(1) + '" fill="#d6a85c" opacity=".55"/>' : ""; }).join("");
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" class="vrc-svg" role="img" aria-label="계좌총액 대 목표 계획선">';
    s += '<line x1="' + PL + '" y1="' + (H - PB) + '" x2="' + (W - PR) + '" y2="' + (H - PB) + '" stroke="currentColor" opacity=".25"/>';
    s += '<text x="2" y="' + (PT + 8) + '" font-size="9" fill="currentColor" opacity=".7">' + esc(usd(mx)) + "</text>";
    s += '<text x="2" y="' + (H - PB) + '" font-size="9" fill="currentColor" opacity=".7">' + esc(usd(mn)) + "</text>";
    s += bars;
    s += '<path d="' + line(plan, "total") + '" fill="none" stroke="#8a6d3b" stroke-width="2" stroke-dasharray="5 3"/>';
    if (S.list.length) {
      s += '<path d="' + S.list.map(function (r, i) { return (i ? "L" : "M") + xs(i).toFixed(1) + " " + ys(num(r.total)).toFixed(1); }).join(" ") + '" fill="none" stroke="#2f8f5b" stroke-width="2.4"/>';
      s += '<path d="' + S.list.map(function (r, i) { return (i ? "L" : "M") + xs(i).toFixed(1) + " " + ys(num(r.invested)).toFixed(1); }).join(" ") + '" fill="none" stroke="#6b7bb0" stroke-width="1.4"/>';
    } else { s += '<text x="' + (W / 2) + '" y="' + (H / 2) + '" font-size="11" text-anchor="middle" fill="currentColor" opacity=".6">마감 기록을 추가하면 현재선이 그려져요</text>'; }
    s += "</svg>";
    return s;
  }
  function chartBand(S) {
    var b = S.bands, cur = S.tqqq;
    var mn = Math.min(b.vmin, cur) * 0.9, mx = Math.max(b.vmax, cur) * 1.08;
    if (mx <= mn) mx = mn + 1;
    var ys = scale(mn, mx, H - PB, PT);
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" class="vrc-svg" role="img" aria-label="TQQQ 평가액 대 Vmax Vmin 밴드">';
    s += '<rect x="' + PL + '" y="' + ys(b.vmax).toFixed(1) + '" width="' + (W - PL - PR) + '" height="' + Math.max(0, ys(b.vmin) - ys(b.vmax)).toFixed(1) + '" fill="#2f8f5b" opacity=".12"/>';
    [["Vmax", b.vmax, "#c0504d"], ["V", b.vNext, "#8a6d3b"], ["Vmin", b.vmin, "#3b6fb0"]].forEach(function (L) {
      var y = ys(L[1]).toFixed(1);
      s += '<line x1="' + PL + '" y1="' + y + '" x2="' + (W - PR) + '" y2="' + y + '" stroke="' + L[2] + '" stroke-width="1.6" stroke-dasharray="' + (L[0] === "V" ? "2 3" : "6 3") + '"/>';
      s += '<text x="2" y="' + (Number(y) + 3) + '" font-size="9" fill="' + L[2] + '">' + L[0] + "</text>";
      s += '<text x="' + (W - PR - 2) + '" y="' + (Number(y) - 3) + '" font-size="9" text-anchor="end" fill="' + L[2] + '">' + esc(usd(L[1])) + "</text>";
    });
    var cy = ys(cur).toFixed(1), inside = cur <= b.vmax && cur >= b.vmin;
    s += '<circle cx="' + (W / 2) + '" cy="' + cy + '" r="6" fill="' + (inside ? "#2f8f5b" : "#c0504d") + '" stroke="#fff" stroke-width="1.5"/>';
    s += '<text x="' + (W / 2 + 10) + '" y="' + (Number(cy) + 4) + '" font-size="10" font-weight="700" fill="currentColor">' + esc(usd(cur)) + "</text>";
    s += "</svg>";
    return s;
  }
  function chartDonut(S) {
    var R = 54, C = 2 * Math.PI * R, cx = 80, cy = 70;
    var tq = Math.max(0, Math.min(100, S.tqqqPct)), poolP = Math.max(0, Math.min(100, S.poolPct));
    var s = '<svg viewBox="0 0 160 140" class="vrc-svg vrc-donut" role="img" aria-label="Pool 대 TQQQ 자산 비중">';
    s += '<circle cx="' + cx + '" cy="' + cy + '" r="' + R + '" fill="none" stroke="#3b6fb0" stroke-width="16"/>';
    s += '<circle cx="' + cx + '" cy="' + cy + '" r="' + R + '" fill="none" stroke="#2f8f5b" stroke-width="16" stroke-dasharray="' + (C * tq / 100).toFixed(1) + " " + C.toFixed(1) + '" transform="rotate(-90 ' + cx + " " + cy + ')"/>';
    s += '<text x="' + cx + '" y="' + (cy - 8) + '" text-anchor="middle" font-size="16" font-weight="800" fill="currentColor">' + pct(S.achieve, 0) + "</text>";
    s += '<text x="' + cx + '" y="' + (cy + 4) + '" text-anchor="middle" font-size="8" fill="currentColor" opacity=".7">목표달성률</text>';
    s += '<text x="' + cx + '" y="' + (cy + 17) + '" text-anchor="middle" font-size="9" font-weight="700" fill="currentColor">' + esc(krw(S.total * S.fx)) + "</text>";
    s += '<text x="' + cx + '" y="' + (cy + 28) + '" text-anchor="middle" font-size="8" fill="currentColor" opacity=".8">주간 ' + esc(krw(S.weekPL * S.fx)) + "</text>";
    s += "</svg>";
    return s + '<div class="vrc-leg"><i style="background:#2f8f5b"></i>TQQQ ' + pct(tq) + ' <i style="background:#3b6fb0"></i>Pool ' + pct(poolP) + "</div>";
  }

  // ── 화면 ────────────────────────────────────────────────
  function css() {
    return "<style>.vrc-wrap{margin-top:12px}.vrc-svg{width:100%;height:auto;color:var(--txt,#3d3427);display:block}.vrc-donut{max-width:200px;margin:0 auto}" +
      ".vrc-leg{text-align:center;font-size:12px;margin-top:4px}.vrc-leg i{display:inline-block;width:9px;height:9px;border-radius:50%;margin:0 4px 0 8px}" +
      ".vrc-kpis{display:grid;grid-template-columns:repeat(2,1fr);gap:6px;margin-top:8px;font-size:12px}.vrc-kpis div{background:rgba(138,109,59,.08);border-radius:8px;padding:6px 8px}" +
      ".vrc-kpis small{display:block;opacity:.7}.vrc-kpis b{font-size:13px}.vrc-in{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin:8px 0}.vrc-in input{width:100%;min-width:0}" +
      ".vrc-up{color:#2f8f5b}.vrc-down{color:#c0504d}.vrc-note{font-size:11px;opacity:.7;margin-top:6px}</style>";
  }
  function chartsHtml() {
    var st = (typeof INV !== "undefined" && INV && INV.S) ? INV.S : {};
    var vr = (st.vr && typeof st.vr === "object") ? st.vr : {};
    var mode = (st.cfg && st.cfg.mode) || "거치식";
    var store = loadRec();
    var cfg = { v: vr.v, pool: vr.pool, g: vr.g, band: vr.band, deposit: vr.deposit, mode: mode, poolLimit: vr.poolLimit, curValue: vr.curValue };
    var S = summarize(store.list, cfg, store.fx);
    var aheadTxt = S.list.length ? (S.ahead === 0 ? "계획과 같아요" : (S.ahead > 0 ? '<span class="vrc-up">계획보다 ' + S.ahead + "주 빠름</span>" : '<span class="vrc-down">계획보다 ' + Math.abs(S.ahead) + "주 늦음</span>")) : "기록 필요";
    var today = new Date().toISOString().slice(0, 10);
    var rows = S.list.slice().reverse().slice(0, 8).map(function (r) {
      return "<tr><td>" + esc(r.d) + "</td><td>" + usd(r.total) + "</td><td>" + usd(r.tqqq) + "</td><td>" + usd(r.pool) + '</td><td><button class="btn sm ghost" data-act="vrcDel:' + esc(r.d) + '">삭제</button></td></tr>';
    }).join("");
    var modeLbl = mode === "적립식" ? "적립액" : mode === "인출식" ? "누적 인출액" : "";
    return css() + '<div class="vrc-wrap" id="vrcCharts">' +
      '<div class="card"><h2>① 계좌총액 vs 목표 계획선 <span class="tag ok">' + esc(mode) + "</span></h2>" + chartTotal(S) +
      '<div class="vrc-note">점선=목표 계획선(V+Pool) · 초록=현재 계좌총액 · 파랑=투자원금 · 노란 막대=누적 인출액</div>' +
      '<div class="vrc-kpis"><div><small>현재 G값</small><b>/' + esc(num(vr.g, 10)) + "</b></div>" +
      "<div><small>Pool 소진한도</small><b>" + pct(S.poolUsedPct, 0) + " / " + esc(num(vr.poolLimit, 50)) + "%</b></div>" +
      "<div><small>투자수익률</small><b>" + pct(S.profitPct) + "</b></div>" +
      "<div><small>투자수익금</small><b>" + usd(S.profit) + " · " + krw(S.profit * S.fx) + "</b></div>" +
      '<div style="grid-column:1/3"><small>현재 계획 대비</small><b>' + aheadTxt + "</b></div></div></div>" +
      '<div class="card"><h2>② TQQQ 평가액 vs Vmax · Vmin 밴드</h2>' + chartBand(S) +
      '<div class="vrc-note">다음 V ' + usd(S.bands.vNext) + " · 밴드 ±" + esc(num(vr.band, 15)) + "% · 평가액은 마감 기록의 TQQQ 값(없으면 VR 입력칸의 현재 평가금)</div></div>" +
      '<div class="card"><h2>③ 자산 비중 (Pool vs TQQQ)</h2>' + chartDonut(S) + "</div>" +
      '<div class="card"><h2>④ 마감 기록 <span class="hint">' + esc(mode) + (modeLbl ? " · " + modeLbl : "") + "</span></h2>" +
      '<div class="row">' + ["적립식", "거치식", "인출식"].map(function (m) { return '<button class="btn sm ' + (mode === m ? "" : "ghost") + '" data-act="vrMode:' + m + ":" + ({ "적립식": 75, "거치식": 50, "인출식": 25 })[m] + '">' + m + "</button>"; }).join("") + "</div>" +
      '<div class="vrc-in"><input type="date" id="vrcD" value="' + today + '"><input type="number" inputmode="decimal" id="vrcTotal" placeholder="계좌총액 $">' +
      '<input type="number" inputmode="decimal" id="vrcTq" placeholder="TQQQ 평가액 $"><input type="number" inputmode="decimal" id="vrcPool" placeholder="Pool $">' +
      '<input type="number" inputmode="decimal" id="vrcInv" placeholder="투자원금 $"><input type="number" inputmode="decimal" id="vrcWd" placeholder="누적 인출 $"></div>' +
      '<div class="row"><button class="btn sm" data-act="vrcAdd">마감 기록 추가</button><label style="font-size:12px;margin-left:8px">환율 ₩<input type="number" id="vrcFx" value="' + esc(store.fx) + '" style="width:80px" data-act="vrcFx"></label><button class="btn sm ghost" data-act="vrcFx">환율 저장</button></div>' +
      (rows ? '<table style="margin-top:8px"><tr><th>마감일</th><th>총액</th><th>TQQQ</th><th>Pool</th><th></th></tr>' + rows + "</table>" : '<div class="empty">아직 마감 기록이 없어요. 주간·월간 마감 때 위 칸을 채워 추가하세요.</div>') +
      '<div class="vrc-note">이 화면은 읽기 전용 계산이에요. 주문·매매는 연결되어 있지 않아요. (끄기: localStorage VR_CHART_V1=0)</div></div></div>';
  }

  // ── 기존 VR 화면에 붙이기 (VR_CHART_V1=0 이면 그대로) ──────────
  try {
    if (typeof renderVR === "function" && !renderVR.__vrcWrapped) {
      var _orig = renderVR;
      var wrapped = function () {
        var base = _orig.apply(this, arguments);
        if (!enabled()) return base;
        try { return base + chartsHtml(); } catch (e) { return base; }
      };
      wrapped.__vrcWrapped = true;
      renderVR = wrapped;
    }
  } catch (e) {}

  function val(id) { try { return document.getElementById(id).value; } catch (e) { return ""; } }
  function redo() { try { if (typeof render === "function") render(); } catch (e) {} }
  if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") Object.assign(ACT, {
    vrcAdd: function () {
      var d = String(val("vrcD")).slice(0, 10);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(d)) { try { toast("마감일을 확인하세요"); } catch (e) {} return; }
      var total = num(val("vrcTotal")), tq = num(val("vrcTq")), pool = num(val("vrcPool"));
      if (!(total > 0) && (tq > 0 || pool > 0)) total = tq + pool;
      if (!(total > 0)) { try { toast("계좌총액을 입력하세요"); } catch (e) {} return; }
      var o = loadRec();
      o.list = o.list.filter(function (r) { return r.d !== d; });
      o.list.push({ d: d, total: total, tqqq: tq, pool: pool, invested: num(val("vrcInv")), withdrawn: Math.max(0, num(val("vrcWd"))) });
      saveRec(o); redo();
    },
    vrcDel: function (b) {
      var d = String((b && b.dataset && b.dataset.act) || "").slice(7);
      var o = loadRec(); o.list = o.list.filter(function (r) { return r.d !== d; }); saveRec(o); redo();
    },
    vrcFx: function () {
      var fx = num(val("vrcFx"), 0);
      if (!(fx > 100 && fx < 10000)) { try { toast("환율 범위를 확인하세요"); } catch (e) {} return; }
      var o = loadRec(); o.fx = fx; saveRec(o); redo();
    }
  });

  global.VRCharts = { enabled: enabled, bands: bands, planLine: planLine, weeksAhead: weeksAhead, summarize: summarize, chartsHtml: chartsHtml };
})(typeof window !== "undefined" ? window : globalThis);

/* ===== 39-five-checklist.js ===== */
/* ===== 39-five-checklist.js — 261222-INVEST-015 투자앱 5대장 실전 체크리스트 & 1페이지 요약 뷰 (READ_ONLY) ===== */
(function (global) {
  "use strict";

  var STORE_KEY = "mw_five_checklist_v1";

  var FIVE_MASTERS = [
    {
      id: "ziten",
      step: 1,
      name: "지텐",
      role: "큰 판 · 거시 환경",
      headline: "유동성·금리·유가·김프/펀딩비로 위험선호/회피 판별",
      checklistTitle: "Step 1 [지텐] 큰 판 (유동성·금리·유가·김프/펀딩비)",
      checklistDesc: "거시 유동성, 금리·달러 방향, 유가·지정학 변수, 김프·선물 펀딩비 과열 여부를 먼저 점검한다.",
      rules: [
        "근거 없는 물타기 절대 금지 — 진입 근거 훼손 시 계획된 손절 실행",
        "손익비 1:1.5 미만 진입 금지 — 기대 수익폭이 손절폭보다 큰 자리만 대응",
        "차트 + 보조지표 크로스체크 — 이평선 형태와 RSI·MACD 다이버전스, VWAP 위치 동시 확인",
        "자산 배분·현금 비중 준수 — 단일 종목 최대 15~20% 제한, 예비 현금 20% 상시 확보"
      ],
      watchPoints: [
        "금리·달러·BTC 도미넌스 방향 일치 여부",
        "김프·선물 펀딩비 과열 시 레버리지 축소",
        "실물 재고·유가 급변 시 인플레이션 압력 점검"
      ],
      forbidden: "거시 역풍(금리 급등·유동성 축소) 구간에서 근거 없이 레버리지 물타기 금지"
    },
    {
      id: "asset2",
      step: 2,
      name: "자산제곱",
      role: "기관 · 자금 흐름",
      headline: "외인·기관 수급과 주요 일정(D-Day)으로 자금 쏠림 추적",
      checklistTitle: "Step 2 [자산제곱] 기관·자금 흐름",
      checklistDesc: "외인·기관 동반 순매수, 밸류·수급·모멘텀 스코어, 주요 실적·정책 캘린더 일정을 확인한다.",
      rules: [
        "외인·기관 동반 순매수 유입 섹터 및 주도주 우선 선별",
        "수급 쏠림 후 거래량 마름(횡보) 구간에서 눌림 타점 대기",
        "실적·정책·컨퍼런스(D-Day) 일정과 지정학 캘린더 동시 체크",
        "단독 저평가(가치함정)보다 이익 성장·가이던스 상향 동반 여부 확인"
      ],
      watchPoints: [
        "기관 목표가 상향 + 수급 유입 동시 발생 여부",
        "이벤트(신제품·수주·정책) 연기 가능성 대비 비중 조절",
        "주도주 꺾임 시 후발주만 오르는 순환매 막바지 경계"
      ],
      forbidden: "수급 뒷받침 없는 테마 단기 급등 추격 및 재료 발표 직전 과도한 몰빵 금지"
    },
    {
      id: "kobong",
      step: 3,
      name: "코봉",
      role: "본류 · 자리 · 트리거 · 격리",
      headline: "본류(SMMA 50·200) → 자리(B/C구간·VPVR·OI) → 15분봉 마감 → Isolated & SL",
      checklistTitle: "Step 3 [코봉] 본류(SMMA 50·200) → 자리(B/C·VPVR·OI) → 15분봉 마감 → Isolated & SL",
      checklistDesc: "상위 본류 방향을 먼저 정하고, B/C구간·VPVR·OI 정합성이 맞는 자리에서 15분봉 몸통 마감 트리거로만 진입한다.",
      rules: [
        "본류 확인: SMMA 50·200, HMA 55, 이중 선형회귀 채널(100, ±2σ) 추세 정렬 확인",
        "자리 분리: A구간(확인대 선진입 금지) → B구간(1차 경로) · C구간(본류 본진) · VPVR(POC/VAH/VAL) · OI/CVD 정합성",
        "진입 트리거: 15분봉 몸통 안착/이탈 마감 + VW-MACD(12/26/10) 플립·RSI12 다이버전스 확인",
        "리스크 원칙: 크로스 배제, Isolated(격리) + 진입 전 SL 입력 + 1차 익절 시 반익반본, 1회 손실 잔고 2% 이내"
      ],
      watchPoints: [
        "꼬리 달림만으로 돌파 인정 금지(몸통 마감 필수)",
        "OI 증가(신규 유입) vs 감소(청산 정리)와 CVD 방향 일치 여부",
        "재터치 → 몸통 회복 실패 → 종가 아래 마감 4단계 재저항 확인"
      ],
      forbidden: "크로스 모드 사용, SL 미입력 진입, 물타기(마틴게일), A구간 선진입 절대 금지"
    },
    {
      id: "onepunch",
      step: 4,
      name: "원펀치 0.875",
      role: "분할 비중 · 생존 원칙",
      headline: "피보나치 0.875/0.625 대기 + 1회 손실 원금 1% 고정으로 생존 확보",
      checklistTitle: "Step 4 [원펀치 0.875] 분할 비중·생존 원칙",
      checklistDesc: "1차 상승 후 조정 자리에서 분할 비중을 지키고, 손절 한도(원금 1%)를 먼저 고정한 뒤 진입한다.",
      rules: [
        "1차 상승 → 조정 → 2차 상승 종목만 선정, 피보나치 0.875 / 0.625 대기선 확인",
        "1회 손실 한도 원금 1% 이내 고정 (손절가 하향 이동·물타기 절대 금지)",
        "목표가 도달 시 1차 50% 분할 청산 후 잔여 물량 단계별 청산",
        "무한매수(40분할)·VR 5.0(2주 ±15% 밴드·Pool 한도 적립75/거치50/인출25%)과 계좌·비중 분리"
      ],
      watchPoints: [
        "1회 매수금이 분할 규칙(예: 40분할) 및 최소 주문 단위와 맞는지",
        "VR 5.0 운용 시 Pool 사용 한도(적립75/거치50/인출25%) 준수 여부",
        "레버리지 ETF(TQQQ·SOXL) 비중 과다 시 예비 현금 확보"
      ],
      forbidden: "손절선 뒤로 미루기, 감정적 추가 매수, VR·무매·단타 자금 뒤섞기 금지"
    },
    {
      id: "chabun",
      step: 5,
      name: "차분남",
      role: "1년 실전 복기 사례",
      headline: "상위봉(1H·4H) 매물대 + 거래량 리테스트 확인 후 R:R 1:2 이상만 대응",
      checklistTitle: "Step 5 [차분남] 1년 실전 복기 사례 참고",
      checklistDesc: "지지·저항 단순 터치 진입을 피하고, 상위봉 매물대와 거래량 리테스트를 확인한 복기 사례 기준으로 점검한다.",
      rules: [
        "지지선·저항선 단순 도달 진입 금지 — 거래량 실린 캔들 마감 또는 리테스트 확인 후 진입",
        "상위 시간봉(1H·4H) 매물대 우선 해석 후 단기 타점 조율",
        "목표가·손절가 사전 설정 — 최소 손익비(R:R) 1:2 이상 구간 위주 대응",
        "144건 복기 사례 흐름: 진입 시나리오 → 리테스트·거래량 확인 → 목표 매물대 도달 시 전량/분할 익절"
      ],
      watchPoints: [
        "예시 복기(BTC): 89K 조정 후 91K 횡보·저점 리테스트 거래량 확인 → 91.6K 매물대 도달 청산",
        "진입 전 시나리오(어디가 깨지면 틀렸는지) 문장으로 먼저 적기",
        "익절·손절 후 결과와 근거를 기록 탭에 남겨 다음 복기에 반영"
      ],
      forbidden: "리테스트·거래량 확인 없는 성급한 진입 및 손익비 1:2 미만 구간 무리한 대응 금지"
    }
  ];

  function loadState() {
    try {
      var raw = global.localStorage && global.localStorage.getItem(STORE_KEY);
      if (!raw) return { checks: {}, activeId: "ziten" };
      var parsed = JSON.parse(raw);
      return {
        checks: (parsed && parsed.checks && typeof parsed.checks === "object") ? parsed.checks : {},
        activeId: (parsed && typeof parsed.activeId === "string" && FIVE_MASTERS.some(function (m) { return m.id === parsed.activeId; })) ? parsed.activeId : "ziten"
      };
    } catch (e) {
      return { checks: {}, activeId: "ziten" };
    }
  }

  function saveState(st) {
    try {
      if (global.localStorage) global.localStorage.setItem(STORE_KEY, JSON.stringify(st));
    } catch (e) { /* noop */ }
  }

  function renderFiveChecklist() {
    var st = loadState();
    var doneCount = FIVE_MASTERS.filter(function (m) { return !!st.checks[m.id]; }).length;
    var active = FIVE_MASTERS.filter(function (m) { return m.id === st.activeId; })[0] || FIVE_MASTERS[0];
    var pctDone = Math.round((doneCount / FIVE_MASTERS.length) * 100);

    var stepsHtml = FIVE_MASTERS.map(function (m) {
      var checked = !!st.checks[m.id];
      return (
        '<div style="display:flex;align-items:flex-start;gap:10px;padding:10px 0;border-top:1px solid var(--line)">' +
          '<button type="button" class="btn sm ' + (checked ? "" : "ghost") + '" data-act="fiveToggle:' + m.id + '" aria-pressed="' + (checked ? "true" : "false") + '" style="flex:0 0 auto;min-width:56px">' +
            (checked ? "✓ 완료" : "Step " + m.step) +
          '</button>' +
          '<div style="flex:1;min-width:0">' +
            '<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap">' +
              '<b style="font-size:13.5px">' + esc(m.checklistTitle) + '</b>' +
              '<button type="button" class="btn sm ghost" data-act="fiveSelect:' + m.id + '" style="min-height:36px;padding:4px 10px;font-size:12px">요약 보기</button>' +
            '</div>' +
            '<div class="note" style="margin:4px 0 0">' + esc(m.checklistDesc) + '</div>' +
          '</div>' +
        '</div>'
      );
    }).join("");

    var tabsHtml = FIVE_MASTERS.map(function (m) {
      var on = m.id === active.id;
      return '<button type="button" class="btn sm ' + (on ? "" : "ghost") + '" data-act="fiveSelect:' + m.id + '">' + m.step + '. ' + esc(m.name) + '</button>';
    }).join("");

    var rulesHtml = active.rules.map(function (r) {
      return '<li style="margin:4px 0">' + esc(r) + '</li>';
    }).join("");

    var watchHtml = active.watchPoints.map(function (w) {
      return '<li style="margin:4px 0">' + esc(w) + '</li>';
    }).join("");

    return (
      '<div class="card">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">' +
          '<h2 style="margin:0">5대장 실전 체크리스트 <span class="tag ok">READ_ONLY</span></h2>' +
          '<button type="button" class="btn sm ghost" data-act="fiveReset">체크 초기화</button>' +
        '</div>' +
        '<div class="note" style="margin:6px 0 8px">지텐 → 자산제곱 → 코봉 → 원펀치 0.875 → 차분남 순서로 진입 전 5단계를 점검해요. (진행률 <b>' + doneCount + '/' + FIVE_MASTERS.length + ' · ' + pctDone + '%</b>)</div>' +
        '<div style="height:8px;border-radius:999px;background:var(--ghost-bg);overflow:hidden;margin-bottom:8px">' +
          '<div style="height:100%;width:' + pctDone + '%;background:var(--acc);transition:width .2s"></div>' +
        '</div>' +
        stepsHtml +
      '</div>' +

      '<div class="card" style="margin-top:11px">' +
        '<h2>5대장 핵심 1페이지 요약 <span class="hint">' + esc(active.role) + '</span></h2>' +
        '<div class="row" style="margin:6px 0 10px;flex-wrap:wrap;gap:6px">' + tabsHtml + '</div>' +
        '<div style="padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:var(--inp-bg)">' +
          '<div style="font-size:15px;font-weight:700;margin-bottom:4px">Step ' + active.step + ' · ' + esc(active.name) + '</div>' +
          '<div class="note" style="margin:0 0 8px;color:var(--tx)">' + esc(active.headline) + '</div>' +
          '<div style="font-size:13px;font-weight:700;margin:8px 0 4px">핵심 원칙</div>' +
          '<ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.55">' + rulesHtml + '</ul>' +
          '<div style="font-size:13px;font-weight:700;margin:10px 0 4px">실전 점검 포인트</div>' +
          '<ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.55">' + watchHtml + '</ul>' +
          '<div class="warn" style="margin-top:10px;padding:8px 10px;border-radius:8px;font-size:12.5px">금지 규칙: ' + esc(active.forbidden) + '</div>' +
        '</div>' +
      '</div>' +

      '<div class="card" style="margin-top:11px">' +
        '<h2>차트 오버레이 · 전략 화면 연결 <span class="hint">INVEST-001 · INVEST-012</span></h2>' +
        '<div class="note" style="margin:4px 0 10px">코봉 B/C구간·VW-MACD·VPVR 차트 오버레이(INVEST-001)와 VR 4종 차트(INVEST-012)로 바로 이동해요.</div>' +
        '<div class="row" style="flex-wrap:wrap;gap:8px">' +
          '<button type="button" class="btn sm" data-act="fiveOpenChartCobong">📈 차트 + 코봉 오버레이(B/C·VW-MACD·VPVR)</button>' +
          '<button type="button" class="btn sm ghost" data-act="fiveOpenVrCharts">📊 VR 5.0 · 4종 차트</button>' +
          '<button type="button" class="btn sm ghost" data-act="fiveOpenCalc">🧮 오늘의 주문 · 원펀치 점검</button>' +
        '</div>' +
      '</div>'
    );
  }

  global.renderFiveChecklist = renderFiveChecklist;

  if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") {
    Object.assign(ACT, {
      fiveToggle: function (btn) {
        if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
        var id = btn.dataset.act.split(":")[1] || "";
        if (!FIVE_MASTERS.some(function (m) { return m.id === id; })) return;
        var st = loadState();
        st.checks[id] = !st.checks[id];
        st.activeId = id;
        saveState(st);
        if (typeof render === "function") render();
      },
      fiveSelect: function (btn) {
        if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
        var id = btn.dataset.act.split(":")[1] || "";
        if (!FIVE_MASTERS.some(function (m) { return m.id === id; })) return;
        var st = loadState();
        st.activeId = id;
        saveState(st);
        if (typeof render === "function") render();
      },
      fiveReset: function () {
        var st = loadState();
        st.checks = {};
        saveState(st);
        if (typeof toast === "function") toast("5대장 체크리스트를 초기화했어요");
        if (typeof render === "function") render();
      },
      fiveOpenChartCobong: function () {
        if (typeof INV !== "undefined" && INV && typeof INV.set === "function") {
          INV.set("tab", "chart");
        }
        if (typeof render === "function") render();
        setTimeout(function () {
          if (global.INV_CHART_LWC && typeof global.INV_CHART_LWC.setCobong === "function") {
            global.INV_CHART_LWC.setCobong(true);
          }
        }, 120);
      },
      fiveOpenVrCharts: function () {
        if (typeof INV !== "undefined" && INV && typeof INV.set === "function") {
          INV.set("tab", "strategy");
          INV.set("stab", "vr");
        }
        if (typeof render === "function") render();
      },
      fiveOpenCalc: function () {
        if (typeof INV !== "undefined" && INV && typeof INV.set === "function") {
          INV.set("tab", "strategy");
          INV.set("stab", "calc");
        }
        if (typeof render === "function") render();
      }
    });
  }
})(typeof window !== "undefined" ? window : this);

/* ===== 39-uga-v6.js ===== */
// 39-uga-v6.js — 261222-INVEST-013 [투자] UGA FINAL v6 파인스크립트 피보나치 피벗·상태엔진 차트 반영 (READ_ONLY)
// 원본: NAS "UGA  FINAL v6 – Structure + STATE Engine.txt" (Pine v6, 840줄)
// 원본 Pine 의 기능 스펙만 일반 수식으로 재구현했다. 주문·매매 연결 없음(READ_ONLY).
// - 피보나치 피벗: 1·2·3·5·8·13·21·34 봉 좌우 대칭 pivot high/low
// - Structure: 최근 pivot 으로 만든 추세선을 종가가 뚫으면 long/short 신호, 구조 저점/고점 갱신
// - STATE ENGINE: CONTEXT→TREND→WEAKENING→PULLBACK→STRUCTURE_FAIL→ENTRY (HTF·MACD·RSI·Stoch·SAR·OBV)
// - HMA 21/34 리본·기울기 필터(trendState 1/2/-1/-2/0)
// 값방어: 비유한값·자료 부족·0 나눗셈에서는 null/빈 결과를 돌려 화면이 죽지 않게 한다.
// 롤백: localStorage UGA_V6_V1 = "0" (또는 window.UGA_V6_V1 = 0) 이면 계산·표시를 모두 끈다.
(function (global) {
  "use strict";
  var FLAG_KEY = "UGA_V6_V1";

  function enabled() {
    try { if (global.UGA_V6_V1 === 0 || global.UGA_V6_V1 === "0" || global.UGA_V6_V1 === false) return false; } catch (e) {}
    try { if (global.localStorage && global.localStorage.getItem(FLAG_KEY) === "0") return false; } catch (e) {}
    return true;
  }
  function num(v, d) { var n = Number(v); return Number.isFinite(n) ? n : d; }
  function clean(values) {
    if (!Array.isArray(values)) return [];
    return values.map(function (v) { var n = Number(v); return Number.isFinite(n) ? n : null; });
  }
  function sma(values, len) {
    var v = clean(values), out = new Array(v.length).fill(null), sum = 0, cnt = 0;
    len = Math.max(1, Math.floor(len) || 1);
    for (var i = 0; i < v.length; i++) {
      if (v[i] === null) { sum = 0; cnt = 0; continue; }
      sum += v[i]; cnt++;
      if (cnt > len) { sum -= v[i - len]; cnt = len; }
      if (cnt === len) out[i] = sum / len;
    }
    return out;
  }
  function ema(values, len) {
    var v = clean(values), out = new Array(v.length).fill(null);
    len = Math.max(1, Math.floor(len) || 1);
    var k = 2 / (len + 1), prev = null, seed = 0, cnt = 0;
    for (var i = 0; i < v.length; i++) {
      if (v[i] === null) continue;
      if (prev === null) { seed += v[i]; cnt++; if (cnt === len) { prev = seed / len; out[i] = prev; } }
      else { prev = v[i] * k + prev * (1 - k); out[i] = prev; }
    }
    return out;
  }
  function wma(values, len) {
    len = Math.max(1, Math.floor(len) || 1);
    var v = clean(values), out = new Array(v.length).fill(null), wsum = len * (len + 1) / 2;
    for (var i = len - 1; i < v.length; i++) {
      var acc = 0, ok = true;
      for (var k = 0; k < len; k++) { var x = v[i - k]; if (x === null) { ok = false; break; } acc += x * (len - k); }
      if (ok) out[i] = acc / wsum;
    }
    return out;
  }
  function hma(values, len) {
    len = Math.max(2, Math.floor(len) || 21);
    var v = clean(values), half = Math.max(1, Math.floor(len / 2)), sq = Math.max(1, Math.round(Math.sqrt(len)));
    var w1 = wma(v, half), w2 = wma(v, len), diff = new Array(v.length).fill(null);
    for (var i = 0; i < v.length; i++) if (w1[i] !== null && w2[i] !== null) diff[i] = 2 * w1[i] - w2[i];
    return wma(diff, sq);
  }
  function rsi(closes, len) {
    len = Math.max(1, Math.floor(len) || 14);
    var v = clean(closes), out = new Array(v.length).fill(null);
    if (v.length <= len) return out;
    var gain = 0, loss = 0, i;
    for (i = 1; i <= len; i++) { if (v[i] === null || v[i - 1] === null) return out; var d = v[i] - v[i - 1]; if (d >= 0) gain += d; else loss -= d; }
    gain /= len; loss /= len;
    out[len] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    for (var j = len + 1; j < v.length; j++) {
      if (v[j] === null || v[j - 1] === null) continue;
      var dd = v[j] - v[j - 1];
      gain = (gain * (len - 1) + Math.max(dd, 0)) / len;
      loss = (loss * (len - 1) + Math.max(-dd, 0)) / len;
      out[j] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    }
    return out;
  }
  function stoch(hs, ls, cs, len) {
    len = Math.max(1, Math.floor(len) || 14);
    var h = clean(hs), l = clean(ls), c = clean(cs), out = new Array(c.length).fill(null);
    for (var i = len - 1; i < c.length; i++) {
      var hh = -Infinity, ll = Infinity, ok = true;
      for (var k = i - len + 1; k <= i; k++) {
        if (h[k] === null || l[k] === null) { ok = false; break; }
        if (h[k] > hh) hh = h[k]; if (l[k] < ll) ll = l[k];
      }
      if (!ok || c[i] === null) continue;
      out[i] = hh === ll ? 50 : ((c[i] - ll) / (hh - ll)) * 100;
    }
    return out;
  }
  // Parabolic SAR (Pine ta.sar(0.02, 0.02, 0.2))
  function sar(hs, ls, step, maxStep) {
    step = step || 0.02; maxStep = maxStep || 0.2;
    var h = clean(hs), l = clean(ls), out = new Array(h.length).fill(null);
    if (h.length < 2) return out;
    var up = h[1] >= h[0], af = step, ep = up ? h[1] : l[1], s = up ? l[0] : h[0];
    out[1] = s;
    for (var i = 2; i < h.length; i++) {
      if (h[i] === null || l[i] === null) { out[i] = s; continue; }
      s = s + af * (ep - s);
      if (up) {
        if (l[i] < s) { up = false; s = ep; ep = l[i]; af = step; }
        else { if (h[i] > ep) { ep = h[i]; af = Math.min(maxStep, af + step); } s = Math.min(s, l[i - 1], l[i]); }
      } else {
        if (h[i] > s) { up = true; s = ep; ep = h[i]; af = step; }
        else { if (l[i] < ep) { ep = l[i]; af = Math.min(maxStep, af + step); } s = Math.max(s, h[i - 1], h[i]); }
      }
      out[i] = s;
    }
    return out;
  }
  function atr(hs, ls, cs, len) {
    var h = clean(hs), l = clean(ls), c = clean(cs), tr = new Array(c.length).fill(null);
    for (var i = 0; i < c.length; i++) {
      if (h[i] === null || l[i] === null) continue;
      var pc = i > 0 && c[i - 1] !== null ? c[i - 1] : c[i];
      tr[i] = Math.max(h[i] - l[i], Math.abs(h[i] - pc), Math.abs(l[i] - pc));
    }
    return ema(tr, len || 14);
  }
  function macd(closes, fast, slow, sig) {
    fast = fast || 21; slow = slow || 34; sig = sig || 21;
    var v = clean(closes), ef = ema(v, fast), es = ema(v, slow);
    var line = v.map(function (_, i) { return ef[i] !== null && es[i] !== null ? ef[i] - es[i] : null; });
    var signal = ema(line.map(function (x) { return x === null ? NaN : x; }), sig);
    var hist = line.map(function (x, i) { return x !== null && signal[i] !== null ? x - signal[i] : null; });
    return { line: line, signal: signal, hist: hist };
  }
  function obvSeries(cs, vs) {
    var c = clean(cs), v = clean(vs), out = new Array(c.length).fill(null), acc = 0;
    for (var i = 0; i < c.length; i++) {
      if (c[i] === null) continue;
      var vol = v[i] === null ? 0 : v[i];
      if (i === 0 || c[i - 1] === null) acc = vol;
      else acc = c[i] > c[i - 1] ? acc + vol : (c[i] < c[i - 1] ? acc - vol : acc);
      out[i] = acc;
    }
    return out;
  }

  var PIVOTS = [1, 2, 3, 5, 8, 13, 21, 34];

  // pivot high/low: bar i 의 high 가 [i-k, i+k] 구간 최고(최저)이면 pivot. 확인 시점은 i+k.
  function pivotsAt(bars, k) {
    var n = bars.length, ph = new Array(n).fill(null), pl = new Array(n).fill(null);
    for (var i = k; i + k < n; i++) {
      var h = bars[i].high, l = bars[i].low, isH = true, isL = true;
      if (!(h > 0) || !(l > 0)) continue;
      for (var j = i - k; j <= i + k; j++) {
        var hj = bars[j].high, lj = bars[j].low;
        if (j === i) continue;
        if (!(hj > 0) || hj >= h) isH = false;
        if (!(lj > 0) || lj <= l) isL = false;
        if (!isH && !isL) break;
      }
      if (isH) ph[i] = h;
      if (isL) pl[i] = l;
    }
    return { ph: ph, pl: pl };
  }
  function pivotTable(bars) {
    var out = { ph: {}, pl: {} };
    for (var p = 0; p < PIVOTS.length; p++) {
      var k = PIVOTS[p], a = pivotsAt(bars, k);
      var lastH = null, lastL = null;
      for (var i = a.ph.length - 1; i >= 0; i--) { if (a.ph[i] !== null) { lastH = { index: i, price: a.ph[i] }; break; } }
      for (var j = a.pl.length - 1; j >= 0; j--) { if (a.pl[j] !== null) { lastL = { index: j, price: a.pl[j] }; break; } }
      out.ph[k] = { series: a.ph, last: lastH };
      out.pl[k] = { series: a.pl, last: lastL };
    }
    return out;
  }

  // Structure 엔진: 매 봉 '확인된' pivot 중 가장 작은 k 부터 채택해 추세선을 다시 긋고 종가가 뚫으면 신호.
  function structure(bars) {
    var n = bars.length, tabs = pivotTable(bars);
    var state = 0, longS = [], shortS = [], signals = [];
    var structLower = null, structUpper = null;
    var lastLongPrice = null, lastShortPrice = null;
    var prevBase = null, prevClose = null;
    var lastStruct = { state: 0, longSignal: false, shortSignal: false, structLower: null, structUpper: null, structMid: null };
    var structLowArr = new Array(n).fill(null), structHighArr = new Array(n).fill(null);
    for (var i = 0; i < n; i++) {
      var basePrice = null, baseBar = -1, p, k;
      for (p = 0; p < PIVOTS.length; p++) { // ta.pivothigh(high, k, k) 는 bar i 에서 i-k 가 pivot 이면 non-na
        k = PIVOTS[p];
        if (i - k >= 0 && tabs.ph[k].series[i - k] !== null) { basePrice = tabs.ph[k].series[i - k]; baseBar = i - k; break; }
      }
      if (state >= 0) {
        for (p = 0; p < PIVOTS.length; p++) {
          k = PIVOTS[p];
          if (i - k >= 0 && tabs.pl[k].series[i - k] !== null) { basePrice = tabs.pl[k].series[i - k]; baseBar = i - k; break; }
        }
      }
      var tl = null;
      if (prevBase !== null && i - 1 > prevBase.bar) {
        tl = prevBase.price + (prevClose - prevBase.price) * (i - prevBase.bar) / ((i - 1) - prevBase.bar);
      } else if (prevClose !== null) tl = prevClose;
      var longSignal = false, shortSignal = false, close = bars[i].close;
      if (tl !== null && Number.isFinite(close)) {
        if (state <= 0 && close > tl) { longSignal = true; state = 1; }
        else if (state >= 0 && close < tl) { shortSignal = true; state = -1; }
      }
      if (longSignal) structLower = bars[i].low;
      if (shortSignal) structUpper = bars[i].high;
      var size = null;
      if (longSignal) { size = (lastLongPrice === null || close < lastLongPrice) ? "large" : "small"; lastLongPrice = close; }
      if (shortSignal) { size = (lastShortPrice === null || close > lastShortPrice) ? "large" : "small"; lastShortPrice = close; }
      if (longSignal || shortSignal) signals.push({ index: i, kind: longSignal ? "long" : "short", size: size, price: close });
      longS.push(longSignal); shortS.push(shortSignal);
      structLowArr[i] = structLower; structHighArr[i] = structUpper;
      lastStruct = {
        state: state, longSignal: longSignal, shortSignal: shortSignal,
        structLower: structLower, structUpper: structUpper,
        structMid: (structLower !== null && structUpper !== null) ? (structLower + structUpper) / 2 : null
      };
      prevBase = basePrice !== null ? { bar: baseBar, price: basePrice } : prevBase;
      prevClose = Number.isFinite(close) ? close : prevClose;
    }
    return { last: lastStruct, longS: longS, shortS: shortS, signals: signals, table: tabs, structLowArr: structLowArr, structHighArr: structHighArr };
  }

  var STATE_NAMES = ["CONTEXT", "TREND", "WEAKENING", "PULLBACK", "STRUCTURE_FAIL", "ENTRY", "POSITION"];
  var STATE_KO = { CONTEXT: "맥락", TREND: "추세", WEAKENING: "약화", PULLBACK: "눌림", STRUCTURE_FAIL: "구조붕괴", ENTRY: "진입", POSITION: "보유" };

  // STATE 머신 (원본 Pine 의 흐름을 그대로 순서대로 적용). structLow/structHigh 는 structure() 의 봉별 구조값.
  function stateEngine(bars, structLow, structHigh) {
    var n = bars.length, closes = [], highs = [], lows = [], vols = [];
    for (var i = 0; i < n; i++) { var b = bars[i] || {}; closes.push(num(b.close, null)); highs.push(num(b.high, null)); lows.push(num(b.low, null)); vols.push(num(b.volume, 0)); }
    var htfDir = new Array(n).fill(0), macd15 = macd(closes, 21, 34, 21), macd5 = macd(closes, 21, 34, 21);
    var rsiArr = rsi(closes, 14), stochArr = stoch(highs, lows, closes, 14), sarArr = sar(highs, lows, 0.02, 0.2);
    var obv = obvSeries(closes, vols);
    var sma55 = sma(closes, 55), sma100 = sma(closes, 100);
    for (var h = 0; h < n; h++) {
      if (sma55[h] === null || sma100[h] === null) htfDir[h] = 0;
      else htfDir[h] = sma55[h] > sma100[h] ? 1 : (sma55[h] < sma100[h] ? -1 : 0);
    }
    var obvDelta = obv.map(function (x, idx) { return idx > 0 && x !== null && obv[idx - 1] !== null ? x - obv[idx - 1] : null; });
    var obvAbsSma10 = sma(obvDelta.map(function (x) { return x === null ? null : Math.abs(x); }), 10);
    var obvSlopeArr = sma(obvDelta, 5);
    var obvSlopeAvgArr = sma(obvSlopeArr.map(function (x) { return x === null ? null : Math.abs(x); }), 20);
    var obvAccelArr = obvSlopeArr.map(function (x, idx) { return idx > 0 && x !== null && obvSlopeArr[idx - 1] !== null ? x - obvSlopeArr[idx - 1] : null; });
    var obvAccelAvgArr = sma(obvAccelArr.map(function (x) { return x === null ? null : Math.abs(x); }), 20);
    var obvHigh21 = new Array(n).fill(null), obvLow21 = new Array(n).fill(null);
    for (var q = 0; q < n; q++) {
      if (q < 21) continue;
      var mx = -Infinity, mn = Infinity, ok = true;
      for (var w = q - 20; w <= q; w++) { if (obv[w] === null) { ok = false; break; } if (obv[w] > mx) mx = obv[w]; if (obv[w] < mn) mn = obv[w]; }
      if (ok) { obvHigh21[q] = mx; obvLow21[q] = mn; }
    }
    function windowExtreme(arr, idx, len, mode) {
      var e = null, i;
      for (i = Math.max(0, idx - len + 1); i <= idx; i++) {
        if (arr[i] === null || !Number.isFinite(arr[i])) continue;
        if (e === null) e = arr[i];
        else if (mode === "max") e = Math.max(e, arr[i]);
        else if (mode === "min") e = Math.min(e, arr[i]);
        else e = Math.max(e, Math.abs(arr[i]));
      }
      return e;
    }
    var state = 0, failBar = -1, histArr = [], flowArr = [];
    var out = { state: "CONTEXT", stateCode: 0, htfDir: 0, rsi: null, stoch: null, macdHist: null, macdTurn: false, structureFail: false, momentum: false, obvBreakUp: false, obvBreakDown: false, trendResume: false };
    structLow = structLow || []; structHigh = structHigh || [];
    for (var t = 0; t < n; t++) {
      var hd = htfDir[t], m15 = macd15.hist[t], m15p = t > 0 ? macd15.hist[t - 1] : null;
      var r = rsiArr[t], rp = t > 0 ? rsiArr[t - 1] : null, st = stochArr[t];
      var m15PrevOpp = null;
      if (m15 !== null) {
        if (m15 > 0) m15PrevOpp = Math.abs(windowExtreme(macd15.hist, t, 15, "min") || 0);
        else m15PrevOpp = Math.abs(windowExtreme(macd15.hist, t, 15, "max") || 0);
      }
      var macdMomRatio = (m15 !== null && m15PrevOpp) ? Math.abs(m15) / m15PrevOpp : 0;
      var macdMomOK = macdMomRatio >= 0.6;
      var obvMomOK = (obvDelta[t] !== null && obvAbsSma10[t]) ? Math.abs(obvDelta[t]) / obvAbsSma10[t] >= 1.5 : false;
      var obvBreakUp = (obv[t] !== null && obvHigh21[t - 1] !== null && obv[t] > obvHigh21[t - 1]);
      var obvBreakDown = (obv[t] !== null && obvLow21[t - 1] !== null && obv[t] < obvLow21[t - 1]);
      var obvSlopeOK = (obvSlopeArr[t] !== null && obvSlopeAvgArr[t]) ? Math.abs(obvSlopeArr[t]) > obvSlopeAvgArr[t] * 1.2 : false;
      var obvAccelOK = (obvAccelArr[t] !== null && obvAccelAvgArr[t]) ? Math.abs(obvAccelArr[t]) > obvAccelAvgArr[t] * 1.1 : false;
      var flowOK = (hd === 1 && obvSlopeArr[t] > 0 && obvSlopeOK && obvAccelOK) || (hd === -1 && obvSlopeArr[t] < 0 && obvSlopeOK && obvAccelOK);
      var longMomConfirm = macdMomOK && obvMomOK && (flowOK || obvBreakUp);
      var shortMomConfirm = macdMomOK && obvMomOK && (flowOK || obvBreakDown);
      var sarV = sarArr[t], closeV = closes[t], prevCloseV = t > 0 ? closes[t - 1] : null;
      var sarFlip = (hd === 1 && sarV !== null && closeV !== null && closeV > sarV) || (hd === -1 && sarV !== null && closeV !== null && closeV < sarV);
      var macdTurn = false;
      if (t > 0 && macd5.line[t] !== null && macd5.signal[t] !== null && macd5.line[t - 1] !== null && macd5.signal[t - 1] !== null) {
        var crossed = (macd5.line[t - 1] - macd5.signal[t - 1]) * (macd5.line[t] - macd5.signal[t]) < 0;
        macdTurn = crossed && m15 !== null && m15p !== null && Math.abs(m15) < Math.abs(m15p);
      }
      // 원본 STATE FLOW 순서 그대로
      if (state === 0 && hd !== 0) state = 1;
      if (state === 1) { if ((m15 !== null && m15p !== null && m15 < m15p) || (r !== null && rp !== null && r < rp)) state = 2; }
      if (state === 2) { if (st !== null && (st < 30 || st > 70)) state = 3; }
      var trendResume = (hd === 1 && m15 !== null && m15p !== null && m15 > m15p) || (hd === -1 && m15 !== null && m15p !== null && m15 < m15p);
      if (state === 3 && trendResume) state = 1;
      var sl = structLow[t], su = structHigh[t];
      var failEvent = state === 3 && sl !== null && su !== null && sl !== undefined && su !== undefined &&
        ((hd === 1 && lows[t] !== null && lows[t] < sl && prevCloseV !== null && prevCloseV >= sl) ||
         (hd === -1 && highs[t] !== null && highs[t] > su && prevCloseV !== null && prevCloseV <= su));
      if (failEvent) { state = 4; failBar = t; }
      if (state === 4) {
        if (failBar >= 0 && t - failBar > 3 && !macdTurn) state = 3;
        else if (hd === 1 && macdTurn && sarFlip && longMomConfirm) state = 5;
        else if (hd === -1 && macdTurn && sarFlip && shortMomConfirm) state = 5;
      }
      histArr.push(state);
      out.stateCode = state; out.state = STATE_NAMES[state] || "CONTEXT";
      out.htfDir = hd; out.rsi = r; out.stoch = st; out.macdHist = m15;
      out.macdTurn = macdTurn; out.momentum = macdMomOK && obvMomOK;
      out.obvBreakUp = obvBreakUp; out.obvBreakDown = obvBreakDown; out.trendResume = trendResume;
      out.structureFail = failEvent;
    }
    return { flow: out, histArr: histArr, flowArr: flowArr, htfDir: htfDir, rsiArr: rsiArr, stochArr: stochArr, sarArr: sarArr, macd15: macd15 };
  }

  // HMA 21/34 리본 + 기울기 필터 (원본 후반부)
  function trend(bars) {
    var n = bars.length, closes = [], highs = [], lows = [];
    for (var i = 0; i < n; i++) { closes.push(num(bars[i].close, null)); highs.push(num(bars[i].high, null)); lows.push(num(bars[i].low, null)); }
    var h21 = hma(closes, 21), h34 = hma(closes, 34), atr14 = atr(highs, lows, closes, 14);
    var out = { hma21: null, hma34: null, trendState: 0, trendStateKo: "중립", ribbonWidth: null, slope: null, strong: false, weak: false, breakdownPrep: false };
    var last = n - 1;
    if (last < 2) return out;
    var a = h21[last], b = h34[last], ap = h21[last - 1], at = atr14[last];
    if (a === null || b === null || ap === null || at === null) return out;
    var slope21 = a - ap, slopeATR = at * 0.05;
    var slopeUp = slope21 > slopeATR, slopeDn = slope21 < -slopeATR;
    var ribbonBull = a > b, ribbonBear = a < b;
    var leadBull = ribbonBear && slopeUp, leadBear = ribbonBull && slopeDn;
    var st = leadBull ? 2 : (leadBear ? -2 : (ribbonBull ? 1 : (ribbonBear ? -1 : 0)));
    var rw = at > 0 ? Math.abs(a - b) / at : null;
    out.hma21 = a; out.hma34 = b; out.trendState = st;
    out.trendStateKo = st === 1 ? "상승 확인" : st === 2 ? "상승 선행" : st === -1 ? "하락 확인" : st === -2 ? "하락 선행" : "중립";
    out.ribbonWidth = rw; out.slope = slope21;
    out.strong = rw !== null && rw > 1.2; out.weak = rw !== null && rw > 0.6 && rw <= 1.2; out.breakdownPrep = rw !== null && rw <= 0.6;
    return out;
  }

  function analyze(bars, opts) {
    opts = opts || {};
    if (!enabled()) return { ok: false, off: true, why: "UGA_V6_V1=0" };
    if (!Array.isArray(bars) || bars.length < 35) return { ok: false, why: "자료가 부족해요(35봉 이상 필요)" };
    var clean = bars.filter(function (b) { return b && Number.isFinite(Number(b.close)) && Number(b.close) > 0; });
    if (clean.length < 35) return { ok: false, why: "자료가 부족해요(35봉 이상 필요)" };
    try {
      var st = structure(clean);
      var eng = stateEngine(clean, st.structLowArr, st.structHighArr);
      var tr = trend(clean);
      var f = eng.flow;
      var sLower = st.last.structLower, sUpper = st.last.structUpper;
      var last = clean.length - 1, close = clean[last].close;
      var failEvent = !!f.structureFail;
      var finalName = STATE_NAMES[f.stateCode] || "CONTEXT";
      var sigs = st.signals.slice(-12).map(function (s) { return { index: s.index, time: clean[s.index].time, kind: s.kind, size: s.size, price: s.price }; });
      var piv = {};
      PIVOTS.forEach(function (k) {
        piv[k] = { high: st.table.ph[k].last, low: st.table.pl[k].last };
      });
      return {
        ok: true, n: clean.length, lastTime: clean[last].time, lastClose: close,
        pivots: piv,
        structure: { state: st.last.state, structLower: sLower, structUpper: sUpper, structMid: st.last.structMid, signals: sigs, longCount: st.signals.filter(function (x) { return x.kind === "long"; }).length, shortCount: st.signals.filter(function (x) { return x.kind === "short"; }).length },
        engine: { state: finalName, stateKo: STATE_KO[finalName] || finalName, htfDir: f.htfDir, rsi: f.rsi, stoch: f.stoch, macdHist: f.macdHist, macdTurn: f.macdTurn, structureFail: failEvent, momentum: f.momentum, obvBreakUp: f.obvBreakUp, obvBreakDown: f.obvBreakDown },
        trend: tr,
        readOnly: true
      };
    } catch (e) { return { ok: false, why: "계산 오류: " + (e && e.message ? e.message : e) }; }
  }

  // 차트 마커(Lightweight Charts 형식): 최근 신호 몇 개만
  function toMarkers(res, max) {
    if (!res || !res.ok || !res.structure) return [];
    max = max || 12;
    return res.structure.signals.slice(-max).map(function (s) {
      return {
        time: s.time,
        position: s.kind === "long" ? "belowBar" : "aboveBar",
        color: s.kind === "long" ? "#22c55e" : "#ef4444",
        shape: s.kind === "long" ? (s.size === "large" ? "circle" : "arrowUp") : (s.size === "large" ? "circle" : "arrowDown"),
        text: "UGA " + (s.kind === "long" ? "롱" : "숏") + (s.size === "large" ? "L" : "S")
      };
    });
  }

  // 한 줄 요약(차트 범례용)
  function summary(res) {
    if (!res || !res.ok) return "";
    var e = res.engine, t = res.trend, s = res.structure;
    var hd = e.htfDir === 1 ? "상승" : e.htfDir === -1 ? "하락" : "중립";
    return "UGA v6: STATE " + e.state + "(" + e.stateKo + ") · HTF " + hd +
      " · RSI14 " + (e.rsi !== null ? e.rsi.toFixed(1) : "—") +
      " · Stoch " + (e.stoch !== null ? e.stoch.toFixed(0) : "—") +
      " · HMA " + t.trendStateKo +
      " · 신호 롱" + s.longCount + "/숏" + s.shortCount +
      (s.structMid !== null ? " · 구조중심 " + s.structMid.toFixed(2) : "");
  }

  global.UGA_V6 = {
    enabled: enabled, analyze: analyze, toMarkers: toMarkers, summary: summary,
    pivotTable: pivotTable, structure: structure, stateEngine: stateEngine, trend: trend,
    PIVOTS: PIVOTS, STATE_NAMES: STATE_NAMES
  };
})(typeof window !== "undefined" ? window : globalThis);