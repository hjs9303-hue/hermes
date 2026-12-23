"""차트 지표 모듈 (engine_v3.py에서 분리)"""
from __future__ import annotations

import numpy as np
import pandas as pd


def add_heikin_ashi(df: pd.DataFrame) -> pd.DataFrame:
    ha = pd.DataFrame(index=df.index)
    ha["Close"] = (df["Open"] + df["High"] + df["Low"] + df["Close"]) / 4
    open_vals = pd.Series(index=df.index, dtype="float64")
    open_vals.iloc[0] = (df["Open"].iloc[0] + df["Close"].iloc[0]) / 2
    for i in range(1, len(df)):
        open_vals.iloc[i] = (open_vals.iloc[i - 1] + ha["Close"].iloc[i - 1]) / 2
    ha["Open"] = open_vals
    ha["High"] = ha[["Open", "Close"]].join(df["High"]).max(axis=1)
    ha["Low"] = ha[["Open", "Close"]].join(df["Low"]).min(axis=1)
    return ha


def add_ma(df: pd.DataFrame) -> pd.DataFrame:
    df["MA5"] = df["Close"].rolling(5).mean()
    df["MA20"] = df["Close"].rolling(20).mean()
    df["MA40"] = df["Close"].rolling(40).mean()
    df["MA200"] = df["Close"].rolling(200).mean()
    return df


def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    delta = df["Close"].diff()
    gain = delta.where(delta > 0, 0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    df["RSI"] = 100 - (100 / (1 + rs))
    return df


def add_bollinger(df: pd.DataFrame, period: int = 20, std: int = 2) -> pd.DataFrame:
    df["BB_MID"] = df["Close"].rolling(period).mean()
    df["BB_STD"] = df["Close"].rolling(period).std()
    df["BB_UPPER"] = df["BB_MID"] + std * df["BB_STD"]
    df["BB_LOWER"] = df["BB_MID"] - std * df["BB_STD"]
    return df


def add_macd(df: pd.DataFrame) -> pd.DataFrame:
    ema12 = df["Close"].ewm(span=12, adjust=False).mean()
    ema26 = df["Close"].ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["MACD_HIST"] = df["MACD"] - df["MACD_SIGNAL"]
    return df


def add_buy_sell_signals(df: pd.DataFrame) -> pd.DataFrame:
    df["BUY_SIGNAL"] = np.nan
    df["SELL_SIGNAL"] = np.nan
    buy = (df["MA5"] > df["MA20"]) & (df["MA5"].shift(1) <= df["MA20"].shift(1))
    sell = (df["MA5"] < df["MA20"]) & (df["MA5"].shift(1) >= df["MA20"].shift(1))
    df.loc[buy, "BUY_SIGNAL"] = df.loc[buy, "Low"] * 0.975
    df.loc[sell, "SELL_SIGNAL"] = df.loc[sell, "High"] * 1.025
    return df


def find_support_resistance(df: pd.DataFrame, window: int = 20):
    supports = []
    resistances = []
    for i in range(window, len(df) - window):
        if df["Low"].iloc[i] == df["Low"].iloc[i - window : i + window].min():
            supports.append((df.index[i], df["Low"].iloc[i]))
        if df["High"].iloc[i] == df["High"].iloc[i - window : i + window].max():
            resistances.append((df.index[i], df["High"].iloc[i]))
    supports = list({p[1]: p for p in supports}.values())[:3]
    resistances = list({p[1]: p for p in resistances}.values())[:3]
    return supports, resistances


def compute(df: pd.DataFrame, timeframe: str = "1d") -> dict:
    """chart_image.py 호환 래퍼 — add_* 함수들을 dict로 반환."""
    result = {}
    for fn_name in ["add_ma", "add_rsi", "add_bollinger", "add_macd",
                    "add_buy_sell_signals", "add_heikin_ashi"]:
        fn = globals().get(fn_name)
        if fn:
            try:
                out = fn(df.copy())
                for col in out.columns:
                    if col not in df.columns:
                        result[col] = out[col]
            except Exception:
                pass
    return result