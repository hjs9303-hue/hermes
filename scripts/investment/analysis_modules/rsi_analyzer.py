"""
rsi_analyzer.py — RSI 분석 부품
============================================================
RSI 과매수/과매도, 다이버전스, 시그널 라인 크로스를 분석한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd


class RsiAnalyzer:
    """RSI 분석 클래스"""
    def __init__(self, period: int = 14):
        self.period = period

    def calc_rsi(self, df: pd.DataFrame) -> pd.Series:
        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0).rolling(window=self.period).mean()
        loss = -delta.where(delta < 0, 0).rolling(window=self.period).mean()
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    def detect_divergence(self, df: pd.DataFrame, rsi: pd.Series) -> str:
        if len(rsi) < 2 or len(df) < 2:
            return "none"
        last_price = df["close"].iloc[-1]
        prev_price = df["close"].iloc[-2]
        last_rsi = rsi.iloc[-1]
        prev_rsi = rsi.iloc[-2]
        if last_price > prev_price and last_rsi < prev_rsi:
            return "bearish"
        elif last_price < prev_price and last_rsi > prev_rsi:
            return "bullish"
        return "none"

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < self.period + 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}
        rsi = self.calc_rsi(df)
        last_rsi = float(rsi.iloc[-1]) if not pd.isna(rsi.iloc[-1]) else 50
        if last_rsi >= 70:
            verdict = "과매수"
            action = "⚠️ 과매수 영역 - 반전/조정 주의"
        elif last_rsi <= 30:
            verdict = "과매도"
            action = "💡 과매도 영역 - 반전 기회"
        else:
            verdict = "중립"
            action = "관망 - RSI 중립 구간"
        div = self.detect_divergence(df, rsi)
        return {
            "rsi": round(last_rsi, 2),
            "period": self.period,
            "divergence": div,
            "verdict": verdict,
            "action": action,
        }


def analyze_rsi(df: pd.DataFrame, period: int = 14) -> Dict[str, Any]:
    """RSI 분석 엔트리포인트"""
    analyzer = RsiAnalyzer(period)
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_rsi(df)