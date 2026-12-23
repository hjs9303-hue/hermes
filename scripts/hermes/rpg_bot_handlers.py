"""Telegram handlers for Hermes Life RPG features with Interactive Inline Keyboards."""
from __future__ import annotations

import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)

def register_rpg_telegram_handlers(bot: Any, is_authorized: Callable[[int], bool]) -> None:
    """Registers /rpg, /quest, /quests, /코인 commands and inline callback queries."""
    from services.runtime.dashboard.server import _fitness_connection
    from services.runtime.dashboard import life_rpg
    from telebot import types

    def _build_rpg_view() -> tuple[str, types.InlineKeyboardMarkup]:
        conn = _fitness_connection()
        try:
            life_rpg.init_rpg_schema(conn)
            data = life_rpg.get_rpg_dashboard_data(conn)
            prof = data.get("profile", {})
            shift = data.get("shift_today", "주간")
            q_sum = data.get("quests_summary", {})
            quests = q_sum.get("quests", [])
            goals = data.get("goals", [])
            
            top_goal_text = ""
            if goals:
                top_goal = max(goals, key=lambda g: g.get("progress_pct", 0.0))
                top_goal_text = f"• 집중 목표: {top_goal['title']} ({top_goal['progress_pct']}%)\n"

            # Bio-recovery score based on shift
            bio_map = {
                "야간": "🌙 야간 근무일 (회복 집중 모드 · 낮잠 권장)",
                "비번": "💤 비번 휴식일 (완전 회복 모드 · 피로 해소)",
                "휴무": "⚡ 휴무일 (최적 컨디션 · 메인 트레이닝 & 집중 학습)",
                "주간": "☀️ 주간 근무일 (균형 루틴 모드 · 규칙적 활동)"
            }
            bio_info = bio_map.get(shift, "일상 모드")

            text = (
                f"⚔️ <b>HERMES LIFE RPG</b>\n"
                f"• 모험가: <b>Lv. {prof.get('level', 1)} {prof.get('title', '성장하는 모험가')}</b>\n"
                f"• 경험치: {prof.get('current_xp', 0)} / {prof.get('next_xp', 1000)} XP\n"
                f"• 보유 마일리지: ✨ <b>{prof.get('coins', 0):,} M</b>\n"
                f"• 근무 형태: <b>{shift}</b> ({bio_info})\n"
                f"{top_goal_text}\n"
                f"🎯 <b>오늘의 퀘스트 ({q_sum.get('completed', 0)}/{q_sum.get('total', 0)} 완료)</b>"
            )

            markup = types.InlineKeyboardMarkup(row_width=1)
            # Add quest buttons
            for q in quests:
                icon = "✅" if q.get("is_completed") else "⬜"
                status_cb = "rpg:noop" if q.get("is_completed") else f"rpg:q:{q['id']}"
                btn_text = f"{icon} {q['title']} (+{q['xp_reward']}XP)"
                markup.add(types.InlineKeyboardButton(btn_text, callback_data=status_cb))

            # Menu navigation row
            row_btns = [
                types.InlineKeyboardButton("🎁 보상 상점", callback_data="rpg:shop"),
                types.InlineKeyboardButton("📈 성장 비교", callback_data="rpg:comp"),
                types.InlineKeyboardButton("🔄 새로고침", callback_data="rpg:refresh"),
            ]
            markup.row(*row_btns)

            return text, markup
        finally:
            conn.close()

    def _build_shop_view() -> tuple[str, types.InlineKeyboardMarkup]:
        conn = _fitness_connection()
        try:
            data = life_rpg.get_rpg_dashboard_data(conn)
            prof = data.get("profile", {})
            coins = prof.get("coins", 0)
            items = data.get("shop_items", [])

            text = (
                f"🎁 <b>HERMES 보상 상점</b>\n"
                f"현재 보유 마일리지: ✨ <b>{coins:,} M</b>\n"
                f"노력으로 얻은 마일리지로 나에게 주는 작은 선물을 교환하세요."
            )

            markup = types.InlineKeyboardMarkup(row_width=1)
            for item in items:
                cost = item["cost_coins"]
                can_buy = coins >= cost
                icon = "🛒" if can_buy else "🔒"
                cb = f"rpg:buy:{item['id']}" if can_buy else "rpg:poor"
                markup.add(types.InlineKeyboardButton(f"{icon} {item['name']} ({cost} M)", callback_data=cb))

            markup.add(types.InlineKeyboardButton("🔙 메인으로 돌아가기", callback_data="rpg:refresh"))
            return text, markup
        finally:
            conn.close()

    def _build_comparison_view() -> tuple[str, types.InlineKeyboardMarkup]:
        conn = _fitness_connection()
        try:
            data = life_rpg.get_rpg_dashboard_data(conn)
            comp = data.get("comparison", {})
            metrics = comp.get("metrics", [])

            lines = [
                f"📈 <b>과거의 나와 비교 ({comp.get('title', '3개월 전과 비교')})</b>\n",
                "타인과의 경쟁이 아닌, 어제의 나보다 더 나아진 성장 기록입니다.\n"
            ]
            for m in metrics:
                lines.append(f"• <b>{m['name']}</b>: {m['past']} → <b>{m['current']}</b> (<b>{m['diff']}</b>)")

            lines.append("\n매월 1일 자정 상태가 영구 스냅샷으로 기록됩니다.")
            text = "\n".join(lines)

            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("🔙 메인으로 돌아가기", callback_data="rpg:refresh"))
            return text, markup
        finally:
            conn.close()

    @bot.message_handler(commands=["rpg", "quest", "quests", "퀘스트", "성장", "마일리지"])
    async def handle_rpg_command(message: types.Message):
        user_id = getattr(getattr(message, "from_user", None), "id", None)
        if user_id and not is_authorized(user_id):
            return
        try:
            text, markup = _build_rpg_view()
            await bot.reply_to(message, text, reply_markup=markup, parse_mode="HTML")
        except Exception as e:
            logger.exception("Failed to send RPG status: %s", e)
            await bot.reply_to(message, "RPG 상태를 불러오지 못했습니다.")

    @bot.callback_query_handler(func=lambda call: call.data and call.data.startswith("rpg:"))
    async def handle_rpg_callback(call: types.CallbackQuery):
        user_id = getattr(getattr(call, "from_user", None), "id", None)
        if user_id and not is_authorized(user_id):
            await bot.answer_callback_query(call.id, "권한이 없습니다.")
            return

        action = call.data[4:]

        if action == "noop":
            await bot.answer_callback_query(call.id, "이미 완료된 퀘스트입니다!")
            return

        if action == "poor":
            await bot.answer_callback_query(call.id, "마일리지가 부족합니다. 퀘스트를 더 완수해보세요! 💪", show_alert=True)
            return

        if action == "refresh":
            try:
                text, markup = _build_rpg_view()
                await bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=markup, parse_mode="HTML")
                await bot.answer_callback_query(call.id, "최신 상태로 갱신되었습니다.")
            except Exception:
                await bot.answer_callback_query(call.id)
            return

        if action == "shop":
            try:
                text, markup = _build_shop_view()
                await bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=markup, parse_mode="HTML")
                await bot.answer_callback_query(call.id)
            except Exception:
                await bot.answer_callback_query(call.id)
            return

        if action == "comp":
            try:
                text, markup = _build_comparison_view()
                await bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=markup, parse_mode="HTML")
                await bot.answer_callback_query(call.id)
            except Exception:
                await bot.answer_callback_query(call.id)
            return

        if action.startswith("q:"):
            quest_id_str = action[2:]
            if quest_id_str.isdigit():
                conn = _fitness_connection()
                try:
                    res = life_rpg.complete_quest(conn, int(quest_id_str))
                    if res.get("status") == "success":
                        lvl_msg = " 🎉 레벨 업!" if res.get("leveled_up") else ""
                        msg = f"+{res['xp_gained']} XP, +{res['coins_gained']} 마일리지 획득!{lvl_msg}"
                        await bot.answer_callback_query(call.id, msg, show_alert=res.get("leveled_up", False))
                        # Refresh view
                        text, markup = _build_rpg_view()
                        await bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=markup, parse_mode="HTML")
                    elif res.get("status") == "already_completed":
                        await bot.answer_callback_query(call.id, "이미 완료한 퀘스트입니다.")
                    else:
                        await bot.answer_callback_query(call.id, res.get("message", "완료 실패"))
                finally:
                    conn.close()
            return

        if action.startswith("buy:"):
            item_id_str = action[4:]
            if item_id_str.isdigit():
                conn = _fitness_connection()
                try:
                    res = life_rpg.purchase_shop_item(conn, int(item_id_str))
                    if res.get("status") == "success":
                        await bot.answer_callback_query(call.id, f"🎉 [{res['item_name']}] 교환 완료! (남은 마일리지: {res['remaining_coins']} M)", show_alert=True)
                        # Refresh shop view
                        text, markup = _build_shop_view()
                        await bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=markup, parse_mode="HTML")
                    else:
                        await bot.answer_callback_query(call.id, res.get("message", "교환 실패"), show_alert=True)
                finally:
                    conn.close()
            return

    @bot.message_handler(func=lambda msg: msg.text and msg.text.startswith("/q_"))
    async def handle_quest_complete_command(message: types.Message):
        user_id = getattr(getattr(message, "from_user", None), "id", None)
        if user_id and not is_authorized(user_id):
            return
        
        try:
            part = message.text.strip().split()[0]
            quest_id_str = part[3:]
            if not quest_id_str.isdigit():
                return
            quest_id = int(quest_id_str)
            
            conn = _fitness_connection()
            try:
                res = life_rpg.complete_quest(conn, quest_id)
                if res.get("status") == "success":
                    lvl_msg = f"\n🎉 레벨 업! Lv. {res['level']} 달성!" if res.get("leveled_up") else ""
                    reply_text = (
                        f"✅ 퀘스트 완료!\n"
                        f"• 획득: +{res['xp_gained']} XP, +{res['coins_gained']} M\n"
                        f"• 현재: Lv. {res['level']} ({res['current_xp']}/{res['next_xp']} XP) · ✨ {res['coins']:,} M"
                        f"{lvl_msg}"
                    )
                elif res.get("status") == "already_completed":
                    reply_text = "이미 완료한 퀘스트입니다."
                else:
                    reply_text = res.get("message", "퀘스트를 완료하지 못했습니다.")
                await bot.reply_to(message, reply_text)
            finally:
                conn.close()
        except Exception as e:
            logger.exception("Failed to complete quest via telegram: %s", e)
            await bot.reply_to(message, "퀘스트 완료 처리에 실패했습니다.")
