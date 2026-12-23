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
_ORIG_MODULE_FILE = '/home/fred9303/.hermes/scripts/investment/engine/chart_renderer.py'  # keep __file__ semantics of the original module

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


from scripts.investment.engine.common import *
from scripts.investment.engine.data_analysis import *


def _short_intraday_tick(value, _pos=None) -> str:
    """4H/1H 축 눈금: 자정 눈금은 날짜만, 그 외는 날짜+시각으로 표기한다."""
    try:
        moment = mdates.num2date(value)
    except (TypeError, ValueError):
        return ""
    if moment.hour == 0 and moment.minute == 0:
        return moment.strftime("%m-%d")
    return moment.strftime("%m-%d %H:%M")


def _draw_candles(ax, df: pd.DataFrame, dates, width: float = 0.65):
    """캔들스틱 기본 렌더러"""
    try:
        ax._hermes_first_x = float(dates[0]) if len(dates) else None
        ax._hermes_last_x = float(dates[-1]) if len(dates) else None
    except Exception:
        pass
    for i in range(len(df)):
        d = dates[i]
        o = float(df["Open"].iloc[i])
        c = float(df["Close"].iloc[i])
        h = float(df["High"].iloc[i])
        l = float(df["Low"].iloc[i])
        color = COLOR_UP if c >= o else COLOR_DOWN
        ax.plot([d, d], [l, h], color=color, linewidth=1.1 if len(df) <= 320 else 0.7, zorder=3)
        lower = min(o, c)
        height = max(abs(c - o), 0.05)
        rect = Rectangle((d - width/2, lower), width, height, facecolor=color, edgecolor=color, zorder=4)
        ax.add_patch(rect)


def _draw_volume_profile(ax, df: pd.DataFrame, num_bins: int = 35) -> float:
    """1. 차트 우측 거래량 매물대(Volume Profile) 및 최대 매물대(POC) 작도"""
    if "Volume" not in df.columns or df["Volume"].sum() == 0:
        return float(df["Close"].iloc[-1])
    
    price_min = df["Low"].min()
    price_max = df["High"].max()
    if price_max <= price_min:
        return float(df["Close"].iloc[-1])

    # 로그 눈금 차트에서는 가격 빈도 로그 간격으로 나눠야 매물대가 고르게 보인다.
    if _should_log_scale(df) and float(price_min) > 0:
        bins = np.geomspace(float(price_min), float(price_max), num_bins + 1)
    else:
        bins = np.linspace(price_min, price_max, num_bins + 1)
    bin_volumes = np.zeros(num_bins)

    for _, row in df.iterrows():
        c_low = row["Low"]
        c_high = max(row["High"], c_low + 1e-5)
        c_vol = row["Volume"]
        # 캔들 범위에 걸치는 빈들에 거래량 균등 분배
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

    # 우측 18% 너비 영역에 가로 막대 렌더링
    xlim = ax.get_xlim()
    total_x = xlim[1] - xlim[0]
    bar_max_width = total_x * 0.18

    for b in range(num_bins):
        b_low = bins[b]
        b_height = bins[b+1] - b_low
        b_vol = bin_volumes[b]
        bar_w = (b_vol / max_vol) * bar_max_width
        bar_x = xlim[1] - bar_w
        is_poc = (b == poc_idx)
        bar_color = "#E02424" if is_poc else "#3B82F6"
        bar_alpha = 0.40 if is_poc else 0.15
        rect = Rectangle((bar_x, b_low), bar_w, b_height,
                         facecolor=bar_color, edgecolor=bar_color if is_poc else "none",
                         alpha=bar_alpha, linewidth=0.8, zorder=2)
        ax.add_patch(rect)

    # POC (최대 매물대 중심선) 수평선 및 뱃지 표기
    ax.axhline(poc_price, color="#E02424", linestyle=":", linewidth=1.1, alpha=0.75, zorder=3)
    # POC 뱃지는 캔들/매물대 위가 아니라 우측 바깥 가격 레일에 붙인다
    # (POC 가격선은 수평점선으로 남기고 라벨만 레일에서 정리)
    _poc = ax.text(1.012, 0.5, f"POC {poc_price:,.0f}",
                   color="#DC2626", fontsize=7.8, fontweight="bold", va="center", ha="left",
                   transform=ax.transAxes, clip_on=False,
                   bbox=dict(boxstyle="round,pad=0.25", facecolor="#FEF2F2", edgecolor="#EF4444", alpha=0.95, lw=0.9), zorder=13,
                   gid="hermes-price-label")
    _poc._hermes_price = float(poc_price)
    ax._hermes_poc = float(poc_price)

    return poc_price


