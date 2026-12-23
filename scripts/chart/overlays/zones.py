"""FVG / OB zone overlays."""
from __future__ import annotations

from chart.overlays.base import korean_fontprops


def add_fvg_zones(ax_price, df, fvg_zones, dark: bool = False):
    fp = korean_fontprops(9, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    x_end = len(df) - 1
    for idx, zone in enumerate(fvg_zones):
        y_low = zone.get("low")
        y_high = zone.get("high")
        label = zone.get("label", "공정가치갭")
        color = zone.get("color", "#FFB74D")
        if y_low is None or y_high is None:
            continue
        ax_price.fill_between([0, x_end], y_low, y_high, color=color, alpha=0.10, zorder=0)
        side = "left" if idx % 2 == 0 else "right"
        x_pos = 0 if side == "left" else x_end
        ha = "left" if side == "left" else "right"
        ax_price.text(
            x_pos,
            y_high + idx * 2.2,
            label,
            fontsize=9,
            color=color,
            fontweight="bold",
            fontproperties=fp,
            va="bottom",
            ha=ha,
            bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.7),
        )


def add_order_block_zones(ax_price, df, ob_zones, dark: bool = False):
    fp = korean_fontprops(9, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    text_color = "#1a1a1a" if not dark else "#FFFFFF"
    x_end = len(df) - 1
    for idx, zone in enumerate(ob_zones):
        y_low = zone.get("low")
        y_high = zone.get("high")
        label = zone.get("label", "주문블록")
        color = zone.get("color", "#80D8FF")
        if y_low is None or y_high is None:
            continue
        ax_price.fill_between([0, x_end], y_low, y_high, color=color, alpha=0.10, zorder=0)
        y_mid = (y_low + y_high) / 2 if y_high else y_low
        side = "left" if idx % 2 == 0 else "right"
        x_pos = 0 if side == "left" else x_end
        ha = "left" if side == "left" else "right"
        ax_price.text(
            x_pos,
            y_mid + idx * 3.5,
            label,
            fontsize=9,
            color=text_color,
            fontweight="bold",
            fontproperties=fp,
            va="center",
            ha=ha,
            bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.92, linewidth=0.7),
        )
