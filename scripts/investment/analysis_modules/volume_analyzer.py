"""
volume_analyzer.py — 거래량 분석 부품
============================================================
거래량 확인, 이상 거래량, OBV, Volume Profile 기반 거래량 분석을 수행한다.
"""
from __future__ import annotations
from typing import Dict, Any
import pandas as pd
import numpy as np


class VolumeAnalyzer:
    """거래량 분석 클래스"""
    def calc_obv(self, df: pd.DataFrame) -> pd.Series:
        """OBV(On Balance Volume) 계산"""
        obv = pd.Series(0, index=df.index)
        for i in range(1, len(df)):
            if df["close"].iloc[i] > df["close"].iloc[i - 1]:
                obv.iloc[i] = obv.iloc[i - 1] + df["volume"].iloc[i]
            elif df["close"].iloc[i] < df["close"].iloc[i - 1]:
                obv.iloc[i] = obv.iloc[i - 1] - df["volume"].iloc[i]
            else:
                obv.iloc[i] = obv.iloc[i - 1]
        return obv

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < 5:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        last_vol = float(df["volume"].iloc[-1])
        avg_vol = float(df["volume"].mean())
        vol_ratio = last_vol / avg_vol if avg_vol > 0 else 0

        obv = self.calc_obv(df)
        last_obv = float(obv.iloc[-1])

        if vol_ratio > 2:
            verdict = "이상 거래량 (급증)"
            action = "🔥 대량 거래 - 추세 확인 필요"
        elif vol_ratio > 1.5:
            verdict = "거래량 증가"
            action = "📈 거래량 확대 - 추세 지속 가능"
        elif vol_ratio < 0.5:
            verdict = "거래량 감소"
            action = "💤 거래량 부족 - 주의"
        else:
            verdict = "적정 거래량"
            action = "관망"

        return {
            "volume": last_vol,
            "avg_volume": round(avg_vol, 0),
            "volume_ratio": round(vol_ratio, 2),
            "obv": round(last_obv, 0),
            "verdict": verdict,
            "action": action,
        }


def analyze_volume(df: pd.DataFrame) -> Dict[str, Any]:
    """거래량 분석 엔트리포인트"""
    analyzer = VolumeAnalyzer()
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_volume(df)