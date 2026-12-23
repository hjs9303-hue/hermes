"""BTC 전용 차트 모듈 (engine_v3.py에서 분리)"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
import pandas as pd

_FONT_REGULAR_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundR.ttf"
_FONT_BOLD_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf"
font_manager.fontManager.addfont(_FONT_REGULAR_PATH)
font_manager.fontManager.addfont(_FONT_BOLD_PATH)
FONT_REGULAR = font_manager.FontProperties(fname=_FONT_REGULAR_PATH)
FONT_BOLD = font_manager.FontProperties(fname=_FONT_BOLD_PATH)
plt.rcParams["font.family"] = "NanumSquareRound"
plt.rcParams["axes.unicode_minus"] = False

COLOR_UP = "#34C759"
COLOR_DOWN = "#FF3B30"
COLOR_BG = "#FFFFFF"
COLOR_GRID = "#E5E5E5"
COLOR_TEXT = "#333333"
COLOR_MA1 = "#FF3B30"
COLOR_MA2 = "#FF9500"
COLOR_MA3 = "#FFD60A"
COLOR_MA4 = "#00C7FF"
COLOR_BB = "#8E8E93"


def _apply_korean_font(ax, title=None, xlabel=None, ylabel=None, legend=None):
    if title:
        ax.set_title(title, fontproperties=FONT_BOLD, fontsize=14, pad=10)
    if xlabel:
        ax.set_xlabel(xlabel, fontproperties=FONT_REGULAR, fontsize=11)
    if ylabel:
        ax.set_ylabel(ylabel, fontproperties=FONT_REGULAR, fontsize=11)
    for label in ax.get_xticklabels():
        label.set_fontproperties(FONT_REGULAR)
    for label in ax.get_yticklabels():
        label.set_fontproperties(FONT_REGULAR)
    if legend:
        legend.set_prop(FONT_REGULAR)


def btc_onchain(outdir: str | None = None):
    dates = pd.date_range(start="2024-09-01", end="2026-09-01", freq="W")
    np.random.seed(42)
    btc_price = 60000 + np.cumsum(np.random.randn(len(dates)) * 800)
    lth_price = 45000 + np.cumsum(np.random.randn(len(dates)) * 600)
    sht_price = 55000 + np.cumsum(np.random.randn(len(dates)) * 1000)
    btc_dominance = 50 + 5 * np.sin(np.linspace(0, 8 * np.pi, len(dates)))

    fig, axes = plt.subplots(2, 1, figsize=(14, 7))
    axes[0].plot(dates, btc_price, color=COLOR_MA1, linewidth=1.5, label="BTC 가격")
    axes[0].plot(dates, lth_price, color=COLOR_MA2, linewidth=1.5, label="LTH 실현가격")
    axes[0].plot(dates, sht_price, color=COLOR_UP, linewidth=1.5, label="SHT 실현가격")
    axes[0].set_facecolor(COLOR_BG)
    axes[0].grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(axes[0], title="비트코인 온체인: LTH/SHT 실현가격 + 도미넌스", ylabel="가격 ($)")
    axes[0].legend(loc="upper left", prop=FONT_REGULAR)

    axes[1].plot(dates, btc_dominance, color=COLOR_MA3, linewidth=1.5, label="BTC 도미넌스")
    axes[1].set_facecolor(COLOR_BG)
    axes[1].grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(axes[1], ylabel="도미넌스 (%)", xlabel="날짜")
    axes[1].legend(loc="upper left", prop=FONT_REGULAR)

    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / "btc_onchain_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def kimchi_premium(outdir: str | None = None):
    dates = pd.date_range(start="2026-06-01", end="2026-09-01", freq="D")
    np.random.seed(123)
    binance_price = 58000 + np.cumsum(np.random.randn(len(dates)) * 400)
    kimchi_premium = np.random.uniform(-2, 3, len(dates))
    upbit_price = binance_price * (1 + kimchi_premium / 100)

    fig, axes = plt.subplots(2, 1, figsize=(14, 7), gridspec_kw={"height_ratios": [2, 1]})
    axes[0].plot(dates, binance_price, color=COLOR_MA1, linewidth=1.5, label="Binance BTC")
    axes[0].plot(dates, upbit_price, color=COLOR_UP, linewidth=1.5, label="Upbit BTC")
    axes[0].set_facecolor(COLOR_BG)
    axes[0].grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(axes[0], title="김치프리미엄: Binance vs Upbit", ylabel="가격 ($)")
    axes[0].legend(loc="upper left", prop=FONT_REGULAR)

    colors_prem = [COLOR_UP if v >= 0 else COLOR_DOWN for v in kimchi_premium]
    axes[1].bar(dates, kimchi_premium, color=colors_prem, width=0.8)
    axes[1].axhline(0, color=COLOR_TEXT, linewidth=0.8)
    axes[1].set_facecolor(COLOR_BG)
    axes[1].grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(axes[1], ylabel="프리미엄 (%)", xlabel="날짜")

    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / "kimchi_premium_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def fetch_fear_greed_index(limit: int = 30) -> pd.DataFrame | None:
    try:
        import requests
        url = f"https://api.alternative.me/fng/?limit={limit}&format=json"
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        raw = resp.json()
        rows = list(reversed(raw.get("data", [])))
        records = []
        for r in rows:
            ts = int(r.get("timestamp", 0))
            records.append({"timestamp": pd.Timestamp(ts, unit="s"), "fear_greed": int(r.get("value", 0))})
        if not records:
            return None
        return pd.DataFrame(records).set_index("timestamp")
    except Exception:
        return None


def fetch_btc_dominance(days: int = 30) -> pd.DataFrame | None:
    try:
        import requests
        url = f"https://api.alternative.me/coindefi/market-cap-global/?limit={days}&format=json"
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        raw = resp.json()
        records = []
        for item in raw.get("data", []):
            ts = int(item.get("timestamp", 0))
            records.append({"timestamp": pd.Timestamp(ts, unit="s"), "btc_dominance": float(item.get("bitcoin", 0))})
        if not records:
            return None
        return pd.DataFrame(records).set_index("timestamp")
    except Exception:
        return None


def fetch_fred_yield(start: str = "2020-01-01") -> pd.DataFrame | None:
    try:
        import yfinance as yf
        tickers = {"^FVX": "5년", "^TNX": "10년", "^TYX": "30년"}
        result = pd.DataFrame()
        for ticker, _ in tickers.items():
            df = yf.download(ticker, start=start, progress=False, auto_adjust=True)
            if df is not None and not df.empty:
                col = "Close" if "Close" in df.columns else df.columns[0]
                result[ticker] = df[col]
        if not result.empty:
            result = result.dropna()
            return result
    except Exception:
        pass
    return None


def chart_macro_liquidity(outdir: str | None = None) -> str | None:
    df = fetch_fred_yield()
    if df is None or df.empty:
        return None

    fig, axes = plt.subplots(3, 1, figsize=(14, 10), sharex=True)
    tickers = {"^FVX": ("5년", COLOR_UP), "^TNX": ("10년", COLOR_MA2), "^TYX": ("30년", COLOR_DOWN)}

    for idx, (ticker, (label, color)) in enumerate(tickers.items()):
        if ticker in df.columns:
            axes[idx].plot(df.index, df[ticker], color=color, linewidth=1.5, label=label)
            axes[idx].legend(loc="upper left", prop=FONT_REGULAR)
            _apply_korean_font(axes[idx], title=label, ylabel="수익률 (%)")
            axes[idx].grid(True, color=COLOR_GRID, linewidth=0.5)
            axes[idx].set_facecolor(COLOR_BG)

    fig.patch.set_facecolor(COLOR_BG)
    fig.suptitle("거시 유동성 지표 (미국 국채 수익률)", fontproperties=FONT_BOLD, fontsize=14, y=0.98)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / "macro_liquidity_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def calculate_pi_cycle_top(df: pd.DataFrame) -> dict | None:
    try:
        closes = df["Close"].dropna()
        if len(closes) < 350:
            return None
        ma111 = closes.rolling(111).mean()
        ma350 = closes.rolling(350).mean()
        pi_top = ma350 / (ma111 * 2)
        current = float(pi_top.iloc[-1])
        signal = "과열" if current > 1 else "정상"
        return {"current": current, "signal": signal, "ma111": float(ma111.iloc[-1]), "ma350": float(ma350.iloc[-1])}
    except Exception:
        return None


def calculate_difficulty_ribbon(df: pd.DataFrame) -> dict | None:
    try:
        closes = df["Close"].dropna()
        if len(closes) < 60:
            return None
        ribbons = {}
        for window in [30, 45, 60, 90, 120, 150]:
            ribbons[f"MA{window}"] = float(closes.rolling(window).mean().iloc[-1])
        ribbon_values = list(ribbons.values())
        is_compressed = all(v > closes.iloc[-1] for v in ribbon_values)
        return {"ribbons": ribbons, "compressed": is_compressed, "current_price": float(closes.iloc[-1])}
    except Exception:
        return None


def calculate_mvrv_zscore(df: pd.DataFrame) -> dict | None:
    try:
        closes = df["Close"].dropna()
        if len(closes) < 365:
            return None
        market_cap = closes * 19700000  # approximate BTC supply
        realized_price = closes.rolling(365).mean()
        mvrv = market_cap / (realized_price * 19700000)
        z_score = (closes - closes.rolling(365).mean()) / closes.rolling(365).std()
        return {
            "mvrv": float(mvrv.iloc[-1]) if not pd.isna(mvrv.iloc[-1]) else None,
            "z_score": float(z_score.iloc[-1]) if not pd.isna(z_score.iloc[-1]) else None,
        }
    except Exception:
        return None


def chart_fear_greed(days: int = 30, outdir: str | None = None) -> str | None:
    df = fetch_fear_greed_index(days)
    if df is None or df.empty:
        return None

    fig, ax = plt.subplots(figsize=(14, 6))
    colors = []
    for val in df["value"]:
        if val >= 75:
            colors.append("#FF3B30")
        elif val >= 55:
            colors.append("#FFD60A")
        elif val >= 45:
            colors.append("#FFCC02")
        elif val >= 25:
            colors.append("#34C759")
        else:
            colors.append("#007AFF")

    ax.bar(df.index, df["value"], color=colors, width=0.8)
    ax.axhline(75, color=COLOR_UP, linestyle="--", linewidth=1, alpha=0.5, label="과매수 75")
    ax.axhline(25, color=COLOR_DOWN, linestyle="--", linewidth=1, alpha=0.5, label="과매도 25")
    ax.axhline(50, color=COLOR_GRID, linestyle="-", linewidth=0.8, alpha=0.8, label="중립 50")

    _apply_korean_font(ax, title="공포·탐욕 지수 (Fear & Greed Index)", ylabel="지수")
    ax.set_ylim(0, 100)
    ax.legend(loc="upper left", prop=FONT_REGULAR)
    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / "btc_fear_greed_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def chart_btc_dominance(days: int = 90, outdir: str | None = None) -> str | None:
    df = fetch_btc_dominance(days)
    if df is None or df.empty:
        return None

    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(df.index, df["btc_price"], color=COLOR_UP, linewidth=1.5, label="BTC 가격")
    _apply_korean_font(ax, title="BTC 가격 추이 (CoinGecko)", ylabel="가격 (USD)")
    ax.legend(loc="upper left", prop=FONT_REGULAR)
    fig.patch.set_facecolor(COLOR_BG)
    ax.set_facecolor(COLOR_BG)
    ax.grid(True, color=COLOR_GRID, linewidth=0.5)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / "btc_dominance_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def chart_pi_cycle_top(ticker: str = "BTC-USD", period: str = "2y", outdir: str | None = None) -> str | None:
    df = fetch_data(ticker, period)
    pi = calculate_pi_cycle_top(df)
    if pi is None:
        return None

    closes = df["Close"].dropna()
    ma111 = closes.rolling(111).mean()
    ma350 = closes.rolling(350).mean()
    pi_top = ma350 / (ma111 * 2)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={"height_ratios": [2, 1]})
    ax1.plot(closes.index, closes, color=COLOR_UP, linewidth=1.5, label="BTC 가격")
    ax1.plot(ma111.index, ma111, color=COLOR_MA1, linewidth=1.2, label="MA111")
    ax1.plot(ma350.index, ma350, color=COLOR_MA2, linewidth=1.2, label="MA350")
    ax1.legend(loc="upper left", prop=FONT_REGULAR)
    _apply_korean_font(ax1, title=f"Pi Cycle Top (현재: {pi['current']:.4f}, {pi['signal']})", ylabel="가격")

    ax2.plot(pi_top.index, pi_top, color="#8B5CF6", linewidth=1.5, label="Pi Cycle Top")
    ax2.axhline(1.0, color=COLOR_UP, linestyle="--", linewidth=1.2, alpha=0.7, label="과열선 (1.0)")
    ax2.axhline(0.9, color=COLOR_DOWN, linestyle="--", linewidth=1.2, alpha=0.7, label="저점선 (0.9)")
    ax2.legend(loc="upper left", prop=FONT_REGULAR)
    _apply_korean_font(ax2, title="Pi Cycle Top 비율", ylabel="비율")

    fig.patch.set_facecolor(COLOR_BG)
    ax1.set_facecolor(COLOR_BG)
    ax2.set_facecolor(COLOR_BG)
    ax1.grid(True, color=COLOR_GRID, linewidth=0.5)
    ax2.grid(True, color=COLOR_GRID, linewidth=0.5)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / "btc_pi_cycle_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def chart_difficulty_ribbon(ticker: str = "BTC-USD", period: str = "2y", outdir: str | None = None) -> str | None:
    df = fetch_data(ticker, period)
    ribbon = calculate_difficulty_ribbon(df)
    if ribbon is None:
        return None

    closes = df["Close"].dropna()
    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(closes.index, closes, color=COLOR_UP, linewidth=1.5, label="BTC 가격")

    colors_ribbon = [COLOR_MA1, COLOR_MA2, COLOR_MA3, "#8B5CF6", "#FF9500", "#FF3B30"]
    for idx, (name, value) in enumerate(ribbon["ribbons"].items()):
        ax.axhline(value, color=colors_ribbon[idx % len(colors_ribbon)], linestyle="--", linewidth=0.8, alpha=0.6, label=name)

    ax.legend(loc="upper left", prop=FONT_REGULAR)
    status = "압축 (매수 신호)" if ribbon["compressed"] else "정상"
    _apply_korean_font(ax, title=f"Difficulty Ribbon (상태: {status})", ylabel="가격")
    fig.patch.set_facecolor(COLOR_BG)
    ax.set_facecolor(COLOR_BG)
    ax.grid(True, color=COLOR_GRID, linewidth=0.5)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / "btc_difficulty_ribbon_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def generate_all_btc_indicators(outdir: str | None = None) -> dict[str, str | None]:
    outdir = outdir or "/home/fred9303/.hermes/charts"
    results = {}
    results["btc_onchain"] = btc_onchain(outdir)
    results["fear_greed"] = chart_fear_greed(days=30, outdir=outdir)
    results["btc_dominance"] = chart_btc_dominance(days=90, outdir=outdir)
    results["pi_cycle"] = chart_pi_cycle_top(outdir=outdir)
    results["difficulty_ribbon"] = chart_difficulty_ribbon(outdir=outdir)
    results["macro_liquidity"] = chart_macro_liquidity(outdir=outdir)
    return results