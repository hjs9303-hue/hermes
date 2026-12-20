#!/usr/bin/env python3
import argparse, json, os, pathlib, tempfile
os.environ["TMPDIR"] = "/tmp"
import numpy as np
import yfinance as yf
from playwright.sync_api import sync_playwright

HTML_TMPL = '''<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: #FFFFFF; font-family: -apple-system, BlinkMacSystemFont, "NanumSquareRound", "Malgun Gothic", sans-serif; color: #0F172A; }
  .wrap { width: 1240px; height: 900px; padding: 16px 20px 12px; display: flex; flex-direction: column; background: #FFFFFF; }
  .hdr { display: flex; justify-content: space-between; align-items: baseline; padding-bottom: 8px; border-bottom: 1px solid #F1F5F9; margin-bottom: 6px; }
  .title { font-size: 20px; font-weight: 800; letter-spacing: -0.3px; color: #0F172A; }
  .sub { font-size: 12.5px; color: #475569; font-weight: 600; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: 12px; font-weight: 700; margin-left: 8px; }
  .legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 11.5px; color: #475569; margin-bottom: 6px; align-items: center; }
  .dot { display: inline-block; width: 10px; height: 3px; margin-right: 4px; vertical-align: middle; border-radius: 2px; }
  #main { flex: 3.3; width: 100%; }
  .subhdr { font-size: 11px; font-weight: 700; color: #64748B; padding: 4px 0 2px; border-top: 1px solid #F1F5F9; }
  #rsi { flex: 1; width: 100%; }
  #macd { flex: 1; width: 100%; }
</style>
<script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
</head><body>
<div class="wrap">
  <div class="hdr">
    <div>
      <span class="title">__TITLE__</span>
      <span class="badge" style="background:__CHG_BG__;color:__CHG_COL__;">__CHG_TXT__</span>
    </div>
    <div class="sub">__SUB__</div>
  </div>
  <div class="legend">
    <span><i class="dot" style="background:#8B5CF6;"></i>MA 5</span>
    <span><i class="dot" style="background:#10B981;"></i>EMA 20</span>
    <span><i class="dot" style="background:#F59E0B;"></i>EMA 60</span>
    <span><i class="dot" style="background:#475569;"></i>MA 120</span>
    <span><i class="dot" style="background:#94A3B8;"></i>볼린저밴드(20,2)</span>
    <span><i class="dot" style="background:#F04452;"></i>저항 __RES__ / 상단추세</span>
    <span><i class="dot" style="background:#3182F6;"></i>지지 __SUP__ / 하단추세</span>
  </div>
  <div id="main"></div>
  <div class="subhdr">RSI (14) — 현재 __RSI_NOW__ &nbsp;|&nbsp; 과매수 70 · 과매도 30</div>
  <div id="rsi"></div>
  <div class="subhdr">MACD (12, 26, 9) — MACD __MACD_NOW__ · Signal __SIG_NOW__</div>
  <div id="macd"></div>
</div>
<script>
const baseOpts = {
  layout: { background: { type: 'solid', color: '#FFFFFF' }, textColor: '#475569', fontFamily: 'NanumSquareRound, sans-serif' },
  grid: { vertLines: { color: '#F1F5F9' }, horzLines: { color: '#F1F5F9' } },
  rightPriceScale: { borderColor: '#E2E8F0', minimumWidth: 72 },
  timeScale: { borderColor: '#E2E8F0', timeVisible: true, rightOffset: 5 },
};

const mainChart = LightweightCharts.createChart(document.getElementById('main'), {
  ...baseOpts,
  rightPriceScale: { ...baseOpts.rightPriceScale, scaleMargins: { top: 0.08, bottom: 0.22 } },
  timeScale: { ...baseOpts.timeScale, visible: false },
});

const candles = mainChart.addCandlestickSeries({
  upColor: '#F04452', downColor: '#3182F6',
  borderUpColor: '#F04452', borderDownColor: '#3182F6',
  wickUpColor: '#F04452', wickDownColor: '#3182F6',
});
candles.setData(__CANDLES__);
// markers removed for clean technical view
candles.createPriceLine({ price: __RES_NUM__, color: '#F04452', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: '저항' });
candles.createPriceLine({ price: __SUP_NUM__, color: '#3182F6', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: '지지' });
candles.createPriceLine({ price: __FIB50__, color: '#64748B', lineWidth: 1, lineStyle: 3, axisLabelVisible: true, title: '50%' });
candles.createPriceLine({ price: __FIB382__, color: '#94A3B8', lineWidth: 1, lineStyle: 3, axisLabelVisible: true, title: '38.2%' });
candles.createPriceLine({ price: __FIB618__, color: '#94A3B8', lineWidth: 1, lineStyle: 3, axisLabelVisible: true, title: '61.8%' });

const vol = mainChart.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: '' });
vol.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
vol.setData(__VOL__);

mainChart.addLineSeries({ color: 'rgba(148,163,184,0.65)', lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false }).setData(__BBUP__);
mainChart.addLineSeries({ color: 'rgba(148,163,184,0.65)', lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false }).setData(__BBLO__);
mainChart.addLineSeries({ color: '#8B5CF6', lineWidth: 1, priceLineVisible: false, lastValueVisible: false }).setData(__MA5__);
mainChart.addLineSeries({ color: '#10B981', lineWidth: 2, priceLineVisible: false, lastValueVisible: false }).setData(__EMA20__);
mainChart.addLineSeries({ color: '#F59E0B', lineWidth: 2, priceLineVisible: false, lastValueVisible: false }).setData(__EMA60__);
mainChart.addLineSeries({ color: '#475569', lineWidth: 1, lineStyle: 1, priceLineVisible: false, lastValueVisible: false }).setData(__MA120__);

const tHigh = __THIGH__;
if (tHigh.length >= 2) mainChart.addLineSeries({ color: '#F04452', lineWidth: 1.5, lineStyle: 2, priceLineVisible: false, lastValueVisible: false }).setData(tHigh);
const tLow = __TLOW__;
if (tLow.length >= 2) mainChart.addLineSeries({ color: '#10B981', lineWidth: 1.5, lineStyle: 2, priceLineVisible: false, lastValueVisible: false }).setData(tLow);

const rsiChart = LightweightCharts.createChart(document.getElementById('rsi'), {
  ...baseOpts,
  rightPriceScale: { ...baseOpts.rightPriceScale, scaleMargins: { top: 0.1, bottom: 0.1 } },
  timeScale: { ...baseOpts.timeScale, visible: false },
});
const rsiLine = rsiChart.addLineSeries({ color: '#10B981', lineWidth: 2 });
rsiLine.setData(__RSI__);
rsiLine.createPriceLine({ price: 70, color: '#F04452', lineWidth: 1, lineStyle: 2, axisLabelVisible: false });
rsiLine.createPriceLine({ price: 30, color: '#3182F6', lineWidth: 1, lineStyle: 2, axisLabelVisible: false });

const macdChart = LightweightCharts.createChart(document.getElementById('macd'), {
  ...baseOpts,
  rightPriceScale: { ...baseOpts.rightPriceScale, scaleMargins: { top: 0.12, bottom: 0.12 } },
});
macdChart.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false }).setData(__MHIST__);
macdChart.addLineSeries({ color: '#3182F6', lineWidth: 1.5, priceLineVisible: false }).setData(__MACD__);
macdChart.addLineSeries({ color: '#F59E0B', lineWidth: 1.5, priceLineVisible: false }).setData(__MSIG__);

[mainChart, rsiChart, macdChart].forEach(c => c.timeScale().fitContent());
window.__TV_READY = true;
</script>
</body></html>'''

