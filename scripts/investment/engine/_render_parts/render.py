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

from .draw import _draw_candles, _draw_fibonacci_retracements, _draw_header_legend, _draw_right_price_labels, _draw_rr_plan_box, _draw_summary_card, _draw_timeframe_focus_markers, _draw_top_right_extras, _draw_trendlines_and_channels, _draw_volume_profile, _finalize_chart_furniture, _short_intraday_tick


def render_monthly_chart(df: pd.DataFrame, analysis: dict[str, Any], out_path: str) -> str:
    """0. 월봉 차트: 초장기 거시 사이클, 5/20/60월 이평선, 볼린저 밴드, 장기 지지/저항, 매물대 프로파일"""
    fig, ax = plt.subplots(figsize=(13, 7.6), dpi=220)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)

    dates = mdates.date2num(df.index)
    _draw_candles(ax, df, dates, width=18.0)

    # 5월(빨강), 20월(주황), 60월(노랑)
    ax.plot(dates, df["MA5"], label="MA 5월 (단기선 · 빨강)", color="#FF3B30", linewidth=1.5, zorder=5)
    ax.plot(dates, df["MA20"], label="MA 20월 (생명선 · 주황)", color="#FF9500", linewidth=1.8, zorder=5)
    if "MA60" in df:
        ax.plot(dates, df["MA60"], label="MA 60월 (경기선 · 노랑)", color="#FFD60A", linewidth=1.6, zorder=5)

    # 볼린저 밴드
    ax.plot(dates, df["BB_UPPER"], label="월봉 볼린저 상한 (+2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.plot(dates, df["BB_LOWER"], label="월봉 볼린저 하한 (-2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.fill_between(dates, df["BB_UPPER"], df["BB_LOWER"], color="#BAE6FD", alpha=0.14, label="볼린저 채널 영역", zorder=1)

    ticker = analysis["ticker"]
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
    def fmt_p(val):
        if is_krw:
            return f"{val:,.0f}원"
        if val >= 1000:
            return f"${val:,.0f}"
        return f"${val:,.2f}"

    # 월봉 지지/저항 및 현재가 라벨 (충돌 방지 동적 정렬 렌더링)
    m_dict = analysis.get("monthly", {})
    m_sup = m_dict.get("support", float(df["Low"].min()))
    m_res = m_dict.get("resistance", float(df["High"].max()))
    last_close = analysis["curr_price"]

    ax.axhline(m_sup, color="#16A34A", linestyle="--", linewidth=1.2, alpha=0.85)
    ax.axhline(m_res, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.85)
    ax.axhline(last_close, color="#0F172A", linestyle=":", linewidth=1.0, alpha=0.65)

    labels_monthly = [
        {"price": m_sup, "text": f" 월봉 지지: {fmt_p(m_sup)}", "text_color": "#16A34A", "bg_color": "#DCFCE7", "edge_color": "#16A34A", "fontsize": 9.0},
        {"price": m_res, "text": f" 월봉 저항: {fmt_p(m_res)}", "text_color": "#DC2626", "bg_color": "#FEE2E2", "edge_color": "#DC2626", "fontsize": 9.0},
        {"price": last_close, "text": f" 현재가: {fmt_p(last_close)}", "text_color": "#FFFFFF",
         "bg_color": COLOR_UP if last_close >= float(df["Open"].iloc[-1]) else COLOR_DOWN, "edge_color": "none", "fontsize": 9.5, "pad": 0.35}
    ]
    _draw_right_price_labels(ax, labels_monthly, is_krw=is_krw)

    # [4대 실전 모듈형 오버레이]
    _draw_trendlines_and_channels(ax, df, dates, tf_type="monthly")
    _draw_fibonacci_retracements(ax, df, dates, tf="monthly", is_krw=is_krw)
    _draw_volume_profile(ax, df)
    # 월봉 캔들 가림 방지: 바닥 캔들 아래로 하단 패딩(12%), 상단 저항/손익비 뱃지 여백(14%) 동적 확보
    p_min = float(df["Low"].min())
    p_max = float(df["High"].max())
    p_diff = p_max - p_min if p_max > p_min else 10.0
    y_bottom = max(0.0, p_min - p_diff * 0.12)
    y_top = p_max + p_diff * 0.14
    ax.set_ylim(bottom=y_bottom, top=y_top)

    _draw_rr_plan_box(ax, analysis, dates, tf="monthly")

    # 동적 빈 공간 탐색 기반 도크 및 인디케이터 배치
    _draw_summary_card(ax, analysis, tf="monthly", df=df)
    _draw_top_right_extras(ax, analysis, tf="monthly", df=df)

    title_ticker = get_chart_title_label(ticker)

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    fig.autofmt_xdate(rotation=15, ha="right")

    ax.set_title(f"[{title_ticker}] 월봉 차트 — 초장기 거시 사이클 및 대세 판단 (5·20·60월 이평)",
                 fontsize=13.5, fontweight="bold", color="#0F172A", pad=12)
    ax.set_ylabel(f"가격 ({get_price_currency_label(ticker)})", fontsize=10, fontweight="bold", color="#334155")
    if is_krw:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'{x:,.0f}원'))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'${x:,.0f}' if x >= 100 else f'${x:,.2f}'))
    ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    _draw_header_legend(ax)
    _price_axis_scale(ax, df)

    plt.tight_layout()
    finalize_chart_layout(ax)
    _finalize_chart_furniture(ax)
    plt.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def render_weekly_chart(df: pd.DataFrame, analysis: dict[str, Any], out_path: str) -> str:
    """1. 주봉 차트: 장기 추세, 20/60/120주 이평선, 볼린저 밴드, 장기 지지/저항, 매물대 프로파일"""
    fig, ax = plt.subplots(figsize=(13, 7.6), dpi=220)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)

    dates = mdates.date2num(df.index)
    _draw_candles(ax, df, dates, width=3.8)

    # 20주(주황), 60주(노랑), 120주(하늘색)
    ax.plot(dates, df["MA20"], label="MA 20주 (중기 생명선 · 주황)", color="#FF9500", linewidth=1.8, zorder=5)
    if "MA60" in df:
        ax.plot(dates, df["MA60"], label="MA 60주 (장기 추세선 · 노랑)", color="#FFD60A", linewidth=1.6, zorder=5)
    if "MA120" in df:
        ax.plot(dates, df["MA120"], label="MA 120주 (대세 경기선 · 하늘색)", color="#00C7FF", linewidth=1.8, zorder=5)

    # 볼린저 밴드
    ax.plot(dates, df["BB_UPPER"], label="주봉 볼린저 상한 (+2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.plot(dates, df["BB_LOWER"], label="주봉 볼린저 하한 (-2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.fill_between(dates, df["BB_UPPER"], df["BB_LOWER"], color="#BAE6FD", alpha=0.14, label="볼린저 채널 영역", zorder=1)

    ticker = analysis["ticker"]
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
    def fmt_p(val):
        if is_krw:
            return f"{val:,.0f}원"
        if val >= 1000:
            return f"${val:,.0f}"
        return f"${val:,.2f}"

    # 장기 지지/저항 및 현재가 라벨 (충돌 방지 동적 정렬 렌더링)
    w_sup = analysis["weekly"]["support"]
    w_res = analysis["weekly"]["resistance"]
    last_close = analysis["curr_price"]

    ax.axhline(w_sup, color="#16A34A", linestyle="--", linewidth=1.2, alpha=0.85)
    ax.axhline(w_res, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.85)
    ax.axhline(last_close, color="#0F172A", linestyle=":", linewidth=1.0, alpha=0.65)

    labels_weekly = [
        {"price": w_sup, "text": f" 장기 지지: {fmt_p(w_sup)}", "text_color": "#16A34A", "bg_color": "#DCFCE7", "edge_color": "#16A34A", "fontsize": 9.0},
        {"price": w_res, "text": f" 장기 저항: {fmt_p(w_res)}", "text_color": "#DC2626", "bg_color": "#FEE2E2", "edge_color": "#DC2626", "fontsize": 9.0},
        {"price": last_close, "text": f" 현재가: {fmt_p(last_close)}", "text_color": "#FFFFFF",
         "bg_color": COLOR_UP if last_close >= float(df["Open"].iloc[-1]) else COLOR_DOWN, "edge_color": "none", "fontsize": 9.5, "pad": 0.35}
    ]
    _draw_right_price_labels(ax, labels_weekly, is_krw=is_krw)

    # [4대 실전 모듈형 오버레이]
    _draw_trendlines_and_channels(ax, df, dates, tf_type="weekly")
    _draw_fibonacci_retracements(ax, df, dates, tf="weekly", is_krw=is_krw)
    _draw_volume_profile(ax, df)
    _draw_rr_plan_box(ax, analysis, dates, tf="weekly")
    _draw_timeframe_focus_markers(ax, analysis, dates, tf="weekly")

    # 도크 및 여백 안전장치 (x=0.24, x=0.47, y=0.025)
    ax.margins(y=0.1)
    _draw_summary_card(ax, analysis, tf="weekly", df=df)
    _draw_top_right_extras(ax, analysis, tf="weekly", df=df)

    title_ticker = get_chart_title_label(ticker)

    _weekly_span_days = (df.index[-1] - df.index[0]).days if len(df) > 1 else 0
    if _weekly_span_days > 2200:
        _span_years = _weekly_span_days / 365.25
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.xaxis.set_major_locator(mdates.YearLocator(base=max(1, int(_span_years // 11))))
    else:
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=max(1, int(_weekly_span_days // 190) or 2)))
    fig.autofmt_xdate(rotation=15, ha="right")

    ax.set_title(f"[{title_ticker}] 1. 주봉 차트 — 큰 방향 및 장기 구조 판단 (20·60·120주 이평)",
                 fontsize=13.5, fontweight="bold", color="#0F172A", pad=12)
    ax.set_ylabel(f"가격 ({get_price_currency_label(ticker)})", fontsize=10, fontweight="bold", color="#334155")
    if is_krw:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'{x:,.0f}원'))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'${x:,.0f}' if x >= 100 else f'${x:,.2f}'))
    ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    _draw_header_legend(ax)
    _price_axis_scale(ax, df)

    plt.tight_layout()
    finalize_chart_layout(ax)
    _finalize_chart_furniture(ax)
    plt.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def render_daily_chart(df: pd.DataFrame, analysis: dict[str, Any], out_path: str) -> str:
    """2. 일봉 차트: 현재 메인 판단, 5/20/40/200 이평선, 볼린저 밴드, 핵심 지지/저항"""
    fig, ax = plt.subplots(figsize=(13, 7.6), dpi=220)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)

    dates = mdates.date2num(df.index)
    _draw_candles(ax, df, dates, width=0.65)

    # TradingView-style EMA 20/60/200 (the report decision contract).
    ax.plot(dates, df["MA5"], label="MA 5 (단기선 · 빨강)", color="#FF3B30", linewidth=1.4, zorder=5)
    ax.plot(dates, df["EMA20"], label="EMA 20 (생명선 · 주황)", color="#FF9500", linewidth=1.8, zorder=5)
    ax.plot(dates, df["EMA60"], label="EMA 60 (추세선 · 노랑)", color="#FFD60A", linewidth=1.5, zorder=5)
    ax.plot(dates, df["EMA200"], label="EMA 200 (경기선 · 하늘색)", color="#00C7FF", linewidth=1.8, zorder=5)

    # 볼린저 밴드
    ax.plot(dates, df["BB_UPPER"], label="볼린저 상한 (+2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.plot(dates, df["BB_LOWER"], label="볼린저 하한 (-2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.fill_between(dates, df["BB_UPPER"], df["BB_LOWER"], color="#BAE6FD", alpha=0.14, label="볼린저 채널 영역", zorder=1)

    ticker = analysis["ticker"]
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
    def fmt_p(val):
        if is_krw:
            return f"{val:,.0f}원"
        if val >= 1000:
            return f"${val:,.0f}"
        return f"${val:,.2f}"

    # --- 일봉 지지/저항 및 현재가 라벨 (충돌 방지 동적 정렬 렌더링) ---
    supports = analysis["daily"]["supports"]
    resistances = analysis["daily"]["resistances"]
    last_close = analysis["curr_price"]

    labels_daily = []
    for idx, s in enumerate(supports):
        ax.axhline(s, color="#16A34A", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_daily.append({"price": s, "text": f" 일봉 지지 {idx+1}차: {fmt_p(s)}", "text_color": "#16A34A", "bg_color": "#DCFCE7", "edge_color": "#16A34A", "fontsize": 9.0})
    
    for idx, r in enumerate(resistances):
        ax.axhline(r, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_daily.append({"price": r, "text": f" 일봉 저항 {idx+1}차: {fmt_p(r)}", "text_color": "#DC2626", "bg_color": "#FEE2E2", "edge_color": "#DC2626", "fontsize": 9.0})
    
    ax.axhline(last_close, color="#0F172A", linestyle=":", linewidth=1.0, alpha=0.65)
    labels_daily.append({
        "price": last_close, "text": f" 현재가: {fmt_p(last_close)}", "text_color": "#FFFFFF",
        "bg_color": COLOR_UP if last_close >= float(df["Open"].iloc[-1]) else COLOR_DOWN, "edge_color": "none", "fontsize": 9.5, "pad": 0.35
    })
    _draw_right_price_labels(ax, labels_daily, is_krw=is_krw)

    # [4대 실전 체감형 시각화 오버레이]
    # 1. 본질적 추세선 및 수렴 구간 작도 (일봉: 고점 저항선 + 저점 반등선 수렴 패턴)
    _draw_trendlines_and_channels(ax, df, dates, tf_type="daily", structure=analysis["daily"].get("structure"))
    # 2. 피보나치 되돌림 자동 작도 (일봉 1년 중기 스윙)
    _draw_fibonacci_retracements(ax, df, dates, tf="daily", is_krw=is_krw)
    # 3. 거래량 매물대 프로파일 및 POC 작도
    _draw_volume_profile(ax, df)
    # 4. 실전 매수/목표가/손절선 박스 및 R:R 손익비 오버레이
    _draw_rr_plan_box(ax, analysis, dates, tf="daily")
    _draw_timeframe_focus_markers(ax, analysis, dates, tf="daily")
    # 5. 차트 4시 방향 Hermes 종합 진단 요약 카드 (중좌 x=0.24, 중우 x=0.47, y=0.025)
    ax.margins(y=0.1)
    _draw_summary_card(ax, analysis, tf="daily", df=df)
    _draw_top_right_extras(ax, analysis, tf="daily", df=df)

    title_ticker = get_chart_title_label(ticker)

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate(rotation=15, ha="right")

    ax.set_title(f"[{title_ticker}] 2. 일봉 차트 — 현재 메인 판단 (EMA 20·60·200 · 볼린저밴드 · 핵심 지지저항)",
                 fontsize=13.5, fontweight="bold", color="#0F172A", pad=12)
    ax.set_ylabel(f"가격 ({get_price_currency_label(ticker)})", fontsize=10, fontweight="bold", color="#334155")
    if is_krw:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'{x:,.0f}원'))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'${x:,.0f}' if x >= 100 else f'${x:,.2f}'))
    ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    _draw_header_legend(ax)
    _price_axis_scale(ax, df)

    plt.tight_layout()
    finalize_chart_layout(ax)
    _finalize_chart_furniture(ax)
    plt.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def render_4h_chart(df: pd.DataFrame, analysis: dict[str, Any], out_path: str) -> str:
    """3. 4시간봉 차트: 실제 진입/손절/단기 대응, 20/60 이평, 볼밴, 단기 지지/저항, 매물대 프로파일"""
    fig, ax = plt.subplots(figsize=(13, 7.6), dpi=220)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)

    dates = mdates.date2num(df.index)
    _draw_candles(ax, df, dates, width=0.12)

    # The executable 4H view shares the EMA contract used by the decision.
    ax.plot(dates, df["EMA20"], label="4H EMA 20 (단기 기준선 · 주황)", color="#FF9500", linewidth=1.8, zorder=5)
    if "EMA60" in df:
        ax.plot(dates, df["EMA60"], label="4H EMA 60 (단기 추세선 · 노랑)", color="#FFD60A", linewidth=1.6, zorder=5)

    # 볼린저 밴드
    ax.plot(dates, df["BB_UPPER"], label="4H 볼린저 상한 (+2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.plot(dates, df["BB_LOWER"], label="4H 볼린저 하한 (-2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.fill_between(dates, df["BB_UPPER"], df["BB_LOWER"], color="#BAE6FD", alpha=0.14, label="4H 볼린저 채널 영역", zorder=1)

    ticker = analysis["ticker"]
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
    def fmt_p(val):
        if is_krw:
            return f"{val:,.0f}원"
        if val >= 1000:
            return f"${val:,.0f}"
        return f"${val:,.2f}"

    # 단기 지지/저항 및 현재가 라벨 (충돌 방지 동적 정렬 렌더링)
    supports = analysis["4h"]["supports"]
    resistances = analysis["4h"]["resistances"]
    last_close = analysis["curr_price"]

    labels_4h = []
    for idx, s in enumerate(supports):
        ax.axhline(s, color="#16A34A", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_4h.append({"price": s, "text": f" 4H 지지 {idx+1}차: {fmt_p(s)}", "text_color": "#16A34A", "bg_color": "#DCFCE7", "edge_color": "#16A34A", "fontsize": 9.0})

    for idx, r in enumerate(resistances):
        ax.axhline(r, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_4h.append({"price": r, "text": f" 4H 저항 {idx+1}차: {fmt_p(r)}", "text_color": "#DC2626", "bg_color": "#FEE2E2", "edge_color": "#DC2626", "fontsize": 9.0})

    ax.axhline(last_close, color="#0F172A", linestyle=":", linewidth=1.0, alpha=0.65)
    labels_4h.append({
        "price": last_close, "text": f" 현재가: {fmt_p(last_close)}", "text_color": "#FFFFFF",
        "bg_color": COLOR_UP if last_close >= float(df["Open"].iloc[-1]) else COLOR_DOWN, "edge_color": "none", "fontsize": 9.5, "pad": 0.35
    })
    _draw_right_price_labels(ax, labels_4h, is_krw=is_krw)

    # [4대 실전 모듈형 오버레이]
    _draw_trendlines_and_channels(ax, df, dates, tf_type="4h", structure=analysis["4h"].get("structure"))
    _draw_fibonacci_retracements(ax, df, dates, tf="4h", is_krw=is_krw)
    _draw_volume_profile(ax, df)
    _draw_rr_plan_box(ax, analysis, dates, tf="4h")
    _draw_timeframe_focus_markers(ax, analysis, dates, tf="4h")

    # 도크 및 여백 안전장치 (x=0.24, x=0.47, y=0.025)
    ax.margins(y=0.1)
    _draw_summary_card(ax, analysis, tf="4h", df=df)
    _draw_top_right_extras(ax, analysis, tf="4h", df=df)

    title_ticker = get_chart_title_label(ticker)

    ax.xaxis.set_major_formatter(mticker.FuncFormatter(_short_intraday_tick))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate(rotation=15, ha="right")

    ax.set_title(f"[{title_ticker}] 3. 4시간봉 차트 — 실전 진입 타점 및 단기 대응 (20·60이평 · 볼린저밴드)",
                 fontsize=13.5, fontweight="bold", color="#0F172A", pad=12)
    ax.set_ylabel(f"가격 ({get_price_currency_label(ticker)})", fontsize=10, fontweight="bold", color="#334155")
    if is_krw:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'{x:,.0f}원'))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'${x:,.0f}' if x >= 100 else f'${x:,.2f}'))
    ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    _draw_header_legend(ax)
    _price_axis_scale(ax, df)

    plt.tight_layout()
    finalize_chart_layout(ax)
    _finalize_chart_furniture(ax)
    plt.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def render_weekly_detail_chart(df: pd.DataFrame, analysis: dict[str, Any], out_path: str) -> str:
    """1-1. 주봉 상세 차트: 최근 1~2년(최근 52~60주) 줌인 정밀 스윙 파동, 20/60/120주선, 매물대 POC, 피보나치"""
    fig, ax = plt.subplots(figsize=(13, 7.6), dpi=220)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)

    dates = mdates.date2num(df.index)
    _draw_candles(ax, df, dates, width=5.5)

    # 20주(주황), 60주(노랑), 120주(하늘색)
    ax.plot(dates, df["MA20"], label="MA 20주 (중기 생명선 · 주황)", color="#FF9500", linewidth=1.8, zorder=5)
    if "MA60" in df:
        ax.plot(dates, df["MA60"], label="MA 60주 (장기 추세선 · 노랑)", color="#FFD60A", linewidth=1.6, zorder=5)
    if "MA120" in df:
        ax.plot(dates, df["MA120"], label="MA 120주 (대세 경기선 · 하늘색)", color="#00C7FF", linewidth=1.8, zorder=5)

    # 볼린저 밴드
    ax.plot(dates, df["BB_UPPER"], label="주봉 볼린저 상한 (+2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.plot(dates, df["BB_LOWER"], label="주봉 볼린저 하한 (-2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.fill_between(dates, df["BB_UPPER"], df["BB_LOWER"], color="#BAE6FD", alpha=0.14, label="볼린저 채널 영역", zorder=1)

    ticker = analysis["ticker"]
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
    def fmt_p(val):
        if is_krw:
            return f"{val:,.0f}원"
        if val >= 1000:
            return f"${val:,.0f}"
        return f"${val:,.2f}"

    # 장기 지지/저항 및 현재가 라벨 (충돌 방지 동적 정렬 렌더링)
    w_sup = analysis["weekly"]["support"]
    w_res = analysis["weekly"]["resistance"]
    last_close = analysis["curr_price"]

    ax.axhline(w_sup, color="#16A34A", linestyle="--", linewidth=1.2, alpha=0.85)
    ax.axhline(w_res, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.85)
    ax.axhline(last_close, color="#0F172A", linestyle=":", linewidth=1.0, alpha=0.65)

    labels_weekly_detail = [
        {"price": w_sup, "text": f" 장기 지지: {fmt_p(w_sup)}", "text_color": "#16A34A", "bg_color": "#DCFCE7", "edge_color": "#16A34A", "fontsize": 9.0},
        {"price": w_res, "text": f" 장기 저항: {fmt_p(w_res)}", "text_color": "#DC2626", "bg_color": "#FEE2E2", "edge_color": "#DC2626", "fontsize": 9.0},
        {"price": last_close, "text": f" 현재가: {fmt_p(last_close)}", "text_color": "#FFFFFF",
         "bg_color": COLOR_UP if last_close >= float(df["Open"].iloc[-1]) else COLOR_DOWN, "edge_color": "none", "fontsize": 9.5, "pad": 0.35}
    ]
    _draw_right_price_labels(ax, labels_weekly_detail, is_krw=is_krw)

    # [4대 실전 모듈형 오버레이]
    _draw_trendlines_and_channels(ax, df, dates, tf_type="weekly")
    _draw_fibonacci_retracements(ax, df, dates, tf="weekly", is_krw=is_krw)
    _draw_volume_profile(ax, df)
    _draw_rr_plan_box(ax, analysis, dates, tf="weekly_detail")

    # 도크 및 여백 안전장치 (x=0.24, x=0.47, y=0.025)
    ax.margins(y=0.1)
    _draw_summary_card(ax, analysis, tf="weekly_detail", df=df)
    _draw_top_right_extras(ax, analysis, tf="weekly_detail", df=df)

    title_ticker = get_chart_title_label(ticker)

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    fig.autofmt_xdate(rotation=15, ha="right")

    ax.set_title(f"[{title_ticker}] 1-1. 주봉 상세 차트 — 최근 1~2년 정밀 스윙 파동 및 매물대",
                 fontsize=13.5, fontweight="bold", color="#0F172A", pad=12)
    ax.set_ylabel(f"가격 ({get_price_currency_label(ticker)})", fontsize=10, fontweight="bold", color="#334155")
    if is_krw:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'{x:,.0f}원'))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'${x:,.0f}' if x >= 100 else f'${x:,.2f}'))
    ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    _draw_header_legend(ax)
    _price_axis_scale(ax, df)

    plt.tight_layout()
    finalize_chart_layout(ax)
    _finalize_chart_furniture(ax)
    plt.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def render_daily_detail_chart(df: pd.DataFrame, analysis: dict[str, Any], out_path: str) -> str:
    """2-1. 일봉 상세 차트: 최근 2~3개월(최근 50~60봉) 줌인 단기 변곡 수렴 및 정밀 타점"""
    fig, ax = plt.subplots(figsize=(13, 7.6), dpi=220)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)

    dates = mdates.date2num(df.index)
    _draw_candles(ax, df, dates, width=0.75)

    # The detail chart uses the same EMA contract as the main daily chart.
    ax.plot(dates, df["MA5"], label="MA 5 (단기 공격선 · 빨강)", color="#FF3B30", linewidth=1.5, zorder=5)
    ax.plot(dates, df["EMA20"], label="EMA 20 (생명선 · 주황)", color="#FF9500", linewidth=1.8, zorder=5)
    ax.plot(dates, df["EMA60"], label="EMA 60 (세력선 · 노랑)", color="#FFD60A", linewidth=1.5, zorder=5)
    if "EMA200" in df:
        ax.plot(dates, df["EMA200"], label="EMA 200 (대세 경기선 · 하늘색)", color="#00C7FF", linewidth=1.8, zorder=5)

    # 볼린저 밴드
    ax.plot(dates, df["BB_UPPER"], label="볼린저 상한 (+2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.plot(dates, df["BB_LOWER"], label="볼린저 하한 (-2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.fill_between(dates, df["BB_UPPER"], df["BB_LOWER"], color="#BAE6FD", alpha=0.14, label="볼린저 채널 영역", zorder=1)

    ticker = analysis["ticker"]
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
    def fmt_p(val):
        if is_krw:
            return f"{val:,.0f}원"
        if val >= 1000:
            return f"${val:,.0f}"
        return f"${val:,.2f}"

    # 일봉 지지/저항 및 현재가 라벨 (충돌 방지 동적 정렬 렌더링)
    supports = analysis["daily"]["supports"]
    resistances = analysis["daily"]["resistances"]
    last_close = analysis["curr_price"]

    labels_daily_detail = []
    for idx, s in enumerate(supports):
        ax.axhline(s, color="#16A34A", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_daily_detail.append({"price": s, "text": f" 일봉 지지 {idx+1}차: {fmt_p(s)}", "text_color": "#16A34A", "bg_color": "#DCFCE7", "edge_color": "#16A34A", "fontsize": 9.0})
    
    for idx, r in enumerate(resistances):
        ax.axhline(r, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_daily_detail.append({"price": r, "text": f" 일봉 저항 {idx+1}차: {fmt_p(r)}", "text_color": "#DC2626", "bg_color": "#FEE2E2", "edge_color": "#DC2626", "fontsize": 9.0})

    ax.axhline(last_close, color="#0F172A", linestyle=":", linewidth=1.0, alpha=0.65)
    labels_daily_detail.append({
        "price": last_close, "text": f" 현재가: {fmt_p(last_close)}", "text_color": "#FFFFFF",
        "bg_color": COLOR_UP if last_close >= float(df["Open"].iloc[-1]) else COLOR_DOWN, "edge_color": "none", "fontsize": 9.5, "pad": 0.35
    })
    _draw_right_price_labels(ax, labels_daily_detail, is_krw=is_krw)

    # [4대 실전 모듈형 오버레이]
    _draw_trendlines_and_channels(ax, df, dates, tf_type="daily", structure=analysis["daily"].get("structure"))
    _draw_fibonacci_retracements(ax, df, dates, tf="daily", is_krw=is_krw)
    _draw_volume_profile(ax, df)
    _draw_rr_plan_box(ax, analysis, dates, tf="daily_detail")

    # 도크 및 여백 안전장치 (x=0.24, x=0.47, y=0.025)
    ax.margins(y=0.1)
    _draw_summary_card(ax, analysis, tf="daily_detail", df=df)
    _draw_top_right_extras(ax, analysis, tf="daily_detail", df=df)

    title_ticker = get_chart_title_label(ticker)

    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(interval=2))
    fig.autofmt_xdate(rotation=15, ha="right")

    ax.set_title(f"[{title_ticker}] 2-1. 일봉 상세 차트 — 최근 2~3개월 단기 변곡 수렴 및 정밀 타점",
                 fontsize=13.5, fontweight="bold", color="#0F172A", pad=12)
    ax.set_ylabel(f"가격 ({get_price_currency_label(ticker)})", fontsize=10, fontweight="bold", color="#334155")
    if is_krw:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'{x:,.0f}원'))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'${x:,.0f}' if x >= 100 else f'${x:,.2f}'))
    ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    _draw_header_legend(ax)
    _price_axis_scale(ax, df)

    plt.tight_layout()
    finalize_chart_layout(ax)
    _finalize_chart_furniture(ax)
    plt.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def render_1h_chart(df: pd.DataFrame, analysis: dict[str, Any], out_path: str) -> str:
    """4. 1시간봉 차트: 데이트레이딩/마이크로 정밀 트리거 타점, 20/60선, 볼밴, 초단기 지지/저항, 매물대 프로파일"""
    fig, ax = plt.subplots(figsize=(13, 7.6), dpi=220)
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)

    dates = mdates.date2num(df.index)
    _draw_candles(ax, df, dates, width=0.035)

    # 1H 20이평(주황), 60이평(노랑)
    ax.plot(dates, df["MA20"], label="1H MA 20 (단기 기준선 · 주황)", color="#FF9500", linewidth=1.8, zorder=5)
    if "MA60" in df:
        ax.plot(dates, df["MA60"], label="1H MA 60 (단기 추세선 · 노랑)", color="#FFD60A", linewidth=1.6, zorder=5)

    # 볼린저 밴드
    ax.plot(dates, df["BB_UPPER"], label="1H 볼린저 상한 (+2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.plot(dates, df["BB_LOWER"], label="1H 볼린저 하한 (-2σ)", color="#0284C7", linestyle=":", linewidth=1.0, zorder=2)
    ax.fill_between(dates, df["BB_UPPER"], df["BB_LOWER"], color="#BAE6FD", alpha=0.14, label="1H 볼린저 채널 영역", zorder=1)

    ticker = analysis["ticker"]
    is_krw = ticker.endswith(".KS") or ticker.endswith(".KQ")
    def fmt_p(val):
        if is_krw:
            return f"{val:,.0f}원"
        if val >= 1000:
            return f"${val:,.0f}"
        return f"${val:,.2f}"

    # 1H 지지/저항 및 현재가 라벨 (충돌 방지 동적 정렬 렌더링)
    supports = analysis.get("1h", {}).get("supports", analysis["4h"]["supports"])
    resistances = analysis.get("1h", {}).get("resistances", analysis["4h"]["resistances"])
    last_close = analysis["curr_price"]

    labels_1h = []
    for idx, s in enumerate(supports):
        ax.axhline(s, color="#16A34A", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_1h.append({"price": s, "text": f" 1H 지지 {idx+1}차: {fmt_p(s)}", "text_color": "#16A34A", "bg_color": "#DCFCE7", "edge_color": "#16A34A", "fontsize": 9.0})

    for idx, r in enumerate(resistances):
        ax.axhline(r, color="#DC2626", linestyle="--", linewidth=1.2, alpha=0.85)
        labels_1h.append({"price": r, "text": f" 1H 저항 {idx+1}차: {fmt_p(r)}", "text_color": "#DC2626", "bg_color": "#FEE2E2", "edge_color": "#DC2626", "fontsize": 9.0})

    ax.axhline(last_close, color="#0F172A", linestyle=":", linewidth=1.0, alpha=0.65)
    labels_1h.append({
        "price": last_close, "text": f" 현재가: {fmt_p(last_close)}", "text_color": "#FFFFFF",
        "bg_color": COLOR_UP if last_close >= float(df["Open"].iloc[-1]) else COLOR_DOWN, "edge_color": "none", "fontsize": 9.5, "pad": 0.35
    })
    _draw_right_price_labels(ax, labels_1h, is_krw=is_krw)

    # [4대 실전 모듈형 오버레이]
    _draw_trendlines_and_channels(ax, df, dates, tf_type="1h")
    _draw_fibonacci_retracements(ax, df, dates, tf="1h", is_krw=is_krw)
    _draw_volume_profile(ax, df)
    _draw_rr_plan_box(ax, analysis, dates, tf="1h")

    # 도크 및 여백 안전장치 (x=0.24, x=0.47, y=0.025)
    ax.margins(y=0.1)
    _draw_summary_card(ax, analysis, tf="1h", df=df)
    _draw_top_right_extras(ax, analysis, tf="1h", df=df)

    title_ticker = get_chart_title_label(ticker)

    ax.xaxis.set_major_formatter(mticker.FuncFormatter(_short_intraday_tick))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate(rotation=15, ha="right")

    ax.set_title(f"[{title_ticker}] 4. 1시간봉 차트 — 데이트레이딩/초단기 정밀 타점 트리거 (20·60선 · 볼밴)",
                 fontsize=13.5, fontweight="bold", color="#0F172A", pad=12)
    ax.set_ylabel(f"가격 ({get_price_currency_label(ticker)})", fontsize=10, fontweight="bold", color="#334155")
    if is_krw:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'{x:,.0f}원'))
    else:
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, p: f'${x:,.0f}' if x >= 100 else f'${x:,.2f}'))
    ax.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    _draw_header_legend(ax)
    _price_axis_scale(ax, df)

    plt.tight_layout()
    finalize_chart_layout(ax)
    _finalize_chart_furniture(ax)
    plt.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path
