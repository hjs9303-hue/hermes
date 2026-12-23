"""VWAP overlay."""
from __future__ import annotations

import numpy as np
from chart.overlays.base import korean_fontprops


def add_vwap(ax_price, df, vwap, dark: bool = False):
    if vwap is None:
        return
    try:
        values = np.asarray(vwap, dtype=float)
    except Exception:
        return
    if values.size != len(df):
        return
    ax_price.plot(np.arange(len(df)), values, color="#00E5FF", linewidth=1.0, alpha=0.8, label="VWAP")
    ax_price.legend(loc="upper left", fontsize=8, frameon=True, fancybox=True, framealpha=0.7)
