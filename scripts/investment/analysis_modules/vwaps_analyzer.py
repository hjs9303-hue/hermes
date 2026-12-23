"""
vwaps_analyzer.py — VWAP 분석 부품
============================================================
VWAP(거래량 가중 평균 가격) 기반 대세 추적과
실전 진입/이탈 판단을 분석한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd
import numpy as np


class VwapsAnalyzer:
    """VWAP 분석 클래스"""
    def calc_vwap(self, df: pd.DataFrame) -> pd.Series:
        """VWAP 계산"""
        typical_price = (df["high"] + df["low"] + df["close"]) / 3
        vwap = (typical_price * df["volume"]).cumsum() / df["volume"].cumsum()
        return vwap

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        vwap = self.calc_vwap(df)
        last_vwap = float(vwap.iloc[-1])
        last_close = float(df["close"].iloc[-1])

        # 위치 판정
        if last_close > last_vwap:
            position = "상방 (VWAP 상회)"
            verdict = "롱 추세"
            action = "📈 VWAP 상회 - 강한 매수"
        elif last_close < last_vwap:
            position = "하방 (VWAP 미달)"
            verdict = "숏 추세"
            action = "📉 VWAP 미달 - 강한 매도"
        else:
            position = "VWAP 일치"
            verdict = "관망"
            action = "VWAP 교차 확인"

        return {
            "vwap": round(last_vwap, 2),
            "current_price": last_close,
            "position_vs_vwap": position,
            "verdict": verdict,
            "action": action,
        }


def analyze_vwaps(df: pd.DataFrame) -> Dict[str, Any]:
    """VWAP 분석 엔트리포인트"""
    analyzer = VwapsAnalyzer()
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_vwaps(df)