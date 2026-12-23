"""Shared chart layout policy.

Annotations are initially created in data coordinates by legacy renderers.
This module performs the final layout pass in display coordinates so label
spacing is independent of ticker price scale and volatility.
"""
from __future__ import annotations

_PRICE_LABEL_WORDS = ("현재가", "지지", "저항", "POC", "매물대")
_AUXILIARY_ANNOTATION_GID = "hermes-chart-annotation"


def _is_price_label(text: str) -> bool:
    return any(word in text for word in _PRICE_LABEL_WORDS)


def layout_right_price_labels(
    ax,
    *,
    min_gap_px: float = 26.0,
    right_x: float = 1.012,
    top: float = 0.97,
    bottom: float = 0.06,
) -> int:
    """Move right-edge price badges to a collision-free fixed side rail.

    The original y value is preserved as much as possible. When labels are
    closer than ``min_gap_px`` on screen, only the text is spread vertically;
    the horizontal price lines remain at their measured levels.
    """
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    x_left, x_right = ax.get_xlim()
    x_threshold = x_left + (x_right - x_left) * 0.72
    candidates = []
    for text in ax.texts:
        value = text.get_text()
        if not _is_price_label(value) or text.get_transform() is not ax.transData:
            continue
        x_data, y_data = text.get_position()
        if x_data < x_threshold:
            continue
        _, y_px = ax.transData.transform((x_data, y_data))
        candidates.append((text, float(y_px)))

    if len(candidates) < 2:
        return len(candidates)

    candidates.sort(key=lambda item: item[1])
    adjusted = []
    for text, y_px in candidates:
        y_new = y_px
        if adjusted and y_new - adjusted[-1][1] < min_gap_px:
            y_new = adjusted[-1][1] + min_gap_px
        adjusted.append((text, y_new))

    axes_bbox = ax.get_window_extent(renderer)
    min_px = axes_bbox.y0 + axes_bbox.height * bottom
    max_px = axes_bbox.y0 + axes_bbox.height * top
    # Keep the complete stack inside the plot's vertical rail.
    if adjusted[-1][1] > max_px:
        shift = max_px - adjusted[-1][1]
        adjusted = [(text, y + shift) for text, y in adjusted]
    if adjusted[0][1] < min_px:
        shift = min_px - adjusted[0][1]
        adjusted = [(text, y + shift) for text, y in adjusted]

    for text, y_px in adjusted:
        y_axes = (y_px - axes_bbox.y0) / axes_bbox.height
        text.set_transform(ax.transAxes)
        text.set_position((right_x, y_axes))
        text.set_ha("left")
        text.set_clip_on(False)
    return len(adjusted)


def finalize_chart_layout(ax, *, min_label_gap_px: float = 26.0) -> None:
    """Run the last collision pass after every axes/layout mutation.

    Call immediately before savefig. This deliberately does not change axes
    margins: margin changes after collision resolution invalidate pixel boxes.
    """
    resolve_marked_price_label_collisions(ax)
    resolve_auxiliary_annotation_collisions(ax)
    resolve_trade_badge_collisions(ax)
    ax.figure.canvas.draw()


def resolve_marked_price_label_collisions(ax, *, rails: tuple[float, ...] = (0.985, 0.84, 0.695, 0.55, 0.40)) -> int:
    """Move only genuinely overlapping marked price badges between existing rails.

    The y-coordinate and all unmarked, manually tuned text boxes remain intact.
    If the existing rails cannot solve a collision, the original position
    is restored instead of pushing a label into a card or candle area.
    """
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    labels = [text for text in ax.texts if text.get_gid() == "hermes-price-label"]
    labels.sort(key=lambda text: text.get_window_extent(renderer).y0, reverse=True)
    placed = []
    moved = 0
    for text in labels:
        original = text.get_position()
        original_bbox = text.get_window_extent(renderer)
        if not any(original_bbox.overlaps(box) for box in placed):
            placed.append(original_bbox)
            continue
        for rail in rails:
            if abs(rail - original[0]) < 1e-8:
                continue
            text.set_position((rail, original[1]))
            fig.canvas.draw()
            bbox = text.get_window_extent(renderer)
            if not any(bbox.overlaps(box) for box in placed):
                placed.append(bbox)
                moved += 1
                break
        else:
            # Last-resort safeguard for unusually dense levels: keep the
            # price line intact and nudge only its text vertically.
            for offset in (18.0, -18.0, 36.0, -36.0, 54.0, -54.0, 72.0, -72.0, 96.0, -96.0, 120.0, -120.0):
                _, y_px = text.get_transform().transform(original)
                _, candidate_y = text.get_transform().inverted().transform((0, y_px + offset))
                text.set_position((original[0], candidate_y))
                fig.canvas.draw()
                bbox = text.get_window_extent(renderer)
                if not any(bbox.overlaps(box) for box in placed):
                    placed.append(bbox)
                    moved += 1
                    break
            else:
                text.set_position(original)
                placed.append(original_bbox)
    return moved


