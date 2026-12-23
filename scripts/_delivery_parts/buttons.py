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

from .format import related_tickers_for


def build_secondary_buttons(ticker: str) -> list[list[list]]:
    """심층분석/교재생성/확장분석/다른종목 인라인 버튼 행 반환."""
    return [[(label, data.replace("{ticker}", ticker)) for label, data in SECONDARY_BUTTONS]]


async def send_secondary_buttons(send_message_fn, ticker: str, reply_to=None) -> None:
    """2차 인라인 버튼(심층분석/교재생성/확장/다른종목)을 전송한다."""
    try:
        from scripts.chart.deep_analysis import get_deep_analysis
        from scripts.chart.deep_analysis import get_teaching_material
        from scripts.chart.deep_analysis import get_expanded_analysis

        buttons = build_secondary_buttons(ticker)
        await send_message_fn(
            f"📊 [{get_kr_name(ticker) if get_kr_name(ticker) != ticker else ticker}] 추가 분석을 선택하세요:",
            reply_to=reply_to,
            buttons=buttons,
        )
    except Exception as e:
        logger.warning("send_secondary_buttons failed for %s: %s", ticker, e)


async def handle_secondary_button(ticker: str, action: str, send_message_fn, reply_to=None) -> None:
    """2차 버튼 액션별 처리. chabun: 콜백은 독립 모듈을 경로 호출하여 분리한다."""
    from scripts.chart.deep_analysis import get_deep_analysis
    from scripts.chart.deep_analysis import get_teaching_material
    from scripts.chart.deep_analysis import get_expanded_analysis
    try:
        if action == "deep":
            text = get_deep_analysis(ticker)
        elif action == "teach":
            text = get_teaching_material(ticker)
        elif action == "expand":
            text = get_expanded_analysis(ticker)
        elif action == "pick":
            if send_message_fn:
                await send_message_fn(
                    "📊 분석할 종목을 선택하거나 직접 입력하세요.\n"
                    "예: /chart 005930  또는  /chart NVDA",
                    reply_to=reply_to,
                )
            return
        elif action.startswith("chabun"):
            # 경로 호출: 독립 모듈 chabun_analyzer.py를 경로 import하여 크로스 분석 수행
            try:
                from scripts.investment.chabun_analyzer import run_chabun_analysis, format_chabun_briefing, build_chabun_keyboard
                from analysis.technical.data_fetcher import fetch_ohlcv
                df = fetch_ohlcv(ticker, timeframe="1d", days=90)
                if df is None or df.empty:
                    text = f"❌ [{get_kr_name(ticker) if get_kr_name(ticker) != ticker else ticker}] OHLCV 데이터 조회 실패"
                else:
                    indicators = {}
                    supports = sorted(df.get("support", []))[:2] if "support" in df else []
                    resistances = sorted(df.get("resistance", []), reverse=True)[:2] if "resistance" in df else []
                    result = run_chabun_analysis(df, indicators, supports, resistances)
                    text = format_chabun_briefing(result, ticker=ticker)
                    keyboard = build_chabun_keyboard(ticker)
                    await send_message_fn(text, reply_to=reply_to, buttons=keyboard.get("inline_keyboard", []))
            except Exception as sub_e:
                logger.warning("chabun 분석 실패 [%s]: %s", ticker, sub_e)
                text = f"⚠️ 차분남 분석 중 오류: {sub_e}"
        elif action.startswith("kbcore"):
            # 원전 교재 핵심 지식 브리핑 호출
            try:
                from scripts.hermes.feature_facade import investment_knowledge_search
                text = investment_knowledge_search(ticker)
                if "축적된 실전 지식이 없습니다" in text or not text.strip():
                    text = investment_knowledge_search("볼륨스파이크")
                if send_message_fn:
                    await send_message_fn(text, reply_to=reply_to)
                return
            except Exception as sub_e:
                logger.warning("kbcore 지식 조회 실패 [%s]: %s", ticker, sub_e)
                text = f"⚠️ 원전 교재 지식 조회 오류: {sub_e}"
        elif action.startswith("tech_analyze:"):
            # 신규 기술 분석 엔진 호출 (예: tech_analyze:005930.KS:trend+momentum)
            try:
                from analysis.technical.engine import analyze as engine_analyze
                from analysis.technical.formatter import format_analysis
                from analysis.technical.data_fetcher import fetch_ohlcv

                parts = action.replace("tech_analyze:", "").split(":")
                if len(parts) < 2:
                    await send_message_fn("❌ 분석 파라미터가 올바르지 않습니다.", reply_to=reply_to)
                    return

                sym = parts[0]
                module_set = parts[1] if len(parts) > 1 else ""

                df = fetch_ohlcv(sym, timeframe="1d", days=90)
                if df is None or df.empty:
                    await send_message_fn(f"❌ [{sym}] OHLCV 데이터 조회 실패", reply_to=reply_to)
                    return

                result = engine_analyze(sym, df, "1d")
                text = format_analysis(result, symbol=sym)
                await send_message_fn(text, reply_to=reply_to)
            except Exception as sub_e:
                logger.warning("tech_analyze 실패 [%s]: %s", ticker, sub_e)
                await send_message_fn(f"⚠️ 기술 분석 중 오류: {sub_e}", reply_to=reply_to)
        else:
            text = f"❓ 알 수 없는 액션: {action}"

        await send_message_fn(text, reply_to=reply_to)
    except Exception as e:
        logger.warning("handle_secondary_button failed for %s/%s: %s", ticker, action, e)
        await send_message_fn(f"⚠️ 분석 처리 중 오류가 발생했습니다: {e}", reply_to=reply_to)


