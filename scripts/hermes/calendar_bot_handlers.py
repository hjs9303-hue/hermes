"""Telegram adapter for the shared Google Calendar feature."""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from scripts.hermes.calendar_feature import handle_calendar_command


def register_calendar_telegram_handlers(bot: Any, is_authorized: Callable[[int], bool]) -> None:
    @bot.message_handler(commands=["calendar", "캘린더", "일정"])
    async def _calendar(message: Any) -> None:
        if not is_authorized(message.from_user.id):
            return
        parts = (message.text or "").split(maxsplit=1)
        args = parts[1] if len(parts) > 1 else ""
        result = await asyncio.to_thread(handle_calendar_command, args)
        await bot.reply_to(message, result)
