/* 261218-05 시장 온도계 + 계좌 건강검진 모듈.
   본 파일(invest2.html)은 이 스크립트를 불러오는 한 줄만 늘린다.
   데이터: /invest_market.json (~/invest/invest_market.py 가 읽기 전용으로 생성) */
(function () {
  "use strict";
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function num(n, d) {
    if (n === null || n === undefined || isNaN(n)) return "-";
    return Number(n).toLocaleString("ko-KR", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 });
  }
  function pct(x) {
    if (x === null || x === undefined || isNaN(x)) return "-";
    var v = Number(x);
    return (v > 0 ? "+" : "") + v.toFixed(2) + "%";
  }
  function cls(x) { x = Number(x); return x > 0 ? "up" : (x < 0 ? "down" : "flat"); }
  function amt(n) {
    if (n === null || n === undefined || isNaN(n)) return "-";
    var v = Number(n);
    if (v >= 1e12) return (v / 1e12).toFixed(2) + "조원";
    if (v >= 1e8) return Math.round(v / 1e8).toLocaleString("ko-KR") + "억원";
    if (v >= 1e4) return Math.round(v / 1e4).toLocaleString("ko-KR") + "만원";
    return Math.round(v).toLocaleString("ko-KR") + "원";
  }
  function krwShort(n) {
    if (n === null || n === undefined || isNaN(n)) return "-";
    var v = Number(n);
    if (v >= 1e8) return (v / 1e8).toFixed(1) + "억원";
    if (v >= 1e4) return Math.round(v / 1e4).toLocaleString("ko-KR") + "만원";
    return Math.round(v).toLocaleString("ko-KR") + "원";
  }
  function won(n) {
    if (n === null || n === undefined || isNaN(n)) return "-";
    return Math.round(Number(n)).toLocaleString("ko-KR") + "원";
  }
  function ensureHost() {
    var host = document.getElementById("investMarket");
    if (host) return host;
    host = document.createElement("div");
    host.id = "investMarket";
    var wrap = document.querySelector(".wrap") || document.body;
    wrap.appendChild(host);
    return host;
  }
  function subHead(title, note) {
    return '<h3 style="margin:12px 0 2px;font-size:12.5px;font-weight:800;color:var(--ink)">' + esc(title)
      + (note ? ' <span class="muted" style="font-weight:600">· ' + esc(note) + "</span>" : "") + "</h3>";
  }
  function stockRow(it) {
    return '<div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;padding:5px 0;border-bottom:1px solid var(--line)">'
      + '<span style="min-width:0;overflow-wrap:anywhere;font-size:13px">'
      + '<b style="font-weight:800">' + esc(it.name) + '</b> <span class="muted" style="font-size:11px">' + esc(it.symbol) + "</span></span>"
      + '<span style="text-align:right;white-space:nowrap;flex:0 0 auto">'
      + '<b style="font-size:13px">' + num(it.last_price) + '원</b> '
      + '<span class="' + cls(it.change_pct) + '" style="font-size:12px;font-weight:800">' + pct(it.change_pct) + "</span>"
      + '<br><span class="muted" style="font-size:11px">거래대금 ' + amt(it.trading_amount) + "</span></span></div>";
  }
  function miniRow(it, isSector) {
    return '<div style="display:flex;justify-content:space-between;align-items:baseline;gap:5px;padding:3px 0">'
      + '<span style="min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12.5px;font-weight:700">'
      + '<span class="muted" style="font-weight:600">' + esc(it.rank) + "</span> " + esc(it.name) + "</span>"
      + '<b class="' + cls(it.change_pct) + '" style="font-size:12px;white-space:nowrap;flex:0 0 auto">' + pct(it.change_pct) + "</b></div>"
      + (isSector ? '<div class="muted" style="font-size:10.5px;margin:-2px 0 2px">거래대금 ' + amt(it.trading_amount) + "</div>" : "");
  }
  function miniTile(title, items, isSector) {
    return '<div class="tile" style="min-width:0">'
      + '<div style="font-size:11.5px;font-weight:800;color:var(--muted);margin-bottom:2px">' + esc(title) + "</div>"
      + (items || []).map(function (it) { return miniRow(it, isSector); }).join("")
      + "</div>";
  }

  function renderMarket(d) {
    var m = d.market || {};
    var r = d.rankings || {};
    var s = d.sectors || {};
    var h = "";
    h += '<div class="card" id="marketThermo">'
      + '<h2>시장 온도계 <span class="hint">국내 · ' + esc(m.status || "-") + " · " + esc(m.as_of_label || "") + "</span></h2>";

    /* 지수 */
    h += '<div class="tiles">';
    (m.indices || []).forEach(function (ix) {
      h += '<div class="tile"><div class="t-head"><span class="sym">' + esc(ix.name) + "</span>"
        + '<span class="pct ' + cls(ix.change_pct) + '">' + (ix.change_pct > 0 ? "▲ " : (ix.change_pct < 0 ? "▼ " : "")) + pct(ix.change_pct) + "</span></div>"
        + '<span class="px">' + num(ix.last, 2) + "</span>"
        + '<span class="muted" style="font-size:11px">전일 ' + num(ix.prev_close, 2) + " · " + esc(ix.as_of_label || "") + "</span></div>";
    });
    h += "</div>";

    /* 거래대금 */
    var ta = r.trading_amount || {};
    h += subHead("거래대금 상위 3", r.duration_label || "1일 누적");
    h += (ta.top || []).map(stockRow).join("");
    h += subHead("거래대금 하위 3", (ta.bottom_label || "상위 100위권 내 하위 3").replace(/^거래대금\s*/, ""));
    h += (ta.bottom || []).map(stockRow).join("");
    if (ta.bottom_note) h += '<div class="muted" style="font-size:11px;margin-top:3px">' + esc(ta.bottom_note) + "</div>";

    /* 섹터 */
    h += '<div style="display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-top:12px">'
      + miniTile("섹터 등락률 상위 3 (1일)", s.top, true)
      + miniTile("섹터 등락률 하위 3 (1일)", s.bottom, true)
      + "</div>";
    if (s.bottom_note) h += '<div class="muted" style="font-size:11px;margin-top:3px">' + esc(s.bottom_note) + " · " + esc(s.delay_note || "") + "</div>";
    var byAmt = (s.by_amount || {}).items || [];
    if (byAmt.length) {
      h += subHead("섹터 거래대금 상위 3", "1일 누적");
      h += '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));gap:6px">'
        + byAmt.map(function (it) {
          return '<div style="background:var(--soft);border-radius:10px;padding:6px 8px;min-width:0">'
            + '<div style="font-size:12.5px;font-weight:800;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(it.rank) + " " + esc(it.name) + "</div>"
            + '<div class="muted" style="font-size:11px">' + amt(it.trading_amount) + ' · <span class="' + cls(it.change_pct) + '">' + pct(it.change_pct) + "</span></div></div>";
        }).join("") + "</div>";
    }

    /* 등락률 상위/하위 종목 */
    h += '<div style="display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-top:10px">'
      + miniTile("등락률 상위 3 (1일)", ((r.gainers || {}).items || []), false)
      + miniTile("등락률 하위 3 (1일)", ((r.losers || {}).items || []), false)
      + "</div>";

    h += '<div class="muted" style="margin-top:10px;line-height:1.55">'
      + "<b>기준</b> " + esc(m.as_of_label || "") + " · " + esc(m.delay_note || "") + "<br>"
      + "거래대금·등락률 " + esc(r.delay_note || "") + "<br>"
      + "섹터 " + esc(s.delay_note || "")
      + "</div></div>";
    return h;
  }

  function renderHealth(d) {
    var h = d.health || {};
    var fee = h.fee || {};
    var tr = h.trade || {};
    var to = h.turnover || {};
    var ca = h.cash || {};
    var as = h.assets || {};
    var hh = "";
    hh += '<div class="card" id="accountHealth">'
      + '<h2>계좌 건강검진 <span class="hint">' + esc(h.month || "") + " · 토스 거래내역 기준</span></h2>"
      + '<div class="kv">'
      +   '<div><small>이번 달 수수료</small><b>' + won(fee.total_krw) + "</b></div>"
      +   '<div><small>회전율(추정)</small><b>' + (to.pct == null ? "-" : num(to.pct, 2) + "%") + "</b></div>"
      +   '<div><small>현금 비중</small><b>' + (ca.ratio_pct == null ? "-" : num(ca.ratio_pct, 2) + "%") + "</b></div>"
      + "</div>";

    var rates = (fee.rates || []).map(function (x) {
      var end = (x.end && x.end !== "9999-12-31") ? " (~" + x.end + ")" : "";
      return (x.market === "KR" ? "국내 " : (x.market === "US" ? "해외 " : esc(x.market) + " ")) + num(x.rate_pct, 3) + "%" + end;
    }).join(" · ");

    hh += '<div class="muted" style="margin-top:8px;line-height:1.6">'
      + "이번 달 매수 " + (tr.buy_usd ? "$" + num(tr.buy_usd, 2) + " (" + krwShort(tr.buy_krw) + ")" : krwShort(tr.buy_krw))
      + " · 매도 " + (tr.sell_count ? krwShort(tr.sell_krw) : "없음")
      + " · 거래 " + esc(fee.transaction_count || 0) + "건(미결제 " + esc(fee.unsettled_count || 0) + ")<br>"
      + "수수료: " + esc(fee.note || "") + (rates ? " · 계약 수수료율 " + rates : "") + "<br>"
      + "현금 " + won(ca.total_krw) + " (메리츠 " + won(ca.meritz_krw) + " + 토스 " + won(ca.toss_krw) + ") ÷ (현금 + 주식평가 " + won(as.stock_krw) + ") = " + (ca.ratio_pct == null ? "-" : num(ca.ratio_pct, 2) + "%") + "<br>"
      + "회전율 = 이번 달 매매금액 " + krwShort(tr.traded_krw) + " ÷ 현재 총자산 " + krwShort(as.total_krw) + " — " + esc(to.note || "추정") + "<br>"
      + "환율 " + num(as.fx_usdkrw, 2) + "원/달러 (" + esc(as.fx_source || "") + ")<br>"
      + "<b>기준</b> " + esc(h.delay_note || "") + " · " + esc(h.scope_note || "")
      + "</div></div>";
    return hh;
  }

  function render(d) {
    var host = ensureHost();
    host.innerHTML = renderMarket(d) + renderHealth(d);
  }

  function fail() {
    ensureHost().innerHTML = '<div class="card"><h2>시장 온도계</h2>'
      + '<div class="muted">불러오기 실패 — 자료를 읽지 못했어요.</div></div>'
      + '<div class="card"><h2>계좌 건강검진</h2>'
      + '<div class="muted">불러오기 실패 — 자료를 읽지 못했어요.</div></div>';
  }

  function load() {
    fetch("/invest_market.json?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(render)
      .catch(fail);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", load);
  else load();
})();
