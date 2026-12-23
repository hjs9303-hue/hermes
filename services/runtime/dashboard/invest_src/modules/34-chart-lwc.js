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
