"""Price position score overlay: 52w high/low range position."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops


def add_price_position(ax_price, df, position: dict[str, Any] | None, dark: bool = False):
    if not position:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    score = position.get("score")
    pct = position.get("percentile")
    high = position.get("high_52w")
    low = position.get("low_52w")
    if score is None and pct is None:
        return
    label = f"가격위치 {score}%" if score is not None else f"가격위치 {pct}%"
    ax_price.text(0, ax_price.get_ylim()[1], label, fontsize=8, color="#FFA726", fontweight="bold", fontproperties=fp, va="top", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor="#FFA726", alpha=0.9, linewidth=0.6))
    if high is not None:
        ax_price.axhline(high, color="#F44336", linestyle="--", linewidth=0.8, alpha=0.5)
        ax_price.text(0, high, f"52w고 {high:,.0f}", fontsize=7, color="#F44336", fontproperties=fp, va="bottom", ha="left")
    if low is not None:
        ax_price.axhline(low, color="#4CAF50", linestyle="--", linewidth=0.8, alpha=0.5)
        ax_price.text(0, low, f"52w저 {low:,.0f}", fontsize=7, color="#4CAF50", fontproperties=fp, va="top", ha="left")
