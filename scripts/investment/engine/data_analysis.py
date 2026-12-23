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


from scripts.investment.engine.common import *

def fetch_multi_tf_data(ticker: str) -> dict[str, pd.DataFrame]:
    """주봉(1w), 일봉(1d), 4시간봉(4h)을 표준화하여 수집하고 필수 지표를 산출한다."""
    ticker_clean = resolve_ticker(ticker.strip())

    # 1. 일봉 (Daily: 최대 가용치 -> 이평선 200일선 워밍업까지 확보)
    # Pin provider options instead of inheriting changing library defaults.
    yf_options = {"auto_adjust": True, "back_adjust": False, "prepost": False, "repair": False}
    df_d_raw = yf.download(ticker_clean, period="max", interval="1d", progress=False, **yf_options)
    if df_d_raw.empty:
        raise ValueError(f"데이터를 가져올 수 없습니다: {ticker_clean}")
    if isinstance(df_d_raw.columns, pd.MultiIndex):
        df_d_raw.columns = [col[0].capitalize() for col in df_d_raw.columns]
    else:
        df_d_raw.columns = [col.capitalize() for col in df_d_raw.columns]
    df_d_raw = df_d_raw.sort_index()
    df_d_raw = df_d_raw.dropna(subset=["Open", "High", "Low", "Close"])

    # 일봉 지표: 5, 20, 40, 200 이평 (빨 주 노 하늘)
    df_d_raw["MA5"] = df_d_raw["Close"].rolling(5).mean()
    df_d_raw["MA20"] = df_d_raw["Close"].rolling(20).mean()
    df_d_raw["MA40"] = df_d_raw["Close"].rolling(40).mean()
    df_d_raw["MA200"] = df_d_raw["Close"].rolling(200).mean()
    first_valid_200 = df_d_raw["MA200"].first_valid_index()
    if first_valid_200 is not None and first_valid_200 != df_d_raw.index[0]:
        df_d_raw.loc[:first_valid_200, "MA200"] = df_d_raw.loc[first_valid_200, "MA200"]

    # Indicator settings are deliberately centralized so the chart, report
    # and regression fixtures use the same TradingView-style definitions.
    df_d_raw = _add_tradingview_indicators(df_d_raw)
    df_d_raw["VOL_MA20"] = df_d_raw["Volume"].rolling(20).mean()

    # 일봉 MACD
    ema12 = _tradingview_ema(df_d_raw["Close"], 12)
    ema26 = _tradingview_ema(df_d_raw["Close"], 26)
    df_d_raw["MACD"] = ema12 - ema26
    df_d_raw["MACD_SIGNAL"] = _tradingview_ema(df_d_raw["MACD"], 9)
    df_d_raw["MACD_HIST"] = df_d_raw["MACD"] - df_d_raw["MACD_SIGNAL"]

    df_d_raw["ATR_PCT_MA20"] = df_d_raw["ATR_PCT"].rolling(20).mean()

    df_daily = _display_slice(df_d_raw, "daily")

    # 2. 주봉 (Weekly: 상장 이후 전체 -> 20주, 60주, 120주 이평선 확보)
    df_w_raw = yf.download(ticker_clean, period="max", interval="1wk", progress=False, **yf_options)
    if df_w_raw.empty:
        # 일봉 리샘플링 대체
        df_w_raw = df_d_raw.resample("W").agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
        }).dropna()
    else:
        if isinstance(df_w_raw.columns, pd.MultiIndex):
            df_w_raw.columns = [col[0].capitalize() for col in df_w_raw.columns]
        else:
            df_w_raw.columns = [col.capitalize() for col in df_w_raw.columns]
        df_w_raw = df_w_raw.sort_index()
        df_w_raw = df_w_raw.dropna(subset=["Open", "High", "Low", "Close"])

    # 결측치/이상치 정제 (간혹 API 주봉 마지막봉 Low가 0으로 오는 현상 방지)
    if "Low" in df_w_raw.columns:
        df_w_raw.loc[df_w_raw["Low"] <= 0, "Low"] = df_w_raw.loc[df_w_raw["Low"] <= 0, "Close"] * 0.98
    if "Open" in df_w_raw.columns:
        df_w_raw.loc[df_w_raw["Open"] <= 0, "Open"] = df_w_raw.loc[df_w_raw["Open"] <= 0, "Close"]

    # 주봉 지표: 20주(주황), 60주(노랑), 120주(하늘색)
    df_w_raw["MA20"] = df_w_raw["Close"].rolling(20).mean()
    df_w_raw["MA60"] = df_w_raw["Close"].rolling(60).mean()
    df_w_raw["MA120"] = df_w_raw["Close"].rolling(120).mean()
    first_valid_120 = df_w_raw["MA120"].first_valid_index()
    if first_valid_120 is not None and first_valid_120 != df_w_raw.index[0]:
        df_w_raw.loc[:first_valid_120, "MA120"] = df_w_raw.loc[first_valid_120, "MA120"]

    df_w_raw = _add_tradingview_indicators(df_w_raw)
    # 다운로드한 주봉을 자르지 않고 그대로 그린다(차트가 중간에서 끊기지 않게).
    df_weekly = _display_slice(df_w_raw, "weekly")

    # 3. 4시간봉 (4-Hour: 60분봉 최대 가용치 다운로드 후 4h 리샘플링)
    df_1h_raw = fetch_ohlcv(ticker_clean, timeframe="4h", days=400)
    if df_1h_raw is not None and not df_1h_raw.empty:
        # capital names
        df_1h_raw.columns = [c.capitalize() for c in df_1h_raw.columns]
        df_4h_raw = df_1h_raw.resample("4h").agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
        }).dropna()
    else:
        # 폴백: 일봉 기반 시뮬레이션
        df_4h_raw = df_daily.copy()

    # 4시간봉 지표: 20이평(주황), 60이평(노랑), 볼린저 밴드
    df_4h_raw["MA20"] = df_4h_raw["Close"].rolling(20).mean()
    df_4h_raw["MA60"] = df_4h_raw["Close"].rolling(60).mean()
    df_4h_raw = _add_tradingview_indicators(df_4h_raw)
    df_4h = _display_slice(df_4h_raw, "4h")

    # 4. 월봉 (Monthly: 상장 이후 전체 -> 5, 20, 60개월 이평선 확보)
    df_m_raw = yf.download(ticker_clean, period="max", interval="1mo", progress=False, **yf_options)
    if df_m_raw.empty or len(df_m_raw) < 10:
        df_m_raw = df_d_raw.resample("ME").agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
        }).dropna()
    else:
        if isinstance(df_m_raw.columns, pd.MultiIndex):
            df_m_raw.columns = [col[0].capitalize() for col in df_m_raw.columns]
        else:
            df_m_raw.columns = [col.capitalize() for col in df_m_raw.columns]
        df_m_raw = df_m_raw.sort_index()
        df_m_raw = df_m_raw.dropna(subset=["Open", "High", "Low", "Close"])

    if "Low" in df_m_raw.columns:
        df_m_raw.loc[df_m_raw["Low"] <= 0, "Low"] = df_m_raw.loc[df_m_raw["Low"] <= 0, "Close"] * 0.98
    if "Open" in df_m_raw.columns:
        df_m_raw.loc[df_m_raw["Open"] <= 0, "Open"] = df_m_raw.loc[df_m_raw["Open"] <= 0, "Close"]

    df_m_raw["MA5"] = df_m_raw["Close"].rolling(5).mean()
    df_m_raw["MA20"] = df_m_raw["Close"].rolling(20).mean()
    df_m_raw["MA60"] = df_m_raw["Close"].rolling(60).mean()
    # 워밍업 구간을 평평한 선으로 메우지 않는다(전 구간 차트에서 60개월 이전 값이
    # 실제 값처럼 보이던 문제). 값이 없는 구간은 선을 그리지 않는다.

    df_m_raw = _add_tradingview_indicators(df_m_raw)
    df_monthly = _display_slice(df_m_raw, "monthly")

    # 5. 1시간봉 (1-Hour: 60분봉 최대 가용치, 1H 20·60선, 볼밴)
    if df_1h_raw is not None and not df_1h_raw.empty:
        df_1h_proc = df_1h_raw.copy()
        df_1h_proc["MA20"] = df_1h_proc["Close"].rolling(20).mean()
        df_1h_proc["MA60"] = df_1h_proc["Close"].rolling(60).mean()
        df_1h_proc = _add_tradingview_indicators(df_1h_proc)
        df_1h = _display_slice(df_1h_proc, "1h")
    else:
        df_1h = df_4h.iloc[-min(len(df_4h), 40):].copy()

    # 6. 주봉 상세 (Weekly Detail: 최근 1년 2개월(최근 60주) 정밀 스윙 줌인)
    df_weekly_detail = df_w_raw.iloc[-min(len(df_w_raw), 60):].copy()

    # 7. 일봉 상세 (Daily Detail: 최근 2~3개월(최근 55거래일) 단기 수렴/타점 정밀 줌인)
    df_daily_detail = df_d_raw.iloc[-min(len(df_d_raw), 55):].copy()

    frames = {
        "monthly": df_monthly,
        "weekly": df_weekly,
        "weekly_detail": df_weekly_detail,
        "daily": df_daily,
        "daily_detail": df_daily_detail,
        "4h": df_4h,
        "1h": df_1h,
    }
    for timeframe, frame in frames.items():
        intraday = timeframe in {"4h", "1h"}
        frame.attrs["market_data_contract"] = {
            "provider": "analysis.technical.data_fetcher" if intraday else "yfinance",
            "ticker": ticker_clean,
            "timeframe": timeframe,
            "auto_adjust": "provider-defined" if intraday else True,
            "back_adjust": False if not intraday else None,
            "prepost": False if not intraday else None,
            "bar_count": len(frame),
            "last_bar_at": pd.Timestamp(frame.index[-1]).isoformat() if not frame.empty else None,
        }
    return frames


