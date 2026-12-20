#!/usr/bin/env python3
import argparse, pathlib
import numpy as np
import pandas as pd
import yfinance as yf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle

for fp in ["/usr/share/fonts/truetype/nanum/NanumSquareRoundR.ttf", "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf"]:
    if pathlib.Path(fp).exists(): font_manager.fontManager.addfont(fp)
plt.rcParams["font.family"] = "NanumSquareRound"
plt.rcParams["axes.unicode_minus"] = False

def _swing_points(series, order=4):
    highs, lows = [], []
    arr = series.values
    for i in range(order, len(arr) - order):
        if arr[i] == max(arr[i-order:i+order+1]): highs.append((i, arr[i]))
        if arr[i] == min(arr[i-order:i+order+1]): lows.append((i, arr[i]))
    return highs, lows

def render_chart(ticker, interval="1wk", period="2y", out_path=None):
    raw = yf.Ticker(ticker).history(period=period, interval=interval).copy()
    if raw.empty: return None
    raw["MA5"] = raw["Close"].rolling(5).mean()
    raw["EMA20"] = raw["Close"].ewm(span=20).mean()
    raw["EMA60"] = raw["Close"].ewm(span=60).mean()
    raw["MA120"] = raw["Close"].rolling(120).mean()
    raw["BB_MID"] = raw["Close"].rolling(20).mean()
    raw["BB_STD"] = raw["Close"].rolling(20).std()
    raw["BB_UP"] = raw["BB_MID"] + 2 * raw["BB_STD"]
    raw["BB_LO"] = raw["BB_MID"] - 2 * raw["BB_STD"]
    delta = raw["Close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    raw["RSI"] = 100 - (100 / (1 + gain / loss.replace(0, np.nan)))

    df = raw.tail(75).copy()
    x = np.arange(len(df))
    dates = [d.strftime("%m-%d %H:%M" if "h" in interval else "%y-%m-%d") for d in df.index]
    px_now = float(df["Close"].iloc[-1])
    rsi_now = float(df["RSI"].iloc[-1]) if not np.isnan(df["RSI"].iloc[-1]) else 50.0

    fig, (ax1, ax2, ax3) = plt.subplots(
        3, 1, figsize=(12.6, 8.4), dpi=180, sharex=True,
        gridspec_kw={"height_ratios": [3.9, 0.85, 0.95], "hspace": 0.10}
    )
    fig.patch.set_facecolor("#FFFFFF")
    fig.subplots_adjust(top=0.86, bottom=0.07, left=0.05, right=0.90)

    for ax in (ax1, ax2, ax3):
        ax.set_facecolor("#FFFFFF")
        ax.grid(True, linestyle="--", linewidth=0.55, color="#E2E8F0", alpha=0.75)
        ax.tick_params(colors="#64748B", labelsize=8.5)
        ax.yaxis.tick_right()
        for sp in ("top", "left"): ax.spines[sp].set_visible(False)
        for sp in ("bottom", "right"): ax.spines[sp].set_color("#CBD5E1")

    ax1.fill_between(x, df["BB_LO"], df["BB_UP"], color="#94A3B8", alpha=0.09, label="볼린저밴드")
    ax1.plot(x, df["MA5"], color="#8B5CF6", linewidth=1.1, alpha=0.85, label="5선")
    ax1.plot(x, df["EMA20"], color="#10B981", linewidth=1.7, label="20 EMA")
    ax1.plot(x, df["EMA60"], color="#F59E0B", linewidth=1.7, label="60 EMA")
    if df["MA120"].notna().sum() > 5:
        ax1.plot(x, df["MA120"], color="#475569", linewidth=1.3, linestyle="-.", alpha=0.8, label="120선")

    yrange = float(df["High"].max() - df["Low"].min()) or 1.0
    for i, (_, row) in enumerate(df.iterrows()):
        o, h, l, c = row["Open"], row["High"], row["Low"], row["Close"]
        col = "#F04452" if c >= o else "#3182F6"
        ax1.plot([i, i], [l, h], color=col, linewidth=1.05, zorder=3)
        bh = max(abs(c - o), yrange * 0.004)
        ax1.add_patch(Rectangle((i - 0.33, min(o, c)), 0.66, bh, facecolor=col, edgecolor=col, zorder=4))

    s_highs, _ = _swing_points(df["High"], order=4)
    _, s_lows = _swing_points(df["Low"], order=4)
    if len(s_highs) >= 2:
        (x1, y1), (x2, y2) = s_highs[-2], s_highs[-1]
        slope = (y2 - y1) / max(1, (x2 - x1))
        xt = np.array([x1, len(x) - 1])
        ax1.plot(xt, y1 + slope * (xt - x1), color="#F04452", linestyle="--", linewidth=1.25, alpha=0.75, label="상단 추세선")
    if len(s_lows) >= 2:
        (x1, y1), (x2, y2) = s_lows[-2], s_lows[-1]
        slope = (y2 - y1) / max(1, (x2 - x1))
        xt = np.array([x1, len(x) - 1])
        ax1.plot(xt, y1 + slope * (xt - x1), color="#10B981", linestyle="--", linewidth=1.25, alpha=0.80, label="지지 추세선")

    # Subtle Volume Profile on right background (non-intrusive)
    bins = np.linspace(float(df["Low"].min()), float(df["High"].max()), 24)
    vp_vals = []
    for k in range(len(bins) - 1):
        mask = (df["Close"] >= bins[k]) & (df["Close"] < bins[k+1])
        vp_vals.append(float(df.loc[mask, "Volume"].sum()))
    vp_max = max(vp_vals) or 1.0
    bh_vp = (bins[1] - bins[0]) * 0.82
    for k, v in enumerate(vp_vals):
        w = (v / vp_max) * (len(x) * 0.16)
        ax1.add_patch(Rectangle((len(x) - w - 0.5, bins[k]), w, bh_vp, facecolor="#94A3B8", alpha=0.14, edgecolor="none", zorder=1))

    # Fib 50% equilibrium line
    fib50 = (float(df["High"].max()) + float(df["Low"].min())) / 2.0
    ax1.axhline(fib50, color="#64748B", linestyle="-.", linewidth=0.8, alpha=0.45)
    ax1.text(0.2, fib50 + yrange * 0.01, f"50% 균형 {fib50:.1f}", color="#64748B", fontsize=7.6)

    # Right-margin badges for Resistance, Support, Current Price (zero overlap with candles!)
    res_lv = float(df["High"].tail(30).max())
    sup_lv = float(df["Low"].tail(20).min())
    ax1.axhline(res_lv, color="#F04452", linestyle=":", linewidth=1.0, alpha=0.65)
    ax1.text(len(x) + 0.6, res_lv, f" 저항 {res_lv:.1f}", color="#FFFFFF", fontsize=8.0, fontweight="bold",
             va="center", bbox=dict(boxstyle="round,pad=0.22", facecolor="#F04452", edgecolor="none"))

    ax1.axhline(sup_lv, color="#3182F6", linestyle=":", linewidth=1.0, alpha=0.75)
    ax1.text(len(x) + 0.6, sup_lv, f" 지지 {sup_lv:.1f}", color="#FFFFFF", fontsize=8.0, fontweight="bold",
             va="center", bbox=dict(boxstyle="round,pad=0.22", facecolor="#3182F6", edgecolor="none"))

    ma5, ema20, rsi = df["MA5"].values, df["EMA20"].values, df["RSI"].values
    buys_x, buys_y, sells_x, sells_y = [], [], [], []
    for i in range(1, len(df)):
        if np.isnan(ma5[i-1]) or np.isnan(ema20[i-1]): continue
        if (ma5[i-1] <= ema20[i-1] and ma5[i] > ema20[i]) or (rsi[i] < 33 and df["Close"].iloc[i] > df["Open"].iloc[i]):
            buys_x.append(i); buys_y.append(df["Low"].iloc[i] - yrange * 0.04)
        elif (ma5[i-1] >= ema20[i-1] and ma5[i] < ema20[i]) or (rsi[i] > 74 and df["Close"].iloc[i] < df["Open"].iloc[i]):
            sells_x.append(i); sells_y.append(df["High"].iloc[i] + yrange * 0.04)
    if buys_x:
        ax1.scatter(buys_x, buys_y, marker="^", s=72, color="#F04452", zorder=6, label="매수 타점")
    if sells_x:
        ax1.scatter(sells_x, sells_y, marker="v", s=72, color="#3182F6", zorder=6, label="매도/익절")

    ax1.axhline(px_now, color="#0F172A", linestyle="--", linewidth=0.9, alpha=0.45)
    ax1.text(len(x) + 0.6, px_now, f" 현재 {px_now:.1f}", color="#FFFFFF", fontsize=8.2, fontweight="bold",
             va="center", bbox=dict(boxstyle="round,pad=0.24", facecolor="#0F172A", edgecolor="none"))

    ax1.margins(y=0.14)
    ax1.set_xlim(-1.5, len(x) + 6.5)

    tf_label = {"1mo":"월봉", "1wk":"주봉", "1d":"일봉", "1h":"1시간봉"}.get(interval, interval)
    fig.suptitle(f"{ticker} · {tf_label} 종합 차트", x=0.05, y=0.965, ha="left", color="#0F172A", fontsize=15, fontweight="bold")
    fig.text(0.05, 0.928, f"현재가 {px_now:.2f}  |  RSI(14) {rsi_now:.1f}  |  주요 저항 {res_lv:.1f} · 지지/손절 {sup_lv:.1f}",
             color="#475569", fontsize=9.5)
    ax1.legend(loc="lower left", bbox_to_anchor=(0.0, 1.01), frameon=False, ncol=9, fontsize=8.0, labelcolor="#334155")

    vcols = ["#F04452" if df["Close"].iloc[i] >= df["Open"].iloc[i] else "#3182F6" for i in range(len(df))]
    ax2.bar(x, df["Volume"] / 1e6, color=vcols, alpha=0.72, width=0.62)
    ax2.set_ylabel("거래량(M)", color="#64748B", fontsize=8.5)

    ax3.plot(x, df["RSI"], color="#10B981", linewidth=1.45)
    ax3.axhline(70, color="#F04452", linestyle=":", linewidth=0.8, alpha=0.7)
    ax3.axhline(30, color="#3182F6", linestyle=":", linewidth=0.8, alpha=0.7)
    ax3.fill_between(x, 30, 70, color="#F1F5F9", alpha=0.45)
    ax3.set_ylim(5, 95)
    ax3.set_ylabel("RSI(14)", color="#64748B", fontsize=8.5)

    step = max(1, len(x) // 8)
    ax3.set_xticks(x[::step])
    ax3.set_xticklabels(dates[::step], fontsize=8, color="#64748B")

    out_p = pathlib.Path(out_path or (pathlib.Path.home() / f"hot_cache/radar_charts/{ticker.replace('.','_')}_{interval}_pro.png"))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_p, dpi=180, bbox_inches="tight", facecolor="#FFFFFF")
    plt.close(fig)
    return str(out_p)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--interval", default="1wk")
    ap.add_argument("--period", default="2y")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    print(render_chart(a.ticker, a.interval, a.period, a.out))
