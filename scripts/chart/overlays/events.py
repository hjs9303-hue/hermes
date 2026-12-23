"""Event marker overlay."""
from __future__ import annotations

import numpy as np
from chart.overlays.base import korean_fontprops


def add_event_markers(ax_price, df, events, dark: bool = False):
    fp = korean_fontprops(8, "bold")
    x_pos = np.arange(len(df))
    for ev in events:
        idx = ev.get("index")
        label = ev.get("label", "")
        color = ev.get("color", "#F44336")
        if idx is None:
            continue
        idx = int(idx)
        if idx < 0:
            idx = len(df) + idx
        if not (0 <= idx < len(df)):
            continue
        x = x_pos[idx]
        ymin, ymax = ax_price.get_ylim()
        ax_price.plot([x, x], [ymin, ymax], color=color, linewidth=1.2, linestyle="--", alpha=0.6)
        ax_price.text(
            x,
            ymax * 0.98,
            label,
            fontsize=8,
            color=color,
            fontweight="bold",
            fontproperties=fp,
            va="top",
            ha="center",
            bbox=dict(boxstyle="round,pad=0.15", facecolor="#FFFFFF", edgecolor=color, alpha=0.9, linewidth=0.7),
        )
