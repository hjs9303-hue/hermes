"""
chart_delivery.py — 헤르메스 전체 봇 공통 차트 산출물 생성·전송 통합 엔진.

산출물 정본은 PNG 3종(주봉·일봉·4시간봉)과 PDF 1종이다. 월봉/상세 차트는
보조 산출물이며 성공 판정에 포함하지 않는다.
"""
_ORIG_MODULE_FILE = '/home/fred9303/.hermes/scripts/chart_delivery.py'  # keep __file__ semantics of the original module
import os
import re
import sys
import json
import asyncio
import logging
import shutil
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any
from telebot import types

logger = logging.getLogger("chart_delivery")

# ── 모든 봇에서 즉시 import 가능하도록 경로 자동 등록 ──
_HERMES_ROOT = Path(_ORIG_MODULE_FILE).resolve().parent.parent  # ~/.hermes
if str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))
if str(_HERMES_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT / "scripts"))

from scripts.execution_ledger import (
    claim_job, complete_delivery, create_job, delivery_receipt_id, source_hash, transition,
    record_file_delivery,
)

# The chart engine is shared by every profile.  A profile-local HERMES_HOME
# must never redirect its executable or artifacts away from this repository.
HERMES_ROOT = _HERMES_ROOT
CHARTS_DIR = HERMES_ROOT / "charts"
CHARTS_DIR.mkdir(exist_ok=True, parents=True)

INLINE_CALLBACK_PREFIX = "chart_cb:"
CHART_VIEW_CALLBACK_PREFIX = "chart_view:"
CHART_MENU_CALLBACK_PREFIX = "chart_menu:"
CHART_FAVORITE_CALLBACK_PREFIX = "chart_favorite:"

# ── 2차 버튼 ──────────────────────────────────────────────
SECONDARY_BUTTONS = [
    ("🔬 심층분석", f"{INLINE_CALLBACK_PREFIX}deep"),
    ("📚 교재생성", f"{INLINE_CALLBACK_PREFIX}teach"),
    ("🔍 확장분석", f"{INLINE_CALLBACK_PREFIX}expand"),
    ("💰 모의매수", "invest:opportunities:buy_confirm:{ticker}"),
    ("📈 다른 종목", f"{INLINE_CALLBACK_PREFIX}pick"),
]


def related_tickers_for(ticker: str) -> list[tuple[str, str]]:
    """Return genuinely comparable peers, with an asset-class-aware fallback."""
    if ticker in RELATED_TICKERS:
        return RELATED_TICKERS[ticker]
    if ticker.endswith((".KS", ".KQ")):
        return [("코스피 200", "069500.KS"), ("삼성전자", "005930.KS"), ("미국 반도체 ETF", "SOXX")]
    if ticker.endswith("-USD"):
        return [("비트코인", "BTC-USD"), ("이더리움", "ETH-USD"), ("나스닥 100", "QQQ")]
    return [("S&P 500", "SPY"), ("나스닥 100", "QQQ"), ("변동성 ETF", "VIXY")]


def format_related_intro(ticker: str) -> str:
    peers = related_tickers_for(ticker)
    labels = ", ".join(label for label, _ in peers)
    if ticker.endswith((".KS", ".KQ")):
        reason = "국내 시장 흐름과 대형주 수급이 개별 종목 판단에 미치는 영향을 확인합니다."
    elif ticker.endswith("-USD"):
        reason = "동일 자산군의 동조화와 위험자산 선호 흐름을 함께 확인합니다."
    elif ticker in {"NVDA", "AMD", "AVGO", "TSM"}:
        reason = "동종 업계의 상대 강도를 확인해 개별 종목 상승이 업종 흐름인지 구분합니다."
    else:
        reason = "지수와 변동성 흐름을 비교해 개별 종목만의 움직임인지 시장 전체 움직임인지 구분합니다."
    return f"{ticker} 함께 볼 종목\n\n{labels}\n\n{reason}\n아래 종목을 누르면 같은 기준으로 차트를 생성합니다."


def _strategy_for_button(ticker: str) -> dict[str, Any] | None:
    try:
        from scripts.investment.trading_strategy_engine import get_trading_strategy
        strategy = get_trading_strategy(ticker)
        return strategy if strategy.get("status") == "success" else None
    except Exception as exc:
        logger.warning("Chart button strategy failed for %s: %s", ticker, exc)
        return None


def _money(strategy: dict[str, Any], value: float) -> str:
    return f"{strategy.get('currency', '')}{value:,.2f}"


def _pct(base: float, value: float) -> float:
    return ((value / base) - 1) * 100 if base else 0.0


