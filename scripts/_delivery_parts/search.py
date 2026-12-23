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


def _strip_command_slash(query: str) -> str:
    """입력 앞부분의 슬래시 명령어/한국어 명령어를 제거하고 종목 부분만 반환한다."""
    cleaned = query.strip()
    # 슬래시 명령어 제거: /chart NVDA → NVDA, /차트 삼성전자 → 삼성전자
    if cleaned.startswith("/"):
        parts = cleaned.split(None, 1)
        if len(parts) > 1:
            return parts[1].strip()
        return ""
    # 한국어 명령어 제거: "차트명령어 NVDA" → NVDA
    for cmd in ("차트명령어", "차트", "chart", "분석", "리포트"):
        if cleaned.startswith(cmd):
            rest = cleaned[len(cmd):].strip()
            if rest:
                return rest
            return ""
    return cleaned


# Yahoo Finance symbols include ordinary equities (NVDA), Korean issues
# (005930.KS), crypto pairs (BTC-USD), futures (GC=F), and indices (^GSPC).
_VALID_TICKER_RE = re.compile(r'^[A-Z0-9^][A-Z0-9.\-^=]{0,14}$')

# ── Module-level state ──
PENDING_CHART_CHATS: set[str] = set()
SEARCH_CHART_CHATS: set[str] = set()
SEARCH_HISTORY_FILE = HERMES_ROOT / "data" / "chart_search_history.json"
CHART_HISTORY_FILE = Path(_ORIG_MODULE_FILE).parent / "chart_history.json"
bot: Optional[Any] = None
_SEARCH_INDEX: list[tuple[str, str, str, str]] | None = None


def _normalise_search(value: str) -> str:
    return re.sub(r"[\s\-_.(),]", "", value).casefold()


_CHOSEONG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def _initials(value: str) -> str:
    return "".join(_CHOSEONG[(ord(char) - 0xAC00) // 588] if 0xAC00 <= ord(char) <= 0xD7A3 else char
                   for char in value)


def build_search_candidate_rows(candidates: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    def market(ticker: str) -> str:
        if ticker.endswith((".KS", ".KQ")):
            return "국내"
        if ticker.endswith("-USD"):
            return "코인"
        if ticker.endswith("=F"):
            return "원자재"
        return "해외"
    rows = [[(f"{name} · {market(ticker)} · {ticker}", f"chart_period:{ticker}")]
            for name, ticker in candidates]
    rows.append([("다시 검색", f"{CHART_MENU_CALLBACK_PREFIX}search"),
                 ("처음으로", f"{CHART_MENU_CALLBACK_PREFIX}home")])
    return rows


def get_resolved_symbol_and_name(query: str) -> tuple[str, str] | list[tuple[str, str]]:
    """티커/종목명 쿼리를 분석하여 (정규티커, 이름) 튜플 또는 리스트를 반환한다.

    입력 앞의 슬래시/한국어 명령어를 제거한 뒤 종목만 추출한다.
    명령어만 입력되면 빈 튜플을 반환하여 종목 미지정으로 처리한다.
    resolve_ticker가 알 수 없는 단어를 그대로 반환하는 경우를 필터링한다.
    """
    from scripts.chart_runner import resolve_ticker, KOREAN_ALIASES
    from scripts.chart_engine_v3 import get_ticker_name
    from scripts.investment.stock_technical_report_engine import get_ticker_name as get_kr_name

    sym_only = _strip_command_slash(query)
    if not sym_only:
        return "", ""

    raw_parts = sym_only.strip().split()
    if len(raw_parts) == 0:
        return "", ""

    results = []
    for part in raw_parts:
        resolved = resolve_ticker(part)
        # 필터링: resolve_ticker가 원래 단어를 그대로 반환한 경우(미인정 단어) 무시
        if resolved.upper() == part.upper() and not _VALID_TICKER_RE.match(resolved):
            continue
        candidates = {}
        for k, v in KOREAN_ALIASES.items():
            if len(k) >= 2 and not k.isupper() and not k.isdigit():
                if v not in candidates or len(k) > len(candidates[v]):
                    candidates[v] = k
        name = candidates.get(resolved) or get_ticker_name(resolved)
        if not name or name == resolved:
            name = part
        results.append((resolved, name))

    if not results:
        return "", ""
    return results[0] if len(results) == 1 else results
