/* ===== 06-market.js — 시세·뉴스·공포탐욕 (기존 대시보드 투자 API 재사용) ===== */
/* 출처: 대시보드 8082 기존 API
   /api/investment/radar        6종목 시세·RSI·추세
   /api/investment/contrarian-index  공포&탐욕 종합
   /api/news/feed               뉴스
   새 API는 만들지 않고 있는 것만 읽는다. 값이 없으면 없다고 표시한다. */

/* 261220-1931A: 도움함수·응답값 모양 방어 */
function _mktEsc(v){ try{ return (typeof esc==="function")?esc(v):String(v==null?"":v).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }catch(e){ return ""; } }
function _mktN(v){ try{ if(typeof v==="number") return isFinite(v)?v:0; var _s=(typeof v==="string")?v.replace(/,/g,"").trim():""; return (/^-?\d+(\.\d+)?$/.test(_s))?Number(_s):0; }catch(e){ return 0; } } /* 261221-1602A 16진·지수 시세·RSI·점수가 엉뚱한 값으로 보임 방지, 가격 수집·투자 판단 아님 */
function _mktEl(id){ try{ return (typeof el==="function")?el(id):null; }catch(e){ return null; } }
let _mktCache = { radar: null, fear: null, news: null, ts: 0 };
let _mktGen = 0; // 261220-2230A 늦은 응답이 최신값을 덮지 않게

async function fetchJSON(path) {
  try {
    if (typeof fetch !== "function") return { ok: false, error: "조회 기능을 쓸 수 없어요" };
    const r = await fetch(path, { headers: { "Accept": "application/json" } });
    if (!r || typeof r !== "object") return { ok: false, error: "응답 모양이 달라요" };
    if (!r.ok) return { ok: false, error: "HTTP " + (r.status==null?"?":r.status) };
    if (typeof r.json !== "function") return { ok: false, error: "응답 모양이 달라요" };
    const data = await r.json();
    return (data && typeof data === "object") ? data : { ok: false, error: "응답 모양이 달라요" };
  } catch (e) {
    return { ok: false, error: String(e && e.message || e).slice(0, 120) };
  }
}

async function loadMarket() {
  const gen = ++_mktGen; // 261220-2230A
  const out = _mktEl("mktOut");
  if (out) { try{ out.innerHTML = `<div class="empty">불러오는 중이에요…</div>`; }catch(e){} }
  const [radar, fear, news] = await Promise.all([
    fetchJSON("/api/investment/radar"),
    fetchJSON("/api/investment/contrarian-index"),
    fetchJSON("/api/news/feed")
  ]);
  if (gen !== _mktGen) return; // 261220-2230A 더 새 새로고침이 있으면 옛 응답 버림
  _mktCache = { radar, fear, news, ts: Date.now() };
  try{ paintMarket(); }catch(e){}
}

