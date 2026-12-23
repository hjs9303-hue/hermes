"""
sar_analyzer.py — Parabolic SAR 분석 부품
============================================================
Parabolic SAR을 사용한 추세 전환점과 손절/목표가를 분석한다.
"""
from __future__ import annotations
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np


def calc_sar(df: pd.DataFrame, af_start: float = 0.02, af_max: float = 0.2,
             af_step: float = 0.02) -> pd.DataFrame:
    """Parabolic SAR 계산

    Args:
        df: OHLCV DataFrame
        af_start: 가속 인자 시작값
        af_max: 가속 인자 최대값
        af_step: 가속 인자 증가폭

    Returns:
        DataFrame with 'sar', 'ep', 'af' columns
    """
    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    n = len(df)

    sar = np.zeros(n)
    ep = np.zeros(n)
    af = np.zeros(n)

    # 초기값: 첫 2개 캔들의 저점/고점
    sar[0] = min(highs[0], highs[1])
    ep[0] = max(highs[0], highs[1])
    af[0] = af_start

    # 초기 추세 방향 판단
    is_long = closes[1] > sar[0]

    for i in range(1, n):
        if is_long:
            sar[i] = sar[i - 1] + af[i - 1] * (ep[i - 1] - sar[i - 1])
            sar[i] = min(sar[i], min(lows[max(0, i - 1):i + 1]))
            if lows[i] < sar[i]:
                is_long = False
                sar[i] = ep[i - 1]
                ep[i] = lows[i]
                af[i] = af_start
            else:
                if highs[i] > ep[i - 1]:
                    ep[i] = highs[i]
                    af[i] = min(af[i - 1] + af_step, af_max)
                else:
                    ep[i] = ep[i - 1]
                    af[i] = af[i - 1]
        else:
            sar[i] = sar[i - 1] + af[i - 1] * (ep[i - 1] - sar[i - 1])
            sar[i] = max(sar[i], max(highs[max(0, i - 1):i + 1]))
            if highs[i] > sar[i]:
                is_long = True
                sar[i] = ep[i - 1]
                ep[i] = highs[i]
                af[i] = af_start
            else:
                if lows[i] < ep[i - 1]:
                    ep[i] = lows[i]
                    af[i] = min(af[i - 1] + af_step, af_max)
                else:
                    ep[i] = ep[i - 1]
                    af[i] = af[i - 1]

    result = df.copy()
    result["sar"] = sar
    result["ep"] = ep
    result["af"] = af
    return result


def analyze_sar(df: pd.DataFrame) -> Dict[str, Any]:
    """SAR 분석 엔트리포인트

    Returns:
        dict: SAR 위치, 추세 방향, 전환 신호
    """
    if df is None or len(df) < 5:
        return {"verdict": "데이터 부족", "action": "데이터 확인"}

    result_df = calc_sar(df)
    last = result_df.iloc[-1]
    prev = result_df.iloc[-2]

    curr_price = float(last["close"])
    sar_val = float(last["sar"])
    is_long = bool(last.get("close", 0) > sar_val) if not pd.isna(sar_val) else True

    # 전환 감지
    signal = "유지"
    if prev.get("close", 0) > prev.get("sar", sar_val) and curr_price < sar_val:
        signal = "롤 → 숏 전환"
    elif prev.get("close", 0) < prev.get("sar", sar_val) and curr_price > sar_val:
        signal = "숏 → 롤 전환"

    verdict = "롱 추세" if is_long else "숏 추세"
    action = f"SAR {verdict} | {signal}"

    return {
        "sar_value": sar_val,
        "current_price": curr_price,
        "is_long": is_long,
        "acceleration_factor": float(last["af"]) if not pd.isna(last["af"]) else 0,
        "signal": signal,
        "verdict": verdict,
        "action": action,
    }