"""Shared TeleBot handlers for Hermes Invest (/invest, /투자).
Used by hermes_antigravity_bot (and profiles 1~4, codex bot).
"""
from __future__ import annotations

import logging
from typing import Any, Callable
from telebot import types

logger = logging.getLogger(__name__)


def register_invest_telebot_handlers(bot: Any, is_authorized: Callable[[int], bool]) -> None:
    """Register /invest message handler and invest: callback handlers on a TeleBot instance."""

    def _build_keyboard(buttons: list) -> types.InlineKeyboardMarkup:
        kb = types.InlineKeyboardMarkup()
        for row in buttons:
            btn_row = []
            for b in row:
                if isinstance(b, dict):
                    btn_row.append(types.InlineKeyboardButton(str(b.get("text", "")), callback_data=str(b.get("callback_data", ""))))
                elif isinstance(b, (list, tuple)) and len(b) >= 2:
                    btn_row.append(types.InlineKeyboardButton(str(b[0]), callback_data=str(b[1])))
            if btn_row:
                kb.row(*btn_row)
        return kb

    def _get_home_content() -> tuple[str, list]:
        from scripts.investment.invest_telegram_adapter import (
            get_portfolio_summary,
            get_active_opportunities,
            get_market_state,
            get_hermes_judgment,
        )
        portfolio = get_portfolio_summary()
        opportunities = get_active_opportunities()
        market = get_market_state()
        judgment = get_hermes_judgment()

        total_val = float(portfolio.get("total_value", 100_000_000))
        cash = float(portfolio.get("cash", 0))
        pnl_pct = float(portfolio.get("pnl_pct", 0))
        positions = portfolio.get("positions", {}) or {}
        positions_count = len(positions)
        cash_pct = int((cash / total_val) * 100) if total_val > 0 else 0

        text = "🏛️ HERMES INVEST 대시보드\n"
        text += "━━━━━━━━━━━━━━━━━━━━\n"
        text += f"💼 모의자산: ₩{total_val:,.0f} ({pnl_pct:+.2f}%)\n"
        text += f"💵 가용현금: ₩{cash:,.0f} ({cash_pct}%)\n"
        text += f"📌 보유종목: {positions_count}개 | 🚨 포착기회: {len(opportunities)}건\n"

        if positions:
            pos_preview = []
            for sym, pos_data in list(positions.items())[:3]:
                qty = pos_data.get("quantity", 0) if isinstance(pos_data, dict) else 0
                pos_preview.append(f"{sym}({int(qty):,}주)")
            if pos_preview:
                text += f"   └ 주요: {', '.join(pos_preview)}\n"

        text += "\n📊 실시간 시장\n"
        nasdaq = market.get("nasdaq_state", "중립")
        nasdaq_chg = market.get("nasdaq_change", 0.0)
        btc = market.get("btc_state", "횡보")
        btc_chg = market.get("btc_change", 0.0)
        risk = market.get("risk_score", 50)
        text += f"• NASDAQ: {nasdaq} ({nasdaq_chg:+.2f}%)\n"
        text += f"• BTC: {btc} ({btc_chg:+.2f}%)\n"
        text += f"• 시장 위험도: {risk}/100\n"

        text += "\n🎯 헤르메스 전략\n"
        rec_strat = judgment.get("recommended_strategy", "분산매수")
        conf = judgment.get("confidence", 60)
        favs = ", ".join(judgment.get("favorable_strategies", [])[:2]) or "분산매수"
        text += f"• 추천: {rec_strat} (신뢰도 {conf}%)\n"
        text += f"• 선호: {favs}\n"
        text += "━━━━━━━━━━━━━━━━━━━━"

        opp_count = len(opportunities)
        opp_label = f"🚨 매매기회 ({opp_count})" if opp_count > 0 else "🚨 매매기회"

        buttons = [
            [{"text": opp_label, "callback_data": "invest:opportunities:view"}, {"text": "💼 내 포트폴리오", "callback_data": "invest:portfolio:view"}],
            [{"text": "📊 시장 브리핑", "callback_data": "invest:market:view"}, {"text": "📈 전략 성과", "callback_data": "invest:performance:view"}],
            [{"text": "📝 거래 내역", "callback_data": "invest:trades:view"}, {"text": "📚 복기/학습", "callback_data": "invest:review:view"}],
            [{"text": "⚙️ 매매 설정", "callback_data": "invest:settings:view"}, {"text": "🔄 새로고침", "callback_data": "invest:home:view"}],
        ]
        return text, buttons

    def _get_screen_content(screen: str, action: str, params: str) -> tuple[str, list]:
        from scripts.investment.invest_telegram_adapter import (
            get_active_opportunities,
            get_opportunity_detail,
            get_portfolio_summary,
            get_positions_detail,
            get_position_detail,
            get_portfolio_sparkline,
            get_market_state,
            get_paper_trade_log,
            get_hermes_judgment,
            get_strategy_performance,
            get_review_lessons,
            get_settings,
        )

        if screen in ("home", ""):
            return _get_home_content()

        if screen == "opportunities":
            if action == "detail":
                detail = get_opportunity_detail(params)
                if not detail:
                    return f"❌ {params} 데이터를 찾을 수 없습니다.", [[{"text": "◀ 목록으로", "callback_data": "invest:opportunities:view"}]]
                text = f"━━━━━━━━━━━━━━━━━━━━\n        📋 {params} 상세\n━━━━━━━━━━━━━━━━━━━━\n\n"
                text += f"신호: {detail['signal']}\n"
                text += f"진입가: {detail.get('entry_price', detail.get('price', 0)):,.2f}\n"
                text += f"목표가: {detail.get('target_price', 0):,.2f}\n"
                text += f"손절가: {detail['stop_loss']}\n"
                text += f"신뢰도: {detail['confidence']}%\n"
                text += f"근거: {detail['rationale']}\n"
                buttons = [
                    [{"text": "💰 모의매수 주문", "callback_data": f"invest:opportunities:buy_confirm:{params}"}],
                    [{"text": "🎯 실전 타점 브리핑", "callback_data": f"strategy:{params}"}, {"text": "📊 4종 차트 보기", "callback_data": f"chart:{params}"}],
                    [{"text": "◀ 목록으로", "callback_data": "invest:opportunities:view"}],
                ]
                return text, buttons

            if action == "buy_confirm":
                settings = get_settings()
                portfolio = get_portfolio_summary()
                cash = float(portfolio.get("cash", 0))
                pos_size_pct = int(settings.get("position_size_pct", 10))
                text = f"━━━━━━━━━━━━━━━━━━━━\n        ⚖️ {params} BUY 확인\n━━━━━━━━━━━━━━━━━━━━\n\n"
                text += f"종목: {params}\n"
                text += f"가용 예수금: ₩{cash:,.0f}\n"
                text += f"기본 주문 비중: {pos_size_pct}%\n\n"
                text += "주문 분할 비율을 선택해 주세요:\n"
                buttons = [
                    [
                        {"text": "25% 매수", "callback_data": f"invest:opportunities:buy:{params}:0.25"},
                        {"text": "50% 매수", "callback_data": f"invest:opportunities:buy:{params}:0.5"},
                        {"text": "100% 매수", "callback_data": f"invest:opportunities:buy:{params}:1.0"},
                    ],
                    [{"text": "◀ 취소 (목록으로)", "callback_data": "invest:opportunities:view"}],
                ]
                return text, buttons

            # view
            opportunities = get_active_opportunities()
            text = "━━━━━━━━━━━━━━━━━━━━\n        🚨 매매기회\n━━━━━━━━━━━━━━━━━━━━\n\n"
            buttons = []
            for opp in opportunities[:15]:
                text += f"{opp['signal']} {opp['ticker']}  {opp.get('price', opp.get('entry_price', 0)):,.0f}  신뢰도 {opp['confidence']}%\n"
                buttons.append([{"text": f"📋 {opp['ticker']} 상세", "callback_data": f"invest:opportunities:detail:{opp['ticker']}"}])
            text += f"\n전체 {len(opportunities)}개 중 상위 15개 표시\n"
            buttons.append([{"text": "◀ 뒤로", "callback_data": "invest:home:back"}])
            return text, buttons

        if screen == "portfolio":
            if action == "sell_confirm":
                pos = get_position_detail(params)
                held_qty = int(pos.get("qty", 0)) if pos else 0
                curr_price = float(pos.get("current_price", 0)) if pos else 0
                text = f"━━━━━━━━━━━━━━━━━━━━\n        ⚖️ {params} SELL 확인\n━━━━━━━━━━━━━━━━━━━━\n\n"
                text += f"종목: {params}\n"
                text += f"현재 보유 수량: {held_qty:,}주\n"
                text += f"현재 평가 단가: ${curr_price:,.2f}\n\n"
                text += "매도 분할 비율을 선택해 주세요:\n"
                buttons = [
                    [
                        {"text": "25% 분할매도", "callback_data": f"invest:portfolio:sell:{params}:0.25"},
                        {"text": "50% 분할매도", "callback_data": f"invest:portfolio:sell:{params}:0.5"},
                        {"text": "전량 매도", "callback_data": f"invest:portfolio:sell:{params}:1.0"},
                    ],
                    [{"text": "◀ 취소 (포트폴리오)", "callback_data": "invest:portfolio:view"}],
                ]
                return text, buttons

            if action == "detail":
                detail = get_position_detail(params)
                if not detail:
                    return f"❌ {params} 포지션을 찾을 수 없습니다.", [[{"text": "◀ 목록으로", "callback_data": "invest:portfolio:view"}]]
                text = f"━━━━━━━━━━━━━━━━━━━━\n        📋 {params} 포지션\n━━━━━━━━━━━━━━━━━━━━\n\n"
                text += f"수량: {int(detail.get('qty', 0)):,}주\n"
                text += f"진입가: ${detail.get('entry_price', 0):,.2f}\n"
                text += f"현재가: ${detail.get('current_price', 0):,.2f}\n"
                text += f"평가손익: {detail.get('unrealized_pnl', 0):+,.0f} ({detail.get('pnl_pct', 0):+.2f}%)\n"
                buttons = [
                    [{"text": "💸 매도 주문", "callback_data": f"invest:portfolio:sell_confirm:{params}"}],
                    [{"text": "🎯 실전 타점 브리핑", "callback_data": f"strategy:{params}"}, {"text": "📊 차트 분석", "callback_data": f"chart:{params}"}],
                    [{"text": "◀ 목록으로", "callback_data": "invest:portfolio:view"}],
                ]
                return text, buttons

            # view
            portfolio = get_portfolio_summary()
            positions = get_positions_detail()
            spark = get_portfolio_sparkline()
            total_val = portfolio.get("total_value", 100_000_000)
            cash = portfolio.get("cash", 0)
            pnl_pct = portfolio.get("pnl_pct", 0)
            text = "━━━━━━━━━━━━━━━━━━━━\n        💼 내 모의계좌\n━━━━━━━━━━━━━━━━━━━━\n\n"
            text += f"총 자산: ₩{total_val:,.0f} ({pnl_pct:+.2f}%)\n"
            text += f"수익 추이: [{spark}]\n"
            text += f"예수금: ₩{cash:,.0f}\n\n"
            text += "보유 포지션 목록:\n"
            buttons = []
            if not positions:
                text += "현재 보유 중인 종목이 없습니다.\n"
            else:
                for pos in positions:
                    pnl = pos.get("pnl_pct", 0)
                    pnl_emoji = "🟢" if pnl >= 0 else "🔴"
                    curr = pos.get("current_price", pos.get("entry_price", 0))
                    entry = pos.get("entry_price", 0)
                    qty = int(pos.get("qty", 0))
                    text += f"{pnl_emoji} {pos['ticker']} {qty:,}주\n"
                    text += f"   진입 ${entry:,.2f} → 현재 ${curr:,.2f} ({pnl:+.2f}%)\n"
                    buttons.append([
                        {"text": f"💸 {pos['ticker']} 매도", "callback_data": f"invest:portfolio:sell_confirm:{pos['ticker']}"},
                        {"text": f"🎯 타점", "callback_data": f"strategy:{pos['ticker']}"},
                        {"text": f"📊 차트", "callback_data": f"chart:{pos['ticker']}"},
                    ])
            buttons.append([
                {"text": "🔄 새로고침", "callback_data": "invest:portfolio:view"},
                {"text": "◀ 홈으로", "callback_data": "invest:home:back"},
            ])
            return text, buttons

        if screen == "market":
            market = get_market_state()
            text = "━━━━━━━━━━━━━━━━━━━━\n        📊 오늘 시장\n━━━━━━━━━━━━━━━━━━━━\n\n"
            text += f"NASDAQ: {market['nasdaq_state']}  {market['nasdaq_change']:+.2f}%\n"
            text += f"S&P500: {market['sp500_state']}  {market['sp500_change']:+.2f}%\n"
            text += f"BTC:    {market['btc_state']}  {market['btc_change']:+.2f}%\n"
            text += f"ETH:    {market['eth_state']}  {market['eth_change']:+.2f}%\n\n"
            text += f"공포탐욕지수: {market['fear_greed']}\n"
            text += f"VIX: {market['vix']:.2f}\n\n"
            text += f"위험도: {market['risk_score']} / 100\n"
            text += f"추천 전략: {market['recommended_strategy']}\n"
            buttons = [[{"text": "◀ 뒤로", "callback_data": "invest:home:back"}]]
            return text, buttons

        if screen == "trades":
            trades = get_paper_trade_log(params)
            text = "━━━━━━━━━━━━━━━━━━━━\n        📝 최근 거래내역\n━━━━━━━━━━━━━━━━━━━━\n\n"
            if not trades:
                text += "해당 기간의 거래 기록이 없습니다.\n"
            else:
                for trade in trades[:10]:
                    pnl = trade.get("pnl_pct", 0)
                    status = trade.get("status", "OPEN")
                    pnl_str = f"🟢 {pnl:+.2f}%" if status == "CLOSED" and pnl >= 0 else (f"🔴 {pnl:+.2f}%" if status == "CLOSED" else "🟡 OPEN")
                    sig = trade.get("signal", "")
                    sig_emoji = "🟢" if sig == "BUY" else "🔴"
                    text += f"{trade.get('date', '')} {sig_emoji}{sig} {trade.get('ticker', '')}\n"
                    text += f"   ${trade.get('price', 0):,.2f} ({int(trade.get('quantity', 0)):,}주) | {pnl_str}\n"
            text += f"\n필터: {params or '최근 20건'}\n"
            buttons = [
                [
                    {"text": "1일", "callback_data": "invest:trades:filter:1d"},
                    {"text": "7일", "callback_data": "invest:trades:filter:7d"},
                    {"text": "30일", "callback_data": "invest:trades:filter:30d"},
                    {"text": "전체", "callback_data": "invest:trades:view"},
                ],
                [{"text": "◀ 홈으로", "callback_data": "invest:home:back"}],
            ]
            return text, buttons

        if screen == "judgment":
            judgment = get_hermes_judgment()
            text = "━━━━━━━━━━━━━━━━━━━━\n        🧠 Hermes 판단\n━━━━━━━━━━━━━━━━━━━━\n\n"
            text += f"시장 상태: {judgment['market_state']}\n"
            text += f"추천 전략: {judgment['recommended_strategy']}\n\n"
            text += "✅ 유리한 전략:\n"
            for s in judgment['favorable_strategies']:
                text += f"  • {s}\n"
            text += "\n⚠️ 주의 전략:\n"
            for s in judgment['caution_strategies']:
                text += f"  • {s}\n"
            buttons = [[{"text": "◀ 뒤로", "callback_data": "invest:home:back"}]]
            return text, buttons

        if screen == "performance":
            perf = get_strategy_performance()
            text = "━━━━━━━━━━━━━━━━━━━━\n        📈 전략 성과\n━━━━━━━━━━━━━━━━━━━━\n\n"
            text += "전략별 성과:\n"
            for strategy, stats in perf.items():
                text += f"• {strategy}: 승률 {stats['win_rate']:.1f}%  평균 {stats['avg_pnl']:+.2f}%  횟수 {stats['count']}\n"
            buttons = [[{"text": "◀ 뒤로", "callback_data": "invest:home:back"}]]
            return text, buttons

        if screen == "review":
            lessons = get_review_lessons()
            text = "━━━━━━━━━━━━━━━━━━━━\n        📚 복기/학습\n━━━━━━━━━━━━━━━━━━━━\n\n"
            text += f"검증된 교훈 (5435): {lessons.get('validated_count', 0)}개\n"
            text += f"원본 거래 데이터: {lessons.get('trade_count', 0)}건\n\n"
            text += "최근 복기:\n"
            for l in lessons.get('recent', []):
                text += f"• {l}\n"
            text += "\n지식 분리 상태:\n"
            text += f"  종이 DB(5435): {'정상' if lessons.get('paper_db_ok') else '비정상'}\n"
            text += f"  모의투자 DB: {'정상' if lessons.get('mock_db_ok') else '비정상'}\n"
            buttons = [[{"text": "◀ 뒤로", "callback_data": "invest:home:back"}]]
            return text, buttons

        if screen == "settings":
            settings = get_settings()
            auto_trade = settings.get("auto_trade", False)
            pos_size = settings.get("position_size_pct", 10)
            max_pos = settings.get("max_positions", 4)
            min_conf = settings.get("min_confidence", 65)
            text = "━━━━━━━━━━━━━━━━━━━━\n        ⚙️ 모의투자 설정\n━━━━━━━━━━━━━━━━━━━━\n\n"
            text += f"자동 매매: {'🟢 켜짐 (ON)' if auto_trade else '⚪ 꺼짐 (OFF)'}\n"
            text += f"포지션 비중: {pos_size}% (가용현금 기준)\n"
            text += f"최대 종목 수: {max_pos}개\n"
            text += f"최소 신뢰도: {min_conf}%\n"
            text += f"손익 관리: 자동 손절/익절 감시 중\n\n"
            text += "💡 아래 버튼을 눌러 설정을 즉시 변경할 수 있습니다.\n"
            buttons = [
                [{"text": f"자동매매 {'끄기' if auto_trade else '켜기'}", "callback_data": "invest:settings:toggle_auto"}],
                [
                    {"text": "비중 10%", "callback_data": "invest:settings:set_size:10"},
                    {"text": "비중 15%", "callback_data": "invest:settings:set_size:15"},
                    {"text": "비중 20%", "callback_data": "invest:settings:set_size:20"},
                ],
                [{"text": "◀ 홈으로", "callback_data": "invest:home:back"}],
            ]
            return text, buttons

        return _get_home_content()

    @bot.message_handler(commands=["invest", "투자"])
    async def cmd_invest(message: types.Message):
        if not is_authorized(message.from_user.id):
            return
        text, buttons = _get_home_content()
        kb = _build_keyboard(buttons)
        await bot.reply_to(message, text, reply_markup=kb)

    @bot.callback_query_handler(func=lambda call: call.data.startswith("invest:"))
    async def on_invest_callback(call: types.CallbackQuery):
        if not is_authorized(call.from_user.id):
            await bot.answer_callback_query(call.id, "권한이 없습니다.")
            return

        parts = call.data.split(":", 3)
        screen = parts[1] if len(parts) > 1 else "home"
        action = parts[2] if len(parts) > 2 else "view"
        params = parts[3] if len(parts) > 3 else ""

        from scripts.investment.invest_telegram_adapter import (
            get_settings,
            update_settings,
            execute_paper_trade,
        )

        try:
            if screen == "opportunities" and action == "buy":
                p_parts = params.split(":")
                tk = p_parts[0]
                ratio = float(p_parts[1]) if len(p_parts) > 1 else 1.0
                result = await execute_paper_trade(tk, "BUY", ratio=ratio)
                await bot.answer_callback_query(call.id, result.get("message", "주문 체결 완료"), show_alert=True)
                screen, action, params = "opportunities", "view", ""

            elif screen == "portfolio" and action == "sell":
                p_parts = params.split(":")
                tk = p_parts[0]
                ratio = float(p_parts[1]) if len(p_parts) > 1 else 1.0
                result = await execute_paper_trade(tk, "SELL", ratio=ratio)
                await bot.answer_callback_query(call.id, result.get("message", "매도 완료"), show_alert=True)
                screen, action, params = "portfolio", "view", ""

            elif screen == "settings" and action == "toggle_auto":
                settings = get_settings()
                new_auto = not settings.get("auto_trade", False)
                update_settings({"auto_trade": new_auto})
                await bot.answer_callback_query(call.id, f"자동 매매: {'ON' if new_auto else 'OFF'}")

            elif screen == "settings" and action == "set_size":
                try:
                    new_size = int(params)
                    update_settings({"position_size_pct": new_size})
                    await bot.answer_callback_query(call.id, f"비중 {new_size}% 설정 완료")
                except Exception:
                    await bot.answer_callback_query(call.id, "설정 실패")
            else:
                await bot.answer_callback_query(call.id)

            text, buttons = _get_screen_content(screen, action, params)
            kb = _build_keyboard(buttons)
            try:
                await bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
            except Exception:
                await bot.send_message(call.message.chat.id, text, reply_markup=kb)

        except Exception as e:
            logger.exception("on_invest_callback error: %s", e)
            await bot.answer_callback_query(call.id, f"오류: {e}")

    async def dispatch_invest_message(message: types.Message) -> bool:
        cmd = (message.text or "").strip()
        if cmd in ["/invest", "/투자"] or cmd.startswith("/invest ") or cmd.startswith("/투자 "):
            await cmd_invest(message)
            return True
        return False

    return dispatch_invest_message
