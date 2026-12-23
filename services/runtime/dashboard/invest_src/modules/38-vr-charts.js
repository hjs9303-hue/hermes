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