def _inline_button(text: str, callback_data: str) -> dict:
    return {"text": text, "callback_data": callback_data}

CHART_ON_DEMAND_INTRO = (
    "chart-on-demand 스킬 로드 완료. 📊\n\n"
    "이제 /chart <종목명 또는 티커> 형식으로 요청하시면 즉시 분석합니다.\n\n"
    "예시:\n"
    "- /chart NVDA\n"
    "- /chart 005930\n"
    "- /chart 앱셀레라\n"
    "- /chart 비트코인\n\n"
    "분석할 종목을 알려주세요."
)

ALLOWED_USER_ID = 5579592681


def is_authorized(user_id: int) -> bool:
    """Check if user is authorized."""
    return user_id == ALLOWED_USER_ID


DEFAULT_QUICK_STOCKS = [
    [("종목 검색", f"{CHART_MENU_CALLBACK_PREFIX}search"), ("최근 검색", f"{CHART_MENU_CALLBACK_PREFIX}recent_search")],
    [("미국 시장", f"{CHART_MENU_CALLBACK_PREFIX}us"), ("한국 시장", f"{CHART_MENU_CALLBACK_PREFIX}kr")],
    [("코인·원자재", f"{CHART_MENU_CALLBACK_PREFIX}crypto"), ("ETF", f"{CHART_MENU_CALLBACK_PREFIX}etf")],
    [("최근 분석", f"{CHART_MENU_CALLBACK_PREFIX}recent"), ("관심종목", f"{CHART_MENU_CALLBACK_PREFIX}favorites")],
]

