"""Relative strength overlay: relative performance vs benchmark."""
from __future__ import annotations

from typing import Any
import numpy as np
from chart.overlays.base import korean_fontprops


def add_relative_strength(ax_price, df, rs: dict[str, Any] | None, dark: bool = False):
    if not rs:
        return
    fp = korean_fontprops(8, "bold")
    values = rs.get("values")
    benchmark = rs.get("benchmark")
    if values is None:
        return
    arr = np.asarray(values, dtype=float)
    if arr.size != len(df):
        return
    ax2 = ax_price.twinx()
    ax2.plot(np.arange(len(df)), arr, color="#B388FF", linewidth=1.0, alpha=0.85, label=f"상대강도 vs {benchmark or '벤치마크'}")
    ax2.legend(loc="upper right", fontsize=8, frameon=True, fancybox=True, framealpha=0.7)
    ax2.set_ylabel("상대강도", fontproperties=fp, color="#B388FF", fontsize=8)
    ax2.tick_params(axis="y", labelsize=7, colors="#B388FF")
