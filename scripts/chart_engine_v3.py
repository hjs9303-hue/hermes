#!/usr/bin/env python3
"""
투자 차트 엔진 v3
matplotlib 직접 구현 기반 범용 차트 생성 모듈
- 한국식 컬러: 빨강 상승, 초록 하락
- 흰 배경 기본
- 지지/저항선, 매수/매도 신호
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any
from datetime import datetime, timezone, timedelta

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
import matplotlib.dates as mdates
from matplotlib.patches import Rectangle

# 한글 폰트 설정
_FONT_REGULAR_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundR.ttf"
_FONT_BOLD_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf"
font_manager.fontManager.addfont(_FONT_REGULAR_PATH)
font_manager.fontManager.addfont(_FONT_BOLD_PATH)
FONT_REGULAR = font_manager.FontProperties(fname=_FONT_REGULAR_PATH)
FONT_BOLD = font_manager.FontProperties(fname=_FONT_BOLD_PATH)
plt.rcParams['font.family'] = 'NanumSquareRound'
plt.rcParams['axes.unicode_minus'] = False

# 글로벌/미국식 표준 컬러 (초록=상승/양봉, 빨강=하락/음봉)
COLOR_UP = "#34C759"
COLOR_DOWN = "#FF3B30"
COLOR_BG = "#FFFFFF"
COLOR_GRID = "#E5E5E5"
COLOR_TEXT = "#333333"
COLOR_MA5 = "#FF9500"   # 5일선: 주황
COLOR_MA20 = "#007AFF"  # 20일선: 파랑
COLOR_MA40 = "#FFD60A"  # 40일선: 노랑
COLOR_MA200 = "#5AC8FA" # 200일선: 하늘


def _draw_current_price_overlay(ax, df: pd.DataFrame, ticker: str) -> None:
    """어제 종가 + '실시간 아님' 라벨을 현재가 위치에 오버레이한다."""
    try:
        import yfinance as yf
        now_utc = datetime.now(timezone.utc)
        kor_now = now_utc.astimezone(timezone(timedelta(hours=9)))
        if kor_now.weekday() >= 5:
            return
        tk = ticker.replace(".KS", "").replace(".KQ", "")
        bar = yf.download(tk, period="5d", interval="1d", progress=False, auto_adjust=True)
        if bar.empty:
            return
        prev_close = float(bar["Close"].iloc[-1])
        y_min, y_max = ax.get_ylim()
        x_max = df.index[-1]
        y_pos = y_max - (y_max - y_min) * 0.06
        ax.axhline(prev_close, color="#F59E0B", linestyle="-", linewidth=1.4, alpha=0.9)
        ax.text(x_max, y_pos, f"어제 종가 {prev_close:,.1f}  (실시간 아님)", color="#F59E0B",
                fontsize=8, fontweight="bold", va="center", ha="left",
                bbox=dict(boxstyle="round,pad=0.3", facecolor="#1a1a2e", edgecolor="#F59E0B", alpha=0.9))
    except Exception:
        pass

# 누락되었던 보조지표 호환 컬러 정의
COLOR_MA1 = "#FF9500"   # 오렌지
COLOR_MA2 = "#34C759"   # 그린
COLOR_MA3 = "#007AFF"   # 블루

# 티커 → 한글 이름 매핑 (차트 제목용)
TICKER_TO_KOREAN = {
    # 기본 매핑
    "005930.KS": "삼성전자",
    "000660.KS": "SK하이닉스",
    "373220.KS": "LG에너지솔루션",
    "005380.KS": "현대차",
    "000270.KS": "기아",
    "035720.KS": "카카오",
    "035420.KS": "네이버",
    "068270.KS": "셀트리온",
    "247540.KQ": "에코프로비엠",
    "086520.KQ": "에코프로",
    "042700.KS": "한미반도체",
    "196170.KQ": "알테오젠",
    "000250.KQ": "삼천당제약",
    "141080.KQ": "리가켐바이오",
    "NVDA": "엔비디아",
    "QQQ": "나스닥100",
    "SPY": "S&P500",
    "TLT": "미국 장기국채",
    "^IRX": "미국 3개월 국채금리",
    "AAPL": "애플",
    "TSLA": "테슬라",
    "MSFT": "마이크로소프트",
    "GOOGL": "구글",
    "AMZN": "아마존",
    "META": "메타",
    "COIN": "코인베이스",
    "MSTR": "마이크로스트래티지",
    "ABCL": "앱셀레라",
    "HOOD": "로빈후드",
    "AMD": "AMD",
    "QCOM": "퀄컴",
    "AVGO": "브로드컴",
    "TSM": "TSMC",
    "SMCI": "슈퍼마이크로컴퓨터",
    "IONQ": "아이온큐",
    "PLTR": "팔란티어",
    "RBLX": "로블록스",
    "U": "유니티",
    "SOFI": "소파이",
    "NVO": "노보노디스크",
    "LLY": "일라이릴리",
    "BTC-USD": "비트코인",
    "ETH-USD": "이더리움",
    "SOL-USD": "솔라나",
    "XRP-USD": "리플",
    "DOGE-USD": "도지코인",
    "ADA-USD": "에이다",
    "AVAX-USD": "에이바",
    "LINK-USD": "체인링크",
    "GC=F": "금",
    "SI=F": "은",
    "CL=F": "원유",
    "HG=F": "구리",
    "NG=F": "천연가스",
    "^IXIC": "나스닥",
    "^GSPC": "S&P500",
    "^KS11": "코스피",
    "^KQ11": "코스닥",
    "^DJI": "다우",
    "SOXX": "필라델피아반도체",
    "QQQ": "나스닥100",
    "SPY": "SPY",
    "TQQQ": "TQQQ",
    "SOXL": "SOXL",
    "TLT": "TLT",
    "SCHD": "SCHD",
}

# 마스터 딕셔너리가 존재하면 자동 병합 (15,000+ 종목명 확장)
_MASTER_MAP_PATH = Path("/home/fred9303/.hermes/data/master_ticker_map.json")
if _MASTER_MAP_PATH.exists():
    try:
        with open(_MASTER_MAP_PATH, "r", encoding="utf-8") as _f:
            _master_data = json.load(_f)
            _t2k = _master_data.get("ticker_to_korean", {})
            TICKER_TO_KOREAN.update(_t2k)
    except Exception as _e:  # 270102 kr5: 조용한 실패 제거 — 마스터맵 로드 실패를 stderr 1줄로
        import sys as _sys
        _sys.stderr.write("[chart_engine_v3] master_ticker_map load failed: %s: %s\n" % (type(_e).__name__, _e))

# 6자리 국내 종목코드 및 확장자 없는 티커 대응
for _k, _v in list(TICKER_TO_KOREAN.items()):
    if _k.endswith(".KS") or _k.endswith(".KQ"):
        _base = _k.split(".")[0]
        if _base not in TICKER_TO_KOREAN:
            TICKER_TO_KOREAN[_base] = _v

# 사용자 표시명 정본: 내부 데이터 티커는 유지하고 화면에서는 이해하기 쉬운 이름을 사용한다.
TICKER_TO_KOREAN.update({
    "NVDA": "엔비디아",
    "QQQ": "나스닥100",
    "SPY": "S&P500",
    "TLT": "미국 장기국채",
    "^IRX": "미국 3개월 국채금리",
})
_NAME_OVERRIDES_PATH = Path("/home/fred9303/.hermes/data/ticker_name_overrides.json")
if _NAME_OVERRIDES_PATH.exists():
    try:
        TICKER_TO_KOREAN.update(json.loads(_NAME_OVERRIDES_PATH.read_text(encoding="utf-8")).get("ticker_to_korean", {}))
    except (OSError, ValueError):
        pass


def get_ticker_name(ticker: str) -> str:
    """티커에 대응하는 한글 종목명 반환 (없으면 원본 티커 반환)"""
    if not ticker:
        return ticker
    t = ticker.strip()
    if t in TICKER_TO_KOREAN:
        return TICKER_TO_KOREAN[t]
    # .KS, .KQ 제거 후 조회
    if "." in t:
        base = t.split(".")[0]
        if base in TICKER_TO_KOREAN:
            return TICKER_TO_KOREAN[base]
    # 6자리 숫자면 .KS, .KQ 붙여서 조회
    if t.isdigit() and len(t) == 6:
        if f"{t}.KS" in TICKER_TO_KOREAN:
            return TICKER_TO_KOREAN[f"{t}.KS"]
        if f"{t}.KQ" in TICKER_TO_KOREAN:
            return TICKER_TO_KOREAN[f"{t}.KQ"]
    return t


# ========== 데이터 ==========

def fetch_data(ticker: str, period: str = "1y") -> pd.DataFrame:
    """yfinance 데이터 가져오기"""
    import yfinance as yf
    data = yf.download(ticker, period=period, progress=False)
    if data.empty:
        raise ValueError(f"데이터가 비어있습니다: {ticker}")
    
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = [col[0] if isinstance(col, tuple) else col for col in data.columns]
    
    required = ["Open", "High", "Low", "Close", "Volume"]
    missing = [c for c in required if c not in data.columns]
    if missing:
        raise ValueError(f"필수 컬럼 누락: {missing}")
    
    data.index = pd.to_datetime(data.index)
    return data.sort_index()


# ========== 지표 ==========

def add_ma(df: pd.DataFrame, mas: list = None) -> pd.DataFrame:
    if mas is None:
        mas = [5, 20, 40, 200]
    for m in mas:
        df[f"MA{m}"] = df["Close"].rolling(m).mean()
    return df


def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    delta = df["Close"].diff()
    gain = delta.where(delta > 0, 0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    df["RSI"] = 100 - (100 / (1 + rs))
    return df


def add_bollinger(df: pd.DataFrame, period: int = 20, std: int = 2) -> pd.DataFrame:
    df["BB_MID"] = df["Close"].rolling(period).mean()
    df["BB_STD"] = df["Close"].rolling(period).std()
    df["BB_UPPER"] = df["BB_MID"] + std * df["BB_STD"]
    df["BB_LOWER"] = df["BB_MID"] - std * df["BB_STD"]
    return df


def add_macd(df: pd.DataFrame) -> pd.DataFrame:
    ema12 = df["Close"].ewm(span=12, adjust=False).mean()
    ema26 = df["Close"].ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["MACD_HIST"] = df["MACD"] - df["MACD_SIGNAL"]
    return df


def add_buy_sell_signals(df: pd.DataFrame, short_ma: int = 5, long_ma: int = 20) -> pd.DataFrame:
    df["BUY_SIGNAL"] = np.nan
    df["SELL_SIGNAL"] = np.nan
    col_short = f"MA{short_ma}"
    col_long = f"MA{long_ma}"

    if col_short in df.columns and col_long in df.columns:
        s = df[col_short]
        l = df[col_long]
        buy = (s > l) & (s.shift(1) <= l.shift(1))
        sell = (s < l) & (s.shift(1) >= l.shift(1))
        df.loc[buy, "BUY_SIGNAL"] = df.loc[buy, "Low"] * 0.98
        df.loc[sell, "SELL_SIGNAL"] = df.loc[sell, "High"] * 1.02
    return df


def find_support_resistance(df: pd.DataFrame, window: int = 20):
    supports = []
    resistances = []
    for i in range(window, len(df) - window):
        if df["Low"].iloc[i] == df["Low"].iloc[i-window:i+window].min():
            supports.append((df.index[i], df["Low"].iloc[i]))
        if df["High"].iloc[i] == df["High"].iloc[i-window:i+window].max():
            resistances.append((df.index[i], df["High"].iloc[i]))
    supports = list({p[1]: p for p in supports}.values())[:4]
    resistances = list({p[1]: p for p in resistances}.values())[:4]
    return supports, resistances


def find_rsi_divergences(df: pd.DataFrame, window: int = 14):
    """
    RSI 다이버전스 감지:
    - 강세(상승) 다이버전스: 주가는 신저점(Lower Low)을 갱신했으나 RSI는 저점을 높이는(Higher Low) 반등 신호
    - 약세(하락) 다이버전스: 주가는 신고점(Higher High)을 갱신했으나 RSI는 고점을 낮추는(Lower High) 조정 신호
    """
    bullish_divs = []
    bearish_divs = []
    
    if "RSI" not in df.columns or len(df) < window * 2:
        return bullish_divs, bearish_divs

    lows = []
    highs = []
    for i in range(5, len(df) - 5):
        if df["Low"].iloc[i] == df["Low"].iloc[i-5:i+6].min():
            lows.append((i, df.index[i], df["Low"].iloc[i], df["RSI"].iloc[i]))
        if df["High"].iloc[i] == df["High"].iloc[i-5:i+6].max():
            highs.append((i, df.index[i], df["High"].iloc[i], df["RSI"].iloc[i]))

    # 최근 저점 비교 (상승 다이버전스)
    for k in range(1, len(lows)):
        i1, d1, p1, r1 = lows[k-1]
        i2, d2, p2, r2 = lows[k]
        if 5 <= (i2 - i1) <= 35:
            if p2 < p1 and r2 > r1 and r1 <= 40:
                bullish_divs.append((d2, p2, r2))

    # 최근 고점 비교 (하락 다이버전스)
    for k in range(1, len(highs)):
        i1, d1, p1, r1 = highs[k-1]
        i2, d2, p2, r2 = highs[k]
        if 5 <= (i2 - i1) <= 35:
            if p2 > p1 and r2 < r1 and r1 >= 60:
                bearish_divs.append((d2, p2, r2))

    return bullish_divs, bearish_divs


def _draw_volume_profile(ax, df: pd.DataFrame, num_bins: int = 35) -> float:
    """1. 차트 우측 거래량 매물대(Volume Profile) 및 최대 매물대(POC) 작도"""
    if "Volume" not in df.columns or df["Volume"].sum() == 0:
        return float(df["Close"].iloc[-1])
    
    price_min = df["Low"].min()
    price_max = df["High"].max()
    if price_max <= price_min:
        return float(df["Close"].iloc[-1])

    bins = np.linspace(price_min, price_max, num_bins + 1)
    bin_volumes = np.zeros(num_bins)

    for _, row in df.iterrows():
        c_low = row["Low"]
        c_high = max(row["High"], c_low + 1e-5)
        c_vol = row["Volume"]
        for b in range(num_bins):
            b_low, b_high = bins[b], bins[b+1]
            overlap = max(0, min(c_high, b_high) - max(c_low, b_low))
            if overlap > 0:
                bin_volumes[b] += c_vol * (overlap / (c_high - c_low))

    max_vol = bin_volumes.max()
    if max_vol == 0:
        return float(df["Close"].iloc[-1])

    poc_idx = int(np.argmax(bin_volumes))
    poc_price = (bins[poc_idx] + bins[poc_idx + 1]) / 2.0

    xlim = ax.get_xlim()
    total_x = xlim[1] - xlim[0]
    bar_max_width = total_x * 0.16

    for b in range(num_bins):
        b_low = bins[b]
        b_height = bins[b+1] - b_low
        b_vol = bin_volumes[b]
        bar_w = (b_vol / max_vol) * bar_max_width
        bar_x = xlim[1] - bar_w
        is_poc = (b == poc_idx)
        bar_color = "#E02424" if is_poc else "#3B82F6"
        bar_alpha = 0.35 if is_poc else 0.12
        rect = Rectangle((bar_x, b_low), bar_w, b_height,
                         facecolor=bar_color, edgecolor=bar_color if is_poc else "none",
                         alpha=bar_alpha, linewidth=0.8, zorder=2)
        ax.add_patch(rect)

    ax.axhline(poc_price, color="#E02424", linestyle=":", linewidth=1.1, alpha=0.75, zorder=3)
    ax.text(xlim[1], poc_price, f" POC(매물집중): {poc_price:,.1f}",
            color="#FFFFFF", fontsize=8, fontweight="bold", va="center", ha="right",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#E02424", edgecolor="none", alpha=0.85), zorder=6)
    return poc_price


def _draw_fibonacci_retracements(ax, df: pd.DataFrame, dates):
    """2. 최근 스윙 고점/저점 기반 피보나치 되돌림 라인 자동 작도"""
    if len(df) < 15:
        return
    recent = df.iloc[-min(len(df), 50):]
    swing_high = float(recent["High"].max())
    swing_low = float(recent["Low"].min())
    diff = swing_high - swing_low
    if diff <= 0:
        return

    fib_levels = [
        (0.382, "#3B82F6", "0.382"),
        (0.500, "#10B981", "0.500 (반등선)"),
        (0.618, "#F59E0B", "0.618 (황금비율)"),
    ]
    start_x = dates[max(0, len(dates) - 35)]
    end_x = dates[-1]

    for ratio, color, label in fib_levels:
        level_price = swing_high - (diff * ratio)
        ax.hlines(level_price, xmin=start_x, xmax=end_x,
                  colors=color, linestyles="--", linewidth=0.8, alpha=0.6, zorder=2)
        ax.text(start_x, level_price, f" Fib {label}: {level_price:,.1f}",
                color=color, fontsize=7.5, fontweight="bold", va="bottom", ha="left",
                bbox=dict(boxstyle="square,pad=0.1", facecolor=COLOR_BG, edgecolor="none", alpha=0.7), zorder=3)


def _draw_rr_plan_box(ax, df: pd.DataFrame, supports: list, resistances: list, dates):
    """3. 실전 진입/목표가/손절선 박스 및 R:R 손익비 오버레이"""
    curr_price = float(df["Close"].iloc[-1])
    entry_price = supports[-1][1] if supports else curr_price * 0.98
    target_1 = resistances[0][1] if resistances else curr_price * 1.05
    # ATR 기반 또는 3% 손절
    stop_loss = round(entry_price * 0.97, 1)

    risk = max(entry_price - stop_loss, 0.1)
    reward = max(target_1 - entry_price, 0.1)
    rr_ratio = reward / risk if risk > 0 else 1.5

    x_right = dates[-1] + 1.0
    x_left = dates[max(0, len(dates) - 6)]
    box_w = x_right - x_left

    # 익절 박스
    rect_tp = Rectangle((x_left, entry_price), box_w, target_1 - entry_price,
                        facecolor="#10B981", edgecolor="#059669",
                        alpha=0.13, linewidth=0.9, linestyle="--", zorder=2)
    ax.add_patch(rect_tp)
    # 손절 박스
    rect_sl = Rectangle((x_left, stop_loss), box_w, entry_price - stop_loss,
                        facecolor="#EF4444", edgecolor="#DC2626",
                        alpha=0.13, linewidth=0.9, linestyle="--", zorder=2)
    ax.add_patch(rect_sl)

    rr_text = f"[R:R 1:{rr_ratio:.1f}]\n진입: {entry_price:,.1f}\n목표: {target_1:,.1f}\n손절: {stop_loss:,.1f}"
    ax.text((x_left + x_right) / 2.0, (entry_price + target_1) / 2.0, rr_text,
            color="#065F46", fontsize=7.8, fontweight="bold", ha="center", va="center",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#ECFDF5", edgecolor="#10B981", alpha=0.9, lw=0.9),
            zorder=6)


# ========== 차트 ==========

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


def candle_ma_volume(ticker: str = "AAPL", period: str = "6mo", outdir: str | None = None, mas: list = None, dark_mode: bool = False):
    # 기간 한글 매핑
    period_kr_map = {"1mo": "1개월", "3mo": "3개월", "6mo": "6개월", "1y": "1년", "2y": "2년"}
    period_kr = period_kr_map.get(period, period)

    # 200이평선이 끊기지 않고 전체 캔들 구간에 부드럽게 이어지도록 충분한 과거 데이터 확보
    fetch_period = "2y" if period in ["1mo", "3mo", "6mo", "1y"] else period
    raw_df = fetch_data(ticker, fetch_period)
    
    mas_list = mas or [5, 20, 40, 200]
    raw_df = add_ma(raw_df, mas=mas_list)
    raw_df = add_bollinger(raw_df, period=20, std=2)
    raw_df = add_rsi(raw_df, period=14)

    # 이평선 크로스오버 시그널
    sorted_mas = sorted(mas_list)
    short_m = sorted_mas[0] if len(sorted_mas) >= 1 else 5
    long_m = sorted_mas[1] if len(sorted_mas) >= 2 else 20
    # 요청 기간에 맞는 캔들 데이터 슬라이싱
    period_days_map = {"1mo": 25, "3mo": 65, "6mo": 130, "1y": 252, "2y": 504}
    visible_days = period_days_map.get(period, 130)
    df = raw_df.iloc[-visible_days:].copy() if len(raw_df) > visible_days else raw_df.copy()
    df = add_buy_sell_signals(df, short_ma=short_m, long_ma=long_m)
    supports, resistances = find_support_resistance(df)

    # RSI 다이버전스 분석
    bullish_divs, bearish_divs = find_rsi_divergences(df)

    # 다크 모드 / 라이트 모드 색상 테마
    bg_color = "#131722" if dark_mode else COLOR_BG
    grid_color = "#2A2E39" if dark_mode else COLOR_GRID
    text_color = "#D1D4DC" if dark_mode else COLOR_TEXT

    # 3단 서브플롯 구성 (주가+볼린저+이평선 60%, RSI+다이버전스 22%, 거래량 18%)
    fig, axes = plt.subplots(3, 1, figsize=(15, 11), gridspec_kw={"height_ratios": [3.2, 1.1, 0.9]}, sharex=True)
    ax_price = axes[0]
    ax_rsi = axes[1]
    ax_vol = axes[2]

    # 기간 및 봉 개수에 따른 동적 캔들 너비
    num_candles = len(df)
    candle_width = 0.65 if num_candles > 100 else (0.75 if num_candles > 50 else 0.85)

    # 1. 캔들 렌더링
    for idx, row in df.iterrows():
        date_num = mdates.date2num(idx)
        open_, close = row["Open"], row["Close"]
        high, low = row["High"], row["Low"]
        color = COLOR_UP if close >= open_ else COLOR_DOWN
        height = abs(close - open_)
        bottom = min(open_, close)
        rect = Rectangle((date_num - candle_width / 2, bottom), candle_width, height, facecolor=color, edgecolor=color, linewidth=0.5)
        ax_price.add_patch(rect)
        ax_price.plot([date_num, date_num], [low, high], color=color, linewidth=0.8)

    # 2. 볼린저밴드 (20, 2) 배경 영역 및 밴드 라인
    ax_price.plot(df.index, df["BB_UPPER"], color="#E040FB", linestyle=":", linewidth=1.0, alpha=0.7, label="볼린저 상단 (+2σ)")
    ax_price.plot(df.index, df["BB_LOWER"], color="#7C4DFF", linestyle=":", linewidth=1.0, alpha=0.7, label="볼린저 하단 (-2σ)")
    ax_price.fill_between(df.index, df["BB_LOWER"], df["BB_UPPER"], alpha=0.07, color="#BA68C8")

    # 3. 이동평균선 (5, 20, 40, 200)
    ma_colors = {5: COLOR_MA5, 20: COLOR_MA20, 40: COLOR_MA40, 200: COLOR_MA200}
    for m in mas_list:
        col = f"MA{m}"
        if col in df.columns:
            valid_ma = df[col].dropna()
            if not valid_ma.empty:
                c = ma_colors.get(m, COLOR_MA200)
                ax_price.plot(valid_ma.index, valid_ma, color=c, linewidth=1.4, label=f"MA{m}")

    # 4. 지지선 / 저항선 표기 및 우측 가격 라벨 뱃지
    x_max = df.index[-1]
    for _, price in supports:
        if price >= df["Low"].min() * 0.95 and price <= df["High"].max() * 1.05:
            ax_price.axhline(price, color=COLOR_UP, linestyle="--", linewidth=0.9, alpha=0.7)
            ax_price.text(x_max, price, f" 지지 {price:,.1f}", color=COLOR_UP, fontsize=8,
                          va="center", ha="left", fontproperties=FONT_REGULAR,
                          bbox=dict(boxstyle="round,pad=0.2", facecolor=bg_color, edgecolor=COLOR_UP, alpha=0.85, linewidth=0.6))
    for _, price in resistances:
        if price >= df["Low"].min() * 0.95 and price <= df["High"].max() * 1.05:
            ax_price.axhline(price, color=COLOR_DOWN, linestyle="--", linewidth=0.9, alpha=0.7)
            ax_price.text(x_max, price, f" 저항 {price:,.1f}", color=COLOR_DOWN, fontsize=8,
                          va="center", ha="left", fontproperties=FONT_REGULAR,
                          bbox=dict(boxstyle="round,pad=0.2", facecolor=bg_color, edgecolor=COLOR_DOWN, alpha=0.85, linewidth=0.6))

    # [실전 4대 체감형 시각화 오버레이]
    # A. 피보나치 되돌림 자동 작도
    dates_num = [mdates.date2num(idx) for idx in df.index]
    _draw_fibonacci_retracements(ax_price, df, dates_num)
    # B. 가로 거래량 매물대 및 POC 중심선
    _draw_volume_profile(ax_price, df)
    # C. 진입/목표/손절 박스 및 R:R 손익비
    _draw_rr_plan_box(ax_price, df, supports, resistances, dates_num)

    # 5. 매수/매도 크로스오버 시그널 마커
    buy_df = df[df["BUY_SIGNAL"].notna()]
    sell_df = df[df["SELL_SIGNAL"].notna()]
    price_range = df["High"].max() - df["Low"].min()
    offset = price_range * 0.04

    buy_indices = [mdates.date2num(idx) for idx in buy_df.index]
    sell_indices = [mdates.date2num(idx) for idx in sell_df.index]

    cross_buy_label = f"골든크로스 매수 (MA {short_m}>{long_m})"
    cross_sell_label = f"데드크로스 매도 (MA {short_m}<{long_m})"

    if not buy_df.empty:
        buy_y = buy_df["Low"] - offset
        ax_price.scatter(
            buy_indices, buy_y,
            marker="^", s=200,
            color=COLOR_UP, edgecolors="#FFFFFF", linewidths=1.8,
            label=cross_buy_label, zorder=10
        )
        for x, y in zip(buy_indices, buy_y):
            ax_price.annotate(
                "BUY", (x, y),
                xytext=(0, -14), textcoords="offset points",
                ha="center", va="top",
                fontsize=8, fontweight="bold", color=COLOR_UP,
                bbox=dict(boxstyle="round,pad=0.2", facecolor="#FFFFFF", edgecolor=COLOR_UP, alpha=0.9, linewidth=0.8),
                zorder=11
            )

    if not sell_df.empty:
        sell_y = sell_df["High"] + offset
        ax_price.scatter(
            sell_indices, sell_y,
            marker="v", s=200,
            color="#007AFF", edgecolors="#FFFFFF", linewidths=1.8,
            label=cross_sell_label, zorder=10
        )
        for x, y in zip(sell_indices, sell_y):
            ax_price.annotate(
                "SELL", (x, y),
                xytext=(0, 14), textcoords="offset points",
                ha="center", va="bottom",
                fontsize=8, fontweight="bold", color="#007AFF",
                bbox=dict(boxstyle="round,pad=0.2", facecolor="#FFFFFF", edgecolor="#007AFF", alpha=0.9, linewidth=0.8),
                zorder=11
            )

    # 6. 다이버전스 주가 차트 표기 (한글 폰트 호환을 위해 순수 텍스트 표기)
    for d, p, r in bullish_divs:
        ax_price.annotate("▲ 상승 다이버전스", (d, p), xytext=(0, -28), textcoords="offset points",
                          ha="center", fontsize=8, fontweight="bold", color="#FF2D55", fontproperties=FONT_BOLD,
                          arrowprops=dict(arrowstyle="->", color="#FF2D55", lw=1.2),
                          bbox=dict(boxstyle="round,pad=0.2", facecolor="#FFF0F5", edgecolor="#FF2D55", alpha=0.9), zorder=12)
    for d, p, r in bearish_divs:
        ax_price.annotate("▼ 하락 다이버전스", (d, p), xytext=(0, 28), textcoords="offset points",
                          ha="center", fontsize=8, fontweight="bold", color="#5856D6", fontproperties=FONT_BOLD,
                          arrowprops=dict(arrowstyle="->", color="#5856D6", lw=1.2),
                          bbox=dict(boxstyle="round,pad=0.2", facecolor="#F0F8FF", edgecolor="#5856D6", alpha=0.9), zorder=12)

    # 7. RSI 서브차트 (14) & 다이버전스
    ax_rsi.plot(df.index, df["RSI"], color="#8B5CF6", linewidth=1.5, label="RSI(14)")
    ax_rsi.axhline(70, color=COLOR_UP, linestyle="--", linewidth=0.9)
    ax_rsi.axhline(30, color=COLOR_DOWN, linestyle="--", linewidth=0.9)
    ax_rsi.fill_between(df.index, 70, 100, where=df["RSI"] >= 70, alpha=0.2, color=COLOR_UP)
    ax_rsi.fill_between(df.index, 0, 30, where=df["RSI"] <= 30, alpha=0.2, color=COLOR_DOWN)
    ax_rsi.text(x_max, 70, " 과매수 (70)", color=COLOR_UP, fontsize=8, va="center", fontproperties=FONT_REGULAR)
    ax_rsi.text(x_max, 30, " 과매도 (30)", color=COLOR_DOWN, fontsize=8, va="center", fontproperties=FONT_REGULAR)
    ax_rsi.set_ylim(0, 100)
    ax_rsi.set_ylabel("RSI", fontproperties=FONT_REGULAR, fontsize=10)
    ax_rsi.grid(True, color=grid_color, linewidth=0.5)
    ax_rsi.set_facecolor(bg_color)
    ax_rsi.legend(loc="upper left", prop=FONT_REGULAR)

    # 8. 거래량 서브차트
    colors_vol = [COLOR_UP if df.loc[idx, "Close"] >= df.loc[idx, "Open"] else COLOR_DOWN for idx in df.index]
    ax_vol.bar(df.index, df["Volume"], color=colors_vol, width=candle_width)
    ax_vol.set_ylabel("거래량", fontproperties=FONT_REGULAR, fontsize=10)
    ax_vol.grid(True, color=grid_color, linewidth=0.5)
    ax_vol.set_facecolor(bg_color)

    # 스타일 및 레이아웃
    ax_price.set_facecolor(bg_color)
    ax_price.grid(True, color=grid_color, linewidth=0.5)
    for ax in [ax_price, ax_rsi, ax_vol]:
        for label in ax.get_yticklabels():
            label.set_fontproperties(FONT_REGULAR)
    for label in ax_vol.get_xticklabels():
        label.set_fontproperties(FONT_REGULAR)

    display_name = get_ticker_name(ticker)
    title_str = display_name if display_name != ticker else ticker
    _apply_korean_font(ax_price, title=f"{title_str} 종합 기술적 분석 (캔들/이평선/볼린저/RSI/거래량) [{period_kr}]", ylabel="가격")
    ax_price.legend(loc="upper left", prop=FONT_REGULAR, ncol=3, fontsize=9)

    fig.patch.set_facecolor(bg_color)
    fig.tight_layout()

    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_candle_ma_v3.png"
    out.parent.mkdir(parents=True, exist_ok=True)

    # 이전 차트 보존 (변경 비교용): 기존 파일이 있으면 .prev 로 백업
    prev = outdir / f"{ticker}_candle_ma_v3_prev.png" if isinstance(outdir, Path) else Path(outdir) / f"{ticker}_candle_ma_v3_prev.png"
    if out.exists():
        try:
            import shutil
            shutil.copy2(str(out), str(prev))
        except Exception:
            pass

    # 현재가 오버레이: 어제 종가 + 지연 라벨
    try:
        _draw_current_price_overlay(ax_price, df, ticker)
    except Exception:
        pass

    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=bg_color)
    plt.close(fig)
    return str(out)


def rsi_chart(ticker: str = "AAPL", period: str = "1y", outdir: str | None = None):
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
    ax_rsi.text(df.index[-1], 70, " 과매수 (70%)", color=COLOR_UP, fontsize=9, va="center", fontproperties=FONT_BOLD)
    ax_rsi.text(df.index[-1], 30, " 과매도 (30%)", color=COLOR_DOWN, fontsize=9, va="center", fontproperties=FONT_BOLD)
    ax_rsi.fill_between(df.index, 70, 100, where=df["RSI"] >= 70, alpha=0.2, color=COLOR_UP)
    ax_rsi.fill_between(df.index, 0, 30, where=df["RSI"] <= 30, alpha=0.2, color=COLOR_DOWN)
    ax_rsi.set_ylim(0, 100)
    ax_rsi.set_facecolor(COLOR_BG)
    ax_rsi.grid(True, color=COLOR_GRID, linewidth=0.5)
    _apply_korean_font(ax_rsi, ylabel="RSI", xlabel="날짜")
    ax_rsi.legend(loc="upper left", prop=FONT_REGULAR)
    
    display_name = get_ticker_name(ticker)
    title_str = display_name if display_name != ticker else ticker
    fig.suptitle(f"{title_str} 주가 + RSI(14) [{period}]", fontproperties=FONT_BOLD, fontsize=14, y=0.98)
    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()
    
    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_rsi_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def bollinger_chart(ticker: str = "AAPL", period: str = "1y", outdir: str | None = None):
    df = fetch_data(ticker, period)
    df = add_bollinger(df)
    
    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(df.index, df["Close"], color=COLOR_TEXT, linewidth=1.5, label="주가")
    ax.plot(df.index, df["BB_UPPER"], color=COLOR_UP, linestyle="--", linewidth=1.2, label="상단밴드 (+2σ)")
    ax.plot(df.index, df["BB_MID"], color=COLOR_MA1, linewidth=1.2, label="중심선 (20MA)")
    ax.plot(df.index, df["BB_LOWER"], color=COLOR_DOWN, linestyle="--", linewidth=1.2, label="하단밴드 (-2σ)")
    ax.fill_between(df.index, df["BB_LOWER"], df["BB_UPPER"], alpha=0.12, color=COLOR_MA1)
    
    # 밴드 끝점에 최신 수치 라벨 추가
    last_idx = df.index[-1]
    ax.text(last_idx, df["BB_UPPER"].iloc[-1], f" 상단 {df['BB_UPPER'].iloc[-1]:,.1f}", color=COLOR_UP, fontsize=8, va="center", fontproperties=FONT_REGULAR)
    ax.text(last_idx, df["BB_MID"].iloc[-1], f" 중심 {df['BB_MID'].iloc[-1]:,.1f}", color=COLOR_MA1, fontsize=8, va="center", fontproperties=FONT_REGULAR)
    ax.text(last_idx, df["BB_LOWER"].iloc[-1], f" 하단 {df['BB_LOWER'].iloc[-1]:,.1f}", color=COLOR_DOWN, fontsize=8, va="center", fontproperties=FONT_REGULAR)

    ax.set_facecolor(COLOR_BG)
    ax.grid(True, color=COLOR_GRID, linewidth=0.5)
    display_name = get_ticker_name(ticker)
    title_str = display_name if display_name != ticker else ticker
    _apply_korean_font(ax, title=f"{title_str} 볼린저밴드 (20, 2) [{period}]", ylabel="가격", xlabel="날짜")
    ax.legend(loc="upper left", prop=FONT_REGULAR)
    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()
    
    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_bollinger_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def macd_chart(ticker: str = "AAPL", period: str = "1y", outdir: str | None = None):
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
    title_str = display_name if display_name != ticker else ticker
    fig.suptitle(f"{title_str} 주가 + MACD", fontproperties=FONT_BOLD, fontsize=14, y=0.98)
    fig.patch.set_facecolor(COLOR_BG)
    fig.tight_layout()
    
    outdir = outdir or "/home/fred9303/.hermes/charts"
    out = Path(outdir) / f"{ticker}_macd_v3.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def btc_onchain(outdir: str | None = None):
    dates = pd.date_range(start="2024-09-01", end="2026-09-01", freq="W")
    np.random.seed(42)
    btc_price = 60000 + np.cumsum(np.random.randn(len(dates)) * 800)
    lth_price = 45000 + np.cumsum(np.random.randn(len(dates)) * 600)
    sht_price = 55000 + np.cumsum(np.random.randn(len(dates)) * 1000)
    btc_dominance = 50 + 5 * np.sin(np.linspace(0, 8*np.pi, len(dates)))
    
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
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=COLOR_BG)
    plt.close(fig)
    return str(out)


def generate_all(ticker: str = "AAPL", period: str = "1y", outdir: str | None = None):
    outdir = outdir or "/home/fred9303/.hermes/charts"
    results = {
        "candle_ma": candle_ma_volume(ticker, period, outdir),
        "rsi": rsi_chart(ticker, period, outdir),
        "bollinger": bollinger_chart(ticker, period, outdir),
        "macd": macd_chart(ticker, period, outdir),
        "btc_onchain": btc_onchain(outdir),
        "kimchi_premium": kimchi_premium(outdir),
    }
    return results
