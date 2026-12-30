"""
chart_delivery.py — 헤르메스 전체 봇 공통 차트 산출물 생성·전송 통합 엔진.

산출물 정본은 PNG 3종(주봉·일봉·4시간봉)과 PDF 1종이다. 월봉/상세 차트는
보조 산출물이며 성공 판정에 포함하지 않는다.
"""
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
_HERMES_ROOT = Path(__file__).resolve().parent.parent  # ~/.hermes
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

# ---- split parts (generated) ----
from ._delivery_parts.artifact import *  # noqa: F401,F403
from ._delivery_parts.artifact import _artifact_failure_class, _artifacts_are_fresh, _pdf_page_count  # noqa: F401
from ._delivery_parts.artifact import CHARTS_DIR, CHART_FAVORITE_CALLBACK_PREFIX, CHART_MENU_CALLBACK_PREFIX, CHART_VIEW_CALLBACK_PREFIX, HERMES_ROOT, INLINE_CALLBACK_PREFIX, SECONDARY_BUTTONS, _HERMES_ROOT, _ORIG_MODULE_FILE, logger  # noqa: F401
from ._delivery_parts.buttons import *  # noqa: F401,F403
from ._delivery_parts.buttons import _inline_button, _read_favorites  # noqa: F401
from ._delivery_parts.buttons import ALLOWED_USER_ID, CHARTS_DIR, CHART_FAVORITE_CALLBACK_PREFIX, CHART_MENU_CALLBACK_PREFIX, CHART_ON_DEMAND_INTRO, CHART_PICKER_INTRO, CHART_VIEW_CALLBACK_PREFIX, DEFAULT_QUICK_STOCKS, HERMES_ROOT, INLINE_CALLBACK_PREFIX, MARKET_PICKERS, QUICK_STOCKS, RELATED_TICKERS, SECONDARY_BUTTONS, _HERMES_ROOT, _ORIG_MODULE_FILE, logger  # noqa: F401
from ._delivery_parts.delivery import *  # noqa: F401,F403
from ._delivery_parts.delivery import _claim_chart_job, _deliver_multi, _report_unclaimed_chart_job, _send_chart_file  # noqa: F401
from ._delivery_parts.delivery import CHARTS_DIR, CHART_FAVORITE_CALLBACK_PREFIX, CHART_MENU_CALLBACK_PREFIX, CHART_VIEW_CALLBACK_PREFIX, HERMES_ROOT, INLINE_CALLBACK_PREFIX, SECONDARY_BUTTONS, _HERMES_ROOT, _ORIG_MODULE_FILE, logger  # noqa: F401
from ._delivery_parts.format import *  # noqa: F401,F403
from ._delivery_parts.format import _build_comparison_summary, _money, _pct, _strategy_for_button  # noqa: F401
from ._delivery_parts.format import CHARTS_DIR, CHART_ARTIFACT_SUFFIXES, CHART_FAVORITE_CALLBACK_PREFIX, CHART_MENU_CALLBACK_PREFIX, CHART_VIEW_CALLBACK_PREFIX, HERMES_ROOT, INLINE_CALLBACK_PREFIX, MINIMUM_REPORT_PAGES, SECONDARY_BUTTONS, _HERMES_ROOT, _ORIG_MODULE_FILE, logger  # noqa: F401
from ._delivery_parts.search import *  # noqa: F401,F403
from ._delivery_parts.search import _initials, _normalise_search, _strip_command_slash  # noqa: F401
from ._delivery_parts.search import CHARTS_DIR, CHART_FAVORITE_CALLBACK_PREFIX, CHART_HISTORY_FILE, CHART_MENU_CALLBACK_PREFIX, CHART_VIEW_CALLBACK_PREFIX, HERMES_ROOT, INLINE_CALLBACK_PREFIX, PENDING_CHART_CHATS, SEARCH_CHART_CHATS, SEARCH_HISTORY_FILE, SECONDARY_BUTTONS, _CHOSEONG, _HERMES_ROOT, _ORIG_MODULE_FILE, _SEARCH_INDEX, _VALID_TICKER_RE, bot, logger  # noqa: F401

