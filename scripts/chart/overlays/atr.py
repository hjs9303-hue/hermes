"""ATR volatility overlay."""
from __future__ import annotations

from typing import Any
import numpy as np
from chart.overlays.base import korean_fontprops


def add_atr(ax_price, df, atr: dict[str, Any] | None, dark: bool = False):
    if not atr:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    current = atr.get("current")
    bands = atr.get("bands") or {}
    upper = bands.get("upper")
    lower = bands.get("lower")
    mid = bands.get("mid")
    n = len(df)

    def _plot_series(values, color, label, lw=1.0):
        arr = np.asarray(values, dtype=float)
        if arr.size != n:
            return
        valid = np.isfinite(arr)
        if not valid.any():
            return
        ax_price.plot(np.arange(n)[valid], arr[valid], color=color, linewidth=lw, alpha=0.7, label=label)

    _plot_series(upper, "#FF5252", "ATR 상단")
    _plot_series(mid, "#FFA726", "ATR 중간")
    _plot_series(lower, "#66BB6A", "ATR 하단")

    if current is not None and np.isfinite(current):
        ax_price.axhline(float(current), color="#FFFFFF", linewidth=0.8, alpha=0.4, linestyle="--")
        ax_price.text(0, float(current), f"ATR {current:,.0f}", fontsize=8, color="white", fontproperties=fp, va="bottom", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor="#000000", edgecolor="#FFFFFF", alpha=0.7, linewidth=0.6))
