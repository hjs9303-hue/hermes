"""
fvg_analyzer.py — Fair Value Gap (FVG) 분석 부품
============================================================
FVG는 Price Action의 불균형 구간으로, 차트상 빈 공간이 미래 프라임 존이 된다.
본 패키지의 ICT/FVG/이평/RSI/파동/볼밴/MACD 부품들과 조립 가능하다.
"""
from __future__ import annotations
from typing import Dict, Any, List
import pandas as pd
import numpy as np


def find_fvg_zones(df: pd.DataFrame, window: int = 3) -> Dict[str, Any]:
    """FVG 존 탐색"""
    if len(df) < window + 2:
        return {"unfilled": [], "filled": [], "count": 0}

    fvgs = []
    for i in range(window, len(df) - 1):
        prev_high = float(df["high"].iloc[i - window])
        curr_low = float(df["low"].iloc[i])
        if curr_low > prev_high:
            fvgs.append({
                "top": prev_high,
                "bottom": curr_low,
                "start_idx": i - window,
                "end_idx": i,
                "status": "unfilled",
            })
        elif prev_high > curr_low:
            fvgs.append({
                "top": prev_high,
                "bottom": curr_low,
                "start_idx": i - window,
                "end_idx": i,
                "status": "filled",
            })

    unfilled = [f for f in fvgs if f["status"] == "unfilled"]
    return {"unfilled": unfilled, "count": len(unfilled)}


def analyze_fvg(df: pd.DataFrame, indicators: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """FVG 분석 외부 진입점"""
    return FvgAnalyzer().analyze(df, indicators)


class FvgAnalyzer:
    """FVG 분석"""

    def analyze(self, df: pd.DataFrame, indicators: Dict[str, Any] | None = None) -> Dict[str, Any]:
        zones = find_fvg_zones(df)
        verdict = "롱 관망" if zones["unfilled"] else "FVG 미존재"
        return {"fvg_zones": zones, "verdict": verdict, "action": "FVG 존 대기"}


if __name__ == "__main__":
    import argparse, json
    parser = argparse.ArgumentParser(description="FVG 분석 부품")
    parser.add_argument("--ticker", default="BTC")
    parser.add_argument("--df-path", default=None)
    args = parser.parse_args()

    if args.df_path:
        df = pd.read_csv(args.df_path, parse_dates=["datetime"])
    else:
        dates = pd.date_range(end=pd.Timestamp.now(), periods=100, freq="1h")
        np.random.seed(42)
        prices = 100000 + np.cumsum(np.random.randn(100) * 500)
        df = pd.DataFrame({"datetime": dates, "close": prices, "high": prices + 200, "low": prices - 200, "volume": np.random.randint(100, 1000, 100)})

    result = analyze_fvg(df)
    print(json.dumps(result, ensure_ascii=False, indent=2))