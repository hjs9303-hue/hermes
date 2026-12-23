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
