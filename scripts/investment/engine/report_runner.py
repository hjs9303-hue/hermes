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
from scripts.investment.engine.chart_renderer import *
from scripts.investment.engine.pdf_renderer import *

def send_to_telegram(results: dict[str, Any], ticker: str):
    """텔레그램 봇으로 텍스트 요약 브리핑 + 7종 차트 + 뉴스 상세 확장 PDF 전송"""
    import requests
    sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    try:
        from chart_telegram_sender import _load_telegram_token
        token = os.getenv("TELEGRAM_BOT_TOKEN") or _load_telegram_token()
    except Exception:
        token = os.getenv("TELEGRAM_BOT_TOKEN")

    chat_id = os.getenv("TELEGRAM_ALLOWED_USERS") or os.getenv("HERMES_HOME_CHAT_ID") or "5579592681"
    if not token:
        print("텔레그램 봇 토큰을 찾을 수 없어 전송을 건너뜁니다.")
        return

    analysis = results["analysis"]
    syn = analysis["synthesis"]
    display_label = get_chart_title_label(ticker)

    # 1. 텍스트 요약 브리핑 메시지
    summary_text = f"""📊 <b>[{display_label}] 7단계 멀티 타임프레임 종합 분석</b>

• <b>종합 판단:</b> <b>{syn['verdict']}</b>
• <b>거시 사이클 (월봉):</b> {analysis.get('monthly', {}).get('trend', '중립')} ({analysis.get('monthly', {}).get('status', '초장기 수렴')})
• <b>장기 대세 (주봉):</b> {analysis['weekly']['trend']} ({analysis['weekly']['status']})
• <b>메인 판단 (일봉):</b> {analysis['daily']['trend']} (EMA20: {_format_price_or_pending(analysis['daily'].get('ema20'))})
• <b>스윙 타점 (4H):</b> {analysis['4h']['trend']} ({analysis['4h']['status']})
• <b>마이크로 (1H):</b> {analysis.get('1h', {}).get('trend', '중립')} ({analysis.get('1h', {}).get('status', '트리거 대기')})

🎯 <b>핵심 가격 매트릭스:</b>
- 월봉 장기 지지: ${analysis.get('monthly', {}).get('support', 0):,.2f}
- 주봉 장기 지지: {_format_price_or_pending(syn['long_support'])}
- 일봉 1차 지지: {_format_price_or_pending(syn['daily_support'])}
- 단기 1차 저항: {_format_price_or_pending(syn['short_resistance'])}

💡 <b>실전 전략 요약:</b>
{syn['narrative_core']}
• 공격적 진입: {syn['aggressive_entry']}
• 무효화(손절): {syn['invalidation']}"""

    print(f"[{ticker}] 텔레그램 요약 브리핑 전송 중...")
    requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data={"chat_id": chat_id, "text": summary_text, "parse_mode": "HTML"}
    , timeout=15)

    # 차트 전송 리스트 (7단계 순서대로)
    tf_chart_order = [
        ("monthly_chart", "🏛️ 1/7. [{label}] 월봉 차트 — 초장기 거시 사이클 (5·20·60월선 · 볼밴)"),
        ("weekly_chart", "📊 2/7. [{label}] 주봉 차트 — 대세 구조 및 지지저항 (20·60·120주선)"),
        ("weekly_detail_chart", "🔍 3/7. [{label}] 주봉 상세 차트 — 최근 1~2년 정밀 스윙 파동 · 매물대"),
        ("daily_chart", "📈 4/7. [{label}] 일봉 차트 — 메인 판단 (5·20·40·200선 · 볼밴 · 지지저항)"),
        ("daily_detail_chart", "🎯 5/7. [{label}] 일봉 상세 차트 — 최근 2~3개월 단기 변곡과 정밀 타점"),
        ("4h_chart", "⚡ 6/7. [{label}] 4시간봉 차트 — 실전 진입·눌림목·스윙 타점 (20·60선 채널)"),
        ("1h_chart", "⏱️ 7/7. [{label}] 1시간봉 차트 — 데이트레이딩·초단기 타점 트리거 (20·60선 · 볼밴)"),
    ]

    for key, cap_template in tf_chart_order:
        chart_path = results.get(key)
        if chart_path and os.path.exists(chart_path):
            with open(chart_path, "rb") as f:
                requests.post(
                    f"https://api.telegram.org/bot{token}/sendPhoto",
                    data={"chat_id": chat_id, "caption": cap_template.format(label=display_label)},
                    files={"photo": f}
                , timeout=15)

    # 6. 기본 10페이지 + 뉴스 상세 확장 PDF 종합 리포트
    pdf_name = os.path.basename(results["pdf"])
    with open(results["pdf"], "rb") as f:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendDocument",
            data={"chat_id": chat_id, "caption": f"📑 [{display_label}] 멀티 타임프레임 종합 분석 리포트 (기본 10페이지 + 뉴스 상세 확장)"},
            files={"document": (pdf_name, f, "application/pdf")}
        , timeout=15)
    print(f"[{ticker}] 텔레그램 5종 세트 전송 완료!")


def main() -> int:
    parser = argparse.ArgumentParser(description="멀티 타임프레임(주봉·일봉·4시간봉) 종합 기술분석 엔진 v5.0")
    parser.add_argument("--ticker", default="NVDA", help="종목 티커 (예: NVDA, AAPL, TSLA, BTC-USD)")
    parser.add_argument("--outdir", default="/home/fred9303/.hermes/charts", help="출력 폴더")
    parser.add_argument("--send", action="store_true", help="텔레그램 봇으로 요약 브리핑, 차트 세트, 뉴스 상세 확장 PDF 전송")
    args = parser.parse_args()

    resolved_ticker = resolve_ticker(args.ticker.strip())
    print(f"=== {resolved_ticker} 분석 시작 ===")
    print("1~5. 데이터·기술·뉴스 상세 해석 및 PDF 생성 중...")
    results = generate_multi_tf_report_pdf(resolved_ticker, args.outdir)
    print(f"최종 생성 완료: {results['pdf']}")

    if args.send:
        send_to_telegram(results, args.ticker)

    return 0