# ---- kept in base (module-level state) ----
def _record_search_query(query: str) -> None:
    query = query.strip()
    if not query:
        return
    try:
        prior = json.loads(SEARCH_HISTORY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        prior = []
    rows = [item for item in prior if isinstance(item, str) and item != query]
    SEARCH_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEARCH_HISTORY_FILE.write_text(json.dumps([query, *rows][:10], ensure_ascii=False), encoding="utf-8")


def _load_search_index() -> list[tuple[str, str, str, str]]:
    """Load the local 20k+ alias map once; no network is needed for Korean search."""
    global _SEARCH_INDEX
    if _SEARCH_INDEX is not None:
        return _SEARCH_INDEX
    index: list[tuple[str, str, str, str]] = []
    try:
        payload = json.loads((HERMES_ROOT / "data" / "master_ticker_map.json").read_text(encoding="utf-8"))
        aliases = payload.get("alias_to_ticker", {})
        names = payload.get("ticker_to_korean", {})
        for alias, ticker in aliases.items():
            symbol = str(ticker).upper()
            alias_text = str(alias)
            index.append((_normalise_search(alias_text), alias_text, str(names.get(symbol) or alias), symbol))
    except (OSError, ValueError, TypeError):
        pass
    _SEARCH_INDEX = index
    return index


def search_ticker_candidates(query: str, limit: int = 8) -> list[tuple[str, str]]:
    """Return ranked local matches for a partial Korean name, ticker, or alias."""
    from scripts.chart_search import candidates
    return candidates(query, limit)
    # Legacy implementation retained below only for source compatibility.
    needle = _normalise_search(query)
    if not needle:
        return []
    found: dict[str, tuple[int, str]] = {}
    for alias, alias_text, label, ticker in _load_search_index():
        is_initial_query = all(char in _CHOSEONG for char in needle)
        initial_match = is_initial_query and needle in _initials(alias_text)
        if needle not in alias and needle not in _normalise_search(label) and needle not in ticker.casefold() and not initial_match:
            continue
        rank = 0 if alias.startswith(needle) or _initials(alias_text).startswith(needle) else 1
        display = label if needle in _normalise_search(label) else alias_text
        current = found.get(ticker)
        if current is None or (rank, display) < current:
            found[ticker] = (rank, display)
    ranked = sorted(((label, ticker) for ticker, (_, label) in found.items()),
                    key=lambda item: (found[item[1]][0], _normalise_search(item[0]), item[1]))
    if ranked:
        return ranked[:limit]
    upper = query.strip().upper()
    return [(upper, upper)] if _VALID_TICKER_RE.match(upper) else []


async def _deliver_chart_request(
    send_message_fn,
    send_photo_fn,
    send_document_fn,
    sym: str,
    reply_to: Optional[Any] = None,
    delivery_target: Optional[str] = None,
    request_id: Optional[str] = None,
) -> None:
    """
    주봉·일봉·4시간봉 차트 및 기본 10페이지+뉴스 상세 1페이지 리포트, 상세 브리핑을 텔레그램으로 전송한다.
    모든 헤르메스 봇(안티그래비티, 코덱스, 게이트웨이 봇) 공통 사용.
    멀티 티커 입력(/chart NVDA TSLA) 시 각 종목별 리포트를 생성 후 비교 분석을 덧붙인다.
    """
    if not request_id:
        raise ValueError("chart request requires a stable source event ID")
    resolved = get_resolved_symbol_and_name(sym)

    # 멀티 티커 처리 분기
    if isinstance(resolved, list):
        tickers = resolved  # [(ticker, name), ...]
        for ticker, ticker_name in tickers:
            record_chart_history(ticker_name, ticker)
        await _deliver_multi(
            send_message_fn, send_photo_fn, send_document_fn, tickers, reply_to,
            delivery_target=delivery_target,
            request_id=request_id,
        )
        return

    # 단일 티커 (기존 동작)
    resolved_sym, name = resolved

    # 종목 미지정: 명령어만 입력된 경우
    if not resolved_sym:
        await send_message_fn(
            "📊 차트 분석을 시작합니다. 분석할 종목을 선택하거나 입력하세요.\n\n"
            "예시:\n"
            "- /chart NVDA\n"
            "- /chart 005930\n"
            "- /chart 삼성전자\n"
            "- /chart 비트코인",
            reply_to=reply_to,
            buttons=QUICK_STOCKS if QUICK_STOCKS else [
                [("📈 NVDA", "chart:NVDA"), ("📊 005930", "chart:005930.KS")],
                [("🍎 AAPL", "chart:AAPL"), ("🚗 TSLA", "chart:TSLA")],
                [("💎 BTC", "chart:BTC-USD"), ("📊 엔비디아", "chart:NVDA")],
            ],
        )
        return

    record_chart_history(name, resolved_sym)

    job, claimed = _claim_chart_job(resolved_sym, "single", request_id)
    if not claimed:
        await _report_unclaimed_chart_job(send_message_fn, name, resolved_sym, job, reply_to)
        return

    # 진행 확인 메시지
    confirm_msg = f"📊 [{name} ({resolved_sym})] 주봉·일봉·4시간봉 멀티 분석 & 10페이지 종합 리포트 생성 중...\n(약 10~15초 소요)"
    await send_message_fn(confirm_msg, reply_to=reply_to)

    # 엔진 실행
    engine_started_at = datetime.now().timestamp()
    success, engine_error = await run_report_engine(resolved_sym)
    artifact_check = validate_chart_artifacts(resolved_sym, engine_started_at)
    if not success or not artifact_check["ok"]:
        # 산출물 잔여 상태 분석 — 일부만 생성된 경우 명확히 보고
        missing = [e for e in artifact_check.get("errors", []) if e.startswith("missing:")]
        stale = [e for e in artifact_check.get("errors", []) if e.startswith("stale:")]
        empty = [e for e in artifact_check.get("errors", []) if e.startswith("empty:")]
        detail_parts = []
        if missing:
            detail_parts.append(f"누락:{', '.join(missing)}")
        if stale:
            detail_parts.append(f"오래됨:{', '.join(stale)}")
        if empty:
            detail_parts.append(f"빈파일:{', '.join(empty)}")
        detail = "; ".join(detail_parts) if detail_parts else artifact_check.get("errors", ["unknown"])[0]
        transition(
            job["job_id"],
            "FAILED_FINAL",
            failure_class="engine_failed" if not success else _artifact_failure_class(artifact_check.get("errors", [])),
        )
        await send_message_fn(
            f"❌ [{name} ({resolved_sym})] 차트 생성 실패 — {detail}"
            + (f" | 엔진오류: {engine_error[:100]}" if engine_error else ""),
            reply_to=reply_to,
        )
        return

    monthly_img = CHARTS_DIR / f"{resolved_sym}_monthly_chart.png"
    weekly_img = CHARTS_DIR / f"{resolved_sym}_weekly_chart.png"
    weekly_detail_img = CHARTS_DIR / f"{resolved_sym}_weekly_detail_chart.png"
    daily_img = CHARTS_DIR / f"{resolved_sym}_daily_chart.png"
    daily_detail_img = CHARTS_DIR / f"{resolved_sym}_daily_detail_chart.png"
    h4_img = CHARTS_DIR / f"{resolved_sym}_4h_chart.png"
    h1_img = CHARTS_DIR / f"{resolved_sym}_1h_chart.png"
    pdf_path = CHARTS_DIR / f"{resolved_sym}_technical_analysis_report.pdf"

    # 차트 히스토리 보관: 기존 파일이 있으면 .history/ 폴더에 timestamp와 함께 보존
    archive_chart_artifacts(resolved_sym)

    artifact_check = validate_chart_artifacts(resolved_sym)
    if not artifact_check["ok"]:
        transition(job["job_id"], "FAILED_FINAL", failure_class="artifact_missing")
        await send_message_fn(
            f"❌ [{name} ({resolved_sym})] 정본 산출물 검증에 실패했습니다: "
            + ", ".join(artifact_check["errors"]),
            reply_to=reply_to,
        )
        return

    # 1단계 즉시 전송: 핵심 판단 결론과 일봉 차트를 먼저 전달하여 대기 지연을 해소한다.
    transition(job["job_id"], "RUNNING", delivery_pending=True, evidence_path=str(pdf_path))
    await send_message_fn(build_chart_conclusion(resolved_sym, name), reply_to=reply_to)

    delivery_failures: list[str] = []
    delivery_receipts: list[str] = []

    # 1단계 핵심 일봉 차트 즉시 전송
    try:
        receipt = await _send_chart_file(
            job["job_id"],
            delivery_target,
            send_photo_fn,
            str(daily_img),
            caption=f"📊 일봉 — 매수 구간 [{name} ({resolved_sym})]",
            reply_to=reply_to,
        )
        delivery_receipts.append(delivery_receipt_id(receipt))
    except Exception as e:
        logger.warning("Failed to send daily chart in stage 1: %s", e)
        delivery_failures.append(f"일봉: {e}")

    # 2단계 연이어 전송: 상세 멀티 타임프레임 차트 세트
    secondary_charts = [
        (monthly_img, "월봉 — 거시 사이클"),
        (weekly_img, "주봉 — 큰 추세"),
        (weekly_detail_img, "주봉 상세 — 중기 구조"),
        (daily_detail_img, "일봉 상세 — 단기 변곡"),
        (h4_img, "4시간봉 — 진입·손절"),
        (h1_img, "1시간봉 — 단기 트리거"),
    ]
    chart_files = [(daily_img, "일봉 — 매수 구간")] + secondary_charts
    for image_path, label in secondary_charts:
        try:
            receipt = await _send_chart_file(
                job["job_id"],
                delivery_target,
                send_photo_fn,
                str(image_path),
                caption=f"📊 {label} [{name} ({resolved_sym})]",
                reply_to=reply_to,
            )
            delivery_receipts.append(delivery_receipt_id(receipt))
        except Exception as e:
            logger.warning("Failed to send %s: %s", label, e)
            delivery_failures.append(f"{label}: {e}")

    try:
        report_file_name = build_report_display_name(resolved_sym, name)
        receipt = await _send_chart_file(job["job_id"], delivery_target, send_document_fn,
            str(pdf_path), file_name=report_file_name,
            caption=f"{name} 종합 기술분석 리포트", reply_to=reply_to,
        )
        delivery_receipts.append(delivery_receipt_id(receipt))
    except Exception as e:
        delivery_failures.append(f"PDF: {e}")

    if delivery_failures:
        transition(
            job["job_id"], "RETRYABLE", failure_class="delivery_partial",
            detail="; ".join(delivery_failures),
        )
        details = "\n".join(f"- {item}" for item in delivery_failures)
        await send_message_fn(
            "⚠️ 차트 생성은 완료됐지만 일부 파일 전송에 실패했습니다.\n"
            f"실패 항목:\n{details}\n\n"
            "전송 결과 확인이 필요합니다. 자동 재전송하지 않습니다.",
            reply_to=reply_to,
        )
    elif not delivery_target:
        transition(
            job["job_id"], "RETRYABLE", failure_class="delivery_receipt_missing_target",
            detail="delivery target was not supplied by the caller",
        )
        await send_message_fn("⚠️ 파일은 전송됐지만 전달 대상을 검증할 수 없어 완료 처리하지 않았습니다.", reply_to=reply_to)
    else:
        complete_delivery(
            job["job_id"], evidence_path=str(pdf_path), delivery_target=delivery_target,
            receipt_ids=delivery_receipts, expected_count=len(chart_files) + 1,
            detail="seven_charts_and_pdf_delivered",
        )
        await send_message_fn(
            "차트 7장과 종합 리포트를 보냈습니다. 추가 판단 기능을 선택하세요.",
            reply_to=reply_to,
            buttons=build_chart_result_buttons(resolved_sym),
        )


def load_chart_history() -> list[tuple[str, str]]:
    """Load recent analysis from the canonical chart state."""
    from scripts.chart_search import recent_analysis
    return recent_analysis()


def save_chart_history(history: list[tuple[str, str]]) -> None:
    # Compatibility wrapper. New writes must use record_chart_history.
    for name, ticker in reversed(history[:10]):
        record_chart_history(str(name), str(ticker))


def record_chart_history(name: str, ticker: str) -> None:
    """Keep the 10 most recently requested symbols for the picker."""
    from scripts.chart_search import record_analysis
    record_analysis(name, ticker)


async def generate_and_send_chart(bot_instance, chat_id: int, reply_to_msg_id: int, sym: str, *, event_id=None):
    """Generate and send chart for the given symbol."""
    global bot
    bot = bot_instance
    from scripts.execution_ledger import telegram_request_id
    request_id = telegram_request_id(str(bot_instance.token).split(":", 1)[0], chat_id,
                                     event_id or f"message:{reply_to_msg_id}")
    
    # Create send functions from bot_instance
    async def send_msg(text, reply_to=None, buttons=None):
        kwargs = {}
        if buttons is not None:
            kwargs['reply_markup'] = build_chart_keyboard(buttons)
        await bot_instance.send_message(chat_id, text, reply_to_message_id=reply_to_msg_id if reply_to is None else reply_to, **kwargs)
    
    async def send_photo(photo, caption="", reply_to=None):
        # AsyncTeleBot interprets a bare local path as an HTTP URL.  Open
        # generated artifacts here so every standalone bot uploads bytes.
        if isinstance(photo, (str, Path)):
            with open(photo, "rb") as file_obj:
                return await bot_instance.send_photo(
                    chat_id,
                    file_obj,
                    caption=caption,
                    reply_to_message_id=reply_to_msg_id if reply_to is None else reply_to,
                )
        return await bot_instance.send_photo(
            chat_id,
            photo,
            caption=caption,
            reply_to_message_id=reply_to_msg_id if reply_to is None else reply_to,
        )
    
    async def send_document(doc, file_name="", caption="", reply_to=None):
        if isinstance(doc, (str, Path)):
            with open(doc, "rb") as file_obj:
                return await bot_instance.send_document(
                    chat_id,
                    file_obj,
                    caption=caption,
                    visible_file_name=file_name or Path(doc).name,
                    reply_to_message_id=reply_to_msg_id if reply_to is None else reply_to,
                )
        return await bot_instance.send_document(
            chat_id,
            doc,
            caption=caption,
            visible_file_name=file_name or None,
            reply_to_message_id=reply_to_msg_id if reply_to is None else reply_to,
        )
    
    await deliver_chart_multi_timeframe(
        send_msg, send_photo, send_document, sym, reply_to=None,
        delivery_target=f"telegram:{chat_id}",
        request_id=request_id,
    )


class ChartController:
    """Controller that exposes chart delivery methods."""
    def __init__(self, bot_instance, profile: str = "direct"):
        self.bot = bot_instance
        self.profile = profile

    def _chat_key(self, chat_id) -> str:
        from scripts.chart_search import scope_key

        return scope_key(self.profile, "telegram", chat_id)

    async def generate_and_send_chart(self, chat_id, reply_to_msg_id, sym, *, event_id=None):
        return await generate_and_send_chart(self.bot, chat_id, reply_to_msg_id, sym, event_id=event_id)

    async def cmd_chart(self, message):
        if not is_authorized(message.from_user.id):
            return
        raw = message.text or ""
        sym = raw.removeprefix("/차트").strip() if raw.startswith("/차트") else raw.removeprefix("/chart").strip()
        chat_key = self._chat_key(message.chat.id)
        if not sym or sym.lower() in ["list", "목록", "리스트"]:
            PENDING_CHART_CHATS.add(chat_key)
            await self.bot.reply_to(
                message,
                CHART_PICKER_INTRO,
                reply_markup=build_chart_keyboard(build_quick_stocks()),
                parse_mode="Markdown",
            )
            return

        # 과거 차트 이력 조회 분기 (/chart NVDA history 또는 /차트 NVDA 이력)
        tokens = sym.split()
        if len(tokens) >= 2 and tokens[-1].lower() in ["history", "이력", "과거", "보관"]:
            target_sym = " ".join(tokens[:-1]).strip()
            resolved = get_resolved_symbol_and_name(target_sym)
            ticker = resolved[0] if isinstance(resolved, tuple) else target_sym
            briefing = format_chart_history_briefing(ticker)
            await self.bot.reply_to(message, briefing)
            return

        # 과거 리포트 PDF 직접 다운로드 분기 (/chart NVDA pdf [timestamp] 또는 /차트 NVDA pdf [timestamp])
        if len(tokens) >= 2 and tokens[1].lower() in ["pdf", "리포트"]:
            target_sym = tokens[0].strip()
            resolved = get_resolved_symbol_and_name(target_sym)
            ticker = resolved[0] if isinstance(resolved, tuple) else target_sym
            requested_stamp = tokens[2].strip() if len(tokens) >= 3 else None
            
            hist_dir = CHARTS_DIR / ".history"
            target_pdf = None
            if requested_stamp:
                candidate = hist_dir / f"{ticker}_report_{requested_stamp}.pdf"
                if candidate.is_file():
                    target_pdf = candidate
            else:
                # 타임스탬프 미지정 시 가장 최근 과거 보관 PDF 조회
                pdf_candidates = sorted(hist_dir.glob(f"{ticker}_report_*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
                if pdf_candidates:
                    target_pdf = pdf_candidates[0]
            
            if target_pdf and target_pdf.is_file():
                _, resolved_name = get_resolved_symbol_and_name(ticker)
                report_file_name = f"{ticker}_{resolved_name or '종합'}_리포트_{target_pdf.stem.split('_')[-1]}.pdf"
                with target_pdf.open("rb") as file_obj:
                    await self.bot.send_document(
                        message.chat.id,
                        file_obj,
                        visible_file_name=report_file_name,
                        caption=f"📄 {resolved_name or ticker} 과거 보관 리포트 PDF ({target_pdf.stem.split('_')[-1]})",
                        reply_to_message_id=message.message_id,
                    )
                return
            elif requested_stamp:
                await self.bot.reply_to(message, f"❌ [{ticker}] {requested_stamp} 시점의 보관 PDF를 찾지 못했습니다. `/chart {ticker} history`로 보관본 타임스탬프를 확인해 주세요.")
                return
            else:
                # 과거 보관본이 없으면 현재 최신 PDF로 자연스럽게 폴백 안내/전송
                curr_pdf = CHARTS_DIR / f"{ticker}_technical_analysis_report.pdf"
                if curr_pdf.is_file():
                    _, resolved_name = get_resolved_symbol_and_name(ticker)
                    report_file_name = build_report_display_name(ticker, resolved_name)
                    with curr_pdf.open("rb") as file_obj:
                        await self.bot.send_document(
                            message.chat.id,
                            file_obj,
                            visible_file_name=report_file_name,
                            caption=f"📄 {resolved_name or ticker} 최신 기술분석 리포트 PDF",
                            reply_to_message_id=message.message_id,
                        )
                    return
                await self.bot.reply_to(message, f"❌ [{ticker}] 보관된 리포트 PDF가 없습니다. 먼저 `/chart {ticker}`로 차트를 생성해 주세요.")
                return

        PENDING_CHART_CHATS.discard(chat_key)
        SEARCH_CHART_CHATS.discard(chat_key)
        from scripts.chart_search import set_search_pending
        set_search_pending(chat_key, False)
        await self.generate_and_send_chart(message.chat.id, message.message_id, sym)

    async def handle_search_input(self, message) -> None:
        """Show candidates first; no chart is generated until a candidate is clicked."""
        query = (message.text or "").strip()
        from scripts.chart_search import record_search
        record_search(query)
        candidates = search_ticker_candidates(query)
        if os.getenv("SOL2_STATUS_V1", "1") != "0":
            status = getattr(candidates, "status", None)
            if status in ("ERROR", "STALE"):
                reason = "검색 자료가 오래됐어요." if status == "STALE" else "종목 검색 자료를 읽지 못했어요."
                await self.bot.reply_to(message, reason + " 잠시 후 다시 시도하세요.")
                return
        if not candidates:
            await self.bot.reply_to(message, f"{query}와 일치하는 종목을 찾지 못했습니다. 티커를 직접 입력하거나 다른 검색어를 입력하세요.")
            return
        await self.bot.reply_to(
            message,
            f"{query} 검색 결과입니다. 종목을 선택하세요.",
            reply_markup=build_chart_keyboard(build_search_candidate_rows(candidates)),
        )

    async def handle_pending_input(self, message) -> bool:
        """Shared text-input router for every bot using the chart controller."""
        chat_id = message.chat.id
        chat_key = self._chat_key(chat_id)
        from scripts.chart_search import search_pending, set_search_pending
        if chat_key in SEARCH_CHART_CHATS or search_pending(chat_key):
            await self.handle_search_input(message)
            return True
        if chat_key in PENDING_CHART_CHATS:
            PENDING_CHART_CHATS.discard(chat_key)
            await self.generate_and_send_chart(chat_id, message.message_id, message.text.strip())
            return True
        return False

    async def on_chart_period_callback(self, call):
        if not is_authorized(call.from_user.id):
            await self.bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        ticker = call.data.removeprefix("chart_period:").upper()
        await self.bot.answer_callback_query(call.id, "분석 관점을 선택하세요.")
        buttons = [
            [("단기 · 4시간·일봉", f"chart:{ticker}"), ("스윙 · 일봉·주봉", f"chart:{ticker}")],
            [("장기 · 주봉·월봉", f"chart:{ticker}")],
        ]
        await self.bot.send_message(call.message.chat.id, "분석 관점을 선택하세요.",
                                    reply_to_message_id=call.message.message_id,
                                    reply_markup=build_chart_keyboard(buttons))

    async def on_chart_callback(self, call):
        if not is_authorized(call.from_user.id):
            await self.bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        tk = call.data.removeprefix("chart:").strip()
        chat_key = self._chat_key(call.message.chat.id)
        PENDING_CHART_CHATS.discard(chat_key)
        SEARCH_CHART_CHATS.discard(chat_key)
        from scripts.chart_search import set_search_pending
        set_search_pending(chat_key, False)
        await self.bot.answer_callback_query(call.id, f"{tk} 차트 분석을 시작합니다.")
        await self.generate_and_send_chart(call.message.chat.id, call.message.message_id, tk,
                                           event_id=f"callback:{call.id}")

    async def on_chart_view_callback(self, call):
        """Serve decision aids and optional artifacts after a result-screen click."""
        if not is_authorized(call.from_user.id):
            await self.bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        parts = call.data.split(":", 2)
        if len(parts) != 3 or parts[1] not in {
            "buy", "scenario", "tomorrow", "compare", "learn", "more",
            "structure", "entry", "pdf", "pick", "related", "portfolio", "alert", "strength", "history",
        }:
            await self.bot.answer_callback_query(call.id, "잘못된 차트 선택입니다.")
            return
        action, ticker = parts[1], parts[2].upper()
        chat_id, reply_to = call.message.chat.id, call.message.message_id

        if action in {"buy", "scenario", "tomorrow", "learn"}:
            await self.bot.answer_callback_query(call.id, "현재 데이터를 확인합니다.")
            strategy = _strategy_for_button(ticker)
            if not strategy:
                await self.bot.send_message(chat_id, "현재 전략 데이터를 만들지 못했습니다. 잠시 뒤 다시 눌러주세요.",
                                            reply_to_message_id=reply_to)
                return
            renderers = {
                "buy": format_buy_now,
                "scenario": format_scenarios,
                "tomorrow": format_tomorrow_prices,
                "learn": format_learning_points,
            }
            await self.bot.send_message(chat_id, renderers[action](strategy), reply_to_message_id=reply_to)
            return

        if action == "compare":
            await self.bot.answer_callback_query(call.id, "비교할 종목을 고르세요.")
            await self.bot.send_message(chat_id, f"{ticker}와 비교할 종목을 선택하세요.",
                                        reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(build_compare_buttons(ticker)))
            return

        if action == "related":
            rows = related_tickers_for(ticker)
            await self.bot.answer_callback_query(call.id, "관련 종목을 선택하세요.")
            await self.bot.send_message(chat_id, format_related_intro(ticker), reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard([rows]))
            return

        if action in {"portfolio", "alert"}:
            strategy = _strategy_for_button(ticker)
            if not strategy:
                await self.bot.answer_callback_query(call.id, "전략 데이터를 만들지 못했습니다.")
                return
            from scripts.investment.chart_feature_preview import build_personal_position, register_price_alert
            if action == "alert":
                register_price_alert(ticker, entry=strategy["entry1"], stop=strategy["stop_loss"],
                                     target=strategy["target1"], reference_price=strategy["last_price"])
                await self.bot.answer_callback_query(call.id, "알림 초안을 저장했습니다.")
                await self.bot.send_message(chat_id,
                    f"{ticker} 가격 알림 초안\n\n매수 {_money(strategy, strategy['entry1'])}\n"
                    f"손절 {_money(strategy, strategy['stop_loss'])}\n목표 {_money(strategy, strategy['target1'])}\n\n"
                    "현재는 초안만 저장되며 자동 알림이나 주문은 실행되지 않습니다.", reply_to_message_id=reply_to)
                return
            payload = build_personal_position(ticker, strategy["last_price"], strategy)
            await self.bot.answer_callback_query(call.id, "보유 정보를 확인합니다.")
            if not payload:
                await self.bot.send_message(chat_id,
                    f"{ticker} 보유 정보가 없습니다.\n\n/보유 {ticker} 평단 수량\n예: /보유 {ticker} 120.50 10",
                    reply_to_message_id=reply_to)
                return
            current, average, quantity = strategy["last_price"], payload["average_price"], payload["quantity"]
            profit = (current - average) * quantity
            await self.bot.send_message(chat_id,
                f"{strategy['name']} 내 보유 진단\n\n평단 {_money(strategy, average)} / 수량 {quantity:g}\n"
                f"현재 평가손익: {_money(strategy, profit)} ({payload['return_pct']:+.2f}%)\n"
                f"손절 기준: {_money(strategy, payload['risk_line'])}\n"
                f"목표가: {_money(strategy, payload['target_lines'][0])} · {_money(strategy, payload['target_lines'][1])}",
                reply_to_message_id=reply_to)
            return

        if action == "strength":
            peers = [ticker, *[symbol for _, symbol in related_tickers_for(ticker)]]
            snapshots = {symbol: data for symbol in dict.fromkeys(peers)
                         if (data := relative_strength_snapshot(symbol))}
            await self.bot.answer_callback_query(call.id, "상대강도를 계산합니다.")
            await self.bot.send_message(chat_id, format_relative_strength(ticker, snapshots), reply_to_message_id=reply_to)
            return

        if action == "history":
            await self.bot.answer_callback_query(call.id, "과거 보관 이력을 조회합니다.")
            briefing = format_chart_history_briefing(ticker)
            await self.bot.send_message(chat_id, briefing, reply_to_message_id=reply_to)
            return

        if action == "more":
            await self.bot.answer_callback_query(call.id, "상세 자료를 선택하세요.")
            more_buttons = [
                [("상세 구조 보기", f"{CHART_VIEW_CALLBACK_PREFIX}structure:{ticker}"),
                 ("단기 진입 보기", f"{CHART_VIEW_CALLBACK_PREFIX}entry:{ticker}")],
                [("PDF 리포트", f"{CHART_VIEW_CALLBACK_PREFIX}pdf:{ticker}"),
                 ("다른 종목 분석", f"{CHART_VIEW_CALLBACK_PREFIX}pick:{ticker}")],
                [("관심종목 추가·해제", f"{CHART_FAVORITE_CALLBACK_PREFIX}{ticker}")],
            ]
            await self.bot.send_message(
                chat_id,
                "상세 자료\n\n"
                "• 상세 구조: 월봉 거시 사이클, 주봉 중기 구조, 일봉 단기 변곡\n"
                "• 단기 진입: 1시간봉에서 진입·손절 트리거 확인\n"
                "• PDF 리포트: 전체 차트와 기술 분석을 한 파일로 보관\n\n"
                "원하는 깊이를 선택하세요.",
                reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(more_buttons))
            return

        if action == "pick":
            await self.bot.answer_callback_query(call.id, "다른 종목을 선택하세요.")
            PENDING_CHART_CHATS.add(self._chat_key(chat_id))
            await self.bot.send_message(chat_id, CHART_PICKER_INTRO, reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(build_quick_stocks()), parse_mode="Markdown")
            return

        paths: list[tuple[Path, str]] = []
        if action == "structure":
            paths = [
                (CHARTS_DIR / f"{ticker}_monthly_chart.png", "월봉 — 거시 사이클"),
                (CHARTS_DIR / f"{ticker}_weekly_detail_chart.png", "주봉 상세 — 중기 구조"),
                (CHARTS_DIR / f"{ticker}_daily_detail_chart.png", "일봉 상세 — 단기 변곡"),
            ]
        elif action == "entry":
            paths = [(CHARTS_DIR / f"{ticker}_1h_chart.png", "1시간봉 — 단기 진입 확인")]
        elif action == "pdf":
            path = CHARTS_DIR / f"{ticker}_technical_analysis_report.pdf"
            if not path.is_file():
                await self.bot.answer_callback_query(call.id, "PDF 파일을 찾지 못했습니다.")
                return
            await self.bot.answer_callback_query(call.id, "PDF 리포트를 전송합니다.")
            _, resolved_name = get_resolved_symbol_and_name(ticker)
            report_file_name = build_report_display_name(ticker, resolved_name)
            with path.open("rb") as file_obj:
                await self.bot.send_document(chat_id, file_obj, visible_file_name=report_file_name,
                                             caption=f"{resolved_name or ticker} 종합 기술분석 리포트", reply_to_message_id=reply_to)
            return

        existing = [(path, label) for path, label in paths if path.is_file()]
        if not existing:
            await self.bot.answer_callback_query(call.id, "준비된 추가 차트가 없습니다.")
            return
        await self.bot.answer_callback_query(call.id, "추가 차트를 전송합니다.")
        for path, label in existing:
            with path.open("rb") as file_obj:
                await self.bot.send_photo(chat_id, file_obj, caption=f"{ticker} {label}", reply_to_message_id=reply_to)

    async def on_chart_compare_callback(self, call):
        if not is_authorized(call.from_user.id):
            await self.bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        parts = call.data.split(":", 2)
        if len(parts) != 3:
            await self.bot.answer_callback_query(call.id, "잘못된 비교 요청입니다.")
            return
        left_ticker, right_ticker = parts[1].upper(), parts[2].upper()
        await self.bot.answer_callback_query(call.id, "두 종목을 비교합니다.")
        left, right = _strategy_for_button(left_ticker), _strategy_for_button(right_ticker)
        if not left or not right:
            await self.bot.send_message(call.message.chat.id, "비교 데이터를 만들지 못했습니다. 잠시 뒤 다시 시도해주세요.",
                                        reply_to_message_id=call.message.message_id)
            return
        await self.bot.send_message(call.message.chat.id, format_comparison(left, right),
                                    reply_to_message_id=call.message.message_id)

    async def on_chart_menu_callback(self, call):
        if not is_authorized(call.from_user.id):
            await self.bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        category = call.data.removeprefix(CHART_MENU_CALLBACK_PREFIX)
        chat_id, reply_to = call.message.chat.id, call.message.message_id
        if category == "home":
            await self.bot.answer_callback_query(call.id, "종목 목록을 선택하세요.")
            await self.bot.send_message(chat_id, CHART_PICKER_INTRO, reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(build_quick_stocks()), parse_mode="Markdown")
            return
        if category == "search":
            from scripts.chart_search import set_search_pending
            chat_key = self._chat_key(chat_id)
            set_search_pending(chat_key, True)
            SEARCH_CHART_CHATS.add(chat_key)
            PENDING_CHART_CHATS.discard(chat_key)
            await self.bot.answer_callback_query(call.id, "검색어를 입력하세요.")
            await self.bot.send_message(chat_id, "검색할 종목명 또는 티커 일부를 입력하세요.\n예: 두, 엔비, NVD, 0059",
                                        reply_to_message_id=reply_to)
            return
        if category == "recent_search":
            from scripts.chart_search import recent_searches
            queries = recent_searches()
            if not queries:
                await self.bot.answer_callback_query(call.id, "최근 검색어가 없습니다.")
                return
            rows = [[(query, f"{CHART_MENU_CALLBACK_PREFIX}search")] for query in queries[:10]]
            await self.bot.answer_callback_query(call.id, "최근 검색어입니다.")
            await self.bot.send_message(chat_id, "최근 검색어를 참고해 다시 검색하세요.", reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(rows))
            return
        if category in MARKET_PICKERS:
            title, _ = MARKET_PICKERS[category]
            await self.bot.answer_callback_query(call.id, f"{title} 종목을 선택하세요.")
            await self.bot.send_message(chat_id, f"{title} 종목을 선택하세요.", reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(build_picker_rows(category)))
            return
        if category == "recent":
            rows = load_chart_history()
            if not rows:
                await self.bot.answer_callback_query(call.id, "최근 분석 기록이 없습니다.")
                await self.bot.send_message(chat_id, "최근 분석 기록이 없습니다. 종목을 한 번 분석하면 이곳에 표시됩니다.",
                                            reply_to_message_id=reply_to)
                return
            await self.bot.answer_callback_query(call.id, "최근 분석 종목입니다.")
            buttons = [rows[index:index + 2] for index in range(0, len(rows), 2)]
            buttons.append([("처음으로", f"{CHART_MENU_CALLBACK_PREFIX}home")])
            await self.bot.send_message(chat_id, "최근 분석 종목", reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(buttons))
            return
        if category == "favorites":
            rows = _read_favorites()
            if not rows:
                await self.bot.answer_callback_query(call.id, "관심종목이 비어 있습니다.")
                await self.bot.send_message(chat_id, "관심종목이 비어 있습니다. 차트 결과의 상세 자료에서 관심종목 추가를 누르세요.",
                                            reply_to_message_id=reply_to)
                return
            await self.bot.answer_callback_query(call.id, "관심종목입니다.")
            buttons = [rows[index:index + 2] for index in range(0, len(rows), 2)]
            buttons.append([("처음으로", f"{CHART_MENU_CALLBACK_PREFIX}home")])
            await self.bot.send_message(chat_id, "관심종목", reply_to_message_id=reply_to,
                                        reply_markup=build_chart_keyboard(buttons))
            return
        await self.bot.answer_callback_query(call.id, "알 수 없는 목록입니다.")

    async def on_chart_favorite_callback(self, call):
        if not is_authorized(call.from_user.id):
            await self.bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        ticker = call.data.removeprefix(CHART_FAVORITE_CALLBACK_PREFIX).upper()
        saved = toggle_favorite(ticker)
        message = "관심종목에 추가했습니다." if saved else "관심종목에서 제거했습니다."
        await self.bot.answer_callback_query(call.id, message)

    async def cancel_chat(self, chat_id):
        chat_key = self._chat_key(chat_id)
        PENDING_CHART_CHATS.discard(chat_key)
        SEARCH_CHART_CHATS.discard(chat_key)
        from scripts.chart_search import set_search_pending
        set_search_pending(chat_key, False)


async def register_chart_handlers(bot_instance, profile: str = "direct"):
    """텔레그램 봇 인스턴스에 /chart 핸들러를 등록합니다."""
    global bot, PENDING_CHART_CHATS, CHART_HISTORY_FILE
    bot = bot_instance
    controller = ChartController(bot_instance, profile)

    @bot.message_handler(commands=["chart", "차트"])
    async def cmd_chart(message: types.Message):
        await controller.cmd_chart(message)

    @bot.message_handler(commands=["position", "보유"])
    async def cmd_position(message: types.Message):
        if not is_authorized(message.from_user.id):
            return
        parts = (message.text or "").split()
        if len(parts) != 4:
            await bot.reply_to(message, "형식: /보유 티커 평단 수량\n예: /보유 NVDA 120.50 10")
            return
        try:
            resolved = get_resolved_symbol_and_name(parts[1])
            ticker = resolved[0] if isinstance(resolved, tuple) else ""
            if not ticker:
                raise ValueError("unknown ticker")
            average, quantity = float(parts[2].replace(",", "")), float(parts[3].replace(",", ""))
            from scripts.investment.chart_feature_preview import save_position
            save_position(ticker, average, quantity)
            await bot.reply_to(message, f"{ticker} 보유 정보를 저장했습니다. 차트의 내 보유 진단 버튼에서 확인하세요.")
        except ValueError:
            await bot.reply_to(message, "평단과 수량은 0보다 큰 숫자로 입력하세요.")

    @bot.callback_query_handler(func=lambda call: call.data.startswith("chart:"))
    async def on_chart_callback(call: types.CallbackQuery):
        await controller.on_chart_callback(call)

    @bot.callback_query_handler(func=lambda call: call.data.startswith("chart_period:"))
    async def on_chart_period_callback(call: types.CallbackQuery):
        await controller.on_chart_period_callback(call)

    @bot.callback_query_handler(func=lambda call: call.data.startswith(CHART_VIEW_CALLBACK_PREFIX))
    async def on_chart_view_callback(call: types.CallbackQuery):
        await controller.on_chart_view_callback(call)

    @bot.callback_query_handler(func=lambda call: call.data.startswith("chart_compare:"))
    async def on_chart_compare_callback(call: types.CallbackQuery):
        await controller.on_chart_compare_callback(call)

    @bot.callback_query_handler(func=lambda call: call.data.startswith(CHART_MENU_CALLBACK_PREFIX))
    async def on_chart_menu_callback(call: types.CallbackQuery):
        await controller.on_chart_menu_callback(call)

    @bot.callback_query_handler(func=lambda call: call.data.startswith(CHART_FAVORITE_CALLBACK_PREFIX))
    async def on_chart_favorite_callback(call: types.CallbackQuery):
        await controller.on_chart_favorite_callback(call)

    return controller


