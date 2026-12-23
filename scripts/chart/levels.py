from __future__ import annotations

from typing import Any

from analysis.technical.support_resistance import compute_support_resistance as _compute


def compute_levels(df: Any, timeframe: str = "1d") -> dict[str, Any]:
    return _compute(df, timeframe=timeframe)
