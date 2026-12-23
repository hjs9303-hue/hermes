"""차트 렌더링 모듈 (engine_v3.py에서 분리)"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import matplotlib.dates as mdates
from matplotlib.patches import Rectangle

import numpy as np
import pandas as pd

from .indicators import (  # noqa: F401
    add_bollinger,
    add_buy_sell_signals,
    add_heikin_ashi,
    add_macd,
    add_ma,
    add_rsi,
    find_support_resistance,
)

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

FIG_WEEKLY = (24, 10)
FIG_DAILY = (18, 9)
CANDLE_BODY_WIDTH = 3.5
CANDLE_BODY_EDGE = 1.2
CANDLE_WICK_WIDTH = 1.2
CANDLE_WICK_ALPHA = 0.95
DPI = 300
MA_LINE_BASE = 1.7
MA_LINE_MA5 = 1.4
BB_LINE = 1.1
MARKER_SIZE = 140
VOL_BAR_WIDTH = 0.85


def render(df: pd.DataFrame, symbol: str, timeframe: str = "1d", dark: bool = False):
    """Render the canonical price canvas consumed by ``chart_image`` overlays.

    The overlay pipeline owns annotations; this function only provides the
    stable figure/axes contract and the base OHLC rendering.
    """
    frame = df.copy()
    frame.columns = [str(column).lower() for column in frame.columns]
    required = {"open", "high", "low", "close"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"missing OHLC columns: {sorted(missing)}")

    background = "#111827" if dark else COLOR_BG
    foreground = "#F3F4F6" if dark else COLOR_TEXT
    up = "#22C55E" if dark else COLOR_UP
    down = "#EF4444" if dark else COLOR_DOWN
    fig, ax = plt.subplots(figsize=(14, 7))
    fig.patch.set_facecolor(background)
    ax.set_facecolor(background)

    dates = [mdates.date2num(value) for value in frame.index]
    if len(dates) > 1:
        width = max((dates[-1] - dates[0]) / len(dates) * 0.7, 0.02)
    else:
        width = 0.6
    for date_num, (_, row) in zip(dates, frame.iterrows()):
        color = up if row["close"] >= row["open"] else down
        bottom = min(row["open"], row["close"])
        height = max(abs(row["close"] - row["open"]), 1e-9)
        ax.add_patch(Rectangle((date_num - width / 2, bottom), width, height,
                               facecolor=color, edgecolor=color, linewidth=0.8))
        ax.plot([date_num, date_num], [row["low"], row["high"]], color=color,
                linewidth=0.9, solid_capstyle="round")

    tf_label = {"1d": "일봉", "1D": "일봉", "1w": "주봉", "1wk": "주봉",
                "4h": "4시간봉", "4H": "4시간봉", "1M": "월봉",
                "monthly": "월봉"}.get(timeframe, timeframe)
    ax.set_title(f"{symbol} — {tf_label}", fontproperties=FONT_BOLD, fontsize=14, color=foreground)
    ax.set_ylabel("가격", fontproperties=FONT_REGULAR, color=foreground)
    ax.tick_params(axis="both", colors=foreground)
    ax.grid(True, color="#374151" if dark else COLOR_GRID, linewidth=0.5, alpha=0.8)
    ax.xaxis_date()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    for label in ax.get_xticklabels() + ax.get_yticklabels():
        label.set_fontproperties(FONT_REGULAR)
        label.set_color(foreground)
    for spine in ax.spines.values():
        spine.set_color("#4B5563" if dark else "#D1D5DB")
    fig.tight_layout()
    return fig, [ax]

TICKER_TO_KOREAN = {
    "005930.KS": "삼성전자",
    "000660.KS": "SK하이닉스",
    "373220.KS": "LG에너지솔루션",
    "005380.KS": "현대차",
    "000270.KS": "기아",
    "035720.KS": "카카오",
    "035420.KS": "네이버",
    "068270.KS": "셀트리온",
    "NVDA": "엔비디아",
    "AAPL": "애플",
    "TSLA": "테슬라",
    "MSFT": "마이크로소프트",
    "GOOGL": "구글",
    "AMZN": "아마존",
    "META": "메타",
    "BTC-USD": "비트코인",
    "ETH-USD": "이더리움",
}


def get_ticker_name(ticker: str) -> str:
    if not ticker:
        return ticker
    t = ticker.strip()
    if t in TICKER_TO_KOREAN:
        return TICKER_TO_KOREAN[t]
    if "." in t:
        base = t.split(".")[0]
        if base in TICKER_TO_KOREAN:
            return TICKER_TO_KOREAN[base]
    if t.isdigit() and len(t) == 6:
        if f"{t}.KS" in TICKER_TO_KOREAN:
            return TICKER_TO_KOREAN[f"{t}.KS"]
        if f"{t}.KQ" in TICKER_TO_KOREAN:
            return TICKER_TO_KOREAN[f"{t}.KQ"]
    return t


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


def candle_ma_volume(ticker: str = "AAPL", period: str = "1y", interval: str = "1d", outdir: str | None = None, df: pd.DataFrame | None = None):
    if df is None:
        df = fetch_data(ticker, period, interval=interval)
    df = add_ma(df)
    df = add_buy_sell_signals(df)
    supports, resistances = find_support_resistance(df)

    fig, axes = plt.subplots(2, 1, figsize=FIG_WEEKLY if interval == "1w" else FIG_DAILY, gridspec_kw={"height_ratios": [3, 1]})
    ax_price = axes[0]
    ax_vol = axes[1]

    for idx, row in df.iterrows():
        date_num = mdates.date2num(idx)
        open_, close = row["Open"], row["Close"]
        high, low = row["High"], row["Low"]
        color = COLOR_UP if close >= open_ else COLOR_DOWN
        height = abs(close - open_)
        bottom = min(open_, close)
        if height == 0:
            height = 1e-6
        rect = Rectangle((date_num - CANDLE_BODY_WIDTH / 2, bottom), CANDLE_BODY_WIDTH, height, facecolor=color, edgecolor=color, linewidth=CANDLE_BODY_EDGE, zorder=3)
        ax_price.add_patch(rect)
        ax_price.plot([date_num, date_num], [low, high], color=color, linewidth=CANDLE_WICK_WIDTH, alpha=CANDLE_WICK_ALPHA, solid_capstyle="round", zorder=3)

    ax_price.plot(df.index, df["MA5"], color=COLOR_MA1, linewidth=MA_LINE_MA5, label="MA5", zorder=4)
    ax_price.plot(df.index, df["MA20"], color=COLOR_MA2, linewidth=MA_LINE_BASE, label="MA20", zorder=4)
    ax_price.plot(df.index, df["MA40"], color=COLOR_MA3, linewidth=MA_LINE_BASE, label="MA40", zorder=4)
    ma200 = df["MA200"].copy()
    first_valid = ma200.first_valid_index()
    if first_valid is not None and first_valid != ma200.index[0]:
        ma200.loc[:first_valid] = ma200.loc[first_valid]
    ax_price.plot(ma200.index, ma200.values, color=COLOR_MA4, linewidth=MA_LINE_BASE, label="MA200", zorder=4)

    df = add_bollinger(df)
    ax_price.plot(df.index, df["BB_UPPER"], color=COLOR_BB, linewidth=BB_LINE, linestyle="--", label="BB 상단", zorder=4)
    ax_price.plot(df.index, df["BB_MID"], color=COLOR_BB, linewidth=BB_LINE, linestyle="-", label="BB 중심", zorder=4)
    ax_price.plot(df.index, df["BB_LOWER"], color=COLOR_BB, linewidth=BB_LINE, linestyle="--", label="BB 하단", zorder=4)
    ax_price.fill_between(df.index, df["BB_LOWER"], df["BB_UPPER"], alpha=0.08, color=COLOR_BB, zorder=1)

    buy_df = df[df["BUY_SIGNAL"].notna()]
    sell_df = df[df["SELL_SIGNAL"].notna()]
    ax_price.scatter(buy_df.index, buy_df["BUY_SIGNAL"], marker="^", s=MARKER_SIZE, color=COLOR_UP, label="매수", zorder=6)
    ax_price.scatter(sell_df.index, sell_df["SELL_SIGNAL"], marker="v", s=MARKER_SIZE, color=COLOR_DOWN, label="매도", zorder=6)

    for _, price in supports:
        ax_price.axhline(price, color=COLOR_UP, linestyle="--", linewidth=1.0, alpha=0.7, zorder=3)
    for _, price in resistances:
        ax_price.axhline(price, color=COLOR_DOWN, linestyle="--", linewidth=1.0, alpha=0.7, zorder=3)

    colors_vol = [COLOR_UP if df.loc[idx, "Close"] >= df.loc[idx, "Open"] else COLOR_DOWN for idx in df.index]
    ax_vol.bar(df.index, df["Volume"], color=colors_vol, width=VOL_BAR_WIDTH)

    ax_price.set_facecolor(COLOR_BG)
    ax_vol.set_facecolor(COLOR_BG)
    ax_price.grid(True, color=COLOR_GRID, linewidth=0.5)
    ax_vol.grid(True, color=COLOR_GRID, linewidth=0.5)

    timeframe_label = {"1d": "일봉", "1w": "주봉", "1mo": "월봉"}.get(interval, "일봉")
    display_name = get_ticker_name(ticker)
    title_ticker = f"{display_name} ({ticker})" if display_name != ticker else ticker
    _apply_korean_font(ax_price, title=f"{title_ticker}({timeframe_label}) 캔들 + 이동평균선 + 거래량", ylabel="가격")
    ax_vol.set_ylabel("거래량", fontproperties=FONT_REGULAR, fontsize=11)
    for label in ax_vol.get_xticklabels():
        label.set_fontproperties(FONT_REGULAR)
    for label in ax_vol.get_yticklabels():
        label.set_fontproperties(FONT_REGULAR)
    ax_price.legend(loc="upper left", prop=FONT_REGULAR)

    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_candle_ma_v3.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=DPI, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def rsi_chart(ticker: str = "AAPL", period: str = "1y", outdir: str | None = None, df: pd.DataFrame | None = None):
    if df is None:
        df = fetch_data(ticker, period)
    df = add_rsi(df)

    fig, axes = plt.subplots(2, 1, figsize=(14, 6), gridspec_kw={"height_ratios": [2, 1]})
    ax_price = axes[0]
    ax_rsi = axes[1]

    ax_price.plot(df.index, df["Close"], color=COLOR_TEXT, linewidth=1.5, label="주가")
    ax_price.set_facecolor(COLOR_BG)
    ax_price.grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(ax_price, ylabel="가격")
    ax_price.legend(loc="upper left", prop=FONT_REGULAR)

    ax_rsi.plot(df.index, df["RSI"], color="#8B5CF6", linewidth=1.5, label="RSI(14)")
    ax_rsi.axhline(70, color=COLOR_UP, linestyle="--", linewidth=1)
    ax_rsi.axhline(30, color=COLOR_DOWN, linestyle="--", linewidth=1)
    ax_rsi.fill_between(df.index, 70, 100, where=df["RSI"] >= 70, alpha=0.2, color=COLOR_UP)
    ax_rsi.fill_between(df.index, 0, 30, where=df["RSI"] <= 30, alpha=0.2, color=COLOR_DOWN)
    ax_rsi.set_ylim(0, 100)
    ax_rsi.set_facecolor(COLOR_BG)
    ax_rsi.grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(ax_rsi, ylabel="RSI", xlabel="날짜")
    ax_rsi.legend(loc="upper left", prop=FONT_REGULAR)

    fig.suptitle(f"{ticker} 주가 + RSI", fontproperties=FONT_BOLD, fontsize=14, y=0.98)
    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_rsi_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def bollinger_chart(ticker: str = "AAPL", period: str = "1y", outdir: str | None = None, df: pd.DataFrame | None = None):
    if df is None:
        df = fetch_data(ticker, period)
    df = add_bollinger(df)

    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(df.index, df["Close"], color=COLOR_TEXT, linewidth=1.5, label="주가")
    ax.plot(df.index, df["BB_UPPER"], color=COLOR_UP, linestyle="--", linewidth=1, label="상단밴드")
    ax.plot(df.index, df["BB_MID"], color=COLOR_MA1, linewidth=1.2, label="중심선")
    ax.plot(df.index, df["BB_LOWER"], color=COLOR_DOWN, linestyle="--", linewidth=1, label="하단밴드")
    ax.fill_between(df.index, df["BB_LOWER"], df["BB_UPPER"], alpha=0.15, color=COLOR_MA1)

    ax.set_facecolor(COLOR_BG)
    ax.grid(True, color=COLOR_GRID, linewidth=0.5)
    display_name = get_ticker_name(ticker)
    title_ticker = f"{display_name} ({ticker})" if display_name != ticker else ticker
    _apply_korean_font(ax, title=f"{title_ticker} 볼린저밴드", ylabel="가격", xlabel="날짜")
    ax.legend(loc="upper left", prop=FONT_REGULAR)
    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_bollinger_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def macd_chart(ticker: str = "AAPL", period: str = "1y", outdir: str | None = None, df: pd.DataFrame | None = None):
    if df is None:
        df = fetch_data(ticker, period)
    df = add_macd(df)

    fig, axes = plt.subplots(2, 1, figsize=(14, 6), gridspec_kw={"height_ratios": [2, 1]})
    ax_price = axes[0]
    ax_macd = axes[1]

    ax_price.plot(df.index, df["Close"], color=COLOR_TEXT, linewidth=1.5, label="주가")
    ax_price.set_facecolor(COLOR_BG)
    ax_price.grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(ax_price, ylabel="가격")
    ax_price.legend(loc="upper left", prop=FONT_REGULAR)

    colors_hist = [COLOR_UP if v >= 0 else COLOR_DOWN for v in df["MACD_HIST"].fillna(0)]
    ax_macd.bar(df.index, df["MACD_HIST"].fillna(0), color=colors_hist, width=0.8, label="히스토그램")
    ax_macd.plot(df.index, df["MACD"], color=COLOR_MA1, linewidth=1.2, label="MACD")
    ax_macd.plot(df.index, df["MACD_SIGNAL"], color=COLOR_MA3, linewidth=1.2, label="시그널")
    ax_macd.axhline(0, color=COLOR_TEXT, linewidth=0.8)
    ax_macd.set_facecolor(COLOR_BG)
    ax_macd.grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(ax_macd, ylabel="MACD", xlabel="날짜")
    ax_macd.legend(loc="upper left", prop=FONT_REGULAR)

    display_name = get_ticker_name(ticker)
    title_ticker = f"{display_name} ({ticker})" if display_name != ticker else ticker
    fig.suptitle(f"{title_ticker} 주가 + MACD", fontproperties=FONT_BOLD, fontsize=14, y=0.98)
    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_macd_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)