def format_buy_now(strategy: dict[str, Any]) -> str:
    price, entry = strategy["last_price"], strategy["entry1"]
    distance = _pct(price, entry)
    stance = strategy["stance"]
    if "익절" in stance:
        decision = "신규 매수 보류 · 보유분 분할 익절 검토"
    elif "관망" in stance or "금지" in stance:
        decision = "신규 매수 보류"
    else:
        decision = "진입 가능" if abs(distance) <= 1 else "1차 진입가까지 대기"
    stop_distance = _pct(price, strategy["stop_loss"])
    target_distance = _pct(price, strategy["target1"])

    chabun_note = ""
    try:
        import json
        cpath = Path("/home/fred9303/.hermes/knowledge/investment/chabun_knowledge_profile.json")
        if cpath.exists():
            cp = json.loads(cpath.read_text(encoding="utf-8"))
            win_rate = cp.get("win_rate_percentage", 95.9)
            principle = cp.get("core_principles", [""])[0]
            chabun_note = f"\n\n차분남 실전 원칙 (144건 검증 승률 {win_rate}%)\n• {principle}"
    except Exception:
        pass

    return (
        f"{strategy['name']} 지금 사도 돼?\n\n"
        f"결론: {decision}\n"
        f"현재가: {_money(strategy, price)} · {strategy['stance']}\n\n"
        f"오늘의 행동\n"
        f"• 1차 {_money(strategy, entry)} ({distance:+.1f}%)에서만 첫 진입\n"
        f"• 2차 {_money(strategy, strategy['entry2'])}까지 내려오면 남은 물량 분할\n"
        f"• {_money(strategy, strategy['stop_loss'])} ({stop_distance:+.1f}%) 종가 이탈 시 계획 무효화\n\n"
        f"보상 대비 위험\n"
        f"• 1차 목표 {_money(strategy, strategy['target1'])} ({target_distance:+.1f}%)\n"
        f"• 1차 목표 기준 손익비 1 : {strategy['rr_ratio']}\n"
        "가격이 계획 구간 밖이면 좋은 종목이어도 기다리는 것이 이 전략의 일부입니다."
        f"{chabun_note}"
    )


def format_scenarios(strategy: dict[str, Any]) -> str:
    price = strategy["last_price"]
    entry, target, stop = strategy["entry1"], strategy["target1"], strategy["stop_loss"]
    return (
        f"{strategy['name']} 상승·하락 시나리오\n\n"
        f"상승 시나리오\n• {_money(strategy, target)} ({_pct(price, target):+.1f}%) 도달 후 지지 확인\n"
        f"• 1차 일부 익절, 2차 목표 {_money(strategy, strategy['target2'])}까지 잔여 보유\n\n"
        f"횡보·조정 시나리오\n• {_money(strategy, entry)} 부근에서 지지되면 1차 진입\n"
        f"• 지지 확인 전에는 현재가 추격 매수 금지\n\n"
        f"하락 시나리오\n• {_money(strategy, stop)} ({_pct(price, stop):+.1f}%) 종가 이탈 시 매수 계획 무효화\n"
        "• 장중 일시 돌파·이탈이 아니라 종가 기준으로 전환을 판단합니다."
    )


def format_tomorrow_prices(strategy: dict[str, Any]) -> str:
    price = strategy["last_price"]
    return (
        f"{strategy['name']} 다음 거래일 확인 가격\n\n"
        f"시가 전: 현재가 {_money(strategy, price)}를 기준으로 아래 세 가격만 확인하세요.\n\n"
        f"1. 매수 구간  {_money(strategy, strategy['entry1'])} ({_pct(price, strategy['entry1']):+.1f}%)\n"
        "   도달 후 지지하면 1차 진입, 바로 이탈하면 관망\n"
        f"2. 목표 구간  {_money(strategy, strategy['target1'])} ({_pct(price, strategy['target1']):+.1f}%)\n"
        "   도달 후 일부 익절, 강하게 안착하면 2차 목표 확인\n"
        f"3. 방어 구간  {_money(strategy, strategy['stop_loss'])} ({_pct(price, strategy['stop_loss']):+.1f}%)\n"
        "   종가 이탈 시 매수·보유 계획을 다시 점검"
    )


def format_learning_points(strategy: dict[str, Any]) -> str:
    trend = "200일선 위" if strategy.get("above_200") else "200일선 아래"
    rsi = strategy.get("rsi", 0)
    price = strategy["last_price"]
    return (
        f"{strategy['name']} 이 차트에서 배울 것\n\n"
        f"1. 추세: 현재 {trend}입니다. 일봉의 방향을 보기 전에 주봉에서 이 기준을 먼저 확인합니다.\n"
        f"2. 위치: 1차 진입가는 현재가 대비 {_pct(price, strategy['entry1']):+.1f}%, "
        f"1차 목표는 {_pct(price, strategy['target1']):+.1f}%입니다. 가격 위치와 기대값을 함께 봅니다.\n"
        f"3. 모멘텀: RSI {rsi:.1f}은 과열·침체의 보조 신호일 뿐, 단독 매수 신호가 아닙니다.\n"
        f"4. 리스크: {_money(strategy, strategy['stop_loss'])}은 분석 무효화 가격입니다. 진입 전에 손실 한도를 정합니다."
    )


