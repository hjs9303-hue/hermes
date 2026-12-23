"""
atr_analyzer.py — ATR(평균 실제 변동성) 분석 부품
============================================================
ATR 기반 변동성 스퀴즈, 진입 타이밍, 손절폭 산출을 분석한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd
import numpy as np


class AtrAnalyzer:
    """ATR 분석 클래스"""
    def __init__(self, period: int = 14):
        self.period = period

    def calc_atr(self, df: pd.DataFrame) -> pd.Series:
        tr = pd.DataFrame({
            "tr1": df["high"] - df["low"],
            "tr2": abs(df["high"] - df["close"].shift()),
            "tr3": abs(df["low"] - df["close"].shift()),
        }).max(axis=1)
        return tr.rolling(window=self.period).mean()

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < self.period + 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        atr = self.calc_atr(df)
        last_atr = float(atr.iloc[-1]) if not pd.isna(atr.iloc[-1]) else 0
        last_close = float(df["close"].iloc[-1])

        atr_pct = (last_atr / last_close) * 100 if last_close > 0 else 0

        if atr_pct > 3:
            volatility = "높음"
            action = "🔥 변동성 큼 - 넓은 손절 필요"
        elif atr_pct < 1:
            volatility = "낮음"
            action = "💧 변동성 작음 - 손절 축소 가능"
        else:
            volatility = "중간"
            action = "적정 변동성"

        return {
            "atr": round(last_atr, 2),
            "atr_pct": round(atr_pct, 2),
            "volatility": volatility,
            "stop_loss_atr": round(last_atr * 2, 2),
            "verdict": volatility,
            "action": action,
        }


def analyze_atr(df: pd.DataFrame, period: int = 14) -> Dict[str, Any]:
    """ATR 분석 엔트리포인트"""
    analyzer = AtrAnalyzer(period)
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_atr(df)