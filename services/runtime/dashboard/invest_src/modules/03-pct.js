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
