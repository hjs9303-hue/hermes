"""Thin chart package. Public entrypoint remains `generate_chart` from `.image`."""
from __future__ import annotations

from .data_fetcher import fetch_data  # noqa: F401
from .indicators import (  # noqa: F401
    add_bollinger,
    add_buy_sell_signals,
    add_heikin_ashi,
    add_macd,
    add_ma,
    add_rsi,
    find_support_resistance,
)
from .patterns import (  # noqa: F401
    add_pattern_overlays,
    add_trendline_overlays,
    detect_cup_and_handle,
    detect_hammer,
    detect_rsi_divergence,
    detect_retest,
    find_trendlines,
)
from .renderer import (  # noqa: F401
    bollinger_chart,
    candle_ma_volume,
    get_ticker_name,
    macd_chart,
    rsi_chart,
)
from .btc_indicators import (  # noqa: F401
    btc_onchain,
    calculate_difficulty_ribbon,
    calculate_mvrv_zscore,
    calculate_pi_cycle_top,
    chart_btc_dominance,
    chart_fear_greed,
    chart_macro_liquidity,
    chart_pi_cycle_top,
    chart_difficulty_ribbon,
    fetch_btc_dominance,
    fetch_fear_greed_index,
    fetch_fred_yield,
    generate_all_btc_indicators,
    kimchi_premium,
)

def generate_all(ticker="AAPL", period="1y", outdir=None):
    """모든 차트를 생성합니다 (호환 래퍼)."""
    outdir = outdir or "/home/fred9303/.hermes/charts"
    from .data_fetcher import fetch_data
    from .indicators import add_ma, add_bollinger, add_macd, add_rsi, find_support_resistance, add_buy_sell_signals
    df = fetch_data(ticker, period)
    return {
        "candle_ma": candle_ma_volume(ticker, period, df=df, outdir=outdir),
        "rsi": rsi_chart(ticker, period, df=df, outdir=outdir),
        "bollinger": bollinger_chart(ticker, period, df=df, outdir=outdir),
        "macd": macd_chart(ticker, period, df=df, outdir=outdir),
        "btc_onchain": btc_onchain(outdir),
        "kimchi_premium": kimchi_premium(outdir),
    }

__all__ = [
    "fetch_data",
    "add_bollinger",
    "add_buy_sell_signals",
    "add_heikin_ashi",
    "add_macd",
    "add_ma",
    "add_rsi",
    "find_support_resistance",
    "add_pattern_overlays",
    "add_trendline_overlays",
    "detect_cup_and_handle",
    "detect_hammer",
    "detect_rsi_divergence",
    "detect_retest",
    "find_trendlines",
    "bollinger_chart",
    "candle_ma_volume",
    "get_ticker_name",
    "macd_chart",
    "rsi_chart",
    "btc_onchain",
    "kimchi_premium",
    "generate_all",
    "fetch_btc_dominance",
    "fetch_fear_greed_index",
    "fetch_fred_yield",
    "calculate_pi_cycle_top",
    "calculate_difficulty_ribbon",
    "calculate_mvrv_zscore",
    "chart_fear_greed",
    "chart_btc_dominance",
    "chart_pi_cycle_top",
    "chart_difficulty_ribbon",
    "chart_macro_liquidity",
    "generate_all_btc_indicators",
]