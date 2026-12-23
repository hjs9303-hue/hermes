"""Support / resistance level overlay."""
from __future__ import annotations

import numpy as np


def support_resistance_overlay(ax_price, df, support, resistance):
    from chart.overlays.base import korean_fontprops

    x_pos = np.arange(len(df))

    def _draw_levels(levels, color, label, va, xytext_sign):
        if not levels:
            return
        for level in levels[:3]:
            try:
                price = float(level)
            except Exception:
                continue
            ax_price.axhline(price, color=color, linestyle="--", linewidth=1.2, alpha=0.8)
            ax_price.annotate(
                f"{label} {price:,.0f}",
                xy=(x_pos[-1], price),
                xytext=(-120, xytext_sign * 8),
                textcoords="offset points",
                color=color,
                fontsize=8,
                fontweight="bold",
                fontproperties=korean_fontprops(8, "bold"),
                va=va,
                ha="right",
                arrowprops=dict(arrowstyle="-", color=color, lw=0.9),
                bbox=dict(boxstyle="round,pad=0.25", facecolor="#FFFFFF", edgecolor="#CCCCCC", alpha=0.95),
            )

    support_levels = support if isinstance(support, (list, tuple)) else ([support] if support is not None else [])
    resistance_levels = resistance if isinstance(resistance, (list, tuple)) else ([resistance] if resistance is not None else [])
    support_levels = [s for s in support_levels if s is not None]
    resistance_levels = [s for s in resistance_levels if s is not None]

    _draw_levels(support_levels, "#4CAF50", "지지", "bottom", 1)
    _draw_levels(resistance_levels, "#F44336", "저항", "top", -1)
