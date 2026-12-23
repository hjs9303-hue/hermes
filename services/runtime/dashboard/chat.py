"""Read-only conversational facade for the existing Hermes dashboard.

This module deliberately owns neither a model server nor a knowledge store.
It combines existing read-only Hermes sources and sends one bounded prompt
through the canonical LLM dispatcher used by other Hermes services.
"""
from __future__ import annotations

import asyncio
import re
import threading
import time
from typing import Any

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.llm_endpoint import LLMDispatcher

_MAX_MESSAGE = 4_000
_MAX_HISTORY = 10
_TICKER = re.compile(r"\b[A-Z][A-Z0-9.^=-]{0,11}\b")
_READ_ONLY_NOTICE = (
    "웹 채팅은 뉴스·지식·교재·차트·운영 현황을 읽고 안내하는 용도입니다. "
    "서버 명령 실행, 서비스 재시작, 파일 변경, 텔레그램 전송이나 금융 거래는 하지 않습니다."
)
# The dashboard creates a short-lived asyncio loop for each HTTP request.
# A threading semaphore remains correct across those loops and caps provider
# work for all browser requests together.
_LLM_SLOTS = threading.BoundedSemaphore(2)
_NEWS_WORDS = ("뉴스", "news", "기사", "속보", "오늘", "nvidia", "엔비디아")
_COMMON_TICKERS: dict[str, str] = {
    "엔비디아": "NVDA", "nvidia": "NVDA", "테슬라": "TSLA", "tesla": "TSLA",
    "애플": "AAPL", "apple": "AAPL", "마이크로소프트": "MSFT", "msft": "MSFT",
    "구글": "GOOGL", "알파벳": "GOOGL", "비트코인": "BTC-USD", "btc": "BTC-USD",
    "tqqq": "TQQQ", "soxl": "SOXL", "spy": "SPY", "qqq": "QQQ",
}
_IGNORE_TICKER_WORDS = frozenset({"AI", "API", "PDF", "NAS", "URL", "JSON", "HTTP", "HTML", "HERMES", "BOT", "TTS", "LLM"})
_MODEL_COOLDOWN_SECONDS = 60
_MODEL_COOLDOWN_LOCK = threading.Lock()
_model_disabled_until = 0.0


