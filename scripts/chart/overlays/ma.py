"""Moving average overlay."""
from __future__ import annotations

import pandas as pd


def moving_average_overlay(ax_price, df, indicators, dark: bool = True):
    x_pos = __import__("numpy").arange(len(df))
    ma_map = {
        "sma5": ("#FF1744", 1.0, "5선"),
        "sma20": ("#FF9800", 1.0, "20선"),
        "sma40": ("#FFEA00", 1.0, "40선"),
        "sma200": ("#00E5FF", 1.2, "200선"),
    }
    legend_lines = []
    legend_labels = []
    for key, (color, lw, label) in ma_map.items():
        series = indicators.get(key)
        if isinstance(series, pd.Series):
            valid = series.notna()
            if valid.any():
                ax_price.plot(x_pos[valid.values], series[valid].values, color=color, linewidth=lw, alpha=0.85, label=label)
                legend_lines.append(color)
                legend_labels.append(label)
    if legend_labels:
        facecolor = "#222222" if dark else "#FFFFFF"
        labelcolor = "white" if dark else "#37474F"
        import matplotlib.pyplot as plt
        ax_price.legend(
            handles=[plt.Line2D([0], [0], color=c, lw=1.2) for c in legend_lines],
            labels=legend_labels,
            loc="upper left",
            facecolor=facecolor,
            edgecolor="#CCCCCC" if not dark else "none",
            labelcolor=labelcolor,
            fontsize=8,
        )


def add_ema_lines(ax_price, df, ema_series, dark: bool = False):
    from chart.overlays.base import korean_fontprops

    fp = korean_fontprops(8, "bold")
    x_pos = __import__("numpy").arange(len(df))
    legend_handles = []
    for ema in ema_series:
        period = ema.get("period")
        values = ema.get("values")
        color = ema.get("color", "#00E5FF")
        label = ema.get("label", f"EMA {period}")
        if values is None or not isinstance(values, (list, __import__("numpy").ndarray)) or len(values) != len(df):
            continue
        y = __import__("numpy").asarray(values, dtype=float)
        valid = __import__("numpy").isfinite(y)
        if not __import__("numpy").any(valid):
            continue
        line, = ax_price.plot(x_pos[valid], y[valid], color=color, linewidth=1.0, alpha=0.8)
        legend_handles.append((line, label))
    if legend_handles:
        ax_price.legend(
            [h for h, _ in legend_handles],
            [l for _, l in legend_handles],
            loc="upper left",
            fontsize=8,
            frameon=True,
            fancybox=True,
            framealpha=0.7,
        )
