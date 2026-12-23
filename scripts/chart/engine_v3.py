#!/usr/bin/env python3
"""
투자 차트 엔진 v3 (분리 정리판)
- data_fetcher: 데이터 fetching
- indicators: 지표 계산
- patterns: 패턴/신호 부품
- renderer: 차트 렌더링
- btc_indicators: BTC 전용 지표

단일 책임 원칙: 각 모듈이 고유 역할만 담당.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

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