def normalize_history(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    clean: list[dict[str, str]] = []
    for item in raw[-_MAX_HISTORY:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        content = content.strip()
        if content:
            clean.append({"role": role, "content": content[:_MAX_MESSAGE]})
    return clean


def _links_for(message: str) -> list[dict[str, str]]:
    lower = message.lower()
    links: list[dict[str, str]] = []
    if any(word in lower for word in ("운동", "단식", "피트니스", "건강", "러닝", "수면", "체중")):
        links.append({"label": "건강 관리 보기", "target": "tab-fitness"})
    if any(word in lower for word in ("뉴스", "news", "기사", "속보")):
        links.append({"label": "뉴스 보기", "target": "tab-briefing"})
    if any(word in lower for word in ("교재", "책", "유튜브", "nas", "자료")):
        links.append({"label": "교재·자료 보기", "target": "tab-textbooks"})
    # Check ticker detection or stock-related keywords
    tickers = _extract_tickers(message)
    if tickers:
        for t in tickers[:2]:
            links.append({"label": f"{t} 차트 보기", "target": "tab-charts", "ticker": t})
    elif _TICKER.search(message) or any(word in lower for word in ("종목", "차트", "주가", "매수", "매도", "전략", "타점", "투자")):
        links.append({"label": "차트 보기", "target": "tab-charts"})
    if any(word in lower for word in ("서버", "상태", "봇", "운영")):
        links.append({"label": "운영 현황 보기", "target": "tab-ops"})
    return links[:4]


def wants_news(message: str) -> bool:
    return any(word in message.lower() for word in _NEWS_WORDS)


def format_news_context(payload: Any) -> str:
    """Compact, source-preserving view of the existing dashboard news feed."""
    if not isinstance(payload, dict):
        return ""
    rows = payload.get("items")
    if not isinstance(rows, list):
        return ""
    facts = []
    for index, row in enumerate(rows[:6], start=1):
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "제목 없음").replace("\n", " ")[:240]
        summary = str(row.get("summary") or "").replace("\n", " ")[:500]
        source = str(row.get("channel_name") or row.get("source") or "출처 미상")[:100]
        collected = str(row.get("collected_at") or "")[:32]
        facts.append(f"[{index}] {title}\n출처: {source} · 수집: {collected}\n요약: {summary}")
    return "\n\n".join(facts)


def _degraded_answer(news_context: str, knowledge_context: str) -> str:
    """Remain honest when the provider is unavailable; never invent an answer."""
    if news_context:
        return (
            "현재 AI 답변 경로가 잠시 지연되고 있습니다. 아래는 오늘 저장된 뉴스 원장에서 "
            "확인된 항목입니다. 세부 내용은 뉴스 화면에서 원문과 함께 확인해 주세요.\n\n"
            + news_context
        )
    if knowledge_context:
        return (
            "현재 AI 답변 경로가 잠시 지연되고 있습니다. 저장된 Hermes 지식에서 관련 자료를 찾았지만, "
            "이를 바탕으로 한 해설은 잠시 후 다시 요청해 주세요."
        )
    return "현재 AI 답변 경로가 잠시 지연되고 있습니다. 잠시 후 다시 시도해 주세요."


def _model_is_cooling_down() -> bool:
    with _MODEL_COOLDOWN_LOCK:
        return time.monotonic() < _model_disabled_until


def _start_model_cooldown() -> None:
    global _model_disabled_until
    with _MODEL_COOLDOWN_LOCK:
        _model_disabled_until = time.monotonic() + _MODEL_COOLDOWN_SECONDS


def _extract_tickers(text: str) -> list[str]:
    lower = text.lower()
    found: list[str] = []
    for name, sym in _COMMON_TICKERS.items():
        if name in lower and sym not in found:
            found.append(sym)
    matches = re.findall(r"\b[A-Za-z0-9.^=-]{2,10}\b", text)
    for m in matches:
        upper = m.upper()
        if upper in _COMMON_TICKERS.values() and upper not in _IGNORE_TICKER_WORDS and upper not in found:
            found.append(upper)
    return found


def _extract_ticker(text: str) -> str:
    tickers = _extract_tickers(text)
    return tickers[0] if tickers else ""


def _strategy_context(message: str) -> str:
    tickers = _extract_tickers(message)
    if not tickers:
        return ""
    try:
        from scripts.investment.trading_strategy_engine import build_trading_strategy_briefing
        briefings = []
        for t in tickers[:2]:
            b = build_trading_strategy_briefing(t)
            if b:
                briefings.append(str(b)[:2_000])
        return "\n\n".join(briefings)[:4_000]
    except Exception:
        return ""


def _knowledge_context(message: str) -> str:
    """Use the existing read-only knowledge facade; failure must not block chat."""
    try:
        from scripts.hermes.feature_facade import knowledge_context, knowledge_search

        result = knowledge_search(message, limit=5)
        context = knowledge_context(result)
        return str(context)[:6_000]
    except Exception:
        return ""



def _health_context(message: str) -> str:
    if not any(word in message.lower() for word in ("운동", "헬스", "단식", "피트니스", "러닝", "수면", "건강", "체중", "식단")):
        return ""
    try:
        from services.runtime.dashboard.server import _fitness_connection
        from services.runtime.dashboard.fitness import coach_context
        conn = _fitness_connection()
        try:
            ctx = coach_context(conn)
            return f"[헤르메스 건강·운동 현황]\n{ctx}"[:3_000]
        finally:
            conn.close()
    except Exception:
        return ""


def _ops_context(message: str) -> str:
    if not any(word in message.lower() for word in ("서버", "상태", "봇", "운영")):
        return ""
    try:
        from scripts.control_plane_projection import control_plane_projection

        state = control_plane_projection()
        return str(state)[:3_000]
    except Exception:
        return ""


async def answer(message: str, history: Any = None, news_context: str = "") -> dict[str, Any]:
    """Return one read-only Hermes answer and dashboard deep links."""
    if not isinstance(message, str) or not message.strip():
        raise ValueError("메시지를 입력해 주세요.")
    message = message.strip()[:_MAX_MESSAGE]
    turns = normalize_history(history)
    knowledge, ops, strategy, health = await asyncio.gather(
        asyncio.to_thread(_knowledge_context, message),
        asyncio.to_thread(_ops_context, message),
        asyncio.to_thread(_strategy_context, message),
        asyncio.to_thread(_health_context, message),
    )
    context_parts = [part for part in (news_context, strategy, knowledge, health, ops) if part]
    if _model_is_cooling_down():
        return {
            "answer": _degraded_answer(news_context, knowledge),
            "links": _links_for(message),
            "mode": "read_only_degraded",
        }
    transcript = "\n".join(
        f"{'사용자' if turn['role'] == 'user' else '헤르메스'}: {turn['content']}" for turn in turns
    )
    prompt = f"""당신은 Hermes 웹앱의 개인 AI 비서입니다.
{_READ_ONLY_NOTICE}
답변은 한국어로, 확인된 정보와 추정을 구분해 간결히 작성하세요.
아래 제공된 자료에 없는 최신 사실을 만들어내지 마세요. 투자 질문은 정보 제공이며 매매 확정 지시가 아님을 분명히 하세요.
자료를 찾지 못했으면 찾지 못했다고 말하고, 사용자가 열 수 있는 화면을 안내하세요.

이전 대화:
{transcript or '(없음)'}

현재 질문:
{message}

기존 Hermes 읽기 전용 자료:
{'\n\n'.join(context_parts) or '(관련 저장 자료를 찾지 못함)'}
"""
    await asyncio.to_thread(_LLM_SLOTS.acquire)
    try:
        result = await asyncio.wait_for(
            LLMDispatcher().call(
                "general",
                prompt,
                workload_type="interactive",
                temperature=0.2,
                max_tokens=1_200,
                # The interactive proxy lane can occasionally wait on a
                # saturated primary model.  Leave enough of the browser's
                # 75-second window for the dispatcher's existing Nous
                # emergency fallback instead of showing a needless outage.
                request_deadline_seconds=35,
                _force_direct_nous_fallback=True,
            ),
            timeout=75,
        )
    except Exception:
        _start_model_cooldown()
        return {
            "answer": _degraded_answer(news_context, knowledge),
            "links": _links_for(message),
            "mode": "read_only_degraded",
        }
    finally:
        _LLM_SLOTS.release()
    try:
        text = result["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        text = ""
    if not text:
        _start_model_cooldown()
        return {
            "answer": _degraded_answer(news_context, knowledge),
            "links": _links_for(message),
            "mode": "read_only_degraded",
        }
    return {"answer": text[:12_000], "links": _links_for(message), "mode": "read_only"}


async def fitness_answer(record_context: str, fallback: str) -> dict[str, Any]:
    """Interpret supplied fitness records without access to the fitness writer.

    The caller supplies a compact read-only snapshot.  This keeps the model on
    the explanation side of the boundary: it cannot select a database row or
    modify a planned load.
    """
    if _model_is_cooling_down():
        return {"answer": fallback, "mode": "read_only_degraded"}
    prompt = f"""당신은 Hermes 피트니스 코치입니다. 아래 운동 기록만 근거로 한국어로 짧게 조언하세요.
의료 진단, 통증 원인 단정, 처방, 극단적 단식 권유를 하지 마세요. 통증·어지럼증·저혈당은 운동 또는 단식을 중단하고 의료진 상담을 권하세요.
중량의 계산과 운동 기록 변경은 코드가 담당하므로, 절대로 기록을 변경하거나 무리한 증량을 지시하지 마세요.
확인된 기록과 해석을 구분하고, 수면·회복·영양을 점검하는 실용적 다음 행동 하나를 제안하세요.

읽기 전용 운동 기록:
{record_context[:8_000]}
"""
    await asyncio.to_thread(_LLM_SLOTS.acquire)
    try:
        result = await asyncio.wait_for(
            # Use the existing proxy's chat shortlist.  Unlike the generic
            # pipeline route this has several text candidates, while keeping
            # the change scoped to the optional fitness explanation.
            LLMDispatcher().call("chat", prompt, workload_type="interactive", force_provider="proxy",
                                 temperature=0.2, max_tokens=500, request_deadline_seconds=55,
                                 max_attempts=7, _disable_nous_fallback=True), timeout=65)
    except Exception:
        _start_model_cooldown()
        return {"answer": fallback, "mode": "read_only_degraded"}
    finally:
        _LLM_SLOTS.release()
    try:
        text = result["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        text = ""
    if not text:
        _start_model_cooldown()
        return {"answer": fallback, "mode": "read_only_degraded"}
    return {"answer": text[:4_000], "mode": "read_only"}
