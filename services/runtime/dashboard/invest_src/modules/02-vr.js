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