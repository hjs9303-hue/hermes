"""Canonical market data collector with freshness metadata."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import yfinance as yf
import pandas as pd


@dataclass
class MarketDataPoint:
    symbol: str
    price: float | None = None
    volume: int | None = None
    collected_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source: str = "yfinance"
    source_time: str | None = None
    latency_ms: int | None = None
    status: str = "ok"
    previous: float | None = None
    change: float | None = None
    change_pct: float | None = None


def collect(symbol: str, period: str = "5d", interval: str = "1d") -> dict[str, Any]:
    try:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period=period, interval=interval)
        if hist is None or hist.empty:
            return {"data": None, "meta": {"symbol": symbol, "status": "empty", "source": "yfinance"}}
        hist = hist.rename(columns={c: c.lower() for c in hist.columns})
        # yfinance can include an incomplete current bar with NaN close; use last valid close instead.
        valid = hist.dropna(subset=["close"])
        if valid.empty:
            return {"data": None, "meta": {"symbol": symbol, "status": "no_valid_close", "source": "yfinance"}}
        latest = valid.iloc[-1]
        prev = valid.iloc[-2] if len(valid) > 1 else None
        price = float(latest["close"]) if "close" in latest else None
        previous = float(prev["close"]) if prev is not None and "close" in prev else None
        change = (price - previous) if price is not None and previous is not None else None
        change_pct = (change / previous * 100) if change is not None and previous not in (None, 0) else None
        point = MarketDataPoint(
            symbol=symbol,
            price=price,
            volume=int(latest["volume"]) if "volume" in latest else None,
            source="yfinance",
            source_time=datetime.now(timezone.utc).isoformat() if hasattr(hist.index[-1], 'to_pydatetime') else None,
            previous=previous,
            change=change,
            change_pct=change_pct,
            status="ok",
        )
        return {
            "data": point,
            "df": hist,
            "meta": {
                "symbol": symbol,
                "period": period,
                "interval": interval,
                "source": "yfinance",
                "collected_at": point.collected_at,
                "status": "ok",
                "bars": len(hist),
            },
        }
    except Exception as e:
        return {"data": None, "meta": {"symbol": symbol, "status": f"error: {e}", "source": "yfinance"}}


def collect_batch(symbols: list[str], period: str = "5d", interval: str = "1d") -> dict[str, dict[str, Any]]:
    result = {}
    for sym in symbols:
        result[sym] = collect(sym, period=period, interval=interval)
    return result
