"""Grade badge overlay for chart rendering."""
from __future__ import annotations

GRADE_COLORS = {
    "A+": ("#22C55E", "#1E3A2E"),
    "A": ("#3B82F6", "#1E3A4E"),
    "B+": ("#F59E0B", "#3A2E1E"),
    "B": ("#F97316", "#3A2E1E"),
    "C": ("#EF4444", "#3A1E1E"),
}


def draw_grade_overlay(ax, grade: str, score: int | None = None) -> None:
    """Draw a grade badge on the chart axis."""
    from chart.overlays.base import korean_fontprops
    color, bg = GRADE_COLORS.get(grade, ("#22C55E", "#1E3A2E"))
    label = grade
    ax.text(
        0.5, 1.02, label,
        transform=ax.transAxes,
        fontsize=11, fontweight="bold",
        color=color, backgroundcolor=bg,
        ha="center", va="bottom",
        bbox=dict(boxstyle="round,pad=0.3", facecolor=bg, edgecolor=color, linewidth=1),
        **korean_fontprops(),
    )