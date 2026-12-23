"""
scenario_analyzer.py — 시나리오 분석 부품
============================================================
상승/하방 시나리오를 설계하고 목표가/무효화 라인을 산출한다.
기존 시나리오 오버레이 로직을 독립 모듈로 분리.
"""
from __future__ import annotations
from typing import Dict, Any, List
import pandas as pd


class ScenarioAnalyzer:
    """시나리오 분석 클래스"""
    def __init__(self, lookback: int = 20):
        self.lookback = lookback

    def build_scenario(self, df: pd.DataFrame) -> Dict[str, Any]:
        """상승/하방 시나리오 구축"""
        if df is None or len(df) < self.lookback:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        recent = df.tail(self.lookback)
        curr_price = float(df["close"].iloc[-1])
        high = float(recent["high"].max())
        low = float(recent["low"].min())

        bullish_target = high + (high - curr_price) * 0.5
        bearish_target = low - (curr_price - low) * 0.5
        bull_invalidation = low
        bear_invalidation = high

        if curr_price > (high + low) / 2:
            bull_prob = 60
            bear_prob = 40
        else:
            bull_prob = 40
            bear_prob = 60

        return {
            "bullish": {
                "target": round(bullish_target, 2),
                "invalidation": round(bull_invalidation, 2),
                "probability": bull_prob,
            },
            "bearish": {
                "target": round(bearish_target, 2),
                "invalidation": round(bear_invalidation, 2),
                "probability": bear_prob,
            },
            "current_price": curr_price,
            "verdict": "상방" if bull_prob > 50 else "하방",
            "action": f"상방 {bull_prob}% / 하방 {bear_prob}%",
        }

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        return self.build_scenario(df)


def analyze_scenario(df: pd.DataFrame) -> Dict[str, Any]:
    """시나리오 분석 엔트리포인트"""
    analyzer = ScenarioAnalyzer()
    return analyzer.analyze(df)


def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_scenario(df)