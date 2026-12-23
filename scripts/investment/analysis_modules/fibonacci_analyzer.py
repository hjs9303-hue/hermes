"""
fibonacci_analyzer.py — 피보나치 되돌림 분석 부품
============================================================
피보나치 주요 수준(23.6%, 38.2%, 50%, 61.8%, 78.6%) 기반 지지/저항을 계산한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd


class FibonacciAnalyzer:
    """피보나치 분석 클래스"""
    def calc_fibonacci_levels(self, high: float, low: float) -> Dict[str, float]:
        """피보나치 되돌림 수준 계산"""
        diff = high - low
        levels = {
            "0.0%": high,
            "23.6%": high - diff * 0.236,
            "38.2%": high - diff * 0.382,
            "50.0%": high - diff * 0.5,
            "61.8%": high - diff * 0.618,
            "78.6%": high - diff * 0.786,
            "100.0%": low,
        }
        return levels

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        high = float(df["high"].max())
        low = float(df["low"].min())
        curr_price = float(df["close"].iloc[-1])

        levels = self.calc_fibonacci_levels(high, low)

        position = "중립"
        for key, level in levels.items():
            if curr_price > level:
                position = key
                break

        return {
            "high": high,
            "low": low,
            "current_price": curr_price,
            "fibonacci_levels": {k: round(v, 2) for k, v in levels.items()},
            "position": position,
            "verdict": f"피보나치 {position} 구간",
            "action": f"현재가 {position} 수준",
        }


def analyze_fibonacci(df: pd.DataFrame) -> Dict[str, Any]:
    """피보나치 분석 엔트리포인트"""
    analyzer = FibonacciAnalyzer()
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_fibonacci(df)