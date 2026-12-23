from __future__ import annotations

from typing import Any
import pandas as pd

from analysis.technical.telegram_chart_handler import _fetch_ohlcv


def fetch(symbol: str, timeframe: str = "1d", days: int = 180) -> pd.DataFrame | None:
    return _fetch_ohlcv(symbol, timeframe=timeframe, days=days)
