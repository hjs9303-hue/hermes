"""Current price / previous close overlays."""
from __future__ import annotations

from chart.overlays.base import korean_fontprops


def add_current_price_line(ax_price, df, current_price: float, dark: bool = False):
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    ax_price.axhline(current_price, color="#EF5350", linestyle="--", linewidth=1.2, alpha=0.9)
    ax_price.annotate(
        f"현재가: {current_price:,.2f}",
        xy=(len(df) - 1, current_price),
        xytext=(-80, 8),
        textcoords="offset points",
        xycoords="data",
        color="#EF5350",
        fontsize=8,
        fontweight="bold",
        fontproperties=fp,
        va="bottom",
        ha="right",
        bbox=dict(boxstyle="round,pad=0.2", facecolor=bg, edgecolor="#EF5350", alpha=0.9, linewidth=0.7),
    )


def add_previous_close_line(ax_price, df, previous_close: float, dark: bool = False):
    fp = korean_fontprops(8, "bold")
    bg = "#FFFFFF" if not dark else "#1a1a1a"
    ax_price.axhline(previous_close, color="#FFA726", linestyle="--", linewidth=1.0, alpha=0.7)
    ax_price.annotate(
        f"전일마감: {previous_close:,.2f}",
        xy=(len(df) - 1, previous_close),
        xytext=(-80, 8),
        textcoords="offset points",
        xycoords="data",
        color="#FFA726",
        fontsize=8,
        fontweight="bold",
        fontproperties=fp,
        va="bottom",
        ha="right",
        bbox=dict(boxstyle="round,pad=0.2", facecolor=bg, edgecolor="#FFA726", alpha=0.9, linewidth=0.7),
    )
