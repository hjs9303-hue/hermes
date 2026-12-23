"""Volume profile overlay."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops
import numpy as np


def add_volume_profile(ax_price, df, volume_profile: list[dict[str, Any]] | None, dark: bool = False):
    if not volume_profile:
        return
    fp = korean_fontprops(7, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    x_pos = __import__("numpy").linspace(0, len(df) - 1, len(volume_profile))
    prices = [v.get("price") for v in volume_profile if v.get("price") is not None]
    volumes = [v.get("volume", 0) for v in volume_profile if v.get("price") is not None]
    if not prices:
        return
    max_vol = max(volumes) if volumes else 1
    width = max(1.0, len(df) * 0.12)
    for i, (p, v) in enumerate(zip(prices, volumes)):
        if p is None:
            continue
        ax_price.barh(p, width * v / max_vol, height=__import__("numpy").median([abs(prices[j] - prices[j + 1]) for j in range(min(i + 1, len(prices) - 1))]) * 0.5 if len(prices) > 1 else width, left=0, color="#00E5FF", alpha=0.15, zorder=0)
    if prices:
        ax_price.axvline(0, color="#00E5FF", linewidth=0.8, alpha=0.4)
