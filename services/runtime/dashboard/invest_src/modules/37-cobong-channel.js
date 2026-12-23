// 37-cobong-channel.js — 261222-INVEST-003
// 이중 선형회귀 채널(100, ±2σ) + RSI12/Stoch14 다이버전스 피벗 + MACD(12/26/10) 데드밴드.
// 원본 Pine의 기능 스펙만 일반 수식으로 재구현했다. 실거래 주문 연결 없음(READ_ONLY).
// 값방어: 비유한값·자료 부족·0 나눗셈에서는 빈 결과/null을 돌려 화면이 죽지 않게 한다.
(function (global) {
  "use strict";
  function clean(values) {
    if (!Array.isArray(values)) return [];
    return values.map(function (v) { var n = Number(v); return Number.isFinite(n) ? n : null; });
  }
  function ema(values, len) {
    values = clean(values);
    var out = new Array(values.length).fill(null);
    if (!(len >= 1) || values.length < len) return out;
    var k = 2 / (len + 1), prev = null, seed = 0, cnt = 0;
    for (var i = 0; i < values.length; i++) {
      var v = values[i]; if (v === null) continue;
      if (prev === null) { seed += v; cnt++; if (cnt === len) { prev = seed / len; out[i] = prev; } }
      else { prev = v * k + prev * (1 - k); out[i] = prev; }
    }
    return out;
  }
  function linregChannel(closes, len, mult) {
    len = Math.max(2, Math.min(5000, Math.floor(len) || 100));
    mult = Number.isFinite(mult) && mult > 0 ? mult : 2;
    var v = clean(closes), n = Math.min(len, v.length);
    if (n < 2) return null;
    var pts = [];
    for (var i = v.length - n; i < v.length; i++) if (v[i] !== null) pts.push([i - (v.length - n), v[i]]);
    if (pts.length < 2) return null;
    var sx = 0, sy = 0; pts.forEach(function (p) { sx += p[0]; sy += p[1]; });
    var mx = sx / pts.length, my = sy / pts.length, num = 0, den = 0;
    pts.forEach(function (p) { num += (p[0] - mx) * (p[1] - my); den += (p[0] - mx) * (p[0] - mx); });
    if (!den) return null;
    var slope = num / den, intercept = my - slope * mx, ss = 0;
    pts.forEach(function (p) { var d = p[1] - (intercept + slope * p[0]); ss += d * d; });
    var sd = Math.sqrt(ss / pts.length);
    var lastX = n - 1, mid = intercept + slope * lastX;
    return { mid: mid, upper: mid + mult * sd, lower: mid - mult * sd, slope: slope, sd: sd, points: pts.length };
  }
  function rsi(closes, len) {
    len = Math.max(1, Math.floor(len) || 12);
    var v = clean(closes), out = new Array(v.length).fill(null);
    if (v.length <= len) return out;
    var gain = 0, loss = 0;
    for (var i = 1; i <= len; i++) {
      if (v[i] === null || v[i - 1] === null) return out;
      var d = v[i] - v[i - 1]; if (d >= 0) gain += d; else loss -= d;
    }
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
  function macdState(closes, fast, slow, sig, deadband) {
    var v = clean(closes);
    var ef = ema(v, fast || 12), es = ema(v, slow || 26);
    var line = v.map(function (_, i) { return ef[i] !== null && es[i] !== null ? ef[i] - es[i] : null; });
    var signal = ema(line.map(function (x) { return x === null ? NaN : x; }), sig || 10);
    var db = Number.isFinite(deadband) && deadband >= 0 ? deadband : 0;
    var state = null, flips = [];
    for (var i = 0; i < v.length; i++) {
      if (line[i] === null || signal[i] === null) continue;
      var diff = line[i] - signal[i];
      var next = diff > db ? "BULL" : diff < -db ? "BEAR" : state;
      if (next && state && next !== state) flips.push({ index: i, state: next });
      if (next) state = next;
    }
    return { line: line, signal: signal, state: state, flips: flips };
  }
  function pivotDivergence(closes, osc, left, right) {
    left = Math.max(1, Math.floor(left) || 4); right = Math.max(1, Math.floor(right) || 3);
    var v = clean(closes), o = clean(osc), lows = [], highs = [];
    for (var i = left; i + right < v.length; i++) {
      if (v[i] === null || o[i] === null) continue;
      var isLow = true, isHigh = true;
      for (var j = i - left; j <= i + right; j++) {
        if (v[j] === null) { isLow = isHigh = false; break; }
        if (v[j] < v[i]) isLow = false;
        if (v[j] > v[i]) isHigh = false;
      }
      if (isLow) lows.push(i); if (isHigh) highs.push(i);
    }
    var out = [];
    for (var a = 1; a < lows.length; a++) {
      var p = lows[a - 1], q = lows[a];
      if (v[q] < v[p] && o[q] > o[p]) out.push({ index: q, kind: "bullish" });
    }
    for (var b = 1; b < highs.length; b++) {
      var p2 = highs[b - 1], q2 = highs[b];
      if (v[q2] > v[p2] && o[q2] < o[p2]) out.push({ index: q2, kind: "bearish" });
    }
    return out;
  }
  function linregSeries(closes, len, mult) {
    len = Math.max(2, Math.min(5000, Math.floor(len) || 100));
    mult = Number.isFinite(mult) && mult > 0 ? mult : 2;
    var v = clean(closes), n = Math.min(len, v.length);
    if (n < 2) return null;
    var startIdx = v.length - n, pts = [];
    for (var i = startIdx; i < v.length; i++) if (v[i] !== null) pts.push([i - startIdx, v[i]]);
    if (pts.length < 2) return null;
    var sx = 0, sy = 0; pts.forEach(function (p) { sx += p[0]; sy += p[1]; });
    var mx = sx / pts.length, my = sy / pts.length, num = 0, den = 0;
    pts.forEach(function (p) { num += (p[0] - mx) * (p[1] - my); den += (p[0] - mx) * (p[0] - mx); });
    if (!den) return null;
    var slope = num / den, intercept = my - slope * mx, ss = 0, syy = 0;
    pts.forEach(function (p) {
      var fit = intercept + slope * p[0];
      var d = p[1] - fit; ss += d * d;
      var dy = p[1] - my; syy += dy * dy;
    });
    var sd = Math.sqrt(ss / pts.length);
    var pearsonR = syy > 0 ? Math.sqrt(Math.max(0, 1 - ss / syy)) * (slope >= 0 ? 1 : -1) : 0;
    var lastX = n - 1, midStart = intercept, midEnd = intercept + slope * lastX;
    return {
      startIdx: startIdx, endIdx: v.length - 1,
      midStart: midStart, midEnd: midEnd,
      upperStart: midStart + mult * sd, upperEnd: midEnd + mult * sd,
      lowerStart: midStart - mult * sd, lowerEnd: midEnd - mult * sd,
      slope: slope, sd: sd, pearsonR: pearsonR
    };
  }
  function wma(values, len) {
    len = Math.max(1, Math.floor(len) || 1);
    var out = new Array(values.length).fill(null), wsum = len * (len + 1) / 2;
    for (var i = len - 1; i < values.length; i++) {
      var acc = 0, ok = true;
      for (var k = 0; k < len; k++) {
        var val = values[i - k];
        if (val === null || !Number.isFinite(val)) { ok = false; break; }
        acc += val * (len - k);
      }
      if (ok) out[i] = acc / wsum;
    }
    return out;
  }
  function hma(closes, len) {
    len = Math.max(2, Math.floor(len) || 55);
    var v = clean(closes);
    var half = Math.max(1, Math.floor(len / 2)), sq = Math.max(1, Math.round(Math.sqrt(len)));
    var w1 = wma(v, half), w2 = wma(v, len), diff = new Array(v.length).fill(null);
    for (var i = 0; i < v.length; i++) if (w1[i] !== null && w2[i] !== null) diff[i] = 2 * w1[i] - w2[i];
    return wma(diff, sq);
  }
  function vwMacdState(bars, fast, slow, sig, volMaLen, capMult, atrLen, dbK) {
    if (!Array.isArray(bars) || bars.length < 30) return { line: [], signal: [], hist: [], state: null, flips: [], crosses: [] };
    fast = fast || 12; slow = slow || 26; sig = sig || 10;
    volMaLen = volMaLen || 50; capMult = capMult || 2.5; atrLen = atrLen || 14; dbK = dbK === undefined ? 0.05 : dbK;
    var n = bars.length, closes = [], vols = [], trs = [];
    for (var i = 0; i < n; i++) {
      var b = bars[i] || {}, c = Number(b.close), h = Number(b.high), l = Number(b.low), vol = Number(b.volume);
      closes.push(Number.isFinite(c) ? c : null);
      vols.push(Number.isFinite(vol) && vol >= 0 ? vol : 0);
      var prevC = i > 0 ? Number((bars[i - 1] || {}).close) : c;
      var tr = (Number.isFinite(h) && Number.isFinite(l) && Number.isFinite(prevC))
        ? Math.max(h - l, Math.abs(h - prevC), Math.abs(l - prevC)) : 0;
      trs.push(tr);
    }
    var vCap = new Array(n).fill(0);
    for (var j = 0; j < n; j++) {
      var s = 0, cnt = 0;
      for (var m = Math.max(0, j - volMaLen + 1); m <= j; m++) { s += vols[m]; cnt++; }
      var baseV = cnt > 0 ? s / cnt : vols[j];
      vCap[j] = Math.min(vols[j], baseV * capMult);
    }
    function vwEma(len) {
      var vc = closes.map(function (c, idx) { return c === null ? null : vCap[idx] * c; });
      var numArr = ema(vc, len), denArr = ema(vCap, len), res = new Array(n).fill(null);
      for (var idx = 0; idx < n; idx++) {
        if (numArr[idx] !== null && denArr[idx] !== null && denArr[idx] > 1e-10) res[idx] = numArr[idx] / denArr[idx];
      }
      return res;
    }
    var ef = vwEma(fast), es = vwEma(slow);
    var hasVol = vols.some(function (x) { return x > 0; });
    if (!hasVol) { ef = ema(closes, fast); es = ema(closes, slow); }
    var line = closes.map(function (_, idx) { return ef[idx] !== null && es[idx] !== null ? ef[idx] - es[idx] : null; });
    var signal = ema(line.map(function (x) { return x === null ? NaN : x; }), sig);
    var atrArr = ema(trs, atrLen);
    var hist = new Array(n).fill(null), state = null, flips = [], crosses = [];
    for (var t = 0; t < n; t++) {
      if (line[t] === null || signal[t] === null) continue;
      var diff = line[t] - signal[t];
      hist[t] = diff;
      var db = (atrArr[t] !== null ? atrArr[t] : 0) * dbK;
      if (t > 0 && line[t - 1] !== null && signal[t - 1] !== null) {
        var prevD = line[t - 1] - signal[t - 1];
        if (prevD <= 0 && diff > 0) crosses.push({ index: t, kind: "GC" });
        else if (prevD >= 0 && diff < 0) crosses.push({ index: t, kind: "DC" });
      }
      var next = diff > db ? "BULL" : diff < -db ? "BEAR" : state;
      if (next && state && next !== state) flips.push({ index: t, state: next });
      if (next) state = next;
    }
    return { line: line, signal: signal, hist: hist, state: state, flips: flips, crosses: crosses };
  }
  function vpvrProfile(bars, bins) {
    if (!Array.isArray(bars) || !bars.length) return null;
    bins = Math.max(8, Math.min(48, Math.floor(bins) || 24));
    var lo = Infinity, hi = -Infinity;
    for (var i = 0; i < bars.length; i++) {
      var b = bars[i] || {}, h = Number(b.high), l = Number(b.low);
      if (Number.isFinite(h) && h > hi) hi = h;
      if (Number.isFinite(l) && l < lo) lo = l;
    }
    if (!Number.isFinite(lo) || !Number.isFinite(hi) || hi <= lo) return null;
    var step = (hi - lo) / bins, volBins = new Array(bins).fill(0), totalVol = 0;
    for (var j = 0; j < bars.length; j++) {
      var bar = bars[j] || {}, tp = (Number(bar.high) + Number(bar.low) + Number(bar.close)) / 3;
      var vol = Number(bar.volume);
      if (!Number.isFinite(tp) || !Number.isFinite(vol) || vol <= 0) continue;
      var idx = Math.min(bins - 1, Math.max(0, Math.floor((tp - lo) / step)));
      volBins[idx] += vol; totalVol += vol;
    }
    if (totalVol <= 0) return null;
    var pocIdx = 0;
    for (var k = 1; k < bins; k++) if (volBins[k] > volBins[pocIdx]) pocIdx = k;
    var vaVol = volBins[pocIdx], lIdx = pocIdx, rIdx = pocIdx, target = totalVol * 0.7;
    while (vaVol < target && (lIdx > 0 || rIdx < bins - 1)) {
      var lv = lIdx > 0 ? volBins[lIdx - 1] : -1, rv = rIdx < bins - 1 ? volBins[rIdx + 1] : -1;
      if (lv >= rv && lIdx > 0) { lIdx--; vaVol += volBins[lIdx]; }
      else if (rIdx < bins - 1) { rIdx++; vaVol += volBins[rIdx]; }
      else break;
    }
    return {
      poc: lo + (pocIdx + 0.5) * step,
      val: lo + lIdx * step,
      vah: lo + (rIdx + 1) * step,
      totalVol: totalVol
    };
  }
  function bcZone(lastClose, lr, vpvr) {
    if (!Number.isFinite(lastClose)) return "미확인";
    if (lr && Number.isFinite(lr.lowerEnd) && Number.isFinite(lr.upperEnd)) {
      if (lastClose <= lr.lowerEnd || (vpvr && lastClose <= vpvr.val)) return "C구간(과매도·하단)";
      if (lastClose >= lr.upperEnd || (vpvr && lastClose >= vpvr.vah)) return "A구간(과열·상단)";
      return "B구간(중립·매물대)";
    }
    if (vpvr) {
      if (lastClose <= vpvr.val) return "C구간(하단)";
      if (lastClose >= vpvr.vah) return "A구간(상단)";
      return "B구간(가치영역)";
    }
    return "미확인";
  }
  var api = {
    linregChannel: linregChannel, linregSeries: linregSeries,
    rsi: rsi, hma: hma, macdState: macdState, vwMacdState: vwMacdState,
    pivotDivergence: pivotDivergence, vpvrProfile: vpvrProfile, bcZone: bcZone
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  global.CobongChannel = api;
})(typeof window !== "undefined" ? window : globalThis);