def format_comparison(left: dict[str, Any], right: dict[str, Any]) -> str:
    def row(item: dict[str, Any]) -> str:
        distance = _pct(item["last_price"], item["entry1"])
        upside = _pct(item["last_price"], item["target1"])
        downside = _pct(item["last_price"], item["stop_loss"])
        return (f"{item['name']} ({item['ticker']})\n"
                f"판단: {item['stance']}\n"
                f"진입 거리 {distance:+.1f}% / 목표 여력 {upside:+.1f}% / 손절 폭 {downside:+.1f}%\n"
                f"1차 목표 손익비: 1 : {item['rr_ratio']}")
    safer = left if abs(_pct(left["last_price"], left["stop_loss"])) < abs(_pct(right["last_price"], right["stop_loss"])) else right
    better_rr = left if left["rr_ratio"] > right["rr_ratio"] else right
    nearer = left if abs(_pct(left["last_price"], left["entry1"])) < abs(_pct(right["last_price"], right["entry1"])) else right
    return (f"종목 비교\n\n{row(left)}\n\n{row(right)}\n\n"
            f"선택 가이드\n• 손절 폭이 더 짧은 쪽: {safer['ticker']}\n"
            f"• 기대 손익비가 더 높은 쪽: {better_rr['ticker']}\n"
            f"• 계획 가격에 더 가까운 쪽: {nearer['ticker']}\n"
            "둘 다 같은 업종이면 한 종목을 고르거나 총 비중을 나눠 집중 위험을 낮추세요.")


def relative_strength_snapshot(ticker: str) -> dict[str, float] | None:
    """Read-only 1/3-month return and annualized volatility for peer comparison."""
    try:
        from analysis.technical.data_fetcher import fetch_ohlcv
        df = fetch_ohlcv(ticker, timeframe="1d", days=100)
        if df is None or len(df) < 62:
            return None
        close = df["Close"] if "Close" in df else df["close"]
        last = float(close.iloc[-1])
        month = (last / float(close.iloc[-22]) - 1) * 100
        quarter = (last / float(close.iloc[-62]) - 1) * 100
        volatility = float(close.pct_change().tail(60).std() * (252 ** .5) * 100)
        return {"month": month, "quarter": quarter, "volatility": volatility}
    except Exception as exc:
        logger.info("Relative-strength data unavailable for %s: %s", ticker, exc)
        return None


def format_relative_strength(ticker: str, snapshots: dict[str, dict[str, float]]) -> str:
    if not snapshots:
        return "상대강도 데이터를 만들지 못했습니다. 잠시 뒤 다시 시도해주세요."
    ranked = sorted(snapshots.items(), key=lambda item: item[1]["quarter"], reverse=True)
    lines = [f"{ticker} 상대강도 비교", "", "최근 1개월 / 3개월 / 연환산 변동성"]
    for symbol, item in ranked:
        marker = "← 기준 종목" if symbol == ticker else ""
        lines.append(f"• {symbol}: {item['month']:+.1f}% / {item['quarter']:+.1f}% / {item['volatility']:.1f}% {marker}")
    leader = ranked[0][0]
    lines.extend(["", f"3개월 기준 선도 종목: {leader}", "수익률이 높아도 변동성이 크면 진입 규모를 낮춰야 합니다."])
    return "\n".join(lines)