def fetch_and_evaluate_news(ticker: str) -> list[dict[str, Any]]:
    """최신 뉴스를 수집하고 영향도(호재/악재/중립, 기간, 선반영 여부, 전략 의미) 평가"""
    try:
        t = yf.Ticker(ticker)
        raw_news = t.news or []
        items = []
        seen = set()
        for n in raw_news:
            content = n.get("content", {}) if isinstance(n.get("content"), dict) else n
            title = content.get("title") or n.get("title")
            summary = content.get("summary") or content.get("description") or n.get("summary", "")
            summary = str(summary or "").strip()
            pub_date = content.get("pubDate") or n.get("providerPublishTime", "")
            if not title:
                continue
            dedup_key = hashlib.sha1(f"{title}|{str(pub_date)[:10]}".lower().encode()).hexdigest()
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            title_lower = (str(title) + " " + str(summary)).lower()
            bullish_keywords = ["growth", "surge", "beat", "upgrade", "record", "profit", "ai chip", "shortage", "demand", "partnership", "expansion", "bullish", "higher", "성장", "급증", "상회", "호실적", "흑자", "수요", "파트너십", "확대", "개선", "상향"]
            bearish_keywords = ["drop", "fall", "downgrade", "probe", "investigation", "loss", "tariff", "risk", "cut", "weak", "hike", "inflation", "decline", "selloff", "하락", "급락", "하회", "적자", "조사", "관세", "위험", "감축", "약세", "인플레이션", "감소", "매도"]

            bull_score = sum(1 for w in bullish_keywords if w in title_lower)
            bear_score = sum(1 for w in bearish_keywords if w in title_lower)

            if bull_score > bear_score:
                impact = "호재 (Bullish)"
                impact_color = "#16a34a"
                horizon = "단기 영향 가능성 · 지속성 확인 필요"
                priced_in = "선반영 여부 확인 필요"
                meaning = "실적 기대감 및 제품 수요 견인력 재확인, 조정 시 저가 매수세 유입 근거로 작용"
            elif bear_score > bull_score:
                impact = "악재 / 경계 (Bearish)"
                impact_color = "#dc2626"
                horizon = "단기 조정 가능성 · 지속성 확인 필요"
                priced_in = "선반영 여부 확인 필요"
                meaning = "단기 차익 실현 빌미 및 변동성 확대 요인으로 작용, 주요 지지선 방어 확인 필수"
            else:
                impact = "중립 (Neutral)"
                impact_color = "#64748b"
                horizon = "중장기 영향 여부 관찰"
                priced_in = "선반영 여부 확인 필요"
                meaning = "시장 매크로 흐름과 연동되며 개별 주가에 미치는 독립적 영향은 제한적"

            evidence_strength = abs(bull_score - bear_score)
            confidence = "높음" if evidence_strength >= 3 else "중간" if evidence_strength >= 1 else "낮음"
            source = content.get("provider", {}).get("displayName") if isinstance(content.get("provider"), dict) else content.get("publisher")
            source_url = content.get("canonicalUrl", {}).get("url") if isinstance(content.get("canonicalUrl"), dict) else content.get("clickThroughUrl", {}).get("url") if isinstance(content.get("clickThroughUrl"), dict) else n.get("link")
            source_name = str(source or "").lower()
            source_quality = "높음" if any(x in source_name for x in ("reuters", "bloomberg", "sec", "official", "공시")) else "중간" if source else "낮음"

            items.append({
                "title": title,
                "summary": summary,
                "date": str(pub_date)[:10],
                "impact": impact,
                "impact_color": impact_color,
                "horizon": horizon,
                "priced_in": priced_in,
                "meaning": meaning,
                "confidence_ko": confidence,
                "evidence_strength": evidence_strength,
                "source": source or "출처 미상",
                "source_url": source_url or "",
                "evidence_ko": summary or str(title),
                "article_detail_ko": (
                    f"제목: {title}\n내용: {summary}"
                    if summary else f"제목: {title}\n제공된 본문·요약 없음"
                ),
                "dedup_key": dedup_key,
                "source_quality_ko": source_quality,
            })
            if len(items) >= 4:
                break
        return items
    except Exception as e:
        print(f"뉴스 수집 경고: {e}")
        return []


