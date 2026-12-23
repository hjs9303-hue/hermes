"""Trendline overlay."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops
import numpy as np


def add_trendlines(ax_price, df, trendlines: list[dict[str, Any]] | None, dark: bool = False):
    if not trendlines:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    n = len(df)
    for tl in trendlines:
        points = tl.get("points") or []
        if len(points) < 2:
            continue
        color = tl.get("color", "#FFD740")
        label = tl.get("label", "추세선")
        xs, ys = [], []
        for p in points:
            idx = p.get("index")
            price = p.get("price")
            if idx is None or price is None:
                continue
            if idx < 0:
                idx = n + idx
            if 0 <= idx < n:
                xs.append(idx)
                ys.append(float(price))
        if len(xs) >= 2:
            ax_price.plot(xs, ys, color=color, linewidth=1.2, linestyle="--", alpha=0.7)
            ax_price.text(xs[-1], ys[-1], label, fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="bottom", ha="right", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.7))
