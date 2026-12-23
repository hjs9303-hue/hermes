"""공통 Telegram /textbook 핸들러.

모든 독립 Hermes 봇은 이 등록 함수를 사용해 동일한 교재 생성·전달 계약을
공유한다. 생성 로직은 youtube_textbook_service가 소유한다.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from telebot import types


def register_textbook_handlers(bot: Any, is_authorized: Callable[[int], bool]) -> None:
    async def _run_textbook(message: types.Message, url: str, force: bool = False) -> None:
        await bot.reply_to(message, "⏳ 자막 확보 → 9섹션 교재 생성 → PDF 검증을 진행합니다.")

        async def send_message(text: str, reply_to=None, reply_markup=None):
            return await bot.send_message(
                message.chat.id,
                text,
                reply_to_message_id=reply_to or message.message_id,
                reply_markup=reply_markup,
            )

        async def send_document(file_path: str, caption: str = "", file_name: str = "", reply_to=None):
            with open(file_path, "rb") as document:
                return await bot.send_document(
                    message.chat.id,
                    document,
                    caption=caption,
                    visible_file_name=file_name,
                    reply_to_message_id=reply_to or message.message_id,
                )

        try:
            from scripts.hermes.feature_facade import textbook

            result = await textbook(
                url_or_id=url,
                send_message_fn=send_message,
                send_document_fn=send_document,
                reply_to=message.message_id,
                force=force,
            )
            # The service already explains duplicate in-flight requests to the
            # user.  Treat that state as waiting, not as a second failure.
            if not result.get("ok") and result.get("stage") != "duplicate":
                await send_message(
                    f"❌ 교재 처리 미완료\n단계: {result.get('stage', 'unknown')}\n"
                    f"사유: {result.get('error', '알 수 없는 오류')}"
                )
        except Exception as exc:
            await send_message(f"❌ 교재 생성 오류: {exc}")

    @bot.message_handler(commands=["textbook", "교재"])
    async def cmd_textbook(message: types.Message):
        if not is_authorized(message.from_user.id):
            return

        raw = message.text or ""
        url = re.sub(r"^/(?:textbook|교재)(?:@[A-Za-z0-9_]+)?\s*", "", raw, count=1).strip()
        if not url:
            await bot.reply_to(
                message,
                "📚 유튜브 영상 링크를 함께 입력해주세요.\n\n"
                "예시: `/textbook https://youtu.be/영상ID`\n"
                "강제 재생성: `/textbook --force https://youtu.be/영상ID`",
                parse_mode="Markdown",
            )
            return

        await _run_textbook(message, url)

    @bot.callback_query_handler(func=lambda call: (call.data or "").startswith("tb_retry:"))
    async def on_textbook_retry(call: types.CallbackQuery):
        if not is_authorized(call.from_user.id):
            await bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        video_id = (call.data or "").removeprefix("tb_retry:").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            await bot.answer_callback_query(call.id, "영상 ID가 올바르지 않습니다.", show_alert=True)
            return
        await bot.answer_callback_query(call.id, "체크포인트부터 재시도합니다.")
        await _run_textbook(call.message, video_id)

    @bot.callback_query_handler(func=lambda call: (call.data or "").startswith("tb_force:"))
    async def on_textbook_force(call: types.CallbackQuery):
        if not is_authorized(call.from_user.id):
            await bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        video_id = (call.data or "").removeprefix("tb_force:").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            await bot.answer_callback_query(call.id, "영상 ID가 올바르지 않습니다.", show_alert=True)
            return
        await bot.answer_callback_query(call.id, "기존 캐시를 비우고 전면 강제 재생성을 시작합니다.")
        await _run_textbook(call.message, video_id, force=True)
