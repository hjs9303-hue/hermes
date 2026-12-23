"""
structure_analyzer.py — 가격 구조 분석 부품
============================================================
깨끗한 주요 레벨(Clean Key Levels)을 자동으로 확정한다.
지지/저항 구분 없이 양방향 레벨을 탐지하여
실전 매매에 바로 활용 가능한 레벨을 제공한다.
"""
from __future__ import annotations
from typing import Dict, Any, List, Tuple
import pandas as pd
import numpy as np


class StructureAnalyzer:
    """가격 구조 분석 클래스"""
    def __init__(self, window: int = 7, tolerance: float = 0.001):
        self.window = window
        self.tolerance = tolerance

    def detect_key_levels(self, df: pd.DataFrame) -> Dict[str, Any]:
        """주요 지지/저항 레벨 탐지"""
        if df is None or len(df) < self.window * 2:
            return {"supports": [], "resistances": [], "key_levels": []}

        highs = df["high"].values
        lows = df["low"].values

        supports = []
        resistances = []

        for i in range(self.window, len(df) - self.window):
            if lows[i] == min(lows[i - self.window:i + self.window + 1]):
                supports.append(float(lows[i]))
            if highs[i] == max(highs[i - self.window:i + self.window + 1]):
                resistances.append(float(highs[i]))

        supports = sorted(set([round(s, 2) for s in supports]))
        resistances = sorted(set([round(r, 2) for r in resistances]))

        return {
            "supports": supports[-5:],
            "resistances": resistances[-5:],
            "key_levels": supports + resistances,
        }

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        if df is None or len(df) < 14:
            return {"verdict": "데이터 부족", "action": "데이터 확인"}

        levels = self.detect_key_levels(df)
        curr_price = float(df["close"].iloc[-1])

        nearest_support = None
        nearest_resistance = None

        for s in reversed(levels["supports"]):
            if s < curr_price:
                nearest_support = s
                break

        for r in levels["resistances"]:
            if r > curr_price:
                nearest_resistance = r
                break

        if nearest_support and nearest_resistance:
            distance_s = curr_price - nearest_support
            distance_r = nearest_resistance - curr_price
            if distance_s > distance_r:
                verdict = "상방 저항 테스트"
                action = "📈 저항 돌파 주시"
            else:
                verdict = "하방 지지 테스트"
                action = "📉 지지 이탈 주시"
        elif nearest_support:
            verdict = "지지 위"
            action = "하방 지지 확인"
        elif nearest_resistance:
            verdict = "저항 위"
            action = "상방 돌파 주시"
        else:
            verdict = "레벨 없음"
            action = "관망"

        return {
            "supports": levels["supports"],
            "resistances": levels["resistances"],
            "nearest_support": nearest_support,
            "nearest_resistance": nearest_resistance,
            "current_price": curr_price,
            "verdict": verdict,
            "action": action,
        }


def analyze_structure(df: pd.DataFrame) -> Dict[str, Any]:
    """가격 구조 분석 엔트리포인트"""
    analyzer = StructureAnalyzer()
    return analyzer.analyze(df)

def analyze(df: pd.DataFrame, indicators: Dict[str, Any] = None) -> Dict[str, Any]:
    return analyze_structure(df)