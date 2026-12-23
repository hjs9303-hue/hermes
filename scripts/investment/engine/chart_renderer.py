#!/usr/bin/env python3
"""stock_technical_report_engine.py — 다중 타임프레임 기술분석 리포트 엔진

분석 파이프라인:
- analysis.technical.engine.analyze를 통해 기술적 분석 실행
- analysis.technical.uncle_chart에서 투자삼촌 관점 자동 포함
- 세 타임프레임(주봉/일봉/4H) 종합 판정

[사용자 경험 및 워크플로우]
명령어: /chart <티커> (예: /chart NVDA)
출력 4종 세트:
  1. NVDA_weekly_chart.png  (주봉: 큰 방향 및 장기 구조)
  2. NVDA_daily_chart.png   (일봉: 메인 판단 및 추세/수급)
  3. NVDA_4h_chart.png      (4시간봉: 실전 진입/눌림목/단기 대응)
  4. NVDA_technical_analysis_report.pdf (기본 10페이지 + 뉴스 상세 1페이지 확장 리포트)

[PDF 리포트 구성 (기본 10페이지 + 뉴스 상세 확장)]
  - 1P: 한눈에 보는 종합 결론 (Executive Summary: 종합판단, 3타임프레임 흐름, 핵심가격, 공격/보수 전략)
  - 2P: 주봉 분석 (대형 차트 + 장기 추세, 20/60/120주선, 장기 지지/저항, 장기 리스크)
  - 3P: 일봉 분석 (대형 차트 + 현재 핵심 판단, 5/20/40/200 이평, 볼밴 수축/확장, 일봉 시나리오)
  - 4P: 4시간봉 분석 (대형 차트 + 실전 진입 타점, 20/60 이평, 단기 지지/저항, 무효화 라인)
  - 5P: 통합 기술적 분석 (세 타임프레임 통합 해석 스토리지, 충돌 해소, 헤르메스 종합 스코어, FVG/OB/VWAP)
  - 6P: 보조지표 + 뉴스 + 실전 전략 (RSI/MACD/ATR/거래량, 호재/악재 뉴스 영향도, Action Plan, 헤르메스 5년 복리 4대 철칙)
"""

from __future__ import annotations

import os
import sys
import argparse
from html import escape
import json
import hashlib
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
from matplotlib.patches import Rectangle
import yfinance as yf

# Hermes 패키지 경로 추가
_HERMES_ROOT = Path("/home/fred9303/.hermes")
if str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))

from analysis.technical.data_fetcher import fetch_ohlcv
from analysis.technical import analyze_technical as hermes_analyze
from analysis.technical.fvg import analyze as analyze_fvg
from analysis.technical.order_block import analyze as analyze_ob
from analysis.technical.vwap import analyze as analyze_vwap
from analysis.technical.signal_conflict import analyze as analyze_conflict
from analysis.technical.uncle_chart import analyze_uncle_chart, generate_uncle_briefing
from scripts.chart.layout import (
    finalize_chart_layout,
    resolve_marked_price_label_collisions,
    resolve_trade_badge_collisions,
)

# 한글 폰트 설정
_NANUM_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf"
if os.path.exists(_NANUM_PATH):
    font_manager.fontManager.addfont(_NANUM_PATH)
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = ["NanumSquareRound", "NanumGothic", "sans-serif"]
else:
    plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["text.parse_math"] = False

# 색상 팔레트 (글로벌 표준: 초록=상승/양봉, 빨강=하락/음봉)
COLOR_UP = "#059669"
COLOR_DOWN = "#DC2626"
BG_COLOR = "#FFFFFF"

# ── 타임프레임별 표시 구간 ────────────────────────────────────────────────
# 데이터는 각 소스의 최대치로 받고, 차트에는 그 타임프레임에서 읽히는 최대
# 구간을 그대로 그린다(봉을 중간에서 잘라 차트가 끊겨 보이지 않게).
TF_DISPLAY_BARS: dict[str, int | None] = {
    "monthly": None,   # 상장 이후 전체
    "weekly": None,    # 상장 이후 전체
    "daily": 1250,     # 최근 5년
    "4h": 420,         # 최근 1년 (4시간봉 420개 ≈ 260거래일)
    "1h": 210,         # 최근 5주 (1시간봉 210개 ≈ 32거래일)
}

# 피보나치는 타임프레임 체급마다 트레이더가 보는 주요 스윙 저점·고점이 다르다.
# window: 그 타임프레임에서 '큰 파동'으로 볼 최근 봉 수, pivot: 좌우 확인 봉 수
TF_FIB_WINDOW: dict[str, dict[str, int]] = {
    "monthly": {"window": 120, "pivot": 4},   # 10년 대세 파동
    "weekly": {"window": 208, "pivot": 6},    # 4년 중장기 파동
    "daily": {"window": 252, "pivot": 8},     # 1년 중기 스윙
    "4h": {"window": 200, "pivot": 8},        # 4~5개월 단기 스윙
    "1h": {"window": 140, "pivot": 8},        # 3~4주 초단기 스윙
}


from scripts.investment.engine.common import *
from scripts.investment.engine.data_analysis import *

# ---- split parts (generated) ----
from ._render_parts.draw import *  # noqa: F401,F403
from ._render_parts.draw import _arrange_bottom_cards, _draw_candles, _draw_fibonacci_retracements, _draw_header_legend, _draw_right_price_labels, _draw_rr_plan_box, _draw_summary_card, _draw_timeframe_focus_markers, _draw_top_right_extras, _draw_trendlines_and_channels, _draw_volume_profile, _ensure_bottom_clearance, _ensure_fib_gutter, _finalize_chart_furniture, _hide_gutter_xticks, _key_price_levels, _last_number, _levels_card_text, _matches_drawn_price_level, _place_indicator_panel, _recreate_header_legend, _shift_side_cards_right_of_fib, _short_intraday_tick, _spread_fib_labels, _spread_right_rail_labels, _structure_card_text, _tf_ma_specs, _tf_short_unit, _trigger_card_text, _unify_header_boxes  # noqa: F401
from ._render_parts.draw import BG_COLOR, COLOR_DOWN, COLOR_UP, TF_DISPLAY_BARS, TF_FIB_WINDOW, _HERMES_ROOT, _NANUM_PATH, _ORIG_MODULE_FILE  # noqa: F401
from ._render_parts.render import *  # noqa: F401,F403
from ._render_parts.render import BG_COLOR, COLOR_DOWN, COLOR_UP, TF_DISPLAY_BARS, TF_FIB_WINDOW, _HERMES_ROOT, _NANUM_PATH, _ORIG_MODULE_FILE  # noqa: F401


# 261213-161 keyring_2: `from ... import *` 는 밑줄로 시작하는 이름을 건너뛴다.
# 그런데 data_analysis / chart_renderer / pdf_renderer / report_runner 는
# _add_tradingview_indicators 같은 내부 도우미를 이 모듈에서 가져다 쓴다.
# 그래서 star-import 가 조용히 이름을 빼먹고, 차트 생성이 NameError 로 죽었다.
# 내보낼 이름을 여기서 한 번에 정해 밑줄 이름까지 넘긴다.
__all__ = [name for name in dir() if not name.startswith("__")]
