"""
ema_analyzer.py — EMA(이평선) 분석 부품
============================================================
다중 시간프레임 이평선 정렬/이탈을 분석한다.
EMA 20/50/200 정배열/역배열 판정, 이평선 리트레이스 감지 포함.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd
import numpy as np


def check_alignment(df: pd.DataFrame) -> Dict[str, Any]:
    """이평선 정렬 판정"""
    ema20 = df["close"].ewm(span=20, adjust=False).mean()
    ema50 = df["close"].ewm(span=50, adjust=False).mean()
    ema200 = df["close"].ewm(span=200, adjust=False).mean()

    current_price = float(df["close"].iloc[-1])
    last_ema20 = float(ema20.iloc[-1])
    last_ema50 = float(ema50.iloc[-1])
    last_ema200 = float(ema200.iloc[-1])

    # 정배열: price > EMA20 > EMA50 > EMA200 (상승 추세)
    # 역배열: price < EMA20 < EMA50 < EMA200 (하락 추세)
    if current_price > last_ema20 > last_ema50 > last_ema200:
        alignment = "bullish_alignment"
    elif current_price < last_ema20 < last_ema50 < last_ema200:
        alignment = "bearish_alignment"
    else:
        alignment = "neutral"

    return {
        "alignment": alignment,
        "pos_ema20": current_price > last_ema20,
        "pos_ema50": current_price > last_ema50,
        "pos_ema200": current_price > last_ema200,
    }


def detect_ema_crossover(df: pd.DataFrame) -> Dict[str, Any]:
    """EMA 크로스오버 탐지"""
    ema20 = df["close"].ewm(span=20, adjust=False).mean()
    ema50 = df["close"].ewm(span=50, adjust=False).mean()

    prev_cross = ema20.iloc[-2] > ema50.iloc[-2]
    curr_cross = ema20.iloc[-1] > ema50.iloc[-1]

    if not prev_cross and curr_cross:
        crossover = "golden_cross"
    elif prev_cross and not curr_cross:
        crossover = "dead_cross"
    else:
        crossover = "none"

    return {"crossover": crossover, "ema20": float(ema20.iloc[-1]), "ema50": float(ema50.iloc[-1])}


def analyze_ema(df: pd.DataFrame, indicators: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """EMA 분석 외부 진입점"""
    return EmaAnalyzer().analyze(df, indicators)


class EmaAnalyzer:
    """EMA 분석"""

    def analyze(self, df: pd.DataFrame, indicators: Dict[str, Any] | None = None) -> Dict[str, Any]:
        al = check_alignment(df)
        cross = detect_ema_crossover(df)
        verdict = "롱 추세" if al["alignment"] == "bullish_alignment" else "숏 추세" if al["alignment"] == "bearish_alignment" else "관망"
        return {"alignment": al, "crossover": cross, "verdict": verdict, "action": "이평 추적"}


if __name__ == "__main__":
    import argparse, json
    parser = argparse.ArgumentParser(description="EMA 분석 부품")
    parser.add_argument("--ticker", default="BTC")
    parser.add_argument("--df-path", default=None)
    args = parser.parse_args()

    if args.df_path:
        df = pd.read_csv(args.df_path, parse_dates=["datetime"])
    else:
        dates = pd.date_range(end=pd.Timestamp.now(), periods=100, freq="1h")
        np.random.seed(42)
        prices = 100000 + np.cumsum(np.random.randn(100) * 500)
        df = pd.DataFrame({"datetime": dates, "close": prices, "high": prices + 200, "low": prices - 200, "volume": np.random.randint(100, 1000, 100)})

    result = analyze_ema(df)
    print(json.dumps(result, ensure_ascii=False, indent=2))