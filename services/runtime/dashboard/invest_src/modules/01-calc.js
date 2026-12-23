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