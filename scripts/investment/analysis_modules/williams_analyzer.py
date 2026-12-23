"""
williams_analyzer.py — Williams %R 분석 부품
============================================================
Williams %R을 사용한 과매수/과매도 및 다이버전스 분석.
"""
from __future__ import annotations
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np


def calc_williams_r(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Williams %R 계산

    Formula: (Highest High - Close) / (Highest High - Lowest Low) * -100

    Args:
        df: OHLCV DataFrame
        period:Lookback 기간

    Returns:
        Series of Williams %R values
    """
    highs = df["high"].rolling(window=period).max()
    lows = df["low"].rolling(window=period).min()
    williams_r = ((highs - df["close"]) / (highs - lows)) * -100
    return williams_r


def detect_williams_divergence(df: pd.DataFrame, williams_r: pd.Series) -> Dict[str, Any]:
    """Williams %R 다이버전스 탐지"""
    last_r = williams_r.iloc[-1] if len(williams_r) > 0 else 0

    # 가격이 상승했지만 RSI가 하락 = Bearish Divergence
    # 가격이 하락했지만 RSI가 상승 = Bullish Divergence
    divergence = "none"
    if len(df) >= 2:
        price_change = df["close"].iloc[-1] - df["close"].iloc[-2]
        rsi_change = last_r - williams_r.iloc[-2] if len(williams_r) >= 2 else 0
        if price_change > 0 and rsi_change < 0:
            divergence = "bearish"
        elif price_change < 0 and rsi_change > 0:
            divergence = "bullish"

    return {"divergence": divergence, "last_value": float(last_r)}


def analyze_williams(df: pd.DataFrame, period: int = 14) -> Dict[str, Any]:
    """Williams %R 분석 엔트리포인트

    Returns:
        dict: Williams %R 수치 + 과매수/과매도 + 다이버전스
    """
    if df is None or len(df) < period + 1:
        return {"verdict": "데이터 부족", "action": "데이터 확인"}

    williams_r = calc_williams_r(df, period)
    last_r = float(williams_r.iloc[-1]) if not pd.isna(williams_r.iloc[-1]) else 0

    # 과매수/과매도 판정 (일반적 기준)
    overbought = last_r > -20
    oversold = last_r < -80

    if overbought:
        verdict = "과매수"
        action = "⚠️ 과매수 영역 - 반전 주의"
    elif oversold:
        verdict = "과매도"
        action = "💡 과매도 영역 - 반전 기회"
    else:
        verdict = "중립"
        action = "관망"

    div = detect_williams_divergence(df, williams_r)

    return {
        "williams_r": round(last_r, 2),
        "period": period,
        "overbought": overbought,
        "oversold": oversold,
        "verdict": verdict,
        "action": action,
        "divergence": div["divergence"],
    }