def _draw_trendlines_and_channels(ax, df: pd.DataFrame, dates, tf_type: str = "daily", structure: dict[str, Any] | None = None):
    """
    타임프레임별 본질적 추세선 및 채널 자동 작도 (억지 작도 배제, 라벨 겹침 방지):
    - 주봉(weekly): 억지 평행채널 제거, 유의미한 중장기 상승 지지선 & 메이저 하락 저항선 독립 작도
    - 일봉(daily): 고점 저항선과 저점 반등선이 만드는 수렴(삼각/하락쐐기) 구간 집중 작도
    - 4시간봉(4h): 30~60일 파동 단위 최적 탐색, 8월 대바닥/스윙 파동 기반 상승 평행 채널 & 중심선 작도
    """
    try:
        # Render only confirmed, scored structures.  The legacy visual
        # heuristics below are intentionally bypassed: their pivot selection
        # could use future bars and did not share the report's level contract.
        size = "both" if tf_type in ("daily", "weekly") else "small"
        structure = structure or detect_price_structure(df, size)
        # Detail charts receive a cropped DataFrame.  A full-chart structure
        # can have anchors outside that view, so recompute only for drawing
        # rather than applying an index from a different bar set.
        if any(line["start_index"] >= len(df) or line["end_index"] >= len(df)
               for line in structure.get("trendlines", [])):
            structure = detect_price_structure(df, size)
        for line in structure["trendlines"]:
            last_index = line["breakout_index"] if line["breakout_index"] is not None else len(df) - 1
            if last_index <= line["start_index"]:
                continue
            xs = [dates[line["start_index"]], dates[last_index]]
            ys = [line["start_price"], line["start_price"] + line["slope_per_bar"] * (last_index - line["start_index"])]
            is_support = line["kind"] == "support"
            ax.plot(xs, ys, color="#16A34A" if is_support else "#DC2626",
                    linewidth=1.5, linestyle="-" if line["active"] else ":",
                    alpha=0.9, zorder=4, scalex=False, scaley=False,
                    label=f"확정 {line['kind']} 추세선 ({line['touches']}회 접촉)")
        return
        n = len(df)
        if n < 15:
            return

        highs = df["High"].values
        lows = df["Low"].values
        closes = df["Close"].values
        curr_d = dates[-1]

        # 1. 윈도우 크기 설정
        w = 4 if tf_type == "weekly" else (5 if tf_type == "daily" else 3)
        p_highs = []
        p_lows = []
        for i in range(w, n - w):
            if highs[i] == max(highs[max(0, i-w):min(n, i+w+1)]):
                p_highs.append((i, dates[i], highs[i]))
            if lows[i] == min(lows[max(0, i-w):min(n, i+w+1)]):
                p_lows.append((i, dates[i], lows[i]))

        if tf_type == "weekly":
            # [주봉]: 억지 채널 제거, 핵심 지지선과 저항선만 명확히 작도
            # 1) 최근 1년(52주) 랠리 파동의 유의미한 주요 저점 2개 (바닥 -> 눌림목)
            recent_p_lows = [p for p in p_lows if p[0] >= n - 52]
            if len(recent_p_lows) >= 2:
                # 2025년 가을 랠리 시동 저점 & 2026년 3월 눌림목 저점 매칭
                p_lows_sorted = sorted(recent_p_lows, key=lambda x: x[2])
                bot1 = p_lows_sorted[0]
                after_bot = [p for p in recent_p_lows if p[0] > bot1[0] + 5]
                if after_bot:
                    bot2 = after_bot[0]
                    slope_sup = (bot2[2] - bot1[2]) / (bot2[1] - bot1[1])
                    if slope_sup > 0:
                        x_sup = [bot1[1], curr_d + 14]
                        y_sup = [bot1[2], bot1[2] + slope_sup * (curr_d + 14 - bot1[1])]
                        ax.plot(x_sup, y_sup, color="#16A34A", linewidth=1.8, linestyle="-",
                                label="주봉 중기 상승 지지선", zorder=4)
                        ax.scatter([bot1[1], bot2[1]], [bot1[2], bot2[2]], color="#16A34A", s=35, zorder=5)

            # 2) 메이저 최고점과 그 이후 반등 고점
            if len(p_highs) >= 2:
                p_highs_sorted = sorted(p_highs, key=lambda x: x[2], reverse=True)
                top1 = p_highs_sorted[0]
                after_top = [p for p in p_highs if p[0] > top1[0] + 3]
                top2 = max(after_top, key=lambda x: x[2]) if after_top else p_highs[-1]
                if top2[0] > top1[0]:
                    slope_res = (top2[2] - top1[2]) / (top2[1] - top1[1])
                    x_res = [top1[1], curr_d + 14]
                    y_res = [top1[2], top1[2] + slope_res * (curr_d + 14 - top1[1])]
                    ax.plot(x_res, y_res, color="#DC2626", linewidth=1.8, linestyle="--",
                            label="주봉 메이저 하락 저항선", zorder=4)
                    ax.scatter([top1[1], top2[1]], [top1[2], top2[2]], color="#DC2626", s=35, zorder=5)

        elif tf_type == "daily":
            # [일봉]: 수렴 삼각/쐐기 패턴 (고점 저항선 + 저점 반등선 조합)
            if len(p_highs) >= 2 and len(p_lows) >= 2:
                p_highs_sorted = sorted(p_highs, key=lambda x: x[2], reverse=True)
                top1 = p_highs_sorted[0]
                after_top = [p for p in p_highs if p[0] > top1[0] + 3]
                top2 = max(after_top, key=lambda x: x[2]) if after_top else p_highs[-1]

                p_lows_sorted = sorted(p_lows, key=lambda x: x[2])
                bot1 = p_lows_sorted[0]
                after_bot = [p for p in p_lows if p[0] > bot1[0] + 3]
                bot2 = min(after_bot, key=lambda x: x[2]) if after_bot else p_lows[-1]

                if top2[0] > top1[0] and bot2[0] > bot1[0]:
                    slope_res = (top2[2] - top1[2]) / (top2[1] - top1[1])
                    slope_sup = (bot2[2] - bot1[2]) / (bot2[1] - bot1[1])

                    ext_d = curr_d + 5
                    ax.plot([top1[1], ext_d], [top1[2], top1[2] + slope_res * (ext_d - top1[1])],
                            color="#DC2626", linewidth=1.8, label="일봉 메이저 하락 저항선", zorder=4)
                    ax.plot([bot1[1], ext_d], [bot1[2], bot1[2] + slope_sup * (ext_d - bot1[1])],
                            color="#16A34A", linewidth=1.8, label="일봉 반등 지지선", zorder=4)

                    ax.scatter([top1[1], top2[1]], [top1[2], top2[2]], color="#DC2626", s=35, zorder=5)
                    ax.scatter([bot1[1], bot2[1]], [bot1[2], bot2[2]], color="#16A34A", s=35, zorder=5)

                    # 수렴 영역 음영 (두 선이 형성하는 수렴 삼각/쐐기 영역)
                    start_fill_d = max(top2[1], bot2[1])
                    if start_fill_d < ext_d:
                        fill_dates = np.linspace(start_fill_d, ext_d, 15)
                        y_r = top1[2] + slope_res * (fill_dates - top1[1])
                        y_s = bot1[2] + slope_sup * (fill_dates - bot1[1])
                        ax.fill_between(fill_dates, y_s, y_r, color="#7C3AED", alpha=0.06, label="일봉 수렴 구간", zorder=1)

        elif tf_type in ("4h", "1h"):
            # [4시간봉 / 1시간봉]: 단기 스윙/마이크로 파동 상승 평행 채널 & 중심선
            label_prefix = "1H" if tf_type == "1h" else "4H"
            min_dist = 10 if tf_type == "1h" else 25
            fallback_dist = 6 if tf_type == "1h" else 12
            if len(p_lows) >= 2 and len(p_highs) >= 1:
                bot1 = min(p_lows, key=lambda x: x[2])
                after_bot = [p for p in p_lows if p[0] >= bot1[0] + min_dist]
                if not after_bot:
                    after_bot = [p for p in p_lows if p[0] >= bot1[0] + fallback_dist]
                if after_bot:
                    bot2 = min(after_bot, key=lambda x: x[2])
                    slope_sub = (bot2[2] - bot1[2]) / (bot2[1] - bot1[1])
                    highs_between = [p for p in p_highs if bot1[0] <= p[0] <= bot2[0] + 10]
                    if not highs_between:
                        highs_between = [p for p in p_highs if p[0] >= bot1[0]]
                    if highs_between and slope_sub > 0:
                        top1 = max(highs_between, key=lambda x: x[2])
                        offset = top1[2] - (bot1[2] + slope_sub * (top1[1] - bot1[1]))
                        if offset > 0:
                            ext_d = curr_d + (2 if tf_type == "1h" else 3)
                            x_chan = np.array([bot1[1], ext_d])
                            y_sup = bot1[2] + slope_sub * (x_chan - bot1[1])
                            y_res = y_sup + offset
                            y_mid = (y_sup + y_res) / 2.0

                            ax.plot(x_chan, y_sup, color="#16A34A", linewidth=1.8, label=f"{label_prefix} 상승 채널 지지선", zorder=4)
                            ax.plot(x_chan, y_res, color="#DC2626", linewidth=1.8, label=f"{label_prefix} 상승 채널 저항선", zorder=4)
                            ax.plot(x_chan, y_mid, color="#64748B", linewidth=1.1, linestyle=":", label=f"{label_prefix} 채널 중심선", zorder=3)
                            ax.fill_between(x_chan, y_sup, y_res, color="#16A34A", alpha=0.06, label=f"{label_prefix} 스윙 채널", zorder=1)

                            ax.scatter([bot1[1], bot2[1]], [bot1[2], bot2[2]], color="#16A34A", s=35, zorder=5)
                            ax.scatter([top1[1]], [top1[2]], color="#DC2626", s=35, zorder=5)

        elif tf_type == "monthly":
            # [월봉]: 최근 거시 사이클(최근 36~48개월) 중심 유의미한 상승 지지선 및 저항선 작도 (과거 바닥 캔들 침범 방지)
            recent_lows = [p for p in p_lows if p[0] >= len(dates) - 48]
            recent_highs = [p for p in p_highs if p[0] >= len(dates) - 48]
            if len(recent_lows) >= 2:
                bot1 = recent_lows[0]
                bot2 = recent_lows[-1]
                if bot2[1] > bot1[1] and bot2[2] > bot1[2]:
                    slope_sup = (bot2[2] - bot1[2]) / (bot2[1] - bot1[1])
                    x_sup = [bot1[1], curr_d + 60]
                    y_sup = [bot1[2], bot1[2] + slope_sup * (curr_d + 60 - bot1[1])]
                    ax.plot(x_sup, y_sup, color="#16A34A", linewidth=1.8, linestyle="-",
                            label="월봉 거시 상승 지지선", zorder=4)
                    ax.scatter([bot1[1], bot2[1]], [bot1[2], bot2[2]], color="#16A34A", s=35, zorder=5)
            if len(recent_highs) >= 2:
                top1 = recent_highs[0]
                top2 = recent_highs[-1]
                if top2[1] > top1[1]:
                    slope_res = (top2[2] - top1[2]) / (top2[1] - top1[1])
                    x_res = [top1[1], curr_d + 60]
                    y_res = [top1[2], top1[2] + slope_res * (curr_d + 60 - top1[1])]
                    ax.plot(x_res, y_res, color="#DC2626", linewidth=1.8, linestyle="--",
                            label="월봉 거시 저항선", zorder=4)
                    ax.scatter([top1[1], top2[1]], [top1[2], top2[2]], color="#DC2626", s=35, zorder=5)

    except Exception as e:
        # 추세선 산출 오류 시 차트 렌더링 본체는 안전하게 지속
        pass


def _draw_fibonacci_retracements(ax, df: pd.DataFrame, dates, structure: dict[str, Any] | None = None,
                                 tf: str = "", is_krw: bool = False):
    """타임프레임 체급에 맞는 주요 스윙 저점↔고점 피보나치 되돌림 자동 작도.

    - 타임프레임마다 기준 파동이 달라진다(월봉=장기, 주봉=4년, 일봉=1년, 4H=4~5개월, 1H=3~4주)
    - 되돌림은 항상 고점 앵커: 0.236이 위, 0.786이 아래(정방향)
    - 라인은 차트 전 구간에 깔아 왼쪽 라벨과 연결되게 하고, 라벨은 왼쪽 거터에 붙인다
    """
    if df is None or len(df) < 12:
        return
    spec = TF_FIB_WINDOW.get(tf) or {}
    fib = detect_fib_swing(df, window=spec.get("window"), pivot=int(spec.get("pivot", 5)))
    if not fib:
        return

    def _num(value: float) -> str:
        return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.1f}"

    def _px(value: float) -> str:
        if is_krw:
            return f"{value:,.0f}"
        return f"${value:,.0f}" if abs(value) >= 100 else f"${value:,.2f}"

    fib_levels = [
        (0.236, "#94A3B8", "0.236"),
        (0.382, "#3B82F6", "0.382"),
        (0.500, "#10B981", "0.500 (절반)"),
        (0.618, "#F59E0B", "0.618 (황금)"),
        (0.786, "#EF4444", "0.786"),
    ]

    x_left0, x_right0 = ax.get_xlim()
    span0 = (x_right0 - x_left0) if x_right0 > x_left0 else 1.0
    x_first = float(dates[0])
    x_last = float(dates[-1])
    label_texts = []
    for ratio, color, label in fib_levels:
        level_price = fib["levels"][str(ratio)]
        # 라벨 거터와 연결되도록 차트 전 구간에 수준선을 긋는다.
        ax.hlines(level_price, xmin=min(x_first, x_left0), xmax=x_last,
                  colors=color, linestyles=(0, (4, 3)), linewidth=0.9, alpha=0.55, zorder=2)
        label_texts.append(ax.text(
            x_left0 + span0 * 0.002, level_price, f"{label}  {_px(level_price)}",
            color=color, fontsize=7.0, fontweight="bold", va="center", ha="left", zorder=6,
            bbox=dict(boxstyle="square,pad=0.14", facecolor=BG_COLOR, edgecolor="none", alpha=1.0),
            gid="hermes-fib-label",
        ))
    ax._hermes_fib_info = fib

    # 피보나치 라벨 전용 거터: 라벨이 캔들·Y축과 겹치지 않도록 축 왼쪽에 최소한의 빈 띠만 확보한다.
    #  1) 라벨·캡션을 좌측 끝에 먼저 배치해 실제 렌더 폭(px)을 측정
    #  2) 그 폭만큼만 xlim 왼쪽을 늘린다 (캔들 왼쪽 여백 최소화)
    #  3) 라벨을 그 빈 띠 안으로 옮긴다
    try:
        _fig = ax.figure
        _fig.canvas.draw()
        _renderer = _fig.canvas.get_renderer()
        _axes_w = max(ax.get_window_extent(_renderer).width, 1.0)
        _label_w = max(t.get_window_extent(_renderer).width for t in label_texts)
        _data_left = min(x_first, x_left0)
        _gutter = (_label_w + 26.0) / _axes_w * span0   # 라벨 폭 + 최소 여백
        ax.set_xlim(left=_data_left - _gutter)
        ax._hermes_fib_gutter_frac = _gutter / (span0 + _gutter)
        ax._hermes_fib_data_left = _data_left
        for _t in label_texts:
            _t.set_position((_data_left - _gutter + (span0 + _gutter) * 0.006, _t.get_position()[1]))
    except Exception:
        pass


