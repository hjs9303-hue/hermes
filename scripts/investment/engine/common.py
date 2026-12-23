#!/usr/bin/env python3
"""stock_technical_report_engine.py — 다중 타임프레임 기술분석 리포트 엔진

분석 파이프라인:
- analysis.technical.engine.analyze를 통해 기술적 분석 실행
- analysis.technical.uncle_chart에서 투자삼촌 관점 자동 포함
- 세 타임프레임(주봉/일봉/4H) 종합 판정

[사용자 경험 및 워크플로우]
명령어: /chart <티커> (예: /chart NVDA)
출력 4종 세트:
  1. NVDA_weekly_chart.png  (주봉: 큰 방향 및 장기 구조)
  2. NVDA_daily_chart.png   (일봉: 메인 판단 및 추세/수급)
  3. NVDA_4h_chart.png      (4시간봉: 실전 진입/눌림목/단기 대응)
  4. NVDA_technical_analysis_report.pdf (기본 10페이지 + 뉴스 상세 1페이지 확장 리포트)

[PDF 리포트 구성 (기본 10페이지 + 뉴스 상세 확장)]
  - 1P: 한눈에 보는 종합 결론 (Executive Summary: 종합판단, 3타임프레임 흐름, 핵심가격, 공격/보수 전략)
  - 2P: 주봉 분석 (대형 차트 + 장기 추세, 20/60/120주선, 장기 지지/저항, 장기 리스크)
  - 3P: 일봉 분석 (대형 차트 + 현재 핵심 판단, 5/20/40/200 이평, 볼밴 수축/확장, 일봉 시나리오)
  - 4P: 4시간봉 분석 (대형 차트 + 실전 진입 타점, 20/60 이평, 단기 지지/저항, 무효화 라인)
  - 5P: 통합 기술적 분석 (세 타임프레임 통합 해석 스토리지, 충돌 해소, 헤르메스 종합 스코어, FVG/OB/VWAP)
  - 6P: 보조지표 + 뉴스 + 실전 전략 (RSI/MACD/ATR/거래량, 호재/악재 뉴스 영향도, Action Plan, 헤르메스 5년 복리 4대 철칙)
"""

from __future__ import annotations

import os
import sys
import argparse
from html import escape
import json
import hashlib
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
from matplotlib.patches import Rectangle
import yfinance as yf

# Hermes 패키지 경로 추가
_HERMES_ROOT = Path("/home/fred9303/.hermes")
if str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))

from analysis.technical.data_fetcher import fetch_ohlcv
from analysis.technical import analyze_technical as hermes_analyze
from analysis.technical.fvg import analyze as analyze_fvg
from analysis.technical.order_block import analyze as analyze_ob
from analysis.technical.vwap import analyze as analyze_vwap
from analysis.technical.signal_conflict import analyze as analyze_conflict
from analysis.technical.uncle_chart import analyze_uncle_chart, generate_uncle_briefing
from scripts.chart.layout import (
    finalize_chart_layout,
    resolve_marked_price_label_collisions,
    resolve_trade_badge_collisions,
)

# 한글 폰트 설정
_NANUM_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf"
if os.path.exists(_NANUM_PATH):
    font_manager.fontManager.addfont(_NANUM_PATH)
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = ["NanumSquareRound", "NanumGothic", "sans-serif"]
else:
    plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["text.parse_math"] = False

# 색상 팔레트 (글로벌 표준: 초록=상승/양봉, 빨강=하락/음봉)
COLOR_UP = "#059669"
COLOR_DOWN = "#DC2626"
BG_COLOR = "#FFFFFF"

# ── 타임프레임별 표시 구간 ────────────────────────────────────────────────
# 데이터는 각 소스의 최대치로 받고, 차트에는 그 타임프레임에서 읽히는 최대
# 구간을 그대로 그린다(봉을 중간에서 잘라 차트가 끊겨 보이지 않게).
TF_DISPLAY_BARS: dict[str, int | None] = {
    "monthly": None,   # 상장 이후 전체
    "weekly": None,    # 상장 이후 전체
    "daily": 1250,     # 최근 5년
    "4h": 420,         # 최근 1년 (4시간봉 420개 ≈ 260거래일)
    "1h": 210,         # 최근 5주 (1시간봉 210개 ≈ 32거래일)
}

