"""Apply all overlays to an existing price axis."""
from __future__ import annotations

from chart.overlays.zones import add_fvg_zones, add_order_block_zones
from chart.overlays.fibonacci import add_fibonacci_levels
from chart.overlays.liquidity import add_liquidity_lines
from chart.overlays.ma import add_ema_lines
from chart.overlays.price import add_current_price_line, add_previous_close_line
from chart.overlays.support_resistance import support_resistance_overlay
from chart.overlays.events import add_event_markers
from chart.overlays.grade_overlay import draw_grade_overlay
from chart.overlays.volume_profile import add_volume_profile
from chart.overlays.trendline import add_trendlines
from chart.overlays.patterns import add_chart_patterns
from chart.overlays.vwap import add_vwap
from chart.overlays.ichimoku import add_ichimoku
from chart.overlays.market_structure import add_market_structure
from chart.overlays.atr import add_atr
from chart.overlays.gap import add_gaps
from chart.overlays.order_pressure import add_order_pressure
from chart.overlays.multi_timeframe import add_multi_timeframe
from chart.overlays.price_position import add_price_position
from chart.overlays.volatility_breakout import add_volatility_breakout
from chart.overlays.relative_strength import add_relative_strength
from chart.overlays.signal_map import add_signal_map


def apply_overlays(
    ax_price,
    df,
    *,
    fvg_zones=None,
    ob_zones=None,
    fib_levels=None,
    liquidity_levels=None,
    ema_series=None,
    current_price=None,
    previous_close=None,
    support_resistance=None,
    event_markers=None,
    volume_profile=None,
    trendlines=None,
    chart_patterns=None,
    vwap=None,
    ichimoku=None,
    market_structure=None,
    atr=None,
    gaps=None,
    order_pressure=None,
    multi_timeframe=None,
    price_position=None,
    volatility_breakout=None,
    relative_strength=None,
    signal_map=None,
    dark: bool = False,
    grade_overlay: dict | None = None,
):
    if fvg_zones:
        add_fvg_zones(ax_price, df, fvg_zones, dark=dark)
    if ob_zones:
        add_order_block_zones(ax_price, df, ob_zones, dark=dark)
    if fib_levels:
        add_fibonacci_levels(ax_price, df, fib_levels, dark=dark)
    if liquidity_levels:
        add_liquidity_lines(ax_price, liquidity_levels, dark=dark)
    if ema_series:
        add_ema_lines(ax_price, df, ema_series, dark=dark)
    if current_price is not None:
        add_current_price_line(ax_price, df, current_price, dark=dark)
    if previous_close is not None:
        add_previous_close_line(ax_price, df, previous_close, dark=dark)
    if support_resistance:
        support_resistance_overlay(ax_price, df, support_resistance.get("support"), support_resistance.get("resistance"))
    if event_markers:
        add_event_markers(ax_price, df, event_markers, dark=dark)
    if volume_profile:
        add_volume_profile(ax_price, df, volume_profile, dark=dark)
    if trendlines:
        add_trendlines(ax_price, df, trendlines, dark=dark)
    if chart_patterns:
        add_chart_patterns(ax_price, df, chart_patterns, dark=dark)
    if vwap is not None:
        add_vwap(ax_price, df, vwap, dark=dark)
    if ichimoku:
        add_ichimoku(ax_price, df, ichimoku, dark=dark)
    if market_structure:
        add_market_structure(ax_price, df, market_structure, dark=dark)
    if atr:
        add_atr(ax_price, df, atr, dark=dark)
    if gaps:
        add_gaps(ax_price, df, gaps, dark=dark)
    if order_pressure:
        add_order_pressure(ax_price, df, order_pressure, dark=dark)
    if multi_timeframe:
        add_multi_timeframe(ax_price, df, multi_timeframe, dark=dark)
    if price_position:
        add_price_position(ax_price, df, price_position, dark=dark)
    if volatility_breakout:
        add_volatility_breakout(ax_price, df, volatility_breakout, dark=dark)
    if relative_strength:
        add_relative_strength(ax_price, df, relative_strength, dark=dark)
    if signal_map:
        add_signal_map(ax_price, df, signal_map, dark=dark)
    if grade_overlay:
        draw_grade_overlay(ax_price, grade_overlay)