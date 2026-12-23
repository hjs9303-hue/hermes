"""차트 패턴/신호 부품 모듈 (engine_v3.py에서 분리)"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def detect_cup_and_handle(df: pd.DataFrame) -> list[dict]:
    """컵앤핸들 패턴 감지"""
    signals = []
    if len(df) < 40:
        return signals

    highs = df["High"].values
    lows = df["Low"].values
    closes = df["Close"].values
    indices = df.index

    recent = df.iloc[-40:]
    cup_low = recent["Low"].min()
    cup_high_left = recent["High"].iloc[:20].max()
    cup_high_right = recent["High"].iloc[-20:].max()

    if cup_high_left > 0 and abs(cup_high_left - cup_high_right) / cup_high_left < 0.05:
        handle_low = recent["Low"].iloc[-10:].min()
        handle_high = recent["High"].iloc[-10:].max()

        if handle_high < cup_high_left * 0.98 and handle_low > cup_low * 1.02:
            signals.append({
                "type": "컵앤핸들",
                "index": indices[-1],
                "cup_low": float(cup_low),
                "cup_high": float(cup_high_left),
                "handle_low": float(handle_low),
                "handle_high": float(handle_high),
                "target": float(cup_high_left + (cup_high_left - cup_low)),
            })

    return signals


def detect_channel(df: pd.DataFrame) -> dict:
    """상승/하락 채널 감지"""
    if len(df) < 30:
        return {}

    recent = df.iloc[-30:]
    highs = recent["High"].values
    lows = recent["Low"].values
    indices = recent.index

    x = np.arange(len(highs))
    high_slope, high_intercept = np.polyfit(x, highs, 1)
    low_slope, low_intercept = np.polyfit(x, lows, 1)

    high_line = high_slope * x + high_intercept
    low_line = low_slope * x + low_intercept

    channel_width = np.mean(high_line - low_line)

    if high_slope > 0.01 and low_slope > 0.01:
        channel_type = "상승채널"
    elif high_slope < -0.01 and low_slope < -0.01:
        channel_type = "하락채널"
    else:
        channel_type = "횡보채널"

    return {
        "type": channel_type,
        "upper": high_line.tolist(),
        "lower": low_line.tolist(),
        "width": float(channel_width),
        "high_slope": float(high_slope),
        "low_slope": float(low_slope),
        "upper_line": float(high_line[-1]),
        "lower_line": float(low_line[-1]),
        "indices": indices.tolist(),
    }


def detect_retest(df: pd.DataFrame) -> list[dict]:
    """재테스트 패턴 감지"""
    signals = []
    if len(df) < 20:
        return signals

    closes = df["Close"].values
    highs = df["High"].values
    lows = df["Low"].values
    indices = df.index

    for i in range(2, len(df) - 2):
        if highs[i] >= highs[i - 1] and highs[i] >= highs[i + 1]:
            if i >= 5 and i < len(df) - 5:
                prev_highs = [highs[j] for j in range(i - 5, i)]
                if prev_highs and highs[i] >= max(prev_highs) * 0.98:
                    signals.append({
                        "type": "재테스트",
                        "index": indices[i],
                        "price": float(highs[i]),
                        "previous_high": float(max(prev_highs)),
                    })

        if lows[i] <= lows[i - 1] and lows[i] <= lows[i + 1]:
            if i >= 5 and i < len(df) - 5:
                prev_lows = [lows[j] for j in range(i - 5, i)]
                if prev_lows and lows[i] <= min(prev_lows) * 1.02:
                    signals.append({
                        "type": "재테스트",
                        "index": indices[i],
                        "price": float(lows[i]),
                        "previous_low": float(min(prev_lows)),
                    })

    return signals


def detect_hammer(df: pd.DataFrame) -> list[dict]:
    """해머 패턴 감지"""
    signals = []
    if len(df) < 20:
        return signals

    for i in range(len(df)):
        row = df.iloc[i]
        body = abs(row["Close"] - row["Open"])
        upper = row["High"] - max(row["Open"], row["Close"])
        lower = min(row["Open"], row["Close"]) - row["Low"]

        if body > 0 and lower > body * 2 and upper < body * 0.5:
            signals.append({
                "type": "해머",
                "index": df.index[i],
                "price": float(row["Close"]),
                "body": float(body),
                "lower_shadow": float(lower),
            })

    return signals


def detect_rsi_divergence(df: pd.DataFrame, period: int = 14) -> list[dict]:
    """RSI 다이버전스 감지"""
    signals = []
    if len(df) < period + 5:
        return signals

    closes = df["Close"].values
    delta = np.diff(closes, prepend=closes[0])
    gains = np.where(delta > 0, delta, 0)
    losses = np.where(delta < 0, -delta, 0)

    rsi_values = np.zeros(len(closes))
    for i in range(period, len(closes)):
        avg_gain = np.mean(gains[i - period:i])
        avg_loss = np.mean(losses[i - period:i])
        if avg_loss == 0:
            rsi_values[i] = 100
        else:
            rs = avg_gain / avg_loss
            rsi_values[i] = 100 - 100 / (1 + rs)

    for i in range(period + 2, len(df) - 2):
        if rsi_values[i] > 70 and rsi_values[i - 1] < rsi_values[i - 2]:
            if closes[i] > closes[i - 1] and closes[i - 1] <= closes[i - 2]:
                signals.append({
                    "type": "bullish_divergence",
                    "index": df.index[i],
                    "rsi": float(rsi_values[i]),
                    "price": float(closes[i]),
                })
        elif rsi_values[i] < 30 and rsi_values[i - 1] > rsi_values[i - 2]:
            if closes[i] < closes[i - 1] and closes[i - 1] >= closes[i - 2]:
                signals.append({
                    "type": "bearish_divergence",
                    "index": df.index[i],
                    "rsi": float(rsi_values[i]),
                    "price": float(closes[i]),
                })

    return signals


def find_trendlines(df: pd.DataFrame, window: int = 30) -> list[dict]:
    """트렌드라인 탐지"""
    lines = []
    if len(df) < window:
        return lines

    recent = df.iloc[-window:]
    highs = recent["High"].values
    lows = recent["Low"].values
    indices = np.arange(len(recent))

    for i in range(len(recent) - 2):
        for j in range(i + 1, len(recent) - 1):
            if highs[i] == highs[j]:
                slope = 0.0
            else:
                slope = (highs[j] - highs[i]) / (j - i)
            if abs(slope) < 0.02:
                valid = True
                for k in range(j + 1, len(recent)):
                    expected = highs[i] + slope * (k - i)
                    if highs[k] > expected + 0.5:
                        valid = False
                        break
                if valid:
                    lines.append({
                        "type": "resistance",
                        "points": [int(indices[i]), int(indices[j])],
                        "price": float(highs[i]),
                        "slope": float(slope),
                    })

    return lines


def add_trendline_overlays(ax, df, lines: list[dict]):
    """축에 트렌드라인 오버레이"""
    if not lines:
        return
    for line in lines[-5:]:
        if line["type"] == "resistance":
            ax.axhline(y=line["price"], color="red", linestyle="--", alpha=0.5, linewidth=1)
        else:
            ax.axhline(y=line["price"], color="green", linestyle="--", alpha=0.5, linewidth=1)


def add_pattern_overlays(ax, df, patterns: list[dict]):
    """패턴 신호 오버레이"""
    if not patterns:
        return
    for p in patterns[-10:]:
        if p.get("type") == "컵앤핸들":
            ax.annotate("CH", xy=(0, p["cup_high"]), fontsize=8, color="purple", alpha=0.7)
        elif p.get("type") == "재테스트":
            ax.annotate("RT", xy=(0, p["price"]), fontsize=8, color="orange", alpha=0.7)
        elif p.get("type") == "해머":
            ax.annotate("HAM", xy=(0, p["price"]), fontsize=8, color="blue", alpha=0.7)