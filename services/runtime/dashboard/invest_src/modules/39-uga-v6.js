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
