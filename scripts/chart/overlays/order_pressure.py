"""Order pressure overlay: buy/sell pressure estimate."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops


def add_order_pressure(ax_price, df, pressure: dict[str, Any] | None, dark: bool = False):
    if not pressure:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    buy = pressure.get("buy")
    sell = pressure.get("sell")
    net = pressure.get("net")
    if buy is None and sell is None:
        return

    x_pos = 0
    if buy is not None:
        ax_price.text(x_pos, ax_price.get_ylim()[1], f"매수압력 {buy:,.0f}", fontsize=8, color="#4CAF50", fontweight="bold", fontproperties=fp, va="top", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor="#4CAF50", alpha=0.9, linewidth=0.6))
    if sell is not None:
        ax_price.text(x_pos, ax_price.get_ylim()[0], f"매도압력 {sell:,.0f}", fontsize=8, color="#F44336", fontweight="bold", fontproperties=fp, va="bottom", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor="#F44336", alpha=0.9, linewidth=0.6))
    if net is not None:
        color = "#4CAF50" if float(net) >= 0 else "#F44336"
        ax_price.text(0, ax_price.get_ylim()[0], f"순압력 {float(net):+,.0f}", fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="bottom", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.6))