def build_chart_conclusion(ticker: str, name: str) -> str:
    """Render the engine's saved decision artifact before falling back.

    The PDF and Telegram must show one already-validated conclusion.  A
    missing or malformed artifact is deliberately not treated as a buy signal.
    """
    try:
        path = CHARTS_DIR / f"{ticker}_investment_decision.json"
        decision = json.loads(path.read_text(encoding="utf-8"))
        state = str(decision["state"])
        prices = decision["key_prices"]
        timeframes = decision["timeframes"]
        news = decision["news"]
        current = float(prices["current"])
        currency = "₩" if ticker.endswith((".KS", ".KQ")) else "$"
        price_digits = 0 if currency == "₩" else 2
        def fmt(value):
            if value is None:
                return "미확인"
            return f"{currency}{float(value):,.{price_digits}f}"
        remaining = " · ".join(decision.get("unmet_conditions") or []) or "추가 확인 조건 없음"
        return (
            f"{name} ({ticker}) 투자 판단\n\n"
            f"현재 판단: {state}\n"
            f"현재가: {fmt(current)}\n"
            f"주봉·일봉·4시간: {timeframes['weekly']} · {timeframes['daily']} · {timeframes['4h']}\n"
            f"핵심 가격: 지지 {fmt(prices.get('support'))} / 추세 회복 {fmt(prices.get('daily_recovery'))} / "
            f"단기 저항 {fmt(prices.get('short_resistance'))}\n"
            f"남은 조건: {remaining}\n"
            f"뉴스 상태: {news['state']}\n"
            f"근거: {decision['action']}"
        )
    except Exception as decision_error:
        logger.info("Saved decision artifact unavailable for %s: %s", ticker, decision_error)
    try:
        from scripts.investment.trading_strategy_engine import get_trading_strategy
        strategy = get_trading_strategy(ticker)
        if strategy.get("status") != "success":
            raise ValueError(strategy.get("error", "strategy unavailable"))
        currency = strategy.get("currency", "")
        price = strategy["last_price"]
        return (
            f"{name} ({ticker}) 핵심 판단\n\n"
            f"현재 판단: {strategy['stance']}\n"
            f"현재가: {currency}{price:,.2f}\n"
            f"핵심 가격: 1차 {currency}{strategy['entry1']:,.2f} / "
            f"손절 {currency}{strategy['stop_loss']:,.2f} / "
            f"1차 목표 {currency}{strategy['target1']:,.2f}\n"
            f"근거: {strategy['stance_desc']}"
        )
    except Exception as exc:
        logger.info("Decision card unavailable for %s: %s", ticker, exc)
        return f"{name} ({ticker}) 차트 분석 준비 완료\n핵심 판단 데이터는 현재 산출하지 못했습니다. 아래 차트 구조를 확인하세요."


def _build_comparison_summary(tickers: list[tuple[str, str]]) -> str:
    """여러 종목의 차트 상태를 비교 분석하여 요약한다."""
    CHARTS_DIR = Path("/home/fred9303/.hermes/charts")
    lines = ["\n🔍 [멀티 종목 비교 분석]"]
    rows = []

    for resolved, name in tickers:
        state_path = CHARTS_DIR / f"{resolved}_chart_state.json"
        if not state_path.exists():
            rows.append((name, resolved, "N/A", "N/A", "N/A"))
            continue
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            composite = state.get("composite_score", state.get("score", "N/A"))
            trend = state.get("trend", state.get("trend_summary", "N/A"))
            rsi = state.get("rsi", "N/A")
            position = state.get("position_vs_ma200", "N/A")
            rows.append((name, resolved, composite, trend, rsi, position))
        except Exception:
            rows.append((name, resolved, "N/A", "N/A", "N/A"))

    # Header
    header = "  종목 | 종합점수 | 추세 | RSI | 200일선 위치"
    lines.append(header)
    lines.append("  " + "-" * (len(header) - 2))

    for row in rows:
        name, resolved, composite, trend, rsi, *rest = row
        pos = rest[0] if rest else "N/A"
        lines.append(f"  {name:6s} | {str(composite):>7s} | {str(trend):>14s} | {str(rsi):>5s} | {str(pos):>10s}")

    # AI 판단
    valid_rows = [r for r in rows if r[2] != "N/A"]
    if len(valid_rows) >= 2:
        best = max(valid_rows, key=lambda x: x[2] if isinstance(x[2], (int, float)) else 0)
        lines.append(f"\n  💡 AI 판단: 현재 {best[0]} ({best[1]}) 가 종합점수 {best[2]}로 가장 유리한 타점입니다.")

    return "\n".join(lines)


CHART_ARTIFACT_SUFFIXES = (
    "weekly_chart.png",
    "daily_chart.png",
    "4h_chart.png",
    "technical_analysis_report.pdf",
)

MINIMUM_REPORT_PAGES = 11


def build_report_display_name(ticker: str, name: str = "", dt: Optional[datetime] = None) -> str:
    """날짜와 종목명이 포함된 리포트 표시 파일명을 생성한다. (예: 2026-10-19_엔비디아(NVDA)_종합기술분석리포트.pdf)"""
    if dt is None:
        dt = datetime.now()
    date_str = dt.strftime("%Y-%m-%d")
    clean_sym = ticker.replace(".KS", "").replace(".KQ", "")
    if name and name != ticker and name != clean_sym:
        stock_part = f"{name}({clean_sym})"
    else:
        stock_part = clean_sym
    return f"{date_str}_{stock_part}_종합기술분석리포트.pdf"
