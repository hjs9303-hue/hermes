"""
pivot_analyzer.py — 피봇 포인트 분석 부품
============================================================
피봇 포인트(Classic, Fibonacci, Camarilla) 기반 지지/저항을 계산한다.
주로 일봉 종가 기준으로 다음 날의 핵심 레벨을 예측한다.
"""
from __future__ import annotations
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np


def calc_pivot_classic(high: float, low: float, close: float) -> Dict[str, float]:
    """Classic 피봇 포인트 + S1/S2/R1/R2 계산"""
    pivot = (high + low + close) / 3
    range_val = high - low
    s1 = 2 * pivot - high
    s2 = pivot - range_val
    r1 = 2 * pivot - low
    r2 = pivot + range_val
    return {"pivot": pivot, "s1": s1, "s2": s2, "r1": r1, "r2": r2}


def calc_pivot_fibonacci(high: float, low: float, close: float) -> Dict[str, float]:
    """Fibonacci 피봇 포인트 (38.2%, 61.8%)"""
    pivot = (high + low + close) / 3
    range_val = high - low
    s1 = pivot - 0.382 * range_val
    s2 = pivot - 0.618 * range_val
    r1 = pivot + 0.382 * range_val
    r2 = pivot + 0.618 * range_val
    return {"pivot": pivot, "s1": s1, "s2": s2, "r1": r1, "r2": r2}


def calc_pivot_camarilla(high: float, low: float, close: float) -> Dict[str, float]:
    """Camarilla 피봇 (단기 반전용)"""
    range_val = high - low
    d4 = close + range_val * 1.1 / 2
    d3 = close + range_val * 1.1 / 4
    d2 = close + range_val * 1.1 / 6
    d1 = close + range_val * 1.1 / 12
    s1 = close - range_val * 1.1 / 12
    s2 = close - range_val * 1.1 / 6
    s3 = close - range_val * 1.1 / 4
    s4 = close - range_val * 1.1 / 2
    return {"d4": d4, "d3": d3, "d2": d2, "d1": d1,
            "s1": s1, "s2": s2, "s3": s3, "s4": s4}


def analyze_pivot(df: pd.DataFrame, method: str = "classic") -> Dict[str, Any]:
    """피봇 포인트 분석 엔트리포인트

    Args:
        df: OHLCV DataFrame (high, low, close 컬럼 필요)
        method: "classic" | "fibonacci" | "camarilla"

    Returns:
        dict: 피봇 레벨 + 현재가 대비 위치 + 판정
    """
    if df is None or len(df) < 1:
        return {"verdict": "데이터 부족", "action": "데이터 확인"}

    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else last

    high = float(prev.get("high", last.get("high", 0)))
    low = float(prev.get("low", last.get("low", 0)))
    close = float(prev.get("close", last.get("close", 0)))

    if method == "fibonacci":
        levels = calc_pivot_fibonacci(high, low, close)
    elif method == "camarilla":
        levels = calc_pivot_camarilla(high, low, close)
    else:
        levels = calc_pivot_classic(high, low, close)

    curr_price = float(last.get("close", 0))

    # 현재가 대비 피봇 위치 판정
    pivot = levels["pivot"]
    if curr_price > pivot:
        position = "상방 (롱 우세)"
        verdict = "롱"
    elif curr_price < pivot:
        position = "하방 (숏 우세)"
        verdict = "숏"
    else:
        position = "피봇 일치"
        verdict = "관망"

    return {
        "method": method,
        "levels": levels,
        "current_price": curr_price,
        "position_vs_pivot": position,
        "verdict": verdict,
        "action": f"피봇 {method}: {verdict} 가능성",
    }