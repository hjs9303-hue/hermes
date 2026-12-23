"""Fibonacci retracement overlay."""
from __future__ import annotations

from chart.overlays.base import korean_fontprops


def add_fibonacci_levels(ax_price, df, fib_levels, dark: bool = False):
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    x_end = len(df) - 1
    default_colors = {
        "0": "#F44336",
        "0.236": "#FF9800",
        "0.382": "#FFC107",
        "0.5": "#90A4AE",
        "0.618": "#F44336",
        "0.786": "#FF5722",
        "0.875": "#B0BEC5",
    }
    offsets = [(-40, 40), (40, 0), (-40, -40), (40, -40), (-40, 40), (40, 0), (-40, -40)]
    for idx, lvl in enumerate(fib_levels):
        price = lvl.get("price")
        label = lvl.get("label", f"비율 {lvl.get('ratio', '')}")
        color = lvl.get("color", default_colors.get(label, "#B0BEC5"))
        if price is None:
            continue
        ox, oy = offsets[idx % len(offsets)]
        ax_price.axhline(price, color=color, linestyle="-.", linewidth=0.8, alpha=0.5)
        ax_price.annotate(
            f"{label} ({price:,.2f})",
            xy=(x_end, price),
            xytext=(ox, oy),
            textcoords="offset points",
            xycoords="data",
            color=color,
            fontsize=8,
            fontweight="bold",
            fontproperties=fp,
            va="center",
            ha="right" if ox < 0 else "left",
            bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.7),
        )
