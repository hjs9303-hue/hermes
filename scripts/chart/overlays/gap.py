"""Gap analysis overlay."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops


def add_gaps(ax_price, df, gaps: list[dict[str, Any]] | None, dark: bool = False):
    if not gaps:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    for g in gaps[:8]:
        gtype = g.get("type", "unknown")
        price_low = g.get("low")
        price_high = g.get("high")
        filled = g.get("filled", False)
        if price_low is None or price_high is None:
            continue
        color = "#4CAF50" if gtype == "up" else ("#F44336" if gtype == "down" else "#FFA726")
        label = "상승갭" if gtype == "up" else ("하락갭" if gtype == "down" else "갭")
        ax_price.fill_between([0, len(df) - 1], price_low, price_high, color=color, alpha=0.08, zorder=0)
        ax_price.text(0, price_high, f"{label} ({price_low:,.0f}~{price_high:,.0f})", fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="bottom", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.6))
        if filled:
            ax_price.axhline(price_low, color=color, linestyle=":", linewidth=0.9, alpha=0.5)
