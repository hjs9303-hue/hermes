"""Minimal shared feature call boundary.

This module deliberately contains no Telegram types, handlers, state store, or
new business logic. It only exposes the existing canonical services through a
stable import boundary so direct bots and gateway adapters do not each choose a
different implementation. Delivery and rollback remain owned by the caller.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable


def strategy_briefing(query: str) -> str:
    from scripts.investment.trading_strategy_engine import build_trading_strategy_briefing

    return build_trading_strategy_briefing(query)


async def textbook(
    *,
    url_or_id: str,
    send_message_fn: Callable[..., Awaitable[Any]],
    send_document_fn: Callable[..., Awaitable[Any]],
    reply_to: Any = None,
    force: bool = False,
    edit_message_fn: Callable[..., Awaitable[Any]] | None = None,
    delivery_target: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from scripts.knowledge_base.youtube_textbook_service import process_youtube_textbook

    return await process_youtube_textbook(
        url_or_id=url_or_id,
        send_message_fn=send_message_fn,
        send_document_fn=send_document_fn,
        reply_to=reply_to,
        force=force,
        edit_message_fn=edit_message_fn,
        delivery_target=delivery_target,
    )


def knowledge_search(query: str, limit: int = 30) -> dict[str, Any]:
    from scripts.knowledge_base.knowledge_search import search_5435

    return search_5435(query, limit)


def knowledge_context(result: dict[str, Any]) -> str:
    from scripts.knowledge_base.knowledge_search import build_search_context

    return build_search_context(result)


def encyclopedia_response(command_text: str) -> str:
    from scripts.knowledge_base.shared_encyclopedia import (
        command_query,
        format_results,
        search,
        usage_text,
    )
    from scripts.investment.channel_knowledge_search import search_channel_knowledge, format_knowledge_brief

    query = command_query(command_text)
    if not query:
        return usage_text()

    # 1. 81개 원전 및 14대 투자 채널 지식 검색
    invest_res = search_channel_knowledge(query)
    if invest_res.get("results"):
        return format_knowledge_brief(query)

    # 2. 일반 공용 백과 사전 검색
    return format_results(query, search(query))


def remember_knowledge(prompt: str, response: str, source: str) -> None:
    from scripts.knowledge_base.shared_encyclopedia import remember

    remember(prompt, response, source)


async def morning_report(chat_id: str | int, timeout_seconds: float = 300.0) -> dict[str, Any]:
    """Run the canonical morning report entrypoint with one failure contract."""
    workspace = Path(__file__).resolve().parents[2]
    bundled_python = workspace / "hermes-agent/.venv/bin/python3"
    python = bundled_python if bundled_python.is_file() else Path(sys.executable)
    command = [
        str(python),
        str(workspace / "scripts/investment/morning_investment_report.py"),
        "--chat-id",
        str(chat_id),
    ]
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        process.kill()
        await process.communicate()
        return {"ok": False, "returncode": None, "stdout": "", "stderr": "시간 초과"}
    return {
        "ok": process.returncode == 0,
        "returncode": process.returncode,
        "stdout": stdout.decode("utf-8", errors="replace"),
        "stderr": stderr.decode("utf-8", errors="replace"),
    }


async def chart_delivery(*args: Any, **kwargs: Any) -> Any:
    from scripts.chart_delivery import deliver_chart_multi_timeframe

    return await deliver_chart_multi_timeframe(*args, **kwargs)


async def chart_vision(image_path: str, user_question: str = "") -> str:
    from scripts.investment.chart_vision_scanner import analyze_chart_with_vision

    return await analyze_chart_with_vision(image_path, user_question=user_question)


def investment_knowledge_search(query: str) -> str:
    from scripts.investment.channel_knowledge_search import format_knowledge_brief

    return format_knowledge_brief(query)


__all__ = [
    "chart_delivery",
    "chart_vision",
    "encyclopedia_response",
    "investment_knowledge_search",
    "knowledge_context",
    "knowledge_search",
    "morning_report",
    "remember_knowledge",
    "strategy_briefing",
    "textbook",
]
