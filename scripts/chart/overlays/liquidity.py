"""Liquidity level overlay."""
from __future__ import annotations

from chart.overlays.base import korean_fontprops


def add_liquidity_lines(ax_price, liquidity_levels, dark: bool = False):
    fp = korean_fontprops(7, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    for lv in liquidity_levels:
        price = lv.get("price")
        label = lv.get("label", "유동성")
        color = lv.get("color", "#00E5FF")
        if price is None:
            continue
        ax_price.axhline(price, color=color, linestyle="--", linewidth=0.9, alpha=0.5)
        ax_price.annotate(
            f"{label}: {price:,.2f}",
            xy=(0.0, price),
            xytext=(8, 0),
            textcoords="offset points",
            xycoords="data",
            color=color,
            fontsize=7,
            fontweight="bold",
            fontproperties=fp,
            va="center",
            ha="left",
            bbox=dict(boxstyle="round,pad=0.2", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.6),
        )
