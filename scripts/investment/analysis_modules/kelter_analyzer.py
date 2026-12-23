"""
kelter_analyzer.py — Keltner Channel 분석 부품
============================================================
Keltner Channel (ATR 기반 밴드)를 사용한 추세/변동성 분석.
Bollinger Band와 유사하지만 ATR을 사용해 더 안정적.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd
import numpy as np


class KelterAnalyzer:
    """Keltner Channel 분석 클래스"""
    def __init__(self, atr_period: int = 10, channel_multiplier: float = 2.0):
        self.atr_period = atr_period
        self.channel_multiplier = channel_multiplier

    def calc_keltner(self, df: pd.DataFrame) -> pd.DataFrame:
        ema = df["close"].ewm(span=20, adjust=False).mean()
        tr = pd.DataFrame({
            "tr1": df["high"] - df["low"],
            "tr2": abs(df["high"] - df["close"].shift()),
            "tr3": abs(df["low"] - df["close"].shift()),
        }).max(axis=1)
        atr = tr.rolling(window=self.atr_period).mean()
        upper = ema + atr * self.channel_multiplier
        lower = ema - atr * self.channel_multiplier

        result = df.copy()
        result["upper"] = upper
        result["middle"] = ema
        result["lower"] = lower
        result["atr"] = atr
        return result

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < self.atr_period + 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        result_df = self.calc_keltner(df)
        last_upper = float(result_df["upper"].iloc[-1])
        last_lower = float(result_df["lower"].iloc[-1])
        last_mid = float(result_df["middle"].iloc[-1])
        last_close = float(result_df["close"].iloc[-1])
        last_atr = float(result_df["atr"].iloc[-1]) if not pd.isna(result_df["atr"].iloc[-1]) else 0

        if last_close > last_upper:
            verdict = "강한 상승 추세"
            action = "📈 상한 돌파 - 강한 매수 모멘텀"
        elif last_close < last_lower:
            verdict = "강한 하락 추세"
            action = "📉 하한 돌파 - 강한 매도 모멘텀"
        elif last_close > last_mid:
            verdict = "상승 추세"
            action = "상방 추세 추종"
        elif last_close < last_mid:
            verdict = "하락 추세"
            action = "하방 추세 추종"
        else:
            verdict = "횡보"
            action = "관망 - 채널 내 박스권"

        channel_width = (last_upper - last_lower) / last_mid * 100
        volatility = "높음" if channel_width > 5 else "낮음" if channel_width < 2 else "중간"

        return {
            "upper": round(last_upper, 2),
            "lower": round(last_lower, 2),
            "middle": round(last_mid, 2),
            "current_price": last_close,
            "atr": round(last_atr, 2),
            "channel_width_pct": round(channel_width, 2),
            "volatility": volatility,
            "verdict": verdict,
            "action": action,
        }


def analyze_kelter(df: pd.DataFrame, atr_period: int = 10, channel_multiplier: float = 2.0) -> Dict[str, Any]:
    """Keltner Channel 분석 엔트리포인트"""
    analyzer = KelterAnalyzer(atr_period, channel_multiplier)
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_kelter(df)