function paintMarket() {
  const out = _mktEl("mktOut");
  if (!out) return;
  const { radar, fear, news } = (_mktCache && typeof _mktCache === "object") ? _mktCache : {};

  // 공포탐욕
  let fearHtml = "";
  if (fear && fear.ok) {
    const zone = _mktEsc(fear.zone || "—");
    const score = _mktN(fear.score).toFixed(1);
    fearHtml = `<div class="kpi">
      <div><small>공포&탐욕 점수</small><b>${score}</b></div>
      <div><small>구간</small><b>${zone}</b></div>
    </div>
    ${fear.guide ? `<div class="note">${_mktEsc(fear.guide)}</div>` : ""}
    <div class="note" style="opacity:.7">${_mktEsc(fear.disclaimer || "참고 지표입니다. 매수·매도 지시가 아니에요.")}</div>`;
  } else {
    fearHtml = `<div class="empty">공포&탐욕 지표를 못 불러왔어요${fear && fear.error ? " (" + _mktEsc(fear.error) + ")" : ""}</div>`;
  }

  // 6종목
  let radarHtml;
  const radarItems = (radar && radar.ok && Array.isArray(radar.items)) ? radar.items.filter((it) => it && typeof it === "object") : []; // 261220-1852A
  if (radarItems.length) {
    const rows = radarItems.map((it) => {
      const _trend = (typeof it.trend === "string") ? it.trend.trim().toUpperCase() : ""; const up = _trend === "UP"; const down = _trend === "DOWN"; /* 261220-2357A 알 수 없는 추세가 하락으로 보임 방지 */
      const rsi = _mktN(it.rsi);
      const rsiCls = rsi >= 70 ? "sell" : rsi <= 30 ? "buy" : "";
      return `<tr>
        <td>${_mktEsc(it.name)}<span class="tag">${_mktEsc(it.sym)}</span></td>
        <td>${_mktN(it.price).toLocaleString("ko-KR", { maximumFractionDigits: 2 })}</td>
        <td class="${rsiCls}">${rsi ? rsi.toFixed(1) : "—"}</td>
        <td class="${up ? "buy" : down ? "sell" : ""}">${up ? "▲상승" : down ? "▼하락" : "— 미확인"}</td>
      </tr>`;
    }).join("");
    radarHtml = `<div class="scroll"><table>
      <tr><th>종목</th><th>가격</th><th>RSI</th><th>추세</th></tr>${rows}</table></div>
      <div class="note">기준 시각 ${_mktEsc(radar.ts || "—")} · 시세는 참고용, 실제 거래 전 증권사에서 확인하세요.</div>`;
  } else {
    radarHtml = `<div class="empty">시세를 못 불러왔어요${radar && radar.error ? " (" + _mktEsc(radar.error) + ")" : ""}</div>`;
  }

  // 뉴스
  let newsHtml;
  const rawItems = (news && (news.items || news.feed)) || [];
  const items = Array.isArray(rawItems) ? rawItems.filter((n) => n && typeof n === "object") : []; // 261220-1852A
  if (items.length) {
    const rows = items.slice(0, 8).map((n) => {
      const _t=(typeof n.title==="string"||typeof n.title==="number")?String(n.title):""; const title = _mktEsc(_t.split("\n")[0]).slice(0, 90); /* 261221-1351A 제목 참값·배열이 true 글자로 보이는 것 방지 */
      const _s=(typeof n.channel_name==="string"||typeof n.channel_name==="number")?n.channel_name:((typeof n.source==="string"||typeof n.source==="number")?n.source:""); const src = _mktEsc(_s); /* 261221-1351A 출처 깨진값 방지 */
      const _urlT=(typeof n.url === "string")?n.url.trim():""; const url = (/^https?:/i.test(_urlT)) ? _urlT : ""; /* 261221-0320A 공백·대문자 스킴 링크도 제 링크로, 수집 실행 아님 */
      const inner = url ? `<a href="${_mktEsc(url)}" target="_blank" rel="noopener" style="color:var(--tx);text-decoration:none">${title}</a>` : title;
      return `<div style="padding:7px 0;border-bottom:1px solid var(--line);font-size:13px">${inner}<div class="note" style="margin:2px 0 0">${src}</div></div>`;
    }).join("");
    newsHtml = rows;
  } else {
    newsHtml = `<div class="empty">뉴스를 못 불러왔어요${news && news.error ? " (" + _mktEsc(news.error) + ")" : ""}</div>`;
  }

  let etfRsiHtml = ""; try{ etfRsiHtml = (typeof renderEtfRsiCard === "function") ? String(renderEtfRsiCard()||"") : ""; }catch(e){ etfRsiHtml=""; }

  out.innerHTML = `
  <div class="card"><h2>공포 & 탐욕</h2>${fearHtml}</div>
  ${etfRsiHtml}
  <div class="card"><h2>6종목 시세</h2>${radarHtml}</div>
  <div class="card"><h2>투자 뉴스</h2>${newsHtml}</div>`;
}

function renderMkt() {
  setTimeout(() => { try{ if (!_mktCache || typeof _mktCache !== "object" || !_mktCache.ts) Promise.resolve(loadMarket()).catch(()=>{}); else paintMarket(); }catch(e){} }, 0);
  return `
  <div class="card">
    <h2>시세·뉴스 <span class="hint">대시보드 연동</span></h2>
    <div class="row">
      <button class="btn sm" data-act="mktReload">새로고침</button>
    </div>
    <div class="note">대시보드의 기존 투자 데이터를 그대로 보여줘요. 값이 오래됐으면 새로고침하세요.</div>
  </div>
  <div id="mktOut"></div>`;
}

if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") Object.assign(ACT, {
  mktReload: () => { if (!_mktCache || typeof _mktCache !== "object") _mktCache = { radar:null, fear:null, news:null, ts:0 }; _mktCache.ts = 0; Promise.resolve(loadMarket()).catch(()=>{}); }
});

/* 4단계(261213-26): '뉴스' 탭은 11-news.js 가 그린다. 시세·공포탐욕 화면은 renderMkt 로 남겨 둔다. */
