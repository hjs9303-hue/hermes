"""
macd_analyzer.py — MACD 분석 부품
============================================================
MACD 라인/시그널/히스토그램 기반 모멘텀, 크로스, 다이버전스를 분석한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd


class MacdAnalyzer:
    """MACD 분석 클래스"""
    def __init__(self, fast: int = 12, slow: int = 26, signal: int = 9):
        self.fast = fast
        self.slow = slow
        self.signal = signal

    def calc_macd(self, df: pd.DataFrame) -> pd.DataFrame:
        ema_fast = df["close"].ewm(span=self.fast, adjust=False).mean()
        ema_slow = df["close"].ewm(span=self.slow, adjust=False).mean()
        macd = ema_fast - ema_slow
        signal_line = macd.ewm(span=self.signal, adjust=False).mean()
        hist = macd - signal_line

        result = df.copy()
        result["macd"] = macd
        result["macd_signal"] = signal_line
        result["macd_hist"] = hist
        return result

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < self.slow + 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        result_df = self.calc_macd(df)
        last_macd = float(result_df["macd"].iloc[-1])
        last_signal = float(result_df["macd_signal"].iloc[-1])
        last_hist = float(result_df["macd_hist"].iloc[-1])
        prev_hist = float(result_df["macd_hist"].iloc[-2])

        cross = "유지"
        if last_hist > 0 and prev_hist <= 0:
            cross = "골든크로스 (매수)"
        elif last_hist < 0 and prev_hist >= 0:
            cross = "데드크로스 (매도)"

        if last_macd > last_signal and cross == "골든크로스 (매수)":
            verdict = "강한 매수 신호"
            action = "📈 MACD 골든크로스 + 시그널 상방"
        elif last_macd < last_signal and cross == "데드크로스 (매도)":
            verdict = "강한 매도 신호"
            action = "📉 MACD 데드크로스 + 시그널 하방"
        elif last_macd > last_signal:
            verdict = "매수 모멘텀"
            action = "상방 추세 유지"
        elif last_macd < last_signal:
            verdict = "매도 모멘텀"
            action = "하방 추세 유지"
        else:
            verdict = "중립"
            action = "관망"

        return {
            "macd": round(last_macd, 4),
            "signal": round(last_signal, 4),
            "histogram": round(last_hist, 4),
            "cross": cross,
            "verdict": verdict,
            "action": action,
        }


def analyze_macd(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9) -> Dict[str, Any]:
    """MACD 분석 엔트리포인트"""
    analyzer = MacdAnalyzer(fast, slow, signal)
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_macd(df)