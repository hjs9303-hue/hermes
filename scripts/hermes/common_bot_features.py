"""Minimal shared registration boundary for common Telegram features."""
from __future__ import annotations

from typing import Any, Callable


def preserve_chart_requests_before_ack(bot):
    """Wrap the existing poller return boundary, not its scheduling loop."""
    if getattr(bot, "_hermes_chart_ingress", False):
        return
    original = bot.get_updates
    async def get_updates(*args, **kwargs):
        from scripts.execution_ledger import preserve_chart_update
        updates = await original(*args, **kwargs)
        for update in updates:
            callback = getattr(update, "callback_query", None)
            msg = callback.message if callback else getattr(update, "message", None)
            if msg is None:
                continue
            message = {"message_id": msg.message_id, "text": getattr(msg, "text", None),
                       "chat": {"id": msg.chat.id},
                       "from": {"id": getattr(getattr(msg, "from_user", None), "id", None)}}
            row = {"update_id": update.update_id, "message": message}
            if callback:
                row["callback_query"] = {"id": callback.id, "data": callback.data,
                                         "message": message, "from": {"id": callback.from_user.id}}
            preserve_chart_update(row, str(bot.token).split(":", 1)[0])
        return updates
    bot.get_updates = get_updates
    bot._hermes_chart_ingress = True


async def register_common_features(
    bot: Any, profile_name: str, is_authorized: Callable[[int], bool]
) -> tuple[Any, Any]:
    from scripts.chart_delivery import register_chart_handlers
    from scripts.knowledge_base.book.feature import register_book_feature
    from scripts.hermes.invest_bot_handlers import register_invest_telebot_handlers
    from scripts.hermes.calendar_bot_handlers import register_calendar_telegram_handlers
    from scripts.hermes.textbook_bot_handlers import register_textbook_handlers
    from scripts.hermes.rpg_bot_handlers import register_rpg_telegram_handlers

    preserve_chart_requests_before_ack(bot)
    chart = await register_chart_handlers(bot, profile_name)
    book = register_book_feature(bot, profile_name, is_authorized)
    register_invest_telebot_handlers(bot, is_authorized)
    register_calendar_telegram_handlers(bot, is_authorized)
    register_textbook_handlers(bot, is_authorized)
    register_rpg_telegram_handlers(bot, is_authorized)
    return chart, book