def _draw_timeframe_focus_markers(ax, analysis: dict[str, Any], dates, tf: str = "daily"):
    """타임프레임별 핵심 강조점(①, ②, ③) 원형 마커 및 가이드 라벨 렌더링"""
    try:
        if len(dates) < 5:
            return
        step_x = (dates[-1] - dates[0]) / len(dates)
        curr_price = float(analysis["curr_price"])
        tf_dict = analysis.get(tf, analysis.get("daily", {}))
        
        # 1번 포인트: 핵심 이평선 또는 메인 추세선 기준점
        ma_raw = tf_dict.get("ema20") or tf_dict.get("ma20")
        ma_val = float(ma_raw) if isinstance(ma_raw, (int, float)) and np.isfinite(ma_raw) else None
        # 2번 포인트: 지지선 / 저항선 핵심 매물대
        sup_list = tf_dict.get("supports", [])
        if not sup_list and "support" in tf_dict:
            sup_list = [tf_dict["support"]]
        sup_val = float(sup_list[-1]) if sup_list else None
        
        res_list = tf_dict.get("resistances", [])
        if not res_list and "resistance" in tf_dict:
            res_list = [tf_dict["resistance"]]
        res_val = float(res_list[0]) if res_list else None
        
        # 3번 포인트: 손절/무효화 또는 상단 돌파 목표선
        focus_points = []
        if tf == "weekly":
            focus_points = [
                
                
                
            ]
        def _at(frac: float):
            # 봉 수가 많은 차트에서도 마커가 오른쪽 끝에 뭉치지 않게 구간 비율로 배치한다.
            idx = int(round((len(dates) - 1) * frac))
            return dates[min(max(idx, 0), len(dates) - 1)]

        if tf == "daily":
            focus_points = [
                {"num": "①", "x": _at(0.82), "y": ma_val, "title": "20일선", "color": "#FF9500"},
                {"num": "②", "x": _at(0.88), "y": res_val, "title": "1차 저항", "color": "#DC2626"},
                {"num": "③", "x": _at(0.94), "y": sup_val, "title": "핵심 지지", "color": "#16A34A"},
            ]
        else: # 4h
            invalidation = (analysis.get("decision") or {}).get("key_prices", {}).get("invalidation")
            focus_points = [
                {"num": "①", "x": _at(0.82), "y": ma_val, "title": "4H 20선", "color": "#2563EB"},
                {"num": "②", "x": _at(0.88), "y": sup_val, "title": "진입 타점", "color": "#16A34A"},
                {"num": "③", "x": _at(0.94), "y": invalidation, "title": "손절 기준", "color": "#DC2626"},
            ]

        for pt in (pt for pt in focus_points if isinstance(pt["y"], (int, float)) and np.isfinite(pt["y"])):
            px, py = pt["x"], pt["y"]
            col = pt["color"]
            num = pt["num"]
            title = pt["title"]
            # 동그라미 원형 포인트 (외곽선 + 반투명 원형)
            ax.plot(px, py, marker="o", markersize=14, markerfacecolor="#FFFFFF",
                    markeredgecolor=col, markeredgewidth=2.2, zorder=11)
            # 원 안의 번호 (①, ②, ③)
            ax.text(px, py, num, color=col, fontsize=8.5, fontweight="bold",
                    va="center", ha="center", zorder=12)
            # 포인트 위 소형 가이드 라벨 (오른쪽 끝에서는 글자를 왼쪽으로 펼쳐 가격 레일과 겹치지 않게)
            _span_x = max(float(dates[-1]) - float(dates[0]), 1e-9)
            _to_left = (float(px) - float(dates[0])) / _span_x > 0.72
            ax.text(px, py, f"{title} " if _to_left else f" {title}", color="#0F172A", fontsize=7.2, fontweight="bold",
                    va="bottom", ha="right" if _to_left else "left",
                    bbox=dict(boxstyle="round,pad=0.18", facecolor="#FFFFFF", edgecolor=col, alpha=0.92, lw=0.8),
                    zorder=12, gid="hermes-chart-annotation")
    except Exception:
        pass


def _draw_right_price_labels(ax, labels_to_draw: list[dict[str, Any]], is_krw: bool = False):
    """
    차트 우측 Y축 가격 라벨(현재가, 지지 1/2차, 저항 1/2차 등) 충돌 방지 정렬 렌더링.
    가격이 밀집되어 겹치는 경우 3단 오프셋(Tier 0: 0.985, Tier 1: 0.840, Tier 2: 0.695)과
    안전 거리 확보를 통해 글자 겹침을 100% 방지하고 '오와 열'을 단정하게 유지함.
    """
    try:
        if not labels_to_draw:
            return
        
        y_min, y_max = ax.get_ylim()
        p_range = y_max - y_min if y_max > y_min else 1.0
        y_frac_of = lambda p: (float(p) - y_min) / p_range

        # 가격 기준 오름차순 정렬
        sorted_labels = sorted(labels_to_draw, key=lambda item: item["price"])
        
        # 3단계 교대 오프셋 티어 배정 (라벨 간 거리가 4.2% 미만일 때 단계적 오프셋 적용)
        # Tier 0: 0.985, Tier 1: 0.840, Tier 2: 0.695
        tiers = [0.985, 0.840, 0.695]
        tier_history = []
        
        for idx, item in enumerate(sorted_labels):
            price = item["price"]
            text = item["text"]
            text_color = item["text_color"]
            bg_color = item["bg_color"]
            edge_color = item.get("edge_color", "none")
            font_size = item.get("fontsize", 8.8)
            pad = item.get("pad", 0.28)
            
            # 이전 라벨들과의 가격차 검사하여 충돌하지 않는 최적의 Tier 결정
            assigned_tier = 0
            for prev_idx, prev_item in enumerate(sorted_labels[:idx]):
                if abs(price - prev_item["price"]) / p_range < 0.042:
                    prev_tier = tier_history[prev_idx]
                    if assigned_tier == prev_tier:
                        assigned_tier = (prev_tier + 1) % len(tiers)
            
            # 3번째 연속 근접 시 Tier 2까지 적극 활용
            if idx >= 2:
                if (abs(price - sorted_labels[idx-1]["price"]) / p_range < 0.042 and
                    abs(sorted_labels[idx-1]["price"] - sorted_labels[idx-2]["price"]) / p_range < 0.042):
                    assigned_tier = 2

            tier_history.append(assigned_tier)
            x_pos = tiers[assigned_tier]

            # 라벨은 축 안쪽 매물대/캔들 위가 아니라 축 바깥 전용 레일에 놓는다.
            # (_finalize_chart_furniture 에서 세로 간격을 한 번 더 정리)
            y_frac = y_frac_of(price)
            _mark = ax.text(1.012, y_frac, text, color=text_color, fontsize=font_size, fontweight="bold",
                            va="center", ha="left", transform=ax.transAxes, clip_on=False, zorder=13,
                            bbox=dict(boxstyle=f"round,pad={pad}", facecolor=bg_color, edgecolor=edge_color, lw=0.9, alpha=0.95),
                            gid="hermes-price-label")
            _mark._hermes_price = float(price)
    except Exception:
        pass


def _matches_drawn_price_level(price: float, levels: list[float]) -> bool:
    """Avoid repeating an entry/target caption already named on the price rail."""
    tolerance = max(abs(float(price)) * 0.0001, 0.01)
    return any(abs(float(price) - float(level)) <= tolerance for level in levels)


