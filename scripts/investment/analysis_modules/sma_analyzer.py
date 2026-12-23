"""
sma_analyzer.py — SMA(이동평균) 분석 부품
============================================================
SMA 20/50/100/200 기반 크로스오버, 골든/데드크로스, 이평 이탈을 분석한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd


class SmaAnalyzer:
    """SMA 분석 클래스"""
    def calc_sma(self, df: pd.DataFrame, period: int = 20) -> pd.Series:
        """SMA 계산"""
        return df["close"].rolling(window=period).mean()

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < 20:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        sma20 = self.calc_sma(df, 20)
        sma50 = self.calc_sma(df, 50) if len(df) >= 50 else None
        sma200 = self.calc_sma(df, 200) if len(df) >= 200 else None

        last_close = float(df["close"].iloc[-1])
        last_sma20 = float(sma20.iloc[-1])

        if sma50 is not None:
            last_sma50 = float(sma50.iloc[-1])
            if last_sma20 > last_sma50:
                cross = "정배열 (골든크로스)"
            else:
                cross = "역배열 (데드크로스)"
        else:
            cross = "SMA50 데이터 부족"

        if last_close > last_sma20:
            position = "SMA20 상방"
            verdict = "롱"
        else:
            position = "SMA20 하방"
            verdict = "숏"

        return {
            "sma20": round(last_sma20, 2),
            "sma50": round(float(sma50.iloc[-1]), 2) if sma50 is not None else None,
            "sma200": round(float(sma200.iloc[-1]), 2) if sma200 is not None else None,
            "current_price": last_close,
            "cross": cross,
            "position": position,
            "verdict": verdict,
            "action": f"SMA {cross} | {position}",
        }


def analyze_sma(df: pd.DataFrame) -> Dict[str, Any]:
    """SMA 분석 엔트리포인트"""
    analyzer = SmaAnalyzer()
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_sma(df)