def _swing_points(arr, order=4):
    highs, lows = [], []
    for i in range(order, len(arr) - order):
        if arr[i] == max(arr[i-order:i+order+1]): highs.append((i, float(arr[i])))
        if arr[i] == min(arr[i-order:i+order+1]): lows.append((i, float(arr[i])))
    return highs, lows

def render_tv(ticker, interval="1wk", period="2y", out_path=None):
    raw = yf.Ticker(ticker).history(period=period, interval=interval).copy()
    if raw.empty: return None
    raw["MA5"] = raw["Close"].rolling(5).mean()
    raw["EMA20"] = raw["Close"].ewm(span=20).mean()
    raw["EMA60"] = raw["Close"].ewm(span=60).mean()
    raw["MA120"] = raw["Close"].rolling(120).mean()
    bb_mid = raw["Close"].rolling(20).mean()
    bb_std = raw["Close"].rolling(20).std()
    raw["BB_UP"] = bb_mid + 2 * bb_std
    raw["BB_LO"] = bb_mid - 2 * bb_std

    delta = raw["Close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    raw["RSI"] = 100 - (100 / (1 + gain / loss.replace(0, np.nan)))

    ema12 = raw["Close"].ewm(span=12).mean()
    ema26 = raw["Close"].ewm(span=26).mean()
    raw["MACD"] = ema12 - ema26
    raw["SIG"] = raw["MACD"].ewm(span=9).mean()
    raw["MHIST"] = raw["MACD"] - raw["SIG"]

    df = raw.tail(90).copy()
    is_intra = "h" in interval or "m" in interval
    times = [int(idx.timestamp()) if is_intra else idx.strftime("%Y-%m-%d") for idx in df.index]

    candles, vols, ma5, ema20, ema60, ma120, bbup, bblo, rsi_d, macd_d, sig_d, hist_d, markers = ([] for _ in range(13))
    for i, (idx, row) in enumerate(df.iterrows()):
        t = times[i]
        o, h, l, c, v = float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"]), float(row["Volume"])
        candles.append({"time": t, "open": round(o,2), "high": round(h,2), "low": round(l,2), "close": round(c,2)})
        vols.append({"time": t, "value": v, "color": "rgba(240,68,82,0.32)" if c >= o else "rgba(49,130,246,0.32)"})
        for key, arr in [("MA5", ma5), ("EMA20", ema20), ("EMA60", ema60), ("MA120", ma120), ("BB_UP", bbup), ("BB_LO", bblo), ("RSI", rsi_d), ("MACD", macd_d), ("SIG", sig_d)]:
            if not np.isnan(row[key]): arr.append({"time": t, "value": round(float(row[key]), 2)})
        if not np.isnan(row["MHIST"]):
            hv = round(float(row["MHIST"]), 2)
            hist_d.append({"time": t, "value": hv, "color": "rgba(240,68,82,0.55)" if hv >= 0 else "rgba(49,130,246,0.55)"})
        if i > 0 and not np.isnan(df["MA5"].iloc[i-1]) and not np.isnan(df["EMA20"].iloc[i-1]):
            pm5, pe20, cm5, ce20 = df["MA5"].iloc[i-1], df["EMA20"].iloc[i-1], row["MA5"], row["EMA20"]
            if pm5 <= pe20 and cm5 > ce20:
                markers.append({"time": t, "position": "belowBar", "color": "#F04452", "shape": "arrowUp", "text": "매수"})
            elif pm5 >= pe20 and cm5 < ce20:
                markers.append({"time": t, "position": "aboveBar", "color": "#3182F6", "shape": "arrowDown", "text": "매도"})

    sh, _ = _swing_points(df["High"].values, 4)
    _, sl = _swing_points(df["Low"].values, 4)
    thigh, tlow = [], []
    if len(sh) >= 2:
        (i1, y1), (i2, y2) = sh[-2], sh[-1]
        slope = (y2 - y1) / max(1, i2 - i1)
        thigh = [{"time": times[i1], "value": round(y1, 2)}, {"time": times[-1], "value": round(y1 + slope * (len(times) - 1 - i1), 2)}]
    if len(sl) >= 2:
        (i1, y1), (i2, y2) = sl[-2], sl[-1]
        slope = (y2 - y1) / max(1, i2 - i1)
        tlow = [{"time": times[i1], "value": round(y1, 2)}, {"time": times[-1], "value": round(y1 + slope * (len(times) - 1 - i1), 2)}]

    px = float(df["Close"].iloc[-1])
    prev = float(df["Close"].iloc[-2]) if len(df) > 1 else px
    chg = (px - prev) / prev * 100
    rsi_now = float(df["RSI"].iloc[-1]) if not np.isnan(df["RSI"].iloc[-1]) else 50.0
    macd_now = float(df["MACD"].iloc[-1]) if not np.isnan(df["MACD"].iloc[-1]) else 0.0
    sig_now = float(df["SIG"].iloc[-1]) if not np.isnan(df["SIG"].iloc[-1]) else 0.0
    res_lv = round(float(df["High"].tail(30).max()), 2)
    sup_lv = round(float(df["Low"].tail(20).min()), 2)
    hi_m, lo_m = float(df["High"].max()), float(df["Low"].min())
    fib50 = round(lo_m + (hi_m - lo_m) * 0.5, 2)
    fib382 = round(lo_m + (hi_m - lo_m) * 0.382, 2)
    fib618 = round(lo_m + (hi_m - lo_m) * 0.618, 2)
    tf_label = {"1mo":"월봉", "1wk":"주봉", "1d":"일봉", "1h":"1시간봉"}.get(interval, interval)

    html = (HTML_TMPL
        .replace("__TITLE__", f"{ticker} · {tf_label} 종합 지표 차트")
        .replace("__CHG_TXT__", f"{px:,.2f} ({chg:+.2f}%)")
        .replace("__CHG_BG__", "#FEF2F2" if chg >= 0 else "#EFF6FF")
        .replace("__CHG_COL__", "#DC2626" if chg >= 0 else "#2563EB")
        .replace("__SUB__", f"20 EMA {float(df['EMA20'].iloc[-1]):,.2f}  |  60 EMA {float(df['EMA60'].iloc[-1]):,.2f}  |  50% 균형 {fib50:,.2f}")
        .replace("__RES__", f"{res_lv:,.2f}").replace("__SUP__", f"{sup_lv:,.2f}")
        .replace("__RES_NUM__", str(res_lv)).replace("__SUP_NUM__", str(sup_lv)).replace("__FIB50__", str(fib50)).replace("__FIB382__", str(fib382)).replace("__FIB618__", str(fib618))
        .replace("__RSI_NOW__", f"{rsi_now:.1f}").replace("__MACD_NOW__", f"{macd_now:.2f}").replace("__SIG_NOW__", f"{sig_now:.2f}")
        .replace("__CANDLES__", json.dumps(candles)).replace("__MARKERS__", json.dumps(markers)).replace("__VOL__", json.dumps(vols))
        .replace("__MA5__", json.dumps(ma5)).replace("__EMA20__", json.dumps(ema20)).replace("__EMA60__", json.dumps(ema60)).replace("__MA120__", json.dumps(ma120))
        .replace("__BBUP__", json.dumps(bbup)).replace("__BBLO__", json.dumps(bblo))
        .replace("__THIGH__", json.dumps(thigh)).replace("__TLOW__", json.dumps(tlow))
        .replace("__RSI__", json.dumps(rsi_d)).replace("__MACD__", json.dumps(macd_d)).replace("__MSIG__", json.dumps(sig_d)).replace("__MHIST__", json.dumps(hist_d))
    )
    out_p = pathlib.Path(out_path or (pathlib.Path.home() / f"hot_cache/radar_charts/{ticker.replace('.','_')}_{interval}_tv.png"))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path="/snap/bin/chromium", headless=True, args=["--no-sandbox", "--disable-gpu"])
        page = br.new_page(viewport={"width": 1240, "height": 900}, device_scale_factor=2)
        page.set_content(html, wait_until="networkidle")
        page.wait_for_function("window.__TV_READY === true", timeout=10000)
        page.wait_for_timeout(350)
        page.locator(".wrap").screenshot(path=str(out_p))
        br.close()
    summary = {"ticker": ticker, "interval": tf_label, "price": round(px, 2), "chg_pct": round(chg, 2), "ema20": round(float(df["EMA20"].iloc[-1]), 2), "ema60": round(float(df["EMA60"].iloc[-1]), 2), "bb_up": round(float(df["BB_UP"].iloc[-1]), 2), "bb_lo": round(float(df["BB_LO"].iloc[-1]), 2), "rsi": round(rsi_now, 1), "macd": round(macd_now, 2), "signal": round(sig_now, 2), "res": res_lv, "sup": sup_lv, "fib382": fib382, "fib50": fib50, "fib618": fib618}
    out_p.with_suffix(".json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out_p)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--interval", default="1wk")
    ap.add_argument("--period", default="2y")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    print(render_tv(a.ticker, a.interval, a.period, a.out))