def _draw_rr_plan_box(ax, analysis: dict[str, Any], dates, tf: str = "daily"):
    """3. 실전 진입가, 목표가(익절), 손절선 박스 및 R:R 손익비 라벨 시각화 오버레이 (빈 공간 탐색 및 완전 분리 배치)"""
    try:
        decision = analysis.get("decision") or {}
        plan = decision.get("entry_plan") if isinstance(decision, dict) else None
        if not isinstance(plan, dict) or not plan.get("allowed"):
            _state_card = ax.text(
                0.690, 0.025, _trigger_card_text(analysis, decision),
                transform=ax.transAxes, ha="left", va="bottom", fontsize=8.0, fontweight="bold", linespacing=1.45,
                color="#92400E", bbox=dict(boxstyle="round,pad=0.45", facecolor="#FFFBEB", edgecolor="#F59E0B", alpha=0.96, lw=1.2),
                zorder=15, gid="hermes-bottom-card",
            )
            _state_card._hermes_card_order = 2
            return
        ticker = analysis.get("ticker", "")
        is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
        def fmt_p(val):
            if is_krw:
                return f"{val:,.0f}원"
            if val >= 1000:
                return f"${val:,.0f}"
            return f"${val:,.2f}"

        # The decision is the single source for the actionable three prices.
        # Recalculating these from a timeframe frame can silently drift from
        # the report/AI decision when the selected support or resistance moves.
        try:
            entry_price = float(plan["entry"])
            stop_loss = float(plan["stop"])
            target_1 = float(plan["target"])
        except (KeyError, TypeError, ValueError):
            return
        if not all(np.isfinite(value) for value in (entry_price, stop_loss, target_1)) or not stop_loss < entry_price < target_1:
            return

        tf_dict = analysis.get(tf, analysis.get("daily", {}))
        sup_list = tf_dict.get("supports", [])
        if not sup_list and "support" in tf_dict:
            sup_list = [tf_dict["support"]]
        res_list = tf_dict.get("resistances", [])
        if not res_list and "resistance" in tf_dict:
            res_list = [tf_dict["resistance"]]
        # The price rail already names support/resistance.  Repeating the same
        # value as an entry/TP caption creates three labels at one price level.
        # Retain the coloured risk/reward zones and only show a caption for a
        # genuinely distinct level.
        entry_has_price_label = _matches_drawn_price_level(entry_price, sup_list)
        target_has_price_label = _matches_drawn_price_level(target_1, res_list)

        step_x = (dates[-1] - dates[0]) / len(dates) if len(dates) > 1 else 1.0
        x_right = dates[-1] + step_x * 1.2
        bar_count = min(max(len(dates) // 12, 4), 8)
        x_left = dates[max(0, len(dates) - bar_count)]
        box_w = x_right - x_left

        profit_pct = ((target_1 - entry_price) / entry_price * 100) if entry_price > 0 else 0.0
        loss_pct = ((entry_price - stop_loss) / entry_price * 100) if entry_price > 0 else 0.0
        risk_val = max(entry_price - stop_loss, 0.01)
        reward_val = max(target_1 - entry_price, 0.01)
        rr_ratio = reward_val / risk_val

        # 익절 영역 (초록 박스)
        take_profit_height = target_1 - entry_price
        if take_profit_height > 0:
            rect_tp = Rectangle((x_left, entry_price), box_w, take_profit_height,
                                facecolor="#10B981", edgecolor="#059669",
                                alpha=0.14, linewidth=1.0, linestyle="--", zorder=2)
            ax.add_patch(rect_tp)
            if not target_has_price_label:
                ax.text(x_left - step_x * 0.35, target_1, f"TP 익절: {fmt_p(target_1)} (+{profit_pct:.1f}%)",
                        color="#047857", fontsize=7.6, fontweight="bold", va="center", ha="right",
                        bbox=dict(boxstyle="round,pad=0.22", facecolor="#ECFDF5", edgecolor="#10B981", alpha=0.92, lw=0.9), zorder=9,
                        gid="hermes-trade-badge")

        # 손절 영역 (빨강 박스)
        stop_loss_height = entry_price - stop_loss
        if stop_loss_height > 0:
            rect_sl = Rectangle((x_left, stop_loss), box_w, stop_loss_height,
                                facecolor="#EF4444", edgecolor="#DC2626",
                                alpha=0.14, linewidth=1.0, linestyle="--", zorder=2)
            ax.add_patch(rect_sl)
            # SL 손절 하단 라벨: 박스 좌측 빈 공간에 ha="right"로 배치
            ax.text(x_left - step_x * 0.35, stop_loss, f"SL 손절: {fmt_p(stop_loss)} (-{loss_pct:.1f}%)",
                    color="#B91C1C", fontsize=7.6, fontweight="bold", va="center", ha="right",
                    bbox=dict(boxstyle="round,pad=0.22", facecolor="#FEF2F2", edgecolor="#EF4444", alpha=0.92, lw=0.9), zorder=9,
                    gid="hermes-trade-badge")

        # 진입 기준선은 남기되, 가격 레일과 같은 값이면 라벨은 한 번만 보인다.
        ax.plot([x_left, x_right], [entry_price, entry_price], color="#2563EB", linestyle="-.", linewidth=1.1, zorder=6)
        if not entry_has_price_label:
            ax.text(x_left - step_x * 0.35, entry_price, f"진입: {fmt_p(entry_price)}",
                    color="#1D4ED8", fontsize=7.6, fontweight="bold", va="center", ha="right",
                    bbox=dict(boxstyle="round,pad=0.22", facecolor="#EFF6FF", edgecolor="#3B82F6", alpha=0.92, lw=0.9), zorder=9,
                    gid="hermes-trade-badge")

        # 손익비 (R:R) 뱃지: 박스 상단 여백 또는 박스 내부 상단 중앙에 최적 배치 (상단 잘림 완전 차단)
        y_min, y_max = ax.get_ylim()
        p_range = y_max - y_min if y_max > y_min else 1.0
        
        # 목표가(익절선) 위 3% 지점 배치 (단, 상단 y_max 천장과 4.5% 이상 거리 유지)
        ideal_badge_y = target_1 + (p_range * 0.028)
        if ideal_badge_y > y_max - (p_range * 0.055):
            # 천장에 닿을 경우 박스 내부 상단에 안전하게 배치
            badge_y = min(target_1 - (p_range * 0.025), y_max - (p_range * 0.055))
        else:
            badge_y = ideal_badge_y
        
        box_center_x = (x_left + x_right) / 2.0
        ax.text(box_center_x, badge_y, f"손익비 (R:R) 1 : {rr_ratio:.1f}",
                color="#FFFFFF", fontsize=7.6, fontweight="bold", va="center", ha="center",
                bbox=dict(boxstyle="round,pad=0.30", facecolor="#0F172A", edgecolor="#38BDF8", alpha=0.95, lw=1.1), zorder=10,
                gid="hermes-trade-badge")
        resolve_trade_badge_collisions(ax)
    except Exception:
        pass


def _tf_ma_specs(tf: str) -> list[tuple[str, str]]:
    if tf == "monthly":
        return [("MA5", "5월선"), ("MA20", "20월선"), ("MA60", "60월선")]
    if tf in ("weekly", "weekly_detail"):
        return [("MA20", "20주선"), ("MA60", "60주선"), ("MA120", "120주선")]
    if tf in ("daily", "daily_detail"):
        return [("EMA20", "EMA20"), ("EMA60", "EMA60"), ("EMA200", "EMA200")]
    return [("EMA20", "EMA20"), ("EMA60", "EMA60")]


def _tf_short_unit(tf: str) -> str:
    if tf == "monthly":
        return "월"
    if tf in ("weekly", "weekly_detail"):
        return "주"
    return "일" if tf.startswith("daily") else "봉"


def _last_number(df, column: str):
    """마지막 봉의 유한한 실수값만 돌려준다(없으면 None)."""
    if df is None or column not in getattr(df, "columns", []):
        return None
    try:
        value = float(df[column].iloc[-1])
    except (TypeError, ValueError, IndexError):
        return None
    return value if np.isfinite(value) else None


def _structure_card_text(ax, analysis: dict[str, Any], tf: str, df, fmt_p) -> str:
    """[📊 차트 구조 해석] 이평 배열·볼린저 위치/폭·POC 대비 현재가를 실제 수치로 해석."""
    NL = chr(10)
    price = float(analysis.get("curr_price") or 0)
    values: list[tuple[str, float]] = []
    for column, label in _tf_ma_specs(tf):
        value = _last_number(df, column)
        if value:
            values.append((label, value))
    order = [value for _, value in values]
    align = ""
    if len(order) >= 2:
        if all(order[i] > order[i + 1] for i in range(len(order) - 1)):
            align = "정배열"
        elif all(order[i] < order[i + 1] for i in range(len(order) - 1)):
            align = "역배열"
        else:
            align = "혼조"
    header = f"[▣ 차트 구조 해석{(' · ' + align) if align else ''}]"
    lines = [header]
    if values:
        lines.append("- " + " · ".join(f"{label} {fmt_p(value)}" for label, value in values))
    else:
        lines.append("- 이평: 데이터 미확인")

    upper, lower, mid = _last_number(df, "BB_UPPER"), _last_number(df, "BB_LOWER"), _last_number(df, "BB_MID")
    if upper and lower and mid and upper > lower:
        pos = (price - lower) / (upper - lower) * 100
        width = (upper - lower) / mid * 100
        band = "상단근접" if pos >= 75 else ("하단근접" if pos <= 25 else "중단")
        trend = ""
        try:
            series = (df["BB_UPPER"] - df["BB_LOWER"]) / df["BB_MID"]
            ref = float(series.iloc[-21]) if len(series) > 21 else float(series.iloc[0])
            now = float(series.iloc[-1])
            if ref and np.isfinite(ref) and np.isfinite(now):
                trend = " 확장" if now > ref * 1.05 else (" 수축" if now < ref * 0.95 else " 보합")
        except Exception:
            trend = ""
        lines.append(f"- 볼밴 {pos:.0f}%({band}) · 폭 {width:.1f}%{trend}")
    else:
        lines.append("- 볼밴: 데이터 미확인")

    tail = []
    poc = getattr(ax, "_hermes_poc", None)
    if poc and price:
        poc_gap = (price / poc - 1) * 100
        if abs(poc_gap) <= 40:
            tail.append(f"POC {fmt_p(poc)} 대비 {poc_gap:+.1f}%")
        else:
            tail.append(f"POC {fmt_p(poc)}(원거리 매물대)")
    if values and price:
        tail.append(f"{values[0][0]} 대비 {(price / values[0][1] - 1) * 100:+.1f}%")
    lines.append(("- " + " · ".join(tail)) if tail else "- 매물대: 데이터 미확인")
    return NL.join(lines)


def _key_price_levels(analysis: dict[str, Any], tf: str, df, ax) -> list[dict[str, Any]]:
    """현재가 위/아래 후보 가격대를 이름표와 함께 모아 가까운 순으로 정렬한다."""
    levels: list[dict[str, Any]] = []

    def add(value, name: str) -> None:
        try:
            value = float(value)
        except (TypeError, ValueError):
            return
        if np.isfinite(value) and value > 0:
            levels.append({"price": value, "name": name})

    for column, label in _tf_ma_specs(tf):
        add(_last_number(df, column), label)
    poc = getattr(ax, "_hermes_poc", None)
    price = float(analysis.get("curr_price") or 0)
    if poc and price and 0.6 * price <= float(poc) <= 1.4 * price:
        add(poc, "POC")
    add(_last_number(df, "BB_UPPER"), "볼밴상단")
    add(_last_number(df, "BB_LOWER"), "볼밴하단")
    if df is not None and len(df) >= 5:
        window = df.iloc[-min(len(df), 20):]
        unit = _tf_short_unit(tf)
        try:
            add(float(window["High"].max()), f"20{unit}고점")
            add(float(window["Low"].min()), f"20{unit}저점")
        except (KeyError, ValueError):
            pass
    tf_dict = analysis.get(tf, {}) or {}
    for value in (tf_dict.get("supports") or []):
        add(value, "구조지지")
    for value in (tf_dict.get("resistances") or []):
        add(value, "구조저항")
    if not tf_dict.get("supports") and tf_dict.get("support"):
        add(tf_dict.get("support"), "구조지지")
    if not tf_dict.get("resistances") and tf_dict.get("resistance"):
        add(tf_dict.get("resistance"), "구조저항")
    deduped: dict[float, dict[str, Any]] = {}
    for item in levels:
        key = round(item["price"], 2)
        deduped.setdefault(key, item)
    return sorted(deduped.values(), key=lambda item: item["price"])


def _levels_card_text(ax, analysis: dict[str, Any], tf: str, df, fmt_p) -> str:
    """[🎯 핵심 가격대 · 시나리오] 상방 돌파 목표와 하방 이탈 시 다음 지지를 수치로 표시."""
    NL = chr(10)
    price = float(analysis.get("curr_price") or 0)
    lines = ["[◈ 핵심 가격대 · 시나리오]"]
    levels = _key_price_levels(analysis, tf, df, ax) if price else []
    above = [item for item in levels if item["price"] > price * 1.001]
    below = [item for item in levels if item["price"] < price * 0.999]
    if above:
        first = above[0]
        text = f"- 상방 {fmt_p(first['price'])}({first['name']}) 돌파"
        nexts = [item for item in above[1:] if item["price"] >= first["price"] * 1.03]
        if nexts:
            text += f" → {fmt_p(nexts[0]['price'])} (+{(nexts[0]['price'] / price - 1) * 100:.1f}%)"
        else:
            text += " → 상단 저항 미확인"
        lines.append(text)
    else:
        lines.append("- 상방: resistance 미확인")
    if below:
        first = below[-1]
        text = f"- 하방 {fmt_p(first['price'])}({first['name']}) 이탈"
        nexts = [item for item in reversed(below[:-1]) if item["price"] <= first["price"] * 0.97]
        if nexts:
            text += f" → {fmt_p(nexts[0]['price'])} ({(nexts[0]['price'] / price - 1) * 100:.1f}%)"
        else:
            text += " → 하단 지지 미확인"
        lines.append(text)
    else:
        lines.append("- 하방: support 미확인")
    daily = analysis.get("daily") or {}
    atr = float(daily.get("atr") or 0)
    atr_pct = float(daily.get("atr_pct") or 0)
    if atr > 0:
        lines.append(f"- 현재 {fmt_p(price)} · 일봉 ATR {fmt_p(atr)}({atr_pct:.1f}%)")
    else:
        lines.append(f"- 현재 {fmt_p(price)}")
    return NL.join(lines)


def _trigger_card_text(analysis: dict[str, Any], decision: dict[str, Any]) -> str:
    """[⚡ 진입 전환 트리거] 매수 차단 시 어떤 가격·지표를 넘어야 전환되는지 구체 수치로 표시."""
    NL = chr(10)
    ticker = str(analysis.get("ticker") or "")
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")

    def money(value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return "-"
        if not np.isfinite(value):
            return "-"
        if is_krw:
            return f"{value:,.0f}원"
        return f"${value:,.2f}" if abs(value) < 1000 else f"${value:,.0f}"

    plan = decision.get("entry_plan") if isinstance(decision, dict) else None
    if isinstance(plan, dict) and plan.get("allowed"):
        entry = float(plan["entry"])
        stop = float(plan["stop"])
        target = float(plan["target"])
        rr = (target - entry) / max(entry - stop, 0.01)
        return NL.join([
            "[▶ 진입 실행 계획]",
            f"- 진입 {money(entry)} · 목표 {money(target)}",
            f"- 손절 {money(stop)} · R:R 1:{rr:.1f}",
            "- 계획 이탈 시 재평가",
        ])

    h4 = analysis.get("4h") or {}
    daily = analysis.get("daily") or {}
    unmet = [str(item) for item in (decision.get("unmet_conditions") or [])]
    conditions = [str(item) for item in (decision.get("entry_conditions") or [])]
    state = str(decision.get("state") or "관망")
    h4_pending = any("4시간" in item for item in unmet)
    daily_pending = any("일봉" in item for item in unmet)
    vol_pending = any("거래량" in item for item in unmet)
    header = f"[▶ 진입 전환 트리거 · {state}]"
    if conditions:
        header = f"[▶ 진입 전환 트리거 · 미충족 {len(unmet)}/{len(conditions)}]"
    vol = daily.get("vol_ratio")
    try:
        vol_text = f"{float(vol):.2f}배" if vol is not None else "-"
    except (TypeError, ValueError):
        vol_text = "-"
    return NL.join([
        header,
        f"- {'대기' if h4_pending else '충족'} 4H EMA20·60 정렬({money(h4.get('ema20'))}/{money(h4.get('ema60'))})",
        f"- {'대기' if daily_pending else '충족'} 일봉 EMA20 회복({money(daily.get('ema20'))})",
        f"- {'대기' if vol_pending else '충족'} 거래량 {vol_text} → 1.0배↑",
    ])


def _draw_summary_card(ax, analysis: dict[str, Any], tf: str = "daily", df: pd.DataFrame = None):
    """HERMES 종합 진단 카드(좌) + 실전 대응 시나리오 & 타점 요약 카드(우) 2단 대칭 렌더링"""
    try:
        ticker = analysis.get("ticker", "")
        is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
        def fmt_p(val):
            if is_krw:
                return f"{val:,.0f}원"
            if val >= 1000:
                return f"${val:,.0f}"
            return f"${val:,.2f}"

        summary_text = _structure_card_text(ax, analysis, tf, df, fmt_p)
        scenario_text = _levels_card_text(ax, analysis, tf, df, fmt_p)

        # 1. 캔들 분포 및 빈 공간 탐색을 통한 동적 카드 배치 (Adaptive Dock Placement)
        if tf == "monthly":
            # 월봉: 장기 우상향으로 인해 좌측(2017~2022년) 상/중단(9시~10시 방향)에 널널한 거대한 빈 공간 형성
            # 하단 캔들 가림을 원천 방지하기 위해 9시 방향(좌측 중단 x=0.035, y=0.56 / y=0.38)에 2단 상하 배치
            # 피보나치 라벨을 위한 좌측 여백(gutter)이 생기면 그 옆으로 비켜서 라벨과 겹치지 않게 한다
            card_x_left = 0.035 + getattr(ax, "_hermes_fib_gutter_frac", 0.0)
            card_x_right = card_x_left
            card_y_summary = 0.58
            card_y_scenario = 0.40
            
            ax.text(card_x_left, card_y_summary, summary_text, transform=ax.transAxes, fontsize=8.0, fontweight="bold",
                    color="#0F172A", ha="left", va="bottom", linespacing=1.45,
                    bbox=dict(boxstyle="round,pad=0.45", facecolor="#F8FAFC", edgecolor="#CBD5E1", alpha=0.96, lw=1.2), zorder=15,
                    gid="hermes-side-card")

            ax.text(card_x_right, card_y_scenario, scenario_text, transform=ax.transAxes, fontsize=8.0, fontweight="bold",
                    color="#0F172A", ha="left", va="bottom", linespacing=1.45,
                    bbox=dict(boxstyle="round,pad=0.45", facecolor="#F8FAFC", edgecolor="#CBD5E1", alpha=0.96, lw=1.2), zorder=15,
                    gid="hermes-side-card")
        else:
            # 주봉/일봉/4H/1H: 4~5시 방향 하단 2단 가로 대칭 배치
            # 캔들과 하단 카드가 겹치지 않도록 Y축 하단 여백을 안전하게 자동 확장 (캔들 가림 0% 보장)
            y_cur_min, y_cur_max = ax.get_ylim()
            p_span = y_cur_max - y_cur_min if y_cur_max > y_cur_min else 1.0
            
            # 실제 캔들의 최저가 확인 (＋강조 마커①·②·③도 하단 카드 위로 올라오도록 기준에 포함)
            if df is not None and not df.empty and "Low" in df.columns:
                candle_min = float(df["Low"].min())
                try:
                    _marker_y = [float(t.get_position()[1]) for t in ax.texts
                                 if t.get_gid() == "hermes-chart-annotation"
                                 and t.get_transform() is ax.transData]
                    if _marker_y:
                        candle_min = min([candle_min] + _marker_y)
                except Exception:
                    pass
                # 캔들 최저가가 현재 Y축 하단 20% 이내에 있으면 하단 바닥을 안전하게 밀어내어 여백 확보
                if (candle_min - y_cur_min) / p_span < 0.22:
                    new_bottom = candle_min - (p_span * 0.20)
                    ax.set_ylim(bottom=new_bottom)
            
            card_y = 0.025
            card_x_left = 0.020
            card_x_right = 0.355

            _card1 = ax.text(card_x_left, card_y, summary_text, transform=ax.transAxes, fontsize=8.0, fontweight="bold",
                    color="#0F172A", ha="left", va="bottom", linespacing=1.45,
                    bbox=dict(boxstyle="round,pad=0.45", facecolor="#F8FAFC", edgecolor="#CBD5E1", alpha=0.96, lw=1.2), zorder=15,
                    gid="hermes-bottom-card")
            _card1._hermes_card_order = 0

            _card2 = ax.text(card_x_right, card_y, scenario_text, transform=ax.transAxes, fontsize=8.0, fontweight="bold",
                    color="#0F172A", ha="left", va="bottom", linespacing=1.45,
                    bbox=dict(boxstyle="round,pad=0.45", facecolor="#F8FAFC", edgecolor="#CBD5E1", alpha=0.96, lw=1.2), zorder=15,
                    gid="hermes-bottom-card")
            _card2._hermes_card_order = 1
    except Exception as e:
        pass


def _draw_top_right_extras(ax, analysis: dict[str, Any], tf: str = "daily", df: pd.DataFrame = None):
    """캔들/현재가/저항선 위치에 따라 좌상단/우상단 빈 공간을 자동 탐색하여 겹침 없이 배치"""
    try:
        ticker = analysis.get("ticker", "")
        is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
        def fmt_p(val):
            if is_krw:
                return f"{val:,.0f}원"
            if val >= 1000:
                return f"${val:,.0f}"
            return f"${val:,.2f}"

        trends = [analysis.get("weekly", {}).get("trend", "중립"),
                  analysis.get("daily", {}).get("trend", "중립"),
                  analysis.get("4h", {}).get("trend", "중립")]
        up_cnt = trends.count("상승") + trends.count("상승 확장") + trends.count("반등 시도")
        strength = "강" if up_cnt >= 3 else ("중" if up_cnt >= 2 else "약")
        NL = chr(10)

        # 이 타임프레임 피보나치가 잡은 기준 파동(저점↔고점)과 현재 위치를 한 줄로 알린다.
        _fib_tf = {"weekly_detail": "weekly", "daily_detail": "daily"}.get(tf, tf)
        _fib_spec = TF_FIB_WINDOW.get(_fib_tf)
        fib_text = ""
        try:
            if _fib_spec and df is not None and len(df) > 12:
                _fib = detect_fib_swing(df, window=_fib_spec.get("window"), pivot=int(_fib_spec.get("pivot", 5)))
                if _fib:
                    def _fv(v):
                        return f"{v:,.0f}원" if is_krw and v >= 100 else (f"{v:,.2f}원" if is_krw else (f"${v:,.0f}" if v >= 100 else f"${v:,.2f}"))
                    _pos = _fib.get("current_position_pct")
                    _pos_txt = f" · {_pos:.0f}%" if isinstance(_pos, (int, float)) and np.isfinite(_pos) and 0 <= _pos <= 100 else ""
                    fib_text = f"피보 {_fv(_fib['low_price'])}~{_fv(_fib['high_price'])}{_pos_txt}"
        except Exception:
            fib_text = ""

        if tf in ("weekly", "weekly_detail"):
            w_dict = analysis.get("weekly", {})
            w_sup = w_dict.get("support", 0)
            w_res = w_dict.get("resistance", 0)
            w_trend = w_dict.get("trend", "중립")
            d_rsi = analysis.get("daily", {}).get("rsi", 50.0)
            tag = "주봉 상세" if tf == "weekly_detail" else "주봉"
            indicator_text = (
                f"[{tag} 인디케이터]{NL}"
                f"일봉 RSI: {d_rsi:.1f} / 추세강도: {strength}{NL}"
                f"주봉 추세: {w_trend}{NL}"
                f"{fib_text or f'주봉 레인지: {fmt_p(w_sup)} ~ {fmt_p(w_res)}'}"
            )
        elif tf == "4h":
            h4_dict = analysis.get("4h", {})
            h4_rsi = h4_dict.get("rsi") or analysis.get("daily", {}).get("rsi", 50.0)
            d_rsi = analysis.get("daily", {}).get("rsi", 50.0)
            h4_trend = h4_dict.get("trend", "중립")
            indicator_text = (
                f"[4H 인디케이터]{NL}"
                f"RSI 4H:{h4_rsi:.1f} / 일봉:{d_rsi:.1f}{NL}"
                f"단기 추세: {h4_trend}{NL}"
                f"{fib_text or f'추세강도: {strength}'}"
            )
        elif tf == "1h":
            h1_dict = analysis.get("1h", {})
            h1_trend = h1_dict.get("trend", "중립")
            d_rsi = analysis.get("daily", {}).get("rsi", 50.0)
            indicator_text = (
                f"[1H 마이크로 인디케이터]{NL}"
                f"일봉 RSI: {d_rsi:.1f} / 추세강도: {strength}{NL}"
                f"1H 추세: {h1_trend}{NL}"
                f"{fib_text or '마이크로 타점 확인'}"
            )
        elif tf == "monthly":
            m_dict = analysis.get("monthly", {})
            m_sup = m_dict.get("support", 0)
            m_res = m_dict.get("resistance", 0)
            m_trend = m_dict.get("trend", "중립")
            indicator_text = (
                f"[월봉 인디케이터]{NL}"
                f"거시 사이클: {m_trend}{NL}"
                f"{fib_text or f'월봉 범위: {fmt_p(m_sup)} ~ {fmt_p(m_res)}'}{NL}"
                f"장기 추세강도: {strength}"
            )
        elif tf == "daily_detail":
            d_rsi = analysis.get("daily", {}).get("rsi", 50.0)
            h4_rsi = analysis.get("4h", {}).get("rsi", 50.0)
            atr = analysis.get("daily", {}).get("atr", 0)
            indicator_text = (
                f"[일봉 상세 인디케이터]{NL}"
                f"RSI 일봉:{d_rsi:.1f} / 4H:{h4_rsi:.1f}{NL}"
                f"{fib_text or '단기 정밀 수렴 타점'}{NL}"
                f"ATR: {fmt_p(atr)} / 강도: {strength}"
            )
        else: # daily
            d_rsi = analysis.get("daily", {}).get("rsi", 50.0)
            h4_rsi = analysis.get("4h", {}).get("rsi", 50.0)
            macd_sig = analysis.get("daily", {}).get("macd_signal", 0.0)
            atr = analysis.get("daily", {}).get("atr", 0.0)
            indicator_text = (
                f"[인디케이터 스냅샷]{NL}"
                f"RSI 일봉:{d_rsi:.1f} / 4H:{h4_rsi:.1f}{NL}"
                f"MACD 시그널:{macd_sig:,.2f}{NL}"
                f"ATR: {fmt_p(atr)} / {fib_text or f'추세강도: {strength}'}"
            )

        # [동적 빈 공간 자동 탐색 알고리즘 (Adaptive Placement)]
        # 우측 상단에 캔들/현재가/저항선이 치솟아 겹칠 위험이 있는지 감지
        pos_x = 0.985
        pos_y = 0.985
        ha_align = "right"
        va_align = "top"

        if df is not None and not df.empty and len(df) > 5:
            p_min = float(df["Low"].min())
            p_max = float(df["High"].max())
            p_range = p_max - p_min if p_max > p_min else 1.0
            
            # 최근 20% 봉들의 최고점 위치
            recent_slice = df.iloc[-max(int(len(df) * 0.20), 4):]
            recent_high = float(recent_slice["High"].max())
            rel_recent_high = (recent_high - p_min) / p_range
            
            # 우측 최근 가격이 상위 68% 이상 고공행진 중이면 현재가/저항 라벨과 충돌하므로 좌측 상단으로 스위칭
            if rel_recent_high > 0.68:
                # 범례(upper left x=0.015, width 약 0.33) 바로 우측인 x=0.36, y=0.985에 상단 정렬 배치하여 여백 확보
                pos_x = 0.370
                pos_y = 0.985
                ha_align = "left"
                va_align = "top"

        _ind = ax.text(pos_x, pos_y, indicator_text, transform=ax.transAxes, fontsize=7.8, fontweight="bold",
                color="#1E3A5F", va=va_align, ha=ha_align, linespacing=1.4,
                bbox=dict(boxstyle="round,pad=0.45", facecolor="#F0F9FF", edgecolor="#93C5FD", alpha=0.93, lw=1.1), zorder=14)
        # 범례 바로 우측에 붙는 경우가 있으므로 최종 레이아웃 단계에서
        # 실제 범례 폭을 재서 다시 배치한다(_place_indicator_panel).
        ax._hermes_indicator = _ind
        ax._hermes_indicator_anchor_left = (ha_align == "left")
        ax._hermes_indicator_style = dict(boxstyle="round,pad=0.45", facecolor="#F0F9FF",
                                          edgecolor="#93C5FD", alpha=0.93, lw=1.2)
    except Exception:
        pass


def _draw_header_legend(ax) -> None:
    """상단 왼쪽 범례를 만들고, 높이 통일 단계에서 재생성할 수 있게 항목을 보관한다."""
    handles, labels = ax.get_legend_handles_labels()
    seen: dict[str, Any] = {}
    for handle, label in zip(handles, labels):
        if label not in seen:
            seen[label] = handle
    ax._hermes_legend_items = (list(seen.values()), list(seen.keys()))
    _recreate_header_legend(ax, borderpad=0.4)


def _recreate_header_legend(ax, borderpad: float, labelspacing: float = 0.5):
    items = getattr(ax, "_hermes_legend_items", None)
    if not items:
        return ax.get_legend()
    handles, labels = items
    leg = ax.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.015, 0.985),
                    framealpha=0.92, edgecolor="#CBD5E1", fontsize=8.0, ncol=2,
                    borderpad=max(borderpad, 0.05), labelspacing=max(labelspacing, 0.0))
    frame = leg.get_frame()
    frame.set_linewidth(1.2)
    return leg


def _unify_header_boxes(ax, gap_frac: float = 0.018, gap_px_min: float = 26.0) -> None:
    """상단 범례 박스와 인디케이터 박스의 천장·바닥·높이를 픽셀 단위로 일치시킨다.

    높이는 두 박스 중 큰 쪽에 맞추되, 늘어나는 쪽의 내부 여백만 키우지 않는다.
      · 범례가 작으면: 줄 간격 → 테두리 여백 순으로 늘려 같은 높이를 만든다.
      · 인디케이터가 작으면: 4줄 줄 간격 → bbox 패딩 순으로 늘린다.
    마지막에 인디케이터를 범례 오른쪽에 붙이고 천장선을 정확히 맞춘 뒤 재측정한다.
    """
    t = getattr(ax, "_hermes_indicator", None)
    leg = ax.get_legend()
    if t is None or leg is None:
        return
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ab = ax.get_window_extent(renderer)
    if ab.height <= 0 or ab.width <= 0:
        return
    px_per_pt = fig.dpi / 72.0
    leg_fs = 8.0
    ind_fs = float(t.get_fontsize())

    def legend_h() -> float:
        return leg.get_window_extent(renderer).height

    def patch_h() -> float:
        patch = t.get_bbox_patch()
        return patch.get_window_extent(renderer).height if patch is not None else t.get_window_extent(renderer).height

    target = max(legend_h(), patch_h())

    # 1) 범례가 작으면 줄 간격 → 테두리 여백 순서로 목표 높이까지 늘린다.
    items = getattr(ax, "_hermes_legend_items", None)
    if items and legend_h() < target - 0.5:
        rows = max(1, (len(items[1]) + 1) // 2)
        row_gap_px = (rows - 1) * leg_fs * px_per_pt
        need = target - legend_h()
        labelspacing = 0.5
        if row_gap_px > 0:
            labelspacing = min(1.2, 0.5 + need / row_gap_px)
        need -= (labelspacing - 0.5) * row_gap_px
        borderpad = 0.4 + max(0.0, need) / (2.0 * leg_fs * px_per_pt)
        leg = _recreate_header_legend(ax, borderpad=borderpad, labelspacing=labelspacing)
        fig.canvas.draw()
        for _ in range(2):
            delta = target - legend_h()
            if abs(delta) <= 0.3:
                break
            borderpad = max(0.05, borderpad + delta / (2.0 * leg_fs * px_per_pt))
            leg = _recreate_header_legend(ax, borderpad=borderpad, labelspacing=labelspacing)
            fig.canvas.draw()

    # 2) 인디케이터가 작으면 줄 간격을 먼저 벌리고, 남는 높이는 패딩으로 흡수한다.
    if patch_h() < target - 0.5:
        base_ls = float(getattr(t, "_linespacing", None) or 1.4)
        style = getattr(ax, "_hermes_indicator_style", None) or dict(
            boxstyle="round,pad=0.45", facecolor="#F0F9FF", edgecolor="#93C5FD", alpha=0.93, lw=1.2)
        ls = base_ls
        pad = 0.45
        for _ in range(5):
            delta = target - patch_h()
            if abs(delta) <= 0.3:
                break
            text_h = t.get_window_extent(renderer).height
            if delta > 0 and text_h > 0 and ls < 2.35:
                wanted = min(2.35, ls * (text_h + delta) / text_h)
                if wanted > ls + 0.005:
                    ls = wanted
                    t.set_linespacing(ls)
                    fig.canvas.draw()
                    continue
            if delta < 0 and text_h > 0 and ls > base_ls + 0.005:
                ls = max(base_ls, ls * (text_h + delta) / text_h)
                t.set_linespacing(ls)
                fig.canvas.draw()
                continue
            pad = max(0.05, pad + delta / (2.0 * ind_fs * px_per_pt))
            new_style = dict(style)
            new_style["boxstyle"] = f"round,pad={pad:.3f}"
            t.set_bbox(new_style)
            fig.canvas.draw()

    # 3) 가로 간격: 범례 실측 폭 + 최소 간격에 인디케이터 박스 왼쪽 모서리를 맞춘다.
    for _ in range(3):
        fig.canvas.draw()
        lb = leg.get_window_extent(renderer)
        pb = t.get_bbox_patch().get_window_extent(renderer)
        gap_px = max(gap_frac * ab.width, gap_px_min)
        if getattr(ax, "_hermes_indicator_anchor_left", False):
            dx = (lb.x1 + gap_px) - pb.x0
            if abs(dx) > 0.5:
                t.set_position((t.get_position()[0] + dx / ab.width, t.get_position()[1]))
        dy = lb.y1 - pb.y1
        if abs(dy) > 0.2:
            t.set_position((t.get_position()[0], t.get_position()[1] + dy / ab.height))
        if abs(dy) <= 0.2 and (not getattr(ax, "_hermes_indicator_anchor_left", False) or abs(dx) <= 0.5):
            break
    fig.canvas.draw()


def _place_indicator_panel(ax, gap_frac: float = 0.018) -> None:
    """인디케이터 패널을 범례 바로 오른쪽에 붙여 겹침을 막는다(범례 폭 실측 기반)."""
    t = getattr(ax, "_hermes_indicator", None)
    if t is None or not getattr(ax, "_hermes_indicator_anchor_left", False):
        return
    leg = ax.get_legend()
    if leg is None:
        return
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    lb = leg.get_window_extent(renderer)
    ab = ax.get_window_extent(renderer)
    if ab.width <= 0:
        return
    x = min((lb.x1 - ab.x0) / ab.width + gap_frac, 0.74)
    t.set_position((x, t.get_position()[1]))


def _spread_right_rail_labels(ax, min_gap_px: float = 26.0) -> None:
    """우측 가격 라벨을 축 바깥 레일에 세로로 겹침 없이 정렬한다.

    가격선(수평선)은 실제 가격에 그대로 남기고 라벨만 축 밖으로 내보낸 뒤,
    화면 픽셀 기준 최소 간격을 확보한다. 캔들·매물대·지지/저항선과 겹치지 않는다.
    """
    labels = [t for t in ax.texts if t.get_gid() == "hermes-price-label"]
    if not labels:
        return
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ab = ax.get_window_extent(renderer)
    if ab.height <= 0:
        return
    y0, y1 = ax.get_ylim()
    p_range = (y1 - y0) or 1.0
    log_scale = ax.get_yscale() == "log" and y0 > 0 and y1 > y0

    def _yf(t):
        price = getattr(t, "_hermes_price", None)
        if price is None:
            return float(t.get_position()[1])
        if log_scale and float(price) > 0:
            return (np.log(float(price)) - np.log(y0)) / (np.log(y1) - np.log(y0))
        return (float(price) - y0) / p_range

    items = sorted(labels, key=_yf, reverse=True)
    def _box_h(t):
        patch = t.get_bbox_patch()
        return patch.get_window_extent(renderer).height if patch is not None else t.get_window_extent(renderer).height
    heights = [_box_h(t) for t in items]
    gaps = [((heights[i] + heights[i + 1]) / 2.0 + 10.0) / ab.height for i in range(len(items) - 1)]
    top, bottom = 0.985, 0.030
    ys = []
    for i, t in enumerate(items):
        y = _yf(t)
        if ys and ys[-1] - y < gaps[i - 1]:
            y = ys[-1] - gaps[i - 1]
        ys.append(y)
    if ys and ys[0] > top:
        shift = top - ys[0]
        ys = [y + shift for y in ys]
    if ys and ys[-1] < bottom:
        shift = bottom - ys[-1]
        ys = [min(y + shift, top) for y in ys]
        for i in range(len(ys) - 2, -1, -1):
            if ys[i] - ys[i + 1] < gaps[i]:
                ys[i] = min(ys[i + 1] + gaps[i], top)
    for t, y in zip(items, ys):
        t.set_transform(ax.transAxes)
        t.set_position((1.012, y))
        t.set_ha("left")
        t.set_va("center")
        t.set_clip_on(False)


def _arrange_bottom_cards(ax, *, y_frac: float = 0.025, margin_frac: float = 0.022) -> None:
    """하단 진단 카드(2~3개)를 같은 바닥선·같은 간격으로 한 줄에 정렬한다."""
    cards = [t for t in ax.texts if t.get_gid() == "hermes-bottom-card"]
    if len(cards) < 2:
        return
    cards.sort(key=lambda t: getattr(t, "_hermes_card_order", 50))
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ab = ax.get_window_extent(renderer)
    if ab.width <= 0:
        return
    def _box_w(t):
        patch = t.get_bbox_patch()
        return patch.get_window_extent(renderer).width if patch is not None else t.get_window_extent(renderer).width
    widths = [_box_w(t) for t in cards]
    gap_px = (ab.width * (1.0 - 2 * margin_frac) - sum(widths)) / (len(cards) - 1)
    gap_px = max(gap_px, 16.0)
    x_px = ab.width * margin_frac
    for t, w in zip(cards, widths):
        t.set_transform(ax.transAxes)
        t.set_position((x_px / ab.width, y_frac))
        t.set_ha("left")
        t.set_va("bottom")
        x_px += w + gap_px


def _hide_gutter_xticks(ax) -> None:
    """피보나치 라벨용 왼쪽 거터와 마지막 봉 이후 빈 구간에는 날짜 눈금을 찍지 않는다."""
    first = getattr(ax, "_hermes_first_x", None)
    last = getattr(ax, "_hermes_last_x", None)
    if first is None and last is None:
        return
    try:
        locs = list(ax.get_xticks())
        keep = [x for x in locs
                if (first is None or x >= first - 1e-9)
                and (last is None or x <= last + 0.5)]
        if not keep or len(keep) == len(locs):
            return
        ax.set_xticks(keep)
        for label in ax.get_xticklabels():
            label.set_rotation(15)
            label.set_ha("right")
    except Exception:
        pass


def _finalize_chart_furniture(ax) -> None:
    """savefig 직전 마지막 정리: 하단 여유 → 우측 가격 레일 → 하단 카드 오와열."""
    try:
        _ensure_fib_gutter(ax)
        _spread_fib_labels(ax)
        _ensure_bottom_clearance(ax)
        _spread_right_rail_labels(ax)
        _hide_gutter_xticks(ax)
        _unify_header_boxes(ax)
        _shift_side_cards_right_of_fib(ax)
        _arrange_bottom_cards(ax)
        ax.figure.canvas.draw()
    except Exception:
        pass


def _spread_fib_labels(ax, gap_px: float = 2.0) -> None:
    """왼쪽 피보나치 라벨 스택이 서로 겹치지 않게 위아래로 최소 간격을 벌린다."""
    labels = [t for t in ax.texts if t.get_gid() == "hermes-fib-label"]
    if len(labels) < 2:
        return
    try:
        fig = ax.figure
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        items = []
        for t in labels:
            bb = t.get_window_extent(renderer)
            items.append({"text": t, "cy": bb.y0 + bb.height / 2, "h": bb.height,
                          "x": float(t.get_position()[0])})
        items.sort(key=lambda item: -item["cy"])
        min_step = max(item["h"] for item in items) + gap_px
        ys = [item["cy"] for item in items]
        for i in range(1, len(ys)):
            if ys[i - 1] - ys[i] < min_step:
                ys[i] = ys[i - 1] - min_step
        # 위에서 아래로 밀어내린 뒤, 넘친 만큼 전체를 다시 위로 올린다.
        for i, item in enumerate(items):
            new_y = ax.transData.inverted().transform((item["cy"], ys[i]))[1]
            item["text"].set_position((item["x"], new_y))
    except Exception:
        pass


def _shift_side_cards_right_of_fib(ax, gap_px: float = 26.0) -> None:
    """월봉처럼 좌측에 상하로 쌓는 카드를 피보나치 라벨 오른쪽으로 비켜 놓는다."""
    cards = [t for t in ax.texts if t.get_gid() == "hermes-side-card"]
    fibs = [t for t in ax.texts if t.get_gid() == "hermes-fib-label"]
    if not cards or not fibs:
        return
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ab = ax.get_window_extent(renderer)
    if ab.width <= 0:
        return
    fib_right = max(t.get_window_extent(renderer).x1 for t in fibs)
    x_frac = min((fib_right - ab.x0 + gap_px) / ab.width, 0.60)
    for t in cards:
        t.set_position((x_frac, t.get_position()[1]))


def _ensure_fib_gutter(ax, pad_px: float = 12.0) -> None:
    """레이아웃 확정 후, 피보나치 라벨이 캔들 구역으로 넘치면 좌측 여백을 더 넓힌다.

    라벨 폭은 폰트 픽셀이라 고정이고 거터는 축 폭 비율이라, tight_layout 으로
    축이 좁아지면 라벨이 캔들 쪽으로 삐져나올 수 있다. 그 경우에만 xlim 왼쪽을
    추가로 늘려 라벨과 첫 캔들 사이 간격을 보장한다.
    """
    fibs = [t for t in ax.texts if t.get_gid() == "hermes-fib-label"]
    data_left = getattr(ax, "_hermes_fib_data_left", None)
    if not fibs or data_left is None:
        return
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ab = ax.get_window_extent(renderer)
    if ab.width <= 0:
        return
    boxes = [t.get_window_extent(renderer) for t in fibs]
    width_px = max(b.x1 - b.x0 for b in boxes)
    gap0 = min(b.x0 for b in boxes) - ab.x0
    candle_px = ax.transData.transform((float(data_left), 0))[0]
    gutter_px = candle_px - ab.x0
    usable = gutter_px - gap0
    if usable <= 0:
        return
    need = width_px + pad_px
    if need <= usable:
        return
    factor = need / max(usable, 1.0)
    x0, x1 = ax.get_xlim()
    ax.set_xlim(left=x1 - (x1 - x0) * max(factor, 1.0))


def _ensure_bottom_clearance(ax, gap_px: float = 8.0, marker_pad: float = 24.0) -> None:
    """하단 카드 바로 위에 강조 마커(①·②·③)나 라벨이 붙지 않도록 Y축 바닥을 살짝 내린다."""
    cards = [t for t in ax.texts if t.get_gid() == "hermes-bottom-card"]
    anns = [t for t in ax.texts
            if t.get_gid() == "hermes-chart-annotation" and t.get_transform() is ax.transData]
    if not cards or not anns:
        return
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    ab = ax.get_window_extent(renderer)
    if ab.height <= 0:
        return
    card_top = max(
        (t.get_bbox_patch().get_window_extent(renderer).y0
         if t.get_bbox_patch() is not None else t.get_window_extent(renderer).y0)
        for t in cards)
    lowest = min(anns, key=lambda t: float(t.get_position()[1]))
    ann_x, ann_y = float(lowest.get_position()[0]), float(lowest.get_position()[1])
    _, ann_px = ax.transData.transform((ann_x, ann_y))
    target_px = card_top + gap_px + marker_pad
    if ann_px >= target_px:
        return
    y0, y1 = ax.get_ylim()
    k = (target_px - ab.y0) / ab.height
    if not (0.0 < k < 1.0) or y1 <= ann_y:
        return
    if ax.get_yscale() == "log" and y0 > 0 and ann_y > 0:
        ly0, ly1, la = np.log(y0), np.log(y1), np.log(ann_y)
        new_log = (k * ly1 - la) / (k - 1.0)
        new_bottom = float(np.exp(new_log))
        if new_bottom < y0:
            ax.set_ylim(bottom=new_bottom)
        return
    new_bottom = (k * y1 - ann_y) / (k - 1.0)
    if new_bottom >= y0:
        return
    if new_bottom < 0.0 and y0 >= 0.0:
        new_bottom = 0.0
    ax.set_ylim(bottom=new_bottom)
