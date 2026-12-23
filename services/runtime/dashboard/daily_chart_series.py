"""Small read-only OHLC adapter for the dashboard multi-timeframe chart."""
from __future__ import annotations

import re
from typing import Any, Callable

import pandas as pd


_TICKER = re.compile(r"[A-Z0-9^][A-Z0-9.^=\-]{0,19}")
_TIMEFRAMES = {"1h", "4h", "1d", "1w", "1M"}


def build_chart_series(
    ticker: str,
    *,
    timeframe: str = "1d",
    provider: Callable[[str, str, int], pd.DataFrame | None] | None = None,
    days: int = 260,
) -> dict[str, Any]:
    symbol = str(ticker or "").strip().upper()
    if not _TICKER.fullmatch(symbol):
        raise ValueError("invalid ticker")
    if timeframe not in _TIMEFRAMES:
        raise ValueError("invalid timeframe")
    if provider is None:
        from analysis.technical.data_fetcher import fetch_ohlcv
        provider = fetch_ohlcv
    fetch_days = {
        "1h": 45,
        "4h": 180,
        "1d": max(260, int(days)),
        "1w": 1600,
        # The canonical provider currently returns about five years of monthly
        # bars.  Keep its requested range bounded; a 200-month average stays
        # unavailable instead of being fabricated from insufficient history.
        "1M": 260,
    }[timeframe]
    # _KRX_6
    frame=None
    for c in ([f"{symbol}.KS",f"{symbol}.KQ",symbol] if re.fullmatch(r"\d{6}",symbol) else [symbol]):
        f=provider(c,timeframe,fetch_days)
        if f is not None and not f.empty: symbol,frame=c,f; break
    if frame is None or frame.empty:
        raise RuntimeError("prices unavailable")
    required = {"open", "high", "low", "close", "volume"}
    if not required.issubset(frame.columns):
        raise RuntimeError("prices incomplete")
    if timeframe == "4h":
        frame = frame.resample("4h").agg({
            "open": "first", "high": "max", "low": "min",
            "close": "last", "volume": "sum",
        }).dropna()
    frame = frame.sort_index()
    from scripts.chart.indicators import add_bollinger, add_ma
    indicator_frame = frame.rename(columns={key: key.capitalize() for key in required}).copy()
    indicator_frame = add_bollinger(add_ma(indicator_frame))
    output_frame = frame.tail(days)
    from analysis.technical.support_resistance import compute_support_resistance
    from analysis.technical.trendline import find_trendlines
    levels = compute_support_resistance(output_frame, timeframe=timeframe)
    raw_trendlines = find_trendlines(output_frame, window=30)
    trendlines = []
    recent_indices = list(output_frame.index[-30:])
    for line in raw_trendlines:
        x1, x2 = int(line["x1"]), int(line["x2"])
        if x1 >= len(recent_indices) or x2 >= len(recent_indices):
            continue
        trendlines.append({
            "type": line["type"],
            "x1_timestamp": pd.Timestamp(recent_indices[x1]).isoformat(),
            "y1": float(line["y1"]),
            "x2_timestamp": pd.Timestamp(recent_indices[x2]).isoformat(),
            "y2": float(line["y2"]),
        })
    rows = []
    for index, row in output_frame.iterrows():
        values = {key: float(row[key]) for key in required}
        if not all(pd.notna(value) for value in values.values()):
            continue
        stamp = pd.Timestamp(index)
        display_time = stamp.strftime("%m-%d %H:%M") if timeframe in {"1h", "4h"} else stamp.strftime("%Y-%m-%d")
        indicator_row = indicator_frame.loc[index]
        def optional_number(key: str) -> float | None:
            value = indicator_row.get(key)
            return float(value) if value is not None and pd.notna(value) else None
        rows.append({
            "date": display_time,
            "timestamp": stamp.isoformat(),
            "open": values["open"],
            "high": values["high"],
            "low": values["low"],
            "close": values["close"],
            "volume": values["volume"],
            "ma5": optional_number("MA5"),
            "ma20": optional_number("MA20"),
            "ma40": optional_number("MA40"),
            "ma200": optional_number("MA200"),
            "bb_upper": optional_number("BB_UPPER"),
            "bb_lower": optional_number("BB_LOWER"),
        })
    if len(rows) < 20:
        raise RuntimeError("not enough prices")
    return {
        "ticker": symbol,
        "timeframe": timeframe,
        "currency": "KRW" if symbol.endswith((".KS", ".KQ")) else "USD",
        "adjusted": True,
        "bars": rows,
        "overlays": {
            "support": (levels.get("support") or [])[:2],
            "resistance": (levels.get("resistance") or [])[:2],
            "trendlines": trendlines,
        },
        "data_as_of": rows[-1]["date"],
    }


def build_daily_series(
    ticker: str,
    *,
    provider: Callable[[str, str, int], pd.DataFrame | None] | None = None,
    days: int = 260,
) -> dict[str, Any]:
    """Compatibility wrapper for callers that only need daily bars."""
    return build_chart_series(ticker, timeframe="1d", provider=provider, days=days)