def resolve_auxiliary_annotation_collisions(
    ax,
    *,
    left_offsets_px: tuple[float, ...] = (70.0, 140.0, 210.0, 280.0, 350.0, 420.0, 490.0, 560.0),
) -> int:
    """Keep POC and focus labels away from right-edge price badges.

    The price level itself stays fixed.  Only the explanatory label moves
    left when its rendered box truly overlaps a price badge or another
    explanatory label.
    """
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    obstacles = [
        text.get_window_extent(renderer)
        for text in ax.texts
        if text.get_gid() == "hermes-price-label"
    ]
    annotations = [text for text in ax.texts if text.get_gid() == _AUXILIARY_ANNOTATION_GID]
    moved = 0
    for annotation in annotations:
        original = annotation.get_position()
        original_bbox = annotation.get_window_extent(renderer)
        if not any(original_bbox.overlaps(box) for box in obstacles):
            obstacles.append(original_bbox)
            continue
        x_px, y_px = annotation.get_transform().transform(original)
        for offset in left_offsets_px:
            candidate_x, _ = annotation.get_transform().inverted().transform((x_px - offset, y_px))
            annotation.set_position((candidate_x, original[1]))
            fig.canvas.draw()
            bbox = annotation.get_window_extent(renderer)
            if not any(bbox.overlaps(box) for box in obstacles):
                obstacles.append(bbox)
                moved += 1
                break
        else:
            annotation.set_position(original)
            obstacles.append(original_bbox)
    return moved


def resolve_trade_badge_collisions(
    ax,
    *,
    left_offsets_px: tuple[float, ...] = (70.0, 140.0, 210.0, 280.0, 350.0, 420.0, 490.0, 560.0, 630.0, 700.0, 770.0),
) -> int:
    """Move TP/R:R badges left only when they overlap price labels or each other."""
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    obstacles = [text.get_window_extent(renderer) for text in ax.texts
                 if text.get_gid() in {"hermes-price-label", _AUXILIARY_ANNOTATION_GID}]
    badges = [text for text in ax.texts if text.get_gid() == "hermes-trade-badge"]
    moved = 0
    for badge in badges:
        original = badge.get_position()
        original_bbox = badge.get_window_extent(renderer)
        if not any(original_bbox.overlaps(box) for box in obstacles):
            obstacles.append(original_bbox)
            continue
        x_px, y_px = ax.transData.transform(original)
        for offset in left_offsets_px:
            candidate_x, _ = ax.transData.inverted().transform((x_px - offset, y_px))
            badge.set_position((candidate_x, original[1]))
            fig.canvas.draw()
            bbox = badge.get_window_extent(renderer)
            if not any(bbox.overlaps(box) for box in obstacles):
                obstacles.append(bbox)
                moved += 1
                break
        else:
            for offset in (18.0, -18.0, 36.0, -36.0, 54.0, -54.0):
                _, candidate_y = ax.transData.inverted().transform((x_px, y_px + offset))
                badge.set_position((original[0], candidate_y))
                fig.canvas.draw()
                bbox = badge.get_window_extent(renderer)
                if not any(bbox.overlaps(box) for box in obstacles):
                    obstacles.append(bbox)
                    moved += 1
                    break
            else:
                badge.set_position(original)
                obstacles.append(original_bbox)
    return moved
