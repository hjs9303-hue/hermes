"""Signal conflict map overlay: buy/sell signal dashboard."""
from __future__ import annotations

from typing import Any
from chart.overlays.base import korean_fontprops


def add_signal_map(ax_price, df, signals: dict[str, Any] | None, dark: bool = False):
    if not signals:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    text_color = "#37474F" if not dark else "#E0E0E0"
    items = signals.get("items") or []
    verdict = signals.get("verdict", "")
    if not items and not verdict:
        return

    lines = []
    for it in items[:8]:
        category = it.get("category", "")
        direction = it.get("direction", "neutral")
        detail = it.get("detail", "")
        arrow = "↑" if direction == "up" else ("↓" if direction == "down" else "→")
        color = "#4CAF50" if direction == "up" else ("#F44336" if direction == "down" else "#FFA726")
        lines.append((f"{category} {arrow} {detail}", color))

    if verdict:
        vcolor = "#4CAF50" if "상승" in verdict else ("#F44336" if "하락" in verdict else "#FFA726")
        lines.append((f"종합: {verdict}", vcolor))

    box = dict(boxstyle="round,pad=0.25", facecolor=bg, edgecolor="#CCCCCC", alpha=0.95, linewidth=0.7)
    start_y = ax_price.get_ylim()[1]
    for i, (line, color) in enumerate(lines):
        ax_price.text(0, start_y - i * 18, line, fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="top", ha="left", bbox=box)