MARKET_PICKERS = {
    "us": ("미국 시장", [(ticker, ticker) for ticker in ("NVDA AAPL MSFT AMD TSLA AMZN GOOGL META AVGO TSM NFLX PLTR COIN MSTR SMCI QCOM INTC MU ORCL CRM ADBE NOW IBM UBER JPM V MA COST WMT DIS").split()]),
    "kr": ("한국 시장", [("삼성전자", "005930.KS"), ("SK하이닉스", "000660.KS"), ("현대차", "005380.KS"), ("두산에너빌리티", "034020.KS"), ("NAVER", "035420.KS"), ("카카오", "035720.KS"), ("LG에너지솔루션", "373220.KS"), ("삼성바이오로직스", "207940.KS"), ("셀트리온", "068270.KS"), ("기아", "000270.KS"), ("KB금융", "105560.KS"), ("신한지주", "055550.KS"), ("POSCO홀딩스", "005490.KS"), ("삼성SDI", "006400.KS"), ("LG화학", "051910.KS"), ("현대모비스", "012330.KS"), ("HD현대중공업", "329180.KS"), ("한화에어로스페이스", "012450.KS"), ("삼성전기", "009150.KS"), ("삼성물산", "028260.KS"), ("한국전력", "015760.KS"), ("KT", "030200.KS"), ("SK텔레콤", "017670.KS"), ("LG전자", "066570.KS"), ("포스코퓨처엠", "003670.KS"), ("HD한국조선해양", "009540.KS"), ("한미반도체", "042700.KS"), ("알테오젠", "196170.KQ"), ("에코프로비엠", "247540.KQ"), ("펄어비스", "263750.KQ")]),
    "crypto": ("코인·원자재", [("비트코인", "BTC-USD"), ("이더리움", "ETH-USD"), ("솔라나", "SOL-USD"), ("금", "GC=F"), ("은", "SI=F"), ("원유", "CL=F")]),
    "etf": ("ETF", [("S&P 500", "SPY"), ("나스닥 100", "QQQ"), ("반도체", "SOXX"), ("미국채 20년", "TLT"), ("금 ETF", "GLD"), ("코스피 200", "069500.KS")]),
}


def build_quick_stocks() -> list[list[tuple[str, str]]]:
    """Build quick-stock rows: favorites first, then market categories.

    Favorites appear at the top as a single row (up to 8). Market picker
    rows follow below. Called each time the chart picker is shown so
    newly favorited items appear immediately.
    """
    rows: list[list[tuple[str, str]]] = []
    from scripts.chart_search import favorites
    fav_rows = favorites()
    if fav_rows:
        rows.append(fav_rows[:8])
    rows.extend(DEFAULT_QUICK_STOCKS)
    return rows


# Backward compat: keep DEFAULT_QUICK_STOCKS as the market picker.
# Build the final quick-stock rows with favorites injected at top.
QUICK_STOCKS = build_quick_stocks()

CHART_PICKER_INTRO = (
    "📈 *차트 분석 종목 선택*\n\n"
    "시장별 목록, 최근 분석, 관심종목에서 고르거나 직접 입력할 수 있습니다. 전체 "
    "1만 5천여 종목의 "
    "주봉·일봉·4시간봉 차트와 종합 기술분석 리포트를 만들 수 있습니다.\n\n"
    "🔎 전체 종목 검색·생성\n"
    "`/chart <종목명 또는 티커>`\n"
    "예: `/chart 두산에너빌리티`, `/chart ASML`, `/chart 034020`, `/chart BTC-USD`\n\n"
    "아래에서 목록을 고르거나, 이 메시지에 종목명·티커를 바로 입력하세요."
)


def build_chart_keyboard(rows):
    """Build a Telegram chart keyboard from callback rows.

    DEFAULT_QUICK_STOCKS is deliberately row-shaped so the 12 quick picks keep
    their intended two-column layout.  History entries may instead be passed
    as a single flat row.
    """
    keyboard = types.InlineKeyboardMarkup(row_width=3)
    for row in rows:
        if isinstance(row, tuple) and len(row) == 2 and isinstance(row[0], str):
            row = [row]
        buttons = []
        for label, callback_data in row:
            callback_data = str(callback_data)
            # Chart picker values are bare symbols, while the result screen
            # uses its own callback namespace.  Keep both intact.
            if ":" not in callback_data:
                callback_data = f"chart:{callback_data}"
            buttons.append(types.InlineKeyboardButton(str(label), callback_data=callback_data))
        if buttons:
            keyboard.row(*buttons)
    return keyboard


