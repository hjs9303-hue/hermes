"""Single realtime info hub: standardize, validate, expose market data."""
from __future__ import annotations

from typing import Any
from datetime import datetime, timezone
import pandas as pd

from realtime.market_data import collect, collect_batch, MarketDataPoint
from realtime.db import save_market_data, ensure_table


class RealtimeHub:
    def __init__(self):
        self._cache: dict[str, dict[str, Any]] = {}
        self._subscribers: list[Any] = []
        ensure_table()

    def get(self, symbol: str, period: str = "5d", interval: str = "1d", refresh: bool = False) -> dict[str, Any]:
        key = f"{symbol}:{period}:{interval}"
        if key not in self._cache or refresh:
            result = collect(symbol, period=period, interval=interval)
            self._cache[key] = result
            data = result.get("data")
            if isinstance(data, MarketDataPoint):
                save_market_data(data, period=period, interval=interval)
            self._notify(symbol, result)
        return self._cache[key]

    def batch(self, symbols: list[str], period: str = "5d", interval: str = "1d") -> dict[str, dict[str, Any]]:
        to_fetch = [s for s in symbols if s not in self._cache]
        if to_fetch:
            batch = collect_batch(to_fetch, period=period, interval=interval)
            self._cache.update(batch)
            for sym, result in batch.items():
                data = result.get("data")
                if isinstance(data, MarketDataPoint):
                    save_market_data(data, period=period, interval=interval)
                self._notify(sym, result)
        return {s: self._cache.get(s, {"data": None, "meta": {"status": "missing"}}) for s in symbols}

    def status(self) -> dict[str, Any]:
        return {
            "cached": len(self._cache),
            "freshness": {
                k: v.get("meta", {}).get("collected_at")
                for k, v in list(self._cache.items())[:10]
            },
        }

    def subscribe(self, callback):
        self._subscribers.append(callback)

    def _notify(self, symbol: str, result: dict[str, Any]):
        for cb in self._subscribers:
            try:
                cb(symbol, result)
            except Exception:
                pass


hub = RealtimeHub()


def get_realtime(symbol: str, period: str = "5d", interval: str = "1d", refresh: bool = False) -> dict[str, Any]:
    return hub.get(symbol, period=period, interval=interval, refresh=refresh)


def get_batch_realtime(symbols: list[str], period: str = "5d", interval: str = "1d") -> dict[str, dict[str, Any]]:
    return hub.batch(symbols, period=period, interval=interval)


def get_dataframe(symbol: str, period: str = "5d", interval: str = "1d") -> pd.DataFrame | None:
    result = get_realtime(symbol, period=period, interval=interval)
    df = result.get("df") if isinstance(result, dict) else None
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] if c[0] else c[1] for c in df.columns]
    return df.rename(columns={c: c.lower() for c in df.columns if isinstance(c, str)}).copy()


def get_price(symbol: str) -> float | None:
    result = get_realtime(symbol, period="5d", interval="1d")
    data = result.get("data") if isinstance(result, dict) else None
    if hasattr(data, "price") and data.price is not None:
        return float(data.price)
    df = result.get("df") if isinstance(result, dict) else None
    if isinstance(df, pd.DataFrame) and not df.empty and "close" in df.columns:
        return float(df["close"].iloc[-1])
    return None
