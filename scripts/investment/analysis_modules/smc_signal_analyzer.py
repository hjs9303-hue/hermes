"""
smc_signal_analyzer.py — SMC 시그널 분석 부품
============================================================
SMC(Market Structure)의 핵심 시그널을 분류하고 신뢰도를 평가한다.
ICT 패턴: BOS(구조변화), Order Block, Fair Value Gap, Liquidity
"""
from __future__ import annotations
from typing import Dict, Any, List
import pandas as pd
import numpy as np


class SmcSignalAnalyzer:
    """SMC 시그널 분석 클래스"""
    def detect_bos(self, df: pd.DataFrame, lookback: int = 5) -> Dict[str, Any]:
        """Break of Structure (구조변화) 탐지"""
        if df is None or len(df) < lookback + 1:
            return {"type": "none", "confidence": 0}
        last = df.iloc[-1]
        prev = df.iloc[-2]
        prev_low = float(prev["low"])
        curr_high = float(last["high"])
        if curr_high > prev_low:
            return {"type": "bullish_bos", "confidence": 70, "price": curr_high, "description": "상방 구조변화 (Bullish BOS)"}
        prev_high = float(prev["high"])
        curr_low = float(last["low"])
        if curr_low < prev_high:
            return {"type": "bearish_bos", "confidence": 70, "price": curr_low, "description": "하방 구조변화 (Bearish BOS)"}
        return {"type": "none", "confidence": 0}

    def detect_order_block(self, df: pd.DataFrame, lookback: int = 5) -> Dict[str, Any]:
        """Order Block 탐지"""
        if df is None or len(df) < lookback:
            return {"type": "none", "confidence": 0}
        last = df.iloc[-1]
        prev = df.iloc[-2]
        if prev["high"] < last["low"]:
            return {"type": "bullish_ob", "confidence": 60, "price": float(prev["high"]), "description": "상방 Order Block"}
        if prev["low"] > last["high"]:
            return {"type": "bearish_ob", "confidence": 60, "price": float(prev["low"]), "description": "하방 Order Block"}
        return {"type": "none", "confidence": 0}

    def detect_fvg(self, df: pd.DataFrame, window: int = 3) -> Dict[str, Any]:
        """Fair Value Gap 탐지"""
        if df is None or len(df) < window + 2:
            return {"type": "none", "confidence": 0}
        last = df.iloc[-1]
        prev = df.iloc[-2]
        if prev["low"] > last["high"]:
            return {"type": "bullish_fvg", "confidence": 65, "price": float(prev["low"]), "description": "상방 FVG (Buy the dip)"}
        if prev["high"] < last["low"]:
            return {"type": "bearish_fvg", "confidence": 65, "price": float(prev["high"]), "description": "하방 FVG (Sell the rip)"}
        return {"type": "none", "confidence": 0}

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < 10:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}
        bos = self.detect_bos(df)
        ob = self.detect_order_block(df)
        fvg = self.detect_fvg(df)
        total_conf = bos["confidence"] + ob["confidence"] + fvg["confidence"]
        if total_conf >= 150:
            verdict = "강한 신호"
            action = "🔥 강한 매매 기회"
        elif total_conf >= 100:
            verdict = "중간 신호"
            action = "⚠️ 조건부 매매 가능"
        else:
            verdict = "약한 신호"
            action = "관망"
        return {
            "bos": bos,
            "order_block": ob,
            "fvg": fvg,
            "total_confidence": total_conf,
            "verdict": verdict,
            "action": action,
        }


def analyze_smc_signal(df: pd.DataFrame) -> Dict[str, Any]:
    """SMC 시그널 분석 엔트리포인트"""
    analyzer = SmcSignalAnalyzer()
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_smc_signal(df)