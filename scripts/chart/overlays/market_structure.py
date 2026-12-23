"""Market structure overlay: HH/HL/LH/LL, BOS/CHOCH."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops


def add_market_structure(ax_price, df, structure: dict[str, Any] | None, dark: bool = False):
    if not structure:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    x_end = len(df) - 1

    highs = structure.get("highs") or []
    lows = structure.get("lows") or []
    bos = structure.get("bos") or []
    choch = structure.get("choch") or []

    for i, pt in enumerate(highs[:6]):
        idx = pt.get("index")
        price = pt.get("price")
        if idx is None or price is None:
            continue
        idx = int(idx)
        if idx < 0:
            idx = len(df) + idx
        if not (0 <= idx < len(df)):
            continue
        ax_price.scatter(idx, price, color="#EF5350", s=30, zorder=5)
        ax_price.text(idx, price, f"고점 {price:,.0f}", fontsize=7, color="#EF5350", fontproperties=fp, va="bottom", ha="center", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor="#EF5350", alpha=0.9, linewidth=0.6))

    for i, pt in enumerate(lows[:6]):
        idx = pt.get("index")
        price = pt.get("price")
        if idx is None or price is None:
            continue
        idx = int(idx)
        if idx < 0:
            idx = len(df) + idx
        if not (0 <= idx < len(df)):
            continue
        ax_price.scatter(idx, price, color="#4CAF50", s=30, zorder=5)
        ax_price.text(idx, price, f"저점 {price:,.0f}", fontsize=7, color="#4CAF50", fontproperties=fp, va="top", ha="center", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor="#4CAF50", alpha=0.9, linewidth=0.6))

    for b in bos[:4]:
        idx = b.get("index")
        direction = b.get("direction", "up")
        if idx is None:
            continue
        idx = int(idx)
        if idx < 0:
            idx = len(df) + idx
        if not (0 <= idx < len(df)):
            continue
        color = "#00E5FF" if direction == "up" else "#FF1744"
        label = "BOS" if direction == "up" else "BOS↓"
        ax_price.axvline(idx, color=color, linestyle="--", linewidth=1.0, alpha=0.6)
        ax_price.text(idx, ax_price.get_ylim()[1] * 0.98, label, fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="top", ha="center", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.6))

    for c in choch[:4]:
        idx = c.get("index")
        direction = c.get("direction", "down")
        if idx is None:
            continue
        idx = int(idx)
        if idx < 0:
            idx = len(df) + idx
        if not (0 <= idx < len(df)):
            continue
        color = "#FF9800"
        label = "CHOCH"
        ax_price.axvline(idx, color=color, linestyle="-.", linewidth=1.2, alpha=0.7)
        ax_price.text(idx, ax_price.get_ylim()[1] * 0.92, label, fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="top", ha="center", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.6))
