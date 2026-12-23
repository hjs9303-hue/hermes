"""
bollinger_analyzer.py — Bollinger Bands (볼밴) 분석 부품
============================================================
볼밴 수축/확장, 밴드 터치, 볼밴 폭(BBW)을 분석한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd
import numpy as np


class BollingerAnalyzer:
    """Bollinger Bands 분석 클래스"""
    def __init__(self, period: int = 20, std_dev: float = 2.0):
        self.period = period
        self.std_dev = std_dev

    def calc_bollinger(self, df: pd.DataFrame) -> pd.DataFrame:
        sma = df["close"].rolling(window=self.period).mean()
        std = df["close"].rolling(window=self.period).std()
        upper = sma + self.std_dev * std
        lower = sma - self.std_dev * std
        bb_width = (upper - lower) / sma * 100

        result = df.copy()
        result["upper"] = upper
        result["middle"] = sma
        result["lower"] = lower
        result["bb_width"] = bb_width
        return result

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < self.period + 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        result_df = self.calc_bollinger(df)
        last_upper = float(result_df["upper"].iloc[-1])
        last_lower = float(result_df["lower"].iloc[-1])
        last_mid = float(result_df["middle"].iloc[-1])
        last_close = float(result_df["close"].iloc[-1])
        last_bbw = float(result_df["bb_width"].iloc[-1])

        touch_upper = last_close >= last_upper
        touch_lower = last_close <= last_lower
        squeeze = last_bbw < 5

        if squeeze and touch_upper:
            verdict = "볼밴 스퀴즈 후 상한 돌파"
            action = "📈 돌파 매수 신호"
        elif squeeze and touch_lower:
            verdict = "볼밴 스퀴즈 후 하한 돌파"
            action = "📉 돌파 매도 신호"
        elif touch_upper:
            verdict = "상방 터치 - 조정 가능성"
            action = "⚠️ 과열 구간 - 반전 주의"
        elif touch_lower:
            verdict = "하방 터치 - 반등 가능성"
            action = "💡 저점 매수 기회"
        else:
            verdict = "중립"
            action = "관망 - 볼밴 내부"

        return {
            "upper": round(last_upper, 2),
            "lower": round(last_lower, 2),
            "middle": round(last_mid, 2),
            "bb_width": round(last_bbw, 2),
            "squeeze": squeeze,
            "touch_upper": touch_upper,
            "touch_lower": touch_lower,
            "verdict": verdict,
            "action": action,
        }


def analyze_bollinger(df: pd.DataFrame, period: int = 20, std_dev: float = 2.0) -> Dict[str, Any]:
    """Bollinger Bands 분석 엔트리포인트"""
    analyzer = BollingerAnalyzer(period, std_dev)
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_bollinger(df)