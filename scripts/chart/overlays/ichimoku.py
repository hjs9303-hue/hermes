"""Ichimoku Kinko Hyo overlay."""
from __future__ import annotations

from chart.overlays.base import korean_fontprops
from typing import Any
import numpy as np
import matplotlib.pyplot as plt


def add_ichimoku(ax_price, df, ichimoku: dict[str, Any] | None, dark: bool = False):
    if not ichimoku:
        return
    fp = korean_fontprops(7, "bold")
    legend_handles = []
    legend_labels = []
    for key, (color, label) in {
        "tenkan": ("#EF5350", "전환선"),
        "kijun": ("#FFA726", "기준선"),
        "senkou_a": ("#66BB6A", "선행A"),
        "senkou_b": ("#42A5F5", "선행B"),
        "chikou": ("#AB47BC", "후행스팬"),
    }.items():
        values = ichimoku.get(key)
        if values is None:
            continue
        ax_price.plot(np.arange(len(df)), values, color=color, linewidth=0.9, alpha=0.8)
        legend_handles.append(plt.Line2D([0], [0], color=color, lw=0.9))
        legend_labels.append(label)
    if legend_labels:
        ax_price.legend(handles=legend_handles, labels=legend_labels, loc="upper left", fontsize=8, frameon=True, fancybox=True, framealpha=0.7)