# 피보나치는 타임프레임 체급마다 트레이더가 보는 주요 스윙 저점·고점이 다르다.
# window: 그 타임프레임에서 '큰 파동'으로 볼 최근 봉 수, pivot: 좌우 확인 봉 수
TF_FIB_WINDOW: dict[str, dict[str, int]] = {
    "monthly": {"window": 120, "pivot": 4},   # 10년 대세 파동
    "weekly": {"window": 208, "pivot": 6},    # 4년 중장기 파동
    "daily": {"window": 252, "pivot": 8},     # 1년 중기 스윙
    "4h": {"window": 200, "pivot": 8},        # 4~5개월 단기 스윙
    "1h": {"window": 140, "pivot": 8},        # 3~4주 초단기 스윙
}


def _display_slice(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """타임프레임별 표시 구간만 남긴다(TF_DISPLAY_BARS가 None이면 전 구간)."""
    bars = TF_DISPLAY_BARS.get(timeframe)
    if not bars or len(df) <= bars:
        return df.copy()
    return df.iloc[-bars:].copy()


def _candle_range(df: pd.DataFrame) -> tuple[float, float]:
    highs = pd.to_numeric(df["High"], errors="coerce").dropna()
    lows = pd.to_numeric(df["Low"], errors="coerce").dropna()
    if highs.empty or lows.empty:
        return 0.0, 0.0
    return float(lows.min()), float(highs.max())


def _should_log_scale(df: pd.DataFrame, ratio: float = 1e9) -> bool:
    """(기본값에서는 쓰지 않음) 고가/저가 격차가 극단인 종목만 로그 눈금으로 읽는다.

    장기 차트를 로그로 바꾸면 최근 2~3년 구조가 위쪽에 눌려 실전 판독이
    어려워지므로, 기본은 전 구간 선형 눈금을 유지한다.
    """
    p_min, p_max = _candle_range(df)
    return p_min > 0 and p_max > p_min and (p_max / p_min) >= ratio


def _price_axis_scale(ax, df: pd.DataFrame, bottom_pad: float = 0.10, top_pad: float = 0.15,
                      log_ratio: float = 1e9) -> None:
    """캔들 기준으로 Y축 범위를 확정한다(추세선 연장선이 축을 늘리지 않게).

    ``log_ratio`` 이상으로 벌어진 종목만 로그 눈금으로 바꾼다(기본은 선형).
    """
    p_min, p_max = _candle_range(df)
    if not (np.isfinite(p_min) and np.isfinite(p_max)) or p_max <= p_min:
        return
    if _should_log_scale(df, log_ratio):
        # 로그 눈금으로 바꾸면 기존 가격 포맷터가 수식(mathtext) 표기로 바뀌므로 다시 붙인다.
        price_format = ax.yaxis.get_major_formatter()
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, pos: price_format(v, pos) if v > 0 else ""))
        ax.yaxis.set_major_locator(mticker.LogLocator(base=10.0, subs=(1.0, 2.0, 5.0), numticks=15))
        spread = p_max / p_min
        ax.set_ylim(bottom=p_min / (spread ** bottom_pad), top=p_max * (spread ** top_pad))
    else:
        gap = p_max - p_min
        ax.set_ylim(bottom=max(0.0, p_min - gap * bottom_pad), top=p_max + gap * top_pad)


def _format_price_or_pending(value: Any, currency: str = "$") -> str:
    """Format only verified numeric levels; never invent a fallback price."""
    if isinstance(value, (int, float, np.integer, np.floating)) and np.isfinite(value) and value > 0:
        return f"{currency}{float(value):,.2f}"
    return "검증 구간 미확인"


def _wilder_rma(values: pd.Series, length: int) -> pd.Series:
    """TradingView ``ta.rma`` compatible Wilder moving average.

    ``pandas.ewm`` seeds the first value differently.  Keeping this small
    implementation here makes the seed rule explicit and testable.
    """
    result = pd.Series(np.nan, index=values.index, dtype=float)
    clean = values.astype(float)
    if len(clean) < length:
        return result
    seed = clean.iloc[:length].mean()
    result.iloc[length - 1] = seed
    previous = seed
    for pos in range(length, len(clean)):
        previous = ((previous * (length - 1)) + clean.iloc[pos]) / length
        result.iloc[pos] = previous
    return result