def build_picker_rows(category: str) -> list[list[tuple[str, str]]]:
    """Return a compact category page plus a safe route back to the menu."""
    title, entries = MARKET_PICKERS[category]
    rows = [entries[index:index + 2] for index in range(0, len(entries), 2)]
    rows.append([("처음으로", f"{CHART_MENU_CALLBACK_PREFIX}home")])
    return rows


def _read_favorites() -> list[tuple[str, str]]:
    from scripts.chart_search import favorites
    return favorites()


def toggle_favorite(ticker: str, name: str | None = None) -> bool:
    """Toggle a locally stored favourite and return whether it is now saved."""
    from scripts.chart_search import toggle_favorite as toggle_persisted_favorite
    return toggle_persisted_favorite(ticker, name)


def build_chart_result_buttons(ticker: str) -> list[list[tuple[str, str]]]:
    """Decision-first follow-up actions shown after the three core charts."""
    return [
        [("지금 사도 돼?", f"{CHART_VIEW_CALLBACK_PREFIX}buy:{ticker}"),
         ("💰 모의매수", f"invest:opportunities:buy_confirm:{ticker}")],
        [("상승·하락 시나리오", f"{CHART_VIEW_CALLBACK_PREFIX}scenario:{ticker}"),
         ("내일 볼 가격", f"{CHART_VIEW_CALLBACK_PREFIX}tomorrow:{ticker}")],
        [("종목 비교", f"{CHART_VIEW_CALLBACK_PREFIX}compare:{ticker}"),
         ("이 차트에서 배울 것", f"{CHART_VIEW_CALLBACK_PREFIX}learn:{ticker}")],
        [("상세 자료", f"{CHART_VIEW_CALLBACK_PREFIX}more:{ticker}"),
         ("내 보유 진단", f"{CHART_VIEW_CALLBACK_PREFIX}portfolio:{ticker}")],
        [("가격 알림 초안", f"{CHART_VIEW_CALLBACK_PREFIX}alert:{ticker}"),
         ("상대강도 비교", f"{CHART_VIEW_CALLBACK_PREFIX}strength:{ticker}")],
        [("🕒 과거 차트와 비교", f"{CHART_VIEW_CALLBACK_PREFIX}history:{ticker}"),
         ("관련 종목", f"{CHART_VIEW_CALLBACK_PREFIX}related:{ticker}")],
    ]


RELATED_TICKERS = {
    "NVDA": [("AMD", "AMD"), ("브로드컴", "AVGO"), ("TSMC", "TSM"), ("반도체 ETF", "SOXX")],
    "AMD": [("엔비디아", "NVDA"), ("브로드컴", "AVGO"), ("TSMC", "TSM"), ("반도체 ETF", "SOXX")],
    "005930.KS": [("SK하이닉스", "000660.KS"), ("한미반도체", "042700.KS"), ("반도체 ETF", "SOXX")],
    "000660.KS": [("삼성전자", "005930.KS"), ("한미반도체", "042700.KS"), ("반도체 ETF", "SOXX")],
    "TSM": [("엔비디아", "NVDA"), ("AMD", "AMD"), ("반도체 ETF", "SOXX")],
    "AVGO": [("엔비디아", "NVDA"), ("AMD", "AMD"), ("반도체 ETF", "SOXX")],
    "BTC-USD": [("이더리움", "ETH-USD"), ("나스닥 100", "QQQ"), ("금 ETF", "GLD")],
    "ETH-USD": [("비트코인", "BTC-USD"), ("나스닥 100", "QQQ"), ("금 ETF", "GLD")],
}


def build_compare_buttons(ticker: str) -> list[list[tuple[str, str]]]:
    candidates = [symbol for _, symbol in related_tickers_for(ticker)] + ["SPY", "QQQ", "005930.KS"]
    candidates = list(dict.fromkeys(candidate for candidate in candidates if candidate != ticker))
    return [[(candidate, f"chart_compare:{ticker}:{candidate}") for candidate in candidates if candidate != ticker][:3],
            [(candidate, f"chart_compare:{ticker}:{candidate}") for candidate in candidates if candidate != ticker][3:]]
