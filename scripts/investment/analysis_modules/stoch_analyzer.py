"""
stoch_analyzer.py — Stochastic Oscillator 분석 부품
============================================================
Stochastic Oscillator (K, D)를 사용한 과매수/과매도 + 크로스 분석.
"""
from __future__ import annotations
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np


def calc_stochastic(df: pd.DataFrame, k_period: int = 14,
                     d_period: int = 3, smooth_k: int = 3) -> pd.DataFrame:
    """Stochastic Oscillator 계산

    %K = (Close - Lowest Low) / (Highest High - Lowest Low) * 100
    %D = %K의 이동평균 (SMA 또는 EMA)

    Args:
        df: OHLCV DataFrame
        k_period: %K 계산 기간
        d_period: %D 계산 기간
        smooth_k: %K smoothing

    Returns:
        DataFrame with 'k', 'd' columns
    """
    lows = df["low"].rolling(window=k_period).min()
    highs = df["high"].rolling(window=k_period).max()
    k_raw = ((df["close"] - lows) / (highs - lows)) * 100
    k_smooth = k_raw.rolling(window=smooth_k).mean()
    d = k_smooth.rolling(window=d_period).mean()

    result = df.copy()
    result["k"] = k_smooth
    result["d"] = d
    return result


def analyze_stoch(df: pd.DataFrame, k_period: int = 14,
                   d_period: int = 3, smooth_k: int = 3) -> Dict[str, Any]:
    """Stochastic Oscillator 분석 엔트리포인트

    Returns:
        dict: K/D 값, 과매수/과매도, 크로스 신호
    """
    if df is None or len(df) < k_period + 5:
        return {"verdict": "데이터 부족", "action": "데이터 확인"}

    result_df = calc_stochastic(df, k_period, d_period, smooth_k)
    last_k = float(result_df["k"].iloc[-1]) if not pd.isna(result_df["k"].iloc[-1]) else 0
    last_d = float(result_df["d"].iloc[-1]) if not pd.isna(result_df["d"].iloc[-1]) else 0
    prev_k = float(result_df["k"].iloc[-2]) if not pd.isna(result_df["k"].iloc[-2]) else 0
    prev_d = float(result_df["d"].iloc[-2]) if not pd.isna(result_df["d"].iloc[-2]) else 0

    # 과매수/과매도
    overbought = last_k > 80
    oversold = last_k < 20

    # 크로스 감지
    cross = "유지"
    if prev_k < prev_d and last_k > last_d:
        cross = "골든크로스 (매수 신호)"
    elif prev_k > prev_d and last_k < last_d:
        cross = "데드크로스 (매도 신호)"

    if overbought and cross == "데드크로스 (매도 신호)":
        verdict = "강한 매도 신호"
    elif oversold and cross == "골든크로스 (매수 신호)":
        verdict = "강한 매수 신호"
    elif overbought:
        verdict = "과매수"
    elif oversold:
        verdict = "과매도"
    else:
        verdict = "중립"

    return {
        "k_value": round(last_k, 2),
        "d_value": round(last_d, 2),
        "overbought": overbought,
        "oversold": oversold,
        "cross": cross,
        "verdict": verdict,
        "action": f"Stoch K={last_k:.1f} D={last_d:.1f} | {cross}",
    }