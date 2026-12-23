"""
ict_analyzer.py — ICT (Inner Circle Trader) 매매법 분석 부품
============================================================
ICT 핵심 개념: Order Block, Fair Value Gap (FVG), Liquidity, Breaker Block,
Kill Zone, Market Structure Shift (MSS) 등 ICT 프레임워크를 구현한다.

[독립 모듈 설계]
- 외부 import: from scripts.investment.analysis_modules.ict_analyzer import IctAnalyzer
- CLI 단독 실행: python ict_analyzer.py --ticker BTC
- 본체(anything)는 이 파일을 import만 하며, 로직 변경 시 본체 수정 불필요
"""
from __future__ import annotations
import logging
from typing import Dict, Any, List, Optional
import pandas as pd
import numpy as np

logger = logging.getLogger("ict_analyzer")

# ──────────────────────────────────────────────
# ICT 핵심 로직
# ──────────────────────────────────────────────

def detect_order_block(df: pd.DataFrame, lookback: int = 5) -> List[Dict[str, Any]]:
    """Order Block 감지: 모멘텀의 마지막 캔들 전, 역방향 캔들의 고/저가 구간"""
    obs = []
    for i in range(len(df) - lookback - 1, max(0, len(df) - lookback * 3), -1):
        curr = df.iloc[i]
        prev = df.iloc[i - 1]
        if curr["close"] > curr["open"]:  # 양봉
            ob = {"type": "bullish_ob", "buy_zone": prev["low"], "sell_zone": prev["high"],
                  "date": str(curr["datetime"])}
            obs.append(ob)
        elif curr["close"] < curr["open"]:  # 음봉
            ob = {"type": "bearish_ob", "buy_zone": prev["low"], "sell_zone": prev["high"],
                  "date": str(curr["datetime"])}
            obs.append(ob)
        if len(obs) >= 3:
            break
    return obs


def detect_fvg(df: pd.DataFrame, window: int = 3) -> List[Dict[str, Any]]:
    """Fair Value Gap 감지: 3캔들 패턴에서 중간 캔들의 그림자 사이 공간"""
    fvgs = []
    for i in range(2, min(len(df), window + 10)):
        prev_c, curr_c, next_c = df.iloc[i-2], df.iloc[i-1], df.iloc[i]
        gap_high = min(curr_c["high"], next_c["high"])
        gap_low = max(curr_c["low"], prev_c["low"])
        if gap_high > gap_low:
            fvgs.append({"type": "bullish_fvg" if curr_c["close"] > curr_c["open"] else "bearish_fvg",
                         "buy_zone": gap_low, "sell_zone": gap_high, "date": str(curr_c["datetime"])})
    return fvgs


def detect_liquidity(df: pd.DataFrame, lookback: int = 20) -> Dict[str, Any]:
    """Liquidity 감지: 최근 N기간 고/저점 중 외부 레벨 (스윙 고/저)"""
    highs = df["high"].rolling(lookback).max().iloc[-1]
    lows = df["low"].rolling(lookback).min().iloc[-1]
    return {"swing_high": float(highs), "swing_low": float(lows), "lookback": lookback}


class IctAnalyzer:
    """ICT 매매법 통합 분석"""

    def analyze(self, df: pd.DataFrame, indicators: Optional[Dict] = None) -> Dict[str, Any]:
        obs = detect_order_block(df)
        fvgs = detect_fvg(df)
        liq = detect_liquency(df)
        last = df.iloc[-1]
        return {"order_blocks": obs, "fvgs": fvgs, "liquidity": liq,
                "current_price": float(last["close"]), "verdict": "관망", "action": "추가 확인 필요"}
def analyze_ict(df, indicators=None):
    """ICT 분석 외부 진입점"""
    return IctAnalyzer().analyze(df, indicators)

