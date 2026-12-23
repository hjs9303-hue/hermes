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

def generate_multi_tf_report_pdf(
    ticker: str,
    out_dir: str = "/home/fred9303/.hermes/charts"
) -> dict[str, str]:
    """주봉·일봉·4시간봉을 교차 분석하여 기본 10페이지와 뉴스 상세 확장 PDF를 생성"""
    resolved_ticker = resolve_ticker(ticker.strip())
    out_dir_path = Path(out_dir).resolve()
    out_dir_path.mkdir(parents=True, exist_ok=True)

    print(f"[{resolved_ticker}] (입력: {ticker}) 1단계: 주봉, 일봉, 4시간봉 멀티 타임프레임 데이터 수집 중...")
    dfs = fetch_multi_tf_data(resolved_ticker)

    print(f"[{resolved_ticker}] 2단계: 멀티 타임프레임 종합 분석 및 SSOT 연산 중...")
    analysis = run_multi_tf_analysis(dfs, resolved_ticker)

    print(f"[{resolved_ticker}] 최신 뉴스 수집 및 영향도 평가 중...")
    news_items = enrich_news_interpretation(fetch_and_evaluate_news(resolved_ticker), analysis)
    compound_context = load_compound_news_context(resolved_ticker)
    integrated_judgment = build_integrated_news_judgment(analysis, news_items, compound_context)
    decision = build_evidence_based_decision(analysis, news_items)
    analysis["decision"] = decision

    monthly_img = str(out_dir_path / f"{resolved_ticker}_monthly_chart.png")
    weekly_img = str(out_dir_path / f"{resolved_ticker}_weekly_chart.png")
    weekly_detail_img = str(out_dir_path / f"{resolved_ticker}_weekly_detail_chart.png")
    daily_img = str(out_dir_path / f"{resolved_ticker}_daily_chart.png")
    daily_detail_img = str(out_dir_path / f"{resolved_ticker}_daily_detail_chart.png")
    h4_img = str(out_dir_path / f"{resolved_ticker}_4h_chart.png")
    h1_img = str(out_dir_path / f"{resolved_ticker}_1h_chart.png")
    out_pdf_path = str(out_dir_path / f"{resolved_ticker}_technical_analysis_report.pdf")
    html_path = str(out_dir_path / f"{resolved_ticker}_technical_analysis_report.html")
    decision_path = str(out_dir_path / f"{resolved_ticker}_investment_decision.json")
    Path(decision_path).write_text(
        json.dumps(decision, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"[{ticker}] 3단계: 1/7 월봉 차트 렌더링 중...")
    render_monthly_chart(dfs["monthly"], analysis, monthly_img)

    print(f"[{ticker}] 3단계: 2/7 주봉 차트 렌더링 중...")
    render_weekly_chart(dfs["weekly"], analysis, weekly_img)

    print(f"[{ticker}] 3단계: 3/7 주봉 상세 차트 렌더링 중...")
    render_weekly_detail_chart(dfs["weekly_detail"], analysis, weekly_detail_img)

    print(f"[{ticker}] 3단계: 4/7 일봉 차트 렌더링 중...")
    render_daily_chart(dfs["daily"], analysis, daily_img)

    print(f"[{ticker}] 3단계: 5/7 일봉 상세 차트 렌더링 중...")
    render_daily_detail_chart(dfs["daily_detail"], analysis, daily_detail_img)

    print(f"[{ticker}] 3단계: 6/7 4시간봉 차트 렌더링 중...")
    render_4h_chart(dfs["4h"], analysis, h4_img)

    print(f"[{ticker}] 3단계: 7/7 1시간봉 차트 렌더링 중...")
    render_1h_chart(dfs["1h"], analysis, h1_img)

    # 실전 전략 파라미터 — the decision contract owns whether an entry plan
    # may be shown; derived R:R never re-opens a blocked decision.
    curr_price = analysis["curr_price"]
    vwap_price = analysis.get("vwap", {}).get("vwap") or curr_price
    d_sup = analysis["daily"]["supports"]
    d_res = analysis["daily"]["resistances"]
    atr = analysis["daily"]["atr"]

    decision = analysis["decision"]
    entry_plan = decision["entry_plan"]
    plain_summary = _build_plain_language_summary(analysis, decision)
    if entry_plan["allowed"]:
        entry_target = float(entry_plan["entry"])
        target_1 = float(entry_plan["target"])
        stop_loss = float(entry_plan["stop"])
        risk_val = max(entry_target - stop_loss, 0.01)
        reward_val = max(target_1 - entry_target, 0.01)
        rr_ratio = reward_val / risk_val
    else:
        entry_target = target_1 = stop_loss = rr_ratio = None

    # 동적 기술적 분석 해설 문구 생성
    w_ma20 = analysis['weekly']['ma20']
    w_ma60 = analysis['weekly']['ma60']
    if curr_price >= w_ma20 and curr_price >= w_ma60:
        w_trend_desc = f"20주선(${w_ma20:,.2f}) 및 60주선(${w_ma60:,.2f}) 위에 주가가 안착해 있어 대세 상승의 기조는 견고하게 유지되고 있습니다."
    elif curr_price >= w_ma20:
        w_trend_desc = f"20주선(${w_ma20:,.2f}) 상방을 유지하고 있으나 중기 60주선(${w_ma60:,.2f}) 부근 매물 소화가 필요한 구간입니다."
    elif curr_price >= w_ma60:
        w_trend_desc = f"20주선(${w_ma20:,.2f})을 하회하여 단기 탄력은 둔화되었으나 60주선(${w_ma60:,.2f}) 지지력을 방어하고 있습니다."
    else:
        w_trend_desc = f"20주선(${w_ma20:,.2f}) 및 60주선(${w_ma60:,.2f})을 모두 하회하여 중장기 역배열 하락 조정 압력이 지속되고 있습니다."

    d_ema20 = analysis['daily'].get('ema20') or analysis['daily']['ma20']
    d_ema60 = analysis['daily'].get('ema60') or analysis['daily']['ma40']
    d_ema200 = analysis['daily'].get('ema200') or analysis['daily']['ma200']
    if curr_price >= d_ema200:
        d_ma200_desc = "중장기 EMA200 위를 유지하고 있어 큰 흐름은 상대적으로 안정적입니다."
    else:
        d_ma200_desc = "중장기 EMA200 아래에 있어, 추세 회복 전까지는 보수적으로 접근해야 합니다."

    d_rsi = analysis['daily']['rsi']
    if d_rsi >= 70:
        rsi_zone = "단기 과열권"
        rsi_meaning = "상승 탄력 강하나 차익 실현 매물 출회 경계"
        rsi_action = "추격 매수를 자제하고 지지선 눌림목 형성 시까지 분할 익절 검토가 유리합니다."
    elif d_rsi <= 35:
        rsi_zone = "과매도 침체권"
        rsi_meaning = "단기 하락 과매도 국면으로 투매성 매도 진정 구간"
        rsi_action = "성급한 추격 매도보다는 하단 지지선 확인 후 기술적 반등 흐름을 주시해야 합니다."
    else:
        rsi_zone = "중립 안정권"
        rsi_meaning = "과매수/과매도 부담 없는 건전한 모멘텀"
        rsi_action = "단기 과열이 해소되어 지지선 확인 후 신규 진입에 유리한 환경입니다."

    d_macd_hist = analysis['daily']['macd_hist']
    if d_macd_hist > 0:
        macd_meaning = "상승 모멘텀 우위"
        macd_action = "히스토그램 확장이 유지되는 동안 상방 추세 추종 전략이 유효합니다."
    else:
        macd_meaning = "단기 조정 모멘텀 우세"
        macd_action = "히스토그램이 0선 위로 전환되기 전까지는 성급한 조기 진입을 경계해야 합니다."

    # 실전 전략표 및 손익비(R:R) 매수 금지/관망 연동 가드
    decision_conditions = " · ".join(decision["entry_conditions"])
    decision_unmet = " · ".join(decision["unmet_conditions"]) or "추가 확인 조건 없음"
    decision_blocks = " · ".join(decision["blocks"]) or "차단 조건 없음"
    is_no_buy = not bool(entry_plan["allowed"])
    if is_no_buy:
        entry_target_label = "진입 보류 (현금 확보)"
        entry_target_reason = "대세 하락 및 역배열 국면으로 바닥 수렴 전까지 신규 매수 금지"
        rr_display = "산출 제외 (진입 보류)"
        rr_reason = "매수 금지 및 관망 구간으로 추정 손익비 산출을 잠금 처리함"
        target_1_label = "산출 제외 (진입 보류)"
        target_2_label = "산출 제외 (진입 보류)"
        stop_loss_label = "산출 제외 (진입 보류)"
        target_1_reason = "현재 판단에서는 목표가를 실행 계획으로 제시하지 않습니다."
        target_2_reason = "현재 판단에서는 목표가를 실행 계획으로 제시하지 않습니다."
        stop_loss_reason = "현재 판단에서는 손절가를 실행 계획으로 제시하지 않습니다."
    else:
        entry_target_label = f"${entry_target:,.2f} 부근"
        entry_target_reason = "일봉 및 4시간봉 핵심 지지선 안착 확인 시 1차 진입"
        rr_display = f"1 : {rr_ratio:.2f}"
        rr_reason = "손실 위험 대비 기대 수익률 1:1.5 이상의 통계적 우위 제공"
        target_1_label = f"${target_1:,.2f}"
        target_2_label = "추가 목표 미설정"
        stop_loss_label = f"${stop_loss:,.2f} (이탈 시)"
        target_1_reason = "직전 고점 매물대 및 볼린저 밴드 상단 1차 도달 시 50% 분할 익절"
        target_2_reason = "정본 실행 계획은 1차 목표가만 제공합니다. 추가 목표는 새 판단 전까지 제시하지 않습니다."
        stop_loss_reason = "주요 지지선 붕괴 및 ATR 이탈 시 계획을 무효화"

    if is_no_buy:
        daily_scenario = f"현재 판단은 {decision['state']}입니다. 지지선은 관찰 가격일 뿐, 반등 확인 전에는 목표가·손절가·손익비를 실행 계획으로 산출하지 않습니다."
        h4_guidance = f"4시간봉은 {analysis['4h']['status']} 상태입니다. {decision_unmet} 확인 전까지 단기 지지·저항은 관찰용으로만 사용합니다."
        h4_page_tag = "4P. 단기 관찰 기준 · 20/60 이평선 · 지지저항 · 재평가 기준"
        h4_momentum = f"4시간봉은 <b>{analysis['4h']['status']}</b> 상태입니다. 4H 20이평(${analysis['4h']['ma20']:,.2f}) 회복은 관찰 조건이며, 현재 판단에서는 즉각적인 매수 신호가 아닙니다."
        h4_reassessment_label = "③ 재평가 기준"
    else:
        daily_scenario = f"1차 지지선 ${d_sup[-1]:,.2f}의 지지를 확인한 뒤 반등할 경우 1차 목표가 ${d_res[0]:,.2f}까지의 기술적 반등 공간이 열립니다."
        h4_guidance = f"4시간봉 지지선인 ${analysis['4h']['supports'][-1]:,.2f} 부근에서 분할 매수 타점을 포착하며, 단기 1차 저항선 ${analysis['4h']['resistances'][0]:,.2f} 도달 시 단기 수익 실현을 검토합니다."
        h4_page_tag = "4P. 실전 진입 타점 · 20/60 이평선 · 단기 지지저항 · 무효화 기준선"
        h4_momentum = f"4시간봉은 <b>{analysis['4h']['status']}</b> 상태입니다. 4H 20이평(${analysis['4h']['ma20']:,.2f})을 안정적으로 회복/안착하는지가 진입의 즉각적인 트리거가 됩니다."
        h4_reassessment_label = "③ 무효화 기준"

    print(f"[{ticker}] 4~5단계: 뉴스 상세 포함 통합 HTML 조립 및 PDF 변환 중...")

    display_title = get_chart_title_label(ticker)

    # HTML 템플릿
    html_content = f"""<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <title>[{display_title}] 멀티 타임프레임 종합 기술적 분석 리포트</title>
    <style>
        @page {{
            size: A4;
            margin: 10mm 12mm 10mm 12mm;
            @bottom-right {{
                content: "Page " counter(page) " of " counter(pages);
                font-family: 'NanumSquareRound', sans-serif;
                font-size: 8pt;
                color: #94a3b8;
            }}
            @bottom-left {{
                content: "헤르메스 멀티타임프레임 리포트 | 주봉 · 일봉 · 4시간봉";
                font-family: 'NanumSquareRound', sans-serif;
                font-size: 8pt;
                color: #94a3b8;
            }}
        }}
        * {{ box-sizing: border-box; }}
        body {{
            font-family: 'NanumSquareRound', sans-serif;
            margin: 0;
            padding: 0;
            color: #0f172a;
            background: #ffffff;
            font-size: 8.5pt;
            line-height: 1.35;
        }}
        .clear {{ clear: both; }}
        .header {{
            border-bottom: 2px solid #0f172a;
            padding-bottom: 6px;
            margin-bottom: 10px;
        }}
        .header-left {{ float: left; width: 68%; }}
        .header-right {{ float: right; width: 32%; text-align: right; font-size: 7.8pt; color: #64748b; line-height: 1.3; }}
        .title {{
            font-size: 15pt;
            font-weight: 800;
            color: #0f172a;
            margin: 2px 0 3px 0;
            letter-spacing: -0.5px;
        }}
        .badge {{
            display: inline-block;
            background: #0f172a;
            color: #ffffff;
            font-size: 7.2pt;
            font-weight: 800;
            padding: 2px 6px;
            border-radius: 4px;
            margin-bottom: 2px;
        }}
        .page-tag {{ font-size: 8pt; color: #64748b; font-weight: 700; }}

        .grid-3 {{ display: table; width: 100%; table-layout: fixed; margin-bottom: 8px; }}
        .col-3 {{
            display: table-cell;
            width: 33.333%;
            padding: 0 4px;
            vertical-align: top;
        }}
        .col-3:first-child {{ padding-left: 0; }}
        .col-3:last-child {{ padding-right: 0; }}

        .grid-2 {{ display: table; width: 100%; table-layout: fixed; margin-bottom: 8px; }}
        .col-2 {{
            display: table-cell;
            width: 50%;
            padding: 0 5px;
            vertical-align: top;
        }}
        .col-2:first-child {{ padding-left: 0; }}
        .col-2:last-child {{ padding-right: 0; }}

        .dashboard {{
            display: table;
            width: 100%;
            margin-bottom: 10px;
            border-collapse: separate;
            border-spacing: 5px 0;
        }}
        .card {{
            display: table-cell;
            width: 25%;
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 6px;
            padding: 7px 9px;
            vertical-align: top;
        }}
        .card-label {{ font-size: 7.5pt; color: #64748b; font-weight: 700; margin-bottom: 2px; }}
        .card-val {{ font-size: 10.5pt; font-weight: 800; color: #0f172a; }}
        .card-sub {{ font-size: 7.3pt; color: #64748b; margin-top: 2px; }}

        .section-title {{
            font-size: 10.5pt;
            color: #0f172a;
            font-weight: 800;
            border-bottom: 1.5px solid #cbd5e1;
            padding-bottom: 3px;
            margin-top: 9px;
            margin-bottom: 6px;
        }}
        .chart-box {{
            text-align: center;
            margin: 6px 0;
            border: 1px solid #e2e8f0;
            border-radius: 6px;
            overflow: hidden;
            background: #ffffff;
        }}
        .chart-box img {{
            width: 100%;
            max-height: 485px;
            object-fit: contain;
            display: block;
        }}
        .summary-box {{
            background: #f1f5f9;
            border-left: 3.5px solid #0f172a;
            border-radius: 0 6px 6px 0;
            padding: 7px 10px;
            margin-top: 6px;
            font-size: 8.2pt;
        }}
        .strategy-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 8.3pt;
            margin: 6px 0;
        }}
        .strategy-table th, .strategy-table td {{
            border: 1px solid #cbd5e1;
            padding: 5px 7px;
            text-align: left;
        }}
        .strategy-table th {{ background: #f1f5f9; color: #1e293b; font-weight: 700; }}

        .table-custom {{
            width: 100%;
            border-collapse: collapse;
            font-size: 8pt;
            margin-top: 4px;
        }}
        .table-custom th {{
            background: #f1f5f9;
            color: #334155;
            font-weight: 800;
            padding: 5px 6px;
            border: 1px solid #e2e8f0;
            text-align: left;
        }}
        .table-custom td {{
            padding: 4.5px 6px;
            border: 1px solid #e2e8f0;
            color: #1e293b;
        }}
        .pill {{
            display: inline-block;
            padding: 1.5px 6px;
            border-radius: 4px;
            font-weight: 800;
            font-size: 7.5pt;
        }}

        .indicator-card {{
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 5px;
            padding: 4px 7px;
            margin-bottom: 3px;
            font-size: 7.7pt;
        }}
        .indicator-header {{
            font-weight: 800;
            font-size: 8.6pt;
            color: #0f172a;
            margin-bottom: 2px;
            border-bottom: 1px dashed #cbd5e1;
            padding-bottom: 2px;
        }}
        .step-row {{ margin: 1px 0; }}
        .step-tag {{
            display: inline-block;
            font-weight: 800;
            font-size: 7.2pt;
            padding: 1px 4px;
            border-radius: 3px;
            margin-right: 4px;
        }}
        .tag-val {{ background: #e0f2fe; color: #0369a1; }}
        .tag-mean {{ background: #fef3c7; color: #b45309; }}
        .tag-act {{ background: #dcfce7; color: #15803d; }}

        .news-item {{
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 5px;
            padding: 3px 7px;
            margin-bottom: 3px;
            font-size: 7.1pt;
        }}
        .page-break {{ page-break-before: always; }}
    </style>
</head>
<body>

    <!-- ══════════════════════════════════════════════════════════ -->
    <!-- PAGE 1: 한눈에 보는 종합 결론 (Executive Summary) -->
    <!-- ══════════════════════════════════════════════════════════ -->
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 멀티타임프레임 리포트 · 1페이지</span>
            <h1 class="title">{display_title} 한눈에 보는 종합 결론</h1>
            <div class="page-tag">1P. 종합 판단 · 세 타임프레임 흐름 · 핵심 가격대 · 진입/무효화 전략</div>
        </div>
        <div class="header-right">
            발행일: {datetime.now().strftime('%Y-%m-%d')}<br>
            기준: 주봉(1W) · 일봉(1D) · 4시간봉(4H)<br>
            엔진: Hermes Multi-TF Engine v5.0
        </div>
        <div class="clear"></div>
    </div>

    <!-- 핵심 판단 대형 배너 -->
    <div style="background: #0f172a; border-radius: 8px; padding: 12px 16px; margin-bottom: 12px; color: #ffffff;">
        <div style="display: table; width: 100%;">
            <div style="display: table-cell; width: 60%; vertical-align: middle;">
                <span style="font-size: 8.5pt; color: #94a3b8; font-weight: 700;">근거 기반 최종 판단</span><br>
                <span style="font-size: 16pt; font-weight: 800; color: {decision['state_color']};">
                    {decision['state']}
                </span>
            </div>
            <div style="display: table-cell; width: 40%; vertical-align: middle; text-align: right;">
                <span style="font-size: 8.5pt; color: #94a3b8;">현재가 / ATR</span><br>
                <span style="font-size: 14pt; font-weight: 800; color: #ffffff;">${curr_price:,.2f}</span>
                <span style="font-size: 8.5pt; color: #38bdf8;">(ATR: ${atr:.2f})</span>
            </div>
        </div>
        <div style="margin-top: 8px; padding-top: 8px; border-top: 1px solid #334155; font-size: 9pt; color: #cbd5e1; line-height: 1.55;">
            <b>한 줄 결론:</b> {plain_summary['conclusion']}<br>
            <b>왜 이렇게 보나:</b> {plain_summary['reason']}<br>
            <b>오늘 할 일:</b> {plain_summary['action']}<br>
            <b>추가 확인:</b> {decision_unmet}<br>
            <b>뉴스 상태:</b> {decision['news']['state']} — {decision['news']['note']}
        </div>
    </div>

    <!-- 3 타임프레임 흐름 진단 테이블 -->
    <div class="section-title">1. 세 타임프레임 연계 흐름 진단</div>
    <table class="strategy-table">
        <tr>
            <th width="20%">타임프레임</th>
            <th width="15%">역할</th>
            <th width="20%">현재 추세 상태</th>
            <th width="45%">핵심 기술적 근거 및 해석</th>
        </tr>
        <tr>
            <td><b>주봉 (Weekly)</b></td>
            <td>큰 방향 확인</td>
            <td><b style="color: {analysis['weekly']['trend_color']}">{analysis['weekly']['trend']}</b></td>
            <td>{analysis['weekly']['status']} (장기 지지: ${analysis['weekly']['support']:,.2f})</td>
        </tr>
        <tr>
            <td><b>일봉 (Daily)</b></td>
            <td>메인 추세 판단</td>
            <td><b style="color: {analysis['daily']['trend_color']}">{analysis['daily']['trend']}</b></td>
            <td>{analysis['daily']['status']} (EMA20: {_format_price_or_pending(analysis['daily'].get('ema20'))} | EMA200: {_format_price_or_pending(analysis['daily'].get('ema200'))})</td>
        </tr>
        <tr>
            <td><b>4시간봉 (4-Hour)</b></td>
            <td>실전 진입/실행</td>
            <td><b style="color: {analysis['4h']['trend_color']}">{analysis['4h']['trend']}</b></td>
            <td>{analysis['4h']['status']} (단기 지지선: {_format_price_or_pending(analysis['4h']['supports'][-1] if analysis['4h']['supports'] else None)})</td>
        </tr>
    </table>

    <!-- 핵심 가격 매트릭스 -->
    <div class="section-title" style="margin-top: 10px;">2. 한눈에 보는 핵심 가격 구간</div>
    <div class="dashboard">
        <div class="card">
            <div class="card-label">장기 대세 지지 (주봉)</div>
            <div class="card-val">{_format_price_or_pending(analysis['synthesis']['long_support'])}</div>
            <div class="card-sub">주봉 직전 피봇 저점</div>
        </div>
        <div class="card">
            <div class="card-label">중기 핵심 지지 (일봉)</div>
            <div class="card-val">{_format_price_or_pending(analysis['synthesis']['daily_support'])}</div>
            <div class="card-sub">일봉 1차 지지선</div>
        </div>
        <div class="card">
            <div class="card-label">단기 저항선 (4시간봉)</div>
            <div class="card-val">{_format_price_or_pending(analysis['synthesis']['short_resistance'])}</div>
            <div class="card-sub">단기 돌파 필요 매물대</div>
        </div>
        <div class="card">
            <div class="card-label">장기 상단 저항 (주봉)</div>
            <div class="card-val">${analysis['weekly']['resistance']:,.2f}</div>
            <div class="card-sub">주봉 고점 매물대</div>
        </div>
    </div>

    <!-- 실행 전략 가이드 -->
    <div class="section-title" style="margin-top: 10px;">3. 현 시점 실행 전략</div>
    <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px 12px; font-size: 8.8pt; line-height: 1.6;">
        <p style="margin: 2px 0;"><b>• 진입 조건:</b> {decision_conditions}</p>
        <p style="margin: 2px 0;"><b>• 현재 미충족:</b> {decision_unmet}</p>
        <p style="margin: 2px 0; color: #dc2626;"><b>• 무효화 기준:</b> {decision['key_prices']['invalidation'] if decision['key_prices']['invalidation'] is not None else '데이터 확인 필요'} — 지지 논리 훼손 시 재평가합니다.</p>
    </div>

    <div class="page-break"></div>

    <!-- ══════════════════════════════════════════════════════════ -->
    <!-- PAGE 2: 주봉 분석 (대형 차트 + 장기 추세 해설) -->
    <!-- ══════════════════════════════════════════════════════════ -->
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 멀티타임프레임 리포트 · 2페이지</span>
            <h1 class="title">{display_title} 주봉 분석</h1>
            <div class="page-tag">2P. 큰 방향 확인 · 20/60/120주 이평선 · 볼린저밴드 · 장기 지지저항</div>
        </div>
        <div class="header-right">
            장기 추세: <b style="color: {analysis['weekly']['trend_color']};">{analysis['weekly']['trend']}</b><br>
            주봉 20주선: ${analysis['weekly']['ma20']:,.2f}
        </div>
        <div class="clear"></div>
    </div>

    <div class="chart-box">
        <img src="{weekly_img}" alt="주봉 차트">
    </div>

    <div class="summary-box">
        <p style="margin: 2px 0;"><b>① 장기 상승/하락 추세 구조:</b> {analysis['weekly']['status']}. {w_trend_desc}</p>
        <p style="margin: 2px 0;"><b>② 주봉 지지선 및 저항 매물대:</b> 장기 1차 지지선은 <b>${analysis['weekly']['support']:,.2f}</b>에 형성되어 있으며, 장기 상단 돌파 목표선은 <b>${analysis['weekly']['resistance']:,.2f}</b>입니다.</p>
        <p style="margin: 2px 0;"><b>③ 장기 관점의 리스크 관리:</b> 주봉 볼린저 밴드 상단 이탈 후 되돌림이 발생하는 경우 20주선 지지 테스트가 수반될 수 있으므로, 고점 추격보다는 주봉 눌림목에서의 매집이 유리합니다.</p>
    </div>

    <div class="page-break"></div>

    <!-- ══════════════════════════════════════════════════════════ -->
    <!-- PAGE 3: 일봉 분석 (대형 차트 + 현재 핵심 판단) -->
    <!-- ══════════════════════════════════════════════════════════ -->
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 멀티타임프레임 리포트 · 3페이지</span>
            <h1 class="title">{display_title} 일봉 분석</h1>
            <div class="page-tag">3P. 현재 메인 판단 · 5/20/40/200 이평선 · 볼밴 수축확장 · 지지저항</div>
        </div>
        <div class="header-right">
            일봉 추세: <b style="color: {analysis['daily']['trend_color']};">{analysis['daily']['trend']}</b><br>
            20일선: ${analysis['daily']['ma20']:,.2f} | 200일선: ${analysis['daily']['ma200']:,.2f}
        </div>
        <div class="clear"></div>
    </div>

    <div class="chart-box">
        <img src="{daily_img}" alt="일봉 차트">
    </div>

    <div class="summary-box">
        <p style="margin: 2px 0;"><b>① 이평선 배열 및 현재 위치:</b> 주가는 ${curr_price:,.2f}로 <b>{analysis['daily']['status']}</b>입니다. <b>주황</b>(EMA20: ${d_ema20:,.2f}), <b>노랑</b>(EMA60: ${d_ema60:,.2f}), <b>하늘색</b>(EMA200: ${d_ema200:,.2f})의 배열을 보면 {d_ma200_desc}</p>
        <p style="margin: 2px 0;"><b>② 볼린저 밴드 채널 진단:</b> 상한(${analysis['daily']['bb_upper']:,.2f})과 하한(${analysis['daily']['bb_lower']:,.2f}) 사이에서 밴드 수축 후 중심선(${analysis['daily']['bb_mid']:,.2f}) 부근 공방전이 진행 중입니다.</p>
        <p style="margin: 2px 0;"><b>③ 일봉 핵심 시나리오:</b> {daily_scenario}</p>
    </div>

    <div class="page-break"></div>

    <!-- ══════════════════════════════════════════════════════════ -->
    <!-- PAGE 4: 4시간봉 분석 (실전 진입 / 손절 / 단기 대응) -->
    <!-- ══════════════════════════════════════════════════════════ -->
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 멀티타임프레임 리포트 · 4페이지</span>
            <h1 class="title">{display_title} 4시간봉 분석</h1>
            <div class="page-tag">{h4_page_tag}</div>
        </div>
        <div class="header-right">
            단기 흐름: <b style="color: {analysis['4h']['trend_color']};">{analysis['4h']['trend']}</b><br>
            4H 20이평: ${analysis['4h']['ma20']:,.2f}
        </div>
        <div class="clear"></div>
    </div>

    <div class="chart-box">
        <img src="{h4_img}" alt="4시간봉 차트">
    </div>

    <div class="summary-box">
        <p style="margin: 2px 0;"><b>① 단기 모멘텀 및 20/60선 상태:</b> {h4_momentum}</p>
        <p style="margin: 2px 0;"><b>② 단기 대응:</b> {h4_guidance}</p>
        <p style="margin: 2px 0; color: #dc2626;"><b>{h4_reassessment_label}:</b> {decision['key_prices']['invalidation'] if decision['key_prices']['invalidation'] is not None else '데이터 확인 필요'} — 현재 판단의 근거가 훼손되면 재평가합니다.</p>
    </div>

    <div class="page-break"></div>

    <!-- ══════════════════════════════════════════════════════════ -->
    <!-- PAGE 5: 통합 기술적 분석 (세 타임프레임 결합 & 핵심 근거) -->
    <!-- ══════════════════════════════════════════════════════════ -->
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 멀티타임프레임 리포트 · 5페이지</span>
            <h1 class="title">{display_title} 통합 기술적 분석</h1>
            <div class="page-tag">5P. 세 타임프레임 유기적 결합 · 충돌 해소 · 헤르메스 종합 진단 스코어</div>
        </div>
        <div class="header-right">
            복합 스코어: <b>{analysis['hermes_base'].get('composite_score', 50)}점</b><br>
            레짐: <b>{analysis['hermes_base'].get('regime', 'neutral').upper()}</b>
        </div>
        <div class="clear"></div>
    </div>

    <!-- 종합 스코어 바 -->
    <div style="background: #0f172a; color: #ffffff; padding: 7px 12px; border-radius: 6px; margin-bottom: 10px; display: table; width: 100%;">
        <div style="display: table-cell; width: 32%; vertical-align: middle;">
            <span style="font-size: 8pt; color: #94a3b8;">헤르메스 복합 기술 스코어</span><br>
            <span style="font-size: 13pt; font-weight: 800; color: #38bdf8;">{analysis['hermes_base'].get('composite_score', 50)} / 100</span>
        </div>
        <div style="display: table-cell; width: 38%; vertical-align: middle;">
            <span style="font-size: 8pt; color: #94a3b8;">세 타임프레임 정합도</span><br>
            <span style="font-size: 10.5pt; font-weight: 800; color: #ffffff;">{analysis['synthesis']['verdict']}</span>
        </div>
        <div style="display: table-cell; width: 30%; vertical-align: middle; text-align: right;">
            <span style="font-size: 8pt; color: #94a3b8;">지표 신호 충돌 (Conflict)</span><br>
            <span style="font-size: 9.5pt; font-weight: 800; color: {'#ef4444' if analysis['conflict'].get('conflict') else '#10b981'};">
                {'충돌 감지' if analysis['conflict'].get('conflict') else '충돌 없음 (양호)'}
            </span>
        </div>
    </div>

    <div class="section-title">통합 흐름과 시장 국면 분석</div>
    <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 9px 12px; font-size: 8.7pt; line-height: 1.6; margin-bottom: 8px;">
        <p style="margin: 3px 0;">• <b>큰 그림과 작은 그림의 조화:</b> 주봉은 <b>{analysis['weekly']['trend']}</b> 추세로 장기 펀더멘털과 수급의 상방을 보장하고 있으며, 일봉은 <b>{analysis['daily']['trend']}</b> 국면으로 매수자에게 유리한 가격 조정을 형성하고 있습니다. 4시간봉은 <b>{analysis['4h']['trend']}</b> 흐름으로 단기 진입 타이밍을 조율하고 있습니다.</p>
        <p style="margin: 3px 0;">• <b>결론적 전략:</b> {analysis['synthesis']['narrative_core']}</p>
    </div>

    <div class="section-title">스마트 머니 & 기관 수급 핵심 레벨</div>
    <div class="dashboard">
        <div class="card" style="width: 33.3%;">
            <div class="card-label">기관 VWAP 단가</div>
            <div class="card-val">${vwap_price:,.2f}</div>
            <div class="card-sub">현재가 대비: {((curr_price - vwap_price)/vwap_price*100):+.1f}%</div>
        </div>
        <div class="card" style="width: 33.3%;">
            <div class="card-label">최근 공정가치갭 (FVG)</div>
            <div class="card-val">{f"${analysis['fvg']['bullish_fvg'][-1]['low']:,.1f}~${analysis['fvg']['bullish_fvg'][-1]['high']:,.1f}" if analysis['fvg'].get('bullish_fvg') else "자연 해소"}</div>
            <div class="card-sub">유동성 자석 가격대</div>
        </div>
        <div class="card" style="width: 33.3%;">
            <div class="card-label">스마트 머니 오더블록 (OB)</div>
            <div class="card-val">{f"${analysis['order_block']['bullish_ob'][-1]['low']:,.1f}~${analysis['order_block']['bullish_ob'][-1]['high']:,.1f}" if analysis['order_block'].get('bullish_ob') else "지지 블록 형성"}</div>
            <div class="card-sub">기관 매집 유효 구간</div>
        </div>
    </div>

    <div class="summary-box" style="border-left-color: #8b5cf6; background: #f5f3ff;">
        <p style="margin: 2px 0;"><b>💡 헤르메스 종합 코멘트:</b> {analysis['hermes_base'].get('explanation', {}).get('why', '추세와 수급이 균형을 이루고 있습니다.')} <b>주의점:</b> {analysis['hermes_base'].get('explanation', {}).get('caution', '없음')}</p>
    </div>

    <div class="page-break"></div>

    <!-- ══════════════════════════════════════════════════════════ -->
    <!-- PAGE 6: 보조지표 + 뉴스 + 실전 전략 & 5년 복리 원칙 -->
    <!-- ══════════════════════════════════════════════════════════ -->
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 멀티타임프레임 리포트 · 10페이지 중 6페이지</span>
            <h1 class="title">{display_title} 보조지표 · 뉴스 · 실전 전략</h1>
            <div class="page-tag">6P. 핵심 보조지표 정량해설 · 뉴스 영향도 평가 · 실전 전략표 · 5년 복리 4대 원칙</div>
        </div>
        <div class="header-right">
            손익비(R:R): <b>{rr_display}</b><br>
            자산 보호 원칙 적용
        </div>
        <div class="clear"></div>
    </div>

    <!-- 각 지표를 현재 상태 -> 쉬운 뜻 -> 확인 행동 순서로 설명한다. -->
    <div class="section-title">1. 차트를 읽는 핵심 기준</div>
    <div class="grid-2">
        {_build_indicator_learning_cards(analysis)}
    </div>
    <div class="section-title">2. 힘과 변동성 확인</div>
    <div class="grid-2">
        <div class="col-2">
            <div class="indicator-card">
                <div class="indicator-header">① 거래량 (Volume & 20MA)</div>
                <div class="step-row"><span class="step-tag tag-val">수치</span>최근 거래량 20일 평균 대비 <b>{analysis['daily']['vol_ratio']:.2f}배</b></div>
                <div class="step-row"><span class="step-tag tag-mean">의미</span>수급 {'확장' if analysis['daily']['vol_ratio']>=1.0 else '수축'} 국면</div>
                <div class="step-row"><span class="step-tag tag-act">해석</span>저항 돌파 시 1.5배 이상 거래량이 동반되어야 추세 신뢰도가 극대화됩니다.</div>
            </div>
            <div class="indicator-card">
                <div class="indicator-header">② RSI (14)</div>
                <div class="step-row"><span class="step-tag tag-val">수치</span>RSI: <b>{analysis['daily']['rsi']:.1f}</b> ({rsi_zone})</div>
                <div class="step-row"><span class="step-tag tag-mean">의미</span>{rsi_meaning}</div>
                <div class="step-row"><span class="step-tag tag-act">해석</span>{rsi_action}</div>
            </div>
        </div>
        <div class="col-2">
            <div class="indicator-card">
                <div class="indicator-header">③ MACD (12, 26, 9)</div>
                <div class="step-row"><span class="step-tag tag-val">수치</span>MACD: {analysis['daily']['macd']:.2f} | 히스토: <b>{analysis['daily']['macd_hist']:+.2f}</b></div>
                <div class="step-row"><span class="step-tag tag-mean">의미</span>{macd_meaning}</div>
                <div class="step-row"><span class="step-tag tag-act">해석</span>{macd_action}</div>
            </div>
            <div class="indicator-card">
                <div class="indicator-header">④ ATR (14일 변동성)</div>
                <div class="step-row"><span class="step-tag tag-val">수치</span>진폭: <b>${analysis['daily']['atr']:.2f} ({analysis['daily']['atr_pct']:.1f}%)</b></div>
                <div class="step-row"><span class="step-tag tag-mean">의미</span>20일 평균 대비 변동성 <b>{analysis['daily']['volatility_shift']:+.1f}%</b></div>
                <div class="step-row"><span class="step-tag tag-act">해석</span>스탑로스는 1.0~1.5 ATR(${analysis['daily']['atr']*1.0:.2f}~${analysis['daily']['atr']*1.5:.2f})로 설정하여 시장 노이즈 청산을 방지합니다.</div>
            </div>
        </div>
    </div>

    <!-- 뉴스 영향도 평가 -->
    <div class="section-title" style="margin-top: 6px;">3. 최신 종목 뉴스와 전략적 영향도</div>
    {''.join([f'''
    <div class="news-item">
        <div style="display: flex; justify-content: space-between;">
            <b>[{escape(str(n["date"]))}] {escape(str(n.get("headline_ko", n["title"])))}</b>
            <span style="background: {n["impact_color"]}; color: #ffffff; font-size: 6.8pt; font-weight: 800; padding: 1px 5px; border-radius: 3px; float: right;">{n["impact"]}</span>
        </div>
        <div style="font-size: 7.2pt; color: #64748b; margin: 1px 0;">반영: <b>{n["horizon"]}</b> | 선반영: <b>{n["priced_in"]}</b></div>
        <div style="font-size: 7.2pt; color: #64748b; margin: 1px 0;">근거: <b>{escape(str(n.get("confidence_ko", "낮음")))}</b> · 출처품질: <b>{escape(str(n.get("source_quality_ko", "낮음")))}</b> · 국면: <b>{escape(str(n.get("market_regime_ko", "혼조장")))}</b> · 출처: <b>{escape(str(n.get("source", "출처 미상")))}</b> | {f'<a href="{escape(str(n.get("source_url", "")), quote=True)}">원문 열기</a>' if str(n.get("source_url", "")).startswith(("http://", "https://")) else "원문 링크 없음"}</div>
        <div style="color: #475569;">• <b>뉴스 내용:</b> {escape(str(n.get("news_detail_ko", n.get("evidence_ko", "제공된 뉴스 내용 없음"))))[:260].replace(chr(10), "<br>")}</div>
        <div style="color: #334155;">• <b>본질:</b> {escape(str(n.get("essence_ko", n["meaning"])))}</div>
        <div style="color: #334155;">• <b>가격 반영:</b> {escape(str(n.get("price_reflection_ko", "현재 가격 반영 데이터 없음")))}</div>
        <div style="color: #334155;">• <b>판정:</b> {escape(str(n.get("alignment_ko", "확인 필요")))} · <b>실패 위험:</b> {escape(str(n.get("failure_risk_ko", "확인 필요")))}</div>
    </div>
    ''' for n in news_items[:2]]) if news_items else '<p class="analysis-text">최근 수집된 개별 이슈가 없습니다.</p>'}

    <div class="summary-box" style="border-left-color: #0f766e; background: #f0fdfa; margin-top: 6px;">
        <b>4. 뉴스·기술·과거결과 통합 판정: {escape(str(integrated_judgment['grade']))}등급</b> · 판정 신뢰도: <b>{escape(str(integrated_judgment['confidence']))}</b><br>
        뉴스 방향: {escape(integrated_judgment['news_direction'])} · 기술 방향: {escape(integrated_judgment['technical_direction'])}<br>
        판정 근거: {escape(integrated_judgment['reason'])}<br>
        과거 복기: {escape(integrated_judgment['historical_note'])}<br>
        뉴스 유형 복기: {escape(integrated_judgment['type_note'])}<br>
        시간순 인과 후보: {escape(integrated_judgment['causal_note'])}<br>
        방향 보정: {escape(integrated_judgment['direction_note'])}<br>
        최종 대응: {escape(integrated_judgment['action'])}
    </div>
    <div class="summary-box" style="border-left-color: #64748b; background: #f8fafc; margin-top: 6px;">
        <b>5. 과거 유사뉴스·관계 종목</b><br>
        관계 종목: {escape(', '.join(f"{p['peer']}({p['samples']}건, {p['average_return_percent']:+.2f}%)" for p in compound_context.get('peers', [])[:3]) or '관측 부족')}<br>
        유사뉴스: {escape(', '.join(f"{s['event_id']}({s['similarity']:.2f})" for s in compound_context.get('similar', [])[:2]) or '유사 기록 부족')}
    </div>

    <!-- 실전 전략표 -->
    <div class="section-title" style="margin-top: 6px;">4. 실전 매매 전략과 손익비 계획</div>
    <table class="strategy-table">
        <tr>
            <th width="24%">구분</th>
            <th width="32%">권장 가격대</th>
            <th width="44%">전략적 실행 근거</th>
        </tr>
        <tr>
            <td><b>1차 분할 매수 타점</b></td>
            <td><b>{entry_target_label}</b></td>
            <td>{entry_target_reason}</td>
        </tr>
        <tr>
            <td><b>1차 목표가 (단기)</b></td>
            <td><b>{target_1_label}</b></td>
            <td>{target_1_reason}</td>
        </tr>
        <tr>
            <td><b>2차 목표가 (추세)</b></td>
            <td><b>{target_2_label}</b></td>
            <td>{target_2_reason}</td>
        </tr>
        <tr>
            <td><b>엄격한 손절 기준선</b></td>
            <td><b>{stop_loss_label}</b></td>
            <td>{stop_loss_reason}</td>
        </tr>
        <tr>
            <td><b>추정 손익비 (R:R)</b></td>
            <td><b>{rr_display}</b></td>
            <td>{rr_reason}</td>
        </tr>
    </table>

    <!-- PAGE 7: 5년 복리 매매 원칙 -->
    <div class="page-break"></div>
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 상세 해설 · 11페이지 중 7페이지</span>
            <h1 class="title">{display_title} 5년 복리 매매 원칙</h1>
            <div class="page-tag">뉴스와 기술 신호를 장기적으로 학습·복리화하는 실행 규칙</div>
        </div>
        <div class="clear"></div>
    </div>
    <div class="section-title" style="margin-top: 6px;">1. 헤르메스 5년 복리 매매 4대 철칙 (Discipline Checklist)</div>
    <div style="background: #f0fdf4; border: 1px solid #bbf7d0; border-left: 3.5px solid #16a34a; padding: 4px 8px; border-radius: 0 5px 5px 0; font-size: 7.2pt; line-height: 1.2;">
        <p style="margin: 1px 0;"><b>① 근거 없는 물타기 절대 금지:</b> 최초 매수 진입 시 수립했던 기술적 지지 논리가 훼손되면 추가 매수가 아니라 계획된 손절을 칼같이 단행한다.</p>
        <p style="margin: 1px 0;"><b>② 손익비 1:1.5 미만 진입 금지:</b> 기대 수익폭이 손절 폭보다 현저히 크지 않은 애매한 중간 가격대에서는 절대 추격 매수하지 않는다.</p>
        <p style="margin: 1px 0;"><b>③ 차트 + 보조지표 크로스 체크:</b> 캔들/이평선 형태와 RSI/MACD 다이버전스, VWAP 위치를 상호 검증한 후 일치도가 높을 때만 베팅한다.</p>
        <p style="margin: 1px 0;"><b>④ 자산 배분 및 현금 비중 준수:</b> 단일 종목 최대 투자 비중은 총자산의 15~20%를 초과하지 않으며, 돌발 하락에 대비해 20%의 현금을 상시 확보한다.</p>
    </div>

    <!-- PAGE 8: 뉴스 본질과 인과 경로 상세 해설 -->
    <div class="page-break"></div>
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 상세 해설 · 11페이지 중 8페이지</span>
            <h1 class="title">{display_title} 뉴스 본질과 영향 경로</h1>
            <div class="page-tag">어려운 뉴스를 쉬운 말로 풀이하고 기술 신호와 연결한 상세 설명</div>
        </div>
        <div class="clear"></div>
    </div>
    <div class="section-title">1. 한 문장으로 이해하는 현재 상황</div>
    <div class="summary-box" style="border-left-color: #2563eb; background: #eff6ff; font-size: 10pt; line-height: 1.7;">
        <b>쉽게 말하면:</b> {escape(integrated_judgment['action'])}.<br>
        현재 뉴스 방향은 <b>{escape(integrated_judgment['news_direction'])}</b>, 기술적 방향은 <b>{escape(integrated_judgment['technical_direction'])}</b>입니다.<br>
        따라서 뉴스만 보고 판단하지 않고, 실제 가격 반응과 지지·저항 확인을 우선합니다.
    </div>
    <div class="section-title">2. 뉴스별 본질·인과 후보·실패 위험</div>
    {''.join([f'''
    <div class="indicator-card" style="font-size: 6.8pt; line-height: 1.14; padding: 2px 5px; margin-bottom: 1px; break-inside: avoid;">
        <div class="indicator-header">{idx}. {escape(str(n.get("headline_ko", n.get("title", "뉴스"))))}</div>
        <div><b>뉴스 내용:</b> {escape(str(n.get("news_detail_ko", n.get("evidence_ko", "제공된 뉴스 내용 없음")))).replace(chr(10), "<br>")}</div>
        <div><b>본질:</b> {escape(str(n.get("essence_ko", "뉴스의 사업적 의미를 해석합니다.")))}</div>
        <div><b>배울 점:</b> {escape(str(n.get("learning_point_ko", "뉴스와 가격 반응을 함께 확인합니다.")))}</div>
        <div><b>가격 반영:</b> {escape(str(n.get("price_reflection_ko", "현재 가격 반영 데이터 없음")))}</div>
        <div><b>영향 경로:</b> {escape(str(n.get("causal_candidate_ko", "가격 반응 확인 필요")))}</div>
        <div><b>기술 연결:</b> {escape(str(n.get("technical_relation_ko", "기술 신호 확인 필요")))}</div>
        <div><b>실패 위험:</b> {escape(str(n.get("failure_risk_ko", "확인 필요")))}</div>
        <div><b>행동:</b> {escape(str(n.get("action_ko", "추격 진입을 피하고 확인 대기")))}</div>
    </div>
    ''' for idx, n in enumerate(news_items[:4], 1)]) if news_items else '<div class="summary-box">수집된 뉴스가 없습니다.</div>'}
    <div class="section-title">3. 인과관계 해석의 한계</div>
    <div class="summary-box" style="border-left-color: #f59e0b; background: #fffbeb; line-height: 1.6;">
        <b>중요:</b> 아래 경로는 과거에 반복 관측된 후보입니다. 뉴스가 가격을 반드시 움직였다는 확정 인과가 아닙니다.<br>
        시장 전체 방향, 금리, 환율, 선반영, 거래량 부족이 동시에 영향을 줄 수 있으므로 지지선과 무효화 가격을 함께 확인합니다.
    </div>

    <!-- PAGE 9: 과거 복리와 관계망 쉬운 풀이 -->
    <div class="page-break"></div>
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 상세 해설 · 11페이지 중 9페이지</span>
            <h1 class="title">{display_title} 과거 데이터 복리 연결</h1>
            <div class="page-tag">과거 결과가 현재 판단에 어떻게 반영되는지 쉽게 설명</div>
        </div>
        <div class="clear"></div>
    </div>
    <div class="section-title">1. 과거 결과 요약</div>
    <div class="dashboard">
        <div class="card" style="width: 33.3%;"><div class="card-label">종합 판정</div><div class="card-val">{escape(integrated_judgment['grade'])}등급</div><div class="card-sub">신뢰도 {escape(integrated_judgment['confidence'])}</div></div>
        <div class="card" style="width: 33.3%;"><div class="card-label">종목 과거 결과</div><div class="card-val">{escape(integrated_judgment['historical_note'])}</div><div class="card-sub">표본이 많을수록 신뢰도 상승</div></div>
        <div class="card" style="width: 33.3%;"><div class="card-label">방향 보정</div><div class="card-val" style="font-size: 12pt;">{escape(integrated_judgment['direction_note'])}</div><div class="card-sub">과거 예측 적중률 기준</div></div>
    </div>
    <div class="section-title">2. 관계 종목을 보는 방법</div>
    <div class="summary-box" style="line-height: 1.7;">
        <b>관계 종목:</b> {escape(', '.join(f"{p['peer']} · {p['samples']}건 · 평균 {p['average_return_percent']:+.2f}%" for p in compound_context.get('peers', [])[:5]) or '관측된 관계 데이터가 부족합니다.')}<br>
        <b>시간순 인과 후보:</b> {escape(integrated_judgment['causal_note'])}<br>
        <b>유사 과거뉴스:</b> {escape(', '.join(f"사건 {s['event_id']} · 유사도 {s['similarity']:.2f}" for s in compound_context.get('similar', [])[:5]) or '유사 기록이 부족합니다.')}
    </div>
    <div class="section-title">3. 어려운 용어 풀이</div>
    <table class="strategy-table">
        <tr><th>용어</th><th>쉬운 뜻</th><th>이 보고서에서의 의미</th></tr>
        <tr><td>지지선</td><td>가격이 잘 버티는 구간</td><td>이탈하면 매수 논리가 약해지는 기준</td></tr>
        <tr><td>저항선</td><td>가격이 자주 막히는 구간</td><td>돌파와 거래량을 함께 확인하는 기준</td></tr>
        <tr><td>선반영</td><td>좋은 뉴스가 미리 가격에 반영된 상태</td><td>뉴스 발표 후 오히려 차익실현이 나올 수 있음</td></tr>
        <tr><td>인과 후보</td><td>반복해서 관찰된 영향 경로</td><td>확정 법칙이 아니라 검증 중인 가설</td></tr>
        <tr><td>복리 학습</td><td>판단 결과를 다음 판단에 누적하는 구조</td><td>뉴스·가격·복기를 계속 연결하는 과정</td></tr>
    </table>

    <!-- PAGE 10: 과거 데이터 근거표 -->
    <div class="page-break"></div>
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 상세 리포트 · 11페이지 중 10페이지</span>
            <h1 class="title">{display_title} 과거 데이터 근거표</h1>
            <div class="page-tag">현재 판단이 어떤 과거 기록에서 나왔는지 확인하는 페이지</div>
        </div>
        <div class="clear"></div>
    </div>
    <div class="section-title">1. 종목 과거 결과</div>
    <table class="strategy-table">
        <tr><th>항목</th><th>표본</th><th>결과</th><th>해석</th></tr>
        <tr><td>종목 전체</td><td>{escape(str((compound_context.get('reaction') or {}).get('samples', '부족')))}건</td><td>{escape(str((compound_context.get('reaction') or {}).get('accuracy_percent', '미산출')))}%</td><td>전체 뉴스 방향 예측의 과거 적중도</td></tr>
        <tr><td>평균 수익률</td><td>24시간 기준</td><td>{escape(str((compound_context.get('reaction') or {}).get('average_return_percent', '미산출')))}%</td><td>평균 결과이며 미래 수익을 보장하지 않음</td></tr>
        <tr><td>95% 신뢰구간</td><td>통계 범위</td><td>{escape(str((compound_context.get('reaction') or {}).get('accuracy_lower_percent', '미산출')))}~{escape(str((compound_context.get('reaction') or {}).get('accuracy_upper_percent', '미산출')))}%</td><td>표본 불확실성을 포함한 범위</td></tr>
    </table>
    <div class="section-title">2. 뉴스 유형별 과거 결과</div>
    <table class="strategy-table">
        <tr><th>뉴스 유형</th><th>표본</th><th>평균 수익률</th><th>적중률</th></tr>
        {''.join(f'<tr><td>{escape(str(x.get("event_type", "미분류")))}</td><td>{x.get("samples", 0)}건</td><td>{float(x.get("average_return_percent", 0)):+.2f}%</td><td>{x.get("accuracy_percent", "미산출")}%</td></tr>' for x in compound_context.get("type_reactions", [])[:6]) or '<tr><td colspan="4">유형별 과거 평가 부족</td></tr>'}
    </table>
    <div class="section-title">3. 근거 읽는 법</div>
    <div class="summary-box" style="line-height: 1.7; background: #f8fafc;">
        표본이 많아도 평균 수익률이 음수이면 뉴스 신호를 강화하지 않습니다.<br>
        적중률이 높아도 신뢰구간이 넓으면 확신을 낮춥니다.<br>
        과거 결과는 현재 판단의 보조 근거이며, 기술적 무효화 가격보다 우선하지 않습니다.
    </div>

    <!-- PAGE 11: 실행 시나리오와 무효화 기준 -->
    <div class="page-break"></div>
    <div class="header">
        <div class="header-left">
            <span class="badge">헤르메스 상세 리포트 · 11페이지 중 11페이지</span>
            <h1 class="title">{display_title} 실행 시나리오와 위험관리</h1>
            <div class="page-tag">뉴스 해석을 실제 행동 기준으로 바꾸는 마지막 페이지</div>
        </div>
        <div class="clear"></div>
    </div>
    <div class="section-title">1. 상승 시나리오</div>
    <div class="summary-box" style="border-left-color: #16a34a; background: #f0fdf4; line-height: 1.7;">
        <b>조건:</b> 지지선 안착 · 거래량 평균 이상 · MACD 개선<br>
        <b>뉴스 해석:</b> 긍정 뉴스가 과거 결과와 충돌하지 않고 관계 종목도 같은 방향<br>
        <b>행동:</b> 1차 소액 진입 후 확인된 돌파에서 2차 분할 대응<br>
        <b>금지:</b> 뉴스 제목만 보고 저항선 아래에서 추격 매수
    </div>
    <div class="section-title">2. 하락 시나리오</div>
    <div class="summary-box" style="border-left-color: #dc2626; background: #fef2f2; line-height: 1.7;">
        <b>조건:</b> 지지선 이탈 · 거래량 증가한 매도 · MACD 음수 확대<br>
        <b>뉴스 해석:</b> 부정 뉴스와 과거 부정 반응이 반복되거나 시장 전체가 반대 방향<br>
        <b>행동:</b> 신규 진입 보류, 보유 중이면 사전에 정한 무효화 가격 확인<br>
        <b>금지:</b> 손실을 줄이기 위한 근거 없는 물타기
    </div>
    <div class="section-title">3. 판단 무효화 기준</div>
    <table class="strategy-table">
        <tr><th>무효화 원인</th><th>의미</th><th>대응</th></tr>
        <tr><td>뉴스 원문 변경·정정</td><td>기초 근거가 사라짐</td><td>뉴스 등급 재계산</td></tr>
        <tr><td>지지선 종가 이탈</td><td>기술적 전제가 깨짐</td><td>진입 보류·손절 기준 확인</td></tr>
        <tr><td>거래량 없는 돌파</td><td>수요 확인 부족</td><td>추격 금지·재확인 대기</td></tr>
        <tr><td>관계 종목 동반 약세</td><td>개별 호재의 시장 지지 부족</td><td>관망 등급 유지</td></tr>
    </table>
    <div class="summary-box" style="border-left-color: #7c3aed; background: #f5f3ff; line-height: 1.7;">
        <b>최종 원칙:</b> 뉴스는 방향을 제시하고, 과거 데이터는 확률을 보정하며, 기술적 가격은 실제 행동 여부를 결정합니다.
    </div>

</body>
</html>"""

    html_content = localize_report_prices(html_content, ticker)

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"[{ticker}] weasyprint로 뉴스 상세 포함 고화질 PDF 렌더링 중...")
    res = subprocess.run(["weasyprint", html_path, out_pdf_path], capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        print(f"weasyprint 출력/경고: {res.stderr}")
    print(f"[{ticker}] 기본 10페이지 + 뉴스 상세 확장 PDF 완성: {out_pdf_path}")

    return {
        "pdf": out_pdf_path,
        "monthly_chart": monthly_img,
        "weekly_chart": weekly_img,
        "weekly_detail_chart": weekly_detail_img,
        "daily_chart": daily_img,
        "daily_detail_chart": daily_detail_img,
        "4h_chart": h4_img,
        "1h_chart": h1_img,
        "html": html_path,
        "analysis": analysis,
        "decision": decision,
        "decision_path": decision_path,
    }


# 261213-161 keyring_2: `from ... import *` 는 밑줄로 시작하는 이름을 건너뛴다.
# 그런데 data_analysis / chart_renderer / pdf_renderer / report_runner 는
# _add_tradingview_indicators 같은 내부 도우미를 이 모듈에서 가져다 쓴다.
# 그래서 star-import 가 조용히 이름을 빼먹고, 차트 생성이 NameError 로 죽었다.
# 내보낼 이름을 여기서 한 번에 정해 밑줄 이름까지 넘긴다.
__all__ = [name for name in dir() if not name.startswith("__")]