def enrich_news_interpretation(news_items: list[dict[str, Any]], analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """기술 신호와 뉴스의 관계를 한글로 설명한다.

    외부 사실을 새로 만들지 않고, 수집된 제목·요약과 기술 분석 결과만으로
    본질·인과 후보·실전 대응을 구분해 작성한다.
    """
    daily = analysis.get("daily", {})
    trend = str(daily.get("trend", "중립"))
    macd_hist = float(daily.get("macd_hist", 0) or 0)
    vol_ratio = float(daily.get("vol_ratio", 0) or 0)
    curr_price = float(analysis.get("curr_price", 0) or 0)
    return_1d = float(daily.get("return_1d_percent", 0) or 0)
    return_5d = float(daily.get("return_5d_percent", 0) or 0)
    return_20d = float(daily.get("return_20d_percent", 0) or 0)
    for item in news_items:
        impact = item.get("impact", "중립")
        title = f"{item.get('title', '')} {item.get('summary', '')}".lower()
        if any(word in title for word in ("earnings", "revenue", "profit", "실적", "매출", "순이익")):
            theme = "실적·수익성"
            essence = "시장 기대와 실제 이익 창출력이 맞는지 확인하는 뉴스입니다."
        elif any(word in title for word in ("rate", "fed", "fomc", "inflation", "금리", "연준", "물가")):
            theme = "금리·거시환경"
            essence = "개별 종목보다 할인율과 위험선호에 영향을 주는 뉴스입니다."
        elif any(word in title for word in ("probe", "investigation", "tariff", "regulation", "규제", "관세", "조사")):
            theme = "규제·정책위험"
            essence = "사업 자체보다 정책과 규제 변화가 매출·비용·접근 가능한 시장을 바꿀 수 있는 뉴스입니다."
        elif any(word in title for word in ("chip", "gpu", "ai", "product", "출시", "제품", "반도체")):
            theme = "제품·산업수요"
            essence = "제품 경쟁력과 관련 산업 수요가 실제 매출로 이어지는지 보는 뉴스입니다."
        else:
            theme = "개별 재료"
            essence = "단기 심리를 움직일 수 있지만 가격 지속성은 기술 확인이 필요합니다."

        is_bullish = impact.startswith("호재")
        direction = "상방" if is_bullish else "하방" if impact.startswith("악재") else "중립"
        trend_lower = trend.lower()
        trend_bullish = any(word in trend_lower for word in ("상승", "강세", "bull", "up"))
        trend_bearish = any(word in trend_lower for word in ("하락", "약세", "bear", "down"))
        technical_bullish = trend_bullish and macd_hist >= 0
        technical_bearish = trend_bearish and macd_hist <= 0
        technical_mixed = not (technical_bullish or technical_bearish)
        volume_confirmed = vol_ratio >= 1.0
        if direction == "상방":
            causal = f"{theme} 개선 → 기대 변화 → 매수 수요 유입 가능성"
        elif direction == "하방":
            causal = f"{theme} 악화 → 기대 하향 → 매도·변동성 확대 가능성"
        else:
            causal = "재료 확인 → 시장 해석 대기 → 가격 반응 확인 필요"
        technical = (
            f"기술 추세는 {trend}, MACD 히스토그램은 {macd_hist:+.2f}, "
            f"거래량은 20일 평균 대비 {vol_ratio:.2f}배입니다."
        )
        if direction == "중립":
            alignment = "중립 뉴스 · 가격 방향성 부족"
            action = "뉴스만으로 방향을 정하지 말고 기술적 지지·저항과 거래량을 관찰"
        else:
            aligned = (direction == "상방" and technical_bullish) or (direction == "하방" and technical_bearish)
            alignment = "기술 신호 일치" if aligned else "기술 신호 불일치"
            if aligned and not volume_confirmed:
                alignment = "추세는 일치하나 거래량 확인 부족"
                action = "거래량 증가와 지지선 안착 전까지 추격 진입 보류"
            elif aligned:
                action = "뉴스와 기술 신호가 같은 방향이라도 지지선 안착 확인 후 분할 대응"
            else:
                action = "뉴스와 기술 신호가 엇갈리므로 추격 진입을 피하고 확인 대기"
        if not title.strip():
            theme = "뉴스 없음"
            essence = "확인 가능한 뉴스 내용이 없어 해석을 생성하지 않습니다."
            causal = "수집된 뉴스 내용 없음 · 인과 후보 산출 불가"
            alignment = "뉴스 데이터 부족"
            action = "뉴스 근거 없이 판단하지 말고 기술 신호만 별도로 확인"
        market_regime = "상승장" if "상승" in trend or "강세" in trend else "하락장" if "하락" in trend or "약세" in trend else "혼조장"
        learning_point = {
            "실적·수익성": "좋은 실적이라는 표현보다 실제 이익이 시장 기대를 넘었는지와 다음 실적까지 지속될 수 있는지를 확인해야 합니다.",
            "금리·거시환경": "금리 뉴스는 종목의 실적보다 미래 현금흐름의 할인율과 시장 위험선호를 먼저 바꿀 수 있습니다.",
            "규제·정책위험": "정책 뉴스는 매출·비용·판매 가능 시장을 바꿀 수 있으므로 발표 자체보다 실제 적용 범위를 확인해야 합니다.",
            "제품·산업수요": "신제품·수요 뉴스는 기대감보다 주문·출하·매출로 연결되는지 확인해야 합니다.",
            "개별 재료": "뉴스의 자극적인 제목보다 실제 사업 변화와 가격 지속성을 분리해서 확인해야 합니다.",
        }.get(theme, "뉴스의 제목과 실제 사업 변화가 같은 의미인지 분리해서 확인해야 합니다.")
        price_reflection = (
            f"현재가 ${curr_price:,.2f} 기준 최근 가격 반영은 1일 {return_1d:+.2f}%, "
            f"5거래일 {return_5d:+.2f}%, 20거래일 {return_20d:+.2f}%이며, "
            f"거래량은 20일 평균의 {vol_ratio:.2f}배입니다. "
            "이 움직임을 해당 뉴스 하나의 확정 결과로 단정하지 않고 기술·시장 요인과 함께 봅니다."
        )
        failure_risk = []
        if not volume_confirmed:
            failure_risk.append("거래량 부족")
        if technical_mixed:
            failure_risk.append("기술 신호 혼조")
        if item.get("priced_in") == "선반영 여부 확인 필요":
            failure_risk.append("선반영 미확인")
        item.update({
            "theme_ko": theme,
            "essence_ko": essence,
            "causal_candidate_ko": causal,
            "technical_relation_ko": technical,
            "alignment_ko": alignment,
            "action_ko": action,
            "causal_status_ko": "인과 확정 아님 · 과거 관계와 기술 신호를 바탕으로 한 후보 경로",
            "data_quality_ko": "원문·기술지표 확인" if item.get("summary") else "뉴스 요약 부족",
            "headline_ko": str(item.get("title") or f"{theme} 관련 {direction} 뉴스"),
            "news_detail_ko": str(item.get("article_detail_ko") or item.get("evidence_ko") or "제공된 뉴스 내용 없음"),
            "learning_point_ko": learning_point,
            "price_reflection_ko": price_reflection,
            "market_regime_ko": market_regime,
            "failure_risk_ko": ", ".join(failure_risk) if failure_risk else "주요 실패 위험 미확인",
        })
    return news_items


def load_compound_news_context(ticker: str) -> dict[str, Any]:
    """복리 학습 산출물을 읽는다. 파일이 없거나 오래되어도 기술 분석은 계속한다."""
    path = _HERMES_ROOT / "runtime/state/investment_relationship_graph.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        generated_at = data.get("generated_at")
        if generated_at:
            generated = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
            if generated.tzinfo is None:
                generated = generated.replace(tzinfo=timezone.utc)
            age_hours = (datetime.now(timezone.utc) - generated).total_seconds() / 3600
            if age_hours > 26:
                return {"reaction": None, "type_reactions": [], "calibration": [],
                        "causal_candidates": [], "peers": [], "conflict": None,
                        "similar": [], "stale": True, "age_hours": round(age_hours, 1)}
        ticker = ticker.upper()
        reaction = next((x for x in data.get("historical_reaction", [])
                         if x.get("ticker", "").upper() == ticker and x.get("samples", 0) >= 3), None)
        type_reactions = data.get("event_type_reaction", [])
        peers = [x for x in data.get("pair_reaction", [])
                 if x.get("target", "").upper() == ticker and x.get("samples", 0) >= 3][:3]
        calibration = [x for x in data.get("direction_calibration", [])
                       if x.get("ticker", "").upper() == ticker and x.get("horizon_hours") == 24]
        causal_candidates = [x for x in data.get("causal_candidates", [])
                             if x.get("ticker", "").upper() == ticker and x.get("horizon_hours") == 24]
        conflict = next((x for x in data.get("conflict_signals", [])
                         if x.get("ticker", "").upper() == ticker), None)
        try:
            from scripts.investment.compound_learning_loop import similar_news
            similar = similar_news(ticker, limit=2)
        except Exception:
            similar = []
        return {"reaction": reaction, "type_reactions": type_reactions, "calibration": calibration,
                "causal_candidates": causal_candidates, "peers": peers, "conflict": conflict,
                "similar": similar, "generated_at": data.get("generated_at"), "stale": False}
    except (OSError, ValueError, TypeError):
        return {"reaction": None, "type_reactions": [], "calibration": [], "causal_candidates": [],
                "peers": [], "conflict": None, "similar": [], "stale": True}


def build_integrated_news_judgment(analysis: dict[str, Any], news_items: list[dict[str, Any]], context: dict[str, Any]) -> dict[str, str]:
    """뉴스·기술·과거 결과를 한 문장으로 통합하되 투자 결정을 자동 확정하지 않는다."""
    bullish = sum(1 + min(int(item.get("evidence_strength", 0)), 2)
                  for item in news_items if item.get("impact", "").startswith("호재"))
    bearish = sum(1 + min(int(item.get("evidence_strength", 0)), 2)
                  for item in news_items if item.get("impact", "").startswith("악재"))
    daily = analysis.get("daily", {})
    trend = str(daily.get("trend", "중립"))
    macd = float(daily.get("macd_hist", 0) or 0)
    tech_up = any(x in trend.lower() for x in ("상승", "강세", "bull", "up")) and macd >= 0
    tech_down = any(x in trend.lower() for x in ("하락", "약세", "bear", "down")) and macd <= 0
    if not news_items:
        news_direction = "미확인 (뉴스 없음)"
    else:
        news_direction = "상승" if bullish > bearish else "하락" if bearish > bullish else "중립"
    technical_direction = "상승" if tech_up else "하락" if tech_down else "혼조"
    reaction = context.get("reaction") or {}
    average = reaction.get("average_return_percent")
    theme_map = {"실적·수익성": "EARNINGS", "금리·거시환경": "MACRO",
                 "제품·산업수요": "PRODUCT", "규제·정책위험": "RATE_CHANGE"}
    news_themes = {item.get("theme_ko") for item in news_items}
    type_reactions = [x for x in context.get("type_reactions", [])
                      if x.get("event_type") in {theme_map.get(theme) for theme in news_themes}
                      and x.get("horizon_hours") == 24]
    type_reaction = max(type_reactions, key=lambda x: x.get("samples", 0), default=None)
    calibration = next((x for x in context.get("calibration", [])
                        if (news_direction == "상승" and x.get("predicted_direction") == 1)
                        or (news_direction == "하락" and x.get("predicted_direction") == -1)), None)
    if not news_items:
        grade, action = "보류", "수집된 뉴스가 없으므로 기술 지표와 지지선만으로 독립 대응"
    elif context.get("conflict") or (calibration and float(calibration["accuracy_percent"]) < 40) or (average is not None and float(average) < 0 and news_direction == "상승") or (type_reaction and float(type_reaction["average_return_percent"]) < 0 and news_direction == "상승"):
        grade, action = "D", "과거 결과가 현재 뉴스와 충돌하므로 관망 우선"
    elif news_direction == "중립" or technical_direction == "혼조":
        grade, action = "C", "방향성이 부족하므로 지지·저항과 거래량 확인"
    elif news_direction == technical_direction:
        grade, action = "B", "방향은 일치하나 지지선 안착 후 분할 대응"
    else:
        grade, action = "C", "뉴스와 기술이 엇갈리므로 추격 진입 보류"
    type_note = (" · ".join(f"{item['event_type']} {item['samples']}건 평균 "
                            f"{float(item['average_return_percent']):+.2f}%"
                            for item in type_reactions[:3])
                 if type_reactions else "해당 뉴스 유형의 과거 평가 부족")
    causal = max(context.get("causal_candidates", []), key=lambda x: x.get("observations", 0), default=None)
    causal_note = (f"{causal['relation_class']} {causal['observations']}건 반복 · "
                   f"평균 {float(causal['average_return_percent']):+.2f}% · "
                   f"평균 지연 {float(causal['average_lag_hours']):.1f}시간 · 후보만 인정"
                   if causal else "과거 시간순 인과 후보 부족")
    sample_counts = [int(x.get("samples", 0)) for x in (reaction, type_reaction, calibration) if x]
    sample_size = max(sample_counts) if sample_counts else 0
    evidence_levels = [x.get("confidence_ko") for x in news_items if x.get("confidence_ko")]
    confidence = ("높음" if sample_size >= 30 and len(news_items) >= 1 and "낮음" not in evidence_levels
                  else "중간" if sample_size >= 10 or len(news_items) >= 1 else "낮음")
    reason = f"뉴스 {news_direction} · 기술 {technical_direction} · 표본 {sample_size}건"
    return {"news_direction": news_direction, "technical_direction": technical_direction,
            "grade": grade, "action": action,
            "historical_note": (f"과거 평균수익률 {float(average):+.2f}% · 적중률 "
                                f"{reaction.get('accuracy_percent', 0):.1f}% "
                                f"(95% 구간 {reaction.get('accuracy_lower_percent', 0):.1f}~"
                                f"{reaction.get('accuracy_upper_percent', 0):.1f}%)"
                                if average is not None else "과거 평가 데이터 부족"),
            "type_note": type_note, "confidence": confidence, "reason": reason,
            "causal_note": causal_note,
            "direction_note": (f"동일 방향 과거 적중률 {calibration['accuracy_percent']:.1f}% ({calibration['samples']}건)"
                                if calibration else "동일 방향 보정 데이터 부족")}


DECISION_STATES = ("매수 차단", "관망", "관찰", "진입 조건 충족")


def build_evidence_based_decision(
    analysis: dict[str, Any], news_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the one reusable, deterministic investment decision artifact.

    Calculators own every number and state transition.  Narrative renderers
    (PDF, Telegram, and the dashboard) may only describe this object; they
    must not invent a different price, entry, or investment stance.
    """
    weekly = analysis.get("weekly") or {}
    daily = analysis.get("daily") or {}
    h4 = analysis.get("4h") or {}
    price = float(analysis.get("curr_price") or 0)
    supports = [float(value) for value in daily.get("supports", []) if float(value) > 0]
    h4_resistances = [float(value) for value in h4.get("resistances", []) if float(value) > 0]
    atr = float(daily.get("atr") or 0)
    # Prefer the EMA contract used by the daily and 4H charts.  Legacy saved
    # analyses without EMA fields remain readable through the MA fallback.
    ema20 = float(daily.get("ema20") or daily.get("ma20") or 0)
    h4_ema20 = float(h4.get("ema20") or h4.get("ma20") or 0)
    h4_ema60 = float(h4.get("ema60") or h4.get("ma60") or 0)
    volume_ratio = float(daily.get("vol_ratio") or 0)

    missing = [
        name for name, value in {
            "현재가": price, "일봉 EMA20": ema20, "4시간봉 EMA20": h4_ema20,
            "4시간봉 EMA60": h4_ema60, "ATR": atr,
        }.items() if not np.isfinite(value) or value <= 0
    ]
    if not supports:
        missing.append("일봉 지지선")
    # A multi-month daily pivot is not a short-term entry target.  Use only a
    # nearby 4H resistance as the executable target; otherwise leave it
    # unconfirmed instead of publishing an implausibly distant price.
    nearby_h4_resistances = [
        value for value in h4_resistances
        if price > 0 and price < value <= price * 1.25
    ]
    # 저항선이 아예 없는 것과, 있지만 멀리 있는 것은 다르다.
    # 멀리 있는 저항선을 자료 없음으로 표시하면 차단 이유가 거짓이 된다.
    above_h4_resistances = [value for value in h4_resistances if price > 0 and value > price]
    nearest_h4_resistance = min(above_h4_resistances) if above_h4_resistances else None
    if not h4_resistances:
        missing.append("4시간봉 단기 저항선")

    weekly_trend = str(weekly.get("trend") or "미확인")
    daily_trend = str(daily.get("trend") or "미확인")
    h4_trend = str(h4.get("trend") or "미확인")
    weekly_bearish = weekly_trend == "하락"
    daily_bearish = daily_trend in {"하락", "약세권"}
    daily_recovered = daily_trend in {"상승", "상승 반등"}
    h4_ready = h4_trend == "상승 확장" and price >= h4_ema20 >= h4_ema60
    volume_confirmed = volume_ratio >= 1.0
    long_trend_ready = weekly_trend == "상승"

    support = supports[-1] if supports else None
    resistance = nearby_h4_resistances[0] if nearby_h4_resistances else None
    invalidation = round(support - atr * 0.7, 2) if support is not None and atr > 0 else None
    entry_ready = bool(
        not missing and long_trend_ready and daily_recovered and h4_ready
        and volume_confirmed and support is not None and resistance is not None
        and invalidation is not None and invalidation < support < resistance
    )

    blocks: list[str] = []
    if missing:
        blocks.append("필수 가격·지표 데이터 미확인: " + ", ".join(missing))
    if weekly_bearish and daily_bearish:
        blocks.append("주봉과 일봉이 모두 하락·약세여서 신규 진입을 차단")

    conditions = [
        f"4시간봉 EMA20·60 상방 정렬 ({h4_ema20:,.2f} / {h4_ema60:,.2f})" if h4_ema20 and h4_ema60 else "4시간봉 EMA 데이터 확인",
        f"일봉 EMA20 회복 ({ema20:,.2f})" if ema20 else "일봉 EMA 데이터 확인",
        f"거래량 20일 평균 이상 ({volume_ratio:.2f}배)",
    ]
    unmet = []
    if not h4_ready:
        unmet.append("4시간봉 추세 회복")
    if not daily_recovered:
        unmet.append("일봉 하락세 완화")
    if not volume_confirmed:
        unmet.append("거래량 증가")
    if nearest_h4_resistance is not None and not nearby_h4_resistances:
        unmet.append(
            f"가까운 단기 저항선 없음 (가장 가까운 저항 {nearest_h4_resistance:,.0f}, "
            f"현재가보다 {(nearest_h4_resistance / price - 1) * 100:.0f}% 위)"
        )

    if blocks:
        state = "매수 차단"
        action = "하락 위험 또는 데이터 결손이 해소되기 전까지 신규 진입을 보류합니다."
    elif entry_ready:
        state = "진입 조건 충족"
        action = "사전 조건이 충족됐습니다. 실제 주문 여부와 규모는 사용자가 결정합니다."
    elif long_trend_ready and (daily_recovered or h4_trend in {"반등 시도", "단기 눌림"}):
        state = "관찰"
        action = "진입에 가까워졌지만 남은 확인 조건이 있어 추격 진입은 보류합니다."
    else:
        state = "관망"
        action = "추세와 진입 조건이 정렬될 때까지 기다립니다."

    source_linked = [
        item for item in news_items
        if str(item.get("source_url") or "").startswith(("https://", "http://"))
        and str(item.get("summary") or "").strip()
    ]
    news_state = "원문 연결됨" if source_linked else "미확인"
    news_note = (
        f"원문 링크·요약이 있는 뉴스 {len(source_linked)}건만 보조 근거로 표시합니다."
        if source_linked else "원문 링크와 요약이 확인된 뉴스가 없어 기술적 판단에 뉴스 가중치를 반영하지 않습니다."
    )
    colors = {"매수 차단": "#dc2626", "관망": "#d97706", "관찰": "#2563eb", "진입 조건 충족": "#16a34a"}
    decision = {
        "schema_version": 1,
        "ticker": str(analysis.get("ticker") or ""),
        "data_as_of": str(analysis.get("data_as_of") or ""),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "state": state,
        "state_color": colors[state],
        "action": action,
        "timeframes": {"weekly": weekly_trend, "daily": daily_trend, "4h": h4_trend},
        "key_prices": {
            "current": round(price, 2), "support": support,
            "daily_recovery": round(ema20, 2) if ema20 else None,
            "short_resistance": resistance, "nearest_resistance": nearest_h4_resistance,
            "invalidation": invalidation,
        },
        "entry_plan": {
            "allowed": entry_ready,
            "entry": round(support, 2) if entry_ready and support is not None else None,
            "stop": invalidation if entry_ready else None,
            "target": round(resistance, 2) if entry_ready and resistance is not None else None,
        },
        "entry_conditions": conditions,
        "unmet_conditions": unmet,
        "blocks": blocks,
        "news": {"state": news_state, "linked_count": len(source_linked), "note": news_note},
    }
    validate_evidence_based_decision(decision)
    return decision


def validate_evidence_based_decision(decision: dict[str, Any]) -> None:
    """Reject contradictory or incomplete decision artifacts before rendering."""
    if decision.get("state") not in DECISION_STATES:
        raise ValueError("invalid investment decision state")
    prices = decision.get("key_prices") or {}
    current = prices.get("current")
    if not isinstance(current, (int, float)) or not np.isfinite(current) or current <= 0:
        raise ValueError("investment decision requires a valid current price")
    plan = decision.get("entry_plan") or {}
    if decision["state"] == "진입 조건 충족":
        if not plan.get("allowed"):
            raise ValueError("entry-ready decision cannot disable its entry plan")
        entry, stop, target = plan.get("entry"), plan.get("stop"), plan.get("target")
        if not all(isinstance(value, (int, float)) and np.isfinite(value) for value in (entry, stop, target)):
            raise ValueError("entry-ready decision requires numeric entry, stop, and target")
        if not stop < entry < target:
            raise ValueError("entry plan price order is contradictory")
    elif plan.get("allowed") or any(plan.get(key) is not None for key in ("entry", "stop", "target")):
        raise ValueError("blocked or waiting decision cannot expose an entry plan")


# ═════════════════════════════════════════════════════════════════════
# 2. ANALYSIS STAGE (SSOT 단일 통합 분석 & 세 타임프레임 종합 판정)
# ═════════════════════════════════════════════════════════════════════

def run_multi_tf_analysis(dfs: dict[str, pd.DataFrame], ticker: str) -> dict[str, Any]:
    """월봉·주봉·일봉·4시간봉을 교차 분석하여 통합 결론 규칙을 도출하고 단일 SSOT 객체 생성"""
    df_m = dfs.get("monthly")
    df_w = dfs["weekly"]
    df_d = dfs["daily"]
    df_4h = dfs["4h"]

    curr_price = float(df_d["Close"].iloc[-1])

    # 0. 월봉 초장기 추세 판정
    if df_m is not None and not df_m.empty:
        m_close = float(df_m["Close"].iloc[-1])
        m_ma5 = float(df_m["MA5"].iloc[-1]) if "MA5" in df_m and not pd.isna(df_m["MA5"].iloc[-1]) else m_close
        m_ma20 = float(df_m["MA20"].iloc[-1]) if "MA20" in df_m and not pd.isna(df_m["MA20"].iloc[-1]) else m_close
        m_ma60 = float(df_m["MA60"].iloc[-1]) if "MA60" in df_m and not pd.isna(df_m["MA60"].iloc[-1]) else m_ma20

        if m_close > m_ma5 > m_ma20:
            m_trend = "상승"
            m_trend_color = "#16a34a"
            m_status = "초장기 대세 상승 사이클 지속 (5월선·20월선 정배열 상회)"
        elif m_close < m_ma5 < m_ma20:
            m_trend = "하락"
            m_trend_color = "#dc2626"
            m_status = "초장기 하락/침체 사이클 (월봉 주요 이평선 하회)"
        else:
            m_trend = "중립 / 횡보"
            m_trend_color = "#d97706"
            m_status = "초장기 거시 박스권 및 수렴 사이클"

        # 월봉 지지/저항: 최근 24개월(2년 거시 파동) 기준 스윙 지지 및 저항 도출
        recent_m = df_m.iloc[-min(len(df_m), 24):]
        m_sup = round(float(recent_m["Low"].min()), 2)
        m_res = round(float(recent_m["High"].max()), 2)
    else:
        m_trend = "중립"
        m_trend_color = "#d97706"
        m_status = "월봉 데이터 수집 대기"
        m_sup = curr_price * 0.85
        m_res = curr_price * 1.30
        m_ma5 = curr_price
        m_ma20 = curr_price
        m_ma60 = curr_price

    # 1. 주봉 장기 추세 판정
    w_close = float(df_w["Close"].iloc[-1])
    w_ma20 = float(df_w["MA20"].iloc[-1])
    w_ma60 = float(df_w["MA60"].iloc[-1]) if "MA60" in df_w and not pd.isna(df_w["MA60"].iloc[-1]) else w_ma20
    w_ma120 = float(df_w["MA120"].iloc[-1]) if "MA120" in df_w and not pd.isna(df_w["MA120"].iloc[-1]) else w_ma60

    if w_close > w_ma20 > w_ma60:
        w_trend = "상승"
        w_trend_color = "#16a34a"
        w_status = "장기 대세 상승 추세 유지 (20주·60주선 정배열 상회)"
    elif w_close < w_ma20 < w_ma60:
        w_trend = "하락"
        w_trend_color = "#dc2626"
        w_status = "장기 하락 추세 지속 (주요 주봉 이평선 하회)"
    else:
        w_trend = "중립 / 횡보"
        w_trend_color = "#d97706"
        w_status = "장기 박스권 횡보 및 추세 수렴 구간"

    w_sup = round(float(df_w["Low"].rolling(20, min_periods=1).min().iloc[-1]), 2)
    w_res = round(float(df_w["High"].rolling(20, min_periods=1).max().iloc[-1]), 2)

    # 2. 일봉 중기 추세 판정
    d_close = float(df_d["Close"].iloc[-1])
    d_ma5 = float(df_d["MA5"].iloc[-1])
    d_ma20 = float(df_d["MA20"].iloc[-1])
    d_ma40 = float(df_d["MA40"].iloc[-1]) if "MA40" in df_d and not pd.isna(df_d["MA40"].iloc[-1]) else d_ma20
    d_ma200 = float(df_d["MA200"].iloc[-1]) if "MA200" in df_d and not pd.isna(df_d["MA200"].iloc[-1]) else d_ma40
    d_ema20 = float(df_d["EMA20"].iloc[-1]) if not pd.isna(df_d["EMA20"].iloc[-1]) else d_ma20
    d_ema60 = float(df_d["EMA60"].iloc[-1]) if not pd.isna(df_d["EMA60"].iloc[-1]) else d_ma40
    d_ema200 = float(df_d["EMA200"].iloc[-1]) if not pd.isna(df_d["EMA200"].iloc[-1]) else d_ma200

    if d_close > d_ema20 > d_ema60 > d_ema200:
        d_trend = "상승"
        d_trend_color = "#16a34a"
        d_status = "완전 정배열 강력 상승 국면"
    elif d_close < d_ema20 < d_ema60 < d_ema200:
        d_trend = "하락"
        d_trend_color = "#dc2626"
        d_status = "완전 역배열 하락세 지속"
    elif d_close < d_ema20 and d_close > d_ema200:
        d_trend = "조정"
        d_trend_color = "#d97706"
        d_status = "단기 20일선 눌림목/조정 진행 중 (200일선 상회)"
    elif d_close > d_ema20:
        d_trend = "상승 반등"
        d_trend_color = "#2563eb"
        d_status = "20일선 재돌파 단기 반등 우위"
    else:
        d_trend = "약세권"
        d_trend_color = "#dc2626"
        d_status = "중기 약세 흐름"

    # 일봉 핵심 지지 2개 & 저항 2개
    daily_structure = detect_price_structure(df_d, "both")
    d_supports, d_resistances = daily_structure["supports"], daily_structure["resistances"]

    # 3. 4시간봉 단기 흐름 판정
    h4_close = float(df_4h["Close"].iloc[-1])
    h4_ma20 = float(df_4h["MA20"].iloc[-1]) if "MA20" in df_4h and not pd.isna(df_4h["MA20"].iloc[-1]) else h4_close
    h4_ma60 = float(df_4h["MA60"].iloc[-1]) if "MA60" in df_4h and not pd.isna(df_4h["MA60"].iloc[-1]) else h4_ma20
    h4_ema20 = float(df_4h["EMA20"].iloc[-1]) if not pd.isna(df_4h["EMA20"].iloc[-1]) else h4_ma20
    h4_ema60 = float(df_4h["EMA60"].iloc[-1]) if not pd.isna(df_4h["EMA60"].iloc[-1]) else h4_ma60

    if h4_close > h4_ema20 > h4_ema60:
        h4_trend = "상승 확장"
        h4_trend_color = "#16a34a"
        h4_status = "단기 강세 모멘텀 지속 (20이평 지지 상방)"
    elif h4_close > h4_ema20 and h4_ema20 <= h4_ema60:
        h4_trend = "반등 시도"
        h4_trend_color = "#2563eb"
        h4_status = "단기 바닥 확인 후 20이평 위 반등 시도"
    elif h4_close < h4_ema20 and h4_close > h4_ema60:
        h4_trend = "단기 눌림"
        h4_trend_color = "#d97706"
        h4_status = "단기 20이평 이탈 후 60이평 지지 테스트"
    else:
        h4_trend = "단기 약세"
        h4_trend_color = "#dc2626"
        h4_status = "단기 4시간봉 역배열 하향 진행"

    h4_structure = detect_price_structure(df_4h, "small")
    h4_supports, h4_resistances = h4_structure["supports"], h4_structure["resistances"]

    # 3-1. 1시간봉 초단기/마이크로 흐름 판정
    df_1h = dfs.get("1h", df_4h)
    h1_close = float(df_1h["Close"].iloc[-1])
    h1_ma20 = float(df_1h["MA20"].iloc[-1]) if "MA20" in df_1h and not pd.isna(df_1h["MA20"].iloc[-1]) else h1_close
    h1_ma60 = float(df_1h["MA60"].iloc[-1]) if "MA60" in df_1h and not pd.isna(df_1h["MA60"].iloc[-1]) else h1_ma20
    h1_ema20 = float(df_1h["EMA20"].iloc[-1]) if "EMA20" in df_1h and not pd.isna(df_1h["EMA20"].iloc[-1]) else h1_ma20
    h1_ema60 = float(df_1h["EMA60"].iloc[-1]) if "EMA60" in df_1h and not pd.isna(df_1h["EMA60"].iloc[-1]) else h1_ma60

    if h1_close > h1_ema20 > h1_ema60:
        h1_trend = "단기 상승 확장"
        h1_trend_color = "#16a34a"
        h1_status = "1H 20선 지지 기반 강세 트리거 가동"
    elif h1_close > h1_ema20 and h1_ema20 <= h1_ema60:
        h1_trend = "마이크로 반등"
        h1_trend_color = "#2563eb"
        h1_status = "1H 바닥 수렴 후 20선 돌파 시도"
    elif h1_close < h1_ema20 and h1_close > h1_ema60:
        h1_trend = "마이크로 눌림"
        h1_trend_color = "#d97706"
        h1_status = "1H 20선 이탈 후 60선 테스트 중"
    else:
        h1_trend = "마이크로 약세"
        h1_trend_color = "#dc2626"
        h1_status = "1H 역배열 단기 매도 우위"

    h1_structure = detect_price_structure(df_1h, "small")
    h1_supports, h1_resistances = h1_structure["supports"], h1_structure["resistances"]

    # 4. 통합 규칙 (Multi-Timeframe Decision Matrix)
    # 주봉(방향) + 일봉(판단) + 4시간(실행)
    if w_trend == "상승" and d_trend in ["상승", "상승 반등"] and h4_trend in ["상승 확장", "반등 시도"]:
        overall_verdict = "적극 분할매수 (추세 추종)"
        overall_color = "#16a34a"
        narrative_core = "주봉·일봉·4시간봉 3개 타임프레임이 모두 상방으로 일치하여 통계적 승률이 가장 높은 추세 추종 구간입니다."
    elif w_trend == "상승" and d_trend == "조정" and h4_trend in ["반등 시도", "단기 눌림"]:
        overall_verdict = "조건부 분할매수 (눌림목 타점)"
        overall_color = "#2563eb"
        narrative_core = "장기 주봉 상승 구조 속에서 일봉은 건전한 조정 중이며, 4시간봉에서 지지선 확인 후 반등을 모색하는 이상적인 눌림목 타점입니다."
    elif w_trend == "상승" and d_trend == "조정" and h4_trend == "단기 약세":
        overall_verdict = "관찰 및 대기 (바닥 확인 필요)"
        overall_color = "#d97706"
        narrative_core = "장기 추세는 우상향이나 단기 4시간봉의 하락 압력이 지속되고 있어, 4시간봉 20선 안착 확인 전까지는 성급한 추격을 자제해야 합니다."
    elif w_trend in ["중립 / 횡보", "하락"] and d_trend in ["상승 반등", "상승"]:
        overall_verdict = "단기 트레이딩 / 기술적 반등"
        overall_color = "#0284c7"
        narrative_core = "장기 상단 매물대가 두터우므로 장기 보유보다는 단기 저항선 도달 시 칼같은 분할 익절이 요구되는 기술적 반등 구간입니다."
    elif w_trend == "하락" and d_trend == "하락":
        overall_verdict = "현금 확보 및 관망 (매수 금지)"
        overall_color = "#dc2626"
        narrative_core = "주봉과 일봉이 모두 역배열 하락세에 갇혀 있으므로 신규 매수를 전면 보류하고 바닥 수렴을 기다려야 합니다."
    else:
        overall_verdict = "조건부 관망 (방향성 확인)"
        overall_color = "#d97706"
        narrative_core = "타임프레임 간 신호가 혼재되어 있으므로 핵심 지지선 지지 또는 저항선 돌파가 확정될 때까지 대기합니다."

    # 5. Hermes 기존 엔진 및 파생 모듈 호출 (일봉 기준)
    df_engine = df_d.copy()
    df_engine.columns = [c.lower() for c in df_engine.columns]
    base_analysis = hermes_analyze(ticker, df_engine)
    fvg_res = analyze_fvg(df_engine)
    ob_res = analyze_ob(df_engine)
    vwap_res = analyze_vwap(df_engine)
    conflict_res = analyze_conflict({
        "trend": base_analysis.get("trend"),
        "momentum": base_analysis.get("momentum"),
        "volume": base_analysis.get("volume"),
        "volatility": base_analysis.get("volatility"),
        "signal": base_analysis.get("signal"),
    })
    
    # 6. 투자삼촌 파이프라인 호출 (SMC + 브리핑)
    uncle_result = analyze_uncle_chart(df_engine, timeframe="1d")
    
    # generate_uncle_briefing는 멀티 타임프레임 입력 필요 — 
    # 현재 일봉(df_engine) 기준으로 단일 브리핑 생성
    uncle_briefing_text = generate_uncle_briefing(ticker, df_w, df_d, df_4h)

    # 지표 수치
    last_d = df_d.iloc[-1]
    rsi = float(last_d["RSI"])
    macd = float(last_d["MACD"])
    macd_signal = float(last_d["MACD_SIGNAL"])
    macd_hist = float(last_d["MACD_HIST"])
    atr = float(last_d["ATR"]) if not pd.isna(last_d["ATR"]) else curr_price * 0.03
    atr_pct = float(last_d["ATR_PCT"]) if "ATR_PCT" in last_d and not pd.isna(last_d["ATR_PCT"]) else (atr / curr_price * 100)
    atr_pct_ma20 = float(last_d["ATR_PCT_MA20"]) if "ATR_PCT_MA20" in last_d and not pd.isna(last_d["ATR_PCT_MA20"]) else atr_pct
    volatility_shift = ((atr_pct - atr_pct_ma20) / atr_pct_ma20 * 100) if atr_pct_ma20 > 0 else 0.0
    vol_ratio = (float(last_d["Volume"]) / float(last_d["VOL_MA20"])) if last_d["VOL_MA20"] > 0 else 1.0

    def historical_return(periods: int) -> float:
        if len(df_d) <= periods:
            return 0.0
        prior = float(df_d["Close"].iloc[-periods - 1])
        return ((curr_price / prior) - 1.0) * 100 if prior else 0.0

    return {
        "ticker": ticker,
        "data_as_of": pd.Timestamp(df_d.index[-1]).isoformat(),
        "data_contract": dict(df_d.attrs.get("market_data_contract") or {
            "provider": "unknown", "timeframe": "daily", "bar_count": len(df_d),
            "last_bar_at": pd.Timestamp(df_d.index[-1]).isoformat(),
        }),
        "curr_price": curr_price,
        "monthly": {
            "trend": m_trend, "trend_color": m_trend_color, "status": m_status,
            "ma5": m_ma5, "ma20": m_ma20, "ma60": m_ma60,
            "support": m_sup, "resistance": m_res,
        },
        "weekly": {
            "trend": w_trend, "trend_color": w_trend_color, "status": w_status,
            "ma20": w_ma20, "ma60": w_ma60, "ma120": w_ma120,
            "support": w_sup, "resistance": w_res,
        },
        "daily": {
            "trend": d_trend, "trend_color": d_trend_color, "status": d_status,
            "ma5": d_ma5, "ma20": d_ma20, "ma40": d_ma40, "ma200": d_ma200,
            "ema20": d_ema20, "ema60": d_ema60, "ema200": d_ema200,
            "bb_upper": float(last_d["BB_UPPER"]), "bb_mid": float(last_d["BB_MID"]), "bb_lower": float(last_d["BB_LOWER"]),
            "supports": d_supports, "resistances": d_resistances,
            "structure": daily_structure,
            "rsi": rsi, "macd": macd, "macd_signal": macd_signal, "macd_hist": macd_hist,
            "atr": atr, "atr_pct": atr_pct, "atr_pct_ma20": atr_pct_ma20,
            "volatility_shift": volatility_shift, "vol_ratio": vol_ratio,
            "return_1d_percent": historical_return(1),
            "return_5d_percent": historical_return(5),
            "return_20d_percent": historical_return(20),
        },
        "4h": {
            "trend": h4_trend, "trend_color": h4_trend_color, "status": h4_status,
            "ma20": h4_ma20, "ma60": h4_ma60,
            "ema20": h4_ema20, "ema60": h4_ema60,
            "supports": h4_supports, "resistances": h4_resistances,
            "structure": h4_structure,
        },
        "1h": {
            "trend": h1_trend, "trend_color": h1_trend_color, "status": h1_status,
            "ma20": h1_ma20, "ma60": h1_ma60,
            "ema20": h1_ema20, "ema60": h1_ema60,
            "supports": h1_supports, "resistances": h1_resistances,
            "structure": h1_structure,
        },
        "synthesis": {
            "verdict": overall_verdict,
            "verdict_color": overall_color,
            "narrative_core": narrative_core,
            "long_support": w_sup,
            "daily_support": d_supports[-1] if d_supports else None,
            "short_resistance": h4_resistances[0] if h4_resistances else None,
            "aggressive_entry": f"${h4_supports[-1]:,.2f} 부근 (4시간봉 EMA20 안착 확인)" if h4_supports else "검증 지지선 미확인",
            "conservative_entry": f"${d_supports[-1]:,.2f} 부근 (일봉 핵심 지지선 터치)" if d_supports else "검증 지지선 미확인",
            "invalidation": f"${d_supports[-1] - (atr * 0.7):,.2f} 이탈 시 (전략 무효화)" if d_supports else "검증 지지선 미확인",
        },
        "hermes_base": base_analysis,
        "fvg": fvg_res,
        "order_block": ob_res,
        "vwap": vwap_res,
        "conflict": conflict_res,
        "uncle_chart": uncle_result,
        "uncle_briefing": uncle_briefing_text,
    }


def _confirmed_pivots(df: pd.DataFrame, left: int, right: int) -> list[dict[str, Any]]:
    """Return pivots only once their right-hand confirmation bars exist.

    ``confirmed_index`` is the first bar where a user could have known about
    the pivot.  It is retained in every derived object to prevent repainting
    in charts, reports and later outcome reviews.
    """
    pivots: list[dict[str, Any]] = []
    for index in range(left, len(df) - right):
        low = float(df["Low"].iloc[index])
        high = float(df["High"].iloc[index])
        area = df.iloc[index - left:index + right + 1]
        confirmed = index + right
        if low <= float(area["Low"].min()):
            pivots.append({"kind": "low", "index": index, "price": low,
                           "confirmed_index": confirmed,
                           "confirmed_at": str(df.index[confirmed])})
        if high >= float(area["High"].max()):
            pivots.append({"kind": "high", "index": index, "price": high,
                           "confirmed_index": confirmed,
                           "confirmed_at": str(df.index[confirmed])})
    return pivots


def _atr_for_structure(df: pd.DataFrame) -> pd.Series:
    if "ATR" in df:
        return df["ATR"].astype(float).bfill().ffill()
    probe = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    return _add_tradingview_indicators(probe)["ATR"].bfill().ffill()


def detect_fib_swing(df: pd.DataFrame, window: int | None = None, pivot: int = 5) -> dict[str, Any] | None:
    """타임프레임 체급에 맞는 주요 스윙 저점·고점으로 피보나치 되돌림 기준을 만든다.

    ``window``  : 그 타임프레임에서 '큰 파동'으로 볼 최근 봉 수 (None = 전 구간)
    ``pivot``   : 좌우 몇 봉을 확인해 스윙으로 확정할지 (봉이 적으면 자동 축소)

    되돌림 값은 항상 고점 앵커로 계산한다 → 화면에서 0.236이 위, 0.786이 아래.
    ``direction``이 ``up``이면 저점→고점 상승 뒤 되돌림, ``down``이면 고점→저점
    하락 뒤 반등 국면이라는 뜻이다.
    """
    if df is None or len(df) < 12:
        return None
    total = len(df)
    span = total if not window else min(int(window), total)
    offset = total - span
    data = df.iloc[-span:]
    width = max(1, min(int(pivot), max(1, span // 6)))

    pivots = _confirmed_pivots(data, width, width)
    high_p = max((p for p in pivots if p["kind"] == "high"), key=lambda p: p["price"], default=None)
    low_p = min((p for p in pivots if p["kind"] == "low"), key=lambda p: p["price"], default=None)
    if high_p is None or low_p is None or high_p["index"] == low_p["index"]:
        # 피벗이 확인되지 않는 짧은 구간은 구간 극값으로 대체한다.
        highs = data["High"].to_numpy(dtype=float)
        lows = data["Low"].to_numpy(dtype=float)
        hi_idx = int(np.argmax(highs))
        lo_idx = int(np.argmin(lows))
        high_p = {"kind": "high", "index": hi_idx, "price": float(highs[hi_idx])}
        low_p = {"kind": "low", "index": lo_idx, "price": float(lows[lo_idx])}

    high_price = float(high_p["price"])
    low_price = float(low_p["price"])
    movement = high_price - low_price
    if not np.isfinite(movement) or movement <= 0:
        return None

    # 의미 없는 잔파동에는 피보나치를 그리지 않는다(해당 구간 ATR의 2배 이상).
    try:
        atr_median = float(np.nanmedian(_atr_for_structure(data).to_numpy(dtype=float)))
    except Exception:
        atr_median = 0.0
    if np.isfinite(atr_median) and atr_median > 0 and movement < 2.0 * atr_median:
        return None

    ratios = (0.236, 0.382, 0.5, 0.618, 0.786)
    hi_index = int(high_p["index"])
    lo_index = int(low_p["index"])
    start_index, end_index = sorted((hi_index, lo_index))
    last_close = float(df["Close"].iloc[-1])
    return {
        "direction": "up" if lo_index < hi_index else "down",
        "start_index": offset + start_index,
        "end_index": total - 1,
        "high_index": offset + hi_index,
        "low_index": offset + lo_index,
        "high_at": str(df.index[offset + hi_index]),
        "low_at": str(df.index[offset + lo_index]),
        "start_price": round(low_price, 6),
        "end_price": round(high_price, 6),
        "high_price": round(high_price, 6),
        "low_price": round(low_price, 6),
        "swing_pct": round(movement / low_price * 100.0, 2) if low_price else 0.0,
        "current_position_pct": round((high_price - last_close) / movement * 100.0, 2),
        "levels": {str(r): round(high_price - movement * r, 6) for r in ratios},
    }


def detect_price_structure(df: pd.DataFrame, line_size: str = "small") -> dict[str, Any]:
    """Deterministic support/resistance zones, trendlines and Fibonacci anchors.

    The parameters mirror TradingView Auto Trendlines where documented: 5/5
    and 25/25 pivots, ATR14 movement thresholds, half-ATR touch areas, and a
    three-close breakout.  This is an independently implemented algorithm,
    not a claim that provider data will match TradingView bar-for-bar.
    """
    empty = {"supports": [], "resistances": [], "support_zones": [],
             "resistance_zones": [], "trendlines": [], "fibonacci": None}
    if len(df) < 16:
        return empty
    data = df.iloc[-5000:].copy()
    atr = _atr_for_structure(data)
    specs = [(5, 2.0, "small")] if line_size == "small" else [(25, 5.0, "large")]
    if line_size == "both":
        specs = [(5, 2.0, "small"), (25, 5.0, "large")]

    all_pivots: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []
    for width, movement_multiple, size_name in specs:
        pivots = _confirmed_pivots(data, width, width)
        all_pivots.extend(pivots)
        for kind in ("low", "high"):
            points = [p for p in pivots if p["kind"] == kind]
            for first_pos, first in enumerate(points[:-1]):
                for second in points[first_pos + 1:]:
                    if second["index"] <= first["index"]:
                        continue
                    first_atr = float(atr.iloc[first["index"]])
                    if not np.isfinite(first_atr) or abs(second["price"] - first["price"]) < movement_multiple * first_atr:
                        continue
                    slope = (second["price"] - first["price"]) / (second["index"] - first["index"])
                    tolerance = max((first_atr + float(atr.iloc[second["index"]])) / 4.0, 1e-9)
                    base_pivots = [p for p in points if first["index"] <= p["index"] <= second["index"]]
                    touches = [p for p in base_pivots if abs(p["price"] - (first["price"] + slope * (p["index"] - first["index"]))) <= tolerance]
                    # At least one additional confirmed touch makes a line
                    # usable as a level rather than a decorative two-point line.
                    if len(touches) < 3:
                        continue
                    values = data["Low" if kind == "low" else "High"].astype(float)
                    base_indexes = range(first["index"], second["index"] + 1)
                    if kind == "low" and any(values.iloc[i] < first["price"] + slope * (i - first["index"]) - tolerance for i in base_indexes):
                        continue
                    if kind == "high" and any(values.iloc[i] > first["price"] + slope * (i - first["index"]) + tolerance for i in base_indexes):
                        continue
                    closes = data["Close"].astype(float)
                    break_index = None
                    consecutive = 0
                    for i in range(second["confirmed_index"] + 1, len(data)):
                        value = first["price"] + slope * (i - first["index"])
                        behind = closes.iloc[i] < value - tolerance if kind == "low" else closes.iloc[i] > value + tolerance
                        consecutive = consecutive + 1 if behind else 0
                        if consecutive >= 3:
                            break_index = i - 2
                            break
                    lines.append({"kind": "support" if kind == "low" else "resistance", "size": size_name,
                                  "start_index": first["index"], "end_index": second["index"],
                                  "confirmed_index": second["confirmed_index"], "confirmed_at": second["confirmed_at"],
                                  "start_price": round(first["price"], 6), "slope_per_bar": slope,
                                  "touches": len(touches), "touch_tolerance": tolerance,
                                  "breakout_index": break_index, "active": break_index is None})

    # Zones cluster confirmed 5/5 pivot prices within half an ATR, with touch
    # count and observed volume used only for ranking—not invented prices.
    zone_pivots = _confirmed_pivots(data, 5, 5)
    zones: dict[str, list[dict[str, Any]]] = {"low": [], "high": []}
    for pivot in zone_pivots:
        bucket = zones[pivot["kind"]]
        tolerance = max(float(atr.iloc[pivot["index"]]) * 0.5, 1e-9)
        matching = next((z for z in bucket if abs(z["center"] - pivot["price"]) <= max(z["tolerance"], tolerance)), None)
        if matching is None:
            bucket.append({"center": pivot["price"], "low": pivot["price"], "high": pivot["price"],
                           "tolerance": tolerance, "touches": 1, "last_confirmed_index": pivot["confirmed_index"],
                           "last_confirmed_at": pivot["confirmed_at"]})
        else:
            matching["touches"] += 1
            matching["center"] = (matching["center"] * (matching["touches"] - 1) + pivot["price"]) / matching["touches"]
            matching["low"] = min(matching["low"], pivot["price"])
            matching["high"] = max(matching["high"], pivot["price"])
            matching["last_confirmed_index"] = pivot["confirmed_index"]
            matching["last_confirmed_at"] = pivot["confirmed_at"]
    current = float(data["Close"].iloc[-1])
    for bucket in zones.values():
        for zone in bucket:
            zone["center"] = round(zone["center"], 6)
            zone["low"] = round(zone["low"] - zone["tolerance"], 6)
            zone["high"] = round(zone["high"] + zone["tolerance"], 6)
        bucket.sort(key=lambda z: (-z["touches"], abs(z["center"] - current)))
    # A single pivot is an observation, not a tradable support/resistance
    # zone.  Keep it visible in ``*_zones`` but do not publish it as a price
    # level for an entry, stop, or target until price has reconfirmed it.
    supports = sorted([
        z["center"] for z in zones["low"]
        if z["center"] < current and z["touches"] >= 2
    ], reverse=True)[:2]
    # Legacy report and decision consumers use ``supports[-1]`` as the
    # nearest valid support.  Preserve that public ordering contract.
    supports = sorted(supports)
    resistances = sorted([
        z["center"] for z in zones["high"]
        if z["center"] > current and z["touches"] >= 2
    ])[:2]

    large = _confirmed_pivots(data, 5, 5)
    fib = None
    if len(large) >= 2:
        end = large[-1]
        starts = [p for p in large[:-1] if p["kind"] != end["kind"] and p["index"] < end["index"]]
        if starts:
            start = starts[-1]
            movement = abs(end["price"] - start["price"])
            if movement >= 2 * float(atr.iloc[start["index"]]):
                ratios = (0.236, 0.382, 0.5, 0.618, 0.786)
                upward = end["kind"] == "high"
                fib = {"direction": "up" if upward else "down", "start_index": start["index"],
                       "end_index": end["index"], "confirmed_index": end["confirmed_index"],
                       "confirmed_at": end["confirmed_at"], "start_price": start["price"], "end_price": end["price"],
                       "levels": {str(r): round(max(start["price"], end["price"]) - movement * r, 6) for r in ratios}}
    lines.sort(key=lambda line: (line["active"], line["touches"], line["end_index"] - line["start_index"], abs(line["slope_per_bar"])), reverse=True)
    return {"supports": [round(value, 2) for value in supports], "resistances": [round(value, 2) for value in resistances],
            "support_zones": zones["low"][:3], "resistance_zones": zones["high"][:3],
            "trendlines": lines[:4], "fibonacci": fib}


def find_clean_key_levels(df: pd.DataFrame, window: int = 7) -> tuple[list[float], list[float]]:
    """Compatibility adapter for legacy report consumers."""
    structure = detect_price_structure(df, "small" if window <= 7 else "large")
    supports, resistances = structure["supports"], structure["resistances"]
    current = float(df["Close"].iloc[-1])
    return (sorted(supports) or [round(float(df["Low"].min()), 2)],
            sorted(resistances) or [round(float(df["High"].max()), 2)])


# ═════════════════════════════════════════════════════════════════════
# 3. VISUALIZATION STAGE (3종 분리 차트 렌더링: 주봉 / 일봉 / 4시간봉)
# ═════════════════════════════════════════════════════════════════════


# 261213-161 keyring_2: `from ... import *` 는 밑줄로 시작하는 이름을 건너뛴다.
# 그런데 data_analysis / chart_renderer / pdf_renderer / report_runner 는
# _add_tradingview_indicators 같은 내부 도우미를 이 모듈에서 가져다 쓴다.
# 그래서 star-import 가 조용히 이름을 빼먹고, 차트 생성이 NameError 로 죽었다.
# 내보낼 이름을 여기서 한 번에 정해 밑줄 이름까지 넘긴다.
__all__ = [name for name in dir() if not name.startswith("__")]
