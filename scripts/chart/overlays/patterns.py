"""Chart pattern overlay."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops


def add_chart_patterns(ax_price, df, patterns: list[dict[str, Any]] | None, dark: bool = False):
    if not patterns:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    x_end = len(df) - 1
    for i, pat in enumerate(patterns):
        ptype = pat.get("type", "pattern")
        label = pat.get("label", ptype)
        color = pat.get("color", "#B388FF")
        low = pat.get("low")
        high = pat.get("high")
        if low is None and high is None:
            continue
        price_mid = ((low or 0) + (high or 0)) / 2 if low is not None or high is not None else 0
        x_pos = 0 if i % 2 == 0 else x_end
        ha = "left" if i % 2 == 0 else "right"
        ax_price.text(
            x_pos,
            price_mid + i * 3.5,
            label,
            fontsize=9,
            color=color,
            fontweight="bold",
            fontproperties=fp,
            va="center",
            ha=ha,
            bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.7),
        )
