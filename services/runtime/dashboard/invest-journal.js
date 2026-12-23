/* 261218-04 수익률 추이(최근 30일 라인 차트 + 고점 대비 낙폭 MDD) + 매매 거래일지 모듈.
   invest2.html 은 이 스크립트를 부르는 한 줄만 늘린다.
   데이터: /invest_journal.json (~/invest/invest_journal.py 가 읽기 전용으로 생성) */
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
  function won(n) {
    if (n === null || n === undefined || isNaN(n)) return "-";
    var v = Number(n);
    return (v < 0 ? "-" : "") + Math.round(Math.abs(v)).toLocaleString("ko-KR") + "원";
  }
  function pct(x) {
    if (x === null || x === undefined || isNaN(x)) return "-";
    var v = Number(x);
    return (v > 0 ? "+" : "") + v.toFixed(2) + "%";
  }
  function cls(x) { x = Number(x); return x > 0 ? "up" : (x < 0 ? "down" : "flat"); }
  function addDays(iso, delta) {
    var p = String(iso || "").split("-");
    if (p.length !== 3) return iso;
    var dt = new Date(Date.UTC(Number(p[0]), Number(p[1]) - 1, Number(p[2])));
    dt.setUTCDate(dt.getUTCDate() + delta);
    return dt.toISOString().slice(0, 10);
  }
  function shortDate(iso) { return String(iso || "").slice(5); }
  function stamp(iso) { return String(iso || "").replace("T", " ").slice(0, 16); }
  function fmtQty(q) {
    var v = Number(q);
    if (!isFinite(v)) return "-";
    var d = v < 1 ? 6 : (v % 1 ? 4 : 0);
    return v.toLocaleString("ko-KR", { maximumFractionDigits: d });
  }
  function fmtPrice(p, cur) {
    var v = Number(p);
    if (!isFinite(v)) return "-";
    if (cur === "USD") {
      return "$" + v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: v < 1 ? 6 : 4 });
    }
    return Math.round(v).toLocaleString("ko-KR") + "원";
  }

  function ensureHost() {
    var host = document.getElementById("investJournal");
    if (host) return host;
    host = document.createElement("div");
    host.id = "investJournal";
    var wrap = document.querySelector(".wrap") || document.body;
    wrap.appendChild(host);
    return host;
  }

  /* ---------- 30일 라인 차트(SVG) ---------- */
  function chartSvg(snaps) {
    var W = 320, H = 132, top = 10, bottom = 10;
    var n = snaps.length;
    if (!n) return "";
    var vals = snaps.map(function (s) { return Number(s.total_value); });
    var min = Math.min.apply(null, vals), max = Math.max.apply(null, vals);
    if (!isFinite(min) || !isFinite(max)) return "";
    if (max === min) {
      var pad = Math.max(Math.abs(max) * 0.01, 1);
      min = min - pad; max = max + pad;
    }
    var plotH = H - top - bottom, padX = 4;
    function x(i) { return n === 1 ? padX : padX + (i / (n - 1)) * (W - padX * 2); }
    function y(v) { return top + (1 - (v - min) / (max - min)) * plotH; }
    var pts = snaps.map(function (s, i) {
      return x(i).toFixed(1) + "," + y(Number(s.total_value)).toFixed(1);
    });
    var linePts = n === 1
      ? (padX + "," + y(vals[0]).toFixed(1) + " " + (W - padX) + "," + y(vals[0]).toFixed(1))
      : pts.join(" ");
    var col = (n > 1 && vals[n - 1] < vals[0]) ? "var(--down)" : ((n > 1 && vals[n - 1] > vals[0]) ? "var(--up)" : "var(--accent)");
    var lastX = n === 1 ? (W - padX) : x(n - 1);
    var lastY = y(vals[n - 1]);
    var grid = [top, top + plotH / 2, top + plotH].map(function (gy) {
      return '<line x1="0" y1="' + gy.toFixed(1) + '" x2="' + W + '" y2="' + gy.toFixed(1)
        + '" stroke="var(--line)" stroke-width="1" stroke-dasharray="3 3" vector-effect="non-scaling-stroke"/>';
    }).join("");
    return '<svg id="perfChartSvg" viewBox="0 0 ' + W + ' ' + H + '" width="100%" height="' + H
      + '" preserveAspectRatio="none" role="img" aria-label="최근 30일 총평가액 추이" style="display:block;margin-top:2px">'
      + grid
      + '<polyline fill="none" stroke="' + col + '" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" '
      + 'vector-effect="non-scaling-stroke" points="' + linePts + '"/>'
      + '<circle cx="' + lastX.toFixed(1) + '" cy="' + lastY.toFixed(1) + '" r="3.6" fill="' + col + '" stroke="var(--card)" stroke-width="1.5"/>'
      + "</svg>";
  }

  function renderPerf(d) {
    var sn = d.snapshots || {};
    var items = sn.items || [];
    var mdd = d.mdd || {};
    if (!items.length) {
      return '<div class="card" id="investPerfCard"><h2>수익률 추이 <span class="hint">최근 30일</span></h2>'
        + '<div class="muted">아직 저장된 자산 스냅샷이 없어요. 매일 아침 8시에 하루 1건씩 쌓여요.</div></div>';
    }
    var cut = addDays(d.date || items[items.length - 1].date, -29);
    var recent = items.filter(function (s) { return String(s.date) >= cut; });
    if (!recent.length) recent = items.slice(-1);
    var latest = items[items.length - 1];
    var vals = recent.map(function (s) { return Number(s.total_value); });
    var hi = Math.max.apply(null, vals), lo = Math.min.apply(null, vals);
    var mddTxt = (mdd.pct === null || mdd.pct === undefined) ? "-" : (Number(mdd.pct) < 0 ? Number(mdd.pct).toFixed(2) + "%" : "0.00%");

    var h = '<div class="card" id="investPerfCard">'
      + '<h2>수익률 추이 <span class="hint">최근 30일 · 스냅샷 ' + num(sn.count || items.length) + '일</span></h2>'
      + '<div class="big">' + won(latest.total_value) + '</div>'
      + '<div class="' + cls(latest.pl) + '" style="font-weight:800;font-size:13.5px">'
      + (Number(latest.pl) < 0 ? "▼ " : (Number(latest.pl) > 0 ? "▲ " : ""))
      + won(Math.abs(Number(latest.pl))).replace("-", "") + " (" + pct(latest.pl_pct) + ")</div>"
      + '<div class="muted" style="font-size:11.5px;margin-top:2px">매입 ' + won(latest.total_buy)
      + ' · 스냅샷 기준 ' + esc(shortDate(latest.date)) + '</div>'
      + '<div style="margin-top:10px">'
      +   '<div class="muted" style="display:flex;justify-content:space-between;font-size:10.5px;margin-bottom:2px">'
      +     '<span>구간 최고 ' + won(hi) + '</span><span>구간 최저 ' + won(lo) + '</span></div>'
      +   chartSvg(recent)
      +   '<div class="muted" style="display:flex;justify-content:space-between;font-size:10.5px;margin-top:2px">'
      +     '<span>' + esc(shortDate(recent[0].date)) + '</span>'
      +     (recent.length > 1 ? '<span>' + esc(shortDate(recent[recent.length - 1].date)) + '</span>' : '<span>첫 기록</span>')
      +   '</div>'
      + '</div>'
      + '<div class="kv">'
      +   '<div><small>고점 대비 낙폭 (MDD)</small><b class="' + cls(mdd.pct) + '">' + mddTxt + '</b></div>'
      +   '<div><small>누적 고점</small><b style="font-size:12px">' + won(mdd.peak && mdd.peak.total_value) + '</b></div>'
      +   '<div><small>낙폭 계산</small><b style="font-size:12px">' + num(mdd.days || recent.length) + '일</b></div>'
      + '</div>'
      + '<div class="muted" style="margin-top:8px;font-size:11.5px">' + esc(mdd.note || "")
      + ((recent.length && recent[recent.length-1].context && recent[recent.length-1].context.line) ? '<div class="muted" style="margin-top:4px;font-size:11.5px">오늘 맥락: ' + esc(recent[recent.length-1].context.line) + ' (' + esc(recent[recent.length-1].date||'') + ')</div>' : '')
      + '<br><b>기준</b> ' + esc(stamp(d.updated)) + ' · 값은 자산 요약(총평가액·매입액·손익)</div>';

    // 스냅샷 기록 표 (최근 30일, 최신순)
    var rows = recent.slice().reverse().map(function (s) {
      return '<tr><td>' + esc(String(s.date).slice(2)) + '</td><td>' + won(s.total_value) + '</td><td>'
        + won(s.total_buy) + '</td><td class="' + cls(s.pl_pct) + '">' + pct(s.pl_pct) + '</td></tr>';
    }).join("");
    h += '<details><summary>스냅샷 기록 ' + recent.length + '건 보기</summary><div class="scroll">'
      + '<table><thead><tr><th>날짜</th><th>총평가액</th><th>매입액</th><th>손익률</th></tr></thead><tbody>'
      + rows + '</tbody></table></div></details></div>';
    return h;
  }

  /* ---------- 매매 거래일지 ---------- */
  function tradeRow(t) {
    var sideCls = t.side === "BUY" ? "up" : "down";
    var sym = String(t.symbol || "");
    var showSym = sym && String(t.name || "").toUpperCase().indexOf(sym.toUpperCase()) < 0;
    return '<tr>'
      + '<td class="muted" style="white-space:nowrap;font-size:11.5px" title="' + esc(t.time || t.settlement_date || "") + '">'
      + esc(t.time_label) + '</td>'
      + '<td class="name" style="font-size:12px;word-break:keep-all;overflow-wrap:anywhere"><span class="' + sideCls + '" style="display:inline-block;font-size:10px;font-weight:800;padding:0 4px;border-radius:4px;background:var(--soft);margin-right:4px">'
      + esc(t.side_label) + '</span>' + esc(t.name) + (showSym ? ' <span class="sec">' + esc(sym) + '</span>' : '') + '</td>'
      + '<td style="font-size:12px">' + fmtQty(t.quantity) + '</td>'
      + '<td style="font-size:12px">' + fmtPrice(t.price, t.currency) + '</td>'
      + '</tr>';
  }

  function renderTrades(d) {
    var tr = d.trades || {};
    var items = tr.items || [];
    var count = tr.count === undefined ? items.length : tr.count;
    var h = '<div class="card" id="investTradeCard">'
      + '<h2>매매 거래일지 <span class="hint">최근 30일 · ' + num(count) + '건</span></h2>';
    if (!items.length) {
      h += '<div class="muted" style="padding:4px 0">최근 거래 없음</div>';
    } else {
      var head = '<thead><tr><th>일시</th><th>종목</th><th>수량</th><th>가격</th></tr></thead>';
      var first = items.slice(0, 12);
      h += '<div class="scroll"><table>' + head + '<tbody>' + first.map(tradeRow).join("") + '</tbody></table></div>';
      if (items.length > 12) {
        h += '<details><summary>나머지 ' + num(items.length - 12) + '건 더 보기</summary><div class="scroll">'
          + '<table>' + head + '<tbody>' + items.slice(12).map(tradeRow).join("") + '</tbody></table></div></details>';
      }
    }
    h += '<div class="muted" style="margin-top:8px;font-size:11.5px"><b>기준</b> ' + esc(stamp(d.updated))
      + ' · ' + esc(tr.note || "토스 계좌 체결 기준")
      + (tr.stale ? ' · <span class="up">이전 조회값(오늘 갱신 실패)</span>' : '')
      + '</div></div>';
    return h;
  }

  function render(d) {
    var host = ensureHost();
    host.innerHTML = renderPerf(d) + renderTrades(d);
  }

  function fail() {
    ensureHost().innerHTML = '<div class="card"><h2>수익률 추이</h2>'
      + '<div class="muted">불러오기 실패 — 자료를 읽지 못했어요.</div></div>'
      + '<div class="card"><h2>매매 거래일지</h2>'
      + '<div class="muted">불러오기 실패 — 자료를 읽지 못했어요.</div></div>';
  }

  function load() {
    fetch("/invest_journal.json?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(render)
      .catch(fail);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", load);
  else load();
})();
