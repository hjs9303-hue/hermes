"""Multi-timeframe alignment overlay."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops


def add_multi_timeframe(ax_price, df, alignment: dict[str, Any] | None, dark: bool = False):
    if not alignment:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    items = []
    for tf in ["1d", "1w", "4h"]:
        state = alignment.get(tf)
        if not state:
            continue
        trend = state.get("trend", "neutral")
        color = "#4CAF50" if trend == "up" else ("#F44336" if trend == "down" else "#FFA726")
        label = state.get("label", tf)
        items.append((tf, label, trend, color))

    if not items:
        return
    text = " | ".join([f"{lbl}: {trend}" for _, lbl, trend, _ in items])
    color = "#4CAF50" if all(t == "up" for _, _, t, _ in items) else ("#F44336" if all(t == "down" for _, _, t, _ in items) else "#FFA726")
    ax_price.text(0, ax_price.get_ylim()[1], text, fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="top", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.6))