def _tradingview_ema(values: pd.Series, length: int) -> pd.Series:
    """TradingView-style EMA with an SMA seed at the first complete window."""
    result = pd.Series(np.nan, index=values.index, dtype=float)
    clean = values.astype(float).dropna()
    if len(clean) < length:
        return result
    seed_at = clean.index[length - 1]
    previous = clean.iloc[:length].mean()
    result.loc[seed_at] = previous
    multiplier = 2.0 / (length + 1)
    for index, value in clean.iloc[length:].items():
        previous = (value - previous) * multiplier + previous
        result.loc[index] = previous
    return result


def _add_tradingview_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add the explicitly configured, non-ambiguous indicator set.

    Values use unadjusted OHLCV as returned by the selected provider.  A
    report must retain that provider snapshot before it can claim parity with
    any other charting product.
    """
    close = df["Close"].astype(float)
    df["EMA20"] = _tradingview_ema(close, 20)
    df["EMA60"] = _tradingview_ema(close, 60)
    df["EMA200"] = _tradingview_ema(close, 200)
    df["BB_MID"] = close.rolling(20, min_periods=20).mean()
    # TradingView's default Bollinger standard deviation is population based.
    df["BB_STD"] = close.rolling(20, min_periods=20).std(ddof=0)
    df["BB_UPPER"] = df["BB_MID"] + 2 * df["BB_STD"]
    df["BB_LOWER"] = df["BB_MID"] - 2 * df["BB_STD"]

    delta = close.diff()
    gains = delta.clip(lower=0).fillna(0.0)
    losses = (-delta.clip(upper=0)).fillna(0.0)
    avg_gain = _wilder_rma(gains, 14)
    avg_loss = _wilder_rma(losses, 14)
    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["RSI"] = 100 - (100 / (1 + rs))
    # TradingView displays 100/0 when only gains/losses exist.  A completely
    # flat seed has no directional information, so retain the neutral value.
    df.loc[(avg_loss == 0) & (avg_gain > 0), "RSI"] = 100.0
    df.loc[(avg_gain == 0) & (avg_loss > 0), "RSI"] = 0.0
    df.loc[(avg_gain == 0) & (avg_loss == 0), "RSI"] = 50.0

    previous_close = close.shift(1)
    true_range = pd.concat([
        df["High"].astype(float) - df["Low"].astype(float),
        (df["High"].astype(float) - previous_close).abs(),
        (df["Low"].astype(float) - previous_close).abs(),
    ], axis=1).max(axis=1)
    df["ATR"] = _wilder_rma(true_range, 14)
    df["ATR_PCT"] = (df["ATR"] / close) * 100
    return df


# 261213-161 keyring_2: chart_runner 를 여기서 바로 임포트하면
#   common -> chart_runner -> stock_technical_report_engine(facade) -> common
#   순환이 생겨, 이 모듈을 star-import 하는 data_analysis/chart_renderer/
#   pdf_renderer/report_runner 가 아직 만들어지지 않은 이름(resolve_ticker 등)을
#   조용히 건너뛴다. 그 결과 차트 생성이 NameError 로 죽었다.
#   임포트는 첫 호출 때로 미루고, 실패하면 예전과 같은 대문자 폴백을 쓴다.
def resolve_ticker(query: str) -> str:
    """종목 별칭을 티커로 바꾼다 (chart_runner 를 지연 임포트)."""
    text = str(query or "").strip()
    try:
        scripts_dir = str(_HERMES_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from scripts.chart_runner import resolve_ticker as _resolve
        return _resolve(text)
    except Exception:
        return text.upper()

TICKER_TO_KOREAN = {}
TICKER_TO_ENGLISH = {}

# 마스터 맵 추가 연동 및 6자리 종목코드 대응
_MASTER_MAP_PATH = Path("/home/fred9303/.hermes/data/master_ticker_map.json")
if _MASTER_MAP_PATH.exists():
    try:
        import json
        with open(_MASTER_MAP_PATH, "r", encoding="utf-8") as _f:
            _master_data = json.load(_f)
            _t2k = _master_data.get("ticker_to_korean", {})
            TICKER_TO_KOREAN.update(_t2k)
            # This legacy field contains English exchange names for many US
            # symbols and Korean names for domestic symbols. Keep only the
            # English values as a separate display source.
            TICKER_TO_ENGLISH.update({
                key: value for key, value in _t2k.items()
                if isinstance(value, str) and any("A" <= char <= "z" for char in value)
            })
            TICKER_TO_ENGLISH.update(_master_data.get("ticker_to_english", {}))
    except Exception:
        pass

_NAME_OVERRIDES_PATH = _HERMES_ROOT / "data/ticker_name_overrides.json"
if _NAME_OVERRIDES_PATH.exists():
    try:
        with _NAME_OVERRIDES_PATH.open("r", encoding="utf-8") as _f:
            TICKER_TO_KOREAN.update(json.load(_f).get("ticker_to_korean", {}))
    except (OSError, ValueError):
        pass

for _k, _v in list(TICKER_TO_KOREAN.items()):
    if _k.endswith(".KS") or _k.endswith(".KQ"):
        _base = _k.split(".")[0]
        if _base not in TICKER_TO_KOREAN:
            TICKER_TO_KOREAN[_base] = _v


def get_ticker_name(ticker: str) -> str:
    """티커에 대응하는 한글 종목명 반환 (없으면 원본 티커 반환)"""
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


def get_chart_title_label(ticker: str) -> str:
    """Korean name, English company name, then the tradable ticker for chart titles."""
    normalized = ticker.strip()
    korean_name = get_ticker_name(normalized)
    english_name = TICKER_TO_ENGLISH.get(normalized, "")
    if not english_name and "." in normalized:
        english_name = TICKER_TO_ENGLISH.get(normalized.split(".")[0], "")
    # Exchange labels append share-class information after a dash; it is too
    # long for a chart title and does not help identify the company.
    english_name = english_name.split(" - ", 1)[0].strip()
    has_korean_name = any("가" <= char <= "힣" for char in korean_name)
    if english_name and has_korean_name and english_name != korean_name:
        return f"{korean_name} {english_name} ({normalized})"
    if english_name:
        return f"{english_name} ({normalized})"
    return f"{korean_name} ({normalized})" if korean_name != normalized else normalized


def get_price_currency_label(ticker: str) -> str:
    """Return the chart/report currency label for the exchange of ``ticker``."""
    return "KRW" if ticker.upper().endswith((".KS", ".KQ")) else "USD"


def localize_report_prices(html_content: str, ticker: str) -> str:
    """Keep the HTML report's price notation aligned with the traded market.

    The report template historically used dollar-prefixed interpolations for every
    instrument. Charts already use won formatting for KRX listings, so normalize
    the final document as well without changing the underlying numeric analysis.
    """
    if get_price_currency_label(ticker) != "KRW":
        return html_content

    def replace_usd(match: re.Match[str]) -> str:
        return f"₩{float(match.group(1).replace(',', '')):,.0f}"

    return re.sub(r"\$(-?[\d,]+\.\d{2})", replace_usd, html_content)


def _build_indicator_learning_cards(analysis: dict[str, Any]) -> str:
    """Explain the existing chart evidence in plain language without new signals."""
    ticker = str(analysis.get("ticker") or "")
    currency = "₩" if ticker.endswith((".KS", ".KQ")) else "$"
    price = float(analysis.get("curr_price") or 0)
    daily = analysis.get("daily") or {}
    structure = daily.get("structure") or {}
    ema20, ema60, ema200 = daily.get("ema20"), daily.get("ema60"), daily.get("ema200")
    upper, middle, lower = daily.get("bb_upper"), daily.get("bb_mid"), daily.get("bb_lower")
    supports, resistances = daily.get("supports") or [], daily.get("resistances") or []

    def price_text(value: Any) -> str:
        return _format_price_or_pending(value, currency)

    if all(isinstance(value, (int, float)) and np.isfinite(value) for value in (ema20, ema60, ema200)):
        if price >= ema20 >= ema60 >= ema200:
            ema_meaning = "현재가가 세 이평선 위에 있고 단기선부터 장기선까지 위로 정렬돼 상승 흐름이 우세합니다."
        elif price < ema20 < ema60:
            ema_meaning = "현재가가 단기·중기 이평선 아래에 있어 반등 전까지는 하락 압력을 먼저 경계해야 합니다."
        else:
            ema_meaning = "이평선의 방향이 섞여 있어 추세가 정리되는 구간입니다. 한 지표만으로 방향을 단정하지 않습니다."
        ema_action = "EMA20을 회복·유지하는지와 EMA60의 기울기를 함께 확인합니다."
    else:
        ema_meaning = "이평선 계산에 필요한 봉 수가 부족해 추세를 확정하지 않습니다."
        ema_action = "데이터가 쌓인 뒤 추세 판단을 다시 확인합니다."

    if all(isinstance(value, (int, float)) and np.isfinite(value) for value in (upper, middle, lower)):
        if price >= upper:
            bb_meaning = "가격이 밴드 상단 부근이라 상승 힘은 강하지만 단기 과열과 되돌림도 함께 경계할 자리입니다."
        elif price <= lower:
            bb_meaning = "가격이 밴드 하단 부근이라 약세 압력이 크며, 반등은 거래량과 지지 확인이 필요합니다."
        else:
            bb_meaning = "가격이 볼린저 채널 안에 있어 상단·하단 돌파 전까지는 현재 변동 범위를 우선 봅니다."
        bb_action = "중심선은 균형점, 상·하단은 과열·침체 경계로 사용하며 돌파는 거래량으로 확인합니다."
    else:
        bb_meaning = "볼린저밴드 계산에 필요한 봉 수가 부족합니다."
        bb_action = "밴드가 완성되기 전에는 변동성 신호를 사용하지 않습니다."

    support = supports[-1] if supports else None
    resistance = resistances[0] if resistances else None
    if support is not None and resistance is not None:
        sr_meaning = f"아래 {price_text(support)}는 매수세가 재확인된 지지 구간, 위 {price_text(resistance)}는 매도 압력이 예상되는 저항 구간입니다."
        sr_action = "지지에서 반등 확인 없이 매수하지 않고, 저항 돌파는 종가와 거래량으로 확인합니다."
    elif support is not None:
        sr_meaning = f"검증된 지지 구간은 {price_text(support)}이나, 위쪽 저항은 아직 반복 확인되지 않았습니다."
        sr_action = "저항이 확인되기 전에는 목표가를 임의로 정하지 않습니다."
    elif resistance is not None:
        sr_meaning = f"검증된 저항 구간은 {price_text(resistance)}이나, 아래 지지는 아직 반복 확인되지 않았습니다."
        sr_action = "지지 확인 전에는 반등 기대만으로 진입하지 않습니다."
    else:
        sr_meaning = "반복 접촉으로 검증된 지지·저항 구간이 아직 없습니다."
        sr_action = "관찰 가격을 매매 가격으로 바꾸지 않고 다음 확인 봉을 기다립니다."

    active_lines = [line for line in structure.get("trendlines", []) if line.get("active")]
    fibonacci = structure.get("fibonacci") or {}
    if active_lines and fibonacci:
        structure_meaning = f"유효 추세선 {len(active_lines)}개와 피보나치 되돌림 구간이 함께 확인돼, 추세 방향과 되돌림 깊이를 동시에 볼 수 있습니다."
    elif active_lines:
        structure_meaning = f"유효 추세선 {len(active_lines)}개가 남아 있어, 이 선을 종가 기준으로 이탈하는지가 추세 훼손 신호입니다."
    elif fibonacci:
        structure_meaning = "피보나치 기준 고점·저점은 확인됐지만, 유효 추세선은 아직 충분히 재확인되지 않았습니다."
    else:
        structure_meaning = "추세선과 피보나치 기준점이 충분히 확인되지 않아 보조 참고로만 둡니다."
    structure_action = "추세선은 접촉 횟수와 종가 이탈, 피보나치는 되돌림 구간의 반응을 함께 확인합니다."

    cards = [
        ("① 이평선 · 추세의 방향", f"현재가 {price_text(price)} | EMA20 {price_text(ema20)} | EMA60 {price_text(ema60)} | EMA200 {price_text(ema200)}", ema_meaning, ema_action),
        ("② 볼린저밴드 · 가격의 숨 고르기", f"상단 {price_text(upper)} | 중심 {price_text(middle)} | 하단 {price_text(lower)}", bb_meaning, bb_action),
        ("③ 지지·저항 · 반등과 막힘의 자리", f"지지 {price_text(support)} | 저항 {price_text(resistance)}", sr_meaning, sr_action),
        ("④ 추세선·피보나치 · 추세가 꺾이는지 보는 기준", f"유효 추세선 {len(active_lines)}개 | 피보나치 {'확인' if fibonacci else '미확인'}", structure_meaning, structure_action),
    ]
    return "".join(
        f'''<div class="indicator-card">
            <div class="indicator-header">{escape(title)}</div>
            <div class="step-row"><span class="step-tag tag-val">현재</span>{escape(values)}</div>
            <div class="step-row"><span class="step-tag tag-mean">뜻</span>{escape(meaning)}</div>
            <div class="step-row"><span class="step-tag tag-act">확인</span>{escape(action)}</div>
        </div>'''
        for title, values, meaning, action in cards
    )


def _build_plain_language_summary(analysis: dict[str, Any], decision: dict[str, Any]) -> dict[str, str]:
    """Produce the first-page conclusion from the same decision artifact shown on charts."""
    plan = decision.get("entry_plan") or {}
    daily = analysis.get("daily") or {}
    h4 = analysis.get("4h") or {}
    daily_trend = str(daily.get("trend") or "미확인")
    h4_trend = str(h4.get("trend") or "미확인")
    conditions = list(decision.get("unmet_conditions") or [])
    blocks = list(decision.get("blocks") or [])

    if plan.get("allowed"):
        return {
            "conclusion": "사전에 정한 추세·거래량·가격 조건이 함께 충족됐습니다. 그래도 계획한 가격 범위 밖 추격은 피합니다.",
            "reason": f"주봉·일봉·4시간봉 흐름이 매수 조건에 맞았고, 현재 4시간봉은 {h4_trend} 상태입니다.",
            "action": "차트에 표시된 진입·손절·목표 가격만 기준으로 보고, 조건이 바뀌면 새 분석을 확인합니다.",
        }
    if decision.get("state") == "매수 차단":
        return {
            "conclusion": "지금은 새로 사기보다 기다리는 구간입니다.",
            "reason": blocks[0] if blocks else f"일봉은 {daily_trend}, 4시간봉은 {h4_trend}라 반등 근거가 충분하지 않습니다.",
            "action": "지지 확인과 추세 회복 전까지는 실행 가격을 정하지 않고 관찰합니다.",
        }
    if decision.get("state") == "관찰":
        return {
            "conclusion": "방향은 나아지고 있지만, 아직 바로 진입할 단계는 아닙니다.",
            "reason": f"일봉은 {daily_trend}, 4시간봉은 {h4_trend}이며 {'· '.join(conditions) or '추가 확인'}이 남아 있습니다.",
            "action": "남은 조건이 종가와 거래량으로 확인될 때만 계획 가격을 다시 계산합니다.",
        }
    return {
        "conclusion": "추세가 정리될 때까지 관망이 더 안전합니다.",
        "reason": f"일봉은 {daily_trend}, 4시간봉은 {h4_trend}로 아직 같은 방향을 가리키지 않습니다.",
        "action": "추세·거래량·지지 구간이 함께 확인될 때 다시 판단합니다.",
    }


# ═════════════════════════════════════════════════════════════════════
# 1. DATA STAGE (주봉 / 일봉 / 4시간봉 수집 및 보조지표 연산)
# ═════════════════════════════════════════════════════════════════════


# 261213-161 keyring_2: `from ... import *` 는 밑줄로 시작하는 이름을 건너뛴다.
# 그런데 data_analysis / chart_renderer / pdf_renderer / report_runner 는
# _add_tradingview_indicators 같은 내부 도우미를 이 모듈에서 가져다 쓴다.
# 그래서 star-import 가 조용히 이름을 빼먹고, 차트 생성이 NameError 로 죽었다.
# 내보낼 이름을 여기서 한 번에 정해 밑줄 이름까지 넘긴다.
__all__ = [name for name in dir() if not name.startswith("__")]
