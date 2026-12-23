"""Volatility breakout overlay: Bollinger width expansion/contraction."""
from __future__ import annotations

from typing import Any
import numpy as np
from chart.overlays.base import korean_fontprops


def add_volatility_breakout(ax_price, df, vb: dict[str, Any] | None, dark: bool = False):
    if not vb:
        return
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    width = vb.get("width")
    state = vb.get("state")
    signal = vb.get("signal")
    if width is None and state is None:
        return
    if width is not None:
        try:
            arr = np.asarray(width, dtype=float)
        except Exception:
            arr = None
        if arr is not None and arr.size == len(df):
            ax2 = ax_price.twinx()
            ax2.fill_between(np.arange(len(df)), arr, color="#B388FF", alpha=0.15, zorder=0)
            ax2.set_ylabel("변동성", fontproperties=fp, color="#B388FF", fontsize=8)
            ax2.tick_params(axis="y", labelsize=7, colors="#B388FF")
    if state:
        color = "#F44336" if state == "expansion" else ("#4CAF50" if state == "contraction" else "#FFA726")
        label = "변동성 확대" if state == "expansion" else ("변동성 수축" if state == "contraction" else state)
        ax_price.text(0, ax_price.get_ylim()[1], f"변동성 {label}", fontsize=8, color=color, fontweight="bold", fontproperties=fp, va="top", ha="left", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor=color, alpha=0.9, linewidth=0.6))
    if signal:
        ax_price.text(len(df) - 1, ax_price.get_ylim()[0], f"돌파신호: {signal}", fontsize=8, color="#00E5FF", fontweight="bold", fontproperties=fp, va="bottom", ha="right", bbox=dict(boxstyle="round,pad=0.15", facecolor=bg, edgecolor="#00E5FF", alpha=0.9, linewidth=0.6))
